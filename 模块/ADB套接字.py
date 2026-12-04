"""直连 adb server 的套接字客户端（rc180 P9）。

旧路径每次截图/点击/查询都 ``subprocess.Popen(hd-adb -s <serial> ...)``，单是进程
启动就约 13 ms CPU。adb server（CoC 专用端口 5038）本身常驻，客户端协议很简单：

1. 连接 ``127.0.0.1:<端口>``，发送 ``host:transport:<serial>``，收到 ``OKAY``；
2. 在同一连接上发送服务名，收到 ``OKAY`` 后读取输出：
   - ``adb exec-out <cmd>`` → ``exec:<cmd>``，原始 stdout 直到 EOF（退出码恒为 0，与 adb 客户端一致）；
   - ``adb shell <cmd>`` → ``shell,v2,raw:<cmd>``（与 adb 客户端在非 tty 下用的协议相同），
     分包返回 stdout/stderr/退出码。

只翻译这两类命令；其余（reconnect、devices、push 等）一律走旧的子进程路径。

安全语义（以“服务请求是否已写出”为界）：
- 连接 adb server、``host:transport`` 选设备、查询 shell_v2 特性这些阶段出错，命令还没发给
  设备，抛 ``需要回退``，调用方改用 hd-adb 子进程执行同一命令；
- 服务请求（``exec:``/``shell,v2,raw:``）一旦开始写出，adb server 只有在设备端确认后才回
  ``OKAY``，等待期间超时或断开时命令**可能已经在设备上执行**，因此：
  - 收到明确的 ``FAIL`` → 设备未执行，可以回退；
  - 超时 → 抛 ``subprocess.TimeoutExpired``；连接中断 → 返回退出码 1、``error: closed``；
    与 hd-adb 超时 / transport 断开的表现一致，交给上层原有的恢复与熔断逻辑，**绝不**在这里
    重放 input tap/swipe/keyevent 等非幂等命令；
  - 只有幂等的 ``screencap`` 例外：写出后的超时/断开抛 ``需要回退``，由子进程重试一次。
- 连续失败 3 次后暂停使用套接字 60 秒（期间全部走子进程），之后自动再试。
"""
from __future__ import annotations

import socket
import struct
import subprocess
import threading
import time


class 需要回退(Exception):
    """命令尚未在设备上执行，可以安全地改走子进程路径。"""


_SHELL_STDOUT = 1
_SHELL_STDERR = 2
_SHELL_EXIT = 3


def 翻译命令(参数: list[str]) -> tuple[str, str] | None:
    """把 ``adb -s <serial>`` 之后的参数翻译成 (类型, 命令文本)；不支持返回 None。"""
    if len(参数) < 2:
        return None
    子命令, 余下 = 参数[0], [str(项) for 项 in 参数[1:]]
    if 余下[0].startswith("-"):
        return None  # shell -t / -x 等选项交给真正的 adb 客户端
    文本 = " ".join(余下)  # 与 adb 客户端一致：多个参数用空格拼接，不额外转义
    if not 文本.strip():
        return None
    if 子命令 == "exec-out":
        return "exec", 文本
    if 子命令 == "shell":
        return "shell", 文本
    return None


def 可安全重放(文本: str) -> bool:
    """只有截图是幂等的；其它命令（input tap/swipe/keyevent、am、pm……）写出后绝不重放。"""
    词 = 文本.split()
    return bool(词) and 词[0] == "screencap"


