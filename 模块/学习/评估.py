"""把一场战斗换算成“在排位能拿几杯”，并汇总 2 星率和丢星原因。纯计算，不碰画面。

学习的目标是排位多拿星（用户 2026-12-13 定），所以分数直接用排位的算法：
3 星 40 杯；2 星 16 起，50% 以上每多 3% 加 1；1 星 5 起，每多 9% 加 1；0 星每 10% 一杯，最多 4。
来源 clash-of-clans.1337wiki.com（2026-12-13 查），报名后以游戏里显示的为准。
"""
from __future__ import annotations

import math

现在的打法 = "现在的打法"


def 是排位(项: dict) -> bool:
    """排位的对手强很多（平均摧毁 50% 对 67%），又只用最稳的那套打，不能拿来比做法好坏。

    rc342 以前没记这一项：排位不用搜敌，「搜了几个」是 0。
    """
    return bool(项["排位"]) if "排位" in 项 else 项.get("搜了几个") == 0


def 排位杯数(星数, 摧毁率) -> int | None:
    try:
        星, 毁 = int(星数), max(0, min(100, int(摧毁率)))
    except (TypeError, ValueError):
        return None
    if 星 >= 3:
        return 40
    if 星 == 2:
        return 16 + max(0, 毁 - 50) // 3
    if 星 == 1:
        return 5 + max(0, 毁 - 1) // 9
    return min(4, 毁 // 10)


def 丢星原因(星数, 摧毁率) -> str | None:
    """主世界三颗星：过 50%、打掉大本营、100%。所以星数和摧毁率就能推出丢的是哪颗。"""
    try:
        星, 毁 = int(星数), int(摧毁率)
    except (TypeError, ValueError):
        return None
    if 星 >= 3:
        return "没丢星"
    if 星 == 2:
        return "没全部摧毁"
    if 星 == 1:
        return "大本营没掉" if 毁 >= 50 else "不到一半"
    return "大本营没掉，也不到一半"


def 比例区间(中: int, 总: int) -> tuple[float, float]:
    """Wilson 95% 区间，场数少时也不会离谱。"""
    if 总 <= 0:
        return 0.0, 1.0
    z, p = 1.96, 中 / 总
    心 = (p + z * z / 2 / 总) / (1 + z * z / 总)
    半 = z * math.sqrt(p * (1 - p) / 总 + z * z / 4 / 总 / 总) / (1 + z * z / 总)
    return max(0.0, 心 - 半), min(1.0, 心 + 半)


def 汇总(记录们) -> dict:
    """一组战斗的成绩；没有星数或摧毁率的不算。"""
    有效 = [项 for 项 in 记录们 if 排位杯数(项.get("星数"), 项.get("摧毁率")) is not None]
    场 = len(有效)
    原因: dict[str, int] = {}
    for 项 in 有效:
        名 = 丢星原因(项["星数"], 项["摧毁率"])
        原因[名] = 原因.get(名, 0) + 1
    两星 = sum(int(项["星数"]) >= 2 for 项 in 有效)
    三星 = sum(int(项["星数"]) >= 3 for 项 in 有效)
    return {
        "场次": 场, "两星": 两星, "三星": 三星, "两星率": 两星 / 场 if 场 else 0.0,
        "两星区间": 比例区间(两星, 场),
        "平均杯": sum(排位杯数(项["星数"], 项["摧毁率"]) for 项 in 有效) / 场 if 场 else 0.0,
        "平均星": sum(int(项["星数"]) for 项 in 有效) / 场 if 场 else 0.0,
        "平均摧毁": sum(int(项["摧毁率"]) for 项 in 有效) / 场 if 场 else 0.0,
        "丢星": 原因,
    }


def 打法名(记录: dict) -> str:
    """旧记录没有打法字段；当时在做“清两边外围”的对比，用那个字段分开。"""
    if 记录.get("打法"):
        return str(记录["打法"])
    return "先清两边外围（已停用）" if 记录.get("清外围") in (True, "只清一边") else 现在的打法


def 按打法汇总(记录们) -> list[tuple[str, dict]]:
    组: dict[str, list] = {}
    for 项 in 记录们:
        组.setdefault(打法名(项), []).append(项)
    return sorted(((名, 汇总(项们)) for 名, 项们 in 组.items()), key=lambda 对: -对[1]["场次"])
