"""下层要让任务层干活时走这里，下层自己不 import 任务流程。

任务流程/__init__.py 负责登记；真正取用时才加载对应模块，和原来写在函数里的 import 一样晚。
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

_登记表: dict[str, Callable[[], Any]] = {}


def 登记(名称: str, 取得: Callable[[], Any]) -> None:
    _登记表[名称] = 取得


def 取(名称: str) -> Any:
    取得 = _登记表.get(名称)
    if 取得 is None:
        raise LookupError(f"任务端口「{名称}」没有登记，要先 import 任务流程")
    return 取得()
