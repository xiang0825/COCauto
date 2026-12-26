"""真的会学的那一块：从自己打过的每一场里学「什么样的对手、怎么打、能拿几星」（纯计算，不碰画面）。

用户 2026-12-24：「我要他真的会学习，这场为什么这样，下次可以怎么改，然后真的要有改进的」。
聊天用的小模型做不到：给齐数据让它复盘，它把自己放的冰冻说成冻住了自己的王；让它慢慢想，三分钟都没想完。
所以打仗这件事由这里学，它只管把学到的讲出来。

- 学：对手条件（几座防空、难不难、带几个王）和我方做法（从哪边打、王先下还是后下、技能早放还是晚放）
  一起去配星数，近的场次越算数。对手强的场次不会冤枉做法，也不用一种一种轮流比。
- 用：开打前拿这场的对手去算每种做法能拿几星，照把握抽签：看好的多用，说不准的也会去试，试多了自然就准。
  偶尔留一场随便试，不会学歪了回不来。排位、部落战不抽签，直接用最看好的。
- 复盘：打完跟预计的比，说出这场差在哪；能改的做法里换哪一样最划算，下一场遇到就真的去试。
- 试够了就定下来：差不到 0.1 星的两种打法不再换来换去。12/24 蛮王先下还是后下打了 434 场，只差 0.03 星，
  复盘还是一场叫改成这样、下一场又叫改回去，用户说「好像脑残」。

12/24 拿 1122 场按先后滚动检验（只用以前的场次猜后面的）：预计最差的三分之一真实 0.65 星，
最好的三分之一 1.81 星；猜错的幅度比「永远猜平均」小 14%。
"""
from __future__ import annotations

import math
import random as _随机
import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np

最少场次 = 60
半衰天数 = 5.0
只看几天 = 21.0
拉紧 = 14.0                 # 场次少时往 0 拉：没把握就当这种做法没差别
随便试比例 = 0.04          # 一场要挑三样（哪边、技能、先后），每样 4%，十场里大约一场
练手专门试比例 = 0.8
值得试 = 0.10               # 多不到 0.1 星的换来换去没有意义
还值得试的机会 = 0.20       # 真的多 0.1 星以上的可能不到两成：试够了
近侧打法 = "从大本营近侧打"      # 跟 资源/打法 里的名字一样
最少近多少 = 40.0           # 跟 进攻_选目标.换边最小差距 一样：差得少就当一样近
正式最低把握 = 0.80
王们 = ("亡灵王子", "大守护者", "野蛮人之王", "弓箭女皇", "飞龙公爵", "飞盾战神")

技能们 = ("残血保命续航", "提前核心爆发", "知识库均衡")
# 下兵先后：名字 → （野蛮人之王先下去，龙比气球兵先下）；脆的王一律跟在龙后面（先下 11 秒就倒）
顺序们 = {"王殿后": (0, 0), "龙先王后": (0, 1), "王先下": (1, 0), "龙先球后": (1, 1)}

# 能改的做法：特征名 → 给人看的说法（往这边改是什么意思）
做法话 = {
    "近侧": "从离大本营近的一侧打", "集中": "集中一边打", "残血保命续航": "英雄技能等残血再放",
    "提前核心爆发": "英雄技能一上来就放", "王先": "野蛮人之王先下去探路", "龙先": "龙先下、气球兵跟在后面",
}
# 整套先后一次说清楚。以前只说改的那一半（「气球兵先下」），下一场写的却是「王先下」，看着像说一套做一套
顺序话 = {"王殿后": "先下气球兵，再下龙，王最后", "龙先王后": "先下龙，再下气球兵，王最后",
       "王先下": "野蛮人之王先下去探路，再下气球兵，龙跟着", "龙先球后": "野蛮人之王先下去探路，再下龙，气球兵跟着"}
条件话 = {
    "防空": "对手防空多", "高防": "对手高级防空多", "难度": "对手防御强", "少王": "我带的王少", "气球多": "气球兵带得比龙多",
}
_名们 = ("底", *条件话, "主号", *做法话)


def _数(值: Any, 不知道: float = 0.0) -> float:
    try:
        值 = float(值)
    except (TypeError, ValueError):
        return 不知道
    return 值 if math.isfinite(值) else 不知道


def _机会(几倍: float) -> float:
    return 0.5 * (1 + math.erf(几倍 / math.sqrt(2)))


def _近侧(距: Any) -> float:
    """离大本营每近 60 算 1 分；190 是平常。"""
    return (190.0 - min(320.0, max(60.0, _数(距, 190.0)))) / 60.0


