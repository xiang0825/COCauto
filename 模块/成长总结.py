"""成长总结：这个号玩了一段以后，学会了什么、了解了什么、还不会什么。

用户 12/24：「他玩一段时间了要给我总结的啊 我需要知道听学会了什么 了解了什么」。只说有记录的：
- 打法：每套兵打了几场、平均几星；打够 ``够比几场`` 才说谁更好，没打够就说还没学出来；
- 学会：第一次做成的事（巡检记录里第一次「成功」）；做了几次都没成的算「还不会」；
- 村庄：跟上一份比，升了什么、多了什么。
"""
from __future__ import annotations

import json
import time
from collections import Counter
from typing import Any

from 工具包.异常记录 import 记录当前异常

记录键 = "growth_summary"
隔多久一份 = 3 * 3600.0
练习号最高本 = 10                 # 主号、副号有早报和「学到了什么」，不另外写
够比几场 = 5
算更好 = 0.3
算不会几次 = 2
白做话 = ("没有能领", "没有这个活动", "暂不领取", "没有新", "没有正在", "已接近满仓", "没有可", "不用")


def _表(值: Any) -> dict:
    return 值 if isinstance(值, dict) else {}


def 村庄(档) -> dict[str, Any]:
    """档案里要拿来跟下一份比的几样。"""
    if 档 is None:
        return {}
    出 = {"本": int(档.大本营 or 0)}
    for 类 in ("建筑", "兵种", "法术", "英雄"):
        数: dict[str, list[int]] = {}
        for 项 in 档.某类(类):
            原 = 数.setdefault(项.名称, [0, 0])
            数[项.名称] = [max(原[0], int(项.等级 or 0)), 原[1] + int(项.数量 or 1)]
        出[类] = 数
    return 出


def 村庄变化(旧: dict, 新: dict) -> list[str]:
    if not 旧 or not 新:
        return []
    出 = [f"大本营 {旧['本']} 本升到 {新['本']} 本"] if 新.get("本", 0) > 旧.get("本", 0) > 0 else []
    新有, 升了, 多了 = [], [], []
    for 类 in ("建筑", "兵种", "法术", "英雄"):
        for 名, (级, 数) in _表(新.get(类)).items():
            原 = _表(旧.get(类)).get(名)
            if 原 is None:
                新有.append(名)
            elif 级 > 原[0]:
                升了.append(f"{名} {原[0]}→{级} 级")
            elif 类 == "建筑" and 数 > 原[1]:
                多了.append(f"{名}多了 {数 - 原[1]} 个")
    return 出 + (["新有了：" + "、".join(新有)] if 新有 else []) + (["升了：" + "、".join(升了)] if 升了 else []) + 多了


def 会做的(事件们: list[dict], 从: float) -> tuple[list[str], list[str]]:
    """（这段时间第一次做成的，试了几次都没成的）。"""
    先成: dict[str, float] = {}
    没成: dict[str, list[str]] = {}
    for 件 in 事件们:
        名, 态, 刻 = str(件.get("任务名") or ""), str(件.get("状态") or ""), float(件.get("时间戳") or 0)
        因 = str(件.get("原因") or "")
        if not 名 or 态.startswith(("跳过", "未运行")) or any(词 in 因 for 词 in 白做话):
            continue
        if 态.startswith("成功"):
            先成.setdefault(名, 刻)
        elif "失败" in 态:
            没成.setdefault(名, []).append(因.split("（")[0])
    return ([名 for 名, 刻 in 先成.items() if 刻 >= 从],
            [f"{名}（试了 {len(因们)} 次：{因们[-1][:40]}）" for 名, 因们 in 没成.items() if 名 not in 先成 and len(因们) >= 算不会几次])


def 哪套好(统计: dict) -> list[str]:
    """每套兵打了几场、几星；够比了才下结论。"""
    行 = sorted(((float(项.get("总星") or 0) / 场, 场, 名, float(项.get("总摧毁") or 0) / 场) for 名, 项 in _表(统计).items()
                if isinstance(项, dict) and (场 := int(项.get("场次") or 0)) > 0), reverse=True)
    if not 行:
        return []
    出 = ["、".join(f"【{名}】{场} 场平均 {星:.1f} 星、摧毁 {毁:.0f}%" for 星, 场, 名, 毁 in 行[:5])]
    够 = [项 for 项 in 行 if 项[1] >= 够比几场]
    if len(够) >= 2 and 够[0][0] - 够[1][0] >= 算更好:
        出.append(f"学到：【{够[0][2]}】比【{够[1][2]}】每场多 {够[0][0] - 够[1][0]:.1f} 星，以后多用它")
    elif len(够) >= 2:
        出.append(f"学到：【{够[0][2]}】和【{够[1][2]}】差不多，还分不出谁更好")
    else:
        出.append(f"每套要打够 {够比几场} 场才比得出好坏，现在还不能说哪套更好")
    return 出


