

from 工具包.异常记录 import 记录当前异常
import gc
import os
import queue
import random
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Tuple, Any, Optional

from 数据库.任务数据库 import 任务数据库, 玩家设置
from 核心.ADB屏幕 import ADB屏幕
from 核心.异常 import 主机内存保护暂停请求, 机器人停止请求

from 核心.键盘操作 import 键盘控制器
from 核心.鼠标操作 import 鼠标控制器
from 模块.公共 import 任务端口
from 任务流程.上下文_升级弹窗 import 升级弹窗Mixin
from 任务流程.上下文_弹窗清理 import 弹窗清理Mixin
from 任务流程.上下文_宝石护栏 import 宝石护栏Mixin


from 任务流程.上下文_公共 import (  # noqa: F401  原模块继续导出这些名字
    _延迟模块,
    _延迟导入对象,
    cv2,
    np,
    _部落竞赛安全输入页面,
    _部落竞赛关闭X不可绕过页面,
    是安全主页结果,
)

模板匹配引擎 = _延迟导入对象("模块.检测.模板匹配器", "模板匹配引擎")
生成贝塞尔轨迹 = _延迟导入对象("工具包.工具函数", "生成贝塞尔轨迹")
# 后台预热线程和任务线程可能同时第一次取 OCR 引擎：创建过程加锁，只建一套 ONNX 会话。
_OCR创建锁 = threading.Lock()