def 条件(*, 防空数: Any = None, 高级防空数: Any = None, 难度: Any = None, 阵容: str = "", 账号: str = "") -> dict[str, float]:
    高 = _数(高级防空数, 2.0)
    段们 = [段 for 段 in str(阵容 or "").split("+") if 段]
    球 = sum(_数(段.rsplit("x", 1)[-1]) * 5 for 段 in 段们 if 段.startswith("气球兵x"))
    龙 = sum(_数(段.rsplit("x", 1)[-1]) * (30 if "雷龙" in 段 else 20) for 段 in 段们 if "龙" in 段 and "x" in 段)
    return {
        "防空": _数(防空数, 2.0) / 2 - 1, "高防": 高 / 2 - 1, "难度": _数(难度, 0.35 * 高) - 1,
        "少王": (3 - sum(王 in 段们 for 王 in 王们)) / 1.5, "气球多": float(球 > 0.9 * 龙 > 0), "主号": float(账号 not in ("", "default")),
    }


def 记录的条件(记录: dict) -> dict[str, float]:
    return 条件(防空数=记录.get("防空数"), 高级防空数=记录.get("高级防空数"), 难度=记录.get("难度"),
              阵容=str(记录.get("阵容") or ""), 账号=str(记录.get("账号") or ""))


def 记录的做法(记录: dict) -> dict[str, float]:
    策略 = str(记录.get("策略") or "")
    return {
        "近侧": _近侧(记录.get("进攻侧到大本营")), "集中": float("集中" in 策略),
        **技能做法(记录.get("技能时机")), **顺序做法(记录.get("下兵顺序")),
    }


def 技能做法(名: Any) -> dict[str, float]:
    return {项: float(名 == 项) for 项 in 技能们[:2]}


def 技能选项(原来的: str = "") -> dict[str, dict[str, float]]:
    """原来用的排第一个。"""
    return {名: 技能做法(名) for 名 in sorted(技能们, key=lambda 名: 名 != 原来的)}


def 选边做法(距: Any) -> dict[str, float]:
    return {"近侧": _近侧(距)}


def 顺序做法(名: Any) -> dict[str, float]:
    """空军集中一边打的那种以前没记先后，一直是气球兵 → 龙 → 王。"""
    王, 龙 = 顺序们.get(str(名 or ""), (0, 0))
    return {"王先": float(王), "龙先": float(龙)}


def 能学(记录: dict) -> bool:
    """空军、兵下齐了的才算：没带满、卡住的场次输赢跟做法没关系。排位对手强很多，不混在一起。"""
    from 模块.学习.评估 import 是排位

    return (isinstance(记录, dict) and 记录.get("星数") is not None and not 是排位(记录)
            and "龙x" in str(记录.get("阵容") or "") and _数(记录.get("部署比例"), 100.0) >= 95)


def 会打几星(脑: 学会的 | None, 最近一场: dict, 账号: str):
    """照最近一场的阵容和打法，这个号碰到（高级防空几座, 多难）的对手预计拿几星；说不出来返回 None。"""
    if 脑 is None or not 能学(最近一场):
        return None
    阵容, 做 = str(最近一场.get("阵容") or ""), 记录的做法(最近一场)
    return lambda 高级防空, 难度: 脑.预计(条件(高级防空数=高级防空, 难度=难度, 阵容=阵容, 账号=账号), 做)[0]


def _一行(况: dict[str, float], 做: dict[str, float]) -> np.ndarray:
    全 = {"底": 1.0, **况, **做}
    return np.array([float(全.get(名, 0.0)) for 名 in _名们])


@dataclass(frozen=True)
class 学会的:
    权: np.ndarray
    差: np.ndarray              # 协方差
    平常: np.ndarray            # 平常一场是什么样
    场次: int
    平均星: float
    波动: float                 # 同样的打法，一场跟一场也会差多少
    试过: dict[str, int] = field(default_factory=dict)      # 每样做法真的打过几场

    def 预计(self, 况: dict[str, float], 做: dict[str, float]) -> tuple[float, float]:
        """（能拿几星，这个数有多大把握：标准差）。"""
        行 = _一行(况, 做)
        return min(3.0, max(0.0, float(行 @ self.权))), float(math.sqrt(max(0.0, 行 @ self.差 @ 行)))

    def _比(self, 新: dict[str, float], 旧: dict[str, float]) -> tuple[float, float]:
        差行 = _一行({}, 新) - _一行({}, 旧)
        return float(差行 @ self.权), float(math.sqrt(max(1e-9, 差行 @ self.差 @ 差行)))

    def 好处(self, 新: dict[str, float], 旧: dict[str, float]) -> tuple[float, float]:
        """换成新做法多几星，和把握（0～1，这个好处是真的）。"""
        多, 误 = self._比(新, 旧)
        return 多, _机会(多 / 误)

    def 值得换来试(self, 新: dict[str, float], 旧: dict[str, float]) -> bool:
        """真的多 0.1 星以上的可能还不小。两种都打过很多场、差不多的，就不是了。"""
        多, 误 = self._比(新, 旧)
        return _机会((多 - 值得试) / 误) >= 还值得试的机会


