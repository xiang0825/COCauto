"""这一本升到几成、还差什么、能不能升大本营（纯计算，不点屏幕）。

用户 2026-12-22 定：稳稳升到这一本的全部上限，才可以升大本营，不可以速本。
每一本的上限来自 资源/账号/游戏编号.json（每一级要几本）和 建筑资料.json（每一本能建几座）。

- 门槛：建筑、城墙、陷阱、英雄、兵种、法术、攻城器械、战宠全部到顶，没有漏建，没有正在升的，
  才放行；档案太旧、读不到也不放行。升大本营没有回头路，拿不准就不升。
- 装备靠矿石慢慢攒、帮手要宝石，两样只显示，不卡升本。
- 评分：等级加起来 ÷ 上限加起来，按类别加权，满分 100。
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import time

from 模块 import 知识库, 账号档案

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
    from 模块.账号接管 import _高本合并防御

    return 名 in 要宝石的 or (本 >= 16 and 名 in _高本合并防御)


def _按那一本算(档, 本: int) -> float:
    """拿现在的等级去比更低一本的上限：前面的本有没有升满再上来。"""
    有 = 总 = 0.0
    for 类, 重 in 权重.items():
        表 = 每本上限(本).get(类, {})
        类有 = 类总 = 0
        for 名, (几座, 最高) in 表.items():
            级们 = sorted((min(项.等级, 最高) for 项 in 档.某类(类) if 项.名称 == 名 for _ in range(项.数量)), reverse=True)
            if _不算漏建(名, 档.大本营):
                几座 = min(几座, len(级们))
            类有 += sum(级们[:几座])
            类总 += 几座 * 最高
        if 类总:
            有 += 重 * 类有 / 类总
            总 += 重
    return 有 / 总 if 总 else 1.0


def _评语(分: int, 满了: bool) -> str:
    if 满了:
        return "这一本全满了，可以升大本营"
    for 线, 话 in ((90, "快满了"), (75, "升得很稳"), (60, "有点赶，慢慢补"), (0, "升本升快了，先把这一本补起来")):
        if 分 >= 线:
            return 话
    return ""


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
    return 本级评价(档.大本营, 分, _评语(分, not 升本缺口(档, 现在)), 相当, 类别们, 各本)


# ---------------------------------------------------------------- 升本门槛
def 没满的(档, 现在: float | None = None) -> list[str]:
    """已有的东西里没到这一本上限的、正在升的。活动兵、超级兵没有自己的上限，不算。"""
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
                缺.append(f"{项.名称}升级中")
            elif 项.等级 < 最高:
                缺.append(f"{项.名称}未满")
    return list(dict.fromkeys(缺))


def 升本缺口(档, 现在: float | None = None) -> list[str]:
    """空列表才可以升大本营。"""
    现在 = time.time() if 现在 is None else 现在
    if 档 is None:
        return ["读不到账号档案"]
    if not 每本上限(档.大本营)["建筑"]:
        return ["读不到每一本的上限资料"]
    缺 = []
    本们 = [项 for 项 in 档.某类("建筑") if 项.名称 == "大本营"]
    if len(本们) != 1 or 本们[0].等级 != 档.大本营:
        缺.append("大本营等级待核实")
    elif (本们[0].完成时间 or 0) > 现在:
        缺.append("大本营升级中")
    if 档.大本营 >= 知识库.最高大本营:
        缺.append("已经是最高本")
    缺 += 没满的(档, 现在)
    for 类 in 升本要满的:
        有 = {}
        for 项 in 档.某类(类):
            有[项.名称] = 有.get(项.名称, 0) + 项.数量
        for 名, (几座, _) in 每本上限(档.大本营).get(类, {}).items():
            if 有.get(名, 0) < 几座 and not _不算漏建(名, 档.大本营):
                缺.append(f"{名}数量待核实（应有{几座}）")
    return list(dict.fromkeys(缺))


def 可以升大本营(现在: float | None = None) -> tuple[bool, str]:
    """动手升级前的最后一道门：（能不能升, 一句话原因）。"""
    现在 = time.time() if 现在 is None else 现在
    try:
        档 = 账号档案.读取最新()
        if 档 is not None and 现在 - 档.时间 > 档案最久秒:
            return False, "账号档案超过一天没更新，不确定是不是全满了"
        缺 = 升本缺口(档, 现在)
    except Exception as 异常:
        return False, f"核对这一本进度出错（{type(异常).__name__}）"
    if 缺:
        return False, f"{档.大本营 if 档 else '这一'} 本还有 {len(缺)} 样没升满（{'、'.join(缺[:4])}{'…' if len(缺) > 4 else ''}）"
    return True, f"{档.大本营} 本全部升满了"


def 不认识的(档) -> list[str]:
    """游戏新出、资料表还没有的东西：不卡升本（活动兵也长这样），但要让用户看到没算进去。"""
    return sorted({项.名称 for 类 in 升本要满的 for 项 in 档.某类(类) if 项.名称.startswith("未收录")})


def 去掉大本营(名单, 说=None) -> list:
    """工人名单里的大本营，这一本没全满就拿掉。说：把原因告诉用户的函数。"""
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
