"""在主世界对手基地里找大本营（800×600、已拉到最远视距）。

2026-12-12 用 59 个对手基地验证：55 个认对、0 个认错；没认出的 4 个是大本营在
画面外或被兵栏盖住。真大本营 ≥0.57，同一画面其他位置 ≤0.50。模板只覆盖高本的
5 种外观，低本对手会返回 None。
"""
from __future__ import annotations

import cv2
import numpy as np

from 模块.检测.防空识别 import _加载模板, _得分图

识别阈值 = 0.55
最低对比度 = 32.0      # 云层、结算遮罩 ≤24，真大本营 ≥39
模板宽, 模板高 = 52, 64


def 查找大本营(图像: np.ndarray, 模板目录, 基地顶点=None) -> tuple[int, int, float] | None:
    """返回 (底座中心x, 底座中心y, 分数)；认不出返回 None。"""
    if not isinstance(图像, np.ndarray) or 图像.shape != (600, 800, 3):
        return None
    模板组 = _加载模板(str(模板目录), 模板高, 模板宽)
    if not 模板组:
        return None
    得分 = _得分图(图像[:520], 模板组).copy()
    多边形 = np.array(基地顶点, dtype=np.int32) if 基地顶点 is not None else None
    for _ in range(10):
        _, 分, _, (左, 上) = cv2.minMaxLoc(得分)
        if 分 < 识别阈值:
            return None
        点 = (左 + 模板宽 // 2, 上 + 46)
        对比度 = float(图像[上:上 + 模板高, 左:左 + 模板宽].mean(axis=2).std())
        if 对比度 >= 最低对比度 and (
            多边形 is None or cv2.pointPolygonTest(多边形, 点, True) >= -15
        ):
            return 点[0], 点[1], round(float(分), 2)
        得分[max(0, 上 - 20):上 + 20, max(0, 左 - 20):左 + 20] = -1
    return None
