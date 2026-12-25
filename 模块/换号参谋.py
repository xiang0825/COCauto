"""换号参谋：几个号轮流跑时，看两边的情况决定换不换、接下来先做什么。

以前只会死守一条（工人和实验室都忙就换），不管对面有没有事做：两边都忙着也照样来回跑。
rc353 起分主号、副号：主号有活一定先做主号，主号没活可派才去副号，派完就回来（``能去哪些``）。
现在规则只守边界（``轮流换号``：刚到的不换、手上有事不换、待太久一定换），中间这一段把两边的情况写成
几句话问 AI。AI 只能从给出的选项里挑，不碰坐标、不碰花钱；没开 AI 或没答上来，就按同样的情况打分挑。

题目里只写「甲号、乙号」和几本，不写玩家名字和 UID。
"""
from __future__ import annotations

import threading
import time
from typing import Any

from 工具包.异常记录 import 记录当前异常

时 = 3600.0
轮流开着多久想一次, 没开多久想一次, 建议管多久 = 600.0, 3600.0, 1500.0
号名 = "甲乙丙丁戊己"
# 每轮开头一定先做的（收菜、领免费的、派工人、开研究、刷墙）不用挑；能挑的是接着先忙哪一样
先做选项 = {
    "打资源": ("main_resource", "打主世界抢金币圣水，仓库还空着、马上要用钱时选"),
    "竞赛任务": ("event", "部落竞赛有任务在手上，或还没拿满分时选"),
    "打排位": ("ranked_battle", "还有排位进攻没打时选"),
    "拿星星": ("main_star_bonus", "今天的胜利之星还没拿满时选"),
    "夜世界": ("night_resource", "夜世界的工人或研究空着时选"),
}
很久没看秒 = 4 * 时
刷墙隔多久去 = 0.5 * 时
_锁 = threading.Lock()
_在想 = threading.Event()


def _小时话(秒: float) -> str:
    return f"{秒 / 60:.0f} 分钟" if 秒 < 时 else f"{秒 / 时:.0f} 小时" if 秒 < 48 * 时 else f"{秒 / 时 / 24:.0f} 天"


def 局势(卡, 现在: float, 留一个刷墙: bool = False) -> dict[str, Any]:
    """从账号卡里挑出跟「现在去有没有事做」有关的几样。"""
    from 模块.公共.建筑常量 import 占着工人

    占 = sorted(项.剩余秒(现在) for 项 in 卡.升级 if 占着工人(项) and 项.剩余秒(现在) > 0)
    研 = [项.剩余秒(现在) for 项 in 卡.升级 if 项.世界 == "主世界" and 项.类别 == "实验室" and 项.剩余秒(现在) > 0]
    夜 = [项 for 项 in 卡.升级 if 项.世界 == "夜世界" and 项.剩余秒(现在) > 0]
    闲 = 卡.工人[0] if 卡.工人 else None
    仓 = {格.名称: 格.占比 for 格 in 卡.资源 if 格.现有 is not None and 格.上限 > 0}
    没看 = max(0.0, 现在 - 卡.上次看) if not 卡.当前 and 卡.上次看 else 0.0
    # rc381：最后一个工人是留着刷墙的，可仓库都满了，正该去刷墙，不能算「没活」。12/24 06:49 副号空出一个工人、
    # 金币圣水全满，主号也满着没事做，还是等了四个小时才去（一去就刷了 12 块墙）。隔半小时才算，免得来回跑。
    该刷墙 = bool(闲) and 没看 >= 刷墙隔多久去 and 仓满着(仓)
    # 规矩是全部升满才升大本营：小号的大本营正在升，剩下的工人就真没东西可升，别为他跑一趟、也别在那边干等（12/25）
    等升本 = bool(闲) and 0 < int(卡.大本营 or 0) < 7 and any(
        项.世界 == "主世界" and "大本营" in 项.名称 and 项.剩余秒(现在) > 0 for 项 in 卡.升级)
    return {
        "本": 卡.大本营, "主号": getattr(卡, "主号", False) is True, "没看过": 卡.没进去过 or not 卡.工人,
        # 两个工人的小号不留人刷墙（刷墙工人.只剩一个 也是三个以上才留），空几个就算几个
        "等升本": 等升本,
        "闲工人": 0 if 等升本 else max(0, 闲 - (1 if 留一个刷墙 and 卡.工人[1] >= 3 and not 卡.没进去过 and not 该刷墙 else 0)) if 闲 is not None else None,
        "工人总数": 卡.工人[1] if 卡.工人 else None,
        "下个工人": 占[0] if 占 else None,
        "研究空": _研究空(卡, 研, 没看),
        "研究还要": min(研) if 研 else None,
        "夜世界在忙": len(夜),
        "仓": 仓,
        "多久没看": 没看,
    }


