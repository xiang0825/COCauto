"""灵活参谋：程序自己发现「在做没结果的事」，请本地模型读懂原因，从安全的几招里挑一招，再核对有没有用。

用户 2026-12-22：接本地模型的本意是「不要让程序太死板、死脑筋」。以前拿它回答规则早就算得准的事
（先打哪个、药水用不用），多数白问，还否决错过 15 次药水。真正死板的是反复做没结果的事自己却不知道：
12/22 同一行墙点了 26 次、夜世界研究一晚失败 46 次、仓库满着还打了 77 场。

分工：
- 规则数次数：某一步自上次成功以来失败了几次、多久了；打了几场仓库有没有变多。
- 规则认得的（工人在忙、钱不够、程序报错）直接定，不问模型；认不得的话才给模型读：说清原因、选一招。
  它只能从 ``招数`` 里挑，不碰坐标、不碰花钱。没开模型或连不上，就按规则挑。
- 程序核对：之后成了算「生效」，又连着失败算「无效」，下次换更重的一招，最后报给用户。
模型在后台线程里问，不占游戏时间；下一轮托管开头才执行。
"""
from __future__ import annotations

import json
import re
import threading
import time
from collections import Counter
from typing import Any

from 工具包.异常记录 import 记录当前异常

记录键 = "flex_advisor"
检查间隔秒 = 600
时 = 3600.0
白打 = "main_resource"

等, 跳, 歇, 换, 报 = "正常等待", "跳过目标", "先歇一歇", "改抢没满的", "报给用户"
招数说明 = {
    等: "时间到了自然会好（工人都在忙、今天已领完、还在冷却），继续照旧",
    跳: "这几个目标现在就是做不成，先不碰它们，去做同一步里别的目标",
    歇: "整个这一步现在做了也没结果，停一阵子，把时间让给别的事",
    换: "满了的资源抢来也进不了仓库，专挑还没满的那种抢",
    报: "像是程序认错了画面或缺功能，等多久都不会好，要人来看",
}

# 小一点的模型（内置的 4B）光看说明会一律选「先歇」；把先后讲明白，大小模型都选得准。
怎么选 = {
    跳: "怎么选：失败只出在上面列的那几个目标上，就选「跳过目标」，别让整步停下；话里写了倒计时、冷却、在忙，选「正常等待」；画面认不出、找不到按钮，选「报给用户」。",
    歇: "怎么选：话里写了倒计时、冷却、还有几小时、正在升级，选「正常等待」（没有就选「先歇一歇」）；窗没打开、超时这种偶尔的，选「先歇一歇」；画面跟以前不一样、一直认不出，选「报给用户」。",
}

