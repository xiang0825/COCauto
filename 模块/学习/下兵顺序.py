"""飞行兵阵容：王先下，还是兵先下、王殿后？（rc297，随机对照，只在刷资源时试）

「稳健三星」打法里一直是王和攻城车先下、兵随后。12/15~12/18 统计 204 场，野蛮人之王有 27%
技能没放出来就倒了：王单独先下去挨打，后面 8~10 秒都在下兵。兵先下、王跟在后面应该更好，
但以前的对照换过军队和英雄，说明不了问题，所以在同一段时间里轮着打来比。

1. 两种先各打 ``先各打`` 场；2. 之后好的多用，留一成试另一种；3. 排位不做实验，
只有把握够了才用「王殿后」，否则照原来的。
比的是摧毁率：它直接决定抢到多少，也比星数稳（星数一大半是 0）。
"""
from __future__ import annotations

import math
import random

王先下, 王殿后 = "王先下", "王殿后"
先各打 = 12
只看最近 = 200
试别的比例 = 0.10
排位最低把握 = 0.80


def 成绩(记录们) -> dict[str, list[float]]:
    分: dict[str, list[float]] = {王先下: [], 王殿后: []}
    for 项 in 记录们:
        try:
            if 项.get("下兵顺序") in 分 and 项.get("摧毁率") is not None:
                分[项["下兵顺序"]].append(float(项["摧毁率"]))
        except (TypeError, ValueError):
            continue
    return {名: 值们[-只看最近:] for 名, 值们 in 分.items()}


def _均值误差(值们: list[float]) -> tuple[float, float]:
    if not 值们:
        return 45.0, 20.0
    均 = sum(值们) / len(值们)
    方差 = sum((值 - 均) ** 2 for 值 in 值们) / max(1, len(值们) - 1) if len(值们) > 1 else 400.0
    return 均, math.sqrt(max(方差, 25.0) / len(值们))


def 殿后更好的把握(分: dict[str, list[float]]) -> float:
    (甲, 误甲), (乙, 误乙) = _均值误差(分[王先下]), _均值误差(分[王殿后])
    return 0.5 * (1 + math.erf((乙 - 甲) / math.sqrt(2 * (误甲 ** 2 + 误乙 ** 2))))


def 选(记录们, 排位: bool = False, 随机=random) -> tuple[str, str]:
    """返回 (这场用哪种, 一句说明)。"""
    分 = 成绩(记录们)
    说明 = "、".join(
        f"{名} {len(值们)} 场" + (f" 平均摧毁 {sum(值们) / len(值们):.0f}%" if 值们 else "") for 名, 值们 in 分.items())
    够了 = min(map(len, 分.values())) >= 先各打
    把握 = 殿后更好的把握(分)
    if 排位:
        名 = 王殿后 if 够了 and 把握 >= 排位最低把握 else 王先下
        return 名, f"排位不做实验；{说明}"
    if not 够了:
        少 = min(分, key=lambda 名: (len(分[名]), 随机.random()))
        return 少, f"轮流比较，各先打 {先各打} 场；{说明}"
    if 随机.random() < 试别的比例:
        return 随机.choice((王先下, 王殿后)), f"留一成继续试；{说明}"
    抽 = {名: 随机.gauss(*_均值误差(值们)) for 名, 值们 in 分.items()}
    return max(抽, key=抽.get), f"好的多用（殿后更好的把握 {把握:.0%}）；{说明}"
