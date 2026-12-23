"""预告：手上这件还在做，就先看接下来要发生什么、要先备好什么（rc368，用户 2026-12-23）。

「不要等要到了才思考……虽然现在在做 1，但是已经在准备 2 了」。全是规则算的，没开内置 AI 也照样提前准备；
开了的话，这几句话一起交给大脑（``模块/大脑.py``）。只看记录，不碰画面。
"""
from __future__ import annotations

import time
from typing import Any

from 工具包.异常记录 import 记录当前异常

时 = 3600.0
看多远, 开始攒 = 3 * 时, 2 * 时          # 三小时内会发生的都列出来；两小时内要用的钱现在就开始攒
够用了 = 0.7                          # 那种钱已经有七成，就不用专门去攒


def 下一个(队列: list[str], 档, 在升: set[str], 现在: float) -> tuple[str, str]:
    """照你排的先后，下一个能升的是谁、花哪种钱；档案里没有的跳过。"""
    from 模块 import 账号档案

    if 档 is None:
        return "", ""
    编号表 = 账号档案.编号表()
    for 名 in 队列 or []:
        if 名 in 在升:
            continue
        for 项 in 档.条目:
            if 项.名称 != 名 or 项.世界 != "主世界" or 项.上限 is None or 项.还差 <= 0 or (项.完成时间 or 0) > 现在:
                continue
            return 名, str((编号表.get(项.编号) or {}).get("资源") or "")
    return "", ""


def 接着(类: str, 下名: str, 币: str = "", 价: int = 0) -> str:
    """「接着升兵营（要 525 万圣水）」；不知道下一个是谁就只说空出来。"""
    if not 下名:
        return "实验室空出来" if 类 == "实验室" else "工人空出来"
    钱 = f"（要{f' {价 / 10000:.0f} 万' if 价 else ''}{币}）" if 币 else ""
    return f"接着{'研究' if 类 == '实验室' else '升'}{下名}{钱}"


def 接下来(进行中: list[dict[str, Any]], *, 下个建筑: tuple[str, str] = ("", ""), 下个研究: tuple[str, str] = ("", ""),
        价钱: dict[str, int] | None = None, 星星又能领: float = 0.0, 别的号: list[tuple[str, float]] | None = None, 现在: float | None = None) -> list[dict[str, Any]]:
    """三小时内会发生的事，近的在前。``要``＝到时候要花哪种钱；``价``＝看过的价钱，没看过是 0。"""
    现在 = time.time() if 现在 is None else 现在
    出, 说过 = [], set()
    for 项 in 进行中:
        try:
            剩 = float(项.get("预计完成时间戳") or 0.0) - 现在
        except (TypeError, ValueError):
            continue
        世, 类, 名 = str(项.get("世界") or ""), str(项.get("类别") or ""), str(项.get("名称") or "")
        if not 0 < 剩 <= 看多远 or 类 == "战宠":
            continue
        if 世 == "夜世界":
            接, 币, 价 = ("夜世界实验室空出来，去开下一个研究" if 类 == "实验室" else "夜世界大师空出来，去派活"), "", 0
        else:
            下名, 币 = 下个研究 if 类 == "实验室" else 下个建筑
            if (世, 类) in 说过:                      # 第二个空出来的工人升什么，要到时候才知道
                下名, 币 = "", ""
            价 = int((价钱 or {}).get(下名) or 0) if 下名 else 0
            接 = 接着(类, 下名, 币, 价)
        说过.add((世, 类))
        出.append({"多久": 剩, "话": f"{名}{'研究' if 类 == '实验室' else '升'}完，{接}", "要": 币, "价": 价, "世界": 世})
    if 0 < 星星又能领 - 现在 <= 看多远:
        出.append({"多久": 星星又能领 - 现在, "话": "每日星星又能领了", "要": "", "价": 0, "世界": "主世界"})
    for 称呼, 秒 in 别的号 or []:
        if 0 < 秒 <= 看多远:
            出.append({"多久": 秒, "话": f"{称呼}有工人空出来", "要": "", "价": 0, "世界": ""})
    return sorted(出, key=lambda 事: 事["多久"])


