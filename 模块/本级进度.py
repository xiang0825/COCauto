"""这一本升到几成、还差什么、能不能升大本营（纯计算，不点屏幕）。

用户 2026-12-22 定：稳稳升到这一本的全部上限，才可以升大本营，不可以速本；当晚补一句：
影响不大的可以先跳过，升本以后再补回来。
每一本的上限来自 资源/账号/游戏编号.json（每一级要几本）和 建筑资料.json（每一本能建几座）。

- 门槛：建筑、城墙、陷阱、英雄全部到顶，没有漏建，没有正在升的，才放行；档案太旧、读不到也不放行。
  升大本营没有回头路，拿不准就不升。
- 可以先跳过的只有研究所和战宠小屋那边（一次只能升一样，16 本全部研究完要两年多）：
  最近 100 场打仗用不到的兵种、法术；攻城器械有 1 种满级就行，战宠有 4 只满级就行（一场上 4 个英雄）。
  跳过的升本后照样排队研究。读不到打仗记录就不跳，照旧全部要满。
- 装备靠矿石慢慢攒、帮手要宝石，两样只显示，不卡升本。
- 评分：等级加起来 ÷ 上限加起来，按类别加权，满分 100。
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
import time

from 工具包.识别参数 import 资源候选目录
from 模块 import 知识库, 账号档案
from 模块.公共.建筑常量 import 高本合并防御

升本要满的 = ("建筑", "城墙", "陷阱", "英雄", "兵种", "法术", "攻城器械", "战宠")
权重 = {"建筑": 35, "英雄": 20, "兵种": 12, "城墙": 10, "战宠": 10, "法术": 6, "陷阱": 5, "攻城器械": 2}
不用升的 = frozenset({"大本营", "精制台", "帮手小屋"})      # 大本营自己、季节临时建筑、帮手（宝石）
要宝石的 = frozenset({"建筑工人小屋"})      # 第 3～5 个工人要花宝石，少了不算漏建，只看等级
档案最久秒 = 24 * 3600
算满 = 0.95      # 这一本的上限做到九成五，就算这一本满了


@lru_cache(maxsize=1)
def _建筑资料() -> dict:
    from 模块.新手成长模拟 import 读取建筑资料

    return 读取建筑资料()


@lru_cache(maxsize=1)
def _研究英雄资料() -> dict:
    """{名称: {"几级": [秒数, 费用, 资源]}}：兵种、法术、攻城器械、英雄、战宠。"""
    for 目录 in 资源候选目录():
        文件 = Path(目录) / "资源" / "账号" / "研究英雄资料.json"
        if 文件.is_file():
            return json.loads(文件.read_text(encoding="utf-8"))["资料"]
    return {}


def 花什么(名: str) -> str:
    """这个英雄、兵种升级花哪种资源（金币、圣水、黑油）；不认得是空的。"""
    return next((str(价[2]) for 价 in _研究英雄资料().get(名, {}).values() if len(价) > 2 and 价[2]), "")


# 谁在排队：建筑和英雄都占工人，研究所、战宠小屋各自一次只能升一样
排队 = {"建筑": "工人", "城墙": "工人", "陷阱": "工人", "英雄": "工人",
      "兵种": "研究所", "法术": "研究所", "攻城器械": "研究所", "战宠": "战宠小屋"}


@lru_cache(maxsize=32)
def 每本上限(本: int) -> dict[str, dict[str, tuple[int, int]]]:
    """{类别: {名称: (最多几座, 最高几级)}}。兵种、英雄这些只有一份。"""
    结果: dict[str, dict[str, tuple[int, int]]] = {类: {} for 类 in 升本要满的}
    资料 = _建筑资料()
    for 项 in 账号档案.编号表().values():
        if 项["村"] != "主世界" or 项["名"] in 不用升的:
            continue
        类 = "城墙" if 项["名"] == "城墙" else 项["类"]
        if 类 in ("兵种", "法术", "攻城器械"):      # 编号表里还有超级兵和节日活动兵，那些不用升
            常驻 = 知识库._找(项["名"])
            if 常驻 is None or 常驻.大本营 is None or 常驻.大本营 > 本:
                continue
            类 = 常驻.种类
        级 = 项.get("级") or [详["需要本"] for 详 in (资料.get(项["名"], {}).get("等级") or {}).values()]
        最高 = sum(需本 <= 本 for 需本 in 级)
        if 类 not in 结果 or not 最高:
            continue
        几座 = 1
        if 类 in ("建筑", "城墙", "陷阱"):
            几座 = int((资料.get(项["名"], {}).get("数量上限") or {}).get(str(本), 1) or 0)
        if 几座:
            结果[类][项["名"]] = (几座, 最高)
    return 结果


@dataclass(frozen=True)
class 类别进度:
    类别: str
    等级: int
    上限: int
    没满: tuple[str, ...]      # 「加农炮 7→21 ×5」

    @property
    def 占比(self) -> float:
        return self.等级 / self.上限 if self.上限 else 1.0


@dataclass(frozen=True)
class 本级评价:
    大本营: int
    分数: int
    评语: str
    相当于: int                # 前面哪一本真的升满了
    类别们: tuple[类别进度, ...]
    各本: tuple[tuple[int, float], ...]      # (几本, 那一本的上限做到几成)
    还差: tuple[str, ...]      # 升大本营前还差什么；空的就可以升
    工期: dict[str, int]      # 工人 / 研究所 / 战宠小屋 → 升满这一本还要多少秒（工人是全部人加起来）
    费用: dict[str, int]
    先跳过: tuple[str, ...] = ()      # 没满、但打仗用不到，不挡升本，以后再补


def _真上限(项) -> int:
    """档案里没写上限的（小队训练营）查每本上限；还是没有就是 0。"""
    return int(项.上限 or 0)


def _分类(档, 类: str, 本: int) -> 类别进度:
    表 = 每本上限(本).get(类, {})
    有, 总, 没满, 座数 = 0, 0, [], {}
    for 项 in 档.某类(类):
        if 项.名称 in 不用升的:
            continue
        最高 = _真上限(项) or 表.get(项.名称, (0, 0))[1]
        座数[项.名称] = 座数.get(项.名称, 0) + 项.数量
        if not 最高:
            continue
        有 += min(项.等级, 最高) * 项.数量
        总 += 最高 * 项.数量
        if 项.等级 < 最高:
            没满.append(f"{项.名称} {项.等级}→{最高}" + (f" ×{项.数量}" if 项.数量 > 1 else ""))
    for 名, (几座, 最高) in 表.items():
        缺 = 几座 - 座数.get(名, 0)
        if 缺 > 0 and not _不算漏建(名, 本):
            总 += 最高 * 缺
            没满.append(f"{名} 还没有" + (f" ×{缺}" if 缺 > 1 else ""))
    return 类别进度(类, 有, 总, tuple(没满))


def _不算漏建(名: str, 本: int) -> bool:
    """高本把加农炮、箭塔两座并成一座；工人小屋要宝石。少了都不是漏建。"""
    return 名 in 要宝石的 or (本 >= 16 and 名 in 高本合并防御)


def 各类按那一本(档, 本: int) -> dict[str, float]:
    """拿现在的等级去比某一本的上限，每一类做到几成。"""
    结果 = {}
    for 类 in 权重:
        类有 = 类总 = 0
        for 名, (几座, 最高) in 每本上限(本).get(类, {}).items():
            级们 = sorted((min(项.等级, 最高) for 项 in 档.某类(类) if 项.名称 == 名 for _ in range(项.数量)), reverse=True)
            if _不算漏建(名, 档.大本营):
                几座 = min(几座, len(级们))
            类有 += sum(级们[:几座])
            类总 += 几座 * 最高
        if 类总:
            结果[类] = 类有 / 类总
    return 结果


def _按那一本算(档, 本: int) -> float:
    各类 = 各类按那一本(档, 本)
    总 = sum(权重[类] for 类 in 各类)
    return sum(权重[类] * 占 for 类, 占 in 各类.items()) / 总 if 总 else 1.0


@dataclass(frozen=True)
class 对照行:
    名称: str
    等级: int                  # 0 = 还没有
    数量: int
    最高: int                  # 那一本最高几级；0 = 资料里没有
    项: object = None          # 档案里的那一项；还没有的是 None


def 对照(档, 类: str, 本: int) -> list[对照行]:
    """这一类每样东西跟某一本的上限比；还没造、没解锁的也列出来。差得多的排前面。"""
    表, 行们, 座数 = 每本上限(本).get(类, {}), [], {}
    for 项 in 档.某类(类):
        最高 = 表.get(项.名称, (0, 0))[1]
        if 本 == 档.大本营:
            最高 = _真上限(项) or 最高
        elif not 最高:             # 那一本还没有这样东西
            continue
        座数[项.名称] = 座数.get(项.名称, 0) + 项.数量
        行们.append(对照行(项.名称, 项.等级, 项.数量, 最高, 项))
    for 名, (几座, 最高) in 表.items():
        缺 = 几座 - 座数.get(名, 0)
        if 缺 > 0 and not _不算漏建(名, 档.大本营):
            行们.append(对照行(名, 0, 缺, 最高))
    return sorted(行们, key=lambda 行: (-(行.最高 - 行.等级), 行.名称))


def _评语(分: int, 上一本: float, 相当: int, 满了: bool, 最高本: bool = False, 跳过: int = 0) -> str:
    """分数低不一定是升快了：刚升上来、上一本是满的，也只有几十分。所以看上一本满没满。"""
    if 满了 and 最高本 and not 跳过:
        return "全部满级了"
    if 满了 and not 最高本:
        return f"要紧的都满了，可以升大本营（{跳过} 样以后再补）" if 跳过 else "这一本全满了，可以升大本营"
    if 上一本 >= 算满:
        return "快满了" if 分 >= 90 else "底子扎实，接着往上升"
    if 上一本 >= 0.8:
        return "有一点赶，上一本还差一些没补完"
    return f"以前升本太快，实力相当于满 {相当} 本，正在补"


def 剩余工期(档, 跳过=()) -> tuple[dict[str, int], dict[str, int]]:
    """升到这一本上限，（工人、研究所、战宠小屋各要多少秒, 各种资源还要多少）。资料里没有的、跳过的不算。"""
    资料, 费 = _建筑资料(), {}
    工期 = {"工人": 0, "研究所": 0, "战宠小屋": 0}
    for 类, 谁 in 排队.items():
        表 = 每本上限(档.大本营).get(类, {})
        if 类 not in ("建筑", "城墙", "陷阱"):
            有 = {项.名称: 项.等级 for 项 in 档.某类(类)}
            for 名, (_, 最高) in 表.items():
                if 名 in 跳过:
                    continue
                等级表 = _研究英雄资料().get(名, {})
                for 级 in range(有.get(名, 0) + 1, 最高 + 1):
                    时, 钱, 资源 = 等级表.get(str(级)) or (0, 0, "")
                    工期[谁] += 时
                    if 资源:
                        费[资源] = 费.get(资源, 0) + 钱
            continue
        级们 = {}
        for 项 in 档.某类(类):
            级们.setdefault(项.名称, []).extend([项.等级] * 项.数量)
        for 名, (几座, 最高) in 表.items():
            有 = 级们.get(名, [])
            if not _不算漏建(名, 档.大本营):
                有 = 有 + [0] * (几座 - len(有))
            等级表 = 资料.get(名, {}).get("等级") or {}
            for 现 in 有:
                for 级 in range(现 + 1, 最高 + 1):
                    项 = 等级表.get(str(级)) or {}
                    工期[谁] += int(项.get("秒数") or 0)
                    if 项.get("资源"):
                        费[项["资源"]] = 费.get(项["资源"], 0) + int(项.get("费用") or 0)
    return 工期, 费


def 评价(档, 现在: float | None = None) -> 本级评价:
    类别们 = tuple(项 for 项 in (_分类(档, 类, 档.大本营) for 类 in 升本要满的) if 项.上限)
    重 = sum(权重[项.类别] for 项 in 类别们)
    分 = int(100 * sum(权重[项.类别] * 项.占比 for 项 in 类别们) / 重) if 重 else 0
    各本 = tuple((本, _按那一本算(档, 本)) for 本 in range(2, 档.大本营 + 1))
    相当 = 1
    for 本, 占 in 各本:
        if 占 < 算满:
            break
        相当 = 本
    缺, 跳过 = 升本还差什么(档, 现在)
    缺 = [样 for 样 in 缺 if 样 != 已是最高本]
    上一本 = 各本[-2][1] if len(各本) > 1 else 1.0
    工期, 费 = 剩余工期(档, 可先跳过的(档, 平时出战(档)))
    return 本级评价(档.大本营, 分, _评语(分, 上一本, 相当, not 缺, 档.大本营 >= 知识库.最高大本营, len(跳过)),
                相当, 类别们, 各本, tuple(缺), 工期, 费, tuple(跳过))


# ---------------------------------------------------------------- 升本门槛
看最近几场 = 100
算用得到 = 0.1      # 十场里有一场用到，就算平时在用
满级几只战宠 = 4      # 一场上 4 个英雄，各带一只
_出战缓存: dict = {}


def 平时出战(档=None) -> frozenset[str] | None:
    """这个档案的号最近 100 场主世界战斗里常用的兵种和法术（程序里的叫法）。场次太少、读不到返回 None。"""
    from 模块 import 多账号隔离
    from 模块.学习 import 战斗档案

    try:
        账号 = 多账号隔离.按标签找槽(多账号隔离.读取索引(), getattr(档, "标签", "")) or 战斗档案.当前账号键()
        目录 = 战斗档案.档案目录()
        if 目录 is None:
            return None
        信息 = (目录 / 战斗档案.文件名).stat()
        键 = (str(目录), 账号, 信息.st_mtime, 信息.st_size)
        if _出战缓存.get("键") != 键:
            _出战缓存.update(键=键, 用=_数出战(战斗档案.读取(目录, 账号=账号)[-看最近几场:]))
        return _出战缓存["用"]
    except (OSError, ValueError):
        return None


def _数出战(场们: list[dict]) -> frozenset[str] | None:
    if len(场们) < 30:
        return None
    次 = {}
    for 场 in 场们:
        投 = 场.get("投放") if isinstance(场.get("投放"), dict) else {}
        名们 = {知识库.程序名(段.split("x")[0]) for 段 in str(场.get("阵容") or "").split("+") if 段}
        for 键 in 投:
            种, _, 名 = str(键).partition("_")
            if 种 == "法术" and 名:
                名们.add(知识库.程序名(名 if 名.endswith("法术") else 名 + "法术"))
        for 名 in 名们:
            次[名] = 次.get(名, 0) + 1
    return frozenset(名 for 名, 几 in 次.items() if 几 >= len(场们) * 算用得到)


def 可先跳过的(档, 用得到: frozenset[str] | None) -> set[str]:
    """研究所和战宠小屋里打仗用不到的，没满也不挡升本。不知道平时用什么，就一样都不跳。"""
    if not 用得到:
        return set()
    本 = 档.大本营
    跳 = {名 for 类 in ("兵种", "法术") for 名 in {*每本上限(本).get(类, {}), *(项.名称 for 项 in 档.某类(类))}
         if 知识库.程序名(名) not in 用得到 and 知识库.程序名(名).removeprefix("超级") not in
         {用.removeprefix("超级") for 用 in 用得到}}
    for 类, 要几个 in (("攻城器械", 1), ("战宠", 满级几只战宠)):
        表 = 每本上限(本).get(类, {})
        满 = [项 for 项 in 档.某类(类) if 项.等级 >= (_真上限(项) or 表.get(项.名称, (0, 99))[1])]
        if len(满) >= min(要几个, len(表)):
            跳 |= {*表, *(项.名称 for 项 in 档.某类(类))}
        else:      # 差几个，就只等等级最高的那几个
            近 = sorted((项 for 项 in 档.某类(类) if 项 not in 满), key=lambda 项: -项.等级)
            等 = {项.名称 for 项 in 近[:要几个 - len(满)]}
            if len(满) + len(等) >= min(要几个, len(表)):
                跳 |= set(表) - 等
    return 跳


def 没满的(档, 现在: float | None = None) -> list[str]:
    """已有的东西里没到这一本上限的、正在升的。活动兵、超级兵没有自己的上限，不算。"""
    return [话 for _, 话 in _没满的(档, 现在)]


def 要紧没满的(档, 现在: float | None = None) -> list[str]:
    可跳 = 可先跳过的(档, 平时出战(档))
    return [话 for 名, 话 in _没满的(档, 现在) if 名 not in 可跳]


def _没满的(档, 现在: float | None = None) -> list[tuple[str, str]]:
    现在 = time.time() if 现在 is None else 现在
    缺 = []
    for 类 in 升本要满的:
        表 = 每本上限(档.大本营).get(类, {})
        for 项 in 档.某类(类):
            if 项.名称 in 不用升的:
                continue
            最高 = _真上限(项) or 表.get(项.名称, (0, 0))[1]
            if not 最高:
                continue      # 活动兵、小博木屋这些没有等级表的不用升；见 不认识的()
            if (项.完成时间 or 0) > 现在:
                缺.append((项.名称, f"{项.名称}升级中"))
            elif 项.等级 < 最高:
                缺.append((项.名称, f"{项.名称}未满"))
    return list(dict.fromkeys(缺))


已是最高本 = "已经是最高本"


def 升本缺口(档, 现在: float | None = None) -> list[str]:
    """空列表才可以升大本营。"""
    return 升本还差什么(档, 现在)[0]


def 升本还差什么(档, 现在: float | None = None) -> tuple[list[str], list[str]]:
    """（挡着升本的, 没满但可以升本以后再补的）。"""
    现在 = time.time() if 现在 is None else 现在
    if 档 is None:
        return ["读不到账号档案"], []
    if not 每本上限(档.大本营)["建筑"]:
        return ["读不到每一本的上限资料"], []
    缺, 跳过, 可跳 = [], [], 可先跳过的(档, 平时出战(档))
    本们 = [项 for 项 in 档.某类("建筑") if 项.名称 == "大本营"]
    if len(本们) != 1 or 本们[0].等级 != 档.大本营:
        缺.append("大本营等级待核实")
    elif (本们[0].完成时间 or 0) > 现在:
        缺.append("大本营升级中")
    if 档.大本营 >= 知识库.最高大本营:
        缺.append(已是最高本)
    for 名, 话 in _没满的(档, 现在):
        (跳过 if 名 in 可跳 else 缺).append(话)
    for 类 in 升本要满的:
        有 = {}
        for 项 in 档.某类(类):
            有[项.名称] = 有.get(项.名称, 0) + 项.数量
        for 名, (几座, _) in 每本上限(档.大本营).get(类, {}).items():
            if 有.get(名, 0) < 几座 and not _不算漏建(名, 档.大本营):
                (跳过 if 名 in 可跳 else 缺).append(f"{名}还没有" if 名 in 可跳 else f"{名}数量待核实（应有{几座}）")
    return list(dict.fromkeys(缺)), list(dict.fromkeys(跳过))


def 可以升大本营(现在: float | None = None) -> tuple[bool, str]:
    """动手升级前的最后一道门：（能不能升, 一句话原因）。"""
    现在 = time.time() if 现在 is None else 现在
    try:
        档 = 账号档案.读取最新()
        if 档 is not None and 现在 - 档.时间 > 档案最久秒:
            return False, "账号档案超过一天没更新，不确定是不是全满了"
        缺, 跳过 = 升本还差什么(档, 现在)
    except Exception as 异常:
        return False, f"核对这一本进度出错（{type(异常).__name__}）"
    if 缺:
        return False, f"{档.大本营 if 档 else '这一'} 本还有 {len(缺)} 样没升满（{'、'.join(缺[:4])}{'…' if len(缺) > 4 else ''}）"
    return True, (f"{档.大本营} 本要紧的都升满了，{len(跳过)} 样打仗用不到的升本后再补（{'、'.join(跳过[:4])}…）" if 跳过
                  else f"{档.大本营} 本全部升满了")


def 不认识的(档) -> list[str]:
    """游戏新出、资料表还没有的东西：不卡升本（活动兵也长这样），但要让用户看到没算进去。"""
    return sorted({项.名称 for 类 in 升本要满的 for 项 in 档.某类(类) if 项.名称.startswith("未收录")})


def 去掉大本营(名单, 说=None) -> list:
    """工人名单里的大本营，这一本要紧的没全满就拿掉。说：把原因告诉用户的函数。"""
    名单 = list(名单 or [])
    if not any(是大本营(名) for 名 in 名单):
        return 名单
    可以, 原因 = 可以升大本营()
    if 可以:
        return 名单
    if 说 is not None:
        说(f"先不升大本营：{原因}")
    return [名 for 名 in 名单 if not 是大本营(名)]


def 是大本营(名称) -> bool:
    文 = str(名称 or "").replace("營", "营")
    return "大本营" in 文 and "建筑大师" not in 文 and "建築大師" not in 文
