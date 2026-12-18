"""帮手窗（帮手小屋打开后的大窗口）：读标题和状态、切换帮手、找「指派」和二次确认。

2026-12-18 实机（16 本号、19 本号布局相同，800×600 坐标）：
- 顶部标题「1级实验助手」「2级炼金术士」「建筑工人学徒（未解锁）」，约 (400,43)。
- 右下角状态：「空闲中！」「需等待：22小时59分钟」「剩余时间：59分钟58秒」「未解锁」，约 (675,515)。
- 左下 4 个头像依次是 实验助手、建筑工人学徒、炼金术士、探矿者，约 y=500。
- 实验助手/学徒页「进行中的升级」每行右边一个绿色「指派」(675,250)；
  点了弹「加速X项目？…确定要指派助手到X项目吗？」，下面有「持续指派」勾选框（不勾）和「确认」(421,478)。
- 炼金术士页点「转换」(663,439) 后弹「转换资源？您想将暗黑重油转换为金币吗？」，「确认」也在 (421,478)。
- 中下方的绿色「升级 500/1500 宝石」(500,520) 永远不点；头像最右一个 x≈328，离它 50 像素以上。
"""
from __future__ import annotations

import re

from 模块.托管巡检日志 import 解析剩余时长秒

窗口区域 = (75, 15, 740, 590)
帮手名们 = ("实验助手", "建筑工人学徒", "炼金术士", "探矿者")
头像点们 = ((120, 500), (189, 500), (258, 500), (328, 500))
状态区 = (600, 480, 740, 560)
指派区 = (600, 210, 740, 470)
确认区 = (340, 450, 500, 505)
_确认窗词 = ("确定要指派", "转换资源？", "转换资源?", "您想将", "资源将被立即转换")
_禁点词 = ("升级", "升級", "宝石", "寶石", "gem", "购买", "購買", "buy", "立即", "解锁", "解鎖", "取消")


def _在(点, 区) -> bool:
    左, 上, 右, 下 = 区
    return 左 <= 点[0] <= 右 and 上 <= 点[1] <= 下


def 读帮手窗(文字们) -> dict | None:
    """返回 {名, 状态, 剩余秒, 确认窗}；不是帮手窗返回 None。状态：空闲/等待/工作中/未解锁/未知。"""
    if not 文字们:
        return None
    名 = None
    for 文, (x, y) in 文字们:
        if y <= 75 and 250 <= x <= 560:
            名 = next((候选 for 候选 in 帮手名们 if 候选 in str(文)), None)
            if 名:
                break
    if 名 is None:
        return None
    状态字 = [str(文) for 文, 点 in 文字们 if _在(点, 状态区)]
    合 = "".join(状态字)
    标题未解锁 = any("未解锁" in str(文) for 文, (x, y) in 文字们 if y <= 75)
    if 标题未解锁 or "未解锁" in 合:
        状态 = "未解锁"
    elif "空闲" in 合:
        状态 = "空闲"
    elif "需等待" in 合:
        状态 = "等待"
    elif "剩余" in 合:
        状态 = "工作中"
    else:
        状态 = "未知"
    剩余秒 = None
    if 状态 in ("等待", "工作中"):
        剩余秒 = 解析剩余时长秒([文 for 文 in 状态字 if re.search(r"\d", 文)])
    确认窗 = any(any(词 in str(文) for 词 in _确认窗词) for 文, _ in 文字们)
    return {"名": 名, "状态": 状态, "剩余秒": 剩余秒, "确认窗": 确认窗}


def _危险词(文) -> bool:
    低 = str(文 or "").lower()
    return any(词 in 低 for 词 in _禁点词)


def 找指派按钮(文字们) -> tuple[int, int] | None:
    """空闲的实验助手/学徒页上的「指派」；有好几行时挑剩余时间最长的那行（不浪费帮手的加速时长）。"""
    窗 = 读帮手窗(文字们)
    if not 窗 or 窗["确认窗"] or 窗["状态"] != "空闲" or 窗["名"] not in ("实验助手", "建筑工人学徒"):
        return None
    候选: list[tuple[int, tuple[int, int]]] = []
    for 文, (x, y) in 文字们:
        if str(文).strip() != "指派" or not _在((x, y), 指派区):
            continue
        if any(_危险词(o文) and abs(ox - x) <= 70 and abs(oy - y) <= 25 for o文, (ox, oy) in 文字们):
            continue
        同行时长 = [
            解析剩余时长秒(str(o文)) or 0
            for o文, (ox, oy) in 文字们
            if abs(oy - y) <= 14 and 480 <= ox < x - 20 and re.search(r"\d", str(o文))
        ]
        候选.append((max(同行时长, default=0), (int(x), int(y))))
    if not 候选:
        return None
    return max(候选, key=lambda 项: (项[0], -项[1][1]))[1]


def 找确认按钮(文字们, 必含: tuple[str, ...] = ()) -> tuple[int, int] | None:
    """二次确认窗的「确认」；必须看到确认窗的问话（以及 必含 里的每个词）。"""
    if not any(any(词 in str(文) for 词 in _确认窗词) for 文, _ in 文字们):
        return None
    全文 = "".join(str(文) for 文, _ in 文字们)
    if any(词 not in 全文 for 词 in 必含):
        return None
    for 文, (x, y) in 文字们:
        if str(文).strip() in ("确认", "确定") and _在((x, y), 确认区):
            if any(_危险词(o文) and abs(ox - x) <= 70 and abs(oy - y) <= 25 for o文, (ox, oy) in 文字们):
                return None
            return int(x), int(y)
    return None


def 切到帮手(上下文, 帮手名: str, 读, 等待毫秒: int = 800) -> dict | None:
    """在帮手窗里点左下头像切到指定帮手；读(上下文) 返回 (图, 文字们)。切不到返回 None。"""
    图, 字 = 读(上下文)
    窗 = 读帮手窗(字)
    if 窗 is None:
        return None
    if 窗["名"] == 帮手名 and not 窗["确认窗"]:
        return {**窗, "文字们": 字, "图": 图}
    if 窗["确认窗"]:
        return None
    顺序 = list(range(len(头像点们)))
    if 帮手名 in 帮手名们:
        首选 = 帮手名们.index(帮手名)
        顺序.remove(首选)
        顺序.insert(0, 首选)
    for 序 in 顺序:
        上下文.点击已确认安全按钮(*头像点们[序])
        上下文.脚本延时(等待毫秒)
        图, 字 = 读(上下文)
        窗 = 读帮手窗(字)
        if 窗 is None or 窗["确认窗"]:
            return None
        if 窗["名"] == 帮手名:
            return {**窗, "文字们": 字, "图": 图}
    return None
