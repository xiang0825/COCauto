"""两种账号、两套权限（用户 2026-12-12 定）。

大号：不点宝石、不做工人任务、王由用户自己升。新手号：工人和游戏送的宝石程序自己决定。
**两种都永远不花真钱。** 只有明确写了“新手号”才放开，其他任何值都按大号处理。
"""
from __future__ import annotations

大号, 新手号 = "大号", "新手号"
宝石许可用途 = frozenset({"买工人小屋", "教程指定步骤"})


def 当前模式(设置) -> str:
    return 新手号 if getattr(设置, "账号模式", 大号) == 新手号 else 大号


def 可以派工人(模式: str) -> bool:
    return 模式 == 新手号


def 允许托管派工人(模式: str, 设置=None) -> bool:
    """新手号模式，或用户显式开启「24小时账号托管」时允许派工人/实验室升级（绝不碰宝石和真钱）。"""
    return 可以派工人(模式) or bool(getattr(设置, "是否开启账号托管", False))


def 可以升王(模式: str) -> bool:
    return 模式 == 新手号


def 可以花宝石(模式: str, 用途: str) -> bool:
    return 模式 == 新手号 and 用途 in 宝石许可用途


def 可以花真钱(模式: str) -> bool:  # noqa: ARG001  # 所有模式均拒绝真钱消费
    return False
