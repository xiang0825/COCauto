"""一台电脑轮流跑几个号：什么时候该换、换到哪个。只做判断，不碰画面。"""
from __future__ import annotations

import time
from typing import Any

时机_看情况, 时机_都忙, 时机_满仓, 时机_到点 = "AI 看情况", "工人和实验室都忙", "仓库也满了", "到时间就换"
换不成歇秒 = 1800.0
名单多久看一次 = 24 * 3600.0
# 手上有打到一半的竞赛任务、排位时最多再多待这么久
手上有事多待秒 = 3600.0
# 重点是主号：副号有活才去，去了把活派完就回，再怎样也只待半小时（竞赛、排位打到一半的再给半小时）。
# 12/23～12/24 量过：主号仓库满、工人全忙时副号一待就是三四个小时，三十小时里有一半多在副号（rc381）
副号最短秒, 副号最长秒, 副号有事多待秒 = 600.0, 1800.0, 1800.0
# 主号工人全忙、仓库又满，打来的一点都装不下，那边又真有工人闲着：不用待满一小时。12/25 08:43 就知道
# 新号两个工人闲着，还在主号白打到 09:16（rc392）。那边只是很久没看的，照旧待满
主号白打最短秒 = 1800.0


def _数(值) -> float:
    try:
        return float(值 or 0)
    except (TypeError, ValueError):
        return 0.0


def 轮到谁(槽们: list[dict[str, Any]], 现在: float) -> dict[str, Any] | None:
    """主号优先，其次最久没去看的那个；不参加轮流的、正在别处玩的不去。"""
    能去 = [项 for 项 in 槽们 if not 项.get("当前") and 项.get("轮流") is not False and _数(项.get("让开到")) <= 现在]
    return min(能去, key=lambda 项: (项.get("主号") is not True, _数(项.get("更新时间"))), default=None)


def 都忙着(状态: dict[str, Any], 设置, 现在: float) -> bool:
    """能派的工人都派了、实验室也在研究。人数是半小时前读的就不算数。"""
    工人 = 状态.get("工人状态") if isinstance(状态.get("工人状态"), dict) else {}
    if not 工人.get("工人总数") or not 0 <= 现在 - _数(工人.get("更新时间")) <= 1800:
        return False
    留 = 1 if getattr(设置, "留一个工人刷墙", False) is True else 0
    return int(_数(工人.get("空闲工人"))) <= 留 and int(_数(工人.get("实验室空闲"))) == 0


def 仓库满了(状态: dict[str, Any]) -> bool:
    资源 = 状态.get("家乡资源") if isinstance(状态.get("家乡资源"), dict) else {}
    上限 = 资源.get("储罐参考上限") if isinstance(资源.get("储罐参考上限"), dict) else {}
    return all(_数(上限.get(名)) > 0 and _数(资源.get(名)) >= 0.9 * _数(上限.get(名)) for 名 in ("金币", "圣水"))


def 手上有事(状态: dict[str, Any], 现在: float) -> str:
    竞赛 = 状态.get("部落竞赛检查记录") if isinstance(状态.get("部落竞赛检查记录"), dict) else {}
    # 「已有任务」是接了以后又看过一次、还没做完：12/23 做到 268/300 时照样被当成没事，差一场就要换走（rc360）
    if 竞赛.get("结果") in ("已接任务", "已有任务") and 0 <= 现在 - _数(竞赛.get("当前任务时间")) <= 3 * 3600:
        return "部落竞赛任务打到一半"
    return ""


def 最短停留(目标: dict[str, Any], 设置, 白打: bool = False) -> float:
    秒 = 60 * _数(getattr(设置, "换号最短停留分钟", 60))
    return min(秒, 副号最短秒) if 目标.get("主号") is True else min(秒, 主号白打最短秒) if 白打 else 秒


def 在白打(当前: dict[str, Any], 状态: dict[str, Any] | None, 设置, 现在: float) -> bool:
    """人在主号，没有工人可派、实验室在忙，金币圣水也都满了。"""
    return bool(状态) and 当前.get("主号") is True and 都忙着(状态, 设置, 现在) and 仓库满了(状态)