# 键: (名称, 日志开头, 没成的字样, 成了的字样, 目标写在哪, 最长歇几小时)
_通用没成 = r"失败|没有?找到|没认出|未能|未确认|不符|被拒|异常|超时|暂存|打不开|没打开|读不到|没读到"
_通用成了 = r"已领|已提交|已使用|已用|已换|已指派|领到|换到|成功"
步骤表: dict[str, tuple[str, tuple[str, ...], str, str, str, float]] = {
    "night_lab_research": (
        "夜世界研究", ("夜世界研究",), r"资源不足|不符|未能|异常|被拒|未确认|不可用", r"已提交|正在研究中",
        r"^夜世界研究：(\S+) (?=资源不足|详情|二次|安全|点击|确认)", 3),
    "night_develop_upgrade": (
        "夜世界升级建筑", ("夜世界发育",), r"资源不足|不符|未能|异常|被拒|没等到|弹窗，没摆成|未关闭|不可用",
        r"：已提交|：已摆出|全部忙碌", r"^夜世界发育：(\S+) (?=资源不足|详情|二次|安全|点击|点了|没等到|确认)", 1),
    "night_wall": (
        "夜世界刷墙", ("建造菜单选中目标未确认是夜世界城墙", "夜世界满仓刷墙", "夜世界刷墙"),
        r"未确认是|确认框仍在|失败|未完成", r"成功升级第", "", 3),
    "event": (
        "部落竞赛", ("部落竞赛：",), r"活动列表里没有|失败|超时|未确认|缺少|没认出", r"已接|开始任务|已有进行中|已满分", "", 3),
    "capital_donate": ("都城捐金币", ("都城捐金币：",), _通用没成, _通用成了, "", 12),
    "capital_forge_free": ("铸币坊", ("铸币坊：",), _通用没成, _通用成了, "", 12),
    "hero_journey": ("英雄征程", ("英雄征程：",), _通用没成, _通用成了, "", 12),
    "magic_potions": ("加速药水", ("加速药水：", "加速药水（"), _通用没成, _通用成了, "", 6),
    "medal_potion": ("奖章换药水", ("奖章换药水：",), _通用没成, _通用成了, "", 12),
    "building_hammer": ("建筑之锤", ("建筑之锤：", "建筑之锤（"), _通用没成, _通用成了, "", 12),
    "magic_books": ("用书", ("用书：",), r"没认清|没打开|被拦下|没空出来", r"已使用|先留着|没有书|先派活", "", 12),
    "super_troop": ("超级兵", ("超级兵：",), r"没启用成|没读到", r"已启用|先不花|先攒着|还在生效|不如现在", "", 12),
    "helper_assign": ("帮手指派", ("帮手指派：",), _通用没成, _通用成了, "", 6),
    "pet_upgrade": ("战宠升级", ("战宠升级：",), _通用没成, _通用成了, "", 6),
    "equipment_upgrade": ("装备升级", ("装备升级：",), _通用没成, _通用成了, "", 12),
}
# 这些步骤的冷却写在日常记录里，「歇」就是把下次检查时间往后推；其余由 歇着() 在调度处拦。
_日常键 = frozenset(步骤表) - {"event", "night_wall"}
_等待字样 = re.compile(r"全忙|全部忙碌|正在升级|正在研究|冷却|今日已|今天已|已领完|不在.*期")
_缺钱字样 = re.compile(r"资源不足|不够|矿石不足|买不起")
_报错字样 = re.compile(r"异常，安全跳过|执行异常|Error\b|Traceback")
# 出题时只给相关的那一边，给多了模型会乱套（12/22 实测把「主世界工人全忙」当成夜世界的原因）。
_看夜世界 = frozenset({"night_lab_research", "night_develop_upgrade", "night_wall"})
_看主世界 = frozenset({"pet_upgrade", "building_hammer"})

_锁 = threading.Lock()
_在问 = threading.Event()
_回答: list[tuple[str, dict, float]] = []      # 带上是哪个库、哪个号、什么时候答的，换号和多开都不串
回答管多久秒 = 1800.0


# ------------------------------------------------------------------ 数次数

def 记账(账: dict, 行们, 现在: float | None = None) -> dict:
    """把新日志记进 ``账``：{键: {失败, 从, 到, 目标{}, 原话{}}}；一成功就清掉重数。纯函数式地改传进来的字典。"""
    现在 = time.time() if 现在 is None else 现在
    for 时刻, 文 in 行们:
        文 = str(文 or "")
        for 键, (_名, 开头, 没成, 成了, 目标式, _长) in 步骤表.items():
            if not 文.startswith(开头):
                continue
            if re.search(成了, 文):
                账.pop(键, None)
                账.setdefault("_上次成", {})[键] = 时刻
            elif re.search(没成, 文):
                项 = 账.setdefault(键, {"失败": 0, "从": 时刻, "目标": {}, "原话": {}})
                项["失败"] += 1
                项["到"] = 时刻
                中 = re.search(目标式, 文) if 目标式 else None
                if 中:
                    项["目标"][中.group(1)] = 项["目标"].get(中.group(1), 0) + 1
                话 = re.sub(r"\d[\d,.:%]*", "#", re.sub(r"（底部y>=.*|\[OCR.*|OCR=\[.*", "", 文))[:110]
                if 话 in 项["原话"] or len(项["原话"]) < 8:
                    项["原话"][话] = 项["原话"].get(话, 0) + 1
            break
    return 账


