"""游戏剧情引导（大本营升级完成后的教程）识别。

rc170 实机：大本营升级完成后游戏自动进入一段剧情引导——镜头拉近到
建筑工人小屋、出现橙色向下箭头、整个 HUD 隐藏，随后是两段人物对话、
一段过场动画，最后弹出“大本营已升级！”面板（右上角红色 X）。HUD
隐藏期间页面识别为“未知”，机器人按红线不对未知页输入，只能待命。

这里只做纯视觉识别，返回唯一允许的点击点：
- 箭头：HUD 隐藏时，点击箭头尖端正下方被指向的建筑；
- 对话框：点击白色对话气泡本身（气泡内没有任何按钮）；
- 升级完成面板：只点击面板右上角红色 X（关闭），面板内其他按钮一律不碰；
- 过场动画：不点击（不点跳过），只等待。

识别不到或证据不完整时返回 None，调用方保持现有安全待命。所有坐标
均为 800×600 参考画布。
"""
from __future__ import annotations

from typing import Any

import cv2
import numpy as np

# 引导箭头的橙色（HSV）。HUD 的“战斗/建造”大按钮也是同色系，需要
# 再按形状与位置区分。箭杆顶部偶发高亮反光（V>=252、S>=90、H=14..26），
# 与标准橙色做像素并集（不做闭运算避免粘连下方金色屋顶），全库 114 张样本 0 误报。
_橙色下限 = (8, 150, 210)
_橙色上限 = (24, 255, 255)
_箭头高光下限 = (14, 90, 252)
_箭头高光上限 = (26, 255, 255)
# 引导箭头的尖端与点击点必须落在战场中部：y>440 是建筑信息条行，
# x<130 / x>670 是角落按钮区。
箭头点击最大y = 440
箭头点击最小x = 130
箭头点击最大x = 670


def _橙色连通域(屏幕图像: np.ndarray, 最小面积: int = 800):
    hsv = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2HSV)
    掩码 = cv2.inRange(hsv, _橙色下限, _橙色上限)
    数量, 标签, 统计, _ = cv2.connectedComponentsWithStats(掩码, connectivity=8)
    结果 = []
    for 序号 in range(1, 数量):
        x, y, 宽, 高, 面积 = (int(值) for 值 in 统计[序号][:5])
        if 面积 >= 最小面积:
            结果.append((序号, x, y, 宽, 高, 面积))
    return 标签, 结果


def _箭头橙色连通域(屏幕图像: np.ndarray, 最小面积: int = 800):
    """标准橙金色与箭杆极亮高光做并集，不做闭运算防止粘连建筑屋顶。"""
    hsv = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2HSV)
    掩码 = cv2.bitwise_or(
        cv2.inRange(hsv, _橙色下限, _橙色上限),
        cv2.inRange(hsv, _箭头高光下限, _箭头高光上限),
    )
    数量, 标签, 统计, _ = cv2.connectedComponentsWithStats(掩码, connectivity=8)
    结果 = []
    for 序号 in range(1, 数量):
        x, y, 宽, 高, 面积 = (int(值) for 值 in 统计[序号][:5])
        if 面积 >= 最小面积:
            结果.append((序号, x, y, 宽, 高, 面积))
    return 标签, 结果


def 主界面HUD可见(屏幕图像: np.ndarray) -> bool:
    """左下“战斗”或右下“建造”大按钮可见时认为 HUD 正常显示。"""
    try:
        _, 连通域 = _橙色连通域(屏幕图像, 最小面积=3000)
    except cv2.error:
        return False
    for _, x, y, 宽, 高, _ in 连通域:
        if y >= 460 and 60 <= 宽 <= 110 and 70 <= 高 <= 130 and (x <= 40 or x + 宽 >= 760):
            return True
    return False


def _是向下箭头形状(子掩码: np.ndarray) -> bool:
    """箭杆（上部）较窄、箭头（中下部）最宽、尖端（底部）收窄。"""
    高, 宽 = 子掩码.shape[:2]
    if 高 < 10 or 宽 < 10:
        return False
    行宽 = 子掩码.sum(axis=1).astype(float) / float(宽)
    分段 = []
    for 序号 in range(10):
        上 = int(高 * 序号 / 10)
        下 = max(上 + 1, int(高 * (序号 + 1) / 10))
        分段.append(float(行宽[上:下].mean()))
    箭杆 = sum(分段[1:4]) / 3.0
    箭头 = max(分段[4:7])
    if not (0.42 <= 箭杆 <= 0.75):
        return False
    if 箭头 < 0.78 or 箭头 < 箭杆 + 0.15:
        return False
    if 分段[9] > 0.36 or 分段[8] > 0.55:
        return False
    # 箭杆应水平居中，排除斜放的橙色物件。
    箭杆区 = 子掩码[int(高 * 0.1):int(高 * 0.4)]
    列 = np.nonzero(箭杆区.any(axis=0))[0]
    if 列.size == 0:
        return False
    箭杆中心 = (列[0] + 列[-1]) / 2.0
    return abs(箭杆中心 - (宽 - 1) / 2.0) <= 宽 * 0.15


