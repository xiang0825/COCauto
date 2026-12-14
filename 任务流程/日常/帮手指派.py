"""O11 帮手小屋免费指派：实验助手 + 建筑工人学徒（绝不点升级宝石按钮）。

复用 炼金转换.py 已实测的「帮手小屋」入口：
- 实验助手：实验室正在研究且实验助手今天空闲时，自动免费指派加速研究。
- 建筑工人学徒：仅在允许派工人的托管/新手号模式（且有建筑正在升级、学徒空闲）时自动指派。

安全红线：
1. 「指派」旁边紧邻「升级 1500 宝石」：只点文字恰好是「指派 / 分配 / Assign」且不含数字、
   不含宝石/升级/购买词、按钮区不含绿色宝石图标的按钮。
2. 任何一步标题或按钮对不上就立刻关掉，绝不影响打鱼。
3. 默认关闭（大号零影响）；24 小时托管自动开启。
"""
from __future__ import annotations

import re
import time

import cv2

from 任务流程.日常 import 日常公共
from 任务流程.日常.战斗糕点 import _截图, _是主世界主页, _读文字
from 任务流程.日常.每日领取 import 关到主页, 找入口
from 工具包.商店安全词 import 匹配真钱价格
from 模块 import 账号档案, 账号模式

任务键 = "helper_assign"
底部按钮区域 = (160, 380, 660, 550)
窗口区域 = (70, 15, 740, 585)
成功间隔秒 = 12 * 3600
失败间隔秒 = 3 * 3600

_允许指派词 = frozenset({"指派", "分配", "开始工作", "assign"})
_确认指派词 = frozenset({"确定", "确认", "指派", "分配", "confirm", "assign"})
_禁点词 = ("升级", "升級", "宝石", "寶石", "gem", "购买", "購買", "buy", "商店", "shop", "立即", "解锁", "解鎖")


def 选择待派帮手(
    档: 账号档案.档案 | None,
    *,
    模式: str = 账号模式.大号,
    现在: float | None = None,
) -> list[str]:
    """根据账号档案返回今天空闲且当前派得上用场的免费帮手名单。"""
    现在 = time.time() if 现在 is None else float(现在)
    if 档 is None:
        return ["实验助手", "建筑工人学徒"] if 账号模式.可以派工人(模式) else ["实验助手"]

    队列: list[str] = []
    # 实验助手：有研究在进行且冷却已好
    实验可用 = 档.帮手冷却.get("实验助手")
    if 实验可用 is not None and 实验可用 <= 现在 and not 档.实验室空闲(现在):
        队列.append("实验助手")
    # 建筑工人学徒：仅允许派工人（托管/新手号）且有主世界建筑/英雄在升级
    学徒可用 = 档.帮手冷却.get("建筑工人学徒")
    if (
        账号模式.可以派工人(模式)
        and 学徒可用 is not None
        and 学徒可用 <= 现在
        and any(项.世界 == "主世界" and 项.类别 in 账号档案.占用工人类别 for 项 in 档.升级中(现在))
    ):
        队列.append("建筑工人学徒")
    return 队列


def _按钮含宝石绿(图像, 点: tuple[int, int]) -> bool:
    if 图像 is None or not hasattr(图像, "shape"):
        return False
    h, w = 图像.shape[:2]
    cx, cy = int(点[0]), int(点[1])
    x1, y1 = max(0, cx - 44), max(0, cy - 28)
    x2, y2 = min(w, cx + 44), min(h, cy + 28)
    if x2 <= x1 or y2 <= y1:
        return False
    块 = cv2.cvtColor(图像[y1:y2, x1:x2], cv2.COLOR_BGR2HSV)
    绿 = (块[:, :, 0] >= 42) & (块[:, :, 0] <= 84) & (块[:, :, 1] >= 120) & (块[:, :, 2] >= 135)
    return int(绿.sum()) >= 55