def 学(记录们: list[dict], 现在: float | None = None) -> 学会的 | None:
    """场次不够返回 None，照原来的规则打。"""
    现在 = time.time() if 现在 is None else 现在
    好 = [项 for 项 in 记录们 if 能学(项) and 0 <= 现在 - _数(项.get("时间")) < 只看几天 * 86400]
    if len(好) < 最少场次:
        return None
    X = np.array([_一行(记录的条件(项), 记录的做法(项)) for 项 in 好])
    y = np.array([min(3.0, max(0.0, _数(项["星数"]))) for 项 in 好])
    重 = np.array([0.5 ** ((现在 - _数(项["时间"])) / 86400 / 半衰天数) for 项 in 好])
    紧 = np.eye(X.shape[1]) * 拉紧
    紧[0, 0] = 0.01
    中 = float(np.average(y, weights=重))
    反 = np.linalg.inv(X.T @ (X * 重[:, None]) + 紧)
    先 = np.zeros(X.shape[1])
    先[0] = 中
    权 = 先 + 反 @ (X.T @ (重 * (y - X @ 先)))
    波动 = float(math.sqrt(max(0.05, np.average((y - X @ 权) ** 2, weights=重))))
    试过 = {名: int((X[:, 序] >= 0.5).sum()) for 序, 名 in enumerate(_名们) if 名 in 做法话}
    return 学会的(权, 反 * 波动 ** 2, np.average(X, axis=0, weights=重), len(好), 中, 波动, 试过)


def 没结论的(结论: str = "在试") -> frozenset[str]:
    """心得里下了这个结论的做法；不写就是还在试、说不准好坏的那几样。"""
    return frozenset(名 for 名, 条 in 读心得()["现在"].items() if isinstance(条, dict) and 条.get("结论") == 结论)


def _专门去试(选项: dict[str, dict[str, float]], 随机) -> str:
    """仓库全满、这场只为练手：挑带着没结论的做法的，几种都行就轮着来。留两成照平常挑，两边都有新的可比。

    rc400：照把握抽签时，差不多的做法很少抽到，12/26 两样打了 46、55 场还没结论，满仓照样一直打、歇不下来。
    """
    没定, 丢掉 = 没结论的(), 没结论的("丢掉")
    能试 = [名 for 名, 做 in 选项.items() if any(做.get(项, 0.0) >= 0.5 for 项 in 没定)
          and not any(做.get(项, 0.0) >= 0.5 for 项 in 丢掉)]           # 已经证明不好的，不拿来陪着试
    if not 能试 or 随机.random() >= 练手专门试比例:
        return ""
    return 随机.choice(能试)      # 总挑同一种组合的话，两样做法一直绑在一起，分不清是谁的功劳


