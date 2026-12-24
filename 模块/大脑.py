"""大脑：每一轮做什么由 AI 来分配——先后、哪样先放着、打几场、专抢哪种、要不要换号。

用户 2026-12-23：「确保内置 AI 担任的是大脑的角色，很多都是由它进行分配」。以前先后全按写死的分数排，
换号参谋也多半被规则筛到只剩一个选项，两天里 AI 真正拿主意只有一次。

分工：
- 程序把两个号的现状、每件事现在做有什么好处、上几次安排的结果写成几句话；
- AI 排出这一轮的安排，说明为什么；
- 程序只守红线：没开的、现在做不了的不列给它；快过期的不许放着；主号有活没派一定先主号；
  花宝石、发起部落战进攻、升大本营这些根本不在选项里；
- 下一个升谁、研究什么也归它（rc378）：程序列出买得起的前四个，它挑一个，到时候先找那一个。
- AI 没开、没答上来，照原来的规则走，挂机不受影响。

在后台线程里问：手上这一批还在打，就先把下一轮想好（按每场平均收入推算打完后的仓库），做完直接接上；
情况变了才重想。答案按账号存，换了号就作废。接下来要发生什么由 ``模块/预告.py`` 算，没开 AI 也有。
"""
from __future__ import annotations

import threading
import time
from typing import Any

from 工具包.异常记录 import 记录当前异常

时 = 3600.0
记录键 = "ai_brain"
多久想一次, 提前想秒, 安排管多久, 最多等 = 1200.0, 600.0, 2400.0, 10.0
常白跑线 = 0.6                    # 跟 空跑看守 里的一样
做的事 = {
    "竞赛任务": "event", "打排位": "ranked_battle", "每日星星": "main_star_bonus", "打资源": "main_resource",
    "夜世界拿星": "night_star_bonus", "夜世界打资源": "night_resource",
}
键名 = {键: 名 for 名, 键 in 做的事.items()}

_锁 = threading.Lock()
_在想 = threading.Event()
_在挑 = threading.Event()              # 先后已经排好，正在挑下一个升谁


# ------------------------------------------------------------------ 把现状写成话

def _几成(比: float | None) -> str:
    return "没读到" if 比 is None else "满了" if 比 >= 0.95 else f"{比:.0%}"


def _多久(秒: float) -> str:
    return f"{max(1, 秒 / 60):.0f} 分钟" if 秒 < 时 else f"{秒 / 时:.0f} 小时" if 秒 < 48 * 时 else f"{秒 / 时 / 24:.0f} 天"


def 列事(键们: list[str], 料: dict[str, Any]) -> list[dict[str, Any]]:
    """每件能做的事写一句。小模型从数字里看不准，所以「快过期、做到一半、白打、有人闲着」先算好贴在最前面。"""
    出 = []
    仓, 夜仓 = 料.get("仓") or {}, 料.get("夜仓") or {}

    def 满了(哪: dict) -> bool:
        两 = [哪.get(名) for 名 in ("金币", "圣水")]
        return None not in 两 and min(两) >= 0.95

    for 键 in 键们:
        名, 急, 贴, 段 = 键名.get(键), False, "", []
        if 名 is None:
            continue
        if 键 == "event":
            单, 分, 剩 = 料.get("竞赛手上"), 料.get("竞赛积分") or [], 料.get("竞赛还剩")
            急 = bool(剩 and 剩 < 24 * 时)
            贴 = "快过期" if 急 else "做到一半" if 单 else "平常"
            度 = (单 or {}).get("进度") or []
            段.append(("手上这单做到 %s/%s，" % tuple(度) if len(度) == 2 else "手上有一单没做完，")
                      + ("要去夜世界打" if 单.get("夜世界") else "打主世界就涨进度") if 单 else "手上没有单，要去接一单")
            if len(分) == 2:
                段.append(f"本期积分 {分[0]}/{分[1]}")
            if 剩:
                段.append(f"还有 {_多久(剩)}结束")
        elif 键 == "ranked_battle":
            剩 = 料.get("排位还剩")
            急 = bool(剩 and 剩 < 36 * 时)
            贴 = "快过期" if 急 else "平常"
            段.append("本周的排位还没打完" + (f"，还有 {_多久(剩)}截止" if 剩 else ""))
        elif 键 == "main_star_bonus":
            贴 = "每天一次"
            段.append("今天的星星奖励还没领，打主世界攒五颗星就能领")
        elif 键 == "main_resource":
            单 = 料.get("竞赛手上")
            满 = 满了(仓)
            贴 = (("竞赛要用" if 单 and not 单.get("夜世界") else "白打") if 满 else "工人等着钱" if 料.get("闲工人") else
                  "马上要用钱" if 料.get("要备") or (料.get("下个工人") or 时 * 99) < 1.5 * 时 else "平常")
            段.append("金币圣水都满了" + ("，但手上的竞赛单要在主世界打" if 贴 == "竞赛要用" else "，抢来的装不下") if 满 else "，".join(f"{名} {_几成(仓[名])}" for 名 in ("金币", "圣水", "黑油") if 仓.get(名) is not None) or "仓库还没读到")
        elif 键 in ("night_star_bonus", "night_resource"):
            闲, 满 = 料.get("闲大师"), 满了(夜仓)
            等 = "" if 满 else str(料.get("夜世界等圣水") or "")
            贴 = ("大师闲着" if 闲 else "马上要用钱" if 等 else "每天一次" if 键 == "night_star_bonus" else "白打" if 满 else "平常")
            if 键 == "night_star_bonus":
                段.append("今天夜世界的星星奖励还没领完")
            段.append("夜世界金币圣水都满了，抢来的装不下" if 满 else f"夜世界金币 {_几成(夜仓.get('金币'))}，圣水 {_几成(夜仓.get('圣水'))}")
            if 等:
                段.append(f"摆新建筑{等}还差圣水，夜世界升大本营等着它")
            夜近 = next((事 for 事 in 料.get("接下来") or [] if 事["世界"] == "夜世界" and 事["多久"] <= 0.5 * 时), None)
            段.append(f"{闲} 个建筑大师闲着" if 闲 else f"{_多久(夜近['多久'])}后有大师或实验室空出来" if 夜近 else "建筑大师都在忙")
        趟, 白 = (料.get("记得") or {}).get(键) or (0, 0)
        if 趟 and 白 >= 常白跑线 * 趟:                  # 长期记忆：同样情况去过好几趟，多半白跑（rc383）
            段.append(f"以前这种情况去了 {趟} 趟，{白} 趟一件没干成")
            贴 = "常白跑" if 贴 in ("平常", "每天一次") else 贴
        出.append({"名": 名, "键": 键, "急": 急, "贴": 贴, "话": "，".join(段)})
    return 出


