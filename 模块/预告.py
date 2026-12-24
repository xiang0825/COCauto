"""预告：手上这件还在做，就先看接下来要发生什么、要先备好什么（rc368，用户 2026-12-23）。

「不要等要到了才思考……虽然现在在做 1，但是已经在准备 2 了」。全是规则算的，没开内置 AI 也照样提前准备；
开了的话，这几句话一起交给大脑（``模块/大脑.py``）。只看记录，不碰画面。
"""
from __future__ import annotations

import math
import time
from functools import lru_cache
from typing import Any

from 工具包.异常记录 import 记录当前异常

时 = 3600.0
看多远, 开始攒 = 3 * 时, 2 * 时          # 三小时内会发生的都列出来；两小时内要用的钱现在就开始攒
刷墙的话 = "这个工人先刷墙，再接个短活"
够用了, 装不下了 = 0.7, 0.97            # 不知道价钱时有七成就不用专门去攒；快满了再抢也装不下


@lru_cache(maxsize=1)
def 价表() -> dict[tuple[str, int], tuple[int, str]]:
    """(名字, 升到几级) → (多少钱, 哪种钱)。随程序带的离线资料；12/23 拿真提交过的 5 种建筑、大守护者对过，一分不差。

    活动打折时会比真价高，所以菜单上看过的价钱优先，没看过的才用它。
    """
    from 模块 import 本级进度

    出 = {(名, int(级)): (int(价["费用"]), str(价["资源"])) for 名, 详 in 本级进度._建筑资料().items()
         for 级, 价 in 详["等级"].items() if 价.get("费用") and 价.get("资源")}
    出.update({(名, int(级)): (int(价[1]), str(价[2])) for 名, 详 in 本级进度._研究英雄资料().items() for 级, 价 in 详.items() if 价[1] and 价[2]})
    return 出


@lru_cache(maxsize=1)
def _工期表() -> dict[tuple[str, int], int]:
    """(名字, 升到几级) → 要多少秒；同一份离线资料。"""
    from 模块 import 本级进度

    出 = {(名, int(级)): int(价.get("秒数") or 0) for 名, 详 in 本级进度._建筑资料().items() for 级, 价 in 详["等级"].items()}
    出.update({(名, int(级)): int(价[0] or 0) for 名, 详 in 本级进度._研究英雄资料().items() for 级, 价 in 详.items()})
    return 出


仓库们, 产量们 = {"储金罐", "圣水瓶", "暗黑重油罐"}, {"金矿", "圣水收集器", "暗黑重油钻井"}


def _用处(名: str, 类: str, 王们: set[str], 在用: set[str]) -> str:
    from 模块 import 账号接管, 知识库

    if 类 == "实验室":
        return "正在用" if 知识库.程序名(名) in 在用 else "常用" if 名 in 账号接管._空军衔接研究顺序 else "少用"
    return ("英雄" if 名 in 王们 else "进攻核心" if 名 in 账号接管._通用核心进攻建筑 else "仓库" if 名 in 仓库们
            else "产量" if 名 in 产量们 else "防御")


def 候选(类: str, 队列: list[str], 档, 在升: set[str], 现在: float, 状态: dict[str, Any], 看过: dict[str, int],
       几个: int = 4) -> list[dict[str, Any]]:
    """下一个升谁、研究什么，值得考虑的几个：钱够的按排的先后取前四个；一个都不够，就看先攒哪个（前三个）。

    只从程序排好的队列里拿，大本营、不能升的王不在里面；价钱不知道的不列，免得挑了又升不起。
    """
    from 模块 import 知识库, 账号档案

    资 = 状态.get("家乡资源") if isinstance(状态.get("家乡资源"), dict) else {}
    限 = 资.get("储罐参考上限") or {}
    在用 = {知识库.程序名(名) for 名 in ((状态.get("自动配兵") or {}).get("配置") or {})}
    王们 = {项.名称 for 项 in 档.某类("英雄")} if 档 is not None else set()
    出 = []
    for 名 in dict.fromkeys(队列 or []):
        项 = None if 名 == "大本营" else _下一项([名], 档, 在升, 现在)
        if 项 is None:
            continue
        表价, 表币 = 价表().get((名, 项.等级 + 1), (0, ""))
        价, 币 = int(看过.get(名) or 表价), str((账号档案.编号表().get(项.编号) or {}).get("资源") or 表币)
        有 = 资.get(币)
        if not 价 or 有 is None:
            continue
        满 = int(有) / int(限[币]) if 限.get(币) else None
        出.append({"名": 名, "级": 项.等级 + 1, "价": 价, "币": 币, "秒": _工期表().get((名, 项.等级 + 1), 0),
                  "用": _用处(名, 类, 王们, 在用), "差": max(0, 价 - int(有)), "快满": 满 is not None and 满 >= 0.85})
    出.sort(key=lambda 项: not 项["快满"])                    # 快满的那种钱先花，别的照排的先后
    够 = [项 for 项 in 出 if not 项["差"]]
    return 够[:几个] if 够 else [项 for 项 in 出 if not 限.get(项["币"]) or 项["价"] <= int(限[项["币"]])][:3]