from 模块.检测.公共图像判断 import 不是游戏画面说明, 像系统画面
from 工具包.商店安全词 import _规范文本 as _规范商店危险文本  # noqa: F401  # 兼容旧模块导入路径
from 工具包.商店安全词 import 匹配商店付费危险词 as 匹配商店付费危险词  # noqa: F401  # 兼容旧模块导入路径
from 工具包.商店安全词 import 匹配领奖页危险词 as 匹配领奖页危险词  # noqa: F401  # 兼容旧模块导入路径
from 工具包.商店安全词 import 商店付费危险词_规范 as 商店付费危险词_规范  # noqa: F401  # 兼容旧模块导入路径
from 工具包.商店安全词 import 是否右侧常驻商店HUD项 as 是否右侧常驻商店HUD项  # noqa: F401  # 兼容旧模块导入路径
@dataclass
class 任务上下文(宝石护栏Mixin, 弹窗清理Mixin, 升级弹窗Mixin):
    奖励候选输入挂起上限秒 = 3.0

    数据库: 任务数据库
    消息队列: queue.Queue
    继续事件: threading.Event
    停止事件: threading.Event
    op: ADB屏幕
    设备: object  # ADB设备操作类：唯一的游戏操作通道
    键盘:键盘控制器
    鼠标:鼠标控制器
    置脚本状态:Callable
    任务计划等待秒: float = 0.0  # 当前轮任务请求的下一次检查等待时间
    内存保护标志: threading.Event = field(default_factory=threading.Event)
    续期心跳: Callable | None = None

    长时等待心跳续期间隔秒 = 25.0
    长时等待心跳超时秒 = 60.0

    # 弹窗 OCR 关键词（无类型注解：类属性，不是 dataclass 字段）；
    # 可在 资源/识别/弹窗.json 的“任务上下文”节覆盖，默认值与原内联常量一致。
    英雄详情英雄名称 = (
        "野蛮人之王", "弓箭女皇", "亡灵王子", "大守护者",
        "飞盾战神", "飞龙公爵",
    )
    英雄详情升级词 = ("升级", "升至", "正在将", "正在进行升级")
    英雄详情升级结构词 = (
        "取消", "立即完成", "剩余时间", "升级时间", "通行证",
        "加速建筑", "加速建筑工人",
    )
    活动弹窗标题词 = ("活动", "活動")
    活动弹窗内容词 = (
        "剩余时间", "剩餘時間", "部落竞赛", "部落競賽",
        "去看看", "開啟", "开启",
    )
    评分弹窗必需词 = ("部落", "GooglePlay")
    评分弹窗稍后词 = ("稍后", "稍後")
    评分弹窗按钮最低y = 300
    宝箱领奖最多点击次数 = 3
    敲宝箱最多尝试次数 = 3
    宝箱领奖继续词 = ("继续",)
    宝箱领奖危险词 = (
        "宝石", "购买", "商店", "立即完成", "充值",
        "特惠", "礼包", "gem", "gems", "shop", "buy", "store",
    )
    商店危险页关键词 = (
        "商店", "声望商店", "聲望商店", "排位声望", "超级奖牌", "超級獎牌",
        "奖牌兑换", "獎牌兌換", "制作通行证", "製作通行證", "craftpass",
        "黄金令牌", "黃金令牌", "goldpass", "限时特惠", "限時特惠",
        "矿石礼包", "礦石禮包", "礼包", "禮包", "特惠", "充值", "儲值",
        "免费", "免費", "free", "store", "shop", "bundle", "offer",
        "medal", "trader", "usd",
    )
    _商店法币价格正则 = re.compile(
        r"(?:[$¥￥€£]|usd|rmb|cny|hkd|twd)\s*\d+(?:[.,]\d+)?"
        r"|\d+(?:[.,]\d+)?\s*(?:usd|美元|人民币)",
        re.IGNORECASE,
    )
    _商店词边界英文词 = frozenset({"free", "offer", "pass", "ore"})
    无宝石商店OCR节流秒 = 2.0
    # A3/A4：新版 2★/5★ 零食包与登录 24h 魔法零食自动生效提示弹窗词表（可通过 弹窗.json 热更新）
    # 严格收窄触发词：仅匹配明确零食包/战斗糕点/胜利之星奖励/自动生效标题，排除泛词防止误判普通确认框
    零食弹窗识别词 = (
        "零食包", "魔法零食包", "魔法零食已自动生效", "魔法零食已自動生效",
        "战斗糕点", "戰鬥糕點", "部落城堡切片",
        "胜利之星奖励", "勝利之星獎勵",
        "battlebake", "clancastlecake", "magicsnack",
    )
    # 严禁包含「确定/確定/OK/继续/好的」，只允许取消或关闭
    零食弹窗安全关闭词 = (
        "取消", "关闭", "關閉", "cancel", "close",
    )
    零食弹窗禁点动作词 = (
        "确定", "確定", "ok",
        "使用", "立即使用", "确认使用", "確認使用",
        "激活", "啟用", "启用",
        "兑换", "兌換", "领取并激活", "領取並激活",
        "领取并使用", "領取並使用",
        "丢弃", "丟棄", "出售",
        "use", "activate", "redeem", "sell", "discard",
    )
    登录零食提示关键词 = (
        "魔法零食已自动生效", "魔法零食已自動生效",
        "零食包", "魔法零食包", "战斗糕点", "戰鬥糕點",
        "部落城堡切片", "battlebake", "clancastlecake", "magicsnack",
    )
    零食弹窗最大安全关闭次数 = 2
    _致命页面恢复失败关键词 = ("内存保护", "哥布林", "宝石保护")

    @property
    def 页面恢复失败(self) -> bool:
        return bool(getattr(self, "_页面恢复失败标志", False))

    @页面恢复失败.setter
    def 页面恢复失败(self, 值: bool) -> None:
        if 值:
            if not getattr(self, "_页面恢复失败标志", False) or not getattr(
                self, "_页面恢复失败记录", None
            ):
                # 300+ 处旧代码直接写布尔值；自动取调用方“文件:行号 函数”
                # 作为来源，原因取最近一条脚本状态，免改调用点即可追溯。
                self.标记页面恢复失败(
                    原因="页面恢复失败",
                    来源=self._调用方来源(),
                    致命=False,
                )
                # 旧调用点通常紧接着写一条状态说明原因，交给状态包装补记。
                self._页面恢复失败待补原因 = True
            else:
                self._页面恢复失败标志 = True
        else:
            # 旧代码的直接置 False 视为调用方已复核主页，静默强制清零。
            self.清除页面恢复失败(原因="", 强制=True)

    @staticmethod
    def _调用方来源() -> str:
        try:
            import os as _os
            import sys as _sys

            帧 = _sys._getframe(2)
            本文件 = _os.path.abspath(__file__)
            while 帧 is not None and _os.path.abspath(帧.f_code.co_filename) == 本文件 and 帧.f_code.co_name in {
                "页面恢复失败", "标记页面恢复失败", "_调用方来源",
            }:
                帧 = 帧.f_back
            if 帧 is None:
                return ""
            文件 = _os.path.basename(帧.f_code.co_filename)
            return f"{文件}:{帧.f_lineno} {帧.f_code.co_name}"
        except Exception:
            记录当前异常()
            return ""

    def _最近状态文本(self) -> str:
        文本 = getattr(self, "_最近脚本状态文本", "")
        return str(文本 or "")[:120]

    def __post_init__(self) -> None:
        """包装 ``置脚本状态``：记住最近一条状态，并把“先置标志、后写原因”
        的旧写法中紧随其后的第一条状态补记为页面恢复失败原因。
        同时在任务上下文创建时一次性锁定账号模式（默认大号，运行中途不可变）。"""
        from 模块 import 账号模式 as _账号模式

        try:
            设置对象 = self.设置
        except Exception:
            记录当前异常()
            设置对象 = None
        self._锁定账号模式 = _账号模式.当前模式(设置对象)
        self.宝石花费记录: list[dict] = []
        原始 = self.置脚本状态
        if not callable(原始) or getattr(原始, "_rc182_状态包装", False):
            return
        上下文 = self

        def 置脚本状态(文本, *参数, **关键字):
            try:
                文本串 = str(文本)
                上一条 = str(getattr(上下文, "_最近脚本状态文本", "") or "")
                上下文._最近脚本状态文本 = 文本串
                if getattr(上下文, "_页面恢复失败待补原因", False):
                    上下文._页面恢复失败待补原因 = False
                    记录 = getattr(上下文, "_页面恢复失败记录", None)
                    if isinstance(记录, dict) and getattr(上下文, "_页面恢复失败标志", False):
                        # rc377：先写原因、后立标志的地方，紧跟着的常是性能统计，那不是原因
                        不是原因 = 文本串.startswith(("[性能", "[系统观测", "[警告] 任务未完成"))
                        记录["原因"] = (上一条 if 不是原因 and 上一条 else 文本串)[:160]
                        if any(词 in 文本串 for 词 in 上下文._致命页面恢复失败关键词):
                            记录["致命"] = True
            except Exception:
                记录当前异常()
            return 原始(文本, *参数, **关键字)

        置脚本状态._rc182_状态包装 = True
        置脚本状态.原始 = 原始
        self.置脚本状态 = 置脚本状态

    def 标记页面恢复失败(
        self,
        原因: str = "页面恢复失败",
        来源: str = "",
        致命: bool = False,
    ) -> dict:
        """结构化记录页面恢复失败状态，保留来源、原因、时间与致命标记。"""
        文本原因 = str(原因 or "页面恢复失败").strip() or "页面恢复失败"
        是否致命 = bool(致命) or any(
            词 in 文本原因 for 词 in self._致命页面恢复失败关键词
        )
        记录 = {
            "原因": 文本原因,
            "来源": str(来源 or "").strip(),
            "时间": time.time(),
            # 用 perf_counter 而非 monotonic：大量单测按次数打桩 monotonic。
            "单调时间": time.perf_counter(),
            "致命": 是否致命,
        }
        self._页面恢复失败标志 = True
        self._页面恢复失败记录 = 记录
        self._页面恢复失败待补原因 = False
        self._页面恢复安全主页连帧 = 0
        return dict(记录)

    def 获取页面恢复失败记录(self) -> dict | None:
        if not self.页面恢复失败:
            return None
        记录 = getattr(self, "_页面恢复失败记录", None)
        if isinstance(记录, dict):
            return dict(记录)
        return {
            "原因": "页面恢复失败",
            "来源": "",
            "时间": 0.0,
            "单调时间": 0.0,
            "致命": False,
        }

    def 清除页面恢复失败(self, 原因: str = "", 强制: bool = False) -> bool:
        """精准清除页面恢复失败状态；非强制模式下绝不清零致命原因。"""
        if not self.页面恢复失败:
            self._页面恢复安全主页连帧 = 0
            return False
        记录 = self.获取页面恢复失败记录() or {}
        if not 强制 and (
            记录.get("致命")
            or getattr(self, "_内存保护已触发", False)
            or getattr(self, "_宝石保护已触发", False)
        ):
            return False
        self._页面恢复失败标志 = False
        self._页面恢复失败记录 = None
        self._页面恢复安全主页连帧 = 0
        if 原因:
            try:
                原来源 = 记录.get("来源") or "未标注"
                原原因 = 记录.get("原因") or "未标注"
                self.置脚本状态(
                    f"[页面恢复清零] {原因}；已自动清除残留页面恢复失败"
                    f"（原来源={原来源}，原原因={原原因}）"
                )
            except Exception:
                记录当前异常()
        return True

    def 尝试在确认安全主页时清零页面恢复失败(
        self,
        页面结果=None,
        屏幕图像=None,
        最低可信度: float = 0.75,
        连续帧要求: int = 2,
    ) -> bool:
        """连续确认干净高置信主页且无宝石危险信号时，自动精准清零非致命恢复失败标记。"""
        if not self.页面恢复失败:
            self._页面恢复安全主页连帧 = 0
            return False
        记录 = self.获取页面恢复失败记录() or {}
        if (
            记录.get("致命")
            or getattr(self, "_内存保护已触发", False)
            or getattr(self, "_宝石保护已触发", False)
        ):
            self._页面恢复安全主页连帧 = 0
            return False

        结果 = 页面结果
        if 结果 is None:
            try:
                结果 = self.识别点击画面(强制=True)
            except Exception:
                记录当前异常()
                结果 = None
        世界 = 是安全主页结果(
            结果,
            主世界最低可信度=最低可信度,
            夜世界最低可信度=最低可信度,
        )
        if not 世界:
            self._页面恢复安全主页连帧 = 0
            return False

        图像 = 屏幕图像 if 屏幕图像 is not None else getattr(self, "_点击识别截图", None)
        if 图像 is not None:
            检测中央宝石 = getattr(self, "_存在中央宝石危险模板", None)
            if callable(检测中央宝石):
                try:
                    宝石结果 = 检测中央宝石(图像)
                    # 真实实现返回 (命中, 说明) 元组；元组恒为真，必须取首项。
                    if isinstance(宝石结果, tuple):
                        宝石结果 = 宝石结果[0] if 宝石结果 else False
                    if 宝石结果:
                        self._页面恢复安全主页连帧 = 0
                        return False
                except Exception:
                    记录当前异常()
                    self._页面恢复安全主页连帧 = 0
                    return False

        连帧 = int(getattr(self, "_页面恢复安全主页连帧", 0) or 0) + 1
        self._页面恢复安全主页连帧 = 连帧
        需要帧数 = max(1, int(连续帧要求))
        if 连帧 < 需要帧数:
            return False
        可信度 = float(getattr(结果, "可信度", 0.0) or 0.0)
        return self.清除页面恢复失败(
            原因=f"连续{连帧}帧确认安全{世界}主页（可信度{可信度:.2f}）",
            强制=False,
        )

    def 请求任务计划等待(self, 秒数: float, 原因: str = "") -> None:
        """请求任务计划在本轮结束后延迟再次检查。

        升级、研究等任务失败后本来已经有小时级冷却，但旧调度器仍每 5 秒
        重复进入任务并截图，既刷日志又增加 OCR/ADB 压力。等待由调度器统一
        执行，仍使用 ``脚本延时``，因此暂停和停止请求可以立即生效。
        """
        try:
            等待 = max(0.0, float(秒数))
        except (TypeError, ValueError):
            return
        # 防止错误配置造成无限长等待；用户仍可停止机器人，且下一轮最多一小时
        # 后会重新确认页面和任务状态。
        等待 = min(等待, 3600.0)
        当前等待 = getattr(self, "任务计划等待秒", 0.0)
        try:
            当前等待 = max(0.0, float(当前等待))
        except (TypeError, ValueError):
            当前等待 = 0.0
        self.任务计划等待秒 = max(当前等待, 等待)
        try:
            本项等待 = max(0.0, float(getattr(self, "_本项请求等待秒", 0.0)))
        except (TypeError, ValueError):
            本项等待 = 0.0
        self._本项请求等待秒 = max(本项等待, 等待)
        if 原因:
            self._任务计划等待原因 = str(原因)
    def 获取模板识别器(self):
        """每个机器人运行上下文只保留一个模板识别器引用。"""
        识别器 = getattr(self, "_共享模板识别器", None)
        if 识别器 is None:
            识别器 = 模板匹配引擎()
            self._共享模板识别器 = 识别器
        return 识别器

    def _获取模型空闲释放协调器(self):
        协调器 = getattr(self, "_模型空闲释放协调器", None)
        if 协调器 is None:
            from 模块.运行节流与复盘 import 模型空闲释放协调器

            协调器 = 模型空闲释放协调器()
            self._模型空闲释放协调器 = 协调器
        return 协调器

    def 标记模型使用(self, 模型名: str = "") -> float:
        """记录 OCR/YOLO 模型最近使用时间，防止连刷间隙误卸载。"""
        return self._获取模型空闲释放协调器().标记使用()

    def 检查空闲或内存释放识别模型(
        self,
        *,
        空闲阈值秒: float | None = None,
        检查间隔秒: float = 0.0,
        强制检查内存: bool = True,
    ) -> tuple[bool, str]:
        """待机/暂停超阈值或主机内存紧张时懒释放识别模型。"""
        return self._获取模型空闲释放协调器().按需释放(
            self,
            空闲阈值秒=空闲阈值秒,
            检查间隔秒=检查间隔秒,
            强制检查内存=强制检查内存,
        )

    def 设置运行节流场景(
        self,
        场景: str,
        *,
        间隔秒: float | None = None,
    ) -> str:
        """按活跃/低频场景动态调节截图和点击页面缓存频率。"""
        from 模块.运行节流与复盘 import 解析截图节流配置

        规范场景, _, 点击缓存秒 = 解析截图节流配置(场景, 间隔秒=间隔秒)
        self._运行节流场景 = 规范场景
        self._低频点击缓存秒 = 点击缓存秒
        操作 = getattr(self, "op", None)
        设置方法 = getattr(操作, "设置截图节流场景", None)
        if callable(设置方法):
            设置方法(场景, 间隔秒=间隔秒)
        return 规范场景

    def 获取OCR引擎(self):
        """延迟创建并复用 OCR 引擎，避免任务循环重复触碰 native 模型。"""
        if getattr(self, "_内存保护已触发", False):
            raise MemoryError("内存保护已触发，禁止重新加载 OCR 模型")
        引擎 = getattr(self, "_共享OCR引擎", None)
        if 引擎 is None:
            with _OCR创建锁:
                引擎 = getattr(self, "_共享OCR引擎", None)
                if 引擎 is None:
                    # OCR 依赖 ONNX Runtime，只有资源/升级任务真正需要文字识别时
                    # 才导入，避免打开 GUI 或只配置任务就占用一大块常驻内存。
                    from 模块.检测.OCR识别器 import 安全OCR引擎

                    引擎 = 安全OCR引擎()
                    self._共享OCR引擎 = 引擎
        self.标记模型使用("OCR")
        return 引擎

    def 后台预热OCR(self) -> threading.Thread | None:
        """启动阶段在后台加载 OCR 模型并空跑一次，不阻塞主流程。

        2026-11-26 18:14 实机：竞赛排第一项时，首次 OCR（含加载 ONNX 模型）卡了
        2 分钟以上。登录检测/稳定性复核期间先把模型载好，第一次真正识别就不用等。
        已加载、内存保护已触发或预热正在进行时不重复启动；失败只写日志。
        """
        if getattr(self, "_内存保护已触发", False) or getattr(self, "_共享OCR引擎", None) is not None:
            return None
        已有 = getattr(self, "_OCR预热线程", None)
        if 已有 is not None and 已有.is_alive():
            return 已有

        def 写日志(文本: str) -> None:
            try:
                self.置脚本状态(文本)
            except Exception:
                记录当前异常()

        def 预热() -> None:
            开始 = time.monotonic()
            try:
                引擎 = self.获取OCR引擎()
                import numpy as np

                引擎(np.full((48, 160, 3), 255, dtype=np.uint8))
                写日志(f"OCR 模型已在后台预热完成（{time.monotonic() - 开始:.1f}秒）")
            except Exception as 异常:
                写日志(f"[警告] OCR 后台预热失败，首次识别时再加载：{异常}")

        线程 = threading.Thread(target=预热, name="OCR预热", daemon=True)
        self._OCR预热线程 = 线程
        线程.start()
        return 线程

    def 获取YOLO检测器(self):
        """延迟创建并复用默认 YOLO 检测器。"""
        if getattr(self, "_内存保护已触发", False):
            raise MemoryError("内存保护已触发，禁止重新加载 YOLO 模型")
        # 首次构造或单例被释放后的自愈重建会在本线程内执行 CoreML 编译与
        # 一致性自检；登记本线程的保活回调，让这些步骤续期心跳。
        try:
            from 模块.检测.YOLO检测器.yolo import 设置线程保活回调

            保活 = getattr(self, "保活心跳", None)
            if callable(保活):
                设置线程保活回调(
                    lambda 说明, 超时秒, _保活=保活: _保活(说明, 超时秒=超时秒)
                )
        except Exception:
            记录当前异常()
        检测器 = getattr(self, "_共享YOLO检测器", None)
        if 检测器 is None:
            # 与 OCR 一样，检测器只在实际执行目标检测任务时载入。
            from 模块.检测.YOLO检测器 import 线程安全YOLO检测器

            检测器 = 线程安全YOLO检测器()
            self._共享YOLO检测器 = 检测器
            # rc180 P1：记录本次实际使用的执行后端（CoreML 自检结果或 CPU 回退原因）。
            说明 = str(getattr(type(检测器), "最近后端说明", "") or "")
            if 说明 and 说明 != getattr(self, "_上次YOLO后端说明", None):
                self._上次YOLO后端说明 = 说明
                日志 = getattr(self, "置脚本状态", None)
                if callable(日志):
                    try:
                        日志(f"[性能] {说明}")
                    except Exception:
                        记录当前异常()
        self.标记模型使用("YOLO")
        return 检测器

    def 释放识别模型(self) -> None:
        """机器人停止或长时空闲时释放 ONNX/OpenCV native 对象，避免反复运行逐渐涨内存。"""
        OCR = getattr(self, "_共享OCR引擎", None)
        释放OCR = getattr(OCR, "释放模型", None)
        if callable(释放OCR):
            try:
                释放OCR()
            except Exception:
                pass
        YOLO = getattr(self, "_共享YOLO检测器", None)
        释放YOLO = getattr(YOLO, "释放模型", None)
        if callable(释放YOLO):
            try:
                释放YOLO()
            except Exception:
                pass
        try:
            from 模块.检测 import 建筑模型

            建筑模型.释放()
        except Exception:
            记录当前异常()
        # 清除本次运行持有的截图引用；模板缓存本身有固定上限。
        self._点击识别截图 = None
        self._最近点击页面结果 = None
        self._战斗结束截图 = None
        self._战斗开始兵栏画面 = None
        self._共享OCR引擎 = None
        self._共享YOLO检测器 = None
        self._模型释放版本号 = int(getattr(self, "_模型释放版本号", 0)) + 1
        协调器 = getattr(self, "_模型空闲释放协调器", None)
        if 协调器 is not None:
            协调器.重置计时()
        gc.collect()

    # ── 结算后恢复战斗输入的强确认（rc169 02:13 现场）──────────────
    # 结算动画上倒计时检测会误报 0.96，单帧“战斗中”就恢复下兵会把兵槽
    # 点击 (402,520) 落到结算页回营按钮 (400,508) 上。一旦本场出现过
    # 战斗结算 ≥0.90，必须连续 2 帧强战斗帧（放弃按钮 ≥0.85 且顶部倒计
    # 时文字变化）才恢复输入；结算页出现后 3 秒内战斗点击禁止落在回营
    # 按钮区域。
    结算后战斗恢复所需连续帧 = 2
    结算后放弃按钮最低分 = 0.85
    结算后倒计时变化最少像素 = 30
    结算后回营区禁点秒 = 3.0
    回营按钮禁点区域 = (340, 480, 460, 540)  # x1, y1, x2, y2（800×600）

    def _重置结算后战斗复核状态(self) -> None:
        self._本场结算视觉时间 = 0.0
        self._结算后强战斗帧数 = 0
        self._结算后倒计时掩码 = None
        self._结算后战斗复核日志 = False

    @staticmethod
    def _解析放弃按钮分数(页面结果) -> float:
        import re

        最高 = 0.0
        for 项 in tuple(getattr(页面结果, "依据", ()) or ()):
            匹配 = re.search(r"放弃按钮(\d+(?:\.\d+)?)", str(项))
            if 匹配:
                try:
                    最高 = max(最高, float(匹配.group(1)))
                except ValueError:
                    pass
        return 最高

    @staticmethod
    def _倒计时文字掩码(图像):
        """顶部倒计时区域的白/红文字掩码，只用于比较两帧倒计时是否变化。"""
        if not isinstance(图像, np.ndarray) or 图像.ndim != 3 or 图像.size == 0:
            return None
        try:
            import cv2

            高, 宽 = 图像.shape[:2]
            区域 = 图像[0:int(高 * 0.18), int(宽 * 0.32):int(宽 * 0.72)]
            hsv = cv2.cvtColor(区域, cv2.COLOR_BGR2HSV)
            白色 = (hsv[:, :, 1] <= 95) & (hsv[:, :, 2] >= 165)
            红色 = (
                ((hsv[:, :, 0] <= 10) | (hsv[:, :, 0] >= 170))
                & (hsv[:, :, 1] >= 120)
                & (hsv[:, :, 2] >= 150)
            )
            return 白色 | 红色
        except Exception:
            记录当前异常()
            return None

    def 局部OCR(self, 区域) -> list:
        """任务上下文自己的局部 OCR（执行OCR识别 属于任务类，不在上下文上）。"""
        x1, y1, x2, y2 = 区域
        图像 = self.op.获取屏幕图像cv(x1, y1, x2, y2)
        返回 = self.获取OCR引擎()(图像)
        if isinstance(返回, tuple):
            返回 = 返回[0]
        return list(返回 or [])

    def 尝试选择战斗奖励(self) -> bool:
        """战斗中出现“选择一项奖励！”时，按策略点一张卡片继续战斗。

        只有 OCR 明确读到标题才会点击；卡片点击走已确认安全按钮通道
        （普通点击会被奖励页输入护栏拦下）。点击后复核弹窗消失才返回
        True；任何不确定都返回 False，调用方保持原有的阻断/等待逻辑。
        """
        if not getattr(self, "自动选择战斗奖励", True):
            return False
        if getattr(self, "_战斗奖励选择尝试次数", 0) >= 3:
            return False
        self._战斗奖励选择尝试次数 = getattr(self, "_战斗奖励选择尝试次数", 0) + 1
        from 模块 import 战斗奖励选择 as 奖励

        左, 上, _右, _下 = 奖励.OCR区域
        try:
            OCR结果 = self.局部OCR(奖励.OCR区域)
        except Exception as 异常:
            self.置脚本状态(f"战斗奖励卡片 OCR 失败，保持阻断：{异常}")
            return False
        if not 奖励.标题确认(OCR结果, (左, 上)):
            self.置脚本状态("奖励页候选未读到“选择一项奖励”标题，不点击卡片")
            return False
        卡片列表 = 奖励.解析奖励卡片(OCR结果, (左, 上))
        try:
            奖励.标记已满(卡片列表, self.op.获取屏幕图像cv(*奖励.OCR区域), (左, 上))
        except Exception:
            记录当前异常()
        # rc289：拿星时要兵；金币、圣水已经满仓的不选（排位没有活动兵，照旧）。
        战中 = 奖励.在战斗中弹出(OCR结果, (左, 上)) and not any(
            getattr(self, 名, False) is True for 名 in ("_本场为排位赛", "_本场为部落战"))
        战前资源 = getattr(self, "本场战前资源", None)
        战前资源 = 战前资源 if 战中 and isinstance(战前资源, dict) else {}
        选中 = 奖励.选择奖励卡片(
            卡片列表,
            要兵=战中 and (bool(getattr(self, "_拿星模式", False)) or self._打强对手吃力()),
            满的=[名 for 名 in ("金币", "圣水") if float(战前资源.get(f"{名}进度条占比") or 0) >= 0.96],
        )
        if 选中 is None:
            # 标题已确认但卡片文字没读出来：三张卡都是奖励，点中间那张
            # 也不会花费任何资源，比让整场战斗空等到结束更好。
            选中 = 奖励.奖励卡片(序号=1, 中心X=奖励.卡片中心X[1])
        说明 = "；".join(奖励.卡片说明(卡) for 卡 in 卡片列表) or "未读出卡片文字"
        self.置脚本状态(
            f"战斗奖励三选一：{说明} → 选择第{选中.序号 + 1}张（{奖励.卡片说明(选中)}）"
        )
        # 标题已经读到，就不是“待确认的候选”了。2026-12-13 03:06 实机：弹出到选完用了
        # 4.3 秒，超过候选的 3 秒上限，被当成异常停手，三个王的技能都没放。
        try:
            确认 = getattr(self._获取点击页面识别器(), "确认奖励页", None)
            if callable(确认):
                确认()
        except Exception:
            记录当前异常()
        self._奖励候选输入挂起开始时间 = None
        self._奖励候选输入挂起日志 = False
        if not self.点击已确认安全按钮(*选中.点击坐标, 延时=300):
            return False
        self._记下拿到的符石(选中)
        战斗时间线 = getattr(self, "_战斗时间线", None)
        if 战斗时间线 is not None:
            战斗时间线.奖励.append(奖励.卡片说明(选中)[:30])
        延时函数 = getattr(self, "脚本延时", None)
        for 序号 in range(6):
            if callable(延时函数):
                延时函数(700 if 序号 == 0 else 400)
            self._点击识别截图 = None
            self._点击识别截图时间 = 0.0
            try:
                结果 = self.识别点击画面()
            except Exception:
                记录当前异常()
                结果 = None
            页面 = getattr(结果, "页面", "") if 结果 is not None else ""
            if 页面 and 页面 not in {"战斗奖励选择", "战斗奖励候选超时", "战斗过渡"}:
                self._战斗奖励弹窗已确认 = False
                self._战斗奖励弹窗已记录 = False
                self.置脚本状态(f"战斗奖励已选择，弹窗关闭（当前={页面}），继续战斗")
                self._战斗奖励选择尝试次数 = 0
                if 战中 and 选中.类型 == "兵种":
                    self._补放刚选的奖励兵()
                return True
        try:
            复核 = self.局部OCR(奖励.标题区域)
        except Exception:
            记录当前异常()
            复核 = None
        if 复核 is not None and not 奖励.标题确认(复核, 奖励.标题区域[:2]):
            self._战斗奖励弹窗已确认 = False
            self._战斗奖励弹窗已记录 = False
            self.置脚本状态("战斗奖励已选择，标题已消失，继续战斗")
            self._战斗奖励选择尝试次数 = 0
            if 战中 and 选中.类型 == "兵种":
                self._补放刚选的奖励兵()
            return True
        self.置脚本状态("已点击奖励卡片但弹窗仍在，保持阻断并等待")
        return False

    @staticmethod
    def _打强对手吃力() -> bool:
        """rc295：刷资源时弱号也要兵：多打掉一截，比 10~30 万金币值。"""
        try:
            from 模块.学习 import 战斗档案

            return 战斗档案.打强对手吃力()
        except Exception:
            记录当前异常()
            return False

    def _记下拿到的符石(self, 选中) -> None:
        if "符石" not in str(选中.名称) or 选中.已有 is None or not 选中.数量:
            return
        try:
            from 模块.符石记录 import 记符石

            记符石(self.数据库, min(250, int(选中.已有) + int(选中.数量)))
        except Exception:
            记录当前异常()

    def _补放刚选的奖励兵(self) -> None:
        """下完兵以后才弹的奖励（一般第 40~70 秒），没有收尾步骤了，得当场放出去。"""
        补放 = getattr(self, "_补放奖励兵回调", None)
        if not callable(补放):
            return      # 还在下兵：收尾复核时会一起放
        try:
            补放()
        except Exception as 异常:
            记录当前异常()
            self.置脚本状态(f"奖励兵没放成，不影响战斗：{异常}")

    def _结算后战斗输入可放行(self, 页面结果) -> bool:
        """本场见过结算页后，只有连续强战斗帧才恢复战斗输入。

        返回 True 表示可以放行；未见过结算页时直接放行（原有逻辑）。
        """
        if not float(getattr(self, "_本场结算视觉时间", 0.0) or 0.0):
            return True
        if getattr(页面结果, "页面", "") != "战斗中":
            self._结算后强战斗帧数 = 0
            self._结算后倒计时掩码 = None
            return False
        放弃分数 = self._解析放弃按钮分数(页面结果)
        掩码 = self._倒计时文字掩码(getattr(self, "_点击识别截图", None))
        if 放弃分数 < float(self.结算后放弃按钮最低分) or 掩码 is None:
            self._结算后强战斗帧数 = 0
            self._结算后倒计时掩码 = None
            if not getattr(self, "_结算后战斗复核日志", False):
                self.置脚本状态(
                    f"本场已出现战斗结算页，战斗帧放弃按钮{放弃分数:.2f}不足"
                    f"{self.结算后放弃按钮最低分:.2f}；视为结算误报，阻止输入"
                )
                self._结算后战斗复核日志 = True
            return False
        上一掩码 = getattr(self, "_结算后倒计时掩码", None)
        帧数 = int(getattr(self, "_结算后强战斗帧数", 0) or 0)
        if 帧数 <= 0 or 上一掩码 is None or 上一掩码.shape != 掩码.shape:
            self._结算后强战斗帧数 = 1
            self._结算后倒计时掩码 = 掩码
            return False
        变化像素 = int(np.count_nonzero(上一掩码 ^ 掩码))
        if 变化像素 < int(self.结算后倒计时变化最少像素):
            # 同一秒内的两帧：保留第一帧为基准，等待倒计时跳字。
            return False
        帧数 += 1
        self._结算后强战斗帧数 = 帧数
        self._结算后倒计时掩码 = 掩码
        if 帧数 < int(self.结算后战斗恢复所需连续帧):
            return False
        self._重置结算后战斗复核状态()
        self._战斗结束已确认 = False
        self.置脚本状态(
            f"结算后连续{帧数}帧强战斗画面（放弃按钮{放弃分数:.2f}、倒计时变化），恢复战斗输入"
        )
        return True

    def _结算后回营区禁点(self, x, y) -> bool:
        if not bool(getattr(self, "_战斗中", False)):
            return False
        最近 = float(getattr(self, "_最近结算页时间", 0.0) or 0.0)
        if not 最近 or time.monotonic() - 最近 >= float(self.结算后回营区禁点秒):
            return False
        左, 上, 右, 下 = self.回营按钮禁点区域
        try:
            return 左 <= float(x) <= 右 and 上 <= float(y) <= 下
        except (TypeError, ValueError):
            return False

    def 清除战斗结算保护状态(self, 来源: str = "结算回营") -> None:
        """确认回营后清除本场结算缓存，允许下一场重新识别页面。

        结算页期间普通输入必须被拦截，回营按钮则通过专用安全通道点击。
        旧流程只清除了 ``_战斗中``，留下的结算标志和页面缓存会让下一轮
        在已经回到主世界/夜世界主页时仍被判断为“结算中”，从而拒绝进攻
        入口点击。这个方法只应在回营按钮已确认点击成功或断线重连回城、
        并且调用方完成必要的主页复核后调用。
        """
        for 属性 in (
            "_战斗结束已确认",
            "_战斗奖励弹窗已确认",
            "_非战斗结算输入已拦截",
            "_结算输入已锁定日志",
            "_结算点击已拦截日志",
            "_结算视觉跨帧阻断日志",
        ):
            setattr(self, 属性, False)
        self._最近结算视觉时间 = 0.0
        self._点过回营时间 = time.monotonic()
        self._重置结算后战斗复核状态()
        self._最近点击页面结果 = None
        self._点击识别截图 = None
        self._点击识别截图时间 = 0.0
        self._战斗点击后检查时间 = 0.0
        self._战斗结束截图 = None
        self._战斗过渡已阻止日志 = False
        self._战斗护栏失败已记录 = False
        self._战斗奖励弹窗已记录 = False
        self._战斗奖励选择尝试次数 = 0
        self._战斗结算待确认次数 = 0
        try:
            self.置脚本状态(
                f"{来源}已确认，已清除本场结算保护状态，允许下一场重新识别世界和进攻入口"
            )
        except Exception:
            # 单元测试/兼容上下文可能没有日志回调；状态清理仍必须完成。
            记录当前异常()

    @staticmethod
    def 是否内存异常(异常: Exception | str) -> bool:
        文本 = str(异常 or "").lower()
        return any(
            关键词 in 文本
            for 关键词 in (
                "bad allocation", "outofmemory", "out of memory",
                "insufficient memory", "memoryerror", "low virtual memory",
                "主机内存保护", "资源耗尽",
            )
        )

    def 是否可自动恢复主机内存保护(self) -> bool:
        """只允许专用宿主机预算护栏进入等待资源恢复流程。"""
        return bool(
            getattr(self, "_内存保护已触发", False)
            and getattr(self, "_主机内存保护可恢复", False)
        )

    def 检查主机内存预算恢复(self) -> tuple[bool, str]:
        """每次强制读取宿主机预算；三次连续安全后才准许重新截图。"""
        if not self.是否可自动恢复主机内存保护():
            self._主机内存恢复连续正常次数 = 0
            return False, "当前不是可自动恢复的主机内存保护状态"

        try:
            预算健康, 诊断 = self.op.检查主机内存预算(强制刷新=True)
        except Exception as 异常:
            记录当前异常()
            预算健康 = False
            诊断 = f"主机内存预算复核失败：{异常}"

        if not 预算健康:
            self._主机内存恢复连续正常次数 = 0
            return False, str(诊断 or "主机内存预算仍未恢复")

        连续正常次数 = int(getattr(self, "_主机内存恢复连续正常次数", 0)) + 1
        self._主机内存恢复连续正常次数 = 连续正常次数
        诊断 = str(诊断 or "主机内存预算健康")
        if 连续正常次数 < 3:
            return False, f"{诊断}；连续健康样本{连续正常次数}/3"
        return True, f"{诊断}；连续健康样本3/3"

    def 清除主机内存保护(self) -> None:
        """资源连续恢复后解除专用截图护栏，页面状态仍须另外复核。"""
        if not self.是否可自动恢复主机内存保护():
            return
        self._内存保护已触发 = False
        self._主机内存保护可恢复 = False
        self._主机内存恢复连续正常次数 = 0
        标志 = getattr(self, "内存保护标志", None)
        if isinstance(标志, threading.Event):
            标志.clear()

    def 触发内存保护(self, 来源: str, 异常: Exception | str) -> None:
        """内存故障后只释放本进程资源并停止输入，绝不重启游戏。"""
        if getattr(self, "_内存保护已触发", False):
            return
        self._内存保护已触发 = True
        可恢复 = "主机内存保护已触发" in str(异常 or "")
        self._主机内存保护可恢复 = 可恢复
        self._主机内存恢复连续正常次数 = 0
        标志 = getattr(self, "内存保护标志", None)
        if isinstance(标志, threading.Event):
            标志.set()
        self.释放识别模型()
        self.页面恢复失败 = True
        if not 可恢复:
            # 非宿主机预算保护的内存错误（如 bad allocation）没有可验证的
            # 自动恢复条件，仍需立即设置停止事件终止任务。
            try:
                self.停止事件.set()
            except Exception:
                记录当前异常()
        self.置脚本状态(
            f"[资源保护] {来源}检测到内存异常：{异常}；"
            "已释放OCR/YOLO与截图缓存，停止所有后续截图和点击；"
            "不关闭CoC、不关闭模拟器、不重启ADB"
        )

    @property
    def 设置(self) -> 玩家设置:
        配置 = self.数据库.获取设置()
        return 配置

    # def 置脚本状态(self, 日志内容:str, 超时的时间:float=60):
    #     print(f"[机器人消息] {time.strftime('%Y年%m月%d日 %H:%M:%S')}: {日志内容}")
    #     self.数据库.记录日志(日志内容, time.time() + 超时的时间)

    def 记录正常(self, 文本: str, 超时的时间: float = 60):
        self.置脚本状态(文本, 超时的时间)

    def 记录警告(self, 文本: str, 超时的时间: float = 60):
        try:
            self.置脚本状态(文本, 超时的时间, 级别="警告")
        except TypeError:
            # 兼容旧签名
            self.置脚本状态("[警告] " + 文本, 超时的时间)

    def 记录错误(self, 文本: str, 超时的时间: float = 60):
        try:
            self.置脚本状态(文本, 超时的时间, 级别="错误")
        except TypeError:
            self.置脚本状态("[错误] " + 文本, 超时的时间)

    @staticmethod
    def 评估拉远视距视觉效果(缩放前图像, 缩放后图像) -> tuple[bool, str]:
        """比较缩放前后帧的中央地图区（排除四周 HUD），估计仿射缩放比确认是否真正拉远。"""
        if (
            缩放前图像 is None
            or 缩放后图像 is None
            or not hasattr(缩放前图像, "shape")
            or not hasattr(缩放后图像, "shape")
        ):
            return False, "缺少有效前后对比帧"
        try:
            高1, 宽1 = 缩放前图像.shape[:2]
            高2, 宽2 = 缩放后图像.shape[:2]
            if min(高1, 宽1, 高2, 宽2) < 120:
                return False, "截图尺寸过小"
            if (高1, 宽1) != (高2, 宽2):
                缩放后图像 = cv2.resize(缩放后图像, (宽1, 高1), interpolation=cv2.INTER_AREA)
            roi1 = 缩放前图像[int(高1 * 0.18):int(高1 * 0.80), int(宽1 * 0.18):int(宽1 * 0.82)]
            roi2 = 缩放后图像[int(高1 * 0.18):int(高1 * 0.80), int(宽1 * 0.18):int(宽1 * 0.82)]
            灰1 = cv2.cvtColor(roi1, cv2.COLOR_BGR2GRAY) if roi1.ndim == 3 else roi1
            灰2 = cv2.cvtColor(roi2, cv2.COLOR_BGR2GRAY) if roi2.ndim == 3 else roi2
            orb = cv2.ORB_create(1200, scaleFactor=1.15, nlevels=12)
            kp1, des1 = orb.detectAndCompute(灰1, None)
            kp2, des2 = orb.detectAndCompute(灰2, None)
            orb原因 = ""
            if des1 is not None and des2 is not None and len(kp1) >= 8 and len(kp2) >= 8:
                匹配器 = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
                匹配列表 = sorted(匹配器.match(des1, des2), key=lambda m: m.distance)[:120]
                if len(匹配列表) >= 6:
                    点1 = np.float32([kp1[m.queryIdx].pt for m in 匹配列表])
                    点2 = np.float32([kp2[m.trainIdx].pt for m in 匹配列表])
                    矩阵, 内点 = cv2.estimateAffinePartial2D(
                        点1, 点2, method=cv2.RANSAC, ransacReprojThreshold=5.0
                    )
                    if 矩阵 is not None:
                        缩放比 = float(np.hypot(矩阵[0, 0], 矩阵[0, 1]))
                        内点数 = int(内点.sum()) if 内点 is not None else 0
                        if 内点数 >= 6 and 0.15 <= 缩放比 <= 0.94:
                            return True, f"视觉缩放比={缩放比:.2f}（内点={内点数}）"
                        orb原因 = f"ORB缩放比={缩放比:.3f}(内点={内点数})"
            # 兜底：当单次捏合直接大幅缩小 2~3 倍（如 1.0x -> 0.35x）时，
            # 低分辨率下 ORB 跨尺度匹配可能不足；用多尺度模板匹配在缩放后图中
            # 搜索缩放前中央块的最佳匹配尺度，确定性验证是否真的缩小。
            rh, rw = 灰1.shape[:2]
            中心块 = 灰1[int(rh * 0.25):int(rh * 0.75), int(rw * 0.25):int(rw * 0.75)]
            ch, cw = 中心块.shape[:2]
            if ch >= 32 and cw >= 32:
                同尺得分 = float(
                    cv2.matchTemplate(灰2, 中心块, cv2.TM_CCOEFF_NORMED).max()
                )
                最佳尺度 = 1.0
                最佳得分 = 同尺得分
                for 尺度 in (0.25, 0.30, 0.35, 0.40, 0.48, 0.56, 0.65, 0.75, 0.85, 0.90):
                    tw = max(16, int(round(cw * 尺度)))
                    th = max(16, int(round(ch * 尺度)))
                    if th >= 灰2.shape[0] or tw >= 灰2.shape[1]:
                        continue
                    缩块 = cv2.resize(中心块, (tw, th), interpolation=cv2.INTER_AREA)
                    得分 = float(cv2.matchTemplate(灰2, 缩块, cv2.TM_CCOEFF_NORMED).max())
                    if 得分 > 最佳得分:
                        最佳得分 = 得分
                        最佳尺度 = 尺度
                if 最佳尺度 <= 0.90 and 最佳得分 >= 0.35 and (最佳得分 - 同尺得分) >= 0.12:
                    return True, f"多尺度视觉缩放比={最佳尺度:.2f}（匹配度={最佳得分:.2f} > 原尺度{同尺得分:.2f}）"
                return (
                    False,
                    f"{orb原因 or 'ORB特征未命中'}，多尺度最佳={最佳尺度:.2f}(得分={最佳得分:.2f}, 原尺度={同尺得分:.2f})",
                )
            return False, orb原因 or "未检测到明显缩小"
        except Exception as 异常:
            记录当前异常()
            return False, f"视觉验证异常：{异常}"

    # 最远视距外围地形判定（800×600 逻辑坐标；排除四周 HUD）。
    # 主世界最远视距时村庄菱形外是深绿森林 / 海水，夜世界是深青色洞穴或暗色松林；
    # 拉近后这些区域被草地、建筑、夜世界地砖占满。
    _最远视距HUD区域 = (
        (0, 0, 130, 120), (460, 0, 800, 200), (0, 120, 70, 420), (700, 280, 800, 380),
        (0, 440, 250, 600), (560, 440, 800, 600), (250, 470, 560, 600),
    )
    _最远视距地形窗口 = {
        "上": (130, 0, 460, 90),
        "左": (70, 120, 250, 330),
        "左下": (70, 330, 250, 440),
        "右": (560, 200, 800, 440),
    }
    # rc185：已最远视距且左外围>=0.70 时启用的左上角安全外围窗口（远离左下码头与左侧 HUD x<115）。
    _角落扩展外围窗口 = {
        "左上": (120, 12, 240, 120),
    }
    左上角落外围地形最低占比 = 0.70
    左上角落空白块最大纹理标准差 = 25.0
    # 最远视距时整个村庄宽度都在画面内，左右两侧必然露出外围地形；
    # 上下方向会随平移被裁掉，所以不作要求。拉近到边缘时只有一侧有地形。
    最远视距右侧地形最低占比 = 0.18
    最远视距左侧地形最低占比 = 0.10
    最远视距无变化最低相关 = 0.85
    _默认最远视距外围地形参数 = {
        "绿草外围地形": {
            "启用": True,
            "森林": {"H": [44, 75], "S": [145, 255], "V": [0, 175]},
            "海水": {"H": [85, 104], "S": [130, 255], "V": [110, 255]},
            "洞穴": {"H": [100, 125], "S": [120, 255], "V": [0, 140]},
            "松林": {"H": [60, 95], "S": [85, 160], "V": [30, 85]},
        },
        "雪景外围地形": {
            "启用": False,
            "雪地": {"H": [0, 179], "S": [0, 65], "V": [165, 255]},
            "冰面": {"H": [88, 125], "S": [18, 95], "V": [145, 255]},
            "礼物高饱和阈值": 110,
            "空白块高饱和最大占比": 0.02,
        },
    }
    最远视距外围地形参数 = {
        "绿草外围地形": {
            "启用": True,
            "森林": {"H": [44, 75], "S": [145, 255], "V": [0, 175]},
            "海水": {"H": [85, 104], "S": [130, 255], "V": [110, 255]},
            "洞穴": {"H": [100, 125], "S": [120, 255], "V": [0, 140]},
            "松林": {"H": [60, 95], "S": [85, 160], "V": [30, 85]},
        },
        "雪景外围地形": {
            "启用": False,
            "雪地": {"H": [0, 179], "S": [0, 65], "V": [165, 255]},
            "冰面": {"H": [88, 125], "S": [18, 95], "V": [145, 255]},
            "礼物高饱和阈值": 110,
            "空白块高饱和最大占比": 0.02,
        },
    }

    @classmethod
    def _读取外围地形配置(cls) -> dict:
        """读取外置外围地形参数；结构缺失或损坏时安全回退内置默认值。"""
        默认 = cls._默认最远视距外围地形参数
        原始 = getattr(cls, "最远视距外围地形参数", None)
        if not isinstance(原始, dict):
            原始 = {}

        def _取区间(组: dict, 默组: dict, 键: str) -> tuple[int, int, int, int, int, int]:
            默项 = 默组[键]
            项 = 组.get(键) if isinstance(组.get(键), dict) else {}

            def _对(通道: str) -> tuple[int, int]:
                默对 = 默项[通道]
                值 = 项.get(通道)
                if (
                    isinstance(值, (list, tuple))
                    and len(值) == 2
                    and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in 值)
                ):
                    return int(值[0]), int(值[1])
                return int(默对[0]), int(默对[1])

            h0, h1 = _对("H")
            s0, s1 = _对("S")
            v0, v1 = _对("V")
            return h0, h1, s0, s1, v0, v1

        绿草原始 = 原始.get("绿草外围地形") if isinstance(原始.get("绿草外围地形"), dict) else {}
        绿草默 = 默认["绿草外围地形"]
        雪景原始 = 原始.get("雪景外围地形") if isinstance(原始.get("雪景外围地形"), dict) else {}
        雪景默 = 默认["雪景外围地形"]

        def _取数(字典: dict, 键: str, 默值: float) -> float:
            值 = 字典.get(键)
            if isinstance(值, (int, float)) and not isinstance(值, bool):
                return float(值)
            return float(默值)

        return {
            "绿草启用": bool(绿草原始.get("启用", 绿草默["启用"])),
            "森林": _取区间(绿草原始, 绿草默, "森林"),
            "海水": _取区间(绿草原始, 绿草默, "海水"),
            "洞穴": _取区间(绿草原始, 绿草默, "洞穴"),
            "松林": _取区间(绿草原始, 绿草默, "松林"),
            "雪景启用": bool(雪景原始.get("启用", 雪景默["启用"])),
            "雪地": _取区间(雪景原始, 雪景默, "雪地"),
            "冰面": _取区间(雪景原始, 雪景默, "冰面"),
            "礼物高饱和阈值": int(_取数(雪景原始, "礼物高饱和阈值", 雪景默["礼物高饱和阈值"])),
            "空白块高饱和最大占比": _取数(
                雪景原始, "空白块高饱和最大占比", 雪景默["空白块高饱和最大占比"]
            ),
        }

    @staticmethod
    def _区间掩码(色相, 饱和, 明度, 区间: tuple[int, int, int, int, int, int]):
        h0, h1, s0, s1, v0, v1 = 区间
        return (
            (色相 >= h0) & (色相 <= h1)
            & (饱和 >= s0) & (饱和 <= s1)
            & (明度 >= v0) & (明度 <= v1)
        )

    @classmethod
    def _最远视距外围地形掩码(cls, 屏幕图像):
        """返回 (800×600 地形掩码 uint8, 排除 HUD 的有效掩码)。"""
        图 = cv2.resize(屏幕图像, (800, 600), interpolation=cv2.INTER_AREA)
        hsv = cv2.cvtColor(cv2.GaussianBlur(图, (5, 5), 0), cv2.COLOR_BGR2HSV)
        色相 = hsv[..., 0].astype(np.int16)
        饱和 = hsv[..., 1].astype(np.int16)
        明度 = hsv[..., 2].astype(np.int16)
        配置 = cls._读取外围地形配置()
        地形布尔 = np.zeros(色相.shape, dtype=bool)
        if 配置["绿草启用"]:
            森林 = cls._区间掩码(色相, 饱和, 明度, 配置["森林"])
            海水 = cls._区间掩码(色相, 饱和, 明度, 配置["海水"])
            # 冬季/浅水岸线高明度淡青海水（如 12 月冬季主页左下海岸）：高明度 V>=185，避免误匹配夜世界暗蓝地面。
            浅海 = cls._区间掩码(色相, 饱和, 明度, (82, 105, 55, 135, 185, 255))
            洞穴 = cls._区间掩码(色相, 饱和, 明度, 配置["洞穴"])
            # 夜世界另一种场景（实机 rc179 重连后）：暗色松林，色相偏青、饱和与明度都低。
            松林 = cls._区间掩码(色相, 饱和, 明度, 配置["松林"])
            地形布尔 |= 森林 | 海水 | 浅海 | 洞穴 | 松林
        if 配置["雪景启用"]:
            雪地 = cls._区间掩码(色相, 饱和, 明度, 配置["雪地"])
            冰面 = cls._区间掩码(色相, 饱和, 明度, 配置["冰面"])
            # 雪地掩码严格排除高饱和彩点（Winter Hunt 礼物/彩带装饰）。
            地形布尔 |= (雪地 | 冰面) & (饱和 < 配置["礼物高饱和阈值"])
        地形 = 地形布尔.astype(np.uint8)
        有效 = np.ones_like(地形)
        for x1, y1, x2, y2 in cls._最远视距HUD区域:
            有效[y1:y2, x1:x2] = 0
        return 地形, 有效

    # 主世界整个村庄都在画面里时，上、左的外围地形只有 0.14~0.52。2026-12-13 03:24 实机：
    # 近景对着地图角落的树林是 上=0.97 左=0.94，被当成“已拉远”，接着 10 个对手都认不出建筑。
    # 夜世界最远视距本来就有 0.7 以上，所以只当成“还要再捏一次看画面变不变”，不直接否定。
    最远视距地形最高占比 = 0.60

    @classmethod
    def 外围地形过多(cls, 地形详情: str) -> bool:
        占比 = {k: float(v) for k, v in re.findall(r"(上|左下|左|右)=([0-9.]+)", 地形详情 or "")}
        return max(占比.get("上", 0.0), 占比.get("左", 0.0)) > cls.最远视距地形最高占比

    @classmethod
    def _中央多是树林(cls, 图像) -> bool:
        """实机：真到最远视距时中央外围地形 ≤0.05，双指压在按钮上滑进树林那张 0.73。"""
        地形, 有效 = cls._最远视距外围地形掩码(图像)
        看 = 有效[180:420, 250:550] > 0
        return bool(看.any()) and float(地形[180:420, 250:550][看].mean()) > 0.40

    @classmethod
    def 无变化时两侧有外围地形(cls, 地形详情: str) -> bool:
        """只在「捏合后画面不变」时用：左右两侧都有外围地形、又不是满屏树林/海边近景。

        比 评估最远视距外围地形 宽（右侧 0.12 起），因为画面不变已经说明拉不动了；
        实机拉近帧（rc179/rc182 夹具）右侧 ≤0.08，或左侧 >0.45/左下 >0.60（贴边近景）。
        """
        占比 = {k: float(v) for k, v in re.findall(r"(上|左下|左|右)=([0-9.]+)", 地形详情 or "")}
        if len(占比) < 4 or cls.外围地形过多(地形详情):
            return False
        return (
            占比["右"] >= 0.12
            and max(占比["左"], 占比["左下"]) >= 0.10
            and 占比["左"] <= 0.45
            and 占比["左下"] <= 0.60
            and 占比["上"] <= 0.50
        )

    @classmethod
    def 评估最远视距外围地形(cls, 屏幕图像) -> tuple[bool, str]:
        """新帧特征：左（左或左下）右两侧同时出现外围地形才认为处于最远视距。"""
        if 屏幕图像 is None or not hasattr(屏幕图像, "shape") or 屏幕图像.ndim != 3:
            return False, "缺少有效彩色帧"
        try:
            地形, 有效 = cls._最远视距外围地形掩码(屏幕图像)
            占比 = {}
            for 名称, (x1, y1, x2, y2) in cls._最远视距地形窗口.items():
                区有效 = 有效[y1:y2, x1:x2]
                占比[名称] = float((地形[y1:y2, x1:x2] * 区有效).sum()) / max(1.0, float(区有效.sum()))
            详情 = "外围地形占比 " + " ".join(f"{k}={v:.2f}" for k, v in 占比.items())
            命中 = (
                (
                    占比["右"] >= cls.最远视距右侧地形最低占比
                    and max(占比["左"], 占比["左下"]) >= cls.最远视距左侧地形最低占比
                )
                or (
                    # 冬季雪地居中整村最远视距：四边同时可见均衡外围地形
                    # （排除拉近帧 右<=0.08，也排除偏到海边/角落的 左>0.45 或 左下>0.60 或 上>0.50）
                    占比["右"] >= 0.12
                    and 0.12 <= 占比["上"] <= 0.50
                    and 0.10 <= 占比["左"] <= 0.45
                    and 0.15 <= 占比["左下"] <= 0.60
                )
            )
            if not 命中 and not cls.外围地形过多(详情):
                from 模块 import 默认地图

                对上 = 默认地图.已经最远(屏幕图像)      # rc385：草地地图的树林跟草地一个颜色，按颜色认不出
                命中, 详情 = bool(对上), f"{详情}；{对上}" if 对上 else 详情
            return bool(命中), 详情
        except Exception as 异常:
            记录当前异常()
            return False, f"外围地形判定异常：{异常}"

    @classmethod
    def 查找外围地形空白点(cls, 屏幕图像, 窗口: tuple[str, ...] | None = None) -> tuple[int, int] | None:
        """最远视距下在上方/右侧外围地形（森林/洞穴/松林）里找一块 36×36 纯地形，用于取消选中。

        不在左侧找（主世界左下海边有船/码头），优先整块 ≥98%（松林纹理杂，退到 ≥93%）为外围地形且
        不碰 HUD；找不到返回 None，调用方不点击。
        """
        if 屏幕图像 is None or not hasattr(屏幕图像, "shape") or 屏幕图像.ndim != 3:
            return None
        try:
            地形, 有效 = cls._最远视距外围地形掩码(屏幕图像)
            配置 = cls._读取外围地形配置()
            缩图 = None
            灰度图 = None
            高饱和图 = None
            高饱和上限 = float(配置["空白块高饱和最大占比"])
            需要缩图 = bool(配置["雪景启用"]) or (窗口 is not None and "左上" in 窗口)
            if 需要缩图:
                缩图 = cv2.resize(屏幕图像, (800, 600), interpolation=cv2.INTER_AREA)
            if 配置["雪景启用"] and 缩图 is not None:
                原饱和 = cv2.cvtColor(缩图, cv2.COLOR_BGR2HSV)[..., 1]
                高饱和图 = (原饱和 >= int(配置["礼物高饱和阈值"])).astype(np.uint8)
            if 窗口 is not None and "左上" in 窗口 and 缩图 is not None:
                灰度图 = cv2.cvtColor(缩图, cv2.COLOR_BGR2GRAY)
        except Exception:
            记录当前异常()
            return None
        # rc307：海水不算空地，离海太近的也不点。夜世界的船停在右上海边，正是这里要找的方位：
        # 12/19 06:08 收完圣水车点了船底下的海面 (604,300)，被船带回主世界。
        海周 = cls._海水占比图(屏幕图像)
        搜索列表 = [("上", 0.98), ("右", 0.98), ("上", 0.93), ("右", 0.93)]
        if 窗口 is not None and "左上" in 窗口:
            搜索列表.append(("左上", 0.98))
        for 窗口名, 最低纯度 in 搜索列表:
            if 窗口 is not None and 窗口名 not in 窗口:
                continue
            x1, y1, x2, y2 = (
                cls._最远视距地形窗口[窗口名]
                if 窗口名 in cls._最远视距地形窗口
                else cls._角落扩展外围窗口[窗口名]
            )
            最佳 = None
            for y in range(y1 + 22, y2 - 17, 6):
                for x in range(x1 + 20, x2 - 19, 6):
                    块 = 地形[y - 18:y + 18, x - 18:x + 18]
                    块有效 = 有效[y - 18:y + 18, x - 18:x + 18]
                    if 块有效.min() == 0 or 块.mean() < 最低纯度:
                        continue
                    if 海周[y, x] > 0.12:
                        continue
                    if 窗口名 == "左上" and 灰度图 is not None:
                        纹理标准差 = float(灰度图[y - 18:y + 18, x - 18:x + 18].std())
                        if 纹理标准差 > float(cls.左上角落空白块最大纹理标准差):
                            continue
                    if 高饱和图 is not None:
                        彩点占比 = float(高饱和图[y - 18:y + 18, x - 18:x + 18].mean())
                        if 彩点占比 > 高饱和上限:
                            continue
                    评分 = float(块.std()) * 100 + abs(x - 400) / 50
                    if 最佳 is None or 评分 < 最佳[0]:
                        最佳 = (评分, x, y)
            if 最佳:
                return 最佳[1], 最佳[2]
        return cls.查找大片树林空白点(屏幕图像) if 窗口 is None else None

    @classmethod
    def _海水占比图(cls, 屏幕图像, 边: int = 110):
        """每个点周围 110×110 里海水占多少。"""
        图 = cv2.resize(屏幕图像, (800, 600), interpolation=cv2.INTER_AREA)
        hsv = cv2.cvtColor(cv2.GaussianBlur(图, (5, 5), 0), cv2.COLOR_BGR2HSV).astype(np.int16)
        色, 饱, 明 = hsv[..., 0], hsv[..., 1], hsv[..., 2]
        海 = cls._区间掩码(色, 饱, 明, cls._读取外围地形配置()["海水"])
        海 = 海 | cls._区间掩码(色, 饱, 明, (82, 105, 55, 135, 185, 255))
        # 夜世界的海更暗（实机 H 101~104、S 162~222、V 77~104），会混进「松林」；夜里树林 S 不到 155。
        海 = 海 | cls._区间掩码(色, 饱, 明, (97, 107, 158, 255, 60, 130))
        return cv2.boxFilter(海.astype(np.float32), -1, (边, 边))

    @classmethod
    def 查找大片树林空白点(cls, 屏幕图像) -> tuple[int, int] | None:
        """rc281：上/右窗口都找不到空白点时，在整个画面里找一块 56×56 的纯深色树林。

        12/18 13:51 刷墙后镜头停在左侧悬崖树林，城墙还选着，满屏都是树林却没有一个点能用，
        连进 3 次待命。只认「森林」颜色（不认海水/雪地，左下有船和码头），避开 HUD 和底部操作栏。
        """
        if 屏幕图像 is None or not hasattr(屏幕图像, "shape") or 屏幕图像.ndim != 3:
            return None
        try:
            图 = cv2.resize(屏幕图像, (800, 600), interpolation=cv2.INTER_AREA)
            hsv = cv2.cvtColor(cv2.GaussianBlur(图, (5, 5), 0), cv2.COLOR_BGR2HSV).astype(np.int16)
            森林 = cls._区间掩码(hsv[..., 0], hsv[..., 1], hsv[..., 2], cls._读取外围地形配置()["森林"])
            森林 = 森林.astype(np.float32)
            _, 有效 = cls._最远视距外围地形掩码(屏幕图像)
        except Exception:
            记录当前异常()
            return None
        边 = 56
        纯度 = cv2.boxFilter(森林, -1, (边, 边))
        可用 = cv2.boxFilter(有效.astype(np.float32), -1, (边, 边))
        可用区 = np.zeros_like(纯度, dtype=bool)
        可用区[90:360, 130:670] = True
        可用区 &= (纯度 >= 0.97) & (可用 >= 0.999)
        if not 可用区.any():
            return None
        # 离可用区边缘最远的点最稳
        距离 = cv2.distanceTransform(可用区.astype(np.uint8), cv2.DIST_L2, 3)
        _, 最大, _, (x, y) = cv2.minMaxLoc(距离)
        return (int(x), int(y)) if 最大 >= 2 else None

    角落外围地形最低占比 = 0.85

    @classmethod
    def 镜头位于地图左上角外围(cls, 地形详情: str) -> bool:
        """由 ``评估最远视距外围地形`` 的详情判断：上方与左/左下同时大片外围地形（镜头在地图左上角）。"""
        占比 = {k: float(v) for k, v in re.findall(r"(上|左下|左|右)=([0-9.]+)", 地形详情 or "")}
        return (
            占比.get("上", 0.0) >= cls.角落外围地形最低占比
            and max(占比.get("左", 0.0), 占比.get("左下", 0.0)) >= cls.角落外围地形最低占比
        )

    @classmethod
    def 镜头位于地图角落外围窗口(
        cls, 地形详情: str, *, 已最远视距: bool = False
    ) -> tuple[str, ...]:
        """返回已确认大片外围地形覆盖的角落安全窗口（避开左下码头与 HUD）。"""
        占比 = {k: float(v) for k, v in re.findall(r"(上|左下|左|右)=([0-9.]+)", 地形详情 or "")}
        阈值 = cls.角落外围地形最低占比
        上够 = 占比.get("上", 0.0) >= 阈值
        右够 = 占比.get("右", 0.0) >= 阈值
        if 上够 and 右够:
            return ("上", "右")
        if 上够:
            return ("上",)
        if 右够:
            return ("右",)
        if 已最远视距 and 占比.get("左", 0.0) >= 0.55:
            # 选墙后镜头被平移到左侧/左上角且已确认最远视距：
            # 若上方外围地形占比已达 >=0.40（如实机 13:15 上=0.50 左=0.70 右=0.12），
            # 允许同时搜索 ("上", "左上") 的 >=98%/93% 纯外围地形块取消选中，防止城墙永远消不掉。
            if 占比.get("上", 0.0) >= 0.40:
                return ("上", "左上")
            return ("左上",)
        if 已最远视距 and 占比.get("上", 0.0) >= 0.45:
            return ("上",)
        return ()

    @classmethod
    def 评估拉远前后画面无变化(cls, 缩放前图像, 缩放后图像) -> tuple[bool, float]:
        """中央地图区下采样后的归一化相关；≥阈值说明手势后画面没有进一步缩放/平移。"""
        try:
            if 缩放前图像 is None or 缩放后图像 is None:
                return False, 0.0

            def 中央(图):
                图 = cv2.resize(图, (800, 600), interpolation=cv2.INTER_AREA)
                灰 = cv2.cvtColor(图, cv2.COLOR_BGR2GRAY) if 图.ndim == 3 else 图
                return cv2.resize(灰[108:480, 144:656], (128, 93), interpolation=cv2.INTER_AREA)

            相关 = float(cv2.matchTemplate(中央(缩放前图像), 中央(缩放后图像), cv2.TM_CCOEFF_NORMED)[0, 0])
            return 相关 >= cls.最远视距无变化最低相关, 相关
        except Exception:
            记录当前异常()
            return False, 0.0

    def _当前帧已达最远视距(self, 屏幕图像) -> bool:
        if 屏幕图像 is None or not hasattr(屏幕图像, "shape"):
            return False
        try:
            识图 = getattr(self, "识图引擎", None)
            if 识图 is None:
                return False
            是否匹配, _, _ = 识图.执行匹配(
                屏幕图像,
                "不用拉远视距[7].bmp|不用拉远视距[6].bmp|不用拉远视距[5].bmp|"
                "不用拉远视距[4].bmp|不用拉远视距[3].bmp|不用拉远视距[2].bmp|"
                "不用拉远视距[1].bmp|夜世界_不用拉远视距[1].bmp",
                相似度阈值=0.7,
            )
            return bool(是否匹配)
        except Exception:
            记录当前异常()
            return False

    最远视距缓存有效秒 = 45.0

    def 失效最远视距缓存(self) -> None:
        """清除已确认最远视距的短时缓存（切换世界、进战斗或选墙拉近后调用）。"""
        self._最近最远视距确认时间 = 0.0
        self._最近最远视距帧 = None
        self._最近最远视距设备 = None

    def _记录已确认最远视距(self, 设备, 确认帧) -> None:
        if 确认帧 is None or not isinstance(确认帧, np.ndarray):
            return
        self._最近最远视距确认时间 = time.monotonic()
        self._最近最远视距帧 = 确认帧.copy()
        self._最近最远视距设备 = 设备

    def _清除最远视距缓存(self) -> None:
        self._最近最远视距确认时间 = 0.0
        self._最近最远视距帧 = None

    def _四周几乎没有外围地形(self, 图像) -> bool:
        """上/左/左下/右外围地形都 < 0.08：最远视距下至少有一侧能看到外围（实机与夹具都 ≥0.13）。"""
        try:
            _, 详情 = self.评估最远视距外围地形(图像)
            占比 = [float(v) for v in re.findall(r"(?:上|左下|左|右)=([0-9.]+)", 详情 or "")]
            return len(占比) == 4 and max(占比) < 0.08
        except Exception:
            记录当前异常()
            return False

    def _可复用已确认最远视距(self, 设备, 当前帧) -> tuple[bool, float]:
        if 当前帧 is None or not isinstance(当前帧, np.ndarray):
            return False, 0.0
        if getattr(self, "_最近最远视距设备", None) is not 设备:
            return False, 0.0
        确认时间 = float(getattr(self, "_最近最远视距确认时间", 0.0) or 0.0)
        有效秒 = float(getattr(self, "最远视距缓存有效秒", 45.0) or 45.0)
        if 确认时间 <= 0.0 or (time.monotonic() - 确认时间) > 有效秒:
            return False, 0.0
        上次帧 = getattr(self, "_最近最远视距帧", None)
        if 上次帧 is None or not isinstance(上次帧, np.ndarray):
            return False, 0.0
        try:
            无变化, 相关 = self.评估拉远前后画面无变化(上次帧, 当前帧)
        except Exception:
            记录当前异常()
            return False, 0.0
        return bool(无变化 and 相关 >= 0.92), float(相关)

    @staticmethod
    def 检测GooglePlay强制更新(屏幕图像, ocr引擎=None) -> str | None:
        """检测 Google Play 强制更新页面（如 Clash of Clans needs an update / 572 MB）。"""
        if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.ndim != 3:
            return None
        try:
            图 = cv2.resize(屏幕图像, (800, 600), interpolation=cv2.INTER_AREA)
            # Google Play 强制更新页整体为暗黑背景（实测全图均值约 20~40）
            if float(图.mean()) > 75.0:
                return None
            if not callable(ocr引擎):
                return None
            返回 = ocr引擎(图)
            项们 = 返回[0] if isinstance(返回, tuple) else 返回
            全文 = " ".join(str(x[1] or "") for x in (项们 or []) if isinstance(x, (list, tuple)) and len(x) >= 2)
            低 = 全文.lower()
            命中更新 = any(
                词 in 低
                for 词 in ("needs an update", "download the latest version", "需要更新", "请更新游戏")
            )
            命中商店 = any(词 in 低 for 词 in ("google play", "download size", "clash of clans", "部落冲突"))
            if 命中更新 and 命中商店:
                return "检测到 Google Play 强制更新提示（Clash of Clans needs an update），请先在模拟器中点击 Update 更新游戏客户端！"
        except Exception:
            记录当前异常()
            return None
        return None

    def 游戏内拉远视距(
        self,
        次数: int = 5,
        *,
        视觉验证: bool = True,
        最大重试次数: int = 2,
    ) -> bool:
        """只对已确认在前台的 CoC 执行游戏内双指缩放，并通过新帧视觉验证确认生效。"""
        self._捏合前后 = None
        成功 = self._双指拉远并确认(次数, 视觉验证=视觉验证, 最大重试次数=最大重试次数)
        if 成功:
            self._捏偏了就推回()
        return 成功

    def _捏偏了就推回(self) -> None:
        """rc361：本来就在最远时，双指捏合会变成平移，把地图推到一边；照量到的距离推回捏之前的位置。

        12/23 07:01 副号实机：推偏以后小岛、都城飞艇都在画面外，铸币坊和捐金币两样都没做成。
        """
        from 模块 import 镜头

        两帧, self._捏合前后 = getattr(self, "_捏合前后", None), None
        滑动 = getattr(getattr(getattr(self, "鼠标", None), "_设备", None), "滑动", None)
        if not 两帧 or not callable(滑动) or getattr(self, "_战斗中", False):
            return
        平移 = 镜头.量平移(*两帧)
        if 镜头.挪了多远(平移) < 镜头.算挪动:
            return
        try:
            if getattr(self.识别点击画面(强制=True), "页面", "") != "主世界主页" or self.有选中建筑(两帧[1]):
                return

            def 截图():
                return self.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)

            def 拖(起点, 终点):
                滑动(起点, 终点, 600)
                self.脚本延时(1000)

            回去了 = 镜头.推回(两帧[0], 截图, 拖)
            self._记录已确认最远视距(getattr(self, "设备", None) or getattr(self.op, "设备", None), 截图())
            self.置脚本状态(
                f"拉远视距：早就在最远了，捏合把地图推偏了（右 {平移[0]:.0f}、下 {平移[1]:.0f}），"
                + ("已推回原位" if 回去了 else "推回去一部分")
            )
        except Exception:
            记录当前异常()

    def _双指拉远并确认(self, 次数: int, *, 视觉验证: bool, 最大重试次数: int) -> bool:
        设备 = getattr(self, "设备", None) or getattr(getattr(self, "op", None), "设备", None)
        操作 = getattr(设备, "游戏内拉远视距", None)
        if not callable(操作):
            self.置脚本状态("当前连接不支持安全的游戏内拉远视距，跳过缩放")
            return False

        连续 = getattr(设备, "连续捏合参数", None) is not None
        获取截图 = getattr(getattr(self, "op", None), "获取屏幕图像cv", None)
        if not 视觉验证 or not callable(获取截图):
            if 连续:
                self.置脚本状态("连续捏合需要截图和视觉验证，已跳过缩放")
                return False
            return bool(操作(次数=次数))

        def 取新帧():
            try:
                return 获取截图(0, 0, 800, 600, 强制刷新=True)
            except TypeError:
                return 获取截图(0, 0, 800, 600)
            except Exception:
                记录当前异常()
                return None

        总尝试 = max(1, 1 + int(最大重试次数))
        最后原因 = "未知"
        第几次 = 0
        加试过 = 挪过镜头 = 找过村庄 = 取消过选中 = False
        上次缩放后 = 起始帧 = None
        while 第几次 < 总尝试:
            第几次 += 1
            保活 = getattr(self, "保活心跳", None)
            if callable(保活):
                try:
                    保活(f"拉远视距：第{第几次}/{总尝试}次双指缩放")
                except Exception:
                    记录当前异常()
            缩放前 = 上次缩放后 if 上次缩放后 is not None else 取新帧()
            上次缩放后 = None
            if 连续 and (缩放前 is None or not self._允许连续缩放()):
                return False
            if 缩放前 is not None and self._当前帧已达最远视距(缩放前):
                if not 连续 or not self.外围地形过多(self.评估最远视距外围地形(缩放前)[1]):
                    self._记录已确认最远视距(设备, 缩放前)
                    self.置脚本状态("游戏内真实双指拉远视距已确认生效（当前已达最远视距）")
                    return True
            if 第几次 == 1 and 缩放前 is not None:
                可复用, 缓存相关 = self._可复用已确认最远视距(设备, 缩放前)
                if 可复用:
                    self.置脚本状态(
                        f"游戏内拉远视距：45秒内已确认最远视距且画面未变(相关={缓存相关:.2f})，跳过重复缩放"
                    )
                    return True
            # 近景里找不到空地时第一次取消不了；捏完镜头滑到树林边，下一次就有地方点了。
            if not 取消过选中 and not 连续 and 缩放前 is not None and self._拉远前取消选中(缩放前):
                取消过选中 = True
                缩放前 = 取新帧()
            本轮次数 = 1 if 连续 else max(1, min(3, int(次数)))
            try:
                设备._重试用旧捏合 = 第几次 > 1      # 快手势没拉到底，重试换原来的慢手势
            except AttributeError:
                pass
            执行结果 = bool(操作(次数=本轮次数))
            if callable(保活):
                try:
                    保活(f"拉远视距：第{第几次}/{总尝试}次缩放后复核")
                except Exception:
                    记录当前异常()
            if not 执行结果:
                最后原因 = "设备缩放返回False"
                continue
            延时 = getattr(self, "脚本延时", None)
            if callable(延时):
                try:
                    延时(400 if 连续 else 600)
                except Exception:
                    记录当前异常()
            缩放后 = 取新帧()
            if 缩放后 is None:
                最后原因 = "缩放后截帧失败"
                continue
            if not 连续 and 缩放前 is not None:
                起始帧 = 缩放前 if 起始帧 is None else 起始帧
                self._捏合前后 = (起始帧, 缩放后)
            if 连续:
                上次缩放后 = 缩放后
                if not self._允许连续缩放():
                    return False
                地形命中, 详情 = self.评估最远视距外围地形(缩放后)
                if self.外围地形过多(详情):
                    if 第几次 > 1 and 地形命中 and self.评估拉远前后画面无变化(缩放前, 缩放后)[0]:
                        return self._复位偏移镜头(详情)
                    if 第几次 >= 总尝试 and not 加试过:
                        总尝试 += 1
                        加试过 = True
                    最后原因 = "外围地形占比过高，继续复核"
                    continue
                if 地形命中:
                    self._记录已确认最远视距(设备, 缩放后)
                    return True
                最后原因 = 详情
                continue
            if self._当前帧已达最远视距(缩放后):
                self._记录已确认最远视距(设备, 缩放后)
                self.置脚本状态("游戏内真实双指拉远视距已确认生效（已达最远视距）")
                return True
            已生效, 详情 = self.评估拉远视距视觉效果(缩放前, 缩放后)
            if 已生效 and str(详情).startswith("多尺度") and self._四周几乎没有外围地形(缩放后):
                # rc278：12/18 12:07 多尺度判「缩放比 0.25（匹配度 0.42）」算拉远成功并写进 45 秒缓存，
                # 可画面四周外围地形还是 0（仍是近景）；触控重置后再拉远被这条缓存挡住没再捏，
                # 带着近景去搜敌，20 多个对手都认不出资源建筑。拉远后仍是近景就不算成功。
                已生效 = False
                详情 = f"{详情}；但新画面四周几乎没有外围地形，仍像近景"
            if 已生效:
                self._记录已确认最远视距(设备, 缩放后)
                self.置脚本状态(f"游戏内真实双指拉远视距已确认生效（{详情}）")
                return True
            # rc186：若缩放前尚未见最远视距外围地形、单轮双指拉远后新帧已清晰露出
            # 左右两侧外围地形（由近景直接拉到最远视距，跨尺度过大导致 ORB/多尺度
            # 得分略低于 0.35 且前后帧差异大不满足“无变化”），同样可确定性确认生效。
            # 不放宽外围地形阈值，也不削弱防切桌面复核。
            前已达最远, 前地形详情 = self.评估最远视距外围地形(缩放前)
            前已达最远 = 前已达最远 and not self.外围地形过多(前地形详情)
            后已达最远, 后地形详情 = self.评估最远视距外围地形(缩放后)
            满屏外围 = self.外围地形过多(后地形详情)
            if (not 前已达最远) and 后已达最远 and not 满屏外围:
                self._记录已确认最远视距(设备, 缩放后)
                self.置脚本状态(
                    f"游戏内真实双指拉远视距已确认生效（由近景拉至最远视距：{后地形详情}）"
                )
                return True
            # 已在最远视距时再拉远画面不会变化：不能把“无变化”当失败，
            # 但也不能把“无变化”当成功——必须由新帧外围地形特征确认已达最远。
            无变化, 相关 = self.评估拉远前后画面无变化(缩放前, 缩放后)
            # 只拦「镜头滑进树林」：真到最远时村庄在中间，选中着建筑（夜世界城墙）也照旧放行。
            if 无变化 and 后已达最远 and 满屏外围 and self._中央多是树林(缩放后) and self._还选中着(缩放后):
                详情 = f"还选中着建筑，双指压在按钮上没起作用（{后地形详情}）"
            elif 无变化:
                if 后已达最远:
                    self._记录已确认最远视距(设备, 缩放后)
                    self.置脚本状态(
                        f"游戏内拉远视距：画面已在最远视距（拉远后无进一步变化，相关={相关:.2f}；{后地形详情}）"
                    )
                    return True
                if self.镜头位于地图左上角外围(后地形详情):
                    # rc182 实机：刷墙选中城墙会把镜头平移到地图角落；最远视距下再捏合画面
                    # 不变，但右侧是基地、左右地形判据永不成立 → 启动/切换世界被永久拒绝。
                    # “捏合后画面不变 + 上/左大片外围地形”同样只可能是最远视距。
                    self._记录已确认最远视距(设备, 缩放后)
                    self.置脚本状态(
                        f"游戏内拉远视距：画面已在最远视距且镜头位于地图角落（拉远后无进一步变化，相关={相关:.2f}；{后地形详情}）"
                    )
                    return True
                if self.无变化时两侧有外围地形(后地形详情):
                    # rc275：12/18 10:40~10:45 镜头略偏，最远视距下右侧地形只有 0.16~0.17（门槛 0.18），
                    # 捏了 3 次都不变还被当成「没拉远」，又切后台重置触控，每次白花 36~82 秒。
                    # 捏合后画面不变 + 左右两侧都看得到外围地形，只可能是最远视距。
                    self._记录已确认最远视距(设备, 缩放后)
                    self.置脚本状态(
                        f"游戏内拉远视距：画面已在最远视距（拉远后无进一步变化，相关={相关:.2f}；左右两侧都有外围地形：{后地形详情}）"
                    )
                    return True
                # rc289：镜头偏在地图边上时也是「捏不动、又看不到两侧地形」。12/18 18:31 镜头停在最上边
                # （上=0.42 右=0.45 左下=0.01），6 次都判没生效，自动重启 2 次后整个停机 10 分钟。
                # 往回拖一把：拖得动说明触控正常，四周地形也露出来了，那就是最远视距。
                if not 挪过镜头:
                    挪过镜头 = True
                    新图 = self._拖回偏开的镜头(缩放后, 后地形详情)
                    if 新图 is not None:
                        self._捏合前后, 起始帧 = None, 新图      # 这是特意挪回来的，别又推回去
                    if 新图 is not None:
                        命中, 新详情 = self.评估最远视距外围地形(新图)
                        if not self.外围地形过多(新详情) and (命中 or self.无变化时两侧有外围地形(新详情)):
                            self._记录已确认最远视距(设备, 新图)
                            self.置脚本状态(
                                f"游戏内拉远视距：画面已在最远视距，刚才只是镜头偏在一边，已拖回（{新详情}）"
                            )
                            return True
                详情 = f"{详情}；拉远后画面无变化(相关={相关:.2f})但未见最远视距外围地形（{后地形详情}）"
            elif 后已达最远 and 满屏外围:
                # 满屏树林分不清是近景还是镜头在角落：再捏一次，画面不变才算最远。
                详情 = f"画面几乎都是外围地形，可能还是近景（{后地形详情}）"
                if 第几次 >= 2 and not 找过村庄:
                    找过村庄 = True
                    if self._满屏树林找村庄(缩放后) is not None:
                        self._捏合前后 = 起始帧 = None
                        总尝试 = max(总尝试, 第几次 + 1)
                        self.置脚本状态("拉远视距：镜头跑到地图外面去了，已拖回村庄，再确认一次")
                if 第几次 >= 总尝试 and not 加试过:
                    加试过, 总尝试 = True, 总尝试 + 1
            最后原因 = 详情
            if 第几次 < 总尝试:
                self.置脚本状态(
                    f"游戏内双指拉远视距第{第几次}次未生效（{最后原因}），重试第{第几次 + 1}/{总尝试}次"
                )

        self.置脚本状态(
            f"游戏内双指拉远视距未生效（尝试{总尝试}次后仍未确认视野缩小：{最后原因}）"
        )
        return False

    _操作条按钮名 = frozenset({
        "信息", "資訊", "升级", "升級", "取消", "立即完成", "强化英雄", "英雄殿堂", "转换资源", "探矿者",
        "选择整行", "升级更多", "装备", "研究", "战宠", "收集全部", "编辑布局", "训练部队", "移除",
    })

    def 有选中建筑(self, 图像) -> bool:
        """底部有没有弹出「信息」「升级」那一排按钮；选中时拖地图会把建筑挪走。

        rc339：选中帮手小屋时按钮是「信息、转换资源、探矿者」，原尺寸读漏了「信息」就当成没选中，
        双指有一根压在按钮上，变成拖地图，镜头滑进树林还算「已拉到最远」。所以放大再读、多认几个按钮。
        """
        块 = cv2.resize(图像[470:565, 150:690], None, fx=1.6, fy=1.6, interpolation=cv2.INTER_CUBIC)
        返回 = self.获取OCR引擎()(块)
        结果 = 返回[0] if isinstance(返回, tuple) else 返回
        return any(str(项[1]).replace(" ", "").strip() in self._操作条按钮名 for 项 in (结果 or []))

    def _还选中着(self, 图像) -> bool:
        try:
            return bool(self.有选中建筑(图像))
        except Exception:
            记录当前异常()
            return False

    def _拉远前取消选中(self, 图像) -> bool:
        """rc299：还选中着建筑就双指拉远，镜头会越推越偏，而且拖回镜头也因为「选中着」不敢拖。

        12/19 01:41 英雄殿堂还选中着就重开，4 次拉远把镜头推到右边悬崖，启动检查没过，整个停机。
        """
        try:
            if getattr(self, "_战斗中", False) or not self.有选中建筑(图像):
                return False
            if getattr(self._获取点击页面识别器().识别(图像), "页面", "") != "主世界主页":
                return False
            from 任务流程.建造菜单公共 import _点外围地形取消选中

            if not _点外围地形取消选中(self, "拉远视距前", self.置脚本状态):
                return False
            self.脚本延时(500)
            return True
        except Exception:
            记录当前异常()
            return False

    def _满屏树林找村庄(self, 图像):
        """镜头在村庄外面、满屏都是树林：八个方向轮流拖一把，哪边外围地形变少就往哪边走。

        拖错方向马上拖回来；最多拖 20 下。找到村庄返回新画面，没找到返回 None。
        """
        滑动 = getattr(getattr(getattr(self, "鼠标", None), "_设备", None), "滑动", None)
        if not callable(滑动) or getattr(self, "_战斗中", False):
            return None

        def 看(图):
            详情 = self.评估最远视距外围地形(图)[1]
            占比 = [float(v) for v in re.findall(r"=([0-9.]+)", 详情 or "")]
            return (sum(占比) if len(占比) >= 4 else 4.0), self.外围地形过多(详情)

        def 拖(dx, dy):
            滑动((400, 330), (400 + dx, 330 + dy), 500)
            self.脚本延时(1000)
            return self.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)

        try:
            if getattr(self.识别点击画面(强制=True), "页面", "") != "主世界主页" or self.有选中建筑(图像):
                return None
            最好, _ = 看(图像)
            剩, 有进展 = 20, True
            while 剩 > 0 and 有进展:
                有进展 = False
                for dx, dy in ((170, -130), (-170, -130), (170, 130), (-170, 130),
                               (190, 0), (-190, 0), (0, 150), (0, -150)):
                    while 剩 > 0:
                        新图 = 拖(dx, dy)
                        剩 -= 1
                        值, 还过多 = 看(新图)
                        if 值 > 最好 - 0.15:
                            拖(-dx, -dy)
                            剩 -= 1
                            break
                        最好, 有进展 = 值, True
                        if not 还过多:
                            return 新图
        except Exception:
            记录当前异常()
        return None

    def _拖回偏开的镜头(self, 图像, 地形详情: str):
        """哪边外围地形明显多，就把镜头往另一边拖一把；返回拖动后的新画面，没拖动返回 None。"""
        占比 = {k: float(v) for k, v in re.findall(r"(上|左下|左|右)=([0-9.]+)", 地形详情 or "")}
        if len(占比) < 4 or getattr(self, "_战斗中", False):
            return None
        左 = max(占比["左"], 占比["左下"])
        横 = 60 if 占比["右"] - 左 >= 0.20 else -60 if 左 - 占比["右"] >= 0.20 else 0
        竖 = -110 if 占比["上"] >= 0.25 and 占比["左下"] < 0.10 else 110 if 占比["左下"] >= 0.50 and 占比["上"] < 0.05 else 0
        滑动 = getattr(getattr(getattr(self, "鼠标", None), "_设备", None), "滑动", None)
        if not (横 or 竖) or not callable(滑动):
            return None
        try:
            if getattr(self.识别点击画面(强制=True), "页面", "") != "主世界主页" or self.有选中建筑(图像):
                return None
            滑动((480, 430), (480 + 横, 430 + 竖), 600)
            self.脚本延时(1300)
            新图 = self.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
            return None if self.评估拉远前后画面无变化(图像, 新图)[0] else 新图
        except Exception:
            记录当前异常()
            return None

    def _允许连续缩放(self) -> bool:
        停止 = getattr(self, "停止事件", None)
        继续 = getattr(self, "继续事件", None)
        return not (
            (停止 is not None and 停止.is_set())
            or (继续 is not None and not 继续.is_set())
            or getattr(self, "_宝石保护已触发", False)
            or getattr(self, "_内存保护已触发", False)
            or getattr(self, "_战斗中", False)
            or self.页面恢复失败
        )

    def _复位偏移镜头(self, 详情: str) -> bool:
        """缺少实机标定的安全起点和方向时，不猜测拖动坐标。"""
        记录 = getattr(self, "置脚本状态", None)
        if callable(记录):
            记录(f"镜头可能偏到角落，尚无可靠的回中标定，停止连续缩放：{详情}")
        return False

    # rc182：进攻前视距自检。CoC 的进攻侦察视角沿用主页缩放，主页被拉近时
    # 搜敌会一直“未识别到资源建筑”；手势无效（游戏触控卡住）时最多每 30 分钟
    # 切后台重置一次触控。
    主页视距触控重置冷却秒 = 1800.0
    主页视距触控重置每会话上限 = 3
    主页视距触控重置连续无效禁用次数 = 2
    主页视距触控重置等待主页秒 = 40.0

    def _视距自检取新帧(self):
        获取截图 = getattr(getattr(self, "op", None), "获取屏幕图像cv", None)
        if not callable(获取截图):
            return None
        try:
            try:
                return 获取截图(0, 0, 800, 600, 强制刷新=True)
            except TypeError:
                return 获取截图(0, 0, 800, 600)
        except Exception:
            记录当前异常()
            return None

    def _视距自检已达最远(self, 图像, 刚捏合过: bool = False) -> tuple[bool, str]:
        """满屏树林可能是镜头在角落，也可能是近景：刚捏合过两次才认角落。"""
        if 图像 is None or not hasattr(图像, "shape"):
            return False, "截帧失败"
        已达最远, 详情 = self.评估最远视距外围地形(图像)
        if not 刚捏合过 and self.外围地形过多(详情):
            return False, 详情
        return bool(已达最远 or self.镜头位于地图左上角外围(详情)), 详情

    @classmethod
    def 多侧有外围地形(cls, 地形详情: str) -> bool:
        """上 / 左(含左下) / 右 至少两侧 ≥0.15，又不是满屏树林或贴边近景。"""
        占比 = {k: float(v) for k, v in re.findall(r"(上|左下|左|右)=([0-9.]+)", 地形详情 or "")}
        if len(占比) < 4 or cls.外围地形过多(地形详情) or 占比["左下"] > 0.60:
            return False
        侧们 = (占比["上"], max(占比["左"], 占比["左下"]), 占比["右"])
        return sum(1 for 值 in 侧们 if 值 >= 0.15) >= 2

    def _刚确认拉远且镜头只是偏开(self, 地形详情: str, 有效秒: float = 15.0) -> bool:
        确认时间 = float(getattr(self, "_最近最远视距确认时间", 0.0) or 0.0)
        if 确认时间 <= 0.0 or (time.monotonic() - 确认时间) > 有效秒:
            return False
        return self.多侧有外围地形(地形详情)

    def _视距自检捏合复核(self, 说明: str) -> tuple[bool, str]:
        """捏合后看新画面；像角落又像近景时再捏一次，还是那样才认。"""
        详情 = ""
        for 已捏过 in (False, True):
            成功 = False
            try:
                成功 = bool(self.游戏内拉远视距(次数=3))
            except Exception as 异常:
                self.置脚本状态(f"[视距自检] {说明}手势异常：{异常}")
            图像 = self._视距自检取新帧()
            已达最远, 详情 = self._视距自检已达最远(图像, 已捏过 and 成功)
            if 已达最远 or 已捏过 or not 成功 or not self._视距自检已达最远(图像, True)[0]:
                return 已达最远, 详情
        return False, 详情

    def _视距自检确认主世界主页(self) -> bool:
        识别 = getattr(self, "识别点击画面", None)
        if not callable(识别):
            return False
        try:
            try:
                结果 = 识别(强制=True)
            except TypeError:
                结果 = 识别()
        except Exception:
            记录当前异常()
            return False
        return (
            getattr(结果, "页面", "") == "主世界主页"
            and getattr(结果, "世界", "") == "主世界"
            and float(getattr(结果, "可信度", 0.0) or 0.0) >= 0.70
        )

    def _搜敌时发现近景就先捏(self, 设备) -> None:
        """rc381：上一次搜敌、下兵时发现镜头是近的，那村里「已在最远」就是看错了：不看判断，先真捏两下。"""
        self._进攻前先拉远 = False
        self._清除最远视距缓存()
        捏 = getattr(设备, "游戏内拉远视距", None)
        if not callable(捏):
            return
        try:
            捏(次数=2)
            self.脚本延时(600)
            self.置脚本状态("[视距自检] 上次进攻时镜头是近的，先拉远了再打")
        except Exception:
            记录当前异常()

    def 确保主页最远视距(self) -> bool:
        """进攻前确认主世界主页处于最远视距；拉近则拉远，捏合无效时重置一次游戏触控。

        只在已确认的主世界主页执行；只用双指捏合与（受冷却限制的）切后台/拉回前台，
        绝不点击。判定只认新帧的外围地形特征，不认多尺度缩放比（触控卡住时平移
        会被误读成 0.25 缩放）。返回是否确认最远视距；失败不阻断进攻（由调用方决定）。
        """
        if bool(getattr(self, "_宝石保护已触发", False)) or bool(getattr(self, "_内存保护已触发", False)):
            return False
        if self.停止事件 is not None and self.停止事件.is_set():
            return False
        if getattr(self, "_进攻前先拉远", False) and self._视距自检确认主世界主页():
            self._搜敌时发现近景就先捏(getattr(self, "设备", None) or getattr(getattr(self, "op", None), "设备", None))
        已达最远, 详情 = self._视距自检已达最远(self._视距自检取新帧())
        if 已达最远:
            return True
        if not self._视距自检确认主世界主页():
            return False
        self.置脚本状态(f"[视距自检] 进攻前主页未在最远视距（{详情}），先双指拉远")
        已达最远, 详情 = self._视距自检捏合复核("拉远")
        if 已达最远:
            self.置脚本状态("[视距自检] 已拉回最远视距（新帧外围地形确认）")
            return True
        if self._刚确认拉远且镜头只是偏开(详情):
            # rc276：12/18 11:14 拉远已确认生效（缩放比 0.34），镜头偏到左边（右侧地形 0.06），
            # 严格地形判据不过，又切后台「重置触控」。拉远函数刚确认过、两侧以上都看得到外围地形、
            # 又不是贴边近景，就是镜头偏开，不重置触控。
            self.置脚本状态(f"[视距自检] 已拉到最远视距，镜头偏向一边（{详情}），不重置触控")
            return True

        if bool(getattr(self, "_主页视距触控重置已禁用", False)):
            self.置脚本状态(
                f"[视距自检] 拉远后仍未确认最远视距（{详情}）；本会话触控重置已停用，本轮照常继续"
            )
            return False
        已重置次数 = int(getattr(self, "_主页视距触控重置次数", 0) or 0)
        if 已重置次数 >= self.主页视距触控重置每会话上限:
            self._主页视距触控重置已禁用 = True
            self.置脚本状态(
                f"[视距自检] 本会话触控重置已达上限{self.主页视距触控重置每会话上限}次，"
                "停用触控重置；请人工检查模拟器视距"
            )
            return False
        距上次 = time.perf_counter() - float(getattr(self, "_主页视距触控重置时间", -1e12))
        if 距上次 < self.主页视距触控重置冷却秒:
            self.置脚本状态(
                f"[视距自检] 拉远后仍未确认最远视距（{详情}）；触控重置冷却中"
                f"（剩余{int(self.主页视距触控重置冷却秒 - 距上次)}秒），本轮照常继续"
            )
            return False
        设备 = getattr(self, "设备", None) or getattr(getattr(self, "op", None), "设备", None)
        重置 = getattr(设备, "重置游戏触控状态", None)
        if not callable(重置):
            self.置脚本状态(f"[视距自检] 拉远后仍未确认最远视距（{详情}）；当前连接不支持触控重置")
            return False
        if self.停止事件 is not None and self.停止事件.is_set():
            return False
        诊断 = getattr(设备, "读取触控诊断", None)
        if callable(诊断):
            try:
                self.置脚本状态(f"[视距自检] 触控诊断（重置前，只读）：{诊断()}")
            except Exception:
                记录当前异常()
        self._主页视距触控重置时间 = time.perf_counter()
        self._主页视距触控重置次数 = 已重置次数 + 1
        self.置脚本状态(
            f"[视距自检] 双指拉远对画面无效（{详情}），疑似游戏触控状态卡住："
            "切后台再拉回前台重置触控（不结束游戏进程）"
        )
        # rc278：重置后一定要真的再捏一次，不能被重置前（可能误判的）最远视距缓存挡掉
        self._清除最远视距缓存()
        try:
            已重置, 原因 = 重置()
        except Exception as 异常:
            记录当前异常()
            已重置, 原因 = False, f"异常：{异常}"
        self.置脚本状态(f"[视距自检] 触控重置：{原因}")
        if not 已重置:
            self._记录触控重置结果(False, f"重置未完成：{原因}")
            return False
        截止 = time.perf_counter() + float(self.主页视距触控重置等待主页秒)
        连续主页 = 0
        while time.perf_counter() < 截止 and 连续主页 < 2:
            if self.停止事件 is not None and self.停止事件.is_set():
                return False
            self.脚本延时(1000)
            连续主页 = 连续主页 + 1 if self._视距自检确认主世界主页() else 0
        if 连续主页 < 2:
            self.置脚本状态("[视距自检] 触控重置后未在时限内复核到主世界主页，交给后续页面恢复")
            self._记录触控重置结果(False, "重置后未复核到主世界主页")
            return False
        已达最远, 详情 = self._视距自检捏合复核("重置后拉远")
        if not 已达最远 and callable(诊断):
            try:
                self.置脚本状态(f"[视距自检] 触控诊断（重置后仍无效，只读）：{诊断()}")
            except Exception:
                记录当前异常()
        self._记录触控重置结果(已达最远, 详情)
        return 已达最远

    def 受控重置游戏触控状态(self, 来源: str) -> tuple[bool, str]:
        """HOME 切后台再拉回（重置游戏触控/卡住的云层）的统一受控入口。

        与视距自检共用会话上限/停用标志；另按来源各自 30 分钟冷却。停止、宝石或
        内存保护时一律不动；“游戏确在前台”由设备层 重置游戏触控状态 复核。
        """
        if self.停止事件 is not None and self.停止事件.is_set():
            return False, "已收到停止请求，不切后台"
        if bool(getattr(self, "_宝石保护已触发", False)):
            return False, "宝石保护已触发，不切后台"
        if bool(getattr(self, "_内存保护已触发", False)):
            return False, "内存保护已触发，不切后台"
        if bool(getattr(self, "_主页视距触控重置已禁用", False)):
            return False, "本会话触控重置已停用"
        已重置次数 = int(getattr(self, "_主页视距触控重置次数", 0) or 0)
        if 已重置次数 >= self.主页视距触控重置每会话上限:
            self._主页视距触控重置已禁用 = True
            return False, f"本会话触控重置已达上限{self.主页视距触控重置每会话上限}次"
        冷却表 = getattr(self, "_受控触控重置时间", None)
        if not isinstance(冷却表, dict):
            冷却表 = {}
            self._受控触控重置时间 = 冷却表
        距上次 = time.perf_counter() - float(冷却表.get(来源, -1e12))
        if 距上次 < self.主页视距触控重置冷却秒:
            return False, f"{来源}触控重置冷却中（剩余{int(self.主页视距触控重置冷却秒 - 距上次)}秒）"
        设备 = getattr(self, "设备", None) or getattr(getattr(self, "op", None), "设备", None)
        重置 = getattr(设备, "重置游戏触控状态", None)
        if not callable(重置):
            return False, "当前连接不支持触控重置"
        冷却表[来源] = time.perf_counter()
        self._主页视距触控重置次数 = 已重置次数 + 1
        try:
            return 重置()
        except Exception as 异常:
            记录当前异常()
            return False, f"异常：{异常}"

    def _视距自检确认安全主页(self, 期望世界: str | None = None) -> bool:
        识别 = getattr(self, "识别点击画面", None)
        if not callable(识别):
            return False
        try:
            try:
                结果 = 识别(强制=True)
            except TypeError:
                结果 = 识别()
        except Exception:
            记录当前异常()
            return False
        页面 = str(getattr(结果, "页面", "") or "")
        世界 = str(getattr(结果, "世界", "") or "")
        可信度 = float(getattr(结果, "可信度", 0.0) or 0.0)
        if 期望世界 == "主世界":
            return 页面 == "主世界主页" and 世界 == "主世界" and 可信度 >= 0.70
        if 期望世界 == "夜世界":
            return 页面 == "夜世界主页" and 世界 == "夜世界" and 可信度 >= 0.70
        return (
            (页面 == "主世界主页" and 世界 == "主世界" and 可信度 >= 0.70)
            or (页面 == "夜世界主页" and 世界 == "夜世界" and 可信度 >= 0.70)
        )

    def 尝试触控重置后复核主页拉远(
        self,
        来源: str,
        *,
        期望世界: str | None = None,
        拉远次数: int = 5,
    ) -> bool:
        """经统一受控入口重置游戏触控后，双帧复核主页并重试双指拉远（支持主世界与夜世界）。"""
        self._清除最远视距缓存()
        已重置, 原因 = self.受控重置游戏触控状态(来源)
        self.置脚本状态(f"[视距自检] {来源}触控重置：{原因}")
        if not 已重置:
            return False
        截止 = time.perf_counter() + float(self.主页视距触控重置等待主页秒)
        连续主页 = 0
        while time.perf_counter() < 截止 and 连续主页 < 2:
            if self.停止事件 is not None and self.停止事件.is_set():
                return False
            self.脚本延时(1000)
            连续主页 = 连续主页 + 1 if self._视距自检确认安全主页(期望世界) else 0
        if 连续主页 < 2:
            self.置脚本状态(f"[视距自检] {来源}触控重置后未在时限内复核到安全主页，交给后续页面恢复")
            self._记录触控重置结果(False, f"{来源}重置后未复核到安全主页")
            return False
        已拉远 = False
        try:
            已拉远 = bool(self.游戏内拉远视距(次数=拉远次数))
        except Exception as 异常:
            self.置脚本状态(f"[视距自检] {来源}重置后拉远手势异常：{异常}")
        if not 已拉远:
            已拉远, 详情 = self._视距自检已达最远(self._视距自检取新帧())
        else:
            详情 = "游戏内拉远视距已确认生效"
        self._记录触控重置结果(已拉远, 详情)
        return 已拉远

    def _记录触控重置结果(self, 已修复: bool, 详情: str) -> None:
        """统计连续无效的触控重置；连续无效达阈值即本会话停用，避免反复切后台。"""
        if 已修复:
            self._主页视距触控重置连续无效 = 0
            self.置脚本状态("[视距自检] 触控重置后已拉回最远视距（新帧外围地形确认）")
            return
        连续无效 = int(getattr(self, "_主页视距触控重置连续无效", 0) or 0) + 1
        self._主页视距触控重置连续无效 = 连续无效
        self.置脚本状态(f"[视距自检] 触控重置后仍未确认最远视距（{详情}），连续无效{连续无效}次")
        if 连续无效 >= self.主页视距触控重置连续无效禁用次数:
            self._主页视距触控重置已禁用 = True
            self.置脚本状态(
                f"[视距自检] 触控重置连续{连续无效}次未能拉回最远视距，本会话停用触控重置；"
                "请人工检查模拟器视距（进攻照常继续）"
            )

    def 切出去再切回来(self) -> bool:
        """游戏连接悄悄断了、画面卡着不弹窗时：退到桌面几秒再拉回来，游戏会自己重新连上。不强关游戏。"""
        设备 = getattr(self, "设备", None) or getattr(getattr(self, "op", None), "设备", None)
        目标包名 = str(getattr(设备, "_目标包名", "") or "").strip()
        try:
            if not 目标包名 or str(设备.获取当前前台包名(强制刷新=True) or "") != 目标包名:
                return False
            设备.执行(["shell", "input", "keyevent", "3"], timeout=8)
        except Exception:
            记录当前异常()
            return False
        self.脚本延时(3000)
        return self.安全重启游戏应用()

    def 安全重启游戏应用(self) -> bool:
        """仅在确认 CoC 不在前台时通过 ``am start`` 拉回前台，严禁 force-stop/kill。

        若游戏已在前台、或宝石/内存保护锁已触发，则直接返回 False 不乱操作。
        """
        if bool(getattr(self, "_宝石保护已触发", False)):
            self.置脚本状态("宝石保护已触发，禁止执行安全拉起游戏应用")
            return False
        if bool(getattr(self, "_内存保护已触发", False)):
            self.置脚本状态("内存保护已触发，禁止执行安全拉起游戏应用")
            return False
        设备 = getattr(self, "设备", None) or getattr(getattr(self, "op", None), "设备", None)
        if 设备 is None:
            self.置脚本状态("安全拉起游戏应用不可用：未绑定 ADB 设备")
            return False
        目标包名 = str(getattr(设备, "_目标包名", "") or "").strip()
        if not 目标包名:
            try:
                设置 = self.数据库.获取设置()
                目标包名 = str(getattr(设置, "部落冲突包名", "") or "").strip()
            except Exception:
                记录当前异常()
                目标包名 = ""
        if not 目标包名:
            self.置脚本状态("安全拉起游戏应用不可用：未配置目标游戏包名")
            return False

        安全拉起 = getattr(设备, "安全拉起游戏应用", None)
        if callable(安全拉起):
            已拉起, 原因 = 安全拉起(目标包名)
            if not 已拉起:
                self.置脚本状态(f"安全拉起游戏应用跳过：{原因}")
                return False
            self.置脚本状态(f"安全拉起游戏应用：{原因}")
        else:
            获取前台 = getattr(设备, "获取当前前台包名", None)
            打开应用 = getattr(设备, "打开应用", None)
            if not callable(获取前台) or not callable(打开应用):
                self.置脚本状态("安全拉起游戏应用不可用：设备缺少前台检测或 am start 接口")
                return False
            try:
                try:
                    当前前台 = str(获取前台(强制刷新=True) or "").strip()
                except TypeError:
                    当前前台 = str(获取前台() or "").strip()
            except Exception as 异常:
                self.置脚本状态(f"安全拉起游戏应用跳过：前台包名查询失败（{异常}）")
                return False
            if not 当前前台:
                self.置脚本状态("安全拉起游戏应用跳过：前台包名查询为空，无法确认游戏不在前台")
                return False
            if 当前前台 == 目标包名:
                self.置脚本状态(f"安全拉起游戏应用跳过：游戏（{目标包名}）已在前台")
                return False
            打开应用(目标包名)
            self.置脚本状态(
                f"安全拉起游戏应用：已通过 am start 拉回前台（原前台：{当前前台}）"
            )

        延时 = getattr(self, "脚本延时", None)
        if callable(延时):
            try:
                延时(3000)
            except Exception:
                记录当前异常()
        # 游戏重新拉起后不会保留建筑选中状态。
        from 任务流程.建造菜单公共 import 清除城墙选中标记

        清除城墙选中标记(self, "游戏已安全重新拉起")
        return True

    def 防闲置安全缩放(self, 页面结果=None) -> bool:
        """仅在确认安全主页且无弹窗/无保护锁时，执行一次无害的微小双指缩放/防闲置手势。

        严禁在非安全主页、存在弹窗、或宝石/内存保护已触发时执行任何输入。
        """
        if bool(getattr(self, "_宝石保护已触发", False)):
            return False
        if bool(getattr(self, "_内存保护已触发", False)):
            return False
        if self.停止事件 is not None and self.停止事件.is_set():
            return False

        结果 = 页面结果
        if 结果 is None:
            识别 = getattr(self, "识别点击画面", None)
            if not callable(识别):
                return False
            try:
                结果 = 识别(强制=True)
            except Exception:
                记录当前异常()
                return False

        页面 = str(getattr(结果, "页面", "") or "")
        世界 = str(getattr(结果, "世界", "") or "")
        try:
            可信度 = float(getattr(结果, "可信度", 0.0) or 0.0)
        except (TypeError, ValueError):
            可信度 = 0.0
        if (
            页面 not in {"主世界主页", "夜世界主页"}
            or 世界 != 页面.removesuffix("主页")
            or 可信度 < 0.70
        ):
            return False
        if bool(getattr(结果, "有弹窗", False)) or bool(getattr(结果, "弹窗", False)):
            return False

        设备 = getattr(self, "设备", None) or getattr(getattr(self, "op", None), "设备", None)
        缩放 = getattr(设备, "游戏内拉远视距", None)
        if callable(缩放):
            try:
                return bool(缩放(次数=1))
            except Exception:
                记录当前异常()
                return False
        return False

    def _识别中央游戏提示(self, 屏幕图像) -> dict[str, Any] | None:
        """识别遮挡主世界的教程/活动对话气泡，并返回安全点击点。

        这类对话会把主世界资源栏和入口留在背景中，导致模板识别误以为
        已经可以继续操作。不能只靠 ESC：当前 CoC 测试服的对话气泡对
        Android BACK 不响应，必须点击气泡正文推进。这里仅接受中央、
        下半屏的 OCR 文字和教程/提示关键词，绝不把顶部资源栏、商店或
        地图建筑文字当作可点击目标。
        """
        if 屏幕图像 is None or not hasattr(屏幕图像, "shape"):
            return None
        # rc184：战斗结算页含「奖励：」与底部居中绿色「回营」按钮，极易触发
        # 中央教程气泡误判（12-06 14:59–16:23 连续误点 160 次）。先用轻量页面
        # 识别排除战斗结算页，再结合下方 OCR 结算特征双重拦截。
        try:
            获取识别器 = getattr(self, "_获取点击页面识别器", None)
            if callable(获取识别器):
                页面结果 = 获取识别器().识别(屏幕图像, 战斗中=False)
                if getattr(页面结果, "页面", "") == "战斗结算":
                    return None
        except Exception:
            记录当前异常()
        try:
            高, 宽 = 屏幕图像.shape[:2]
            if 高 < 120 or 宽 < 240:
                return None
            左 = int(宽 * 0.12)
            上 = int(高 * 0.24)
            右 = int(宽 * 0.88)
            下 = int(高 * 0.92)
            区域 = 屏幕图像[上:下, 左:右]
            OCR返回 = self.获取OCR引擎()(区域)
            OCR结果 = OCR返回[0] if isinstance(OCR返回, tuple) else OCR返回
            OCR结果 = list(OCR结果 or [])
            # 部分测试服弹层的绿色“继续”按钮文字在整块中央区域中会
            # 被 RapidOCR 漏掉，但在按钮底部窄区可以识别。补做一次小
            # 区域 OCR，并把框坐标换回中央区域坐标；普通主页底部的
            # “攻击/商店”不含提示关键词，不会形成点击候选。
            # 底部窄区是补充证据，不能在每个普通延时周期都再次启动
            # OCR/ONNX；两秒最多补查一次，保持长期运行的 CPU/内存开销可控。
            当前单调时间 = time.monotonic()
            if 当前单调时间 - float(
                getattr(self, "_中央提示按钮OCR时间", 0.0)
            ) >= 2.0:
                self._中央提示按钮OCR时间 = 当前单调时间
                按钮左 = int(宽 * 0.25)
                按钮上 = int(高 * 0.72)
                按钮右 = int(宽 * 0.75)
                按钮下 = int(高 * 0.98)
                按钮OCR返回 = self.获取OCR引擎()(
                    屏幕图像[按钮上:按钮下, 按钮左:按钮右]
                )
                按钮OCR结果 = list((
                    按钮OCR返回[0]
                    if isinstance(按钮OCR返回, tuple)
                    else 按钮OCR返回
                ) or [])
                for 识别项 in 按钮OCR结果:
                    if not isinstance(识别项, (list, tuple)) or len(识别项) < 2:
                        continue
                    try:
                        原框 = 识别项[0]
                        偏移框 = [
                            [
                                float(点[0]) + 按钮左 - 左,
                                float(点[1]) + 按钮上 - 上,
                            ]
                            for 点 in 原框
                        ]
                        OCR结果.append((偏移框, 识别项[1], *识别项[2:]))
                    except (TypeError, ValueError, IndexError):
                        continue
        except Exception as 异常:
            记录当前异常()
            if self.是否内存异常(异常):
                self.触发内存保护("中央提示OCR", 异常)
            return None

        # 排除主世界/夜世界战斗结算页特征：结算页会同时出现「奖励：」与
        # 底部绿色「回营」按钮、摧毁率/损耗的部队/获得战利品等文案，绝不是教程气泡。
        结算排除词 = (
            "回营", "回營", "returnhome", "获得战利品", "獲得戰利品",
            "损耗的部队", "損耗的部隊", "摧毁率", "摧毀率", "维政中",
            "战斗结算", "戰鬥結算", "你赢了", "你贏了", "你输了", "你輸了",
            # 设置窗：12/26 启动时窗正好开着，把「宝箱奖励几率」当成提示点了，跳去浏览器，挂机停住
            "隐私保护政策", "隱私保護政策", "服务条款", "服務條款", "家长指南", "家長指南", "制作人员", "製作人員",
            "几率", "幾率", "机率", "機率", "概率", "更多设置", "更多設定", "帮助与支持", "幫助與支援",
        )
        全部规范文本 = [
            self._规范升级弹窗OCR文本(项[1])
            for 项 in OCR结果
            if isinstance(项, (list, tuple)) and len(项) >= 2
        ]
        if any(
            any(排除词 in 文本 for 排除词 in 结算排除词)
            for 文本 in 全部规范文本
            if 文本
        ):
            return None

        提示关键词 = (
            "首领", "就是你", "新晋", "欢迎", "恭喜", "冠军", "奖励",
            "记得", "领取", "村长", "解锁", "能力", "護盾", "护盾",
            "魔法護盾", "魔法护盾", "繼續", "继续", "继續", "继绩",
            "繼績", "reward", "welcome",
            "congrat", "leader", "chief",
        )
        命中 = []
        for 识别项 in OCR结果:
            if not isinstance(识别项, (list, tuple)) or len(识别项) < 2:
                continue
            文本 = self._规范升级弹窗OCR文本(识别项[1])
            if not 文本 or not any(关键词.lower() in 文本 for 关键词 in 提示关键词):
                continue
            框 = self._解析升级弹窗OCR框(识别项)
            if 框 is None:
                continue
            x1, y1, x2, y2 = 框
            中心x = (x1 + x2) / 2 + 左
            中心y = (y1 + y2) / 2 + 上
            # 只接受中央对话正文；顶部资源栏、右下商店和普通建筑
            # 标签都不在这个区域内。
            if not (
                宽 * 0.18 <= 中心x <= 宽 * 0.82
                and 高 * 0.48 <= 中心y <= 高 * 0.88
            ):
                continue
            命中.append((x1, y1, x2, y2, 中心x, 中心y, 文本))

        if not 命中:
            return None
        def 是继续按钮文本(文本内容: str) -> bool:
            return any(
                关键词 in 文本内容
                for 关键词 in ("繼續", "继续", "继續", "继绩", "繼績")
            )

        # 测试服偶尔只识别到能力说明正文，漏掉绿色按钮上的“继续”。
        # 正文只能作为“确实存在中央提示”的证据，不能作为点击点；
        # 此时在同一帧下方寻找宽阔的绿色按钮几何，避免点击说明文字。
        绿色按钮中心 = None
        try:
            hsv = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2HSV)
            绿色 = cv2.inRange(
                hsv,
                np.array([35, 45, 55], dtype=np.uint8),
                np.array([95, 255, 255], dtype=np.uint8),
            )
            高度, 宽度 = 屏幕图像.shape[:2]
            绿色[: int(高度 * 0.68), :] = 0
            绿色[:, : int(宽度 * 0.18)] = 0
            绿色[:, int(宽度 * 0.82) :] = 0
            绿色 = cv2.morphologyEx(
                绿色, cv2.MORPH_CLOSE, np.ones((5, 9), dtype=np.uint8)
            )
            轮廓, _ = cv2.findContours(
                绿色, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
            )
            候选按钮 = []
            for 轮廓项 in 轮廓:
                x, y, w, h = cv2.boundingRect(轮廓项)
                面积 = w * h
                if (
                    w >= 宽度 * 0.12
                    and h >= 高度 * 0.06
                    and h <= 高度 * 0.20
                    and 2.0 <= w / max(h, 1) <= 6.5
                    and y + h / 2 >= 高度 * 0.76
                    and 面积 >= 宽度 * 高度 * 0.006
                ):
                    候选按钮.append((面积, x + w / 2, y + h / 2))
            if 候选按钮:
                _, 按钮x, 按钮y = max(候选按钮)
                绿色按钮中心 = (
                    int(round(按钮x * 800 / 宽度)),
                    int(round(按钮y * 600 / 高度)),
                )
        except (cv2.error, TypeError, ValueError):
            绿色按钮中心 = None

        明确继续 = [项 for 项 in 命中 if 是继续按钮文本(项[6])]
        def 是中央底部安全按钮(点击点) -> bool:
            """教程/能力提示的继续按钮必须位于画面中央。"""
            try:
                点击x, 点击y = 点击点
                # 主世界左下区域包含世界切换飞艇、攻击入口和其它常驻
                # HUD。教程正文关键词一旦被地图 OCR 误命中，旧版绿色
                # 几何回退会把这些控件当成“继续”，实际把主世界切到
                # 夜世界。真正的能力/教程继续按钮在中央下方安全带内。
                return (
                    800 * 0.32 <= float(点击x) <= 800 * 0.68
                    and 600 * 0.72 <= float(点击y) <= 600 * 0.90
                )
            except (TypeError, ValueError):
                return False

        if not 明确继续 and 绿色按钮中心 is not None:
            # 只有在提示正文已经命中关键词、且底部绿色按钮同帧存在时，
            # 才允许用几何按钮中心代替漏掉的按钮 OCR。
            if not 是中央底部安全按钮(绿色按钮中心):
                return None
            _, _, _, _, _, _, 文本 = max(
                命中,
                key=lambda 项: (项[2] - 项[0]) * (项[3] - 项[1]),
            )
            return {"文本": 文本, "点击点": 绿色按钮中心}

        # 能力说明页的正文框比底部绿色“继续”按钮更大。优先选择
        # 明确的继续文字，并要求它位于下方按钮区域。没有按钮文字或
        # 绿色按钮几何时安全停止，不回退到说明正文点击。
        if not 明确继续:
            return None
        _, _, _, _, 中心x, 中心y, 文本 = max(
            明确继续,
            key=lambda 项: (
                1 if 项[5] >= 高 * 0.70 else 0,
                (项[2] - 项[0]) * (项[3] - 项[1]),
            ),
        )
        点击点 = (
            int(round(中心x * 800 / 宽)),
            int(round(中心y * 600 / 高)),
        )
        if not 是中央底部安全按钮(点击点):
            return None
        return {
            "文本": 文本,
            "点击点": 点击点,
        }

    # 剧情引导每 180 秒最多点击 8 次；一次完整的大本营升级引导约需
    # 箭头 1 次 + 对话 2 次 + 关闭面板 1 次。超出说明画面没有按预期推进，
    # 回到安全待命而不是反复点击。
    剧情引导点击窗口秒 = 180.0
    剧情引导窗口最多点击 = 8

    def _剧情引导新帧(self):
        try:
            return self.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
        except TypeError:
            return self.op.获取屏幕图像cv(0, 0, 800, 600)

    def _OCR确认大本营升级标题(self, 屏幕图像, 标题区域) -> bool:
        """升级完成面板必须由标题文字确认；OCR 不可用时不点击。"""
        try:
            import cv2

            if 屏幕图像.shape[:2] != (600, 800):
                屏幕图像 = cv2.resize(屏幕图像, (800, 600), interpolation=cv2.INTER_AREA)
            x, y, 宽, 高 = (int(值) for 值 in 标题区域)
            区域 = 屏幕图像[max(0, y): y + 高, max(0, x): x + 宽]
            OCR返回 = self.获取OCR引擎()(区域)
            OCR结果 = OCR返回[0] if isinstance(OCR返回, tuple) else OCR返回
            文本 = "".join(
                str(项[1]) for 项 in (OCR结果 or [])
                if isinstance(项, (list, tuple)) and len(项) > 1
            )
        except Exception as 异常:
            记录当前异常()
            if self.是否内存异常(异常):
                self.触发内存保护("剧情引导OCR", 异常)
            return False
        文本 = 文本.replace(" ", "")
        return "升级" in 文本 and any(词 in 文本 for 词 in ("大本营", "大本營", "本营", "本營"))

    def 推进剧情引导(self, 屏幕图像=None, *, 允许HUD可见: bool = False) -> bool:
        """识别大本营升级或新功能解锁后的剧情引导并点击唯一安全的推进点。

        只点击：引导箭头指向的安全建筑（默认 HUD 隐藏；显式允许时也支持
        HUD 可见的新功能解锁箭头并按同位冷却防死循环）、白色剧情对话气泡、
        “大本营已升级！”面板右上角红色 X。过场动画只等待，不点跳过；
        从不点击购买、宝石、跳过或加速按钮。识别需两张新帧一致，
        证据不足时返回 False，由调用方保持现有安全待命。
        """
        if bool(getattr(self, "_战斗中", False)):
            return False
        停止事件 = getattr(self, "停止事件", None)
        if 停止事件 is not None and 停止事件.is_set():
            return False
        from 任务流程.剧情引导识别 import 识别剧情引导

        try:
            if 屏幕图像 is None:
                屏幕图像 = self._剧情引导新帧()
            候选 = 识别剧情引导(屏幕图像, 允许HUD可见=允许HUD可见)
        except Exception:
            记录当前异常()
            return False
        if not 候选:
            return False
        if 候选.get("点击点") is None:
            现在 = time.monotonic()
            if 现在 - float(getattr(self, "_剧情过场上次日志", 0.0) or 0.0) >= 30.0:
                self._剧情过场上次日志 = 现在
                self.置脚本状态("检测到剧情过场动画；不点击跳过，等待动画自然结束")
            return False

        现在 = time.monotonic()
        记录 = [
            时间 for 时间 in (getattr(self, "_剧情引导点击记录", None) or [])
            if 现在 - 时间 < self.剧情引导点击窗口秒
        ]
        self._剧情引导点击记录 = 记录
        if len(记录) >= self.剧情引导窗口最多点击:
            if 现在 - float(getattr(self, "_剧情引导限流日志", 0.0) or 0.0) >= 60.0:
                self._剧情引导限流日志 = 现在
                self.置脚本状态(
                    f"剧情引导{int(self.剧情引导点击窗口秒)}秒内已点击{len(记录)}次仍未结束；"
                    "停止自动推进，保持安全待命"
                )
            return False

        # HUD 可见型解锁箭头防死循环：同一坐标区域（±28px）30 分钟内最多尝试 2 次，
        # 避免可选提示箭头原地不动时反复点击。
        if 候选.get("类型") == "解锁引导箭头":
            点表 = [
                项 for 项 in (getattr(self, "_解锁引导点记录", None) or [])
                if 现在 - 项[2] < 1800.0
            ]
            self._解锁引导点记录 = 点表
            cx, cy = 候选["点击点"]
            同位次数 = sum(1 for px, py, _ in 点表 if abs(px - cx) <= 28 and abs(py - cy) <= 28)
            if 同位次数 >= 2:
                return False

        # 第二张新帧必须给出同类型、相近位置的点击点（兼容箭头轻微上下弹跳动画），排除转场残帧。
        self.脚本延时(400)
        try:
            复核图像 = self._剧情引导新帧()
            复核 = 识别剧情引导(复核图像, 允许HUD可见=允许HUD可见)
        except Exception:
            记录当前异常()
            return False
        if (
            not 复核
            or 复核.get("类型") != 候选.get("类型")
            or 复核.get("点击点") is None
        ):
            return False
        x1, y1 = 候选["点击点"]
        x2, y2 = 复核["点击点"]
        最大漂移y = 24 if 复核["类型"] in {"引导箭头", "解锁引导箭头"} else 12
        if abs(x1 - x2) > 14 or abs(y1 - y2) > 最大漂移y:
            return False
        if 复核["类型"] == "大本营升级完成" and not self._OCR确认大本营升级标题(
            复核图像, 复核.get("标题区域", (0, 0, 0, 0))
        ):
            self.置脚本状态("疑似大本营升级完成面板，但标题文字未确认；不点击，保持安全待命")
            return False

        x, y = 复核["点击点"]
        self.置脚本状态(
            f"检测到剧情引导【{复核['类型']}】：{复核.get('依据', '')}；"
            f"点击{x},{y}推进（不点购买/宝石/跳过/加速）"
        )
        if 复核["类型"] == "大本营升级完成":
            # 只有经 OCR 标题确认的升级面板红色 X 走已确认安全按钮通道。
            点击成功 = self.点击已确认安全按钮(x, y, 延时=800)
        else:
            # 箭头与对话框走普通点击：保留鼠标层宝石保护回调和点击后
            # 宝石/商店危险页复核。
            点击成功 = self.点击(x, y, 延时=800, 是否精确点击=True)
        if not 点击成功:
            self.置脚本状态("剧情引导点击未被执行，保持安全待命")
            return False
        记录.append(time.monotonic())
        self._剧情引导点击记录 = 记录
        if 复核["类型"] == "解锁引导箭头":
            点表 = list(getattr(self, "_解锁引导点记录", None) or [])
            点表.append((x, y, time.monotonic()))
            self._解锁引导点记录 = 点表[-12:]
        self._点击识别截图 = None
        self._点击识别截图时间 = 0.0
        return True

    def 推进连续剧情引导(self, *, 最多步数: int = 12, 允许HUD可见: bool = True) -> int:
        """检测到教学箭头或对白气泡后连续跟跑至本段引导结束，返回成功推进步数。"""
        步数 = 0
        for _ in range(max(1, int(最多步数))):
            停止事件 = getattr(self, "停止事件", None)
            if 停止事件 is not None and 停止事件.is_set():
                break
            if not self.推进剧情引导(允许HUD可见=允许HUD可见):
                break
            步数 += 1
            self.脚本延时(900)
        return 步数

    def 清理中央游戏提示(self, 屏幕图像=None) -> bool:
        """点击一页已确认的中央提示，返回是否确实处理了提示。"""
        if bool(getattr(self, "_战斗中", False)):
            return False
        if 屏幕图像 is None:
            try:
                屏幕图像 = self.op.获取屏幕图像cv(
                    0, 0, 800, 600, 强制刷新=True
                )
            except TypeError:
                屏幕图像 = self.op.获取屏幕图像cv(0, 0, 800, 600)
        候选 = self._识别中央游戏提示(屏幕图像)
        if not 候选:
            return False
        x, y = 候选["点击点"]
        self.置脚本状态(
            f"检测到中央教程/活动提示：{候选['文本']}；"
            f"点击对话气泡{ x},{ y}推进，不进入商店或宝石页面"
        )
        if not self.点击已确认安全按钮(x, y, 延时=220):
            self.页面恢复失败 = True
            self.置脚本状态("中央教程/活动提示点击失败，禁止继续操作")
            return False
        # 清除点击前缓存，下一页必须重新抓取同一 CoC display 的画面。
        self._点击识别截图 = None
        self._点击识别截图时间 = 0.0
        return True

    def 安全返回键(self, 说明: str = "", *, 已确认可关闭面板: bool = False) -> bool:
        """受限地发送 Android BACK，默认拒绝。

        Android 的 BACK 在 CoC 根页面会直接把游戏退回模拟器启动器。过去的
        ``世界切换超时`` / ``主页校验`` 把“页面未知”当成可恢复状态，因此
        会在识别抖动时触发这个危险动作。现在只有调用方已经用专用模板确认
        了一个可关闭的游戏内面板时才允许一次 BACK；战斗、结算、未知页面一律
        不发送，保留画面并停止后续点击。
        """
        if not 已确认可关闭面板:
            self.置脚本状态(
                f"安全返回键已拒绝{('（' + 说明 + '）') if 说明 else ''}："
                "未确认可关闭面板；页面未知时禁止用ESC/返回键恢复"
            )
            self.页面恢复失败 = True
            return False

        if bool(getattr(self, "_战斗中", False)):
            self.置脚本状态(
                f"安全返回键已拒绝{('（' + 说明 + '）') if 说明 else ''}："
                "战斗期间禁止发送ESC/返回键，保留当前战斗画面"
            )
            self.页面恢复失败 = True
            return False

        # 调用方曾经确认过面板，不代表面板现在仍然存在。面板可能已经
        # 被点击关闭，或识别结果正好跨越转场；此时 Android BACK 会把
        # CoC 退回模拟器启动器。发送前对已知危险页面做最后一次复核。
        页面识别函数 = getattr(self, "识别点击画面", None)
        if callable(页面识别函数):
            try:
                页面结果 = 页面识别函数(强制=True)
                当前页面 = str(getattr(页面结果, "页面", "") or "")
                禁止返回页面 = {
                    "主世界主页",
                    "夜世界主页",
                    "战斗中",
                    "战斗过渡",
                    "战斗结算",
                    "战斗奖励选择",
                    "宝箱领奖页",
                    "断线弹窗",
                    "系统维护",
                    "登录页",
                    "模拟器桌面",
                }
                if 当前页面 in 禁止返回页面:
                    self.置脚本状态(
                        f"安全返回键已拒绝{('（' + 说明 + '）') if 说明 else ''}："
                        f"发送前确认当前页面为{当前页面}，禁止退出游戏或破坏战斗状态"
                    )
                    self.页面恢复失败 = True
                    return False
            except Exception as 异常:
                self.置脚本状态(
                    f"安全返回键已拒绝{('（' + 说明 + '）') if 说明 else ''}："
                    f"发送前页面复核失败：{异常}"
                )
                self.页面恢复失败 = True
                return False
        设备 = getattr(getattr(self, "op", None), "设备", None)
        获取前台包名 = getattr(设备, "获取当前前台包名", None)
        if callable(获取前台包名):
            try:
                当前包名 = 获取前台包名()
                目标包名 = str(getattr(self.设置, "部落冲突包名", "") or "")
                if not 当前包名 or not 目标包名 or 当前包名 != 目标包名:
                    self.置脚本状态(
                        f"安全返回键已拒绝{('（' + 说明 + '）') if 说明 else ''}："
                        f"CoC不在前台（当前={当前包名 or '未知'}，目标={目标包名 or '未知'}）"
                    )
                    self.页面恢复失败 = True
                    return False
            except Exception as 异常:
                self.置脚本状态(
                    f"安全返回键已拒绝{('（' + 说明 + '）') if 说明 else ''}："
                    f"无法确认CoC前台状态：{异常}"
                )
                self.页面恢复失败 = True
                return False

        按键 = getattr(getattr(self, "键盘", None), "按字符按压", None)
        if not callable(按键):
            self.置脚本状态("安全返回键已拒绝：缺少键盘控制器")
            self.页面恢复失败 = True
            return False
        return 按键("esc") is not False

    def _获取点击页面识别器(self):
        """懒加载轻量页面识别器，避免启动时初始化额外模型。"""
        识别器 = getattr(self, "_点击页面识别器", None)
        if 识别器 is None:
            from 模块.检测.页面识别器 import 页面识别器
            识别器 = 页面识别器(self.获取模板识别器())
            识别器.取画面尺寸 = self._原图尺寸
            self._点击页面识别器 = 识别器
        return 识别器

    def _原图尺寸(self):
        """最近一张截图没缩放以前的 (宽, 高)，查不到返回 None。"""
        设备 = getattr(self, "设备", None) or getattr(getattr(self, "op", None), "设备", None)
        return getattr(设备, "_最近截图尺寸", None)

    def _获取点击识别截图(self, 强制: bool = False):
        """按场景复用页面护栏截图，避免高频输入反复 ``screencap``。

        战斗中没有商店或宝石购买入口，页面护栏的职责是确认仍在战斗、
        及时发现结算页。因此 0.75 秒一帧已足够；这能避免下兵时把 ADB
        transport、OpenCV 和模拟器渲染线程同时压满。主世界仍保留较短
        缓存，以便点击建筑后立即发现资源不足/宝石确认页。
        """
        当前时间 = time.monotonic()
        上次时间 = float(getattr(self, "_点击识别截图时间", 0.0))
        上次截图 = getattr(self, "_点击识别截图", None)
        帧标识 = getattr(self.op, "获取帧标识", None)
        def 来源():
            return id(self.op), 帧标识() if callable(帧标识) else None
        战斗中 = bool(getattr(self, "_战斗中", False))
        if getattr(self, "_运行节流场景", "活跃") == "低频":
            缓存窗口秒 = float(getattr(self, "_低频点击缓存秒", 1.60) or 1.60)
        else:
            缓存窗口秒 = 0.75 if 战斗中 else 0.20
        # 强制仅用于主世界点击后的确认。战斗中的“强制”不应绕过底层
        # ADB 截图节流，否则一次连点会产生一张新全屏图。
        if (
            not 强制
            and 上次截图 is not None
            and getattr(self, "_点击截图来源", None) == 来源()
            and 当前时间 - 上次时间 <= 缓存窗口秒
        ):
            return 上次截图
        屏幕图像 = self.op.获取屏幕图像cv(
            0,
            0,
            800,
            600,
            强制刷新=bool(强制 and not 战斗中),
        )
        self._点击识别截图 = 屏幕图像
        self._点击截图来源 = 来源()
        # 按截图完成时刻计时：慢截图设备（实体手机约 1.4 秒）否则每次点击都
        # 重新截全屏；模拟器截图很快，行为基本不变。
        self._点击识别截图时间 = time.monotonic()
        return 屏幕图像

    def _识别战后奖励按钮(self, 屏幕图像, 识别器, 当前页面):
        """只在战后短窗口复用 OCR，识别新奖励框与可验证的跳过操作。"""
        战斗中 = bool(getattr(self, "_战斗中", False))
        # “仍要跳过宝箱动画”确认框会被页面识别归为多按钮弹窗；它只在下面
        # 的战后奖励窗口内才参与 OCR，窗口外的普通多按钮弹窗不受影响。
        if 当前页面 not in {
            "主世界主页", "战斗中", "战斗过渡", "未知", "战斗星级奖励", "多按钮弹窗"
        }:
            return None
        现在 = time.monotonic()
        截止时间 = float(
            getattr(self, "_战后星级奖励检查截止时间", 0.0) or 0.0
        )
        奖励动画处理中 = bool(
            getattr(self, "_战后奖励动画处理中", False)
        )
        战后奖励窗口已确认 = 截止时间 > 0 and 现在 <= 截止时间
        if not 奖励动画处理中 and not 战后奖励窗口已确认:
            return None
        if 战斗中 and not 奖励动画处理中:
            try:
                if 识别器._战斗倒计时分数(屏幕图像) >= 0.90:
                    return None
            except (AttributeError, TypeError, ValueError):
                return None

        当前帧ID = id(屏幕图像)
        if 当前帧ID == getattr(self, "_战后奖励OCR缓存帧ID", None):
            return getattr(self, "_战后奖励OCR缓存候选", None)
        上次检查 = float(getattr(self, "_战后奖励OCR检查时间", 0.0) or 0.0)
        if 现在 - 上次检查 < 1.0:
            self._战后奖励OCR缓存帧ID = 当前帧ID
            self._战后奖励OCR缓存候选 = None
            return None

        self._战后奖励OCR检查时间 = 现在
        self._战后奖励OCR缓存帧ID = 当前帧ID
        self._战后奖励OCR缓存候选 = None
        try:
            OCR返回 = self.获取OCR引擎()(屏幕图像, use_cls=False)
            OCR结果 = OCR返回[0] if isinstance(OCR返回, tuple) else OCR返回
            候选 = 识别器.识别战后奖励按钮(
                屏幕图像,
                OCR结果,
                奖励动画处理中=(
                    奖励动画处理中
                    or (战后奖励窗口已确认 and not 战斗中)
                ),
            )
        except Exception as 异常:
            记录当前异常()
            if self.是否内存异常(异常):
                self.触发内存保护("战后奖励OCR", 异常)
            self._战后奖励OCR缓存候选 = None
            return None
        self._战后奖励OCR缓存候选 = 候选
        return 候选

    def 识别点击画面(self, 强制: bool = False):
        """点击前/后执行一次轻量页面识别，只记录状态，不发送输入。"""
        try:
            屏幕图像 = self._获取点击识别截图(强制=强制)
            结果 = self._获取点击页面识别器().识别(
                屏幕图像,
                战斗中=bool(getattr(self, "_战斗中", False)),
            )
            页面识别器 = self._获取点击页面识别器()
            战后候选 = self._识别战后奖励按钮(
                屏幕图像,
                页面识别器,
                str(getattr(结果, "页面", "") or ""),
            )
            self._最近战后奖励按钮候选 = (
                (*战后候选, id(屏幕图像)) if 战后候选 else None
            )
            if 战后候选:
                操作, _ = 战后候选
                结果 = replace(
                    结果,
                    页面="战斗星级奖励",
                    世界=None,
                    可信度=0.99,
                    依据=(f"战后奖励OCR与按钮位置确认：{操作}",),
                )
            # 夜世界红色等级徽章是有用的备用特征，但实机主世界在
            # 动画/地图纹理经过左上角时曾出现过“只有红徽章命中”的
            # 单帧误判。点击护栏不能把这种单帧结果当成已经切换世界：
            # 一旦本上下文刚确认过主世界，红徽章单独命中就先返回未知，
            # 让调用方等待下一帧，而不是继续发送主世界或夜世界入口点击。
            页面 = str(getattr(结果, "页面", "") or "")
            依据 = tuple(getattr(结果, "依据", ()) or ())
            if 页面 == "战斗结算" and (
                getattr(self, "_看部落战中", False)
                or time.monotonic() < float(getattr(self, "_刚换对手到", 0.0) or 0.0)
            ):
                # rc355：逐个看对手基地时，换基地的过场有一帧像结算页，会把输入锁住。
                # rc356：打资源点「下一个」后的云层也一样，两天里 37 次把输入锁住几秒。
                页面, 依据 = "未知", ("正在换对手，不是战斗结算",)
                结果 = replace(结果, 页面=页面, 世界=None, 可信度=0.0, 依据=依据)
            尺寸 = self._原图尺寸()
            # rc358：游戏永远是横屏。模拟器刚开机停在竖屏的应用中心，曾被认成战斗结算、把输入锁住。
            self._不是游戏画面 = isinstance(尺寸, tuple) and len(尺寸) == 2 and 尺寸[1] > 尺寸[0] or 像系统画面(屏幕图像)
            if self._不是游戏画面:
                页面, 依据 = "未知", (不是游戏画面说明,)
                结果 = replace(结果, 页面=页面, 世界=None, 可信度=0.0, 依据=依据)
            if 页面 == "战斗奖励候选超时":
                if self._超时前再试选奖励():
                    return self.识别点击画面(强制=True)
                self._奖励候选超时安全停止(
                    "连续新帧仍未确认安全战斗或搜敌页面"
                )
            上次主页世界 = getattr(self, "_最近确认主页世界", None)
            if (
                页面 == "夜世界主页"
                and 上次主页世界 == "主世界"
                and 依据
                and all("夜世界红色等级徽章" in str(项) for 项 in 依据)
            ):
                结果 = replace(
                    结果,
                    页面="未知",
                    世界=None,
                    可信度=0.0,
                    依据=("夜世界红色等级徽章单帧命中，等待连续确认",),
                )
            elif 页面 == "主世界主页":
                self._最近确认主页世界 = "主世界"
                任务端口.取("顺手看")(self, 屏幕图像)       # 右下角的工人数
            elif 页面 == "夜世界主页":
                self._最近确认主页世界 = "夜世界"
            # 结算页可能先由回营状态机、启动接管或其他页面轮询识别到，
            # 下一次普通输入才进入 ``输入前安全检查``。结算保护时间戳若只
            # 在输入护栏的后半段登记，就会出现“已经识别结算页 -> 下一次
            # 先扫描中央宝石模板 -> 误报危险页”的真实跨流程回归。统一
            # 页面识别一旦确认结算类页面就立即登记短暂过渡保护；这只会
            # 阻断输入，不会点击、发送 ESC，也不会放宽宝石保护。
            if 页面 in {"战斗结算", "战斗奖励选择", "战斗星级奖励"}:
                self._最近结算视觉时间 = time.monotonic()
                self._结算视觉跨帧阻断日志 = False
            if 页面 == "战斗结算":
                self._最近结算页时间 = time.monotonic()
                try:
                    结算可信度 = float(getattr(结果, "可信度", 0.0) or 0.0)
                except (TypeError, ValueError):
                    结算可信度 = 0.0
                if 结算可信度 >= 0.90:
                    self._本场结算视觉时间 = time.monotonic()
                    self._结算后强战斗帧数 = 0
                    self._结算后倒计时掩码 = None
                    self._结算后战斗复核日志 = False
            elif 页面 in {"主世界主页", "夜世界主页"}:
                # 已回主页：本场结束，下一场重新开始计。
                self._本场结算视觉时间 = 0.0
            elif 页面 == "战斗中" and bool(getattr(self, "_战斗中", False)):
                # 复核确认仍在战斗时，清除上一帧的结算候选，避免短暂
                # 误报让后续真实下兵被无期限地交给回营流程。
                self._最近结算视觉时间 = 0.0
                self._结算视觉跨帧阻断日志 = False
            self._最近点击页面结果 = 结果
            日志键 = (结果.页面, 结果.世界, 结果.依据)
            if 日志键 != getattr(self, "_上次点击页面日志键", None):
                self.置脚本状态(f"点击护栏画面识别：{结果.摘要()}")
                self._上次点击页面日志键 = 日志键
                self._上次点击页面日志时间 = time.monotonic()
            return 结果
        except Exception as 异常:
            # 识别器故障不能把输入线程打死；危险页面仍由宝石保护的
            # 独立识别负责拦截，下一次点击会重新尝试页面识别。
            上次错误时间 = float(getattr(self, "_点击页面识别错误时间", 0.0))
            现在 = time.monotonic()
            if 现在 - 上次错误时间 >= 2.0:
                self.置脚本状态(f"点击护栏画面识别暂时失败：{异常}")
                self._点击页面识别错误时间 = 现在
            if self.是否内存异常(异常):
                self.触发内存保护("点击护栏", 异常)
            return None

    def _系统维护页阻断输入(self, 页面结果) -> bool:
        """维护页出现时阻断所有普通/战斗输入并安全停止。"""
        if getattr(页面结果, "页面", "") != "系统维护":
            return False
        self.页面恢复失败 = True
        if not getattr(self, "_系统维护页已记录", False):
            self.置脚本状态(
                "点击护栏检测到官方系统维护页面，禁止继续输入；保留CoC前台并安全停止"
            )
            self._系统维护页已记录 = True
        try:
            self.停止事件.set()
        except Exception:
            记录当前异常()
        return True

    def 输入前安全检查(self) -> bool:
        """供原始鼠标路径使用；返回 True 表示必须阻断本次输入。"""
        if not 任务上下文._现在允许输入(self):
            return True
        if getattr(self, "_内存保护已触发", False):
            return True
        if getattr(self, "_正在开启奖励宝箱", False):
            return True
        if self.检查宝石商店危险页面():
            return True
        结果 = getattr(self, "_最近点击页面结果", None)
        if 结果 is None:
            结果 = self.识别点击画面()
        # 匹配等待页只有一个“取消”按钮：任何输入都只可能取消匹配，
        # 一律阻断，等待游戏端自行进入战斗。
        if 结果 is not None and getattr(结果, "页面", "") == "搜索对手中":
            return True
        # 夜世界圣水车弹窗：只放行底部绿色“收集”按钮与右上角关闭 X。
        # 该页曾被误判为升级详情而拒绝收集；现在由页面识别器单独区分，
        # 这里按同帧按钮框逐点复核，其余坐标（行内按钮、商店、宝石）一律阻断。
        if 结果 is not None and getattr(结果, "页面", "") == "圣水车弹窗":
            return not self._圣水车弹窗放行当前点击()
        # 建筑和英雄建造菜单展开（已通过双重特征+两帧一致确认）：默认仅放行右上角关闭 X；
        # 仅当建造菜单公共流程已核验底部标签切换或 OCR 安全条目并短暂置位 _建造菜单内安全点击中
        # 时放行该次点击（仍完整受上方宝石/商店危险页面检查约束），其余坐标一律阻断。
        if 结果 is not None and getattr(结果, "页面", "") == "建造菜单展开":
            if getattr(self, "_建造菜单内安全点击中", False):
                return False
            return not self._建造菜单展开放行当前点击()
        # 只认到一帧的建造菜单（两帧确认还没完成）：只放行同一帧重新定位到的右上角红叉。
        # 2026-12-17 09:37 起，关菜单前总是先拍第一帧，点的时候永远“还没确认”，
        # 红叉被拦了约 900 次，挂机卡了 3 个多小时。
        if (
            结果 is not None
            and getattr(结果, "页面", "") == "未知"
            and any("建造菜单展开候选" in str(项) for 项 in (getattr(结果, "依据", ()) or ()))
        ):
            # 和两帧确认的那一支一样：建造菜单流程已核验过的切页、条目点击照常放行。
            # rc239~rc241 漏了这一句，「军队升级」「英雄装备」页签被拦，研究、装备升级切不过去。
            if getattr(self, "_建造菜单内安全点击中", False):
                return False
            return not self._建造菜单展开放行当前点击()
        # 城墙任务已经通过 OCR 定位到二次确认按钮时，确认点击拥有更高
        # 优先级。升级确认页的几何特征与普通“升级详情”面板相同；如果
        # 先进入下面的通用关闭器，它会点击右上角 X，随后原确认坐标必然
        # 被拒绝，表现为“找到了升级按钮但始终升级不了”。此标志只由
        # 升级城墙.确认城墙升级提交在已确认标题、费用和按钮后短暂设置，
        # 因此这里只放行这一枚已验证的资源确认点击，不放行其它输入。
        if (
            getattr(self, "_城墙升级确认中", False)
            and 结果 is not None
            and 结果.页面 == "升级详情弹窗"
        ):
            if not getattr(self, "_城墙升级确认放行日志", False):
                self.置脚本状态(
                    "已通过OCR确认城墙二次确认按钮，允许当前确认点击；"
                    "禁止通用升级面板关闭器介入"
                )
                self._城墙升级确认放行日志 = True
            return False
        # 官方 Google Play 评分提示会在战斗回营后覆盖主世界。它不是
        # 宝石/商店页，旧护栏会把它当成未知主世界并把下一次任务点击
        # 送到弹窗按钮。只有轻量页面识别结果为“未知”时才启动低频 OCR，
        # 避免把每一次普通输入都变成一次完整 OCR 推理。只允许自动点击
        # “稍后/稍後”，不点击“评论”或“不再显示”，且完成后阻断当前输入。
        if (
            结果 is not None
            and 结果.页面 == "多按钮弹窗"
            and getattr(self, "_研究面板已确认", False)
        ):
            # 研究目标页本身包含左右大卡片，通用页面识别会把它归为
            # “多按钮弹窗”。只有研究流程已经确认过标题和目标结构时，
            # 才允许该流程继续点目标/确认；关闭研究面板后会清除标记。
            return False
        if (
            结果 is not None
            and 结果.页面 == "多按钮弹窗"
            and getattr(self, "_移除部队确认中", False)
        ):
            # 自动配兵清空普通兵种时的“移除部队？”确认框。只有编辑军队
            # 流程已用 OCR 确认标题、且确认按钮不含宝石字样时才短暂设置，
            # 点完立即清除；只放行这一次确认点击。
            return False
        部落竞赛占用点击 = bool(
            getattr(self, "_部落竞赛面板已确认", False)
            or getattr(self, "_部落竞赛流程中", False)
        )
        if (
            结果 is not None
            and 部落竞赛占用点击
            and 结果.页面 not in _部落竞赛关闭X不可绕过页面
            and (
                结果.页面 in _部落竞赛安全输入页面
                # 竞赛任务已经用关闭模板和附近禁点复核确认这次 X。页面识别
                # 可能把活动列表误分成升级详情；只对这一个受控点击放行。
                or getattr(self, "_部落竞赛安全关闭X点击中", False)
            )
        ):
            # 只在竞赛相关页面或竞赛任务确认的关闭 X 点击中跳过通用
            # 活动/升级详情 OCR。其它弹窗继续走下方原有清理和阻断分支。
            return False
        if 结果 is not None and 结果.页面 == "选择卡片弹窗":
            self.清理选择卡片弹窗(getattr(self, "_点击识别截图", None))
            # 无论关闭是否成功，都阻断原始输入；失败时由清理器设置
            # 页面恢复失败，防止任何任务穿透弹窗误点卡片或宝石。
            return True
        if 结果 is not None and 结果.页面 == "宝箱领奖页":
            self.清理宝箱领奖页(getattr(self, "_点击识别截图", None))
            return True
        if 结果 is not None and 结果.页面 == "零食提示弹窗":
            self.清理零食提示弹窗(getattr(self, "_点击识别截图", None))
            return True
        if (
            not getattr(self, "_战斗中", False)
            and (结果 is None or getattr(结果, "页面", "") == "未知")
        ):
            当前帧 = getattr(self, "_点击识别截图", None)
            if 当前帧 is None and getattr(self, "op", None) is not None:
                try:
                    当前帧 = self._获取点击识别截图(强制=False)
                except Exception:
                    记录当前异常()
                    当前帧 = None
            if 当前帧 is not None:
                from 任务流程.主世界打鱼 import 奖励宝箱
                if 奖励宝箱.识别宝箱页(当前帧) is not None:
                    self.清理敲宝箱页(当前帧)
                    return True
        if 结果 is not None and 结果.页面 == "活动弹窗":
            当前帧 = getattr(self, "_点击识别截图", None)
            已关闭活动 = self.清理主世界活动弹窗(当前帧)
            if (
                not 已关闭活动
                and not getattr(self, "页面恢复失败", False)
            ):
                self.置脚本状态(
                    "已识别活动弹窗但未完成安全关闭，阻断当前输入；"
                    "禁止点击活动入口、商店或宝石"
                )
            return True
        if 结果 is not None and 结果.页面 in {"部落竞赛面板", "部落竞赛任务详情"}:
            self.置脚本状态(
                f"检测到{结果.页面}，非部落竞赛流程禁止穿透点击"
            )
            return True
        if 结果 is not None and 结果.页面 == "升级详情弹窗":
            当前帧 = getattr(self, "_点击识别截图", None)
            已关闭 = self.关闭升级详情弹窗(当前帧)
            # 活动面板与升级详情共用几何特征，轻量识别可能先返回升级
            # 页面。若升级 OCR 未确认标题，立即把同一帧交给活动专用
            # 关闭器；它还会要求活动文案、红色 X 和主世界背景三重证据。
            if not 已关闭 and not getattr(self, "页面恢复失败", False):
                已关闭活动 = self.清理主世界活动弹窗(当前帧)
                if 已关闭活动:
                    return True
            else:
                已关闭活动 = False
            if (
                not 已关闭
                and not 已关闭活动
                and not getattr(self, "页面恢复失败", False)
            ):
                self.置脚本状态(
                    "已识别升级详情弹窗但未完成安全关闭，阻断当前输入；"
                    "禁止点击立即完成、宝石或商店"
                )
            # 升级详情即使已安全关闭，也必须阻断触发本次检查的原始
            # 点击，下一次输入必须重新抓取主页画面。
            return True
        if 结果 is not None and 结果.页面 == "多按钮弹窗":
            self.清理官方评分弹窗()
            # OCR未确认文字或关闭失败时同样阻断，禁止穿透弹窗点击。
            return True
        if (
            结果 is not None
            and 结果.页面 == "未知"
            and self.清理官方评分弹窗()
        ):
            return True
        if self._系统维护页阻断输入(结果):
            return True
        if 结果 is not None and 结果.页面 == "战斗星级奖励":
            self.处理战斗星级奖励弹窗(强制=True)
            return True
        if 结果 is not None and 结果.页面 == "断线弹窗":
            self.页面恢复失败 = True
            if not getattr(self, "_断线弹窗已记录", False):
                self.置脚本状态(
                    "检测到 CoC 连接中断弹窗，禁止继续点击；"
                    "保留游戏前台，等待登录恢复流程或人工重新登入"
                )
                self._断线弹窗已记录 = True
            if getattr(self, "_战斗中", False):
                try:
                    self.停止事件.set()
                except Exception:
                    记录当前异常()
            return True
        # 升级详情面板会把主世界入口遮住，但不一定命中宝石/商店模板。
        # 只有在轻量页面识别已经判为未知时才运行这个几何预检，避免
        # 给战斗和普通主世界点击增加一张额外截图；检测到后只关闭红色
        # X，并阻断当前点击，等待下一次调用重新确认页面。
        if (
            not getattr(self, "_战斗中", False)
            and 结果 is not None
            and 结果.页面 == "未知"
        ):
            if self.关闭升级详情弹窗():
                return True
            if getattr(self, "页面恢复失败", False):
                return True
        # 主世界/夜世界 HUD 可能仍露在升级详情面板后方，轻量页面识别
        # 因此会返回“主页”。只在当前缓存帧出现中央标题栏+右上角红色
        # X 的几何候选时，复用同一个安全关闭器做 OCR 复核；普通主页
        # 没有该候选，不会额外执行 OCR，也不会影响战斗输入路径。
        if (
            not getattr(self, "_战斗中", False)
            and not getattr(self, "_城墙升级确认中", False)
            and not getattr(self, "_城墙升级资源点击中", False)
            and 结果 is not None
            and 结果.页面 in {"主世界主页", "夜世界主页"}
            # 部落竞赛流程只在确认主页后才点活动按钮，期间不做这项 OCR 预检。
            and not getattr(self, "_部落竞赛流程中", False)
        ):
            # 活动/奖励面板会保留底层资源栏，轻量识别因此可能仍返回
            # “主页”。先做纯几何的红色 X + 中央面板预检；只有命中候选
            # 才调用安全关闭器，避免普通主页每次输入都触发 OCR。
            当前帧 = getattr(self, "_点击识别截图", None)
            try:
                活动关闭点 = (
                    当前帧 is not None
                    and self._检测主世界活动弹窗关闭点(当前帧)
                )
            except Exception:
                记录当前异常()
                活动关闭点 = None
            if 活动关闭点:
                if self.清理主世界活动弹窗(当前帧):
                    return True
                if getattr(self, "页面恢复失败", False):
                    return True
        # 主世界/夜世界 HUD 可能仍露在升级详情面板后方，轻量页面识别
        # 因此会返回“主页”。只在当前缓存帧出现中央标题栏+右上角红色
        # X 的几何候选时，复用同一个安全关闭器做 OCR 复核；普通主页
        # 没有该候选，不会额外执行 OCR，也不会影响战斗输入路径。
        if (
            not getattr(self, "_战斗中", False)
            and not getattr(self, "_城墙升级确认中", False)
            and not getattr(self, "_城墙升级资源点击中", False)
            and 结果 is not None
            and 结果.页面 in {"主世界主页", "夜世界主页"}
        ):
            try:
                有升级面板候选 = (
                    当前帧 is not None
                    and self._检测升级详情弹窗关闭点(当前帧) is not None
                )
            except Exception:
                记录当前异常()
                有升级面板候选 = False
            if 有升级面板候选:
                if self.关闭升级详情弹窗(当前帧):
                    return True
                if getattr(self, "页面恢复失败", False):
                    return True
        # 结果页出现后，禁止战斗线程继续点击兵栏/法术栏；这里不发送
        # ESC，避免把正常结算页误退出，回营任务负责后续处理。
        if (
            getattr(self, "_战斗中", False)
            and 结果 is not None
            and 结果.页面 == "战斗结算"
        ):
            self._战斗结束已确认 = True
            if not getattr(self, "_结算点击已拦截日志", False):
                self.置脚本状态("点击护栏：已识别战斗结算页，阻止继续下兵")
                self._结算点击已拦截日志 = True
            return True
        return False

    @staticmethod
    def _定位官方评分弹窗稍后按钮(OCR结果) -> tuple[int, int] | None:
        """从官方评分弹窗 OCR 中定位安全的“稍后/稍後”按钮。"""
        项目 = [
            项 for 项 in (OCR结果 or [])
            if isinstance(项, (list, tuple)) and len(项) > 1
        ]
        全部文本 = "".join(
            str(项[1]).replace(" ", "").replace("\n", "")
            for 项 in 项目
        )
        # OCR 会把《部落冲突》中的“冲/衝”以及“评分/評分”截断或误读。
        # 评分弹窗仍要求“部落 + GooglePlay + 稍后/稍後”三项组合证据，
        # 不依赖完整标题，避免原图分辨率下因少一个“评”字而漏掉弹窗。
        if any(词 not in 全部文本 for 词 in 任务上下文.评分弹窗必需词):
            return None
        for 项 in 项目:
            文本 = str(项[1]).replace(" ", "").replace("\n", "")
            if not any(词 in 文本 for 词 in 任务上下文.评分弹窗稍后词):
                continue
            try:
                框 = [
                    (float(点[0]), float(点[1]))
                    for 点 in 项[0]
                ]
                if len(框) < 2:
                    continue
                x = int(round(sum(点[0] for 点 in 框) / len(框)))
                y = int(round(sum(点[1] for 点 in 框) / len(框)))
                # 评分按钮位于弹窗下半部；这是安全范围校验，不是固定
                # 点击坐标，实际输入使用 OCR 框中心并通过安全点击入口。
                if y >= 任务上下文.评分弹窗按钮最低y:
                    return x, y
            except (TypeError, ValueError, IndexError):
                continue
        return None

    def 清理官方评分弹窗(self, 屏幕图像=None) -> bool:
        """安全关闭官方评分提示，只允许点击“稍后/稍後”。"""
        if bool(getattr(self, "_战斗中", False)):
            return False
        if getattr(self, "_内存保护已触发", False):
            return False
        try:
            # 评分提示只会在回营/主页低频出现；限制 OCR 频率，避免把
            # 资源/城墙任务的每一次普通点击变成一次完整 OCR 推理。
            当前时间 = time.monotonic()
            上次检查 = float(getattr(self, "_评分弹窗上次检查时间", 0.0))
            if 当前时间 - 上次检查 < 2.0 and 屏幕图像 is None:
                return False
            self._评分弹窗上次检查时间 = 当前时间
            if 屏幕图像 is None:
                try:
                    屏幕图像 = self.op.获取屏幕图像cv(
                        0, 0, 800, 600, 强制刷新=True
                    )
                except TypeError:
                    屏幕图像 = self.op.获取屏幕图像cv(0, 0, 800, 600)
            OCR结果, _ = self.获取OCR引擎()(屏幕图像)
            坐标 = self._定位官方评分弹窗稍后按钮(OCR结果)
            if 坐标 is None:
                return False
            self.置脚本状态(
                f"检测到官方评分提示，安全点击稍后/稍後：{坐标[0]},{坐标[1]}；"
                "禁止点击评论和不再显示"
            )
            if not self.点击已确认安全按钮(坐标[0], 坐标[1], 延时=350):
                self.置脚本状态("官方评分提示稍后按钮输入被拒绝，保持当前画面")
                return False
            self._点击识别截图 = None
            self._点击识别截图时间 = 0.0
            return True
        except Exception as 异常:
            记录当前异常()
            if self.是否内存异常(异常):
                self.触发内存保护("官方评分提示", 异常)
            return False

    def _奖励候选挂起护栏(self, 页面结果) -> bool:
        """候选等待最多三秒；不确认安全页面就安全停止，避免无限拦截。"""
        页面 = str(getattr(页面结果, "页面", "") or "")
        依据 = tuple(getattr(页面结果, "依据", ()) or ())
        开始时间 = getattr(self, "_奖励候选输入挂起开始时间", None)
        挂起上限秒 = max(
            0.5,
            float(getattr(self, "奖励候选输入挂起上限秒", 3.0) or 3.0),
        )

        if 页面 == "战斗奖励候选超时":
            if self._超时前再试选奖励():
                return True
            return self._奖励候选超时安全停止(
                "页面识别器确认候选超过挂起时限仍未有明确安全页面"
            )
        if 页面 in {"战斗中", "搜索对手中"}:
            self._奖励候选输入挂起开始时间 = None
            self._奖励候选输入挂起日志 = False
            return False

        有奖励候选 = (
            页面 == "战斗过渡"
            and any("奖励选择候选需" in str(项) for 项 in 依据)
        )
        当前时间 = None
        if 有奖励候选 and 开始时间 is None:
            当前时间 = time.monotonic()
            开始时间 = 当前时间
            self._奖励候选输入挂起开始时间 = 开始时间

        if 开始时间 is not None and (
            页面 in {"", "未知", "战斗过渡"} or 页面结果 is None
        ):
            if 当前时间 is None:
                当前时间 = time.monotonic()
            已挂起秒 = max(0.0, 当前时间 - float(开始时间))
            if 已挂起秒 >= 挂起上限秒:
                if self._超时前再试选奖励():
                    return True
                return self._奖励候选超时安全停止(
                    f"连续未知/过渡页面已挂起{已挂起秒:.1f}秒，超过{挂起上限秒:.1f}秒上限"
                )
            if not getattr(self, "_奖励候选输入挂起日志", False):
                self.置脚本状态(
                    f"奖励选择候选待确认（已等待{已挂起秒:.1f}/{挂起上限秒:.1f}秒）；阻断输入"
                )
                self._奖励候选输入挂起日志 = True
            return True

        if 页面 not in {"战斗过渡", "未知", ""}:
            self._奖励候选输入挂起开始时间 = None
            self._奖励候选输入挂起日志 = False
        return False

    def _超时前再试选奖励(self) -> bool:
        """停机前最后用文字确认一次：读到「选择一项奖励」就选好继续，读不到才停。

        2026-12-13 09:16 打出三星后，奖励页一直在画面上，只因横幅时认得时认不得就停机，
        空等 10 分钟，那场三星也没记下来。
        """
        if getattr(self, "_正在超时前选奖励", False):
            return False
        self._正在超时前选奖励 = True
        try:
            if not self.尝试选择战斗奖励():
                return False
        except Exception:
            记录当前异常()
            return False
        finally:
            self._正在超时前选奖励 = False
        self._奖励候选输入挂起开始时间 = None
        self._奖励候选输入挂起日志 = False
        return True

    def _奖励候选超时安全停止(self, 原因: str) -> bool:
        self._奖励候选输入挂起开始时间 = None
        self.页面恢复失败 = True
        if not getattr(self, "_奖励候选超时已记录", False):
            self.置脚本状态(
                f"奖励选择候选超时：{原因}；安全停止任务并保留当前画面，不点击、不发送ESC"
            )
            self._奖励候选超时已记录 = True
        try:
            self.停止事件.set()
        except Exception:
            记录当前异常()
        return True

    def _过期结算缓存已回到主页(self) -> bool:
        """缓存的结算/星级奖励页面结果过期时，用新截图复核是否已回到主页。

        实机 rc168 17:50 现场：圣水车边缘拖动把夜世界海面滚入画面，单帧
        被识别为“战斗星级奖励”。该结果留在 ``_最近点击页面结果`` 中，
        之后没有新的点击刷新缓存；下一次夜世界进攻入口点击时，结算锁
        仅凭这条过期缓存拒绝输入，任务进入安全待命并消耗唯一的自动恢复
        额度。这里只在战斗状态机 *没有* 确认本场结束时调用：强制重新
        截图识别，新帧为高置信主页才清除结算视觉保护并放行；否则维持
        原锁定行为。不发送任何输入。
        """
        try:
            新结果 = self.识别点击画面(强制=True)
        except Exception:
            记录当前异常()
            return False
        页面 = str(getattr(新结果, "页面", "") or "") if 新结果 is not None else ""
        try:
            置信度 = float(getattr(新结果, "可信度", 0.0) or 0.0)
        except (TypeError, ValueError):
            置信度 = 0.0
        if 页面 not in {"主世界主页", "夜世界主页"} or 置信度 < 0.70:
            return False
        self._最近结算视觉时间 = 0.0
        self._结算视觉跨帧阻断日志 = False
        self._结算输入已锁定日志 = False
        self._非战斗结算输入已拦截 = False
        self.置脚本状态(
            f"结算页缓存已过期，新截图复核为高置信{页面}，解除结算输入锁；不发送ESC"
        )
        return True

    def 发送死亡通知(self, 原因: str):
        """通知监控中心：当前任务异常终止并请求恢复

        设置停止事件，让线程在下一个延时点退出。
        同时发送消息给监控中心，告知任务已异常终止，等待监控中心按策略恢复。

        参数:
            原因: 异常终止原因描述
        """
        self.置脚本状态(f"任务异常终止，已通知监控恢复，原因：{原因}")

        # 通知监控中心（仅作通知，监控中心会等待线程自然结束后重启）
        self.消息队列.put({
            "类型": "死亡通知",
            "原因": 原因
        })

        # 立即设置停止事件，让线程在下一个延时点退出
        self.停止事件.set()

    def 保存待命现场截图(
        self,
        原因: str,
        屏幕图像=None,
        *,
        截图目录=None,
        最大留图数: int = 50,
        容量上限MB: float | None = None,
    ) -> Optional[Path]:
        """待命超阈值时保存高画质 JPG 现场截图（受张数与目录总容量上限约束，满额停写绝不删旧图）。"""
        保存路径: Optional[Path] = None
        if 屏幕图像 is None and not getattr(self, "_内存保护已触发", False):
            屏幕图像 = getattr(self, "_点击识别截图", None)
            if 屏幕图像 is None:
                op = getattr(self, "op", None)
                取图 = getattr(op, "获取屏幕图像cv", None)
                if callable(取图):
                    try:
                        屏幕图像 = 取图(0, 0, 800, 600)
                    except Exception:
                        记录当前异常()
                        屏幕图像 = None

        if 屏幕图像 is not None and hasattr(屏幕图像, "shape"):
            try:
                from 模块.异常留证 import 是近几天的, 检查目录容量是否超限, 累加目录字节缓存, 默认容量上限MB
                from 工具包.运行路径 import 解析数据子路径

                目标目录 = Path(截图目录) if 截图目录 else 解析数据子路径("数据集", "待命现场")
                目标目录.mkdir(parents=True, exist_ok=True)
                上限 = max(1, int(最大留图数))
                if 容量上限MB is None:
                    有效容量上限MB = float(getattr(self, "待命现场容量上限MB", 默认容量上限MB))
                else:
                    有效容量上限MB = float(容量上限MB)
                # 达到张数或总容量上限后立即停止写入新图，绝不自动删除任何已有文件；
                # 清理由主人手动处理或批准。
                已有数量 = sum(
                    1
                    for 项 in 目标目录.iterdir()
                    if 项.is_file()
                    and 项.name.startswith("standby_")
                    and 项.suffix.lower() in {".png", ".jpg", ".jpeg"}
                    and 是近几天的(项)
                )
                已提示集合 = getattr(self, "_已提示待命容量上限目录", None)
                if not isinstance(已提示集合, set):
                    已提示集合 = set()
                    self._已提示待命容量上限目录 = 已提示集合
                容量超限, 目录总字节 = (
                    检查目录容量是否超限(
                        目标目录, 有效容量上限MB, 已提示目录集合=已提示集合
                    )
                    if 有效容量上限MB > 0
                    else (False, 0)
                )
                if 容量超限:
                    目录键 = os.path.normcase(os.path.abspath(str(目标目录)))
                    if 目录键 not in 已提示集合:
                        已提示集合.add(目录键)
                        当前MB = 目录总字节 / (1024.0 * 1024.0)
                        self.置脚本状态(
                            f"待命现场目录总容量已达上限（当前 {当前MB:.1f} MB / 上限 {有效容量上限MB:.1f} MB），"
                            "已停止写入新截图且未删除任何旧图，如需清理请由主人手动处理或批准"
                        )
                    编码成功, 图片数据 = False, None
                elif 已有数量 >= 上限:
                    self.置脚本状态(
                        f"待命现场截图已达上限{上限}张，本次不再保存（不会自动删除旧图）"
                    )
                    编码成功, 图片数据 = False, None
                else:
                    编码成功, 图片数据 = cv2.imencode(
                        ".jpg", 屏幕图像, [int(cv2.IMWRITE_JPEG_QUALITY), 90]
                    )
                if 编码成功 and 图片数据 is not None:
                    序号 = int(getattr(self, "_待命现场截图序号", 0)) + 1
                    self._待命现场截图序号 = 序号
                    时间戳 = time.strftime("%Y%m%d_%H%M%S")
                    毫秒 = int((time.time() % 1) * 1000)
                    文件名 = f"standby_{时间戳}_{毫秒:03d}_{序号:04d}.jpg"
                    候选路径 = 目标目录 / 文件名
                    图片字节 = 图片数据.tobytes()
                    候选路径.write_bytes(图片字节)
                    累加目录字节缓存(目标目录, len(图片字节))
                    保存路径 = 候选路径
            except Exception as 异常:
                try:
                    self.置脚本状态(f"待命现场截图保存失败（不影响继续待命）：{异常}")
                except Exception:
                    记录当前异常()

        try:
            self.置脚本状态(
                f"[待命告警] {原因}"
                + (f"；已保存现场截图至 {保存路径}" if 保存路径 else "")
            )
        except Exception:
            记录当前异常()

        队列 = getattr(self, "消息队列", None)
        入队 = getattr(队列, "put_nowait", None)
        if callable(入队):
            try:
                入队({
                    "类型": "待命超时告警",
                    "原因": 原因,
                    "截图路径": str(保存路径) if 保存路径 else "",
                })
            except Exception:
                记录当前异常()

        return 保存路径

    def 处理异常(self, 任务名: str, 异常: Exception, 是否重启游戏=True, 是否重启机器人=True):
        """统一异常处理入口

        参数:
            任务名: 触发异常的任务类名
            异常: 捕获到的异常对象
            是否重启游戏: 是否尝试将游戏应用置于前台（受安全锁约束）
            是否重启机器人: 是否发送死亡通知，让监控中心重启机器人线程
        """
        异常文本 = str(异常)
        是否资源保护 = self.是否内存异常(异常)
        if 是否资源保护:
            # 主机/模拟器提交额度不足时，不能再为了异常处理抓一张图；
            # 否则“保护已触发”会被二次截图包装成连续 ADB 错误。
            self.置脚本状态(
                f"任务[{任务名}] 已因资源保护停止：{异常}；"
                "当前不是普通ADB断线，不再截图、OCR或自动重连"
            )
        else:
            self.置脚本状态(f"任务[{任务名}] 异常：{异常}")
        是否战斗中 = bool(getattr(self, "_战斗中", False))
        # 异常时不能把 Android 前台从当前画面切走。尤其是战斗中、ADB
        # 截图断连和页面超时，自动打开应用可能打断战斗，甚至把模拟器
        # 切到启动器/其他应用；这些情况统一安全停止，等待人工确认。
        from 核心.异常 import 是否禁止自动恢复, 是游戏不在前台

        禁止自动恢复 = 是否战斗中 or 是否禁止自动恢复(异常)

        if 是否资源保护:
            是否重启游戏 = False
            是否重启机器人 = False
            if "主机内存保护已触发" in 异常文本:
                触发保护 = getattr(self, "触发内存保护", None)
                if callable(触发保护):
                    触发保护(任务名, 异常)
            self.置脚本状态(
                "资源保护安全锁：保留当前游戏和模拟器，不启动、切换或关闭任何应用；"
                "请先释放模拟器内存后再手动启动任务"
            )
        elif 是游戏不在前台(异常):
            # rc366：游戏闪退、退到桌面时点击会被拒绝并抛错。以前当成程序出错，把整条线程停掉、
            # 一分多钟后从头再来（12/23 05:05）；停在这里转入待命就行，待命里会把游戏重新打开。
            是否重启游戏 = 是否重启机器人 = False
            self.页面恢复失败 = True
            self.置脚本状态("游戏不在前台，这一步先停下，转入待命把游戏重新打开")
        elif 是否重启游戏 and 禁止自动恢复:
            是否重启游戏 = False
            self.置脚本状态(
                "异常恢复安全锁：保留当前游戏页面，不启动、切换或关闭任何应用；"
                "请确认模拟器画面后手动继续"
            )

        if 是否重启游戏:
            # 不强制结束游戏进程，避免识别/截图错误造成游戏循环重启。
            包名 = self.数据库.获取设置().部落冲突包名
            self.置脚本状态("尝试恢复游戏前台（不结束游戏进程）")
            try:
                self.设备.打开应用(包名)
            except Exception as 恢复异常:
                self.记录警告(f"未能恢复游戏前台：{恢复异常}")

        if 是否重启机器人:
            self.发送死亡通知(f"任务[{任务名}] 异常：{异常}")

    def 等待暂停恢复(self, 轮询秒: float = 0.25) -> bool:
        """若当前处于暂停状态，在工作线程允许休眠并阻塞至继续或停止。"""
        继续事件 = getattr(self, "继续事件", None)
        停止事件 = getattr(self, "停止事件", None)
        if 继续事件 is None or 继续事件.is_set():
            return False

        防休眠 = getattr(self, "_防休眠控制器", None)
        if 防休眠 is not None and callable(getattr(防休眠, "允许休眠", None)):
            防休眠.允许休眠()

        间隔 = max(0.05, float(轮询秒))
        已暂停 = False
        while not 继续事件.is_set():
            if 停止事件 is not None and 停止事件.is_set():
                return False
            已暂停 = True
            检查释放 = getattr(self, "检查空闲或内存释放识别模型", None)
            if callable(检查释放):
                检查释放(检查间隔秒=10.0)
            wait_fn = getattr(继续事件, "wait", None)
            if callable(wait_fn):
                wait_fn(间隔)
            else:
                time.sleep(间隔)

        if 停止事件 is not None and 停止事件.is_set():
            return False
        if 防休眠 is not None and callable(getattr(防休眠, "保持唤醒", None)):
            防休眠.保持唤醒()
        return 已暂停

    def 保活心跳(self, 说明: str = "", 超时秒: float = 60.0) -> bool:
        """在合法长循环的每次迭代中续期心跳，避免无刷屏日志导致误判无心跳。

        只有循环本身仍在推进迭代时才会调用；若线程在截图、OCR、ADB 或锁中
        真正卡死，将停止续期，监控中心仍会按超时阈值触发心跳超时。
        """
        停止事件 = getattr(self, "停止事件", None)
        if 停止事件 is not None:
            try:
                if 停止事件.is_set():
                    return False
            except Exception:
                记录当前异常()
                return False
        续期回调 = getattr(self, "续期心跳", None)
        if not callable(续期回调):
            return False
        try:
            超时秒数 = max(10.0, float(超时秒 or 60.0))
        except (TypeError, ValueError):
            超时秒数 = 60.0
        try:
            续期回调(超时秒数, str(说明 or "").strip())
        except TypeError:
            续期回调(超时秒数)
        return True

    def _续期长时等待心跳(self, 剩余秒数: float) -> bool:
        """在合法长时等待循环内定期续期心跳，避免监控中心误判无心跳。"""
        说明 = str(getattr(self, "_长时等待说明", "") or "长时等待中").strip()
        if 剩余秒数 >= 60:
            说明 = f"{说明}（剩余约{int(剩余秒数 // 60)}分钟）"
        else:
            说明 = f"{说明}（剩余约{max(1, int(剩余秒数))}秒）"
        超时秒数 = float(getattr(self, "长时等待心跳超时秒", 60.0))
        续期回调 = getattr(self, "续期心跳", None)
        if callable(续期回调):
            try:
                续期回调(超时秒数, 说明)
            except TypeError:
                续期回调(超时秒数)
            return True
        if bool(getattr(self, "_任务计划长时间等待", False)):
            置状态 = getattr(self, "置脚本状态", None)
            if callable(置状态):
                置状态(说明, 超时秒数)
                return True
        return False

    def 脚本延时(self, 毫秒数):
        """脚本延时方法 - 可中断、可暂停、支持定时任务的智能延时

        这是整个机器人框架的核心延时方法，不仅仅是简单的 time.sleep()，
        它承担了多个关键职责：

        职责1：精确延时
            - 以1毫秒为单位进行延时
            - 适用于模拟人类操作的随机延时

        职责2：响应停止事件（可中断）
            - 每毫秒检查停止事件，确保能快速响应停止请求
            - 收到停止事件时立即清理资源并抛出 SystemExit

        职责3：响应暂停事件（可暂停）
            - 检测到暂停时阻塞等待，直到收到继续信号
            - 不占用 CPU，线程会进入等待状态

        职责4：定时任务管理（定时上报）
            - 每秒检查一次是否需要发送状态上报
            - 基于实际时间间隔，不受短延时影响
            - 即使频繁调用短延时（如5ms），也最多每秒检查一次

        参数:
            毫秒数: 延时的毫秒数

        异常:
            SystemExit: 收到停止事件时抛出，用于终止任务线程

        使用示例:
            上下文.脚本延时(500)  # 延时500毫秒
            上下文.脚本延时(random.randint(400, 600))  # 随机延时，模拟人类

        注意事项:
            - 不要使用 time.sleep()，始终使用此方法
            - 延时期间可以被停止事件中断
            - 延时期间可以被暂停事件暂停
        """

        try:
            总秒数 = max(0.0, int(毫秒数 or 0) / 1000.0)
        except (TypeError, ValueError):
            总秒数 = 0.0
        if 总秒数 <= 0:
            return

        # 旧实现每毫秒执行一次 Python 循环。战斗等待、页面等待和待机
        # 累积起来会变成每个机器人每秒约 1000 次唤醒，多个机器人或
        # Tk/ONNX 同时运行时会明显抬高 CPU。使用 Event.wait 休眠，仍
        # 保留停止/暂停的及时响应，并把唤醒频率限制在每秒最多 5 次。
        开始单调时间 = time.monotonic()
        截止时间 = 开始单调时间 + 总秒数
        心跳续期间隔 = max(5.0, float(getattr(self, "长时等待心跳续期间隔秒", 25.0)))
        需要保活 = (
            bool(getattr(self, "_任务计划长时间等待", False))
            or 总秒数 >= 心跳续期间隔
        )
        上次心跳时间 = 开始单调时间
        while True:
            if self.停止事件.is_set():
                self.置脚本状态("收到停止事件")
                raise 机器人停止请求("收到退出请求,主动退出线程,任务已关闭")
            检查可恢复内存 = getattr(self, "是否可自动恢复主机内存保护", None)
            if callable(检查可恢复内存) and 检查可恢复内存():
                raise 主机内存保护暂停请求("宿主机内存保护已触发，暂停当前任务并等待恢复")

            if not self.继续事件.is_set():
                self.等待暂停恢复(轮询秒=0.25)
                任务上下文._现在允许输入(self)
                上次心跳时间 = time.monotonic()
                continue

            if bool(getattr(self, "_任务计划长时间等待", False)):
                检查释放 = getattr(self, "检查空闲或内存释放识别模型", None)
                if callable(检查释放):
                    检查释放(检查间隔秒=10.0)

            当前单调时间 = time.monotonic()
            if 当前单调时间 >= 截止时间:
                break

            if 需要保活 and 当前单调时间 - 上次心跳时间 >= 心跳续期间隔:
                self._续期长时等待心跳(max(0.0, 截止时间 - 当前单调时间))
                上次心跳时间 = 当前单调时间

            # 拖动操作中（左键处于按下态）禁止插入全屏截图/OCR 弹窗检查：
            # 一方面无法在手势中途点击弹窗，另一方面 16ms 拖动手势每步都被
            # ~2.5s 的截图+OCR 打断会把单次拖动拉长到 60+ 秒并触发心跳超时。
            拖动中 = getattr(getattr(self, "鼠标", None), "_按下起点", None) is not None

            # 升级完成弹窗只做低频、双帧确认，不参与战斗输入路径。这样
            # 可在主世界等待期间自动处理确认，同时不会给下兵循环增加 OCR。
            if (
                not 拖动中
                and 当前单调时间 - float(getattr(self, "_升级完成弹窗调度时间", 0.0)) >= 0.5
            ):
                self._升级完成弹窗调度时间 = 当前单调时间
                try:
                    self.自动确认升级完成弹窗()
                except SystemExit:
                    raise
                except Exception as 异常:
                    上次错误 = float(getattr(self, "_升级完成弹窗调度错误时间", 0.0))
                    if 当前单调时间 - 上次错误 >= 5.0:
                        self.置脚本状态(f"升级完成弹窗处理暂时失败：{异常}")
                        self._升级完成弹窗调度错误时间 = 当前单调时间

            # CoC 可能在任务执行期间异步弹出能力/教程说明层（例如“魔法
            # 护盾”）。它会保留主世界 HUD，不能等到下一次任务入口才处理，
            # 否则后续坐标点击会被弹层吞掉。只在非战斗状态低频检查，并且
            # 仍由清理中央提示的 OCR + 下半屏范围共同确认，绝不点击商店、
            # 宝石或普通建筑。清理函数内部的短延时会再次进入本方法，但
            # 调度时间戳会阻止递归重复 OCR。
            中央提示检查间隔 = (
                30.0
                if bool(getattr(self, "_任务计划长时间等待", False))
                else 0.75
            )
            最近页面 = getattr(
                getattr(self, "_最近点击页面结果", None), "页面", ""
            )
            if (
                not 拖动中
                and not getattr(self, "_战斗中", False)
                and not self._部落竞赛占用画面()
                # 和升级完成弹窗检查一样：已识别为活动列表/竞赛面板时
                # 肯定不是主页中央提示，不做整屏复核/OCR。
                and 最近页面 not in self._非升级弹窗文字页
                and 当前单调时间
                - float(getattr(self, "_中央提示调度时间", 0.0))
                >= 中央提示检查间隔
            ):
                self._中央提示调度时间 = 当前单调时间
                try:
                    # 延时调度发生在任务自己的下一次截图之前。若断线、
                    # 结算或其它遮罩正好盖住主页，直接 OCR 会看到底层
                    # “魔法护盾/继续”文字并把点击送到不可见位置。生产
                    # 上下文都有 ADB 屏幕对象，因此先做一次轻量页级复核；
                    # 只有明确是主世界/夜世界主页才允许处理中央提示。
                    # 缺少 op 的单元测试/旧适配器保留原有调用兼容。
                    设备屏幕 = getattr(self, "op", None)
                    允许处理中央提示 = 设备屏幕 is None
                    if 设备屏幕 is not None:
                        try:
                            from 模块.检测.页面识别器 import 页面识别器

                            复核画面 = 设备屏幕.获取屏幕图像cv(
                                0, 0, 800, 600, 强制刷新=True
                            )
                            复核结果 = 页面识别器(
                                self.获取模板识别器()
                            ).识别(复核画面, 战斗中=False)
                            允许处理中央提示 = getattr(
                                复核结果, "页面", ""
                            ) in {"主世界主页", "夜世界主页"}
                        except Exception:
                            # 页级复核失败时不猜测，不向未知画面发送输入。
                            记录当前异常()
                            允许处理中央提示 = False
                    if 允许处理中央提示:
                        self.清理中央游戏提示(
                            复核画面 if 设备屏幕 is not None else None
                        )
                except SystemExit:
                    raise
                except Exception as 异常:
                    上次错误 = float(getattr(self, "_中央提示调度错误时间", 0.0))
                    if 当前单调时间 - 上次错误 >= 5.0:
                        self.置脚本状态(f"中央能力/教程提示处理暂时失败：{异常}")
                        self._中央提示调度错误时间 = 当前单调时间
                finally:
                    # 以结束时刻更新下次检查基准，避免 OCR 耗时超过间隔时
                    # 在连续短延时中每步背靠背触发全屏截图与 OCR。
                    self._中央提示调度时间 = time.monotonic()

            # 回营后可能先显示覆盖主页的夜世界星级奖励确认框。低频
            # 视觉检查只在战斗结束链路仍未清理时运行，避免长期待机时
            # 每个机器人持续做全屏 OCR/模板操作。
            if (
                not 拖动中
                and 当前单调时间 - float(getattr(self, "_星级奖励调度时间", 0.0)) >= 0.75
            ):
                self._星级奖励调度时间 = 当前单调时间
                if (
                    not getattr(self, "_战斗中", False)
                    and (
                        bool(getattr(self, "_战斗结束已确认", False))
                        or getattr(getattr(self, "_最近点击页面结果", None), "页面", "")
                        in {"战斗结算", "战斗星级奖励"}
                    )
                ):
                    try:
                        self.处理战斗星级奖励弹窗(强制=True)
                    except SystemExit:
                        raise
                    except Exception as 异常:
                        self.置脚本状态(f"星级奖励弹窗检查暂时失败：{异常}")

            # 等待停止事件；收到事件后下一轮统一记录并退出。
            等待秒数 = min(0.25, max(0.0, 截止时间 - time.monotonic()))
            if 等待秒数 > 0:
                self.停止事件.wait(timeout=等待秒数)

    def _现在允许输入(self):
        停止 = getattr(self, "停止事件", None)
        继续 = getattr(self, "继续事件", None)
        if 停止 is not None and 停止.is_set():
            return False
        检查 = getattr(self, "检查会话输入", None)
        if callable(检查):
            检查()
        return 继续 is None or 继续.is_set()

    def 点击(self,x,y,延时=None,是否精确点击=False,允许菜单内点击=False):
        if not 任务上下文._现在允许输入(self):
            return False
        停止事件 = getattr(self, "停止事件", None)
        if 停止事件 is not None and 停止事件.is_set():
            return False
        if getattr(self, "_正在开启奖励宝箱", False):
            return False
        # 所有任务共用这一入口；危险页面一旦被识别，ESC 并确认主页，
        # 取消当前点击，但允许上层任务继续走任务计划。
        if self.检查宝石商店危险页面():
            检查可恢复内存 = getattr(self, "是否可自动恢复主机内存保护", None)
            if (
                callable(检查可恢复内存)
                and 检查可恢复内存()
                and not self.停止事件.is_set()
            ):
                raise 主机内存保护暂停请求("宿主机内存保护已触发，暂停点击并等待恢复")
            return False

        # 战斗结算页可能刚好出现在两次下兵之间。识别到结算后只阻止
        # 输入，不发送 ESC，让专门的回营流程读取结果并返回主页。
        页面结果 = getattr(self, "_最近点击页面结果", None)
        if (
            not getattr(self, "_战斗中", False)
            and 页面结果 is not None
            and getattr(页面结果, "页面", "") == "宝箱领奖页"
        ):
            self.清理宝箱领奖页(getattr(self, "_点击识别截图", None))
            return False
        if (
            not getattr(self, "_战斗中", False)
            and (页面结果 is None or getattr(页面结果, "页面", "") == "未知")
        ):
            当前帧 = getattr(self, "_点击识别截图", None)
            if 当前帧 is not None:
                from 任务流程.主世界打鱼 import 奖励宝箱
                if 奖励宝箱.识别宝箱页(当前帧) is not None:
                    self.清理敲宝箱页(当前帧)
                    return False
        if (
            getattr(self, "_战斗中", False)
            and 页面结果 is not None
            and 页面结果.页面 == "战斗结算"
        ):
            self._战斗结束已确认 = True
            if not getattr(self, "_结算点击已拦截日志", False):
                self.置脚本状态("点击护栏：已识别战斗结算页，阻止继续下兵")
                self._结算点击已拦截日志 = True
            return False

        # 延时默认值
        if 延时 is None:
            延时 = random.randint(400, 600)

        # 精确点击控制
        随机半径 = 0 if 是否精确点击 else 6

        # 加随机偏移
        x = random.randint(x - 随机半径, x + 随机半径)
        y = random.randint(y - 随机半径, y + 随机半径)

        if self._主世界商店入口禁点(x, y, 允许菜单内点击=允许菜单内点击):
            self.置脚本状态(
                f"[安全拦截] 主世界主页禁止点击右侧商店/FREE红点禁区({x},{y})"
            )
            return False

        if not getattr(self, "_战斗中", False) and 任务上下文._点在宝石栏上(self, x, y):
            self.置脚本状态(f"[安全拦截] ({x},{y}) 是宝石栏，一点就进花真钱的宝石商店，不点")
            return False

        if self._结算后回营区禁点(x, y):
            self.置脚本状态(
                f"点击护栏：结算页刚出现，禁止战斗点击落在回营按钮区域({x},{y})"
            )
            return False

        if self.鼠标 is None:
            raise RuntimeError("鼠标控制器未初始化")

        # 上面的页面复核、日志回调都可能耗时；期间收到停止就不再发送这次点击。
        停止事件 = getattr(self, "停止事件", None)
        if 停止事件 is not None and 停止事件.is_set():
            return False

        if not 任务上下文._现在允许输入(self):
            return False
        self.鼠标.移动到(x, y)
        if not 任务上下文._现在允许输入(self):
            return False
        点击成功 = self.鼠标.左键点击()
        if 点击成功 is False:
            self.置脚本状态(f"点击护栏：输入适配器拒绝点击({x},{y})")
            return False
        self.脚本延时(延时)

        # 升级、收集等主世界点击可能刚好打开资源不足/宝石确认页，必须
        # 用新帧二次确认。战斗则没有这类入口；逐次强制截图会让大量下兵
        # 反复启动 ADB screencap，长期运行时会拖垮模拟器。战斗只每 0.75
        # 秒复核一次画面，仍可及时阻止结算页后的继续下兵。
        战斗中 = bool(getattr(self, "_战斗中", False))
        点击后检查时间 = float(getattr(self, "_战斗点击后检查时间", 0.0))
        需要战斗复核 = (not 战斗中) or (time.monotonic() - 点击后检查时间 >= 0.75)
        if 需要战斗复核 and self.检查宝石商店危险页面(强制=not 战斗中):
            return False
        if 战斗中 and 需要战斗复核:
            self._战斗点击后检查时间 = time.monotonic()
        页面结果 = getattr(self, "_最近点击页面结果", None)
        if (
            getattr(self, "_战斗中", False)
            and 页面结果 is not None
            and 页面结果.页面 == "战斗结算"
        ):
            self._战斗结束已确认 = True
            self.置脚本状态("点击后识别到战斗结算页，后续停止下兵")
        return True

    @property
    def 账号模式(self) -> str:
        """本次任务启动时锁定的账号模式；未初始化或未知值一律按大号处理。"""
        from 模块 import 账号模式 as _账号模式

        值 = getattr(self, "_锁定账号模式", None)
        return _账号模式.新手号 if 值 == _账号模式.新手号 else _账号模式.大号

    def 允许派工人(self) -> bool:
        from 模块 import 账号模式 as _账号模式

        return _账号模式.允许托管派工人(self.账号模式, getattr(self, "设置", None))

    def 允许升王(self) -> bool:
        from 模块 import 账号模式 as _账号模式

        return _账号模式.可以升王(self.账号模式)

    def 允许花宝石(self, 用途: str) -> bool:
        from 模块 import 账号模式 as _账号模式

        return _账号模式.可以花宝石(self.账号模式, 用途)

    def _点在宝石栏上(self, x, y) -> bool:
        """rc385：2 本没有黑油栏，读仓库容量点「黑油栏」点到了宝石栏，打开了标着 MYR 的宝石商店（12/24 两次，都马上退出，没买）。"""
        取图 = getattr(getattr(self, "op", None), "获取屏幕图像cv", None)
        if not (640 <= int(x) <= 800 and 92 <= int(y) <= 180) or not callable(取图):
            return False
        from 模块 import 账号接管

        try:
            return 账号接管.点在宝石栏上(取图(0, 0, 800, 600), x, y)
        except Exception:
            记录当前异常()
            return False

    def 点击已确认安全按钮(self, x, y, 延时=100):
        """点击已经由专用模板/弹窗识别确认的非购买按钮。

        登录重载、登录提示确认等按钮属于恢复流程，不能再次经过
        宝石保护模板匹配：旧测试服的宝石小图模板会误命中弹窗背景，
        让恢复按钮永远点不下去。调用方必须先完成专用视觉确认，且
        这里固定精确点击，不接受随机偏移，也不允许用于普通任务。
        """
        停止事件 = getattr(self, "停止事件", None)
        if 停止事件 is not None and 停止事件.is_set():
            记录状态 = getattr(self, "置脚本状态", None)
            if callable(记录状态):
                记录状态("任务已停止，取消已确认安全按钮点击")
            return False
        if (
            getattr(self, "_宝石保护已触发", False)
            or getattr(self, "_内存保护已触发", False)
        ):
            记录状态 = getattr(self, "置脚本状态", None)
            if callable(记录状态):
                记录状态(
                    "安全保护锁已激活（宝石保护/内存保护），"
                    "拒绝执行已确认安全按钮点击"
                )
            return False
        if self.鼠标 is None:
            self.置脚本状态("恢复按钮点击失败：鼠标控制器未初始化")
            return False
        if not 任务上下文._现在允许输入(self):
            return False
        if 任务上下文._点在宝石栏上(self, x, y):
            self.置脚本状态(f"[安全拦截] ({int(x)},{int(y)}) 是宝石栏，一点就进花真钱的宝石商店，不点")
            return False
        原子点击 = getattr(self.鼠标, "点击已确认坐标", None)
        if callable(原子点击):
            结果 = 原子点击(int(x), int(y))
        else:
            获取锁 = getattr(self.鼠标, "_获取锁", None)
            锁 = 获取锁() if callable(获取锁) else None
            if 锁 is not None:
                锁.acquire()
            try:
                原安全回调 = getattr(self.鼠标, "_安全点击检查回调", None)
                try:
                    if hasattr(self.鼠标, "_安全点击检查回调"):
                        self.鼠标._安全点击检查回调 = None
                    self.鼠标.移动到(int(x), int(y))
                    if not 任务上下文._现在允许输入(self):
                        return False
                    结果 = self.鼠标.左键点击()
                finally:
                    if hasattr(self.鼠标, "_安全点击检查回调"):
                        self.鼠标._安全点击检查回调 = 原安全回调
            finally:
                if 锁 is not None:
                    锁.release()
        self.脚本延时(max(0, int(延时 or 0)))
        return bool(结果)

    def 点击已确认搜索按钮(self, x, y) -> bool:
        """仅在两张新帧均确认搜索页右下按钮时绕过误报的结算锁。"""
        from 模块.检测.搜索页面识别 import 搜索页面识别器

        停止事件 = getattr(self, "停止事件", None)
        if (
            getattr(self, "页面恢复失败", False)
            or getattr(self, "_内存保护已触发", False)
            or (停止事件 is not None and 停止事件.is_set())
        ):
            return False
        for 序号 in range(2):
            if 序号:
                self.脚本延时(350)
            # 第一张用调用方刚找按钮时截的那张（缓存最多 0.5 秒），第二张隔 350 毫秒重新截；
            # 两张都照样核对弹窗和按钮位置，只是不为同一刻的画面再截一次。
            try:
                画面 = self.op.获取屏幕图像cv(
                    0, 0, 800, 600, 强制刷新=bool(序号)
                )
            except TypeError:
                画面 = self.op.获取屏幕图像cv(0, 0, 800, 600)
            识别器 = self._获取点击页面识别器()
            结果 = 识别器.识别(画面, 战斗中=False)
            命中, 坐标, 依据, 分数 = 搜索页面识别器.查找下一个按钮(
                画面, self.获取模板识别器()
            )
            if (
                getattr(结果, "页面", "") == "选择卡片弹窗"
                and 命中 and 搜索页面识别器.按钮证据可信(依据, 分数)
                and callable(在战场 := getattr(识别器, "战场上有放弃或倒计时", None))
                and 在战场(画面)
            ):
                # rc382：红屋顶多的基地会拼成「一排红卡片＋右上角 X」。12/19、12/20、12/24 三次误认，
                # 每次都等满三分半、一个兵没下就结算。「下一个」还在、左下「放弃」或顶上倒计时也在，就不是弹窗。
                结果 = None
            if getattr(结果, "页面", "") in {
                "断线弹窗", "多按钮弹窗", "系统维护", "升级详情弹窗",
                "圣水车弹窗", "活动弹窗", "部落竞赛面板", "部落竞赛任务详情",
                "选择卡片弹窗", "宝箱领奖页",
                "战斗奖励选择", "战斗星级奖励",
            }:
                self.置脚本状态(
                    f"搜索按钮复核遇到{结果.页面}，拒绝点击下一场"
                )
                return False
            if (
                not 命中
                or not 搜索页面识别器.按钮证据可信(依据, 分数)
                or int(坐标[0]) < 搜索页面识别器.点击安全最左x
                or abs(int(坐标[0]) - int(x)) > 24
                or abs(int(坐标[1]) - int(y)) > 24
            ):
                self.置脚本状态(
                    f"搜索按钮复核未通过：{依据}，评分{分数:.2f}，"
                    "未在两张新帧的同一区域可信出现；拒绝点击下一场"
                )
                return False
        if not self.点击已确认安全按钮(坐标[0], 坐标[1], 延时=500):
            return False
        # 两次独立画面确认了搜索按钮，之前的“结算页”只是过渡误报。
        # 只清除这次误报的缓存，下一次输入仍会完整重新识别页面。
        self._最近结算视觉时间 = 0.0
        self._战斗结束已确认 = False
        self._最近点击页面结果 = None
        self._点击识别截图 = None
        self._点击识别截图时间 = 0.0
        self.置脚本状态("搜索按钮跨帧确认")
        return True

    def 滑动屏幕(self, 起点坐标, 终点坐标):
        """使用贝塞尔曲线模拟人类滑动操作"""
        起点x, 起点y = 起点坐标
        终点x, 终点y = 终点坐标

        # 随机偏移增强人类行为模拟
        起点x += random.randint(-5, 5)
        起点y += random.randint(-5, 5)
        终点x += random.randint(-5, 5)
        终点y += random.randint(-5, 5)

        # 控制点随机生成在起点和终点附近
        控制点1 = (
            起点x + (终点x - 起点x) * 0.3 + random.randint(-30, 30),
            起点y + (终点y - 起点y) * 0.3 + random.randint(-30, 30),
        )
        控制点2 = (
            起点x + (终点x - 起点x) * 0.6 + random.randint(-30, 30),
            起点y + (终点y - 起点y) * 0.6 + random.randint(-30, 30),
        )

        路径点 = 生成贝塞尔轨迹((起点x, 起点y), 控制点1, 控制点2, (终点x, 终点y), 步数=random.randint(25, 40))

        self.鼠标.移动到(路径点[0][0], 路径点[0][1])
        self.鼠标.左键按下()

        for 当前点 in 路径点[1:]:
            self.鼠标.移动到(当前点[0], 当前点[1])
            self.脚本延时(random.randint(5, 15))  # 模拟人类微小不规律移动

        self.鼠标.左键抬起()
        self.脚本延时(random.randint(500, 1000))


