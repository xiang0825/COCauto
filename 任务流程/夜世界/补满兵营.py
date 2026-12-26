"""夜世界兵营有空位，游戏就不让出战：「开始进攻」面板写「训练部队后再发起进攻！」，点「立即寻找」没反应。

12/25～26 副号多了一个营位没装兵，三次都当成「卡白云」白等 200 秒，还进了安全待命。
夜世界的兵不用钱、不用等，点一下就有：打开「编辑军队」，挑等级最高的点到满，再关掉。
"""
from __future__ import annotations

import re

import cv2
import numpy as np

叹号区 = (127, 185, 142, 205)          # 「您的部队」前面那个红叹号（缺兵才有）
说明区 = (125, 210, 472, 308)
编辑区 = (212, 445, 315, 505)
标题区 = (300, 65, 500, 115)
关闭X = (720, 87)
兵卡x = (115, 178, 241, 305, 368, 431, 494)
兵卡y = (411, 497)
最多点几下 = 8


def _字们(任务, 区域) -> list[tuple[str, float, float]]:
    出 = []
    for 项 in 任务.执行OCR识别(区域) or []:
        try:
            xs, ys = [float(点[0]) for 点 in 项[0]], [float(点[1]) for 点 in 项[0]]
            出.append((str(项[1]).replace(" ", ""), 区域[0] + sum(xs) / len(xs), 区域[1] + sum(ys) / len(ys)))
        except (TypeError, ValueError, IndexError, ZeroDivisionError):
            continue
    return 出


def 有红叹号(图) -> bool:
    """没缺兵时这里是米白的底，省掉每一场多认一次字。"""
    左, 上, 右, 下 = 叹号区
    色 = cv2.cvtColor(图[上:下, 左:右], cv2.COLOR_BGR2HSV)
    return float((((色[:, :, 0] <= 6) | (色[:, :, 0] >= 172)) & (色[:, :, 1] >= 150) & (色[:, :, 2] >= 150)).mean()) >= 0.35


def 窗还开着(图) -> bool:
    """右上角的红叉还在，才是选军队窗：断线、弹别的窗、关掉了都不能再点。"""
    if getattr(图, "shape", ())[:2] != (600, 800):
        return False
    x, y = 关闭X
    块 = 图[y - 14:y + 15, x - 13:x + 14].astype(int)
    蓝, 绿, 红 = 块[..., 0], 块[..., 1], 块[..., 2]
    return float(((红 > 170) & (绿 < 90) & (蓝 < 90)).mean()) >= 0.35


def 能点的兵(图) -> list[tuple[int, int]]:
    """选军队窗下面两排：彩色的才点得动，灰的是没解锁或已经满了。"""
    色 = cv2.cvtColor(图, cv2.COLOR_BGR2HSV)
    return [(x, y) for y in 兵卡y for x in 兵卡x
            if float(np.mean(色[y - 26:y + 14, x - 20:x + 20, 1])) >= 60]


def _最高级的(任务, 点们: list[tuple[int, int]]) -> tuple[int, int]:
    """卡片左下角写着等级；认不出就用第一张。"""
    级 = {}
    for y in 兵卡y:
        for 字, 中x, 中y in _字们(任务, (86, y + 8, 526, y + 36)):
            if re.fullmatch(r"\d{1,2}", 字) and 1 <= int(字) <= 30:
                卡 = min(兵卡x, key=lambda x: abs(x - 17 - 中x))
                if abs(卡 - 17 - 中x) <= 16:
                    级[(卡, y)] = int(字)
    return max(点们, key=lambda 点: 级.get(点, 0))


def 缺兵(任务) -> bool:
    图 = 任务.上下文.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
    if getattr(图, "shape", ())[:2] != (600, 800) or not 有红叹号(图):
        return False
    字 = "".join(项[0] for 项 in _字们(任务, 说明区))
    return any(词 in 字 for 词 in ("训练部队", "訓練部隊", "再发起进攻", "再發起進攻"))


def 补满(任务) -> bool:
    """人在「开始进攻」面板上。补好会关回夜世界主页，由调用的人重新打开面板；补不了返回 False（窗也关了）。"""
    上 = 任务.上下文
    入口 = next(((x, y) for 字, x, y in _字们(任务, 编辑区) if "编辑" in 字 or "編輯" in 字 or "军队" in 字 or "軍隊" in 字), None)
    if 入口 is None:
        上.置脚本状态("夜世界兵营有空位，但没找到「编辑军队」，这次先不打")
        return False
    上.置脚本状态("夜世界兵营有空位，游戏不让出战：打开「编辑军队」补满")
    if 上.点击已确认安全按钮(round(入口[0]), round(入口[1]), 延时=1300) is False:
        return False
    if not any("军队" in 字 or "軍隊" in 字 for 字, _, _ in _字们(任务, 标题区)):
        上.置脚本状态("点了「编辑军队」没看到选军队的窗，这次先不打")
        return False
    选, 几下, 满, 停止 = None, 0, False, getattr(上, "停止事件", None)
    for _ in range(最多点几下 + 1):
        图 = 上.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
        if (停止 is not None and 停止.is_set()) or not 窗还开着(图):
            上.置脚本状态("补夜世界兵营到一半窗不见了或者要停，不再点")
            return False
        点们 = 能点的兵(图)
        if not 点们:
            满 = True
            break
        if 几下 >= 最多点几下:
            break
        选 = 选 if 选 in 点们 else _最高级的(任务, 点们)
        if 上.点击已确认安全按钮(*选, 延时=700) is False:
            break
        几下 += 1
    关了 = 窗还开着(上.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)) and 上.点击已确认安全按钮(*关闭X, 延时=1000) is not False
    上.置脚本状态(f"夜世界兵营补了 {几下} 个空位，{'都满了' if 满 else '还没满，这次先不打'}")
    return bool(满 and 几下 and 关了)


__all__ = ["缺兵", "补满"]
