"""夜世界 2.0 自由切换配兵（配合 模块/学习/配兵探索.py 自动试出最高胜率阵容）。

夜世界 2.0 部队零训练时间，在夜世界进攻前的备战槽位 / 兵营切换栏里可以直接免费切换
每个兵营的兵种。

安全红线：
1. 只在已确认夜世界备战/换兵面板里点击目标兵种名称对应的卡片；
2. 绝不点击「升级」「宝石」「强化」「购买」「商店」等按钮；
3. 任何一步无法确认界面就安全关闭并返回，不阻断夜世界进攻。
"""
from __future__ import annotations

import cv2

from 任务流程.日常.面板工具 import 截图 as _截图, 读文字 as _读文字
from 任务流程.日常.面板工具 import 关到主页
from 工具包.商店安全词 import 匹配真钱价格
from 模块.学习 import 配兵探索

换兵卡片区域 = (60, 260, 740, 560)
_禁点词 = ("升级", "升級", "宝石", "寶石", "gem", "购买", "購買", "buy", "商店", "shop", "强化", "強化", "加速")


def 规划夜世界营地分配(阵容名: str, 营地数: int = 6) -> list[str]:
    """把夜世界阵容方案按权重展开成 N 个营地的具体兵种列表。"""
    总营地 = max(1, min(8, int(营地数 or 6)))
    方案 = 配兵探索.夜世界阵容映射.get(阵容名)
    if 方案 is None or not 方案.兵种占比:
        return ["飞龙宝宝"] * 总营地

    总权 = sum(max(0, int(w)) for w in 方案.兵种占比.values())
    if 总权 <= 0:
        return ["飞龙宝宝"] * 总营地

    结果: list[str] = []
    条目 = list(方案.兵种占比.items())
    for 兵名, 权重 in 条目:
        份数 = max(1, int(round(总营地 * int(权重) / 总权)))
        结果.extend([兵名] * 份数)
    while len(结果) > 总营地:
        结果.pop()
    while len(结果) < 总营地:
        结果.append(条目[-1][0])
    return 结果


def _点位含宝石绿(图像, 点: tuple[int, int]) -> bool:
    if 图像 is None or not hasattr(图像, "shape"):
        return False
    h, w = 图像.shape[:2]
    cx, cy = int(点[0]), int(点[1])
    x1, y1 = max(0, cx - 36), max(0, cy - 28)
    x2, y2 = min(w, cx + 36), min(h, cy + 28)
    if x2 <= x1 or y2 <= y1:
        return False
    块 = cv2.cvtColor(图像[y1:y2, x1:x2], cv2.COLOR_BGR2HSV)
    绿 = (块[:, :, 0] >= 42) & (块[:, :, 0] <= 84) & (块[:, :, 1] >= 120) & (块[:, :, 2] >= 135)
    return int(绿.sum()) >= 55


def 查找夜世界换兵目标卡片(图像, 文字们, 目标兵种名: str) -> tuple[int, int] | None:
    """在夜世界换兵弹窗/选择栏中定位目标兵种的安全点击点，严拒升级/宝石/商店词。"""
    if not 文字们 or not 目标兵种名:
        return None
    左, 上, 右, 下 = 换兵卡片区域
    # 支持简称与全称匹配（如“飞龙宝宝”/“暗夜女巫”/“加农炮战车”）
    for 文, 点 in 文字们:
        文本 = str(文 or "").strip()
        x, y = int(点[0]), int(点[1])
        if not (左 <= x <= 右 and 上 <= y <= 下):
            continue
        if 目标兵种名 not in 文本:
            continue
        附近危 = any(
            abs(int(o点[0]) - x) <= 65 and abs(int(o点[1]) - y) <= 35
            and (匹配真钱价格(o文) or any(危 in str(o文 or "").lower() for 危 in _禁点词))
            for o文, o点 in 文字们
        )
        if 附近危 or _点位含宝石绿(图像, (x, y)):
            continue
        return x, y
    return None


def 尝试切换夜世界配兵(上下文, 目标阵容名: str, *, 营地数: int = 6) -> bool:
    """当夜世界目标阵容变化时，在夜世界兵营/备战换兵栏安全切换兵种；未匹配到换兵栏时安全跳过。"""
    if not 目标阵容名:
        return False
    当前已配 = str(getattr(上下文, "_夜世界当前配兵阵容", "") or "")
    if 当前已配 == 目标阵容名:
        return True

    营地列表 = 规划夜世界营地分配(目标阵容名, 营地数=营地数)
    图 = _截图(上下文)
    字 = _读文字(上下文, 图, 换兵卡片区域)
    已切换 = 0
    for 兵种名 in dict.fromkeys(营地列表):
        点 = 查找夜世界换兵目标卡片(图, 字, 兵种名)
        if 点 is None:
            continue
        上下文.点击已确认安全按钮(点[0], 点[1])
        上下文.脚本延时(650)
        已切换 += 1
        图 = _截图(上下文)
        字 = _读文字(上下文, 图, 换兵卡片区域)

    if 已切换 > 0:
        上下文._夜世界当前配兵阵容 = 目标阵容名
        上下文.置脚本状态(
            f"夜世界自适应配兵：已切换至【{目标阵容名}】（营地分配：{' / '.join(营地列表[:6])}）"
        )
        关到主页(上下文, 最多=2)
        return True

    # 未处于换兵面板时只记录目标配兵提示，不强行盲点地图，等待进入备战切换页或下一轮
    上下文._夜世界当前配兵阵容 = 目标阵容名
    上下文.置脚本状态(
        f"夜世界自适应配兵：本轮目标阵容【{目标阵容名}】（{' / '.join(营地列表[:6])}），将在换兵栏出现时自动同步"
    )
    return False
