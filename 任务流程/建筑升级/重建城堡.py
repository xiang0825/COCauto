"""新号的部落城堡一开始是废墟，点开是「重建部落城堡」窗，不是「将 XX 升至 N 级？」。

2026-12-26 实机（3 本）：窗里写着「获取免费军队增援」，被当成礼包页拦下，城堡一直没建，
4 本也就一直升不了（城堡没建算漏建），两个工人从 07:23 空到中午。
"""
from __future__ import annotations

import re

import cv2
import numpy as np


def 重建按钮(图, 项列表) -> tuple[bool, tuple[int, int] | None, str]:
    """（是不是重建窗, 绿色圣水按钮的点或 None, 说明）。

    ``图`` 800×600；``项列表`` 是（左, 上, 右, 下, 中x, 中y, 字）。只认价钱右边是紫色圣水的绿按钮：
    宝石是绿的，认不出紫色就不点。
    """
    if not any("重建部落城堡" in 字 and 中y <= 80 and 250 <= 中x <= 550 for _, _, _, _, 中x, 中y, 字 in 项列表):
        return False, None, ""
    from 任务流程.建筑升级.升级安全识别 import 匹配升级危险词, 费用数字发红
    from 工具包.商店安全词 import 匹配真钱价格

    for *_, 字 in 项列表:                     # 上面叠了「资源不足，用宝石补足」之类的窗，标题照样读得到
        if "免费军队" not in 字 and (匹配升级危险词(字) or 匹配真钱价格(字)):
            return True, None, f"窗里有「{字[:12]}」，不点"
    为什么 = "没找到重建的圣水按钮"
    色 = cv2.cvtColor(图, cv2.COLOR_BGR2HSV)
    for 左, 上, 右, 下, 中x, 中y, 字 in 项列表:
        数 = re.sub(r"\D", "", 字)
        if not (re.fullmatch(r"\d[\d,.]*", 字) and len(数) >= 3 and 440 <= 中x <= 640 and 460 <= 中y <= 550):
            continue
        左, 上, 右, 下 = (int(值) for 值 in (左, 上, 右, 下))
        底 = 色[max(0, 上 - 12):下 + 12, max(0, 左 - 14):右 + 4]
        标 = 色[max(0, 上 - 8):下 + 8, 右:右 + 36]
        if not 底.size or not 标.size:
            continue
        绿 = float(np.mean((底[:, :, 0] >= 35) & (底[:, :, 0] <= 85) & (底[:, :, 1] >= 90) & (底[:, :, 2] >= 100)))
        紫 = float(np.mean((标[:, :, 0] >= 138) & (标[:, :, 0] <= 168) & (标[:, :, 1] >= 90) & (标[:, :, 2] >= 90)))
        红 = 费用数字发红(色, [(左, 上, 右, 下, 中x, 中y, 字)], 左, 上, 右, 下)
        if 绿 >= 0.35 and 紫 >= 0.25 and not 红:
            return True, (round(中x), round(中y)), f"重建费用={数} 圣水，绿占比={绿:.2f}"
        为什么 = f"重建按钮不像够圣水的（绿 {绿:.2f}、紫 {紫:.2f}{'、价钱发红' if 红 else ''}）"
    return True, None, 为什么


__all__ = ["重建按钮"]
