"""电脑慢的时候说出来：截一张图要多久、是哪个程序占着。只看，不关任何程序。

12/22 下午 LM Studio 里闲着的模型占了 6 GB，内存不够、截一张图从 0.4 秒变成 1.6 秒，
打一场慢两三倍，还被当成卡死停过一次；界面上完全看不出来。
"""
from __future__ import annotations

import csv
import os
import re
import subprocess
import sys

慢的截图毫秒 = 1000.0
最少样本 = 50
提醒间隔秒 = 3600.0
占内存算多MB = 1200
占处理器算多 = 60.0
# 挂机要用的、系统自己的，提了也不能关。
_不提 = re.compile(r"BlueStacks|HD-Player|BstkSVC|COCauto|kernel_task|WindowServer|^System$|Memory Compression|svchost|dwm\.exe|llama-server|^top$", re.I)


def 看一下(快照: dict) -> str:
    """快照是性能计数器给的；不慢返回空字符串。会跑系统命令，约 2 秒，别在界面线程里用。"""
    截图 = (快照 or {}).get("截图") or {}
    毫秒 = float(截图.get("平均ms") or 0)
    if 毫秒 < 慢的截图毫秒 or int(截图.get("窗口") or 0) < 最少样本:
        return ""
    内存紧, 程序们 = _主机情况()
    头 = f"电脑现在很慢，截一张图要 {毫秒 / 1000:.1f} 秒（平时约 0.4 秒），打一场会慢两三倍"
    if 内存紧:
        大的 = sorted(((兆, 名) for 名, (_, 兆) in 程序们.items() if 兆 >= 占内存算多MB), reverse=True)[:3]
        谁 = "、".join(f"{名} {兆 / 1024:.1f} GB" for 兆, 名 in 大的)
        return f"{头}。内存不够用" + (f"，占得最多的是：{谁}。用不到的可以关掉" if 谁 else "，可以关掉一些用不到的程序")
    忙的 = sorted(((比, 名) for 名, (比, _) in 程序们.items() if 比 >= 占处理器算多), reverse=True)[:3]
    谁 = "、".join(f"{名}" for _, 名 in 忙的)
    return f"{头}。" + (f"现在最忙的是：{谁}" if 谁 else "可能是别的程序正在忙")


def _跑(命令: list[str], 秒: float = 8.0) -> str:
    多 = {"creationflags": 0x08000000} if os.name == "nt" else {}      # Windows 不弹黑窗
    果 = subprocess.run(命令, capture_output=True, text=True, timeout=秒, check=False, errors="replace", **多)
    return 果.stdout or ""


def _主机情况() -> tuple[bool, dict[str, tuple[float, float]]]:
    """返回 (内存是不是紧, {程序名: (处理器%, 内存MB)})；读不到就当不紧、没有名单。"""
    try:
        if sys.platform == "darwin":
            紧 = int(_跑(["sysctl", "-n", "kern.memorystatus_vm_pressure_level"]).strip() or 1) >= 2
            行们 = 解析top(_跑(["top", "-l", "2", "-n", "40", "-o", "mem", "-stats", "pid,cpu,mem,command"]))
            路径 = dict(re.findall(r"^\s*(\d+)\s+(.+?)\s*$", _跑(["ps", "-axo", "pid=,comm="]), re.M))
            return 紧, _合起来((程序名(路径.get(号, ""), 名), 比, 兆) for 号, 比, 兆, 名 in 行们)
        if os.name == "nt":
            from 模块.ADB设备操作类 import ADB设备操作类

            紧 = int((ADB设备操作类._获取主机内存状态() or {}).get("内存负载") or 0) >= 88
            return 紧, _合起来(解析tasklist(_跑(["tasklist", "/FO", "CSV", "/NH"])))
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return False, {}


def 解析top(文: str) -> list[tuple[str, float, float, str]]:
    """只看最后一次采样（第一次的处理器占用不准）。"""
    结果 = []
    for 行 in 文.rsplit("%CPU", 1)[-1].splitlines():
        中 = re.match(r"\s*(\d+)\*?\s+([\d.]+)\s+([\d.]+)([BKMG])[+-]?\s+(.+?)\s*$", 行)
        if 中:
            兆 = float(中[3]) * {"B": 1e-6, "K": 1 / 1024, "M": 1.0, "G": 1024.0}[中[4]]
            结果.append((中[1], float(中[2]), 兆, 中[5]))
    return 结果


def 解析tasklist(文: str):
    for 行 in csv.reader(文.splitlines()):
        if len(行) >= 5 and (数 := re.sub(r"\D", "", 行[4])):
            yield re.sub(r"\.exe$", "", 行[0], flags=re.I), 0.0, int(数) / 1024


def 程序名(路径: str, 短名: str) -> str:
    """同一个 App 的几个进程算一起；LM Studio 装着模型的那个进程只叫 node，要看路径。"""
    if "/.lmstudio/" in 路径:
        return "LM Studio"
    中 = re.search(r"/([^/]+)\.app/", 路径)
    return 中[1] if 中 else 短名


def _合起来(项们) -> dict[str, tuple[float, float]]:
    表: dict[str, tuple[float, float]] = {}
    for 名, 比, 兆 in 项们:
        if not _不提.search(名):
            旧 = 表.get(名, (0.0, 0.0))
            表[名] = (旧[0] + 比, 旧[1] + 兆)
    return 表
