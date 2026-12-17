"""800×600 对手基地。按屋顶和正门定位，等级只供离线评估。"""
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np


@lru_cache(maxsize=4)
def _模板(目录):
    结果 = []
    for 文件 in sorted((Path(目录) / "分级").glob("*.png")):
        if not 文件.stem.isdecimal():
            continue
        图 = cv2.imdecode(np.fromfile(文件, np.uint8), cv2.IMREAD_COLOR)
        if 图 is not None and 图.shape == (42, 36, 3):
            结果.append((int(文件.stem), 图, cv2.resize(图, (18, 21), interpolation=cv2.INTER_AREA)))
    return 结果


def 匹配外观(图像, 模板目录, 多边形=None):
    if not isinstance(图像, np.ndarray) or 图像.shape != (600, 800, 3) or 图像.dtype != np.uint8:
        return None
    小图 = cv2.resize(图像[:500], (400, 250), interpolation=cv2.INTER_AREA)
    候选 = []
    for 本, 模板, 小模板 in _模板(str(模板目录)):
        分布 = cv2.matchTemplate(小图, 小模板, cv2.TM_CCOEFF_NORMED)
        _, 粗分, _, (x, y) = cv2.minMaxLoc(分布)
        if 粗分 < 0.48:
            continue
        分布[max(0,y-14):y+15, max(0,x-14):x+15] = -1
        if 粗分 - cv2.minMaxLoc(分布)[1] < 0.08:
            continue
        左, 上 = max(0, 2*x-4), max(0, 2*y-4)
        局部 = 图像[上:2*y+46, 左:2*x+40]
        _, 分, _, (dx, dy) = cv2.minMaxLoc(cv2.matchTemplate(局部, 模板, cv2.TM_CCOEFF_NORMED))
        if 分 < 0.55 or 局部[dy:dy+42, dx:dx+36].mean(axis=2).std() < 30:
            continue
        点 = (左+dx+18, 上+dy+36)
        if 多边形 is not None and cv2.pointPolygonTest(多边形, 点, True) < -15:
            continue
        候选.append((分, 本, 点))
    if len(候选) != 1:
        return None
    分, 本, 点 = 候选[0]
    return 本, (*点, round(分, 2))


def 识别大本营等级(图像, 模板目录):
    命中 = 匹配外观(图像, 模板目录)
    return 命中[0] if 命中 else None
