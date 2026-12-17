"""rc182 #5：外围资源打光后提前安全撤退（默认关闭）。

只在主世界资源模式、开关开启、全部单位已投放、观测期已过、可掠夺资源
不再下降（推进停滞）时触发；执行严格两步：

1. 新帧确认页面仍是“战斗中”且非结算，用现有放弃按钮定位（模板或战斗页
   红色几何）点击一次“结束战斗”；
2. 取新帧，只在中央确认框同时具备绿色确定 + 橙色取消、且中央区域零宝石
   模板、OCR 零危险词时点击一次“确定”。任何一步不满足即中止提前撤退，
   交回原有自然等待；之后统一走 ``等待回营地按钮出现`` 的结算确认、结果
   记录与主页复核（现有结算锁），本模块不发送 ESC、不点结算页任何按钮。
"""

from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import re
import time
from dataclasses import dataclass, field

import numpy as np

# 敌方可掠夺资源栏（与搜索页同一 800×600 逻辑区域）
可掠夺资源区域 = (14, 67, 151, 190)

确认框危险词 = (
    "宝石", "購買", "购买", "跳过", "跳過", "立即完成", "免费", "免費",
    "通行证", "通行證", "商店", "gem", "buy", "skip", "pass", "shop",
)


@dataclass
class 提前撤退参数:
    最短观测秒: float = 18.0
    停滞窗口秒: float = 10.0
    # 推进停滞但仍有可观剩余时，再多等这么久才撤（避免丢掉缓慢推进的收益）。
    长停滞秒: float = 25.0
    采样间隔秒: float = 2.5
    剩余比例上限: float = 0.08
    剩余绝对上限: int = 30_000
    黑油剩余上限: int = 300
    黑油剩余比例上限: float = 0.10
    停滞最大降幅比例: float = 0.015
    停滞最大摧毁增幅: int = 1
    # 摧毁率在该区间时可能再推一点就拿到 50% 星，不撤。
    保星区间: tuple[int, int] = (40, 50)
    最低投放确认率: float = 95.0
    最长监控秒: float = 170.0


@dataclass
class _样本:
    时间: float
    金币: int
    圣水: int
    黑油: int
    摧毁率: int | None

    @property
    def 主资源(self) -> int:
        return int(self.金币) + int(self.圣水)


@dataclass
class 提前撤退判定:
    """纯判定状态机，便于单测；不做任何输入。"""

    初始金币: int
    初始圣水: int
    初始黑油: int
    开始时间: float
    参数: 提前撤退参数 = field(default_factory=提前撤退参数)
    样本: list = field(default_factory=list)

    def 加入样本(self, 时间: float, 金币: int, 圣水: int, 黑油: int, 摧毁率: int | None) -> None:
        self.样本.append(_样本(float(时间), int(金币), int(圣水), int(黑油), 摧毁率))
        del self.样本[:-40]

    def 判定(self, 现在: float) -> tuple[bool, str]:
        参 = self.参数
        if 现在 - self.开始时间 < 参.最短观测秒:
            return False, "观测期未过"
        if len(self.样本) < 2:
            return False, "样本不足"
        最新 = self.样本[-1]
        if 最新.摧毁率 is not None and 参.保星区间[0] <= int(最新.摧毁率) < 参.保星区间[1]:
            return False, f"摧毁率{最新.摧毁率}%接近一星，继续等待"
        初始主资源 = max(1, self.初始金币 + self.初始圣水)
        窗口起 = [样 for 样 in self.样本 if 最新.时间 - 样.时间 >= 参.停滞窗口秒]
        if not 窗口起:
            return False, "停滞窗口未满"
        基准 = 窗口起[-1]
        降幅 = 基准.主资源 - 最新.主资源
        摧毁增幅 = (
            int(最新.摧毁率) - int(基准.摧毁率)
            if 最新.摧毁率 is not None and 基准.摧毁率 is not None
            else 0
        )
        停滞 = (
            降幅 <= 初始主资源 * 参.停滞最大降幅比例
            and 基准.黑油 - 最新.黑油 <= max(50, int(self.初始黑油 * 参.停滞最大降幅比例))
            and 摧毁增幅 <= 参.停滞最大摧毁增幅
        )
        if not 停滞:
            return False, f"仍在推进（{参.停滞窗口秒:.0f}s 降{降幅:,}，摧毁+{摧毁增幅}%）"
        近乎打光 = (
            最新.主资源 < 初始主资源 * 参.剩余比例上限
            and 最新.主资源 < 参.剩余绝对上限
            and (
                最新.黑油 < 参.黑油剩余上限
                or 最新.黑油 < max(1, self.初始黑油) * 参.黑油剩余比例上限
            )
        )
        if 近乎打光:
            return True, (
                f"外围资源已近打光（剩余金水{最新.主资源:,}/黑油{最新.黑油:,}）且"
                f"{参.停滞窗口秒:.0f}s 无推进"
            )
        停滞起 = 基准.时间
        for 样 in reversed(self.样本[:-1]):
            if 样.主资源 - 最新.主资源 > 初始主资源 * 参.停滞最大降幅比例:
                break
            if (
                最新.摧毁率 is not None
                and 样.摧毁率 is not None
                and int(最新.摧毁率) - int(样.摧毁率) > 参.停滞最大摧毁增幅
            ):
                break
            停滞起 = 样.时间
        if 最新.时间 - 停滞起 >= 参.长停滞秒:
            return True, (
                f"已连续{最新.时间 - 停滞起:.0f}s 无资源/摧毁推进"
                f"（剩余金水{最新.主资源:,}），部队已无法继续掠夺"
            )
        return False, f"停滞{最新.时间 - 停滞起:.0f}s，剩余金水{最新.主资源:,}"


