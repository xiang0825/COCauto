"""只读采集游戏页面截图：人工翻页面，脚本只截图，绝不点击。

用法：先停 COCauto，然后 python scripts/采集功能页面.py [分钟，默认 10]
画面停稳且和已存的都不同才存一张，存到用户数据目录（可能有玩家名，不进仓库）。
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ADB = os.environ.get("COC_ADB", "/Applications/BlueStacks.app/Contents/MacOS/hd-adb")
设备 = os.environ.get("COC_DEVICE", "emulator-5554")
间隔秒 = 1.2
停稳差异 = 4.0      # 相邻两帧平均灰度差，小于它算停稳（容许雪花、小动画）
新页面差异 = 9.0


def 指纹(图) -> np.ndarray:
    return cv2.resize(cv2.cvtColor(图, cv2.COLOR_BGR2GRAY), (64, 36), interpolation=cv2.INTER_AREA).astype(np.float32)


def 差异(甲, 乙) -> float:
    return float(np.abs(甲 - 乙).mean())


class 页面筛选:
    """连续两帧停稳、且和已存页面都不同，才返回 True。"""

    def __init__(self):
        self.上一帧 = None
        self.已存: list[np.ndarray] = []

    def 要保存(self, 图) -> bool:
        现在, 上次 = 指纹(图), self.上一帧
        self.上一帧 = 现在
        if 上次 is None or 差异(现在, 上次) > 停稳差异:
            return False
        if any(差异(现在, 旧) < 新页面差异 for 旧 in self.已存):
            return False
        self.已存.append(现在)
        return True


def 截图():
    环境 = {**os.environ, "ANDROID_ADB_SERVER_PORT": os.environ.get("ANDROID_ADB_SERVER_PORT", "5038")}
    数据 = subprocess.run(
        [ADB, "-s", 设备, "exec-out", "screencap", "-p"], env=环境, capture_output=True, timeout=15, check=True
    ).stdout
    return cv2.imdecode(np.frombuffer(数据, np.uint8), cv2.IMREAD_COLOR)


def COCauto在运行() -> bool:
    return subprocess.run(["pgrep", "-x", "COCauto"], capture_output=True).returncode == 0


def 主程序(分钟: float) -> int:
    if COCauto在运行():
        print("COCauto 还在运行，请先停止并退出，再采集。")
        return 1
    目录 = Path.home() / "Library/Application Support/COCauto/数据集/功能页面" / time.strftime("%Y%m%d_%H%M%S")
    目录.mkdir(parents=True, exist_ok=True)
    print(f"开始采集 {分钟:g} 分钟，每个页面停 3 秒即可。保存到：{目录}\n提前结束按 Ctrl+C。")
    筛选, 截止 = 页面筛选(), time.monotonic() + 分钟 * 60
    try:
        while time.monotonic() < 截止:
            try:
                图 = 截图()
            except (subprocess.SubprocessError, OSError) as 异常:
                print(f"截图失败，继续重试：{异常}")
                图 = None
            if 图 is not None and 筛选.要保存(图):
                文件 = 目录 / f"{len(筛选.已存):03d}_{time.strftime('%H%M%S')}.png"
                cv2.imencode(".png", 图)[1].tofile(str(文件))
                print(f"已存第 {len(筛选.已存)} 张")
            time.sleep(间隔秒)
    except KeyboardInterrupt:
        pass
    print(f"结束，共 {len(筛选.已存)} 张。")
    return 0


if __name__ == "__main__":
    raise SystemExit(主程序(float(sys.argv[1]) if len(sys.argv) > 1 else 10))
