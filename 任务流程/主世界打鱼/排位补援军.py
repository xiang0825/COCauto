"""排位赛开打前受保护的「突袭奖章自补部落援军」（2026-12-22 01:58 实机 800×600 校准）。

实机确认流程（仅排位军队页生效，普通打鱼绝不触发，严禁碰中间绿色宝石按钮）：
1. 排位军队页右下城堡行右侧按钮 ``(630..706, 460..504)`` 中心 ``(668, 482)``：
   - 可用时呈亮绿底（``green >= 0.40``）、左侧银蓝六边形突袭奖章图标（``medal >= 0.25``、``gem <= 0.02``）、
     白色整数费用（无红字 ``red <= 0.02``），且费用不超过单次上限（默认 80 奖章）。
2. 点击后弹出三按钮确认窗（不会直接扣费）：
   - 中部显示 ``可用的突袭奖章：XXXX``；
   - 左侧橙色 ``取消`` ``(266, 427)``；
   - 中间灰色/金边 ``购买 N [宝石图标]`` ``(402, 427)`` —— **永久严禁点击**；
   - 右侧亮绿 ``购买 M [银蓝突袭奖章图标]`` ``(535, 427)``（``green >= 0.50``、``medal >= 0.12``、``gem <= 0.02``）。
3. 全部 6 层证据核验通过后仅点击右侧突袭奖章按钮；任意一项不符立即点左侧 ``取消`` 退出，绝不误碰宝石，
   且不阻塞排位照常开打。
"""
from __future__ import annotations

import re
from typing import Any

import cv2
import numpy as np

from 工具包.异常记录 import 记录当前异常

# 800×600 实机校准坐标
军队页补援按钮区域 = (630, 460, 706, 504)
军队页补援图标区域 = (635, 468, 662, 496)
军队页补援数字区域 = (658, 464, 704, 498)
军队页补援按钮中心 = (668, 482)

确认窗整体区域 = (175, 115, 625, 475)
确认窗取消按钮中心 = (266, 427)
确认窗奖章按钮区域 = (475, 395, 600, 460)
确认窗奖章图标区域 = (530, 424, 595, 454)
确认窗奖章按钮中心 = (535, 427)

默认单次最高奖章 = 80


def _统一800x600(图像: np.ndarray | None) -> np.ndarray | None:
    if 图像 is None or not hasattr(图像, "shape") or 图像.ndim < 2:
        return None
    if 图像.shape[0] < 300 or 图像.shape[1] < 400:
        return None
    if 图像.shape[1] == 800 and 图像.shape[0] == 600:
        return 图像
    return cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA)


def _读区域文字(图像: np.ndarray, 区域: tuple[int, int, int, int], ocr引擎: Any, 放大倍数: float = 2.0) -> list[tuple[str, tuple[int, int]]]:
    x1, y1, x2, y2 = 区域
    裁剪 = 图像[y1:y2, x1:x2]
    放大 = cv2.resize(裁剪, None, fx=放大倍数, fy=放大倍数, interpolation=cv2.INTER_CUBIC)
    返回 = ocr引擎(放大)
    项们 = 返回[0] if isinstance(返回, tuple) else 返回
    结果: list[tuple[str, tuple[int, int]]] = []
    for 项 in 项们 or []:
        try:
            框, 文 = 项[0], str(项[1] or "").strip()
            cx = int(round(x1 + sum(float(p[0]) for p in 框) / (4.0 * 放大倍数)))
            cy = int(round(y1 + sum(float(p[1]) for p in 框) / (4.0 * 放大倍数)))
            if 文:
                结果.append((文, (cx, cy)))
        except (TypeError, ValueError, IndexError):
            continue
    return 结果


def _图标奖章与宝石占比(图像800: np.ndarray, 区域: tuple[int, int, int, int]) -> tuple[float, float]:
    x1, y1, x2, y2 = 区域
    hsv = cv2.cvtColor(图像800[y1:y2, x1:x2], cv2.COLOR_BGR2HSV)
    # 银蓝色六边形突袭奖章图标
    奖章 = ((hsv[:, :, 0] >= 90) & (hsv[:, :, 0] <= 135) & (hsv[:, :, 1] >= 15) & (hsv[:, :, 1] <= 140) & (hsv[:, :, 2] >= 110))
    # 亮青绿色宝石图标（高饱和度，与按钮底色区分）
    宝石 = ((hsv[:, :, 0] >= 65) & (hsv[:, :, 0] <= 102) & (hsv[:, :, 1] >= 145) & (hsv[:, :, 2] >= 130))
    return float(奖章.mean()), float(宝石.mean())


