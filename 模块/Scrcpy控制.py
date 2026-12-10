"""免 Root 实体 Android 手机 Scrcpy 纯控制通道（video=false, audio=false, control=true）。

用途：
- 在不安装任何手机端 APK、不 Root 的前提下，通过官方 ``scrcpy-server`` jar
  以 ``app_process`` 继承 ``shell (uid=2000)`` 的 ``INJECT_EVENTS`` 权限，
  经 ``adb forward`` 本地 TCP 通道向 Android ``InputManager`` 发送原生多点触控
  ``TYPE_INJECT_TOUCH_EVENT`` 报文，实现 CoC 游戏内双指捏合拉远视距。
- 所有 ADB 命令强制注入 ``ANDROID_ADB_SERVER_PORT=5038``，绝不另起 5037 daemon。
- 超时、异常或退出时必定清理 socket、终止 ``app_process`` 子进程、移除 ``adb forward``，
  不留僵尸进程与残留端口转发。
"""
from __future__ import annotations

import atexit
import hashlib
import os
import random
import socket
import struct
import subprocess
import sys
import threading
import time
import weakref
from pathlib import Path
from typing import Callable, Iterable

# 官方 Genymobile/scrcpy Release 信息（阶段1已下载并校验 SHA256）
SCRCPY_SERVER版本 = "5.0.1"
SCRCPY_SERVER标签 = "v5.0.1"
SCRCPY_SERVER下载地址 = (
    "https://github.com/Genymobile/scrcpy/releases/download/v5.0.1/scrcpy-server-v5.0.1"
)
SCRCPY_SERVER_SHA256 = "764eb6f79811d5211fe9df341120882ba9994c7a61b897d7bf3fb662e53bc536"
SCRCPY_SERVER文件名 = "scrcpy-server.jar"
# 独立文件名：不与用户自己的 scrcpy 共用 /data/local/tmp/scrcpy-server.jar。
SCRCPY_设备端路径 = "/data/local/tmp/coc-scrcpy-server.jar"

ADB服务器端口 = 5038

# scrcpy v5.0.1 ControlMessage 协议常量
TYPE_INJECT_TOUCH_EVENT = 2
ACTION_DOWN = 0
ACTION_UP = 1
ACTION_MOVE = 2
ACTION_CANCEL = 3

# >BBqiiHHHii = 1+1+8+4+4+2+2+2+4+4 = 32 字节
_TOUCH_EVENT_STRUCT = struct.Struct(">BBqiiHHHii")

_活跃会话锁 = threading.Lock()
_活跃会话集合: "weakref.WeakSet[Scrcpy控制会话]" = weakref.WeakSet()
_atexit已注册 = False

# 本进程内已确认手机端 jar 与本地 SHA256 一致的 (adb路径, 序列号)，避免每次双指缩放都重新推送。
_已部署设备锁 = threading.Lock()
_已部署设备: set[tuple[str, str]] = set()


class Scrcpy错误(RuntimeError):
    """scrcpy-server 部署、握手或触控注入失败。"""


def _默认ADB环境(基础环境: dict[str, str] | None = None) -> dict[str, str]:
    环境 = dict(基础环境) if 基础环境 is not None else os.environ.copy()
    环境["ANDROID_ADB_SERVER_PORT"] = str(ADB服务器端口)
    return 环境


def _清理所有活跃会话() -> None:
    with _活跃会话锁:
        会话列表 = list(_活跃会话集合)
    for 会话 in 会话列表:
        try:
            会话.关闭()
        except Exception:
            pass


def _注册活跃会话(会话: "Scrcpy控制会话") -> None:
    global _atexit已注册
    with _活跃会话锁:
        _活跃会话集合.add(会话)
        if not _atexit已注册:
            atexit.register(_清理所有活跃会话)
            _atexit已注册 = True


def _注销活跃会话(会话: "Scrcpy控制会话") -> None:
    with _活跃会话锁:
        _活跃会话集合.discard(会话)


