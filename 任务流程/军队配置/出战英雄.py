"""出战英雄自动补位（rc280）：升级中的英雄占着出战格子时，换上空闲的英雄。

12/18 实机（16 本号，5 个英雄、4 个出战格）：女皇、大守护者、飞盾战神同时在升级，格子里只有蛮王亮着，
空闲的亡灵王子（49 级）根本不在格子里——游戏不会自动替换。只带蛮王的 12 场全 0 星。

军队编辑页（800×600）：
- 左边 4 个英雄卡，中心 x≈53/134/216/297，y≈208~375；亮着的卡彩色占比约 0.9，升级中的是 0（灰）。
- 点灰卡弹出「选择英雄」：第二排是可放进这一格的英雄（不在别的格子里的），头像 y≈242~275，
  勾选框 y≈292~312；可用的头像是彩色、勾选框白色；当前这格的勾是绿色；升级中/未解锁的头像是灰的。
- 点可用英雄的白色勾选框就换上；点一次右上关闭只关选择窗。
"""
from __future__ import annotations

import time

import cv2
import numpy as np

from 工具包.异常记录 import 记录当前异常

英雄卡x = (53, 134, 216, 297)
英雄卡y = (208, 375)
选项x = (222, 284, 347, 409, 472)
选项头像y = (242, 275)
选项勾y = (292, 312)
选择窗标题区域 = (230, 100, 420, 135)
最小间隔秒 = 30 * 60
没得换间隔秒 = 2 * 3600


def _彩色占比(图像, x1, y1, x2, y2) -> float:
    块 = 图像[max(0, y1):y2, max(0, x1):x2]
    if 块.size == 0:
        return 0.0
    return float((cv2.cvtColor(块, cv2.COLOR_BGR2HSV)[:, :, 1] > 80).mean())


def 灰英雄格(图像) -> list[int]:
    """军队编辑页里升级中（灰色）的英雄卡序号。"""
    if not isinstance(图像, np.ndarray) or 图像.ndim != 3:
        return []
    上, 下 = 英雄卡y
    return [序 for 序, x in enumerate(英雄卡x) if _彩色占比(图像, x - 25, 上, x + 25, 下) < 0.1]


def 亮英雄格数(图像) -> int:
    if not isinstance(图像, np.ndarray) or 图像.ndim != 3:
        return 0
    上, 下 = 英雄卡y
    return sum(1 for x in 英雄卡x if _彩色占比(图像, x - 25, 上, x + 25, 下) >= 0.5)


def 可选英雄(图像) -> list[tuple[int, int]]:
    """「选择英雄」窗里能换上的英雄（头像彩色、勾选框白色），返回勾选框位置。"""
    if not isinstance(图像, np.ndarray) or 图像.ndim != 3:
        return []
    结果 = []
    for x in 选项x:
        头像 = _彩色占比(图像, x - 18, 选项头像y[0], x + 18, 选项头像y[1])
        块 = 图像[选项勾y[0]:选项勾y[1], x - 9:x + 9]
        if 块.size == 0:
            continue
        hsv = cv2.cvtColor(块, cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(int)
        绿 = float(((hsv[:, 0] >= 35) & (hsv[:, 0] <= 85) & (hsv[:, 1] > 100) & (hsv[:, 2] > 120)).mean())
        白 = float(((hsv[:, 1] < 40) & (hsv[:, 2] > 200)).mean())
        if 头像 >= 0.4 and 白 >= 0.5 and 绿 < 0.1:
            结果.append((x, (选项勾y[0] + 选项勾y[1]) // 2))
    return 结果


def 上一场英雄数(英雄名们) -> int | None:
    """战斗档案最后一场「阵容」里有几个英雄；读不到返回 None。"""
    try:
        from 任务流程.主世界打鱼 import 战斗档案

        记录 = 战斗档案.读取()
    except Exception:
        记录当前异常()
        return None
    if not 记录:
        return None
    阵容 = str(记录[-1].get("阵容") or "")
    return sum(1 for 项 in 阵容.split("+") if any(名 in 项 for 名 in 英雄名们))


def 需要补位(上下文, 现在: float | None = None) -> tuple[bool, str]:
    """新手号才做；上一场上场的英雄比现在能上场的（最多 4 个）少，且 30 分钟内没补过。"""
    from 模块 import 托管决策脑, 英雄保留, 账号档案, 账号模式

    现在 = time.time() if 现在 is None else float(现在)
    if not 账号模式.可以升王(getattr(上下文, "账号模式", None)):
        return False, ""
    # 上次进去没有可换的，就隔久一点（每次进出军队页约 10 秒）
    间隔 = 没得换间隔秒 if getattr(上下文, "_上次补英雄没得换", False) else 最小间隔秒
    if 现在 - float(getattr(上下文, "_上次补英雄时间", 0.0) or 0.0) < 间隔:
        return False, ""
    try:
        情况 = 英雄保留.英雄出战情况(
            账号档案.读取最新(), 托管决策脑.读取档案(getattr(上下文, "_托管巡检根目录", None)),
            提交记录=英雄保留._读记录(getattr(上下文, "数据库", None), 英雄保留.提交记录键), 现在=现在
        )
    except Exception:
        记录当前异常()
        return False, ""
    if 情况 is None:
        return False, ""
    英雄们, 升级中 = 情况
    可上场 = [名 for 名 in 英雄们 if 名 not in 升级中]
    应上场 = min(4, len(可上场))
    上场 = 上一场英雄数(英雄们)
    if 上场 is None or 上场 >= 应上场:
        return False, ""
    return True, f"上一场只带了 {上场} 个英雄，现在能上场 {应上场} 个（{'、'.join(可上场)}）"
