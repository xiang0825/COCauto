"""录屏流截图：``screenrecord --output-format=raw-frames`` 持续推送画面，要的时候直接拿最新一张。

Mac 的 BlueStacks（rc394，原尺寸）：12/25 实测每秒 30 张，跟 ``screencap`` 逐点一模一样，从画面出现到拿到手
约 75 毫秒；``screencap`` 一张要 160～300 毫秒，而且每截一次 BlueStacks 就漏一块 16 KB 的内存（一天约 1.6 GB）。
它一次最多录 180 秒，就在模拟器里循环接着录，接的时候最多空 0.09 秒，16 次对照没有错位。

实体手机（缩小一半）：

ELP-NX9（2700×1224，USB）实测：游戏内 ``screencap`` 原始帧 13MB，单次
1.3–2.3 秒，ADB 命令被截图传输拖到平均 1 秒，主世界下兵/闪电严重滞后。
录屏流按原生一半尺寸推送 RGB 原始帧（约 15 帧/秒、最新帧延迟 ~70ms），
期间 ``input`` 命令仍约 150ms；且录屏输出已是 sRGB（不需要 Display P3 转换）。

只读画面，不发送任何输入。手机端脚本持有本进程的 stdin：机器人进程无论正常
退出还是被强杀，stdin 一关闭手机端就结束 screenrecord，adb 客户端随之退出，
不会在手机或电脑上残留录屏进程（实测 kill -9 后两端均无残留）。
"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import atexit
import subprocess
import threading
import time
import weakref

import numpy as np

_活跃流: "weakref.WeakSet[录屏流截图器]" = weakref.WeakSet()
_atexit已注册 = False
_注册锁 = threading.Lock()


class 录屏流错误(RuntimeError):
    """录屏流不可用（未启动、已退出、帧超时或画面无效）。"""


class 画面没动(录屏流错误):
    """流还开着，但好一阵没有新画面：可能真的静止，也可能卡住了。"""


闲着停了 = "一阵子没人要图，先停掉"


def _清理全部() -> None:
    for 流 in list(_活跃流):
        try:
            流.关闭()
        except Exception:
            pass


def 计算流尺寸(原生宽: int, 原生高: int, 缩放: float = 0.5) -> tuple[int, int]:
    """缩小后的录屏尺寸（偶数，至少 2）。"""
    宽 = max(2, int(原生宽 * 缩放) // 2 * 2)
    高 = max(2, int(原生高 * 缩放) // 2 * 2)
    return 宽, 高


def 帧像侧边黑带(帧: np.ndarray) -> bool:
    """横屏录屏画布里出现竖屏内容（锁屏/桌面）时两侧是纯黑带。"""
    if 帧 is None or 帧.ndim != 3 or 帧.size == 0:
        return True
    宽 = 帧.shape[1]
    带 = max(1, int(宽 * 0.18))
    左, 右 = 帧[:, :带], 帧[:, -带:]
    中 = 帧[:, 宽 // 2 - 带 // 2: 宽 // 2 + 带 // 2]
    return float(左.max()) <= 6 and float(右.max()) <= 6 and float(中.mean()) > 12


class 录屏流截图器:
    """后台线程持续读取 raw-frames，``截图()`` 返回调用之后到达的最新帧。"""

    def __init__(
        self,
        命令前缀: list[str],
        原生宽: int,
        原生高: int,
        *,
        环境: dict | None = None,
        缩放: float = 0.5,
        每段秒: int = 0,
        闲置秒: float = 0.0,
        popen=subprocess.Popen,
    ):
        """``每段秒``：这台一次最多录这么久，录完马上接着录；0＝不限时。``闲置秒``：这么久没人要图就自己停，0＝不停。"""
        self.命令前缀 = list(命令前缀)
        self.原生宽, self.原生高 = int(原生宽), int(原生高)
        self.流宽, self.流高 = 计算流尺寸(self.原生宽, self.原生高, 缩放)
        self._帧字节 = self.流宽 * self.流高 * 3
        self._环境 = 环境
        self._popen = popen
        self._进程: subprocess.Popen | None = None
        self._线程: threading.Thread | None = None
        self._锁 = threading.Condition()
        self._最新帧: bytes | None = None
        self._最新到达 = 0.0
        self._帧计数 = 0
        self._已关闭 = False
        self._退出原因 = ""
        self.每段秒, self.闲置秒 = int(每段秒), float(闲置秒)
        self._上次要图 = time.monotonic()

    # ---- 生命周期 ----
    def 构造命令(self) -> list[str]:
        录屏 = f"screenrecord --output-format=raw-frames --size {self.流宽}x{self.流高} --time-limit {self.每段秒} -"
        if self.每段秒:
            return self.命令前缀 + [
                "shell",
                "-T",
                f"(while true; do {录屏} || exit 1; done) & P=$!; cat >/dev/null; "
                "kill $P 2>/dev/null; pkill -INT screenrecord; wait",
            ]
        # shell -T（无 PTY）输出二进制安全；cat 等到电脑端 stdin 关闭再结束录屏。
        return self.命令前缀 + [
            "shell",
            "-T",
            f"{录屏} & P=$!; cat >/dev/null; kill -INT $P 2>/dev/null; wait",
        ]

    def 启动(self, 首帧超时秒: float = 4.0) -> "录屏流截图器":
        global _atexit已注册
        if self._已关闭:
            raise 录屏流错误("录屏流已关闭")
        try:
            self._进程 = self._popen(
                self.构造命令(),
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.PIPE,
                env=self._环境,
                bufsize=0,
            )
        except OSError as 异常:
            raise 录屏流错误(f"无法启动录屏流：{异常}") from 异常
        with _注册锁:
            _活跃流.add(self)
            if not _atexit已注册:
                atexit.register(_清理全部)
                _atexit已注册 = True
        self._线程 = threading.Thread(target=self._读取循环, name="实体手机录屏流", daemon=True)
        self._线程.start()
        with self._锁:
            if not self._锁.wait_for(lambda: self._帧计数 > 0 or not self.存活, timeout=首帧超时秒):
                self.关闭()
                raise 录屏流错误(f"录屏流 {首帧超时秒:.0f} 秒内没有首帧")
        if self._帧计数 == 0:
            原因 = self._退出原因 or "进程退出"
            self.关闭()
            raise 录屏流错误(f"录屏流未产出画面：{原因}")
        return self

    @property
    def 存活(self) -> bool:
        return (
            not self._已关闭
            and self._进程 is not None
            and self._进程.poll() is None
            and not self._退出原因
        )

    def _读取循环(self) -> None:
        进程 = self._进程
        输出 = getattr(进程, "stdout", None)
        缓冲 = bytearray(self._帧字节)
        视图 = memoryview(缓冲)
        try:
            while not self._已关闭 and 输出 is not None:
                已读 = 0
                while 已读 < self._帧字节:
                    n = 输出.readinto(视图[已读:])
                    if not n:
                        self._退出原因 = self._退出原因 or "录屏输出结束"
                        return
                    已读 += n
                if self.闲置秒 and time.monotonic() - self._上次要图 > self.闲置秒:
                    self._退出原因 = 闲着停了
                    self.关闭()                    # 模拟器里那头也停掉，不白耗电
                    return
                with self._锁:
                    self._最新帧 = bytes(缓冲)
                    self._最新到达 = time.monotonic()
                    self._帧计数 += 1
                    self._锁.notify_all()
        except Exception as 异常:  # pragma: no cover - 管道异常
            记录当前异常()
            self._退出原因 = f"读取失败：{异常}"
        finally:
            with self._锁:
                self._锁.notify_all()

    def 关闭(self) -> None:
        if self._已关闭:
            return
        self._已关闭 = True
        进程 = self._进程
        输入 = getattr(进程, "stdin", None)
        if 输入 is not None:
            try:
                输入.close()  # 手机端 cat 收到 EOF → 结束 screenrecord
            except Exception:
                pass
        if 进程 is not None and 进程.poll() is None:
            try:
                进程.wait(timeout=1.5)
            except Exception:
                pass
        if 进程 is not None and 进程.poll() is None:
            try:
                进程.terminate()
                进程.wait(timeout=1.5)
            except Exception:
                try:
                    进程.kill()
                except Exception:
                    pass
        # adb exec-out 结束后手机端 screenrecord 可能残留，显式结束（只结束 screenrecord）。
        try:
            subprocess.run(
                self.命令前缀 + ["shell", "pkill -INT screenrecord"],
                capture_output=True,
                timeout=5,
                env=self._环境,
            )
        except Exception:
            pass
        with self._锁:
            self._锁.notify_all()
        _活跃流.discard(self)

    # ---- 取帧 ----
    def 截图(self, *, 新鲜秒: float = 0.07, 最长等待秒: float = 0.35, 最久没动秒: float = 0.0) -> np.ndarray:
        """返回原生尺寸 BGR 帧（sRGB）。

        优先等一帧在调用后 ``新鲜秒`` 才到达的画面（即调用之后才采集）；画面静止
        时 screenrecord 不推新帧，等满 ``最长等待秒`` 后返回最新帧（画面未变）。
        ``最久没动秒``：这么久没来新帧就抛 ``画面没动``，让调用方截一张真的来对。
        """
        import cv2

        if not self.存活:
            raise 录屏流错误(self._退出原因 or "录屏流未运行")
        self._上次要图 = time.monotonic()
        截止 = self._上次要图 + 新鲜秒
        with self._锁:
            self._锁.wait_for(
                lambda: self._最新到达 >= 截止 or not self.存活,
                timeout=max(新鲜秒, 最长等待秒),
            )
            数据, 到达 = self._最新帧, self._最新到达
        if 最久没动秒 and self.存活 and time.monotonic() - 到达 > 最久没动秒:
            raise 画面没动(f"{time.monotonic() - 到达:.0f} 秒没有新画面")
        if not self.存活:
            raise 录屏流错误(self._退出原因 or "录屏流已退出")
        if 数据 is None:
            raise 录屏流错误("录屏流尚无画面")
        帧 = np.frombuffer(数据, dtype=np.uint8).reshape(self.流高, self.流宽, 3)
        if 帧像侧边黑带(帧):
            raise 录屏流错误("录屏画面两侧为黑带（可能是竖屏锁屏/桌面），改用 screencap")
        帧 = cv2.cvtColor(帧, cv2.COLOR_RGB2BGR)
        if (self.流宽, self.流高) == (self.原生宽, self.原生高):
            return 帧
        return cv2.resize(帧, (self.原生宽, self.原生高), interpolation=cv2.INTER_LINEAR)
