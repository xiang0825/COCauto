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

import os
import time

import cv2
import numpy as np

from 工具包.异常记录 import 记录当前异常

英雄卡x = (53, 134, 216, 297)
英雄卡y = (208, 375)
选项x = (222, 284, 347, 409, 472)
选项头像y = (242, 275)
选项勾y = (292, 312)
# 选择窗跟着所点的英雄格左右挪（每格约 81）；上面这些坐标是点第 2 格时的，标题中心在 x=322。
# 点第 4 格时标题在 485（12/19 02:41 实机），以前写死位置，第 3、4 格永远「没看到窗」。
选择窗标题区域 = (150, 95, 740, 140)
标题参考x = 322
每格宽 = 81.3
# 按「多少是彩色」分不清一身白的飞龙公爵（0.22～0.41）和被小窗挡住一半的灰卡（最高 0.28）。改看「多少是一点颜色都没有」：
# 亮着的英雄最多 0.10，升级中的整张 1.0、被挡住一部分也有 0.25 以上（12/18～12/23 实机 25 张图）。
灰卡最低纯灰 = 0.18
空格最低棕底 = 0.7           # 一个英雄都没放的格子是棕色底：0.92 以上；放了英雄的最多 0.35
最小间隔秒 = 30 * 60
没得换间隔秒 = 2 * 3600


def _彩色占比(图像, x1, y1, x2, y2) -> float:
    块 = 图像[max(0, y1):y2, max(0, x1):x2]
    if 块.size == 0:
        return 0.0
    return float((cv2.cvtColor(块, cv2.COLOR_BGR2HSV)[:, :, 1] > 80).mean())


def _亮着(图像, x: int) -> bool:
    """这一格放着英雄，而且不是升级中（灰）的。"""
    上, 下 = 英雄卡y
    块 = 图像[上:下, max(0, x - 25):x + 25]
    if 块.size == 0:
        return False
    色, 饱, _ = cv2.split(cv2.cvtColor(块, cv2.COLOR_BGR2HSV))
    if float((饱 <= 6).mean()) >= 灰卡最低纯灰:
        return False
    return float(((色 >= 5) & (色 <= 16) & (饱 >= 95) & (饱 <= 145)).mean()) < 空格最低棕底


def 灰英雄格(图像) -> list[int]:
    """军队编辑页里升级中（灰色）的英雄卡序号。"""
    if not isinstance(图像, np.ndarray) or 图像.ndim != 3:
        return []
    上, 下 = 英雄卡y
    return [序 for 序, x in enumerate(英雄卡x) if _彩色占比(图像, x - 25, 上, x + 25, 下) < 0.1]


def 亮英雄格数(图像) -> int:
    if not isinstance(图像, np.ndarray) or 图像.ndim != 3:
        return 0
    return sum(1 for x in 英雄卡x if _亮着(图像, x))


战宠标签 = (290, 173)               # 选择窗上排第二格
战宠选项x = (224, 286, 348, 410)
_空战宠模板: list = []


def 空战宠格(图像) -> list[int]:
    """亮着（能上场）但没带战宠的英雄序号：战宠格里是灰爪印＋加号（实机空格 ≥0.94，有战宠 ≤0.44）。"""
    if not isinstance(图像, np.ndarray) or 图像.ndim != 3:
        return []
    if not _空战宠模板:
        根 = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        路径 = os.path.join(根, "img", "军队页", "空战宠格.png")
        图 = cv2.imdecode(np.fromfile(路径, dtype=np.uint8), cv2.IMREAD_GRAYSCALE) if os.path.isfile(路径) else None
        _空战宠模板.append(图)
    模板 = _空战宠模板[0]
    if 模板 is None:
        return []
    灰 = cv2.cvtColor(图像, cv2.COLOR_BGR2GRAY)
    return [
        序 for 序, x in enumerate(英雄卡x)
        if _亮着(图像, x)
        and cv2.minMaxLoc(cv2.matchTemplate(灰[449:502, x - 26:x + 28], 模板, cv2.TM_CCOEFF_NORMED))[1] >= 0.85
    ]


