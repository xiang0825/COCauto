"""战斗中“选择一项奖励！”三选一弹窗的解析与选择策略。

2026-12 的“战斗选项”活动会在摧毁率达到里程碑时，在战场上弹出三张
奖励卡片（活动材料 / 资源 / 兵种）。弹窗出现期间战斗计时仍在走，旧逻辑
只阻断输入、等待结算，整场剩余时间都会被浪费。这里只做纯函数：从
800x600 逻辑坐标的 OCR 结果解析卡片，按固定优先级选出要点击的卡片。

选择优先级（分数越高越优先）：
1. 活动材料，且“您有 a/b”未满（或读不到上限）——兑换免费活动奖励；几种材料里先拿最缺的
   （12/18 实机三星后出现「符石 x67，0/250」，铸造活动一直卡在它，以前却选了 850/1000 的木材）；
2. 暗黑重油；
3. 金币/圣水（数量大的优先）；
4. 兵种/法术等其它卡片；
5. 仓库已满的金币/圣水、已满的活动材料。

rc289 起拿星时（``要兵``）兵种排第一：第三张永远是冰霜大雪怪、蛮羊骑士这类活动兵，选了
马上能放进这一场。12/18 这个号多数停在 30%~49%，差一点就有 1 星，却一直在拿满仓的金币。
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
_材料名 = ("木材", "石材", "黏土", "黏士", "符石")      # 副标题字小，常读不出来
_暗黑重油词 = ("暗黑重油", "黑油", "暗黑", "DARK")
_金币词 = ("金币", "GOLD")
_圣水词 = ("圣水", "ELIXIR")
_法术词 = ("奇袭", "法术", "药水", "SPELL")      # 「圣诞奇袭」是法术，不会自己打
战斗中标题最低Y = 140


@dataclass
class 奖励卡片:
    序号: int
    中心X: int
    名称: str = ""
    数量: int | None = None
    类型: str = "未知"
    已有: int | None = None
    上限: int | None = None
    已满: bool = False          # 左上角红色「已满！」
    文本: list[str] = field(default_factory=list)

    @property
    def 点击坐标(self) -> tuple[int, int]:
        return int(self.中心X), 卡片点击Y

    @property
    def 材料已满(self) -> bool:
        return self.已满 or (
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
        列 = min(卡片列表, key=lambda 卡: abs(卡.中心X - x))
        if 175 <= y <= 260 and "已满" in _规范(文本) and abs(列.中心X - x) <= 卡片半宽 + 6:
            列.已满 = True
            continue
        if not (290 <= y <= 500):
            continue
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
            elif any(词 in 名称 for 词 in _材料名):
                卡.类型 = "材料"
            elif any(词 in 名称 for 词 in _法术词):
                卡.类型 = "法术"
            elif 名称:
                卡.类型 = "兵种"
        结果.append(卡)
    return 结果


def 标记已满(卡片列表: Iterable[奖励卡片], 图像, 偏移: tuple[int, int] = (0, 0)) -> None:
    """看每张卡左上角有没有红色「已满！」角标。

    「您有 1000/1000」字小，常读成 10/1000、0/1000，满的反而会被当成最缺的。12/18 用 60 张
    实拍核对：满的红色像素都 ≥253，没满的全是 0。
    """
    import cv2

    if getattr(图像, "ndim", 0) != 3:
        return
    上 = max(0, 186 - 偏移[1])
    for 卡 in 卡片列表:
        左 = 卡.中心X - 66 - 偏移[0]
        块 = 图像[上:上 + 54, max(0, 左):max(0, 左 + 54)]
        if 块.size == 0:
            continue
        色 = cv2.cvtColor(块, cv2.COLOR_BGR2HSV)
        红 = ((色[:, :, 0] <= 6) | (色[:, :, 0] >= 174)) & (色[:, :, 1] > 150) & (色[:, :, 2] > 130)
        if int(红.sum()) >= 120:
            卡.已满 = True


def 在战斗中弹出(OCR结果: Iterable[Any], 偏移: tuple[int, int] = (0, 0)) -> bool:
    """战斗中弹的标题在 y≈106；打完三星才弹的在 y≈168，那时候选兵已经没用了。"""
    for 项 in OCR结果 or ():
        解析 = _OCR项(项)
        if 解析 is not None and 标题确认([项], 偏移):
            return 解析[1] + 偏移[1] < 战斗中标题最低Y
    return False


def 卡片分数(卡: 奖励卡片, 要兵: bool = False, 满的: Iterable[str] = ()) -> float:
    if 卡.类型 == "兵种" and 要兵 and not 卡.已满:
        return 110.0
    if 卡.类型 == "材料":
        if 卡.材料已满:
            return 10.0
        缺 = 1 - min(1.0, (卡.已有 or 0) / 卡.上限) if 卡.已有 is not None and 卡.上限 else 0.0
        return 100.0 + 9.0 * 缺
    if 卡.已满 or 卡.类型 in set(满的):
        return 12.0
    if 卡.类型 == "暗黑重油":
        return 80.0
    if 卡.类型 in {"金币", "圣水"}:
        # 数量只做同档内的平局裁决，不能跨档超过暗黑重油。
        return 60.0 + min(float(卡.数量 or 0), 9_999_999.0) / 10_000_000.0
    if 卡.类型 == "兵种":
        return 20.0
    return 15.0


def 选择奖励卡片(
    卡片列表: Iterable[奖励卡片], 要兵: bool = False, 满的: Iterable[str] = ()
) -> 奖励卡片 | None:
    卡片 = list(卡片列表 or ())
    if not 卡片:
        return None
    满的 = set(满的)
    return max(卡片, key=lambda 卡: (卡片分数(卡, 要兵, 满的), -卡.序号))


def 卡片说明(卡: 奖励卡片) -> str:
    片段 = [卡.类型, 卡.名称 or "?"]
    if 卡.数量 is not None:
        片段.append(f"x{卡.数量}")
    if 卡.已有 is not None:
        片段.append(f"已有{卡.已有}/{卡.上限}")
    if 卡.已满:
        片段.append("已满")
    return " ".join(片段)