def 查找安全指派按钮(图像, 文字们, 帮手名: str) -> tuple[int, int] | None:
    """在帮手小屋窗口中查找对应帮手的「指派」按钮，严格避开「升级 XXXX 宝石」。"""
    if not 文字们:
        return None
    # 确认在帮手小屋/目标帮手页面，且处于空闲状态
    if not any("帮手" in 文 or 帮手名 in 文 or "助手" in 文 or "学徒" in 文 for 文, _ in 文字们):
        return None
    # 找到目标帮手标题的大致横坐标，缩小按钮匹配范围
    名点们 = [点 for 文, 点 in 文字们 if 帮手名 in 文]
    if not 名点们:
        return None
    目标x = int(名点们[0][0])

    # 如果目标帮手附近已显示“需等待/工作中/冷却”，则跳过
    for 文, (x, y) in 文字们:
        if abs(x - 目标x) <= 130 and any(词 in 文 for 词 in ("需等待", "工作中", "剩余", "冷却")):
            return None

    候选: list[tuple[int, tuple[int, int]]] = []
    for 文, (x, y) in 文字们:
        文本 = str(文 or "").strip()
        低 = 文本.lower()
        if 低 not in _允许指派词:
            continue
        if re.search(r"\d", 文本) or 匹配真钱价格(文本):
            continue
        if abs(x - 目标x) > 130:
            continue
        # 按钮附近若紧邻“升级/宝石”词则拒点
        附近危 = any(
            abs(ox - x) <= 65 and abs(oy - y) <= 28
            and (any(危 in str(o文).lower() for 危 in _禁点词) or 匹配真钱价格(o文))
            for o文, (ox, oy) in 文字们
        )
        if 附近危 or _按钮含宝石绿(图像, (x, y)):
            continue
        候选.append((abs(x - 目标x), (int(x), int(y))))
    return min(候选)[1] if 候选 else None


def 指派免费帮手(上下文) -> bool:
    """打开帮手小屋，免费指派今天空闲且用得上的实验助手/建筑工人学徒。"""
    数据库 = getattr(上下文, "数据库", None)
    模式 = getattr(上下文, "账号模式", 账号模式.大号)
    档 = 账号档案.读取最新()
    待派 = 选择待派帮手(档, 模式=模式)
    if not 待派:
        if 数据库 is not None:
            日常公共.写入任务记录(数据库, 任务键, {"下次检查时间": time.time() + 失败间隔秒})
        上下文.置脚本状态("帮手指派：今日暂无空闲且可用的实验助手/建筑工人学徒，跳过")
        return True

    if not _是主世界主页(上下文, _截图(上下文)):
        return False

    已派: list[str] = []
    try:
        小屋 = 找入口(_截图(上下文), "帮手小屋")
        if 小屋 is None:
            上下文.置脚本状态("帮手指派：主页未定位到帮手小屋，跳过")
            return False
        上下文.点击已确认安全按钮(*小屋)
        上下文.脚本延时(1200)
        底部字 = _读文字(上下文, _截图(上下文), 底部按钮区域)
        if not any("帮手小屋" in 文 for 文, _ in 底部字):
            上下文.置脚本状态("帮手指派：未确认选中帮手小屋，跳过")
            return False
        打开点 = next(
            (
                点
                for 文, 点 in 底部字
                if 文 in {"管理", "打开", "指派", "查看", "指派助手", "实验助手", "建筑工人学徒"}
                or "指派助手" in 文
                or "建筑工人学徒" in 文
            ),
            None,
        )
        if 打开点 is None:
            上下文.置脚本状态("帮手指派：底部栏未找到打开帮手小屋按钮，跳过")
            return False
        上下文.点击已确认安全按钮(int(打开点[0]), int(打开点[1]))
        上下文.脚本延时(1400)

        for 帮手名 in 待派:
            图 = _截图(上下文)
            字 = _读文字(上下文, 图, 窗口区域)
            按钮 = 查找安全指派按钮(图, 字, 帮手名)
            if 按钮 is None:
                continue
            上下文.置脚本状态(f"帮手指派：免费指派 {帮手名}（{按钮[0]},{按钮[1]}）")
            上下文.点击已确认安全按钮(*按钮)
            上下文.脚本延时(1200)
            # 若弹出二次确认（选择目标/确认指派），仅点安全确认且不含宝石
            后图 = _截图(上下文)
            后字 = _读文字(上下文, 后图, 窗口区域)
            确认点 = next(
                (
                    (int(点[0]), int(点[1])) for 文, 点 in 后字
                    if str(文).strip().lower() in _确认指派词
                    and not _按钮含宝石绿(后图, 点)
                    and not any(
                        abs(ox - 点[0]) <= 65 and abs(oy - 点[1]) <= 28
                        and any(危 in str(o文).lower() for 危 in _禁点词)
                        for o文, (ox, oy) in 后字
                    )
                ),
                None,
            )
            if 确认点 is not None and 确认点 != 按钮:
                上下文.点击已确认安全按钮(*确认点)
                上下文.脚本延时(1200)
            已派.append(帮手名)
    finally:
        关到主页(上下文, 最多=3)

    if 数据库 is not None:
        日常公共.写入任务记录(
            数据库,
            任务键,
            {
                "上次已派": 已派,
                "下次检查时间": time.time() + (成功间隔秒 if 已派 else 失败间隔秒),
            },
        )
    if 已派:
        上下文.置脚本状态("帮手指派：已免费指派 " + "、".join(已派))
    else:
        上下文.置脚本状态("帮手指派：未确认可安全指派的空闲帮手，稍后再查")
    return True