字母 = "ABCDEFGH"


def 问(配置: dict[str, Any], 系统词: str, 头: str, 选项们: list[str], 尾: str) -> list[float] | None:
    """选择题正着、倒着各问一次，取平均：小模型偏爱排在前面的选项。返回每个选项的把握，没答上来是 None。"""
    from 模块 import 本地模型助手

    总, 几次 = [0.0] * len(选项们), 0
    for 序们 in (range(len(选项们)), range(len(选项们) - 1, -1, -1)):
        序们 = list(序们)
        题 = "\n".join([话 for 话 in (头, *(f"{字母[位]}. {选项们[序]}" for 位, 序 in enumerate(序们)), 尾) if 话])
        答 = 本地模型助手.答选择题(配置, 系统词 + "只回答一个字母。", 题, 字母[:len(序们)])
        if not 答:
            continue
        几次 += 1
        for 位, 序 in enumerate(序们):
            总[序] += 答.get(字母[位], 0.0)
    return [值 / 几次 for 值 in 总] if 几次 else None


def 题_先做(局: dict[str, Any]) -> tuple[str, str, list[str], str]:
    """这一轮先做哪件；先后照它对每个选项的把握排。"""
    系统词 = (
        "你是部落冲突挂机程序的大脑，分配这半小时最先做哪件事。【】是程序算好的情况，轻重是："
        "快过期＞做到一半、竞赛要用＞工人等着钱、大师闲着＞马上要用钱＞每天一次＞平常"
        + ("＞常白跑" if any(事["贴"] == "常白跑" for 事 in 局["事"]) else "") + "。\n"
        "玩家交代过的先听玩家的；上几次没效果的，这次别再选它。"
    )
    尾 = []
    if 局.get("上次"):
        尾.append("上几次：" + "；".join(局["上次"][-3:]))
    if 局.get("交代"):
        尾.append("玩家交代：" + "；".join(局["交代"][:3]))
    return 系统词, "", [f"{事['名']}【{事['贴']}】{事['话']}" for 事 in 局["事"]], "\n".join([*尾, "最先做："])


# 五场是以前「冲缺口」的上限，再多工人空出来要等太久；每多分一批要多花约一分钟去看工人、实验室。
多打几场, 平常几场, 少打几场 = 5, 3, 2
五场要多久 = 25 * 60.0
快满线, 有点满线, 差得多 = 0.88, 0.70, 0.25


def _多空(比: float | None) -> str:
    return "没读到" if 比 is None else "很空" if 比 < 0.35 else "半空" if 比 < 0.7 else "有点满" if 比 < 0.88 else "快满了"


def _值得专抢(名: str, 局: dict[str, Any]) -> bool:
    """另一种快装不下了、马上就要用这种、或者两种差得多，才值得专抢（rc381）。

    以前只要没满就让它挑，几乎每一轮都说「专抢金币」。12/24 拿看过的 1622 个对手推演、再对实际 97 场：
    有钱的对手两种都多，专抢只多抢 5%，另一种少抢 10%，加起来还少 2%。
    """
    仓 = 局.get("仓") or {}
    自, 别 = 仓.get(名), 仓.get("圣水" if 名 == "金币" else "金币")
    if 自 is not None and 自 >= 快满线:
        return False
    if ((局.get("料") or {}).get("要备") or {}).get("要") == 名:
        return True
    return 自 is not None and 别 is not None and (别 >= 快满线 or 别 - 自 >= 差得多)


def _打法们(局: dict[str, Any]) -> list[tuple[str, int]]:
    """值得专抢的、哪种多抢哪种、有点满了少打两场；用不着选的不列，免得它瞎挑。"""
    仓, 料 = 局.get("仓") or {}, 局.get("料") or {}
    两 = [仓.get(名) for 名 in ("金币", "圣水")]
    最少 = min(两) if None not in 两 else 0.0
    if 最少 >= 快满线:
        return [("", 少打几场)]
    要用 = str((料.get("要备") or {}).get("要") or "")
    if 要用 in ("金币", "圣水") and _值得专抢(要用, 局):
        return [(要用, 多打几场)]              # 马上要用哪种就先攒哪种，这条是定死的；12/24 考它只有四成三选对，不问了
    近 = min((float(事["多久"]) for 事 in 料.get("接下来") or [] if 事.get("世界") != "夜世界"), default=None)
    急 = bool(料.get("闲工人")) or 近 is not None and 近 < 五场要多久
    出 = [(名, 多打几场) for 名 in ("金币", "圣水") if _值得专抢(名, 局)]
    return [*出, ("", 平常几场 if 急 else 多打几场), *([("", 少打几场)] if 最少 >= 有点满线 else [])]


