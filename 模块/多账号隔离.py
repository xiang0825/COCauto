"""多游戏账号自动识别与数据分槽隔离（切号零串档、老账号零迁移）。

工作原理：
1. 在确认处于「主世界主页」时，仅读取左上角经验盾牌右侧的玩家名行（``800×600`` 坐标 ``x=68..235, y=44..72``，
   严格避开下方部落名行），不向任何日志文件外泄多余隐私，仅在本地 ``账号分档/索引.json`` 中维护匿名哈希槽位。
2. **首号零迁移**：机器上首次识别到的游戏账号自动绑定为 ``default`` 槽（继续沿用原有数据根目录），
   已有账本、储罐档案、玩家数据与 AI 经验库 100% 原地保留、零丢失。
3. **防抖双保险**：
   - 名称规范化 + 相似度合并（容忍 1 字 OCR 抖动，不会因为识别差一个字就错建假账号）；
   - 没见过的名字要隔开看到 3 次、前后至少 45 秒才算新账号；同一刻重复看的不算，中间认到原来的名字就清零
     （2026-12-22 收资源的动画盖住名字，读成两个字，同一秒看了两遍就把账号切走了）；
   - 见过的老账号隔开看到 2 次就切；刚建、还没坐实的槽里认到老账号的原名，马上切回去。
4. **全链路自动分槽隔离**：
   - 切出旧号时，自动把旧号的 DB 运行态（储罐容量档案、城墙最低价格、主/夜资源、排位状态、战斗学习、
     刷墙起始金币/圣水等）保存进旧槽 ``运行状态快照.json``；
   - 切入新号时，自动切换 ``托管巡检/``（含 ``托管档案账本.json``、``升级与研究记录.json``、``AI经验库.jsonl``、
     ``AI语义规则沉淀.json``、``截图/``）与 ``数据集/账号档案/`` 到新号专属目录，并恢复新号快照（或重置为干净初值），
     同时清理内存缓存、为新号自动预灌注基础认知手册与黄金种子经验。
"""
from __future__ import annotations

from difflib import SequenceMatcher
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from typing import Any

import cv2
import numpy as np

from 工具包 import 运行路径
from 工具包.异常记录 import 记录当前异常

_锁 = threading.RLock()

# 800×600 主世界主页左上玩家名区域（紧挨经验盾牌右侧，严格位于部落名上方）
主世界玩家名区域 = (68, 44, 235, 72)

# 需要随账号分槽快照/恢复的数据库运行时状态键
按账号隔离的状态键 = (
    "储罐容量档案",
    "城墙最低价格",
    "家乡资源",
    "夜世界资源",
    "家乡资源历史峰值",
    "排位状态",
    "战斗学习",
    "主世界大本营等级",
    "资源分配状态",
    "建筑价格缓存",
    "英雄等级",
    "自动探索配兵",
    "夜世界自动探索配兵",
)

# 按账号单独校准的设置字段（其余通用策略设置保持跨号共享）
按账号隔离的设置字段 = (
    "刷墙起始金币",
    "刷墙起始圣水",
)

_默认刷墙起始 = 100_000

_界面噪声词 = re.compile(
    r"进攻|進攻|战斗|戰鬥|商店|设置|設置|免费|免費|宝库|寶庫|部落|活动|活動|奖励|獎勵|"
    r"资源|資源|金币|金幣|圣水|聖水|黑油|大本营|大本營|训练|訓練|排位|联赛|聯賽|"
    r"升级|升級|完成|立即|取消|确定|確定|确认|確認|关闭|關閉|返回|搜索|护盾|護盾|守卫|守衛|胜利|勝利"
)

# 切号要看几次才信。主页大约 3 分钟才回来看一次，所以两次之间隔得久也要接得上。
新账号要看几次 = 3
新账号最短跨度秒 = 45.0
老账号要看几次 = 2
两次最少隔秒 = 3.0
复核有效秒 = 900.0
坐实要见几次 = 5

_当前内存槽键: str | None = None
_空候选: dict[str, Any] = {"规范名": "", "显示名": "", "首次": 0.0, "时间": 0.0, "次数": 0}
_待复核候选: dict[str, Any] = dict(_空候选)


