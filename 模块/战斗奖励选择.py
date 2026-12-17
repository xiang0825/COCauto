"""战斗中“选择一项奖励！”三选一弹窗的解析与选择策略。

2026-12 的“战斗选项”活动会在摧毁率达到里程碑时，在战场上弹出三张
奖励卡片（活动材料 / 资源 / 兵种）。弹窗出现期间战斗计时仍在走，旧逻辑
只阻断输入、等待结算，整场剩余时间都会被浪费。这里只做纯函数：从
800x600 逻辑坐标的 OCR 结果解析卡片，按固定优先级选出要点击的卡片。

选择优先级（分数越高越优先）：
1. 活动材料，且“您有 a/b”未满（或读不到上限）——兑换免费活动奖励；
2. 暗黑重油；
3. 金币/圣水（数量大的优先）；
4. 兵种/法术等其它卡片；
5. 已满的活动材料。
"""

from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import re
from dataclasses import dataclass, field
from typing import Any, Iterable

# 三张卡片在 800x600 逻辑画面里的横向中心与半宽（16:9 实拍样本测得：
# 左 178-306、中 337-466、右 497-625）。
卡片中心X = (242, 401, 561)
卡片半宽 = 64
卡片点击Y = 290
# 打完三星才弹出的奖励页，上面多了星星和「胜利」，标题和卡片都往下移：
# 标题 y≈168、数量 350、名称 400、「您有」487（战斗中弹出的是 106、327、378、461）。
标题最低Y = 190
标题区域 = (250, 80, 550, 标题最低Y)
OCR区域 = (150, 80, 650, 505)

_材料副标题 = ("活动货币", "活动材料", "EVENT")
_暗黑重油词 = ("暗黑重油", "黑油", "暗黑", "DARK")
_金币词 = ("金币", "GOLD")
_圣水词 = ("圣水", "ELIXIR")


@dataclass
class 奖励卡片:
    序号: int
    中心X: int
    名称: str = ""
    数量: int | None = None
    类型: str = "未知"
    已有: int | None = None
    上限: int | None = None
    文本: list[str] = field(default_factory=list)

    @property
    def 点击坐标(self) -> tuple[int, int]:
        return int(self.中心X), 卡片点击Y

    @property
    def 材料已满(self) -> bool:
        return (
            self.已有 is not None
            and self.上限 is not None
            # 上限末尾的 0 会漏读（实机“1000/1000”读成 1000/0、1000/100）。
            and self.已有 > 0
            and self.已有 >= self.上限
        )


def _规范(文本: Any) -> str:
    return re.sub(r"\s+", "", str(文本 or "")).upper()


def _OCR项(项: Any) -> tuple[float, float, str] | None:
    try:
        框, 文本 = 项[0], 项[1]
        xs = [float(点[0]) for 点 in 框]
        ys = [float(点[1]) for 点 in 框]
        return sum(xs) / len(xs), sum(ys) / len(ys), str(文本)
    except Exception:
        记录当前异常()
        return None


def 标题确认(OCR结果: Iterable[Any], 偏移: tuple[int, int] = (0, 0)) -> bool:
    """确认画面上方有“选择一项奖励”标题，排除结算动画误报。"""
    for 项 in OCR结果 or ():
        解析 = _OCR项(项)
        if 解析 is None:
            continue
        x, y, 文本 = 解析
        y += 偏移[1]
        t = _规范(文本)
        if y > 标题最低Y:
            continue
        if ("选择" in t and "奖励" in t) or "CHOOSEAREWARD" in t or "CHOOSEONE" in t:
            return True
    return False


def _解析数量(文本: str) -> int | None:
    t = _规范(文本).replace(",", "").replace("，", "")
    m = re.fullmatch(r"[X×]?(\d{1,9})", t)
    if not m:
        return None
    return int(m.group(1))


def 解析奖励卡片(
    OCR结果: Iterable[Any], 偏移: tuple[int, int] = (0, 0)
) -> list[奖励卡片]:
    """把 OCR 结果按三列分组成卡片；返回识别到名称或数量的卡片。"""
    卡片列表 = [奖励卡片(序号=i, 中心X=x) for i, x in enumerate(卡片中心X)]
    for 项 in OCR结果 or ():
        解析 = _OCR项(项)
        if 解析 is None:
            continue
        x, y, 文本 = 解析
        x += 偏移[0]
        y += 偏移[1]
        if not (290 <= y <= 500):
            continue
        列 = min(卡片列表, key=lambda 卡: abs(卡.中心X - x))
        if abs(列.中心X - x) > 卡片半宽 + 6:
            continue
        t = _规范(文本)
        if not t:
            continue
        列.文本.append(str(文本))
        比例 = re.search(r"(\d{1,7})\s*/\s*(\d{1,7})", t)
        if y >= 430:
            if 比例:
                列.已有, 列.上限 = int(比例.group(1)), int(比例.group(2))
            continue
        if any(词 in t for 词 in _材料副标题):
            列.类型 = "材料"
            continue
        数量 = _解析数量(t)
        if 数量 is not None:
            if 列.数量 is None and y < 355:
                列.数量 = 数量
            continue
        if 350 <= y <= 412 and not 列.名称:
            列.名称 = str(文本).strip()

    结果 = []
    for 卡 in 卡片列表:
        if not 卡.名称 and 卡.数量 is None:
            continue
        名称 = _规范(卡.名称)
        if 卡.已有 is not None:
            卡.类型 = "材料"
        if 卡.类型 != "材料":
            if any(词 in 名称 for 词 in _暗黑重油词):
                卡.类型 = "暗黑重油"
            elif any(词 in 名称 for 词 in _金币词):
                卡.类型 = "金币"
            elif any(词 in 名称 for 词 in _圣水词):
                卡.类型 = "圣水"
            elif 名称:
                卡.类型 = "兵种"
        结果.append(卡)
    return 结果


def 卡片分数(卡: 奖励卡片) -> float:
    if 卡.类型 == "材料":
        return 10.0 if 卡.材料已满 else 100.0
    if 卡.类型 == "暗黑重油":
        return 80.0
    if 卡.类型 in {"金币", "圣水"}:
        # 数量只做同档内的平局裁决，不能跨档超过暗黑重油。
        return 60.0 + min(float(卡.数量 or 0), 9_999_999.0) / 10_000_000.0
    if 卡.类型 == "兵种":
        return 20.0
    return 15.0


def 选择奖励卡片(卡片列表: Iterable[奖励卡片]) -> 奖励卡片 | None:
    卡片 = list(卡片列表 or ())
    if not 卡片:
        return None
    return max(卡片, key=lambda 卡: (卡片分数(卡), -卡.序号))


def 卡片说明(卡: 奖励卡片) -> str:
    片段 = [卡.类型, 卡.名称 or "?"]
    if 卡.数量 is not None:
        片段.append(f"x{卡.数量}")
    if 卡.已有 is not None:
        片段.append(f"已有{卡.已有}/{卡.上限}")
    return " ".join(片段)
