"""现在启用着哪些超级兵。启用动作在 任务流程/日常/超级兵.py，这里只读记录。"""
from __future__ import annotations

import time

from 工具包.异常记录 import 记录当前异常
from 模块.公共 import 日常公共

任务键 = "super_troop"
# 想启用的超级兵 → 普通兵（写在确认窗里）。只列有阵容、有卡片模板的。
可启用 = {"超级飞龙": "飞龙"}


def 生效中(数据库, 现在: float | None = None, 至少还剩秒: float = 900.0) -> set[str]:
    """现在能用的超级兵。快到期的不算，免得配好兵开打时失效。"""
    现在 = time.time() if 现在 is None else 现在
    try:
        表 = 日常公共.读取任务记录(数据库, 任务键).get("到期") or {}
        return {str(名) for 名, 到期 in 表.items() if float(到期 or 0) - 现在 > 至少还剩秒}
    except Exception:
        记录当前异常()
        return set()