def 挑(脑: 学会的, 选项: dict[str, dict[str, float]], *, 正式: bool = False, 说过: str = "", 练手: bool = False,
      随机=_随机) -> tuple[str, float, str]:
    """返回（用哪种，这种被选中的概率大约多少，一句话说明）。``选项``：名字 → 做法特征，第一个是原来的做法。

    ``说过``：上一场复盘说下次要改的那一样；这场有得选就照做，做了才知道说得对不对。
    ``练手``：仓库全满，这场只为学；拿去试还没结论的，早点学完早点歇。
    """
    名们 = list(选项)
    if len(名们) < 2:
        return (名们[0] if 名们 else ""), 1.0, ""
    估 = {名: 脑.预计({}, 做)[0] for 名, 做 in 选项.items()}
    看好 = max(名们, key=估.get)
    说明 = "预计 " + "、".join(f"{名} {估[名]:.2f} 星" for 名 in sorted(名们, key=估.get, reverse=True))
    if 正式:
        稳 = 看好 == 名们[0] or 脑.好处(选项[看好], 选项[名们[0]])[1] >= 正式最低把握
        return (看好 if 稳 else 名们[0]), 1.0, f"{说明}；正式场不做试验" + ("" if 稳 else f"，{看好}还没有八成把握，照原来的")
    if 练手 and (试 := _专门去试(选项, 随机)):
        return 试, 练手专门试比例, f"{说明}；仓库满着只为练手，这场专门试还没结论的【{试}】"
    if 说过 in 选项:
        return 说过, 1.0, f"上一场复盘说要改成这样，这场照做；{说明}"
    if 随机.random() < 随便试比例:
        return 随机.choice(名们), round(随便试比例 / len(名们), 2), f"{说明}；这场随便试一种，免得学歪"
    # 照把握抽签：说不准的偶尔会抽到高的，就有机会证明自己；抽到也只高一点点的不换，差不多的就一直用看好的那个
    种 = np.random.default_rng(随机.getrandbits(32))
    抽 = 种.multivariate_normal(脑.权, 脑.差, size=400, method="eigh") @ np.array([_一行({}, 选项[名]) for 名 in 名们]).T
    好 = 名们.index(看好)
    抽[:, 好] += 值得试
    中 = 名们[int(np.argmax(抽[0]))]
    率 = float(np.mean(np.argmax(抽, axis=1) == 名们.index(中)))
    return 中, round((1 - 随便试比例) * 率 + 随便试比例 / len(名们), 2), \
        说明 + ("" if 中 == 看好 else f"；{中}还说不准，这场去试它")


# ------------------------------------------------------------------ 复盘

def 原因们(脑: 学会的, 记录: dict) -> list[tuple[str, float, bool]]:
    """跟平常一场比，这场吃亏在哪（亏最多的在前）：（说法，差几星，是不是自己能改的）。"""
    行, 出 = _一行(记录的条件(记录), 记录的做法(记录)), []
    for 序, 名 in enumerate(_名们):
        差 = float(脑.权[序] * (行[序] - 脑.平常[序]))
        if 名 in 条件话 and 差 <= -0.08:
            出.append((条件话[名], round(差, 2), False))
        elif 名 == "近侧" and 差 <= -0.08:
            出.append((f"从离大本营远的一侧打（隔了 {_数(记录.get('进攻侧到大本营')):.0f}，平常 {190 - 60 * 脑.平常[序]:.0f}）", round(差, 2), True))
    return sorted(出, key=lambda 项: 项[1])


def 能换的(记录: dict, 最近距离: float | None = None) -> dict[str, tuple[str, dict[str, float]]]:
    """这一场当时还能怎么打，每次只改一样：选项名 → （说法，做法特征）。"""
    现 = 记录的做法(记录)
    出: dict[str, tuple[str, dict[str, float]]] = {}
    if 最近距离 is not None and _数(记录.get("进攻侧到大本营")) - 最近距离 >= 最少近多少:
        出[近侧打法] = 做法话["近侧"], {**现, "近侧": _近侧(最近距离)}
    if 记录.get("技能时机") in 技能们:
        for 名 in 技能们:
            if 名 != 记录["技能时机"]:
                出[名] = 做法话.get(名, "英雄技能照平常的时候放"), {**现, **技能做法(名)}
    王, 龙 = 顺序们.get(str(记录.get("下兵顺序") or ""), (0, 0))
    for 名, (新王, 新龙) in 顺序们.items():
        if (新王 != 王) + (新龙 != 龙) != 1 or (新王 and "野蛮人之王" not in str(记录.get("阵容"))) or (
                新龙 and "气球兵" not in str(记录.get("阵容"))):
            continue
        出[名] = 顺序话[名], {**现, **顺序做法(名)}
    return 出


def _试够没用(名: str, 现: dict[str, float], 条们: dict[str, Any], 做: dict[str, float]) -> bool:
    """换成这样要改动的每一样，心得里都已经说了没用：加上的是「差不多」「丢掉」，拿掉的是「差不多」「留下」。"""
    变 = {样: _数(做.get(样)) - _数(现.get(样)) for 样 in 做法话 if _数(做.get(样)) != _数(现.get(样))}
    return bool(变) and all(
        (条们.get(样) or {}).get("结论") in ("差不多", "丢掉" if 差 > 0 else "留下") for 样, 差 in 变.items())