from abc import ABC, abstractmethod


class 基础任务(ABC):
    """游戏任务基类 - 统一的任务基类，自动初始化常用工具"""

    # 类属性：元数据（由装饰器或子类设置）
    元数据: Any = None

    def __init__(self, 上下文: '任务上下文'):
        self.上下文 = 上下文
        # 自动初始化常用工具
        获取模板识别器 = getattr(上下文, "获取模板识别器", None)
        self.模板识别 = (
            获取模板识别器() if callable(获取模板识别器) else 模板匹配引擎()
        )
        # 便捷属性
        self.数据库 = 上下文.数据库

    @property
    def ocr引擎(self):
        """只在任务真正读取 OCR 属性时，才从运行上下文取得共享引擎。"""
        上下文 = getattr(self, "上下文", None)
        当前版本 = int(getattr(上下文, "_模型释放版本号", 0) or 0) if 上下文 is not None else 0
        if "ocr引擎" in self.__dict__:
            if (
                "_ocr引擎关联版本" not in self.__dict__
                or self.__dict__["_ocr引擎关联版本"] == 当前版本
            ):
                标记 = getattr(上下文, "标记模型使用", None) if 上下文 is not None else None
                if callable(标记):
                    标记("OCR")
                return self.__dict__["ocr引擎"]
            self.__dict__.pop("ocr引擎", None)
            self.__dict__.pop("_ocr引擎关联版本", None)
        获取器 = getattr(上下文, "获取OCR引擎", None) if 上下文 is not None else None
        if callable(获取器):
            引擎 = 获取器()
            if 引擎 is not None:
                self.__dict__["ocr引擎"] = 引擎
                self.__dict__["_ocr引擎关联版本"] = int(
                    getattr(上下文, "_模型释放版本号", 0) or 0
                )
            return 引擎

        # 兼容旧版上下文：首次用到时创建，并缓存在任务对象上。
        from 模块.检测.OCR识别器 import 安全OCR引擎

        引擎 = 安全OCR引擎()
        self.__dict__["ocr引擎"] = 引擎
        return 引擎

    @ocr引擎.setter
    def ocr引擎(self, 引擎):
        # 保留旧任务和测试通过赋值注入替代引擎的兼容行为。
        self.__dict__["ocr引擎"] = 引擎
        self.__dict__.pop("_ocr引擎关联版本", None)

    @property
    def 检测器(self):
        """只在任务真正读取 YOLO 属性时，才从运行上下文取得共享检测器。"""
        if "检测器" in self.__dict__:
            return self.__dict__["检测器"]
        获取器 = getattr(self.上下文, "获取YOLO检测器", None)
        if callable(获取器):
            return 获取器()

        # 兼容旧版上下文：首次用到时创建，并缓存在任务对象上。
        from 模块.检测.YOLO检测器 import 线程安全YOLO检测器

        检测器 = 线程安全YOLO检测器()
        self.__dict__["检测器"] = 检测器
        return 检测器

    @检测器.setter
    def 检测器(self, 检测器):
        # 保留旧任务和测试通过赋值注入替代检测器的兼容行为。
        self.__dict__["检测器"] = 检测器


    @abstractmethod
    def 执行(self) -> bool:
        """
        执行任务主逻辑
        返回True继续下一个任务，返回False终止流程
        """
        pass

    def 异常处理(self, 异常: Exception, 是否重启游戏=True, 是否重启机器人=True):
        """统一异常处理 - 委托给上下文处理"""
        self.上下文.处理异常(self.__class__.__name__, 异常, 是否重启游戏, 是否重启机器人)

    def 是否出现图片(self, 模板路径: str, 区域: Tuple[int, int, int, int] = (0, 0, 800, 600), 相似度阈值=0.9,
                     几何多尺度: bool = False) -> Tuple[bool, Tuple[int, int]]:
        """
        当前机器人操作的模拟器是否出现指定图片，并返回坐标。

        参数:
            模板路径: 模板图路径（可为多个路径用 | 分隔）
            区域: 指定识别区域，格式为 (x1, y1, x2, y2)
            几何多尺度: 原尺度未达阈值时，再按设备几何推导的 (sx, sy)
                尺度重试（阈值不变）。800×600 参考尺寸下没有候选尺度，
                行为与旧版完全相同。

        返回:
            是否匹配, (x, y) 坐标
        """
        x1, y1, x2, y2 = 区域
        屏幕图像 = self.上下文.op.获取屏幕图像cv(x1, y1, x2, y2)
        是否匹配, (x, y), _ = self.模板识别.执行匹配(屏幕图像, 模板路径, 相似度阈值)
        if not 是否匹配 and 几何多尺度:
            多尺度 = getattr(self.模板识别, "执行多尺度最佳匹配", None)
            if callable(多尺度):
                try:
                    分数, (多x, 多y), _, _ = 多尺度(屏幕图像, 模板路径)
                    if float(分数) >= float(相似度阈值):
                        是否匹配, x, y = True, int(多x), int(多y)
                except Exception:
                    记录当前异常()

        # 注意坐标需要加上区域偏移量
        if 是否匹配:
            return True, (x + x1, y + y1)
        else:
            return False, (x + x1, y + y1)

    # 兼容旧方法名
    已出现图片 = 是否出现图片

    def 执行OCR识别(self, 区域: Tuple[int, int, int, int] = (0, 0, 800, 600)) -> list:
        """执行屏幕OCR识别"""
        try:
            self.上下文._会话OCR总次数 = int(getattr(self.上下文, "_会话OCR总次数", 0) or 0) + 1
        except Exception:
            记录当前异常()
        try:
            x1, y1, x2, y2 = 区域
            屏幕图像 = self.上下文.op.获取屏幕图像cv(x1, y1, x2, y2)
            # 少数旧任务/测试构造会绕过 __init__（例如从残留升级面板
            # 恢复任务时直接复用任务对象），这时不能因为缺少实例属性就
            # 让主页护栏反复报 AttributeError。优先复用上下文共享引擎，
            # 并把它补回任务实例，避免每一帧重新加载 native OCR 模型。
            OCR引擎 = getattr(self, "ocr引擎", None)
            if OCR引擎 is None:
                获取OCR引擎 = getattr(self.上下文, "获取OCR引擎", None)
                if callable(获取OCR引擎):
                    OCR引擎 = 获取OCR引擎()
                else:
                    from 模块.检测.OCR识别器 import 安全OCR引擎

                    OCR引擎 = 安全OCR引擎()
                self.ocr引擎 = OCR引擎
            OCR返回 = OCR引擎(屏幕图像)
            if isinstance(OCR返回, tuple):
                ocr结果 = OCR返回[0]
            else:
                ocr结果 = OCR返回
            return ocr结果 if ocr结果 is not None else []
        except Exception as e:
            try:
                self.上下文._会话OCR失败次数 = int(getattr(self.上下文, "_会话OCR失败次数", 0) or 0) + 1
            except Exception:
                记录当前异常()
            if self.上下文.是否内存异常(e):
                self.上下文.触发内存保护("OCR", e)
            self.上下文.置脚本状态(f"OCR识别失败: {str(e)}")
            return []


from 工具包.商店安全词 import (
    领奖页商店危险词_规范,
)

任务上下文.宝箱领奖危险词 = tuple(dict.fromkeys(任务上下文.宝箱领奖危险词 + 领奖页商店危险词_规范))
任务上下文.星级奖励危险词 = tuple(dict.fromkeys(任务上下文.星级奖励危险词 + 领奖页商店危险词_规范))

from 工具包.识别参数 import 应用识别参数 as _应用识别参数

_应用识别参数(任务上下文, "弹窗")
_应用识别参数(任务上下文, "主页")
