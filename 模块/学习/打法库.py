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
    结果 = {"名称": 内容["名称"].strip(), "说明": str(内容.get("说明") or ""),
            "启用": 内容.get("启用") is True, "参数": {**默认参数, **参数}}
    if 内容.get("基准") is True:
        结果["基准"] = True
    return 结果


def 当前基准(打法们: dict[str, dict]) -> str:
    """返回当前用于对比的基准打法名；未指定或冲突时一律回退到「现在的打法」。"""
    标了的 = [名 for 名, 项 in 打法们.items() if 项.get("基准") is True]
    if len(标了的) == 1:
        return 标了的[0]
    if 现在的打法 in 打法们:
        return 现在的打法
    return next(iter(打法们), 现在的打法)


@lru_cache(maxsize=4)
def 读取(目录: str = str(打法目录)) -> dict[str, dict]:
    """名称 → 打法，只含启用的；基准永远排第一。

    默认「现在的打法」是唯一基准（参数固定为默认参数，防误改）。当某份启用的
    新打法文件单独标记 ``"基准": true`` 时，它成为新基准排在第一位；若同时把
    ``现在的打法.json`` 设为 ``"启用": false``，旧基准退出本轮比较。
    多份文件同时标 ``"基准": true`` 视为配置冲突，安全回退到「现在的打法」。
    """
    基准项 = {"名称": 现在的打法, "说明": "", "启用": True, "参数": dict(默认参数)}
    旧基准关闭 = False
    其余: dict[str, dict] = {}
    for 文件 in sorted(Path(目录).glob("*.json")):
        try:
            打法 = 校验(json.loads(文件.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
        if 打法["名称"] == 现在的打法:
            基准项["说明"] = 打法["说明"]      # 旧基准的做法不许改，不然历史记录会混
            旧基准关闭 = not 打法["启用"]
        elif 打法["启用"]:
            其余[打法["名称"]] = 打法
    标了基准 = [名 for 名, 项 in 其余.items() if 项.get("基准") is True]
    if len(标了基准) == 1:
        新基准 = 标了基准[0]
        结果 = {新基准: 其余[新基准]}
        if not 旧基准关闭:
            结果[现在的打法] = 基准项
        for 名, 项 in 其余.items():
            if 名 != 新基准:
                结果[名] = 项
        return 结果
    # 没标基准或标了多个冲突：清除歧义标记，保底以「现在的打法」排第一。
    结果 = {现在的打法: 基准项}
    for 名, 项 in 其余.items():
        结果[名] = {键: 值 for 键, 值 in 项.items() if 键 != "基准"}
    return 结果
