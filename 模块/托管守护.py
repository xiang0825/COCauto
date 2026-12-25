"""24 小时无人值守账号托管守护（G1 日报 + G2 卡住自救 + G3 上线节律）：纯计算，不碰画面。

- G2 卡住自救：同一目标连续失败自动进入冷却并换下一个；同一任务连续失败指数退避，
  不让单个故障模块把整晚挂机拖死。
- G3 节律与防空跑：托管模式定期重新识别账号同步新完工的队列；全部工人忙碌且主世界
  满仓无法刷墙时，自动计算休眠时长（精准对齐最快完工工人的时间，避免爆仓空打）。
- G1 每日托管日报：汇总过去 24 小时升级进展、打鱼成绩、宝石花费审计、停机与卡住自救。
"""
from __future__ import annotations

import math
import time

from 模块 import 账号档案, 账号模式
from 模块.学习 import 评估

默认目标失败阈值 = 2
默认目标冷却秒 = 2 * 3600
默认任务失败阈值 = 3
默认任务基础冷却秒 = 1800
默认任务最大冷却秒 = 2 * 3600
默认档案刷新间隔秒 = 6 * 3600
# 6 本以下几个小时就升完一本：12/25 新号 10:41 墙全刷完，11:23 还照 07:44 的档案说「没全满」，不肯升 3 本
小村子刷新间隔秒 = 1800
默认满仓休眠上限秒 = 1800


# ---------------------------------------------------------------- G2 卡住自救

def _子表(状态: dict, 键: str) -> dict:
    表 = 状态.get(键)
    if not isinstance(表, dict):
        表 = {}
        状态[键] = 表
    return 表


def 记录目标失败(
    状态: dict,
    目标名: str,
    *,
    原因: str = "",
    现在: float | None = None,
    阈值: int = 默认目标失败阈值,
    冷却秒: float = 默认目标冷却秒,
) -> dict:
    """同一个建筑/研究目标连续失败达到阈值后进入冷却，换下一个目标继续跑。"""
    现在 = time.time() if 现在 is None else float(现在)
    名 = str(目标名 or "").strip()
    if not 名:
        return {"目标": "", "失败次数": 0, "已冷却": False, "冷却至": 0.0}
    表 = _子表(状态, "目标失败")
    旧 = 表.get(名) if isinstance(表.get(名), dict) else {}
    次数 = int(旧.get("失败次数", 0) or 0) + 1
    冷却至 = 现在 + float(冷却秒) if 次数 >= max(1, int(阈值)) else 0.0
    记录 = {
        "目标": 名,
        "失败次数": 次数,
        "上次失败": 现在,
        "原因": str(原因 or ""),
        "冷却至": 冷却至,
        "已冷却": 冷却至 > 现在,
    }
    表[名] = 记录
    return 记录


def 记录目标成功(状态: dict, 目标名: str) -> None:
    名 = str(目标名 or "").strip()
    表 = 状态.get("目标失败")
    if isinstance(表, dict) and 名 in 表:
        del 表[名]


def 过滤冷却目标(目标列表: list[str], 状态: dict, 现在: float | None = None) -> tuple[list[str], list[str]]:
    """返回 (当前可试目标, 冷却跳过目标)。冷却到期的目标自动恢复可试。"""
    现在 = time.time() if 现在 is None else float(现在)
    表 = 状态.get("目标失败") if isinstance(状态, dict) else None
    可试, 跳过 = [], []
    for 项 in 目标列表 or ():
        名 = str(项 or "").strip()
        if not 名:
            continue
        记录 = 表.get(名) if isinstance(表, dict) else None
        if isinstance(记录, dict) and float(记录.get("冷却至", 0.0) or 0.0) > 现在:
            跳过.append(名)
        else:
            可试.append(名)
    return 可试, 跳过


def 记录任务失败(
    状态: dict,
    任务键: str,
    *,
    原因: str = "",
    现在: float | None = None,
    阈值: int = 默认任务失败阈值,
    基础冷却秒: float = 默认任务基础冷却秒,
    最大冷却秒: float = 默认任务最大冷却秒,
    当前版本: str = "",
) -> dict:
    """子任务连续异常达到阈值后指数退避冷却，避免一个任务把整晚拖死。"""
    现在 = time.time() if 现在 is None else float(现在)
    表 = _子表(状态, "任务失败")
    旧 = 表.get(任务键) if isinstance(表.get(任务键), dict) else {}
    旧版本 = str(旧.get("版本") or "")
    # 升级到新版本后自动清零旧版本的历史失败计数
    次数 = (0 if (当前版本 and 旧版本 != 当前版本) else int(旧.get("失败次数", 0) or 0)) + 1
    冷却秒 = 0.0
    if 次数 >= max(1, int(阈值)):
        步 = 次数 - max(1, int(阈值))
        # 长期失败仍需记次数，避免先算出巨大的整数再转浮点溢出。
        try:
            冷却秒 = min(float(最大冷却秒), math.ldexp(float(基础冷却秒), 步))
        except OverflowError:
            冷却秒 = float(最大冷却秒)
    冷却至 = 现在 + 冷却秒 if 冷却秒 > 0 else 0.0
    记录 = {
        "任务": 任务键,
        "失败次数": 次数,
        "上次失败": 现在,
        "原因": str(原因 or ""),
        "冷却秒": 冷却秒,
        "冷却至": 冷却至,
        "已冷却": 冷却至 > 现在,
        "版本": str(当前版本 or ""),
    }
    表[任务键] = 记录
    return 记录