def 复盘(脑: 学会的, 记录: dict, 条们: dict[str, Any] | None = None) -> dict[str, Any]:
    """这场为什么这样、下次改哪一样；``话`` 是给人看的一段。``条们``：现在的心得，试够了没用的不再叫下一场改。"""
    况, 现 = 记录的条件(记录), 记录的做法(记录)
    预, _ = 脑.预计(况, 现)
    星 = int(_数(记录.get("星数")))
    远 = 记录.get("比最近侧远")
    最近 = _数(记录.get("进攻侧到大本营")) - _数(远) if 远 is not None and 记录.get("进攻侧到大本营") is not None else None
    换 = sorted(((名, 话, *脑.好处(做, 现), 脑.值得换来试(做, 现)) for 名, (话, 做) in 能换的(记录, 最近).items()
                if not _试够没用(名, 现, 条们 or {}, 做)), key=lambda 项: -项[2])
    因 = 原因们(脑, 记录)
    事实 = 经过(记录)
    差 = 星 - 预
    评 = "比预计的好" if 差 >= 0.6 else "比预计的差" if 差 <= -0.6 else "跟预计的差不多"
    段 = [f"拿 {星} 星，{评}（这种对手、这样打，平均 {预:.1f} 星）"]
    if 星 < 3 and (事实 or 因):
        段.append("差在" + "；".join([*事实[:2], *(f"{话}（少 {-值:.1f} 星）" for 话, 值, _ in 因[:2])]))
    改 = None
    if 星 < 3 and 换 and 换[0][2] >= 值得试:
        名, 话, 多, 把, _ = 换[0]
        改 = {"改": 名, "话": 话, "多": round(多, 2), "把握": round(把, 2)}
        段.append(f"下次改成：{话}，预计多 {多:.1f} 星" + ("" if 把 >= 0.9 else f"（{把:.0%} 把握，打了才知道）"))
    elif 星 < 3:
        没试够 = [项 for 项 in 换 if 项[4]]
        if 没试够:
            名, 话, 多, 把, _ = 没试够[0]
            改 = {"改": 名, "话": 话, "多": round(多, 2), "把握": round(把, 2)}
            段.append(f"「{话}」打得还少，比不出来，下次试一场")
        else:
            段.append("打法不用改，别的都试够了，没有更好的")
    return {"时间": 记录.get("时间"), "星": 星, "预计": round(预, 2), "因": [[*项] for 项 in 因[:3]], "事实": 事实, "下次": 改, "话": "。".join(段)}


没罩住, 放晚了秒 = 0.3, 15.0          # 狂暴落下时圈里不到三成的兵算白放；兵下完这么久才放第一瓶算晚


def 法术账(记录: dict) -> dict[str, Any] | None:
    """这场的狂暴、冰冻放得怎么样（rc384）：{"跟": 几瓶狂暴, "空": 没罩住兵的, "冰": 几瓶, "冻空": 没冻到防御的, "晚": 兵下完几秒才放第一瓶}。"""
    落 = [项 for 项 in 记录.get("法术落点") or () if isinstance(项, dict)]
    冰, 跟 = ([项 for 项 in 落 if 词 in str(项.get("法术"))] for 词 in ("冰冻", "狂暴"))
    if not 冰 and not 跟:
        return None
    冻空的 = ("兵群前面", "认不出兵群") if "带的法术" in 记录 else ("兵群前面",)      # 更早的档案，冻到防御的也写「认不出兵群」
    兵末 = max((值[1] for 名, 值 in (记录.get("投放") or {}).items() if 名.startswith("兵种_") and "攻城" not in 名), default=None)
    晚 = _数(跟[0].get("秒")) - 兵末 if 跟 and 跟[0].get("秒") is not None and 兵末 is not None else None
    return {"跟": len(跟), "空": sum(项.get("罩住") is not None and 项["罩住"] < 没罩住 for 项 in 跟),
            "冰": len(冰), "冻空": sum(项.get("因") in 冻空的 for 项 in 冰), "晚": 晚}


def 剩防空(记录: dict) -> int | None:
    """打完还站着几座防空；rc384 以前没数过，只知道闪电拆了几座，说不准就返回 None。"""
    return None if 记录.get("剩防空") is None else int(_数(记录["剩防空"]))