def _下一项(队列: list[str], 档, 在升: set[str], 现在: float):
    """照你排的先后，下一个能升的是哪一条；同名的有几个等级就取最低的那级（便宜，也是菜单先给的）。"""
    for 名 in 队列 or [] if 档 is not None else []:
        能升 = [项 for 项 in 档.条目 if 项.名称 == 名 and 名 not in 在升 and 项.世界 == "主世界"
              and 项.上限 is not None and 项.还差 > 0 and (项.完成时间 or 0) <= 现在]
        if 能升:
            return min(能升, key=lambda 项: 项.等级)
    return None


def 下一个(队列: list[str], 档, 在升: set[str], 现在: float) -> tuple[str, str, int]:
    """下一个能升的是谁、花哪种钱、资料里写多少钱（没有是 0）；档案里没有的跳过。"""
    from 模块 import 账号档案

    项 = _下一项(队列, 档, 在升, 现在)
    if 项 is None:
        return "", "", 0
    价, 币 = 价表().get((项.名称, 项.等级 + 1), (0, ""))
    return 项.名称, str((账号档案.编号表().get(项.编号) or {}).get("资源") or 币), 价


def 要花多少(名: str, 档, 状态: dict[str, Any], 现在: float) -> tuple[str, int]:
    """升它下一级要（哪种钱, 多少）；菜单上看过的价钱优先（活动打折时才准）。不知道是 ("", 0)。"""
    _, 币, 价 = 下一个([名], 档, set(), 现在)
    预算 = 状态.get("升级预算档案") if isinstance(状态.get("升级预算档案"), dict) else {}
    看过 = next((int(表[名]) for 键 in ("建筑费用", "费用") if isinstance(表 := 预算.get(键), dict) and isinstance(表.get(名), int) and 表[名] > 0), 0)
    return 币, 看过 or 价


def 接着(类: str, 下名: str, 币: str = "", 价: int = 0) -> str:
    """「接着升兵营（要 525 万圣水）」；不知道下一个是谁就只说空出来。"""
    if not 下名:
        return "实验室空出来" if 类 == "实验室" else "工人空出来"
    钱 = f"（要{f' {价 / 10000:.{int(价 < 100_000)}f} 万' if 价 else ''}{币}）" if 币 else ""
    return f"接着{'研究' if 类 == '实验室' else '升'}{下名}{钱}"


