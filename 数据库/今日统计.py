"""按自然日累计的战斗与收益统计（界面「今日数据条」的数据来源）。

写入方：战斗结算（场次/胜负/星数）和战后资源净变化（收益）。
读取方：界面。所有函数吞掉数据库异常，统计失败绝不影响刷资源流程。

收益取“战前→战后资源净变化”的累加：它已经扣除训练消耗，包含战后收集；
单场读数不可信（疑似 OCR 误读）时不计入，与阵容学习用同一条判断。
"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
from 工具包.洗记录 import 洗, 洗表
import json
import time
from dataclasses import dataclass

状态类型 = "今日统计"
保留天数 = 7
资源列表 = ("金币", "圣水", "黑油")
夜世界星数分布键 = ("0", "1", "2", "3", "4", "5", "6")
夜世界摧毁率分布键 = ("<50%", "50-99%", "100%", "101-199%", "200%")
夜世界统计口径 = "夜世界2.0星数摧毁率"
# 与 阵容学习.单场最低可信净变化 保持一致；正向上限防止 OCR 多读一位把当天收益拉爆。
单场最低可信净变化 = -20_000
单场最高可信净变化 = {"金币": 6_000_000, "圣水": 6_000_000, "黑油": 120_000}


def 规范化夜世界星数键(星数: int | None) -> str | None:
    if 星数 is None or isinstance(星数, bool):
        return None
    try:
        值 = int(星数)
    except (TypeError, ValueError):
        return None
    return str(max(0, min(6, 值)))


def 分类夜世界摧毁率(摧毁率: int | float | None) -> str | None:
    if 摧毁率 is None or isinstance(摧毁率, bool):
        return None
    try:
        值 = float(摧毁率)
    except (TypeError, ValueError):
        return None
    if 值 < 50:
        return "<50%"
    if 值 < 100:
        return "50-99%"
    if 值 == 100:
        return "100%"
    if 值 < 200:
        return "101-199%"
    return "200%"


def 空夜世界星数分布() -> dict[str, int]:
    return {键: 0 for 键 in 夜世界星数分布键}


def 空夜世界摧毁率分布() -> dict[str, int]:
    return {键: 0 for 键 in 夜世界摧毁率分布键}


def _空夜世界日() -> dict:
    return {
        "场次": 0,
        "星数和": 0,
        "星数场次": 0,
        "摧毁率和": 0.0,
        "摧毁率场次": 0,
        "三星及以上场次": 0,
        "星数分布": 空夜世界星数分布(),
        "摧毁率分布": 空夜世界摧毁率分布(),
        "统计口径": 夜世界统计口径,
    }


def 今天(现在: float | None = None) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(time.time() if 现在 is None else 现在))


def _空日() -> dict:
    return {"场次": 0, "胜": 0, "负": 0, "星数和": 0, "星数场次": 0,
            "收益场次": 0, "金币": 0, "圣水": 0, "黑油": 0}


def _洗(按日) -> dict:
    """坏掉的数当成 0；以前一个数坏了，那天剩下的战绩全都记不进去。"""
    按日 = 洗表(按日, tuple(_空日()))
    for 当天 in 按日.values():
        if "夜世界" in 当天:
            夜 = 当天["夜世界"] = 洗(当天["夜世界"], [键 for 键, 值 in _空夜世界日().items() if isinstance(值, (int, float))])
            for 键 in ("星数分布", "摧毁率分布"):
                if 键 in 夜:
                    夜[键] = 洗(夜[键], tuple(夜[键]) if isinstance(夜[键], dict) else ())
    return 按日


def 读取全部(数据库) -> dict:
    快照 = getattr(数据库, "快照状态", None)          # 看另一个号时，用它离开时存下来的那一份
    if isinstance(快照, dict):
        按日 = (快照.get(状态类型) or {}).get("按日")
        return {"按日": _洗(按日)}
    try:
        with 数据库._获取连接() as conn:
            行 = conn.execute(
                """SELECT 状态值 FROM 运行时状态
                   WHERE 状态类型 = ?
                   ORDER BY 记录ID DESC LIMIT 1""",
                (状态类型,),
            ).fetchone()
        数据 = json.loads(行[0]) if 行 else {}
    except Exception:
        记录当前异常()
        数据 = {}
    按日 = 数据.get("按日") if isinstance(数据, dict) else None
    return {"按日": _洗(按日)}


def _修改今天(数据库, 现在: float | None, 修改) -> bool:
    try:
        全部 = 读取全部(数据库)
        日期 = 今天(现在)
        当天 = {**_空日(), **(全部["按日"].get(日期) or {})}
        修改(当天)
        全部["按日"][日期] = 当天
        for 旧日期 in sorted(全部["按日"])[:-保留天数]:
            del 全部["按日"][旧日期]
        数据库.更新状态(状态类型, 全部)
        return True
    except Exception:
        记录当前异常()
        return False


def 记录战斗(数据库, 结果: str, 星数: int | None, 现在: float | None = None) -> bool:
    def 修改(当天):
        当天["场次"] += 1
        if 结果 == "胜利":
            当天["胜"] += 1
        elif 结果 == "失败":
            当天["负"] += 1
        if 星数 is not None:
            当天["星数和"] += int(星数)
            当天["星数场次"] += 1
    return _修改今天(数据库, 现在, 修改)


def 收益可信(净变化: dict) -> bool:
    try:
        for 资源 in 资源列表:
            值 = int(净变化.get(资源, 0) or 0)
            if not 单场最低可信净变化 <= 值 <= 单场最高可信净变化[资源]:
                return False
    except (TypeError, ValueError, AttributeError):
        return False
    return True


def 记录收益(数据库, 净变化: dict, 现在: float | None = None) -> bool:
    if not isinstance(净变化, dict) or not 收益可信(净变化):
        return False

    def 修改(当天):
        当天["收益场次"] += 1
        for 资源 in 资源列表:
            当天[资源] += int(净变化.get(资源, 0) or 0)
    return _修改今天(数据库, 现在, 修改)


def 记录夜世界战斗(
    数据库,
    星数: int | None,
    摧毁率: int | float | None,
    现在: float | None = None,
) -> bool:
    """按夜世界 2.0 星数(0-6★)/摧毁率(0-200%)口径记录当日夜世界战绩。"""
    def 修改(当天):
        原始夜 = 当天.get("夜世界") if isinstance(当天.get("夜世界"), dict) else {}
        夜 = {**_空夜世界日(), **原始夜}
        星数分布 = {**空夜世界星数分布(), **(原始夜.get("星数分布") if isinstance(原始夜.get("星数分布"), dict) else {})}
        摧毁率分布 = {**空夜世界摧毁率分布(), **(原始夜.get("摧毁率分布") if isinstance(原始夜.get("摧毁率分布"), dict) else {})}
        夜["场次"] = int(夜.get("场次", 0) or 0) + 1
        星键 = 规范化夜世界星数键(星数)
        if 星键 is not None:
            星值 = int(星键)
            夜["星数和"] = int(夜.get("星数和", 0) or 0) + 星值
            夜["星数场次"] = int(夜.get("星数场次", 0) or 0) + 1
            星数分布[星键] = int(星数分布.get(星键, 0) or 0) + 1
            if 星值 >= 3:
                夜["三星及以上场次"] = int(夜.get("三星及以上场次", 0) or 0) + 1
        摧毁桶 = 分类夜世界摧毁率(摧毁率)
        if 摧毁桶 is not None:
            夜["摧毁率和"] = float(夜.get("摧毁率和", 0.0) or 0.0) + float(摧毁率)
            夜["摧毁率场次"] = int(夜.get("摧毁率场次", 0) or 0) + 1
            摧毁率分布[摧毁桶] = int(摧毁率分布.get(摧毁桶, 0) or 0) + 1
        夜["星数分布"] = 星数分布
        夜["摧毁率分布"] = 摧毁率分布
        夜["统计口径"] = 夜世界统计口径
        当天["夜世界"] = 夜
    return _修改今天(数据库, 现在, 修改)


@dataclass(frozen=True)
class 夜世界今日数据:
    场次: int = 0
    平均星数: float | None = None
    平均摧毁率: float | None = None
    三星期望达成率: float | None = None
    星数分布: dict[str, int] = None  # type: ignore[assignment]
    摧毁率分布: dict[str, int] = None  # type: ignore[assignment]
    统计口径: str = 夜世界统计口径

    def __post_init__(self):
        if self.星数分布 is None:
            object.__setattr__(self, "星数分布", 空夜世界星数分布())
        if self.摧毁率分布 is None:
            object.__setattr__(self, "摧毁率分布", 空夜世界摧毁率分布())

    def to_dict(self) -> dict:
        return {
            "场次": self.场次,
            "平均星数": self.平均星数,
            "平均摧毁率": self.平均摧毁率,
            "三星期望达成率": self.三星期望达成率,
            "星数分布": dict(self.星数分布),
            "摧毁率分布": dict(self.摧毁率分布),
            "统计口径": self.统计口径,
        }


def 读取今日夜世界(数据库, 现在: float | None = None) -> 夜世界今日数据:
    当天 = 读取全部(数据库)["按日"].get(今天(现在)) or {}
    原始夜 = 当天.get("夜世界") if isinstance(当天.get("夜世界"), dict) else {}
    夜 = {**_空夜世界日(), **原始夜}
    星数分布 = {**空夜世界星数分布(), **(原始夜.get("星数分布") if isinstance(原始夜.get("星数分布"), dict) else {})}
    摧毁率分布 = {**空夜世界摧毁率分布(), **(原始夜.get("摧毁率分布") if isinstance(原始夜.get("摧毁率分布"), dict) else {})}
    星数场次 = int(夜.get("星数场次", 0) or 0)
    摧毁率场次 = int(夜.get("摧毁率场次", 0) or 0)
    三星场次 = int(夜.get("三星及以上场次", 0) or 0)
    return 夜世界今日数据(
        场次=int(夜.get("场次", 0) or 0),
        平均星数=round(float(夜.get("星数和", 0) or 0) / 星数场次, 2) if 星数场次 else None,
        平均摧毁率=round(float(夜.get("摧毁率和", 0.0) or 0.0) / 摧毁率场次, 1) if 摧毁率场次 else None,
        三星期望达成率=round(三星场次 / 星数场次 * 100.0, 1) if 星数场次 else None,
        星数分布={k: int(v or 0) for k, v in 星数分布.items()},
        摧毁率分布={k: int(v or 0) for k, v in 摧毁率分布.items()},
        统计口径=str(夜.get("统计口径") or 夜世界统计口径),
    )


@dataclass(frozen=True)
class 今日数据:
    场次: int = 0
    胜: int = 0
    负: int = 0
    平均星数: float | None = None
    金币: int = 0
    圣水: int = 0
    黑油: int = 0
    收益场次: int = 0

    @property
    def 胜率(self) -> float | None:
        已识别 = self.胜 + self.负
        return round(self.胜 / 已识别 * 100) if 已识别 else None


def 读取今日(数据库, 现在: float | None = None) -> 今日数据:
    当天 = {**_空日(), **(读取全部(数据库)["按日"].get(今天(现在)) or {})}
    星数场次 = int(当天["星数场次"])
    return 今日数据(
        场次=int(当天["场次"]), 胜=int(当天["胜"]), 负=int(当天["负"]),
        平均星数=round(当天["星数和"] / 星数场次, 1) if 星数场次 else None,
        金币=int(当天["金币"]), 圣水=int(当天["圣水"]), 黑油=int(当天["黑油"]),
        收益场次=int(当天["收益场次"]),
    )


def 读取部落竞赛(数据库) -> dict:
    """部落竞赛任务写下的检查记录（个人积分、当前任务、下次检查时间）。"""
    try:
        with 数据库._获取连接() as conn:
            行 = conn.execute(
                """SELECT 状态值 FROM 运行时状态
                   WHERE 状态类型 = '部落竞赛检查记录'
                   ORDER BY 记录ID DESC LIMIT 1"""
            ).fetchone()
        数据 = json.loads(行[0]) if 行 else {}
        return 数据 if isinstance(数据, dict) else {}
    except Exception:
        记录当前异常()
        return {}


def 大数(数值: int | None) -> str:
    """界面上统一用万、亿：4_200_000 → 420 万；没读到写「—」。"""
    if 数值 is None:
        return "—"
    if abs(数值) >= 100_000_000:
        return f"{数值 / 100_000_000:.2f} 亿"
    if abs(数值) >= 100_000:
        return f"{数值 / 10_000:.0f} 万"
    return f"{数值 / 10_000:.1f} 万" if abs(数值) >= 10_000 else f"{int(数值):,}"


def 格式化数量(数值: int) -> str:
    """带正负号的 大数：今天赚了多少。"""
    return ("+" if 数值 > 0 else "") + 大数(int(数值))
