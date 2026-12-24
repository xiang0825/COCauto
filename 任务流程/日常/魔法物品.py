"""自动用掉背包里的加速药水（只给新手号；2026-12-18 21:45 实机走通）。

背包（主页右下角）→「魔法物品」→ 点药水 → 窗口右边绿色「使用」→ 确认窗蓝色按钮「1」→ 生效，
背包里这瓶下面出现「59分钟 59」倒计时。

- 研究药水：实验室 1 小时顶 24 小时。研究还剩 23 小时以上才用，不浪费。
- 建筑工人药水：所有工人 1 小时顶 10 小时。工人全忙才用。
- 战宠药水：战宠小屋 1 小时顶 24 小时。战宠还剩 23 小时以上才用（一次升级约 24 小时，一瓶顶一次）。

同一个窗口左边是红色「出售」（把药水换成宝石，收不回来），绝不点。建筑之锤和书各有自己的步骤
（``建筑之锤.py``、``用书.py``）。
"""
from __future__ import annotations

import time
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from 任务流程.日常 import 日常公共
from 任务流程.日常.面板工具 import 截图 as _截图, 是主世界主页 as _是主世界主页, 读文字 as _读文字
from 工具包.商店安全词 import 匹配真钱价格
from 工具包.异常记录 import 记录当前异常

任务键 = "magic_potions"
背包坐标 = (666, 557)
全屏 = (0, 0, 800, 600)
使用按钮区域 = (430, 465, 660, 520)
确认按钮坐标 = (397, 378)
确认按钮区域 = (325, 335, 470, 420)
确认窗关闭坐标 = (564, 182)
图标最低分 = 0.92          # 实机：对的 ≥0.97，别的药水最高 0.84
研究至少还剩秒 = 23 * 3600
生效秒 = 3600
没有药水间隔秒 = 12 * 3600
平时间隔秒 = 2 * 3600
药水表 = {
    "研究药水": {"倍": "24", "确认": "加速研究"},
    "建筑工人药水": {"倍": "10", "确认": "加速建筑工人"},
    "战宠药水": {"倍": "24", "确认": "提升战宠升级"},
}


@lru_cache(maxsize=4)
def _模板(名: str):
    文件 = Path(__file__).resolve().parents[2] / "img" / "魔法物品" / f"{名}.png"
    return cv2.imdecode(np.fromfile(str(文件), np.uint8), cv2.IMREAD_COLOR) if 文件.exists() else None


def _颜色对(块, 模板) -> bool:
    """瓶形都差不多，靠颜色分：瓶心分得开时光钟楼药水（对的 ≤9，它 28），整块分得开灰的 0/5（对的 ≤11，灰的 21）。"""
    差 = np.abs(cv2.cvtColor(块, cv2.COLOR_BGR2LAB).astype(int) - cv2.cvtColor(模板, cv2.COLOR_BGR2LAB))
    差 = 差[:, :, 1:].sum(axis=2)
    return float(差.mean()) <= 16 and float(差[18:40, 10:30].mean()) <= 16


def 找药水(图像, 名: str) -> tuple[int, int] | None:
    """背包里这种药水的位置；没有（或是灰的 0/5）返回 None。"""
    模板 = _模板(名)
    if 模板 is None or getattr(图像, "shape", ())[:2] != (600, 800):
        return None
    高, 宽 = 模板.shape[:2]
    分图 = cv2.matchTemplate(图像[140:470], 模板, cv2.TM_CCOEFF_NORMED)
    while True:
        _, 分, _, (x, y) = cv2.minMaxLoc(分图)
        if 分 < 图标最低分:
            return None
        if _颜色对(图像[y + 140:y + 140 + 高, x:x + 宽], 模板):
            return x + 宽 // 2, y + 140 + 高 // 2
        分图[max(0, y - 20):y + 21, max(0, x - 20):x + 21] = -1.0      # 长得像的别的药水，看下一个


def 生效中(文字们, 点: tuple[int, int]) -> bool:
    """药水下面有「59分钟 59」倒计时。"""
    return any(
        abs(x - 点[0]) <= 48 and 60 <= y - 点[1] <= 110 and ("分" in 文 or "秒" in 文)
        for 文, (x, y) in 文字们
    )


