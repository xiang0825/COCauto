"""英雄殿堂「征程」页的免费奖励：矿石箱、英雄装备、零食、英雄外观，英雄总等级到了就能领。

12/23 07:22 副号实机才发现：殿堂顶上一直挂着橙色叹号，两个号从 12/14 起就没人领过；其中两样还写着
「12 天」「6 天」后过期。

只点「征程」页上绿底的「领取」。旁边「英雄」页有「立即完成」（花宝石）和「升级」，所以每次点之前都要
重新确认停在「征程」页：底下是三种矿石的「1345/40000」，「英雄」页没有斜杠。

资源类奖励装不下时会问「是否以 4 宝石的价格出售溢出部分」（12/23 07:31 主号，两千万圣水、仓库全满）：
不卖，关掉，记住要多少空位，等仓库空出来再领。
"""

from __future__ import annotations

import re
import time
from pathlib import Path

import cv2
import numpy as np

from 任务流程.日常 import 日常公共
from 任务流程.日常.面板工具 import 尝试收下活动宝箱 as _收下活动宝箱, 截图 as _截图, 点击并等待 as _点, 读文字 as _读文字
from 任务流程.日常.面板工具 import 图片库, 找红叉, 拉到最远
from 工具包.异常记录 import 记录当前异常

任务键 = "hero_journey"
没得领间隔秒 = 3 * 3600
叹号图 = Path(图片库) / "主页入口" / "英雄殿堂叹号.png"
叹号阈值 = 0.75            # 1081 张留图：橙色 0.78 以上；灰色叹号（没东西可领）最高 0.71；领完那张 0.44
叹号区 = (100, 60, 700, 480)
选中栏按钮区 = (150, 440, 680, 575)
窗口区 = (0, 60, 800, 560)
领取区 = (30, 110, 770, 340)
往回翻 = ((250, 275), (625, 275))
最多翻, 最多领 = 8, 20