def 卡住了吗(项: dict, 现在: float, 倍: int = 1) -> bool:
    """半小时内连失败五次以上，或者拖了三小时还一次没成。"""
    久 = 现在 - float(项.get("从") or 现在)
    次 = int(项.get("失败") or 0)
    return (次 >= 5 * 倍 and 久 >= 0.5 * 时) or (次 >= 3 * 倍 and 久 >= 3 * 时)


def 看白打(资源们: list[dict], 打了几场: int, 上限: dict) -> dict | None:
    """打了六场以上，三种资源没有一种多出 1%：白打。资源们按时间从旧到新。"""
    if 打了几场 < 6 or len(资源们) < 2:
        return None
    头, 尾 = 资源们[0], 资源们[-1]
    名们 = [名 for 名 in ("金币", "圣水", "黑油") if 头.get(名) and 尾.get(名)]
    if len(名们) < 3 or any(int(尾[名]) - min(int(r.get(名) or 0) for r in 资源们) > int(头[名]) * 0.01 for 名 in 名们):
        return None
    没满 = [名 for 名 in 名们 if 上限.get(名) and int(尾[名]) < int(上限[名]) * 0.95]
    return {"场": 打了几场, "资源": {名: int(尾[名]) for 名 in 名们}, "没满": 没满}


# ------------------------------------------------------------------ 出题和作答

def 能用的招(键: str, 项: dict, 第几次: int) -> list[str]:
    if 键 == 白打:      # 全满还在打，多半是哪个数读错了、以为没满（12/22 黑油 32 万读成 32.6 万，白打 77 场）
        return [换] if 项.get("没满") else [歇]
    招 = [等, 歇, 报]
    if 项.get("目标") and 第几次 < 2:
        招.insert(1, 跳)
    if 第几次 >= 2:
        招.remove(等)
    return 招


def 出题(键: str, 项: dict, 局势: dict, 以前: list[dict], 用户要求: list[str], 现在: float) -> tuple[str, str]:
    第几次 = sum(1 for 条 in 以前 if 条.get("结果", "").startswith("无效"))
    招 = 能用的招(键, 项, 第几次)
    久 = (现在 - float(项.get("从") or 现在)) / 时
    事 = f"「{步骤表[键][0]}」这一步，{久:.1f} 小时里失败了 {项['失败']} 次，一次都没成功。失败时程序写的话（×次数）：\n" + "\n".join(
        f"- {话} ×{次}" for 话, 次 in sorted(项["原话"].items(), key=lambda kv: -kv[1])[:6])
    if 项.get("目标"):
        事 += "\n失败的目标：" + "、".join(f"{名}×{次}" for 名, 次 in 项["目标"].items())
    行 = [事]
    if 局势:
        行.append("现在：" + "；".join(f"{名} {值}" for 名, 值 in 局势.items()))
    for 条 in 以前[-3:]:
        行.append(f"以前试过「{条['招']}」，结果：{条.get('结果') or '还没看出来'}")
    if 用户要求:
        行.append("用户交代过：" + "；".join(用户要求[:3]))
    行.append("可以选的做法：\n" + "\n".join(f"- {名}：{招数说明[名]}" for 名 in 招))
    行.append(怎么选[跳] if 跳 in 招 else 怎么选[歇])
    行.append('原因只能从上面程序写的话里看出来，看不出就写「看不出」，不要自己编。只输出JSON：'
              '{"依据":"照抄上面最关键的几个字","原因":"25字内","做法":"上面的一个名字"'
              + (',"目标":["要跳过的目标名"]' if 跳 in 招 else "") + "}")
    return ("你帮一个部落冲突挂机程序看它是不是在反复做没结果的事。读它失败时写的话，说出原因并选一个做法。"
            "绝不建议花宝石。只输出JSON。"), "\n".join(行)


