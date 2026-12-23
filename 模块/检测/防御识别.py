"""在主世界对手基地里找要紧的防御：地狱之塔、投石炮、擎天巨柱、天鹰火炮、喷火器（800×600、已拉到最远视距）。

2026-12-23 用 615 家搜到的对手做的模板：每种外观先标几个，自动找同款、对齐取中值，只留建筑本体的轮廓
（和 ``防空识别`` 同一个做法）。放在 ``img/防御/<名称>_<第几款>.png``，透明的地方不比。
先用一半大小粗找，再在原图上精找，全部款式一共约 0.3 秒，每场只认一次。

``img/防御_只记/`` 里的天弩只在存战斗档案时认：255 场核对，天弩座数和星数没关系（每多一座 -0.00 ± 0.04 星），
所以挑对手、算难度、放冰冻都不看它。
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import cv2
import numpy as np

from 模块.检测.防空识别 import _得分图

默认阈值 = 0.66
# 个别款式容易和别的建筑像，要求高一点（离线核对见 docs/自主学习规划.md）。
# 天弩只比底座（弓头会转），12/23 用 300 家核对：认出 422 座，最低分的那批逐个看过都是真的，误认最高 0.61。
单独阈值: dict[str, float] = {
    "喷火器_17": 0.76, "喷火器_18": 0.72, "天弩_12": 0.62, "天弩_14": 0.62, "天弩_15": 0.62, "天弩_16": 0.62}
最多几座 = {"地狱之塔": 3, "投石炮": 3, "擎天巨柱": 1, "天鹰火炮": 1, "喷火器": 2, "天弩": 4}
看到哪 = 505          # 下面是兵栏


class 防御(NamedTuple):
    名称: str
    x: int
    y: int
    分: float
    款: str


def _组(彩: np.ndarray, 权: np.ndarray) -> tuple:
    权 = 权.astype(np.float32)
    彩 = 彩.astype(np.float32)
    均 = (彩 * 权[:, :, None]).sum(axis=(0, 1)) / 权.sum()
    去 = (彩 - 均) * 权[:, :, None]
    return ((权, [(去, float((去 ** 2).sum()))]),)


@lru_cache(maxsize=4)
def _加载(目录: str) -> tuple:
    果 = []
    for 文件 in sorted(Path(目录).glob("*.png")):
        名 = 文件.stem.rsplit("_", 1)[0]
        图 = cv2.imdecode(np.fromfile(str(文件), dtype=np.uint8), cv2.IMREAD_UNCHANGED)
        if 名 not in 最多几座 or 图 is None or 图.ndim != 3 or 图.shape[2] != 4:
            continue
        高, 宽 = 图.shape[:2]
        权 = (图[:, :, 3] > 127).astype(np.float32)
        半 = (宽 // 2, 高 // 2)
        小权 = (cv2.resize(权, 半, interpolation=cv2.INTER_AREA) > 0.5).astype(np.float32)
        if 权.sum() < 100 or 小权.sum() < 20:
            continue
        小图 = cv2.resize(图[:, :, :3].astype(np.float32), 半, interpolation=cv2.INTER_AREA)
        行, 列 = np.nonzero(权)
        脚 = (int(round(float(列.mean()))), int(行.max()) - 8)       # 底座中心，法术往这里放
        果.append((名, 文件.stem, _组(图[:, :, :3], 权), _组(小图, 小权), (宽, 高), 脚))
    return tuple(果)


仍在阈值 = 0.62      # 12/23 用 66 场战斗过程核对：完好的 ≥0.70，打掉以后 ≤0.60


def 还在(图像: np.ndarray, 项: 防御, 模板目录) -> bool:
    """同一位置还认不认得出这座防御（被打掉后只剩废墟）。"""
    if not isinstance(图像, np.ndarray) or 图像.shape != (600, 800, 3):
        return False
    for _, 款, 组, _, (宽, 高), 脚 in _加载(str(模板目录)):
        if 款 == 项.款:
            左, 上 = max(0, int(项.x) - 脚[0] - 4), max(0, int(项.y) - 脚[1] - 4)
            块 = 图像[上:上 + 高 + 8, 左:左 + 宽 + 8]
            return 块.shape[0] >= 高 and 块.shape[1] >= 宽 and float(_得分图(块, 组).max()) >= 仍在阈值
    return False


def 查找防御(图像: np.ndarray, 模板目录, 基地顶点=None) -> list[防御]:
    """返回认出来的防御，同一种按分数从高到低；认不出的等级就没有，调用方照原来的做。"""
    if not isinstance(图像, np.ndarray) or 图像.shape != (600, 800, 3):
        return []
    模板们 = _加载(str(模板目录))
    if not 模板们:
        return []
    多边形 = np.array(基地顶点, dtype=np.int32) if 基地顶点 is not None else None
    # 只看基地那一圈（往外留 60 像素），两边的树和按钮不看，省三成时间。
    边左, 边右 = (0, 800) if 多边形 is None else (
        max(0, int(多边形[:, 0].min()) - 60) // 2 * 2, min(800, int(多边形[:, 0].max()) + 60) // 2 * 2)
    全 = 图像[:看到哪 // 2 * 2, 边左:边右]
    小 = cv2.resize(全, (全.shape[1] // 2, 全.shape[0] // 2), interpolation=cv2.INTER_AREA)
    候选: list[防御] = []
    for 名, 款, 组, 小组, (宽, 高), 脚 in 模板们:
        线 = 单独阈值.get(款, 默认阈值)
        得分 = _得分图(小, 小组).copy()
        for _ in range(最多几座[名] + 2):
            _, 分, _, (左, 上) = cv2.minMaxLoc(得分)
            if 分 < 线 - 0.12:
                break
            得分[max(0, 上 - 高 // 6):上 + 高 // 6 + 1, max(0, 左 - 宽 // 6):左 + 宽 // 6 + 1] = -1
            左, 上 = max(0, 2 * 左 - 3), max(0, 2 * 上 - 3)
            块 = 全[上:上 + 高 + 7, 左:左 + 宽 + 7]
            if 块.shape[0] < 高 or 块.shape[1] < 宽:
                continue
            _, 分, _, (dx, dy) = cv2.minMaxLoc(_得分图(块, 组))
            点 = (边左 + 左 + dx + 脚[0], 上 + dy + 脚[1])
            if 分 < 线 or (多边形 is not None and cv2.pointPolygonTest(多边形, 点, True) < -15):
                continue
            候选.append(防御(名, 点[0], 点[1], round(float(分), 2), 款))
    候选.sort(key=lambda 项: -项.分)
    果: list[防御] = []
    for 项 in 候选:
        if any(abs(项.x - 旧.x) < 16 and abs(项.y - 旧.y) < 16 for 旧 in 果):
            continue
        if sum(旧.名称 == 项.名称 for 旧 in 果) < 最多几座[项.名称]:
            果.append(项)
    return sorted(果, key=lambda 项: (list(最多几座).index(项.名称), -项.分))