class ADB套接字客户端:
    连续回退上限 = 3
    暂停秒数 = 60.0
    连接超时秒 = 2.0

    def __init__(self, 端口: int, 主机: str = "127.0.0.1"):
        self.主机 = 主机
        self.端口 = int(端口)
        self._锁 = threading.Lock()
        self._连续回退 = 0
        self._暂停截止 = 0.0
        self._特性缓存: dict[str, tuple[float, bool]] = {}
        self.成功次数 = 0
        self.回退次数 = 0

    # ---------------------------------------------------------------- 健康状态
    def 可用(self) -> bool:
        return time.monotonic() >= self._暂停截止

    def _记成功(self) -> None:
        with self._锁:
            self._连续回退 = 0
            self.成功次数 += 1

    def _记回退(self) -> None:
        with self._锁:
            self._连续回退 += 1
            self.回退次数 += 1
            if self._连续回退 >= self.连续回退上限:
                self._暂停截止 = time.monotonic() + self.暂停秒数
                self._连续回退 = 0

    # ---------------------------------------------------------------- 协议
    def _连接(self, 超时: float) -> socket.socket:
        try:
            连接 = socket.create_connection((self.主机, self.端口), timeout=min(超时, self.连接超时秒))
        except OSError as 异常:
            raise 需要回退(f"无法连接 adb server {self.主机}:{self.端口}：{异常}") from 异常
        连接.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        return 连接

    @staticmethod
    def _收满(连接: socket.socket, 长度: int) -> bytes:
        块列表 = []
        剩余 = 长度
        while 剩余 > 0:
            块 = 连接.recv(剩余)
            if not 块:
                raise ConnectionError("adb server 提前关闭连接")
            块列表.append(块)
            剩余 -= len(块)
        return b"".join(块列表)

    def _请求(self, 连接: socket.socket, 服务: str) -> None:
        """发送一个服务请求并等待 OKAY；失败抛 需要回退（命令尚未执行）。"""
        数据 = 服务.encode("utf-8")
        try:
            连接.sendall(b"%04x" % len(数据) + 数据)
            状态 = self._收满(连接, 4)
            if 状态 == b"OKAY":
                return
            if 状态 == b"FAIL":
                长度 = int(self._收满(连接, 4), 16)
                原因 = self._收满(连接, 长度).decode("utf-8", errors="replace")
                raise 需要回退(f"adb server 拒绝 {服务.split(':', 1)[0]}：{原因}")
            raise 需要回退(f"adb server 返回未知状态 {状态!r}")
        except 需要回退:
            raise
        except (OSError, ConnectionError, ValueError) as 异常:
            raise 需要回退(f"adb server 通信失败：{异常}") from 异常

    def _支持shell_v2(self, 序列号: str, 超时: float) -> bool:
        缓存 = self._特性缓存.get(序列号)
        if 缓存 is not None and time.monotonic() - 缓存[0] < 300.0:
            return 缓存[1]
        连接 = self._连接(超时)
        try:
            连接.settimeout(min(超时, 3.0))
            self._请求(连接, f"host-serial:{序列号}:features")
            try:
                长度 = int(self._收满(连接, 4), 16)
                特性 = self._收满(连接, 长度).decode("utf-8", errors="replace")
            except (OSError, ConnectionError, ValueError) as 异常:
                raise 需要回退(f"读取设备特性失败：{异常}") from 异常
        finally:
            连接.close()
        支持 = "shell_v2" in 特性.split(",")
        self._特性缓存[序列号] = (time.monotonic(), 支持)
        return 支持

    def _请求服务(self, 连接: socket.socket, 服务: str, 截止: float) -> None:
        """写出服务请求并等待 OKAY。

        写出之后的超时抛 socket.timeout、断开抛 ConnectionError（命令可能已执行，调用方不得
        重放）；只有明确的 FAIL 抛 需要回退（设备端拒绝，命令未执行）。
        """
        数据 = 服务.encode("utf-8")
        连接.settimeout(self._剩余(截止))
        连接.sendall(b"%04x" % len(数据) + 数据)
        连接.settimeout(self._剩余(截止))
        状态 = self._收满(连接, 4)
        if 状态 == b"OKAY":
            return
        if 状态 == b"FAIL":
            try:
                长度 = int(self._收满(连接, 4), 16)
                原因 = self._收满(连接, 长度).decode("utf-8", errors="replace")
            except (OSError, ConnectionError, ValueError):
                原因 = "（原因未读完）"
            raise 需要回退(f"adb server 拒绝 {服务.split(':', 1)[0]}：{原因}")
        raise ConnectionError(f"adb server 返回未知状态 {状态!r}")

    def 执行(self, 序列号: str, 参数: list[str], timeout: float, 完整命令=None) -> subprocess.CompletedProcess:
        """执行一条已翻译的命令；返回与 subprocess 相同结构的 CompletedProcess。"""
        完整命令 = list(完整命令 or ["adb", "-s", 序列号, *参数])
        翻译 = 翻译命令(list(参数))
        if 翻译 is None:
            raise 需要回退("命令不在套接字支持范围内")
        if not self.可用():
            raise 需要回退("套接字通道暂停中")
        类型, 文本 = 翻译
        可重放 = 可安全重放(文本)
        截止 = time.monotonic() + max(0.1, float(timeout))
        # —— 阶段 1：命令尚未发出，任何错误都可以安全回退 ——
        try:
            if 类型 == "shell" and not self._支持shell_v2(序列号, float(timeout)):
                raise 需要回退("设备不支持 shell_v2")
            连接 = self._连接(float(timeout))
        except 需要回退:
            self._记回退()
            raise
        try:
            try:
                连接.settimeout(max(0.05, 截止 - time.monotonic()))
                self._请求(连接, f"host:transport:{序列号}")
            except 需要回退:
                self._记回退()
                raise
            # —— 阶段 2：从开始写出服务请求起，命令可能已在设备上执行 ——
            try:
                self._请求服务(连接, f"exec:{文本}" if 类型 == "exec" else f"shell,v2,raw:{文本}", 截止)
                if 类型 == "exec":
                    结果 = self._读取exec(连接, 截止)
                else:
                    结果 = self._读取shell(连接, 截止)
            except 需要回退:
                self._记回退()  # 明确 FAIL：设备未执行
                raise
            except socket.timeout as 异常:
                self._记回退()
                if 可重放:
                    raise 需要回退(f"截图超时，改走子进程重试一次：{异常}") from 异常
                raise subprocess.TimeoutExpired(完整命令, timeout) from 异常
            except (OSError, ConnectionError) as 异常:
                self._记回退()
                if 可重放:
                    raise 需要回退(f"截图连接中断，改走子进程重试一次：{异常}") from 异常
                return subprocess.CompletedProcess(
                    完整命令, 1, b"", f"error: closed ({异常})".encode()
                )
            退出码, 标准输出, 标准错误 = 结果
            self._记成功()
            return subprocess.CompletedProcess(完整命令, 退出码, 标准输出, 标准错误)
        finally:
            try:
                连接.close()
            except OSError:
                pass

    @staticmethod
    def _剩余(截止: float) -> float:
        剩余 = 截止 - time.monotonic()
        if 剩余 <= 0:
            raise socket.timeout("adb 命令超时")
        return 剩余

    def _读取exec(self, 连接: socket.socket, 截止: float) -> tuple[int, bytes, bytes]:
        块列表 = []
        while True:
            连接.settimeout(self._剩余(截止))
            块 = 连接.recv(1 << 20)
            if not 块:
                break
            块列表.append(块)
        return 0, b"".join(块列表), b""

    def _读取shell(self, 连接: socket.socket, 截止: float) -> tuple[int, bytes, bytes]:
        输出, 错误 = [], []
        while True:
            连接.settimeout(self._剩余(截止))
            头 = 连接.recv(5, socket.MSG_WAITALL)
            if not 头:
                # 没有收到退出包就断开：与 adb 客户端的 “error: closed” 一致
                return 1, b"".join(输出), b"".join(错误) + b"error: closed"
            if len(头) < 5:
                头 += self._收满(连接, 5 - len(头))
            包类型, 长度 = 头[0], struct.unpack("<I", 头[1:5])[0]
            连接.settimeout(self._剩余(截止))
            负载 = self._收满(连接, 长度) if 长度 else b""
            if 包类型 == _SHELL_STDOUT:
                输出.append(负载)
            elif 包类型 == _SHELL_STDERR:
                错误.append(负载)
            elif 包类型 == _SHELL_EXIT:
                return (负载[0] if 负载 else 0), b"".join(输出), b"".join(错误)


_客户端表: dict[int, ADB套接字客户端] = {}
_客户端锁 = threading.Lock()


def 获取客户端(端口: int) -> ADB套接字客户端:
    with _客户端锁:
        客户端 = _客户端表.get(int(端口))
        if 客户端 is None:
            客户端 = ADB套接字客户端(int(端口))
            _客户端表[int(端口)] = 客户端
        return 客户端