def 是否启用提前撤退(上下文) -> bool:
    for 源 in (上下文, getattr(上下文, "设置", None)):
        if 源 is not None and getattr(源, "启用外围打光提前撤退", None) is True:
            return True
    数据库 = getattr(上下文, "数据库", None)
    if 数据库 is not None and callable(getattr(数据库, "获取设置", None)):
        try:
            return bool(getattr(数据库.获取设置(), "启用外围打光提前撤退", False))
        except Exception:
            记录当前异常()
            return False
    return False


def 适用本场(上下文) -> tuple[bool, str]:
    设置 = getattr(上下文, "设置", None)
    if 设置 is None:
        数据库 = getattr(上下文, "数据库", None)
        try:
            设置 = 数据库.获取设置()
        except Exception:
            记录当前异常()
            设置 = None
    if bool(getattr(设置, "是否快速刷资源", False)):
        return False, "速刷模式已有自己的放弃流程"
    try:
        from 任务流程.军队配置.阵容预设 import 生效玩法

        自动配兵, 玩法 = 生效玩法(设置, 上下文)
    except Exception:
        记录当前异常()
        自动配兵, 玩法 = False, ""
    if 自动配兵 and 玩法 not in {"资源优先", "快速速刷"}:
        return False, f"玩法{玩法}非资源模式"
    if bool(getattr(上下文, "部落竞赛冲星中", False)) or bool(getattr(上下文, "_部落竞赛任务进行中", False)):
        return False, "部落竞赛任务期间不提前撤退"
    初始 = getattr(上下文, "本场目标战利品", None) or {}
    if int(初始.get("金币", 0) or 0) + int(初始.get("圣水", 0) or 0) <= 0:
        return False, "缺少本场初始战利品"
    try:
        from 任务流程.主世界打鱼.进攻 import 进攻任务

        汇总 = 进攻任务.汇总本场投放确认率(上下文)
        确认率 = 汇总.get("总确认率")
    except Exception:
        记录当前异常()
        确认率 = None
    if 确认率 is None or float(确认率) < 提前撤退参数.最低投放确认率:
        return False, f"单位未确认全部投放（确认率{确认率}）"
    return True, ""


def 读取可掠夺资源(ocr引擎, 屏幕图像) -> tuple[int, int, int] | None:
    """OCR 读取战斗中左上剩余可掠夺资源；读不全（少于 2 行）返回 None。"""
    if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.ndim < 2:
        return None
    左, 上, 右, 下 = 可掠夺资源区域
    高, 宽 = 屏幕图像.shape[:2]
    if 高 < 下 or 宽 < 右:
        return None
    from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务

    try:
        返回 = ocr引擎(屏幕图像[上:下, 左:右])
    except Exception:
        记录当前异常()
        return None
    结果 = (返回[0] if isinstance(返回, tuple) else 返回) or []
    行 = 搜索目标敌人任务._提取资源行文本(结果)
    if len(行) < 2:
        return None

    def 数(文本):
        数字 = "".join(c for c in str(文本).replace("O", "0").replace("o", "0") if c.isdigit())
        return int(数字) if 数字 else 0

    金币 = 数(行[0])
    圣水 = 数(行[1])
    黑油 = 数(行[2]) if len(行) > 2 else 0
    return 金币, 圣水, 黑油


def 确认框安全(回营任务, 上下文, 屏幕图像) -> tuple[tuple[int, int] | None, str]:
    """第二步严检：返回可点击的确定坐标，或 (None, 原因)。"""
    点 = 回营任务._定位放弃确认按钮(屏幕图像)
    if 点 is None:
        return None, "未见绿色确定+橙色取消双按钮确认框"
    检测宝石 = getattr(上下文, "_存在中央宝石危险模板", None)
    if callable(检测宝石):
        try:
            结果 = 检测宝石(屏幕图像)
            命中 = 结果[0] if isinstance(结果, tuple) else bool(结果)
        except Exception:
            记录当前异常()
            命中 = True
        if 命中:
            return None, "确认框区域命中宝石模板"
    try:
        区域 = 屏幕图像[150:470, 150:650]
        返回 = 回营任务.ocr引擎(区域)
        OCR结果 = (返回[0] if isinstance(返回, tuple) else 返回) or []
        文本 = "".join(str(项[1]) for 项 in OCR结果 if len(项) > 1)
    except Exception:
        记录当前异常()
        文本 = ""
    规范 = re.sub(r"\s+", "", 文本).lower()
    危险 = next((词 for 词 in 确认框危险词 if 词.lower() in 规范), None)
    if 危险:
        return None, f"确认框文本含危险词“{危险}”"
    return 点, 文本[:40]