def _危险(文字们) -> bool:
    return any(匹配真钱价格(文, 严格=True) or "宝石" in 文 or "购买" in 文 for 文, _ in 文字们)


def 使用按钮(文字们, 名: str) -> tuple[int, int] | None:
    """确认开的就是 ``名`` 的窗口、写着对的倍数，才返回右边「使用」的位置。"""
    if _危险(文字们) or not any(文 == 名 and y <= 95 and 300 <= x <= 500 for 文, (x, y) in 文字们):
        return None
    说明 = "".join(文 for 文, (_, y) in 文字们 if 340 <= y <= 410)
    if f"{药水表[名]['倍']}倍" not in 说明 or "1小时" not in 说明:
        return None
    左, 上, 右, 下 = 使用按钮区域
    区内 = [(文, 点) for 文, 点 in 文字们 if 左 <= 点[0] <= 右 and 上 <= 点[1] <= 下]
    return (int(区内[0][1][0]), int(区内[0][1][1])) if len(区内) == 1 and 区内[0][0] == "使用" else None


def 确认窗可点(图像, 文字们, 名: str) -> bool:
    """标题对得上、按钮是蓝色（花道具）而不是绿色（花宝石）。"""
    if _危险(文字们) or not any(
        文.startswith(药水表[名]["确认"]) and 165 <= y <= 205 for 文, (_, y) in 文字们
    ):
        return False
    if f"的{药水表[名]['倍']}" not in "".join(文 for 文, (_, y) in 文字们 if 235 <= y <= 300):
        return False
    左, 上, 右, 下 = 确认按钮区域
    色 = cv2.cvtColor(图像[上:下, 左:右], cv2.COLOR_BGR2HSV)
    蓝 = (色[:, :, 0] >= 95) & (色[:, :, 0] <= 118) & (色[:, :, 1] > 90) & (色[:, :, 2] > 110)
    绿 = (色[:, :, 0] >= 36) & (色[:, :, 0] <= 84) & (色[:, :, 1] > 100) & (色[:, :, 2] > 110)
    return float(蓝.mean()) >= 0.60 and float(绿.mean()) <= 0.02


def 该用的药水(工人状态, 账本: dict | None, 现在: float | None = None, 战宠剩秒: float = 0.0) -> list[str]:
    现在 = time.time() if 现在 is None else 现在
    名单 = []
    for 项 in ((账本 or {}).get("进行中项目") or {}).values():
        if not isinstance(项, dict) or 项.get("世界") != "主世界" or 项.get("类别") != "实验室":
            continue
        if float(项.get("预计完成时间戳") or 0) - 现在 >= 研究至少还剩秒:
            名单.append("研究药水")
            break
    try:
        刚看过 = 0 <= 现在 - float(工人状态["更新时间"]) <= 900
        if 刚看过 and int(工人状态["空闲工人"]) == 0 and int(工人状态["工人总数"]) >= 2:
            名单.append("建筑工人药水")
    except (TypeError, KeyError, ValueError):
        pass
    if 战宠剩秒 >= 研究至少还剩秒:
        名单.append("战宠药水")
    return 名单


def 战宠还剩秒(数据库, 现在: float | None = None) -> float:
    """送去升级时记下的完工时间；没记到就看账号档案。"""
    from 模块 import 账号档案

    现在 = time.time() if 现在 is None else 现在
    try:
        完 = [float(日常公共.读取任务记录(数据库, "pet_upgrade").get("完成时间戳") or 0.0)]
        档 = 账号档案.读取最新()
        if 完[0] <= 现在 and 档:
            完 += [项.完成时间 for 项 in 档.升级中(现在) if 项.类别 == "战宠"]
        return max(0.0, max(完) - 现在)
    except Exception:
        记录当前异常()
        return 0.0


def _读(上下文):
    图像 = _截图(上下文)
    return 图像, _读文字(上下文, 图像, 全屏)


def _点(上下文, 点, 等: int = 1500) -> bool:
    if 上下文.点击已确认安全按钮(int(点[0]), int(点[1])) is False:
        return False
    上下文.脚本延时(等)
    return True


