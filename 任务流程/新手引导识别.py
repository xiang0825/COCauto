"""新号的新手教程：现在该点哪儿（纯识别，不碰设备）。

2026-12-24 在全新的号上实跑看到的，全程就四种画面：
- 橙黄色大箭头，朝哪边都有（上、下、左、右、斜着），尖头指着要点的东西；人物和对话框常常同时挂着，
  这时点对话框没有用，只能点箭头指的地方；
- 只有对话框：点一下就到下一句；
- 对话框里带一个绿按钮（「来吧！」）：点按钮；
- 什么都没有：在建造、在打、在过场，等着。
``剧情引导识别`` 管老号升本以后的引导，只认朝下的箭头；这里单独一份，不动它。

坐标进出都是 800×600；认的时候先还原成 16:9，斜箭头才不变形。
"""
from __future__ import annotations

import functools

import cv2
import numpy as np

_橙 = ((8, 60, 225), (32, 255, 255))
八方 = {"上": (0, -1), "右上": (1, -1), "右": (1, 0), "右下": (1, 1), "下": (0, 1), "左下": (-1, 1), "左": (-1, 0), "左上": (-1, -1)}
箭头面积 = (1500, 5200)
像箭头 = 0.86            # 和标准箭头重合多少才算（实机 0.88 以上；建造按钮、「待放置的物品」那张方卡会到 0.83）
尖外 = 16                # 从尖头再往前多少点下去


def _还原(图) -> np.ndarray:
    return cv2.resize(图, (800, 450), interpolation=cv2.INTER_AREA)


@functools.cache
def _标准(向: str) -> np.ndarray:
    """面积归一的标准箭头，画在 64×64 中间，重心对正。"""
    底 = np.zeros((256, 256), np.uint8)
    点 = np.array([(38, 0), (76, 36), (57, 36), (57, 64), (19, 64), (19, 36), (0, 36)], np.float32) - (38, 32)
    角 = np.deg2rad(45 * list(八方).index(向))
    转 = 点 @ np.array([[np.cos(角), np.sin(角)], [-np.sin(角), np.cos(角)]], np.float32)
    cv2.fillPoly(底, [np.int32(转 * 2 + 128)], 1)
    return _归一(底)


