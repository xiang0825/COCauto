"""打法写成 ``资源/打法/*.json``：只能填规定的参数和选项，不能写代码；写错的文件直接不用。"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from 模块.学习.评估 import 现在的打法

允许参数 = {
    "选边": ("资源侧", "大本营近侧"),
    "闪电顺序": ("进攻侧最近", "去大本营路上"),
}
默认参数 = {"选边": "资源侧", "闪电顺序": "进攻侧最近"}
打法目录 = Path(__file__).resolve().parents[2] / "资源" / "打法"


def 校验(内容) -> dict:
    """返回整理好的打法；不合规定就抛 ValueError。"""
    if not isinstance(内容, dict) or not isinstance(内容.get("名称"), str) or not 内容["名称"].strip():
        raise ValueError("打法要有名称")
    参数 = 内容.get("参数") or {}
    if not isinstance(参数, dict):
        raise ValueError("参数格式不对")
    for 名, 值 in 参数.items():
        if 名 not in 允许参数 or 值 not in 允许参数[名]:
            raise ValueError(f"不认识的参数：{名}={值}")
    return {"名称": 内容["名称"].strip(), "说明": str(内容.get("说明") or ""),
            "启用": 内容.get("启用") is True, "参数": {**默认参数, **参数}}


@lru_cache(maxsize=4)
def 读取(目录: str = str(打法目录)) -> dict[str, dict]:
    """名称 → 打法，只含启用的；「现在的打法」永远在，排第一。"""
    结果 = {现在的打法: {"名称": 现在的打法, "说明": "", "启用": True, "参数": dict(默认参数)}}
    for 文件 in sorted(Path(目录).glob("*.json")):
        try:
            打法 = 校验(json.loads(文件.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
        if 打法["名称"] == 现在的打法:
            结果[现在的打法]["说明"] = 打法["说明"]      # 基准的做法不许改，不然没得比
        elif 打法["启用"]:
            结果[打法["名称"]] = 打法
    return 结果