def 经过(记录: dict) -> list[str]:
    """从这场的经过里看得出来的事，不用学也知道。"""
    出 = []
    丢, 毁, 进 = str(记录.get("丢星") or ""), _数(记录.get("摧毁率")), 记录.get("进度") or []
    末 = _数((记录.get("事件") or {}).get("结束"))
    if 丢.startswith("大本营没掉"):
        出.append("大本营没打掉" + (f"，兵 {末:.0f} 秒就打光了" if 记录.get("结束原因") == "兵打光" and 0 < 末 < 110 else ""))
    elif 丢 == "没全部摧毁":
        出.append(f"大本营掉了，剩 {100 - 毁:.0f}% 没拆完" + ("，时间到" if 记录.get("结束原因") == "时间到" else ""))
    if 剩防空(记录):
        出.append(f"还有 {剩防空(记录)} 座防空没打掉")
    慢 = next((前[0] for 前, 后 in zip(进, 进[1:]) if 后[1] - 前[1] <= 2 and 后[0] - 前[0] >= 10 and 前[1] < 90), None)
    if 慢 is not None and 毁 < 90:
        出.append(f"{慢:.0f} 秒以后推不动了")
    if (法 := 法术账(记录)) is not None:
        if 法["空"]:
            出.append(f"{法['跟']} 瓶狂暴有 {法['空']} 瓶没罩住兵")
        if 法["晚"] is not None and 法["晚"] > 放晚了秒:
            出.append(f"第一瓶狂暴放晚了，兵下完 {法['晚']:.0f} 秒才放")
        if 法["冻空"]:
            出.append(f"{法['冰']} 瓶冰冻有 {法['冻空']} 瓶没冻到防御")
    return 出


# ------------------------------------------------------------------ 学到了什么

def 学到的(脑: 学会的) -> list[dict[str, Any]]:
    """每样做法、每种对手差几星、有几成把握；有把握的在前。"""
    出 = []
    for 序, 名 in enumerate(_名们):
        if 名 in ("底", "主号") or (名 in 做法话 and 名 != "近侧" and not 0.005 < 脑.平常[序] < 0.995):
            continue                                       # 从没试过，或者一直这样，都比不出来
        值, 误 = float(脑.权[序]), float(math.sqrt(脑.差[序, 序]))
        出.append({"名": 名, "话": 做法话.get(名) or 条件话[名], "能改": 名 in 做法话, "星": round(值, 2),
                  "把握": round(_机会(abs(值) / max(误, 1e-6)), 2),
                  "差不多": round(_机会((值得试 - 值) / max(误, 1e-6)) - _机会((-值得试 - 值) / max(误, 1e-6)), 2)})
    return sorted(出, key=lambda 项: (-项["能改"], -项["把握"], -abs(项["星"])))


def 老毛病(记录们: list[dict], 近: int = 60) -> list[str]:
    """最近这些场都拿几星、没拿到星的那些输在哪；数出来的，不是猜的。"""
    好 = [项 for 项 in 记录们 if 能学(项)][-近:]
    if len(好) < 10:
        return []
    星们 = [int(_数(项["星数"])) for 项 in 好]
    出 = [f"最近 {len(好)} 场：" + "、".join(f"{星} 星 {星们.count(星)} 场" for 星 in (3, 2, 1, 0) if 星们.count(星)) + f"，平均 {sum(星们) / len(星们):.1f} 星"]
    差 = [项 for 项 in 好 if _数(项["星数"]) <= 1]
    if len(差) >= 5:
        没掉 = sum(str(项.get("丢星") or "").startswith("大本营没掉") for 项 in 差)
        早光 = sum(项.get("结束原因") == "兵打光" and 0 < _数((项.get("事件") or {}).get("结束")) < 110 for 项 in 差)
        剩 = [几 for 项 in 差 if (几 := 剩防空(项)) is not None]
        出.append(f"只拿一星或没星的 {len(差)} 场里，{没掉} 场是大本营没打掉"
                 + (f"，{早光} 场兵不到两分钟就死光了" if 早光 else "") + (f"，平均还剩 {sum(剩) / len(剩):.1f} 座防空没拆" if 剩 else ""))
    账 = [法 for 项 in 好 if (法 := 法术账(项)) is not None]
    跟, 冰 = sum(法["跟"] for 法 in 账), sum(法["冰"] for 法 in 账)
    if len(账) >= 5 and 跟:
        空, 晚 = sum(法["空"] for 法 in 账), sum(法["晚"] is not None and 法["晚"] > 放晚了秒 for 法 in 账)
        出.append(f"狂暴放了 {跟} 瓶，{空} 瓶没罩住兵" + (f"，{晚} 场第一瓶放晚了" if 晚 else "")
                 + (f"；冰冻 {冰} 瓶，{sum(法['冻空'] for 法 in 账)} 瓶没冻到防御" if 冰 else ""))
    return 出


