"""玩家在聊天里吩咐的事：先升谁、今晚别打什么、换去哪个号、现在就打部落战。记下来，照着做，做完说一声。

用户 2026-12-24：「你想办法让这个 AI 在这里回的有用处，如果是花瓶我这里不需要」。
聊天窗口和挂机是两条线程，都读写同一个小文件；托管每轮调一次 ``核对``，看哪件做成了、哪件到点该改回去。
"""
from __future__ import annotations

import json
import os
import threading
import time
from typing import Any

from 工具包.异常记录 import 记录当前异常

文件名 = "吩咐.json"
留几条, 点名管几天, 换号最多等 = 80, 7, 3600.0
_锁 = threading.RLock()

# 说得出名字的事 → 管它的开关
开关字段 = {
    "夜世界": ("是否刷夜世界", "是否夜世界星星奖励"), "排位": ("是否自动打排位赛",), "部落战": ("是否自动打部落战",),
    "竞赛": ("是否部落竞赛接任务",), "刷墙": ("开启刷墙", "满仓自动顺手刷墙", "夜世界满仓自动刷墙"), "都城": ("托管参加已开启突袭",),
    "试打法": ("自动试打法",), "升级": ("是否保持实验室工人不闲", "是否升级建议升级的建筑"), "每日星星": ("是否主世界星级奖励",),
    "打资源": ("是否刷主世界",), "轮流换号": ("轮流托管多个账号",),
}


def _路():
    from 模块 import 多账号隔离

    return 多账号隔离.基础数据根目录() / 文件名


def 当前槽() -> str:
    from 模块 import 多账号隔离

    return str(多账号隔离.读取索引().get("当前槽键") or "default")


