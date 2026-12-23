"""24 小时托管专项巡检日志、未运行任务截图留证与升级/研究账本。

所有文件均落盘在当前账号的可写数据目录下（``<数据根目录>/托管巡检/``）：
- ``巡检记录.jsonl``：机器可读的结构化事件流，便于汇总统计。
- ``巡检摘要.log``：按时间顺序的人类可读中文排查日志，逐项写明成功/跳过/未运行原因与截图路径。
- ``升级与研究记录.json``：持久化记录工人空闲数、资源不足待升目标、已提交升级及实验室预计完工时间。
- ``截图/``：任务失败、未运行或资源不足时的现场截图（自动按 200 张上限滚动清理并按原因节流）。

大号模式不主动触发托管巡检；任何写盘/截图异常均安全吞掉，绝不影响主任务线程。
"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
from 工具包.洗记录 import 洗, 洗表
from datetime import datetime
import json
from pathlib import Path
import re
import threading
import time
from typing import Any

import cv2
import numpy as np

最大截图留存数 = 200
默认截图节流秒 = 900.0
实验室临近完工提前秒 = 300.0
资源不足复查最小金水增量 = 100_000
资源不足复查最小黑油增量 = 2_000

_写锁 = threading.RLock()
_截图节流表: dict[tuple[str, str, str, str], float] = {}

_时长匹配组 = (
    (re.compile(r"(\d+)\s*(?:天|日|d\b)", re.IGNORECASE), 86400),
    (re.compile(r"(\d+)\s*(?:小时|小時|时|時|h\b|hr\b)", re.IGNORECASE), 3600),
    (re.compile(r"(\d+)\s*(?:分钟|分鐘|分|m\b|min\b)", re.IGNORECASE), 60),
    (re.compile(r"(\d+)\s*(?:秒钟|秒鐘|秒|s\b|sec\b)", re.IGNORECASE), 1),
)
# 「5小时38分钟」漏了最前面的 5 会读成「小时38分钟」；差几小时，算没读到，不能当成 38 分钟（12/23 20:27）
_时长缺头 = re.compile(r"^[\s:：,，.。、]*(?:天|日|小时|小時)\s*\d")
# 时间那一格整个读花的样子：「1妖12小时」（1天12小时）「联12小时」「联小时」「B小时4分钟」；「约2小时」这种正常话不算
时长读花 = re.compile(r"(?!\d{1,2}(?:天|小[时時]|分|秒))[^约剩需用还共每再满限第近\d]?(?:\d{1,2}[^\d天小分秒])?(?:天|小[时時])?"
                  r"(?:(\d{1,2})(小[时時]|分)[钟鐘]?|(?<=[^\d天])小[时時])")
_时长排除词 = ("钻石", "宝石", "寶石", "金币", "圣水", "黑油", "级", "級", "lv", "level")


def 巡检目录(根目录: str | Path | None = None, *, 创建: bool = True) -> Path:
    """返回当前激活游戏账号隔离的托管巡检目录（显式传根目录时优先使用显式路径）。"""
    if 根目录 is not None:
        基准 = Path(根目录)
    else:
        from 模块 import 多账号隔离
        基准 = 多账号隔离.当前账号数据目录(创建=创建)
    目录 = 基准 / "托管巡检"
    if 创建:
        目录.mkdir(parents=True, exist_ok=True)
    return 目录


def 截图目录(根目录: str | Path | None = None, *, 创建: bool = True) -> Path:
    目录 = 巡检目录(根目录, 创建=创建) / "截图"
    if 创建:
        目录.mkdir(parents=True, exist_ok=True)
    return 目录


def 账本路径(根目录: str | Path | None = None, *, 创建: bool = True) -> Path:
    return 巡检目录(根目录, 创建=创建) / "升级与研究记录.json"


def _上下文根目录(上下文) -> Path | None:
    if 上下文 is None:
        return None
    显式 = getattr(上下文, "_托管巡检根目录", None)
    if 显式:
        return Path(显式)
    return None


def 格式化时刻(时间戳: float | None) -> str:
    if not 时间戳:
        return "未知"
    try:
        return datetime.fromtimestamp(float(时间戳)).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        记录当前异常()
        return "未知"


def 格式化时长(秒数: float | None) -> str:
    if 秒数 is None:
        return "未知"
    总秒 = max(0, int(round(float(秒数))))
    天, 余 = divmod(总秒, 86400)
    时, 余 = divmod(余, 3600)
    分, 秒 = divmod(余, 60)
    段: list[str] = []
    if 天:
        段.append(f"{天}天")
    if 时:
        段.append(f"{时}小时")
    if 分:
        段.append(f"{分}分钟")
    if not 段:
        段.append(f"{秒}秒")
    return "".join(段)


def 时长没读全(文本: Any) -> bool:
    """「小时38分钟」「天12小时」这种：最前面的数字漏了，或者读花了（「1妖12小时」）。"""
    文本 = str(文本 or "").strip()
    return bool(_时长缺头.match(文本) or 时长读花.fullmatch("".join(文本.split())))


def 解析剩余时长秒(文本输入: Any) -> int | None:
    """从 OCR 文本或结果列表中解析 CoC 升级/研究剩余时长（秒）。

    支持 ``1天12小时``、``2天3小時``、``5小时20分钟``、``45分钟``、``1d 12h``、``3h 20m`` 等格式。
    过滤超过 30 天或为 0 的异常读数。
    """
    候选文本: list[str] = []
    if isinstance(文本输入, str):
        候选文本.append(文本输入)
    elif isinstance(文本输入, (list, tuple)):
        for 项 in 文本输入:
            if isinstance(项, str):
                候选文本.append(项)
            elif isinstance(项, (list, tuple)) and len(项) >= 2 and isinstance(项[1], str):
                候选文本.append(项[1])
            elif isinstance(项, (list, tuple)) and len(项) >= 1 and isinstance(项[0], str):
                候选文本.append(项[0])
    if not 候选文本:
        return None

    解析结果: list[int] = []
    for 原文 in 候选文本:
        文本 = str(原文 or "").strip()
        if not 文本:
            continue
        低 = 文本.lower()
        if any(词 in 低 for 词 in _时长排除词):
            continue
        if 时长没读全(文本):
            解析结果.append(-1)
            continue
        总秒 = 0
        命中段数 = 0
        for 正则, 权重 in _时长匹配组:
            匹配 = 正则.search(文本)
            if 匹配:
                try:
                    数值 = int(匹配.group(1))
                except ValueError:
                    continue
                if 数值 < 0:
                    continue
                总秒 += 数值 * 权重
                命中段数 += 1
        if 命中段数 > 0 and 1 <= 总秒 <= 30 * 86400:
            解析结果.append(总秒)

    首条 = next((秒 for 秒 in 解析结果 if 秒 >= 60 or 秒 < 0), None)
    if not 解析结果 or 首条 == -1:      # 第一个时长没读全：不拿后面别的项目的时长来顶
        return None
    # 多条命中时优先取最具体（通常第一个时长条目就是倒计时或详情耗时；过滤极短噪声）
    解析结果 = [秒 for 秒 in 解析结果 if 秒 >= 0]
    大于一分钟 = [秒 for 秒 in 解析结果 if 秒 >= 60]
    return 大于一分钟[0] if 大于一分钟 else 解析结果[0]


# ---------------------------------------------------------------- 升级与研究账本
def _空账本() -> dict[str, Any]:
    return {
        "版本": 1,
        "更新时间": 0.0,
        "工人状态": {},
        "最近资源快照": {},
        "资源不足记录": {},
        "已提交升级": [],
        "实验室追踪": {
            "状态": "未知",
            "当前目标": "",
            "上次提交目标": "",
            "提交时间戳": 0.0,
            "预计耗时秒": None,
            "预计完成时间戳": 0.0,
            "预计完成时刻": "",
            "上次验收状态": "",
            "更新时间": 0.0,
        },
    }


def 读取账本(根目录: str | Path | None = None) -> dict[str, Any]:
    路径 = 账本路径(根目录, 创建=False)
    默认 = _空账本()
    if not 路径.exists():
        return 默认
    try:
        数据 = json.loads(路径.read_text(encoding="utf-8"))
        if not isinstance(数据, dict):
            return 默认
        for 键, 缺省值 in 默认.items():
            if 键 not in 数据:
                数据[键] = 缺省值
        if not isinstance(数据.get("实验室追踪"), dict):
            数据["实验室追踪"] = 默认["实验室追踪"]
        else:
            for 键, 值 in 默认["实验室追踪"].items():
                数据["实验室追踪"].setdefault(键, 值)
        数据["资源不足记录"] = 洗表(数据.get("资源不足记录"))
        for 条目 in 数据["资源不足记录"].values():
            条目["当时资源"] = 洗(条目.get("当时资源"), ("金币", "圣水", "黑油"))
        数据["实验室追踪"] = 洗(数据["实验室追踪"], ("预计完成时间戳",))
        if not isinstance(数据.get("已提交升级"), list):
            数据["已提交升级"] = []
        return 数据
    except Exception:
        记录当前异常()
        return 默认


def 保存账本(账本: dict[str, Any], 根目录: str | Path | None = None) -> None:
    try:
        with _写锁:
            路径 = 账本路径(根目录, 创建=True)
            账本["更新时间"] = time.time()
            临时 = 路径.with_suffix(".tmp")
            临时.write_text(
                json.dumps(账本, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            临时.replace(路径)
    except Exception:
        记录当前异常()


def _精简资源(当前资源: dict | None) -> dict[str, int]:
    if not isinstance(当前资源, dict):
        return {}
    结果: dict[str, int] = {}
    for 键 in ("金币", "圣水", "黑油"):
        值 = 当前资源.get(键)
        if 值 is not None:
            try:
                结果[键] = int(值)
            except (TypeError, ValueError):
                pass
    return 结果


def 记录工人状态(
    空闲: int,
    总数: int,
    *,
    根目录: str | Path | None = None,
    现在: float | None = None,
) -> dict[str, Any]:
    时间戳 = time.time() if 现在 is None else float(现在)
    with _写锁:
        账本 = 读取账本(根目录)
        账本["工人状态"] = {
            "空闲": int(空闲),
            "总数": int(总数),
            "更新时间": 时间戳,
            "更新时刻": 格式化时刻(时间戳),
        }
        保存账本(账本, 根目录)
        return dict(账本["工人状态"])


def 记录资源快照(
    当前资源: dict | None,
    *,
    根目录: str | Path | None = None,
    现在: float | None = None,
) -> dict[str, Any]:
    精简 = _精简资源(当前资源)
    if not 精简:
        return {}
    时间戳 = time.time() if 现在 is None else float(现在)
    with _写锁:
        账本 = 读取账本(根目录)
        账本["最近资源快照"] = {
            **精简,
            "更新时间": 时间戳,
            "更新时刻": 格式化时刻(时间戳),
        }
        保存账本(账本, 根目录)
        return dict(账本["最近资源快照"])


def 记录资源不足(
    类别: str,
    目标: str,
    *,
    原因: str = "资源不足",
    当前资源: dict | None = None,
    根目录: str | Path | None = None,
    现在: float | None = None,
) -> dict[str, Any]:
    """持久化记录某建筑/英雄/研究因资源不足暂未升级，供刷完资源后立刻复查。"""
    时间戳 = time.time() if 现在 is None else float(现在)
    键 = f"{类别}:{目标}"
    with _写锁:
        账本 = 读取账本(根目录)
        条目 = {
            "类别": str(类别),
            "目标": str(目标),
            "原因": str(原因 or "资源不足"),
            "当时资源": _精简资源(当前资源) or _精简资源(账本.get("最近资源快照")),
            "记录时间": 时间戳,
            "记录时刻": 格式化时刻(时间戳),
        }
        账本["资源不足记录"][键] = 条目
        保存账本(账本, 根目录)
        return 条目


def 清除资源不足记录(
    类别: str,
    目标: str | None = None,
    *,
    根目录: str | Path | None = None,
) -> None:
    with _写锁:
        账本 = 读取账本(根目录)
        记录表 = 账本.get("资源不足记录") or {}
        if 目标 is not None:
            记录表.pop(f"{类别}:{目标}", None)
        else:
            for 键 in [k for k in list(记录表) if k.startswith(f"{类别}:")]:
                记录表.pop(键, None)
        账本["资源不足记录"] = 记录表
        保存账本(账本, 根目录)


def 记录升级提交(
    类别: str,
    目标: str,
    *,
    耗时秒: int | None = None,
    当前资源: dict | None = None,
    根目录: str | Path | None = None,
    现在: float | None = None,
) -> dict[str, Any]:
    时间戳 = time.time() if 现在 is None else float(现在)
    预计完成时间戳 = (时间戳 + int(耗时秒)) if (耗时秒 and int(耗时秒) > 0) else 0.0
    条目 = {
        "类别": str(类别),
        "目标": str(目标),
        "提交时间戳": 时间戳,
        "提交时刻": 格式化时刻(时间戳),
        "预计耗时秒": int(耗时秒) if (耗时秒 and int(耗时秒) > 0) else None,
        "预计耗时": 格式化时长(耗时秒) if (耗时秒 and int(耗时秒) > 0) else "未知",
        "预计完成时间戳": 预计完成时间戳,
        "预计完成时刻": 格式化时刻(预计完成时间戳) if 预计完成时间戳 else "待下次进研究面板读取",
        "当时资源": _精简资源(当前资源),
    }
    with _写锁:
        账本 = 读取账本(根目录)
        账本["已提交升级"].append(条目)
        账本["已提交升级"] = 账本["已提交升级"][-50:]
        # 成功后清除同类该目标的资源不足记录
        账本["资源不足记录"].pop(f"{类别}:{目标}", None)
        if 类别 == "研究":
            账本["实验室追踪"] = {
                "状态": "研究中",
                "当前目标": str(目标),
                "上次提交目标": str(目标),
                "提交时间戳": 时间戳,
                "预计耗时秒": 条目["预计耗时秒"],
                "预计完成时间戳": 预计完成时间戳,
                "预计完成时刻": 条目["预计完成时刻"],
                "上次验收状态": "进行中",
                "更新时间": 时间戳,
            }
        保存账本(账本, 根目录)
        return 条目


def 记录实验室研究中(
    *,
    当前目标: str = "",
    剩余秒: int | None = None,
    根目录: str | Path | None = None,
    现在: float | None = None,
) -> dict[str, Any]:
    时间戳 = time.time() if 现在 is None else float(现在)
    with _写锁:
        账本 = 读取账本(根目录)
        追踪 = dict(账本.get("实验室追踪") or {})
        目标名 = str(当前目标 or 追踪.get("当前目标") or 追踪.get("上次提交目标") or "").strip()
        预计完成 = 0.0
        if 剩余秒 is not None and int(剩余秒) > 0:
            预计完成 = 时间戳 + int(剩余秒)
        elif float(追踪.get("预计完成时间戳") or 0.0) > 时间戳:
            预计完成 = float(追踪["预计完成时间戳"])
        追踪.update({
            "状态": "研究中",
            "当前目标": 目标名,
            "剩余秒": int(剩余秒) if (剩余秒 is not None and int(剩余秒) > 0) else None,
            "预计完成时间戳": 预计完成,
            "预计完成时刻": 格式化时刻(预计完成) if 预计完成 else "未知",
            "更新时间": 时间戳,
        })
        if 追踪.get("上次提交目标") and not 追踪.get("上次验收状态"):
            追踪["上次验收状态"] = "进行中"
        账本["实验室追踪"] = 追踪
        保存账本(账本, 根目录)
        return 追踪


def 记录实验室已空闲(
    *,
    根目录: str | Path | None = None,
    现在: float | None = None,
) -> dict[str, Any] | None:
    """实验室确认空闲时调用；若上次记录过进行中的研究，返回已完工信息并标记已验收。"""
    时间戳 = time.time() if 现在 is None else float(现在)
    with _写锁:
        账本 = 读取账本(根目录)
        追踪 = dict(账本.get("实验室追踪") or {})
        刚完工记录 = None
        if 追踪.get("状态") == "研究中" or 追踪.get("上次验收状态") == "进行中":
            完工目标 = str(追踪.get("当前目标") or 追踪.get("上次提交目标") or "上一项研究")
            刚完工记录 = {
                "目标": 完工目标,
                "验收时间戳": 时间戳,
                "验收时刻": 格式化时刻(时间戳),
                "原预计完成时刻": 追踪.get("预计完成时刻") or "未知",
            }
            追踪["上次验收状态"] = "已确认完工"
            追踪["上次完工验收时刻"] = 刚完工记录["验收时刻"]
        追踪.update({
            "状态": "空闲",
            "当前目标": "",
            "剩余秒": 0,
            "预计完成时间戳": 0.0,
            "预计完成时刻": "",
            "更新时间": 时间戳,
        })
        账本["实验室追踪"] = 追踪
        保存账本(账本, 根目录)
        return 刚完工记录


def 检查实验室是否临近完工(
    *,
    提前秒: float = 实验室临近完工提前秒,
    根目录: str | Path | None = None,
    现在: float | None = None,
) -> tuple[bool, str, float | None]:
    """判断实验室是否临近预计完成时间（默认提前 5 分钟内或已到期）。"""
    时间戳 = time.time() if 现在 is None else float(现在)
    账本 = 读取账本(根目录)
    追踪 = 账本.get("实验室追踪") or {}
    if 追踪.get("状态") != "研究中":
        return False, "", None
    预计完成 = float(追踪.get("预计完成时间戳") or 0.0)
    if 预计完成 <= 0.0:
        return False, "", None
    剩余秒 = 预计完成 - 时间戳
    目标 = str(追踪.get("当前目标") or 追踪.get("上次提交目标") or "当前研究")
    if 剩余秒 <= float(提前秒):
        if 剩余秒 <= 0:
            return True, f"实验室研究[{目标}]已到预计完成时间({格式化时刻(预计完成)})，立即验收并继续升级", 0.0
        return True, f"实验室研究[{目标}]预计约 {格式化时长(剩余秒)} 后完成，临近到期复查", 剩余秒
    return False, f"实验室研究[{目标}]进行中，剩余约 {格式化时长(剩余秒)}（预计 {格式化时刻(预计完成)}）", 剩余秒


def 检查资源不足是否可复查(
    当前资源: dict | None,
    *,
    根目录: str | Path | None = None,
    建筑最小金水增量: int = 资源不足复查最小金水增量,
) -> tuple[bool, str]:
    """若之前记录过资源不足目标，且当前资源较当时显著增长，则返回 True 触发复查。

    ``建筑最小金水增量``：rc297 起由调用方按仓库大小给（翻一遍建筑菜单要几分钟，
    涨 10 万就翻一遍不值得）；研究只看一眼，仍用默认值。
    """
    现 = _精简资源(当前资源)
    if not 现:
        return False, ""
    账本 = 读取账本(根目录)
    不足表 = 账本.get("资源不足记录") or {}
    if not 不足表:
        return False, ""
    for 条目 in 不足表.values():
        当时 = 条目.get("当时资源") or {}
        if not 当时:
            continue
        金增 = int(现.get("金币", 0)) - int(当时.get("金币", 0))
        水增 = int(现.get("圣水", 0)) - int(当时.get("圣水", 0))
        黑增 = int(现.get("黑油", 0)) - int(当时.get("黑油", 0))
        门槛 = (
            资源不足复查最小金水增量 if str(条目.get("类别") or "") == "研究"
            else max(资源不足复查最小金水增量, int(建筑最小金水增量 or 0))
        )
        if (
            金增 >= 门槛
            or 水增 >= 门槛
            or 黑增 >= 资源不足复查最小黑油增量
        ):
            目标 = str(条目.get("目标") or "待升项")
            类别 = str(条目.get("类别") or "升级")
            return True, (
                f"此前[{类别}:{目标}]因资源不足跳过，现资源增长"
                f"（金{金增:+d}/水{水增:+d}/黑{黑增:+d}），立即复查升级"
            )
    return False, ""


# ---------------------------------------------------------------- 截图与巡检日志
def _清理过期截图(目录: Path) -> None:
    try:
        文件列表 = sorted(目录.glob("*.png"), key=lambda p: p.stat().st_mtime)
        超出 = len(文件列表) - 最大截图留存数
        if 超出 > 0:
            for 旧文件 in 文件列表[:超出]:
                try:
                    旧文件.unlink()
                except Exception:
                    pass
    except Exception:
        pass


def _安全文件名段(文本: str, 最大长: int = 24) -> str:
    清理 = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", str(文本 or "")).strip("_")
    return (清理 or "item")[:最大长]


def 保存巡检截图(
    上下文,
    *,
    任务键: str,
    状态: str,
    原因: str = "",
    轮次: int = 0,
    屏幕图像=None,
    根目录: str | Path | None = None,
    节流秒: float = 默认截图节流秒,
    现在: float | None = None,
) -> str:
    """保存托管巡检现场 PNG 截图并返回路径；节流命中或无法截图时返回空串。"""
    try:
        时间戳 = time.time() if 现在 is None else float(现在)
        目标根 = 根目录 if 根目录 is not None else _上下文根目录(上下文)
        节流键 = (
            str(目标根 or ""),
            str(任务键),
            str(状态),
            _安全文件名段(原因, 20),
        )
        with _写锁:
            上次 = _截图节流表.get(节流键, 0.0)
            if 节流秒 > 0 and 上次 > 0 and (时间戳 - 上次) < float(节流秒):
                return ""

        图 = 屏幕图像
        if 图 is None and 上下文 is not None:
            op = getattr(上下文, "op", None)
            获取 = getattr(op, "获取屏幕图像cv", None)
            if callable(获取):
                try:
                    图 = 获取(0, 0, 800, 600)
                except Exception:
                    记录当前异常()
                    图 = None
        if 图 is None or not isinstance(图, np.ndarray) or 图.size == 0:
            return ""

        ok, 编码 = cv2.imencode(".png", 图)
        if not ok:
            return ""

        目录 = 截图目录(目标根, 创建=True)
        时间段 = datetime.fromtimestamp(时间戳).strftime("%Y%m%d_%H%M%S")
        文件名 = (
            f"{时间段}_R{int(轮次 or 0):03d}_"
            f"{_安全文件名段(任务键, 20)}_{_安全文件名段(状态, 12)}.png"
        )
        保存路径 = 目录 / 文件名
        with _写锁:
            保存路径.write_bytes(编码.tobytes())
            _截图节流表[节流键] = 时间戳
            _清理过期截图(目录)
        return str(保存路径)
    except Exception:
        记录当前异常()
        return ""


def 记录巡检事件(
    上下文,
    *,
    阶段: str,
    任务键: str,
    任务名: str,
    状态: str,
    原因: str = "",
    详情: dict[str, Any] | None = None,
    需要截图: bool = False,
    屏幕图像=None,
    轮次: int | None = None,
    根目录: str | Path | None = None,
    截图节流秒: float = 默认截图节流秒,
    现在: float | None = None,
) -> dict[str, Any]:
    """写入一条托管巡检日志（JSONL + 易读中文摘要），按需自动留存现场截图。"""
    时间戳 = time.time() if 现在 is None else float(现在)
    当前轮次 = int(
        轮次
        if 轮次 is not None
        else (getattr(上下文, "_当前任务轮次", 0) or 0)
    )
    目标根 = 根目录 if 根目录 is not None else _上下文根目录(上下文)
    截图路径 = ""
    if 需要截图:
        截图路径 = 保存巡检截图(
            上下文,
            任务键=任务键,
            状态=状态,
            原因=原因,
            轮次=当前轮次,
            屏幕图像=屏幕图像,
            根目录=目标根,
            节流秒=截图节流秒,
            现在=时间戳,
        )

    事件 = {
        "时间": 格式化时刻(时间戳),
        "时间戳": round(时间戳, 3),
        "轮次": 当前轮次,
        "阶段": str(阶段),
        "任务键": str(任务键),
        "任务名": str(任务名),
        "状态": str(状态),
        "原因": str(原因 or ""),
        "详情": dict(详情) if isinstance(详情, dict) else {},
        "截图路径": 截图路径,
    }

    try:
        目录 = 巡检目录(目标根, 创建=True)
        jsonl路径 = 目录 / "巡检记录.jsonl"
        摘要路径 = 目录 / "巡检摘要.log"
        详情简串 = ""
        if 事件["详情"]:
            try:
                详情简串 = " | 详情=" + json.dumps(
                    事件["详情"], ensure_ascii=False, separators=(",", ":")
                )
            except Exception:
                记录当前异常()
                详情简串 = ""
        截图简串 = f" | 截图={截图路径}" if 截图路径 else ""
        原因简串 = f" | 原因={事件['原因']}" if 事件["原因"] else ""
        摘要行 = (
            f"[{事件['时间']}][R{当前轮次:03d}][{事件['阶段']}] "
            f"{事件['任务名']}({事件['任务键']}) => {事件['状态']}"
            f"{原因简串}{详情简串}{截图简串}\n"
        )
        with _写锁:
            with jsonl路径.open("a", encoding="utf-8") as f:
                f.write(json.dumps(事件, ensure_ascii=False) + "\n")
            with 摘要路径.open("a", encoding="utf-8") as f:
                f.write(摘要行)
    except Exception:
        记录当前异常()

    try:
        if 上下文 is not None:
            本轮列表 = getattr(上下文, "_本轮巡检事件", None)
            if isinstance(本轮列表, list):
                本轮列表.append(事件)
    except Exception:
        记录当前异常()
    return 事件


def 记录轮次覆盖审计(
    上下文,
    *,
    轮次: int,
    计划顺序: list[str],
    本轮状态映射: dict[str, dict[str, Any]],
    任务名称映射: dict[str, str] | None = None,
    根目录: str | Path | None = None,
    现在: float | None = None,
) -> dict[str, Any]:
    """每轮任务计划结束后审计覆盖情况：标出未运行/失败项、精确原因，并按需截图。"""
    名称表 = 任务名称映射 or {}
    已执行: list[str] = []
    正常跳过: list[dict[str, str]] = []
    异常未运行: list[dict[str, str]] = []

    for 键 in 计划顺序:
        名 = str(名称表.get(键) or 键)
        条目 = 本轮状态映射.get(键)
        if not 条目:
            异常未运行.append({
                "任务键": 键,
                "任务名": 名,
                "状态": "未运行",
                "原因": "本轮提前中止或前置任务未通过，未调度到此项",
            })
            continue
        状态 = str(条目.get("状态") or "")
        原因 = str(条目.get("原因") or "")
        if 状态 in ("成功", "完成", "已复用前置结果"):
            已执行.append(f"{名}({键})")
        elif 状态 in ("跳过(冷却中)", "跳过(满仓冷却)", "跳过(今日已满)", "进行中等待", "资源不足"):
            正常跳过.append({"任务键": 键, "任务名": 名, "状态": 状态, "原因": 原因})
        else:
            异常未运行.append({"任务键": 键, "任务名": 名, "状态": 状态 or "未完成", "原因": 原因 or "未知原因"})

    审计摘要 = {
        "已执行数": len(已执行),
        "正常跳过数": len(正常跳过),
        "异常未运行数": len(异常未运行),
        "已执行": 已执行,
        "正常跳过": 正常跳过,
        "异常未运行": 异常未运行,
    }
    需要图 = len(异常未运行) > 0
    原因文案 = (
        "未运行/异常项：" + "；".join(
            f"{项['任务名']}({项['状态']}:{项['原因']})" for 项 in 异常未运行
        )
        if 异常未运行
        else f"全部 {len(计划顺序)} 项均已覆盖（执行 {len(已执行)}，正常冷却/跳过 {len(正常跳过)}）"
    )
    记录巡检事件(
        上下文,
        阶段="轮次审计",
        任务键="cycle_audit",
        任务名="本轮任务覆盖审计",
        状态="存在未运行项" if 异常未运行 else "全覆盖正常",
        原因=原因文案,
        详情=审计摘要,
        需要截图=需要图,
        轮次=轮次,
        根目录=根目录,
        现在=现在,
    )
    return 审计摘要
