"""建造菜单最上面「正在升级／研究」那几行：绿色进度条快走满时，倒计时和学徒头像都压在绿条上，整页识字读花。

12/23 18:50 飞龙还要 17 小时 13 分，整页只读到「26分」「13分」这种后半截，记进账本就成了还剩半小时，
研究所的安排跟着全乱。这里按绿条找到那几行，把右边写时间的一小块从高清截图放大再读一次。
"""
from __future__ import annotations

import re

import cv2
import numpy as np

# 都按整张画面的几分之几算（1280×720 实机量的）
条左, 条右 = 0.7385, 0.7430           # 绿条最左边、名字前面那一窄条
字左, 字右, 字半高 = 0.888, 0.978, 0.021
行最矮, 行最高 = 0.028, 0.075
放大 = 3
_整句 = (
    (re.compile(r"(\d{1,2})天(\d{1,2})小[时時]"), 86400, 3600, 24),
    (re.compile(r"(\d{1,2})小[时時](\d{1,2})分"), 3600, 60, 60),
    (re.compile(r"(\d{1,2})分[钟鐘]?(\d{1,2})秒"), 60, 1, 60),
)


def 找行(图, 整宽: float, 整高: float, 左: float = 0, 上: float = 0) -> list[float]:
    """绿条的中线在整张画面的哪一行（像素）。``图`` 可以只是画面的一块，``左上`` 是它在整张里的位置。"""
    块 = 图[:, max(0, round(条左 * 整宽 - 左)):max(1, round(条右 * 整宽 - 左))]
    if 块.size == 0:
        return []
    色 = cv2.cvtColor(块, cv2.COLOR_BGR2HSV)
    绿 = ((色[:, :, 0] >= 35) & (色[:, :, 0] <= 70) & (色[:, :, 1] >= 90) & (色[:, :, 2] >= 70)).mean(axis=1) >= 0.6
    果, 起 = [], None
    for 行, 是 in enumerate([*绿, False]):
        if 是 and 起 is None:
            起 = 行
        elif not 是 and 起 is not None:
            if 行最矮 * 整高 <= 行 - 起 <= 行最高 * 整高:
                果.append(上 + (起 + 行) / 2)
            起 = None
    return 果


def 读时间(整句: str, 数字串: str = "") -> int | None:
    """「17小时13分钟」→ 秒。单位读花了（「17013分钟」）就用只留白字那张的两个数，单位按样子定。"""
    整句 = "".join(str(整句).split())
    for 式, 大, 小, 限 in _整句:
        if 中 := 式.search(整句):
            甲, 乙 = int(中[1]), int(中[2])
            if 乙 < 限 and (大 != 3600 or 甲 < 24):
                return 甲 * 大 + 乙 * 小
    数 = [int(字) for 字 in re.findall(r"\d+", str(数字串)) if len(字) <= 2]
    if len(数) != 2:
        return None
    大, 小, 甲限, 乙限 = ((86400, 3600, 31, 24) if "天" in 整句 else (60, 1, 60, 60) if "秒" in 整句
                    else (3600, 60, 24, 60) if "分" in 整句 else (0, 0, 0, 0))
    return 数[0] * 大 + 数[1] * 小 if 大 and 数[0] < 甲限 and 数[1] < 乙限 else None


def 写成字(秒: int) -> str:
    天, 时, 分, 余 = 秒 // 86400, 秒 % 86400 // 3600, 秒 % 3600 // 60, 秒 % 60
    return f"{天}天{时}小时" if 天 else f"{时}小时{分}分钟" if 时 else f"{分}分钟{余}秒"


def _识(引擎, 图) -> str:
    返回 = 引擎(图)
    项们 = (返回[0] if isinstance(返回, tuple) else 返回) or []
    return " ".join(str(项[1]) for 项 in sorted(项们, key=lambda 项: min(float(点[0]) for 点 in 项[0])))


def 重读(图, 引擎, 整宽: float, 整高: float, 左: float = 0, 上: float = 0) -> list[tuple[float, int | None]]:
    """[(在整张画面的哪一行, 还剩几秒；读不出是 None)]。"""
    果 = []
    for 行 in 找行(图, 整宽, 整高, 左, 上):
        y, 半 = 行 - 上, 字半高 * 整高
        块 = 图[max(0, round(y - 半)):round(y + 半), max(0, round(字左 * 整宽 - 左)):max(1, round(字右 * 整宽 - 左))]
        if 块.size == 0:
            continue
        大 = cv2.resize(块, None, fx=放大, fy=放大, interpolation=cv2.INTER_CUBIC)
        秒, 整句 = None, _识(引擎, 大)
        秒 = 读时间(整句)
        if 秒 is None:
            暗 = 大.min(axis=2)                                       # 数字是纯白的，绿条、头像、时钟都不是
            白底 = cv2.copyMakeBorder(255 - np.where(暗 > 150, 暗, 0).astype(np.uint8), 20, 20, 20, 20,
                                    cv2.BORDER_CONSTANT, value=255)
            秒 = 读时间(整句, _识(引擎, cv2.cvtColor(白底, cv2.COLOR_GRAY2BGR)))
        果.append((行, 秒))
    return 果


def 换掉读花的(项们: list, 读到: list[tuple[float, int | None]]) -> list:
    """``项们``：识字结果（800×600 坐标）；``读到``：同一坐标的 ``重读`` 结果。

    读出来的换掉原来那一行的时间；没读出来、原来又只剩一个单位的（「26分」），删掉，别当真。
    """
    果 = list(项们)
    for 行, 秒 in 读到:
        这行 = [项 for 项 in 果 if abs(_中心(项)[1] - 行) <= 11 and _中心(项)[0] >= 字左 * 800 - 25]
        if 秒 is None:
            扔 = [项 for 项 in 这行 if re.fullmatch(r"\d{1,2}(?:分[钟鐘]?|小[时時]|秒)", "".join(str(项[1]).split()))]
            果 = [项 for 项 in 果 if not any(项 is 坏 for 坏 in 扔)] if len(扔) == len(这行) else 果
            continue
        果 = [项 for 项 in 果 if not any(项 is 旧 for 旧 in 这行)]
        左, 右 = 字左 * 800, 字右 * 800 - 12
        果.append([[[左, 行 - 7], [右, 行 - 7], [右, 行 + 7], [左, 行 + 7]], 写成字(秒), 1.0])      # 点要是列表：菜单缓存会逐个 copy()
    return 果


def _中心(项) -> tuple[float, float]:
    xs, ys = [float(点[0]) for 点 in 项[0]], [float(点[1]) for 点 in 项[0]]
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2


__all__ = ["找行", "读时间", "重读", "换掉读花的"]
