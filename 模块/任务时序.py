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
