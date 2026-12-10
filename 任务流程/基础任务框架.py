

import gc
import importlib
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

from 数据库.任务数据库 import 任务数据库, 机器人设置
from 核心.ADB屏幕 import ADB屏幕
from 核心.异常 import 主机内存保护暂停请求, 机器人停止请求

from 核心.键盘操作 import 键盘控制器
from 核心.鼠标操作 import 鼠标控制器


class _延迟模块:
    """只在首次访问 OpenCV/Numpy 时载入 native 模块。"""

    def __init__(self, 模块名: str):
        self.模块名 = 模块名
        self._模块 = None

    def _解析(self):
        if self._模块 is None:
            self._模块 = importlib.import_module(self.模块名)
        return self._模块

    def __getattr__(self, 名称):
        return getattr(self._解析(), 名称)


class _延迟导入对象:
    def __init__(self, 模块名: str, 对象名: str):
        self.模块名 = 模块名
        self.对象名 = 对象名
        self._对象 = None

    def _解析(self):
        if self._对象 is None:
            模块 = importlib.import_module(self.模块名)
            self._对象 = getattr(模块, self.对象名)
        return self._对象

    def __call__(self, *参数, **关键字):
        return self._解析()(*参数, **关键字)


cv2 = _延迟模块("cv2")
np = _延迟模块("numpy")
模板匹配引擎 = _延迟导入对象("模块.检测.模板匹配器", "模板匹配引擎")
生成贝塞尔轨迹 = _延迟导入对象("工具包.工具函数", "生成贝塞尔轨迹")

# 后台预热线程和任务线程可能同时第一次取 OCR 引擎：创建过程加锁，只建一套 ONNX 会话。
_OCR创建锁 = threading.Lock()
_部落竞赛安全输入页面 = frozenset({
    "活动弹窗", "部落竞赛面板", "部落竞赛任务详情", "主世界主页",
})
_部落竞赛关闭X不可绕过页面 = frozenset({
    "选择卡片弹窗", "宝箱领奖页", "零食提示弹窗", "多按钮弹窗",
    "断线弹窗", "系统维护", "登录页", "模拟器桌面",
    "战斗中", "战斗过渡", "战斗结算", "战斗奖励选择",
})



def 是安全主页结果(
    页面结果,
    主世界最低可信度: float = 0.70,
    夜世界最低可信度: float = 0.70,
    允许空世界: bool = False,
) -> str:
    """页面识别结果是否为“安全主页”（主世界主页 / 夜世界主页）。

    世界与页面必须一致（允许空世界时空世界也算一致）。返回命中的世界名，
    未命中返回空字符串。夜世界玩家重连/关闭卡片后游戏回到的是夜世界主页，
    只认主世界主页会把成功恢复误判为失败（rc169 02:24 现场）。
    """
    页面 = str(getattr(页面结果, "页面", "") or "")
    世界 = str(getattr(页面结果, "世界", "") or "")
    try:
        可信度 = float(getattr(页面结果, "可信度", 0.0) or 0.0)
    except (TypeError, ValueError):
        return ""
    if 页面 == "主世界主页":
        期望世界, 门槛 = "主世界", 主世界最低可信度
    elif 页面 == "夜世界主页":
        期望世界, 门槛 = "夜世界", 夜世界最低可信度
    else:
        return ""
    if 世界 != 期望世界 and not (允许空世界 and not 世界):
        return ""
    return 期望世界 if 可信度 >= 门槛 else ""