def _几点完(项: dict[str, Any]) -> float:
    try:
        return float(项.get("预计完成时间戳") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def 接下来(进行中: list[dict[str, Any]], *, 下个建筑: tuple[str, str] = ("", ""), 下个研究: tuple[str, str] = ("", ""),
        价钱: dict[str, int] | None = None, 星星又能领: float = 0.0, 别的号: list[tuple[str, float]] | None = None,
        现在: float | None = None, 回来刷墙: bool = False) -> list[dict[str, Any]]:
    """三小时内会发生的事，近的在前。``要``＝到时候要花哪种钱；``价``＝要多少，不知道是 0。

    ``回来刷墙``：主世界最先空出来的那个工人是留着刷墙的，不会去升下一个大的，再后面那个才会。
    """
    现在 = time.time() if 现在 is None else 现在
    出, 说过 = [], set()
    for 项 in sorted(进行中, key=_几点完):
        try:
            剩 = float(项.get("预计完成时间戳") or 0.0) - 现在
        except (TypeError, ValueError):
            continue
        世, 类, 名 = str(项.get("世界") or ""), str(项.get("类别") or ""), str(项.get("名称") or "")
        if not 0 < 剩 <= 看多远 or 类 == "战宠":
            continue
        if 世 == "夜世界":
            接, 币, 价 = ("夜世界实验室空出来，去开下一个研究" if 类 == "实验室" else "夜世界大师空出来，去派活"), "", 0
        elif 回来刷墙 and 类 != "实验室":
            回来刷墙 = False                          # 只有最先回来的那个；不占「下一个」，后面那个才去升大的
            出.append({"多久": 剩, "话": f"{名}升完，{刷墙的话}", "要": "", "价": 0, "世界": 世})
            continue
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
    """两小时内要用、手上又不够的那种钱；最近的一件优先。知道价钱就照价钱算，不知道就看仓库满几成。

    工人和实验室前后脚空出来、花的又是同一种钱：两笔加起来算（rc371），不然升了前一个，后一个又得等。
    """
    共: dict[str, int] = {}
    for 事 in 事们:
        币, 价, 手上 = 事["要"], int(事.get("价") or 0), (有 or {}).get(事["要"])
        if 币 not in ("金币", "圣水") or 事["多久"] > 开始攒 or 仓.get(币) is None or 仓[币] >= 装不下了:
            continue
        共[币] = 共.get(币, 0) + 价
        if (手上 < 共[币]) if 价 and 手上 is not None else 仓[币] < 够用了:
            return 币, {**事, "差": 共[币] - 手上 if 价 and 手上 is not None else 0}
    return "", None


def 还要几场(差: int, 每场: float | None) -> int:
    """照最近每场平均抢到的算；没有战绩、或者抢得太少算不出个数就返回 0。"""
    场 = math.ceil(差 / 每场) if 差 > 0 and 每场 and 每场 > 0 else 0
    return 场 if 场 <= 60 else 0


def 差多少(事: dict[str, Any], 每场: float | None = None) -> str:
    """「还差 320 万，大约再打 4 场」；不知道价钱就是空的。"""
    if not 事.get("差"):
        return ""
    场 = 还要几场(int(事["差"]), 每场)
    return f"还差 {max(1, 事['差'] / 10000):.0f} 万" + (f"，大约再打 {场} 场" if 场 else "")


def _多久(秒: float) -> str:
    return f"{max(1, 秒 / 60):.0f} 分钟" if 秒 < 1.5 * 时 else f"{秒 / 时:.1f} 小时"


def 说法(事们: list[dict[str, Any]], 几件: int = 3) -> str:
    return "；".join(f"{_多久(事['多久'])}后{事['话']}" for 事 in 事们[:几件])


def 大意(事们: list[dict[str, Any]]) -> str:
    """去掉时间，用来看跟上次说的是不是同一批事。"""
    return "；".join(事["话"] for 事 in 事们[:3])


def _排好的(设置, 状态: dict[str, Any], 项们: list[dict[str, Any]], 现在: float, 队列: dict[str, list[str]] | None = None):
    """（{类: 先后}、档案、正在升的名字、菜单上看过的价钱）；不能升的王已经拿掉。"""
    from 模块 import 账号档案, 账号模式

    在升 = {str(项.get("名称") or "") for 项 in 项们 if 项.get("世界") == "主世界"
          and float(项.get("预计完成时间戳") or 0.0) > 现在}
    档 = 账号档案.读取最新()
    王们 = {项.名称 for 项 in 档.某类("英雄")} if 档 is not None else set()
    # 大号的王由你自己升；已经有三个王在升，剩下的要留着上场：这两种情况下一个都不会是王
    不升王 = 账号模式.当前模式(设置) != 账号模式.新手号 or len(王们 & 在升) >= 3
    队列 = 队列 or {类: list(getattr(设置, 键, None) or []) for 类, 键 in (("建筑", "不闲建筑优先级"), ("实验室", "不闲研究优先级"))}
    预算 = 状态.get("升级预算档案") if isinstance(状态.get("升级预算档案"), dict) else {}
    看过 = {名: 价 for 键 in ("费用", "建筑费用") if isinstance(预算.get(键), dict)
          for 名, 价 in 预算[键].items() if isinstance(价, int) and 价 > 0}
    return {类: [名 for 名 in 队 if not (不升王 and 名 in 王们)] for 类, 队 in 队列.items()}, 档, 在升, 看过


def 几个候选(设置, 状态: dict[str, Any], 根目录=None, 现在: float | None = None,
         队列: dict[str, list[str]] | None = None) -> dict[str, list[dict[str, Any]]]:
    """``{"建筑": [...], "实验室": [...]}``：给大脑挑，也给没开 AI 时挑「买得起里排最前的」。

    ``队列``：这一刻真要用的先后（冷却的、刚确认买不起的已经拿掉），不给就用设置里的。
    """
    现在 = time.time() if 现在 is None else 现在
    队列, 档, 在升, 看过 = _排好的(设置, 状态, _在做的(根目录), 现在, 队列)
    return {类: 候选(类, 队, 档, 在升, 现在, 状态, 看过) for 类, 队 in 队列.items()}


def _下两项(设置, 状态: dict[str, Any], 项们: list[dict[str, Any]], 现在: float) -> dict[str, Any]:
    """下一个升谁、下一个研究什么、看过的价钱；``接下来`` 的那三个参数。大脑挑过的听大脑的。"""
    from 模块.公共 import 任务端口

    队列, 档, 在升, 看过 = _排好的(设置, 状态, 项们, 现在)
    建, 研 = (下一个([挑, *队] if (挑 := 任务端口.取("大脑挑的")(设置, 类, 队, 现在)) else 队, 档, 在升, 现在)
            for 类, 队 in ((类, 队列[类]) for 类 in ("建筑", "实验室")))
    return {"下个建筑": 建[:2], "下个研究": 研[:2], "价钱": {**{名: 价 for 名, _, 价 in (建, 研) if 价}, **看过}}


def _回来刷墙(数据库, 设置, 状态: dict[str, Any], 项们: list[dict[str, Any]], 现在: float) -> bool:
    """最先空出来的那个会不会被留着刷墙：跟 ``刷墙工人.该留`` 同一条规则，只是提前看。"""
    from types import SimpleNamespace

    from 模块 import 刷墙工人, 账号模式

    工人 = 状态.get("工人状态") if isinstance(状态.get("工人状态"), dict) else {}
    完 = sorted(时 for 项 in 项们 if 项.get("世界") == "主世界" and 项.get("类别") == "建筑" and (时 := _几点完(项)) > 现在)
    if 数据库 is None or not 完 or int(工人.get("工人总数") or 0) < 3 or int(工人.get("空闲工人") or 0) > 0:
        return False
    if len(完) > 1 and 完[1] - 完[0] <= 刷墙工人.短活最长分钟 * 60:
        return False                       # 后面那个很快也回来，让它去刷
    return 刷墙工人.钱多(SimpleNamespace(设置=设置, 数据库=数据库, 账号模式=账号模式.当前模式(设置)), 现在)


def _在做的(根目录=None) -> list[dict[str, Any]]:
    from 模块 import 托管决策脑

    return [项 for 项 in (托管决策脑.读取档案(根目录).get("进行中项目") or {}).values() if isinstance(项, dict)]


def 接着做什么(设置, 状态: dict[str, Any], 根目录=None, 现在: float | None = None, 数据库=None) -> dict[str, str]:
    """给总览页「接下来」用：``{"建筑": "接着升兵营（要 525 万圣水）", "实验室": …}``；不知道的不写。"""
    if getattr(设置, "是否开启账号托管", False) is not True:
        return {}                          # 没开托管，工人和实验室不归程序派
    现在 = time.time() if 现在 is None else 现在
    try:
        项们 = _在做的(根目录)
        两 = _下两项(设置, 状态, 项们, 现在)
        出 = {类: 接着(类, 名, 币, int(两["价钱"].get(名) or 0))
             for 类, (名, 币) in (("建筑", 两["下个建筑"]), ("实验室", 两["下个研究"])) if 名}
        return {**出, "建筑": 刷墙的话} if _回来刷墙(数据库, 设置, 状态, 项们, 现在) else 出
    except Exception:
        记录当前异常()
        return {}


def 收集(数据库, 设置, 状态: dict[str, Any], 根目录=None, 别的号: list[tuple[str, float]] | None = None,
       现在: float | None = None) -> list[dict[str, Any]]:
    """从账本、档案、日常记录里凑；哪样读不出来就少说一样。"""
    from 模块.公共 import 日常公共

    现在 = time.time() if 现在 is None else 现在
    try:
        项们 = _在做的(根目录)
        星 = float((日常公共.读取任务记录(数据库, "main_star_bonus") or {}).get("冷却截止") or 0.0)
        return 接下来(项们, **_下两项(设置, 状态, 项们, 现在), 星星又能领=星, 别的号=别的号, 现在=现在,
                   回来刷墙=_回来刷墙(数据库, 设置, 状态, 项们, 现在))
    except Exception:
        记录当前异常()
        return []


__all__ = ["接下来", "接着", "接着做什么", "下一个", "价表", "要备的钱", "还要几场", "差多少", "说法", "大意", "收集"]