def 有没有进步(脑: 学会的, 记录们: list[dict], 近: int = 60) -> dict[str, float] | None:
    """扣掉对手强弱以后，最近的打法比更早以前多几星；场次不够返回 None。"""
    好 = [项 for 项 in 记录们 if 能学(项)]
    if len(好) < 近 * 2:
        return None
    条权 = np.array([0.0 if 名 in 做法话 else 1.0 for 名 in _名们]) * 脑.权

    def 净(们):
        return sum(_数(项["星数"]) - float(_一行(记录的条件(项), {}) @ 条权) for 项 in 们) / len(们)

    前 = 好[-近 * 3:-近]
    return {"现在": round(净(好[-近:]), 2), "以前": round(净(前), 2), "多": round(净(好[-近:]) - 净(前), 2), "场": 近, "以前场": len(前)}


# ------------------------------------------------------------------ 心得：试出来有用的留下，没用的丢掉

留下把握, 松口把握, 算有差别 = 0.90, 0.80, 0.05
差不多把握, 差不多松口, 差不多最少场 = 0.80, 0.65, 40


def 下结论(星: float, 把握: float, 上次: str = "", 差不多: float = 0.0, 场: int = 0) -> str:
    """留下 / 丢掉 / 差不多（试够了，不用再比）/ 在试。下过的结论要松很多才收回，不会一场变一次。"""
    要 = lambda 说: 松口把握 if 上次 == 说 else 留下把握
    if 星 >= 算有差别 and 把握 >= 要("留下"):
        return "留下"
    if 星 <= -算有差别 and 把握 >= 要("丢掉"):
        return "丢掉"
    return "差不多" if 场 >= 差不多最少场 and 差不多 >= (差不多松口 if 上次 == "差不多" else 差不多把握) else "在试"


