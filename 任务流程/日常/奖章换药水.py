"""rc306：用突袭奖章在商人那里换研究药水，有多再换战宠药水（只给新手号；12/19 05:55 实机看过整页）。

金币圣水常年满仓，卡住的是实验室和工人的时间。研究药水 200 奖章一瓶、每周限 3 瓶，实验室
1 小时顶 24 小时；12/19 账上有 628 个奖章，从来没用过。换来的由 ``魔法物品`` 按老规矩用
（研究还剩 23 小时以上才用）。

商人帐篷 →「每周精选」→ 左边「突袭奖章」→ 往下翻到「研究药水」→「购买1x研究药水？」→
绿色按钮「200 + 奖章」。同一页另一栏「宝石」绝不进；确认窗要名字、价格、奖章图标都对才点。
"""
from __future__ import annotations

import re
import time

import cv2

from 任务流程.日常 import 日常公共
from 工具包.异常记录 import 记录当前异常
from 工具包.商店安全词 import 匹配真钱价格

任务键 = "medal_potion"
想换 = "研究药水"
多的换 = "战宠药水"      # 12/22 看过：也是 200 一瓶、每周 3 瓶。先留够援军和下周 3 瓶研究药水，有多才换
最高单价 = 240           # 实机 200；涨价太多就不换
每周限额 = 3
每次最多 = 每周限额
确认按钮坐标 = (398, 378)
确认窗关闭坐标 = (562, 182)
# rc307：一次只翻大半行（一行高 256）。rc306 一次翻一整行，挂机时手机忙、惯性滑得更远，
# 06:05 正好把「研究药水」那一行跳过去，翻完 5 页说没有。
翻页 = ((387, 470), (387, 290), 900)
最多翻几次 = 9


def 余额(文字们) -> int | None:
    """左下角奖章数。"""
    候选 = []
    for 文, (x, y) in 文字们:
        数 = re.sub(r"[\s,.]", "", 文)
        if 95 <= x <= 190 and 530 <= y <= 560 and re.fullmatch(r"\d{1,5}", 数):
            候选.append(int(数))
    return 候选[0] if len(候选) == 1 else None


def 距刷新秒(文字们) -> int | None:
    """左上角「3天10小时8分钟」。"""
    for 文, (x, y) in 文字们:
        中 = re.match(r"(?:(\d+)天)?(?:(\d+)小时)?(?:(\d+)分)?", 文)
        if x <= 260 and 88 <= y <= 115 and 中 and any(中.groups()):
            天, 时, 分 = (int(v or 0) for v in 中.groups())
            return 天 * 86400 + 时 * 3600 + 分 * 60
    return None


def 是奖章栏(文字们) -> bool:
    """每周精选开着，而且中间的货是奖章栏的（力量药水、英雄药水、研究药水、暗黑重油这些宝石栏没有）。"""
    if not any(文 == "每周精选" and y <= 90 for 文, (_, y) in 文字们):
        return False
    货 = {文 for 文, (x, y) in 文字们 if x >= 230 and y >= 110}
    return bool(货 & {"金币", "圣水", "暗黑重油", "力量药水", "英雄药水", "资源药水", 想换, "战宠药水", "时光钟楼药水"})


def 找货(文字们, 名: str) -> tuple[tuple[int, int], int] | None:
    """返回 (点哪里, 本周还能换几瓶)。整格没露全（名字太靠下）时返回 None，先翻页。"""
    候选 = []
    for 文, (x, y) in 文字们:
        if 文 != 名 or not (230 <= x <= 705 and 115 <= y <= 455):
            continue
        for 别, (bx, by) in 文字们:
            中 = re.fullmatch(r"(\d)/(\d)", re.sub(r"^[vViIl|1]{1,2}/?(?=\d$)", "1/", 别))      # 「1/3」常读成 1v3、v/3、v3
            if 中 and abs(bx - x) <= 30 and 20 <= by - y <= 45:
                剩余, 上限 = int(中[1]), int(中[2])
                if 上限 <= 0 or 剩余 > 上限 or (名 in (想换, 多的换) and 上限 != 每周限额):
                    return None
                候选.append(((int(x), int(y) + 85), 剩余))
    return 候选[0] if len(候选) == 1 else None


def 确认窗价格(图像, 文字们, 名: str) -> int | None:
    """「购买1x研究药水？」＋价格＋奖章图标都对，返回价格。"""
    if getattr(图像, "shape", ())[:2] != (600, 800):
        return None
    if any(匹配真钱价格(文, 严格=True) for 文, _ in 文字们):
        return None
    if not any("购买商品" in 文 and 165 <= y <= 210 for 文, (_, y) in 文字们):
        return None
    问 = [文 for 文, (x, y) in 文字们 if 250 <= y <= 310 and 250 <= x <= 550]
    if len(问) != 1 or re.sub(r"[？?\s]", "", 问[0]).lower() != f"购买1x{名}":
        return None
    # 12/19 06:43 实机把「200」读成「200.」，没敢点；末尾多出来的标点去掉再认
    价 = [
        int(数) for 文, (x, y) in 文字们
        if 340 <= x <= 420 and 360 <= y <= 396 and re.fullmatch(r"\d{2,4}", 数 := 文.strip(".,·。、'"))
    ]
    色 = cv2.cvtColor(图像[355:405, 408:452], cv2.COLOR_BGR2HSV)
    奖章 = (色[:, :, 0] >= 95) & (色[:, :, 0] <= 130) & (色[:, :, 1] >= 20) & (色[:, :, 1] <= 130) & (色[:, :, 2] >= 110)
    # 实机：奖章图标 0.41；宝石按钮 0.00
    return 价[0] if len(价) == 1 and float(奖章.mean()) >= 0.25 else None


