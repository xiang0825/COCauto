"""认窗口右上角那个红底白「×」的字形。

以前只看「右上有块红色、里面有几个白点」，地图上的红屋顶、墓碑也会算进去：12/23 04:50 人在主页，
程序把建筑当成活动弹窗的 ×，点了两下，去夜世界那一轮白费。
12/23 量过 156 张：真的 × 0.92 以上，认错的最高 0.58。
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

线 = 0.75
_半径 = 30
_倍数 = (0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.35)
_横向 = (1.0, 1.33)          # 16:9 屏缩成 800×600 是扁瘦的；模拟器本来就开 4:3 的没压过，宽三分之一


@lru_cache(maxsize=1)
def _模板们():
    文件 = Path(__file__).resolve().parents[2] / "资源" / "日常" / "关闭X.png"
    try:
        图 = cv2.imdecode(np.fromfile(str(文件), np.uint8), cv2.IMREAD_COLOR)
    except OSError:
        return ()
    return () if 图 is None else tuple(cv2.resize(图, None, fx=倍 * 横, fy=倍) for 横 in _横向 for 倍 in _倍数)


def 关闭X分数(图像, 中心x: float, 中心y: float) -> float:
    """图像不限分辨率，中心是图像自己的坐标；模板读不到时返回 1（宁可照旧，不要关不掉窗）。"""
    模板们 = _模板们()
    if not 模板们:
        return 1.0
    高, 宽 = 图像.shape[:2]
    横, 竖 = 宽 / 800, 高 / 600
    块 = 图像[max(0, int(中心y - _半径 * 竖)):int(中心y + _半径 * 竖),
              max(0, int(中心x - _半径 * 横)):int(中心x + _半径 * 横)]
    if 块.size == 0:
        return 0.0
    if (高, 宽) != (600, 800):
        块 = cv2.resize(块, None, fx=1 / 横, fy=1 / 竖, interpolation=cv2.INTER_AREA)
    分 = [
        float(cv2.matchTemplate(块, 模, cv2.TM_CCOEFF_NORMED).max())
        for 模 in 模板们 if 模.shape[0] <= 块.shape[0] and 模.shape[1] <= 块.shape[1]
    ]
    return max(分, default=0.0)


def 像关闭X(图像, 中心x: float, 中心y: float) -> bool:
    return 关闭X分数(图像, 中心x, 中心y) >= 线
