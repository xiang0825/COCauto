"""OCR checks shared by the normal-building and hero upgrade submit buttons."""

import re

from 工具包.商店安全词 import (
    _繁简表,
    _英文边界危险词正则,
    _规范文本,
    商店付费危险词,
)

_危险词 = (
    "宝石", "寶石",
    "立即完成", "马上完成", "馬上完成", "立刻完成",
    "使用宝石", "使用寶石",
    "补足", "補足",
    "不足",
    "缺少",
    "重置",
    "购买", "購買",
    "加速",
    "跳过", "跳過",
    "reset",
    "boost",
    "gem",
    "gems",
    "skip",
    "finish",
) + 商店付费危险词
_货币词 = {
    "dark_elixir": ("暗黑重油", "黑暗重油", "暗黑油", "黑油", "darkelixir"),
    "elixir": ("圣水", "聖水", "elixir"),
    "gold": ("金币", "金幣", "gold"),
}

_没成的窗 = re.compile(
    r"[资資]源不足|(?:缺少|补足|补齐|購买|购买).{0,6}(?:[资資]源|金币|圣水|黑油|重油)|(?:工人|大师).{0,8}(?:都在忙|都很忙|正忙|忙碌)|没有空闲的?(?:建筑)?(?:工人|大师)")


def 确认后没成(OCR结果) -> str:
    """点完绿色确认以后，弹出来的是「缺资源，用宝石补足」或「工人都在忙」就返回那句话，不是返回空的。

    rc383：以前只看升级窗还在不在；换成了这种窗也当提交成功，账本就多一个没在升的。
    """
    for 项 in OCR结果 or ():
        try:
            文 = str(项[1] or "").replace(" ", "").translate(_繁简表)
        except (TypeError, IndexError):
            continue
        if _没成的窗.search(文):
            return 文[:30]
    return ""


_危险词_规范 = tuple(dict.fromkeys(_规范文本(词) for 词 in _危险词))


from 工具包.商店安全词 import 匹配商店付费危险词 as 匹配商店付费危险词  # noqa: F401  # 兼容旧模块导入路径
from 工具包.商店安全词 import 商店付费危险词_规范 as 商店付费危险词_规范  # noqa: F401  # 兼容旧模块导入路径
def 匹配升级危险词(文本) -> str | None:
    """命中统一升级/商店危险词时返回命中词，否则返回 None。"""
    原始 = str(文本 or "")
    规范 = _规范文本(原始)
    if 规范:
        for 词 in _危险词_规范:
            if 词 and 词 in 规范:
                return 词
    边界命中 = _英文边界危险词正则.search(原始)
    if 边界命中:
        return 边界命中.group(0).lower()
    return None
_货币词_规范 = {
    类型: tuple(dict.fromkeys(_规范文本(词) for 词 in 词组))
    for 类型, 词组 in _货币词.items()
}


def _解析框(识别项):
    try:
        框 = 识别项[0]
        xs = [float(点[0]) for 点 in 框]
        ys = [float(点[1]) for 点 in 框]
        if not xs or not ys:
            return None
        return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    except (TypeError, ValueError, IndexError):
        return None


def _在区域(中心, 区域) -> bool:
    return bool(
        中心
        and 区域[0] <= 中心[0] <= 区域[2]
        and 区域[1] <= 中心[1] <= 区域[3]
    )