def 没有实验室(本) -> bool:
    """3 本才有实验室。以前 2 本的号一直算「实验室空着」，就老觉得它有活没派，白白往那边跑（12/25）。"""
    return 0 < int(本 or 0) < 3


def _研究空(卡, 研: list[float], 没看: float) -> bool:
    """rc383：离开时右下角写着实验室在忙、只是没读到还要多久的，不当成空着（以前会为这个白跑一趟）。

    记过倒计时、已经走完的才算空；很久没看了也算，反正该回去看一眼。
    """
    if 没有实验室(卡.大本营):
        return False
    if 卡.当前 and 卡.实验室空闲 is not None:
        return bool(卡.实验室空闲)
    if 研:
        return False
    return 卡.研究做完了 or 卡.实验室空闲 is None or bool(卡.实验室空闲) or 没看 >= 很久没看秒


def 事情多少(势: dict[str, Any]) -> float:
    """现在去这个号有多少事可做；只用来在 AI 没答时挑，和拦下明显不对的回答。"""
    if 势["没看过"]:
        return 4.0
    分 = 2.0 * min(3, 势["闲工人"] or 0) + (2.0 if 势["研究空"] else 0.0)
    if 势["下个工人"] is not None and 势["下个工人"] <= 时:
        分 += 1.0
    仓 = [势["仓"].get(名) for 名 in ("金币", "圣水") if 势["仓"].get(名) is not None]
    if 仓:
        空 = 1 - sum(仓) / len(仓)
        分 += 2.0 * 空 if 空 > 0.1 else -1.0          # 仓库满着，打来的也装不下
    return 分 + min(2.0, 势["多久没看"] / (3 * 时))


def _有活没派(势: dict[str, Any]) -> bool:
    return bool(势["没看过"] or 势["闲工人"] or 势["研究空"])


def 仓满着(仓: dict[str, float]) -> bool:
    比们 = [仓[名] for 名 in ("金币", "圣水") if 名 in 仓]
    return bool(比们) and min(比们) >= 0.9


def _仓满(势: dict[str, Any]) -> bool:
    return 仓满着(势["仓"])


def 主号的活(势: dict[str, Any]) -> str:
    """人在副号时看主号那边有没有事要做；有就说是什么事，没有是空的。"""
    if 势["没看过"]:
        return "还没进去看过"
    if 势["闲工人"]:
        return f"有 {势['闲工人']} 个工人闲着"
    if 势["研究空"]:
        return "实验室空着"
    if 势["下个工人"] is not None and 势["下个工人"] <= 600:
        return "马上有工人空出来"
    return f"{_小时话(势['多久没看'])}没看了" if 势["多久没看"] >= 很久没看秒 else ""


def 能去哪些(势们: list[dict[str, Any]]) -> set[int] | None:
    """有主副号之分时，去哪些才对；没分主副返回 None，照两边事情多少来挑。

    重点是主号：副号有活没派、或四个小时没看了才去，派完就回。主号仓库满了也不去副号攒钱——
    以前因为「主号的满了、副号还装得下」，一去就待三四个小时（12/24 用户：我的重点明明是主号，rc381）。
    """
    主 = next((序 for 序, 势 in enumerate(势们) if 势.get("主号")), None)
    if 主 is None:
        return None
    if _有活没派(势们[主]):
        return {主}
    if 主:                                     # 人在副号：副号的活派完就回主号
        return {0, 主} if _有活没派(势们[0]) else {主}
    等着的 = {序 for 序, 势 in enumerate(势们) if 序 and _有活没派(势)}
    return 等着的 or {0} | {序 for 序, 势 in enumerate(势们) if 序 and 势["多久没看"] >= 很久没看秒}


def 去掉白打的(势们: list[dict[str, Any]], 能先做: list[str] | None) -> list[str]:
    """留在这个号已成定局、金币圣水又都满了：打来的装不下，「打资源」就不给选（rc359）。"""
    能 = [名 for 名 in (能先做 or list(先做选项)) if 名 in 先做选项]
    留定了 = len(势们) == 1 or 能去哪些(势们) == {0}
    少 = [名 for 名 in 能 if 名 != "打资源"] if 留定了 and _仓满(势们[0]) else 能
    return 少 or 能