def 重置内存状态() -> None:
    """仅供单测或切换数据根目录时重置内存缓存。"""
    global _当前内存槽键, _待复核候选
    with _锁:
        _当前内存槽键 = None
        _待复核候选 = dict(_空候选)


def 基础数据根目录(基础根: str | Path | None = None, *, 创建: bool = True) -> Path:
    if 基础根 is not None:
        目录 = Path(基础根)
    elif os.environ.get("PYTEST_CURRENT_TEST") and not os.environ.get("COCAUTO_DATA_ROOT"):
        目录 = Path(tempfile.gettempdir()) / "cocauto-pytest-audit"
    else:
        默认根 = 运行路径.可写数据根目录(创建=创建)
        目录 = Path(默认根) if 默认根 is not None else Path.cwd()
    if 创建:
        目录.mkdir(parents=True, exist_ok=True)
    return 目录


def 索引文件路径(基础根: str | Path | None = None, *, 创建: bool = False) -> Path:
    目录 = 基础数据根目录(基础根, 创建=创建) / "账号分档"
    if 创建:
        目录.mkdir(parents=True, exist_ok=True)
    return 目录 / "索引.json"


def _规范玩家名(名称: str | None) -> str:
    return re.sub(r"[\s\u200b-\u200f]+", "", str(名称 or "").strip()).lower()


def _名称相似(名A: str, 名B: str) -> bool:
    a, b = _规范玩家名(名A), _规范玩家名(名B)
    if not a or not b:
        return False
    if a == b:
        return True
    短长 = min(len(a), len(b))
    长长 = max(len(a), len(b))
    if 短长 < 3:
        return False
    # 长度 >= 4 且仅差 1 字（常见 OCR 单字抖动），或序列相似度 >= 0.80 视为同一账号
    比率 = SequenceMatcher(None, a, b).ratio()
    if 比率 >= 0.80:
        return True
    if 长长 >= 4 and (长长 - 短长) <= 1 and 比率 >= (长长 - 1) / float(长长) - 0.02:
        return True
    return False


def 生成账号槽键(名称: str) -> str:
    规 = _规范玩家名(名称)
    摘要 = hashlib.sha1(规.encode("utf-8")).hexdigest()[:10]
    return f"acc_{摘要}"


def _空索引() -> dict[str, Any]:
    return {
        "版本": 1,
        "当前槽键": "default",
        "槽位表": {},
    }


def 读取索引(基础根: str | Path | None = None) -> dict[str, Any]:
    路径 = 索引文件路径(基础根, 创建=False)
    默认 = _空索引()
    if not 路径.exists():
        return 默认
    try:
        数据 = json.loads(路径.read_text(encoding="utf-8"))
        if isinstance(数据, dict):
            数据.setdefault("版本", 1)
            数据.setdefault("当前槽键", "default")
            if not isinstance(数据.get("槽位表"), dict):
                数据["槽位表"] = {}
            return 数据
    except Exception:
        记录当前异常()
    return 默认


def 保存索引(索引: dict[str, Any], 基础根: str | Path | None = None) -> None:
    try:
        with _锁:
            路径 = 索引文件路径(基础根, 创建=True)
            临时 = 路径.with_suffix(".tmp")
            临时.write_text(json.dumps(索引, ensure_ascii=False, indent=2), encoding="utf-8")
            临时.replace(路径)
    except Exception:
        记录当前异常()


def 当前激活槽键(基础根: str | Path | None = None) -> str:
    global _当前内存槽键
    with _锁:
        if 基础根 is None and _当前内存槽键:
            return _当前内存槽键
        索引 = 读取索引(基础根)
        槽键 = str(索引.get("当前槽键") or "default").strip() or "default"
        if 基础根 is None:
            _当前内存槽键 = 槽键
        return 槽键


def 槽位数据目录(槽键: str, 基础根: str | Path | None = None, *, 创建: bool = True) -> Path:
    基准 = 基础数据根目录(基础根, 创建=创建)
    键 = str(槽键 or "default").strip() or "default"
    if 键 == "default":
        return 基准
    目录 = 基准 / "账号分档" / 键
    if 创建:
        目录.mkdir(parents=True, exist_ok=True)
    return 目录