def 找叹号(图像) -> tuple[int, int] | None:
    """英雄殿堂顶上的橙色叹号：有东西可领才会出现。"""
    左, 上, 右, 下 = 叹号区
    try:
        模板 = cv2.imdecode(np.fromfile(str(叹号图), np.uint8), cv2.IMREAD_COLOR)
        _, 分, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(图像[上:下, 左:右], 模板, cv2.TM_CCOEFF_NORMED))
    except (OSError, TypeError, cv2.error):
        return None
    return (左 + x + 模板.shape[1] // 2, 上 + y + 模板.shape[0] // 2) if 分 >= 叹号阈值 else None


def 在征程页(文字们) -> bool:
    矿石 = [文 for 文, 点 in 文字们 if 点[1] >= 490 and re.fullmatch(r"\d+/\d{3,5}", 文)]
    return len(矿石) >= 2 and any(文 == "征程" and 点[1] <= 115 for 文, 点 in 文字们)


def _绿底(图像, 点) -> bool:
    x, y = 点
    块 = cv2.cvtColor(图像[max(0, y - 14):y + 14, max(0, x - 34):x + 34], cv2.COLOR_BGR2HSV)
    绿 = (块[:, :, 0] >= 30) & (块[:, :, 0] <= 85) & (块[:, :, 1] > 90) & (块[:, :, 2] > 90)
    return bool(块.size) and float(绿.mean()) >= 0.45


def 领取按钮们(图像, 文字们) -> list[tuple[int, int]]:
    """「领取」偶尔读成「领职」，所以认「领」开头的两个字，再看是不是绿按钮。"""
    左, 上, 右, 下 = 领取区
    return sorted(
        (int(点[0]), int(点[1])) for 文, 点 in 文字们
        if len(文.rstrip("!！")) == 2 and 文[0] in "领領" and 左 <= 点[0] <= 右 and 上 <= 点[1] <= 下
        and _绿底(图像, (int(点[0]), int(点[1])))
    )


def 装不下的(文字们) -> tuple[str, int] | None:
    """「仓库已满」窗：返回 (哪种资源, 多少)；不是这个窗返回 None。"""
    if not any("仓库已满" in 文 or "空间不足" in 文 for 文, _ in 文字们):
        return None
    for 文, _ in 文字们:
        中 = re.search(r"([\d,.]+)[xX×](金币|圣水|黑油|暗黑重油)", 文)
        if 中:
            return ("黑油" if "油" in 中[2] else 中[2]), int(re.sub(r"\D", "", 中[1]) or 0)
    return "", 0


def _记(上下文, 秒: float, 等空位: dict | None = None) -> None:
    日常公共.写入任务记录(
        上下文.数据库, 任务键, {"下次检查时间": time.time() + 秒, **({"等空位": 等空位} if 等空位 else {})})


def _同一个(甲, 乙) -> bool:
    return abs(甲[0] - 乙[0]) <= 8 and abs(甲[1] - 乙[1]) <= 8


def _停了(上下文) -> bool:
    停止 = getattr(上下文, "停止事件", None)
    return 停止 is not None and 停止.is_set()


def _看页(上下文):
    保活 = getattr(上下文, "保活心跳", None)
    if callable(保活):
        try:
            保活("英雄征程：看有没有能领的")
        except Exception:
            记录当前异常()
    图 = _截图(上下文)
    return 图, _读文字(上下文, 图, 窗口区)


def _打开征程页(上下文, 叹号) -> bool:
    _点(上下文, 叹号, 1300)
    # 「殿」常读错（主号实机读成「英雄服堂」），看头两个字和最后一个字；「强化英雄」对不上
    按钮 = next((点 for 文, 点 in _读文字(上下文, _截图(上下文), 选中栏按钮区) if re.fullmatch("英雄.堂", 文)), None)
    if 按钮 is None:
        上下文.置脚本状态("英雄征程：叹号下面不是英雄殿堂，不点")
        return False
    _点(上下文, (按钮[0], 按钮[1] - 25), 2000)
    _, 文字们 = _看页(上下文)
    if 在征程页(文字们):
        return True
    标签 = next((点 for 文, 点 in 文字们 if 文 == "征程" and 点[1] <= 115), None)
    if 标签 is None:
        上下文.置脚本状态("英雄征程：没打开英雄殿堂窗口")
        return False
    _点(上下文, 标签, 1800)
    return 在征程页(_看页(上下文)[1])


def 还装不下(上下文, 键: str, 现有: dict, 上限: dict) -> str:
    """上次因为仓库满没领成的，现在有没有空位；还没有就返回一句说明。"""
    等 = (日常公共.读取任务记录(上下文.数据库, 键) if getattr(上下文, "数据库", None) is not None else {}).get("等空位") or {}
    段 = [f"{名} {int(数):,}" for 名, 数 in 等.items()
         if 上限.get(名) and 现有.get(名) is not None and int(现有[名]) + int(数) > int(上限[名])]
    return "、".join(段) if 段 and len(段) == len(等) else ""


def 领英雄征程(上下文, 现有: dict | None = None, 上限: dict | None = None) -> bool:
    """由「每日领取」在主世界主页调用；关窗口由调用方的 关到主页 负责。"""
    等着 = 还装不下(上下文, 任务键, 现有 or {}, 上限 or {})
    if 等着:
        _记(上下文, 没得领间隔秒, 日常公共.读取任务记录(上下文.数据库, 任务键).get("等空位"))
        上下文.置脚本状态(f"英雄征程：有 {等着} 可以领，仓库还装不下，等空出来再领")
        return True
    图 = _截图(上下文)
    叹号 = 找叹号(图)
    if 叹号 is None and 拉到最远(上下文, 图):
        叹号 = 找叹号(_截图(上下文))
    if 叹号 is None:
        _记(上下文, 没得领间隔秒)
        上下文.置脚本状态("英雄征程：现在没有能领的")
        return True
    if not _打开征程页(上下文, 叹号):
        return False
    滑动 = getattr(getattr(getattr(上下文, "鼠标", None), "_设备", None), "滑动", None)
    领了 = 翻了 = 0
    点过: list[tuple[int, int]] = []          # 这一屏点过的；读出来的位置每次差一两个像素
    等空位: dict[str, int] = {}
    while 领了 < 最多领 and not _停了(上下文):
        图, 文字们 = _看页(上下文)
        if not 在征程页(文字们):
            # 矿石箱要一箱箱点开；装备、外观是一张「解锁了」的大图，点一下空白就收起。
            if not _收下活动宝箱(上下文, 最多空读=3):
                上下文.脚本延时(1500)
                图, 文字们 = _看页(上下文)
                if not 在征程页(文字们):
                    break
            continue
        按钮 = next((点 for 点 in 领取按钮们(图, 文字们) if not any(_同一个(点, 旧) for 旧 in 点过)), None)
        if 按钮 is not None:
            点过.append(按钮)
            _点(上下文, 按钮, 1600)
            if _收下活动宝箱(上下文, 最多空读=2):
                领了 += 1
                continue
            图, 文字们 = _看页(上下文)
            满 = 装不下的(文字们)
            if 满 is not None:
                if 满[0]:
                    等空位[满[0]] = max(满[1], 等空位.get(满[0], 0))
                叉 = 找红叉(图)
                if 叉 is None:
                    break
                _点(上下文, 叉, 1300)
                continue
            领了 += not (在征程页(文字们) and any(_同一个(按钮, 点) for 点 in 领取按钮们(图, 文字们)))
            continue
        if 翻了 >= 最多翻 or not callable(滑动):
            break
        滑动(*往回翻, 500)
        上下文.脚本延时(1100)
        翻了, 点过 = 翻了 + 1, []
        if float(cv2.absdiff(图[110:400, 30:770], _截图(上下文)[110:400, 30:770]).mean()) < 4.0:
            break                       # 翻到头了
    _记(上下文, 没得领间隔秒, 等空位)
    段 = [f"已领 {领了} 份免费奖励（矿石、装备等）"] if 领了 else []
    段 += [f"{名} {数:,} 仓库装不下，等空出来再领（不换宝石）" for 名, 数 in 等空位.items()]
    上下文.置脚本状态("英雄征程：" + ("；".join(段) or "打开了征程页，没看到能领的"))
    return True