def 规则判断(键: str, 项: dict, 第几次: int = 0) -> tuple[dict, bool]:
    """返回 (做法, 有没有把握)。有把握的不必问模型；没把握的也是模型不在时的默认做法。"""
    招 = 能用的招(键, 项, 第几次)
    if 键 == 白打:
        满 = f"打了 {项['场']} 场仓库没变多"
        return {"原因": 满 if 换 in 招 else 满 + "，三种都满了", "做法": 招[0], "目标": []}, True
    话们 = list(项.get("原话") or {})
    if 第几次 >= 2:
        return {"原因": "跳过、歇过都没用", "做法": 报, "目标": []}, True
    if any(_报错字样.search(话) for 话 in 话们):
        return {"原因": "程序自己报错了", "做法": 报, "目标": []}, True
    if 话们 and all(_等待字样.search(话) for 话 in 话们):
        return {"原因": "还在忙或冷却", "做法": 等 if 等 in 招 else 歇, "目标": []}, True
    缺钱 = bool(话们) and all(_缺钱字样.search(话) and not re.search(r"不符|无法确认|无安全", 话) for 话 in 话们)
    if 跳 in 招:
        return {"原因": "钱还不够" if 缺钱 else "这几个目标一直做不成", "做法": 跳, "目标": list(项["目标"]), "缺钱": 缺钱}, 缺钱
    return {"原因": "材料还不够" if 缺钱 else "这一步一直没成", "做法": 歇, "目标": []}, 缺钱


def 解析回答(数据, 键: str, 项: dict, 第几次: int) -> dict | None:
    if not isinstance(数据, dict):
        return None
    做法 = str(数据.get("做法") or "").strip()
    if 做法 not in 能用的招(键, 项, 第几次):
        return None
    目标 = 数据.get("目标") if isinstance(数据.get("目标"), list) else []
    目标 = [str(名) for 名 in 目标 if str(名) in (项.get("目标") or {})]
    if 做法 == 跳 and not 目标:
        目标 = list(项.get("目标") or {})
    return {"原因": str(数据.get("原因") or "")[:40], "做法": 做法, "目标": 目标 if 做法 == 跳 else []}


def _问模型(设置, 系统词: str, 题: str, 格式: dict | None = None) -> tuple[Any, str]:
    from 模块 import 本地模型助手

    配置 = 本地模型助手.从设置读取配置(设置)
    if not 配置.get("启用") or not 配置.get("托管参谋"):
        return None, ""
    答 = 本地模型助手.调用聊天补全(
        配置, [{"role": "system", "content": 系统词}, {"role": "user", "content": 题}], 最大token=160, 格式=格式)
    return (答.get("JSON"), str(答.get("模型") or "")) if isinstance(答, dict) else (None, "")


# ------------------------------------------------------------------ 存取

def _读(数据库) -> dict:
    from 模块.公共 import 日常公共

    记 = 日常公共.读取任务记录(数据库, 记录键)
    for 名, 空 in (("账", {}), ("跳过", {}), ("歇", {}), ("决定", [])):
        if not isinstance(记.get(名), type(空)):
            记[名] = 空
    return 记


def _存(数据库, 记: dict) -> None:
    from 模块.公共 import 日常公共

    记["决定"] = 记["决定"][-20:]
    日常公共.写入任务记录(数据库, 记录键, 记)


def 跳过名单(数据库, 键: str, 现在: float | None = None) -> set[str]:
    """参谋说先别碰的目标；到点自动放出来重试。"""
    现在 = time.time() if 现在 is None else 现在
    try:
        return {名 for 名, 到 in (_读(数据库)["跳过"].get(键) or {}).items() if 现在 < float(到) < 现在 + 48 * 时}
    except Exception:
        记录当前异常()
        return set()


def 歇着(数据库, 键: str, 现在: float | None = None) -> float:
    """参谋让这一步先歇：还剩几秒，不用歇是 0。"""
    现在 = time.time() if 现在 is None else 现在
    if 数据库 is None:
        return 0.0
    try:
        剩 = float(_读(数据库)["歇"].get(键) or 0.0) - 现在
        return 剩 if 0 < 剩 < 48 * 时 else 0.0
    except Exception:
        记录当前异常()
        return 0.0


# ------------------------------------------------------------------ 执行和核对