def 记录任务成功(状态: dict, 任务键: str) -> None:
    表 = 状态.get("任务失败")
    if isinstance(表, dict) and 任务键 in 表:
        del 表[任务键]


def 任务冷却剩余秒(
    状态: dict,
    任务键: str,
    现在: float | None = None,
    *,
    当前版本: str = "",
) -> float:
    现在 = time.time() if 现在 is None else float(现在)
    表 = 状态.get("任务失败") if isinstance(状态, dict) else None
    记录 = 表.get(任务键) if isinstance(表, dict) else None
    if not isinstance(记录, dict):
        return 0.0
    if 当前版本 and str(记录.get("版本") or "") != str(当前版本):
        # 升级新版本后自动失效旧版本残留退避，立刻验证新修复
        return 0.0
    return max(0.0, float(记录.get("冷却至", 0.0) or 0.0) - 现在)


# ---------------------------------------------------------------- G3 24h 节律与防空跑

def 需要刷新账号档案(
    模式: str,
    上次识别时间: float | None,
    *,
    间隔秒: float = 默认档案刷新间隔秒,
    现在: float | None = None,
    档案时间: float | None = None,
) -> bool:
    """托管/新手号模式定期自动重识别账号。大号少打扰：档案没有或超过一天才读一次（只导出，不动东西）。

    没有档案，程序就不知道大号哪个王在升、这一本满没满。档案时间：最新档案的时刻，没有档案写 0；不给就不管大号。
    """
    现在 = time.time() if 现在 is None else float(现在)
    上次 = float(上次识别时间 or 0.0)
    if not 账号模式.可以派工人(模式):
        return 档案时间 is not None and 现在 - 档案时间 >= 86400 and 现在 - 上次 >= 默认档案刷新间隔秒
    return (现在 - 上次) >= max(600.0, float(间隔秒))


def 下次托管节律(
    *,
    计划: dict,
    档: 账号档案.档案,
    当前资源: dict[str, int | float] | None = None,
    仓库容量: dict[str, int | float] | None = None,
    上次识别时间: float | None = None,
    刷新间隔秒: float = 默认档案刷新间隔秒,
    满仓阈值: float = 0.90,
    休眠上限秒: float = 默认满仓休眠上限秒,
    现在: float | None = None,
) -> dict:
    """判断这一轮 24h 托管该继续打鱼、冲夜世界、自动刷新档案，还是满仓短暂休眠。"""
    现在 = time.time() if 现在 is None else float(现在)
    模式 = 计划.get("模式", 账号模式.大号)
    空闲工人, _ = 档.工人(现在)
    升级中 = 档.升级中(现在)
    最快完工秒 = min((max(0.0, 项.完成时间 - 现在) for 项 in 升级中 if 项.完成时间), default=None)

    金满 = 水满 = False
    if 当前资源 and 仓库容量:
        金限 = float(仓库容量.get("金币") or 0)
        水限 = float(仓库容量.get("圣水") or 0)
        金满 = 金限 > 0 and float(当前资源.get("金币") or 0) >= 金限 * 满仓阈值
        水满 = 水限 > 0 and float(当前资源.get("圣水") or 0) >= 水限 * 满仓阈值

    应刷新档案 = 需要刷新账号档案(模式, 上次识别时间, 间隔秒=刷新间隔秒, 现在=现在)
    缺第六工人 = bool((计划.get("诊断") or {}).get("缺第六工人"))
    # 全部工人占满 + 主世界金水双满 → 没法刷墙也没法开新升级，不要爆仓空打！
    主世界双满且无工人 = (空闲工人 == 0 and 金满 and 水满)

    if 主世界双满且无工人:
        if 缺第六工人:
            动作 = "优先打夜世界"
            等待秒 = 0.0
            原因 = "主世界金水均满且 0 空闲工人，先去夜世界攒资源冲第 6 工人"
        else:
            动作 = "满仓休眠"
            目标等 = max(120.0, (最快完工秒 - 60.0)) if 最快完工秒 is not None else float(休眠上限秒)
            等待秒 = min(float(休眠上限秒), 目标等)
            原因 = f"主世界金水均满且无空闲工人，休眠 {int(等待秒 // 60)} 分钟等待工人完工或复查"
    elif 空闲工人 > 0 and 账号模式.可以派工人(模式):
        动作 = "安排工人升级"
        等待秒 = 0.0
        原因 = f"有 {空闲工人} 个空闲工人，按账号方案安排升级"
    elif 档.实验室空闲(现在):
        动作 = "安排实验室研究"
        等待秒 = 0.0
        原因 = "实验室空闲，按账号方案提交研究"
    else:
        动作 = "继续打鱼攒资源"
        等待秒 = 0.0
        原因 = "仓库未满，继续打鱼为下一批升级和刷墙攒资源"

    return {
        "动作": 动作,
        "等待秒": round(等待秒, 1),
        "应刷新档案": 应刷新档案,
        "最快完工秒": round(最快完工秒, 1) if 最快完工秒 is not None else None,
        "主世界双满且无工人": 主世界双满且无工人,
        "原因": 原因,
    }


