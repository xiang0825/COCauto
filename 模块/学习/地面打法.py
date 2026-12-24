"""低本、地面兵为主的场次：自己试怎么下兵，比出好的留着用（纯计算，不碰画面）。

战斗学习.py 只学空军（飞龙那一套），2～9 本练的是野蛮人、弓箭手、巨人，打多少场都学不进去。
用户 2026-12-24 开了一个 2 本的新号当练习场：「让程序了解怎么玩，然后提出更多方案，学习每一个东西」。

一场要挑三样，各比各的：
- 几边：兵全从一边下，还是分两边下（只有小村子归这里管，大一点的村子照原来挑方向）；
- 铺开：兵集中从一点下、铺半边、铺一整边；
- 肉盾：跟别的兵一起下，还是肉盾（巨人、石头人）先走两秒多，把防御的火力引过去再下别的。

得分 = 星数 + 摧毁率（100% 算 1 分）：低本一场差不多就是 2～3 星，光看星数分不出好坏。
打得少的往平均拉；照把握抽签，看好的多用、说不准的也会去试；差不到 0.1 分的不再换来换去。
"""
from __future__ import annotations

import math
import random as _随机
from typing import Any

铺开们 = {"集中一点": 45.0, "铺半边": 90.0, "铺一整边": 260.0}     # 离第一个落点多远以内
肉盾们 = {"一起下": 0.0, "肉盾先走": 2.5}                             # 肉盾下完等几秒
几边们 = {"打一边": 1, "打两边": 2}
现在的 = {"几边": "打一边", "铺开": "铺半边", "肉盾": "一起下"}
选项 = {"几边": 几边们, "铺开": 铺开们, "肉盾": 肉盾们}
人话 = {
    "打一边": "兵全从一边下", "打两边": "兵分两边下",
    "集中一点": "兵集中从一点下", "铺半边": "兵铺开半边下", "铺一整边": "兵铺一整边下",
    "一起下": "肉盾跟别的兵一起下", "肉盾先走": "肉盾先走两秒多再下别的兵",
}
只看最近 = 200
拉紧 = 3.0
每场差 = 0.9
试几场才算数 = 8
差不多 = 0.1
随便试 = 0.06


def 实际铺开(想要: Any, 宽: float) -> Any:
    """落点真正离第一个点最远多少：没铺到想要的宽度，就算成窄的那种，不然比出来的是假的。"""
    名们 = list(铺开们)
    if 想要 not in 名们:
        return 想要
    真的 = next((名 for 名 in 名们 if 宽 <= 铺开们[名]), 名们[-1])
    return min(想要, 真的, key=名们.index)


def 得分(记录: Any) -> float | None:
    """这一场的下法算几分；没记下法的不算。"""
    return 这场几分(记录) if isinstance(记录, dict) and isinstance(记录.get("地面打法"), dict) else None


def 这场几分(记录: Any) -> float | None:
    """星数＋摧毁率；没打完、没下齐、排位和部落战的不算。"""
    from 模块.学习.评估 import 是排位

    try:
        if 是排位(记录) or float(记录.get("部署比例") or 100) < 90:
            return None
        return float(记录["星数"]) + float(记录.get("摧毁率") or 0) / 100.0
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def 先估(大小: int, 兵力: int) -> float:
    """没打过时的大致估计：20 个野蛮人，1.2 万格满分，3 万格大约两分。兵多了能打的也大。"""
    等于 = 大小 / 1000.0 / math.sqrt(max(10, 兵力) / 20.0)
    return max(0.3, min(4.0, 4.0 - (等于 - 12.0) * 0.11))


def 成绩(记录们: list[dict], 哪样: str, 本: int | None = None) -> dict[str, tuple[int, float]]:
    """某一样的每种做法：（几场，平均几分）。只比同一个本前后一本的，升了本对手就不一样了。

    量过对手村子多大的，先按大小拉平：新号头六场「分两边」全赢，可碰上的正好都是小村子，直接比不公平。
    """
    总: dict[str, list[float]] = {名: [] for 名 in 选项[哪样]}
    收: list[tuple[str, float, float | None]] = []
    同本 = [记 for 记 in 记录们 if isinstance(记, dict) and (not 本 or (记.get("自己几本") and abs(int(记["自己几本"]) - 本) <= 1))]
    for 记 in 同本[-只看最近 * 4:]:
        分 = 得分(记)
        if 分 is None:
            continue
        名 = 记["地面打法"].get(哪样)
        if 名 in 总:
            大小 = 记.get("村子大小")
            收.append((名, 分, 先估(int(大小), int(记.get("兵力") or 20)) if 大小 else None))
    估们 = [估 for _, _, 估 in 收 if 估 is not None]
    平常 = sum(估们) / len(估们) if 估们 else 0.0
    for 名, 分, 估 in 收:
        总[名].append(分 if 估 is None else 分 - 估 + 平常)
    return {名: (len(分们[-只看最近:]), sum(分们[-只看最近:]) / max(1, len(分们[-只看最近:]))) for 名, 分们 in 总.items()}