def 资源候选根目录() -> list[Path]:
    """返回查找 ``资源/工具/scrcpy-server.jar`` 的候选根目录（兼容源码与打包态）。"""
    候选: list[Path] = []

    def 加入(目录) -> None:
        if 目录:
            路径 = Path(目录).resolve()
            if 路径 not in 候选:
                候选.append(路径)

    if getattr(sys, "frozen", False):
        程序目录 = Path(sys.executable).resolve().parent
        加入(程序目录)
        加入(getattr(sys, "_MEIPASS", None))
        加入(程序目录 / "_internal")
        # macOS .app: Contents/MacOS -> Contents/Resources & Contents/Frameworks
        加入(程序目录.parent / "Resources")
        加入(程序目录.parent / "Frameworks")
    加入(Path(__file__).resolve().parents[1])
    return 候选


def 查找Scrcpy服务端文件(
    自定义路径: str | Path | None = None,
    候选根目录: Iterable[Path] | None = None,
) -> Path:
    """定位本地 ``scrcpy-server.jar`` 文件；不存在时明确报错。"""
    if 自定义路径:
        路径 = Path(自定义路径).expanduser().resolve()
        if 路径.is_file():
            return 路径
        raise Scrcpy错误(f"指定的 scrcpy-server 文件不存在：{路径}")

    相对路径 = Path("资源") / "工具" / SCRCPY_SERVER文件名
    for 根目录 in (候选根目录 if 候选根目录 is not None else 资源候选根目录()):
        候选 = Path(根目录) / 相对路径
        if 候选.is_file():
            return 候选
    raise Scrcpy错误(
        f"找不到 {相对路径}；请确认官方 scrcpy-server ({SCRCPY_SERVER标签}) 已放入资源目录。"
    )


def 计算文件SHA256(路径: str | Path) -> str:
    摘要 = hashlib.sha256()
    with open(路径, "rb") as 句柄:
        while True:
            块 = 句柄.read(65536)
            if not 块:
                break
            摘要.update(块)
    return 摘要.hexdigest().lower()


def 校验Scrcpy服务端文件(
    路径: str | Path,
    期望SHA256: str = SCRCPY_SERVER_SHA256,
) -> Path:
    """校验 ``scrcpy-server.jar`` SHA256；不匹配时拒绝推送并明确报错。"""
    目标 = Path(路径)
    if not 目标.is_file():
        raise Scrcpy错误(f"scrcpy-server 文件不存在：{目标}")
    if 期望SHA256:
        实际 = 计算文件SHA256(目标)
        期望 = 期望SHA256.strip().lower()
        if 实际 != 期望:
            raise Scrcpy错误(
                f"scrcpy-server SHA256 校验失败：期望 {期望}，实际 {实际}（文件：{目标}）"
            )
    return 目标


def 编码触控事件(
    action: int,
    pointer_id: int,
    x: int,
    y: int,
    screen_width: int,
    screen_height: int,
    *,
    pressure: float | None = None,
    action_button: int = 0,
    buttons: int = 0,
) -> bytes:
    """将单条 Android MotionEvent 编码为 scrcpy v5.0.1 的 32 字节二进制报文。"""
    宽 = int(screen_width)
    高 = int(screen_height)
    if 宽 <= 0 or 高 <= 0 or 宽 > 0xFFFF or 高 > 0xFFFF:
        raise Scrcpy错误(f"无效的屏幕尺寸：{宽}x{高}")
    动作 = int(action)
    if 动作 not in (ACTION_DOWN, ACTION_UP, ACTION_MOVE, ACTION_CANCEL):
        raise Scrcpy错误(f"不支持的触控动作：{动作}")

    坐标x = max(0, min(宽, int(round(x))))
    坐标y = max(0, min(高, int(round(y))))
    if pressure is None:
        压力值 = 0 if 动作 == ACTION_UP else 0xFFFF
    else:
        压力浮点 = max(0.0, min(1.0, float(pressure)))
        压力值 = int(round(压力浮点 * 0xFFFF))

    return _TOUCH_EVENT_STRUCT.pack(
        TYPE_INJECT_TOUCH_EVENT,
        动作,
        int(pointer_id),
        坐标x,
        坐标y,
        宽,
        高,
        压力值,
        int(action_button),
        int(buttons),
    )


