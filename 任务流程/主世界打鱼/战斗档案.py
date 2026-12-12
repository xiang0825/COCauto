"""每场主世界战斗留一行长期档案，改打法前先用数据验证。

「战斗学习」只留最近 20 场，不够判断打法好坏。2026-12-12 用 53 场回放发现：
“从离大本营近的一侧进攻”和星数没有关系，“从下边进攻胜率高”换一批 115 场也不
成立——两个想法都差点凭感觉改进去。这里把对手布局和结果一起存下来。

战斗结束后才计算，不占进攻时间；只记录，不参与任何决策；失败不影响回营。
"""
from __future__ import annotations

import json
import math
import os
import time
from pathlib import Path

import numpy as np

from 工具包.运行路径 import 打包版数据根目录

文件名 = "战斗档案.jsonl"
截图目录名 = "对手基地"
最多截图数 = 300
进攻侧防空距离 = 190


def 档案目录() -> Path | None:
    """正式版写用户数据目录；源码运行默认不写，实测时用环境变量指定。"""
    指定 = os.environ.get("COC_BATTLE_ARCHIVE_DIR")
    if 指定:
        return Path(指定)
    根 = 打包版数据根目录()
    return 根 / "数据集" / "战斗档案" if 根 is not None else None


def 到边距离(点, 边) -> float:
    一, 二 = 边
    长 = math.hypot(二.x - 一.x, 二.y - 一.y)
    return abs((二.x - 一.x) * (一.y - 点[1]) - (一.x - 点[0]) * (二.y - 一.y)) / max(1.0, 长)


def 分析布局(图像, 图片库, 方向: str, 边表: dict, 顶点) -> dict:
    """大本营和防空的位置，以及它们离进攻侧多远（像素）。"""
    from 模块.检测.大本营识别 import 查找大本营
    from 模块.检测.防空识别 import 查找防空火箭

    多边形 = [(点.x, 点.y) for 点 in 顶点]
    大本营 = 查找大本营(图像, Path(图片库) / "大本营", 多边形)
    防空 = [(x, y) for x, y, _ in 查找防空火箭(图像, Path(图片库) / "防空火箭", 多边形)]
    结果 = {
        "大本营": list(大本营[:2]) if 大本营 else None,
        "防空": [list(点) for 点 in 防空],
        "防空数": len(防空),
    }
    if 方向 in 边表:
        结果["进攻侧防空数"] = sum(到边距离(点, 边表[方向]) < 进攻侧防空距离 for 点 in 防空)
        if 大本营:
            各边 = {名: round(到边距离(大本营, 边)) for 名, 边 in 边表.items()}
            结果["进攻侧到大本营"] = 各边[方向]
            结果["比最近侧远"] = 各边[方向] - min(各边.values())
    return 结果


def _保存截图(目录: Path, 时间: int, 图像) -> None:
    import cv2

    截图目录 = 目录 / 截图目录名
    截图目录.mkdir(parents=True, exist_ok=True)
    成功, 数据 = cv2.imencode(".jpg", 图像, [cv2.IMWRITE_JPEG_QUALITY, 88])
    if 成功:
        (截图目录 / f"{时间}.jpg").write_bytes(数据.tobytes())
    for 旧图 in sorted(截图目录.glob("*.jpg"))[:-最多截图数]:
        旧图.unlink(missing_ok=True)


def 保存(上下文, 学习记录: dict, 图片库=None) -> dict | None:
    """把本场结果和布局追加成一行；没有开战截图或目录时跳过。"""
    图像 = getattr(上下文, "_本场对手基地画面", None)
    上下文._本场对手基地画面 = None      # 每场只写一次，也避免错配到下一场
    目录 = 档案目录()
    if 目录 is None or not isinstance(图像, np.ndarray):
        return None
    try:
        from 任务流程.主世界打鱼.进攻 import 进攻任务

        方向们 = 学习记录.get("实际投放方向") or 学习记录.get("方向") or []
        方向 = str(方向们[0]) if len(方向们) == 1 else ""
        图片库 = 图片库 or Path(__file__).resolve().parents[2] / "img"
        记录 = {
            "时间": int(学习记录.get("时间") or time.time()),
            "结果": 学习记录.get("结果"),
            "星数": 学习记录.get("星数"),
            "摧毁率": 学习记录.get("摧毁率"),
            "阵容": 学习记录.get("阵容"),
            "策略": 学习记录.get("策略"),
            "进攻方向": 方向,
            "部署比例": 学习记录.get("部署比例"),
            "清外围": getattr(上下文, "本场清外围", None),
            "战利品": 学习记录.get("目标战利品"),
            **分析布局(图像, 图片库, 方向, 进攻任务.地图边界边, 进攻任务.地图边界顶点),
        }
        目录.mkdir(parents=True, exist_ok=True)
        with open(目录 / 文件名, "a", encoding="utf-8") as 句柄:
            句柄.write(json.dumps(记录, ensure_ascii=False) + "\n")
        _保存截图(目录, 记录["时间"], 图像)
        return 记录
    except Exception as 异常:
        上下文.置脚本状态(f"战斗档案保存失败，不影响回营：{异常}")
        return None


def 读取(目录: Path | None = None) -> list[dict]:
    目录 = 目录 or 档案目录()
    文件 = Path(目录) / 文件名 if 目录 else None
    if 文件 is None or not 文件.is_file():
        return []
    结果 = []
    for 行 in 文件.read_text(encoding="utf-8").splitlines():
        try:
            结果.append(json.loads(行))
        except ValueError:
            continue      # 断电等造成的半行
    return 结果