def 心得(脑: 学会的, 旧: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """每样做法现在的结论。``旧``：上次的结论；这阵子比不出来的（一直用着的）照旧留着。"""
    旧 = 旧 if isinstance(旧, dict) else {}
    新 = {名: 条 for 名, 条 in 旧.items() if 名 in 做法话 and isinstance(条, dict)}
    for 项 in 学到的(脑):
        if 项["能改"]:
            场 = 脑.试过.get(项["名"], 0)
            新[项["名"]] = {"话": 项["话"], "星": 项["星"], "把握": 项["把握"], "场": 场,
                          "结论": 下结论(项["星"], 项["把握"], str((旧.get(项["名"]) or {}).get("结论") or ""), 项["差不多"], 场)}
    return 新


def 心得话(条: dict[str, Any]) -> str:
    差 = f"平均{'多' if 条['星'] > 0 else '少'} {abs(条['星']):.1f} 星"
    if 条["结论"] == "差不多":
        return f"「{条['话']}」打过 {条['场']} 场，这样不这样都差不多，试够了，不再换来换去"
    尾 = {"留下": "留下来用", "丢掉": "不用了"}.get(条["结论"], "还说不准，接着试")
    return f"「{条['话']}」打过 {条['场']} 场，" + (f"{差}，{尾}" if 条["结论"] != "在试" else 尾)


# ------------------------------------------------------------------ 接到战斗档案

复盘文件 = "复盘.jsonl"
心得文件 = "心得.json"
复盘留几条 = 400
心得经过留几条 = 60
_记着: dict[str, Any] = {"钥匙": None, "脑": None, "进步": None}


def 脑子() -> 学会的 | None:
    """拿两个号全部的战绩现学一遍；档案没变就用上次学好的。学不了（场次少、文件坏）返回 None。"""
    from 工具包.异常记录 import 记录当前异常
    from 模块.学习 import 战斗档案

    try:
        文件 = 战斗档案.档案目录() / 战斗档案.文件名
        钥匙 = (str(文件), 文件.stat().st_mtime_ns, int(time.time() // 3600))
        if _记着["钥匙"] != 钥匙:
            们 = 战斗档案.读取(全部账号=True)
            脑 = 学(们)
            _记着.update(钥匙=钥匙, 脑=脑, 进步=有没有进步(脑, 们) if 脑 else None)
        return _记着["脑"]
    except (OSError, TypeError):
        return None
    except Exception:
        记录当前异常()
        return None


def 进步() -> dict[str, float] | None:
    """最近的打法有没有比以前好（扣掉对手强弱）；说不出来就是 None。"""
    return _记着["进步"] if 脑子() is not None else None


def 读心得() -> dict[str, Any]:
    """{"现在": {做法: 结论}, "经过": [什么时候改了主意]}。"""
    import json

    from 模块.学习 import 战斗档案

    try:
        料 = json.loads((战斗档案.档案目录() / 心得文件).read_text(encoding="utf-8"))
    except (OSError, TypeError, ValueError):
        料 = {}
    料 = 料 if isinstance(料, dict) else {}
    return {"现在": 料.get("现在") if isinstance(料.get("现在"), dict) else {},
            "经过": [项 for 项 in 料.get("经过") or [] if isinstance(项, dict)] if isinstance(料.get("经过"), list) else []}


def 更新心得(脑: 学会的) -> list[str]:
    """打完一场重新下结论；改了主意的说出来、记下来。"""
    旧 = 读心得()
    新 = 心得(脑, 旧["现在"])
    变 = [心得话(条) for 名, 条 in 新.items()
         if 条["结论"] != (旧["现在"].get(名) or {}).get("结论", "在试")]
    if 新 != 旧["现在"]:
        经过们 = [*旧["经过"], *({"时间": time.time(), "话": 话} for 话 in 变)]
        _写(_成文({"现在": 新, "经过": 经过们[-心得经过留几条:]}), 心得文件)
    return 变


def _成文(料: Any) -> str:
    import json

    return json.dumps(料, ensure_ascii=False)


def _写(文: str, 名: str) -> None:
    import os

    from 模块.学习 import 战斗档案

    文件 = 战斗档案.档案目录() / 名
    临 = 文件.with_suffix(".tmp")
    临.write_text(文 + "\n", encoding="utf-8")
    os.replace(临, 文件)


def 复盘们(账号: str | None = None, 几条: int = 30) -> list[dict]:
    """最近几场的复盘，新的在后。"""
    import json

    from 模块.学习 import 战斗档案

    目录 = 战斗档案.档案目录()
    文件 = 目录 / 复盘文件 if 目录 else None
    if 文件 is None or not 文件.is_file():
        return []
    出 = []
    for 行 in 文件.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            项 = json.loads(行)
        except ValueError:
            continue
        if isinstance(项, dict) and (账号 is None or 项.get("账号") == 账号):
            出.append(项)
    return 出[-几条:]


def _刚才的改法(账号: str, 现在: float) -> dict[str, Any]:
    末 = 复盘们(账号, 1)
    改 = 末[0].get("下次") if 末 and 0 <= 现在 - _数(末[0].get("时间")) < 6 * 3600 else None
    return 改 if isinstance(改, dict) else {}


def 上次说要改(账号: str, 现在: float | None = None) -> str:
    """上一场复盘说下次要改哪样；隔太久、或者没说，就是空的。"""
    return str(_刚才的改法(账号, time.time() if 现在 is None else 现在).get("改") or "")


def 照改了(改: str, 记录: dict) -> bool:
    """上一场说要改的，这场真的照做了没有。"""
    if 改 == 近侧打法:
        return 记录.get("比最近侧远") is not None and _数(记录["比最近侧远"]) < 最少近多少
    return bool(改) and 改 in (记录.get("技能时机"), 记录.get("下兵顺序"))


def 打完复盘(记录: dict | None) -> str:
    """打完一场就想：为什么这样、下次改什么；记下来，下一场照着试。返回给日志看的话，学不了就是空的。"""
    if not isinstance(记录, dict) or not 能学(记录):
        return ""
    脑 = 脑子()
    if 脑 is None:
        return ""
    账号 = str(记录.get("账号") or "")
    上 = _刚才的改法(账号, _数(记录.get("时间"), time.time()))
    果 = {**复盘(脑, 记录, 读心得()["现在"]), "账号": 账号}
    if 照改了(str(上.get("改") or ""), 记录):
        果.update(照改=上["改"], 话=f"上次说要改成「{上.get('话')}」，这场照做了。{果['话']}")
    _写("\n".join([*(_成文(项) for 项 in 复盘们(None, 复盘留几条 - 1)), _成文(果)]), 复盘文件)
    变 = 更新心得(脑)
    return 果["话"] + ("。新结论：" + "；".join(变) if 变 else "")


__all__ = ["学", "挑", "复盘", "学到的", "有没有进步", "条件", "能学", "学会的", "脑子", "进步", "老毛病", "心得", "心得话", "读心得", "更新心得",
           "复盘们", "上次说要改", "照改了", "打完复盘"]