def 打得怎样(场们: list[dict], 从: float) -> list[str]:
    近 = [场 for 场 in 场们 if 场.get("星数") is not None and float(场.get("时间") or 0) >= 从]
    if not 近:
        return ["这段时间一场都没打，打法上还没学到东西"]
    星 = [int(场["星数"]) for 场 in 近]
    数 = Counter(星)
    出 = [f"打了 {len(近)} 场，" + "、".join(f"{几} 星 {数[几]} 场" for 几 in (3, 2, 1, 0) if 数[几]) + f"，平均 {sum(星) / len(星):.1f} 星"]
    前 = [int(场["星数"]) for 场 in 场们 if 场.get("星数") is not None and float(场.get("时间") or 0) < 从]
    if len(前) >= 够比几场 and len(星) >= 够比几场:
        差 = sum(星) / len(星) - sum(前) / len(前)
        出.append(f"比之前平均{'多' if 差 > 0 else '少'} {abs(差):.1f} 星" if abs(差) >= 0.1 else "跟之前差不多")
    因 = Counter(str(场.get("丢星") or "").split("，")[0] for 场 in 近 if int(场["星数"]) < 3 and 场.get("丢星"))
    if 因:
        出.append("没拿满星多半是因为：" + "、".join(f"{话}（{次} 场）" for 话, 次 in 因.most_common(2)))
    return 出


def 写(旧: dict, 现在: float, *, 档=None, 场们=(), 统计=None, 事件们=(), 白跑=(), 下法=(), 守=()) -> dict[str, Any]:
    """返回 {"时间", "村庄", "行"}；``旧`` 是上一份。"""
    从 = float(旧.get("时间") or 0)
    新村 = 村庄(档)
    学会, 不会 = 会做的(list(事件们), 从)
    行 = [f"📒 成长总结（{time.strftime('%m-%d %H:%M', time.localtime(从)) + ' 到 ' if 从 else '从开始到 '}{time.strftime('%m-%d %H:%M', time.localtime(现在))}"
         + (f"，现在 {新村['本']} 本" if 新村 else "") + "）"]
    行 += ["⚔️ " + 话 for 话 in 打得怎样(list(场们), 从)] + ["🔬 " + 话 for 话 in 哪套好(统计 or {})]
    行 += ["🎯 " + 话 for 话 in 下法] + ["🛡️ " + 话 for 话 in 守]
    行 += ["✅ 这段时间第一次做成：" + "、".join(学会)] if 学会 else []
    行 += ["🏠 " + 话 for 话 in 村庄变化(_表(旧.get("村庄")), 新村)]
    行 += ["🧭 记住了老是白跑的，以后少去：" + "；".join(list(白跑)[:3])] if 白跑 else []
    行 += ["❓ 还不会：" + "；".join(不会[:5])] if 不会 else []
    return {"时间": 现在, "村庄": 新村 or _表(旧.get("村庄")), "行": 行}


def _读事件(根目录=None) -> list[dict]:
    from 模块 import 托管巡检日志

    出 = []
    try:
        for 行 in (托管巡检日志.巡检目录(根目录, 创建=False) / "巡检记录.jsonl").read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                项 = json.loads(行)
            except ValueError:
                continue
            if isinstance(项, dict):
                出.append(项)
    except OSError:
        pass
    return 出


def 现在写一份(数据库, 现在: float | None = None, *, 存: bool = True, 根目录=None) -> list[str]:
    """拿这个号的记录写一份；``存``：记成「上一份」，下次只说之后的。"""
    from 模块 import 空跑看守, 账号档案
    from 模块.公共 import 日常公共
    from 模块.学习 import 地面打法, 小村子对手, 战斗档案, 配兵探索, 防守档案

    现在 = time.time() if 现在 is None else 现在
    try:
        旧 = _表(日常公共.读取任务记录(数据库, 记录键))
        场们, 经验 = 战斗档案.读取(), 战斗档案.低本经验()
        份 = 写(旧, 现在, 档=账号档案.读取最新(), 场们=场们, 下法=地面打法.学到的(经验, 本) + 小村子对手.学到的(经验, 本) if (本 := 账号档案.自己几本()) else [],
              统计=_表(_表(配兵探索.读取探索状态(数据库).get("主世界")).get("阵容统计")),
              事件们=_读事件(根目录), 守=防守档案.几行话(防守档案.读取(), 现在), 白跑=空跑看守.记得的话(数据库, 现在))
        if 存:
            日常公共.写入任务记录(数据库, 记录键, 份)
        return 份["行"]
    except Exception:
        记录当前异常()
        return []


def 到时间就写(上下文) -> bool:
    """练习号每隔一阵写一份进日志；返回写了没有。"""
    from 模块 import 账号档案, 账号模式
    from 模块.公共 import 日常公共

    本 = 账号档案.自己几本() or 0
    if getattr(上下文, "账号模式", None) != 账号模式.新手号 or not 0 < 本 <= 练习号最高本:
        return False
    旧 = _表(日常公共.读取任务记录(上下文.数据库, 记录键))
    if not 旧:                         # 第一次只记下起点，玩过一阵才有得说
        日常公共.写入任务记录(上下文.数据库, 记录键, {"时间": time.time(), "村庄": 村庄(账号档案.读取最新()), "行": []})
        return False
    if time.time() - float(旧.get("时间") or 0) < 隔多久一份:
        return False
    for 行 in 现在写一份(上下文.数据库, 根目录=getattr(上下文, "_托管巡检根目录", None)):
        上下文.置脚本状态(行)
    return True