def 题_怎么打(局: dict[str, Any]) -> tuple[str, str, list[str], str]:
    """空不空、接下来要用哪种，都写在选项里：12/23 考它「金币 15%、圣水 90%」，光给数字它会反过来专抢圣水。"""
    from 模块.预告 import 差多少

    仓, 备 = 局.get("仓") or {}, (局.get("料") or {}).get("要备") or {}
    系统词 = (
        "你是部落冲突挂机程序的大脑，决定接下来打资源怎么打。接下来要用的那种先攒；"
        "都不急就专抢更空的那种；两种一样空，就哪种多抢哪种；两种都有点满了才少打。"
    )

    def 一行(名: str, 场: int) -> str:
        if not 名:
            return "哪种多抢哪种：两种差不多空" if 场 > 少打几场 else "只打两场就去花掉：两种都有点满了"
        话 = f"专抢{名}：{名}仓库{_多空(仓.get(名))}（{_几成(仓.get(名))}）"
        差 = 差多少(备, ((局.get("料") or {}).get("每场") or {}).get(名))
        return 话 + (f"，{_多久(备['多久'])}后就要用{名}" + (f"，{差}" if 差 else "") if 备.get("要") == 名 else "")

    return 系统词, "", [一行(*项) for 项 in _打法们(局)], "选："


# ------------------------------------------------------------------ 作答和守红线

def 排先后(把握: list[float] | None, 局: dict[str, Any]) -> dict[str, Any] | None:
    """照 AI 的把握从大到小排。红线在这里守：快过期的最晚排第二；白打的不列给它选，先放着；
    老是白跑的排在别的后面——题里写着「常白跑」，12/24 考它四题还是选了四次。玩家交代过的除外，照它听玩家的。
    """
    事们 = 局["事"]
    if not 把握 or len(把握) != len(事们):
        return None
    顺 = sorted(range(len(事们)), key=lambda 序: (事们[序]["贴"] == "常白跑" and not 局.get("交代"), -把握[序], 序))
    全 = [顺[0], *(序 for 序 in 顺[1:] if 事们[序]["急"]), *(序 for 序 in 顺[1:] if not 事们[序]["急"])]
    return {"顺序": [事们[序]["键"] for 序 in 全], "先放着": list(局.get("白打") or []), "把握": round(把握[顺[0]], 2)}


def 定怎么打(把握: list[float] | None, 局: dict[str, Any]) -> dict[str, Any]:
    if not 把握:
        return {"专抢": "", "打几场": 0}
    抢, 场 = _打法们(局)[max(range(len(把握)), key=把握.__getitem__)]
    return {"专抢": _专抢(抢, 局), "打几场": 场}


def _专抢(名: str, 局: dict[str, Any]) -> str:
    """它说抢金币，可金币已经满了，就不听。"""
    仓 = 局.get("仓") or {}
    return 名 if 名 in ("金币", "圣水") and (仓.get(名) is None or 仓[名] < 0.95) else ""


def 理由(安排: dict[str, Any], 局: dict[str, Any]) -> str:
    """照事实写，不用模型写的：小模型选得对，理由却常常是编的，还多花半分钟。"""
    头 = next((事 for 事 in 局["事"] if 事["键"] == (安排["顺序"] or [""])[0]), None)
    段 = [] if 头 is None else ["没有特别急的事" if 头["贴"] == "平常" else "仓库满着没别的活，拿来练打法"
                            if 头["贴"] == "白打" else ("照你交代的" if 局.get("交代") else "没有更该做的事")
                            if 头["贴"] == "常白跑" else f"{'' if 头['名'] == '打资源' else 头['名']}{头['贴']}"]
    段 += [f"{键名.get(键, 键)}装不下" for 键 in 安排.get("先放着") or []]
    段 += [f"{事['名']}老是白跑，往后放" for 事 in 局["事"] if 事["贴"] == "常白跑" and 事 is not 头 and not 局.get("交代")]
    return "，".join(段)


def 说法(安排: dict[str, Any], 规则顺序: list[str] | None = None, 短: bool = False) -> str:
    """给日志和界面用的一句话。"""
    补 = "、".join(话 for 话 in (f"专抢{安排['专抢']}" if 安排.get("专抢") else "",
                             f"一口气 {安排['打几场']} 场" if 安排.get("打几场") else "") if 话)
    名们 = [键名.get(键, 键) + (f"（{补}）" if 键 == "main_resource" and 补 else "") for 键 in 安排["顺序"]]
    if 短:
        return " → ".join(名们[:3])
    句 = f"大脑（AI）安排这一轮{'（上一轮还在打时就想好的）' if 安排.get('提前') else ''}：{' → '.join(名们)}——{安排.get('理由') or '没写理由'}"
    if 规则顺序 and 规则顺序[0] != 安排["顺序"][0]:
        句 += f"（照规则会先做{键名.get(规则顺序[0], 规则顺序[0])}）"
    return 句


# ------------------------------------------------------------------ 上次的安排有没有用

def 记下现状(状态: dict[str, Any], 现在: float) -> dict[str, Any]:
    资, 夜, 竞 = (状态.get(名) if isinstance(状态.get(名), dict) else {} for 名 in ("家乡资源", "夜世界资源", "部落竞赛检查记录"))
    return {"时间": 现在, "金币": 资.get("金币"), "圣水": 资.get("圣水"), "夜金币": 夜.get("金币"), "夜圣水": 夜.get("圣水"),
            "竞赛": 竞.get("当前任务进度") if 竞.get("结果") in ("已接任务", "已有任务") else None, "竞赛单": 竞.get("当前任务时间"),
            "积分": (竞.get("个人积分") or [None])[0], "账": 每天战绩(状态)}


def 每天战绩(状态: dict[str, Any]) -> dict[str, list[int]]:
    """最近两天每天打了几场、夜世界几场、抢回多少（``今日统计`` 是只加不减的）。"""
    按日 = (状态.get("今日统计") if isinstance(状态.get("今日统计"), dict) else {}).get("按日")
    出 = {}
    for 日 in sorted(按日 if isinstance(按日, dict) else {})[-2:]:
        天 = 按日[日] if isinstance(按日[日], dict) else {}
        夜 = 天.get("夜世界") if isinstance(天.get("夜世界"), dict) else {}
        出[日] = [int(值 or 0) for 值 in (天.get("场次"), 夜.get("场次"), 天.get("金币"), 天.get("圣水"))]
    return 出


