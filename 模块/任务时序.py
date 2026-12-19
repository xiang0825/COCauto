"""只读复核与托管唤醒。不能替代任务自己的输入许可。"""

import math


def 等待证据(上下文, 判定, 间隔们):
    停止 = getattr(上下文, "停止事件", None)
    for 间隔 in 间隔们:
        if 停止 is not None and 停止.is_set():
            return False
        上下文.脚本延时(间隔)
        if 停止 is not None and 停止.is_set():
            return False
        if 判定():
            return True
    return False


def 下次检查(账本, 工人, 现在):
    """只延后有倒计时的阶段，近期到期/未知项目优先，绝不跳过安全复核。"""
    时刻表 = {}
    for 项 in (账本.get("进行中项目") or {}).values():
        if not isinstance(项, dict) or 项.get("世界") != "主世界":
            continue
        键 = {"实验室": "研究", "建筑": "工人"}.get(项.get("类别"))
        if not 键:
            continue
        try:
            完成 = float(项.get("预计完成时间戳", 0))
        except (TypeError, ValueError):
            完成 = 0
        if not math.isfinite(完成):
            完成 = 0
        if 完成 and 完成 < 现在 - 3600:
            continue
        时刻表[键] = min(时刻表.get(键, 完成), 完成)
    try:
        有效 = (
            int(工人["空闲工人"]) == 0
            and 1 <= int(工人["工人总数"]) <= 7
            and 0 <= 现在 - float(工人["更新时间"]) <= 120
        )
    except (TypeError, KeyError, ValueError):
        有效 = False
    if not 有效:
        时刻表.pop("工人", None)
    return {键: 时间 - 300 for 键, 时间 in 时刻表.items() if 时间 > 现在 + 300}


def 等待英雄秒(档, 现在, 距重置):
    """仅每日拿星可推迟，重置前保留至少半小时。"""
    from 模块.账号档案 import 档案

    if (
        not isinstance(档, 档案)
        or not 0 <= 现在 - 档.时间 < 3600
        or len(档.可用英雄(现在)) >= 3
    ):
        return 0
    回归 = sorted(
        x.完成时间 - 现在 for x in 档.某类("英雄") if (x.完成时间 or 0) > 现在
    )
    等待 = 回归[0] if 回归 else 0
    return 等待 if 0 < 等待 <= 3 * 3600 and 等待 + 1800 < 距重置 else 0


def 夜世界批次上限(资源, 工人, *, 现在, 常规, 硬上限):
    """主世界双满且全忙才延长；每场重算，随时让位给临近完成项目。"""
    原上限 = min(常规, 硬上限)
    if not isinstance(资源, dict) or 资源.get("识别成功") is not True:
        return 原上限
    try:
        if (int(工人["空闲工人"]) != 0 or not 1 <= int(工人["工人总数"]) <= 7
                or not 0 <= 现在 - float(工人["更新时间"]) <= 900):
            return 原上限
        for 币 in ("金币", "圣水"):
            上限 = int(资源["储罐参考上限"][币])
            占比 = 资源.get(币 + "进度条占比")
            if 上限 <= 0 or not 上限 * 0.98 <= int(资源[币]) <= 上限 * 1.05:
                return 原上限
            if 占比 is not None and not 0.95 <= float(占比) <= 1:
                return 原上限
    except (TypeError, KeyError, ValueError, OverflowError):
        return 原上限
    return min(硬上限, 常规 * 2)
