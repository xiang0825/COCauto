"""建造菜单最上面「正在升级／研究」那几行：绿色进度条快走满时，倒计时和学徒头像都压在绿条上，整页识字读花。

12/23 18:50 飞龙还要 17 小时 13 分，整页只读到「26分」「13分」这种后半截，记进账本就成了还剩半小时，
研究所的安排跟着全乱。这里按绿条找到那几行，把右边写时间的一小块从高清截图放大再读一次。
"""
from __future__ import annotations

import re

import cv2
import numpy as np

from 模块.托管巡检日志 import 时长读花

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
_补全 = re.compile(r"(?<!\d)(\d{1,2})(天|小[时時])(\d{1,2})(小[时時]|分)")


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
    整句 = re.sub(r"(?<=\d)[.·,，](?=[天小分])", "", "".join(str(整句).split()))      # 「15.小时23分钟」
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
            秒 = 读时间(整句, _识(引擎, _白底(块, 放大, 20)))            # 数字是纯白的，绿条、头像、时钟都不是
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


def 重读顶部(项们: list, 图, 引擎, 左: float, 上: float, 缩放x: float, 缩放y: float) -> list:
    """菜单识字结果（800×600 坐标）里，「建议升级」上面正在升级的那几行按绿条重读一遍；只有高清截图才读得准。"""
    if 缩放x >= 1:
        return 项们
    分界 = min((min(float(点[1]) for 点 in 项[0]) for 项 in 项们
              if any(标 in str(项[1]).replace(" ", "") for 标 in ("建议升级", "建議升級", "建设升级", "其他升级", "其他升級"))),
             default=0.0)
    高 = int(分界 / 缩放y - 上)
    if 高 < 20:
        return 项们
    return 换掉读花的(项们, [(行 * 缩放y, 秒) for 行, 秒 in 重读(图[:高], 引擎, 800 / 缩放x, 600 / 缩放y, 左, 上)])


def _白底(图, 倍: int, 边: int):
    """只留纯白的字，翻成白底黑字：描边、绿条、头像都不见了，细的「1」才认得出来。"""
    暗 = cv2.resize(图, None, fx=倍, fy=倍, interpolation=cv2.INTER_CUBIC).min(axis=2)
    底 = cv2.copyMakeBorder(255 - np.where(暗 > 150, 暗, 0).astype(np.uint8), 边, 边, 20, 20, cv2.BORDER_CONSTANT, value=255)
    return cv2.cvtColor(底, cv2.COLOR_GRAY2BGR)


def 补开头数字(项们: list, 图, 引擎) -> list:
    """「天12小时」「1妖12小时」：细细的「1」没读到、「天」读花了，往左多截一点再认，补成「1天12小时」。

    ``项们`` 的坐标就是 ``图`` 里的像素。几行拼成一张，一共只多认两次；两次读出来一样、后半截也和原来一样才换，
    不然原样留着（后面会当成没读到）。
    """
    坏们 = []
    for 序, 项 in enumerate(项们 or []):
        try:
            if 花 := 时长读花.fullmatch("".join(str(项[1]).split())):
                xs, ys = [float(点[0]) for 点 in 项[0]], [float(点[1]) for 点 in 项[0]]
                if max(ys) + (max(ys) - min(ys)) * 0.5 >= 图.shape[0]:      # 被菜单下边切掉一半的，认几次都没用
                    continue
                坏们.append((序, 花[1], min(xs), min(ys), max(xs), max(ys)))
        except (TypeError, ValueError, IndexError):
            continue
    果 = list(项们 or [])
    if not 坏们:
        return 果
    读们 = [_拼着认(图, 引擎, [坏[2:] for 坏 in 坏们], 往左, 倍) for 往左, 倍 in ((0.9, 2), (1.5, 3))]
    for (序, 尾, 左, 上, 右, 下), 甲, 乙 in zip(坏们, *读们):
        if 甲 and 甲 == 乙 and int(甲[0]) and (尾 is None or 甲[2] == 尾):
            左 = max(0.0, 左 - (下 - 上) * 0.6)
            果[序] = [[[左, 上], [右, 上], [右, 下], [左, 下]], "".join(甲) + ("钟" if 甲[3] == "分" else ""), *果[序][2:]]
    return 果


def _拼着认(图, 引擎, 框们, 往左: float, 倍: int) -> list:
    """每个框往左多截一点，只留白字，上下拼成一张认一次；返回每个框读到的（数, 大单位, 数, 小单位），没读到是 None。"""
    块们, 果 = [], [None] * len(框们)
    for 左, 上, 右, 下 in 框们:
        高 = 下 - 上
        块们.append(_白底(图[max(0, round(上 - 高 * 0.1)):max(1, round(下 + 高 * 0.1)), max(0, round(左 - 高 * 往左)):max(1, round(右 + 2))], 倍, 14))
    宽 = max(块.shape[1] for 块 in 块们)
    返回 = 引擎(np.vstack([cv2.copyMakeBorder(块, 0, 0, 0, 宽 - 块.shape[1], cv2.BORDER_CONSTANT, value=(255, 255, 255)) for 块 in 块们]))
    字们, 顶 = (返回[0] if isinstance(返回, tuple) else 返回) or [], 0
    for 序, 块 in enumerate(块们):
        底 = 顶 + 块.shape[0]
        这行 = sorted((min(float(点[0]) for 点 in 字[0]), str(字[1])) for 字 in 字们 if 顶 <= _中心(字)[1] < 底)
        中 = _补全.search("".join("".join(文 for _, 文 in 这行).split()).replace("時", "时"))
        果[序], 顶 = 中.groups() if 中 else None, 底
    return 果


def _中心(项) -> tuple[float, float]:
    xs, ys = [float(点[0]) for 点 in 项[0]], [float(点[1]) for 点 in 项[0]]
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2


__all__ = ["找行", "读时间", "重读", "换掉读花的", "重读顶部", "补开头数字"]