def 多了多少(前: dict[str, Any], 后: dict[str, Any]) -> tuple[int, int, int, int] | None:
    """两次之间（主世界几场, 夜世界几场, 抢回金币, 抢回圣水）；以前的记录没有战绩就返回 None。"""
    甲, 乙 = 前.get("账"), 后.get("账")
    if not isinstance(甲, dict) or not isinstance(乙, dict) or not 乙:
        return None
    起 = max(甲, default="")
    场, 夜场, 金, 水 = (sum(列[i] for 日, 列 in 乙.items() if 日 >= 起) - (甲[起][i] if 甲 else 0) for i in range(4))
    return 场, 夜场, 金, 水


def _打出来的(前: dict[str, Any], 后: dict[str, Any]) -> list[str] | None:
    """这段时间真打了几场、抢回多少，写成话。"""
    数 = 多了多少(前, 后)
    if 数 is None:
        return None
    场, 夜场, 金, 水 = 数
    段 = []
    if 场 > 0:
        段.append(f"打了 {场} 场，抢到金币 {max(0, 金) / 10000:.0f} 万、圣水 {max(0, 水) / 10000:.0f} 万")
    if 夜场 > 0:
        段.append(f"夜世界打了 {夜场} 场")
    return 段 or ["一场没打成"]


def 看结果(前: dict[str, Any], 后: dict[str, Any]) -> str:
    """两次之间做成了什么。

    rc370：照战绩算。以前拿仓库的数相减，刚开程序时存着的是旧数，12/23 17:57 一场没打成却写「金币多了 168 万」，
    大脑下一次就照着假的结果排。没有战绩的旧记录还照仓库算：花掉的也算在里面，所以少了只说「花掉了」。
    """
    打的 = _打出来的(前, 后)
    段 = list(打的 or [])
    for 名, 键 in () if 打的 is not None else (("金币", "金币"), ("圣水", "圣水"), ("夜世界金币", "夜金币"), ("夜世界圣水", "夜圣水")):
        甲, 乙 = 前.get(键), 后.get(键)
        if 甲 is None or 乙 is None:
            continue
        差 = int(乙) - int(甲)
        if 差 > max(100_000, 0.02 * int(甲)):
            段.append(f"{名}多了 {差 / 10000:.0f} 万")
        elif 差 < -200_000:
            段.append(f"{名}花掉 {-差 / 10000:.0f} 万")
    if (后.get("积分") or 0) > (前.get("积分") or 0):
        段.append(f"竞赛多了 {后['积分'] - (前.get('积分') or 0)} 分")
    elif 前.get("竞赛") and 后.get("竞赛") and 前.get("竞赛单") == 后.get("竞赛单") and 后["竞赛"][0] > 前["竞赛"][0]:
        段.append(f"竞赛做到 {后['竞赛'][0]}/{后['竞赛'][1]}")
    return "、".join(段) or "几乎没变化"


def 上次话(条: dict[str, Any], 现在: float) -> str:
    头 = 键名.get((条.get("顺序") or [""])[0], "")
    return f"{max(1, (现在 - float(条.get('时间') or 现在)) / 60):.0f} 分钟前先{头 if 头.startswith('打') else '做' + 头}，{条.get('结果') or '还没看出来'}"


# ------------------------------------------------------------------ 收集现状

def 每场抢多少(状态: dict[str, Any], 现在: float) -> dict[str, float]:
    """今天平均一场抢回多少；今天还没打几场就不算。"""
    表 = ((状态.get("今日统计") or {}).get("按日") or {}).get(time.strftime("%Y-%m-%d", time.localtime(现在))) or {}
    场 = int(表.get("收益场次") or 0)
    return {名: float(表.get(名) or 0) / 场 for 名 in ("金币", "圣水")} if 场 >= 3 else {}


def 收集(数据库, 设置, 键们: list[str], 现在: float, 接下来: list[dict[str, Any]] | None = None, 还要打几场: int = 0,
       根目录=None, 记得: dict[str, tuple[int, int]] | None = None) -> dict[str, Any]:
    """从已经读到的记录里凑这一局，不碰画面。``记得``：同样情况下以前每件事去过几趟、白跑几趟（空跑看守记的）。

    ``还要打几场``：提前想下一轮时，把手上这一批打完能抢回的先算进仓库，想的就是「做完这件以后」的情况。
    """
    from 模块 import 预告
    from 模块.公共 import 任务端口
    from 模块.公共.活动日历 import 当前活动状态

    状态 = getattr(数据库.获取最新完整状态(), "状态数据", None) or {}

    def 占比(名: str) -> dict[str, float]:
        资 = 状态.get(名) if isinstance(状态.get(名), dict) else {}
        限 = 资.get("储罐参考上限") or {}
        return {仓: int(资[仓]) / int(限[仓]) for 仓 in ("金币", "圣水", "黑油") if 资.get(仓) is not None and 限.get(仓)}

    仓, 每场 = 占比("家乡资源"), 每场抢多少(状态, 现在)
    资 = 状态.get("家乡资源") if isinstance(状态.get("家乡资源"), dict) else {}
    有 = {名: int(资[名]) for 名 in ("金币", "圣水") if 资.get(名) is not None}
    if 还要打几场 > 0:
        限 = 资.get("储罐参考上限") or {}
        for 名, 平均 in 每场.items():
            if 名 in 仓 and 限.get(名):
                仓[名] = min(1.0, 仓[名] + 平均 * 还要打几场 / float(限[名]))
                有[名] = int(仓[名] * float(限[名]))
    竞 = 状态.get("部落竞赛检查记录") if isinstance(状态.get("部落竞赛检查记录"), dict) else {}
    料: dict[str, Any] = {"仓": 仓, "夜仓": 占比("夜世界资源"), "闲大师": (状态.get("夜世界工人状态") or {}).get("空闲"),
                         "竞赛积分": 竞.get("个人积分"), "记得": 记得 or {}}
    料["闲工人"] = max(0, int((状态.get("工人状态") or {}).get("空闲工人") or 0) - (1 if getattr(设置, "留一个工人刷墙", False) is True else 0))
    料["夜世界等圣水"] = 任务端口.取("还要攒圣水")(数据库, 状态.get("夜世界资源"))
    料["接下来"] = 接下来 or []
    料["要备"], 料["每场"] = 预告.要备的钱(料["接下来"], 仓, 有)[1], 每场
    if 竞.get("结果") in ("已接任务", "已有任务"):
        料["竞赛手上"] = {"进度": 竞.get("当前任务进度"), "夜世界": 竞.get("当前任务类型") == _夜世界竞赛类型()}
    料["竞赛还剩"] = getattr(当前活动状态("部落竞赛", 现在), "距结束秒", None)
    截止 = float(任务端口.取("读取排位记录")(数据库).get("截止") or 0.0)
    料["排位还剩"] = 截止 - 现在 if 截止 > 现在 else None
    事们 = 列事(键们, 料)
    有用 = [事 for 事 in 事们 if 事["贴"] != "白打" or 事["急"]]
    try:
        候选 = 预告.几个候选(设置, {**状态, "家乡资源": {**资, **有}} if 有 else 状态, 根目录, 现在)
    except Exception:
        记录当前异常()
        候选 = {}
    return {"候选": 候选, "时间": 现在, "事": 有用 or 事们, "白打": [事["键"] for 事 in 事们 if 有用 and 事 not in 有用], "仓": 仓, "料": 料, "现状": 记下现状(状态, 现在)}


