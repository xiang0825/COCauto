"""这场用哪种打法：纯计算，不碰画面。

1. 每种先轮流打满 ``先打场数``，保证在同一段时间、差不多的对手身上比。
2. 之后好的多用（按平均杯数和把握程度抽签），始终留一成试别的。
3. 新打法打满 ``最少判断场数`` 还有 95% 把握比「现在的打法」差，就自动停用。

只看“参加比较”的场次：两种打法选的边一样时，用哪种都一样，不拿来比。
王或军队变了（阵容不同）就从头比，不混在一起；但别的阵容比出来的差距拿来当参考（rc365）：
以前每换一套阵容都从 0 开始各打 40 场，117 场比出来的「近侧均星 1.62、原来 1.31」等于没学到。
"""
from __future__ import annotations

import math
import random

from 模块.学习.评估 import 是排位, 排位杯数, 现在的打法

先打场数 = 40
最少判断场数 = 20
停用把握 = 0.95
试别的比例 = 0.10
借用试别的比例 = 0.20      # 靠别的阵容猜的，多留点场次自己验证
借用最少场数 = 20          # 别的阵容里两种打法各要打过这么多场，才拿来参考
阵容之间差 = 3.0           # 同一种打法换一套阵容，好处能差几杯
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
        if not 项.get("参加比较") or 是排位(项) or 项.get("打法") not in 结果:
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


def _合并(差们: list[tuple[float, float]]) -> tuple[float, float]:
    """几个 (差, 误差) 按把握合成一个。"""
    权 = [1 / 误 ** 2 for _, 误 in 差们]
    return sum(差 * 重 for (差, _), 重 in zip(差们, 权, strict=True)) / sum(权), math.sqrt(1 / sum(权))


def 参考差距(候选们, 记录们, 阵容: str, 基准: str) -> dict[str, tuple[float, float]]:
    """{打法: (比基准多几杯, 误差)}：别的阵容各自比出来的差距合起来，再加上这套阵容自己打过的。

    只比同一套阵容里的两种打法，不拿不同阵容的平均杯数直接比（阵容强弱、对手都不一样）。
    别的阵容场数不够就不给，照旧轮流打。
    """
    自己 = 兵种核心签名(阵容)
    分组: dict[str, list] = {}
    for 项 in 记录们:
        if 项.get("参加比较"):
            分组.setdefault(兵种核心签名(项.get("阵容")), []).append(项)
    结果 = {}
    for 名 in 候选们:
        if 名 == 基准:
            continue
        别处, 本阵容, 场 = [], None, [0, 0]
        for 核心, 项们 in 分组.items():
            杯 = 各打法杯数({名: None, 基准: None}, 项们)
            甲, 乙 = 杯[名], 杯[基准]
            if not 甲 or not 乙:
                continue
            (均甲, 误甲), (均乙, 误乙) = _均值误差(甲), _均值误差(乙)
            误 = math.hypot(误甲 if len(甲) > 1 else 11.0, 误乙 if len(乙) > 1 else 11.0)
            if 核心 == 自己:
                本阵容 = (均甲 - 均乙, 误)
            else:
                别处.append((均甲 - 均乙, 误))
                场 = [场[0] + len(甲), 场[1] + len(乙)]
        if min(场) < 借用最少场数:
            continue
        差, 误 = _合并(别处)
        借来 = (差, math.hypot(误, 阵容之间差))
        结果[名] = _合并([借来, 本阵容]) if 本阵容 else 借来
    return 结果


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
        差距 = 参考差距(能用, 记录们, 阵容, 基准) if 阵容 and 基准 in 能用 else {}
        if len(差距) == len(能用) - 1:
            赢 = dict.fromkeys(能用, 0)
            for _ in range(抽签次数):
                这次 = {基准: 0.0, **{名: 随机.gauss(*值) for 名, 值 in 差距.items()}}
                赢[max(这次, key=这次.get)] += 1
            概率 = {名: 借用试别的比例 / len(能用) + (1 - 借用试别的比例) * 赢[名] / 抽签次数 for 名 in 能用}
            选中 = 随机.choices(能用, [概率[名] for 名 in 能用])[0]
            return 选中, 概率[选中], "参考别的阵容：" + "、".join(
                f"{名}比{基准}{'多' if 差 >= 0 else '少'} {abs(差):.1f} 杯（用 {概率[名]:.0%}）" for 名, (差, _) in 差距.items()
            ) + "；这套阵容自己打过 " + "、".join(f"{名} {len(杯数[名])}" for 名 in 能用)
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


def 最稳打法(候选们, 记录们, 阵容: str = "", 基准名: str | None = None) -> tuple[str, float, str]:
    """部落战用：不抽签不试新，打够场数的里面挑平均最高的；都没打够就用原来那种。"""
    基准 = _解析基准名(候选们, 基准名)
    杯数 = 各打法杯数(候选们, 记录们, 阵容)
    停 = 停用的(杯数, 基准)
    够 = {名: sum(杯们) / len(杯们) for 名, 杯们 in 杯数.items() if 名 not in 停 and len(杯们) >= 先打场数}
    名 = max(够, key=够.get) if 够 else 基准 if 基准 in 杯数 else 现在的打法
    return 名, 1.0, "部落战不试新的，用战绩最好的"


def 进度说明(候选们, 记录们, 阵容: str = "", 基准名: str | None = None) -> str:
    """给学习页看的一句话。"""
    基准 = _解析基准名(候选们, 基准名)
    杯数 = 各打法杯数(候选们, 记录们, 阵容)
    停 = 停用的(杯数, 基准)
    段 = [f"{名} {len(杯们)} 场" + (f"（平均 {sum(杯们) / len(杯们):.1f} 杯）" if 杯们 else "") + ("，已停用" if 名 in 停 else "")
         for 名, 杯们 in 杯数.items()]
    能用 = [杯们 for 名, 杯们 in 杯数.items() if 名 not in 停]
    能用名 = [名 for 名 in 杯数 if 名 not in 停]
    if min(map(len, 能用)) >= 先打场数:
        阶段 = "已经会自己选：好的多用，留一成试别的"
    elif 阵容 and 基准 in 能用名 and len(参考差距(能用名, 记录们, 阵容, 基准)) == len(能用名) - 1 > 0:
        阶段 = "这套阵容打得还不多，先参考别的阵容比出来的结果，好的多用，留两成自己验证"
    else:
        阶段 = f"正在轮流比较，每种先打 {先打场数} 场"
    return f"{阶段}。{'；'.join(段)}"
