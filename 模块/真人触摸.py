"""有人在模拟器上动手，程序就先停下让开；停手一会儿再接着跑。

2026-12-23 19:46：用户正在模拟器里增援部落，程序同时在点，两边抢着点。安卓里真人的触摸会从触摸屏设备
（``/dev/input/eventN``）出来，``input tap`` 不经过它；只有双指捏合（``sendevent``）经过。
所以：触摸屏有动静、又不是程序自己刚做的动作，就是真人。换了别的模拟器，程序自己的点击也从触摸屏
出来的话，因为紧跟着自己的动作，也不会被当成真人。只读，不往设备写任何东西。
"""
from __future__ import annotations

import re
import subprocess
import threading
import time

from 工具包.异常记录 import 记录当前异常

停手多久才接着跑 = 120.0
自己动作后缓冲秒 = 1.5
断开后隔多久再连 = 15.0
最多连着失败 = 5
_设备头 = re.compile(r"^add device \d+: (\S+)", re.M)


def 找触摸屏(列表: str | bytes) -> str | None:
    """``getevent -p`` 的输出里，哪个设备是触摸屏（报多点触控 X 坐标 0035 的取值范围）。"""
    if isinstance(列表, bytes):                              # 设备返回的就是字节（rc373 当文字认，监听一次都没起来）
        列表 = 列表.decode("utf-8", errors="replace")
    段们 = _设备头.split(列表 or "")[1:]
    for 路径, 段 in zip(段们[::2], 段们[1::2]):
        if re.fullmatch(r"/dev/input/event\d+", 路径) and re.search(r"\b0035\s*: value \d+, min \d+, max [1-9]\d*", 段):
            return 路径
    return None


# 手机那头守着我们的 stdin：程序一退出（被强杀也算）它就自己结束。以前用 exec-out，每重开一次挂机就留下一个没人管的
# adb，12/25 攒了 16 个。反过来，念触摸的 cat 自己断了（触摸屏换了编号），就把守 stdin 的那个也收掉，这边才知道要重连。
守着念 = "(cat {0}; sleep 1; pkill -P $$ cat) & B=$!; cat >/dev/null 2>&1; pkill -P $B; kill $B"


class 真人触摸监听:
    """``让开``/``接着跑``：什么时候叫由这里定；``忙``：战斗中返回 True，这时不打断。"""

    def __init__(self, 设备, 让开, 接着跑, 忙, *, 停止事件=None, 停手秒: float = 停手多久才接着跑, 时钟=time.monotonic, 开进程=subprocess.Popen):
        self.设备, self.让开, self.接着跑, self.忙 = 设备, 让开, 接着跑, 忙
        self.停手秒, self.时钟, self.开进程 = float(停手秒), 时钟, 开进程
        self.最后真人 = 0.0
        self.让着 = False
        self._停 = threading.Event()
        self._机器人停了 = 停止事件 if 停止事件 is not None else threading.Event()
        self._进程 = None

    # ------------------------------------------------------------ 判断
    def 有动静(self) -> None:
        此 = self.时钟()
        起, 止 = getattr(self.设备, "自己动作起止", (0.0, 0.0))
        if 起 and (止 < 起 or 此 <= 止 + 自己动作后缓冲秒):          # 止 < 起：动作还没做完
            return
        self.最后真人 = 此

    def 多久没人碰(self) -> float | None:
        """离上次真人碰屏幕过了几秒；从没碰过是无穷大。没在听（认不出触摸屏、断开了）返回 None，不能当成没人。"""
        进程 = self._进程
        if 进程 is None or 进程.poll() is not None:
            return None
        return self.时钟() - self.最后真人 if self.最后真人 else float("inf")

    def 看一眼(self) -> None:
        此 = self.时钟()
        if not self.最后真人:
            return
        安静 = 此 - self.最后真人
        if self.让着:
            if 安静 >= self.停手秒:
                self.让着, self.最后真人 = False, 0.0
                self.接着跑()
        elif 安静 < self.停手秒 and not self.忙():
            self.让着 = self.让开() is not False

    # ------------------------------------------------------------ 线程
    def 开始(self) -> None:
        for 做 in (self._听, self._守):
            threading.Thread(target=做, name=f"真人触摸{做.__name__}", daemon=True).start()

    def 停止(self) -> None:
        self._停.set()
        进程, self._进程 = self._进程, None
        if 进程 is not None:
            try:
                进程.kill()
            except OSError:
                记录当前异常()

    def _守(self) -> None:
        while not self._停.wait(0.5) and not self._机器人停了.is_set():
            try:
                self.看一眼()
            except Exception:
                记录当前异常()
        self.停止()

    def _听(self) -> None:
        失败 = 0
        while not self._停.is_set() and 失败 < 最多连着失败:
            try:
                路径 = 找触摸屏(self.设备.执行(["shell", "getevent -p"], timeout=8))
                if 路径 is None:
                    return                                   # 认不出触摸屏就不管，照旧跑
                命令 = self.设备.构造设备命令(self.设备.adb路径, self.设备.设备序列号, ["shell", "-T", 守着念.format(路径)])
                if self._停.is_set():
                    return                                   # 认触摸屏那几秒里已经叫停：别再开一个没人收的
                self._进程 = 进程 = self.开进程(命令, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                          env=self.设备._ADB子进程环境(), **({"creationflags": 0x08000000} if hasattr(subprocess, "STARTUPINFO") else {}))
                起 = self.时钟()
                try:
                    while not self._停.is_set() and 进程.stdout.read1(4096):
                        self.有动静()
                finally:
                    进程.kill()                               # 停在开进程和读之间也要收掉
                失败 = 0 if self.时钟() - 起 > 60 else 失败 + 1
            except Exception:
                记录当前异常()
                失败 += 1
            self._停.wait(断开后隔多久再连)


__all__ = ["停手多久才接着跑", "找触摸屏", "真人触摸监听"]
