"""空跑看守：不管什么原因，连着几轮没干成事就不准原地重复；老是白跑的那件事自动歇，越白跑歇得越久。

12/24 09:00～10:40 主号一轮一轮地进夜世界又出来，112 轮一场没打。那次是「满仓不打」撞上「满仓也要学习试打」，
以前撞过别的，以后还会撞新的。用户：「这种低级错误不可以犯」。所以这里不管原因，只看结果：
- 一整轮：打没打、刷没刷墙、派没派工人、竞赛动没动。连着三轮都没有＝空转，马上换号；换不了就歇着，不再 15 秒一轮。
- 一件事：花了时间却没成果就记一趟白跑，歇十分钟、半小时、一小时……成一次就清零。按账号存库，重开也记得。
- 长期记忆（rc383）：出门时是什么情况、去了几趟、白跑几趟，一直记着；歇够了、过了几天、重开程序都不忘。
  下次又是同样的情况，大脑排先后时看得到，聊天里也问得到。
只算账，不碰画面。读不到记录时一律当「干成了」，宁可少拦，不误拦。
"""
from __future__ import annotations

import time
from typing import Any

from 工具包.异常记录 import 记录当前异常

记录键 = "idle_watch"
几轮算空转, 手上有事几轮算 = 3, 6
主号空转多久去一次 = 3600.0          # 主号空转时，离开副号满这么久才再去（没活派也去打两把，但不能老待在那边）
空转过多久不回去 = 1800.0           # 刚在那个号上空转过，看守不会半小时内又把人送回去
算一趟最少秒 = 20.0                 # 看一眼就回来的不算白跑
太久重新数 = 12 * 3600.0
账留几天 = 14
记得几趟, 记得几天, 几趟才算数, 常白跑线 = 12, 45, 3, 0.6       # 同样情况下的老账：满十二趟就把旧的减半，新的更算数
分 = 60.0
歇法: dict[str, tuple[float, ...]] = {
    "main_resource": (0, 10 * 分, 30 * 分, 60 * 分),          # 打资源是本行，头一回不歇
    "event": (10 * 分, 30 * 分),                             # 竞赛有时限，别歇过头
    "学习试打": (30 * 分, 60 * 分, 120 * 分, 240 * 分),
    "空档练打法": (10 * 分, 30 * 分, 60 * 分),
}
平常歇法 = (10 * 分, 30 * 分, 60 * 分, 120 * 分, 240 * 分)
名们 = {"main_resource": "打资源", "night_resource": "去夜世界", "night_star_bonus": "夜世界拿星", "event": "竞赛任务", "ranked_battle": "打排位",
       "main_star_bonus": "每日星星", "学习试打": "满仓时试新打法", "空档练打法": "满仓时练打法"}


def _表(值: Any) -> dict:
    return 值 if isinstance(值, dict) else {}


def _数(值: Any) -> float | None:
    return float(值) if isinstance(值, (int, float)) and not isinstance(值, bool) else None


# ------------------------------------------------------------------ 一轮有没有干成事

def 现况(状态: Any, 现在: float | None = None) -> dict[str, Any]:
    """跟上一轮比要用到的几个数；读不出来是空的。"""
    from 模块 import 大脑

    if not isinstance(状态, dict) or not 状态:
        return {}
    现在 = time.time() if 现在 is None else 现在
    try:
        工, 师 = _表(状态.get("工人状态")), _表(状态.get("夜世界工人状态"))
        return {**大脑.记下现状(状态, 现在), "黑油": _表(状态.get("家乡资源")).get("黑油"), "局": {键: _情况(键, 状态) for 键 in 名们},
                "闲": [_数(工.get("空闲工人")), _数(工.get("实验室空闲")), _数(师.get("空闲"))]}
    except Exception:
        记录当前异常()
        return {}


def 干成了(前: dict[str, Any], 后: dict[str, Any]) -> str:
    """两次之间做成了什么；空的＝一件都没有。"""
    from 模块 import 大脑

    if not 前 or not 后:
        return "说不准"
    话 = 大脑.看结果(前, 后)
    if 话 not in ("一场没打成", "几乎没变化"):
        return 话.replace("一场没打成、", "")
    if any(甲 is not None and 乙 is not None and 乙 < 甲 for 甲, 乙 in zip(前["闲"], 后["闲"])):
        return "派了活"
    if 后.get("竞赛单") != 前.get("竞赛单"):
        return "接了竞赛任务"
    for 名, 少 in (("金币", 100_000), ("圣水", 100_000), ("黑油", 5_000), ("夜金币", 50_000), ("夜圣水", 50_000)):
        甲, 乙 = _数(前.get(名)), _数(后.get(名))
        if 甲 is not None and 乙 is not None and 甲 - 乙 >= max(少, 0.01 * 甲):
            return f"花掉了{名.replace('夜', '夜世界')}"
    return ""


def 歇多久(轮数: int) -> float:
    """换不了号的时候：一分钟、两分钟、四分钟。再久游戏会自己断线。"""
    return 0.0 if 轮数 < 几轮算空转 else min(240.0, 60.0 * 2 ** (轮数 - 几轮算空转))


