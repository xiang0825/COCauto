"""官方活动日历：纯离线静态 JSON 读取、轻量化活动期判断与只读提醒。

设计原则：
- 仅读取本地 资源/活动/活动日历.json（复用 工具包.识别参数.资源候选目录 支持 EXE 同级热覆盖），
  绝不联网抓取。
- 容错降级：文件缺失、JSON 损坏、或日历已过期（本月无覆盖条目）时返回 ``无配置``，
  调用方平滑降级为原有探测逻辑，绝不抛异常阻断任务。
- 制作活动/活动商店/兑换等 ``自动执行: false`` 条目只供日志提醒，绝不触发点击或兑换。
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

from 工具包.识别参数 import 资源候选目录

活动日历相对路径 = Path("资源") / "活动" / "活动日历.json"
部落竞赛默认领奖期天数 = 7


@dataclass(frozen=True)
class 活动窗口结果:
    状态: str  # "进行中" | "未开始" | "已结束" | "无配置"
    活动: dict[str, Any] | None = None
    下次活动: dict[str, Any] | None = None
    距下次开始秒: float | None = None
    距结束秒: float | None = None
    来源: str = ""
    可领奖: bool = False
    距领奖截止秒: float | None = None
    允许回退探测: bool = True


def 查找活动日历文件(候选目录: Iterable[Path] | None = None) -> Path | None:
    """按 EXE 同级 → _internal → 源码根顺序查找 资源/活动/活动日历.json。"""
    for 目录 in (候选目录 if 候选目录 is not None else 资源候选目录()):
        路径 = Path(目录) / 活动日历相对路径
        if 路径.is_file():
            return 路径
    return None


def 加载活动日历(
    路径: str | Path | None = None,
    候选目录: Iterable[Path] | None = None,
) -> dict[str, Any] | None:
    """读取活动日历 JSON；文件缺失、损坏或顶层结构非法时返回 None（绝不抛异常）。"""
    try:
        文件 = Path(路径) if 路径 is not None else 查找活动日历文件(候选目录)
        if 文件 is None or not 文件.is_file():
            return None
        with open(文件, encoding="utf-8") as 句柄:
            数据 = json.load(句柄)
        if not isinstance(数据, dict):
            return None
        活动列表 = 数据.get("活动")
        if not isinstance(活动列表, list):
            return None
        结果 = dict(数据)
        结果["_来源"] = str(文件)
        return 结果
    except (OSError, ValueError, TypeError):
        return None


def 解析ISO时间(值: Any) -> datetime | None:
    """解析 ISO-8601 时间戳（支持末尾 Z），统一转换为 UTC aware datetime。"""
    if not isinstance(值, str) or not 值.strip():
        return None
    文本 = 值.strip()
    if 文本.endswith(("Z", "z")):
        文本 = 文本[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(文本)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _规范当前时间(现在: datetime | float | int | None) -> datetime:
    if 现在 is None:
        return datetime.now(timezone.utc)
    if isinstance(现在, (int, float)):
        return datetime.fromtimestamp(float(现在), tz=timezone.utc)
    if isinstance(现在, datetime):
        if 现在.tzinfo is None:
            return 现在.replace(tzinfo=timezone.utc)
        return 现在.astimezone(timezone.utc)
    return datetime.now(timezone.utc)


def _解析类型条目(
    日历: dict[str, Any], 类型: str | None = None
) -> list[tuple[datetime, datetime, dict[str, Any]]]:
    条目列表: list[tuple[datetime, datetime, dict[str, Any]]] = []
    for 项 in 日历.get("活动") or []:
        if not isinstance(项, dict):
            continue
        if 类型 is not None and str(项.get("类型") or "").strip() != 类型:
            continue
        开始 = 解析ISO时间(项.get("开始"))
        结束 = 解析ISO时间(项.get("结束"))
        if 开始 is None or 结束 is None or 结束 <= 开始:
            continue
        条目列表.append((开始, 结束, 项))
    条目列表.sort(key=lambda 元组: (元组[0], 元组[1]))
    return 条目列表


def _解析领奖截止(项: dict[str, Any], 结束: datetime, 类型: str | None = None) -> datetime | None:
    """解析活动结束后的领奖截止时间；部落竞赛未显式配置时默认保留 7 天领奖期。"""
    if "领奖截止" in 项:
        截止 = 解析ISO时间(项.get("领奖截止"))
        return 截止 if (截止 is not None and 截止 > 结束) else None
    活动类型 = str(项.get("类型") or 类型 or "").strip()
    if 活动类型 == "部落竞赛":
        return 结束 + timedelta(days=部落竞赛默认领奖期天数)
    return None


def 当前活动状态(
    类型: str,
    现在: datetime | float | int | None = None,
    *,
    路径: str | Path | None = None,
    日历: dict[str, Any] | None = None,
) -> 活动窗口结果:
    """判断指定类型活动在给定时刻的状态（进行中 / 未开始 / 已结束 / 无配置）。"""
    配置 = 日历 if isinstance(日历, dict) else 加载活动日历(路径=路径)
    if not isinstance(配置, dict):
        return 活动窗口结果(状态="无配置", 允许回退探测=True)
    来源 = str(配置.get("_来源") or "")
    允许回退探测 = bool(配置.get("未命中时回退探测", True))
    条目 = _解析类型条目(配置, 类型=类型)
    if not 条目:
        return 活动窗口结果(状态="无配置", 来源=来源, 允许回退探测=允许回退探测)

    当前 = _规范当前时间(现在)
    # 1. 优先命中当前进行中的窗口
    for 开始, 结束, 项 in 条目:
        if 开始 <= 当前 < 结束:
            return 活动窗口结果(
                状态="进行中",
                活动=项,
                距结束秒=(结束 - 当前).total_seconds(),
                来源=来源,
                允许回退探测=允许回退探测,
            )

    # 2. 活动本体已结束但仍处于可领奖期内（支持跨月领奖期，例如月底结束后 7 天）
    for _开始, 结束, 项 in reversed(条目):
        领奖截止 = _解析领奖截止(项, 结束, 类型=类型)
        if 领奖截止 is not None and 结束 <= 当前 < 领奖截止:
            return 活动窗口结果(
                状态="已结束",
                活动=项,
                来源=来源,
                可领奖=True,
                距领奖截止秒=(领奖截止 - 当前).total_seconds(),
                允许回退探测=允许回退探测,
            )

    # 3. 仅当本月存在该类型配置条目时才判定“未开始 / 已结束”；
    #    若本月无配置（例如上月旧测试日期或跨月未更新日历），平滑降级返回“无配置”。
    本月键 = (当前.year, 当前.month)
    本月条目 = [
        (开始, 结束, 项)
        for 开始, 结束, 项 in 条目
        if (开始.year, 开始.month) == 本月键 or (结束.year, 结束.month) == 本月键
    ]
    if not 本月条目:
        return 活动窗口结果(状态="无配置", 来源=来源, 允许回退探测=允许回退探测)

    未来 = [(开始, 结束, 项) for 开始, 结束, 项 in 本月条目 if 开始 > 当前]
    if 未来:
        下次开始, _下次结束, 下次项 = 未来[0]
        return 活动窗口结果(
            状态="未开始",
            下次活动=下次项,
            距下次开始秒=(下次开始 - 当前).total_seconds(),
            来源=来源,
            允许回退探测=允许回退探测,
        )

    最后开始, 最后结束, 最后项 = 本月条目[-1]
    if 最后结束 <= 当前:
        return 活动窗口结果(
            状态="已结束",
            活动=最后项,
            来源=来源,
            可领奖=False,
            允许回退探测=允许回退探测,
        )

    return 活动窗口结果(状态="无配置", 来源=来源, 允许回退探测=允许回退探测)


def 铸造活动进行中(现在=None) -> bool:
    return 当前活动状态("制作活动", 现在).状态 == "进行中"


def 获取待提醒活动列表(
    现在: datetime | float | int | None = None,
    *,
    路径: str | Path | None = None,
    日历: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """返回当前进行中、``自动执行`` 为 False 且带非空 ``提醒`` 文案的活动列表。"""
    配置 = 日历 if isinstance(日历, dict) else 加载活动日历(路径=路径)
    if not isinstance(配置, dict):
        return []
    当前 = _规范当前时间(现在)
    结果: list[dict[str, Any]] = []
    for 开始, 结束, 项 in _解析类型条目(配置, 类型=None):
        if not (开始 <= 当前 < 结束):
            continue
        if 项.get("自动执行") is not False:
            continue
        提醒 = str(项.get("提醒") or "").strip()
        if not 提醒:
            continue
        结果.append(dict(项))
    return 结果
