"""刷资源时打哪一家：按这个号自己打出来的实际进账，估这一家能抢到多少，划算才打。

以前只看对手有多少钱：弱对手过半门槛就打，强对手要 1.6 倍。12/22 拿 486 场的实际进账一算，
两头都偏：没有高级防空、总共不到 100 万的，每场只抢到 127 万还是一样打；而多翻一个对手只要
七秒左右，打一场连来回要三分多钟。

- 估多少：按 实际抢到 ≈ 底数 + (几成 − 难度 × 每难一分少几成) × 对手总量 去配，越近的场次越算数；
  场次少的时候靠经验值垫底。难度见 ``对手难度``（12/23 核对 158 场：比只分「3 座以上高级防空」准一倍多）。
- 及格线：打一场的时间 × 最好的每秒进账。比这个少，还不如花几秒再翻一个。
- 数量都除以最近对手的中位数再算，低本高本、换号都用同一套。
- 打不过的少打（rc381）：比最好打的对手少拿几颗星（``战斗学习`` 估的），每颗扣中位对手的两成半。12/24 拿
  163 场核对：预计不到 0.9 星的 43 场，近四成一颗星都没拿到，可是这种对手身上钱多，照样被挑中。拿见过的
  60 个对手推演：每小时少抢约 2%，很难打的从四成多降到两成上下。试过按总星数加分，会去打七十几万的瘦对手，不用。

纯计算，不点屏幕。
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, replace
from pathlib import Path
from statistics import median

import numpy as np

from 任务流程.主世界打鱼 import 对手难度, 战斗档案

文件名 = "实际收益.jsonl"
最多场次 = 400
有效天数 = 14
减半天数 = 5.0            # 阵容、兵种等级一直在变，五天前的只算一半
每场固定秒 = 200.0         # 开打到打完、回营、再进搜索；不含翻对手的时间
默认每翻秒 = 7.0
每翻秒管多久 = 2 * 3600.0      # 上次量到的速度，两小时内重开程序接着用
最多记对手 = 60
最少对手 = 15             # 见过的对手不够，不知道后面还有没有更肥的，先用老办法
最少合格 = 1 / 12          # 及格线再高，也要平均翻 12 个以内能碰到一家
放宽前几个 = 10
每翻放宽 = 0.93
平常易窃取 = 7.3
每颗星抵 = 0.25            # 少拿一颗星扣中位对手的几成；再高就是拿钱换星，每小时少抢得多
每翻最快, 每翻最慢 = 4.0, 45.0    # 游戏匹配忽快忽慢：12/23 早上 4 秒一个，傍晚 25～30 秒一个

# 经验值（除以对手中位数以后）：[底数, 每一倍总量多抢几成, 每难 1 分再少抢几成, 易窃取每高 1 分多抢几成]
_经验 = np.array([0.36, 0.79, -0.25, 0.01])
_经验松紧 = np.array([0.20, 0.15, 0.08, 0.02])      # 经验值自己可能差多少
_每场波动 = 0.45


def 记收益(净变化: dict, 目录: Path | None = None, 现在: float | None = None) -> dict | None:
    """一场打完、资源重新读过以后，跟战斗档案最后一行对上，记下实际抢到多少。"""
    现在 = time.time() if 现在 is None else 现在
    目录 = 目录 or 战斗档案.档案目录()
    场次 = 战斗档案.读取(目录)[-1:] if 目录 else []
    if not 场次:
        return None
    场 = 场次[0]
    利 = 场.get("战利品") if isinstance(场.get("战利品"), dict) else {}
    if 场.get("排位") or not 利 or not 0 <= 现在 - float(场.get("时间") or 0) < 300:
        return None
    行 = {
        "时间": 场["时间"],
        "对手": {名: int(利.get(名) or 0) for 名 in ("金币", "圣水", "黑油")},
        "抢到": {名: int(净变化.get(名) or 0) for 名 in ("金币", "圣水", "黑油")},
        "高级防空": int(场.get("高级防空数") or 0),
        "难度": 场.get("难度"),
        "易窃取": 场.get("易窃取"),
        "星数": 场.get("星数"),
    }
    旧 = 读收益(目录)
    if 旧 and 旧[-1].get("时间") == 行["时间"]:
        return None      # 同一场只记一次
    with open(Path(目录) / 文件名, "a", encoding="utf-8") as 句柄:
        句柄.write(json.dumps(行, ensure_ascii=False) + "\n")
    return 行


def 读收益(目录: Path | None = None) -> list[dict]:
    目录 = 目录 or 战斗档案.档案目录()
    文件 = Path(目录) / 文件名 if 目录 else None
    if 文件 is None or not 文件.is_file():
        return []
    结果 = []
    for 行 in 文件.read_text(encoding="utf-8", errors="replace").splitlines()[-最多场次:]:
        try:
            结果.append(json.loads(行))
        except ValueError:
            continue      # 断电等造成的半行
    return [行 for 行 in 结果 if isinstance(行, dict)]


def _满仓了(行: dict) -> bool:
    """对手明明有，自己却一点没多：那一样已经满仓，这场看不出能抢多少。"""
    return any(行["对手"].get(名, 0) > 100_000 and 行["抢到"].get(名, 0) <= 0 for 名 in ("金币", "圣水"))


@dataclass(frozen=True)
class 估价表:
    规模: float                     # 最近对手的中位数
    系数: np.ndarray                # 见 _经验
    场次: int

    def 估(self, 评分: float, 难度: float, 易窃取: float | None = None) -> float:
        易 = 平常易窃取 if 易窃取 is None else float(易窃取)
        底, 成, 难成, 易成 = self.系数
        倍 = 评分 / self.规模
        return max(0.0, 底 + max(0.0, 成 + 难成 * 难度) * 倍 + 易成 * (易 - 平常易窃取)) * self.规模


def _这场难度(行: dict) -> float:
    难 = 行.get("难度")
    return float(难) if isinstance(难, (int, float)) else 对手难度.算难度(int(行.get("高级防空") or 0), None)


def 配估价表(收益: list[dict], 规模: float, 折算, 现在: float | None = None) -> 估价表:
    """折算(金币, 圣水, 黑油) → 一个数，跟搜索时的战利品评分同一条规则。"""
    现在 = time.time() if 现在 is None else 现在
    甲, 乙, 重 = [], [], []
    for 行 in 收益:
        try:
            过了天 = (现在 - float(行["时间"])) / 86400
            if not 0 <= 过了天 < 有效天数 or _满仓了(行):
                continue
            总, 得 = (折算(*(行[栏].get(名, 0) for 名 in ("金币", "圣水", "黑油"))) for 栏 in ("对手", "抢到"))
            易, 难 = 行.get("易窃取"), _这场难度(行)
        except (KeyError, TypeError, ValueError):
            continue
        if 总 <= 0:
            continue
        甲.append([1.0, 总 / 规模, 难 * 总 / 规模, (平常易窃取 if 易 is None else float(易)) - 平常易窃取])
        乙.append(得 / 规模)
        重.append(0.5 ** (过了天 / 减半天数))
    系数 = _经验
    if 甲:
        X, y, w = np.array(甲), np.array(乙), np.array(重)
        紧 = np.diag((_每场波动 / _经验松紧) ** 2)
        系数 = 系数 + np.linalg.solve(X.T @ (X * w[:, None]) + 紧, X.T @ (w * (y - X @ 系数)))
    # 对手越有钱抢得越少、越难打抢得越多，只会是读错。
    系数 = np.array([系数[0], max(0.0, 系数[1]), min(0.0, 系数[2]), 系数[3]])
    场次 = len(甲)
    return 估价表(规模, 系数, 场次)


def 算及格线(各家能抢: list[float], 每翻秒: float = 默认每翻秒) -> float:
    """最近见过的对手各能抢多少 → 至少能抢多少才值得打。"""
    高到低 = sorted(各家能抢, reverse=True)
    最好 = 0.0
    合 = 0.0
    for 序, 值 in enumerate(高到低, 1):
        合 += 值
        占 = 序 / len(高到低)
        if 占 < 最少合格:
            continue
        最好 = max(最好, 合 / 序 / (每场固定秒 + 每翻秒 / 占))
    线 = 最好 * 每场固定秒
    最高 = 高到低[max(0, int(np.ceil(len(高到低) * 最少合格)) - 1)] if 高到低 else 0.0
    return min(线, 最高)


def _夹秒(秒: float) -> float:
    return min(每翻最慢, max(每翻最快, float(秒)))


@dataclass(frozen=True)
class 挑法:
    表: 估价表
    及格线: float
    折算: object = None      # 金币、圣水、黑油合成一个数的办法
    各家: tuple = ()          # 最近见过的对手各能抢多少；匹配变慢时拿来重算及格线
    每翻秒: float = 默认每翻秒
    会几星: object = None      # (高级防空几座, 难度) → 预计几星；还没学会就是 None，只看钱
    一半的星: float = 0.0       # 最近见过的对手，一半能拿到这么多星；仓库满了只练手时用（rc382）

    def 几星(self, 高级防空: float, 难度: float) -> float | None:
        """预计几星。难打的不会比最好打的拿得多：学歪了也不会专挑难的打。"""
        return min(self.会几星(高级防空, 难度), self.会几星(0, 0.0)) if self.会几星 else None

    @property
    def 星值(self) -> float:
        return 每颗星抵 * self.表.规模 if self.会几星 else 0.0

    def 扣难打(self, 能抢: float, 高级防空: float, 难度: float) -> float:
        """能抢的钱，扣掉比最好打的对手少拿的那几颗星，再去跟及格线比。"""
        if not self.会几星:
            return 能抢
        return max(0.0, 能抢 - self.星值 * (self.几星(0, 0.0) - self.几星(高级防空, 难度)))

    def 照实测(self, 翻了几个: int, 用了秒: float) -> 挑法:
        """这一次搜索里翻一个要几秒，边翻边看；慢了就别太挑（rc370）。

        12/23 17:45 刚开程序，还按 7 秒一个算出 169 万的线，实际 25 秒一个，连翻七个没打。
        拿见过的 60 个对手推演：25 秒一个时改用 130 万的线，每小时多抢约 11%。
        """
        if 翻了几个 <= 0 or not self.各家:
            return self
        秒 = _夹秒((self.每翻秒 + max(0.0, 用了秒)) / (翻了几个 + 1))
        return replace(self, 及格线=算及格线(list(self.各家), 秒), 每翻秒=秒)

    def 这时的线(self, 第几个: int) -> float:
        """一直碰不到就慢慢放宽，不会一直翻下去。"""
        return self.及格线 * 每翻放宽 ** max(0, 第几个 - 放宽前几个)


def 开始挑(对手们: list, 折算, 每翻秒: float = 默认每翻秒, 目录: Path | None = None,
          现在: float | None = None, 会几星=None) -> 挑法 | None:
    """对手们：最近见过的 [评分, 高级防空数, 易窃取, 难度]（rc355 以前没有难度）。见得太少返回 None，用老办法挑。"""
    好的 = [
        (项[0], 项[3] if len(项) > 3 else 对手难度.算难度(项[1], None) if 项[1] else 0.0, 项[2], 项[1])
        for 项 in 对手们 if isinstance(项, (list, tuple)) and len(项) in (3, 4) and 项[0] and 项[0] > 0
    ]
    if len(好的) < 最少对手:
        return None
    规模 = float(median(项[0] for 项 in 好的))
    表 = 配估价表(读收益(目录), 规模, 折算, 现在)
    秒 = _夹秒(每翻秒)
    挑 = 挑法(表, 0.0, 折算, (), 秒, 会几星)
    各家 = tuple(挑.扣难打(表.估(评分, 难, 易), 防空, 难) for 评分, 难, 易, 防空 in 好的)
    一半 = float(median(挑.几星(防空, 难) for _, 难, _, 防空 in 好的)) if 会几星 else 0.0
    return replace(挑, 及格线=算及格线(list(各家), 秒), 各家=各家, 一半的星=一半)
