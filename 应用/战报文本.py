"""从战报日志里取数字，战报和体检共用。"""
from __future__ import annotations

import math
import re
from typing import Any

战斗结果正则 = re.compile(
    r"战斗结果：(?P<结果>[^；;\s]+)"
    r"(?:[；;]星数：(?P<星数>\d+|待识别))?"
    r"(?:[；;]摧毁率：(?P<摧毁率>\d+(?:\.\d+)?|待识别)%?)?"
)


def 安全整数(值: Any) -> int | None:
    if 值 is None or isinstance(值, bool):
        return None
    if isinstance(值, int):
        return 值
    if isinstance(值, float):
        return int(值) if math.isfinite(值) else None
    文本 = str(值).strip().replace(",", "")
    if not 文本 or 文本 == "待识别":
        return None
    try:
        return int(float(文本))
    except (TypeError, ValueError, OverflowError):
        return None
