"""认部落都城（地图和城区）：右上角那个紫色六边形的都城金币，别的画面都没有。

都城左上角也是红徽章，以前被当成夜世界主页；左下的「回营」又让它被当成战斗结算、锁住点击。
12/23 量过：都城画面 0.79~1.0，617 张别的画面最高 0.39。
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

线 = 0.65


@lru_cache(maxsize=1)
def _图标():
    文件 = Path(__file__).resolve().parents[2] / "资源" / "日常" / "都城模板" / "余额图标.png"
    try:
        return cv2.imdecode(np.fromfile(str(文件), np.uint8), cv2.IMREAD_COLOR)
    except OSError:
        return None


def 都城分数(图像) -> float:
    模板 = _图标()
    if 模板 is None or getattr(图像, "shape", ())[:2] != (600, 800) or 图像.ndim != 3:
        return 0.0
    return float(cv2.matchTemplate(图像[0:68, 680:800], 模板, cv2.TM_CCOEFF_NORMED).max())


def 在都城(图像) -> bool:
    return 都城分数(图像) >= 线