def _点(上下文, 点, 等: int) -> bool:
    if _停止(上下文) or 上下文.点击已确认安全按钮(int(点[0]), int(点[1])) is False:
        return False
    上下文.脚本延时(等)
    return True


def _停止(上下文):
    事件 = getattr(上下文, "停止事件", None)
    return 事件 is not None and 事件.is_set()


def _回到开头(上下文, 读):
    """购买后卡片可能重排。反向拖动到顶部，随后重新找货，不沿用购买前的坐标。"""
    前页 = None
    起, 终, 时长 = 翻页
    for _ in range(最多翻几次 + 1):
        if _停止(上下文):
            return False
        _, 字 = 读(上下文)
        if not any(文 == "每周精选" and y <= 90 for 文, (_, y) in 字) or 余额(字) is None:
            return False
        页 = [(文, round(y / 5)) for 文, (x,y) in 字 if x>=230 and 110<=y<=565]
        if 页 and 页 == 前页:
            return 是奖章栏(字)
        前页 = 页
        if _停止(上下文):
            return False
        上下文.鼠标._设备.滑动(终, 起, 时长)
        上下文.脚本延时(1500)
    return False


def _翻到(上下文, 读, 名: str):
    """往下翻到这样货；返回 (点哪里, 还能换几瓶)，翻完没有返回 None。"""
    上一页 = None
    for 次 in range(最多翻几次 + 1):
        if _停止(上下文):
            return None
        _, 文字们 = 读(上下文)
        if not any(文 == "每周精选" and y <= 90 for 文, (_, y) in 文字们):
            return None
        这一页 = [(文, round(y)) for 文, (x, y) in 文字们 if x >= 230 and 110 <= y <= 565]
        if 这一页 == 上一页:         # 滑不动了，到底了
            return None
        上一页 = 这一页
        货 = 找货(文字们, 名)
        if 货 is not None or 次 == 最多翻几次:
            return 货
        上下文.鼠标._设备.滑动(*翻页)
        上下文.脚本延时(1500)
    return None


def _战宠还要升() -> bool:
    """有战宠没满级才换；没档案就不换。"""
    from 模块 import 账号档案

    try:
        档 = 账号档案.读取最新()
        return bool(档) and any(项.还差 > 0 for 项 in 档.某类("战宠"))
    except Exception:
        记录当前异常()
        return False