def _是背包(文字们) -> bool:
    return any(文 == "魔法物品" and y <= 100 for 文, (_, y) in 文字们)


def _用一瓶(上下文, 名: str) -> str:
    """已经开着背包。返回 "用了" / "生效中" / "没有" / 出错原因。"""
    图像, 文字们 = _读(上下文)
    点 = 找药水(图像, 名) if _是背包(文字们) else None
    if 点 is None:
        return "没有" if _是背包(文字们) else "没看到背包"
    if 生效中(文字们, 点):
        return "生效中"
    if not _点(上下文, 点):
        return "点药水被拦下"
    _, 文字们 = _读(上下文)
    按钮 = 使用按钮(文字们, 名)
    if 按钮 is None:
        return "没认清药水窗口"
    if not _点(上下文, 按钮):
        return "点使用被拦下"
    图像, 文字们 = _读(上下文)
    if not 确认窗可点(图像, 文字们, 名):
        _点(上下文, 确认窗关闭坐标, 900)
        return "没认清确认窗"
    if not _点(上下文, 确认按钮坐标, 1800):
        return "点确认被拦下"
    图像, 文字们 = _读(上下文)
    点 = 找药水(图像, 名) or 点        # 最后一瓶用完图标会变灰，按原位置找倒计时
    return "用了" if 生效中(文字们, 点) else "点了确认但没看到倒计时"


def 用加速药水(上下文) -> bool:
    from 模块 import 托管决策脑, 账号模式
    from 任务流程.日常.面板工具 import 关到主页

    def 记(秒: float, 说明: str) -> bool:
        日常公共.写入任务记录(上下文.数据库, 任务键, {"下次检查时间": time.time() + 秒})
        上下文.置脚本状态(f"加速药水：{说明}")
        setattr(上下文, "_最近日常说明", f"加速药水：{说明}")
        return True

    if not 账号模式.可以升王(getattr(上下文, "账号模式", None)):
        return 记(24 * 3600, "只给新手号自动用，大号由用户自己决定")
    状态 = 上下文.数据库.获取最新完整状态()
    工人 = (getattr(状态, "状态数据", None) or {}).get("工人状态")
    账本 = 托管决策脑.读取档案(getattr(上下文, "_托管巡检根目录", None))
    战宠剩 = 战宠还剩秒(上下文.数据库)
    名单 = 该用的药水(工人, 账本, 战宠剩秒=战宠剩)
    if not 名单:
        return 记(3600, "现在用不划算（工人有空或研究快好了）")
    # 该不该用上面已经算准（工人全忙、研究还剩很久）。rc320 起再问一遍本地模型，
    # 它把「工人全忙」理解反了，12/21～12/22 连着否决 15 次，所以这里不再问。
    if not _是主世界主页(上下文, _截图(上下文)) or not _点(上下文, 背包坐标, 1800):
        return False
    结果 = {}
    for 名 in 名单:
        结果[名] = _用一瓶(上下文, 名)
        if 结果[名] not in ("用了", "生效中", "没有"):
            break
        if 名 == "战宠药水" and 结果[名] == "用了":      # 快了 23 小时：完工就派下一只
            完 = time.time() + max(3600.0, 战宠剩 - 研究至少还剩秒) + 60
            日常公共.写入任务记录(上下文.数据库, "pet_upgrade", {
                **日常公共.读取任务记录(上下文.数据库, "pet_upgrade"), "下次检查时间": 完, "完成时间戳": 完})
    关到主页(上下文)
    说明 = "、".join(f"{名}{果}" for 名, 果 in 结果.items())
    if any(果 not in ("用了", "生效中", "没有") for 果 in 结果.values()):
        上下文.置脚本状态(f"加速药水：{说明}，先停下")
        return False
    if any(果 in ("用了", "生效中") for 果 in 结果.values()):
        return 记(生效秒 + 300, 说明)      # 还有第二瓶就等这瓶过了再用，不叠加浪费
    return 记(没有药水间隔秒 if {"研究药水", "建筑工人药水"} <= set(名单) else 平时间隔秒, 说明)