def 当前账号数据目录(基础根: str | Path | None = None, *, 创建: bool = True) -> Path:
    """返回当前激活游戏账号的专属数据目录（default 直接返回原根目录，零破坏兼容）。"""
    槽键 = 当前激活槽键(基础根)
    return 槽位数据目录(槽键, 基础根=基础根, 创建=创建)


def 当前账号档案目录(基础根: str | Path | None = None, *, 创建: bool = False) -> Path:
    """返回当前激活游戏账号的 JSON 村庄档案目录（``数据集/账号档案``）。"""
    槽键 = 当前激活槽键(基础根)
    if 槽键 == "default" and 基础根 is None:
        路径 = 运行路径.解析数据子路径("数据集", "账号档案")
    else:
        路径 = 槽位数据目录(槽键, 基础根=基础根, 创建=创建) / "数据集" / "账号档案"
    if 创建:
        路径.mkdir(parents=True, exist_ok=True)
    return 路径


def 当前账号信息(基础根: str | Path | None = None) -> dict[str, Any]:
    索引 = 读取索引(基础根)
    槽键 = str(索引.get("当前槽键") or "default")
    槽表 = 索引.get("槽位表") or {}
    项 = 槽表.get(槽键) if isinstance(槽表, dict) else None
    显示名 = str((项 or {}).get("显示名") or ("默认档案" if 槽键 == "default" else 槽键))
    return {
        "槽键": 槽键,
        "显示名": 显示名,
        "标签": str((项 or {}).get("标签") or ""),
        "大本营": int((项 or {}).get("大本营") or 0),
        "槽位总数": max(1, len(槽表)),
    }


def 列出全部账号槽(基础根: str | Path | None = None) -> list[dict[str, Any]]:
    索引 = 读取索引(基础根)
    当前 = str(索引.get("当前槽键") or "default")
    槽表 = 索引.get("槽位表") or {}
    结果: list[dict[str, Any]] = []
    for 键, 项 in 槽表.items():
        if not isinstance(项, dict):
            continue
        结果.append({
            "槽键": 键,
            "显示名": str(项.get("显示名") or 键),
            "标签": str(项.get("标签") or ""),
            "大本营": int(项.get("大本营") or 0),
            "当前": 键 == 当前,
            "更新时间": float(项.get("更新时间") or 0.0),
        })
    结果.sort(key=lambda x: (not x["当前"], -x["更新时间"]))
    return 结果


def 识别主世界主页玩家名(图像: np.ndarray | None, ocr引擎: Any = None) -> str | None:
    """从 800×600 主世界主页左上角提取玩家名（只读第一行，避开下方部落名与界面噪声词）。"""
    if 图像 is None or not hasattr(图像, "shape") or 图像.ndim < 2:
        return None
    if 图像.shape[0] < 300 or 图像.shape[1] < 400:
        return None
    try:
        图 = cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA)
        x1, y1, x2, y2 = 主世界玩家名区域
        裁剪 = 图[y1:y2, x1:x2]
        放大 = cv2.resize(裁剪, None, fx=3.0, fy=3.0, interpolation=cv2.INTER_CUBIC)
        if ocr引擎 is None:
            from 模块.检测.OCR识别器 import 安全OCR引擎
            ocr引擎 = 安全OCR引擎()
        返回 = ocr引擎(放大)
        项们 = 返回[0] if isinstance(返回, tuple) else 返回
        候选: list[tuple[float, float, str]] = []
        for 项 in 项们 or []:
            try:
                框, 文本, 置信度 = 项[0], str(项[1] or "").strip(), float(项[2])
            except (TypeError, ValueError, IndexError):
                continue
            if 置信度 < 0.72:
                continue
            ys = [y1 + float(p[1]) / 3.0 for p in 框]
            cy = (min(ys) + max(ys)) / 2.0
            if not (44.0 <= cy <= 69.0):
                continue
            清理 = re.sub(r"\s+", " ", 文本).strip()
            纯字 = re.sub(r"[\W_]+", "", 清理)
            if len(纯字) < 2 or 纯字.isdigit():
                continue
            if _界面噪声词.search(清理):
                continue
            # 优先靠上且高置信度的主玩家名行
            候选.append((置信度, -cy, 清理[:24]))
        if not 候选:
            return None
        候选.sort(reverse=True)
        return 候选[0][2]
    except Exception:
        记录当前异常()
        return None