def 读() -> list[dict[str, Any]]:
    """新的在后；文件坏了当没有。"""
    try:
        料 = json.loads(_路().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [项 for 项 in 料 if isinstance(项, dict) and 项.get("编")] if isinstance(料, list) else []


def _存(们: list[dict[str, Any]]) -> None:
    路 = _路()
    临 = 路.with_suffix(".tmp")
    临.write_text(json.dumps(们[-留几条:], ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(临, 路)


def 记下(类: str, 话: str, *, 槽: str = "", 现在: float | None = None, **料) -> dict[str, Any]:
    """同一个号、同一类、管同一样东西的旧吩咐作废，只听最新的。"""
    现在 = time.time() if 现在 is None else 现在
    with _锁:
        们 = 读()
        for 项 in 们:
            if not 项.get("办完") and (项.get("类"), 项.get("槽"), 项["料"].get("管")) == (类, 槽, 料.get("管")):
                项.update(办完=现在, 结果="换成新的吩咐了", 说过=True)
        条 = {"编": max((int(项["编"]) for 项 in 们), default=0) + 1, "时间": 现在, "类": 类, "话": 话, "槽": 槽, "料": 料,
             "办完": 0, "结果": "", "说过": False}
        _存([*们, 条])
        return 条


def 改(编号: int, **新) -> None:
    with _锁:
        们 = 读()
        for 项 in 们:
            if 项["编"] == 编号:
                项["料"].update(新.pop("料", {}))
                项.update(新)
        _存(们)


def 办完(编号: int, 结果: str, 现在: float | None = None, *, 说过: bool = False) -> None:
    改(编号, 办完=time.time() if 现在 is None else 现在, 结果=结果, 说过=说过)


def 没办的(类: str = "", 槽: str | None = None) -> list[dict[str, Any]]:
    return [项 for 项 in 读() if not 项.get("办完") and (not 类 or 项["类"] == 类) and (槽 is None or 项["槽"] in ("", 槽))]


def 还没说的() -> list[dict[str, Any]]:
    """做完了、还没在聊天里讲的；取走就算讲过。"""
    with _锁:
        们 = 读()
        出 = [项 for 项 in 们 if 项.get("办完") and not 项.get("说过")]
        if 出:
            for 项 in 出:
                项["说过"] = True
            _存(们)
        return 出


# ------------------------------------------------------------------ 先升谁

def 点名(类: str, 槽: str | None = None) -> dict[str, Any] | None:
    """这个号点了名要先升（建筑）或先研究（实验室）的那一样：{"名","币","价",…}。"""
    们 = [项 for 项 in 没办的("先升", 当前槽() if 槽 is None else 槽) if 项["料"].get("管") == 类]
    return 们[-1]["料"] if 们 else None


def 要留的(资源: dict[str, Any]) -> dict[str, int]:
    """点了名又还没升的，先把钱留着，别拿去刷墙：{"圣水": 24000000}。装不下那么多就不留，留了也升不了。"""
    出: dict[str, int] = {}
    限 = 资源.get("储罐参考上限") if isinstance(资源.get("储罐参考上限"), dict) else {}
    for 类 in ("建筑", "实验室"):
        料 = 点名(类) or {}
        币, 价 = str(料.get("币") or ""), int(料.get("价") or 0)
        if 币 and 价 and not 料.get("先不留") and (not 限.get(币) or 价 <= int(限[币])):
            出[币] = 出.get(币, 0) + 价
    return 出


def 轮到点名的(资源: dict[str, Any]) -> bool:
    """点名要升的建筑或王，钱已经够了。"""
    料 = 点名("建筑") or {}
    币, 价 = str(料.get("币") or ""), int(料.get("价") or 0)
    return bool(币 and 价 and not 料.get("先不留") and int(资源.get(币) or 0) >= 价)


def 先花别的(类: str, 队列: list[str], 要多少, 有: dict[str, int]) -> tuple[list[str], str]:
    """把点名的排第一；它还买不起，就先不花它要的那种钱。``要多少``：名字 → (币, 价)。"""
    料 = 点名(类)
    if not 料:
        return list(队列), ""
    名 = str(料["名"])
    别的 = [项 for 项 in 队列 if 项 != 名]
    币, 价 = 要多少(名)
    币, 价 = 币 or str(料.get("币") or ""), int(价 or 料.get("价") or 0)
    差 = 价 - int(有.get(币) or 0) if 币 and 价 and 有.get(币) is not None else 0
    if 差 <= 0:
        return [名, *别的], f"你吩咐过先{'研究' if 类 == '实验室' else '升'}{名}，排第一"
    留 = [项 for 项 in 别的 if 要多少(项)[0] != 币]
    return [名, *留], f"你吩咐过先{'研究' if 类 == '实验室' else '升'}{名}，还差 {差 / 10000:.0f} 万{币}，{币}先不花在别的上面"


# ------------------------------------------------------------------ 托管每轮核对一次

def 改开关(数据库, 字段们, 值) -> dict[str, Any]:
    """只写这几个开关；返回原来的值，撤回时要用。"""
    设置 = 数据库.获取设置()
    原 = {名: getattr(设置, 名) for 名 in 字段们 if hasattr(设置, 名)}
    for 名 in 原:
        setattr(设置, 名, 值[名] if isinstance(值, dict) else 值)
    数据库.保存设置(设置, 仅字段=tuple(原))
    return 原


def 到点改回(数据库, 现在: float | None = None) -> list[str]:
    """「今晚别打夜世界」到早上就改回来；中间你自己又动过开关的，听你的，不改。"""
    现在, 话们 = time.time() if 现在 is None else 现在, []
    with _锁:
        for 项 in 没办的("开关"):
            到 = float(项["料"].get("到") or 0)
            if not 到 or 现在 < 到:
                continue
            设置, 原, 成 = 数据库.获取设置(), 项["料"].get("原") or {}, 项["料"].get("成")
            没动过 = {名: 值 for 名, 值 in 原.items() if getattr(设置, 名, None) == 成 != 值}
            if 没动过:
                改开关(数据库, 没动过, 没动过)
            话 = f"「{项['话']}」到时间了，已经改回原来的样子" if 没动过 else f"「{项['话']}」到时间了，开关你自己动过，我就不改了"
            办完(项["编"], 话, 现在)
            话们.append(话)
    return 话们


def _升了没(项: dict[str, Any], 在做: list[dict[str, Any]], 现在: float) -> str:
    料 = 项["料"]
    for 件 in 在做:
        完 = float(件.get("预计完成时间戳") or 0)
        if (件.get("名称") == 料.get("名") and 件.get("世界") == "主世界" and 完 > 现在
                and all(abs(完 - float(旧)) > 900 for 旧 in 料.get("原有") or [])):
            return f"你要的{料['名']}已经开始{'研究' if 料.get('管') == '实验室' else '升'}了，{time.strftime('%m-%d %H:%M', time.localtime(完))} 好"
    if 现在 - float(项["时间"]) > 点名管几天 * 86400:
        return f"{料.get('名')}等了一个星期还没轮到，先不等了，还要的话再跟我说一次"
    return ""


def 核对(数据库, 根目录=None, 现在: float | None = None) -> list[str]:
    """看吩咐的事做成了没有。返回要写进日志的话；哪一件出错都不影响挂机。"""
    现在 = time.time() if 现在 is None else 现在
    话们 = []
    try:
        们 = 没办的()
        if not 们:
            return []
        话们 += 到点改回(数据库, 现在)
        槽 = 当前槽()
        for 项 in 们:
            果 = ""
            if 项["类"] == "先升" and 项["槽"] == 槽:
                from 模块 import 托管决策脑

                果 = _升了没(项, [件 for 件 in (托管决策脑.读取档案(根目录).get("进行中项目") or {}).values() if isinstance(件, dict)], 现在)
            elif 项["类"] == "换号":
                果 = _换了没(项, 槽, 现在)
            elif 项["类"] == "打部落战" and 项["槽"] == 槽:
                果 = _打了没(项, 数据库, 现在)
            if 果:
                办完(项["编"], 果, 现在)
                话们.append(果)
    except Exception:
        记录当前异常()
    return 话们


def _换了没(项: dict[str, Any], 槽: str, 现在: float) -> str:
    from 模块 import 多账号隔离

    叫 = 项["料"].get("叫") or "那个号"
    if 槽 == 项["料"].get("去"):
        return f"已经换到{叫}了"
    if 现在 - float(项["时间"]) > 60 and 多账号隔离.想换到() is None:
        return f"没换成{叫}，日志里写了原因"
    return f"等了一小时还没换成{叫}，先不等了" if 现在 - float(项["时间"]) > 换号最多等 else ""


def _打了没(项: dict[str, Any], 数据库, 现在: float) -> str:
    from 模块 import 收尾排班
    from 模块.公共 import 日常公共

    记 = 日常公共.读取任务记录(数据库, 收尾排班.战记录键) or {}
    打过 = 记.get("打过") or []
    if len(打过) > int(项["料"].get("打过") or 0):
        末 = 打过[-1] if isinstance(打过[-1], dict) else {}
        return "部落战打了" + (f"，{末['号']} 号" if 末.get("号") else "") + (f"拿 {末['星数']} 星" if 末.get("星数") is not None else "")
    截 = float(记.get("战斗截止") or 0)
    if 截 and 现在 > 截:
        return "部落战已经结束，没赶上"
    if not 项["料"].get("催过"):                      # 平时隔几小时才看一次地图，叫了就现在去看
        地图记 = 日常公共.读取任务记录(数据库, 收尾排班.战地图键) or {}
        日常公共.写入任务记录(数据库, 收尾排班.战地图键, {**地图记, "下次检查时间": 0})
        改(项["编"], 料={"催过": 现在})
    return ""


def 现在就打部落战() -> bool:
    """叫了「现在就打」：不等最后半小时，按最后半小时的规矩看一轮、挑能拿高星的打。"""
    try:
        return bool(没办的("打部落战", 当前槽()))
    except Exception:
        记录当前异常()
        return False


def 部落战看完没打(为什么: str) -> None:
    """叫了「现在就打」，看完一轮没有把握的：不再每几分钟去看，照旧留到最后半小时。"""
    try:
        for 项 in 没办的("打部落战", 当前槽()):
            办完(项["编"], f"部落战看了一轮，没打：{为什么}。这次机会留着，最后半小时再看")
    except Exception:
        记录当前异常()


__all__ = ["部落战看完没打", "开关字段", "读", "记下", "改", "办完", "没办的", "还没说的", "点名", "要留的", "轮到点名的", "先花别的", "改开关", "到点改回", "核对", "现在就打部落战", "当前槽"]