def 执行决定(上下文, 记: dict, 决定: dict, 现在: float) -> str:
    """改冷却和跳过名单，返回给用户看的一句话。"""
    键, 招, 次 = 决定["键"], 决定["招"], int(决定.get("第几次") or 0)
    名 = "主世界打鱼" if 键 == 白打 else 步骤表[键][0]
    if 招 == 等:
        做了 = "照旧等着"
    elif 招 == 跳:
        小时 = (4.0 if 次 else 2.0) if 决定.get("缺钱") else (12.0 if 次 else 4.0)      # 缺钱的攒一攒就够，别停太久
        表 = 记["跳过"].setdefault(键, {})
        表.update({目标: 现在 + 小时 * 时 for 目标 in 决定["目标"]})
        做了 = f"{小时:.0f} 小时内先不碰 {'、'.join(决定['目标'])}"
    elif 招 == 换:
        资源 = (决定.get("没满") or ["黑油"])[0]
        上下文._AI建议战利品优先级 = ({"黑油": "黑水"}.get(资源, 资源), time.monotonic() + 2 * 时)
        上下文._专抢来源 = "参谋"
        做了 = f"两小时内专挑{资源}多的打"
    elif 键 == 白打:
        冷却 = getattr(上下文, "_外层任务下次检查时间", None)
        if isinstance(冷却, dict):      # 有待打的排位时，调度那边照样会进去打
            冷却[白打] = max(float(冷却.get(白打, 0.0) or 0.0), time.monotonic() + 时)
        做了 = "主世界打鱼先停 1 小时，时间让给别的事"
    else:
        长 = 步骤表[键][5]
        小时 = 长 if 招 == 报 else min(长, 6.0 if 次 else 2.0)
        记["歇"][键] = 现在 + 小时 * 时
        if 键 in _日常键:
            from 模块.公共 import 日常公共

            旧 = 日常公共.读取任务记录(上下文.数据库, 键)
            日常公共.写入任务记录(上下文.数据库, 键, {**旧, "下次检查时间": max(
                float(旧.get("下次检查时间") or 0.0), 现在 + 小时 * 时)})
        做了 = f"先歇 {小时:g} 小时" + ("，这件事要你看一下" if 招 == 报 else "")
    return f"参谋（{决定['来源']}）：{名}一直没结果，{决定['原因']} → {做了}"


def 核对(记: dict, 现在: float, 根目录=None) -> list[str]:
    """看以前的决定后来怎样。成了＝生效；又卡住＝无效；没再失败、歇够了＝不再浪费时间，也算生效。"""
    话 = []
    成 = 记["账"].get("_上次成") or {}
    for 条 in 记["决定"]:
        if 条.get("结果") or 条["键"] == 白打:
            continue
        键, 起 = 条["键"], float(条["时间"])
        账 = 记["账"].get(键) or {}
        if float(成.get(键) or 0.0) > 起:
            条["结果"] = "生效：后来成功了"
        elif float(账.get("从") or 0.0) > 起 and 卡住了吗(账, 现在, 2 if 条["招"] == 等 else 1):
            条["结果"] = f"无效：又失败 {账['失败']} 次"
        elif 现在 - 起 > 12 * 时:
            条["结果"] = "生效：没再反复失败" if not 账.get("失败") else f"无效：还在失败（{账['失败']} 次）"
        else:
            continue
        话.append(f"参谋核对：{条['名']}上次「{条['招']}」{条['结果']}")
        try:
            from 模块 import AI经验库

            AI经验库.记录AI经验(
                "灵活参谋", f"{条['名']}：{条['招']}", 输入摘要="反复没结果", 理由=条["原因"],
                反馈=条["结果"], 模型=条["来源"], 根目录=根目录)
        except Exception:
            记录当前异常()
    return 话