def _填实(块: np.ndarray) -> np.ndarray:
    边, _ = cv2.findContours(块, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    return cv2.fillPoly(np.zeros_like(块), 边, 1)


def _归一(罩: np.ndarray) -> np.ndarray:
    点 = cv2.moments(罩, True)
    缩 = (900 / 点["m00"]) ** 0.5
    移 = np.float32([[缩, 0, 32 - 缩 * 点["m10"] / 点["m00"]], [0, 缩, 32 - 缩 * 点["m01"] / 点["m00"]]])
    return cv2.warpAffine(罩 * 255, 移, (64, 64), flags=cv2.INTER_AREA) > 127


def 找箭头(图) -> list[dict]:
    """画面上的引导箭头：朝向、尖头、该点哪儿（800×600）。像的排前面。"""
    小 = _还原(图)
    罩 = cv2.inRange(cv2.cvtColor(小, cv2.COLOR_BGR2HSV), *_橙)
    数, 标, 统, _ = cv2.connectedComponentsWithStats(罩, connectivity=4)
    结果 = []
    for 序 in range(1, 数):
        x, y, 宽, 高, 积 = (int(v) for v in 统[序])
        if not (箭头面积[0] <= 积 <= 箭头面积[1] and 40 <= 宽 <= 110 and 40 <= 高 <= 110):
            continue
        块 = _填实((标[y:y + 高, x:x + 宽] == 序).astype(np.uint8))      # 箭头里会写字（「按住不放」）
        样 = _归一(块)
        分 = {向: float((样 & _标准(向)).sum() / (样 | _标准(向)).sum()) for 向 in 八方}
        向 = max(分, key=分.get)
        if 分[向] < 像箭头:
            continue
        单 = np.array(八方[向], float) / np.hypot(*八方[向])
        ys, xs = np.nonzero(块)
        投 = xs * 单[0] + ys * 单[1]
        前 = 投 >= 投.max() - 2
        尖 = np.array([x + xs[前].mean(), y + ys[前].mean()])
        点 = 尖 + 单 * 尖外
        结果.append({"向": 向, "像": round(分[向], 2), "尖": _放大(尖), "点": _放大(点), "单": tuple(单),
                     "框": (x, int(y * 4 / 3), x + 宽, int((y + 高) * 4 / 3))})
    return sorted(结果, key=lambda 项: -项["像"])


def _放大(点) -> tuple[int, int]:
    return int(round(点[0])), int(round(点[1] * 4 / 3))


def 再往前(箭: dict, 多: int) -> tuple[int, int]:
    """点了没反应时，沿着箭头再往前 ``多`` 点（800×450 的点）。"""
    return int(箭["点"][0] + 箭["单"][0] * 多), int(箭["点"][1] + 箭["单"][1] * 多 * 4 / 3)


def 找对话(图) -> dict | None:
    """白色对话框（800×600 的框）；里面有绿按钮就给按钮中心，没有就给框的中心。"""
    小 = _还原(图)
    白 = (小.min(axis=2) >= 240).astype(np.uint8)
    数, _, 统, _ = cv2.connectedComponentsWithStats(白, connectivity=4)
    框们 = [tuple(int(v) for v in 项[:4]) for 项 in 统[1:]
           if 170 <= 项[2] <= 330 and 55 <= 项[3] <= 190 and 项[4] >= 0.55 * 项[2] * 项[3]]
    if len(框们) != 1:
        return None
    x, y, 宽, 高 = 框们[0]
    色 = cv2.cvtColor(小[y:y + 高, x:x + 宽], cv2.COLOR_BGR2HSV)
    绿 = cv2.inRange(色, (35, 120, 120), (65, 255, 255))
    数, _, 统, 心 = cv2.connectedComponentsWithStats(cv2.morphologyEx(绿, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8)))
    钮 = [(int(项[4]), 中) for 项, 中 in zip(统[1:], 心[1:]) if 60 <= 项[2] <= 200 and 20 <= 项[3] <= 60]
    中 = max(钮)[1] if 钮 else (宽 / 2, 高 / 2)
    return {"框": (x, int(y * 4 / 3), 宽, int(高 * 4 / 3)), "点": _放大((x + 中[0], y + 中[1])), "按钮": bool(钮),
            "字": cv2.resize(cv2.cvtColor(小[y:y + 高, x:x + 宽], cv2.COLOR_BGR2GRAY), (160, 60), interpolation=cv2.INTER_AREA)}


def 同一句(甲, 乙) -> bool:
    """两个对话框里的字是不是同一句（不用识字，比笔画的深浅）。"""
    return float((cv2.absdiff(甲, 乙)[6:-6, 10:-10] > 45).mean()) < 0.02


def 第一格有兵(图) -> bool:
    """战斗画面左下第一张兵牌是亮的蓝底；放完了整张变灰。"""
    块 = cv2.cvtColor(图[488:594, 64:130], cv2.COLOR_BGR2HSV)
    return float((cv2.inRange(块, (98, 90, 120), (118, 255, 255)) > 0).mean()) >= 0.08


def 看这一步(图) -> dict | None:
    """该点哪儿：先箭头，再对话框；都没有返回 None（等着）。"""
    箭们 = 找箭头(图)
    if len(箭们) == 1:
        return {"做": "箭头", "点": 箭们[0]["点"], "箭": 箭们[0], "因": f"箭头朝{箭们[0]['向']}"}
    话 = 找对话(图)
    if 话 and not 箭们:
        return {"做": "对话", "点": 话["点"], "箭": None, "字": 话["字"], "因": "对话框里的按钮" if 话["按钮"] else "点一下看下一句"}
    return None
