"""在主世界对手基地里找空气炮，并看出喇叭朝哪边（800×600、已拉到最远视距）。

2026-12-23 用 300 家对手的开战画面做的模板：满级的只有一种样子，圆台和四条腿不变，红白喇叭有八个朝向，
每个朝向一张（``img/空气炮/<朝向>.png``，透明的地方不比）。先用一半大小粗找，再在小块里比八个朝向。

只用来写进战斗档案。131 场核对过（难度、进攻侧离大本营多远都拉平）：喇叭正对进攻侧 +0.13 星 ± 0.12，
没有坏处；座数加进难度也没更准（R² 0.438 → 0.434）。所以选边和难度都不看它，等场次多了再核对。
"""
from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import cv2
import numpy as np

from 模块.检测.防空识别 import _得分图

识别阈值 = 0.63        # 300 家里认出 412 座，最低分的那批逐个看过都是真的；误认最高 0.62（宝箱、装饰）
粗找阈值 = 0.55
每朝向粗找 = 3
朝向最少差 = 0.03      # 第一名和第二名差得比这少就说不准
最多几座 = 2
宽, 高 = 34, 38
前角 = (16, 25)        # 圆台前角在模板里的位置
只比上半 = 25          # 分朝向时多看一遍喇叭会伸到的地方，腿不用看
朝向们 = ("上", "右上", "右", "右下", "下", "左下", "左", "左上")


class 空气炮(NamedTuple):
    x: int
    y: int
    分: float
    朝向: str          # 说不准时是空字串


def _组(彩: np.ndarray, 权: np.ndarray) -> tuple:
    权, 彩 = 权.astype(np.float32), 彩.astype(np.float32)
    去 = (彩 - (彩 * 权[:, :, None]).sum(axis=(0, 1)) / 权.sum()) * 权[:, :, None]
    return ((权, [(去, float((去 ** 2).sum()))]),)


@lru_cache(maxsize=2)
def _加载(目录: str) -> dict | None:
    图们 = {}
    for 名 in 朝向们:
        文件 = Path(目录) / f"{名}.png"
        图 = cv2.imdecode(np.fromfile(str(文件), dtype=np.uint8), cv2.IMREAD_UNCHANGED) if 文件.is_file() else None
        if 图 is None or 图.shape != (高, 宽, 4):
            return None
        图们[名] = 图
    罩们 = np.stack([图[:, :, 3] > 127 for 图 in 图们.values()])
    喇叭区 = 罩们.any(axis=0)
    喇叭区[只比上半:] = False
    半 = (宽 // 2, 高 // 2)
    果 = {}
    for 名, 图 in 图们.items():
        彩, 罩 = 图[:, :, :3].astype(np.float32), 图[:, :, 3] > 127
        小罩 = cv2.resize(罩.astype(np.float32), 半, interpolation=cv2.INTER_AREA) > 0.5
        果[名] = (_组(彩, 罩), _组(彩, 喇叭区), _组(cv2.resize(彩, 半, interpolation=cv2.INTER_AREA), 小罩))
    return 果


def 查找空气炮(图像: np.ndarray, 模板目录, 基地顶点=None) -> list[空气炮]:
    """返回认出来的空气炮（最多两座，分高的在前）；x、y 是圆台前角。"""
    if not isinstance(图像, np.ndarray) or 图像.shape != (600, 800, 3):
        return []
    朝向模 = _加载(str(模板目录))
    if 朝向模 is None:
        return []
    多边形 = np.array(基地顶点, dtype=np.int32) if 基地顶点 is not None else None
    边左, 边右 = (0, 800) if 多边形 is None else (
        max(0, int(多边形[:, 0].min()) - 40) // 2 * 2, min(800, int(多边形[:, 0].max()) + 40) // 2 * 2)
    全 = 图像[:504, 边左:边右]
    小 = cv2.resize(全, (全.shape[1] // 2, 全.shape[0] // 2), interpolation=cv2.INTER_AREA)
    候选: list[空气炮] = []
    粗点 = []
    for _, _, 小组 in 朝向模.values():
        得分 = _得分图(小, 小组).copy()
        for _ in range(每朝向粗找):
            _, 分, _, (左, 上) = cv2.minMaxLoc(得分)
            if 分 < 粗找阈值:
                break
            得分[max(0, 上 - 6):上 + 7, max(0, 左 - 6):左 + 7] = -1
            粗点.append((分, 左, 上))
    看过: list[tuple[int, int]] = []
    for _, 左, 上 in sorted(粗点, reverse=True):
        if any(abs(左 - 甲) + abs(上 - 乙) <= 3 for 甲, 乙 in 看过):
            continue
        看过.append((左, 上))
        左, 上 = max(0, 2 * 左 - 3), max(0, 2 * 上 - 3)
        块 = 全[上:上 + 高 + 7, 左:左 + 宽 + 7]
        if 块.shape[0] < 高 or 块.shape[1] < 宽:
            continue
        最好 = max((cv2.minMaxLoc(_得分图(块, 整))[1::2] for 整, _, _ in 朝向模.values()), key=lambda 项: 项[0])
        if 最好[0] < 识别阈值:
            continue
        dx, dy = 最好[1]
        准 = 块[dy:dy + 高, dx:dx + 宽]
        各 = sorted(((float(_得分图(准, 整)[0, 0]) + float(_得分图(准, 喇叭)[0, 0])) / 2, 名)
                   for 名, (整, 喇叭, _) in 朝向模.items())
        点 = (边左 + 左 + dx + 前角[0], 上 + dy + 前角[1])
        if 多边形 is not None and cv2.pointPolygonTest(多边形, 点, True) < -15:
            continue
        候选.append(空气炮(点[0], 点[1], round(float(最好[0]), 2), 各[-1][1] if 各[-1][0] - 各[-2][0] > 朝向最少差 else ""))
    果: list[空气炮] = []
    for 项 in sorted(候选, key=lambda 项: -项.分):
        if len(果) < 最多几座 and all(abs(项.x - 旧.x) + abs(项.y - 旧.y) > 12 for 旧 in 果):
            果.append(项)
    return 果


_方向 = {"上": (0, -1), "右上": (1, -1), "右": (1, 0), "右下": (1, 1), "下": (0, 1), "左下": (-1, 1), "左": (-1, 0), "左上": (-1, -1)}


def 正对(炮: 空气炮, 点, 半角: float = 60.0) -> bool | None:
    """喇叭是不是对着 ``点``（左右各 60 度）；朝向说不准返回 None。画面上下是压扁的，按地面角度算。"""
    if 炮.朝向 not in _方向:
        return None
    横, 竖 = _方向[炮.朝向]
    差 = math.degrees(math.atan2((点[1] - 炮.y) / 0.75, 点[0] - 炮.x) - math.atan2(竖, 横))
    return abs((差 + 180) % 360 - 180) <= 半角
