"""只读快照截图，在两种模式下记录页面识别结果及耗时。"""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import inspect
import json
import math
from pathlib import Path
import statistics
import sys
import time

import cv2
import numpy as np

根目录 = Path(__file__).resolve().parents[1]
临时根 = (根目录 / ".tmp").resolve()
图片后缀 = frozenset({".png", ".jpg", ".jpeg", ".bmp", ".webp"})
阶段方法 = ("_系统维护分数", "_断线弹窗分数", "_检测活动弹窗关闭点",
        "_检测圣水车弹窗按钮", "定位建造菜单关闭按钮", "_升级详情弹窗关闭点")


def 默认来源():
    return [根目录 / "tests/fixtures", 根目录 / "tests/回放样本",
            Path.home() / "Library/Application Support/COCauto"]


def _临时路径(路径):
    路径 = Path(路径).resolve()
    if not 路径.is_relative_to(临时根):
        raise ValueError("基准快照和输出必须放在工作区 .tmp 临时目录")
    return 路径


def 快照图片(来源目录们, 输出目录):
    """来源只读；按内容哈希复制，清单只保存来源路径的哈希。"""
    目录 = _临时路径(输出目录)
    图片目录 = _临时路径(目录 / "图片")
    清单 = _临时路径(目录 / "样本.jsonl")
    if 清单.exists():
        raise FileExistsError("快照清单已存在，请使用新的临时目录")
    图片目录.mkdir(parents=True, exist_ok=True)
    有效 = 忽略 = 读取失败 = 0
    已见路径 = set()
    临时清单 = _临时路径(目录 / "样本.jsonl.part")
    with 临时清单.open("x", encoding="utf-8") as 文件:
        for 来源目录 in 来源目录们:
            来源目录 = Path(来源目录)
            if not 来源目录.is_dir():
                continue
            for 路径 in sorted(来源目录.rglob("*")):
                if not 路径.is_file() or 路径.suffix.lower() not in 图片后缀:
                    continue
                try:
                    路径ID = hashlib.sha256(str(路径.resolve()).encode("utf-8")).hexdigest()
                    if 路径ID in 已见路径:
                        continue
                    已见路径.add(路径ID)
                    数据 = 路径.read_bytes()
                    图 = cv2.imdecode(np.frombuffer(数据, dtype=np.uint8), cv2.IMREAD_COLOR)
                    if 图 is None or 图.shape[0] < 240 or 图.shape[1] < 320:
                        忽略 += 1
                        continue
                    内容ID = hashlib.sha256(数据).hexdigest()
                    副本 = _临时路径(图片目录 / 内容ID)
                    if not 副本.exists():
                        副本.write_bytes(数据)
                    文件.write(json.dumps({"路径ID": 路径ID, "内容ID": 内容ID,
                                         "副本": f"图片/{内容ID}"}, ensure_ascii=False) + "\n")
                    有效 += 1
                except (OSError, ValueError, cv2.error):
                    读取失败 += 1
    临时清单.replace(清单)
    return {"清单": 清单, "有效": 有效, "忽略": 忽略, "读取失败": 读取失败}


def _阶段计时(识别器):
    汇总 = defaultdict(lambda: {"次数": 0, "毫秒": 0.0})
    for 名称 in 阶段方法:
        原方法 = getattr(识别器, 名称, None)
        if not callable(原方法):
            continue

        def 包装(*参数, _方法=原方法, _名称=名称, **关键字):
            开始 = time.perf_counter()
            try:
                return _方法(*参数, **关键字)
            finally:
                汇总[_名称]["次数"] += 1
                汇总[_名称]["毫秒"] += (time.perf_counter() - 开始) * 1000

        setattr(识别器, 名称, 包装)
    return 汇总