def 玩家交代(根目录=None) -> list[str]:
    """用户在「AI 经验」里交代过的话，最近的在前。"""
    from 模块 import AI经验库

    return [str(条.get("理由") or "") for 条 in AI经验库.读取AI经验(最多条数=60, 根目录=根目录)
            if str(条.get("反馈")) == "用户指定生效" and 条.get("理由")][:3]


def _夜世界竞赛类型() -> str:
    from 模块.公共 import 任务端口

    return 任务端口.取("夜世界任务类型")


# ------------------------------------------------------------------ 换不换号

号贴轻重 = {"有活没派": 4, "还没看过": 4, "马上有活": 3, "很久没看": 2, "很缺钱": 2, "能打资源": 1, "没事做": 0}


def 能去(势们: list[dict[str, Any]]) -> set[int]:
    """哪些号可以让 AI 选。分了主副的照 ``换号参谋.能去哪些``：重点是主号，副号有活才列出来；人在主号时留不留由它定。

    12/23 考题：两边都平常，它也有六成想换去副号；换一次三分钟，主号优先，这条由程序守。
    """
    from 模块 import 换号参谋

    去们 = 换号参谋.能去哪些(势们)
    if 去们 is None:
        return {0} | {序 for 序 in range(1, len(势们)) if 号贴轻重[_号贴(势们[序])] > 0}
    return 去们 if 换号参谋._有活没派(next(势 for 势 in 势们 if 势.get("主号"))) or not 势们[0].get("主号") else {0} | 去们


def _号贴(势: dict[str, Any]) -> str:
    from 模块 import 换号参谋

    if 势["没看过"]:
        return "还没看过"
    if 换号参谋._有活没派(势):
        return "有活没派"
    if 势["下个工人"] is not None and 势["下个工人"] <= 0.5 * 时:
        return "马上有活"
    if 换号参谋._仓满(势):
        return "没事做"
    仓 = [势["仓"][名] for 名 in ("金币", "圣水") if 名 in 势["仓"]]
    return "很久没看" if 势["多久没看"] >= 换号参谋.很久没看秒 else "很缺钱" if 仓 and min(仓) < 0.35 else "能打资源"


def _号话(势: dict[str, Any]) -> str:
    from 模块 import 换号参谋

    if 势["没看过"]:
        return "还没进去看过"
    段 = [f"{势['闲工人']} 个工人闲着" if 势["闲工人"] else
         f"{_多久(势['下个工人'])}后有工人空出来" if (势["下个工人"] or 99 * 时) <= 1.5 * 时 else "工人都在忙"]
    if 势["研究空"]:
        段.append("实验室空着")
    段.append("仓库满了，再打装不下" if 换号参谋._仓满(势) else
             "、".join(f"{名} {_几成(势['仓'].get(名))}" for 名 in ("金币", "圣水") if 势["仓"].get(名) is not None))
    if 势["多久没看"]:
        段.append(f"{_多久(势['多久没看'])}没去看了")
    return "，".join(话 for 话 in 段 if 话)


def 题_去哪(势们: list[dict[str, Any]], 待了: float, 去们: list[int]) -> tuple[str, str, list[str], str]:
    分主副 = any(势.get("主号") for 势 in 势们)
    系统词 = (
        "你是部落冲突挂机程序的大脑，决定接下来照看哪个号。一次只能跑一个号。【】是程序算好的情况，轻重是："
        "有活没派、还没看过＞马上有活＞很久没看、很缺钱＞能打资源＞没事做。"
        + ("一样重就选主号。" if 分主副 else "一样重就留下，别来回跑。")
    )

    def 一行(序: int) -> str:
        势 = 势们[序]
        身份 = ("主号" if 势.get("主号") else "副号") if 分主副 else "这个号" if 序 == 0 else "另一个号"
        return f"{'留在' if 序 == 0 else '换到'}{身份}【{_号贴(势)}】{_号话(势)}"

    return 系统词, f"在现在这个号待了 {_多久(max(60.0, 待了))}。", [一行(序) for 序 in 去们], "选："


def _去哪原因(势们: list[dict[str, Any]], 去: int) -> str:
    势 = 势们[去]
    身份 = ("主号" if 势.get("主号") else "副号") if any(项.get("主号") for 项 in 势们) else f"{势['本']} 本的号"
    return f"{身份}{_号话(势)}"


# ------------------------------------------------------------------ 下一个升谁、研究什么

