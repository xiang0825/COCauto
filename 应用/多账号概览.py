"""总览页「我的账号」要显示的东西：每个号叫什么、UID、几本、工人、资源、在升什么。只读，不改。

正在跑的那个号读实时数据；别的号读它离开时存下来的那一份，倒计时按完成时刻接着往下走。
玩家名字和 UID 只在本机窗口里显示，不写日志、不上传。
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import time

from 应用 import 总览数据
from 工具包.异常记录 import 记录当前异常


@dataclass(frozen=True)
class 账号卡:
    槽键: str
    名称: str
    标签: str
    大本营: int
    当前: bool
    角色: str                         # "大号" 或 "新手号"
    轮流: bool
    上次看: float
    让开到: float
    工人: tuple[int, int] | None = None      # （空闲, 总数）
    实验室空闲: int | None = None
    资源: list = field(default_factory=list)
    升级: list = field(default_factory=list)
    主号: bool = False                       # 最优先照看的那个；只有一个号时不分

    @property
    def 没进去过(self) -> bool:
        return not self.槽键


def _快照状态(槽键: str) -> dict:
    from 模块 import 多账号隔离

    try:
        文件 = 多账号隔离.槽位数据目录(槽键, 创建=False) / "运行状态快照.json"
        数据 = json.loads(文件.read_text(encoding="utf-8"))
        return 数据.get("状态") or {} if isinstance(数据, dict) else {}
    except (OSError, ValueError):
        return {}


def _一个(槽: dict, 状态: dict, 模式: str, 现在: float) -> 账号卡:
    from 模块 import 多账号隔离, 托管决策脑, 账号档案

    根 = 多账号隔离.槽位数据目录(槽["槽键"], 创建=False)
    档 = 账号档案.读取最新(None if 槽["当前"] else 根 / "数据集" / "账号档案")
    工人读 = 状态.get("工人状态") if isinstance(状态.get("工人状态"), dict) else {}
    账本 = 托管决策脑.读取档案(None if 槽["当前"] else 根)
    升级 = 总览数据.正在升级(账本, 档, 现在, 工人读)
    工人 = 总览数据.工人数(状态, 档, 现在)
    if 工人 and not 槽["当前"]:
        # 离开以后有几个升级到点了，工人就空出几个
        在忙 = sum(总览数据.占着工人(项) for 项 in 升级)
        当时 = sum(总览数据.占着工人(项) for 项 in 总览数据.正在升级(账本, 档, 槽["更新时间"], 工人读))
        工人 = (min(工人[1], 工人[0] + max(0, 当时 - 在忙)), 工人[1])
    return 账号卡(
        槽["槽键"], 槽["显示名"], 槽["标签"], int(槽["大本营"] or (档.大本营 if 档 else 0)), 槽["当前"],
        槽["角色"] or 模式, 槽["轮流"], 总览数据._数(工人读.get("更新时间")) or 槽["更新时间"], 槽["让开到"],
        工人, 总览数据._整数(工人读.get("实验室空闲")),
        [格 for 格 in 总览数据.资源列表(状态) if 格.世界 == "主世界"], 升级, 槽.get("主号") is True)


def 全部账号(状态: dict, 模式: str = "大号", 现在: float | None = None) -> list[账号卡]:
    """正在跑的排第一，其余按上次看的先后；登录了但还没进去过的排最后。"""
    from 模块 import 多账号隔离

    现在 = time.time() if 现在 is None else 现在
    结果 = []
    for 槽 in 多账号隔离.列出全部账号槽():
        try:
            结果.append(_一个(槽, 状态 if 槽["当前"] else _快照状态(槽["槽键"]), 模式, 现在))
        except Exception:
            记录当前异常()
    for 号 in 多账号隔离.没进去过的():
        结果.append(账号卡("", str(号["名"]), "", int(号.get("大本营") or 0), False, "大号", True, 0.0, 0.0))
    return 结果


__all__ = ["账号卡", "全部账号"]