def 识别引导箭头(屏幕图像: np.ndarray, *, 允许HUD可见: bool = False) -> dict[str, Any] | None:
    """识别战场中部唯一的橙金色向下引导箭头，返回被指向建筑的点击点。

    默认仅在 HUD 隐藏时触发（大本营升级初次引导）；当 ``允许HUD可见=True`` 时，
    也识别新功能/新建筑解锁时的 HUD 可见型教学箭头（如夜世界 6 本奥仔哨站、预备营），
    返回类型 ``解锁引导箭头``，严格限定在战场中部远离商店/建造/战斗/底栏区域。
    """
    hud可见 = 主界面HUD可见(屏幕图像)
    if hud可见 and not 允许HUD可见:
        return None
    标签, 连通域 = _箭头橙色连通域(屏幕图像)
    候选 = []
    for 序号, x, y, 宽, 高, 面积 in 连通域:
        if not (35 <= 宽 <= 140 and 40 <= 高 <= 160):
            continue
        if hud可见 and not (110 <= x <= 660 and 80 <= y <= 410):
            continue
        if not (0.85 <= 高 / float(宽) <= 1.55):
            continue
        填充率 = 面积 / float(宽 * 高)
        if not (0.38 <= 填充率 <= 0.78):
            continue
        子掩码 = (标签[y:y + 高, x:x + 宽] == 序号)
        if not _是向下箭头形状(子掩码):
            continue
        # 12/25 12:37 2 本大本营的橙色屋顶也是这个形状，一直被当成箭头去点。真箭头整块一样亮（29 张：亮度 250 以上、
        # 起伏最多 6、饱和度 205 以上）；夜世界屋顶、金币、奖励图更花或更暗，1、2 本的屋顶颜色淡、中间有缝。
        色 = cv2.cvtColor(屏幕图像[y:y + 高, x:x + 宽], cv2.COLOR_BGR2HSV)[子掩码]
        饱和, 亮 = float(色[:, 1].mean()), 色[:, 2]
        if float(亮.mean()) < 248 or float(亮.std()) > 8 or (填充率 < 0.50 and 饱和 < 200):
            continue
        候选.append((x, y, 宽, 高))
    # 多个“箭头”说明不是单一的引导焦点，不猜测。
    if len(候选) != 1:
        return None
    x, y, 宽, 高 = 候选[0]
    尖端x = x + 宽 // 2
    尖端y = y + 高
    点击点 = (int(尖端x), int(尖端y + max(28, int(高 * 0.5))))
    # HUD 隐藏时底部是建筑信息条（升级/加速/宝石按钮），左右下角是
    # 其他 HUD 按钮位置。尖端或点击点落到这些区域一律不点。
    for 点x, 点y in ((尖端x, 尖端y), 点击点):
        if 点y > 箭头点击最大y or 点x < 箭头点击最小x or 点x > 箭头点击最大x:
            return None
    类型名 = "解锁引导箭头" if hud可见 else "引导箭头"
    return {
        "类型": 类型名,
        "点击点": 点击点,
        "区域": (x, y, 宽, 高),
        "依据": f"{'HUD可见解锁' if hud可见 else 'HUD隐藏'}+橙色向下箭头({x},{y},{宽}x{高})，点击箭头指向的建筑",
    }


def 识别剧情对话框(屏幕图像: np.ndarray) -> dict[str, Any] | None:
    """识别中等大小、内部只有文字的白色对话气泡（兼容主/夜世界深色背景、左右人物与简短省略号对白）。"""
    hsv = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2HSV)
    白色 = ((hsv[:, :, 2] >= 225) & (hsv[:, :, 1] <= 35)).astype(np.uint8)
    数量, _, 统计, _ = cv2.connectedComponentsWithStats(白色, connectivity=8)
    候选 = []
    for 序号 in range(1, 数量):
        x, y, 宽, 高, 面积 = (int(值) for 值 in 统计[序号][:5])
        if not (150 <= 宽 <= 380 and 55 <= 高 <= 185):
            continue
        # 带左右尖尾的对白框实测填充率约 0.71~0.87
        if 面积 / float(宽 * 高) < 0.65:
            continue
        中心y = y + 高 / 2.0
        if not (130 <= 中心y <= 520):
            continue
        区域 = hsv[y:y + 高, x:x + 宽]
        # 只统计气泡缩进内区暗像素（文字），排除夜世界深色背景在圆角外框造成的干扰；
        # 兼容奥仔「......」极短对白（实测 0.0028）。
        内区 = hsv[
            y + int(高 * 0.18): max(y + int(高 * 0.18) + 1, y + int(高 * 0.82)),
            x + int(宽 * 0.12): max(x + int(宽 * 0.12) + 1, x + int(宽 * 0.88)),
        ]
        文字比例 = float(np.mean(内区[:, :, 2] < 130)) if 内区.size else 0.0
        if not (0.0005 <= 文字比例 <= 0.25):
            continue
        # 气泡内不能有彩色按钮（绿/红/黄大色块）；角上的金色花纹很小。
        彩色比例 = float(np.mean((区域[:, :, 1] >= 120) & (区域[:, :, 2] >= 120)))
        if 彩色比例 > 0.06:
            continue
        候选.append((x, y, 宽, 高))
    if len(候选) != 1:
        return None
    x, y, 宽, 高 = 候选[0]
    点击x, 点击y = int(x + 宽 // 2), int(y + 高 // 2)
    # 与引导箭头相同的点击区域限制：不点底部信息条行和左右角落。
    if 点击y > 箭头点击最大y or 点击x < 箭头点击最小x or 点击x > 箭头点击最大x:
        return None
    return {
        "类型": "剧情对话",
        "点击点": (点击x, 点击y),
        "区域": (x, y, 宽, 高),
        "依据": f"白色剧情对话气泡({x},{y},{宽}x{高})，点击气泡正文推进",
    }


def 是过场动画(屏幕图像: np.ndarray) -> bool:
    """上下两条纯黑宽银幕黑边 + 中间有画面。"""
    try:
        灰度 = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2GRAY)
    except cv2.error:
        return False
    高 = 灰度.shape[0]
    顶 = 灰度[: int(高 * 0.07)]
    底 = 灰度[int(高 * 0.93):]
    中 = 灰度[int(高 * 0.2): int(高 * 0.8)]
    return (
        float(顶.mean()) < 6.0
        and float(底.mean()) < 6.0
        and int(顶.max()) < 40
        and int(底.max()) < 40
        and float(中.mean()) > 25.0
    )