def 生成双指捏合事件序列(
    屏幕宽度: int,
    屏幕高度: int,
    *,
    步数: int = 10,
    每步延迟秒: float = 0.018,
) -> list[tuple[bytes, float]]:
    """生成由外向内双指捏合（拉远 CoC 视距）的 (报文, 延迟秒) 序列。

    两指起止点均落在安全中央区域（22%–78% 宽、28%–72% 高），避开四周 HUD 按钮与商店区域。
    """
    宽 = int(屏幕宽度)
    高 = int(屏幕高度)
    if 宽 <= 0 or 高 <= 0:
        raise Scrcpy错误(f"无效的屏幕尺寸：{宽}x{高}")
    步数 = max(3, min(30, int(步数)))
    每步延迟秒 = max(0.005, min(0.1, float(每步延迟秒)))

    起点0 = (int(round(宽 * 0.22)), int(round(高 * 0.28)))
    终点0 = (int(round(宽 * 0.45)), int(round(高 * 0.48)))
    起点1 = (int(round(宽 * 0.78)), int(round(高 * 0.72)))
    终点1 = (int(round(宽 * 0.55)), int(round(高 * 0.52)))

    序列: list[tuple[bytes, float]] = [
        (编码触控事件(ACTION_DOWN, 0, 起点0[0], 起点0[1], 宽, 高), 0.01),
        (编码触控事件(ACTION_DOWN, 1, 起点1[0], 起点1[1], 宽, 高), 0.015),
    ]
    for 步 in range(1, 步数 + 1):
        比例 = 步 / float(步数)
        x0 = int(round(起点0[0] + (终点0[0] - 起点0[0]) * 比例))
        y0 = int(round(起点0[1] + (终点0[1] - 起点0[1]) * 比例))
        x1 = int(round(起点1[0] + (终点1[0] - 起点1[0]) * 比例))
        y1 = int(round(起点1[1] + (终点1[1] - 起点1[1]) * 比例))
        序列.append((编码触控事件(ACTION_MOVE, 0, x0, y0, 宽, 高), 0.0))
        序列.append((编码触控事件(ACTION_MOVE, 1, x1, y1, 宽, 高), 每步延迟秒))

    序列.append((编码触控事件(ACTION_UP, 1, 终点1[0], 终点1[1], 宽, 高), 0.01))
    序列.append((编码触控事件(ACTION_UP, 0, 终点0[0], 终点0[1], 宽, 高), 0.0))
    return 序列


def _分配空闲本地端口() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as 探针:
        探针.bind(("127.0.0.1", 0))
        return int(探针.getsockname()[1])


def _终止进程(进程: subprocess.Popen, 等待秒: float = 1.5) -> None:
    if 进程 is None:
        return
    try:
        if 进程.poll() is None:
            进程.terminate()
            try:
                进程.wait(timeout=等待秒)
            except subprocess.TimeoutExpired:
                进程.kill()
                try:
                    进程.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    pass
    except Exception:
        pass
    for 流 in (getattr(进程, "stdout", None), getattr(进程, "stderr", None)):
        if 流 is not None:
            try:
                流.close()
            except Exception:
                pass