# ------------------------------------------------------------------ 一件事老是白跑

def _局面(键: str, 状态: Any) -> list[bool]:
    """跟「做不做得成」有关的几样；变了就不用再歇（仓库花掉了、大师空出来了）。"""
    状态 = _表(状态)

    def 满(哪: str) -> list[bool]:
        资 = _表(状态.get(哪))
        限 = _表(资.get("储罐参考上限"))
        return [bool(_数(资.get(名)) is not None and _数(限.get(名)) and 资[名] >= 0.95 * 限[名]) for 名 in ("金币", "圣水")]

    夜 = [*满("夜世界资源"), bool(_表(状态.get("夜世界工人状态")).get("空闲"))]
    return 夜 if 键.startswith("night") else 满("家乡资源") + (夜 if 键 in ("学习试打", "空档练打法") else [])


def _情况(键: str, 状态: Any) -> str:
    return "".join("1" if 样 else "0" for 样 in _局面(键, 状态))


def _情况话(键: str, 情况: str) -> str:
    """「01」这种写成话。"""
    样 = [位 == "1" for 位 in 情况]

    def 仓(哪: str, 金: bool, 水: bool) -> str:
        return f"{哪}{'满着' if 金 and 水 else '金币满着' if 金 else '圣水满着' if 水 else '装得下'}"

    段 = [仓("主世界", *样[:2])] if not 键.startswith("night") and len(样) >= 2 else []
    夜 = 样[:3] if 键.startswith("night") else 样[2:5]
    if len(夜) == 3:
        段 += [仓("夜世界", *夜[:2]), "大师闲着" if 夜[2] else "大师都忙"]
    return "、".join(段)


def _记住(老: Any, 情况: str, 花了: float, 成: bool, 现在: float) -> dict[str, list[float]]:
    """同样情况的老账加一趟：情况 → [几趟, 白跑几趟, 花了几秒, 上次什么时候]。"""
    账 = {名: 值 for 名, 值 in _表(老).items() if _是一天(值) and len(值) == 4 and 0 <= 现在 - 值[3] < 记得几天 * 86400}
    趟, 白, 秒, _ = 账.get(情况, [0, 0, 0, 0])
    if 趟 >= 记得几趟:
        趟, 白, 秒 = 趟 / 2, 白 / 2, 秒 / 2
    账[情况] = [round(趟 + 1, 2), round(白 + (not 成), 2), round(秒 + 花了), int(现在)]
    return 账


def _是一天(值: Any) -> bool:
    return isinstance(值, list) and len(值) in (3, 4) and all(_数(项) is not None and 项 >= 0 for 项 in 值)      # 早先记的只有三项


def _读(数据库) -> dict[str, Any]:
    from 模块.公共 import 日常公共

    return {键: 条 for 键, 条 in _表(日常公共.读取任务记录(数据库, 记录键)).items() if isinstance(条, dict)}


def _写(数据库, 账: dict[str, Any]) -> None:
    from 模块.公共 import 日常公共

    日常公共.写入任务记录(数据库, 记录键, 账)


def 记一趟(数据库, 键: str, 花了: float, 成: bool, 状态: Any = None, 下个完工: float = 0.0, 现在: float | None = None,
        抢回: float = 0.0, 出门时: str = "") -> tuple[float, int]:
    """返回（要歇几秒，连着白跑几趟）。``下个完工``：那边最快有东西升完的时刻，歇也只歇到那时候。

    每件事每天的（几趟, 白跑几趟, 花了几秒, 抢回多少金币圣水）留 14 天，聊天里问得到时间花在哪。
    ``出门时``：去之前的情况（``现况`` 里的「局」）；记到那种情况的老账上，不是回来以后的情况。
    """
    现在 = time.time() if 现在 is None else 现在
    if not 成 and 花了 < 算一趟最少秒:
        return 0.0, 0
    账 = _读(数据库)
    条, 日 = 账.get(键) or {}, time.strftime("%Y-%m-%d", time.localtime(现在))
    连 = 0 if 成 else (int(_数(条.get("连着")) or 0) if 0 <= 现在 - float(_数(条.get("上次")) or 0) < 太久重新数 else 0) + 1
    表 = 歇法.get(键, 平常歇法)
    歇 = 0.0 if 成 else 表[min(连, len(表)) - 1]
    if 歇 and 下个完工 > 现在:
        歇 = min(歇, 下个完工 + 30 - 现在)
    日们 = {名: 值 for 名, 值 in _表(条.get("日")).items() if _是一天(值)}
    趟, 白, 秒, 抢 = [*日们.get(日, [0, 0, 0]), 0][:4]
    日们[日] = [趟 + 1, 白 + (not 成), round(秒 + 花了), round(抢 + max(0.0, 抢回))]
    账[键] = {"连着": 连, "上次": 现在, "歇到": 现在 + 歇 if 歇 else 0.0, "局面": _局面(键, 状态), "日": dict(sorted(日们.items())[-账留几天:]),
             "记得": _记住(条.get("记得"), 出门时 or _情况(键, 状态), 花了, 成, 现在)}
    _写(数据库, 账)
    return 歇, 连