挑一次管多久 = 4 * 时
当场最多等 = 25.0          # 真要派工人了才问的那一次；模型睡着了要先醒，平常十来秒
_挑过: dict[tuple[str, str], dict[str, Any]] = {}          # (槽键, 类) → {"名", "从", "时间", "交代"}


用处轻重 = {"进攻核心": "最要紧", "英雄": "最要紧", "仓库": "要紧", "防御": "一般", "产量": "不急", "正在用": "最要紧", "常用": "要紧", "少用": "不急"}


def 题_挑(类: str, 候选们: list[dict[str, Any]], 局: dict[str, Any]) -> tuple[str, str, list[str], str]:
    """从程序列好的几个里挑下一个。

    轻重直接写在每一项里（只写「仓库＞防御」它对不上号）；价钱不写：12/23 考它，写了价钱、还差几场，
    它就专挑便宜的、快攒够的，兵营还差三场也不要。
    """
    都够 = not any(项["差"] for 项 in 候选们)
    系统词 = (
        "你是部落冲突挂机程序的大脑，挑" + ("下一个工人升什么。" if 类 == "建筑" else "实验室下一个研究什么。")
        + ("" if 都够 else "现在钱都还不够，挑好了就专门为它攒。")
        + "【】是它有多要紧：最要紧＞要紧＞一般＞不急。" + ("哪种钱快满了，就先花哪种，不然浪费。" if 都够 else "")
        + "玩家交代过的先听玩家的。"
    )
    行 = [f"{项['名']}【{用处轻重[项['用']]}】{项['用']}，花{项['币']}" + ("（快满了）" if 项["快满"] and 都够 else "")
         + (f"，要 {_多久(项['秒'])}" if 项["秒"] else "") for 项 in 候选们]
    交代 = ["玩家交代：" + "；".join(局["交代"][:3])] if 局.get("交代") else []
    return 系统词, "", 行, "\n".join([*交代, "先升：" if 类 == "建筑" else "先研究："])


def 该问的(类: str, 候选们: list[dict[str, Any]], 交代: list[str]) -> list[dict[str, Any]]:
    """拿去问它的只留最要紧的那一档，和钱快满了该先花掉的；玩家交代里点到名字的才整张给它看。

    12/24 11:35 副号的主力都满级了，剩下四样一样重，照排好的先后该先研究飞龙，它挑了冰冻，说不出为什么。
    实验室同一档的照先后来（按这个号真在用的阵容排的）：名字之间没有别的可比，问它也是瞎挑。
    """
    if any(项["名"] in 话 for 项 in 候选们 for 话 in 交代):
        return 候选们
    档 = ["最要紧", "要紧", "一般", "不急"]

    def 顶(们: list[dict[str, Any]]) -> list[dict[str, Any]]:
        最 = min((档.index(用处轻重[项["用"]]) for 项 in 们), default=0)
        留 = [项 for 项 in 们 if 档.index(用处轻重[项["用"]]) == 最]
        return 留[:1] if 类 == "实验室" else 留

    留 = 顶(候选们)
    return 留 if any(项["快满"] for 项 in 留) else 留 + 顶([项 for 项 in 候选们 if 项["快满"]])


def 挑下一个(配置: dict[str, Any], 局: dict[str, Any], 槽键: str) -> None:
    """候选变了、交代变了、或者过了四小时才重挑；只剩一个就不用问。"""
    for 类, 候选们 in (局.get("候选") or {}).items():
        从, 旧 = [项["名"] for 项 in 候选们], _挑过.get((槽键, 类))
        if len(从) < 2:
            with _锁:
                _挑过.pop((槽键, 类), None)
            continue
        if 旧 and 旧["从"] == 从 and 旧["交代"] == list(局.get("交代") or []) and 0 <= 局["时间"] - 旧["时间"] < 挑一次管多久:
            continue
        问的 = 该问的(类, 候选们, list(局.get("交代") or []))
        把握 = [1.0] if len(问的) == 1 else 问(配置, *题_挑(类, 问的, 局))
        if 把握:
            with _锁:
                _挑过[(槽键, 类)] = {"名": 问的[max(range(len(问的)), key=把握.__getitem__)]["名"], "从": 从, "时间": 局["时间"], "问过": len(问的) > 1,
                                 "交代": list(局.get("交代") or [])}


def 取挑(设置, 类: str, 队列: list[str], 现在: float | None = None) -> str:
    """你在聊天里点名的最先；其次大脑挑的。没开 AI、还没挑、挑的已经不在队列里，都是空的，照规则走。"""
    from 模块 import 吩咐

    if (点 := (吩咐.点名(类) or {}).get("名")) in 队列:
        return 点
    if not 开着(设置) or not _挑过:
        return ""
    from 模块 import 多账号隔离

    挑 = _挑过.get((str(多账号隔离.读取索引().get("当前槽键") or "default"), 类))
    现在 = time.time() if 现在 is None else 现在
    return 挑["名"] if 挑 and 挑["名"] in 队列 and 0 <= 现在 - 挑["时间"] < 挑一次管多久 else ""


