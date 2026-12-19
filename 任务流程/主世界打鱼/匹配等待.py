"""游戏匹配对手卡住时怎么办（rc296）。

12/18 23:22 点「下一个」后停在「搜索对手…」云层 12 分钟，程序等 3 分钟就整个停机。
统计 457 次「下一个」：中位 2 秒、最长 16 秒。等得明显过久就点云层页左下的「回营」
（旧版是底部「取消」），回主页重新开始，这时还没开打，不损失任何东西。
"""
from __future__ import annotations

from collections import deque

import cv2

from 工具包.异常记录 import 记录当前异常

最近等待秒: deque[float] = deque(maxlen=20)
最少样本 = 8
最短上限秒 = 60.0
连续卡住上限 = 3          # 连着卡这么多次就交给原来的停机/恢复流程
_危险词 = ("宝石", "寶石", "商店", "购买", "購買", "立即", "shop")
# (800×600 区域, 认的字)：左下「回营」、底部正中「取消」。
_按钮 = (
    ((0, 470, 110, 600), ("回营", "回營", "returnhome")),
    ((260, 460, 540, 590), ("取消", "cancel")),
)


def 记一次(秒: float) -> None:
    """顺利等到对手才记；平常就慢的号（高杯段）因此会自动放宽上限。"""
    最近等待秒.append(max(0.0, float(秒)))


def 最长等待(默认秒: float) -> float:
    """平常最慢那次的 4 倍，夹在 60 秒和默认上限之间；样本不够用默认上限。"""
    if len(最近等待秒) < 最少样本:
        return float(默认秒)
    return min(float(默认秒), max(最短上限秒, 4.0 * max(最近等待秒)))


def 找返回按钮(图, 识别文字) -> tuple[int, int, str] | None:
    """只认等待页上写着「回营」或「取消」的按钮；附近有宝石、商店字样就不认。"""
    for (x1, y1, x2, y2), 词表 in _按钮:
        # 字只有十几像素高，原大偶尔读不出来，放大两倍再认。
        返回 = 识别文字(cv2.resize(图[y1:y2, x1:x2], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC))
        项们 = (返回[0] if isinstance(返回, tuple) else 返回) or []
        文们 = [str(项[1] or "").replace(" ", "").lower() for 项 in 项们 if len(项) >= 2]
        if any(词 in 文 for 词 in _危险词 for 文 in 文们):
            continue
        for 项, 文 in zip([项 for 项 in 项们 if len(项) >= 2], 文们):
            if 文 in 词表:
                xs, ys = [点[0] for 点 in 项[0]], [点[1] for 点 in 项[0]]
                return x1 + round((min(xs) + max(xs)) / 4), y1 + round((min(ys) + max(ys)) / 4), str(项[1])
    return None


def 从匹配等待页回营(上下文, 等了秒: float) -> bool:
    """确认还停在匹配等待页、找到返回按钮才点，并等到主世界主页。成功返回 True。"""
    from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务

    try:
        次数 = int(getattr(上下文, "_连续匹配卡住次数", 0) or 0) + 1
        取引擎 = getattr(上下文, "获取OCR引擎", None)
        点安全 = getattr(上下文, "点击已确认安全按钮", None)
        if not callable(取引擎) or not callable(点安全):
            return False
        图 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
        if 图 is None or not 搜索目标敌人任务._是匹配等待页(图):
            return False
        按钮 = 找返回按钮(图, 取引擎())
        if 按钮 is None:
            上下文.置脚本状态("匹配卡住，但没认出「回营」或「取消」，不点击")
            return False
        上下文.置脚本状态(
            f"匹配等了 {等了秒:.0f} 秒还没有对手，点「{按钮[2]}」回主页重来（连续第 {次数} 次）"
        )
        if 点安全(按钮[0], 按钮[1], 延时=1500) is False:
            return False
        if not 搜索目标敌人任务.等待搜索失效后自然回营(上下文, 60.0):
            return False
        上下文._连续匹配卡住次数 = 次数
        if 次数 >= 连续卡住上限:
            上下文._连续匹配卡住次数 = 0
            上下文.置脚本状态(f"匹配连续卡住 {次数} 次，已回主页，这次交给恢复流程")
            return False
        return True
    except Exception:
        记录当前异常()
        return False


def 仍在上场战斗(上下文, 图, 现在: float) -> bool:
    """仅在成功点过重新登入后的短窗口内识别。提示只能阻止输入。"""
    截止 = getattr(上下文, "_重连复核截止", 0)
    if type(截止) not in (int, float) or 现在 >= 截止:
        return False
    try:
        返回 = 上下文.获取OCR引擎()(图[95:500, 50:750])
        项们 = (返回[0] if isinstance(返回, tuple) else 返回) or []
        文 = "".join(str(项[1]) for 项 in 项们 if len(项) >= 2)
    except Exception:
        return False
    文 = "".join(文.split()).lower().translate(str.maketrans(
        "場戰鬥結束進對搜尋請後開敵擊", "场战斗结束进对搜寻请后开敌击"
    ))
    if any(词 in 文 for 词 in _危险词):
        return False
    if "previousbattle" in 文:
        return "wait" in 文 and ("finish" in 文 or "end" in 文)
    上场 = any(词 in 文 for 词 in ("上一场", "上场战斗", "上一局", "上一次进攻", "上一次战斗"))
    等待 = any(词 in 文 for 词 in ("等待", "请等", "才能", "仍在进行", "尚未结束", "还未结束"))
    return 上场 and 等待 and any(词 in 文 for 词 in ("战斗", "进攻", "搜索对手", "搜寻对手"))


def 处理上场等待(上下文, 图, 现在: float) -> str | None:
    if not 仍在上场战斗(上下文, 图, 现在):
        return None
    from 任务流程.主世界打鱼.打开进攻页面 import 打开进攻页面任务

    上下文.置脚本状态("断线重连后上一场战斗尚未结束，等待重新匹配，不点击")
    if 打开进攻页面任务._确认主世界主页(上下文):
        请求 = getattr(上下文, "请求任务计划等待", None)
        if callable(请求):
            请求(30, "等待上一场战斗结束")
        else:
            上下文.脚本延时(30000)
        上下文._搜索阶段自然回营 = True
        return "已回营"
    上下文.脚本延时(1500)
    return "等待"
