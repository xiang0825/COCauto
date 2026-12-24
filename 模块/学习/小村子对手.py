"""小村子（6 本以下）挑对手：看对方村子占多大地方，从自己打过的场次里学「多大的打得下来」（纯计算，不碰画面）。

12/24 新号头两场：占 1.5 万格的 3 星 100%，占 4 万格、整圈围墙的 0 星 28%，两家能抢的差不多。光看能抢多少分不出强弱；
认防御的模型在一两级的小建筑上又常常什么都认不出。村子铺得多大、墙多不多，一眼就量得出来。

估几分 = 星数 + 摧毁率（跟 地面打法 一样，满分 4）。没打过时先照兵力大致估，打过的越多越照自己的真实结果。
"""
from __future__ import annotations

import math
from typing import Any

import cv2
import numpy as np

from 模块.学习 import 地面打法

草地菱形 = ((400, 70), (690, 290), (400, 470), (110, 290))
提示字 = (290, 368, 512, 402)                  # 「点击或按住屏幕可以派出部队」压在村子下沿
军营人口 = {1: 20, 2: 30, 3: 70, 4: 80, 5: 135, 6: 150}      # 没配过兵时照几本估
像 = 0.18                                      # 大小差多少算差不多大（按倍数）
先估的分量 = 1.5
一开始要几分, 每多翻一家少要, 最少要 = 2.2, 0.1, 1.0


def 村子大小(图像: Any) -> int:
    """搜索页对方村子占几格（800×600 像素）。量不出返回 0；散在外面的树、石头不算。"""
    try:
        图 = 图像 if 图像.shape[:2] == (600, 800) else cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA)
        色 = cv2.cvtColor(图, cv2.COLOR_BGR2HSV)
        草 = (色[..., 0] >= 30) & (色[..., 0] <= 48) & (色[..., 1] >= 90) & (色[..., 2] >= 95)
        罩 = np.zeros((600, 800), np.uint8)
        cv2.fillPoly(罩, [np.array(草地菱形)], 1)
        左, 上, 右, 下 = 提示字
        罩[上:下, 左:右] = 0
        东西 = cv2.morphologyEx((~草).astype(np.uint8) & 罩, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
        几块, _, 表, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(东西, cv2.MORPH_CLOSE, np.ones((13, 13), np.uint8)))
    except (AttributeError, TypeError, cv2.error):
        return 0
    最大 = int(表[1:, 4].max()) if 几块 > 1 else 0
    return 最大 if 最大 < 0.75 * int(罩.sum()) else 0            # 云层、弹窗盖满整块


def _同本的(记录们: list[dict], 本: int) -> list[dict]:
    """先挑出前后一本、量过大小的，再取最近的：各号共用以后，先截再挑会被别的本数挤掉。没写几本的不算。"""
    return [记 for 记 in 记录们 if isinstance(记, dict) and 记.get("村子大小") and 记.get("自己几本")
            and abs(int(记["自己几本"]) - 本) <= 1][-地面打法.只看最近:]


def 估几分(记录们: list[dict], 大小: int, 本: int, 兵力: int) -> tuple[float, int]:
    """（估计拿几分，参考了几场差不多大的）。只看同一个本前后一本的。"""
    和, 重 = 地面打法.先估(大小, 兵力) * 先估的分量, 先估的分量
    几场 = 0
    for 记 in _同本的(记录们, 本):
        分, 那时 = 地面打法.这场几分(记), 记["村子大小"]
        if 分 is None:
            continue
        远 = abs(math.log(float(那时) / 大小)) / 像
        if 远 < 2.5:
            轻重 = math.exp(-0.5 * 远 * 远)
            和, 重 = 和 + 分 * 轻重, 重 + 轻重
            几场 += 远 <= 1
    return 和 / 重, 几场


def 打不打(记录们: list[dict], 大小: int, 本: int, 兵力: int, 第几家: int) -> tuple[bool, str]:
    """（打不打，给日志看的一句）。量不出大小时不拦。"""
    if 大小 <= 0:
        return True, "量不出对方村子多大"
    分, 几场 = 估几分(记录们, 大小, 本, 兵力)
    要 = max(最少要, 一开始要几分 - 每多翻一家少要 * max(0, 第几家 - 1))
    凭 = f"照打过的 {几场} 场差不多大的" if 几场 else "还没打过这么大的，照兵力估"
    return 分 >= 要, f"对方村子占 {大小 / 1e4:.1f} 万格，{凭}能拿 {分:.1f} 分（满分 4，要 {要:.1f}）"


def 学到的(记录们: list[dict], 本: int) -> list[str]:
    """多大的村子打得下来，给成长总结用；每一档至少两场才说。"""
    档们: dict[str, list[float]] = {"小": [], "中": [], "大": []}
    for 记 in _同本的(记录们, 本):
        大小 = 记["村子大小"]
        if 地面打法.这场几分(记) is not None:
            档们["小" if 大小 < 20000 else "中" if 大小 < 32000 else "大"].append(float(记["星数"]))
    话 = [f"{名}村子（{范围}）打了 {len(星们)} 场，平均 {sum(星们) / len(星们):.1f} 星"
         for (名, 星们), 范围 in zip(档们.items(), ("2 万格以下", "2～3.2 万格", "3.2 万格以上")) if len(星们) >= 2]
    return ["挑对手：" + "；".join(话)] if 话 else []
