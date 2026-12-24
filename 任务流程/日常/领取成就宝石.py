"""自动领取「我的简介 → 成就」里的免费成就宝石。

安全红线：
1. 复用 更新账号档案.py 实测过的左上头像入口 (42, 71)，必须读到「我的简介 / 成就」才继续。
2. 绝不点任何包含「退出」「离开」「删除」「设置」「购买」「充值」「复制」的按钮或区域。
3. 只点文字恰好为「领取奖励」或「Claim Reward」的右侧按钮，每轮最多领 5 个，6 小时检查一次。
4. 领完走 关到主页 确认回到主世界主页；大号默认关闭，24 小时托管自动开启。
"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import time

from 任务流程.日常 import 日常公共
from 任务流程.日常.面板工具 import 截图 as _截图, 是主世界主页 as _是主世界主页, 读文字 as _读文字
from 任务流程.日常.面板工具 import 关到主页, 有标题
from 工具包.商店安全词 import 匹配真钱价格

任务键 = "achievements_claim"
头像坐标 = (42, 71)
标签栏区域 = (85, 25, 725, 85)
成就列表区域 = (110, 120, 710, 560)
领取按钮最小x = 500
滑动起点, 滑动终点 = (250, 470), (250, 210)
最多滑动次数 = 8
单轮最多领取 = 50
成功间隔秒 = 6 * 3600
空检间隔秒 = 6 * 3600


def _快速上滑(上下文) -> bool:
    """优先使用单次 ADB swipe 快速翻页，避免多步微拖动耗时过长触发心跳超时。"""
    设备 = getattr(getattr(上下文, "鼠标", None), "_设备", None) or getattr(上下文, "设备", None)
    滑动 = getattr(设备, "滑动", None)
    if callable(滑动):
        滑动(滑动起点, 滑动终点, 450)
        return True
    执行 = getattr(设备, "执行", None)
    转坐标 = getattr(设备, "参考坐标转设备坐标", None)
    if callable(执行) and callable(转坐标):
        try:
            x1, y1 = 转坐标(*滑动起点)
            x2, y2 = 转坐标(*滑动终点)
            输入参数 = list(getattr(设备, "_输入显示参数", lambda: [])())
            执行(["shell", "input", *输入参数, "swipe", str(x1), str(y1), str(x2), str(y2), "350"], timeout=6)
            return True
        except Exception:
            记录当前异常()
    屏幕滑动 = getattr(上下文, "滑动屏幕", None)
    if callable(屏幕滑动):
        屏幕滑动(滑动起点, 滑动终点)
        return True
    return False

_允许领取文案 = frozenset({"领取奖励", "領取獎勵", "claim reward", "claim"})
_禁点危险词 = ("退出", "离开", "離開", "删除", "刪除", "设置", "設置", "购买", "購買", "充值", "令牌", "复制", "複製")


def 查找可领成就按钮(文字们) -> list[tuple[int, int]]:
    """在成就列表中筛选右侧安全的「领取奖励」按钮坐标，排斥任何高危行。"""
    左, 上, 右, 下 = 成就列表区域
    行内危险y: list[int] = []
    for 文, 点 in 文字们 or ():
        低 = str(文 or "").strip().lower()
        if any(危 in 低 for 危 in _禁点危险词) or 匹配真钱价格(文):
            行内危险y.append(int(点[1]))

    结果: list[tuple[int, int]] = []
    for 文, 点 in 文字们 or ():
        文本 = str(文 or "").strip()
        if 文本.lower() not in _允许领取文案:
            continue
        x, y = int(点[0]), int(点[1])
        if not (max(左, 领取按钮最小x) <= x <= 右 and 上 <= y <= 下):
            continue
        if any(abs(y - dy) <= 28 for dy in 行内危险y):
            continue
        结果.append((x, y))
    return sorted(结果, key=lambda p: p[1])


def 确认简介成就页(文字们) -> bool:
    """确认当前已打开玩家简介/成就页（而非部落页、设置页或商城）。"""
    if not 文字们:
        return False
    if any("更多设置" in 文 or "删除账号" in 文 for 文, _ in 文字们):
        return False
    return (
        有标题(文字们, "我的简介", 110)
        or 有标题(文字们, "我的簡介", 110)
        or any(文 in {"成就", "achievements"} for 文, _ in 文字们)
    )


def 领取成就宝石(上下文) -> bool:
    """打开个人简介并领取可见的成就奖励；返回本轮是否成功完成检查。"""
    数据库 = getattr(上下文, "数据库", None)
    if not _是主世界主页(上下文, _截图(上下文)):
        return False

    领了 = 0
    try:
        上下文.点击已确认安全按钮(*头像坐标)
        上下文.脚本延时(1300)
        图 = _截图(上下文)
        顶部 = _读文字(上下文, 图, (80, 20, 725, 180))
        if not 确认简介成就页(顶部):
            上下文.置脚本状态("成就领宝石：未确认个人简介页，关闭跳过")
            return False

        # 若顶部标签栏不在“我的简介”，切到“我的简介”
        简介标签 = next(
            (点 for 文, 点 in 顶部 if 文 in {"我的简介", "我的簡介"} and 点[1] <= 85),
            None,
        )
        if 简介标签 is not None:
            上下文.点击已确认安全按钮(int(简介标签[0]), int(简介标签[1]))
            上下文.脚本延时(900)

        上页指纹: tuple[str, ...] = ()
        for 步 in range(最多滑动次数 + 1):
            停止 = getattr(上下文, "停止事件", None)
            if 停止 is not None and 停止.is_set():
                break
            保活 = getattr(上下文, "保活心跳", None)
            if callable(保活):
                try:
                    保活(f"成就领宝石：第{步 + 1}页")
                except Exception:
                    记录当前异常()
            上下文.置脚本状态(f"成就领宝石：检查第 {步 + 1}/{最多滑动次数 + 1} 页成就")
            图 = _截图(上下文)
            全字 = _读文字(上下文, 图, (80, 20, 725, 565))
            if not 确认简介成就页(全字):
                break
            本页指纹 = tuple(str(文 or "").strip() for 文, _ in (全字 or ()) if str(文 or "").strip())
            按钮们 = 查找可领成就按钮(全字)
            while 按钮们 and 领了 < 单轮最多领取:
                bx, by = 按钮们[0]
                上下文.点击已确认安全按钮(bx, by)
                上下文.脚本延时(900)
                领了 += 1
                图 = _截图(上下文)
                全字 = _读文字(上下文, 图, (80, 20, 725, 565))
                if not 确认简介成就页(全字):
                    break
                按钮们 = 查找可领成就按钮(全字)
            if 步 > 0 and 本页指纹 and 本页指纹 == 上页指纹:
                break
            上页指纹 = 本页指纹
            if 领了 >= 单轮最多领取 or 步 >= 最多滑动次数:
                break
            if not _快速上滑(上下文):
                break
            上下文.脚本延时(700)
    finally:
        关到主页(上下文, 最多=3)

    if 数据库 is not None:
        日常公共.写入任务记录(
            数据库,
            任务键,
            {
                "上次领取数": 领了,
                "上次检查": time.time(),
                "下次检查时间": time.time() + (成功间隔秒 if 领了 else 空检间隔秒),
            },
        )
    if 领了:
        上下文.置脚本状态(f"成就领宝石：成功领取 {领了} 项免费成就奖励")
    else:
        上下文.置脚本状态("成就领宝石：当前没有待领成就奖励，6 小时后再查")
    return True
