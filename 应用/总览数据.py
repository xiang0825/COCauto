"""总览页、战绩页要显示的数据：只做整理和计算，不碰界面，也不写任何东西。"""
from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any, Iterable

资源名 = ("金币", "圣水", "黑油")


@dataclass(frozen=True)
class 资源格:
    世界: str
    名称: str
    现有: int | None
    上限: int

    @property
    def 占比(self) -> float:
        if self.现有 is None or self.上限 <= 0:
            return 0.0
        return max(0.0, min(1.0, self.现有 / self.上限))

    @property
    def 满了(self) -> bool:
        return self.占比 >= 0.995


def _字典(值) -> dict:
    return 值 if isinstance(值, dict) else {}


def _整数(值) -> int | None:
    try:
        return int(值)
    except (TypeError, ValueError, OverflowError):
        return None


def 资源列表(状态数据: dict | None) -> list[资源格]:
    """主世界金币、圣水、黑油，夜世界金币、圣水；没读到的现有量是 None。"""
    数据 = _字典(状态数据)
    储罐 = _字典(数据.get("储罐容量档案"))
    结果 = []
    for 世界, 键, 名们 in (("主世界", "家乡资源", 资源名), ("夜世界", "夜世界资源", 资源名[:2])):
        现 = _字典(数据.get(键))
        参考 = _字典(现.get("储罐参考上限"))
        罐 = _字典(储罐.get(世界))
        for 名 in 名们:
            上限 = _整数(_字典(罐.get(名)).get("上限")) or _整数(参考.get(名)) or 0
            结果.append(资源格(世界, 名, _整数(现.get(名)), 上限))
    return 结果


# ------------------------------------------------------------ 正在升级
@dataclass(frozen=True)
class 升级项:
    名称: str
    世界: str
    类别: str
    完成时间: float
    开始记录: float      # 第一次记到它的时间；只用来画进度条

    def 剩余秒(self, 现在: float) -> float:
        return max(0.0, self.完成时间 - 现在)

    def 进度(self, 现在: float) -> float:
        总 = self.完成时间 - self.开始记录
        return max(0.0, min(1.0, (现在 - self.开始记录) / 总)) if 总 > 0 else 0.0


_研究类 = ("兵种", "法术", "攻城器械")


def _显示类别(类别: str) -> str:
    return "实验室" if 类别 in _研究类 or 类别 == "实验室" else 类别


def 正在升级(账本: dict | None, 档=None, 现在: float | None = None) -> list[升级项]:
    """合并托管账本和账号档案。同一件事两边都有时用档案的名字（账本是认字读来的，偶尔差一个字）。"""
    现在 = time.time() if 现在 is None else 现在
    结果: list[升级项] = []
    if 档 is not None:
        for 项 in 档.升级中(现在):
            结果.append(升级项(项.名称, 项.世界, _显示类别(项.类别), float(项.完成时间), float(档.时间)))
    for 项 in _字典(_字典(账本).get("进行中项目")).values():
        if not isinstance(项, dict):
            continue
        try:
            完成, 记录 = float(项.get("预计完成时间戳") or 0), float(项.get("记录时间戳") or 0)
        except (TypeError, ValueError):
            continue
        名称, 世界 = str(项.get("名称") or ""), str(项.get("世界") or "主世界")
        if 完成 <= 现在 or not 名称:
            continue
        # 剩余时间只读到小时或分钟，两边会差一点；越久的差得越多。
        容差 = max(600.0, (完成 - 现在) * 0.03)
        同一 = next((序 for 序, 旧 in enumerate(结果) if 旧.世界 == 世界 and (
            旧.名称 == 名称 or (len(旧.名称) == len(名称) and sum(甲 != 乙 for 甲, 乙 in zip(旧.名称, 名称)) <= 1
                            and abs(旧.完成时间 - 完成) <= 容差))), None)
        if 同一 is None:
            结果.append(升级项(名称, 世界, _显示类别(str(项.get("类别") or "")), 完成, 记录))
        elif 记录 and 记录 < 结果[同一].开始记录:
            旧 = 结果[同一]
            结果[同一] = 升级项(旧.名称, 旧.世界, 旧.类别, 旧.完成时间, 记录)
    return sorted(结果, key=lambda 项: 项.完成时间)