@dataclass
class 任务上下文:
    奖励候选输入挂起上限秒 = 3.0

    机器人标志: str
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
            return ""

    def _最近状态文本(self) -> str:
        文本 = getattr(self, "_最近脚本状态文本", "")
        return str(文本 or "")[:120]

    def __post_init__(self) -> None:
        """包装 ``置脚本状态``：记住最近一条状态，并把“先置标志、后写原因”
        的旧写法中紧随其后的第一条状态补记为页面恢复失败原因。"""
        原始 = self.置脚本状态
        if not callable(原始) or getattr(原始, "_rc182_状态包装", False):
            return
        上下文 = self

        def 置脚本状态(文本, *参数, **关键字):
            try:
                文本串 = str(文本)
                上下文._最近脚本状态文本 = 文本串
                if getattr(上下文, "_页面恢复失败待补原因", False):
                    上下文._页面恢复失败待补原因 = False
                    记录 = getattr(上下文, "_页面恢复失败记录", None)
                    if isinstance(记录, dict) and getattr(上下文, "_页面恢复失败标志", False):
                        记录["原因"] = 文本串[:160]
                        if any(词 in 文本串 for 词 in 上下文._致命页面恢复失败关键词):
                            记录["致命"] = True
            except Exception:
                pass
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
                pass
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
                pass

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
            pass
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
                        pass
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
            return None

    def _战斗奖励OCR(self, 区域) -> list:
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
            OCR结果 = self._战斗奖励OCR(奖励.OCR区域)
        except Exception as 异常:
            self.置脚本状态(f"战斗奖励卡片 OCR 失败，保持阻断：{异常}")
            return False
        if not 奖励.标题确认(OCR结果, (左, 上)):
            self.置脚本状态("奖励页候选未读到“选择一项奖励”标题，不点击卡片")
            return False
        卡片列表 = 奖励.解析奖励卡片(OCR结果, (左, 上))
        选中 = 奖励.选择奖励卡片(卡片列表)
        if 选中 is None:
            # 标题已确认但卡片文字没读出来：三张卡都是奖励，点中间那张
            # 也不会花费任何资源，比让整场战斗空等到结束更好。
            选中 = 奖励.奖励卡片(序号=1, 中心X=奖励.卡片中心X[1])
        说明 = "；".join(奖励.卡片说明(卡) for 卡 in 卡片列表) or "未读出卡片文字"
        self.置脚本状态(
            f"战斗奖励三选一：{说明} → 选择第{选中.序号 + 1}张（{奖励.卡片说明(选中)}）"
        )
        if not self.点击已确认安全按钮(*选中.点击坐标, 延时=300):
            return False
        延时函数 = getattr(self, "脚本延时", None)
        for 序号 in range(6):
            if callable(延时函数):
                延时函数(700 if 序号 == 0 else 400)
            self._点击识别截图 = None
            self._点击识别截图时间 = 0.0
            try:
                结果 = self.识别点击画面()
            except Exception:
                结果 = None
            页面 = getattr(结果, "页面", "") if 结果 is not None else ""
            if 页面 and 页面 != "战斗奖励选择":
                self._战斗奖励弹窗已确认 = False
                self._战斗奖励弹窗已记录 = False
                self.置脚本状态(f"战斗奖励已选择，弹窗关闭（当前={页面}），继续战斗")
                self._战斗奖励选择尝试次数 = 0
                return True
        try:
            复核 = self._战斗奖励OCR(奖励.标题区域)
        except Exception:
            复核 = None
        if 复核 is not None and not 奖励.标题确认(复核, 奖励.标题区域[:2]):
            self._战斗奖励弹窗已确认 = False
            self._战斗奖励弹窗已记录 = False
            self.置脚本状态("战斗奖励已选择，标题已消失，继续战斗")
            self._战斗奖励选择尝试次数 = 0
            return True
        self.置脚本状态("已点击奖励卡片但弹窗仍在，保持阻断并等待")
        return False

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
            pass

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
                pass
        self.置脚本状态(
            f"[资源保护] {来源}检测到内存异常：{异常}；"
            "已释放OCR/YOLO与截图缓存，停止所有后续截图和点击；"
            "不关闭CoC、不关闭模拟器、不重启ADB"
        )

    @property
    def 设置(self) -> 机器人设置:
        配置 = self.数据库.获取机器人设置(self.机器人标志)
        return 配置

    # def 置脚本状态(self, 日志内容:str, 超时的时间:float=60):
    #     print(f"[机器人消息] {self.机器人标志} {time.strftime('%Y年%m月%d日 %H:%M:%S')}: {日志内容}")
    #     self.数据库.记录日志(self.机器人标志, 日志内容, time.time() + 超时的时间)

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
            洞穴 = cls._区间掩码(色相, 饱和, 明度, 配置["洞穴"])
            # 夜世界另一种场景（实机 rc179 重连后）：暗色松林，色相偏青、饱和与明度都低。
            松林 = cls._区间掩码(色相, 饱和, 明度, 配置["松林"])
            地形布尔 |= 森林 | 海水 | 洞穴 | 松林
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
                占比["右"] >= cls.最远视距右侧地形最低占比
                and max(占比["左"], 占比["左下"]) >= cls.最远视距左侧地形最低占比
            )
            return bool(命中), 详情
        except Exception as 异常:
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
            return None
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
        return None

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
        if 已最远视距 and 占比.get("左", 0.0) >= cls.左上角落外围地形最低占比:
            return ("左上",)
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
            return False

    def 游戏内拉远视距(
        self,
        次数: int = 5,
        *,
        视觉验证: bool = True,
        最大重试次数: int = 2,
    ) -> bool:
        """只对已确认在前台的 CoC 执行游戏内双指缩放，并通过新帧视觉验证确认生效。"""
        设备 = getattr(self, "设备", None) or getattr(getattr(self, "op", None), "设备", None)
        操作 = getattr(设备, "游戏内拉远视距", None)
        if not callable(操作):
            self.置脚本状态("当前连接不支持安全的游戏内拉远视距，跳过缩放")
            return False

        获取截图 = getattr(getattr(self, "op", None), "获取屏幕图像cv", None)
        if not 视觉验证 or not callable(获取截图):
            return bool(操作(次数=次数))

        def 取新帧():
            try:
                return 获取截图(0, 0, 800, 600, 强制刷新=True)
            except TypeError:
                return 获取截图(0, 0, 800, 600)
            except Exception:
                return None

        总尝试 = max(1, 1 + int(最大重试次数))
        最后原因 = "未知"
        for 第几次 in range(1, 总尝试 + 1):
            缩放前 = 取新帧()
            if 缩放前 is not None and self._当前帧已达最远视距(缩放前):
                self.置脚本状态("游戏内真实双指拉远视距已确认生效（当前已达最远视距）")
                return True
            本轮次数 = max(1, min(3, int(次数)))
            执行结果 = bool(操作(次数=本轮次数))
            if not 执行结果:
                最后原因 = "设备缩放返回False"
                continue
            延时 = getattr(self, "脚本延时", None)
            if callable(延时):
                try:
                    延时(600)
                except Exception:
                    pass
            缩放后 = 取新帧()
            if 缩放后 is None:
                最后原因 = "缩放后截帧失败"
                continue
            if self._当前帧已达最远视距(缩放后):
                self.置脚本状态("游戏内真实双指拉远视距已确认生效（已达最远视距）")
                return True
            已生效, 详情 = self.评估拉远视距视觉效果(缩放前, 缩放后)
            if 已生效:
                self.置脚本状态(f"游戏内真实双指拉远视距已确认生效（{详情}）")
                return True
            # rc186：若缩放前尚未见最远视距外围地形、单轮双指拉远后新帧已清晰露出
            # 左右两侧外围地形（由近景直接拉到最远视距，跨尺度过大导致 ORB/多尺度
            # 得分略低于 0.35 且前后帧差异大不满足“无变化”），同样可确定性确认生效。
            # 不放宽外围地形阈值，也不削弱防切桌面复核。
            前已达最远, _ = self.评估最远视距外围地形(缩放前)
            后已达最远, 后地形详情 = self.评估最远视距外围地形(缩放后)
            if (not 前已达最远) and 后已达最远:
                self.置脚本状态(
                    f"游戏内真实双指拉远视距已确认生效（由近景拉至最远视距：{后地形详情}）"
                )
                return True
            # 已在最远视距时再拉远画面不会变化：不能把“无变化”当失败，
            # 但也不能把“无变化”当成功——必须由新帧外围地形特征确认已达最远。
            无变化, 相关 = self.评估拉远前后画面无变化(缩放前, 缩放后)
            if 无变化:
                if 后已达最远:
                    self.置脚本状态(
                        f"游戏内拉远视距：画面已在最远视距（拉远后无进一步变化，相关={相关:.2f}；{后地形详情}）"
                    )
                    return True
                if self.镜头位于地图左上角外围(后地形详情):
                    # rc182 实机：刷墙选中城墙会把镜头平移到地图角落；最远视距下再捏合画面
                    # 不变，但右侧是基地、左右地形判据永不成立 → 启动/切换世界被永久拒绝。
                    # “捏合后画面不变 + 上/左大片外围地形”同样只可能是最远视距。
                    self.置脚本状态(
                        f"游戏内拉远视距：画面已在最远视距且镜头位于地图角落（拉远后无进一步变化，相关={相关:.2f}；{后地形详情}）"
                    )
                    return True
                详情 = f"{详情}；拉远后画面无变化(相关={相关:.2f})但未见最远视距外围地形（{后地形详情}）"
            最后原因 = 详情
            if 第几次 < 总尝试:
                self.置脚本状态(
                    f"游戏内双指拉远视距第{第几次}次未生效（{最后原因}），重试第{第几次 + 1}/{总尝试}次"
                )

        self.置脚本状态(
            f"游戏内双指拉远视距未生效（尝试{总尝试}次后仍未确认视野缩小：{最后原因}）"
        )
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
            return None

    def _视距自检已达最远(self, 图像) -> tuple[bool, str]:
        if 图像 is None or not hasattr(图像, "shape"):
            return False, "截帧失败"
        已达最远, 详情 = self.评估最远视距外围地形(图像)
        return bool(已达最远 or self.镜头位于地图左上角外围(详情)), 详情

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
            return False
        return (
            getattr(结果, "页面", "") == "主世界主页"
            and getattr(结果, "世界", "") == "主世界"
            and float(getattr(结果, "可信度", 0.0) or 0.0) >= 0.70
        )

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
        已达最远, 详情 = self._视距自检已达最远(self._视距自检取新帧())
        if 已达最远:
            return True
        if not self._视距自检确认主世界主页():
            return False
        self.置脚本状态(f"[视距自检] 进攻前主页未在最远视距（{详情}），先双指拉远")
        try:
            self.游戏内拉远视距(次数=3)
        except Exception as 异常:
            self.置脚本状态(f"[视距自检] 拉远手势异常：{异常}")
        已达最远, 详情 = self._视距自检已达最远(self._视距自检取新帧())
        if 已达最远:
            self.置脚本状态("[视距自检] 已拉回最远视距（新帧外围地形确认）")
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
                pass
        self._主页视距触控重置时间 = time.perf_counter()
        self._主页视距触控重置次数 = 已重置次数 + 1
        self.置脚本状态(
            f"[视距自检] 双指拉远对画面无效（{详情}），疑似游戏触控状态卡住："
            "切后台再拉回前台重置触控（不结束游戏进程）"
        )
        try:
            已重置, 原因 = 重置()
        except Exception as 异常:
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
        try:
            self.游戏内拉远视距(次数=3)
        except Exception as 异常:
            self.置脚本状态(f"[视距自检] 重置后拉远手势异常：{异常}")
        已达最远, 详情 = self._视距自检已达最远(self._视距自检取新帧())
        if not 已达最远 and callable(诊断):
            try:
                self.置脚本状态(f"[视距自检] 触控诊断（重置后仍无效，只读）：{诊断()}")
            except Exception:
                pass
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
                设置 = self.数据库.获取机器人设置(self.机器人标志)
                目标包名 = str(getattr(设置, "部落冲突包名", "") or "").strip()
            except Exception:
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
                pass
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
            pass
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
            if self.是否内存异常(异常):
                self.触发内存保护("中央提示OCR", 异常)
            return None

        # 排除主世界/夜世界战斗结算页特征：结算页会同时出现「奖励：」与
        # 底部绿色「回营」按钮、摧毁率/损耗的部队/获得战利品等文案，绝不是教程气泡。
        结算排除词 = (
            "回营", "回營", "returnhome", "获得战利品", "獲得戰利品",
            "损耗的部队", "損耗的部隊", "摧毁率", "摧毀率", "维政中",
            "战斗结算", "戰鬥結算", "你赢了", "你贏了", "你输了", "你輸了",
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
            if self.是否内存异常(异常):
                self.触发内存保护("剧情引导OCR", 异常)
            return False
        文本 = 文本.replace(" ", "")
        return "升级" in 文本 and any(词 in 文本 for 词 in ("大本营", "大本營", "本营", "本營"))

    def 推进剧情引导(self, 屏幕图像=None) -> bool:
        """识别大本营升级后的剧情引导并点击唯一安全的推进点。

        只点击：HUD 隐藏时引导箭头指向的建筑、白色剧情对话气泡、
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
            候选 = 识别剧情引导(屏幕图像)
        except Exception:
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

        # 第二张新帧必须给出同类型、同位置的点击点，排除转场残帧。
        self.脚本延时(400)
        try:
            复核图像 = self._剧情引导新帧()
            复核 = 识别剧情引导(复核图像)
        except Exception:
            return False
        if (
            not 复核
            or 复核.get("类型") != 候选.get("类型")
            or 复核.get("点击点") is None
        ):
            return False
        x1, y1 = 候选["点击点"]
        x2, y2 = 复核["点击点"]
        if abs(x1 - x2) > 12 or abs(y1 - y2) > 12:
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
        self._点击识别截图 = None
        self._点击识别截图时间 = 0.0
        return True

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

    @staticmethod
    def _规范升级弹窗OCR文本(文本: Any) -> str:
        """把升级弹窗 OCR 文本压缩成便于安全匹配的形式。"""
        return str(文本 or "").strip().lower().replace(" ", "").replace("\n", "")

    @classmethod
    def _OCR确认英雄升级详情(cls, OCR结果) -> bool:
        """确认当前详情卡属于英雄，而不是普通建筑升级卡。

        英雄详情页同样会露出“取消/立即完成”和右上角红色 X。若只看
        这些通用结构，主页点击护栏会把英雄详情当成普通建筑详情关闭，
        使英雄任务永远拿不到升级页。这里要求英雄名称（或英雄殿堂）
        与升级详情结构同时出现，才把页面交回英雄任务处理。
        """
        文本 = "".join(
            cls._规范升级弹窗OCR文本(项[1])
            for 项 in (OCR结果 or [])
            if isinstance(项, (list, tuple)) and len(项) > 1
        )
        if not 文本:
            return False
        # 国际服测试服可能返回繁体或少量简繁混合 OCR。
        for 原字, 新字 in {
            "蠻": "蛮", "靈": "灵", "飛": "飞", "戰": "战",
            "護": "护", "龍": "龙", "級": "级", "餘": "余",
            "將": "将", "傷": "伤", "類": "类", "擊": "击",
            "間": "间", "動": "动", "時": "时", "確": "确",
            "進": "进", "行": "行", "築": "筑",
        }.items():
            文本 = 文本.replace(原字, 新字)
        有英雄名称 = any(名称 in 文本 for 名称 in cls.英雄详情英雄名称)
        有英雄殿堂 = "英雄殿堂" in 文本
        有基础升级结构 = any(词 in 文本 for 词 in cls.英雄详情升级词) and any(
            词 in 文本 for 词 in cls.英雄详情升级结构词
        )
        # 测试服/国际服部分版本会把野蛮人之王 OCR 成“巨人”，且
        # 确认页不显示“取消/立即完成”。英雄详情仍稳定包含生命值、
        # 每秒伤害、移动速度和所需空间等单位属性；与“升至+升级时间”
        # 同时出现时足以区别普通建筑详情，允许世界拖动护栏安全关 X。
        有英雄属性结构 = (
            any(词 in 文本 for 词 in ("生命值", "每秒伤害值", "移动速度"))
            and any(词 in 文本 for 词 in ("所需空间", "攻击偏好", "伤害类型"))
        )
        有确认升级结构 = (
            "升至" in 文本
            and any(词 in 文本 for 词 in ("确认", "升级时间", "通行证"))
        )
        有升级结构 = 有基础升级结构 or 有确认升级结构
        return (有英雄名称 or 有英雄殿堂 or 有英雄属性结构) and 有升级结构

    def _当前画面是英雄升级详情(self, 屏幕图像) -> bool:
        """用同一帧 OCR 判断是否应交给英雄任务继续处理。"""
        try:
            OCR返回 = self.获取OCR引擎()(屏幕图像)
            OCR结果 = OCR返回[0] if isinstance(OCR返回, tuple) else OCR返回
            return self._OCR确认英雄升级详情(OCR结果)
        except Exception:
            # 护栏 OCR 失败时不能授权任何点击，交给原有普通护栏继续
            # 按“未知/不可确认”处理。
            return False

    @staticmethod
    def _解析升级弹窗OCR框(识别项) -> tuple[float, float, float, float] | None:
        """兼容 RapidOCR 四点框和测试中常用的矩形框格式。"""
        if not isinstance(识别项, (list, tuple)) or len(识别项) < 2:
            return None
        框 = 识别项[0]
        try:
            if len(框) == 4 and all(
                isinstance(点, (list, tuple)) and len(点) >= 2 for 点 in 框
            ):
                xs = [float(点[0]) for 点 in 框]
                ys = [float(点[1]) for 点 in 框]
                return min(xs), min(ys), max(xs), max(ys)
            if len(框) == 4 and all(isinstance(值, (int, float)) for 值 in 框):
                x1, y1, x2, y2 = (float(值) for 值 in 框)
                return min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)
        except (TypeError, ValueError, IndexError):
            return None
        return None

    def _识别升级完成弹窗(self, 屏幕图像) -> dict[str, Any] | None:
        """只返回经过文字和位置双重确认的升级完成弹窗候选。

        这里故意不使用“确定”按钮模板单独做触发条件。CoC 的胜利、
        登录、商店和购买页面都可能有相同按钮，必须先看到明确的升级/能力
        完成文字，才能把底部按钮交给自动确认流程。
        """
        if 屏幕图像 is None or not hasattr(屏幕图像, "shape"):
            return None
        try:
            高, 宽 = 屏幕图像.shape[:2]
            左, 上 = 80, 45
            右, 下 = min(int(宽), 780), min(int(高), 590)
            if 右 <= 左 or 下 <= 上:
                return None
            区域 = 屏幕图像[上:下, 左:右]
            OCR返回 = self.获取OCR引擎()(区域)
            OCR结果 = OCR返回[0] if isinstance(OCR返回, tuple) else OCR返回
            OCR结果 = OCR结果 or []
        except Exception as 异常:
            if self.是否内存异常(异常):
                self.触发内存保护("升级完成弹窗OCR", 异常)
            else:
                上次错误 = float(getattr(self, "_升级完成弹窗错误时间", 0.0))
                当前时间 = time.monotonic()
                if 当前时间 - 上次错误 >= 5.0:
                    self.置脚本状态(f"升级完成弹窗识别暂时失败：{异常}")
                    self._升级完成弹窗错误时间 = 当前时间
            return None

        规范项 = []
        for 识别项 in OCR结果:
            if not isinstance(识别项, (list, tuple)) or len(识别项) < 2:
                continue
            文本 = self._规范升级弹窗OCR文本(识别项[1])
            if not 文本:
                continue
            框 = self._解析升级弹窗OCR框(识别项)
            if 框 is None:
                continue
            x1, y1, x2, y2 = 框
            规范项.append((文本, (x1 + 左, y1 + 上, x2 + 左, y2 + 上)))

        if not 规范项:
            return None
        全部文本 = "".join(文本 for 文本, _ in 规范项)
        # “立即完成/使用宝石/商店”优先级最高，哪怕 OCR 同时误识别出
        # “升级完成”，也绝不能自动点击。
        危险词 = tuple(dict.fromkeys((
            "宝石", "商店", "购买", "补充", "使用宝石", "花费宝石",
            "立即完成", "立即升级", "gems", "shop", "buy", "finishnow",
        ) + 商店付费危险词_规范))
        规范全部文本 = _规范商店危险文本(全部文本)
        if any(词 in 规范全部文本 for 词 in 危险词) or 匹配商店付费危险词(全部文本) is not None:
            return None

        完成词 = (
            "升级完成", "升级完毕", "研究完成", "研究完毕", "建筑完成",
            "建筑升级完成", "英雄升级完成", "战宠升级完成", "能力已解锁",
            "解锁能力", "能力升级完成", "upgradecomplete", "upgradecompleted",
            "researchcomplete", "buildingcomplete", "abilityunlocked",
            "给予能力", "授予能力", "获得能力", "giveability",
        )
        命中完成词 = next((词 for 词 in 完成词 if 词 in 全部文本), None)
        if not 命中完成词:
            return None

        确认词 = ("确认", "确定", "继续", "confirm", "ok")
        候选按钮 = []
        for 文本, (x1, y1, x2, y2) in 规范项:
            if not any(词 in 文本 for 词 in 确认词):
                continue
            中心x = (x1 + x2) / 2
            中心y = (y1 + y2) / 2
            # 只接受中央弹窗下方的按钮，屏蔽资源栏、地图和右上角控件。
            if 250 <= 中心x <= 760 and 385 <= 中心y <= 570:
                候选按钮.append((中心y, 中心x, int(round(中心x)), int(round(中心y)), 文本))
        if not 候选按钮:
            return None

        _, _, 按钮x, 按钮y, 按钮文本 = max(候选按钮)
        return {
            "完成词": 命中完成词,
            "确认文本": 按钮文本,
            "确认点": (按钮x, 按钮y),
            "摘要": f"{命中完成词}+{按钮文本}",
        }

    def 自动确认升级完成弹窗(self) -> bool:
        """低频检查并安全确认升级完成弹窗，返回本次是否点击。

        默认关闭，用户在“任务计划 -> 升级完成弹窗确认”中开启后才运行。
        同一弹窗必须连续两次识别成功才会点击，避免过渡帧或 OCR 偶发误报。
        """
        if getattr(self, "_升级完成弹窗检查中", False):
            return False
        if (
            getattr(self, "_内存保护已触发", False)
            or bool(getattr(self, "_战斗中", False))
        ):
            return False
        # 2026-11-26 19:44 实机：部落竞赛点开活动列表后，这里的近整屏 OCR
        # 在文字最多的活动列表上同步跑了约 3 分钟，主循环无日志、步骤超时
        # 也轮不到判断。部落竞赛流程自己会关回主页，期间不做这项维护检查。
        if self._部落竞赛占用画面():
            return False

        当前时间 = time.monotonic()
        上次检查 = float(getattr(self, "_升级完成弹窗检查时间", 0.0))
        检查间隔 = self._升级完成弹窗检查间隔()
        if 当前时间 - 上次检查 < 检查间隔:
            return False
        # 把间隔闸门放在配置读取之前。脚本延时调度器会反复调用本方法，
        # 只在真正到期时查询机器人设置，避免待机期间每秒多次读取 SQLite。
        self._升级完成弹窗检查时间 = 当前时间

        try:
            if not bool(getattr(self.设置, "是否自动确认升级完成", False)):
                return False
        except Exception:
            return False
        # 升级完成弹窗会持续显示，不需要高频 OCR。5 秒一帧可以明显
        # 降低 RapidOCR native session 和 ADB screencap 的长期提交内存，
        # 同时保留两帧确认，避免误点。
        # 任务计划进入小时级冷却时，页面已经在本轮末尾确认过，
        # 不需要每 5 秒启动一次 ADB screencap/OCR。仍保留低频检查，
        # 这样升级完成弹窗不会被永久漏掉，同时显著降低长期运行压力。
        self._升级完成弹窗检查中 = True
        try:
            # 先执行现有宝石/商店护栏。它只会在明确危险模板命中时发送
            # 一次安全 ESC；命中后本次升级确认检查立即结束，绝不抢点。
            if self.检查宝石商店危险页面():
                self._升级完成弹窗候选 = None
                return False
            页面结果 = getattr(self, "_最近点击页面结果", None)
            if 页面结果 is not None and 页面结果.页面 in {"战斗中", "战斗结算", "战斗过渡"}:
                return False
            # 已高置信识别为活动列表/竞赛面板时肯定不是升级完成弹窗，
            # 不对这些文字最多的页面做整屏 OCR。
            if 页面结果 is not None and getattr(页面结果, "页面", "") in self._非升级弹窗文字页:
                return False

            # 宝石护栏刚刚已经拿过一张画面；这里复用短缓存，避免一次
            # 检查连续启动两次 screencap，尤其避免长期运行时拖高模拟器。
            屏幕图像 = self._获取点击识别截图(强制=False)
            候选 = self._识别升级完成弹窗(屏幕图像)
            if not 候选:
                self._升级完成弹窗候选 = None
                return False

            确认点 = 候选["确认点"]
            指纹 = (候选["完成词"], 候选["确认文本"], round(确认点[0] / 8), round(确认点[1] / 8))
            上次候选 = getattr(self, "_升级完成弹窗候选", None)
            if not isinstance(上次候选, tuple) or len(上次候选) != 2:
                self._升级完成弹窗候选 = (指纹, 当前时间)
                self.置脚本状态(f"升级完成弹窗待二次确认：{候选['摘要']}")
                return False
            旧指纹, 旧时间 = 上次候选
            if 旧指纹 != 指纹 or 当前时间 - float(旧时间) > 4.0:
                self._升级完成弹窗候选 = (指纹, 当前时间)
                self.置脚本状态(f"升级完成弹窗识别已更新，等待稳定确认：{候选['摘要']}")
                return False

            self._升级完成弹窗点击中 = True
            try:
                点击成功 = self.点击已确认安全按钮(
                    确认点[0], 确认点[1], 延时=180
                )
            finally:
                self._升级完成弹窗点击中 = False
            if 点击成功:
                self._升级完成弹窗候选 = None
                self.置脚本状态(
                    f"升级完成弹窗已确认：{候选['摘要']}，点击{确认点[0]},{确认点[1]}"
                )
                return True
            self.置脚本状态("升级完成弹窗确认按钮输入被拒绝，保持当前画面不重复点击")
            self._升级完成弹窗候选 = None
            return False
        finally:
            self._升级完成弹窗检查中 = False

    _非升级弹窗文字页 = frozenset({"活动弹窗", "部落竞赛面板", "部落竞赛任务详情"})

    def _部落竞赛占用画面(self) -> bool:
        """部落竞赛流程进行中（含已打开活动列表/竞赛面板）时返回 True。"""
        return bool(
            getattr(self, "_部落竞赛流程中", False)
            or getattr(self, "_部落竞赛面板已确认", False)
        )

    def _升级完成弹窗检查间隔(self) -> float:
        """返回升级完成弹窗的维护检查间隔（秒）。"""
        return 30.0 if bool(getattr(self, "_任务计划长时间等待", False)) else 5.0

    def 处理战斗星级奖励弹窗(self, 强制=True) -> bool:
        """安全确认夜世界战斗后的“胜利之星奖励”弹窗。

        该弹窗底下仍保留主页资源栏，若直接按主页识别结果继续任务，
        下一轮攻击按钮会被弹窗遮挡。只有页面识别器同时确认蓝紫面板和
        中央绿色确定按钮时才允许精确点击；识别不到时保持阻断，不发送
        ESC、不进入商店，也不点击任何宝石入口。
        """
        if getattr(self, "_内存保护已触发", False):
            return False
        try:
            战后候选 = getattr(self, "_最近战后奖励按钮候选", None)
            点击识别帧 = getattr(self, "_点击识别截图", None)
            if (
                战后候选
                and 点击识别帧 is not None
                and len(战后候选) == 3
                and 战后候选[2] == id(点击识别帧)
            ):
                操作, 确认点, _ = 战后候选
                self._最近战后奖励按钮候选 = None
                self._战斗中 = False
                self._已确认进入战斗 = False
                点击成功 = self.点击已确认安全按钮(
                    确认点[0], 确认点[1], 延时=350
                )
                if not 点击成功:
                    self.置脚本状态(
                        f"战后奖励{操作}按钮输入被安全护栏拒绝；保持当前画面"
                    )
                    return True
                if 操作 == "领取":
                    # 领取后先按用户描述敲开宝箱（锤子计数到 3 → 再敲 3 次 → 等 3 秒 → 敲 1 次）；
                    # 敲不开或没回到主世界时，保持原来的“跳过动画”兜底流程。
                    from 任务流程.主世界打鱼.奖励宝箱 import 开启奖励宝箱
                    try:
                        # 实机 rc137：领取后要过几秒才出现宝箱页，立刻检查会错过。
                        已开箱 = 开启奖励宝箱(self, 等待出现秒=10.0)
                    except Exception as 异常:
                        self.置脚本状态(f"奖励宝箱处理异常，改走跳过动画：{异常}")
                        已开箱 = False
                    if 已开箱:
                        self._战后奖励动画处理中 = False
                        self._战后星级奖励检查截止时间 = 0.0
                        状态 = "已领取胜利之星奖励并敲开宝箱，已回到主世界"
                    else:
                        self._战后奖励动画处理中 = True
                        self._战后星级奖励检查截止时间 = time.monotonic() + 180.0
                        状态 = "已领取胜利之星奖励，等待宝箱动画安全结束"
                elif 操作 == "跳过动画":
                    self._战后奖励动画处理中 = True
                    self._战后星级奖励检查截止时间 = time.monotonic() + 180.0
                    状态 = "已确认跳过宝箱动画入口，等待奖励保留确认页"
                else:
                    self._战后奖励动画处理中 = False
                    self._战后星级奖励检查截止时间 = 0.0
                    状态 = "已确认跳过宝箱动画，游戏提示奖励仍会发放"
                self._战后奖励OCR缓存帧ID = None
                self.清除战斗结算保护状态()
                self.置脚本状态(状态)
                return True

            if bool(getattr(self, "_战斗中", False)):
                return False
            识别器 = self._获取点击页面识别器()
            屏幕图像 = self._获取点击识别截图(强制=bool(强制))
            页面结果 = 识别器.识别(屏幕图像, 战斗中=False)
            if getattr(页面结果, "页面", "") != "战斗星级奖励":
                if str(getattr(页面结果, "页面", "")).endswith("主页"):
                    self._战斗结束已确认 = False
                return False
            确认点 = 识别器.定位战斗星级奖励确定按钮(屏幕图像)
            if 确认点 is None:
                self.置脚本状态("已识别星级奖励弹窗但未确认按钮位置，阻止后续输入")
                return True
            点击成功 = self.点击已确认安全按钮(
                确认点[0], 确认点[1], 延时=300
            )
            if not 点击成功:
                self.置脚本状态("星级奖励确认按钮输入被拒绝，保持当前画面")
                return True
            # 星级奖励弹窗是回营后的最后一层过渡遮罩。只清除
            # _战斗结束已确认 会留下“最近页面=战斗星级奖励”，下一轮
            # 夜世界入口仍会被结算护栏拒绝；必须使用与回营相同的完整
            # 状态清理，重新让下一轮从主页确认世界和入口。
            self.清除战斗结算保护状态()
            # 夜世界星星奖励日常任务（night_star_bonus）按此计数判断今日已领。
            self._夜世界星级奖励确认次数 = int(
                getattr(self, "_夜世界星级奖励确认次数", 0) or 0
            ) + 1
            self.置脚本状态(
                f"已确认夜世界星级奖励弹窗，安全点击确定：{确认点[0]},{确认点[1]}"
            )
            return True
        except Exception as 异常:
            self.置脚本状态(f"星级奖励弹窗处理失败，阻止后续输入：{异常}")
            return True

    星级奖励标题词 = ("勝利之星", "胜利之星", "勝利之星獎勵", "胜利之星奖励")
    星级奖励确定词 = ("確定", "确定")
    星级奖励危险词 = (
        "宝石", "寶石", "购买", "購買", "加速", "立即完成",
        "跳过", "跳過", "商店购买", "充值",
    )

    def 安全待命确认战斗星级奖励(self) -> bool:
        """安全待命中只点击夜世界“勝利之星獎勵！”单按钮弹窗的“確定”。

        rc162 19:56 现场：弹窗已被识别为“战斗星级奖励”(0.96)，但安全
        待命一律只读等待，弹窗永不消失导致 180 秒后卡死。这里只做一件事：
        新截图确认页面与中央确定按钮 → 整帧 OCR 确认“勝利之星”标题与
        “確定”文字、无宝石/购买/加速等危险字样、中央无宝石模板 → 只点
        確定 → 再抓新帧确认弹窗已消失。任何一步不满足都不发送输入。
        返回 True 仅表示确认弹窗已经消失。
        """
        if getattr(self, "_内存保护已触发", False) or getattr(
            self, "_宝石保护已触发", False
        ):
            return False
        停止事件 = getattr(self, "停止事件", None)
        if 停止事件 is not None and callable(getattr(停止事件, "is_set", None)) and 停止事件.is_set():
            return False
        try:
            识别器 = self._获取点击页面识别器()
            屏幕 = self._刷新部落竞赛复核截图()
            页面 = 识别器.识别(屏幕, 战斗中=False)
            if (
                getattr(页面, "页面", "") != "战斗星级奖励"
                or float(getattr(页面, "可信度", 0.0) or 0.0) < 0.90
            ):
                return False
            确认点 = 识别器.定位战斗星级奖励确定按钮(屏幕)
            if 确认点 is None:
                self.置脚本状态("安全待命星级奖励弹窗未定位到確定按钮，不点击")
                return False
            OCR返回 = self.获取OCR引擎()(屏幕)
            OCR结果 = OCR返回[0] if isinstance(OCR返回, tuple) else OCR返回
            有效OCR项 = [
                项 for 项 in (OCR结果 or [])
                if isinstance(项, (list, tuple)) and len(项) > 1
            ]
            文本 = "".join(str(项[1]) for 项 in 有效OCR项).replace(" ", "").replace("\n", "")
            # 排除背景主页右侧常驻“商店”按钮文字（仅限精确“商店”二字落于右侧 HUD 区），
            # 防止夜世界胜利之星弹窗背景露出右侧“商店”图标时被误拦。
            去HUD原始文本 = " ".join(
                str(项[1]) for 项 in 有效OCR项 if not 是否右侧常驻商店HUD项(项)
            )
            去HUD文本 = 去HUD原始文本.replace(" ", "").replace("\n", "")
            规范文本 = _规范商店危险文本(去HUD文本)
            危险词 = next(
                (词 for 词 in self.星级奖励危险词 if _规范商店危险文本(词) in 规范文本),
                None,
            ) or 匹配领奖页危险词(去HUD原始文本)
            if 危险词 is not None:
                self.页面恢复失败 = True
                self.置脚本状态(
                    f"[安全拦截] 星级奖励弹窗画面出现『{危险词}』，禁止点击并保留现场"
                )
                return False
            if not any(词 in 文本 for 词 in self.星级奖励标题词) or not any(
                词 in 文本 for 词 in self.星级奖励确定词
            ):
                self.置脚本状态(
                    "安全待命星级奖励弹窗未通过『勝利之星』+『確定』OCR 确认，不点击"
                )
                return False
            宝石命中, 命中说明 = self._存在中央宝石危险模板(屏幕)
            if 宝石命中:
                self.页面恢复失败 = True
                self._宝石保护已触发 = True
                self.置脚本状态(
                    f"[安全拦截] 星级奖励弹窗中央出现宝石模板（{命中说明}），禁止点击"
                )
                return False
            self._战斗中 = False
            if not self.点击已确认安全按钮(确认点[0], 确认点[1], 延时=350):
                self.置脚本状态("安全待命星级奖励確定按钮输入被安全护栏拒绝，保持只读")
                return False
            self.置脚本状态(
                f"安全待命已确认勝利之星獎勵弹窗，只点击確定：{确认点[0]},{确认点[1]}"
            )
            self.脚本延时(800)
            新屏幕 = self._刷新部落竞赛复核截图()
            新页面 = 识别器.识别(新屏幕, 战斗中=False)
            if getattr(新页面, "页面", "") == "战斗星级奖励":
                self.置脚本状态("安全待命点击確定后星级奖励弹窗仍在，保持只读待命")
                return False
            self.清除战斗结算保护状态()
            self._夜世界星级奖励确认次数 = int(
                getattr(self, "_夜世界星级奖励确认次数", 0) or 0
            ) + 1
            self.置脚本状态(
                f"安全待命确认星级奖励弹窗已消失（当前：{getattr(新页面, '页面', '未知')}）"
            )
            return True
        except Exception as 异常:
            self.置脚本状态(f"安全待命星级奖励弹窗处理失败，保持只读：{异常}")
            return False

    @staticmethod
    def _检测升级详情弹窗关闭点(屏幕图像) -> tuple[int, int] | None:
        """只检测升级详情弹窗右上角的红色关闭按钮。

        CoC 的“正在升级/立即完成”面板没有稳定的文字模板，而且不同
        版本的标题会在简体、繁体和活动名称之间变化。宝石按钮绝不能
        作为恢复目标，所以这里不做 OCR 点击，也不返回底部绿色按钮；
        只有同时满足中央灰色标题栏、右上角红色方形按钮和尺寸约束时，
        才返回一个可安全关闭的参考坐标。
        """
        if 屏幕图像 is None or not hasattr(屏幕图像, "shape"):
            return None
        try:
            高, 宽 = 屏幕图像.shape[:2]
            if 高 < 120 or 宽 < 240 or len(屏幕图像.shape) < 3:
                return None
            hsv = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2HSV)

            # 升级详情弹窗的标题栏位于中央上方，颜色偏灰且饱和度低；
            # 这一步用于排除主世界右侧其它红色控件。
            标题栏 = hsv[
                int(高 * 0.035):int(高 * 0.14),
                int(宽 * 0.08):int(宽 * 0.82),
            ]
            if 标题栏.size == 0:
                return None
            低饱和明亮像素 = cv2.inRange(
                标题栏,
                (0, 0, 55),
                (180, 105, 235),
            )
            标题栏支持度 = cv2.countNonZero(低饱和明亮像素) / float(
                标题栏.shape[0] * 标题栏.shape[1]
            )
            if 标题栏支持度 < 0.60:
                return None

            色相 = hsv[:, :, 0]
            红色遮罩 = (
                ((色相 <= 15) | (色相 >= 165))
                & (hsv[:, :, 1] >= 100)
                & (hsv[:, :, 2] >= 100)
            ).astype("uint8")
            # 只看中央弹窗预期的右上角，排除最右侧主世界控件。
            x起点, x终点 = int(宽 * 0.80), int(宽 * 0.95)
            y终点 = int(高 * 0.20)
            区域 = 红色遮罩[:y终点, x起点:x终点]
            if 区域.size == 0:
                return None
            区域 = cv2.morphologyEx(
                区域,
                cv2.MORPH_CLOSE,
                cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)),
            )
            _, _, 统计, 重心 = cv2.connectedComponentsWithStats(区域, 8)
            候选 = []
            for 序号 in range(1, len(统计)):
                x, y, 方宽, 方高, 面积 = [int(值) for 值 in 统计[序号]]
                全局x = x + x起点
                全局y = y
                中心x, 中心y = [float(值) for 值 in 重心[序号]]
                中心x += x起点
                if not (
                    宽 * 0.83 <= 中心x <= 宽 * 0.925
                    and 高 * 0.025 <= 中心y <= 高 * 0.16
                    and 宽 * 0.025 <= 方宽 <= 宽 * 0.085
                    and 高 * 0.045 <= 方高 <= 高 * 0.14
                    and 面积 >= 方宽 * 方高 * 0.25
                    and 方宽 / max(1, 方高) <= 1.8
                ):
                    continue
                候选.append((面积, 全局x, 全局y, 方宽, 方高, 中心x, 中心y))
            if not 候选:
                return None

            # 主世界活动弹窗的右上角 X 可能同时落在同一几何范围内，
            # 且通常比升级详情 X 更靠右。升级详情的 X 在实际 CoC 布局
            # 约占宽度 0.83；有多个候选时优先这个内侧候选，避免把活动
            # 弹窗的 X 当成升级面板关闭点。单个候选仍保留宽屏兼容范围，
            # 以免固定分辨率测试或主题布局被误拒绝。
            内侧候选 = [项 for 项 in 候选 if 项[5] <= 宽 * 0.86]
            _, _, _, _, _, 中心x, 中心y = max(
                内侧候选 or 候选,
                key=lambda 项: 项[0],
            )
            # 上层所有输入都使用 800×600 参考画布；这里统一换算，
            # 因而 1280×720、1920×1080 等截图仍能点击同一视觉位置。
            return (
                int(round(中心x * 800 / 宽)),
                int(round(中心y * 600 / 高)),
            )
        except (AttributeError, TypeError, ValueError, cv2.error):
            return None

    @staticmethod
    def _检测主世界活动弹窗关闭点(屏幕图像) -> tuple[int, int] | None:
        """识别覆盖主世界的活动/奖励弹窗右上角红色 X。

        CoC 会在主世界上方弹出赛季、活动或奖励面板。资源栏和家乡入口
        仍然露在弹窗后面，单靠主页锚点会误以为页面可操作。这里仅接受
        右上区域内带白色 X 的红色方形按钮，并要求同时存在大面积中央面板；
        主世界常驻红色徽标没有白色 X 或面板证据，不会触发。
        """
        if 屏幕图像 is None or not hasattr(屏幕图像, "shape"):
            return None
        try:
            高, 宽 = 屏幕图像.shape[:2]
            if 高 < 300 or 宽 < 500 or len(屏幕图像.shape) < 3:
                return None
            hsv = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2HSV)
            色相 = hsv[:, :, 0]
            红色 = (
                ((色相 <= 15) | (色相 >= 165))
                & (hsv[:, :, 1] >= 115)
                & (hsv[:, :, 2] >= 120)
            ).astype(np.uint8)
            x起点, x终点 = int(宽 * 0.78), int(宽 * 0.98)
            y终点 = int(高 * 0.24)
            区域 = 红色[:y终点, x起点:x终点]
            if 区域.size == 0:
                return None
            区域 = cv2.morphologyEx(
                区域,
                cv2.MORPH_CLOSE,
                cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)),
            )
            _, _, 统计, 重心 = cv2.connectedComponentsWithStats(区域, 8)
            灰度 = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2GRAY)
            候选 = []
            for 序号 in range(1, len(统计)):
                x, y, 方宽, 方高, 面积 = [int(值) for 值 in 统计[序号]]
                中心x, 中心y = [float(值) for 值 in 重心[序号]]
                中心x += x起点
                if not (
                    # 高分辨率/右锚定活动面板的关闭 X 可能贴近屏幕右边缘；
                    # 旧上限 0.96 会把 1280×720 实机的中心 x=1229 排除，
                    # 随后世界切换入口会被活动面板遮挡。
                    宽 * 0.82 <= 中心x <= 宽 * 0.98
                    and 高 * 0.025 <= 中心y <= 高 * 0.20
                    and 宽 * 0.025 <= 方宽 <= 宽 * 0.10
                    and 高 * 0.035 <= 方高 <= 高 * 0.16
                    and 面积 >= 方宽 * 方高 * 0.22
                    and 0.55 <= 方宽 / max(1, 方高) <= 1.8
                ):
                    continue
                左 = max(0, x + x起点)
                上 = max(0, y)
                右 = min(宽, 左 + 方宽)
                下 = min(高, 上 + 方高)
                if 右 <= 左 or 下 <= 上:
                    continue
                灰色块 = 灰度[上:下, 左:右]
                饱和度 = hsv[上:下, 左:右, 1]
                亮白 = (饱和度 < 100) & (灰色块 > 180)
                if int(np.count_nonzero(亮白)) < max(8, int(方宽 * 方高 * 0.015)):
                    continue
                面板区域 = 灰度[
                    int(高 * 0.08):int(高 * 0.88),
                    int(宽 * 0.08):int(宽 * 0.90),
                ]
                if 面板区域.size == 0:
                    continue
                中央亮度 = float(np.mean(面板区域))
                边缘亮度 = float(np.mean(np.concatenate((
                    灰度[:max(1, int(高 * 0.08))].ravel(),
                    灰度[int(高 * 0.92):].ravel(),
                ))))
                # 不同活动主题的面板与主世界对比度可能很低；只用作
                # 辅助证据，红色 X 和白色交叉线仍是必要条件。
                if abs(中央亮度 - 边缘亮度) < 5.0:
                    continue
                候选.append((面积, 中心x, 中心y))
            if not 候选:
                return None
            _, 中心x, 中心y = max(候选, key=lambda 项: 项[0])
            return (
                int(round(中心x * 800 / 宽)),
                int(round(中心y * 600 / 高)),
            )
        except (AttributeError, TypeError, ValueError, cv2.error):
            return None

    def _检测主世界建筑详情关闭点(self, 屏幕图像) -> tuple[int, int] | None:
        """识别主世界选中建筑详情面板的安全关闭点。

        实机测试服会在主世界中央保留“取消/立即完成/加速建筑”等建筑
        详情面板。主页攻击按钮仍然可见，但点击会被面板吞掉；这个面板
        不能用 ESC 关闭，因为根页面误发 ESC 可能回到模拟器桌面。只有
        OCR 同时确认详情按钮结构，并在右上角找到红色关闭控件时，才返
        回关闭点；绝不使用底部“立即完成”或宝石坐标。
        """
        if 屏幕图像 is None or not hasattr(屏幕图像, "shape"):
            return None
        try:
            高, 宽 = 屏幕图像.shape[:2]
            if 高 < 300 or 宽 < 500 or len(屏幕图像.shape) < 3:
                return None
            OCR返回 = self.获取OCR引擎()(屏幕图像)
            OCR结果 = OCR返回[0] if isinstance(OCR返回, tuple) else OCR返回
            文本 = "".join(
                self._规范升级弹窗OCR文本(项[1])
                for 项 in (OCR结果 or [])
                if isinstance(项, (list, tuple)) and len(项) > 1
            )
            有取消 = "取消" in 文本
            有立即完成 = any(词 in 文本 for 词 in (
                "立即完成", "立即完成", "加速建筑", "加速建筑工人",
            ))
            if not (有取消 and 有立即完成):
                return None

            hsv = cv2.cvtColor(屏幕图像, cv2.COLOR_BGR2HSV)
            色相 = hsv[:, :, 0]
            红色遮罩 = (
                ((色相 <= 15) | (色相 >= 165))
                & (hsv[:, :, 1] >= 70)
                & (hsv[:, :, 2] >= 60)
            ).astype("uint8")
            x起点, x终点 = int(宽 * 0.90), int(宽 * 0.995)
            y终点 = int(高 * 0.20)
            区域 = 红色遮罩[:y终点, x起点:x终点]
            if 区域.size == 0:
                return None
            区域 = cv2.morphologyEx(
                区域,
                cv2.MORPH_CLOSE,
                cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)),
            )
            _, _, 统计, 重心 = cv2.connectedComponentsWithStats(区域, 8)
            候选 = []
            for 序号 in range(1, len(统计)):
                x, y, 方宽, 方高, 面积 = [int(值) for 值 in 统计[序号]]
                中心x, 中心y = [float(值) for 值 in 重心[序号]]
                中心x += x起点
                if not (
                    宽 * 0.90 <= 中心x <= 宽 * 0.995
                    and 高 * 0.025 <= 中心y <= 高 * 0.20
                    and 4 <= 方宽 <= 宽 * 0.10
                    and 4 <= 方高 <= 高 * 0.12
                    and 面积 >= 8
                ):
                    continue
                候选.append((面积, 中心x, 中心y))
            if not 候选:
                return None
            _, 中心x, 中心y = max(候选, key=lambda 项: 项[0])
            return (
                int(round(中心x * 800 / 宽)),
                int(round(中心y * 600 / 高)),
            )
        except (AttributeError, TypeError, ValueError, cv2.error):
            return None

    部落竞赛页面集合 = frozenset({"部落竞赛面板", "部落竞赛任务详情"})
    部落竞赛标题词 = ("部落竞赛", "部落競賽", "部落競赛", "部落竞賽")
    部落竞赛关闭危险词 = (
        "宝石", "寶石", "购买", "購買", "跳过", "跳過",
        "重置", "加速",
    )

    def _刷新部落竞赛复核截图(self):
        try:
            return self.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
        except TypeError:
            return self.op.获取屏幕图像cv(0, 0, 800, 600)

    @staticmethod
    def _部落竞赛关闭点转800坐标(关闭点, 图像) -> tuple[int, int] | None:
        """把识别器返回的原图坐标换算到 800x600 点击坐标并限定在右上角。"""
        if not isinstance(关闭点, (tuple, list)) or len(关闭点) != 2:
            return None
        try:
            x, y = float(关闭点[0]), float(关闭点[1])
        except (TypeError, ValueError):
            return None
        if isinstance(图像, np.ndarray) and 图像.ndim >= 2:
            高, 宽 = 图像.shape[:2]
            if 宽 > 0 and 高 > 0 and (宽, 高) != (800, 600):
                x = x * 800.0 / 宽
                y = y * 600.0 / 高
        坐标 = (int(round(x)), int(round(y)))
        if not (640 <= 坐标[0] <= 780 and 5 <= 坐标[1] <= 110):
            return None
        return 坐标

    def 清理部落竞赛面板(self, 屏幕图像=None) -> bool:
        """非部落竞赛流程时安全关闭残留的部落竞赛面板/任务详情。

        rc154 启动时游戏停在部落竞赛面板：页面识别器已确认面板，但
        活动弹窗关闭器只认“活动”文案，于是直接安全停止。这里只做一件
        事：两帧确认同一面板和同一右上角红 X，OCR 确认竞赛标题且画面
        内没有宝石/购买/跳过/重置/加速字样、中央没有宝石模板，停止事件
        未置位时才点一次 X；点后复核已离开面板才返回 True。绝不点任务
        卡、开始、放弃或奖励。识别不清时返回 False 且不发送输入；点击后
        仍在面板或命中危险字样时同时设置 ``页面恢复失败``。
        """
        if bool(getattr(self, "_战斗中", False)):
            return False
        if getattr(self, "_部落竞赛面板已确认", False):
            # 部落竞赛任务自己正在操作面板，不能被通用清理器关掉。
            return False
        if getattr(self, "_内存保护已触发", False) or getattr(
            self, "_宝石保护已触发", False
        ):
            return False
        停止事件 = getattr(self, "停止事件", None)

        def 已停止() -> bool:
            return bool(
                停止事件 is not None
                and callable(getattr(停止事件, "is_set", None))
                and 停止事件.is_set()
            )

        if 已停止():
            return False
        try:
            识别器 = self._获取点击页面识别器()
            第一帧 = 屏幕图像 if 屏幕图像 is not None else self._刷新部落竞赛复核截图()
            第一结果 = 识别器.识别(第一帧, 战斗中=False)
            当前页 = str(getattr(第一结果, "页面", "") or "")
            if 当前页 not in self.部落竞赛页面集合:
                return False
            第一关闭点 = self._部落竞赛关闭点转800坐标(
                识别器.定位部落竞赛关闭按钮(第一帧), 第一帧
            )

            # 重新截图确认：页面、关闭点都必须在新帧上复现。
            self.脚本延时(350)
            if 已停止():
                return False
            第二帧 = self._刷新部落竞赛复核截图()
            第二结果 = 识别器.识别(第二帧, 战斗中=False)
            第二页 = str(getattr(第二结果, "页面", "") or "")
            第二关闭点 = self._部落竞赛关闭点转800坐标(
                识别器.定位部落竞赛关闭按钮(第二帧), 第二帧
            )
            if (
                第二页 not in self.部落竞赛页面集合
                or 第一关闭点 is None
                or 第二关闭点 is None
                or abs(第一关闭点[0] - 第二关闭点[0]) > 20
                or abs(第一关闭点[1] - 第二关闭点[1]) > 20
            ):
                self.置脚本状态(
                    f"{当前页}重新截图复核未通过（新帧：{第二页 or '未知'}，"
                    f"关闭点{第一关闭点}/{第二关闭点}），不点击"
                )
                return False

            OCR返回 = self.获取OCR引擎()(第二帧)
            OCR结果 = OCR返回[0] if isinstance(OCR返回, tuple) else OCR返回
            文本 = "".join(
                str(项[1])
                for 项 in (OCR结果 or [])
                if isinstance(项, (list, tuple)) and len(项) > 1
            ).replace(" ", "").replace("\n", "")
            危险词 = next(
                (词 for 词 in self.部落竞赛关闭危险词 if 词 in 文本), None
            )
            if 危险词 is not None:
                self.页面恢复失败 = True
                self.置脚本状态(
                    f"[安全拦截] {第二页}画面出现『{危险词}』，"
                    "禁止点击关闭按钮并保留现场"
                )
                return False
            if not any(词 in 文本 for 词 in self.部落竞赛标题词):
                self.置脚本状态(
                    f"{第二页}未通过竞赛标题 OCR 确认，不点击右上角X"
                )
                return False
            宝石命中, 命中说明 = self._存在中央宝石危险模板(第二帧)
            if 宝石命中:
                self.页面恢复失败 = True
                self._宝石保护已触发 = True
                self.置脚本状态(
                    f"[安全拦截] {第二页}中央出现宝石模板（{命中说明}），"
                    "禁止点击关闭按钮并保留现场"
                )
                return False
            if 已停止():
                return False

            self.置脚本状态(
                f"两帧确认{第二页}，点击右上角红X{第二关闭点[0]},{第二关闭点[1]}关闭；"
                "不点任务卡、开始、放弃、购买或宝石"
            )
            if not self.点击已确认安全按钮(*第二关闭点, 延时=600):
                self.页面恢复失败 = True
                self.置脚本状态(f"{第二页}右上角X点击未执行，停止后续输入")
                return False
            self._点击识别截图 = None
            self._点击识别截图时间 = 0.0
            self._最近点击页面结果 = None

            for 序号 in range(5):
                if 已停止():
                    return False
                if 序号:
                    self.脚本延时(400)
                新画面 = self._刷新部落竞赛复核截图()
                新页面 = str(
                    getattr(识别器.识别(新画面, 战斗中=False), "页面", "") or ""
                )
                if 新页面 not in self.部落竞赛页面集合:
                    self.置脚本状态(
                        f"{第二页}已关闭（当前：{新页面 or '未知'}），交回主页稳定检查"
                    )
                    return True
            self.页面恢复失败 = True
            self.置脚本状态(f"{第二页}点击右上角X后仍未关闭，禁止后续点击")
            return False
        except Exception as 异常:
            if self.是否内存异常(异常):
                self.触发内存保护("清理部落竞赛面板", 异常)
            else:
                self.置脚本状态(f"部落竞赛面板清理异常，未继续点击：{异常}")
            return False

    def _活动关闭点新帧复核(self, 关闭点, 关闭说明: str) -> bool:
        """两张新帧都在 ±16px 内复现同一类右上角 X，且页面不是夜世界。"""
        检测 = (
            self._检测主世界建筑详情关闭点
            if 关闭说明 == "主世界建筑详情面板"
            else self._检测主世界活动弹窗关闭点
        )
        for 序号 in range(2):
            if 序号:
                self.脚本延时(350)
            try:
                画面 = self.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
            except TypeError:
                画面 = self.op.获取屏幕图像cv(0, 0, 800, 600)
            if 画面 is None:
                return False
            try:
                结果 = self._获取点击页面识别器().识别(画面, 战斗中=False)
            except Exception:
                return False
            if getattr(结果, "世界", "") == "夜世界" or getattr(结果, "页面", "") in {
                "夜世界主页", "断线弹窗", "战斗中", "战斗结算",
            }:
                return False
            新点 = 检测(画面)
            if (
                新点 is None
                or abs(int(新点[0]) - int(关闭点[0])) > 16
                or abs(int(新点[1]) - int(关闭点[1])) > 16
            ):
                return False
        return True

    def 清理主世界活动弹窗(self, 屏幕图像=None) -> bool:
        """关闭已确认的主世界活动弹窗；识别不清时绝不点击。"""
        self._活动关闭点未复现 = False
        if bool(getattr(self, "_战斗中", False)):
            return False
        try:
            if 屏幕图像 is None:
                try:
                    屏幕图像 = self.op.获取屏幕图像cv(
                        0, 0, 800, 600, 强制刷新=True
                    )
                except TypeError:
                    屏幕图像 = self.op.获取屏幕图像cv(0, 0, 800, 600)

            # 活动/建筑面板的几何 X 可能在夜世界或其它页面中出现相似
            # 形状。先用轻量页面识别确认上下文；夜世界、战斗、结算和
            # 未知页一律不把右上角 X 当作“主世界活动弹窗”来点，避免
            # 启动阶段在夜世界反复点击错误坐标而卡死登录检测。
            活动OCR确认 = False
            try:
                页面结果 = self._获取点击页面识别器().识别(
                    屏幕图像,
                    战斗中=False,
                )
                页面不是主世界 = (
                    getattr(页面结果, "页面", "") != "主世界主页"
                    or getattr(页面结果, "世界", "") != "主世界"
                )
                if 页面不是主世界:
                    OCR返回 = self.获取OCR引擎()(屏幕图像)
                    OCR结果 = OCR返回[0] if isinstance(OCR返回, tuple) else OCR返回
                    活动OCR确认 = self._OCR确认主世界活动弹窗(OCR结果)
                    if not 活动OCR确认:
                        # rc184：断线重连后若传入的是过渡帧或已进入夜世界/星级奖励页，
                        # 标记未复现以便登录阶段继续观察，避免误判“关闭失败”立即停机。
                        if getattr(页面结果, "页面", "") in {
                            "夜世界主页", "战斗星级奖励", "未知",
                        } or getattr(页面结果, "世界", "") == "夜世界":
                            self._活动关闭点未复现 = True
                        return False
                    self.置脚本状态(
                        "轻量页面识别命中升级详情几何特征，但 OCR 确认是活动面板；"
                        "继续执行活动关闭复核"
                    )
            except Exception:
                # 页面识别器不可用时继续使用下面的专用 OCR/几何复核；
                # 不能因为诊断器异常直接发送关闭点击。
                return False

            # 英雄详情页会同时露出主页 HUD、普通升级结构和红色 X。
            # 它必须留给英雄升级任务处理，不能被主世界通用清理器关掉。
            if self._当前画面是英雄升级详情(屏幕图像):
                self.置脚本状态(
                    "检测到英雄升级详情，交由英雄任务继续处理；"
                    "主世界护栏不关闭、不点击立即完成或宝石"
                )
                return False
            关闭点 = self._检测主世界活动弹窗关闭点(屏幕图像)
            关闭说明 = "主世界活动/奖励弹窗"
            if 关闭点 is None:
                关闭点 = self._检测主世界建筑详情关闭点(屏幕图像)
                关闭说明 = "主世界建筑详情面板"
            if 关闭点 is None:
                return False

            # 英雄详情的 X 关闭后，测试服会短暂保留英雄殿堂列表。该
            # 列表仍露出主世界 HUD，并且右上角可能有一个与面板 X 相似
            # 的红色控件；不能沿用普通活动/建筑面板坐标，否则会点到
            # HUD 或让殿堂列表继续覆盖后续任务。先用同一帧 OCR 确认
            # 新版右侧“建造和英雄”面板遮住旧入口；仅点击面板外实测
            # 的安全海面点收起，禁止 ESC/BACK 和任何升级/宝石卡片。
            def 识别英雄殿堂文字(图像):
                if 图像 is None or not hasattr(图像, "shape"):
                    return ""
                高, 宽 = 图像.shape[:2]
                from 任务流程.世界跳转.新版界面坐标 import 新版建造面板OCR区域, 锚定
                区域左, 区域上, 区域右, 区域下 = 锚定(新版建造面板OCR区域)
                左 = int(宽 * 区域左 / 800)
                上 = int(高 * 区域上 / 600)
                右 = int(宽 * 区域右 / 800)
                下 = int(高 * 区域下 / 600)
                裁剪 = 图像[上:下, 左:右]
                if 裁剪.size == 0:
                    return ""
                OCR返回 = self.获取OCR引擎()(裁剪)
                OCR结果 = OCR返回[0] if isinstance(OCR返回, tuple) else OCR返回
                return "".join(
                    self._规范升级弹窗OCR文本(项[1])
                    for 项 in (OCR结果 or [])
                    if isinstance(项, (list, tuple)) and len(项) > 1
                )

            try:
                英雄文本 = 识别英雄殿堂文字(屏幕图像)
            except Exception:
                英雄文本 = ""
            # 底层英雄建筑详情卡也会显示“英雄殿堂[等级]”，但没有
            # “建议升级/可使用”列表段；必须命中列表特征才允许再次点
            # 顶部入口，避免把详情卡误判成殿堂列表而反复点击入口。
            英雄面板标题 = any(标题 in 英雄文本 for 标题 in (
                "英雄殿堂", "建筑和英雄", "建造和英雄", "建築和英雄"
            ))
            英雄面板锚点 = any(词 in 英雄文本 for 词 in (
                "建议升级", "可使用", "升级中", "其他升级", "建造升级"
            ))
            英雄殿堂仍在 = 英雄面板标题 and 英雄面板锚点
            if 英雄殿堂仍在:
                self.置脚本状态(
                    "检测到新版英雄侧栏，使用面板外安全点收起；"
                    "禁止点击右上角相似控件、立即完成和宝石"
                )
                from 任务流程.世界跳转.新版界面坐标 import 建造面板外侧安全点, 锚定
                if not self.点击已确认安全按钮(*锚定(建造面板外侧安全点), 延时=700):
                    self.页面恢复失败 = True
                    self.置脚本状态(
                        "英雄侧栏外侧安全收起未通过复核，禁止继续点击"
                    )
                    return False
                清理缓存 = getattr(self.op, "清理截图缓存", None)
                if callable(清理缓存):
                    清理缓存()
                for _ in range(6):
                    self.脚本延时(250)
                    try:
                        try:
                            新画面 = self.op.获取屏幕图像cv(
                                0, 0, 800, 600, 强制刷新=True
                            )
                        except TypeError:
                            新画面 = self.op.获取屏幕图像cv(0, 0, 800, 600)
                        新文本 = 识别英雄殿堂文字(新画面)
                        新标题 = any(标题 in 新文本 for 标题 in (
                            "英雄殿堂", "建筑和英雄", "建造和英雄", "建築和英雄"
                        ))
                        新锚点 = any(词 in 新文本 for 词 in (
                            "建议升级", "可使用", "升级中", "其他升级", "建造升级"
                        ))
                        新殿堂仍在 = 新标题 and 新锚点
                        if not 新殿堂仍在:
                            self.置脚本状态(
                            "新版英雄侧栏已安全收起"
                            )
                            return True
                    except Exception as 异常:
                        self.置脚本状态(
                            f"英雄殿堂关闭后复核失败，继续等待新画面：{异常}"
                        )
                self.页面恢复失败 = True
                self.置脚本状态(
                    "英雄侧栏外侧安全收起后仍可见，禁止后续点击"
                )
                return False
            # rc183 实机 H183D：断线重载后传入的是载入过渡帧，X 判定在旧帧上，
            # 实际点击时游戏已进入夜世界主页，(708,108) 落在宝石栏 → 打开商店。
            # 点击前必须两张新帧在同一位置复现同一类 X，且不是夜世界。
            if not self._活动关闭点新帧复核(关闭点, 关闭说明):
                # 未发送任何输入：标记给调用方“继续观察”，不能当作关闭失败而停机。
                self._活动关闭点未复现 = True
                self.置脚本状态(
                    f"{关闭说明}右上角X未在两张新帧同一位置复现（或已是夜世界），"
                    "拒绝点击，重新识别"
                )
                return False
            # rc184：同坐标连续关闭节流保护，避免断线重连后活动弹窗反复点同一
            # 右上角 X（如 708,108）4–5 次落到下方宝石/资源栏误开商店。
            现在时间 = time.monotonic()
            关闭记录 = [
                项 for 项 in (getattr(self, "_活动弹窗关闭点击记录", None) or [])
                if 现在时间 - 项[0] <= 20.0
            ]
            同点次数 = sum(
                1 for _, 旧x, 旧y in 关闭记录
                if abs(旧x - 关闭点[0]) <= 16 and abs(旧y - 关闭点[1]) <= 16
            )
            if 同点次数 >= 3:
                self._活动关闭点未复现 = True
                self.置脚本状态(
                    f"{关闭说明}右上角X（{关闭点[0]},{关闭点[1]}）20秒内已点击{同点次数}次仍未消失，"
                    "停止重复点击以防误触底层资源/商店栏"
                )
                return False
            self.置脚本状态(
                f"检测到{关闭说明}，安全关闭右上角X：{关闭点[0]},{关闭点[1]}"
            )
            if not self.点击已确认安全按钮(
                关闭点[0], 关闭点[1], 延时=260
            ):
                self.页面恢复失败 = True
                self.置脚本状态("活动弹窗关闭输入未通过安全复核，禁止继续点击")
                return False
            关闭记录.append((time.monotonic(), 关闭点[0], 关闭点[1]))
            self._活动弹窗关闭点击记录 = 关闭记录
            清理缓存 = getattr(self.op, "清理截图缓存", None)
            if callable(清理缓存):
                清理缓存()
            return True
        except Exception as 异常:
            self.页面恢复失败 = True
            self.置脚本状态(f"活动弹窗关闭失败，禁止继续点击：{异常}")
            return False

    def 清理选择卡片弹窗(self, 屏幕图像=None) -> bool:
        """关闭已确认的选择卡片弹窗，并确认回到安全主页（主世界/夜世界）或断线恢复页。

        测试服的超级部队选择卡片会覆盖主世界 HUD，不能复用普通
        活动弹窗清理器：后者要求当前页已经是主世界。这里先由页面
        识别器确认“中央红色卡片 + 右上角白色 X”，只点击该 X，禁止
        点击卡片、购买、确认或任何宝石入口。
        """
        if bool(getattr(self, "_战斗中", False)):
            return False
        if getattr(self, "_内存保护已触发", False):
            return False
        try:
            if 屏幕图像 is None:
                try:
                    屏幕图像 = self.op.获取屏幕图像cv(
                        0, 0, 800, 600, 强制刷新=True
                    )
                except TypeError:
                    屏幕图像 = self.op.获取屏幕图像cv(0, 0, 800, 600)
            识别器 = self._获取点击页面识别器()
            页面结果 = 识别器.识别(屏幕图像, 战斗中=False)
            if getattr(页面结果, "页面", "") != "选择卡片弹窗":
                return False
            关闭点 = 识别器.定位选择卡片弹窗关闭按钮(屏幕图像)
            if 关闭点 is None:
                self.页面恢复失败 = True
                self.置脚本状态(
                    "已识别选择卡片弹窗但未确认安全关闭X，禁止继续点击"
                )
                return False
            self.置脚本状态(
                f"检测到选择卡片弹窗，安全关闭右上角X：{关闭点[0]},{关闭点[1]}；"
                "禁止点击卡片、商店和宝石"
            )
            if not self.点击已确认安全按钮(
                关闭点[0], 关闭点[1], 延时=260
            ):
                self.页面恢复失败 = True
                self.置脚本状态(
                    "选择卡片弹窗关闭输入未通过安全复核，禁止继续点击"
                )
                return False
            清理缓存 = getattr(self.op, "清理截图缓存", None)
            if callable(清理缓存):
                清理缓存()
            for _ in range(8):
                self.脚本延时(220)
                try:
                    try:
                        新画面 = self.op.获取屏幕图像cv(
                            0, 0, 800, 600, 强制刷新=True
                        )
                    except TypeError:
                        新画面 = self.op.获取屏幕图像cv(0, 0, 800, 600)
                    新结果 = 识别器.识别(新画面, 战斗中=False)
                    if getattr(新结果, "页面", "") == "断线弹窗":
                        # 关闭测试服卡片后可能先出现连接中断提示；卡片
                        # 已经安全关闭，此时交给登录流程的断线恢复器，
                        # 不再把断线页误判为“卡片关闭失败”。
                        self._点击识别截图 = None
                        self._点击识别截图时间 = 0.0
                        self.置脚本状态(
                            "选择卡片弹窗已关闭，但画面出现断线弹窗；"
                            "交给登录恢复流程处理"
                        )
                        return True
                    回到世界 = 是安全主页结果(
                        新结果,
                        主世界最低可信度=0.50,
                        夜世界最低可信度=0.70,
                    )
                    if 回到世界:
                        self._点击识别截图 = None
                        self._点击识别截图时间 = 0.0
                        self.置脚本状态(
                            f"选择卡片弹窗已安全关闭，已确认回到{回到世界}主页"
                        )
                        return True
                    if getattr(新结果, "页面", "") == "选择卡片弹窗":
                        continue
                except Exception as 异常:
                    self.置脚本状态(
                        f"选择卡片弹窗关闭后复核失败，继续等待新画面：{异常}"
                    )
            self.页面恢复失败 = True
            self.置脚本状态(
                "选择卡片弹窗关闭后未确认回到主世界或夜世界主页，禁止后续点击"
            )
            return False
        except Exception as 异常:
            self.页面恢复失败 = True
            self.置脚本状态(f"选择卡片弹窗清理失败，禁止继续点击：{异常}")
            return False

    @staticmethod
    def _规范宝箱领奖OCR文本(文本: str) -> str:
        """规范宝箱领奖页 OCR 字形（繁简统一、容错 續/績）。"""
        转换 = str.maketrans({
            "續": "续", "繼": "继", "績": "续",
            "寶": "宝", "購": "购", "買": "买",
            "禮": "礼", "萬": "万", "億": "亿",
        })
        return "".join(str(文本 or "").translate(转换).split()).lower()

    @classmethod
    def _校验宝箱领奖页OCR(
        cls,
        图像: np.ndarray,
        OCR结果,
        继续点: tuple[int, int],
    ) -> tuple[bool, str]:
        """校验宝箱领奖页 OCR：拒绝宝石/商店危险词，且确认底部居中存在“继续/繼續”。"""
        if not isinstance(图像, np.ndarray) or 图像.ndim < 2 or 图像.size == 0:
            return False, "无效图像"
        高, 宽 = 图像.shape[:2]
        项目 = [
            项 for 项 in (OCR结果 or [])
            if isinstance(项, (list, tuple)) and len(项) >= 2
        ]
        for 项 in 项目:
            规范文本 = cls._规范宝箱领奖OCR文本(项[1])
            for 危险词 in cls.宝箱领奖危险词:
                if _规范商店危险文本(危险词) in _规范商店危险文本(项[1]) or 危险词 in 规范文本:
                    return False, f"命中危险词:{危险词}"
            商店命中 = 匹配领奖页危险词(项[1])
            if 商店命中 is not None:
                return False, f"命中危险词:{商店命中}"

        for 项 in 项目:
            规范文本 = cls._规范宝箱领奖OCR文本(项[1])
            if not any(词 in 规范文本 for 词 in cls.宝箱领奖继续词):
                continue
            框 = cls._解析升级弹窗OCR框(项)
            if 框 is None:
                continue
            x1, y1, x2, y2 = 框
            中心x = (x1 + x2) / 2.0 * 800.0 / max(1, 宽)
            中心y = (y1 + y2) / 2.0 * 600.0 / max(1, 高)
            if (
                260.0 <= 中心x <= 540.0
                and 440.0 <= 中心y <= 575.0
                and abs(中心x - 继续点[0]) <= 80.0
                and abs(中心y - 继续点[1]) <= 45.0
            ):
                return True, f"OCR确认:{规范文本}"
        return False, "未确认底部居中继续文字"

    def 标记过渡画面保护(self, 原因: str = "", 时长秒: float = 2.0) -> None:
        """登记弹窗关闭、重连切屏、选墙拉近后的短过渡窗口（供宝石双帧防抖参考）。"""
        try:
            时长 = max(0.5, min(5.0, float(时长秒)))
        except (TypeError, ValueError):
            时长 = 2.0
        截止 = time.monotonic() + 时长
        旧截止 = float(getattr(self, "_过渡保护截止时间", 0.0) or 0.0)
        if 截止 >= 旧截止:
            self._过渡保护截止时间 = 截止
            self._过渡保护原因 = str(原因 or "")

    def _是否处于过渡保护窗口(self) -> tuple[bool, str]:
        截止 = float(getattr(self, "_过渡保护截止时间", 0.0) or 0.0)
        if 截止 > 0.0 and time.monotonic() < 截止:
            return True, str(getattr(self, "_过渡保护原因", "") or "过渡窗口")
        return False, ""

    def _存在中央宝石危险模板(self, 屏幕图像) -> tuple[bool, str]:
        """检测中央弹窗区域的宝石/商店危险模板，不触发输入或 ESC。"""
        if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.ndim < 3 or 屏幕图像.size == 0:
            return False, ""
        获取识图 = getattr(self, "获取模板识别器", None)
        if not callable(获取识图):
            return False, ""
        识图引擎 = 获取识图()
        if 识图引擎 is None or not callable(getattr(识图引擎, "_安全加载模板", None)):
            return False, ""
        高, 宽 = 屏幕图像.shape[:2]
        区域左, 区域上 = 180, 130
        区域右, 区域下 = min(宽, 620), min(高, 450)
        if 区域右 <= 区域左 or 区域下 <= 区域上:
            return False, ""
        危险区域 = 屏幕图像[区域上:区域下, 区域左:区域右]
        中央命中列表 = []
        for 模板 in ("宝石.bmp", "宝石1.bmp"):
            命中, 坐标 = self._多尺度匹配宝石图标(
                识图引擎,
                危险区域,
                模板,
                比例列表=(0.80, 1.00),
            )
            if 命中:
                中央命中列表.append((模板, (int(坐标[0]) + 区域左, int(坐标[1]) + 区域上)))
        for 模板 in ("宝石2.bmp", "宝石3.bmp"):
            命中, 坐标 = self._多尺度匹配宝石图标(
                识图引擎,
                危险区域,
                模板,
                比例列表=(1.00,),
            )
            if 命中:
                中央命中列表.append((模板, (int(坐标[0]) + 区域左, int(坐标[1]) + 区域上)))
        for _参考模板, 参考坐标 in 中央命中列表:
            同区域命中 = [
                项 for 项 in 中央命中列表
                if abs(项[1][0] - 参考坐标[0]) <= 28
                and abs(项[1][1] - 参考坐标[1]) <= 28
            ]
            if len(同区域命中) >= 2:
                return True, f"{'、'.join(项[0] for 项 in 同区域命中)}@{参考坐标[0]},{参考坐标[1]}"
        return False, ""

    def 清理宝箱领奖页(self, 屏幕图像=None) -> bool:
        """安全收起已确认的宝箱/魔法零食领奖全屏页。

        必须同时满足：
        1. 页面识别器确认页面为 ``宝箱领奖页`` 并定位到底部居中绿色按钮；
        2. 中央宝石模板零命中；
        3. OCR 未出现任何宝石/购买/商店等危险词，且底部居中按钮区确认存在“继续/繼續”文字；
        4. 单轮及累计连续点击严格受限于 ``宝箱领奖最多点击次数``（默认 3 次），点击后强制
           复核是否已安全退出领奖页。
        """
        if bool(getattr(self, "_战斗中", False)):
            return False
        if getattr(self, "_内存保护已触发", False):
            return False
        if getattr(self, "_正在清理宝箱领奖页", False):
            return False

        上限 = max(1, int(getattr(self, "宝箱领奖最多点击次数", 3) or 3))
        if int(getattr(self, "_宝箱领奖连续点击次数", 0) or 0) >= 上限:
            self.页面恢复失败 = True
            self.置脚本状态(
                f"宝箱领奖页安全点击已达上限（{上限}次），禁止继续盲点，保留当前画面"
            )
            return False

        self._正在清理宝箱领奖页 = True
        try:
            识别器 = self._获取点击页面识别器()
            首次用入参 = 屏幕图像 is not None
            while int(getattr(self, "_宝箱领奖连续点击次数", 0) or 0) < 上限:
                停止事件 = getattr(self, "停止事件", None)
                if 停止事件 is not None and 停止事件.is_set():
                    return False
                if 首次用入参:
                    当前图像 = 屏幕图像
                    首次用入参 = False
                else:
                    try:
                        当前图像 = self.op.获取屏幕图像cv(
                            0, 0, 800, 600, 强制刷新=True
                        )
                    except TypeError:
                        当前图像 = self.op.获取屏幕图像cv(0, 0, 800, 600)

                页面结果 = 识别器.识别(当前图像, 战斗中=False)
                当前页 = str(getattr(页面结果, "页面", "") or "")
                if 当前页 != "宝箱领奖页":
                    if int(getattr(self, "_宝箱领奖连续点击次数", 0) or 0) == 0:
                        return False
                    当前可信度 = float(getattr(页面结果, "可信度", 0.0) or 0.0)
                    if 当前页 in {"主世界主页", "夜世界主页"} and 当前可信度 >= 0.70:
                        self._最近点击页面结果 = 页面结果
                        self._宝箱领奖连续点击次数 = 0
                        self.页面恢复失败 = False
                        self.置脚本状态(f"宝箱领奖页已收起并确认回到{当前页}")
                        return True
                    self.页面恢复失败 = True
                    self.置脚本状态(f"宝箱领奖页点击继续后状态变为{当前页 or '未知'}，未确认主页")
                    return False

                继续点 = 识别器.定位宝箱领奖继续按钮(当前图像)
                if 继续点 is None:
                    self.页面恢复失败 = True
                    self.置脚本状态("已识别宝箱领奖页但未确认底部居中继续按钮，禁止盲点")
                    return False

                宝石命中, 命中说明 = self._存在中央宝石危险模板(当前图像)
                if 宝石命中:
                    self.页面恢复失败 = True
                    self._宝石保护已触发 = True
                    self.置脚本状态(
                        f"[安全拦截] 宝箱领奖页检测到中央宝石危险模板（{命中说明}），"
                        "禁止点击继续按钮"
                    )
                    return False

                try:
                    OCR返回 = self.获取OCR引擎()(当前图像)
                    OCR结果 = OCR返回[0] if isinstance(OCR返回, tuple) else OCR返回
                except Exception as 异常:
                    if self.是否内存异常(异常):
                        self.触发内存保护("宝箱领奖页OCR", 异常)
                    else:
                        self.页面恢复失败 = True
                        self.置脚本状态(f"宝箱领奖页OCR失败，拒绝盲点继续按钮：{异常}")
                    return False

                校验通过, 校验原因 = self._校验宝箱领奖页OCR(当前图像, OCR结果, 继续点)
                if not 校验通过:
                    self.页面恢复失败 = True
                    self.置脚本状态(
                        f"[安全拦截] 宝箱领奖页未通过OCR安全校验（{校验原因}），"
                        "禁止点击任何按钮"
                    )
                    return False

                停止事件 = getattr(self, "停止事件", None)
                if 停止事件 is not None and 停止事件.is_set():
                    return False

                当前次数 = int(getattr(self, "_宝箱领奖连续点击次数", 0) or 0) + 1
                self._宝箱领奖连续点击次数 = 当前次数
                self.置脚本状态(
                    f"检测到宝箱领奖页，OCR已确认繼續按钮，执行第{当前次数}/{上限}次安全点击："
                    f"{继续点[0]},{继续点[1]}"
                )
                if not self.点击已确认安全按钮(继续点[0], 继续点[1], 延时=450):
                    self.页面恢复失败 = True
                    self.置脚本状态("宝箱领奖页继续按钮输入未通过安全复核，禁止继续点击")
                    return False

                清理缓存 = getattr(self.op, "清理截图缓存", None)
                if callable(清理缓存):
                    清理缓存()
                self._点击识别截图 = None
                self._点击识别截图时间 = 0.0

                继续下一轮领奖 = False
                for 复核序号 in range(6):
                    停止事件 = getattr(self, "停止事件", None)
                    if 停止事件 is not None and 停止事件.is_set():
                        return False
                    self.脚本延时(250)
                    try:
                        try:
                            新画面 = self.op.获取屏幕图像cv(
                                0, 0, 800, 600, 强制刷新=True
                            )
                        except TypeError:
                            新画面 = self.op.获取屏幕图像cv(0, 0, 800, 600)
                        新结果 = 识别器.识别(新画面, 战斗中=False)
                        新页面 = str(getattr(新结果, "页面", "") or "")
                        新置信度 = float(getattr(新结果, "可信度", 0.0) or 0.0)
                        if 新页面 in {"主世界主页", "夜世界主页"} and 新置信度 >= 0.70:
                            self._最近点击页面结果 = 新结果
                            self._宝箱领奖连续点击次数 = 0
                            self.页面恢复失败 = False
                            self.置脚本状态(
                                f"宝箱领奖页已安全点击继续，已确认回到{新页面}"
                            )
                            return True
                        if 新页面 in {
                            "断线弹窗", "选择卡片弹窗", "升级详情弹窗",
                            "圣水车弹窗", "活动弹窗", "部落竞赛面板", "部落竞赛任务详情",
                            "战斗星级奖励", "多按钮弹窗",
                        }:
                            self._最近点击页面结果 = 新结果
                            self._宝箱领奖连续点击次数 = 0
                            self.置脚本状态(
                                f"宝箱领奖页已安全点击继续，后续界面为{新页面}"
                            )
                            return True
                        if 新页面 == "宝箱领奖页" and 复核序号 >= 2:
                            继续下一轮领奖 = True
                            break
                    except Exception as 异常:
                        self.置脚本状态(f"宝箱领奖页点击后复核异常：{异常}")
                if 继续下一轮领奖:
                    continue
                self.页面恢复失败 = True
                self.置脚本状态("宝箱领奖页点击继续后未确认回到主页，禁止继续点击")
                return False

            self.页面恢复失败 = True
            self.置脚本状态(
                f"宝箱领奖页安全点击已达上限（{上限}次），停止继续点击，保留当前画面"
            )
            return False
        except Exception as 异常:
            if self.是否内存异常(异常):
                self.触发内存保护("清理宝箱领奖页", 异常)
            else:
                self.页面恢复失败 = True
                self.置脚本状态(f"宝箱领奖页安全清理异常，禁止继续点击：{异常}")
            return False
        finally:
            self._正在清理宝箱领奖页 = False

    @classmethod
    def _解析零食提示弹窗OCR(cls, 屏幕图像, OCR结果) -> dict[str, Any]:
        """解析新版 2★/5★ 零食包与登录 24h 自动生效提示弹窗 OCR。

        硬安全红线：
        - 命中任何宝石/购买/礼包/通行证/免费等 A2 危险词时，一律拦截拒绝点击；
        - 严禁点击「确定/確定/OK/使用/立即使用/确认使用/激活/兑换/领取并使用/出售/丢弃」等确认或消耗动作按钮；
        - 仅允许返回右上角关闭 X 或底部整词匹配的「取消/关闭」安全关闭坐标。
        """
        from 任务流程.建筑升级.升级安全识别 import 匹配商店付费危险词, _规范文本

        高, 宽 = (600, 800)
        if isinstance(屏幕图像, np.ndarray) and 屏幕图像.ndim >= 2 and 屏幕图像.size:
            高, 宽 = 屏幕图像.shape[:2]
        项目 = [
            项 for 项 in (OCR结果 or [])
            if isinstance(项, (list, tuple)) and len(项) >= 2
        ]
        if not 项目:
            return {"命中": False, "可安全关闭": False, "原因": "OCR为空", "关闭点": None}

        规范文本列表 = [_规范文本(项[1]) for 项 in 项目]
        合并文本 = "".join(规范文本列表)
        识别词 = tuple(_规范文本(词) for 词 in (getattr(cls, "零食弹窗识别词", ()) or ()) if _规范文本(词))
        if not any(词 in 合并文本 for 词 in 识别词):
            return {"命中": False, "可安全关闭": False, "原因": "未命中零食弹窗特征词", "关闭点": None}

        # rc184：夜世界/主世界「战斗星级奖励」弹窗可能包含「胜利之星奖励」或
        # 背景右下角「商店」按钮。若画面仅含星级奖励文案而不含任何明确零食关键词，
        # 不应按零食弹窗拦截，交由星级奖励专用安全流程处理（绝不削弱真实零食弹窗的硬危险词防线）。
        明确零食词 = (
            "零食", "糕点", "糕點", "切片", "自动生效", "自動生效",
            "battlebake", "clancastlecake", "magicsnack",
        )
        if (
            not any(_规范文本(词) in 合并文本 for 词 in 明确零食词)
            and any(_规范文本(词) in 合并文本 for 词 in ("战斗星级奖励", "戰鬥星級獎勵", "星级奖励", "星級獎勵"))
        ):
            return {
                "命中": False,
                "可安全关闭": False,
                "原因": "属于战斗星级奖励弹窗，非零食提示弹窗",
                "关闭点": None,
            }

        硬危险词 = (
            "宝石", "寶石", "购买", "購買", "礼包", "禮包", "特惠",
            "通行证", "通行證", "月卡", "充值", "儲值", "商店",
            "免费", "免費", "加速", "补足", "補足", "重置",
        )
        for 文本 in 规范文本列表:
            if not 文本:
                continue
            for 词 in 硬危险词:
                规范词 = _规范文本(词)
                if 规范词 and 规范词 in 文本:
                    return {
                        "命中": True,
                        "可安全关闭": False,
                        "原因": f"命中硬危险词:{词}",
                        "关闭点": None,
                    }
            商店词 = 匹配商店付费危险词(文本)
            if 商店词:
                return {
                    "命中": True,
                    "可安全关闭": False,
                    "原因": f"命中商店付费危险词:{商店词}",
                    "关闭点": None,
                }

        禁点词 = tuple(_规范文本(词) for 词 in (getattr(cls, "零食弹窗禁点动作词", ()) or ()) if _规范文本(词))
        安全词集合 = {
            _规范文本(词)
            for 词 in (getattr(cls, "零食弹窗安全关闭词", ()) or ())
            if _规范文本(词)
        }
        # 无论外部配置如何，硬编码兜底严禁把确认/消耗词当作安全关闭按钮
        禁止安全词 = {
            "确定", "確定", "ok", "确认", "確認", "继续", "繼續", "好的", "知道了",
            "continue", "use", "activate", "redeem",
        }
        安全词集合 -= 禁止安全词

        def _取中心(项) -> tuple[int, int] | None:
            try:
                框 = 项[0]
                xs = [float(点[0]) for 点 in 框]
                ys = [float(点[1]) for 点 in 框]
                if not xs or not ys:
                    return None
                return round((min(xs) + max(xs)) / 2.0), round((min(ys) + max(ys)) / 2.0)
            except (TypeError, ValueError, IndexError):
                return None

        禁点坐标列表 = []
        关闭X候选 = []
        安全按钮候选 = []
        for 项, 文本 in zip(项目, 规范文本列表):
            if not 文本:
                continue
            中心 = _取中心(项)
            if 中心 is None:
                continue
            x, y = 中心
            if 文本 in 禁止安全词 or any(词 in 文本 for 词 in 禁点词):
                禁点坐标列表.append((x, y, 文本))
                continue
            if 文本 in {"x", "×", "✕", "✖", "关闭", "關閉"} and x >= 宽 * 0.60 and y <= 高 * 0.42:
                关闭X候选.append((x, y))
                continue
            # 严格整词匹配取消/关闭，杜绝子串误命中
            if 文本 in 安全词集合 and y >= 高 * 0.48:
                安全按钮候选.append((x, y, 文本))

        def _远离禁点(x: int, y: int) -> bool:
            return all(abs(x - 禁x) > 35 or abs(y - 禁y) > 25 for 禁x, 禁y, _ in 禁点坐标列表)

        for x, y in 关闭X候选:
            if _远离禁点(x, y):
                return {"命中": True, "可安全关闭": True, "原因": "右上关闭X", "关闭点": (x, y)}
        for x, y, 文本 in 安全按钮候选:
            if _远离禁点(x, y):
                return {"命中": True, "可安全关闭": True, "原因": f"安全关闭按钮:{文本}", "关闭点": (x, y)}

        原因 = "仅检测到确认/消耗动作按钮，无安全取消或关闭X" if 禁点坐标列表 else "未定位到明确取消或关闭X按钮"
        return {"命中": True, "可安全关闭": False, "原因": 原因, "关闭点": None}

    def 清理零食提示弹窗(self, 屏幕图像=None) -> bool:
        """安全关闭新版 2★/5★ 零食包弹窗或登录 24h 魔法零食自动生效提示。

        严格四重安全门：
        1. 重入保护 + 单轮最多尝试 2 次；
        2. 中央宝石模板零命中；
        3. OCR 排除 A2 危险词及「使用/立即使用/激活/兑换/出售」等消耗动作；
        4. 仅点击已定位的右上角 X 或底部「确定/继续/知道了/好的」，点击后复核弹窗消失。
        """
        if getattr(self, "_正在清理零食提示弹窗", False):
            return False
        上限 = int(getattr(self, "零食弹窗最大安全关闭次数", 2) or 2)
        已尝试 = int(getattr(self, "_零食提示弹窗安全关闭次数", 0) or 0)
        if 已尝试 >= 上限:
            self.置脚本状态(f"零食提示弹窗安全关闭已达上限（{上限}次），保留当前画面")
            return False
        self._正在清理零食提示弹窗 = True
        try:
            当前图像 = 屏幕图像
            if 当前图像 is None:
                op = getattr(self, "op", None)
                获取图 = getattr(op, "获取屏幕图像cv", None)
                if callable(获取图):
                    try:
                        当前图像 = 获取图(0, 0, 800, 600, 强制刷新=True)
                    except TypeError:
                        当前图像 = 获取图(0, 0, 800, 600)
            if not isinstance(当前图像, np.ndarray) or 当前图像.ndim < 2 or not 当前图像.size:
                return False

            # 战斗星级奖励弹窗交由专用安全确认流程处理，不在此处误拦截。
            获取识别器 = getattr(self, "_获取点击页面识别器", None)
            if callable(获取识别器):
                try:
                    页面结果 = 获取识别器().识别(当前图像, 战斗中=False)
                    if getattr(页面结果, "页面", "") == "战斗星级奖励":
                        return False
                except Exception:
                    pass

            检查宝石 = getattr(self, "_匹配中央宝石危险模板", None)
            if callable(检查宝石):
                命中说明 = 检查宝石(当前图像)
                if 命中说明:
                    self.置脚本状态(f"[安全拦截] 零食提示弹窗检测到中央宝石危险模板（{命中说明}），禁止点击")
                    return False

            OCR引擎 = self.获取OCR引擎()
            OCR返回 = OCR引擎(当前图像)
            OCR结果 = OCR返回[0] if isinstance(OCR返回, tuple) else OCR返回
            解析 = self._解析零食提示弹窗OCR(当前图像, OCR结果)
            if not 解析.get("命中"):
                return False
            if not 解析.get("可安全关闭") or 解析.get("关闭点") is None:
                self.置脚本状态(
                    f"[安全拦截] 零食提示弹窗拒绝点击（{解析.get('原因', '未知原因')}），保留现场"
                )
                return False

            关闭x, 关闭y = 解析["关闭点"]
            self._零食提示弹窗安全关闭次数 = 已尝试 + 1
            self.置脚本状态(
                f"检测到零食提示弹窗，执行第{self._零食提示弹窗安全关闭次数}/{上限}次安全关闭"
                f"（{解析.get('原因')} @ {关闭x},{关闭y}）"
            )
            点击安全 = getattr(self, "点击已确认安全按钮", None)
            if callable(点击安全):
                点击结果 = 点击安全(int(关闭x), int(关闭y), 延时=500)
            else:
                点击结果 = self.点击(int(关闭x), int(关闭y), 延时=500, 是否精确点击=True)
            if 点击结果 is False:
                self.置脚本状态("零食提示弹窗安全关闭点击被安全层拒绝，保留现场")
                return False

            # 点击后用新帧复核弹窗已消失
            op = getattr(self, "op", None)
            获取图 = getattr(op, "获取屏幕图像cv", None)
            if callable(获取图):
                try:
                    复核图像 = 获取图(0, 0, 800, 600, 强制刷新=True)
                except TypeError:
                    复核图像 = 获取图(0, 0, 800, 600)
                if isinstance(复核图像, np.ndarray) and 复核图像.size:
                    复核返回 = OCR引擎(复核图像)
                    复核结果 = 复核返回[0] if isinstance(复核返回, tuple) else 复核返回
                    复核解析 = self._解析零食提示弹窗OCR(复核图像, 复核结果)
                    if not 复核解析.get("命中"):
                        self._零食提示弹窗安全关闭次数 = 0
                        self.置脚本状态("零食提示弹窗已安全关闭并复核消失")
                        return True
                    self.置脚本状态("零食提示弹窗关闭后仍未消失，停止连点")
                    return False
            self._零食提示弹窗安全关闭次数 = 0
            return True
        except Exception as 异常:
            if self.是否内存异常(异常):
                self.触发内存保护("清理零食提示弹窗", 异常)
            self.置脚本状态(f"零食提示弹窗安全清理异常，禁止继续点击：{异常}")
            return False
        finally:
            self._正在清理零食提示弹窗 = False

    def 清理敲宝箱页(self, 屏幕图像=None) -> bool:
        """在确认处于敲宝箱页时安全调用奖励宝箱开箱流程（带重入锁与次数上限）。"""
        if bool(getattr(self, "_战斗中", False)):
            return False
        if getattr(self, "_内存保护已触发", False):
            return False
        if getattr(self, "_宝石保护已触发", False):
            return False
        if getattr(self, "_正在开启奖励宝箱", False):
            return False
        停止事件 = getattr(self, "停止事件", None)
        if (
            停止事件 is not None
            and callable(getattr(停止事件, "is_set", None))
            and 停止事件.is_set()
        ):
            return False

        上限 = max(1, int(getattr(self, "敲宝箱最多尝试次数", 3) or 3))
        if int(getattr(self, "_敲宝箱连续尝试次数", 0) or 0) >= 上限:
            self.页面恢复失败 = True
            self.置脚本状态(
                f"敲宝箱页安全处理已达上限（{上限}次），禁止继续点击，保留当前画面"
            )
            return False

        from 任务流程.主世界打鱼 import 奖励宝箱

        当前图像 = 屏幕图像
        if 当前图像 is None:
            取图 = getattr(getattr(self, "op", None), "获取屏幕图像cv", None)
            if not callable(取图):
                return False
            try:
                try:
                    当前图像 = 取图(0, 0, 800, 600, 强制刷新=True)
                except TypeError:
                    当前图像 = 取图(0, 0, 800, 600)
            except Exception as 异常:
                if self.是否内存异常(异常):
                    self.触发内存保护("清理敲宝箱页截图", 异常)
                else:
                    self.置脚本状态(f"敲宝箱页截图失败，禁止盲点：{异常}")
                return False
        if 奖励宝箱.识别宝箱页(当前图像) is None:
            return False

        self._敲宝箱连续尝试次数 = int(getattr(self, "_敲宝箱连续尝试次数", 0) or 0) + 1
        try:
            已开箱 = bool(奖励宝箱.开启奖励宝箱(self))
        except Exception as 异常:
            if self.是否内存异常(异常):
                self.触发内存保护("清理敲宝箱页", 异常)
            else:
                self.页面恢复失败 = True
                self.置脚本状态(f"敲宝箱页安全清理异常，禁止继续点击：{异常}")
            return False
        finally:
            self._点击识别截图 = None
            self._点击识别截图时间 = 0.0
            self._最近点击页面结果 = None

        if (
            停止事件 is not None
            and callable(getattr(停止事件, "is_set", None))
            and 停止事件.is_set()
        ):
            return False
        if 已开箱:
            self._敲宝箱连续尝试次数 = 0
            self.页面恢复失败 = False
            self.置脚本状态("敲宝箱页已安全开启并回到主世界")
            return True
        self.页面恢复失败 = True
        self.置脚本状态("敲宝箱页未能完成安全开箱或未确认回到主页，禁止继续点击")
        return False

    def 关闭军队配置页(self, 屏幕图像=None) -> bool:
        """关闭已确认的军队配置页，并连续确认已经回到主世界。

        军队配置页本身没有主世界主页锚点，但右上角的红色 ``X`` 与
        活动弹窗相同。不能直接复用 ``清理主世界活动弹窗``，因为它会
        先要求页面已经是主世界主页，导致启动时手动打开军队页时永远
        安全停住。调用方必须先通过军队配置页攻击按钮和中央面板确认；
        本方法只允许点击已确认的右上角 X，绝不发送 ESC/BACK，也不触
        碰底部攻击、强化、商店或宝石按钮。
        """
        if bool(getattr(self, "_战斗中", False)):
            return False
        try:
            if 屏幕图像 is None:
                try:
                    屏幕图像 = self.op.获取屏幕图像cv(
                        0, 0, 800, 600, 强制刷新=True
                    )
                except TypeError:
                    屏幕图像 = self.op.获取屏幕图像cv(0, 0, 800, 600)

            # 由进攻入口的同一套视觉规则确认中央军队面板与右下攻击
            # 按钮，防止把普通页面右上角的红色控件当成关闭目标。
            from 任务流程.主世界打鱼.打开进攻页面 import 打开进攻页面任务
            检测器 = 打开进攻页面任务.__new__(打开进攻页面任务)
            if 检测器._检测攻击按钮(屏幕图像) is None:
                return False
            关闭点 = self._检测主世界活动弹窗关闭点(屏幕图像)
            if 关闭点 is None:
                return False
            self.置脚本状态(
                f"已确认军队配置页，安全点击右上角关闭X：{关闭点[0]},{关闭点[1]}"
            )
            if not self.点击已确认安全按钮(
                关闭点[0], 关闭点[1], 延时=320
            ):
                self.页面恢复失败 = True
                self.置脚本状态("军队配置页关闭输入未通过安全复核，禁止继续点击")
                return False
            清理缓存 = getattr(self.op, "清理截图缓存", None)
            if callable(清理缓存):
                清理缓存()

            # 关闭后只接受连续的主世界主页证据；过渡帧、未知页和夜世界
            # 均不能算关闭成功，也不再发送第二个盲点。
            for _ in range(6):
                try:
                    新画面 = self.op.获取屏幕图像cv(
                        0, 0, 800, 600, 强制刷新=True
                    )
                except TypeError:
                    新画面 = self.op.获取屏幕图像cv(0, 0, 800, 600)
                结果 = self._获取点击页面识别器().识别(
                    新画面,
                    战斗中=False,
                )
                if (
                    getattr(结果, "页面", "") == "主世界主页"
                    and getattr(结果, "世界", "") == "主世界"
                    and float(getattr(结果, "可信度", 0.0) or 0.0) >= 0.50
                ):
                    self.置脚本状态(
                        f"军队配置页已关闭，连续确认回到主世界（{结果.摘要()}）"
                    )
                    return True
                self.脚本延时(250)
            self.页面恢复失败 = True
            self.置脚本状态("军队配置页已点击关闭但未确认回到主世界，禁止继续点击")
            return False
        except Exception as 异常:
            self.页面恢复失败 = True
            self.置脚本状态(f"军队配置页安全关闭失败，禁止继续点击：{异常}")
            return False

    @staticmethod
    def _OCR确认升级详情页(OCR结果) -> bool:
        """确认升级详情页标题，兼容升级中和待确认两种文案。

        国际服测试版本的升级中面板常显示“正在将…升至84级”，而不是
        “正在进行升级”。这两类页面都只允许关闭右上角 X，绝不能把底部
        的“立即完成”或宝石数量当成恢复按钮。把文字判断独立出来，便于
        用固定 OCR 回归样本覆盖简体、繁体和进行中页面。
        """
        OCR文本 = "".join(
            str(项[1]) for 项 in OCR结果 or []
            if isinstance(项, (list, tuple)) and len(项) > 1
        ).replace(" ", "").replace("\n", "")
        if not OCR文本:
            return False
        有升级中标题 = any(标题 in OCR文本 for 标题 in (
            "正在进行升级", "正在進行升級", "正在进行升級", "正在進行升级",
            "正在将", "正在將",
        ))
        # “正在将…升至…级”是当前实机测试服的升级中标题；标题中同时
        # 出现“立即完成/剩余时间”时，即使英雄名称 OCR 有误也仍可安全
        # 认定为升级详情页，因为后续只会点击几何确认过的右上角 X。
        有升级中结构 = (
            "升至" in OCR文本
            and any(词 in OCR文本 for 词 in ("立即完成", "剩余时间", "剩餘時間", "级", "級"))
        )
        有升级确认标题 = (
            "升至" in OCR文本
            and ("?" in OCR文本 or "？" in OCR文本)
        )
        return 有升级中标题 or 有升级中结构 or 有升级确认标题

    @staticmethod
    def _OCR确认主世界活动弹窗(OCR结果) -> bool:
        """确认覆盖主世界 HUD 的活动面板，避免误当成升级详情。

        活动面板与升级详情共用灰色标题栏和红色右上角 X。活动页还会
        同时出现“活动/活動”标题以及活动剩余时间或部落竞赛文案；只把
        这些 OCR 组合当作活动证据。单独出现“剩余时间”不能授权输入，
        因为升级面板也会显示该文案。
        """
        文本 = "".join(
            str(项[1])
            for 项 in OCR结果 or []
            if isinstance(项, (list, tuple)) and len(项) > 1
        ).replace(" ", "").replace("\n", "")
        if not 文本:
            return False
        有活动标题 = any(词 in 文本 for 词 in 任务上下文.活动弹窗标题词)
        有活动内容 = any(词 in 文本 for 词 in 任务上下文.活动弹窗内容词)
        return 有活动标题 and 有活动内容

    @staticmethod
    def _点在框内(点, 框, 截图尺寸=None) -> bool:
        """判断 800×600 逻辑坐标的点是否落在截图坐标系的框内。"""
        try:
            x, y = float(点[0]), float(点[1])
            if 截图尺寸 is not None:
                高, 宽 = 截图尺寸[:2]
                x *= float(宽) / 800.0
                y *= float(高) / 600.0
            左, 上, 右, 下 = 框
            return 左 <= x <= 右 and 上 <= y <= 下
        except (TypeError, ValueError, IndexError):
            return False

    def _建造菜单展开放行当前点击(self, 屏幕图像=None) -> bool:
        """建造菜单展开（已两帧确认）时仅放行右上角关闭 X，其余坐标一律阻断。"""
        try:
            if 屏幕图像 is None:
                屏幕图像 = getattr(self, "_点击识别截图", None)
            if 屏幕图像 is None:
                屏幕图像 = self._获取点击识别截图(强制=False)
            关闭框 = self._获取点击页面识别器().定位建造菜单关闭按钮(屏幕图像)
            鼠标 = getattr(self, "鼠标", None)
            待点 = (getattr(鼠标, "_x", None), getattr(鼠标, "_y", None))
        except Exception as 异常:
            self.置脚本状态(f"建造菜单关闭X复核异常，拒绝点击：{异常}")
            return False
        if 关闭框 is None or None in 待点:
            self.置脚本状态("建造菜单关闭X未能在同帧确认，拒绝点击")
            return False
        尺寸 = getattr(屏幕图像, "shape", None)
        if self._点在框内(待点, 关闭框, 尺寸):
            return True
        self.置脚本状态(
            f"建造菜单展开仅允许点击右上角关闭X，拒绝点击({待点[0]},{待点[1]})"
        )
        return False

    def _圣水车弹窗放行当前点击(self, 屏幕图像=None) -> bool:
        """圣水车弹窗只放行“收集”按钮与右上角关闭 X，其它一律拒绝。

        待发送坐标取自鼠标控制器（``移动到`` 已先于 ``左键点击`` 执行）；
        按钮框由页面识别器在同一帧重新定位。顶部行内的绿色按钮、
        商店/宝石或面板外任何位置都不放行。无法确认时同样拒绝。
        """
        try:
            if 屏幕图像 is None:
                屏幕图像 = getattr(self, "_点击识别截图", None)
            if 屏幕图像 is None:
                屏幕图像 = self._获取点击识别截图(强制=False)
            按钮 = self._获取点击页面识别器().定位圣水车弹窗按钮(屏幕图像)
            鼠标 = getattr(self, "鼠标", None)
            待点 = (getattr(鼠标, "_x", None), getattr(鼠标, "_y", None))
        except Exception as 异常:
            self.置脚本状态(f"圣水车弹窗按钮复核异常，拒绝点击：{异常}")
            return False
        if not 按钮 or None in 待点:
            self.置脚本状态("圣水车弹窗按钮未能在同帧确认，拒绝点击")
            return False
        尺寸 = getattr(屏幕图像, "shape", None)
        for 名称 in ("收集", "关闭"):
            框 = 按钮.get(名称)
            if 框 is not None and self._点在框内(待点, 框, 尺寸):
                return True
        self.置脚本状态(
            f"圣水车弹窗只允许点击收集按钮或关闭X，拒绝点击({待点[0]},{待点[1]})"
        )
        return False

    def 关闭圣水车弹窗(self, 屏幕图像=None) -> bool:
        """只点击圣水车弹窗右上角 X，并确认回到夜世界主页。

        不点击“收集”或任何其它按钮；未识别到圣水车弹窗时返回 False
        且不发送输入。
        """
        if bool(getattr(self, "_战斗中", False)):
            return False
        try:
            if 屏幕图像 is None:
                try:
                    屏幕图像 = self.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
                except TypeError:
                    屏幕图像 = self.op.获取屏幕图像cv(0, 0, 800, 600)
            按钮 = self._获取点击页面识别器().定位圣水车弹窗按钮(屏幕图像)
        except Exception as 异常:
            self.置脚本状态(f"圣水车弹窗关闭预检失败，未发送输入：{异常}")
            return False
        if not 按钮 or 按钮.get("关闭") is None:
            return False
        左, 上, 右, 下 = 按钮["关闭"]
        高, 宽 = 屏幕图像.shape[:2]
        x = int(round((左 + 右) / 2 * 800.0 / 宽))
        y = int(round((上 + 下) / 2 * 600.0 / 高))
        self.置脚本状态(f"安全点击圣水车弹窗右上角关闭X：{x},{y}")
        if not self.点击已确认安全按钮(x, y, 延时=300):
            self.置脚本状态("圣水车弹窗关闭点击被拒绝")
            return False
        self._最近点击页面结果 = None
        self._点击识别截图 = None
        self._点击识别截图时间 = 0.0
        for _ in range(4):
            self.脚本延时(300)
            try:
                try:
                    新画面 = self.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
                except TypeError:
                    新画面 = self.op.获取屏幕图像cv(0, 0, 800, 600)
                结果 = self._获取点击页面识别器().识别(新画面, 战斗中=False)
            except Exception:
                continue
            if getattr(结果, "页面", "") == "夜世界主页":
                self.置脚本状态("圣水车弹窗已关闭，已确认回到夜世界主页")
                return True
        self.置脚本状态("圣水车弹窗已点击关闭，但未确认夜世界主页", 级别="警告")
        return False

    def 关闭更换部队弹窗(self, 最多尝试: int = 2) -> bool:
        """收起夜世界战斗中误开的“更換部隊”换兵弹层并确认回到战斗页。

        只在新截图明确识别为“更换部队弹窗”时点击弹层外的来源兵卡
        卡面（选中兵种并收起弹层）；不点弹层里的兵卡（会换兵），不点
        绿色换兵箭头，不发送 ESC。返回 True 表示已用新截图确认回到
        “战斗中”；未识别到弹层时不发送任何输入并返回 False。
        """
        def 抓帧():
            try:
                return self.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
            except TypeError:
                return self.op.获取屏幕图像cv(0, 0, 800, 600)

        try:
            识别器 = self._获取点击页面识别器()
        except Exception as 异常:
            self.置脚本状态(f"换兵弹层关闭预检失败，未发送输入：{异常}")
            return False
        for 次数 in range(1, max(1, int(最多尝试)) + 1):
            if getattr(self, "停止事件", None) is not None and self.停止事件.is_set():
                return False
            try:
                画面 = 抓帧()
                结果 = 识别器.识别(画面, 战斗中=True)
                关闭点 = 识别器.定位更换部队弹窗关闭点(画面)
            except Exception as 异常:
                self.置脚本状态(f"换兵弹层关闭预检失败，未发送输入：{异常}")
                return False
            页面 = str(getattr(结果, "页面", "") or "")
            if 页面 != "更换部队弹窗" or 关闭点 is None:
                if 次数 == 1:
                    return False
                # 已点过一次且新截图不再是换兵弹层：弹层已收起，页面
                # 是否可下兵由调用方继续用自己的战斗页确认决定。
                self.置脚本状态(
                    f"更换部队弹窗已收起（当前={页面 or '未知'}），交给调用方复核战斗页"
                )
                return True
            x, y = 关闭点
            self.置脚本状态(
                f"新截图确认更换部队弹窗（第{次数}次），点击弹层外来源兵卡收起：{x},{y}"
            )
            if not self.点击已确认安全按钮(x, y, 延时=400):
                self.置脚本状态("更换部队弹窗收起点击被拒绝，保留当前画面")
                return False
            self._最近点击页面结果 = None
            self._点击识别截图 = None
            self._点击识别截图时间 = 0.0
            for _ in range(3):
                self.脚本延时(250)
                try:
                    复核 = 识别器.识别(抓帧(), 战斗中=True)
                except Exception:
                    continue
                复核页面 = str(getattr(复核, "页面", "") or "")
                if 复核页面 == "战斗中":
                    self.置脚本状态("更换部队弹窗已收起，新截图确认回到战斗页")
                    return True
                if 复核页面 == "更换部队弹窗":
                    break
                if 复核页面 not in {"战斗过渡", "未知"}:
                    self.置脚本状态(
                        f"更换部队弹窗已收起，当前页面为{复核页面}，交给调用方处理"
                    )
                    return True
        self.置脚本状态("更换部队弹窗未能确认收起，停止继续点击", 级别="警告")
        return False

    def 关闭升级详情弹窗(self, 屏幕图像=None) -> bool:
        """安全关闭升级详情弹窗；绝不点击宝石或立即完成。

        返回 True 只表示已经点过关闭按钮并重新确认主世界主页。没有
        检测到该弹窗时返回 False 且不改变页面状态；检测到但关闭后无法
        确认主页时设置 ``页面恢复失败``，调用方必须停止后续输入。
        """
        if bool(getattr(self, "_战斗中", False)):
            return False
        try:
            if 屏幕图像 is None:
                try:
                    屏幕图像 = self.op.获取屏幕图像cv(
                        0, 0, 800, 600, 强制刷新=True
                    )
                except TypeError:
                    屏幕图像 = self.op.获取屏幕图像cv(0, 0, 800, 600)
            关闭点 = self._检测升级详情弹窗关闭点(屏幕图像)
            # 英雄详情与普通建筑详情共用右上角 X，但英雄页必须由英雄任务
            # 的专用收尾逻辑关闭；否则在选择英雄后会被这里提前关闭。
            if self._当前画面是英雄升级详情(屏幕图像):
                self.置脚本状态(
                    "当前为英雄升级详情，保留页面交给英雄任务；"
                    "通用升级护栏不关闭"
                )
                return False
        except Exception as 异常:
            self.置脚本状态(f"升级详情弹窗预检失败，未发送输入：{异常}")
            self.页面恢复失败 = True
            return False

        if 关闭点 is None:
            return False

        def 有升级详情标题(图像) -> bool:
            try:
                OCR结果, _ = self.获取OCR引擎()(图像)
            except Exception as 异常:
                self.置脚本状态(f"升级详情标题复核失败，未发送关闭点击：{异常}")
                return False
            if self._OCR确认升级详情页(OCR结果):
                return True

            # 部分资源/英雄辅助面板标题只有“6级炼金术士”等名称，不含
            # “正在升级/升至”。只有同一帧仍有严格几何确认的中央详情窗红 X，
            # 且页级识别以高置信度判为升级详情时，才允许执行关闭 X。
            # 这只关闭详情窗，不会触碰底部升级、宝石或资源转换按钮。
            try:
                try:
                    页面结果 = self._获取点击页面识别器().识别(
                        图像,
                        战斗中=False,
                    )
                except TypeError:
                    页面结果 = self._获取点击页面识别器().识别(图像)
            except Exception:
                return False
            if (
                getattr(页面结果, "页面", "") == "升级详情弹窗"
                and getattr(页面结果, "世界", "") in {"未知", "主世界"}
                and float(getattr(页面结果, "可信度", 0.0) or 0.0) >= 0.90
            ):
                self.置脚本状态(
                    "OCR未识别标准升级标题，但同帧几何关闭X和高置信度详情页识别一致；"
                    "只允许关闭X"
                )
                return True
            return False

        # 几何红色 X 只能作为候选，不能单独授权点击：主世界活动/奖励
        # 弹窗也可能有相似的灰色标题栏。确认页只允许点右上角 X 取消，
        # 绝不点击底部绿色确认/宝石按钮。
        if not 有升级详情标题(屏幕图像):
            return False

        self.置脚本状态(
            f"检测到升级详情弹窗，安全点击右上角关闭{关闭点[0]},{关闭点[1]}；"
            "禁止点击立即完成、宝石和商店"
        )
        if not self.点击已确认安全按钮(关闭点[0], 关闭点[1], 延时=220):
            self.页面恢复失败 = True
            self.置脚本状态("升级详情弹窗关闭按钮输入失败，禁止继续点击")
            return False

        # 清掉弹窗之前的页面缓存，强制用新帧确认，不把未知/旧画面
        # 当成主页继续打开进攻页。
        self._点击识别截图 = None
        self._点击识别截图时间 = 0.0
        截止时间 = time.monotonic() + 2.5
        while time.monotonic() < 截止时间:
            try:
                try:
                    新画面 = self.op.获取屏幕图像cv(
                        0, 0, 800, 600, 强制刷新=True
                    )
                except TypeError:
                    新画面 = self.op.获取屏幕图像cv(0, 0, 800, 600)
                # 确认页的 X 可能只关闭一层，随后露出“正在进行升级”
                # 面板。每一层都必须重新拿到升级标题证据，再只点右上角
                # X；不能看到背景主页特征就提前返回。
                剩余关闭点 = self._检测升级详情弹窗关闭点(新画面)
                if 剩余关闭点 is not None and 有升级详情标题(新画面):
                    if not self.点击已确认安全按钮(
                        剩余关闭点[0], 剩余关闭点[1], 延时=220
                    ):
                        self.页面恢复失败 = True
                        self.置脚本状态("升级详情第二层关闭输入失败，禁止继续点击")
                        return False
                    self.置脚本状态(
                        f"检测到升级详情仍有一层面板，继续安全关闭X："
                        f"{剩余关闭点[0]},{剩余关闭点[1]}"
                    )
                    self._点击识别截图 = None
                    self._点击识别截图时间 = 0.0
                    continue
                # 几何候选但没有升级标题时，可能只是主世界活动/奖励
                # X；它不能阻止已经确认的主世界返回结果，也不能被本
                # 方法点击。
                if 剩余关闭点 is not None:
                    剩余关闭点 = None
                结果 = self._获取点击页面识别器().识别(
                    新画面,
                    战斗中=False,
                )
                self._最近点击页面结果 = 结果
                if 结果.页面 == "主世界主页" and 剩余关闭点 is None:
                    self.页面恢复失败 = False
                    self.置脚本状态(
                        f"升级详情弹窗已关闭，已确认回到主世界主页（{结果.摘要()}）"
                    )
                    return True
            except Exception as 异常:
                self.置脚本状态(f"升级详情弹窗关闭后的主页复核失败：{异常}")
            self.脚本延时(180)

        self.页面恢复失败 = True
        self.置脚本状态(
            "升级详情弹窗已尝试关闭，但未确认主世界主页；"
            "保留当前画面并禁止后续点击"
        )
        return False

    def 关闭意外英雄升级详情弹窗(self, 屏幕图像=None) -> bool:
        """关闭地图拖动误触打开的英雄详情，只允许点击右上角 X。

        世界入口搜索本身只应拖动地图，但实机复测发现一条穿过基地中央
        的拖动轨迹会打开野蛮人之王详情。该页面底部有绿色资源确认按钮，
        不能让世界切换流程继续拖动或把它当普通主页处理。这里把“英雄
        详情标题 + 详情右上角 X + 关闭后主页复核”做成独立安全通道，
        不触碰绿色确认、宝石、商店或返回键。
        """
        self._意外英雄详情已检测 = False
        if bool(getattr(self, "_战斗中", False)):
            return False
        try:
            if 屏幕图像 is None:
                try:
                    屏幕图像 = self.op.获取屏幕图像cv(
                        0, 0, 800, 600, 强制刷新=True
                    )
                except TypeError:
                    屏幕图像 = self.op.获取屏幕图像cv(0, 0, 800, 600)
            # 先用廉价的右上角 X 几何候选过滤普通地图帧，避免世界入口
            # 每次边缘拖动都启动一次 OCR。只有存在详情 X 时才做标题识别。
            关闭点 = self._检测升级详情弹窗关闭点(屏幕图像)
            if 关闭点 is None:
                return False
            try:
                页面结果 = self.识别点击画面(强制=True)
            except Exception:
                页面结果 = None
            是英雄详情 = self._当前画面是英雄升级详情(屏幕图像)
            if not 是英雄详情:
                # 详情标题 OCR 失败时也不能继续拖动：同一位置的红 X
                # 可能属于评分/奖励/其它多按钮面板，必须保留画面等待
                # 专用流程或人工确认，绝不穿透面板。
                if getattr(页面结果, "页面", "") == "多按钮弹窗":
                    self._意外英雄详情已检测 = True
                    self.页面恢复失败 = True
                    self.置脚本状态(
                        "地图拖动后检测到未确认的多按钮弹窗，OCR未确认英雄详情；"
                        "禁止继续拖动或点击面板"
                    )
                return False
            self._意外英雄详情已检测 = True
        except Exception as 异常:
            self.页面恢复失败 = True
            self.置脚本状态(f"拖动后英雄详情预检失败，禁止继续搜索：{异常}")
            return False

        if 关闭点 is None:
            self.页面恢复失败 = True
            self.置脚本状态(
                "拖动后确认处于英雄升级详情，但未确认右上角关闭X；"
                "禁止继续拖动，禁止点击绿色确认和宝石"
            )
            return False

        self.置脚本状态(
            f"地图拖动误触英雄升级详情，安全点击右上角关闭X{关闭点[0]},{关闭点[1]}；"
            "禁止点击绿色确认、宝石和商店"
        )
        if not self.点击已确认安全按钮(关闭点[0], 关闭点[1], 延时=250):
            self.页面恢复失败 = True
            self.置脚本状态("英雄详情关闭X点击失败，禁止继续世界入口搜索")
            return False

        self._点击识别截图 = None
        self._点击识别截图时间 = 0.0
        截止时间 = time.monotonic() + 2.5
        while time.monotonic() < 截止时间:
            try:
                try:
                    新画面 = self.op.获取屏幕图像cv(
                        0, 0, 800, 600, 强制刷新=True
                    )
                except TypeError:
                    新画面 = self.op.获取屏幕图像cv(0, 0, 800, 600)
                if self._当前画面是英雄升级详情(新画面):
                    self.脚本延时(180)
                    continue
                结果 = self.识别点击画面(强制=True)
                self._最近点击页面结果 = 结果
                if getattr(结果, "页面", "") in {"主世界主页", "夜世界主页"}:
                    self.页面恢复失败 = False
                    self.置脚本状态(
                        f"英雄详情已安全关闭，已确认回到主页（{结果.摘要()}）"
                    )
                    return True
            except Exception as 异常:
                self.置脚本状态(f"英雄详情关闭后的主页复核失败：{异常}")
            self.脚本延时(180)

        self.页面恢复失败 = True
        self.置脚本状态(
            "英雄详情已尝试关闭但未确认回到主页，保留当前画面并停止世界入口搜索"
        )
        return False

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
            self._点击页面识别器 = 识别器
        return 识别器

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
            if 页面 == "战斗奖励候选超时":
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
            pass
        return True

    def 输入前安全检查(self) -> bool:
        """供原始鼠标路径使用；返回 True 表示必须阻断本次输入。"""
        停止事件 = getattr(self, "停止事件", None)
        if 停止事件 is not None and 停止事件.is_set():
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
        # 建筑和英雄建造菜单展开（已通过双重特征+两帧一致确认）：仅放行右上角关闭 X，
        # 仍经过最上方完整的宝石/商店危险页面检查，其余坐标一律阻断。
        if 结果 is not None and getattr(结果, "页面", "") == "建造菜单展开":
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
                    pass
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
            pass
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

    def 检查宝石商店危险页面(self, 强制: bool = False) -> bool:
        """识别宝石/商店弹窗，ESC 退出后恢复任务，不允许点宝石。

        宝石图标在主世界右上角本来就会常驻，因此只在中部弹窗区域
        (y=80..520)匹配，并且只接受中央弹窗范围内的命中，避免把正常
        资源栏或地图上的绿色物体误判成危险页面。四个模板来自
        img/宝石*.bmp；它们是图像拦截信号，不是可点击目标。
        """
        # 城墙升级确认页右下角带有资源图标，可能与旧版宝石模板发生
        # 相似匹配。该标志只在“升级标题 + 资源费用”双重确认后、仅包围
        # 一次已计算好的确认按钮点击，不能让宝石护栏把合法资源升级点
        # 误拦截并发送 ESC。
        if getattr(self, "_城墙升级确认中", False):
            return False
        if getattr(self, "_宝石保护已触发", False):
            # 上一次危险页复核失败时会保留保护锁，防止任务在未知画面
            # 继续输入；但锁不能永久粘住。先用一次轻量页面识别检查
            # 是否已经恢复到高置信主世界，恢复后只清状态，不发送
            # ESC，也不重新扫描宝石模板。
            try:
                页面结果 = self.识别点击画面(强制=True)
                页面名称 = str(getattr(页面结果, "页面", "") or "")
                页面置信度 = float(getattr(页面结果, "可信度", 0.0) or 0.0)
                if (
                    页面名称 in {"主世界主页", "夜世界主页"}
                    and 页面置信度 >= 0.70
                ):
                    self.页面恢复失败 = False
                    self._宝石保护已触发 = False
                    self.置脚本状态(
                        "已重新确认高置信主世界主页，清除上次宝石护栏残留状态；"
                        "不发送ESC，允许任务继续"
                    )
                    return False
            except Exception:
                pass
            return True

        # 结算动画的视觉锚点可能只稳定一帧，下一帧底层主世界 HUD
        # 就会短暂露出。若立即重新运行中央宝石模板，结算页背景很容易
        # 被误判为“危险页面”，随后发送 ESC，正是正式日志中导致入口
        # 任务终止的跨帧回归。最近确认过结算视觉时只阻断本次输入，
        # 不发送返回键；让回营/主页状态机接管下一步。
        最近结算视觉时间 = float(getattr(self, "_最近结算视觉时间", 0.0) or 0.0)
        if 最近结算视觉时间 and not getattr(self, "_军队编辑中", False):
            结算视觉保护秒数 = 2.5
            if time.monotonic() - 最近结算视觉时间 < 结算视觉保护秒数:
                if not getattr(self, "_结算视觉跨帧阻断日志", False):
                    self.置脚本状态(
                        "结算视觉刚跨帧消失，暂不扫描宝石模板；"
                        "阻断当前输入并交给回营/主页复核"
                    )
                    self._结算视觉跨帧阻断日志 = True
                return True
            self._最近结算视觉时间 = 0.0
            self._结算视觉跨帧阻断日志 = False

        # 战斗结算页可能只在某一帧被识别到，下一帧结算横幅会短暂消失，
        # 页面识别器又可能把底层 HUD 归类为主世界。只要战斗状态机已经
        # 确认本场结束，就必须把后续普通输入交给回营流程，不能重新运行
        # 中央宝石模板并发送 ESC；否则会出现“已识别结算页 -> 宝石误报 ->
        # 回营失败”的跨帧回归。回营专用的“已确认安全按钮”不经过这里，
        # 点击成功并确认主世界后会清除该标志。
        最近页面 = getattr(getattr(self, "_最近点击页面结果", None), "页面", "")
        if (
            not getattr(self, "_战斗中", False)
            and not getattr(self, "_军队编辑中", False)
            and not bool(getattr(self, "_战斗结束已确认", False))
            and 最近页面 in {"战斗结算", "战斗奖励选择", "战斗星级奖励"}
            and self._过期结算缓存已回到主页()
        ):
            最近页面 = getattr(getattr(self, "_最近点击页面结果", None), "页面", "")
        if (
            not getattr(self, "_战斗中", False)
            and not getattr(self, "_军队编辑中", False)
            and (
                bool(getattr(self, "_战斗结束已确认", False))
                or 最近页面 in {"战斗结算", "战斗奖励选择", "战斗星级奖励"}
            )
        ):
            if not getattr(self, "_结算输入已锁定日志", False):
                self.置脚本状态(
                    "本场结算状态已锁定，阻止普通输入和宝石扫描；交给回营流程"
                )
                self._结算输入已锁定日志 = True
            return True

        # 战斗画面没有商店/宝石购买入口。仍然做一次轻量页面识别，让
        # 每次输入都能知道自己是否还在战斗；但不运行宝石模板的重检查，
        # 避免高频下兵时增加 ADB/CPU 压力或误发 ESC 中断战斗。
        if getattr(self, "_战斗中", False):
            结果 = self.识别点击画面(强制=强制)
            if self._奖励候选挂起护栏(结果):
                return True
            # 战斗中无法取到新画面时，不能继续盲目下兵：这会不断创建
            # ADB 客户端并扩大 transport 卡死。保留战斗，不再发送输入。
            if 结果 is None:
                if not getattr(self, "_战斗护栏失败已记录", False):
                    self.置脚本状态("战斗护栏无法确认当前画面，阻止后续下兵并等待任务安全停止")
                    self._战斗护栏失败已记录 = True
                return True
            if self._系统维护页阻断输入(结果):
                return True
            if 结果.页面 == "断线弹窗":
                self.页面恢复失败 = True
                self.置脚本状态(
                    "战斗中检测到 CoC 连接中断弹窗，停止后续输入并保留当前画面"
                )
                try:
                    self.停止事件.set()
                except Exception:
                    pass
                return True
            if 结果.页面 == "战斗结算":
                # 实战中偶尔会有一帧被视觉识别器误报为结算页，
                # 下一帧仍是战场。单帧直接锁定结算会打断高速批量下兵，
                # 甚至让上层误以为本场已经结束。这里做一次短延时强制复核；
                # 明确回到战斗时清除候选并继续下兵。
                self._战斗结算待确认次数 = int(
                    getattr(self, "_战斗结算待确认次数", 0) or 0
                ) + 1
                复核结果 = None
                try:
                    延时函数 = getattr(self, "脚本延时", None)
                    if callable(延时函数):
                        延时函数(180)
                    self._点击识别截图 = None
                    self._点击识别截图时间 = 0.0
                    复核结果 = self.识别点击画面(强制=True)
                except Exception:
                    复核结果 = None
                if 复核结果 is not None and 复核结果.页面 == "战斗中":
                    if not self._结算后战斗输入可放行(复核结果):
                        self.置脚本状态(
                            "战斗结算后复核帧为战斗中，但未连续确认强战斗画面；阻止本次输入"
                        )
                        return True
                    self._战斗结算待确认次数 = 0
                    self._战斗结束已确认 = False
                    self._战斗过渡已阻止日志 = False
                    self.置脚本状态(
                        "战斗结算单帧误报，跨帧复核仍在战斗中，继续下兵"
                    )
                    return False
                if 复核结果 is None or getattr(复核结果, "页面", "") not in {
                    "战斗结算", "战斗奖励选择", "战斗星级奖励"
                }:
                    self.置脚本状态(
                        "战斗结算候选页未获得明确复核，阻止本次输入但不结束战斗"
                    )
                    return True
                self._战斗结束已确认 = True
                if not getattr(self, "_结算点击已拦截日志", False):
                    self.置脚本状态("跨帧复核确认战斗结算页，阻止继续下兵")
                    self._结算点击已拦截日志 = True
                return True
            if 结果.页面 == "战斗奖励选择":
                # 结算横幅先出现、回营按钮后出现时，页面识别器会在
                # 过渡动画里看到“奖励选择”特征。MuMu 的实际渲染可能
                # 持续数秒；过早把它当成用户必须处理的奖励页，会让
                # 战斗任务停在结算动画，下一轮无法回营。这里延长复核
                # 窗口，只接受“战斗结算/仍在战斗”两种明确结果，绝不
                # 点击奖励卡片，也不发送 ESC。
                复核结果 = None
                try:
                    延时函数 = getattr(self, "脚本延时", None)
                    for 复核序号 in range(10):
                        if callable(延时函数):
                            延时函数(800 if 复核序号 == 0 else 500)
                        self._点击识别截图 = None
                        self._点击识别截图时间 = 0.0
                        复核结果 = self.识别点击画面()
                        复核页面 = getattr(复核结果, "页面", "") if 复核结果 else ""
                        if 复核页面 != "战斗奖励选择":
                            break
                except Exception:
                    复核结果 = None
                if 复核结果 is not None and 复核结果.页面 == "战斗结算":
                    self._战斗结束已确认 = True
                    self._战斗奖励弹窗已确认 = False
                    self.置脚本状态("奖励页过渡复核为战斗结算，交给回营流程")
                    return True
                if 复核结果 is not None and 复核结果.页面 == "战斗中":
                    self._战斗奖励弹窗已确认 = False
                    if not self._结算后战斗输入可放行(复核结果):
                        return True
                    self.置脚本状态("奖励页特征复核为战斗中，判定为过渡误报，继续下兵")
                    return False
                if 复核结果 is not None and 复核结果.页面 == "搜索对手中":
                    self._战斗奖励弹窗已确认 = False
                    self.置脚本状态("奖励候选跨帧复核为搜敌过渡，继续等待游戏匹配")
                    return True
                # 奖励卡片覆盖在战场上：先 OCR 确认标题并按策略选一张卡，
                # 弹窗关闭后放行本次输入继续战斗。确认不了时仍只阻断当前
                # 输入，交给进攻/回营状态机继续观察；不要立刻设置停止事件，
                # 因为真实结算动画可能还没有渲染出“回营”。
                if self.尝试选择战斗奖励():
                    return False
                self._战斗奖励弹窗已确认 = True
                if not getattr(self, "_战斗奖励弹窗已记录", False):
                    self.置脚本状态(
                        "检测到战斗奖励选择弹窗，已禁止下兵和法术输入；"
                        "不选择奖励、不发送ESC，等待结算页或回营按钮继续渲染"
                    )
                    self._战斗奖励弹窗已记录 = True
                return True
            if 结果.页面 == "战斗过渡":
                # 奖励选择候选挂起状态必须保留原有跨帧确认语义，不能跳过。
                依据列表 = tuple(getattr(结果, "依据", ()) or ())
                是否奖励挂起 = any("奖励选择候选" in str(项) for 项 in 依据列表)
                if not 是否奖励挂起:
                    复核结果 = None
                    try:
                        延时函数 = getattr(self, "脚本延时", None)
                        for _ in range(2):
                            if callable(延时函数):
                                延时函数(180)
                            self._点击识别截图 = None
                            self._点击识别截图时间 = 0.0
                            复核结果 = self.识别点击画面(强制=True)
                            复核页面 = str(getattr(复核结果, "页面", "") or "") if 复核结果 is not None else ""
                            if 复核页面 != "战斗过渡":
                                break
                    except Exception:
                        复核结果 = None
                    if 复核结果 is not None and 复核结果.页面 == "战斗中":
                        if not self._结算后战斗输入可放行(复核结果):
                            return True
                        self._战斗过渡已阻止日志 = False
                        self.置脚本状态(
                            "战斗过渡单帧抖动，跨帧复核仍在战斗中，继续下兵"
                        )
                        return False
                    if 复核结果 is not None and 复核结果.页面 == "断线弹窗":
                        self.页面恢复失败 = True
                        self.置脚本状态(
                            "战斗中检测到 CoC 连接中断弹窗，停止后续输入并保留当前画面"
                        )
                        try:
                            self.停止事件.set()
                        except Exception:
                            pass
                        return True
                    if 复核结果 is not None:
                        结果 = 复核结果
            if 结果.页面 != "战斗中":
                # 战斗中识别到已回主页同样只阻断输入（不置粘性的
                # _战斗结束已确认，避免没有回营清理的路径被锁住）；
                # 由下兵/回营状态机自行识别主页并结束本场。
                if not getattr(self, "_战斗过渡已阻止日志", False):
                    self.置脚本状态(
                        f"战斗护栏尚未确认战斗画面（当前={结果.页面}），阻止下兵输入"
                    )
                    self._战斗过渡已阻止日志 = True
                return True
            if not self._结算后战斗输入可放行(结果):
                return True
            self._战斗过渡已阻止日志 = False
            return False

        当前时间 = time.monotonic()
        try:
            # 这张截图同时供页面识别和下方危险区域识别，普通点击前
            # 的鼠标回调会命中 160ms 缓存，不会再次 screencap。
            屏幕图像 = self._获取点击识别截图(强制=强制)
            页面结果 = self.识别点击画面()
            if self._奖励候选挂起护栏(页面结果):
                return True
            if self._系统维护页阻断输入(页面结果):
                return True
            if getattr(页面结果, "页面", "") == "战斗过渡":
                if not getattr(self, "_奖励候选输入挂起日志", False):
                    self.置脚本状态(
                        "点击护栏：页面仍在过渡状态，阻断当前输入"
                    )
                    self._奖励候选输入挂起日志 = True
                return True
            self._奖励候选输入挂起日志 = False

            # 页面识别优先于中央宝石模板：结算动画和主世界地图中的
            # 绿色/金色纹理可能与旧版宝石小图高度相似。此前即使本帧
            # 已确认是结算页，仍会继续做模板匹配并发送 ESC，导致回营
            # 流程被打断；高置信主世界也会被误判为危险商店页。结算/
            # 奖励页只阻断当前输入，交给回营状态机；主世界则跳过这次
            # 宝石扫描。真正不确定的中央弹窗仍继续走模板保护。
            页面名称 = str(getattr(页面结果, "页面", "") or "")
            try:
                页面置信度 = float(getattr(页面结果, "可信度", 0.0) or 0.0)
            except (TypeError, ValueError):
                页面置信度 = 0.0
            if 页面名称 == "哥布林宝石提示":
                self.页面恢复失败 = True
                if not getattr(self, "_哥布林宝石提示已记录", False):
                    self.置脚本状态(
                        "检测到哥布林10宝石提示覆盖主世界，禁止把底层资源栏当作主页；"
                        "不点击宝石，关闭弹窗后再启动任务"
                    )
                    self._哥布林宝石提示已记录 = True
                try:
                    self.停止事件.set()
                except (AttributeError, TypeError):
                    pass
                return True
            if (
                页面名称 in {"战斗结算", "战斗奖励选择", "战斗星级奖励"}
                # 编辑军队页（OCR 已确认“我的军队”）会被页面识别误判成结算页；
                # 此时不可能处于战斗结算，跳过结算阻断，但继续下面的宝石模板检查。
                and not getattr(self, "_军队编辑中", False)
            ):
                if 页面名称 == "战斗结算":
                    self._最近结算视觉时间 = time.monotonic()
                if not getattr(self, "_非战斗结算输入已拦截", False):
                    self.置脚本状态(
                        f"点击护栏：已识别{页面名称}，阻断输入但不发送ESC；"
                        "交给回营流程处理"
                    )
                    self._非战斗结算输入已拦截 = True
                return True
            if (
                页面名称 in {"主世界主页", "夜世界主页"}
                and 页面置信度 >= 0.70
            ):
                self._宝箱领奖连续点击次数 = 0
                self._敲宝箱连续尝试次数 = 0
                # 宝石/商店护栏在上一帧识别到危险页、但 ESC 后未能
                # 立即拿到新画面时，会把 ``页面恢复失败`` 保留下来，
                # 以防其它任务穿透未知页面继续点击。若后续这一帧已经
                # 重新连续识别为高置信主世界，说明旧护栏锁已经恢复，
                # 必须清掉旧失败状态；否则进攻入口会把当前主页误报成
                # “升级详情弹窗处理失败”，导致永远无法开始下一场。
                # 这里只复位宝石护栏自己留下的锁，不发送任何输入，
                # 也不放宽主世界页面本身的识别条件。
                if (
                    getattr(self, "页面恢复失败", False)
                    and getattr(self, "_宝石保护已触发", False)
                ):
                    self.页面恢复失败 = False
                    self._宝石保护已触发 = False
                    self.置脚本状态(
                        "已重新确认高置信主世界主页，清除上次宝石护栏残留状态；"
                        "不发送ESC，允许任务继续"
                    )
                return False
        except Exception as 异常:
            if self.是否内存异常(异常):
                self.触发内存保护("点击护栏截图", 异常)
            self.置脚本状态(f"点击护栏截图失败，阻止本次输入：{异常}")
            return True

        上次检查 = float(getattr(self, "_宝石保护上次检查时间", 0.0))
        if not 强制 and 当前时间 - 上次检查 < 0.75:
            return False
        self._宝石保护上次检查时间 = 当前时间

        try:
            高, 宽 = 屏幕图像.shape[:2]
            # 直接裁剪中央弹窗可能出现的区域；原实现先在 800×440
            # 大区域里找图再过滤坐标，既慢又让右上角常驻宝石参与匹配。
            区域左, 区域上 = 180, 130
            区域右, 区域下 = min(宽, 620), min(高, 450)
            危险区域 = 屏幕图像[区域上:区域下, 区域左:区域右]
            识图引擎 = self.获取模板识别器()
            中央命中列表 = []
            for 模板 in ("宝石.bmp", "宝石1.bmp"):
                命中, 坐标 = self._多尺度匹配宝石图标(
                    识图引擎,
                    危险区域,
                    模板,
                    比例列表=(0.80, 1.00),
                )
                绝对坐标 = (
                    int(坐标[0]) + 区域左,
                    int(坐标[1]) + 区域上,
                )
                if 命中:
                    中央命中列表.append((模板, 绝对坐标))
            # 备用外观只做一次等比匹配；常见危险弹窗已由前两张图
            # 覆盖，避免每次正常点击都执行全部模板的多尺度扫描。
            for 模板 in ("宝石2.bmp", "宝石3.bmp"):
                命中, 坐标 = self._多尺度匹配宝石图标(
                    识图引擎,
                    危险区域,
                    模板,
                    比例列表=(1.00,),
                )
                if 命中:
                    中央命中列表.append(
                        (
                            模板,
                            (int(坐标[0]) + 区域左, int(坐标[1]) + 区域上),
                        )
                    )

            # 这些资源图是很小的局部绿色图案，单张在地图、结算卡片
            # 或普通弹窗背景上也可能高相似。只有两张以上模板在同一
            # 个中央区域共同命中，才升级为危险页并发送 ESC。
            for 参考模板, 参考坐标 in 中央命中列表:
                同区域命中 = [
                    项 for 项 in 中央命中列表
                    if abs(项[1][0] - 参考坐标[0]) <= 28
                    and abs(项[1][1] - 参考坐标[1]) <= 28
                ]
                if len(同区域命中) >= 2:
                    命中模板 = "、".join(项[0] for 项 in 同区域命中)
                    命中坐标 = 参考坐标
                    break
            else:
                if (
                    页面名称 in {"多按钮弹窗", "活动弹窗"}
                    and not self._当前处于已确认任务面板豁免()
                ):
                    命中商店页, 商店原因 = self._检测无宝石商店危险页(屏幕图像)
                    if 命中商店页:
                        self._宝石保护已触发 = True
                        self.置脚本状态(
                            f"[安全拦截] 识别到无宝石图标商店/礼包危险页面（{商店原因}），"
                            "禁止点击页面内任何按钮，仅尝试安全退出"
                        )
                        已回主页面 = self._宝石保护发送ESC并确认主页面()
                        if 已回主页面:
                            self._宝石保护已触发 = False
                            self.页面恢复失败 = False
                            self.置脚本状态(
                                "[安全拦截] 已退出商店/礼包危险页面并确认回到主世界主页；"
                                "取消本次点击，继续后续任务"
                            )
                        else:
                            self.页面恢复失败 = True
                            self.置脚本状态(
                                "[安全拦截] ESC后未确认主世界主页，禁止后续点击，等待人工检查"
                            )
                        return True
                return False

            if not 命中模板 or 命中坐标 is None:
                return False

            # 全局过渡帧双帧防抖：弹窗关闭、重连切屏、选墙拉近等 1~2s 过渡帧
            # 可能单帧误匹配中央宝石模板。单帧命中期间绝不放行本次点击，先延时
            # 380ms 强制抓取新帧复核；只有连续 2 帧确认命中才触发 _宝石保护已触发
            # 并发送 ESC。真宝石弹窗/商店页稳定存在，连续 2 帧 100% 强拦截。
            在过渡窗, 过渡原因 = self._是否处于过渡保护窗口()
            复核延时毫秒 = int(getattr(self, "过渡帧宝石复核延时毫秒", 380) or 380)
            复核延时毫秒 = max(350, min(500, 复核延时毫秒))
            延时函数 = getattr(self, "脚本延时", None)
            if callable(延时函数):
                try:
                    延时函数(复核延时毫秒)
                except Exception:
                    pass
            self._点击识别截图 = None
            self._点击识别截图时间 = 0.0
            try:
                复核图像 = self._获取点击识别截图(强制=True)
            except Exception as 异常:
                if self.是否内存异常(异常):
                    self.触发内存保护("宝石防抖复核截图", 异常)
                self.置脚本状态(f"[安全防抖] 宝石复核取帧失败，阻断本次点击：{异常}")
                return True

            复核命中, 复核详情 = self._存在中央宝石危险模板(复核图像)
            if not 复核命中:
                # 复核帧虽然无宝石模板，但若已切为哥布林提示或无宝石商店危险页，仍强拦截。
                try:
                    复核页面结果 = self.识别点击画面(强制=True)
                except Exception:
                    复核页面结果 = None
                复核页面名 = str(getattr(复核页面结果, "页面", "") or "")
                if 复核页面名 == "哥布林宝石提示":
                    self.页面恢复失败 = True
                    self.置脚本状态(
                        "复核帧检测到哥布林10宝石提示，禁止点击宝石并停止任务"
                    )
                    try:
                        self.停止事件.set()
                    except (AttributeError, TypeError):
                        pass
                    return True
                if (
                    复核页面名 in {"多按钮弹窗", "活动弹窗"}
                    and not self._当前处于已确认任务面板豁免()
                ):
                    命中商店页, 商店原因 = self._检测无宝石商店危险页(复核图像)
                    if 命中商店页:
                        self._宝石保护已触发 = True
                        self.置脚本状态(
                            f"[安全拦截] 复核帧识别到无宝石图标商店/礼包危险页面（{商店原因}），"
                            "禁止点击页面内任何按钮，仅尝试安全退出"
                        )
                        已回主页面 = self._宝石保护发送ESC并确认主页面()
                        if 已回主页面:
                            self._宝石保护已触发 = False
                            self.页面恢复失败 = False
                        else:
                            self.页面恢复失败 = True
                        return True
                # 单帧过渡抖动：本次点击仍被阻断（0 点击泄漏），但不置保护锁也不发 ESC。
                self._宝石保护上次检查时间 = 0.0
                窗口说明 = f"（{过渡原因}）" if 在过渡窗 else ""
                self.置脚本状态(
                    f"[安全防抖] 中央宝石模板仅单帧命中（{命中模板}，位置{命中坐标[0]},{命中坐标[1]}）"
                    f"{窗口说明}，间隔{复核延时毫秒}ms强制复核新帧已消失；"
                    "仅暂缓本次点击，不触发宝石保护停机也不发送ESC"
                )
                return True

            self._宝石保护已触发 = True
            self.置脚本状态(
                f"[安全拦截] 连续2帧确认中央宝石/商店危险页面（{命中模板}，"
                f"位置{命中坐标[0]},{命中坐标[1]}；复核={复核详情}），"
                "禁止点击宝石、购买、补充或进入商店"
            )
            已回主页面 = self._宝石保护发送ESC并确认主页面()
            if 已回主页面:
                self._宝石保护已触发 = False
                self.页面恢复失败 = False
                self.置脚本状态(
                    "[安全拦截] 已退出危险页面并确认回到主世界主页；"
                    "取消本次点击，继续后续任务"
                )
            else:
                # 无法确认主页时保持保护锁，但不设置停止事件；上层会
                # 看到页面恢复失败并停止后续点击，不会卡死在 SystemExit。
                self.页面恢复失败 = True
                self.置脚本状态(
                    "[安全拦截] ESC后未确认主世界主页，禁止后续点击，等待人工检查"
                )
            return True
        except SystemExit:
            raise
        except Exception as 异常:
            # 单次截图/模板读取失败时不把正常操作误判成危险页面；下一次
            # 点击会按节流窗口再次检查。真正命中模板时仍然是强制拦截。
            self.置脚本状态(f"[安全拦截] 宝石页面识别暂时失败：{异常}")
            return False

    def _当前处于已确认任务面板豁免(self) -> bool:
        """处于已确认的部落竞赛/研究/战宠/军队编辑/建造菜单面板或流程时，豁免无宝石商店兜底。"""
        return bool(
            getattr(self, "_部落竞赛面板已确认", False)
            or getattr(self, "_部落竞赛流程中", False)
            or getattr(self, "_研究面板已确认", False)
            or getattr(self, "_研究流程中", False)
            or getattr(self, "_战宠流程中", False)
            or getattr(self, "_军队编辑中", False)
            or getattr(self, "_建造菜单内安全点击中", False)
        )

    @staticmethod
    def _计算画面轻量指纹(屏幕图像) -> bytes | None:
        try:
            if not isinstance(屏幕图像, np.ndarray) or 屏幕图像.size == 0:
                return None
            return 屏幕图像[::40, ::40].tobytes()
        except Exception:
            return None

    def _检测无宝石商店危险页(self, 屏幕图像, *, 强制: bool = False) -> tuple[bool, str]:
        """宝石模板未命中时的商店/礼包/通行证/兑换页 OCR 兜底识别。"""
        if (
            getattr(self, "_战斗中", False)
            or self._当前处于已确认任务面板豁免()
            or 屏幕图像 is None
            or not hasattr(屏幕图像, "shape")
            or getattr(屏幕图像, "size", 0) == 0
        ):
            return False, ""

        现在 = time.monotonic()
        指纹 = self._计算画面轻量指纹(屏幕图像)
        上次时间 = getattr(self, "_无宝石商店OCR上次时间", None)
        上次指纹 = getattr(self, "_无宝石商店OCR上次指纹", None)
        上次结果 = getattr(self, "_无宝石商店OCR上次结果", (False, ""))
        try:
            节流秒 = max(0.0, float(getattr(self, "无宝石商店OCR节流秒", 2.0)))
        except (TypeError, ValueError):
            节流秒 = 2.0
        if (
            not 强制
            and 上次时间 is not None
            and (现在 - float(上次时间)) < 节流秒
        ):
            if 指纹 is not None and 上次指纹 == 指纹 and isinstance(上次结果, tuple) and len(上次结果) == 2:
                return 上次结果
            return False, ""

        获取OCR = getattr(self, "获取OCR引擎", None)
        if not callable(获取OCR):
            return False, ""
        try:
            引擎 = 获取OCR()
            if 引擎 is None:
                return False, ""
            try:
                返回 = 引擎(屏幕图像, use_cls=False)
            except TypeError:
                返回 = 引擎(屏幕图像)
            结果 = 返回[0] if isinstance(返回, tuple) else 返回
        except Exception:
            return False, ""

        关键词_规范 = tuple(
            dict.fromkeys(
                _规范商店危险文本(词)
                for 词 in (getattr(self, "商店危险页关键词", ()) or ())
                if _规范商店危险文本(词)
            )
        )
        词边界集 = getattr(self, "_商店词边界英文词", frozenset({"free", "offer", "pass", "ore"}))
        判定结果: tuple[bool, str] = (False, "")
        for 项 in 结果 or []:
            if not isinstance(项, (list, tuple)) or len(项) < 2:
                continue
            if 是否右侧常驻商店HUD项(项):
                continue
            原始 = str(项[1] or "")
            if not 原始.strip():
                continue
            法币命中 = self._商店法币价格正则.search(原始)
            if 法币命中:
                判定结果 = (True, f"法币价格:{法币命中.group(0)}")
                break
            规范 = _规范商店危险文本(原始)
            命中关键词 = None
            for 词 in 关键词_规范:
                if 词 in 词边界集:
                    if re.search(rf"(?<![a-z]){re.escape(词)}(?![a-z])", 原始, re.IGNORECASE):
                        命中关键词 = 词
                        break
                elif 词 in 规范:
                    命中关键词 = 词
                    break
            if 命中关键词 is not None:
                判定结果 = (True, f"商店关键词:{命中关键词}")
                break
            付费命中 = 匹配商店付费危险词(原始)
            if 付费命中 is not None:
                判定结果 = (True, f"商店危险词:{付费命中}")
                break
        self._无宝石商店OCR上次时间 = 现在
        self._无宝石商店OCR上次指纹 = 指纹
        self._无宝石商店OCR上次结果 = 判定结果
        return 判定结果

    def _主世界商店入口禁点(self, x: int, y: int, *, 允许菜单内点击: bool = False) -> bool:
        """主世界主页下禁止点击右侧商店入口与 FREE 红点禁区。"""
        if (
            允许菜单内点击
            or getattr(self, "_战斗中", False)
            or getattr(self, "_建造菜单内安全点击中", False)
            or getattr(self, "_部落竞赛面板已确认", False)
            or getattr(self, "_军队编辑中", False)
        ):
            return False
        页面结果 = getattr(self, "_最近点击页面结果", None)
        if 页面结果 is None or getattr(页面结果, "页面", "") != "主世界主页":
            return False
        from 任务流程.世界跳转.新版界面坐标 import 计算主世界商店入口禁区

        x1, y1, x2, y2 = 计算主世界商店入口禁区()
        return x1 <= int(x) <= x2 and y1 <= int(y) <= y2

    @staticmethod
    def _多尺度匹配宝石图标(
        识图引擎,
        图像,
        模板路径,
        比例列表=(0.80, 1.00, 1.20),
    ):
        """兼容窗口缩放后的宝石图标，返回图标中心坐标。"""
        模板 = 识图引擎._安全加载模板(模板路径)
        if 模板 is None:
            return False, (0, 0)
        最佳分数 = -1.0
        最佳坐标 = (0, 0)
        for 比例 in 比例列表:
            if 比例 == 1.00:
                缩放模板 = 模板
            else:
                缩放模板 = cv2.resize(
                    模板,
                    None,
                    fx=比例,
                    fy=比例,
                    interpolation=cv2.INTER_AREA if 比例 < 1 else cv2.INTER_CUBIC,
                )
            if (
                缩放模板.size == 0
                or 缩放模板.shape[0] > 图像.shape[0]
                or 缩放模板.shape[1] > 图像.shape[1]
            ):
                continue
            _, 分数, _, 左上 = cv2.minMaxLoc(
                cv2.matchTemplate(图像, 缩放模板, cv2.TM_CCOEFF_NORMED)
            )
            if 分数 > 最佳分数:
                最佳分数 = 分数
                最佳坐标 = (
                    左上[0] + 缩放模板.shape[1] // 2,
                    左上[1] + 缩放模板.shape[0] // 2,
                )
        return 最佳分数 >= 0.86, 最佳坐标

    def _宝石保护发送ESC并确认主页面(self) -> bool:
        """只用 ESC 退出危险页，并用主城入口和资源栏确认恢复成功。"""
        def 只读确认主世界主页() -> bool:
            """确认已经在安全主页（主世界/夜世界）时只读放行，绝不追加 ESC。"""
            识别页面 = getattr(self, "识别点击画面", None)
            if not callable(识别页面):
                return False
            连续主世界 = 0
            上次安全世界 = ""
            截止时间 = time.monotonic() + 1.8
            while time.monotonic() < 截止时间:
                try:
                    try:
                        页面结果 = 识别页面(强制=True)
                    except TypeError:
                        页面结果 = 识别页面()
                    安全世界 = 是安全主页结果(页面结果, 允许空世界=True)
                except Exception:
                    安全世界 = ""

                if 安全世界:
                    连续主世界 = (
                        连续主世界 + 1 if 安全世界 == 上次安全世界 else 1
                    )
                    上次安全世界 = 安全世界
                    if 连续主世界 >= 2:
                        # 安全返回键因“已在主页”拒绝时会置 页面恢复失败；
                        # 这里已连续两帧确认安全主页，清掉该残留标志。
                        self.页面恢复失败 = False
                        return True
                else:
                    连续主世界 = 0
                    上次安全世界 = ""
                self.脚本延时(180)
            return False

        预设确认器 = getattr(self, "_宝石保护确认主页面", None)
        按字符按压 = getattr(getattr(self, "键盘", None), "按字符按压", None)
        if not callable(按字符按压):
            self.置脚本状态("[安全拦截] 缺少键盘控制器，未执行任何点击")
            return False

        if callable(预设确认器):
            # 测试和上层可注入确认器；生产环境走真实截图模板匹配。
            # 一次只关闭最上层危险面板；若仍未回到主页，保持锁定并
            # 交给上层下一次安全检查，绝不能连续多次 BACK 退出游戏。
            安全返回键 = getattr(self, "安全返回键", None)
            if not callable(安全返回键) or not 安全返回键(
                "宝石保护预设确认", 已确认可关闭面板=True
            ):
                if 只读确认主世界主页():
                    self.置脚本状态(
                        "[安全拦截] 安全返回键因已在安全主页而拒绝；"
                        "连续页面识别确认成功，不重复发送ESC"
                    )
                    return True
                return False
            self.置脚本状态("[安全拦截] 已发送1次ESC退出危险页面，不执行第二选择")
            if bool(预设确认器()):
                return True
            return 只读确认主世界主页()

        识图引擎 = self.获取模板识别器()
        # 危险页只允许一次 BACK。第一次通常足以关闭确认框；如果
        # 模板/截图暂时不稳定，保持保护锁并停止后续点击，避免第二次
        # BACK 在已经回到游戏根页面时把 CoC 退到启动器。
        序号 = 1
        安全返回键 = getattr(self, "安全返回键", None)
        if callable(安全返回键):
            if not 安全返回键(f"宝石保护第{序号}次", 已确认可关闭面板=True):
                if 只读确认主世界主页():
                    self.置脚本状态(
                        f"[安全拦截] 安全返回键因已在安全主页而拒绝；"
                        f"第{序号}次页面复核确认成功，不重复发送ESC"
                    )
                    return True
                return False
        else:
            self.置脚本状态("[安全拦截] 缺少安全返回键入口，未发送ESC")
            return False
        self.脚本延时(180)
        try:
            屏幕图像 = self.op.获取屏幕图像cv(0, 0, 800, 600)
            有家乡进攻按钮, _, _ = 识图引擎.执行匹配(
                屏幕图像,
                "家乡进攻图标.bmp|家乡进攻图标1.bmp|家乡进攻图标2.bmp|家乡进攻图标3.bmp",
                相似度阈值=0.88,
            )
            有主世界资源栏, _, _ = 识图引擎.执行匹配(
                屏幕图像,
                "主世界圣水图标.bmp",
                相似度阈值=0.88,
            )
            if 有家乡进攻按钮 and 有主世界资源栏:
                self.置脚本状态(f"[安全拦截] 第{序号}次ESC后确认主世界主页")
                return True
        except Exception as 异常:
            self.置脚本状态(f"[安全拦截] 第{序号}次主页确认失败：{异常}")

        # 固定模板可能因 MuMu 显示层、窗口缩放或国际服主题变化而漏检，
        # 但同一帧的页面识别已经能够可靠确认“主世界主页”。如果这里
        # 直接判失败，入口任务会把已成功退出危险页的状态锁死，形成
        # “已回主页但无法继续”的假故障。使用页面识别做只读兜底，要求
        # 连续两帧高置信主世界；不再发送第二次 ESC，也不点击任何控件。
        if 只读确认主世界主页():
            self.置脚本状态(
                f"[安全拦截] 第{序号}次ESC后通过页面识别确认安全主页"
            )
            return True
        self.置脚本状态(
            "[安全拦截] ESC后页面识别未连续确认安全主页（主世界/夜世界），保持保护锁"
        )
        return False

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
            "机器人标志": self.机器人标志,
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
                        屏幕图像 = None

        if 屏幕图像 is not None and hasattr(屏幕图像, "shape"):
            try:
                from 应用.异常留证 import 检查目录容量是否超限, 累加目录字节缓存, 默认容量上限MB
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
                    pass

        try:
            self.置脚本状态(
                f"[待命告警] {原因}"
                + (f"；已保存现场截图至 {保存路径}" if 保存路径 else "")
            )
        except Exception:
            pass

        队列 = getattr(self, "消息队列", None)
        入队 = getattr(队列, "put_nowait", None)
        if callable(入队):
            try:
                入队({
                    "类型": "待命超时告警",
                    "机器人标志": getattr(self, "机器人标志", "robot"),
                    "原因": 原因,
                    "截图路径": str(保存路径) if 保存路径 else "",
                })
            except Exception:
                pass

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
        from 核心.异常 import 是否禁止自动恢复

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
        elif 是否重启游戏 and 禁止自动恢复:
            是否重启游戏 = False
            self.置脚本状态(
                "异常恢复安全锁：保留当前游戏页面，不启动、切换或关闭任何应用；"
                "请确认模拟器画面后手动继续"
            )

        if 是否重启游戏:
            # 不强制结束游戏进程，避免识别/截图错误造成游戏循环重启。
            包名 = self.数据库.获取机器人设置(self.机器人标志).部落冲突包名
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
                raise 机器人停止请求(f"收到退出请求,主动退出线程,机器人{self.机器人标志}已关闭")
            检查可恢复内存 = getattr(self, "是否可自动恢复主机内存保护", None)
            if callable(检查可恢复内存) and 检查可恢复内存():
                raise 主机内存保护暂停请求("宿主机内存保护已触发，暂停当前任务并等待恢复")

            if not self.继续事件.is_set():
                self.等待暂停恢复(轮询秒=0.25)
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

    def 点击(self,x,y,延时=None,是否精确点击=False,允许菜单内点击=False):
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

        self.鼠标.移动到(x, y)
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
        from 任务流程.主世界打鱼.搜索页面识别 import 搜索页面识别器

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
            try:
                画面 = self.op.获取屏幕图像cv(
                    0, 0, 800, 600, 强制刷新=True
                )
            except TypeError:
                画面 = self.op.获取屏幕图像cv(0, 0, 800, 600)
            结果 = self._获取点击页面识别器().识别(画面, 战斗中=False)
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
            命中, 坐标, 依据, 分数 = 搜索页面识别器.查找下一个按钮(
                画面, self.获取模板识别器()
            )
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
        self.机器人标志 = 上下文.机器人标志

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
                    pass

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
            pass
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
                pass
            if self.上下文.是否内存异常(e):
                self.上下文.触发内存保护("OCR", e)
            self.上下文.置脚本状态(f"OCR识别失败: {str(e)}")
            return []


from 工具包.商店安全词 import (
    _规范文本 as _规范商店危险文本,
    匹配商店付费危险词,
    匹配领奖页危险词,
    商店付费危险词_规范,
    领奖页商店危险词_规范,
    是否右侧常驻商店HUD项,
)

任务上下文.宝箱领奖危险词 = tuple(dict.fromkeys(任务上下文.宝箱领奖危险词 + 领奖页商店危险词_规范))
任务上下文.星级奖励危险词 = tuple(dict.fromkeys(任务上下文.星级奖励危险词 + 领奖页商店危险词_规范))

from 工具包.识别参数 import 应用识别参数 as _应用识别参数

_应用识别参数(任务上下文, "弹窗")
_应用识别参数(任务上下文, "主页")
