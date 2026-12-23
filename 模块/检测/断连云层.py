"""游戏悄悄断了连接时的画面：整屏一片暗云，正中只有一个橙色的信号圈，没有按钮、也不弹窗。

2026-12-23 20:33：夜世界匹配转了 200 秒，点「取消」后停在这里不动；网络是好的，切出去再切回来就好了。
"""
from __future__ import annotations

import cv2
import numpy as np


def 是断连云层(图像) -> bool:
    """正中有橙色信号圈，别处全是暗淡、没有边界的云。"""
    if not isinstance(图像, np.ndarray) or 图像.ndim != 3:
        return False
    if 图像.shape[:2] != (600, 800):
        图像 = cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA)
    灰 = cv2.cvtColor(图像, cv2.COLOR_BGR2GRAY)
    外 = np.ones(灰.shape, bool)
    外[205:330, 340:460] = False
    云 = 灰[外]
    if not 15 <= float(云.mean()) <= 130 or float(云.std()) > 12 or float(np.percentile(云, 99.9)) - float(np.percentile(云, 0.1)) > 70:
        return False
    中 = cv2.cvtColor(图像[225:312, 358:442], cv2.COLOR_BGR2HSV)
    橙 = (中[:, :, 0] >= 6) & (中[:, :, 0] <= 24) & (中[:, :, 1] >= 110) & (中[:, :, 2] >= 45)
    return 0.01 <= float(橙.mean()) <= 0.35


__all__ = ["是断连云层"]