class Scrcpy控制会话:
    """单次 ``scrcpy-server`` 纯控制会话（支持 ``with`` 上下文管理与幂等清理）。"""

    def __init__(
        self,
        adb路径: str,
        设备序列号: str,
        *,
        服务端文件: str | Path | None = None,
        校验SHA256: bool = True,
        adb环境: dict[str, str] | None = None,
        runner: Callable = subprocess.run,
        popen_factory: Callable = subprocess.Popen,
        socket_factory: Callable = socket.create_connection,
        port_allocator: Callable[[], int] = _分配空闲本地端口,
        sleep_fn: Callable[[float], None] = time.sleep,
        连接超时秒: float = 6.0,
        命令超时秒: float = 15.0,
    ):
        self.adb路径 = str(adb路径 or "").strip()
        self.设备序列号 = str(设备序列号 or "").strip()
        if not self.adb路径:
            raise Scrcpy错误("缺少 ADB 可执行路径。")
        if not self.设备序列号:
            raise Scrcpy错误("缺少目标设备序列号。")

        self._自定义服务端文件 = 服务端文件
        self._校验SHA256 = bool(校验SHA256)
        self._adb环境 = _默认ADB环境(adb环境)
        self._runner = runner
        self._popen_factory = popen_factory
        self._socket_factory = socket_factory
        self._port_allocator = port_allocator
        self._sleep = sleep_fn
        self._连接超时秒 = max(1.0, float(连接超时秒))
        self._命令超时秒 = max(3.0, float(命令超时秒))

        self._scid = random.randint(1, 0x7FFFFFFF)
        self._抽象套接字名 = f"scrcpy_{self._scid:08x}"
        self._本地端口: int | None = None
        self._转发已建立 = False
        self._服务端进程: subprocess.Popen | None = None
        self._控制套接字: socket.socket | None = None
        self._已关闭 = False

    def _构造ADB命令(self, *参数: str) -> list[str]:
        return [self.adb路径, "-s", self.设备序列号, *map(str, 参数)]

    def _执行ADB(self, *参数: str, timeout: float | None = None) -> subprocess.CompletedProcess:
        命令 = self._构造ADB命令(*参数)
        try:
            结果 = self._runner(
                命令,
                capture_output=True,
                text=True,
                timeout=timeout if timeout is not None else self._命令超时秒,
                check=False,
                env=self._adb环境,
            )
        except subprocess.TimeoutExpired as 异常:
            raise Scrcpy错误(f"ADB 命令超时（{' '.join(参数)}）") from 异常
        except OSError as 异常:
            raise Scrcpy错误(f"无法执行 ADB 命令（{' '.join(参数)}）：{异常}") from 异常
        if getattr(结果, "returncode", 1) != 0:
            详情 = (
                (getattr(结果, "stderr", "") or "").strip()
                or (getattr(结果, "stdout", "") or "").strip()
                or f"退出码 {getattr(结果, 'returncode', -1)}"
            )
            raise Scrcpy错误(f"ADB 命令失败（{' '.join(参数)}）：{详情}")
        return 结果

    def 构造服务端启动命令(self) -> list[str]:
        return self._构造ADB命令(
            "shell",
            f"CLASSPATH={SCRCPY_设备端路径}",
            "app_process",
            "/",
            "com.genymobile.scrcpy.Server",
            SCRCPY_SERVER版本,
            f"scid={self._scid:08x}",
            "log_level=info",
            "tunnel_forward=true",
            "video=false",
            "audio=false",
            "control=true",
            "send_device_meta=false",
            "send_dummy_byte=true",
            # cleanup=true 会让服务端启动即删除 jar；本模块不改任何显示/电源设置，
            # 无需 CleanUp 进程，保留 jar 以便下次直接复用。
            "cleanup=false",
            "power_on=false",
            "clipboard_autosync=false",
        )

    def _部署键(self) -> tuple[str, str]:
        return (self.adb路径, self.设备序列号)

    def _手机端jar已是当前版本(self) -> bool:
        with _已部署设备锁:
            if self._部署键() in _已部署设备:
                return True
        try:
            结果 = self._执行ADB(
                "shell", "sha256sum", SCRCPY_设备端路径, "2>/dev/null", "||", "true",
                timeout=min(10.0, self._命令超时秒),
            )
        except Scrcpy错误:
            return False
        输出 = str(getattr(结果, "stdout", "") or "").strip().lower()
        if 输出.split()[:1] == [SCRCPY_SERVER_SHA256]:
            with _已部署设备锁:
                _已部署设备.add(self._部署键())
            return True
        return False

    def _部署服务端(self, 本地jar: Path) -> None:
        if self._手机端jar已是当前版本():
            return
        self._执行ADB("push", str(本地jar), SCRCPY_设备端路径, timeout=self._命令超时秒)
        with _已部署设备锁:
            _已部署设备.add(self._部署键())

    def 启动(self) -> "Scrcpy控制会话":
        self._已关闭 = False
        try:
            本地jar = 查找Scrcpy服务端文件(self._自定义服务端文件)
            if self._校验SHA256:
                校验Scrcpy服务端文件(本地jar)

            self._部署服务端(本地jar)

            self._本地端口 = int(self._port_allocator())
            self._执行ADB(
                "forward",
                f"tcp:{self._本地端口}",
                f"localabstract:{self._抽象套接字名}",
                timeout=min(10.0, self._命令超时秒),
            )
            self._转发已建立 = True

            启动命令 = self.构造服务端启动命令()
            try:
                self._服务端进程 = self._popen_factory(
                    启动命令,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=self._adb环境,
                )
            except OSError as 异常:
                raise Scrcpy错误(f"启动 scrcpy-server 进程失败：{异常}") from 异常

            _注册活跃会话(self)
            self._等待控制通道就绪()
            return self
        except Exception:
            # 启动失败时不再信任缓存（手机端 jar 可能已被清理），下次重新校验/推送。
            with _已部署设备锁:
                _已部署设备.discard(self._部署键())
            self.关闭()
            raise

    def _读取进程退出输出(self) -> str:
        进程 = self._服务端进程
        if 进程 is None:
            return ""
        输出段: list[str] = []
        for 名称 in ("stderr", "stdout"):
            流 = getattr(进程, 名称, None)
            if 流 is None:
                continue
            try:
                数据 = 流.read()
                if isinstance(数据, bytes):
                    文本 = 数据.decode("utf-8", errors="replace").strip()
                else:
                    文本 = str(数据 or "").strip()
                if 文本:
                    输出段.append(文本)
            except Exception:
                pass
        return " | ".join(输出段)[:400]

    def _等待控制通道就绪(self) -> None:
        截止 = time.monotonic() + self._连接超时秒
        最后错误 = ""
        while time.monotonic() < 截止:
            if self._服务端进程 is not None and self._服务端进程.poll() is not None:
                详情 = self._读取进程退出输出()
                raise Scrcpy错误(
                    f"scrcpy-server 提前退出（退出码 {self._服务端进程.returncode}）"
                    + (f"：{详情}" if 详情 else "")
                )
            套接字 = None
            try:
                剩余 = max(0.2, min(1.0, 截止 - time.monotonic()))
                套接字 = self._socket_factory(("127.0.0.1", self._本地端口), timeout=剩余)
                套接字.settimeout(剩余)
                # scrcpy-server 在 tunnel_forward=true + send_dummy_byte=true 下
                # accept 后立即写入 1 个 0x00 字节用于确认连接真正就绪。
                握手字节 = 套接字.recv(1)
                if len(握手字节) == 1:
                    套接字.settimeout(5.0)
                    self._控制套接字 = 套接字
                    return
                最后错误 = "控制通道已建立但服务端尚未就绪（未收到握手字节）"
                try:
                    套接字.close()
                except Exception:
                    pass
            except OSError as 异常:
                最后错误 = str(异常)
                if 套接字 is not None:
                    try:
                        套接字.close()
                    except Exception:
                        pass
            self._sleep(0.08)

        raise Scrcpy错误(
            f"连接 scrcpy-server 控制通道超时（{self._连接超时秒:.1f}s）"
            + (f"：{最后错误}" if 最后错误 else "")
        )

    def 发送原始消息(self, 数据: bytes) -> None:
        if self._控制套接字 is None:
            raise Scrcpy错误("scrcpy 控制通道尚未连接。")
        try:
            self._控制套接字.sendall(数据)
        except OSError as 异常:
            raise Scrcpy错误(f"发送 scrcpy 控制消息失败：{异常}") from 异常

    def 双指捏合拉远(
        self,
        屏幕宽度: int,
        屏幕高度: int,
        *,
        次数: int = 1,
        间隔毫秒: int = 180,
        步数: int = 10,
        前置检查: Callable[[], None] | None = None,
    ) -> bool:
        次数 = max(1, min(5, int(次数)))
        间隔秒 = max(0.05, min(1.0, float(间隔毫秒) / 1000.0))
        事件序列 = 生成双指捏合事件序列(屏幕宽度, 屏幕高度, 步数=步数)

        for 序号 in range(次数):
            if callable(前置检查):
                前置检查()
            已按下 = False
            try:
                for 报文, 延迟 in 事件序列:
                    已按下 = True
                    self.发送原始消息(报文)
                    if 延迟 > 0:
                        self._sleep(延迟)
            except BaseException:
                if 已按下:
                    # 手势中途失败时发 ACTION_CANCEL 让游戏丢弃整次手势，
                    # 不补发 UP，避免手指残留按下或被当成一次点击。
                    try:
                        self.发送原始消息(
                            编码触控事件(ACTION_CANCEL, 0, 0, 0, 屏幕宽度, 屏幕高度)
                        )
                    except Exception:
                        pass
                raise
            if 序号 + 1 < 次数:
                self._sleep(间隔秒)
        # 给服务端留出处理最后 UP 报文的时间，再由调用方关闭通道/终止进程。
        self._sleep(0.15)
        return True

    def 关闭(self) -> None:
        if self._已关闭:
            return
        self._已关闭 = True
        _注销活跃会话(self)

        套接字 = self._控制套接字
        self._控制套接字 = None
        if 套接字 is not None:
            try:
                套接字.close()
            except Exception:
                pass

        进程 = self._服务端进程
        self._服务端进程 = None
        if 进程 is not None:
            _终止进程(进程)

        if self._转发已建立 and self._本地端口 is not None:
            self._转发已建立 = False
            try:
                self._runner(
                    self._构造ADB命令("forward", "--remove", f"tcp:{self._本地端口}"),
                    capture_output=True,
                    text=True,
                    timeout=5.0,
                    check=False,
                    env=self._adb环境,
                )
            except Exception:
                pass

    def __enter__(self) -> "Scrcpy控制会话":
        return self.启动()

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.关闭()


