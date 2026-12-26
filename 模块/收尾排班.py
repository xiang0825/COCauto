"""部落战、部落竞赛快结束前，每个号都回去看一轮：还有没有机会能用。只看记录，不碰画面。

用户 12/23 19:2x：「部落战还是部落竞赛，倒数半个小时的时候程序就要去看一轮还有机会打什么的」，首页也要有倒计时。
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from 工具包.异常记录 import 记录当前异常
from 模块 import 部落战排班
from 模块.部落战排班 import 提前回来秒, 最后半小时

战记录键, 战侦察键, 战状态键, 竞赛记录键 = "clan_war_attack", "clan_war_scout", "clan_war_state", "部落竞赛检查记录"
战地图键 = "clan_war_map"      # 任务流程/日常/部落战.py 看战争地图的记录
竞赛来不及秒 = 300
竞赛打完手上的秒 = 900          # 手上的竞赛任务还没做完：留到这时候，再去看别的号
一期秒 = 10 * 86400      # 一期六、七天，两期的结束隔一个月；记录比这更早就是上一期的
看过算数 = ("已接任务", "已有任务", "无可接任务", "已满分")


@dataclass(frozen=True)
class 事:
    名: str                       # 部落战 / 部落竞赛
    截止: float
    还能做: str                   # 「还剩 1 次进攻」「积分 9100/10000」；空的＝没什么可做了
    该在场: bool = False           # 现在就该在这个号上


def 竞赛截止(现在: float | None = None) -> float:
    """这一期部落竞赛几点结束；不在进行中返回 0。"""
    from datetime import datetime

    from 模块.公共.活动日历 import 当前活动状态

    现在 = time.time() if 现在 is None else 现在
    try:
        果 = 当前活动状态("部落竞赛", datetime.fromtimestamp(现在).astimezone())
        return float(round((现在 + float(果.距结束秒)) / 60) * 60) if 果.状态 == "进行中" and 果.距结束秒 else 0.0
    except Exception:
        记录当前异常()
        return 0.0


def 竞赛最后一轮看过(记录: dict, 截止: float) -> bool:
    return abs(float(记录.get("最后一轮") or 0) - 截止) < 3600


def 竞赛打满到(记录, 现在: float | None = None, 竞赛到: float | None = None) -> float:
    """这一期已经拿满分：返回几点结束，结束前都不用再去看；没满、不在这一期返回 0。

    用户 12/26：「活动打满了就不用再去看了，除非结束领奖的时候才看」。以前每 6 小时打开一次面板，
    副号还先去军队页翻一遍能不能换兵。
    """
    记录, 现在 = 记录 if isinstance(记录, dict) else {}, time.time() if 现在 is None else 现在
    if not _竞赛满了(记录):
        return 0.0
    到 = 竞赛截止(现在) if 竞赛到 is None else 竞赛到
    几时满 = _几时满(记录)
    return 到 if 到 > 现在 and 到 - 一期秒 <= 几时满 <= 现在 + 60 else 0.0


def _几时满(记录: dict) -> float:
    return float((记录.get("时间") if 记录.get("结果") == "已满分" else 记录.get("个人积分时间")) or 0)


def 竞赛现在有得做(记录, 现在: float | None = None) -> bool:
    """满分了、或者手上没单又还没到再看的时候，就是没得做。没看过、记录是上个月的，当有得做。

    12/23 21:28 副号刚满分，21:45 大脑还把竞赛任务排第一。
    """
    记录, 现在 = 记录 if isinstance(记录, dict) else {}, time.time() if 现在 is None else 现在
    if 现在 - float(记录.get("时间") or 0) > 7 * 86400:
        return True
    if _竞赛满了(记录, 竞赛截止(现在)):
        return False
    return 记录.get("结果") != "无可接任务" or float(记录.get("下次检查时间") or 0) <= 现在


def _竞赛满了(记录: dict, 到: float = 0.0) -> bool:
    """``到``：这一期几点结束。分数会一直留在记录里，是上一期的就不算。"""
    分 = 记录.get("个人积分")
    if 到 and 0 < _几时满(记录) < 到 - 一期秒:
        return False
    return 记录.get("结果") == "已满分" or bool(isinstance(分, (list, tuple)) and len(分) == 2 and 分[1] and 分[0] >= 分[1])


def 事们(状态: dict[str, Any], 现在: float, *, 打部落战: bool, 做竞赛: bool, 竞赛到: float | None = None) -> list[事]:
    """这个号的部落战、部落竞赛还有多久、还有什么可做。``状态``：运行时状态或换号时存的快照。"""
    日 = 状态.get("日常任务记录") if isinstance(状态.get("日常任务记录"), dict) else {}
    果 = []
    战, 侦, 打 = (日.get(键) if isinstance(日.get(键), dict) else {} for 键 in (战状态键, 战侦察键, 战记录键))
    截止 = float(侦.get("战斗截止") or 0)
    if 截止 <= 现在 and 战.get("状态") == "战斗日" and 战.get("来源") == "部落战地图":
        截止 = float(战.get("截止") or 0) - 900                 # 还没侦察过对手；它多记了一刻钟
    if 截止 > 现在 and 战.get("状态") in ("战斗日", "准备日") and 截止 - 现在 <= 2 * 86400:
        同场 = 打 if abs(float(打.get("战斗截止") or 0) - 截止) <= 3 * 3600 else {"战斗截止": 截止}
        开打 = 截止 - 24 * 3600
        剩 = 部落战排班.剩几次(同场)
        if 开打 > 现在:
            果.append(事("部落战开打", 开打, "准备日"))
        else:
            果.append(事("部落战", 截止, f"还剩 {剩} 次进攻" if 剩 else "", 打部落战 and 部落战排班.该在场(同场, 现在)))
    赛 = 状态.get(竞赛记录键) if isinstance(状态.get(竞赛记录键), dict) else {}
    到 = 竞赛截止(现在) if 竞赛到 is None else 竞赛到
    if 到 > 现在 and 赛:
        分 = 赛.get("个人积分") if isinstance(赛.get("个人积分"), (list, tuple)) else None
        满 = _竞赛满了(赛, 到)
        在窗口 = 到 - 最后半小时 - 提前回来秒 <= 现在 < 到 - 竞赛来不及秒
        手上有 = bool(赛.get("当前任务")) and 现在 < 到 - 竞赛打完手上的秒
        果.append(事("部落竞赛", 到, "" if 满 else f"积分 {分[0]}/{分[1]}" if 分 and len(分) == 2 else "还没读到积分",
                   做竞赛 and not 满 and 在窗口 and (手上有 or not 竞赛最后一轮看过(赛, 到))))
    return 果


def 没参战(状态: dict[str, Any], 现在: float) -> bool:
    """部落在打，这个号没进名单（观战）。"""
    日 = 状态.get("日常任务记录") if isinstance(状态.get("日常任务记录"), dict) else {}
    战 = 日.get(战状态键) if isinstance(日.get(战状态键), dict) else {}
    return 战.get("状态") == "观战" and float(战.get("截止") or 0) > 现在


def 约好的(槽们: list[dict[str, Any]], 读事们, 现在: float | None = None) -> tuple[dict[str, Any], str] | None:
    """别的号到点要回去看一轮：返回（那个号, 为什么）。正在别处玩的、不参加轮流的不去。先结束的先去，部落战优先。"""
    现在 = time.time() if 现在 is None else 现在
    到点的 = []
    for 槽 in 槽们:
        if 槽.get("当前") or 槽.get("轮流") is False or float(槽.get("让开到") or 0) > 现在:
            continue
        到点的 += [(件.名 != "部落战", 件.截止, 槽.get("主号") is not True, 序, 槽, 件)
                 for 序, 件 in enumerate(读事们(槽["槽键"])) if 件.该在场]
    if not 到点的:
        return None
    *_, 槽, 件 = min(到点的, key=lambda 项: 项[:4])
    return 槽, f"{件.名}还有 {(件.截止 - 现在) / 60:.0f} 分钟结束，那边{件.还能做}，回去看一轮"


__all__ = ["事", "事们", "竞赛截止", "竞赛打满到", "竞赛最后一轮看过", "没参战", "约好的"]