def 识别军队页奖章补援按钮(
    图像: np.ndarray | None,
    ocr引擎: Any = None,
    *,
    单次最高奖章: int = 默认单次最高奖章,
) -> dict[str, Any] | None:
    """识别排位军队页右下角的绿色「突袭奖章补援」按钮；灰钮/红字缺奖章/宝石/超限一律返回 None。"""
    图 = _统一800x600(图像)
    if 图 is None:
        return None
    if ocr引擎 is None:
        from 模块.检测.OCR识别器 import 安全OCR引擎
        ocr引擎 = 安全OCR引擎()
    x1, y1, x2, y2 = 军队页补援按钮区域
    hsv = cv2.cvtColor(图[y1:y2, x1:x2], cv2.COLOR_BGR2HSV)
    绿底 = float(((hsv[:, :, 0] >= 35) & (hsv[:, :, 0] <= 85) & (hsv[:, :, 1] >= 80) & (hsv[:, :, 2] >= 80)).mean())
    红字 = float((((hsv[:, :, 0] <= 12) | (hsv[:, :, 0] >= 168)) & (hsv[:, :, 1] >= 110) & (hsv[:, :, 2] >= 100)).mean())
    奖章占比, 宝石占比 = _图标奖章与宝石占比(图, 军队页补援图标区域)
    if 绿底 < 0.40 or 红字 > 0.025 or 奖章占比 < 0.25 or 宝石占比 > 0.02:
        return None
    文字们 = _读区域文字(图, 军队页补援数字区域, ocr引擎, 放大倍数=3.0)
    数字们 = [int(文) for 文, _ in 文字们 if re.fullmatch(r"\d{1,3}", 文)]
    if len(数字们) != 1:
        return None
    费用 = 数字们[0]
    if not (1 <= 费用 <= max(1, int(单次最高奖章))):
        return None
    return {
        "坐标": 军队页补援按钮中心,
        "费用": 费用,
        "绿底": round(绿底, 3),
        "奖章图标": round(奖章占比, 3),
    }


def 识别补援确认窗(
    图像: np.ndarray | None,
    ocr引擎: Any = None,
    *,
    期望费用: int | None = None,
    单次最高奖章: int = 默认单次最高奖章,
) -> dict[str, Any] | None:
    """6 层严格核验突袭奖章补援确认窗，仅返回右侧银色突袭奖章「购买」按钮，绝不碰中间宝石按钮。"""
    图 = _统一800x600(图像)
    if 图 is None:
        return None
    if ocr引擎 is None:
        from 模块.检测.OCR识别器 import 安全OCR引擎
        ocr引擎 = 安全OCR引擎()
    文字们 = _读区域文字(图, 确认窗整体区域, ocr引擎, 放大倍数=2.0)
    if not 文字们:
        return None

    # 1) 必须明确出现「可用的突袭奖章」提示行，且读出唯一正整数余额
    有奖章行 = any(("突袭奖章" in 文 or "突襲獎章" in 文) and 275 <= y <= 330 for 文, (_, y) in 文字们)
    if not 有奖章行:
        return None
    余额们 = [
        int(数) for 文, (x, y) in 文字们
        if 440 <= x <= 585 and 280 <= y <= 330 and re.fullmatch(r"\d{1,5}", 数 := re.sub(r"[\s,.]", "", 文))
    ]
    if len(余额们) != 1:
        return None
    可用奖章 = 余额们[0]

    # 2) 左侧必须有「取消」按钮，证明三按钮布局未偏移
    取消点 = next(((x, y) for 文, (x, y) in 文字们 if "取消" in 文 and x <= 335 and 395 <= y <= 460), None)
    if 取消点 is None:
        return None

    # 3) 右侧按钮区 (x >= 475) 必须有「购买」字样 + 唯一费用数字，且绝不落到中间宝石按钮 (x < 475)
    右购买 = any(("购买" in 文 or "購買" in 文) and x >= 475 and 395 <= y <= 440 for 文, (x, y) in 文字们)
    右费用们 = [
        int(文) for 文, (x, y) in 文字们
        if x >= 475 and 418 <= y <= 460 and re.fullmatch(r"\d{1,3}", 文)
    ]
    if not 右购买 or len(右费用们) != 1:
        return None
    费用 = 右费用们[0]
    if not (1 <= 费用 <= max(1, int(单次最高奖章))):
        return None
    if 期望费用 is not None and 费用 != int(期望费用):
        return None
    if 可用奖章 < 费用:
        return None

    # 4) 右侧按钮必须为亮绿底 + 银色突袭奖章图标 + 零宝石绿像素
    bx1, by1, bx2, by2 = 确认窗奖章按钮区域
    bhsv = cv2.cvtColor(图[by1:by2, bx1:bx2], cv2.COLOR_BGR2HSV)
    右绿底 = float(((bhsv[:, :, 0] >= 35) & (bhsv[:, :, 0] <= 85) & (bhsv[:, :, 1] >= 80) & (bhsv[:, :, 2] >= 80)).mean())
    奖章占比, 宝石占比 = _图标奖章与宝石占比(图, 确认窗奖章图标区域)
    if 右绿底 < 0.50 or 奖章占比 < 0.12 or 宝石占比 > 0.02:
        return None

    return {
        "购买坐标": 确认窗奖章按钮中心,
        "取消坐标": 取消点,
        "费用": 费用,
        "可用奖章": 可用奖章,
        "右绿底": round(右绿底, 3),
        "奖章图标": round(奖章占比, 3),
    }