def 定位安全升级按钮(
    OCR结果,
    按钮区域: tuple[int, int, int, int],
    费用区域: tuple[int, int, int, int],
    按钮标签: set[str] | frozenset[str],
) -> tuple[int, int] | None:
    """只返回带明确资源货币、金额和非宝石按钮文字的 OCR 坐标。

    费用框必须与按钮处在同一张资源卡片内。若 OCR 只读到数字或只读到
    按钮文字，或者卡片同时像多种货币，都按不安全处理。
    """
    项目 = []
    for 项 in OCR结果 or []:
        if not isinstance(项, (list, tuple)) or len(项) < 2:
            continue
        中心 = _解析框(项)
        if 中心 is None:
            continue
        原始文本 = str(项[1] or "")
        文本 = _规范文本(原始文本)
        项目.append((中心, 文本, 原始文本))

    # 宝石/立即完成文字落在拟点击资源卡片内时，不能让邻近的短 OCR
    # 结果掩盖它。另一张独立的宝石卡片位于安全区域之外，不影响资源卡。
    if any(
        _在区域(中心, 按钮区域) and 匹配升级危险词(原始文本) is not None
        for 中心, _文本, 原始文本 in 项目
    ):
        return None

    标签 = {_规范文本(文本) for 文本 in 按钮标签}
    按钮候选 = [
        中心 for 中心, 文本, _原始 in 项目
        if 文本 in 标签 and _在区域(中心, 按钮区域)
    ]
    if len(按钮候选) != 1:
        return None
    按钮中心 = 按钮候选[0]

    货币证据 = []
    金额证据 = []
    for 中心, 文本, 原始文本 in 项目:
        if not _在区域(中心, 费用区域):
            continue
        if 匹配升级危险词(原始文本) is not None:
            return None
        命中货币 = {
            类型
            for 类型, 词组 in _货币词_规范.items()
            if any(词 in 文本 for 词 in 词组)
        }
        if 命中货币:
            货币证据.append((中心, 命中货币))
        数字 = re.sub(r"\D", "", 文本)
        if len(数字) >= 3:
            金额证据.append((中心, 数字))

    货币类型 = {类型 for _, 类型组 in 货币证据 for 类型 in 类型组}
    if len(货币类型) != 1:
        return None
    if not any(
        abs(金额中心[0] - 货币中心[0]) <= 180
        and abs(金额中心[1] - 货币中心[1]) <= 90
        for 货币中心, _ in 货币证据
        for 金额中心, _ in 金额证据
    ):
        return None

    return round(按钮中心[0]), round(按钮中心[1])


def 费用数字发红(hsv, 项列表, bx1, by1, bx2, by2, 阈值: float = 0.15) -> bool:
    """看绿色确认钮里最上面那个价格（现价）的 OCR 框本身红不红。

    rc248：以前把整条 128×52 的费用带一起算红色比例，红字价格只占
    其中一小块（实机约 0.05），永远到不了 0.12，资源不够也照点，结果
    弹出「缺少资源，用宝石补足」（12/18 00:13 研究飞龙差 475 万圣水）。
    只看现价的字框：红字约 0.30，白字 0；下面那行划线原价约 0.09，不看。
    ``项列表`` 元素为 (x1, y1, x2, y2, cx, cy, 文)，坐标与 ``hsv`` 同一画布。
    """
    现价 = None
    for 项 in 项列表 or ():
        try:
            x1, y1, x2, y2, cx, cy, 文 = 项
        except (TypeError, ValueError):
            continue
        if not ((bx1 - 12) <= cx <= (bx2 + 12) and (by1 - 8) <= cy <= (by2 + 8)):
            continue
        if len(re.sub(r"\D", "", str(文))) < 3:
            continue
        if 现价 is None or cy < 现价[5]:
            现价 = 项
    if 现价 is None:
        return False
    x1, y1, x2, y2 = (int(round(值)) for 值 in 现价[:4])
    框 = hsv[max(0, y1):max(0, y2) + 1, max(0, x1):max(0, x2) + 1]
    if getattr(框, "size", 0) == 0:
        return False
    # rc296：打折版确认窗（现价下面有划线原价）的红字偏粉，实机 S=119~128，
    # 原来要求 130 就当成白字，圣水不够照点，弹出宝石补足窗（12/18 23:40）。
    红 = (
        ((框[:, :, 0] <= 10) | (框[:, :, 0] >= 170))
        & (框[:, :, 1] >= 90) & (框[:, :, 2] >= 130)
    )
    return float(红.mean()) >= 阈值