def 歇着(数据库, 键: str, 状态: Any = None, 现在: float | None = None) -> float:
    """还要歇几秒；局面变了就不用再歇。"""
    现在 = time.time() if 现在 is None else 现在
    try:
        条 = _读(数据库).get(键) or {}
        剩 = float(_数(条.get("歇到")) or 0) - 现在
        if not 0 < 剩 <= max(歇法.get(键, 平常歇法)):              # 时间改过、坏记录：不当真
            return 0.0
        return 剩 if 状态 is None or 条.get("局面") == _局面(键, 状态) else 0.0
    except Exception:
        记录当前异常()
        return 0.0


def 不用歇了(数据库, 键们) -> None:
    """玩家叫去做的，马上去。"""
    账 = _读(数据库)
    if any(账.get(键, {}).get("歇到") for 键 in 键们):
        _写(数据库, {键: {**条, "歇到": 0.0, "连着": 0} if 键 in 键们 else 条 for 键, 条 in 账.items()})


def 记得(数据库, 状态: Any, 现在: float | None = None) -> dict[str, tuple[int, int]]:
    """现在这种情况下，以前每件事去过几趟、白跑几趟：键 → （几趟, 白跑几趟）；不到三趟的不说。"""
    现在 = time.time() if 现在 is None else 现在
    出: dict[str, tuple[int, int]] = {}
    try:
        for 键, 条 in (_读(数据库) if _表(状态) else {}).items():
            值 = _表(条.get("记得")).get(_情况(键, 状态))
            if _是一天(值) and len(值) == 4 and 值[0] >= 几趟才算数 and 0 <= 现在 - 值[3] < 记得几天 * 86400:
                出[键] = round(值[0]), round(值[1])
    except Exception:
        记录当前异常()
    return 出


def 记得的话(数据库, 现在: float | None = None) -> list[str]:
    """给人看：哪种情况下去做哪件事老是白跑，以后尽量不去。"""
    现在 = time.time() if 现在 is None else 现在
    出 = []
    try:
        for 键, 条 in _读(数据库).items():
            for 情况, 值 in _表(条.get("记得")).items():
                if _是一天(值) and len(值) == 4 and 值[0] >= 几趟才算数 and 值[1] >= 常白跑线 * 值[0] and 0 <= 现在 - 值[3] < 记得几天 * 86400:
                    出.append((值[1], f"{_情况话(键, 情况)}时{名们.get(键, 键)}，{round(值[0])} 趟有 {round(值[1])} 趟白跑"))
    except Exception:
        记录当前异常()
    return [话 for _, 话 in sorted(出, reverse=True)]


def 歇着的话(数据库, 现在: float | None = None) -> str:
    """聊天用：「去夜世界（连着 3 趟没干成，歇到 10:30）」。"""
    现在 = time.time() if 现在 is None else 现在
    try:
        return "；".join(f"{名们.get(键, 键)}（连着 {int(条.get('连着') or 0)} 趟没干成，歇到 {time.strftime('%H:%M', time.localtime(条['歇到']))}）"
                        for 键, 条 in _读(数据库).items() if 歇着(数据库, 键, None, 现在) > 0)
    except Exception:
        记录当前异常()
        return ""


def 时间账(数据库, 几天: int = 3, 现在: float | None = None) -> list[tuple[str, int, int, float, float]]:
    """最近几天每件事（名字, 几趟, 白跑几趟, 几小时, 抢回多少），花得多的在前。"""
    现在 = time.time() if 现在 is None else 现在
    起 = time.strftime("%Y-%m-%d", time.localtime(现在 - (几天 - 1) * 86400))
    出 = []
    for 键, 条 in _读(数据库).items():
        列 = [[*值, 0][:4] for 日, 值 in _表(条.get("日")).items() if 日 >= 起 and _是一天(值)]
        趟, 白, 秒, 抢 = (sum(行[i] for 行 in 列) for i in range(4))
        if 趟:
            出.append((名们.get(键, 键), int(趟), int(白), 秒 / 3600, float(抢)))
    return sorted(出, key=lambda 项: -项[3])


def 时间账话(数据库, 现在: float | None = None) -> str:
    """聊天用：「打资源 42 趟共 9.3 小时，一小时抢回约 1100 万；去夜世界 12 趟共 1.1 小时，2 趟白跑」。"""
    try:
        段 = [f"{名} {趟} 趟共 {时:.1f} 小时" + (f"，一小时抢回约 {抢 / 时 / 1e4:,.0f} 万" if 抢 > 0 and 时 >= 0.5 else "")
             + (f"，{白} 趟白跑" if 白 else "") for 名, 趟, 白, 时, 抢 in 时间账(数据库, 3, 现在)[:4] if 时 >= 0.1]
        return "；".join(段)
    except Exception:
        记录当前异常()
        return ""


__all__ = ["记得", "记得的话", "常白跑线", "时间账", "时间账话", "现况", "干成了", "歇多久", "记一趟", "歇着", "不用歇了", "歇着的话", "几轮算空转", "手上有事几轮算", "空转过多久不回去", "算一趟最少秒", "名们"]
