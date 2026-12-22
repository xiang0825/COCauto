"""黑油快满时自动启用超级兵，并让它进阵容比较（只给新手号；2026-12-22 用户同意开）。

启用一种花 25,000 黑油，有效 3 天，最多同时两种。黑油满着也是白白溢出，换成战力，
顺便试出超级兵阵容的胜率；试完不如现在的阵容就不再续。

实机（12/22 13:40，800×600）：主世界左上角的强化炉 → 超级兵列表（红色标题的能启用，灰的没解锁）
→ 点卡片开「10级超级飞龙」窗：左边「启用 超级药水」，右边绿底「启用 25000」（黑油）→
「将飞龙强化为超级飞龙？强化有效时间为3天。」＋绿底「25000」。价格不是 25000 的一律不点。
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import re
import time

import cv2
import numpy as np

from 工具包.商店安全词 import 匹配真钱价格
from 工具包.异常记录 import 记录当前异常
from 任务流程.日常 import 日常公共
from 任务流程.日常.建筑之锤 import _蓝绿占比
from 任务流程.日常.战斗糕点 import _截图, _读文字
from 任务流程.日常.魔法物品 import 全屏

任务键 = "super_troop"
花费 = 25_000
有效秒 = 3 * 86400
# 想启用的超级兵 → 普通兵（写在确认窗里）。只列有阵容、有卡片模板的。
可启用 = {"超级飞龙": "飞龙"}
启用按钮区域 = (498, 487, 623, 560)
启用按钮坐标 = (560, 522)
确认按钮区域 = (322, 408, 466, 492)
确认按钮坐标 = (394, 450)
确认窗关闭坐标 = (587, 105)
兵种窗关闭坐标 = (708, 47)
列表关闭坐标 = (683, 57)              # 这个红叉比别的窗大一号，通用的关窗认不出
主页找炉区域 = (72, 33, 480, 500)
小屋最低分 = 0.70               # 炉子冒火时小屋被烟挡一点，最低见过 0.704；夜世界不会走到这里
黑油快满比例 = 0.85
常用时至少留黑油 = 80_000               # 它就是最好的阵容时，不等黑油满也续，但给升王留一笔


# ------------------------------------------------------------------ 状态

def 生效中(数据库, 现在: float | None = None, 至少还剩秒: float = 900.0) -> set[str]:
    """现在能用的超级兵。快到期的不算，免得配好兵开打时失效。"""
    现在 = time.time() if 现在 is None else 现在
    try:
        表 = 日常公共.读取任务记录(数据库, 任务键).get("到期") or {}
        return {str(名) for 名, 到期 in 表.items() if float(到期 or 0) - 现在 > 至少还剩秒}
    except Exception:
        记录当前异常()
        return set()


def 用它的阵容(兵: str) -> list[str]:
    from 任务流程.军队配置 import 阵容预设

    return [预.名称 for 预 in 阵容预设.预设列表 if 兵 in 预.关键兵种]


def 该启用哪个(数据库, 黑油: int, 上限: int, 现在: float | None = None) -> tuple[str, str]:
    """返回 (超级兵, 理由)；不用启用返回 ("", 原因)。"""
    from 模块.学习 import 配兵探索

    现在 = time.time() if 现在 is None else 现在
    有 = 生效中(数据库, 现在)
    节点 = 配兵探索.读取探索状态(数据库).get("主世界") or {}
    统计 = 节点.get("阵容统计") or {}
    # 超级兵一到期，它的阵容就不在候选里，「锁定最佳」会换成别的；所以按战绩自己排，不看那个字段。
    少拿 = 配兵探索.打强敌少拿几星(统计)
    试满 = {名: 配兵探索.公平均星(项, 少拿) for 名, 项 in 统计.items()
            if int((项 or {}).get("场次") or 0) >= 配兵探索.默认试打场次}
    最佳 = max(试满, key=试满.get, default="")
    快满 = 上限 > 0 and 黑油 >= 黑油快满比例 * 上限
    原因 = "没有合适的超级兵"
    for 兵 in 可启用:
        if 兵 in 有:
            原因 = f"{兵}还在生效"
            continue
        阵容们 = 用它的阵容(兵)
        if 最佳 in 阵容们:
            if 黑油 >= 花费 + 常用时至少留黑油:
                return 兵, f"【{最佳}】是现在最好的阵容"
            原因 = "黑油不够，先攒着"
            continue
        没试完 = [名 for 名 in 阵容们 if int((统计.get(名) or {}).get("场次") or 0) < 配兵探索.默认试打场次
                 and not _试输了(名, 统计.get(名) or {}, 少拿)]
        if not 没试完:
            原因 = f"{兵}试过了，不如现在的阵容"
        elif 快满:
            return 兵, "黑油快满了，拿来试试超级兵"
        else:
            原因 = "黑油还没满，先不花"
    return "", 原因


def _试输了(名: str, 项: dict, 少拿: float) -> bool:
    from 模块.学习 import 配兵探索

    场 = int(项.get("场次") or 0)
    return 场 >= 配兵探索.早退要打几场(名) and 配兵探索.公平均星(项, 少拿) < 配兵探索.默认早退均星阈值


# ------------------------------------------------------------------ 认画面

def _有真钱(文字们) -> bool:
    return any(匹配真钱价格(文, 严格=True) for 文, _ in 文字们)


def 是超级兵列表(文字们) -> bool:
    return any("强化为超级兵种" in 文 and 130 <= y <= 200 for 文, (_, y) in 文字们)


def 已启用几种(文字们) -> tuple[int, int] | None:
    for 文, (x, y) in 文字们:
        中 = re.fullmatch(r"([0-9])/([1-9])", 文)
        if 中 and 100 <= x <= 180 and 35 <= y <= 75:
            return int(中[1]), int(中[2])
    return None


def 找卡片(图像, 文字们, 兵: str) -> tuple[int, int] | None:
    """列表里标题是红色（能启用）的那张卡；灰色标题是没解锁。"""
    for 文, (x, y) in 文字们:
        if 文 != 兵 or not 110 <= x <= 690 or not 225 <= y <= 515:
            continue
        块 = cv2.cvtColor(图像[y - 14:y - 8, x - 40:x + 40], cv2.COLOR_BGR2HSV)
        红 = ((块[..., 0] <= 6) | (块[..., 0] >= 172)) & (块[..., 1] > 140)
        return (x, min(y + 35, 535)) if 红.size and float(红.mean()) >= 0.8 else None
    return None


def _绿底写着价格(图像, 文字们, 区域) -> bool:
    左, 上, 右, 下 = 区域
    蓝, 绿 = _蓝绿占比(图像, 区域)
    价 = [int(数) for 文, (x, y) in 文字们 if 左 <= x <= 右 and 上 <= y <= 下
         and (数 := re.sub(r"[ ,.]", "", 文)).isdigit()]
    return 绿 >= 0.55 and 蓝 <= 0.03 and 价 == [花费]


def 启用窗对得上(图像, 文字们, 兵: str) -> bool:
    """「10级超级飞龙」窗，右边绿底「启用 25000」，有效时间 3 天。"""
    if _有真钱(文字们) or not any(re.fullmatch(rf"\d+[级級]{re.escape(兵)}", 文) and y <= 80 for 文, (_, y) in 文字们):
        return False
    左, 上, 右, 下 = 启用按钮区域
    有启用 = any(文 == "启用" and 左 <= x <= 右 and 上 <= y <= 下 for 文, (x, y) in 文字们)
    return 有启用 and _绿底写着价格(图像, 文字们, 启用按钮区域)


def 是兵种窗(文字们) -> bool:
    return any(re.fullmatch(r"\d+[级級][\u4e00-\u9fff]{2,6}", 文) and 300 <= x <= 500 and y <= 80 for 文, (x, y) in 文字们)


def 已启用剩余秒(文字们, 兵: str) -> int | None:
    """「10级超级飞龙」窗里按钮写「取消」、右边写着「2天23小时26分钟」＝已经启用。这个「取消」绝不能点。"""
    from 模块.托管巡检日志 import 解析剩余时长秒

    if not any(re.fullmatch(rf"\d+[级級]{re.escape(兵)}", 文) and y <= 80 for 文, (_, y) in 文字们):
        return None
    左, 上, 右, 下 = 启用按钮区域
    if not any(文 == "取消" and 左 <= x <= 右 and 上 <= y <= 下 for 文, (x, y) in 文字们):
        return None
    秒 = next((秒 for 文, (x, y) in 文字们 if 右 < x <= 735 and 520 <= y <= 560
             and (秒 := 解析剩余时长秒(文))), None)
    return 秒 if 秒 is not None and 秒 <= 有效秒 else None


def 确认窗对得上(图像, 文字们, 兵: str) -> bool:
    全文 = "".join(文 for 文, (x, y) in 文字们 if 190 <= x <= 610 and 300 <= y <= 390)
    if _有真钱(文字们) or "宝石" in 全文:
        return False
    return f"强化为{兵}" in 全文 and "3天" in 全文 and _绿底写着价格(图像, 文字们, 确认按钮区域)


@lru_cache(maxsize=1)
def _小屋模板():
    文件 = Path(__file__).resolve().parents[2] / "img" / "超级兵炉旁小屋.png"
    return cv2.imdecode(np.fromfile(str(文件), np.uint8), cv2.IMREAD_COLOR) if 文件.exists() else None


# ------------------------------------------------------------------ 操作

def _读(上下文):
    图 = _截图(上下文)
    return 图, _读文字(上下文, 图, 全屏)


def _点(上下文, 点, 等: int) -> bool:
    if 上下文.点击已确认安全按钮(int(点[0]), int(点[1])) is False:
        return False
    上下文.脚本延时(等)
    return True


def 找炉子(图像) -> tuple[int, int] | None:
    """主页最远视距下，靠旁边那间红顶小屋认强化炉的位置。

    炉子上的「强化」是半透明底的 14×8 像素小字，OCR 读不到，启用后还会换成倒计时；小屋不变，
    43 张历史主页截图里都在同一个相对位置。
    """
    板 = _小屋模板()
    左, 上, 右, 下 = 主页找炉区域
    块 = 图像[上:下, 左:右]
    if 板 is None or 块.shape[0] < 板.shape[0] or 块.shape[1] < 板.shape[1]:
        return None
    _, 分, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(块, 板, cv2.TM_CCOEFF_NORMED))
    点 = (左 + x - 17, 上 + y + 48)
    # 太靠左会点到聊天、战斗按钮：当作没看见，由调用方把地图往右拖。
    return 点 if 分 >= 小屋最低分 and 点[0] >= 90 else None


def _打开列表(上下文) -> bool:
    if not _关掉(上下文) or not 上下文.确保主页最远视距():
        return False
    滑动 = getattr(getattr(getattr(上下文, "鼠标", None), "_设备", None), "滑动", None)
    for 次 in range(3):
        点 = 找炉子(_截图(上下文))
        if 点 is not None and _点(上下文, 点, 1600) and 是超级兵列表(_读(上下文)[1]):
            return True
        if 次 == 2 or not callable(滑动) or not _关掉(上下文):
            return False
        滑动((420, 300), (520, 360), 500)        # 炉子在地图左上角，把镜头往左上挪一点
        上下文.脚本延时(1000)
    return False


def _关掉(上下文) -> bool:
    from 任务流程.日常.每日领取 import 关到主页

    for _ in range(4):
        字 = _读(上下文)[1]
        if 是超级兵列表(字):
            点 = 列表关闭坐标
        elif 是兵种窗(字):
            点 = 兵种窗关闭坐标
        else:
            break
        if not _点(上下文, 点, 900):
            break
    return 关到主页(上下文, 最多=4)


def 看已启用(上下文) -> dict[str, float] | None:
    """打开列表看想用的超级兵是不是已经启用（可能是自己在游戏里点的）；返回 {名: 到期时间}，没看成返回 None。"""
    if not _打开列表(上下文):
        return None
    图, 字 = _读(上下文)
    几种 = 已启用几种(字)
    if 几种 is None:
        return None
    结果: dict[str, float] = {}
    if 几种[0] == 0:
        return 结果
    for 兵 in 可启用:
        卡 = 找卡片(图, 字, 兵)
        if 卡 is None or not _点(上下文, 卡, 1500):
            continue
        秒 = 已启用剩余秒(_读(上下文)[1], 兵)
        if 秒:
            结果[兵] = time.time() + 秒
        if not _点(上下文, 兵种窗关闭坐标, 900):
            break
    return 结果


def 启用(上下文, 兵: str) -> tuple[str, int]:
    """返回（「启用了」或没成的原因, 还剩多少秒）。"""
    if not _打开列表(上下文):
        return "没找到强化炉子", 0
    图, 字 = _读(上下文)
    几种 = 已启用几种(字)
    if 几种 is None:
        return "没读到已启用几种", 0
    卡 = 找卡片(图, 字, 兵)
    if 卡 is None:
        return f"{兵}还不能启用", 0
    if not _点(上下文, 卡, 1500):
        return "点卡片被拦下", 0
    图, 字 = _读(上下文)
    剩 = 已启用剩余秒(字, 兵)
    if 剩:
        return "本来就启用着", 剩
    if 几种[0] >= 几种[1]:
        return "已经启用满了", 0
    if not 启用窗对得上(图, 字, 兵):
        return "没认清启用窗", 0
    if not _点(上下文, 启用按钮坐标, 1400):
        return "点启用被拦下", 0
    图, 字 = _读(上下文)
    if not 确认窗对得上(图, 字, 兵):
        _点(上下文, 确认窗关闭坐标, 900)
        return "没认清确认窗", 0
    if not _点(上下文, 确认按钮坐标, 2000):
        return "点确认被拦下", 0
    新 = 已启用几种(_读(上下文)[1])
    return ("启用了", 有效秒) if 新 is not None and 新[0] > 几种[0] else ("点了确认但数量没变", 0)


def 自动启用超级兵(上下文) -> bool:
    from 模块 import 账号模式
    from 模块.运行节流与复盘 import 主世界黑油上限

    库 = 上下文.数据库

    def 记(秒: float, 说明: str, 成功: bool = True, **多) -> bool:
        日常公共.写入任务记录(库, 任务键, {
            **日常公共.读取任务记录(库, 任务键), "下次检查时间": time.time() + 秒, "上次": 说明, **多})
        上下文.置脚本状态(f"超级兵：{说明}")
        setattr(上下文, "_最近日常说明", f"超级兵：{说明}")
        return 成功

    if not 账号模式.可以升王(getattr(上下文, "账号模式", None)):
        return 记(24 * 3600, "只给新手号自动启用，大号的黑油留给你自己")
    if "到期" not in 日常公共.读取任务记录(库, 任务键):
        # 第一次先看一眼：可能已经在游戏里自己启用过，那就直接拿来比胜率，不再花黑油。
        try:
            已有 = 看已启用(上下文)
        finally:
            _关掉(上下文)
        if 已有 is None:
            return 记(6 * 3600, "没打开超级兵列表", 成功=False)
        记(0, "、".join(f"{名}已经启用着" for 名 in 已有) or "现在没有启用着的", 到期=已有)
    try:
        黑油 = int(库.获取最新完整状态().状态数据["家乡资源"]["黑油"] or 0)
        上限 = int(主世界黑油上限(库, getattr(上下文.设置, "黑油储存上限", 0)) or 0)
    except Exception:
        记录当前异常()
        return 记(1800, "没读到黑油", 成功=False)
    兵, 原因 = 该启用哪个(库, 黑油, 上限)
    if not 兵:
        return 记(2 * 3600, 原因)
    上下文.置脚本状态(f"超级兵：准备启用{兵}（{原因}，黑油 {黑油:,}）")
    try:
        果, 剩 = 启用(上下文, 兵)
    finally:
        _关掉(上下文)
    if 剩:
        到期 = {**(日常公共.读取任务记录(库, 任务键).get("到期") or {}), 兵: time.time() + 剩}
        if 果 != "启用了":
            return 记(2 * 3600, f"{兵}{果}", 到期=到期)
        上下文._最近存在合法消耗 = True
        return 记(2 * 3600, f"已启用{兵}，花 {花费:,} 黑油，3 天内拿它的阵容比胜率", 到期=到期)
    if 果 == "已经启用满了":
        return 记(12 * 3600, 果)
    return 记(6 * 3600, f"{兵}没启用成（{果}）", 成功=False)
