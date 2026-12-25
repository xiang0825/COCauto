"""模拟器开久了会卡死、越占越多内存：挂机时看着，到点了或太大了就在两场之间正常退出、重新打开一次（macOS 的 BlueStacks）。

用户 12/25：「游戏运行太久会死机」「设定程序跑了多久就关掉模拟器再重新开过」；后来又说「不要那么快关掉，通常一天死机一次，
超过 24 小时就重开一下」，所以默认 24 小时，在设置里改；
已经卡死的（画面一动不动、连不上）不等到点，正常退不掉就强行结束再开。

12/23 量过：每截一次图，BlueStacks 就漏一块 16 KB 的线程栈，挂机一天约 1.6 GB；开了 40 小时占 8.1 GB，
重开以后 3.3 GB。漏的是它自己，我们改不了，只能重开。退出用它自带的 ``--cmd quit``（跟手动关窗口一样），
没卡死时退不掉就算了，不强关；退出 5 秒、开到能连上约 20 秒。
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from typing import Callable

from 工具包 import 崩溃看护, 进程内存
from 工具包.异常记录 import 记录当前异常

程序 = "/Applications/BlueStacks.app/Contents/MacOS/BlueStacks"
占内存几成, 至少占MB = 0.55, 6656.0      # 小内存的电脑刚开就占四五 GB，别没完没了地重开
至少隔秒 = 12 * 3600.0
画面不动几秒算死机 = 120.0         # 正常的画面每一张都不一样（12/25 连拍 8 张）
连不上几秒算死机 = 120.0


def 占多少MB(adb路径: object) -> float | None:
    """正在用的模拟器占多少；不是 macOS 的 BlueStacks、查不到都是 None。"""
    if sys.platform != "darwin" or not str(adb路径 or "").startswith("/Applications/BlueStacks.app/"):
        return None
    量 = 进程内存.看(号) if (号 := 进程内存.找进程("BlueStacks")) else None
    return 量[1] if 量 else None


def 太大了(adb路径: object) -> float | None:
    """占的超过这台电脑内存的 55%（至少 6.5 GB）就返回 MB 数。"""
    占, 总 = 占多少MB(adb路径), 进程内存.电脑内存MB()
    return 占 if 占 is not None and 总 > 0 and 占 >= max(总 * 占内存几成, 至少占MB) else None


def 开了多久秒(adb路径: object) -> float | None:
    """正在用的模拟器开了多久；不是 macOS 的 BlueStacks、查不到都是 None。"""
    if sys.platform != "darwin" or not str(adb路径 or "").startswith("/Applications/BlueStacks.app/"):
        return None
    号 = 进程内存.找进程("BlueStacks")
    return 进程内存.开了多久秒(号) if 号 else None


def 强行结束(睡: Callable[[float], object] = time.sleep) -> bool:
    """卡死了、正常退不掉才用：只结束 BlueStacks 这一个进程，先好好叫它停，十秒没停再硬停。"""
    号 = 进程内存.找进程("BlueStacks") if sys.platform == "darwin" else None
    if not 号:
        return not 崩溃看护.模拟器在跑()
    for 信号 in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.kill(号, 信号)
        except ProcessLookupError:
            return True
        except OSError:
            记录当前异常()
            return False
        for _ in range(10):
            睡(1.0)
            if not 崩溃看护.模拟器在跑():
                return True
    return False


def 正常退出(等秒: float = 60.0, 睡: Callable[[float], object] = time.sleep) -> bool:
    try:
        subprocess.run([程序, "--cmd", "quit"], capture_output=True, timeout=30, check=False, env=崩溃看护.干净环境())
    except (OSError, subprocess.SubprocessError):
        记录当前异常()
    止 = time.monotonic() + 等秒
    while time.monotonic() < 止:
        if not 崩溃看护.模拟器在跑():
            return True
        睡(1.0)
    return False


def 打开并等连上(执行: Callable[[list[str]], object], 停了: Callable[[], bool], 等秒: float = 240.0,
            睡: Callable[[float], object] = time.sleep) -> bool:
    """``执行`` 是设备的 adb 命令；安卓报开机完成、前台有画面才算连上。

    刚退出就打开，系统会把这一次吞掉、命令还照样报成功（12/23 实测），所以没看到它在跑就再开。
    停了挂机也先把它打开，不能退掉就不管。
    """
    止 = time.monotonic() + 等秒
    睡(2.0)
    while time.monotonic() < 止:
        if not 崩溃看护.模拟器在跑():
            崩溃看护.打开模拟器()
            睡(5.0)
            continue
        if 停了():
            return False
        try:
            出 = 执行(["shell", "getprop sys.boot_completed; dumpsys window | grep -m1 mCurrentFocus"])
            文 = 出.decode("utf-8", errors="replace") if isinstance(出, bytes) else str(出 or "")
            if 文.split()[:1] == ["1"] and "/" in 文:
                return True
        except Exception:      # noqa: BLE001 还没开好，连不上是正常的
            pass
        睡(4.0)
    return False
