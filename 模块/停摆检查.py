"""T14：哪件例行事超过计划太久没真正做，就报出来，并清掉冷却逼它重做一次。

12/18 05:45 到 12/19 04:43 夜世界一次都没去（跳过规则只看旧记录，旧记录又只有去了才更新），
大师和实验室白闲了一天，没有任何提示，是偶然查到的。以后这类「自己把自己锁住」的，不管原因
是什么，几小时内都会自己报出来。
"""
from __future__ import annotations

import math
import time

from 工具包.异常记录 import 记录当前异常
from 模块.账号档案 import 还没解锁

记录键 = "stall_check"
检查间隔秒 = 20 * 60
同一件最短重催秒 = 6 * 3600
连续失败几次算 = 5
停机秒 = 2 * 3600          # 两次检查隔这么久，中间就是关着程序，不算停摆（发版重开几秒不算停机）

时 = 3600
# 任务键: (名称, 开关字段, 比计划晚多久才算停摆, 只给新手号)
监视表 = {
    "night_develop_upgrade": ("夜世界建筑大师", ("是否刷夜世界", "是否夜世界自动发育"), 5 * 时, False),
    "night_lab_research": ("夜世界星空实验室", ("是否刷夜世界", "是否夜世界自动发育"), 5 * 时, False),
    "keep_busy": ("主世界工人和实验室", ("是否保持实验室工人不闲",), 3 * 时, False),
    "treasury": ("宝库", ("是否自动收宝库",), 12 * 时, False),
    "season_pass_free": ("战令免费奖励", ("是否自动领战令免费奖励",), 12 * 时, False),
    "achievements_claim": ("成就领宝石", ("是否自动领成就宝石",), 12 * 时, False),
    "hero_journey": ("英雄征程", ("是否自动领成就宝石",), 12 * 时, False),
    "helper_assign": ("帮手指派", ("是否自动指派免费帮手",), 12 * 时, False),
    "capital_forge_free": ("铸币坊", ("是否自动领都城金币",), 8 * 时, False),
    "craft_event": ("铸造活动", ("是否自动铸造活动",), 12 * 时, False),
    "trader_free": ("商人免费货品", ("是否自动领商人免费货品",), 8 * 时, False),
    "equipment_upgrade": ("装备升级", ("是否自动升级英雄装备",), 12 * 时, False),
    "events_page": ("今日活动", ("是否每天读活动列表",), 8 * 时, False),
    "defense_log": ("防守记录", ("是否每天读活动列表",), 16 * 时, False),
    "pet_upgrade": ("战宠升级", ("是否保持实验室工人不闲",), 8 * 时, True),
    "magic_potions": ("加速药水", ("是否自动使用其他零食",), 14 * 时, True),
    "magic_books": ("用书", ("是否自动用书",), 14 * 时, True),
    "super_troop": ("超级兵", ("是否自动启用超级兵",), 14 * 时, True),
    "medal_potion": ("奖章换药水", ("是否自动奖章换药水",), 14 * 时, True),
}
夜世界键 = frozenset({"night_develop_upgrade", "night_lab_research"})


def _开着(键: str, 设置, 模式) -> bool:
    from 模块 import 账号模式

    _, 开关们, _, 只新手号 = 监视表[键]
    if 只新手号 and 模式 != 账号模式.新手号:
        return False
    if 键 == "craft_event":
        from 模块.公共.活动日历 import 铸造活动进行中

        if not 铸造活动进行中():
            return False
    return all(getattr(设置, 开关, False) is True for 开关 in 开关们)


def 找停摆(账本: dict, 日常记录: dict, 设置, 模式, *, 现在: float, 开机: float) -> list[dict]:
    """纯函数：返回 [{键, 名称, 原因}]。``开机``：从什么时候起一直在跑。"""
    事项 = (账本 or {}).get("事项账本") or {}
    结果 = []
    for 键, (名称, _, 宽限, _) in 监视表.items():
        if not _开着(键, 设置, 模式) or 还没解锁(键):
            continue
        条 = 事项.get(键) if isinstance(事项.get(键), dict) else {}
        try:
            次数 = int(条.get("连续失败次数") or 0)
            说明 = 条.get("上次摘要")
            if 键 == "keep_busy":
                # 工人和研究段由托管守护独立退避，失败不写日常事项账本。
                记录 = (日常记录 or {}).get(键) or {}
                上次 = float(记录.get("上次检查") or 0.0)
                计划 = 上次 + 3600 if 上次 else 0.0
                自救 = 记录.get("托管自救") or {}
                失败 = (自救.get("任务失败") or {}).get(键) or {}
                if 上次 <= float(失败.get("上次失败") or 0) <= 现在 and 失败:
                    次数 = int(失败.get("失败次数") or 0)
                    说明 = 失败.get("原因")
            else:
                上次 = float(条.get("上次执行时间戳") or 0.0)
                计划 = float(条.get("下次计划时间戳") or 0.0)
        except (TypeError, ValueError, OverflowError, AttributeError):
            # 单项资料不足时不触发它的重试，也不阻断其他任务检查。
            continue
        if not math.isfinite(计划) or not math.isfinite(上次):
            continue
        if 现在 - max(计划, 开机) > 宽限:
            多久 = f"{(现在 - 上次) / 3600:.0f} 小时没做" if 上次 else "从没做过"
            结果.append({"键": 键, "名称": 名称, "原因": 多久})
        elif 次数 >= 连续失败几次算:
            结果.append({
                "键": 键, "名称": 名称,
                "原因": f"连续失败 {次数} 次（{str(说明 or '没写原因')[:40]}）",
            })
    return 结果