def _换这种(上下文, 名: str, 预留奖章: int, 记, *, 接着换: bool = False):
    """在已经开着的奖章栏里换一种药水。返回 (换了几瓶, 剩多少奖章, 是不是因为预留停手, 提前收场的返回值)。"""
    from 任务流程.日常.面板工具 import 读页面 as _读, 关到主页

    def 中止(说明):
        上下文.置脚本状态(f"奖章换药水：{说明}，停止兑换")
        if not _停止(上下文):
            关到主页(上下文)
        return False

    换了, 剩, 因预留停手 = 0, None, False
    while 换了 < 每次最多:
        # 刚换完多半还在这一页（12/22 实机翻回顶部再翻下来，一瓶白花 60 秒）；位置和名字都重新读，不沿用旧坐标。
        货 = 找货(_读(上下文)[1], 名) if 换了 or 接着换 else None
        if 货 is None:
            if (换了 or 接着换) and not _回到开头(上下文, _读):
                关到主页(上下文)
                return 换了, 剩, False, 记(7200, f"换了 {换了} 瓶{名}，未确认奖章栏顶部，稍后复查")
            货 = _翻到(上下文, _读, 名)
        if 货 is None:
            if 接着换:
                break
            关到主页(上下文)
            return 换了, 剩, False, 记(2 * 3600, f"没翻到{名}，2 小时后再看" if not 换了 else f"换了 {换了} 瓶{名}")
        点, 还能换 = 货
        _, 文字们 = _读(上下文)
        有 = 余额(文字们)
        if not 是奖章栏(文字们) or 找货(文字们, 名) != 货 or (换了 and 有 != 剩):
            关到主页(上下文)
            return 换了, 剩, False, 记(7200, f"换了 {换了} 瓶{名}，商品位置或余额变化，稍后复查")
        if 有 is None:
            return 换了, 剩, False, 中止("未读到唯一的奖章余额")
        剩 = 有
        if 还能换 <= 0 or 有 < 100:
            break
        if 预留奖章 > 0 and 有 - 100 < 预留奖章:
            因预留停手 = True
            break
        if not _点(上下文, 点, 1500):
            return 换了, 剩, False, 中止("商品点击未通过")
        图像, 文字们 = _读(上下文)
        价 = 确认窗价格(图像, 文字们, 名)
        if 价 is None or not 0 < 价 <= 最高单价 or 价 > 有 or (预留奖章 > 0 and 有 - 价 < 预留奖章):
            因预留 = 价 is not None and 0 < 价 <= 最高单价 and 预留奖章 > 0 and 有 - 价 < 预留奖章
            买不起 = 价 is not None and 有 < 价 <= 最高单价
            _点(上下文, 确认窗关闭坐标, 900)
            if 因预留:
                因预留停手 = True
                break
            if not 买不起:
                关到主页(上下文)
                上下文.置脚本状态("奖章换药水：没认清购买窗，不点")
                return 换了, 剩, False, False
            break
        if not _点(上下文, 确认按钮坐标, 2200):
            return 换了, 剩, False, 中止("确认点击未通过")
        _, 文字们 = _读(上下文)
        新 = 余额(文字们)
        if 新 != 有 - 价:
            关到主页(上下文)
            上下文.置脚本状态(f"奖章换药水：点了购买，奖章 {有} → {新}，对不上 {价}，先停下")
            return 换了, 剩, False, False
        换了, 剩 = 换了 + 1, 新
        if 换了 == 1:
            # 同一轮托管已经读过旧账本。只清数据库冷却仍会被上次成功的计划拦截。
            日常公共.写入任务记录(上下文.数据库, "magic_potions", {"下次检查时间": 0, "马上做": True})
        上下文.置脚本状态(f"奖章换药水：换到 1 瓶{名}，奖章 {有} → {新}")
        if 还能换 == 1 or 新 < 100 or (预留奖章 > 0 and 新 - 100 < 预留奖章):
            if 预留奖章 > 0 and 还能换 > 1 and 新 - 100 < 预留奖章:
                因预留停手 = True
            break
    return 换了, 剩, 因预留停手, None


def 换药水(上下文) -> bool:
    from 模块 import 账号模式
    from 任务流程.日常.面板工具 import 打开入口 as _打开, 读页面 as _读, 关到主页, 有标题

    def 记(秒: float, 说明: str) -> bool:
        日常公共.写入任务记录(上下文.数据库, 任务键, {"下次检查时间": time.time() + 秒, "上次": 说明})
        上下文.置脚本状态(f"奖章换药水：{说明}")
        setattr(上下文, "_最近日常说明", f"奖章换药水：{说明}")
        return True

    if not 账号模式.可以升王(getattr(上下文, "账号模式", None)):
        return 记(24 * 3600, "只给新手号自动换，大号的奖章由用户自己决定")
    if not _打开(上下文, "商人帐篷"):
        return False
    _, 文字们 = _读(上下文)
    if not 有标题(文字们, "每周精选", 90):
        上下文.置脚本状态("奖章换药水：没读到「每周精选」，跳过")
        return False
    刷新 = 距刷新秒(文字们) or 24 * 3600
    栏 = next(((x, y) for 文, (x, y) in 文字们 if "奖章" in 文 and x <= 220 and 170 <= y <= 235), None)
    if 栏 is None or not _点(上下文, 栏, 1500):
        上下文.置脚本状态("奖章换药水：没看到「突袭奖章」栏，跳过")
        return False
    _, 文字们 = _读(上下文)
    if not 是奖章栏(文字们):
        关到主页(上下文)
        上下文.置脚本状态("奖章换药水：没进到奖章栏，跳过")
        return False

    预留奖章 = max(0, int(getattr(getattr(上下文, "设置", None), "突袭奖章援军预留", 0) or 0))
    换了, 剩, 因预留停手, 收场 = _换这种(上下文, 想换, 预留奖章, 记)
    if 收场 is not None:
        return 收场
    多换 = 0
    多留 = 预留奖章 + 每周限额 * 200
    if not 因预留停手 and (剩 or 0) - 200 >= 多留 and _战宠还要升():
        多换, 新剩, _, 收场 = _换这种(上下文, 多的换, 多留, 记, 接着换=True)
        if 收场 is not None:
            return 收场
        剩 = 剩 if 新剩 is None else 新剩
    关到主页(上下文)
    尾注 = (
        f"按设定留足 {预留奖章} 奖章给排位/部落战换援军"
        if 因预留停手
        else "不够再换" if (剩 or 0) < 200
        else "其余留给援军和下周的研究药水" if 多换
        else "这周换满了"
    )
    return 记(
        min(刷新 + 600, 24 * 3600),
        (f"换了 {换了} 瓶{想换}，" if 换了 else "") + (f"换了 {多换} 瓶{多的换}，" if 多换 else "") + f"奖章还有 {剩}，{尾注}",
    )
