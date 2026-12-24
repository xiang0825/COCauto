"""左下角盾牌进去的活动令牌（「令牌奖励」页）：只领下面那排免费的。

12/23 07:55 主号实机才发现以前从来没领到过，三处都对不上现在的游戏：
角标现在是棕色数字（程序只认红点）；标题现在是活动名「冬日猎场」（程序只认「赛季挑战」）；
「领取」那张卡整块是绿底（被当成宝石按钮拦掉）。所以不再看角标，到点就打开看一眼。

绝不花钱：上排是付费令牌（y < 325），左边「MYR 20.90」在 x < 205，进度条上「40 宝石」在 y≈270，
都在能点的范围外面；只点下排整张变绿的卡。仓库满了会问「是否以 5 宝石的价格出售溢出部分」：
不卖，点红叉关掉，记住要多少空位，等仓库空出来再领。
"""
from __future__ import annotations

import re
import time
from pathlib import Path

import cv2
import numpy as np

from 任务流程.日常 import 日常公共
from 任务流程.日常.面板工具 import 截图 as _截图, 是主世界主页 as _是主世界主页, 读文字 as _读文字
from 任务流程.日常.面板工具 import 尝试收下活动宝箱 as _收下活动宝箱, 图片库, 关到主页, 找按钮, 找红叉, 有标题
from 任务流程.日常.英雄征程 import _同一个, 装不下的, 还装不下
from 工具包.商店安全词 import 免费按钮有价格风险

任务键 = "season_pass_free"
战令入口坐标 = (135, 556)
窗口区域 = (0, 0, 800, 600)
免费轨区域 = (205, 325, 785, 495)
往左看, 往右看 = ((330, 370), (690, 370)), ((690, 370), (330, 370))
最多翻, 最多领, 最多满 = 12, 30, 4
# 这页记着上次翻到哪，打开时不一定停在当前进度。能领的在右边看不见时，右侧有个白底绿勾的气泡，点了直接跳过去；
# 没有能领的时候气泡里是奖杯（跳到最后的大奖），不点。同一位置下面可能压着「40 宝石」，所以要认准绿勾。
气泡图 = Path(图片库) / "活动令牌" / "跳到能领的.png"
气泡区 = (700, 205, 800, 300)
气泡阈值 = 0.90            # 实机：绿勾 1.00；奖杯 0.58
检查间隔秒 = 12 * 3600
等空位间隔秒 = 3 * 3600

_允许领取词 = frozenset({"领取", "領取", "claim"})
_禁点危险词 = (
    "黄金", "黃金", "gold", "令牌", "pass",
    "激活", "解锁", "解鎖", "购买", "購買", "buy", "充值", "特惠",
    "宝石", "寶石", "gem", "商店", "shop",
    "myr", "usd", "rmb", "hkd", "twd",
)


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


def 在令牌页(文字们) -> bool:
    """现在的页面：标题是活动名，每期都换，所以认顶上「令牌奖励」「特权 0/6」两个标签；
    「仓库已满」窗盖在上面时后面的字还读得到，要排除。"""
    顶上 = [文 for 文, 点 in 文字们 if 点[1] <= 75]
    return (any("令牌奖励" in 文 for 文 in 顶上) and any(文.startswith("特权") for 文 in 顶上)
            and 装不下的(文字们) is None)


def 确认战令页面(文字们) -> bool:
    """确认当前打开的是活动令牌（或旧版赛季挑战）界面，而非商店/充值弹窗。"""
    if not 文字们:
        return False
    return (
        在令牌页(文字们)
        or 有标题(文字们, "赛季挑战", 115)
        or 有标题(文字们, "賽季挑戰", 115)
        or 有标题(文字们, "月度挑战", 115)
        or 有标题(文字们, "season", 115)
        or (any(文 in {"奖励", "獎勵", "rewards"} and 点[1] <= 115 for 文, 点 in 文字们)
            and any(文 in {"挑战", "挑戰", "challenges"} and 点[1] <= 115 for 文, 点 in 文字们))
    )