# ---------------------------------------------------------------- G1 每日托管日报

def 生成托管日报(
    旧档案: 账号档案.档案 | None,
    新档案: 账号档案.档案 | None,
    战斗记录们=(),
    *,
    停机次数: int = 0,
    卡住跳过=(),
    宝石花费记录=(),
    当前宝石: int | None = None,
    现在: float | None = None,
) -> dict:
    """汇总过去 24 小时的升级变化、战绩、宝石审计与异常跳过。"""
    现在 = time.time() if 现在 is None else float(现在)
    升级进展 = 账号档案.变化(旧档案, 新档案) if (旧档案 is not None and 新档案 is not None) else []
    战绩 = 评估.汇总(战斗记录们 or ())
    宝石总花 = sum(
        int(项.get("实际花费") or 0)
        for 项 in (宝石花费记录 or ())
        if isinstance(项, dict) and isinstance(项.get("实际花费"), int)
    )
    宝石异常数 = sum(
        1 for 项 in (宝石花费记录 or ())
        if isinstance(项, dict) and not 项.get("核对一致", True)
    )
    跳过列表 = [str(项) for 项 in (卡住跳过 or ()) if str(项).strip()]
    告警 = []
    if 宝石异常数:
        告警.append(f"有 {宝石异常数} 次宝石花费核对异常，请人工确认")
    if int(停机次数 or 0) >= 2:
        告警.append(f"24 小时内发生 {int(停机次数)} 次意外停机")
    if 战绩["场次"] >= 10 and 战绩["两星率"] < 0.30:
        告警.append(f"打鱼 2 星率偏低（{战绩['两星率']:.0%}），建议核查阵容或搜敌门槛")
    return {
        "日期": time.strftime("%Y-%m-%d", time.localtime(现在)),
        "大本营": 新档案.大本营 if 新档案 is not None else None,
        "升级进展": 升级进展,
        "战绩": 战绩,
        "当前宝石": 当前宝石,
        "宝石花费": 宝石总花,
        "宝石异常数": 宝石异常数,
        "停机次数": int(停机次数 or 0),
        "卡住跳过": 跳过列表,
        "告警": 告警,
    }


def 格式化托管日报(日报: dict) -> str:
    战绩 = 日报["战绩"]
    标题 = f"【24h 托管日报 {日报['日期']}】" + (f"（{日报['大本营']} 本）" if 日报.get("大本营") else "")
    行 = [
        标题,
        f"战斗：打了 {战绩['场次']} 场，2 星率 {战绩['两星率']:.0%}，3 星 {战绩['三星']} 场，平均 {战绩['平均杯']:.1f} 杯",
        "升级进展：" + ("；".join(日报["升级进展"][:8]) if 日报["升级进展"] else "暂无新完工项"),
        f"稳定性：意外停机 {日报['停机次数']} 次"
        + (f"，自救跳过 {'、'.join(日报['卡住跳过'])}" if 日报["卡住跳过"] else "，无卡住跳过"),
    ]
    if 日报.get("当前宝石") is not None or 日报.get("宝石花费"):
        行.append(
            f"宝石审计：当前 {日报.get('当前宝石') if 日报.get('当前宝石') is not None else '未知'} 颗，"
            f"24h 许可花费 {日报['宝石花费']} 颗（异常 {日报['宝石异常数']} 次）"
        )
    if 日报["告警"]:
        行.append("需要关注：" + "；".join(日报["告警"]))
    return "\n".join(行)
