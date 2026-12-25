"""把游戏“以 JSON 格式导出村庄数据”解析成看得懂的账号档案。

来源是官方导出（设置 → 更多设置 → 数据导出 → 复制），不是认图：等级、数量、升级剩余
秒数都是准的。导出里没有金币圣水数量，资源由主页识别另外提供。
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from 工具包.识别参数 import 资源候选目录

_来源键 = (
    "buildings", "traps", "heroes", "units", "siege_machines", "spells", "pets", "equipment",
    "guardians", "helpers", "buildings2", "traps2", "units2", "heroes2",
)
类别顺序 = ("英雄", "建筑", "城墙", "陷阱", "兵种", "攻城器械", "法术", "战宠", "装备", "守卫", "帮手")
占用工人类别 = {"建筑", "英雄", "陷阱", "城墙"}
研究类别 = {"兵种", "攻城器械", "法术"}
工人小屋编号 = (1000015, 1000064)      # 建筑工人小屋、小博木屋
历史最多份数 = 120


class 导出格式错误(ValueError):
    """剪贴板里不是村庄导出数据。"""


@dataclass
class 条目:
    编号: int
    名称: str
    类别: str
    世界: str
    等级: int
    数量: int = 1
    上限: int | None = None      # 当前大本营能升到的最高级；资料没收录时为 None
    完成时间: float | None = None

    @property
    def 还差(self) -> int:
        return max(0, (self.上限 or 0) - self.等级)


@dataclass
class 档案:
    标签: str
    时间: int
    大本营: int
    夜世界大本营: int
    条目: list[条目] = field(default_factory=list)
    帮手冷却: dict[str, float] = field(default_factory=dict)      # 名称 → 可用时间
    未收录: list[int] = field(default_factory=list)

    def 某类(self, 类别: str, 世界: str = "主世界") -> list[条目]:
        return [项 for 项 in self.条目 if 项.类别 == 类别 and 项.世界 == 世界]

    def 升级中(self, 现在: float | None = None) -> list[条目]:
        现在 = time.time() if 现在 is None else 现在
        return sorted((项 for 项 in self.条目 if (项.完成时间 or 0) > 现在), key=lambda 项: 项.完成时间)

    def 工人(self, 现在: float | None = None) -> tuple[int, int]:
        """（空闲, 总数）。"""
        总数 = sum(项.数量 for 项 in self.条目 if 项.编号 in 工人小屋编号)
        忙 = sum(项.世界 == "主世界" and 项.类别 in 占用工人类别 for 项 in self.升级中(现在))
        return max(0, 总数 - 忙), 总数

    def 实验室空闲(self, 现在: float | None = None) -> bool:
        return not any(项.世界 == "主世界" and 项.类别 in 研究类别 for 项 in self.升级中(现在))

    def 战宠小屋空闲(self, 现在: float | None = None) -> bool:
        return not any(项.类别 == "战宠" for 项 in self.升级中(现在))

    def 可用英雄(self, 现在: float | None = None) -> list[条目]:
        忙 = {id(项) for 项 in self.升级中(现在)}
        return [项 for 项 in self.某类("英雄") if id(项) not in 忙]

    def 进度(self, 类别: str, 世界: str = "主世界") -> float | None:
        """已有等级 ÷ 当前本可达等级；只算资料收录的，没有则 None。"""
        项们 = [项 for 项 in self.某类(类别, 世界) if 项.上限]
        总 = sum(项.上限 * 项.数量 for 项 in 项们)
        return sum(min(项.等级, 项.上限) * 项.数量 for 项 in 项们) / 总 if 总 else None


@lru_cache(maxsize=1)
def 编号表() -> dict[int, dict]:
    for 目录 in 资源候选目录():
        文件 = Path(目录) / "资源" / "账号" / "游戏编号.json"
        if 文件.is_file():
            return {int(键): 值 for 键, 值 in json.loads(文件.read_text(encoding="utf-8")).items()}
    return {}


def _上限(资料: dict, 本: int, 等级: int) -> int | None:
    级 = 资料.get("级") or []
    可达 = [序 for 序, 需本 in enumerate(级, 1) if 需本 <= 本]
    # 资料比游戏旧时，账号可能已经超过表里的上限。
    return max(max(可达), 等级) if 可达 else None


def 解析(文本: str) -> 档案:
    """导出文本 → 档案；不是村庄导出，或者里面有读不懂的内容，就抛 导出格式错误。"""
    try:
        return _解析(文本)
    except 导出格式错误:
        raise
    except (TypeError, ValueError, AttributeError, KeyError, OverflowError) as 异常:
        raise 导出格式错误("村庄数据里有读不懂的内容") from 异常


def _解析(文本: str) -> 档案:
    try:
        数据 = json.loads(文本)
    except (TypeError, ValueError) as 异常:
        raise 导出格式错误("不是 JSON") from 异常
    if not isinstance(数据, dict) or not str(数据.get("tag", "")).startswith("#") or not isinstance(
        数据.get("buildings"), list
    ):
        raise 导出格式错误("不是村庄导出数据")
    时间 = int(数据.get("timestamp") or time.time())
    表 = 编号表()

    def 等级(键, 编号):
        return next((int(项.get("lvl") or 0) for 项 in 数据.get(键) or [] if 项.get("data") == 编号), 0)

    结果 = 档案(str(数据["tag"]), 时间, 等级("buildings", 1000001), 等级("buildings2", 1000034))
    for 键 in _来源键:
        世界 = "夜世界" if 键.endswith("2") else "主世界"
        本 = 结果.夜世界大本营 if 世界 == "夜世界" else 结果.大本营
        for 项 in 数据.get(键) or []:
            if not isinstance(项, dict) or "data" not in 项:
                continue
            编号 = int(项["data"])
            资料 = 表.get(编号)
            if 资料 is None:
                结果.未收录.append(编号)
                资料 = {"名": f"未收录（{编号}）", "类": {
                    "units": "兵种", "spells": "法术", "heroes": "英雄", "pets": "战宠", "equipment": "装备",
                    "traps": "陷阱", "guardians": "守卫", "helpers": "帮手",
                }.get(键.rstrip("2"), "建筑")}
            类 = "攻城器械" if 键 == "siege_machines" else "城墙" if 资料["名"] == "城墙" else 资料["类"]
            结果.条目.append(条目(
                编号, 资料["名"], 类, 世界, int(项.get("lvl") or 0), int(项.get("cnt") or 1),
                _上限(资料, 本, int(项.get("lvl") or 0)), 时间 + float(项["timer"]) if 项.get("timer") else None,
            ))
            if 键 == "helpers":
                结果.帮手冷却[资料["名"]] = 时间 + float(项.get("helper_cooldown") or 0)
    结果.未收录 = sorted(set(结果.未收录))
    return 结果


def 空闲提醒(档: 档案, 现在: float | None = None) -> list[str]:
    """现在就能做、没在做的事；只提醒，不代表程序会去点。"""
    现在 = time.time() if 现在 is None else 现在
    行 = []
    空闲, 总数 = 档.工人(现在)
    if 空闲:
        行.append(f"有 {空闲}/{总数} 个工人空着")
    if 档.实验室空闲(现在):
        行.append("实验室空着")
    if 档.某类("战宠") and 档.战宠小屋空闲(现在):
        行.append("战宠小屋空着")
    for 名, 可用时间 in 档.帮手冷却.items():
        if 可用时间 <= 现在:
            行.append(f"{名}今天还能用")
    return 行


def 提醒文字(档: 档案 | None, 现在: float | None = None, 最久小时: float = 24) -> str:
    """主界面提醒条用的一句话；档案太旧就不提醒（用户可能已经自己安排了）。"""
    现在 = time.time() if 现在 is None else 现在
    if 档 is None or 现在 - 档.时间 > 最久小时 * 3600:
        return ""
    提醒 = 空闲提醒(档, 现在)
    return "、".join(提醒) + f"（{time.strftime('%H:%M', time.localtime(档.时间))} 读取）" if 提醒 else ""


def 变化(旧: 档案, 新: 档案) -> list[str]:
    """两次档案之间升了什么。数量类按 名称+等级 汇总比较。"""
    def 汇总(档):
        表: dict[tuple, int] = {}
        for 项 in 档.条目:
            键 = (项.世界, 项.类别, 项.名称)
            表[键] = 表.get(键, 0) + 项.等级 * 项.数量
        return 表
    前, 后 = 汇总(旧), 汇总(新)
    return [
        f"{'夜世界·' if 世界 == '夜世界' else ''}{名} +{后[(世界, 类, 名)] - 前.get((世界, 类, 名), 0)} 级"
        for 世界, 类, 名 in 后 if 后[(世界, 类, 名)] > 前.get((世界, 类, 名), 0)
    ]


# ---------------------------------------------------------------- 保存
def 档案目录() -> Path:
    from 模块 import 多账号隔离
    return 多账号隔离.当前账号档案目录(创建=False)


def 保存(文本: str, 目录: Path | None = None) -> 档案:
    """先解析成功才落盘：最新.json + 每天最后一份历史。"""
    档 = 解析(文本)
    目录 = Path(目录 or 档案目录())
    目录.mkdir(parents=True, exist_ok=True)
    日 = time.strftime("%Y%m%d", time.localtime(档.时间))
    for 名 in (f"历史_{日}.json", "最新.json"):
        临时 = 目录 / f".{名}.tmp"
        临时.write_text(文本, encoding="utf-8")
        临时.replace(目录 / 名)
    for 旧 in sorted(目录.glob("历史_*.json"))[:-历史最多份数]:
        旧.unlink(missing_ok=True)
    return 档


def 读取最新(目录: Path | None = None) -> 档案 | None:
    try:
        return 解析((Path(目录 or 档案目录()) / "最新.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):      # 编码坏了也算（导出格式错误 是 ValueError）
        return None


def 自己几本(目录: Path | None = None) -> int | None:
    """这个号现在几本；没导出过档案返回 None。文件没变就用上次读的（挑对手时每个对手都会问）。"""
    文件 = Path(目录 or 档案目录()) / "最新.json"
    try:
        键 = (str(文件), 文件.stat().st_mtime)
    except OSError:
        return None
    if _几本缓存.get("键") != 键:
        档 = 读取最新(目录)
        _几本缓存.update(键=键, 本=int(档.大本营) if 档 and 档.大本营 else None)
    return _几本缓存["本"]


_几本缓存: dict = {}


# 没到这个本数，游戏里还没有这样东西，不用去找（rc385：2 本号一件件找了几分钟）
几本才有 = {
    "treasury": 3, "hero_journey": 7, "helper_assign": 9, "alchemist": 9, "capital_forge_free": 6, "craft_event": 6,
    "equipment_upgrade": 8, "super_troop": 11, "army_slots": 5, "medal_potion": 6, "pet_upgrade": 14, "clan_request": 3,
    "trader_free": 6,                                    # 6 本以前商人的位置只有一块卷起来的地毯（rc395：2 本号白找了 6 次）
    "clan_games": 6, "capital_donate": 6, "capital_raid": 6, "event": 6, "ranked_battle": 7,
    "night_develop_upgrade": 4, "night_lab_research": 4,
    "night_star_bonus": 4, "night_resource": 4,          # 去夜世界的船要到 4 本以后才修得好（rc387：2 本号 25 分钟里找船找了近 5 分钟）
}


def 还没解锁(键: str) -> int:
    """这个号还没到能做这件事的本数时返回要几本；认不出自己几本时返回 0（照做）。"""
    要 = 几本才有.get(键, 0)
    return 要 if 要 > (自己几本() or 99) else 0


小村子最高本 = 6


def 是小村子() -> bool:
    """6 本以下：村子小、兵栏常常只有一两张卡，照大村子量出来的规矩（靠边、好不好偷、至少两张卡）都不合用。"""
    return 0 < (自己几本() or 99) <= 小村子最高本


def 读取上一天(档: 档案, 目录: Path | None = None) -> 档案 | None:
    """同一个账号、比 ``档`` 更早一天的最近一份。"""
    日 = time.strftime("%Y%m%d", time.localtime(档.时间))
    for 文件 in sorted(Path(目录 or 档案目录()).glob("历史_*.json"), reverse=True):
        if 文件.stem[3:] >= 日:
            continue
        try:
            旧 = 解析(文件.read_text(encoding="utf-8"))
        except (OSError, ValueError):      # 编码坏了也算（导出格式错误 是 ValueError）
            continue
        if 旧.标签 == 档.标签:
            return 旧
    return None
