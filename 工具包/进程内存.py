"""看一个进程实际占多少内存（macOS）。

「占用」用的是系统自己记的 phys_footprint：压缩掉、换到硬盘上的也算，跟「活动监视器」里那一列一样。
只看常驻内存（RSS）会被换出去的骗过去：12/23 模拟器 RSS 2.3 GB，实际占了 8.1 GB。
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys


class _用量(ctypes.Structure):
    _fields_ = [("uuid", ctypes.c_uint8 * 16)] + [(名, ctypes.c_uint64) for 名 in (
        "user", "system", "idle", "intr", "pageins", "wired", "resident", "footprint", "start", "exit")]


def 看(进程号: int | None = None) -> tuple[float, float] | None:
    """返回（常驻 MB，占用 MB）；看不了就是 None。"""
    if sys.platform != "darwin":
        return None
    try:
        函 = ctypes.CDLL(None).proc_pid_rusage
        函.argtypes, 函.restype = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p], ctypes.c_int
        量 = _用量()
        if 函(int(进程号 or os.getpid()), 0, ctypes.byref(量)) != 0:
            return None
        return 量.resident / 1048576, 量.footprint / 1048576
    except (OSError, AttributeError, ValueError):
        return None


def 找进程(程序名: str) -> int | None:
    """正好叫这个名字的进程；没有、有好几个、查不出来都是 None。"""
    if sys.platform != "darwin":
        return None
    try:
        号们 = subprocess.run(["/usr/bin/pgrep", "-x", 程序名], capture_output=True, text=True, timeout=5, check=False).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return None
    return int(号们[0]) if len(号们) == 1 else None


def 开了多久秒(进程号: int) -> float | None:
    """这个进程开了多久；查不出来是 None。``ps`` 写成「天-时:分:秒」，前面没有的就不写。"""
    try:
        文 = subprocess.run(["/bin/ps", "-o", "etime=", "-p", str(int(进程号))], capture_output=True, text=True, timeout=5, check=False).stdout.strip()
        天, _, 钟 = 文.rpartition("-")
        秒 = 0
        for 段 in 钟.split(":"):
            秒 = 秒 * 60 + int(段)
        return float(int(天 or 0) * 86400 + 秒)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def 电脑内存MB() -> float:
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1048576
    except (OSError, ValueError, AttributeError):
        return 0.0