def 还要待几分钟(槽们: list[dict[str, Any]], 设置, 现在: float, 状态: dict[str, Any] | None = None,
          那边闲着: bool = False) -> int:
    """想换但还没待够：再过几分钟才换。日志里写清楚，免得看着像说了不做（12/23 20:09）。"""
    目标, 当前 = 轮到谁(槽们, 现在), next((项 for 项 in 槽们 if 项.get("当前")), None)
    if 目标 is None or 当前 is None:
        return 0
    差 = 最短停留(目标, 设置, 那边闲着 and 在白打(当前, 状态, 设置, 现在)) - (现在 - _数(当前.get("到达时间")))
    return max(0, int(-(-差 // 60)))


def 该换到(槽们: list[dict[str, Any]], 设置, 状态: dict[str, Any], *, 有事: str = "", 别处在用: bool = False,
        歇到: float = 0.0, 建议: dict[str, Any] | None = None, 主号有活: str = "", 那边闲着: bool = False,
        现在: float | None = None) -> tuple[dict[str, Any], str] | None:
    """返回（目标, 为什么）；不用换返回 None。``建议``：``换号参谋`` 刚给的，只在「AI 看情况」时用。

    ``主号有活``：现在在副号、而主号那边有事要做时写明是什么事；不管选了哪种时机都先回主号。
    ``那边闲着``：建议去的那个号有工人闲着；主号在白打时就不用待满最短停留。
    """
    现在 = time.time() if 现在 is None else 现在
    if getattr(设置, "轮流托管多个账号", False) is not True or 现在 < 歇到 <= 现在 + 换不成歇秒 + 60:
        return None
    目标 = 轮到谁(槽们, 现在)
    当前 = next((项 for 项 in 槽们 if 项.get("当前")), None)
    if 目标 is None or 当前 is None:
        return None
    if 别处在用:
        return 目标, "这个号像是正在别的设备上玩，让开 2 小时"
    待了 = 现在 - _数(当前.get("到达时间"))
    最短, 最长 = 最短停留(目标, 设置, 那边闲着 and 在白打(当前, 状态, 设置, 现在)), 60 * _数(getattr(设置, "换号最长停留分钟", 240))
    在副号 = 目标.get("主号") is True
    if 在副号:
        最长 = min(最长, 副号最长秒)
    elif 当前.get("主号") is True and not 都忙着(状态, 设置, 现在):
        最长 *= 2                                # 主号还有活没派，多待一阵再去看副号
    if 待了 < 最短:
        return None
    有事 = 有事 or 手上有事(状态, 现在)
    if 在副号 and 主号有活 and 待了 >= 最短 + (副号有事多待秒 if 有事 else 0):
        return 目标, f"主号{主号有活}，先回主号"
    if 待了 >= max(最长, 最短) + ((副号有事多待秒 if 在副号 else 手上有事多待秒) if 有事 else 0):
        return 目标, "副号待够了，回主号" if 在副号 else "这个号待满时间了"
    if 有事:
        return None
    时机 = str(getattr(设置, "换号时机", 时机_看情况) or 时机_看情况)
    if 时机 == 时机_看情况:
        if not 建议 or not 建议.get("换"):
            return None
        听谁的 = next((项 for 项 in 槽们 if 建议.get("槽键") and 项["槽键"] == 建议["槽键"]), None)
        if 听谁的 is None and not 建议.get("槽键"):
            听谁的 = dict(建议)                  # 登录了还没进去过的号，只有名字和几本
        if 听谁的 is None or 听谁的.get("当前") or 听谁的.get("轮流") is False or _数(听谁的.get("让开到")) > 现在:
            return None
        return {**听谁的, "先做": 建议.get("先做") or ""}, f"{'AI 说' if 建议.get('来源') == 'AI' else ''}{建议.get('原因') or '那边更有事做'}"
    if 时机 == 时机_到点:
        return 目标, "这个号待够时间了"
    if not 都忙着(状态, 设置, 现在):
        return None
    if 时机 == 时机_满仓:
        return (目标, "工人和实验室都在忙，仓库也满了") if 仓库满了(状态) else None
    return 目标, "工人和实验室都在忙"


def 点了要换的(槽们: list[dict[str, Any]], 索引目标: dict[str, Any] | None, 现在: float) -> dict[str, Any] | None:
    """用户在界面上点的；半天前点的不算了。没进去过的号只有名字和本数。"""
    if not 索引目标 or 现在 - _数(索引目标.get("时间")) > 6 * 3600:
        return None
    槽 = next((项 for 项 in 槽们 if 项["槽键"] == 索引目标.get("槽键")), None)
    if 槽 is not None:
        return None if 槽.get("当前") else 槽
    return dict(索引目标) if 索引目标.get("名") else None


def 该看名单(索引: dict[str, Any], 现在: float) -> bool:
    名单 = 索引.get("切换名单") if isinstance(索引.get("切换名单"), dict) else {}
    return 现在 - _数(名单.get("时间")) >= 名单多久看一次


__all__ = ["该换到", "还要待几分钟", "轮到谁", "都忙着", "仓库满了", "手上有事", "点了要换的", "该看名单"]
