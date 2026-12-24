"""铸造活动的符石存量记录：战斗里拿到奖励时记一笔，铸造活动据此决定什么时候再去看。"""
from __future__ import annotations

import time

from 模块.公共 import 日常公共

符石键 = "craft_runes"


def 记符石(数据库, 有: int, 要: int | None = None) -> None:
    """记下符石存量；战斗里拿到够交下一张订单的，就让铸造活动马上再看一次。"""
    旧 = 日常公共.读取任务记录(数据库, 符石键)
    要 = int(旧.get("要") or 0) if 要 is None else int(要)
    日常公共.写入任务记录(数据库, 符石键, {"有": int(有), "要": 要, "时间": time.time()})
    if 要 and int(旧.get("有") or 0) < 要 <= int(有):
        日常公共.写入任务记录(数据库, "craft_event", {"下次检查时间": 0.0, "马上做": True})