def _催一次(上下文, 键: str) -> None:
    from 模块.公共 import 日常公共
    from 模块 import 托管决策脑

    库 = 上下文.数据库
    if 键 in 夜世界键:
        日常公共.写入任务记录(库, 托管决策脑.夜世界去过键, {"上次出发": 0})
        库.更新状态("夜世界工人状态", {})
        冷却 = getattr(上下文, "_外层任务下次检查时间", None)
        if isinstance(冷却, dict):
            冷却.pop("night_resource", None)
    记录 = 日常公共.读取任务记录(库, 键)
    日常公共.写入任务记录(库, 键, {**记录, "下次检查时间": 0})


def 查一遍(上下文, 现在: float | None = None) -> list[dict]:
    """每轮托管开头调用；20 分钟最多查一次。有停摆就写日志、存下来给界面看，并各催一次。"""
    现在 = time.time() if 现在 is None else float(现在)
    try:
        from 模块.公共 import 日常公共
        from 模块 import 托管决策脑

        旧 = 日常公共.读取任务记录(上下文.数据库, 记录键)
        隔 = 现在 - float(旧.get("时间") or 0.0)
        if 0 <= 隔 < 检查间隔秒:
            return list(旧.get("名单") or [])
        开机 = float(旧.get("开机") or 现在) if 0 <= 隔 < 停机秒 else 现在
        状态 = getattr(上下文.数据库.获取最新完整状态(), "状态数据", None) or {}
        名单 = 找停摆(
            托管决策脑.读取档案(getattr(上下文, "_托管巡检根目录", None)),
            状态.get(日常公共.记录状态类型) or {}, 上下文.设置,
            getattr(上下文, "账号模式", None), 现在=现在, 开机=开机,
        )
        催过 = {键: 时刻 for 键, 时刻 in dict(旧.get("催过") or {}).items() if 现在 - float(时刻) < 同一件最短重催秒}
        for 项 in 名单:
            if 项["键"] in 催过:
                continue
            上下文.置脚本状态(f"[停摆] {项['名称']}：{项['原因']}，清除例行冷却，保留安全退避")
            _催一次(上下文, 项["键"])
            催过[项["键"]] = 现在
        日常公共.写入任务记录(上下文.数据库, 记录键, {"时间": 现在, "开机": 开机, "名单": 名单, "催过": 催过})
        return 名单
    except Exception:
        记录当前异常()
        return []


def 摘要(日常记录: dict | None, 现在: float | None = None) -> str:
    """给界面和早报用；两小时内查过才算数。"""
    现在 = time.time() if 现在 is None else float(现在)
    记 = 日常记录.get(记录键) if isinstance(日常记录, dict) else None
    if not isinstance(记, dict) or not isinstance(记.get("名单"), list) or not 0 <= 现在 - float(记.get("时间") or 0.0) < 7200:
        return ""
    return "停摆：" + "；".join(f"{项['名称']} {项['原因']}" for 项 in 记["名单"][:4] if isinstance(项, dict)) if 记["名单"] else ""


def 读库日常记录(数据库) -> dict:
    """战报既可传运行中的数据库对象，也可传只读路径。"""
    import json
    import sqlite3
    from contextlib import closing
    from pathlib import Path
    from 模块.公共 import 日常公共

    try:
        if 数据库 is None:
            from 数据库.任务数据库 import 任务数据库

            数据库 = 任务数据库.默认数据库路径()
        if isinstance(数据库, (str, Path)):
            文件 = Path(数据库)
            if not 文件.is_file():
                return {}
            with closing(sqlite3.connect(文件.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)) as 库:
                行 = 库.execute(
                    "SELECT 状态值 FROM 运行时状态 WHERE 状态类型 = ? ORDER BY 记录ID DESC LIMIT 1",
                    (日常公共.记录状态类型,),
                ).fetchone()
            return json.loads(行[0]) if 行 else {}
        状态 = getattr(数据库.获取最新完整状态(), "状态数据", None) or {}
        return 状态.get(日常公共.记录状态类型) or {}
    except (sqlite3.Error, OSError, TypeError, ValueError, AttributeError, KeyError):
        return {}


def 读库摘要(数据库, 现在: float | None = None) -> str:
    """按报表时刻判断时效。"""
    return 摘要(读库日常记录(数据库), 现在)