def 识别大本营升级完成面板(屏幕图像: np.ndarray) -> dict[str, Any] | None:
    """识别红色标题飘带 + 其右端红色 X 按钮 + 下方浅色面板。"""
    hsv = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    红色 = (((h <= 6) | (h >= 172)) & (s >= 150) & (v >= 120)).astype(np.uint8)
    数量, _, 统计, _ = cv2.connectedComponentsWithStats(红色, connectivity=8)
    连通域 = [
        tuple(int(值) for 值 in 统计[序号][:5]) for 序号 in range(1, 数量)
    ]
    飘带列表 = [
        项 for 项 in 连通域
        if 项[2] >= 300 and 45 <= 项[3] <= 100 and 项[4] >= 10000 and 120 <= 项[1] <= 300
    ]
    if len(飘带列表) != 1:
        return None
    飘x, 飘y, 飘宽, 飘高, _ = 飘带列表[0]
    飘右 = 飘x + 飘宽
    飘底 = 飘y + 飘高
    X候选 = []
    for x, y, 宽, 高, 面积 in 连通域:
        if not (18 <= 宽 <= 45 and 18 <= 高 <= 45 and 面积 >= 250):
            continue
        if not (飘右 - 10 <= x <= 飘右 + 45):
            continue
        if not (飘y <= y + 高 / 2.0 <= 飘底 + 40):
            continue
        按钮 = hsv[y:y + 高, x:x + 宽]
        白比例 = float(np.mean((按钮[:, :, 2] >= 220) & (按钮[:, :, 1] <= 60)))
        if not (0.08 <= 白比例 <= 0.55):
            continue
        X候选.append((x, y, 宽, 高))
    if len(X候选) != 1:
        return None
    x, y, 宽, 高 = X候选[0]
    面板 = hsv[飘底 + 20: 飘底 + 150, 飘x: 飘右]
    if 面板.size == 0:
        return None
    if float(面板[:, :, 2].mean()) < 170 or float(面板[:, :, 1].mean()) > 70:
        return None
    return {
        "类型": "大本营升级完成",
        "点击点": (int(x + 宽 // 2), int(y + 高 // 2)),
        "区域": (x, y, 宽, 高),
        "标题区域": (飘x, 飘y, 飘宽, 飘高),
        "依据": f"红色标题飘带({飘x},{飘y},{飘宽}x{飘高})+右端红色X({x},{y})",
    }


def 识别剧情引导(屏幕图像, *, 允许HUD可见: bool = False) -> dict[str, Any] | None:
    """按 过场动画 → 升级完成面板 → 对话框 → 引导箭头 的顺序识别。

    返回 ``{"类型", "点击点"(过场为 None), "依据", ...}``；不是剧情引导时返回 None。
    """
    if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.ndim != 3:
        return None
    if 屏幕图像.shape[:2] != (600, 800):
        try:
            屏幕图像 = cv2.resize(屏幕图像, (800, 600), interpolation=cv2.INTER_AREA)
        except cv2.error:
            return None
    try:
        if 是过场动画(屏幕图像):
            return {"类型": "过场动画", "点击点": None, "依据": "上下宽银幕黑边"}
        for 识别 in (
            识别大本营升级完成面板,
            识别剧情对话框,
            lambda 图: 识别引导箭头(图, 允许HUD可见=允许HUD可见),
        ):
            结果 = 识别(屏幕图像)
            if 结果:
                return 结果
    except cv2.error:
        return None
    return None
