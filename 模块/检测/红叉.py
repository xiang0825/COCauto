"""窗口右上角的红叉。每日领取靠它关窗口，世界识别靠它分辨「盖满全屏的窗口」。"""

from __future__ import annotations

import cv2
import numpy as np


def 找红叉(图像) -> tuple[int, int] | None:
    """右上方的红底白叉方块；多层窗口时取最靠左下的一层（最上面那层）。"""
    if getattr(图像, "shape", ())[:2] != (600, 800):
        return None
    hsv = cv2.cvtColor(图像[15:130, 560:800], cv2.COLOR_BGR2HSV)
    红 = cv2.inRange(hsv, np.array([0, 115, 120], np.uint8), np.array([10, 255, 255], np.uint8)) | cv2.inRange(
        hsv, np.array([168, 115, 120], np.uint8), np.array([180, 255, 255], np.uint8))
    红 = cv2.morphologyEx(红, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    候选 = []
    for 轮廓 in cv2.findContours(红, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, 宽, 高 = cv2.boundingRect(轮廓)
        if not (20 <= 宽 <= 44 and 24 <= 高 <= 52):
            continue
        块 = 图像[15 + y:15 + y + 高, 560 + x:560 + x + 宽]
        白 = float(np.mean(块.min(axis=2) > 200))
        if 0.08 <= 白 <= 0.42:      # 实机 0.11~0.16（护盾商店红叉实测 0.15）
            候选.append((x, 560 + x + 宽 // 2, 15 + y + 高 // 2))
    return min(候选)[1:] if 候选 else None