def _一段(名: str, 势: dict[str, Any], 当前: bool, 待了: float, 分主副: bool = False) -> str:
    """先把「有没有活可派」算成结论贴在最前面，小模型自己从一串数字里看会看反。"""
    身份 = ("主号，" if 势.get("主号") else "副号，") if 分主副 else ""
    头 = f"{名}号（{身份}{势['本']} 本，" + (f"现在就在这个号，已经待了 {_小时话(待了)}）：" if 当前 else "另一个号）：")
    if 势["没看过"]:
        return 头 + "【没进去看过】，不知道工人和实验室空不空。"
    头 += "【有活没派】" if _有活没派(势) else "【没有活可派】"
    头 += "【仓库满了】" if _仓满(势) else ""
    段 = []
    if 势["闲工人"]:
        段.append(f"有 {势['闲工人']} 个工人闲着没活干")
    else:
        段.append("工人都在忙" + (f"，最快的还要 {_小时话(势['下个工人'])}" if 势["下个工人"] else ""))
    段.append("还没有实验室" if 没有实验室(势["本"]) else "实验室空着没研究" if 势["研究空"] else
             "实验室在研究" + (f"，还要 {_小时话(势['研究还要'])}" if 势["研究还要"] else ""))
    段 += [f"{仓名}仓库 {满:.0%}" for 仓名, 满 in 势["仓"].items()]
    if not 0 < int(势["本"] or 0) < 4:         # 4 本才去得了夜世界
        段.append(f"夜世界有 {势['夜世界在忙']} 项在升" if 势["夜世界在忙"] else "夜世界没有东西在升")
    if not 当前 and 势["多久没看"]:
        段.append(f"{_小时话(势['多久没看'])}没去看了，采集器里攒着资源")
    return 头 + "；".join(段) + "。"


def 出题(势们: list[dict[str, Any]], 待了: float, 手上: str = "", 能先做: list[str] | None = None,
        能去: set[int] | None = None) -> tuple[str, str]:
    """第一个是现在这个号。``能去``：规则已经排除掉的号不列出来，免得它选错白问一次。"""
    能先做 = [名 for 名 in (能先做 or list(先做选项)) if 名 in 先做选项]
    分主副 = any(势.get("主号") for 势 in 势们)
    系统词 = (
        "你帮玩家照看部落冲突的几个账号。电脑一次只能跑一个号，换一次要花两三分钟。甲号是现在这个号。主号最优先，副号有空才照看。\n"
        "按顺序看，哪条对得上就照哪条：\n"
        "1. 主号【有活没派】或【没进去看过】：去主号（已经在主号就留下）。\n"
        "2. 主号没有活可派，副号【有活没派】或【没进去看过】：去副号（已经在副号就留下派完）。\n"
        "3. 都没有活可派：去主号（已经在主号就留下）。只有副号超过 4 小时没看，才去副号看一眼。\n"
    ) if 分主副 else (
        "你帮玩家照看部落冲突的几个账号。电脑一次只能跑一个号，换一次要花两三分钟。甲号是现在这个号。\n"
        "按顺序看，哪条对得上就照哪条：\n"
        "1. 甲号【有活没派】，就留在甲号先派完。\n"
        "2. 甲号没有活可派，别的号【有活没派】或【没进去看过】，就换过去。\n"
        "3. 都没有活可派：甲号【仓库满了】而别的号没满，或别的号超过 4 小时没看，就换过去；否则留在甲号打资源，别来回跑。\n"
    )
    系统词 += (
        "先做：去的那个号夜世界没有东西在升就选夜世界，手上有竞赛任务就选竞赛任务，其余选打资源。\n"
        "只回答 JSON：{\"套用第几条\":2,\"去哪\":\"乙\"," + ("" if 分主副 else "\"原因\":\"十几个字，说清哪个号有什么\",")
        + "\"先做\":\"打资源\"}。"
    )
    行 = [_一段(号名[序], 势, 序 == 0, 待了, 分主副) for 序, 势 in enumerate(势们)]
    if 手上:
        行.append(f"甲号手上：{手上}。")
    行.append("去哪可以选：" + "、".join(f"{号名[序]}（{'留下' if 序 == 0 else '换过去'}）" for 序 in _可去(len(势们), 能去)))
    行.append("先做可以选：" + "；".join(f"{名}（{先做选项[名][1]}）" for 名 in 能先做))
    return 系统词, "\n".join(行)