def _原名对得上(项: dict[str, Any] | None, 名称: str) -> bool:
    """跟这个槽以前读到过的名字一字不差（不算「差不多像」）。"""
    if not isinstance(项, dict):
        return False
    规 = _规范玩家名(名称)
    return bool(规) and 规 in {_规范玩家名(项.get("显示名"))} | {_规范玩家名(x) for x in (项.get("规范名们") or [])}


def _没坐实(项: dict[str, Any] | None) -> bool:
    """这个槽建起来以后还没认到过几次，可能是认错字建的。老版本建的槽没有这个数，当作坐实了。"""
    return isinstance(项, dict) and "见过次数" in 项 and int(项.get("见过次数") or 0) < 坐实要见几次


def _匹配已有槽键(索引: dict[str, Any], 名称: str) -> str | None:
    槽表 = 索引.get("槽位表") or {}
    for 键, 项 in 槽表.items():
        if _原名对得上(项, 名称):
            return str(键)
    for 键, 项 in 槽表.items():
        if not isinstance(项, dict):
            continue
        候选名们 = [str(项.get("显示名") or "")] + [str(x) for x in (项.get("规范名们") or [])]
        for 旧名 in 候选名们:
            if 旧名 and _名称相似(名称, 旧名):
                return str(键)
    return None


def _保存数据库槽快照(槽键: str, 数据库: Any, 设置: Any = None, *, 基础根: str | Path | None = None) -> None:
    if 数据库 is None:
        return
    try:
        快照: dict[str, Any] = {"更新时间": time.time(), "状态": {}, "设置": {}}
        获取状态 = getattr(数据库, "获取最新完整状态", None)
        if callable(获取状态):
            完整 = 获取状态()
            状态数据 = getattr(完整, "状态数据", None) or {}
            if isinstance(状态数据, dict):
                for 键 in 按账号隔离的状态键:
                    if 键 in 状态数据:
                        快照["状态"][键] = 状态数据[键]
        当前设置 = 设置
        if 当前设置 is None and callable(getattr(数据库, "获取设置", None)):
            当前设置 = 数据库.获取设置()
        if 当前设置 is not None:
            for 字段 in 按账号隔离的设置字段:
                if hasattr(当前设置, 字段):
                    快照["设置"][字段] = getattr(当前设置, 字段)
        路径 = 槽位数据目录(槽键, 基础根=基础根, 创建=True) / "运行状态快照.json"
        临时 = 路径.with_suffix(".tmp")
        临时.write_text(json.dumps(快照, ensure_ascii=False, indent=2), encoding="utf-8")
        临时.replace(路径)
    except Exception:
        记录当前异常()


def _恢复或重置数据库槽快照(槽键: str, 数据库: Any, 设置: Any = None, *, 基础根: str | Path | None = None) -> bool:
    """从新账号槽恢复数据库运行态快照；若为全新账号槽则清空旧号残留状态。返回是否恢复自已有快照。"""
    if 数据库 is None:
        return False
    路径 = 槽位数据目录(槽键, 基础根=基础根, 创建=True) / "运行状态快照.json"
    快照: dict[str, Any] | None = None
    if 路径.exists():
        try:
            读 = json.loads(路径.read_text(encoding="utf-8"))
            if isinstance(读, dict):
                快照 = 读
        except Exception:
            快照 = None

    更新状态 = getattr(数据库, "更新状态", None)
    if callable(更新状态):
        状态表 = (快照 or {}).get("状态") if isinstance(快照, dict) else {}
        if not isinstance(状态表, dict):
            状态表 = {}
        for 键 in 按账号隔离的状态键:
            if 键 in 状态表:
                更新状态(键, 状态表[键])
            elif 键 == "城墙最低价格":
                更新状态(键, None)
            elif 键 == "主世界大本营等级":
                更新状态(键, 0)
            else:
                更新状态(键, {})

    设置表 = (快照 or {}).get("设置") if isinstance(快照, dict) else {}
    if not isinstance(设置表, dict):
        设置表 = {}
    新金 = int(设置表.get("刷墙起始金币", _默认刷墙起始) or _默认刷墙起始)
    新水 = int(设置表.get("刷墙起始圣水", _默认刷墙起始) or _默认刷墙起始)
    try:
        db设置 = 数据库.获取设置() if callable(getattr(数据库, "获取设置", None)) else None
        if db设置 is not None and callable(getattr(数据库, "保存设置", None)):
            db设置.刷墙起始金币 = 新金
            db设置.刷墙起始圣水 = 新水
            数据库.保存设置(db设置, 仅字段=("刷墙起始金币", "刷墙起始圣水"))
        if 设置 is not None:
            设置.刷墙起始金币 = 新金
            设置.刷墙起始圣水 = 新水
    except Exception:
        记录当前异常()
    return 快照 is not None