def 双指拉远视距(
    adb路径: str,
    设备序列号: str,
    屏幕宽度: int,
    屏幕高度: int,
    *,
    次数: int = 1,
    间隔毫秒: int = 180,
    步数: int = 10,
    前置检查: Callable[[], None] | None = None,
    adb环境: dict[str, str] | None = None,
    服务端文件: str | Path | None = None,
    校验SHA256: bool = True,
    runner: Callable = subprocess.run,
    popen_factory: Callable = subprocess.Popen,
    socket_factory: Callable = socket.create_connection,
    port_allocator: Callable[[], int] = _分配空闲本地端口,
    sleep_fn: Callable[[float], None] = time.sleep,
    连接超时秒: float = 6.0,
) -> bool:
    """一次性启动 scrcpy-server 纯控制通道完成双指捏合拉远并自动清理。"""
    with Scrcpy控制会话(
        adb路径,
        设备序列号,
        服务端文件=服务端文件,
        校验SHA256=校验SHA256,
        adb环境=adb环境,
        runner=runner,
        popen_factory=popen_factory,
        socket_factory=socket_factory,
        port_allocator=port_allocator,
        sleep_fn=sleep_fn,
        连接超时秒=连接超时秒,
    ) as 会话:
        return 会话.双指捏合拉远(
            屏幕宽度,
            屏幕高度,
            次数=次数,
            间隔毫秒=间隔毫秒,
            步数=步数,
            前置检查=前置检查,
        )