def _可去(几个号: int, 能去: set[int] | None) -> list[int]:
    return [序 for 序 in range(几个号) if not 能去 or 序 in 能去]


def 回答格式(几个号: int, 能先做: list[str] | None = None, 写原因: bool = True, 能去: set[int] | None = None) -> dict[str, Any]:
    """限定模型只能从选项里挑；分主副时原因由程序写，不让它写，答得更快。"""
    项 = {"套用第几条": {"type": "integer", "enum": [1, 2, 3]},
         "去哪": {"type": "string", "enum": [号名[序] for 序 in _可去(几个号, 能去)]}}
    if 写原因:
        项["原因"] = {"type": "string", "maxLength": 40}
    项["先做"] = {"type": "string", "enum": [名 for 名 in (能先做 or list(先做选项)) if 名 in 先做选项]}
    return {"type": "object", "properties": 项, "required": list(项), "additionalProperties": False}


def _主副原因(势们: list[dict[str, Any]], 去: int) -> str:
    """去这个号的原因，照实际情况写。小模型选得对，理由却常常是编的，所以不用它写的。"""
    主 = next(序 for 序, 势 in enumerate(势们) if 势.get("主号"))
    if 去 == 主:
        if _有活没派(势们[主]):
            return f"主号{主号的活(势们[主])}"
        if 主 == 0:
            return "主号这边继续做，副号没什么事"
        return "副号剩下的不急，先回主号" if _有活没派(势们[0]) else "副号没有活可派了"
    势 = 势们[去]
    return "主号没活可派，副号" + (
        "还没进去看过" if 势["没看过"] else f"有 {势['闲工人']} 个工人闲着" if 势["闲工人"] else "实验室空着" if 势["研究空"]
        else "很久没看了")


def 规则挑(势们: list[dict[str, Any]]) -> dict[str, Any]:
    """AI 没答时用：主号有活先做主号；不分主副时，对面的事明显比这边多才换，差不多就留下。"""
    分, 能去 = [事情多少(势) for 势 in 势们], 能去哪些(势们)
    if 能去 is not None:
        主 = next(序 for 序, 势 in enumerate(势们) if 势.get("主号"))
        去 = max(能去 - {主}, key=lambda 序: 分[序], default=主)      # 有得选时，剩下的都是主号没活可派、副号有事
        return {"去": 去, "原因": _主副原因(势们, 去), "先做": ""}
    最多 = max(range(len(分)), key=lambda 序: 分[序])
    if 最多 and 分[最多] >= 分[0] + 1.5:
        势 = 势们[最多]
        原因 = ("还没进去看过" if 势["没看过"] else f"那边有 {势['闲工人']} 个工人闲着" if 势["闲工人"]
              else "那边实验室空着" if 势["研究空"] else "那边很久没看了，仓库也更空")
        return {"去": 最多, "原因": 原因, "先做": ""}
    return {"去": 0, "原因": "这边还有事做" if 分[0] >= 2 else "两边差不多，不来回跑", "先做": ""}


def 解析(数据: Any, 势们: list[dict[str, Any]], 能先做: list[str] | None = None) -> dict[str, Any] | None:
    """答得不在选项里、或明显跟情况反着的，不算数。"""
    if not isinstance(数据, dict):
        return None
    去 = next((序 for 序 in range(len(势们)) if 号名[序] in str(数据.get("去哪") or "")), None)
    if 去 is None:
        return None
    分, 能去 = [事情多少(势) for 势 in 势们], 能去哪些(势们)
    if 能去 is not None:
        if 去 not in 能去:
            return None
    # 换一次要两三分钟：换过去事情不比这边多，或者留下却漏了别处一堆活，都是看反了，不听
    elif (去 and 分[去] < 分[0] + 0.5) or 分[去] + 2.5 < max(分):
        return None
    先 = str(数据.get("先做") or "").strip()
    因 = str(数据.get("原因") or "").strip()
    for 序, 势 in enumerate(势们):                 # 「甲号、乙号」是题目里的叫法，给人看要换成哪个号
        因 = 因.replace(f"{号名[序]}号", f"{势['本']} 本的号" if 势["本"] else "这个号" if 序 == 0 else "另一个号")
    return {"去": 去, "原因": 因[:60],
            "先做": 先 if 先 in (能先做 or 先做选项) else ""}