def 工人数(状态数据: dict | None, 档=None, 现在: float | None = None) -> tuple[int, int] | None:
    """（空闲, 总数）。主页实读的比档案新就用实读的：用过书、刚派过工，档案要等下次导出才知道。"""
    现在 = time.time() if 现在 is None else 现在
    读 = _字典(_字典(状态数据).get("工人状态"))
    闲, 总 = _整数(读.get("空闲工人")), _整数(读.get("工人总数"))
    try:
        读时 = float(读.get("更新时间") or 0)
    except (TypeError, ValueError):
        读时 = 0.0
    if 闲 is not None and 总 and (档 is None or 读时 > float(档.时间)):
        return max(0, min(闲, 总)), 总
    return 档.工人(现在) if 档 is not None else None


def 剩余文字(秒: float) -> str:
    分 = max(0, int(秒 // 60))
    天, 时 = 分 // 1440, 分 % 1440 // 60
    if 天:
        return f"{天} 天 {时} 小时"
    return f"{时} 小时 {分 % 60:02d} 分" if 时 else f"{分} 分钟"


# ------------------------------------------------------------ 接下来
@dataclass(frozen=True)
class 预告:
    时间: float
    文字: str
    图标: str


_升完后 = {
    "建筑": "工人空出来，马上派下一个", "英雄": "升完就能上场", "战宠": "派下一只去升",
    "实验室": "接着研究下一个",
}


def 接下来(升级: Iterable[升级项], 进行中活动=(), 快开始活动=(), 现在: float | None = None, 最多: int = 5) -> list[预告]:
    """按时间排好的“下一步会发生什么”。"""
    现在 = time.time() if 现在 is None else 现在
    结果 = []
    for 项 in 升级:
        前 = "夜世界" if 项.世界 == "夜世界" else ""
        结果.append(预告(项.完成时间, f"{前}{项.名称}升完，{_升完后.get(项.类别, '接着安排下一个')}", "升级"))
    for 项 in 快开始活动:
        if 项.开始:
            结果.append(预告(项.开始, f"{项.名称}开始", "活动"))
    for 项 in 进行中活动:
        if 项.主要 and 项.结束:
            结果.append(预告(项.结束, f"{项.名称}结束", "活动"))
    return sorted((项 for 项 in 结果 if 项.时间 > 现在), key=lambda 项: 项.时间)[:最多]


def 时刻文字(时刻: float, 现在: float) -> str:
    天差 = (time.localtime(时刻).tm_yday - time.localtime(现在).tm_yday) if (
        time.localtime(时刻).tm_year == time.localtime(现在).tm_year) else 9
    钟 = time.strftime("%H:%M", time.localtime(时刻))
    if 天差 == 0:
        return 钟
    if 天差 == 1:
        return "明天 " + 钟
    return time.strftime("%m-%d ", time.localtime(时刻)) + 钟


# ------------------------------------------------------------ 战斗高光与徽章
def 今天的(战斗: Iterable[dict], 现在: float) -> list[dict]:
    今 = time.strftime("%Y%m%d", time.localtime(现在))
    return [项 for 项 in 战斗 if time.strftime("%Y%m%d", time.localtime(float(项.get("时间") or 0))) == 今]


def _赢了(项: dict) -> bool:
    return int(项.get("星数") or 0) >= 1


def 最长连胜(战斗: Iterable[dict]) -> int:
    最长 = 连 = 0
    for 项 in 战斗:
        连 = 连 + 1 if _赢了(项) else 0
        最长 = max(最长, 连)
    return 最长


def 当前连胜(战斗: list[dict]) -> int:
    连 = 0
    for 项 in reversed(战斗):
        if not _赢了(项):
            break
        连 += 1
    return 连


def _抢到(项: dict) -> int:
    """对手身上能抢的金币加圣水；打满 100% 才等于真抢到的。"""
    利 = _字典(项.get("战利品"))
    return (_整数(利.get("金币")) or 0) + (_整数(利.get("圣水")) or 0)


def 最漂亮一场(战斗: list[dict]) -> dict | None:
    return max(战斗, key=lambda 项: (int(项.get("星数") or 0), float(项.get("摧毁率") or 0), _抢到(项)), default=None)


@dataclass(frozen=True)
class 徽章:
    图标: str
    名称: str
    说明: str
    现在值: float
    目标: float
    今日: bool = True

    @property
    def 达成(self) -> bool:
        return self.现在值 >= self.目标

    @property
    def 进度(self) -> float:
        return max(0.0, min(1.0, self.现在值 / self.目标)) if self.目标 > 0 else 0.0


def _下一关(值: float, 关卡: tuple[int, ...]) -> int:
    """还没到的最近一关；全过了就停在最后一关。"""
    return next((关 for 关 in 关卡 if 值 < 关), 关卡[-1])


def 徽章墙(战斗: list[dict], 今日=None, 档=None, 现在: float | None = None) -> list[徽章]:
    """前一半每天重新来，后一半一直累计。数字全部来自真实战绩。"""
    现在 = time.time() if 现在 is None else 现在
    今 = 今天的(战斗, 现在)
    今日三星 = sum(int(项.get("星数") or 0) >= 3 for 项 in 今)
    场次 = int(getattr(今日, "场次", 0) or 0) or len(今)
    金水 = max(0, int(getattr(今日, "金币", 0) or 0)) + max(0, int(getattr(今日, "圣水", 0) or 0))
    黑油 = max(0, int(getattr(今日, "黑油", 0) or 0))
    总三星 = sum(int(项.get("星数") or 0) >= 3 for 项 in 战斗)
    总场关, 三星关 = _下一关(len(战斗), (100, 500, 1000, 2000, 5000, 10000)), _下一关(总三星, (10, 50, 100, 300, 1000))
    结果 = [
        徽章("🔥", "停不下来", "今天连赢 8 场", 最长连胜(今), 8),
        徽章("💯", "片甲不留", "今天打出 5 个三星", 今日三星, 5),
        徽章("⚔️", "百战之日", "今天打满 100 场", 场次, 100),
        徽章("💰", "满载而归", "今天赚到 1 亿金币加圣水", 金水, 100_000_000),
        徽章("🛢️", "黑油大户", "今天赚到 10 万黑油", 黑油, 100_000),
        徽章("🎖️", "身经百战", f"累计打满 {总场关} 场", len(战斗), 总场关, False),
        徽章("🌟", "三星收藏家", f"累计 {三星关} 个三星", 总三星, 三星关, False),
    ]
    if 档 is not None:
        for 图标, 名, 类 in (("🧱", "铜墙铁壁", "城墙"), ("👑", "王者之师", "英雄"), ("🔬", "满级兵团", "兵种")):
            值 = 档.进度(类)
            if 值 is not None:
                结果.append(徽章(图标, 名, f"{类}全部升满（这一本）", round(值 * 100), 100, False))
    return 结果


@dataclass(frozen=True)
class 今日战况:
    场次: int
    胜率: float | None
    平均星数: float | None
    连胜: int
    最漂亮: str


def 整理战况(战斗: list[dict], 今日=None, 现在: float | None = None) -> 今日战况:
    现在 = time.time() if 现在 is None else 现在
    今 = 今天的(战斗, 现在)
    好 = 最漂亮一场(今)
    文 = ""
    if 好 is not None and int(好.get("星数") or 0) > 0:
        文 = f"{int(好['星数'])} 星 {int(float(好.get('摧毁率') or 0))}%"
        if _抢到(好):
            文 += f"，{'抢' if int(float(好.get('摧毁率') or 0)) >= 100 else '可抢'} {_抢到(好) / 10000:.0f} 万"
    return 今日战况(
        int(getattr(今日, "场次", 0) or 0), getattr(今日, "胜率", None), getattr(今日, "平均星数", None),
        当前连胜(今), 文,
    )


def 阵容榜(探索行: Iterable[dict], 世界: str, 最多: int = 3, 最少场次: int = 3,
         连停用的: bool = True) -> list[dict[str, Any]]:
    """打过几场以上的阵容，按程序自己的评分从好到差排。"""
    行们 = [行 for 行 in 探索行 if 行.get("世界") == 世界 and int(行.get("场次") or 0) >= 最少场次
          and (连停用的 or "早退" not in str(行.get("状态") or ""))]
    行们.sort(key=lambda 行: (行.get("状态") != "★ 当前最佳", -float(行.get("评分") or 0)))
    return 行们[:最多]


# ------------------------------------------------------------ 读取
_战斗缓存: dict[str, tuple[tuple[float, int], list[dict]]] = {}


def 读取战斗() -> list[dict]:
    """战斗档案只在文件变了才重读（一千场约 30 毫秒，每次刷新都读太浪费）。"""
    from 任务流程.主世界打鱼 import 战斗档案

    目录 = 战斗档案.档案目录()
    if not 目录:
        return []
    try:
        信息 = (目录 / "战斗档案.jsonl").stat()
    except OSError:
        return []
    签名, 键 = (信息.st_mtime, 信息.st_size), str(目录)
    旧 = _战斗缓存.get(键)
    if 旧 is None or 旧[0] != 签名:
        旧 = _战斗缓存[键] = (签名, 战斗档案.读取(目录))
    return 旧[1]
