"""在没见过的窗口上找「关掉」的地方：最前面那层的红叉，或者成对按钮里橙色的「取消」。

只看图、不点。关窗从来不花东西，所以认不出是什么窗也能放心关；比让模型猜坐标准得多
（2026-12-22 用 12 张实机弹窗考过：9B 点对 5 张，4B 更少，都会点到后面那层的红叉）。
"""
from __future__ import annotations

import re
import time

import cv2
import numpy as np

_左, _上, _右, _下 = 380, 8, 798, 262          # 红叉只会在窗口右上角
_成对的另一边 = re.compile(r"^(确定|確定|确认|確認|进攻|進攻|发送|發送|是|继续|繼續|升级|升級|好的?|OK)[！!]?$", re.I)


def 找红叉(图: np.ndarray) -> tuple[int, int] | None:
    """800×600 图上最前面那个窗口的红叉。后面的窗口会变暗，所以取最亮的那个。"""
    块 = 图[_上:_下, _左:_右]
    hsv = cv2.cvtColor(块, cv2.COLOR_BGR2HSV)
    红 = cv2.inRange(hsv, (0, 130, 110), (9, 255, 255)) | cv2.inRange(hsv, (170, 130, 110), (180, 255, 255))
    红 = cv2.morphologyEx(红, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    候选 = []
    for 廓 in cv2.findContours(红, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, 宽, 高 = cv2.boundingRect(廓)
        if not (18 <= 宽 <= 46 and 20 <= 高 <= 52 and 0.6 <= 宽 / 高 <= 1.35) or cv2.contourArea(廓) < 0.72 * 宽 * 高:
            continue
        格, 色 = 块[y:y + 高, x:x + 宽], hsv[y:y + 高, x:x + 宽]
        白 = 格.min(axis=2) > 175
        if 0.07 <= 白.mean() <= 0.42 and _像叉(白):
            亮 = float(np.median(色[..., 2][色[..., 1] > 130]))
            候选.append((亮, _左 + x + 宽 // 2, _上 + y + 高 // 2))
    if not 候选:
        return None
    最亮 = max(项[0] for 项 in 候选)
    return min((x, y) for 亮, x, y in 候选 if 亮 >= 最亮 - 12)


def 两帧都有红叉(上下文) -> tuple[int, int] | None:
    """重新截两张，红叉都在同一处才算数（载入过渡帧上的叉下一张就没了，点下去会落到宝石栏）。"""
    点们 = []
    for 次 in range(2):
        if 次:
            time.sleep(0.4)
        图 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
        点 = 找红叉(图) if 图 is not None and getattr(图, "ndim", 0) == 3 else None
        if 点 is None:
            return None
        点们.append(点)
    (x1, y1), (x2, y2) = 点们
    return (x2, y2) if max(abs(x1 - x2), abs(y1 - y2)) <= 6 else None


def _像叉(白: np.ndarray) -> bool:
    """白色集中在两条对角线上：感叹号、数字、别的图标都不会。"""
    数, 标, 态, _ = cv2.connectedComponentsWithStats(白.astype(np.uint8), connectivity=8)
    if 数 < 2:
        return False
    ys, xs = np.nonzero(标 == 1 + int(np.argmax(态[1:, cv2.CC_STAT_AREA])))      # 只看最大那块，窗口的白边会混进来
    if len(xs) < 40:
        return False
    y0, y1, x0, x1 = ys.min(), ys.max(), xs.min(), xs.max()
    if y1 - y0 < 7 or x1 - x0 < 6:
        return False
    v, u = (ys - y0) / (y1 - y0), (xs - x0) / (x1 - x0)
    靠线 = (np.abs(u - v) < 0.3) | (np.abs(u + v - 1) < 0.3)
    边中 = ((np.abs(u - 0.5) < 0.16) & (np.abs(v - 0.5) > 0.36)) | ((np.abs(v - 0.5) < 0.16) & (np.abs(u - 0.5) > 0.36))
    四角 = all(((u < 0.4) == 左) [(v < 0.4) == 上].any() for 左 in (True, False) for 上 in (True, False))
    return bool(靠线.mean() > 0.86 and 边中.mean() < 0.06 and 四角)


def 找取消(图: np.ndarray, 文字们) -> tuple[int, int] | None:
    """「取消 | 确定」这种成对按钮里的「取消」。单独一个「取消」不算（底部菜单那个是取消升级）；红底的也不算。"""
    文字们 = [(re.sub(r"\s", "", str(文)), 点) for 文, 点 in 文字们 or []]
    for 文, (x, y) in 文字们:
        if 文 != "取消" or not (180 <= y <= 480):
            continue
        if not any(_成对的另一边.match(另) and 60 <= 右x - x <= 330 and abs(右y - y) <= 14 for 另, (右x, 右y) in 文字们):
            continue
        x, y = int(x), int(y)
        底 = cv2.cvtColor(图[max(0, y - 20):y + 20, max(0, x - 48):x + 48], cv2.COLOR_BGR2HSV).reshape(-1, 3)
        底 = 底[(底[:, 1] > 110) & (底[:, 2] > 90)]
        if len(底) >= 600 and 8 <= float(np.median(底[:, 0])) <= 24:
            return x, y
    return None


def 找等待(字们) -> tuple[int, int] | None:
    """安卓自己弹的「部落冲突没有响应：关闭应用｜等待」：返回「等待」在哪。游戏卡一下就会弹，等它缓过来。"""
    全 = "".join(字 for 字, _ in 字们).replace(" ", "").lower()
    if not any(词 in 全 for 词 in ("没有响应", "无响应", "沒有回應", "無回應", "isn'trespond", "isn’trespond", "notrespond")):
        return None
    点们 = [点 for 字, 点 in 字们 if 字.strip().lower() in ("等待", "wait")]
    return (round(点们[0][0]), round(点们[0][1])) if len(点们) == 1 else None