def _局势(数据库, 键: str) -> dict:
    """只给和这一步有关的那一边；写成「八成满」这种话，免得模型自己比大小。"""
    数 = getattr(数据库.获取最新完整状态(), "状态数据", None) or {}
    if 键 in _看夜世界:
        资, 工 = 数.get("夜世界资源") or {}, 数.get("夜世界工人状态") or {}
        空闲, 工名 = 工.get("空闲"), "空闲的建筑大师"
    elif 键 in _看主世界:
        资, 工 = 数.get("家乡资源") or {}, 数.get("工人状态") or {}
        空闲, 工名 = 工.get("空闲工人"), "空闲的工人"
    else:
        return {}
    限 = 资.get("储罐参考上限") or {}
    出 = {}
    for 名 in ("金币", "圣水", "黑油"):
        if 资.get(名) is not None:
            比 = int(资[名]) / int(限[名]) if 限.get(名) else None
            出[名] = f"{int(资[名]):,}" + ("" if 比 is None else "（满了）" if 比 >= 0.95 else f"（{比 * 10:.0f} 成，没满）")
    if 空闲 is not None:
        出[工名] = f"{空闲} 个"
    return 出


def _新日志(数据库, 起: float) -> list[tuple[float, str]]:
    """只要现在这个号的：换回来以后，不能把另一个号那几小时的失败算到它头上。"""
    from 模块 import 多账号隔离

    归, 我 = 多账号隔离.归属(), 多账号隔离.当前激活槽键()
    with 数据库._获取连接() as 库:
        return [(float(r[0]), str(r[1] or "")) for r in 库.execute(
            "SELECT 记录时间, 日志内容 FROM 任务日志 WHERE 记录时间 > ? ORDER BY 记录ID", (起,)) if 归(r[0]) == 我]


def _最近白打(数据库, 现在: float) -> dict | None:
    from 模块.学习 import 战斗档案

    起 = 现在 - 1.5 * 时
    场 = sum(1 for 条 in 战斗档案.读取()[-40:] if float(条.get("时间") or 0) > 起)
    if 场 < 6:
        return None
    with 数据库._获取连接() as 库:
        行 = 库.execute(
            "SELECT 状态值 FROM 运行时状态 WHERE 状态类型='家乡资源' AND 记录时间 > ? ORDER BY 记录ID", (起,)).fetchall()
    资源们 = [json.loads(r[0]) for r in 行]
    资源们 = [资 for 资 in 资源们 if 资.get("金币")]
    return 看白打(资源们, 场, (资源们[-1].get("储罐参考上限") or {}) if 资源们 else {})


def _组答(题: dict, 答: dict, 来源: str) -> dict:
    return {
        "键": 题["键"], "名": 题["名"], "招": 答["做法"], "目标": 答["目标"], "原因": 答["原因"],
        "缺钱": bool(答.get("缺钱")), "来源": 来源, "第几次": 题["第几次"], "没满": 题["项"].get("没满") or []}


def _想一想(设置, 题们: list[dict], 库名: str) -> None:
    """后台线程：一题一题问模型；答不上来就用规则的默认做法。"""
    try:
        for 题 in 题们:
            答, 模型 = None, ""
            try:
                数据, 模型 = _问模型(设置, 题["系统词"], 题["题"])
                答 = 解析回答(数据, 题["键"], 题["项"], 题["第几次"])
            except Exception:
                记录当前异常()
            with _锁:
                _回答.append((库名, _组答(题, 答 or 题["规则答"], 模型 if 答 else "规则"), time.time()))
    finally:
        _在问.clear()


