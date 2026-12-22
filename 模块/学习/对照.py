"""几种做法哪种好：同一段时间里穿插着打，比真实成绩（纯计算，不碰画面）。

1. 每种先打够 ``先打`` 场。已经有两种打够时，没打够的占一半、好的占一半，免得比到不同时段：
   账号每天在变强，拿早几天的成绩跟今天的比，赢的永远是后来一直在用的那种。
2. 都打够后按平均成绩和把握抽签，好的多用，留一成试别的。
3. 排位不做实验：有八成把握比原来的好才换。
"""
from __future__ import annotations

import math
import random

先打 = 12
只看最近 = 200
试别的比例 = 0.10
排位最低把握 = 0.80


def 均值误差(值们: list[float]) -> tuple[float, float]:
    if not 值们:
        return 45.0, 20.0
    均 = sum(值们) / len(值们)
    方差 = sum((值 - 均) ** 2 for 值 in 值们) / max(1, len(值们) - 1) if len(值们) > 1 else 400.0
    return 均, math.sqrt(max(方差, 25.0) / len(值们))


def 更好的把握(原来的: list[float], 换成的: list[float]) -> float:
    """「换成的」比「原来的」好的可能性（正态近似）。"""
    (甲, 误甲), (乙, 误乙) = 均值误差(原来的), 均值误差(换成的)
    return 0.5 * (1 + math.erf((乙 - 甲) / math.sqrt(2 * (误甲 ** 2 + 误乙 ** 2))))


def 选(分: dict[str, list[float]], 原来的: str, 排位: bool = False, 随机=random) -> tuple[str, str]:
    """返回 (这场用哪种, 一句说明)。``分`` 是每种做法最近每场的成绩。"""
    说明 = "、".join(
        f"{名} {len(值们)} 场" + (f" 平均摧毁 {sum(值们) / len(值们):.0f}%" if 值们 else "") for 名, 值们 in 分.items())
    打够的 = {名: 值们 for 名, 值们 in 分.items() if len(值们) >= 先打}
    把握 = {名: 更好的把握(分[原来的], 值们) for 名, 值们 in 打够的.items() if 名 != 原来的}
    if 排位:
        能换 = {名: 值 for 名, 值 in 把握.items() if 值 >= 排位最低把握} if 原来的 in 打够的 else {}
        return max(能换, key=能换.get, default=原来的), f"排位不做实验；{说明}"
    if len(打够的) < len(分) and (len(打够的) < 2 or 随机.random() < 0.5):
        少 = min(分, key=lambda 名: (len(分[名]), 随机.random()))
        return 少, f"轮流比较，各先打 {先打} 场；{说明}"
    if 随机.random() < 试别的比例:
        return 随机.choice(list(打够的)), f"留一成继续试；{说明}"
    抽 = {名: 随机.gauss(*均值误差(值们)) for 名, 值们 in 打够的.items()}
    比 = "、".join(f"{名}更好的把握 {值:.0%}" for 名, 值 in 把握.items())
    return max(抽, key=抽.get), f"好的多用（{比}）；{说明}"