def _当场挑(设置, 类: str, 候选们: list[dict[str, Any]], 队列: list[str], 根目录, 现在: float) -> str:
    """提前挑好的买不起了（12/23 23:43：打完先刷掉 2500 万的墙），拿现在买得起的几个再问一次。

    等不到就照规则走；它晚一点答上来的留着，下次还能用。
    """
    global _线
    from 模块 import 多账号隔离, 本地模型助手

    槽键 = str(多账号隔离.读取索引().get("当前槽键") or "default")
    if (_在想.is_set() or _在挑.is_set()) and _线 is not None:
        _线.join(当场最多等)
        挑 = 取挑(设置, 类, 队列, 现在)
        if _在想.is_set() or _在挑.is_set() or 挑 in [项["名"] for 项 in 候选们]:
            return 挑                          # 后台那次还没想完就不再排队
    if 0 <= 现在 - max(_没成.get(槽键, 0.0), _当场没成.get((槽键, 类), 0.0)) < 多久想一次:
        return ""                              # 刚刚才没答上来，别再让工人干等
    局 = {"候选": {类: 候选们}, "交代": 玩家交代(根目录), "时间": 现在}
    _在挑.set()

    def 跑():
        try:
            挑下一个({**本地模型助手.从设置读取配置(设置), "超时秒": 90}, 局, 槽键)
        except Exception:
            记录当前异常()
        finally:
            _在挑.clear()

    _线 = threading.Thread(target=跑, name="大脑当场挑", daemon=True)
    _线.start()
    _线.join(当场最多等)
    挑 = 取挑(设置, 类, 队列, 现在)
    if 挑 not in [项["名"] for 项 in 候选们]:
        _当场没成[(槽键, 类)] = 现在
    return 挑


def 先找哪个(设置, 状态: dict[str, Any], 类: str, 队列: list[str], 根目录=None, 现在: float | None = None) -> tuple[str, str]:
    """（先找哪个，给日志看的一句）。菜单是从上往下看的，不先指定就变成「谁排在菜单上面升谁」。

    大脑挑的先；没开 AI 就是买得起里排最前的。买不起两样以上就不用专门找，照原来的整张看。
    """
    from 模块 import 吩咐, 预告

    if (点 := (吩咐.点名(类) or {}).get("名")) in 队列:
        return 点, ""                          # 排队的时候已经说过了（吩咐.先花别的）
    现在 = time.time() if 现在 is None else 现在
    够们 = [项 for 项 in 预告.几个候选(设置, 状态, 根目录, 现在, {类: 队列}).get(类) or [] if not 项["差"]]
    够 = [项["名"] for 项 in 够们]
    if len(够) < 2:
        return "", ""
    挑, 升 = 取挑(设置, 类, 队列, 现在), "研究" if 类 == "实验室" else "升"
    if 挑 not in 够 and 开着(设置):
        挑 = _当场挑(设置, 类, 够们, 队列, 根目录, 现在)
    if 挑 in 够:
        问过 = any(料["名"] == 挑 and 料.get("问过", True) for (_, 哪), 料 in list(_挑过.items()) if 哪 == 类)
        return 挑, f"{'大脑（AI）挑的' if 问过 else '最要紧的就是它'}：先{升}{挑}（钱够的有 {'、'.join(够)}" + (f"；照规则会先{升}{够[0]}）" if 挑 != 够[0] else "）")
    return 够[0], f"钱够的有 {'、'.join(够)}，先{升}排最前的{够[0]}"


# ------------------------------------------------------------------ 后台想

_想好: dict[str, dict[str, Any]] = {}          # 槽键 → 安排
_没成: dict[str, float] = {}                   # 槽键 → 上次没答上来是什么时候
_当场没成: dict[tuple[str, str], float] = {}
_线: threading.Thread | None = None
_代 = 0                                       # 换一次号加一：换号前开始想的，想好了也不要


def 在想() -> bool:
    return _在想.is_set()


def 开着(设置) -> bool:
    return bool(getattr(设置, "是否启用本地模型辅助", False)) and bool(getattr(设置, "本地模型托管参谋", True))


def 想(设置, 局: dict[str, Any], 卡们: list | None = None, 势们: list[dict[str, Any]] | None = None, 待了: float = 0.0) -> dict[str, Any] | None:
    """问三道选择题：先做哪件、资源怎么打、照看哪个号。先后没答上来就当没有安排，照规则走。"""
    from 模块 import 本地模型助手

    配置 = 本地模型助手.从设置读取配置(设置)
    if not 配置.get("启用") or not 配置.get("托管参谋") or not 局["事"]:
        return None
    配置 = {**配置, "超时秒": max(90, int(配置.get("超时秒") or 0))}      # 没人等它，慢一点没关系
    安排 = 排先后(问(配置, *题_先做(局)) if len(局["事"]) > 1 else [1.0], 局)
    if 安排 is None:
        return None
    只有一种 = len(_打法们(局)) == 1      # 用不着选就不问
    安排.update(定怎么打([1.0] if 只有一种 else 问(配置, *题_怎么打(局)), 局) if "main_resource" in 安排["顺序"] else {"专抢": "", "打几场": 0})
    安排.update(时间=局["时间"], 理由=理由(安排, 局), 现状=局.get("现状") or {}, 贴=贴们(局), 提前=bool(局.get("提前")))
    if 卡们 and 势们 and len(势们) > 1:
        去们 = sorted(能去(势们))
        把握 = 问(配置, *题_去哪(势们, 待了, 去们)) if len(去们) > 1 else [1.0]
        if 把握:
            去 = 去们[max(range(len(去们)), key=把握.__getitem__)]
            卡 = 卡们[去]
            安排["换号建议"] = {
                "时间": 局["时间"], "从": 卡们[0].槽键, "换": 去 != 0, "槽键": 卡.槽键, "名": 卡.名称, "标签": 卡.标签,
                "大本营": 卡.大本营, "原因": _去哪原因(势们, 去), "先做": "", "来源": "AI" if len(去们) > 1 else "主号优先"}
    return 安排


def 后台想(设置, 局: dict[str, Any], 槽键: str, 卡们: list | None = None, 势们: list | None = None, 待了: float = 0.0) -> bool:
    """不占游戏时间：开个线程去问，想好了放着，托管排先后时来拿。"""
    global _线
    if _在想.is_set() or _在挑.is_set():
        return False
    _在想.set()
    这代 = _代

    def 跑():
        try:
            安排 = 想(设置, 局, 卡们, 势们, 待了)
            with _锁:
                if 这代 != _代:
                    return
                if 安排 is None:
                    _没成[槽键] = 局["时间"]
                    return
                _想好[槽键] = 安排
            from 模块 import 多账号隔离

            建议 = 安排.get("换号建议")
            if 建议 and str(多账号隔离.读取索引().get("当前槽键") or "default") == 槽键:
                多账号隔离.记换号建议({**建议, "安排": 说法(安排, 短=True)})
            _在挑.set()
            _在想.clear()                      # 安排已经能用了，挑下一个升谁不用人等
            from 模块 import 本地模型助手

            挑下一个({**本地模型助手.从设置读取配置(设置), "超时秒": 90}, 局, 槽键)
        except Exception:
            记录当前异常()
        finally:
            _在想.clear()
            _在挑.clear()

    _线 = threading.Thread(target=跑, name="大脑", daemon=True)
    _线.start()
    return True