def 能领的卡(图像, 文字们) -> list[tuple[int, int]]:
    """下排整张变绿的卡（实机 90~94 像素宽；领过的、没到的都没有绿底），返回卡中间「领取」的位置。

    「领取」两个字压在奖励图上，时常读成「预取」，所以不靠读字；卡上写着价钱的不要。
    """
    左, 上, 右, 下 = 205, 325, 785, 440
    绿 = cv2.inRange(cv2.cvtColor(图像[上:下, 左:右], cv2.COLOR_BGR2HSV),
                    np.array([55, 170, 90], np.uint8), np.array([75, 255, 255], np.uint8))
    绿 = cv2.morphologyEx(绿, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    结果 = []
    for x, y, 宽, 高, 面积 in cv2.connectedComponentsWithStats(绿)[2][1:]:
        if not (80 <= 宽 <= 106 and 高 >= 45 and 面积 >= 2500):
            continue
        点 = (int(左 + x + 宽 // 2), int(上 + y + 高 - 57))
        # 奖励本身可以是「50x宝石」，那不是价钱
        if not any(abs(位[0] - 点[0]) <= 60 and abs(位[1] - 点[1]) <= 60 and 免费按钮有价格风险(文)
                   and not re.fullmatch(r"\d+[xX×]宝石", 文) for 文, 位 in 文字们):
            结果.append(点)
    return sorted(结果)


def 查找战令安全免费领取按钮(图像, 文字们) -> list[tuple[int, int]]:
    """下面那排免费奖励里能点的「领取」。"""
    if getattr(图像, "shape", ()) != (600, 800, 3) or not 文字们 or not 确认战令页面(文字们):
        return []
    if 在令牌页(文字们):
        return 能领的卡(图像, 文字们)

    左, 上, 右, 下 = 免费轨区域
    结果: list[tuple[int, int]] = []
    for 文, 点 in 文字们:
        文本 = str(文 or "").strip()
        if 文本.lower() not in _允许领取词:
            continue
        x, y = int(点[0]), int(点[1])
        if not (左 <= x <= 右 and 上 <= y <= 下):
            continue
        # 检查附近 ±95px 水平、±55px 垂直内有无任何付费/黄金/宝石词或法币价格
        附近危险 = any(
            abs(int(o点[0]) - x) <= 95
            and abs(int(o点[1]) - y) <= 55
            and (
                免费按钮有价格风险(o文)
                or any(危 in str(o文 or "").lower() for 危 in _禁点危险词)
            )
            for o文, o点 in 文字们
        )
        if 附近危险 or _按钮含宝石绿(图像, (x, y)):
            continue
        结果.append((x, y))
    return sorted(结果, key=lambda p: p[0])


def 找气泡(图像) -> tuple[int, int] | None:
    左, 上, 右, 下 = 气泡区
    try:
        模板 = cv2.imdecode(np.fromfile(str(气泡图), np.uint8), cv2.IMREAD_COLOR)
        _, 分, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(图像[上:下, 左:右], 模板, cv2.TM_CCOEFF_NORMED))
    except (OSError, TypeError, cv2.error):
        return None
    return (左 + x + 模板.shape[1] // 2, 上 + y + 模板.shape[0] // 2) if 分 >= 气泡阈值 else None


def _看页(上下文):
    保活 = getattr(上下文, "保活心跳", None)
    if callable(保活):
        保活("战令免费奖励：看有没有能领的")
    图 = _截图(上下文)
    return 图, _读文字(上下文, 图, 窗口区域)


def _停了(上下文) -> bool:
    停止 = getattr(上下文, "停止事件", None)
    return 停止 is not None and 停止.is_set()


def _打开令牌页(上下文):
    上下文.点击已确认安全按钮(*战令入口坐标)
    for _ in range(3):
        上下文.脚本延时(1800)
        图, 字 = _看页(上下文)
        if 确认战令页面(字):
            return 图, 字
    return None


def 领取战令免费奖励(上下文, 现有: dict | None = None, 上限: dict | None = None) -> bool:
    """在主世界主页调用。先跳到能领的那格，往右领到没有，再往左翻看前面有没有漏的。"""
    库 = getattr(上下文, "数据库", None)
    if not _是主世界主页(上下文, _截图(上下文)):
        return False
    旧 = 日常公共.读取任务记录(库, 任务键) if 库 is not None else {}
    等着 = 还装不下(上下文, 任务键, 现有 or {}, 上限 or {})
    if 等着 and 0 <= time.time() - float(旧.get("上次检查") or 0) < 检查间隔秒:
        日常公共.写入任务记录(库, 任务键, {**旧, "下次检查时间": time.time() + 等空位间隔秒})
        上下文.置脚本状态(f"战令免费奖励：有 {等着} 可以领，仓库还装不下，等空出来再领")
        return True

    领了 = 翻了 = 空屏 = 满了 = 0
    往右 = True
    点过: list[tuple[int, int]] = []
    等空位: dict[str, int] = {}
    滑动 = getattr(getattr(getattr(上下文, "鼠标", None), "_设备", None), "滑动", None)
    try:
        页 = _打开令牌页(上下文)
        if 页 is None:
            上下文.置脚本状态("战令免费奖励：点了左下盾牌，没认出令牌页，关掉")
            return False
        标签 = None if 在令牌页(页[1]) else (
            找按钮(页[1], "奖励", (150, 20, 620, 115)) or 找按钮(页[1], "獎勵", (150, 20, 620, 115)))
        if 标签 is not None:
            上下文.点击已确认安全按钮(*标签)
            上下文.脚本延时(1100)
        while 领了 < 最多领 and not _停了(上下文):
            图, 字 = _看页(上下文)
            if not 确认战令页面(字):
                上下文.置脚本状态("战令免费奖励：画面不认得，先关掉：" + "、".join(文 for 文, _ in 字)[:120])
                break
            按钮 = next((点 for 点 in 查找战令安全免费领取按钮(图, 字) if not any(_同一个(点, 旧点) for 旧点 in 点过)), None)
            if 按钮 is None:
                气泡 = 找气泡(图) if 翻了 == 0 and not 点过 and 在令牌页(字) else None
                if 翻了 >= 最多翻 or 满了 >= 最多满 or not callable(滑动):
                    break
                翻了 += 1
                if 气泡 is not None:
                    上下文.点击已确认安全按钮(*气泡)
                    上下文.脚本延时(1500)
                    continue
                if not 点过:
                    往右, 空屏 = False, 空屏 + 1
                    if 空屏 >= 4:
                        break
                滑动(*(往右看 if 往右 else 往左看), 500)
                上下文.脚本延时(1100)
                点过 = []
                if float(cv2.absdiff(图[325:480, 210:780], _截图(上下文)[325:480, 210:780]).mean()) < 3.0:
                    if not 往右:
                        break               # 翻到头了
                    往右 = False
                continue
            点过.append(按钮)
            上下文.点击已确认安全按钮(*按钮)
            上下文.脚本延时(1500)
            后图, 后字 = _看页(上下文)
            满 = 装不下的(后字)
            if 满 is not None:
                满了 += 1
                if 满[0]:
                    等空位[满[0]] = max(满[1], 等空位.get(满[0], 0))
                叉 = 找红叉(后图)
                if 叉 is None:
                    break
                上下文.点击已确认安全按钮(*叉)
                上下文.脚本延时(1200)
                continue
            取消 = 找按钮(后字, "取消", (180, 300, 440, 480))
            if 取消 is not None:
                上下文.点击已确认安全按钮(*取消)
                上下文.脚本延时(700)
                break
            if not 确认战令页面(后字):
                _收下活动宝箱(上下文, 最多空读=3)
                领了 += 1
            else:
                领了 += not any(_同一个(按钮, 点) for 点 in 查找战令安全免费领取按钮(后图, 后字))
    finally:
        关到主页(上下文, 最多=3)

    if 库 is not None:
        日常公共.写入任务记录(库, 任务键, {
            "上次领取数": 领了, "上次检查": time.time(),
            "下次检查时间": time.time() + (等空位间隔秒 if 等空位 else 检查间隔秒),
            **({"等空位": 等空位} if 等空位 else {}),
        })
    段 = [f"已领 {领了} 份免费奖励"] if 领了 else []
    段 += [f"{名} {数:,} 仓库装不下，等空出来再领（不换宝石）" for 名, 数 in 等空位.items()]
    上下文.置脚本状态("战令免费奖励：" + ("；".join(段) or "没有能领的，12 小时后再看"))
    return True
