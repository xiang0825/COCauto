"""英雄的技能卡又亮了就再点一次（rc363）。

有的装备一场能放好几次：12/23 实机野蛮人之王的蓝色双头斧，图标下面有三格次数，放一次少一格，
约 5 秒后卡片又亮。以前一个英雄一场只点一次，37 场里有 33 场白白剩下两格。
"""
from __future__ import annotations

import time

import cv2
import numpy as np

亮线 = 0.3              # 31 场 1400 张卡：灰的都是 0，亮的最低 0.37
隔几秒 = 3.0            # 点完有闪光动画，马上看会把旧画面当成又亮了
一个英雄最多 = 5
没反应几次就停 = 2
落地就放秒 = 2.0         # 能放好几次的，落地两秒就放第一次，后面几次才来得及


def 卡亮着(图像, 区域) -> bool:
    """能放技能的英雄卡是彩色的；放过了、倒下了都是灰的。只看卡片中间，不看上面的血条和装备小图。"""
    中 = (int(区域[0]) + int(区域[2])) // 2
    卡 = 图像[525:565, max(0, 中 - 20):中 + 20]
    if 卡.shape[:2] != (40, 40):
        return False
    return float((cv2.cvtColor(卡, cv2.COLOR_BGR2HSV)[:, :, 1] > 90).mean()) >= 亮线


def 次数格(图像, 区域) -> int:
    """装备图标底下那排绿色小格有几格（一场能放几次就几格，放一次少一格）；没有这排就是 0。"""
    if not isinstance(图像, np.ndarray) or 图像.shape[:2] != (600, 800):
        return 0
    左, 右 = max(0, int(区域[0])), int(区域[2])
    色 = cv2.cvtColor(图像[462:474, 左:右], cv2.COLOR_BGR2HSV)
    绿 = ((色[:, :, 0] > 65) & (色[:, :, 0] < 90) & (色[:, :, 1] > 70) & (色[:, :, 2] > 150)).astype(np.uint8)
    # 装备图标底下固定一条（y465~469），草地上的零碎绿点高矮宽窄都对不上。
    块 = [格 for 格 in cv2.connectedComponentsWithStats(绿, connectivity=4)[2][1:]
         if 5 <= 格[2] <= 9 and 4 <= 格[3] <= 6 and 2 <= 格[1] <= 4]
    return len(块)


def 点过几下(上下文) -> int:
    """这场一共点了几下英雄卡放技能。点英雄卡会取消手上选着的法术，下法术的要拿它前后对比。"""
    账 = getattr(上下文, "_本场再放技能", None)
    return (len(getattr(上下文, "_本场已释放英雄技能", None) or ())
            + sum(int(记["次"]) for 记 in (账 if isinstance(账, dict) else {}).values()))


def 再放(上下文, 图像, 点在哪, *, 没放过的也放: bool = False) -> int:
    """看一眼每个上了场的英雄，卡亮着就点；返回点了几个。

    ``点在哪(区域)`` 给出技能按钮的位置。``没放过的也放``：兵和法术都下完、只剩等结算时才开，
    前面没放出来的也趁还亮着补上。调用方要先确认画面还在战斗、没有弹窗。
    """
    if not isinstance(图像, np.ndarray) or 图像.shape[:2] != (600, 800):
        return 0
    上场的 = getattr(上下文, "_本场已部署槽位", None) or ()
    放过的 = getattr(上下文, "_本场已释放英雄技能", None)
    账 = getattr(上下文, "_本场再放技能", None)
    if not isinstance(放过的, set) or not isinstance(账, dict):
        return 0
    点了, 现在 = 0, time.monotonic()
    for 项 in getattr(上下文, "当前兵栏清单", None) or ():
        if not isinstance(项, dict) or 项.get("类别") != "英雄" or not 项.get("区域"):
            continue
        槽 = 项.get("槽位")
        if 槽 not in 上场的 or not (槽 in 放过的 or 没放过的也放):
            continue
        记 = 账.setdefault(槽, {"时": 现在 if 槽 in 放过的 else float("-inf"), "次": 0, "灰过": True, "没反应": 0})
        if not 卡亮着(图像, 项["区域"]):
            记["灰过"] = True
            continue
        if 现在 - 记["时"] < 隔几秒 or 记["次"] >= 一个英雄最多 or 记["没反应"] >= 没反应几次就停:
            continue
        记["没反应"] = 0 if 记["灰过"] else 记["没反应"] + 1
        if 记["没反应"] >= 没反应几次就停:
            上下文.置脚本状态(f"{项.get('名称', '英雄')}的技能点了没反应，这场不再点")
            continue
        点 = 点在哪(项["区域"])
        if not 点 or 上下文.点击(点[0][0], 点[0][1], 延时=80, 是否精确点击=True) is False:
            continue
        第一次 = 槽 not in 放过的
        放过的.add(槽)
        记.update(时=现在, 次=记["次"] + 1, 灰过=False)
        点了 += 1
        上下文.置脚本状态(f"{项.get('名称', '英雄')}的技能"
                     + ("还没放出来，趁卡亮着补放" if 第一次 else f"卡又亮了，再放一次（这场第 {记['次'] + 1} 次）"))
    return 点了


__all__ = ["卡亮着", "次数格", "点过几下", "再放"]