def 监控并执行提前撤退(回营任务, 上下文, 参数: 提前撤退参数 | None = None) -> str:
    """监控战斗；满足条件时执行严格两步撤退。

    返回值：``"未启用"``/``"不适用"``/``"未触发"``/``"已撤退"``/``"中止"``。
    除 ``"已撤退"`` 外，调用方照常等待自然结束；任何情况下都交回原回营链。
    """
    if not 是否启用提前撤退(上下文):
        return "未启用"
    适用, 原因 = 适用本场(上下文)
    if not 适用:
        上下文.置脚本状态(f"[提前撤退] 本场不适用：{原因}")
        return "不适用"
    参 = 参数 or 提前撤退参数()
    初始 = getattr(上下文, "本场目标战利品", None) or {}
    判定 = 提前撤退判定(
        初始金币=int(初始.get("金币", 0) or 0),
        初始圣水=int(初始.get("圣水", 0) or 0),
        初始黑油=int(初始.get("黑油", 0) or 0),
        开始时间=time.monotonic(),
        参数=参,
    )
    停止事件 = getattr(上下文, "停止事件", None)
    上次说明 = ""
    while time.monotonic() - 判定.开始时间 < 参.最长监控秒:
        if 停止事件 is not None and 停止事件.is_set():
            return "中止"
        保活 = getattr(上下文, "保活心跳", None)
        if callable(保活):
            保活("提前撤退监控")
        try:
            结果 = 上下文.识别点击画面(强制=True)
        except Exception:
            记录当前异常()
            return "未触发"
        if str(getattr(结果, "页面", "") or "") != "战斗中":
            return "未触发"
        屏幕 = getattr(上下文, "_点击识别截图", None)
        if not isinstance(屏幕, np.ndarray):
            try:
                屏幕 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
            except Exception:
                记录当前异常()
                return "未触发"
        读数 = 读取可掠夺资源(回营任务.ocr引擎, 屏幕)
        摧毁率 = None
        try:
            摧毁率 = 回营任务._等待中更新实时摧毁率(上下文, 屏幕)
        except Exception:
            记录当前异常()
            摧毁率 = None
        if 读数 is not None:
            判定.加入样本(time.monotonic(), *读数, 摧毁率)
            触发, 说明 = 判定.判定(time.monotonic())
            if 说明 != 上次说明 and ("停滞" in 说明 or 触发):
                上下文.置脚本状态(f"[提前撤退] {说明}", 30)
                上次说明 = 说明
            if 触发:
                return _执行两步撤退(回营任务, 上下文, 说明)
        上下文.脚本延时(int(参.采样间隔秒 * 1000))
    return "未触发"


def _执行两步撤退(回营任务, 上下文, 说明: str) -> str:
    # 第一步前再用新帧确认仍在战斗中，结算已出现时绝不点击。
    try:
        结果 = 上下文.识别点击画面(强制=True)
    except Exception:
        记录当前异常()
        return "中止"
    if str(getattr(结果, "页面", "") or "") != "战斗中":
        上下文.置脚本状态("[提前撤退] 点击前画面已非战斗中，放弃提前撤退")
        return "中止"
    上下文.置脚本状态(f"[提前撤退] 触发：{说明}；第1步点击结束战斗")
    if not 回营任务.点击放弃战斗按钮(上下文):
        上下文.置脚本状态("[提前撤退] 未能安全定位结束战斗按钮，交回自然等待")
        return "中止"
    if 回营任务._当前已确认结算页(上下文):
        上下文.置脚本状态("[提前撤退] 第1步后战斗已进入结算页，跳过确认直接回营")
        return "已撤退"
    for 序号 in range(2):
        上下文.脚本延时(400)
        try:
            屏幕 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
        except TypeError:
            屏幕 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
        点, 原因 = 确认框安全(回营任务, 上下文, 屏幕)
        if 点 is None:
            if 回营任务._当前已确认结算页(上下文):
                return "已撤退"
            上下文.置脚本状态(f"[提前撤退] 第2步确认框未通过严检（{原因}），第{序号 + 1}/2次")
            continue
        上下文.置脚本状态(f"[提前撤退] 第2步确认框通过严检（{原因}），点击确定{点[0]},{点[1]}")
        专用点击 = getattr(上下文, "点击已确认安全按钮", None)
        if callable(专用点击):
            已点 = bool(专用点击(点[0], 点[1], 延时=100))
        else:
            已点 = 上下文.点击(点[0], 点[1]) is not False
        if 已点:
            上下文._本场提前撤退 = True
            return "已撤退"
        return "中止"
    上下文.置脚本状态("[提前撤退] 确认框两次严检未通过，不点击确定，交回自然等待")
    return "中止"
