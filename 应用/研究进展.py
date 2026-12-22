"""程序正在研究什么：每个对比实验谁领先、还差几场出结果。只读数据，不写任何东西。"""
from __future__ import annotations

from dataclasses import dataclass
import time

from 模块.学习 import 对照

阵容看几天 = 3
最多几套 = 5


@dataclass(frozen=True)
class 选手:
    名称: str
    场次: int
    平均: float | None
    还差: int = 0
    领先: bool = False


@dataclass(frozen=True)
class 实验:
    图标: str
    标题: str
    问题: str
    选手们: tuple[选手, ...]
    结论: str


def 比一比(图标: str, 标题: str, 问题: str, 分: dict[str, list[float]], 叫法=None, 先打: int = 对照.先打) -> 实验:
    """``分`` 是每种做法每场的摧毁率。打够 ``先打`` 场的才参加排名。"""
    叫 = lambda 名: (叫法 or {}).get(名, 名)
    平均 = {名: sum(值们) / len(值们) if 值们 else None for 名, 值们 in 分.items()}
    打够 = sorted((名 for 名 in 分 if len(分[名]) >= 先打), key=lambda 名: -平均[名])
    没够 = sorted((名 for 名 in 分 if len(分[名]) < 先打), key=lambda 名: -len(分[名]))
    把握 = 对照.更好的把握(分[打够[1]], 分[打够[0]]) if len(打够) >= 2 else 0.0
    if len(打够) < 2:
        结论 = f"刚开始比，每种先打 {先打} 场"
    elif 把握 >= 0.95:
        结论 = f"「{叫(打够[0])}」更好，基本可以确定"
    elif 把握 >= 0.80:
        结论 = f"「{叫(打够[0])}」多半更好（{把握:.0%} 把握），接着打接着看"
    else:
        结论 = "差不多，还看不出谁更好"
    if len(打够) >= 2 and 没够:
        结论 += "；" + "、".join(f"「{叫(名)}」" for 名 in 没够) + "还在攒场次"
    return 实验(图标, 标题, 问题, tuple(
        选手(叫(名), len(分[名]), 平均[名], max(0, 先打 - len(分[名])), 把握 >= 0.80 and 名 == 打够[0])
        for 名 in [*打够, *没够]), 结论)


_顺序叫法 = {"王先下": "王先下，兵跟着", "王殿后": "兵先下，王殿后", "龙先球后": "龙先进场，气球跟后"}
_技能叫法 = {
    "知识库均衡": "不早不晚", "提前核心爆发": "早点放", "残血保命续航": "残血才放",
    "交战3秒_满格3级": "3 秒放兵技，英雄攒满 3 级", "交战5秒_2级早放": "5 秒放兵技，英雄 2 级就放",
    "交战2秒_快节奏": "2 秒放兵技，英雄 2 级就放",
}


def _阵容成绩(战斗: list[dict], 正在试: str, 现在: float) -> dict[str, list[float]]:
    """打够场次的和正在试的那套；只看最近几天，账号每天在变强，太早的不能一起比。"""
    from 模块.学习 import 拉平, 评估, 配兵探索

    认过, 分 = {}, {}
    for 项 in 战斗:
        if 现在 - float(项.get("时间") or 0) > 阵容看几天 * 86400 or 项.get("摧毁率") is None or 评估.是排位(项):
            continue
        签 = str(项.get("阵容") or "")
        if 签 not in 认过:
            认过[签] = 配兵探索.按实际兵种认阵容(签)
        if 认过[签]:
            分.setdefault(认过[签], []).append((float(项["摧毁率"]), 拉平.是强敌(项.get("高级防空数"))))
    分 = 拉平.拉平摧毁率(分)
    前几 = sorted((名 for 名, 值们 in 分.items() if 名 != 正在试 and len(值们) >= 配兵探索.默认试打场次),
                key=lambda 名: -sum(分[名]) / len(分[名]))[:最多几套]
    结果 = {名: 分[名] for 名 in 前几}
    if 正在试:
        结果[正在试] = 分.get(正在试, [])
    return 结果


def 全部实验(战斗: list[dict], 数据库=None, 现在: float | None = None) -> list[实验]:
    from 模块.学习 import 下兵顺序, 技能学习, 配兵探索

    现在 = time.time() if 现在 is None else 现在
    结果 = []
    节点 = 配兵探索.读取探索状态(数据库).get("主世界") if 数据库 is not None else None
    阵容 = _阵容成绩(战斗, str((节点 or {}).get("当前阵容") or ""), 现在)
    if len(阵容) >= 2:
        结果.append(比一比("⚔️", "哪套阵容强", f"最近 {阵容看几天} 天的实战。超级兵要花黑油启用，值不值也在这里比",
                       阵容, 先打=配兵探索.默认试打场次))
    结果.append(比一比("🐉", "谁先进场", "以飞龙、雷龙为主的阵容，王、龙、气球按什么先后下", 下兵顺序.成绩(战斗), _顺序叫法))
    态 = 技能学习.读取学习状态(数据库)
    for 世界, 图标 in (("主世界", "⚡"), ("夜世界", "🌙")):
        结果.append(比一比(图标, f"{世界}技能什么时候放", "几套时机穿插着打，好的多用" if 世界 == "主世界" else
                       "兵的技能和英雄技能一起比", 技能学习.近期成绩(态[世界], 世界), _技能叫法))
    return 结果