def 每轮(上下文, 现在: float | None = None, *, 等回答: bool = False) -> list[str]:
    """托管每轮开头调用：执行后台想好的、核对以前的、每十分钟看一次有没有新的卡点。返回写出的话。"""
    现在 = time.time() if 现在 is None else 现在
    话: list[str] = []
    try:
        库, 设置 = getattr(上下文, "数据库", None), getattr(上下文, "设置", None)
        if not hasattr(库, "_获取连接"):
            return 话
        from 模块 import 多账号隔离

        根目录 = getattr(上下文, "_托管巡检根目录", None)
        库名 = f"{getattr(库, '文件路径', id(库))}|{多账号隔离.当前激活槽键()}"

        def 落实(答: dict) -> None:
            答["时间"] = 现在
            话.append(执行决定(上下文, 记, 答, 现在))
            记["账"].pop(答["键"], None)        # 从这一刻重新数
            记["决定"].append(答)

        with _锁:
            还新 = [项 for 项 in _回答 if time.time() - 项[2] < 回答管多久秒]
            回答 = [答 for 名, 答, _ in 还新 if 名 == 库名]
            _回答[:] = [项 for 项 in 还新 if 项[0] != 库名]
        记 = _读(库)
        for 答 in 回答:
            落实(答)
        到点 = not 0 <= 现在 - float(记.get("查过") or 0.0) < 检查间隔秒
        if 到点:
            记["查过"] = 现在
            行们 = _新日志(库, max(float(记.get("看到") or 0.0), 现在 - 2 * 时))
            记["看到"] = max((行[0] for 行 in 行们), default=现在 - 检查间隔秒)
            记账(记["账"], 行们, 现在)
            话 += 核对(记, 现在, 根目录)
            要问 = []
            for 题 in _找卡点(库, 记, 现在, 根目录):
                题["规则答"], 有把握 = 规则判断(题["键"], 题["项"], 题["第几次"])
                if 有把握:
                    落实(_组答(题, 题["规则答"], "规则"))
                else:
                    要问.append(题)
            if 要问 and not _在问.is_set():
                _在问.set()
                线 = threading.Thread(target=_想一想, args=(设置, 要问, 库名), name="灵活参谋", daemon=True)
                线.start()
                if 等回答:
                    线.join()
        if 到点 or 回答:
            _存(库, 记)
        for 句 in 话:
            上下文.置脚本状态(句)
    except Exception:
        记录当前异常()
    return 话


def _找卡点(库, 记: dict, 现在: float, 根目录) -> list[dict]:
    from 模块 import AI经验库

    候选 = [(键, 项) for 键, 项 in 记["账"].items() if 键 in 步骤表 and not 歇着中(记, 键, 现在)]
    白 = _最近白打(库, 现在)
    if 白:
        候选.append((白打, 白))
    题们 = []
    for 键, 项 in 候选:
        以前 = [条 for 条 in 记["决定"] if 条["键"] == 键 and 现在 - float(条["时间"]) < 48 * 时]
        if 键 == 白打:
            if 以前 and 现在 - float(以前[-1]["时间"]) < 3 * 时:
                continue
        elif not 卡住了吗(项, 现在, 2 if 以前 and 以前[-1]["招"] == 等 else 1):
            continue
        第几次 = sum(1 for 条 in 以前 if str(条.get("结果") or "").startswith("无效"))
        交代 = [
            str(条.get("理由") or "") for 条 in AI经验库.读取AI经验(最多条数=60, 根目录=根目录)
            if str(条.get("反馈")) == "用户指定生效"]
        系统词, 题 = ("", "") if 键 == 白打 else 出题(键, 项, _局势(库, 键), 以前, 交代, 现在)
        题们.append({
            "键": 键, "名": "主世界打鱼" if 键 == 白打 else 步骤表[键][0], "项": json.loads(json.dumps(项)),
            "第几次": 第几次, "系统词": 系统词, "题": 题,
        })
    return 题们[:3]


def 歇着中(记: dict, 键: str, 现在: float) -> bool:
    return 0 < float(记["歇"].get(键) or 0.0) - 现在 < 48 * 时


def 读库摘要(数据库, 起: float, 止: float) -> str:
    """早报用：这段时间参谋做了哪些决定、有没有用。"""
    from 模块 import 停摆检查

    return 摘要(停摆检查.读库日常记录(数据库), 起, 止)


def 摘要(日常记录: dict | None, 起: float, 止: float) -> str:
    记 = 日常记录.get(记录键) if isinstance(日常记录, dict) else None
    决定 = 记.get("决定") if isinstance(记, dict) else None
    条们 = [条 for 条 in (决定 if isinstance(决定, list) else []) if isinstance(条, dict) and 起 <= float(条.get("时间") or 0) <= 止]
    if not 条们:
        return ""
    return "参谋：" + "；".join(
        f"{条['名']}「{条['招']}」（{条['原因']}）{('→ ' + 条['结果']) if 条.get('结果') else ''}" for 条 in 条们[-6:])
