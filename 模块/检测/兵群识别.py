"""战斗中我方的兵群在哪（800×600、镜头不动）：狂暴要罩住他们，冰冻要冻正在打他们的防御。

不认兵种，只看画面：跟开战时不一样、又跟半秒前不一样的地方，就是在动的兵和交火；被打成废墟的不再动，不算。
我方的血条是绿到黄，挨打的建筑是紫色，各加一点分。爆炸只闪一下：一格封顶，还要连着两次都在（``都在``）才算。

2026-12-24 用户：「狂暴冰冻都是要放对地方，否则就是 0」。拿 53 场截图核对以前的固定落点：
22 场狂暴圈里一个认得出的我方兵都没有。
"""
from __future__ import annotations

from typing import NamedTuple

import cv2
import numpy as np

格 = 8                     # 8 像素并成一格
狂暴半径 = 66              # 像素；这个画面上法术圈是正圆，约 13 像素一格地
一格最多 = 0.45            # 一格里动得再多也只算这么多：一团火光压不过一群兵
我方血条分, 挨打血条分 = 1.5, 0.1          # 挨打的多半是一排围墙，多算了会把圈带偏
最少份量 = 4.0             # 圈里加起来不到这么多：没有兵群，或者认不出
动太多 = 0.35              # 整张图三成五都在动：镜头挪了、弹窗盖住了，不能信


class 兵群(NamedTuple):
    x: int
    y: int
    份量: float


def 能看(图) -> bool:
    return isinstance(图, np.ndarray) and 图.shape == (600, 800, 3)


def _挡掉界面(罩: np.ndarray) -> None:
    """上面的倒计时、左上战利品、右上仓库、左下放弃按钮、底下兵栏。"""
    罩[:62], 罩[478:] = 0, 0
    罩[:200, 630:], 罩[:200, :115], 罩[400:, :100] = 0, 0, 0


def 血条(图: np.ndarray, 变了: np.ndarray) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """（我方受伤的兵和王，正在挨打的建筑和守军）各在哪。``变了``：跟开战时不一样的地方，草地和水瓶就混不进来。"""
    色 = cv2.cvtColor(图, cv2.COLOR_BGR2HSV)
    亮 = 色[:, :, 2].astype(np.int16)
    果 = []
    for 低, 高 in (((20, 150, 150), (65, 255, 255)), ((126, 100, 80), (152, 255, 255))):
        罩 = cv2.inRange(色, np.array(低, np.uint8), np.array(高, np.uint8)) & 变了
        横 = cv2.morphologyEx(罩, cv2.MORPH_OPEN, np.ones((1, 6), np.uint8))
        点 = []
        for 左, 上, 宽, 高度, 面 in cv2.connectedComponentsWithStats(横, connectivity=8)[2][1:]:
            if not (6 <= 宽 <= 36 and 高度 <= 5 and 宽 >= 2 * 高度 and 面 >= 0.6 * 宽 * 高度) or 上 < 2:
                continue
            里 = 亮[上:上 + 高度, 左:左 + 宽].mean()
            边 = min(亮[上 - 2:上, 左:左 + 宽].min(axis=0).mean(), 亮[上 + 高度:上 + 高度 + 2, 左:左 + 宽].min(axis=0).mean())
            if 边 <= 里 - 30:                              # 血条上下有一道黑边
                点.append((int(左 + 宽 / 2), int(上 + 高度 / 2 + 12)))      # 兵在血条下面一点
        果.append(点)
    return 果[0], 果[1]


def 热图(图: np.ndarray, 开战: np.ndarray, 前: np.ndarray) -> tuple[np.ndarray, list[tuple[int, int]]] | None:
    """（每格有多像我方在动的兵，正在挨打的建筑）；镜头挪了、画面不对返回 None。``前``：半秒到两秒前的一张。"""
    if not (能看(图) and 能看(开战) and 能看(前)):
        return None
    变了 = (cv2.absdiff(图, 开战).max(axis=2) > 40).astype(np.uint8) * 255
    在动 = 变了 & ((cv2.absdiff(图, 前).max(axis=2) > 40).astype(np.uint8) * 255)
    _挡掉界面(变了)
    _挡掉界面(在动)
    if float((在动 > 0).mean()) > 动太多:
        return None
    在动 = cv2.morphologyEx(在动, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    热 = cv2.resize(在动.astype(np.float32) / 255, (800 // 格, 600 // 格), interpolation=cv2.INTER_AREA)
    热 = np.minimum(热, 一格最多)
    我方, 挨打 = 血条(图, 变了)
    for 点们, 分 in ((我方, 我方血条分), (挨打, 挨打血条分)):
        for x, y in 点们:
            热[min(y // 格, 热.shape[0] - 1), min(x // 格, 热.shape[1] - 1)] += 分
    return 热, 挨打


def 都在(热: np.ndarray, 旧热: np.ndarray) -> np.ndarray:
    """两次都看到的才留下（兵半秒走不出 40 像素）；只闪一下的爆炸、掉下来的星星就没了。"""
    return np.minimum(热, cv2.dilate(旧热.astype(np.float32), np.ones((11, 11), np.uint8)))


def _圈(半径: float) -> np.ndarray:
    几 = int(round(半径 / 格))
    行, 列 = np.mgrid[-几:几 + 1, -几:几 + 1]
    return ((行 ** 2 + 列 ** 2) <= (半径 / 格) ** 2).astype(np.float32)


def 圈里(热: np.ndarray, 点, 半径: float = 狂暴半径) -> float:
    """这个点放下去能罩住多少。"""
    行, 列 = np.mgrid[0:热.shape[0], 0:热.shape[1]]
    return float(热[((行 + 0.5) * 格 - 点[1]) ** 2 + ((列 + 0.5) * 格 - 点[0]) ** 2 <= 半径 ** 2].sum())


def 找(热: np.ndarray, 半径: float = 狂暴半径) -> 兵群 | None:
    """哪里放一个圈罩住的兵最多；没有兵群返回 None。"""
    分 = cv2.filter2D(热.astype(np.float32), -1, _圈(半径), borderType=cv2.BORDER_CONSTANT)
    _, 最, _, (列, 行) = cv2.minMaxLoc(分)
    if 最 < 最少份量:
        return None
    点 = ((列 + 0.5) * 格, (行 + 0.5) * 格)
    行们, 列们 = np.mgrid[0:热.shape[0], 0:热.shape[1]]
    内 = ((行们 + 0.5) * 格 - 点[1]) ** 2 + ((列们 + 0.5) * 格 - 点[0]) ** 2 <= 半径 ** 2
    权 = 热 * 内                                          # 往圈里兵多的那边再靠一靠
    重 = float(权.sum())
    x, y = float((权 * (列们 + 0.5) * 格).sum()) / 重, float((权 * (行们 + 0.5) * 格).sum()) / 重
    return 兵群(int(round(x)), int(round(y)), round(圈里(热, (x, y), 半径), 1))


__all__ = ["兵群", "狂暴半径", "能看", "热图", "都在", "圈里", "找", "血条"]