def _刷新下游模块缓存(*, 上下文: Any = None, 基础根: str | Path | None = None) -> None:
    try:
        from 模块 import AI经验库, 本地模型助手
        AI经验库.重置预灌注缓存()
        本地模型助手.重置运行状态()
        # 仅在正常目录（非传入临时基础根的纯单测）自动确保新槽预灌注
        if 基础根 is None:
            AI经验库.确保已预灌注基础经验()
    except Exception:
        记录当前异常()
    if 上下文 is not None:
        for 属性 in ("_上次资源栏直读时间", "_最近存在合法消耗", "_本次名称档案", "最近接管计划", "_托管巡检根目录"):
            try:
                if hasattr(上下文, 属性):
                    setattr(上下文, 属性, False if 属性 == "_最近存在合法消耗" else (0.0 if 属性 == "_上次资源栏直读时间" else None))
            except Exception:
                pass


def 绑定当前账号标签(标签: str, 大本营: int = 0, *, 基础根: str | Path | None = None) -> None:
    """导出/导入村庄 JSON 档案后，把玩家 #标签 与大本营等级记入当前激活槽位元数据。"""
    标 = str(标签 or "").strip()
    if not 标:
        return
    with _锁:
        索引 = 读取索引(基础根)
        槽键 = str(索引.get("当前槽键") or "default")
        槽表 = 索引.setdefault("槽位表", {})
        项 = 槽表.setdefault(槽键, {"显示名": "默认档案" if 槽键 == "default" else 槽键, "规范名们": [], "使用原有根目录": 槽键 == "default"})
        项["标签"] = 标
        if 大本营 > 0:
            项["大本营"] = int(大本营)
        项["更新时间"] = time.time()
        保存索引(索引, 基础根)