def 贴们(局: dict[str, Any]) -> dict[str, str]:
    return {事["键"]: 事["贴"] for 事 in 局.get("事") or []}


def 该想了(槽键: str, 局: dict[str, Any]) -> bool:
    """``局["提前"]``：手上这批还在打，先想下一轮（十分钟内刚想过就不用）；到了一轮开头，情况没变就用提前想好的。"""
    with _锁:
        旧, 没成 = _想好.get(槽键), _没成.get(槽键, 0.0)
    if _在想.is_set() or _在挑.is_set() or 0 <= 局["时间"] - 没成 < 多久想一次:
        return False                           # 正在想；或者刚才没答上来，先照规则走，过一刻钟再叫它
    if 旧 is None or not 0 <= 局["时间"] - 旧["时间"] < (提前想秒 if 局.get("提前") else 多久想一次):
        return True
    if (旧.get("现状") or {}).get("竞赛单") != (局.get("现状") or {}).get("竞赛单"):      # 竞赛做完一单、接了新的，重新排
        return True
    return not 局.get("提前") and "贴" in 旧 and 旧["贴"] != 贴们(局)


def 取安排(槽键: str, 现在: float | None = None, 等: float = 0.0) -> dict[str, Any] | None:
    if 等 > 0 and _在想.is_set() and _线 is not None:
        _线.join(等)
    现在 = time.time() if 现在 is None else 现在
    with _锁:
        安排 = _想好.get(槽键)
    return dict(安排) if 安排 and 0 <= 现在 - 安排["时间"] < 安排管多久 else None


def 忘掉() -> None:
    """换了号：以前排的、正在想的都不算了，回来重新想。"""
    global _代
    with _锁:
        _代 += 1
        _想好.clear()
        _没成.clear()


def 照着排(规则顺序: list[str], 安排: dict[str, Any]) -> list[str]:
    """只在规则说现在能做的里面重排；它没提到的接在后面，先放着的排最后（装得下了才会真的去做）。"""
    放着 = [键 for 键 in 规则顺序 if 键 in (安排.get("先放着") or [])]
    前 = [键 for 键 in 安排["顺序"] if 键 in 规则顺序 and 键 not in 放着]
    return [*前, *(键 for 键 in 规则顺序 if 键 not in 前 and 键 not in 放着), *放着]


def 重置() -> None:
    """测试用。"""
    global _线
    with _锁:
        _想好.clear()
        _没成.clear()
        _挑过.clear()
        _当场没成.clear()
    _在想.clear()
    _在挑.clear()
    _线 = None


# ------------------------------------------------------------------ 记账：上几次怎么排、后来怎样

def 读账(数据库) -> list[dict[str, Any]]:
    from 模块.公共 import 日常公共

    条们 = 日常公共.读取任务记录(数据库, 记录键).get("安排")
    return [条 for 条 in 条们 if isinstance(条, dict)] if isinstance(条们, list) else []


def 结上次的账(数据库, 现状: dict[str, Any]) -> tuple[list[str], str]:
    """给上一次安排补上结果。返回（最近几次的话，新结出来的一句）。"""
    from 模块.公共 import 日常公共

    条们, 新 = 读账(数据库), ""
    现在 = float(现状["时间"])
    for 条 in 条们[-1:]:
        if not 条.get("结果") and 现在 - float(条.get("时间") or 0) >= 300:
            条["结果"] = 看结果(条.get("现状") or {}, 现状)
            新 = f"大脑核对：{上次话(条, 现在)}"
            日常公共.写入任务记录(数据库, 记录键, {"安排": 条们[-30:]})
    近 = [条 for 条 in 条们 if 条.get("结果") and 0 <= 现在 - float(条.get("时间") or 0) < 3 * 时]
    return [上次话(条, 现在) for 条 in 近[-3:]], 新


def 记账(数据库, 安排: dict[str, Any], 规则顺序: list[str], 现状: dict[str, Any]) -> None:
    from 模块.公共 import 日常公共

    条们 = 读账(数据库)
    条们.append({"时间": 现状["时间"], "顺序": 安排["顺序"], "先放着": 安排.get("先放着") or [], "专抢": 安排.get("专抢") or "",
               "打几场": 安排.get("打几场") or 0, "理由": 安排.get("理由") or "", "规则": 规则顺序[:1], "现状": 现状})
    日常公共.写入任务记录(数据库, 记录键, {"安排": 条们[-30:]})


def 读库摘要(数据库, 起: float, 止: float) -> str:
    """早报用：这段时间大脑排了几次、有几次跟规则不一样。"""
    from 模块 import 停摆检查

    记 = (停摆检查.读库日常记录(数据库) or {}).get(记录键)
    条们 = 记.get("安排") if isinstance(记, dict) else None
    条们 = [条 for 条 in (条们 if isinstance(条们, list) else []) if isinstance(条, dict) and 起 <= float(条.get("时间") or 0) <= 止]
    if not 条们:
        return ""
    不同 = sum(1 for 条 in 条们 if (条.get("规则") or [""])[0] != (条.get("顺序") or [""])[0])
    末 = 条们[-1]
    return (f"大脑（AI）：排了 {len(条们)} 次，{不同} 次跟规则不一样；最近一次先{键名.get((末.get('顺序') or [''])[0], '')}"
            + (f"，{末['结果']}" if 末.get("结果") else ""))
