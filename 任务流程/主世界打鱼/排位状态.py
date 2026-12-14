"""经过进攻模式页时顺手读排位战状态；只读、只提醒，绝不点报名或进攻。

2026-12-12 实机只见过“未开放”（灰色“立即报名！” + “离开始还有 1天15小时”）。开放报名、
可进攻、已打完的画面还没见过，所以第一次遇到没见过的文字时把截图留下来，用来写后面的流程。
"""
from __future__ import annotations

import re
import time

from 任务流程.日常 import 日常公共

任务键 = "ranked_state"
排位卡区域 = (240, 60, 460, 540)
最短间隔秒 = 1800.0
最多留图 = 20


_联赛正则 = re.compile(
    r"((?:传奇|雷龙|飞龙|泰坦|皮卡|戈仑|女巫|瓦基丽|冠军|大师|水晶|黄金|白银|青铜)"
    r"(?:联赛)?\s*(?:\d{1,2}|[ⅠⅡⅢIVX]{1,3})?)"
)
_场次比例正则 = re.compile(r"(?<!\d)(\d{1,2})\s*/\s*(\d{1,2})(?!\d)")
_剩余场次正则 = re.compile(r"(?:剩余|还可打|可用)\s*(\d{1,2})\s*(?:场|次)")


def 解析时长秒(文本: str) -> int | None:
    总 = 0
    for 数, 单位 in re.findall(r"(\d+)(天|小时|分|秒)", 文本):
        总 += int(数) * {"天": 86400, "小时": 3600, "分": 60, "秒": 1}[单位]
    return 总 or None


def 解析联赛(文本: str) -> str:
    命中 = _联赛正则.search(文本)
    return re.sub(r"\s+", "", 命中.group(1)) if 命中 else ""


def 解析场次(文本: str) -> tuple[int | None, int | None]:
    """从排位卡文字里提取 (剩余/当前场次, 总场次)；认不出返回 (None, None)。"""
    比例 = _场次比例正则.search(文本)
    if 比例:
        前, 总 = int(比例.group(1)), int(比例.group(2))
        if 1 <= 总 <= 40 and 0 <= 前 <= 总:
            return 前, 总
    单数 = _剩余场次正则.search(文本)
    if 单数:
        剩 = int(单数.group(1))
        if 0 <= 剩 <= 40:
            return 剩, None
    return None, None


def 解析(文字们) -> dict | None:
    """OCR 文字 → {状态, 剩余秒, 联赛, 场次, 总场次, 原文}；不是排位卡返回 None。"""
    文本 = [文 for 文, _ in 文字们]
    全 = "".join(文本)
    if "排位" not in 全:
        return None
    剩余 = 解析时长秒(全)
    分行 = " ".join(文本)
    联赛 = 解析联赛(分行)
    场次, 总场次 = 解析场次(分行)
    if any(词 in 全 for 词 in ("离开始", "距开始", "开始还有")):
        状态 = "未开放"
    elif "报名" in 全 or "参加锦标赛" in 全:
        状态 = "可报名"
    elif any(词 in 全 for 词 in ("进攻", "攻击", "战斗")) and "排位战斗" not in 全:
        状态 = "可进攻"
    else:
        状态 = "没见过"
    return {
        "状态": 状态, "剩余秒": 剩余, "联赛": 联赛,
        "场次": 场次, "总场次": 总场次, "原文": 文本,
    }


def _外形(原文: list[str]) -> str:
    """去掉数字，只看文字结构是否见过。"""
    return "|".join(re.sub(r"\d+", "#", 文) for 文 in 原文)


def _留图(上下文, 图像) -> None:
    import cv2

    from 工具包.运行路径 import 打包版数据根目录

    根 = 打包版数据根目录()
    if 根 is None:
        return
    目录 = 根 / "数据集" / "功能页面" / "排位"
    目录.mkdir(parents=True, exist_ok=True)
    if sum(1 for _ in 目录.glob("*.png")) >= 最多留图:
        return
    原图 = getattr(getattr(上下文, "op", None), "_原始截图缓存", None)
    成功, 数据 = cv2.imencode(".png", 原图 if 原图 is not None else 图像)
    if 成功:
        (目录 / f"{time.strftime('%Y%m%d_%H%M%S')}.png").write_bytes(数据.tobytes())


def 顺手读取(上下文) -> dict | None:
    """每半小时最多读一次；状态变化才写日志。任何失败都不影响进攻。"""
    if not callable(getattr(上下文, "获取OCR引擎", None)) or getattr(上下文, "数据库", None) is None:
        return None
    现在 = time.monotonic()
    if 现在 < float(getattr(上下文, "_排位下次读取", 0.0) or 0.0):
        return None
    try:
        上下文._排位下次读取 = 现在 + 最短间隔秒
        from 任务流程.日常.战斗糕点 import _截图, _读文字

        图像 = _截图(上下文)
        结果 = 解析(_读文字(上下文, 图像, 排位卡区域))
        if 结果 is None:
            return None
        旧 = 日常公共.读取任务记录(上下文.数据库, 任务键)
        见过 = list(旧.get("见过") or [])
        外形 = _外形(结果["原文"])
        if 外形 not in 见过 and len(见过) < 40:
            见过.append(外形)
            _留图(上下文, 图像)
        if 结果["状态"] != 旧.get("状态"):
            说明 = {
                "未开放": "排位战还没开放", "可报名": "排位战可以报名了（程序不会自动报名）",
                "可进攻": "排位战可以进攻了（程序目前不会打排位）",
            }.get(结果["状态"], "排位战页面变了样子，已留下截图")
            剩余 = 结果["剩余秒"]
            补充 = []
            if 结果["联赛"]:
                补充.append(结果["联赛"])
            if 结果["场次"] is not None:
                补充.append(f"{结果['场次']}/{结果['总场次']} 场" if 结果["总场次"] else f"剩余 {结果['场次']} 场")
            if 剩余:
                补充.append(f"剩余约 {剩余 // 86400} 天 {剩余 % 86400 // 3600} 小时")
            上下文.置脚本状态(说明 + ("，" + "，".join(补充) if 补充 else ""))
        日常公共.写入任务记录(上下文.数据库, 任务键, {
            "状态": 结果["状态"], "截止": time.time() + 结果["剩余秒"] if 结果["剩余秒"] else 0,
            "联赛": 结果["联赛"], "场次": 结果["场次"], "总场次": 结果["总场次"],
            "时间": time.time(), "见过": 见过,
        })
        return 结果
    except Exception:
        return None