def 尝试排位奖章补援军(上下文: Any, 军队页图像: np.ndarray | None) -> dict[str, Any]:
    """在排位军队页上尝试用突袭奖章补齐缺口援军（不花宝石、单次限额、失败安全取消不阻塞排位）。"""
    设置 = getattr(上下文, "设置", None)
    if not bool(getattr(设置, "排位自动奖章补援军", True)):
        return {"已补援": False, "原因": "未开启排位自动奖章补援军"}
    if not bool(getattr(上下文, "_本场为排位赛", False)):
        return {"已补援": False, "原因": "非排位赛禁止消耗突袭奖章补援"}
    单次上限 = max(10, min(200, int(getattr(设置, "排位补援单次最高奖章", 默认单次最高奖章) or 默认单次最高奖章)))
    取ocr = getattr(上下文, "获取OCR引擎", None)
    ocr引擎 = 取ocr() if callable(取ocr) else None
    if ocr引擎 is None:
        return {"已补援": False, "原因": "OCR 不可用"}

    try:
        按钮 = 识别军队页奖章补援按钮(军队页图像, ocr引擎, 单次最高奖章=单次上限)
        if 按钮 is None:
            return {"已补援": False, "原因": "未检测到可用的突袭奖章补援按钮（已满/奖章不足/超限）"}
        费用 = int(按钮["费用"])
        点安全 = getattr(上下文, "点击已确认安全按钮", None)
        if not callable(点安全):
            return {"已补援": False, "原因": "缺少安全点击接口"}
        if 点安全(*按钮["坐标"]) is False:
            return {"已补援": False, "原因": "补援入口点击未通过"}
        上下文.脚本延时(1200)

        op = getattr(上下文, "op", None)
        取图 = getattr(op, "获取屏幕图像cv", None) if op is not None else None
        确认图 = 取图() if callable(取图) else None
        确认 = 识别补援确认窗(确认图, ocr引擎, 期望费用=费用, 单次最高奖章=单次上限)
        if 确认 is None:
            # 没认清确认窗绝不乱点，优先点左侧橙色「取消」退回军队页
            try:
                点安全(*确认窗取消按钮中心)
                上下文.脚本延时(800)
            except Exception:
                pass
            上下文.置脚本状态(f"[排位补援] 确认窗核验未通过（期望 {费用} 突袭奖章），已安全取消，绝不碰宝石")
            return {"已补援": False, "原因": "确认窗核验未通过"}

        if 点安全(*确认["购买坐标"]) is False:
            return {"已补援": False, "原因": "突袭奖章确认点击未通过"}
        上下文.脚本延时(1200)
        剩余 = int(确认["可用奖章"]) - int(确认["费用"])
        上下文.置脚本状态(
            f"[排位补援] 已用 {确认['费用']} 突袭奖章补齐排位部落援军（余额 {确认['可用奖章']} → {剩余}，零宝石）"
        )
        return {"已补援": True, "费用": 确认["费用"], "余额前": 确认["可用奖章"], "余额后": 剩余}
    except Exception:
        记录当前异常()
        return {"已补援": False, "原因": "补援过程异常"}