def 运行识别(清单, 输出, *, 源码目录=None, 进度=None):
    """每个文件和模式均创建新的页面状态机，记录单帧完整结果。"""
    清单, 输出 = _临时路径(清单), _临时路径(输出)
    if 源码目录 is not None:
        源码目录 = Path(源码目录).resolve()
        if not (源码目录 / "模块/检测/页面识别器.py").is_file():
            raise ValueError("源码目录缺少页面识别器")
        已载入 = sys.modules.get("模块.检测.页面识别器")
        if 已载入 is not None and not Path(已载入.__file__).resolve().is_relative_to(源码目录):
            raise RuntimeError("页面识别器已从其他目录载入，请用独立进程运行")
        sys.path.insert(0, str(源码目录))
    elif str(根目录) not in sys.path:
        sys.path.insert(0, str(根目录))
    from 模块.检测.模板匹配器 import 模板匹配引擎
    from 模块.检测.页面识别器 import 页面识别器

    输出.parent.mkdir(parents=True, exist_ok=True)
    汇总路径 = _临时路径(输出.with_name(输出.name + ".summary.json"))
    if 输出.exists() or 汇总路径.exists():
        raise FileExistsError("识别结果已存在，请使用新的临时文件")
    清单哈希 = hashlib.sha256(清单.read_bytes()).hexdigest()
    源码哈希 = hashlib.sha256(Path(inspect.getfile(页面识别器)).read_bytes()).hexdigest()
    项目 = [json.loads(行) for 行 in 清单.read_text(encoding="utf-8").splitlines() if 行.strip()]
    耗时 = []
    阶段汇总 = defaultdict(lambda: {"次数": 0, "毫秒": 0.0})
    模板 = 模板匹配引擎()
    临时结果 = _临时路径(输出.with_name(输出.name + ".part"))
    总开始 = time.perf_counter()
    with 临时结果.open("x", encoding="utf-8") as 文件:
        for 序号, 项 in enumerate(项目, 1):
            图片 = (清单.parent / 项["副本"]).resolve()
            if not 图片.is_relative_to(清单.parent):
                raise ValueError("快照清单包含越界路径")
            数据 = 图片.read_bytes()
            if hashlib.sha256(数据).hexdigest() != 项["内容ID"]:
                raise ValueError("快照内容发生变化")
            图 = cv2.imdecode(np.frombuffer(数据, dtype=np.uint8), cv2.IMREAD_COLOR)
            if 图 is None:
                raise ValueError("快照图片无法解码")
            if 图.shape[:2] != (600, 800):
                图 = cv2.resize(图, (800, 600), interpolation=cv2.INTER_AREA)
            for 战斗中 in (False, True):
                识别器 = 页面识别器(模板)
                阶段 = _阶段计时(识别器)
                开始 = time.perf_counter()
                结果 = 识别器.识别(图.copy(), 战斗中=战斗中)
                毫秒 = (time.perf_counter() - 开始) * 1000
                耗时.append(毫秒)
                阶段数据 = {名: {"次数": 值["次数"], "毫秒": round(值["毫秒"], 4)} for 名, 值 in 阶段.items()}
                for 名, 值 in 阶段.items():
                    阶段汇总[名]["次数"] += 值["次数"]
                    阶段汇总[名]["毫秒"] += 值["毫秒"]
                文件.write(json.dumps({"路径ID": 项["路径ID"], "内容ID": 项["内容ID"], "战斗中": 战斗中,
                                     "页面": 结果.页面, "世界": 结果.世界, "可信度": 结果.可信度,
                                     "依据": list(结果.依据), "耗时毫秒": round(毫秒, 4),
                                     "阶段毫秒": 阶段数据}, ensure_ascii=False) + "\n")
            if 进度 is not None and (序号 % 50 == 0 or 序号 == len(项目)):
                文件.flush()
                进度(序号, len(项目))
    临时结果.replace(输出)
    汇总 = {"图片数": len(项目), "识别数": len(耗时), "清单SHA256": 清单哈希,
          "页面源码SHA256": 源码哈希, "总秒数": round(time.perf_counter() - 总开始, 3),
          "均值毫秒": round(statistics.mean(耗时), 3) if 耗时 else None,
          "中位毫秒": round(statistics.median(耗时), 3) if 耗时 else None,
          "P95毫秒": round(float(np.percentile(耗时, 95)), 3) if 耗时 else None,
          "阶段汇总": {名: {"次数": 值["次数"], "毫秒": round(值["毫秒"], 3)} for 名, 值 in 阶段汇总.items()}}
    with 汇总路径.open("x", encoding="utf-8") as 文件:
        json.dump(汇总, 文件, ensure_ascii=False, indent=2)
    return 汇总


def 比较记录(基准, 候选, 容差=0.001):
    def 索引(记录们):
        结果 = {}
        for 行 in 记录们:
            键 = (行["路径ID"], bool(行["战斗中"]))
            if 键 in 结果:
                raise ValueError("结果中有重复的图片和模式")
            结果[键] = 行
        return 结果

    原, 新 = 索引(基准), 索引(候选)
    差异 = []
    for 键 in sorted(原.keys() | 新.keys()):
        a, b = 原.get(键), 新.get(键)
        if a is None or b is None:
            差异.append({"路径ID": 键[0], "战斗中": 键[1], "原因": "缺少结果"})
            continue
        字段差异 = [k for k in ("内容ID", "页面", "世界", "依据") if a.get(k) != b.get(k)]
        try:
            原分数, 新分数 = float(a["可信度"]), float(b["可信度"])
            if not (math.isfinite(原分数) and math.isfinite(新分数)) or abs(原分数 - 新分数) > 容差 + 1e-12:
                字段差异.append("可信度")
        except (KeyError, TypeError, ValueError):
            字段差异.append("可信度")
        if 字段差异:
            差异.append({"路径ID": 键[0], "战斗中": 键[1], "字段": 字段差异})
    return {"比较数": len(原.keys() & 新.keys()), "差异": 差异}


def main(argv=None):
    解析 = argparse.ArgumentParser(description=__doc__)
    子命令 = 解析.add_subparsers(dest="命令", required=True)
    快照 = 子命令.add_parser("快照")
    快照.add_argument("--来源", action="append", type=Path)
    快照.add_argument("--输出目录", required=True, type=Path)
    运行 = 子命令.add_parser("运行")
    运行.add_argument("--清单", required=True, type=Path)
    运行.add_argument("--输出", required=True, type=Path)
    运行.add_argument("--源码目录", type=Path)
    对照 = 子命令.add_parser("对照")
    对照.add_argument("--基准", required=True, type=Path)
    对照.add_argument("--候选", required=True, type=Path)
    参数 = 解析.parse_args(argv)
    if 参数.命令 == "快照":
        来源 = 参数.来源 or 默认来源()
        结果 = 快照图片(来源, 参数.输出目录)
    elif 参数.命令 == "运行":
        结果 = 运行识别(参数.清单, 参数.输出, 源码目录=参数.源码目录,
                   进度=lambda 当前, 总数: print(f"已识别 {当前}/{总数} 张", flush=True))
    else:
        def 读(路径):
            return [json.loads(行) for 行 in _临时路径(路径).read_text(encoding="utf-8").splitlines() if 行.strip()]
        结果 = 比较记录(读(参数.基准), 读(参数.候选))
    print(json.dumps(结果, ensure_ascii=False, default=str), flush=True)
    if 参数.命令 == "对照" and 结果["差异"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