def 想(设置, 卡们: list, 待了: float, 手上: str = "", 能先做: list[str] | None = None, 现在: float | None = None) -> dict[str, Any]:
    """问一次（会等模型回答，放后台线程里跑）。返回写进索引的建议。"""
    from 模块 import 灵活参谋

    现在 = time.time() if 现在 is None else 现在
    留 = getattr(设置, "留一个工人刷墙", False) is True
    势们 = [局势(卡, 现在, 留) for 卡 in 卡们[:len(号名)]]
    能先做, 能去 = 去掉白打的(势们, 能先做), 能去哪些(势们)
    答, 模型 = None, ""
    # 去哪只有一个对的，规则就定了，不叫醒模型（它一醒占三个多 GB）。「先做什么」也不问：12/23 拿真模型考过，
    # 夜世界空着、排位没打完它都答「打资源」，而托管自己的排序本来就把排位、竞赛、星星排在前面。
    定了 = 能去 is not None and len(能去) == 1
    if not 定了:
        try:
            数据, 模型 = 灵活参谋._问模型(
                设置, *出题(势们, 待了, 手上, 能先做, 能去), 回答格式(len(势们), 能先做, 能去 is None, 能去))
            答 = 解析(数据, 势们, 能先做)
        except Exception:
            记录当前异常()
    用, 来源 = 答 or 规则挑(势们), "AI" if 答 else "规则"
    if 定了:
        来源 = "主号优先" if 势们[用["去"]].get("主号") else "规则"
        if 能去 == {0} and "夜世界" in 能先做 and not 势们[0]["夜世界在忙"]:
            用 = {**用, "先做": "夜世界"}              # 那边大师和实验室都空着，先去派活
    if 答 and 能去 is not None:
        用 = {**答, "原因": _主副原因(势们, 答["去"])}
    去 = 卡们[用["去"]]
    return {"时间": 现在, "从": 卡们[0].槽键, "换": 用["去"] != 0, "槽键": 去.槽键, "名": 去.名称, "标签": 去.标签,
            "大本营": 去.大本营, "原因": 用["原因"], "先做": 用["先做"], "来源": 来源}


def 该想了(建议: dict | None, 当前槽: str, 轮流: bool, 现在: float) -> bool:
    if not isinstance(建议, dict) or 建议.get("从") != 当前槽:
        return True
    隔 = 现在 - float(建议.get("时间") or 0.0)
    return not 0 <= 隔 < (轮流开着多久想一次 if 轮流 else 没开多久想一次)


def 后台想(设置, 卡们: list, 待了: float, 手上: str = "", 能先做: list[str] | None = None) -> bool:
    """不占游戏时间：开个线程去问，答案写进账号索引，下一轮开头用。"""
    if _在想.is_set() or len(卡们) < 2:
        return False
    _在想.set()

    def 跑():
        try:
            from 模块 import 多账号隔离

            多账号隔离.记换号建议(想(设置, 卡们, 待了, 手上, 能先做))
        except Exception:
            记录当前异常()
        finally:
            _在想.clear()

    threading.Thread(target=跑, name="换号参谋", daemon=True).start()
    return True


def 有效建议(建议: dict | None, 当前槽: str, 现在: float) -> dict | None:
    if isinstance(建议, dict) and 建议.get("从") == 当前槽 and 0 <= 现在 - float(建议.get("时间") or 0.0) < 建议管多久:
        return 建议
    return None


def 先做话(先做: str) -> str:
    """「先竞赛任务」读着别扭，补个动词。"""
    return "先" + {"竞赛任务": "做竞赛任务", "夜世界": "去夜世界"}.get(先做, 先做) if 先做 else ""


def 说法(建议: dict, 称呼: str) -> str:
    """给日志用的一句话，不写玩家名字。"""
    先 = f"，接着{先做话(建议['先做'])}" if 建议.get("先做") else ""
    做 = f"换到{称呼}" if 建议.get("换") else "留在这个号"
    return f"{'大脑' if 建议.get('安排') else '换号参谋'}（{建议.get('来源') or '规则'}）：{做}{先}——{建议.get('原因') or '没写原因'}"


def 排到前面(顺序: list[str], 先做: str) -> list[str]:
    """参谋说先忙哪样，就把那一样挪到最前；没说、没开的照原来的先后。"""
    键 = 先做选项.get(先做, ("",))[0]
    return [键, *(项 for 项 in 顺序 if 项 != 键)] if 键 in 顺序 else list(顺序)


__all__ = ["局势", "主号的活", "能去哪些", "事情多少", "出题", "规则挑", "解析", "想", "该想了", "后台想", "有效建议", "说法", "排到前面", "先做选项"]
