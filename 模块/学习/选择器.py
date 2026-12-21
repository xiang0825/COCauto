"""这场用哪种打法：纯计算，不碰画面。

1. 每种先轮流打满 ``先打场数``，保证在同一段时间、差不多的对手身上比。
2. 之后好的多用（按平均杯数和把握程度抽签），始终留一成试别的。
3. 新打法打满 ``最少判断场数`` 还有 95% 把握比「现在的打法」差，就自动停用。

只看“参加比较”的场次：两种打法选的边一样时，用哪种都一样，不拿来比。
王或军队变了（阵容不同）就从头比，不混在一起。
"""
from __future__ import annotations

import math
import random

from 模块.学习.评估 import 排位杯数, 现在的打法

先打场数 = 40
最少判断场数 = 20
停用把握 = 0.95
试别的比例 = 0.10
抽签次数 = 2000


_英雄集合 = frozenset({"野蛮人之王", "弓箭女皇", "大守护者", "飞盾战神", "亡灵王子", "飞龙公爵"})


def 兵种核心签名(阵容: str) -> str:
    """去掉英雄列表后只保留主力兵种签名，避免英雄轮流升级/回归把选边比较进度清零。"""
    文本 = str(阵容 or "").strip()
    if not 文本:
        return ""
    段们 = [段.strip() for 段 in 文本.split("+") if 段.strip()]
    非英雄 = [段 for 段 in 段们 if 段 not in _英雄集合]
    return "+".join(非英雄) if 非英雄 else 文本


def 各打法杯数(候选们, 记录们, 阵容: str = "") -> dict[str, list[int]]:
    结果: dict[str, list[int]] = {名: [] for 名 in 候选们}
    目标核心 = 兵种核心签名(阵容)
    for 项 in 记录们:
        if not 项.get("参加比较") or 项.get("打法") not in 结果:
            continue
        if 目标核心 and 兵种核心签名(项.get("阵容")) != 目标核心:
            continue
        杯 = 排位杯数(项.get("星数"), 项.get("摧毁率"))
        if 杯 is not None:
            结果[项["打法"]].append(杯)
    return 结果


def _均值误差(杯们: list[int]) -> tuple[float, float]:
    数 = len(杯们)
    if not 数:
        return 17.0, 11.0      # 还没打过：当成普通水平、很没把握
    均 = sum(杯们) / 数
    方差 = sum((值 - 均) ** 2 for 值 in 杯们) / max(1, 数 - 1) if 数 > 1 else 121.0
    return 均, math.sqrt(max(方差, 16.0) / 数)


def 比它差的把握(甲: list[int], 乙: list[int]) -> float:
    """甲比乙差的可能性（正态近似）。"""
    (均甲, 误甲), (均乙, 误乙) = _均值误差(甲), _均值误差(乙)
    return 0.5 * (1 + math.erf((均乙 - 均甲) / math.sqrt(2 * (误甲 ** 2 + 误乙 ** 2))))


def _解析基准名(候选们, 基准名: str | None) -> str:
    if 基准名:
        return 基准名
    if isinstance(候选们, dict):
        标了的 = [名 for 名, 项 in 候选们.items() if isinstance(项, dict) and 项.get("基准") is True]
        if len(标了的) == 1:
            return 标了的[0]
    return 现在的打法


def 停用的(杯数: dict[str, list[int]], 基准名: str = 现在的打法) -> set[str]:
    基准 = 杯数.get(基准名) or []
    if len(基准) < 最少判断场数:
        return set()
    return {名 for 名, 杯们 in 杯数.items()
            if 名 != 基准名 and len(杯们) >= 最少判断场数 and 比它差的把握(杯们, 基准) >= 停用把握}


def 选打法(
    候选们, 记录们, 阵容: str = "", 随机=random, 基准名: str | None = None
) -> tuple[str, float, str]:
    """返回 (打法, 选中概率, 说明)。"""
    基准 = _解析基准名(候选们, 基准名)
    杯数 = 各打法杯数(候选们, 记录们, 阵容)
    停 = 停用的(杯数, 基准)
    能用 = [名 for 名 in 杯数 if 名 not in 停]
    if len(能用) < 2:
        名 = 能用[0] if 能用 else (基准 if 基准 in 杯数 else 现在的打法)
        return 名, 1.0, "只剩这一种可用"
    最少 = min(len(杯数[名]) for 名 in 能用)
    if 最少 < 先打场数:
        轮到 = [名 for 名 in 能用 if len(杯数[名]) == 最少]
        return 随机.choice(轮到), 1 / len(轮到), f"轮流比较，每种先打 {先打场数} 场，已打 " + "、".join(
            f"{名} {len(杯数[名])}" for 名 in 能用)
    参数 = {名: _均值误差(杯数[名]) for 名 in 能用}
    赢 = dict.fromkeys(能用, 0)
    for _ in range(抽签次数):
        赢[max(能用, key=lambda 名: 随机.gauss(*参数[名]))] += 1
    概率 = {名: 试别的比例 / len(能用) + (1 - 试别的比例) * 赢[名] / 抽签次数 for 名 in 能用}
    选中 = 随机.choices(能用, [概率[名] for 名 in 能用])[0]
    return 选中, 概率[选中], "好的多用：" + "、".join(f"{名} 平均 {参数[名][0]:.1f} 杯" for 名 in 能用)


def 进度说明(候选们, 记录们, 阵容: str = "", 基准名: str | None = None) -> str:
    """给学习页看的一句话。"""
    基准 = _解析基准名(候选们, 基准名)
    杯数 = 各打法杯数(候选们, 记录们, 阵容)
    停 = 停用的(杯数, 基准)
    段 = [f"{名} {len(杯们)} 场" + (f"（平均 {sum(杯们) / len(杯们):.1f} 杯）" if 杯们 else "") + ("，已停用" if 名 in 停 else "")
         for 名, 杯们 in 杯数.items()]
    能用 = [杯们 for 名, 杯们 in 杯数.items() if 名 not in 停]
    阶段 = f"正在轮流比较，每种先打 {先打场数} 场" if min(map(len, 能用)) < 先打场数 else "已经会自己选：好的多用，留一成试别的"
    return f"{阶段}。{'；'.join(段)}"
