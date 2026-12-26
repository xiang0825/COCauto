"""夜世界兵营有空位，游戏就不让出战：「开始进攻」面板写「训练部队后再发起进攻！」，点「立即寻找」没反应。

12/25～26 副号多了一个营位没装兵，三次都当成「卡白云」白等 200 秒，还进了安全待命。
夜世界的兵不用钱、不用等，点一下就有：打开「编辑军队」，挑等级最高的点到满，再关掉。
"""
from __future__ import annotations

import re

import cv2
import numpy as np

from 工具包.异常记录 import 记录当前异常
from 模块.学习 import 配兵探索

叹号区 = (127, 185, 142, 205)          # 「您的部队」前面那个红叹号（缺兵才有）
说明区 = (125, 210, 472, 308)
编辑区 = (212, 445, 315, 505)
标题区 = (300, 65, 500, 115)
关闭X = (720, 87)
兵卡x = (178, 241, 305, 368, 431, 494)      # 最左边 115 那一列是两位英雄，不碰
兵卡y = (411, 497)
亮着的饱和度 = 10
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
    """选军队窗下面两排：彩色的才点得动，灰的是没解锁或已经满了。

    灰卡的饱和度实机都在 2 以下。界线别定高：加农炮战车本来就是铁灰色，亮着也只有 24，暗夜女巫 60
    （rc400 定 60，把这两种当成没解锁，用到它们的阵容一次都没换成）。
    """
    色 = cv2.cvtColor(图, cv2.COLOR_BGR2HSV)
    return [(x, y) for y in 兵卡y for x in 兵卡x
            if float(np.mean(色[y - 26:y + 14, x - 20:x + 20, 1])) >= 亮着的饱和度]


def 卡片等级(任务) -> dict[tuple[int, int], int]:
    """下面两排每张兵卡左下角写的等级；认不出的不放进去。整排连图一起认，只裁写等级那一条反而一个都认不出。"""
    级 = {}
    for y in 兵卡y:
        for 字, 中x, 中y in _字们(任务, (80, y - 39, 530, y + 39)):
            if re.fullmatch(r"\d{1,2}", 字) and 1 <= int(字) <= 30 and 中y >= y + 8:
                卡 = min(兵卡x, key=lambda x: abs(x - 20 - 中x))
                if abs(卡 - 20 - 中x) <= 12:
                    级[(卡, y)] = int(字)
    return 级


def _最高级的(任务, 点们: list[tuple[int, int]]) -> tuple[int, int]:
    """等级最高的那张；都认不出就用第一张。"""
    级 = 卡片等级(任务)
    return max(点们, key=lambda 点: 级.get(点, 0))


def 不知道是什么兵(上下文) -> None:
    """营位里的兵已经不是选中的那套（补过空位、换到一半）：战绩先不拿去比，下次来重新换。"""
    上下文._夜世界当前配兵阵容 = ""
    try:
        配兵探索.记夜世界游戏里是(getattr(上下文, "数据库", None), "")
    except Exception:
        记录当前异常()


def 缺兵(任务) -> bool:
    图 = 任务.上下文.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
    if getattr(图, "shape", ())[:2] != (600, 800) or not 有红叹号(图):
        return False
    字 = "".join(项[0] for 项 in _字们(任务, 说明区))
    return any(词 in 字 for 词 in ("训练部队", "訓練部隊", "再发起进攻", "再發起進攻"))


def 打开编辑军队(任务) -> bool:
    """人在「开始进攻」面板上：点「编辑军队」，看到选军队窗才算。"""
    上 = 任务.上下文
    入口 = next(((x, y) for 字, x, y in _字们(任务, 编辑区) if "编辑" in 字 or "編輯" in 字), None)
    if 入口 is None:
        上.置脚本状态("夜世界进攻面板上没找到「编辑军队」")
        return False
    if 上.点击已确认安全按钮(round(入口[0]), round(入口[1]), 延时=1300) is False:
        return False
    标题 = "".join(字 for 字, _, _ in _字们(任务, 标题区))      # 「强化军队」是要药水的，不是这个窗
    if not any(词 in 标题 for 词 in ("选择", "選擇")) or "强化" in 标题 or "強化" in 标题:
        上.置脚本状态("点了「编辑军队」没看到选军队的窗")
        return False
    return True


def 点满(任务) -> int | None:
    """选军队窗里有空营位就补上等级最高的兵；返回补了几个，没补满返回 None。窗不关。"""
    上 = 任务.上下文
    选, 停止 = None, getattr(上, "停止事件", None)
    for 几下 in range(最多点几下 + 1):
        图 = 上.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
        if (停止 is not None and 停止.is_set()) or not 窗还开着(图):
            上.置脚本状态("补夜世界兵营到一半窗不见了或者要停，不再点")
            return None
        点们 = 能点的兵(图)
        if not 点们:
            return 几下
        选 = 选 if 选 in 点们 else _最高级的(任务, 点们)
        if 几下 >= 最多点几下 or 上.点击已确认安全按钮(*选, 延时=700) is False:
            return None
    return None


def 补满(任务) -> bool:
    """人在「开始进攻」面板上。补好会关回夜世界主页，由调用的人重新打开面板；补不了返回 False。"""
    上 = 任务.上下文
    上.置脚本状态("夜世界兵营有空位，游戏不让出战：打开「编辑军队」补满")
    if not 打开编辑军队(任务):
        return False
    几个 = 点满(任务)
    关了 = 窗还开着(上.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)) and 上.点击已确认安全按钮(*关闭X, 延时=1000) is not False
    上.置脚本状态("夜世界兵营没补满，这次先不打" if 几个 is None else f"夜世界兵营补了 {几个} 个空位，都满了")
    return bool(几个 and 关了)


__all__ = ["缺兵", "补满", "打开编辑军队", "点满", "卡片等级", "能点的兵", "窗还开着", "不知道是什么兵"]