def 切换或绑定账号(
    玩家名: str,
    *,
    数据库: Any = None,
    设置: Any = None,
    上下文: Any = None,
    强制单帧: bool = False,
    基础根: str | Path | None = None,
    现在: float | None = None,
) -> dict[str, Any]:
    """根据识别到的主页玩家名自动绑定或切换隔离账号槽（不同账号要隔开看到几次才切，见文件开头）。"""
    global _当前内存槽键, _待复核候选
    显示名 = str(玩家名 or "").strip()[:24]
    规范名 = _规范玩家名(显示名)
    if len(规范名) < 2:
        return {"切换": False, "原因": "玩家名无效"}
    现在 = time.time() if 现在 is None else float(现在)

    with _锁:
        索引 = 读取索引(基础根)
        当前键 = str(索引.get("当前槽键") or "default")
        槽表 = 索引.setdefault("槽位表", {})

        # 1) 机器首次识别到游戏账号：原地绑定到 default 槽，老账号零迁移
        if not 槽表:
            槽表["default"] = {
                "显示名": 显示名,
                "规范名们": [规范名],
                "使用原有根目录": True,
                "更新时间": 现在,
                "见过次数": 1,
            }
            索引["当前槽键"] = "default"
            保存索引(索引, 基础根)
            if 基础根 is None:
                _当前内存槽键 = "default"
            _待复核候选 = dict(_空候选)
            return {"切换": False, "首次绑定": True, "槽键": "default", "显示名": 显示名}

        目标键 = _匹配已有槽键(索引, 显示名)
        # 2) 与当前激活槽一致：刷新活跃时间并清掉待复核状态
        if 目标键 == 当前键:
            项 = 槽表[当前键]
            名表 = list(项.get("规范名们") or [])
            if 规范名 not in 名表:
                名表.append(规范名)
                项["规范名们"] = 名表[-6:]
            if _没坐实(项) and 现在 - float(项.get("更新时间") or 0.0) >= 两次最少隔秒:
                项["见过次数"] = int(项.get("见过次数") or 0) + 1
            项["更新时间"] = 现在
            保存索引(索引, 基础根)
            if 基础根 is None:
                _当前内存槽键 = 当前键
            _待复核候选 = dict(_空候选)
            return {"切换": False, "槽键": 当前键, "显示名": str(项.get("显示名") or 显示名)}

        # 3) 检测到不同账号：隔开看到几次才信，防动画、弹窗盖住名字时认错
        当前项 = 槽表.get(当前键)
        目标项 = 槽表.get(目标键) if 目标键 else None
        是老账号 = 目标项 is not None and not _没坐实(目标项)
        认回老账号 = 是老账号 and _没坐实(当前项) and _原名对得上(目标项, 显示名)
        if not 强制单帧 and not 认回老账号:
            上次名 = str(_待复核候选.get("规范名") or "")
            上次时 = float(_待复核候选.get("时间") or 0.0)
            待 = {"切换": False, "待复核": True, "槽键": 当前键, "候选名": 显示名}
            if not (上次名 and 0.0 <= 现在 - 上次时 <= 复核有效秒 and _名称相似(规范名, 上次名)):
                _待复核候选 = {"规范名": 规范名, "显示名": 显示名, "首次": 现在, "时间": 现在, "次数": 1}
                return 待
            if 现在 - 上次时 < 两次最少隔秒:
                return {**待, "同一刻": True}
            _待复核候选["次数"] = int(_待复核候选.get("次数") or 1) + 1
            _待复核候选["时间"] = 现在
            跨度 = 现在 - float(_待复核候选.get("首次") or 现在)
            够了 = (
                _待复核候选["次数"] >= 老账号要看几次
                if 是老账号
                else _待复核候选["次数"] >= 新账号要看几次 and 跨度 >= 新账号最短跨度秒
            )
            if not 够了:
                return 待

        # 第一次绑定就认错了字：只有这一个槽、又没坐实，改名就好，不另开一份空档案
        if 目标键 is None and 当前键 == "default" and len(槽表) == 1 and _没坐实(当前项):
            当前项.update({"显示名": 显示名, "规范名们": [规范名], "更新时间": 现在, "见过次数": 新账号要看几次})
            保存索引(索引, 基础根)
            _待复核候选 = dict(_空候选)
            return {"切换": False, "改名": True, "槽键": "default", "显示名": 显示名}

        # 4) 正式切换：保存旧槽 DB 快照 -> 切换槽位 -> 恢复/重置新槽 DB 快照 -> 清内存缓存
        _保存数据库槽快照(当前键, 数据库, 设置, 基础根=基础根)
        是新槽 = 目标键 is None
        if 目标键 is None:
            目标键 = 生成账号槽键(显示名)
            槽表[目标键] = {
                "显示名": 显示名,
                "规范名们": [规范名],
                "使用原有根目录": False,
                "更新时间": 现在,
                "见过次数": 1,
            }
        else:
            槽表[目标键]["更新时间"] = 现在
        索引["当前槽键"] = 目标键
        if 认回老账号 and not str((当前项 or {}).get("标签") or ""):
            # 认错字建出来的空槽不留在账号清单里；目录留着，万一真是新账号，再认到时原样接回来
            槽表.pop(当前键, None)
        保存索引(索引, 基础根)
        if 基础根 is None:
            _当前内存槽键 = 目标键
        _待复核候选 = dict(_空候选)

        已恢复快照 = _恢复或重置数据库槽快照(目标键, 数据库, 设置, 基础根=基础根)
        _刷新下游模块缓存(上下文=上下文, 基础根=基础根)
        新显示名 = str(槽表[目标键].get("显示名") or 显示名)
        return {
            "切换": True,
            "旧槽键": 当前键,
            "槽键": 目标键,
            "显示名": 新显示名,
            "是新账号": 是新槽,
            "已恢复快照": 已恢复快照,
        }