def 要备的钱(事们: list[dict[str, Any]], 仓: dict[str, float], 有: dict[str, int] | None = None) -> tuple[str, dict[str, Any] | None]:
    """两小时内要用、手上又不够的那种钱；最近的一件优先。看过价钱就照价钱算，没看过就看仓库满几成。"""
    for 事 in 事们:
        币, 价, 手上 = 事["要"], int(事.get("价") or 0), (有 or {}).get(事["要"])
        if 币 not in ("金币", "圣水") or 事["多久"] > 开始攒 or 仓.get(币) is None:
            continue
        if (手上 < 价) if 价 and 手上 is not None else 仓[币] < 够用了:
            return 币, {**事, "差": max(0, 价 - 手上) if 价 and 手上 is not None else 0}
    return "", None


def _多久(秒: float) -> str:
    return f"{max(1, 秒 / 60):.0f} 分钟" if 秒 < 1.5 * 时 else f"{秒 / 时:.1f} 小时"


def 说法(事们: list[dict[str, Any]], 几件: int = 3) -> str:
    return "；".join(f"{_多久(事['多久'])}后{事['话']}" for 事 in 事们[:几件])


def 大意(事们: list[dict[str, Any]]) -> str:
    """去掉时间，用来看跟上次说的是不是同一批事。"""
    return "；".join(事["话"] for 事 in 事们[:3])


def _下两项(设置, 状态: dict[str, Any], 项们: list[dict[str, Any]], 现在: float) -> dict[str, Any]:
    """下一个升谁、下一个研究什么、看过的价钱；``接下来`` 的那三个参数。"""
    from 模块 import 账号档案, 账号模式

    在升 = {str(项.get("名称") or "") for 项 in 项们 if 项.get("世界") == "主世界"
          and float(项.get("预计完成时间戳") or 0.0) > 现在}
    档 = 账号档案.读取最新()
    王们 = {项.名称 for 项 in 档.某类("英雄")} if 档 is not None else set()
    # 大号的王由你自己升；已经有三个王在升，剩下的要留着上场：这两种情况下一个都不会是王
    不升王 = 账号模式.当前模式(设置) != 账号模式.新手号 or len(王们 & 在升) >= 3
    建筑们 = [名 for 名 in getattr(设置, "不闲建筑优先级", None) or [] if not (不升王 and 名 in 王们)]
    预算 = 状态.get("升级预算档案") if isinstance(状态.get("升级预算档案"), dict) else {}
    return {
        "下个建筑": 下一个(建筑们, 档, 在升, 现在),
        "下个研究": 下一个(list(getattr(设置, "不闲研究优先级", None) or []), 档, 在升, 现在),
        "价钱": {名: 价 for 键 in ("费用", "建筑费用") if isinstance(预算.get(键), dict)
               for 名, 价 in 预算[键].items() if isinstance(价, int)},
    }


def _在做的(根目录=None) -> list[dict[str, Any]]:
    from 模块 import 托管决策脑

    return [项 for 项 in (托管决策脑.读取档案(根目录).get("进行中项目") or {}).values() if isinstance(项, dict)]


def 接着做什么(设置, 状态: dict[str, Any], 根目录=None, 现在: float | None = None) -> dict[str, str]:
    """给总览页「接下来」用：``{"建筑": "接着升兵营（要 525 万圣水）", "实验室": …}``；不知道的不写。"""
    if getattr(设置, "是否开启账号托管", False) is not True:
        return {}                          # 没开托管，工人和实验室不归程序派
    现在 = time.time() if 现在 is None else 现在
    try:
        两 = _下两项(设置, 状态, _在做的(根目录), 现在)
        return {类: 接着(类, 名, 币, int(两["价钱"].get(名) or 0))
                for 类, (名, 币) in (("建筑", 两["下个建筑"]), ("实验室", 两["下个研究"])) if 名}
    except Exception:
        记录当前异常()
        return {}


def 收集(数据库, 设置, 状态: dict[str, Any], 根目录=None, 别的号: list[tuple[str, float]] | None = None,
       现在: float | None = None) -> list[dict[str, Any]]:
    """从账本、档案、日常记录里凑；哪样读不出来就少说一样。"""
    from 任务流程.日常 import 日常公共

    现在 = time.time() if 现在 is None else 现在
    try:
        项们 = _在做的(根目录)
        星 = float((日常公共.读取任务记录(数据库, "main_star_bonus") or {}).get("冷却截止") or 0.0)
        return 接下来(项们, **_下两项(设置, 状态, 项们, 现在), 星星又能领=星, 别的号=别的号, 现在=现在)
    except Exception:
        记录当前异常()
        return []


__all__ = ["接下来", "接着", "接着做什么", "下一个", "要备的钱", "说法", "大意", "收集"]