def 窗偏移(识别结果, 标题: str) -> int | None:
    """标题区域的 OCR 结果 → 选择窗比参考位置右移多少；没看到这个标题返回 None。"""
    for 项 in 识别结果 or []:
        if 标题 in str(项[1]).replace(" ", ""):
            x = sum(float(点[0]) for 点 in 项[0]) / len(项[0]) + 选择窗标题区域[0]
            格 = round((x - 标题参考x) / 每格宽)       # 读字中心会差一两个像素，吸附到整格
            return round(格 * 每格宽) if -1 <= 格 <= 2 and abs(x - 标题参考x - 格 * 每格宽) <= 12 else None
    return None


def 空闲战宠(图像, 偏移: int = 0) -> list[tuple[int, int]]:
    """「选择战宠」窗里没人用的战宠（勾选框是空白的；已分配的显示英雄头像）。"""
    if not isinstance(图像, np.ndarray) or 图像.ndim != 3:
        return []
    结果 = []
    for x in (原 + 偏移 for 原 in 战宠选项x):
        hsv = cv2.cvtColor(图像[293:311, x - 9:x + 9], cv2.COLOR_BGR2HSV)
        if float(((hsv[..., 1] < 60) & (hsv[..., 2] > 200)).mean()) >= 0.9:
            结果.append((x, 302))
    return 结果


def 可选英雄(图像, 偏移: int = 0) -> list[tuple[int, int]]:
    """「选择英雄」窗里能换上的英雄（头像彩色、勾选框白色），返回勾选框位置。"""
    if not isinstance(图像, np.ndarray) or 图像.ndim != 3:
        return []
    结果 = []
    for x in (原 + 偏移 for 原 in 选项x):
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
    try:
        最新档 = 账号档案.读取最新()
        情况 = 英雄保留.英雄出战情况(
            最新档, 托管决策脑.读取档案(getattr(上下文, "_托管巡检根目录", None)),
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
    可用战宠 = (
        tuple(sorted(项.名称 for 项 in 最新档.某类("战宠", "主世界") if 项.等级 > 0 and (项.完成时间 or 0) <= 现在))
        if 最新档 is not None else ()
    )
    上次战宠 = getattr(上下文, "_上次补英雄可用战宠", None)
    战宠新增 = bool(上次战宠 is not None and len(可用战宠) > len(上次战宠))
    # 能上场的英雄和可用战宠都没变时，上次没有可换的就隔久一点（每次进出军队页约 10 秒）；
    # rc283：有英雄升完（或送去升级）就立刻再看；rc313：战宠升完/新增可用也立刻再看。
    没变 = getattr(上下文, "_上次补英雄可上场", None) in (None, tuple(sorted(可上场))) and not 战宠新增
    间隔 = 没得换间隔秒 if getattr(上下文, "_上次补英雄没得换", False) else 最小间隔秒
    if 没变 and 现在 - float(getattr(上下文, "_上次补英雄时间", 0.0) or 0.0) < 间隔:
        return False, ""
    if not getattr(上下文, "_本次核对过战宠", False):
        上下文._本次核对过战宠 = True
        上下文._上次补英雄可上场 = tuple(sorted(可上场))
        上下文._上次补英雄可用战宠 = 可用战宠
        return True, "本次运行还没核对过出战英雄和战宠"
    if 战宠新增:
        新增名 = [名 for 名 in 可用战宠 if 名 not in (上次战宠 or ())]
        上下文._上次补英雄可用战宠 = 可用战宠
        上下文._上次补英雄可上场 = tuple(sorted(可上场))
        return True, f"战宠升级完成/新增可用（{'、'.join(新增名) or len(可用战宠)}），重新核对出战英雄战宠"
    if 上次战宠 is None and 可用战宠:
        上下文._上次补英雄可用战宠 = 可用战宠
    上场 = 上一场英雄数(英雄们)
    if 上场 is None or 上场 >= 应上场:
        return False, ""
    上下文._上次补英雄可上场 = tuple(sorted(可上场))
    上下文._上次补英雄可用战宠 = 可用战宠
    return True, f"上一场只带了 {上场} 个英雄，现在能上场 {应上场} 个（{'、'.join(可上场)}）"