def 手动切换账号槽(
    目标槽键: str,
    *,
    数据库: Any = None,
    设置: Any = None,
    上下文: Any = None,
    基础根: str | Path | None = None,
) -> dict[str, Any]:
    global _当前内存槽键, _待复核候选
    with _锁:
        索引 = 读取索引(基础根)
        槽表 = 索引.get("槽位表") or {}
        if 目标槽键 not in 槽表 and 目标槽键 != "default":
            return {"切换": False, "原因": f"不存在账号槽：{目标槽键}"}
        当前键 = str(索引.get("当前槽键") or "default")
        if 目标槽键 == 当前键:
            return {"切换": False, "槽键": 当前键, "显示名": str((槽表.get(当前键) or {}).get("显示名") or "默认档案")}
        _保存数据库槽快照(当前键, 数据库, 设置, 基础根=基础根)
        索引["当前槽键"] = 目标槽键
        if 目标槽键 in 槽表:
            槽表[目标槽键]["更新时间"] = time.time()
        保存索引(索引, 基础根)
        if 基础根 is None:
            _当前内存槽键 = 目标槽键
        _待复核候选 = dict(_空候选)
        已恢复 = _恢复或重置数据库槽快照(目标槽键, 数据库, 设置, 基础根=基础根)
        _刷新下游模块缓存(上下文=上下文, 基础根=基础根)
        return {
            "切换": True,
            "旧槽键": 当前键,
            "槽键": 目标槽键,
            "显示名": str((槽表.get(目标槽键) or {}).get("显示名") or 目标槽键),
            "已恢复快照": 已恢复,
        }


def 检测并自动切换主页账号(
    上下文: Any,
    图像: np.ndarray | None = None,
    *,
    强制单帧: bool = False,
) -> dict[str, Any]:
    """在已确认的主世界主页截图上检测玩家名并自动切换独立账号档案槽。"""
    if 上下文 is None:
        return {"切换": False, "原因": "无上下文"}
    try:
        图 = 图像
        if 图 is None:
            op = getattr(上下文, "op", None)
            取图 = getattr(op, "获取屏幕图像cv", None) if op is not None else None
            if callable(取图):
                图 = 取图()
            else:
                截 = getattr(上下文, "截图", None)
                if callable(截):
                    图 = 截()
                elif getattr(上下文, "屏幕", None) is not None and callable(getattr(上下文.屏幕, "获取屏幕截图", None)):
                    图 = 上下文.屏幕.获取屏幕截图()
        if 图 is None:
            return {"切换": False, "原因": "无截图"}
        取ocr = getattr(上下文, "获取OCR引擎", None)
        ocr引擎 = 取ocr() if callable(取ocr) else None
        玩家名 = 识别主世界主页玩家名(图, ocr引擎=ocr引擎)
        if not 玩家名:
            return {"切换": False, "原因": "未读到有效主页玩家名"}
        结果 = 切换或绑定账号(
            玩家名,
            数据库=getattr(上下文, "数据库", None),
            设置=getattr(上下文, "设置", None),
            上下文=上下文,
            强制单帧=强制单帧,
        )
        置状态 = getattr(上下文, "置脚本状态", None)
        if callable(置状态):
            if 结果.get("首次绑定"):
                置状态(f"[账号隔离] 已绑定当前主账号档案「{结果['显示名']}」（原有历史数据原地保留）")
            elif 结果.get("改名"):
                置状态(f"[账号隔离] 账号名改认成「{结果['显示名']}」（之前那次认错了字，数据不动）")
            elif 结果.get("待复核"):
                if not 结果.get("同一刻"):
                    置状态(f"[账号隔离] 左上角的名字读成「{结果['候选名']}」，多看几次都是才换账号，先照原来的账号跑")
            elif 结果.get("切换"):
                性质 = "新账号" if 结果.get("是新账号") else "已有账号"
                动作 = "已恢复独立快照" if 结果.get("已恢复快照") else "已初始化干净档案并重校储罐/墙价"
                置状态(
                    f"[账号切换] 识别到{性质}「{结果['显示名']}」（槽位 {结果['槽键']}），"
                    f"已自动隔离账本/玩家数据/AI经验库，{动作}"
                )
        return 结果
    except Exception:
        记录当前异常()
        return {"切换": False, "原因": "检测异常"}