def 定了(绩: dict[str, tuple[int, float]]) -> tuple[str, bool]:
    """（现在最好的，是不是已经不用再试）。每种都打够了，而且别的几乎不可能多 0.1 分以上才算定下来。"""
    好 = max(绩, key=lambda 名: _估(绩, 名)[0])
    if min(场 for 场, _ in 绩.values()) < 试几场才算数:
        return 好, False
    均, 误 = _估(绩, 好)
    for 名 in 绩:
        if 名 == 好:
            continue
        别, 别误 = _估(绩, 名)
        差的把握 = 0.5 * math.erfc((均 + 差不多 - 别) / math.sqrt(2 * (误 ** 2 + 别误 ** 2)))
        if 差的把握 > 0.2:
            return 好, False
    return 好, True


def _估(绩: dict[str, tuple[int, float]], 名: str) -> tuple[float, float]:
    """往全部的平均拉一拉之后的（估计几分，还差多大把握）。"""
    全 = sum(场 for 场, _ in 绩.values())
    平均 = sum(场 * 均 for 场, 均 in 绩.values()) / 全 if 全 else 2.0
    场, 均 = 绩[名]
    return (场 * 均 + 拉紧 * 平均) / (场 + 拉紧), 每场差 / math.sqrt(场 + 拉紧)


def 选(记录们: list[dict], *, 有肉盾: bool, 本: int | None = None, 正式: bool = False, 挑边: bool = False,
      随机=_随机) -> tuple[dict[str, str], str]:
    """这场怎么下兵：（{几边, 铺开, 肉盾}，一句说明）。正式的（部落战、排位）不拿来试，直接用最好的。"""
    选了, 话 = dict(现在的), []
    if not 挑边:
        选了.pop("几边")
    for 哪样 in 选项:
        if (哪样 == "肉盾" and not 有肉盾) or (哪样 == "几边" and not 挑边):
            continue
        绩 = 成绩(记录们, 哪样, 本)
        好, 不用试 = 定了(绩)
        有场 = sum(场 for 场, _ in 绩.values())
        if 正式:
            名 = 好 if 有场 else 现在的[哪样]
        elif 不用试 and 随机.random() >= 随便试:
            名 = 好
        elif (少 := min(绩, key=lambda 项: 绩[项][0])) and 绩[少][0] < 2:      # 每种先打两场
            名 = 少 if 有场 else 现在的[哪样]
        else:
            名 = max(绩, key=lambda 项: 随机.gauss(*_估(绩, 项)))
        选了[哪样] = 名
        话.append(人话[名] + ("（试出来最好的）" if 不用试 and 名 == 好 else f"（这种打过 {绩[名][0]} 场）"))
    return 选了, "，".join(话)


def 学到的(记录们: list[dict], 本: int | None = None) -> list[str]:
    """给总结用：每一样比了几场、哪种好。没比出来就照实说。"""
    行 = []
    for 哪样 in 选项:
        绩 = {名: 项 for 名, 项 in 成绩(记录们, 哪样, 本).items() if 项[0]}
        if len(绩) < 2:
            continue
        说 = "；".join(f"{人话[名]} {场} 场平均 {均:.1f} 分" for 名, (场, 均) in sorted(绩.items(), key=lambda 项: -项[1][1]))
        全绩 = 成绩(记录们, 哪样, 本)
        好, 不用试 = 定了(全绩)
        行.append(说 + (f" → 以后就{人话[好]}" if 不用试 else f" → 目前看好{人话[好]}，还在试"))
    return 行


__all__ = ["选", "学到的", "成绩", "定了", "得分", "这场几分", "实际铺开", "先估", "几边们", "铺开们", "肉盾们", "现在的", "人话"]
