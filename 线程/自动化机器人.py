from 工具包.异常记录 import 记录当前异常
import copy
import ctypes
import ctypes.wintypes
import gc
import importlib
import os
import queue
import random
import re
import sys
import threading
import math
import time

_安全待命单调时间 = time.monotonic
# 自动恢复滑动窗口单独用一个时钟入口，便于测试替换且不影响待命循环计时。
_安全待命恢复窗口时钟 = time.monotonic
# 自动休息窗口单独使用时钟入口，便于单元测试精确控制连续运行与休息计时。
_自动休息单调时间 = time.monotonic

from 数据库.任务数据库 import (
    任务数据库,
    玩家设置,
    规范化任务计划顺序,
    任务计划是否启用,
    任务计划定义映射,
)
from 模块.ADB设备操作类 import ADB设备操作类
from 核心 import 任务生命周期 as 生命周期
from 核心.异常 import 主机内存保护暂停请求, 换号后重新开始, 是游戏不在前台, 暂停后重新识别
from 核心.核心异常们 import 图像获取失败


class _分段计时:
    """只记时间、不做输入；用来找出主页确认慢在哪一步。"""

    def __init__(self):
        self._起 = self._上 = time.monotonic()
        self._段: list[tuple[str, float]] = []

    def 记(self, 名: str) -> None:
        现在 = time.monotonic()
        self._段.append((名, 现在 - self._上))
        self._上 = 现在

    def 总秒(self) -> float:
        return time.monotonic() - self._起

    def 说明(self) -> str:
        return f"{self.总秒():.1f} 秒（" + "、".join(f"{名} {秒:.1f}" for 名, 秒 in self._段 if 秒 >= 0.1) + "）"


class _延迟导入对象:
    """兼容原有可调用入口，但把重型任务模块推迟到真正执行时。"""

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

    def __getattr__(self, 名称):
        return getattr(self._解析(), 名称)


到主世界任务 = _延迟导入对象("任务流程.世界跳转.到主世界任务", "到主世界任务")
到夜世界任务 = _延迟导入对象("任务流程.世界跳转.到夜世界任务", "到夜世界任务")
主世界打鱼任务 = _延迟导入对象("任务流程.主世界打鱼", "主世界打鱼任务")
城墙升级任务 = _延迟导入对象("任务流程.升级城墙", "城墙升级任务")
启动模拟器任务 = _延迟导入对象("任务流程.启动模拟器", "启动模拟器任务")
任务上下文 = _延迟导入对象("任务流程.基础任务框架", "任务上下文")
夜世界打鱼任务 = _延迟导入对象("任务流程.夜世界.夜世界打鱼", "夜世界打鱼任务")
升级夜世界城墙任务 = _延迟导入对象("任务流程.夜世界.升级夜世界城墙", "升级夜世界城墙任务")
收集圣水车任务 = _延迟导入对象("任务流程.夜世界.收集圣水车", "收集圣水车任务")
更新夜世界资源状态任务 = _延迟导入对象(
    "任务流程.夜世界.更新夜世界账号资源状态", "更新夜世界资源状态任务"
)
建筑升级任务 = _延迟导入对象("任务流程.建筑升级", "建筑升级任务")
收集资源任务 = _延迟导入对象("任务流程.收集资源", "收集资源任务")
收集矿车任务 = _延迟导入对象("任务流程.收集矿车", "收集矿车任务")
战宠升级任务 = _延迟导入对象("任务流程.战宠升级", "战宠升级任务")
兵种或法术升级任务 = _延迟导入对象(
    "任务流程.兵种或法术升级", "兵种或法术升级任务"
)
更新家乡资源状态任务 = _延迟导入对象(
    "任务流程.更新主世界账号资源状态", "更新家乡资源状态任务"
)
检查图像任务 = _延迟导入对象("任务流程.检查图像", "检查图像任务")
编辑军队任务 = _延迟导入对象("任务流程.军队配置.编辑军队", "编辑军队任务")
检测游戏登录状态任务 = _延迟导入对象(
    "任务流程.检测游戏登录状态", "检测游戏登录状态任务"
)
是否家乡资源打满 = _延迟导入对象("工具包.工具函数", "是否家乡资源打满")
是否目标资源打满 = _延迟导入对象("工具包.工具函数", "是否目标资源打满")
是否夜世界资源打满 = _延迟导入对象("工具包.工具函数", "是否夜世界资源打满")
夜世界资源满仓状态 = _延迟导入对象("工具包.工具函数", "夜世界资源满仓状态")
ADB屏幕 = _延迟导入对象("核心.ADB屏幕", "ADB屏幕")
键盘控制器 = _延迟导入对象("核心.键盘操作", "键盘控制器")
鼠标控制器 = _延迟导入对象("核心.鼠标操作", "鼠标控制器")
模板匹配引擎 = _延迟导入对象("模块.检测.模板匹配器", "模板匹配引擎")
只为竞赛 = "只为竞赛"            # ``_满仓动作覆盖`` 的一种：仓库满着，只为手上的部落竞赛任务接着打
只为练手 = "只为练手"            # 另一种：仓库满着、别的也没得做，接着打几场试阵容


def _安全控制台打印(*参数, **关键字):
    """控制台编码异常不能影响机器人线程或停止流程。"""
    try:
        print(*参数, **关键字)
    except (UnicodeEncodeError, OSError, ValueError):
        pass


class _进程内存计数EX(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.wintypes.DWORD),
        ("PageFaultCount", ctypes.wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
        ("PrivateUsage", ctypes.c_size_t),
    ]


def _采集进程资源指标() -> dict:
    """采集当前进程 RSS、私有内存(MB)、线程数与句柄数，失败安全返回已有指标。"""
    指标: dict[str, float | int | None] = {
        "rss_mb": None,
        "private_mb": None,
        "threads": threading.active_count(),
        "handles": None,
    }
    if sys.platform != "win32":
        from 工具包 import 进程内存

        量 = 进程内存.看()
        if 量:
            指标["rss_mb"], 指标["private_mb"] = 量
        try:
            指标["handles"] = len(os.listdir("/dev/fd"))
        except OSError:
            pass
        return 指标
    try:
        # 独立 WinDLL 实例并声明 64 位 HANDLE 原型：默认 c_int 会把
        # GetCurrentProcess 的伪句柄截成 32 位，调用全部静默失败。
        wt = ctypes.wintypes
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetCurrentProcess.restype = wt.HANDLE
        kernel32.GetCurrentProcess.argtypes = []
        kernel32.GetProcessHandleCount.restype = wt.BOOL
        kernel32.GetProcessHandleCount.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
        当前进程 = kernel32.GetCurrentProcess()
        计数 = _进程内存计数EX()
        计数.cb = ctypes.sizeof(_进程内存计数EX)
        get_mem = getattr(kernel32, "K32GetProcessMemoryInfo", None)
        if get_mem is None:
            get_mem = ctypes.WinDLL("psapi").GetProcessMemoryInfo
        get_mem.restype = wt.BOOL
        get_mem.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.DWORD]
        if get_mem(当前进程, ctypes.byref(计数), 计数.cb):
            指标["rss_mb"] = round(计数.WorkingSetSize / (1024 * 1024), 1)
            私有字节 = 计数.PrivateUsage or 计数.PagefileUsage
            指标["private_mb"] = round(私有字节 / (1024 * 1024), 1)
        句柄数 = ctypes.wintypes.DWORD(0)
        if kernel32.GetProcessHandleCount(当前进程, ctypes.byref(句柄数)):
            指标["handles"] = int(句柄数.value)
    except Exception:
        记录当前异常()
    return 指标


class 自动化机器人:
    """为单个用户提供游戏自动化服务的机器人实例"""

    # 监控中心按秒轮询数据库，而任务线程写入心跳日志也可能恰好落在
    # 同一秒。保留一个很短的宽限，避免在“下一条心跳正在提交”的竞态
    # 窗口内误判无心跳并反复重启机器人。
    心跳超时宽限秒数 = 5
    还在截图最多宽限秒 = 300.0
    维护页看几次就再试 = 5      # 每 2 分钟看一次；一个小时最多重开六次、连着不成会歇半小时，不会一直点
    云层看几次就切 = 5          # 停机后一直停在匹配/回营的云层：10 分钟切一次
    没动几次就启动 = 4          # 复核每 2 分钟一次，连着 4 次跟上次一样＝8 分钟没人碰
    # 安全待命只读等待的总时长上限。战斗永不结束、页面一直未知或回营
    # 尝试耗尽时，不能无限等待：到上限后最多尝试一次上下文提供的
    # “安全重启游戏应用”（仅在确认不在前台时走 ADB am start 安全拉回前台，
    # 严禁 force-stop/kill，也不点画面），仍未恢复就写 [严重] 日志并安全停止线程。
    安全待命总时长上限秒 = 15 * 60.0
    资源趋势日志间隔秒 = 1800.0
    错误日志最大字节 = 5 * 1024 * 1024

    def _记录进程资源趋势(self, 上下文=None, *, 强制: bool = False) -> bool:
        """每 30 分钟节流记录一次当前进程 RSS/私有内存、线程数与句柄数。"""
        现在 = time.monotonic()
        上次 = float(getattr(self, "_上次资源趋势时间", 0.0) or 0.0)
        if not 强制 and 上次 > 0.0 and 现在 - 上次 < float(self.资源趋势日志间隔秒):
            return False
        self._上次资源趋势时间 = 现在
        try:
            指标 = _采集进程资源指标()
            片段 = []
            if 指标.get("rss_mb") is not None:
                片段.append(f"RSS={指标['rss_mb']:.1f}MB")
            if 指标.get("private_mb") is not None:
                片段.append(f"私有内存={指标['private_mb']:.1f}MB")
            if 指标.get("threads") is not None:
                片段.append(f"线程={指标['threads']}")
            if 指标.get("handles") is not None:
                片段.append(f"句柄={指标['handles']}")
            from 工具包 import 模拟器重开

            模拟器占 = 模拟器重开.占多少MB(getattr(getattr(上下文, "设备", None), "adb路径", ""))
            if 模拟器占 is not None:
                片段.append(f"模拟器={模拟器占:.0f}MB")
            消息 = "[系统观测] 进程资源趋势：" + "，".join(片段)
            日志函数 = getattr(上下文, "置脚本状态", None) if 上下文 is not None else None
            if callable(日志函数):
                日志函数(消息)
            else:
                self.记录日志(消息)
            return True
        except Exception:
            记录当前异常()
            return False

    def _获取错误日志路径(self) -> str:
        """返回基于数据库目录的 robot-error.log 绝对路径，避免依赖当前工作目录。"""
        数据库路径 = getattr(getattr(self, "数据库", None), "文件路径", None)
        if not 数据库路径 or str(数据库路径) == ":memory:":
            数据库路径 = 任务数据库.默认数据库路径()
        目录 = os.path.dirname(os.path.abspath(str(数据库路径))) or os.path.abspath(".")
        os.makedirs(目录, exist_ok=True)
        return os.path.join(目录, "robot-error.log")

    def _写入未处理异常日志(self, 诊断信息: str) -> str | None:
        """把未捕获异常追加到数据库同目录的 robot-error.log（绝对路径）。

        超过大小上限时把旧文件改名为 robot-error.<时间戳>.log 再写新文件；
        不使用 RotatingFileHandler 的 backupCount，绝不自动删除旧日志。
        """
        try:
            日志路径 = self._获取错误日志路径()
            try:
                if os.path.getsize(日志路径) >= int(self.错误日志最大字节):
                    根, 扩展名 = os.path.splitext(日志路径)
                    归档路径 = f"{根}.{time.strftime('%Y%m%d_%H%M%S')}{扩展名}"
                    if not os.path.exists(归档路径):
                        os.replace(日志路径, 归档路径)
            except OSError:
                pass
            with open(日志路径, "a", encoding="utf-8") as 日志文件:
                日志文件.write(
                    f"{time.strftime('%Y-%m-%d %H:%M:%S')} [ERROR] "
                    + 诊断信息.rstrip("\r\n") + "\n"
                )
            return 日志路径
        except OSError:
            return None

    def __init__(self, 消息队列: queue.Queue, 数据库: 任务数据库, 日志队列: queue.Queue):
        # 基础属性
        self.消息队列 = 消息队列  # 用来给监控中心发送消息
        self.数据库 = 数据库
        self.日志队列 = 日志队列

        self.继续事件 = threading.Event()
        self.停止事件 = threading.Event()
        # 启动/停止互斥：防止“停止中”旧线程未退出时新启动清掉共享停止事件，
        # 把旧线程“复活”成与新线程并发控制同一模拟器（rc186 双线程事故）。
        self._启停锁 = threading.RLock()
        self.停止事件.set()  # 目前未启动线程,处于停止状态
        self.停止原因 = "未启动"
        self._最近心跳续期: tuple[float, float, str] | None = None
        self._自动休息连续工作起始时间: float = 0.0

        self.op: ADB屏幕

    def _旧任务线程仍存活(self) -> bool:
        主线程 = getattr(self, "主线程", None)
        try:
            return bool(
                主线程 is not None
                and 主线程 is not threading.current_thread()
                and 主线程.is_alive()
            )
        except Exception:
            记录当前异常()
            return False

    def 启动(self, 只识别: bool = False, 只看: bool = False):
        启停锁 = getattr(self, "_启停锁", None)
        if 启停锁 is None:
            启停锁 = threading.RLock()
            self._启停锁 = 启停锁
        if not 启停锁.acquire(timeout=0.5):
            raise RuntimeError("任务正在停止中（等待上一轮线程退出），请稍后再开始；若长时间（超过约1分钟）仍显示“停止中”，说明上一轮卡在设备调用里，请重启本程序")
        try:
            if self._旧任务线程仍存活():
                if not self.停止事件.is_set():
                    _安全控制台打印("目前线程未停止,无需再次启动")
                    return
                # 停止事件已置位但旧线程仍在收尾：绝不能 clear 共享停止事件，
                # 否则旧线程会丢失停止信号并与新线程并发操作同一设备。
                raise RuntimeError("上一轮任务线程仍在停止中，请等待其完全退出后再开始；若长时间（超过约1分钟）仍显示“停止中”，说明上一轮卡在设备调用里，请重启本程序")
            if not getattr(self, "_复核启动中", False):
                self._取消重启 = False
            self._启动_已加锁(只识别, 只看)
        finally:
            启停锁.release()

    def _启动_已加锁(self, 只识别: bool = False, 只看: bool = False):
        设置 = self.数据库.获取设置()
        if not (只识别 or 只看) and not self._任务计划顺序(设置):
            raise RuntimeError("没有启用任何任务；请先在任务计划中勾选要运行的任务。")
        包名 = getattr(设置, "部落冲突包名", None) or "com.supercell.clashofclans"
        # 连接页启用自动检测且尚未保存 serial 时，按 CoC 包名和当前前台
        # 状态安全绑定设备；多设备并列时仍要求用户手动确认，禁止猜测。
        允许实体设备 = bool(getattr(设置, "ADB允许实体设备", False))
        if getattr(设置, "ADB自动检测路径", True):
            已保存序列号 = (getattr(设置, "ADB设备序列号", "") or "").strip()
            # 已有设备时沿用已保存/常见目录的 adb；没有设备时交给一键检测
            # 选择模拟器或标准 SDK 的 adb，常见目录里找不到也能继续。
            已解析路径 = ADB设备操作类.解析ADB路径(
                设置.ADB路径,
                自动检测=True,
                允许实体设备=允许实体设备,
            ) if 已保存序列号 else 设置.ADB路径
            校验设备 = ADB设备操作类(
                已解析路径,
                已保存序列号,
                # 路径已经解析完成，但仍要保留自动设备恢复开关；
                # 模拟器重启后 serial 可能从 127.0.0.1:16416 变成
                # emulator-5556，确认在线时需要允许唯一候选接管。
                自动检测路径=True,
                允许实体设备=允许实体设备,
            ) if 已保存序列号 else None
            if 校验设备 is not None:
                校验设备.设置目标包名(包名)
                当前设备 = 校验设备.确认在线()
                设备 = 当前设备
                if 当前设备.序列号 != 已保存序列号:
                    self.数据库.记录日志(
                        f"ADB 自动修复失效设备：{已保存序列号} -> {当前设备.序列号}",
                        time.time() + 60,
                    )
            else:
                # 未保存设备时按 MAA 方式一键检测：找到设备、连接端口，
                # 只有能唯一确定游戏所在实例时才自动绑定。
                from 模块.模拟器探测 import 检测并选择

                已解析路径, 设备 = 检测并选择(
                    包名,
                    已解析路径,
                    包含实体设备=允许实体设备,
                )
            设置.ADB路径 = 已解析路径
            设置.ADB设备序列号 = 设备.序列号
            if not getattr(设备, "疑似实体设备", False):
                设置.ADB已确认模拟器 = True
            if isinstance(self.数据库, 任务数据库):
                self.数据库.保存设置(设置, 仅字段={"ADB路径", "ADB设备序列号", "ADB已确认模拟器"})
            else:
                self.数据库.保存设置(设置)
            设备标签 = "实体手机" if getattr(设备, "疑似实体设备", False) else "模拟器"
            self.数据库.记录日志(
                f"ADB 自动绑定{设备标签}：{设备.序列号}；前台 CoC 包名已确认",
                time.time() + 60,
            )
        if not (设置.ADB已确认模拟器 or 允许实体设备) or not 设置.ADB设备序列号:
            raise RuntimeError("请先在“模拟器连接”页选择 ADB 设备、确认目标并保存。")
        # 在创建后台任务前验证路径，避免线程因配置错误静默退出。
        ADB设备操作类.解析ADB路径(
            设置.ADB路径,
            自动检测=getattr(设置, "ADB自动检测路径", True),
            允许实体设备=允许实体设备,
        )
        自动复核 = getattr(self, "_自动启动复核", None)
        启动校验 = 自动复核 or getattr(self, "_手动启动校验", None)
        if callable(启动校验) and not 启动校验():
            return False
        self.数据库.记录日志(
            "开始识别玩家数据" if 只识别 else "开始记录你手动打的战斗，程序不会点任何东西" if 只看 else "开始运行任务计划",
            time.time() + 60,
        )
        if getattr(self, "_取消重启", False):
            raise RuntimeError("启动已被人工取消")
        self._最近心跳续期 = None
        if self.停止事件.is_set():
            self._待识别 = False
            self._只识别, self._只看 = 只识别, 只看
            # 在启动线程前就进入运行态。否则 F1 后初始化期间会短暂显示
            # “暂停中”，且此时按 F2 的暂停可能被上下文初始化重新 set 覆盖。
            if not callable(自动复核):
                self.继续事件.set()
            self.停止事件.clear()
            if callable(启动校验) and not 启动校验():
                self.停止事件.set()
                if getattr(self, "_人工暂停请求", False):
                    self.继续事件.clear()
                return False
            self.停止原因 = ""
            #线程执行完毕后不可重复 start，因此在检测到停止事件后需新建线程实例，用于重新启动任务流程。，所以创建线程操作放在启动里面
            self.主线程 = threading.Thread(
                target=self._任务流程,
                name="任务线程",
                daemon=True
            )
            self.主线程.start()

        else:
            _安全控制台打印("目前线程未停止,无需再次启动")

    def _获取防休眠控制器(self):
        控制器 = getattr(self, "_防休眠控制器", None)
        if 控制器 is None:
            from 模块.防休眠 import 防休眠控制器

            控制器 = 防休眠控制器(日志回调=getattr(self, "置脚本状态", None))
            self._防休眠控制器 = 控制器
        return 控制器

    识别结束原因 = "玩家数据识别结束"
    示范结束原因 = "示范记录结束"

    def 开始识别玩家数据(self) -> None:
        """停着的时候单独读一次（像 MAA 的“干员识别”）：不跑任务计划，读完就停。"""
        self.启动(只识别=True)

    def 开始记录示范(self) -> None:
        """用户自己打，程序只截图记录，按“停止”为止。"""
        self.启动(只看=True)

    @property
    def 示范中(self) -> bool:
        return bool(getattr(self, "_只看", False) and self._旧任务线程仍存活())

    def 打完就识别(self) -> bool:
        """正在打主世界时：记下来，这场打完回到主页读一次，然后接着打。"""
        if not getattr(self, "_主世界刷资源中", False) or self.停止事件.is_set():
            return False
        self._待识别 = True
        return True

    @property
    def 识别中(self) -> bool:
        """单独识别正在跑，或已经排队等这场打完。"""
        单独 = getattr(self, "_只识别", False) and self._旧任务线程仍存活()
        return bool(单独 or getattr(self, "_待识别", False))

    def _识别玩家数据(self, 上下文) -> bool:
        """已在主世界主页时调用：读账号档案，再看一眼游戏里的活动列表，约 30 秒。"""
        from 任务流程.日常 import 更新账号档案, 读取活动

        成功 = 更新账号档案.尝试更新账号档案(上下文)
        if getattr(上下文, "_单独识别", False):
            if not 成功 or getattr(上下文, "页面恢复失败", False):
                上下文.置脚本状态("账号识别未完成，跳过活动页")
                return False
            页 = 上下文.识别点击画面(强制=True)
            if getattr(页, "页面", "") != "主世界主页" or not 检测游戏登录状态任务._可信主世界页(页):
                上下文.置脚本状态("未确认返回主页，跳过活动页")
                return False
        try:
            读取活动.读取(上下文)
        except Exception as 异常:
            上下文.置脚本状态(f"今日活动读取出错，不影响玩家数据：{异常}")
        上下文.置脚本状态("玩家数据识别完成" if 成功 else "玩家数据没读到，请看上面的日志")
        return 成功

    def 暂停(self):
        """标记暂停状态"""
        _安全控制台打印("已暂停")
        self._人工中止自动恢复 = True
        self._人工暂停请求 = True
        self.继续事件.clear()
        self._暂停代数 = getattr(self, "_暂停代数", 0) + 1

    # ---------------------------------------------------------- 有人在模拟器上动手
    def _听真人触摸(self, 上下文) -> None:
        """有人在模拟器上动手就先停下，停手 2 分钟自己接着跑（用户 12/23 19:46 正在玩，程序同时在点）。"""
        旧, self._真人监听 = getattr(self, "_真人监听", None), None
        if 旧 is not None:
            旧.停止()
        self._自动让开, self._听着的上下文 = False, 上下文
        设备 = getattr(self, "设备", None)
        if 设备 is None or getattr(getattr(上下文, "设置", None), "有人在用时让开", False) is not True:
            return
        try:
            from 模块.真人触摸 import 真人触摸监听

            self._真人监听 = 真人触摸监听(
                设备, self._有人动手先让开, self._没人用了接着跑,
                lambda: getattr(self._听着的上下文, "_战斗中", False) is True, 停止事件=self.停止事件)
            self._真人监听.开始()
        except Exception:
            记录当前异常()                                   # 听不了就照旧跑，不能带倒挂机

    def _有人动手先让开(self) -> bool:
        if self.停止事件.is_set() or not self.继续事件.is_set():
            return False
        self._自动让开 = True
        self.继续事件.clear()
        self._暂停代数 = getattr(self, "_暂停代数", 0) + 1       # 没做完的那一步作废，回来重新认画面
        self.记录日志("你在用模拟器，程序先停下让开；停手 2 分钟后自己接着跑", 300)
        return True

    def _没人用了接着跑(self) -> None:
        自动, self._自动让开 = getattr(self, "_自动让开", False), False
        if 自动 and not getattr(self, "_人工暂停请求", False) and not self.停止事件.is_set() and not self.继续事件.is_set():
            self.继续()
            self.记录日志("2 分钟没人碰模拟器，接着跑", 120)

    def 继续(self):
        """清除暂停状态"""
        _安全控制台打印("已继续")
        曾暂停 = not self.继续事件.is_set()
        if not self.停止事件.is_set():
            self._人工中止自动恢复 = False
            self._人工暂停请求 = False
        if 曾暂停 and not self.停止事件.is_set():
            # 暂停时没有任务日志；先延长数据库心跳窗口，再让监控线程
            # 继续判定，避免 F1 刚恢复就被旧日志的截止时间误停。
            self.记录日志("机器人已从暂停状态继续，等待下一条任务心跳", 120)
        self.继续事件.set()

    def 标记人工停止(self):
        """立即标记人工取消；等待线程退出的工作可随后在后台执行。"""
        self._人工中止自动恢复 = True
        self._人工暂停请求 = False
        self.停止事件.set()

    def 停止(self, 停止原因="", 等待=True, 超时: float = 10.0):
        """标记终止状态

        注意：此方法由监控中心调用，用于外部强制停止。
        如果是任务异常导致的停止，线程会自己设置停止事件并退出。
        """
        if 停止原因 in ("界面停止按钮", "手动终止", "控制台关闭", ""):
            self._取消重启 = True
        # 窗口关闭和主入口的 finally 都会尝试清理同一实例；保留最初
        # 的停止原因，避免后续“控制台关闭”覆盖界面停止或真实异常。
        启停锁 = getattr(self, "_启停锁", None)
        if 启停锁 is None:
            启停锁 = threading.RLock()
            self._启停锁 = 启停锁
        # 置停止事件与等待旧线程退出全程持锁：等待期间的“开始”会被拒绝，
        # 不会在 join 窗口内清掉停止事件把旧线程复活。
        with 启停锁:
            self._停止_已加锁(停止原因, 等待, 超时)

    def _停止_已加锁(self, 停止原因="", 等待=True, 超时: float = 10.0):
        原原因 = str(getattr(self, "停止原因", "") or "")
        if self.停止事件.is_set() and 原原因:
            新原因 = str(停止原因 or "").strip()
            if 新原因 in {"控制台关闭", "手动终止", "界面停止按钮"}:
                继续事件 = getattr(self, "继续事件", None)
                if 继续事件 is not None:
                    继续事件.set()
            if 新原因 in {"控制台关闭", "手动终止", "界面停止按钮"} and 原原因 not in self.人工停止原因:
                self.停止原因 = 新原因
                try:
                    self.记录日志(f"收到人工停止请求：{新原因}；取消故障自动重启", 300, "警告")
                except Exception:
                    记录当前异常()
            return
        self.停止原因 = (停止原因 or "外部停止").strip()
        self._待识别 = False
        self.停止事件.set()
        self.继续()
        try:
            self.记录日志(f"收到外部停止请求：{self.停止原因}", 300, "警告")
        except Exception:
            记录当前异常()
        # 等待线程停止,如果未启动则没有主线程属性,加一层判断
        if 等待 and self._旧任务线程仍存活():
            try:
                等待超时 = max(0.1, float(超时))
            except (TypeError, ValueError):
                等待超时 = 10.0
            self.主线程.join(timeout=等待超时)
            if self.主线程.is_alive():
                try:
                    self.记录日志(
                        f"等待任务线程停止超时（{等待超时:g}秒），主线程仍未退出（停止原因：{self.停止原因}）",
                        60,
                        "警告",
                    )
                except Exception:
                    记录当前异常()

    @property
    def 设置(self) -> 玩家设置:
        配置 = self.数据库.获取设置()
        return 配置

    def 续期心跳(self, 超时的时间: float = 60.0, 说明: str = "") -> float:
        """合法长时等待期间定期续期心跳，不刷写数据库/UI日志。

        只有任务线程本身仍在推进等待循环时才会调用此方法；若线程在截图、
        识别或锁竞争中真正卡死，将不再续期，监控中心仍会按原超时阈值判定无心跳。
        """
        if self.停止事件.is_set():
            return 0.0
        if hasattr(self, "继续事件") and not self.继续事件.is_set():
            return 0.0
        try:
            超时秒数 = max(10.0, float(超时的时间 or 60.0))
        except (TypeError, ValueError):
            超时秒数 = 60.0
        当前时间 = time.time()
        self._最近心跳续期 = (当前时间, 当前时间 + 超时秒数, str(说明 or "").strip())
        return 当前时间

    @property
    def 当前状态(self) -> str:
        if self.停止事件.is_set():
            # 停止事件置位只表示已请求停止；主线程仍在收尾时显示“停止中”，
            # 界面与控制器据此拒绝重新开始。
            if self._旧任务线程仍存活():
                return "停止中"
            return "已停止"
        elif not self.继续事件.is_set():
            return "暂停中"
        else:
            return "运行中"

    def 记录日志(self, 日志内容: str, 超时的时间: float = 60, 级别: str = "正常"):
        """记录日志到数据库并通过队列发送到UI
        级别: "正常" | "警告" | "错误"（默认"正常"）。保持原有调用兼容，新增关键字参数 级别。
        """

        # 规范级别取值
        合法级别 = {"正常", "警告", "错误"}
        if 级别 not in 合法级别:
            级别 = "正常"

        # 根据级别为文本添加可解析前缀（仅非“正常”时）
        带级别前缀的内容 = 日志内容
        if 级别 != "正常" and not (日志内容.startswith("[警告]") or 日志内容.startswith("[错误]")):
            前缀 = "[警告]" if 级别 == "警告" else "[错误]"
            带级别前缀的内容 = f"{前缀} {日志内容}"

        # 写入数据库（保持原表结构，内容中包含级别前缀）
        记录时间 = self.数据库.记录日志(
            带级别前缀的内容,
            time.time() + 超时的时间,
        )
        # 新的真实日志已写入，取代先前的长时等待续期心跳。
        self._最近心跳续期 = None

        # 发送到UI日志队列（携带结构化级别，便于实时渲染）
        if self.日志队列:
            try:
                self.日志队列.put_nowait({
                    '内容': f"[{time.strftime('%H:%M:%S')}] {带级别前缀的内容}",
                    '类型': '运行',
                    '级别': 级别,
                    '记录时间': 记录时间,
                })
            except queue.Full:
                # 实时队列只服务 UI；满载时丢弃最旧的实时显示消息，
                # 不能让机器人线程阻塞在日志上。完整记录已经写入 SQLite。
                try:
                    self.日志队列.get_nowait()
                    self.日志队列.task_done()
                    self.日志队列.put_nowait({
                        '内容': f"[{time.strftime('%H:%M:%S')}] {带级别前缀的内容}",
                            '类型': '运行',
                        '级别': 级别,
                        '记录时间': 记录时间,
                    })
                except (queue.Empty, queue.Full):
                    pass

        # Windows 的 time.strftime 使用系统 locale，不能在格式串里放中文字符。
        # 控制台只是辅助输出；即使终端编码异常，也不能中断机器人任务线程。
        try:
            print(
                f"[机器人消息] "
                f"{time.strftime('%Y-%m-%d %H:%M:%S')}: {带级别前缀的内容}"
            )
        except Exception:
            记录当前异常()
        self._按需输出性能统计(超时的时间)

    # rc180 P0：每 N 分钟把各阶段耗时的滚动窗口统计写一行日志，并同步到过夜看板。
    性能统计输出间隔秒 = 300.0

    def _按需输出性能统计(self, 超时秒数=60) -> bool:
        """只在任务线程里、借正常日志的时机顺带输出，不额外续期心跳。"""
        if getattr(self, "_正在输出性能统计", False):
            return False
        主线程 = getattr(self, "主线程", None)
        if 主线程 is None or threading.current_thread() is not 主线程:
            return False
        try:
            from 模块 import 性能计数器 as _性能

            if not _性能.全局计数器.到期需要输出(float(self.性能统计输出间隔秒)):
                return False
            self._正在输出性能统计 = True
            try:
                快照 = _性能.快照()
                摘要 = _性能.格式化摘要(快照)
                # 不能让紧随 120 秒待命心跳的统计行把超时缩短为默认 60 秒。
                self.记录日志(f"[性能统计] 近窗口 平均/p95ms×次数：{摘要}", 超时秒数)
                self._最近性能快照 = {"摘要": 摘要, "阶段": 快照, "更新时间": time.strftime("%H:%M:%S")}
                self._看电脑慢不慢(快照)
                上下文 = getattr(self, "_当前上下文", None)
                if 上下文 is not None:
                    self._更新过夜运行看板(上下文)
            finally:
                self._正在输出性能统计 = False
            return True
        except Exception:
            记录当前异常()
            self._正在输出性能统计 = False
            return False

    def _看电脑慢不慢(self, 快照: dict) -> None:
        """慢了就写一条警告（界面顶上的提醒条会显示），一小时最多一条。查是谁占的要两秒，放后台。"""
        from 模块 import 电脑变慢

        if time.monotonic() - getattr(self, "_上次说电脑慢", float("-inf")) < 电脑变慢.提醒间隔秒:
            return

        def 查():
            try:
                文 = 电脑变慢.看一下(快照)
                if 文 and not self.停止事件.is_set():
                    self._上次说电脑慢 = time.monotonic()
                    self.记录日志(文, 120, "警告")
            except Exception:
                记录当前异常()

        threading.Thread(target=查, name="看电脑慢不慢", daemon=True).start()

    def _任务计划顺序(self, 设置: 玩家设置) -> list[str]:
        """返回规范化的启用任务顺序，顺序完全来自任务计划页面。"""
        顺序 = 规范化任务计划顺序(getattr(设置, "任务计划顺序", None))
        return [任务键 for 任务键 in 顺序 if self._任务是否启用(设置, 任务键)]

    @staticmethod
    def _任务是否启用(设置: 玩家设置, 任务键: str) -> bool:
        """将任务计划中的键映射到实际配置开关。"""
        return 任务计划是否启用(设置, 任务键)

    def _接管启动时战斗(self, 上下文, 检测登录) -> bool:
        """接管机器人启动前已经存在的战斗/结算页。

        已经开始的战斗只等待自然结束；若启动时 OCR 明确看到“战斗开始”
        倒计时，则接管本场下兵，避免机器人启动/重启时把一场尚未部署的
        战斗白白等待到 0%。OCR 无法确认阶段时仍保守等待，不猜测输入。
        """
        if not getattr(上下文, "_启动时已有战斗", False):
            return True
        上下文.置脚本状态(
            "接管启动时已有战斗，跳过任务计划前的主世界/夜世界入口点击"
        )
        if bool(getattr(上下文, "_启动时战斗需要部署", False)):
            from 任务流程.主世界打鱼.进攻 import 进攻任务

            上下文.置脚本状态(
                "启动时战斗仍处于部署阶段，接管本场资源目标识别和下兵"
            )
            if not 进攻任务(上下文).执行():
                上下文.页面恢复失败 = True
                上下文.置脚本状态(
                    "启动时战斗下兵接管失败，禁止继续任务计划和任何入口点击"
                )
                return False
        from 任务流程.主世界打鱼.等待战斗结束并回营 import 等待战斗结束并回营任务

        if not 等待战斗结束并回营任务(上下文).执行():
            上下文.页面恢复失败 = True
            上下文.置脚本状态(
                "启动时已有战斗未能完成回营，禁止继续任务计划和任何入口点击"
            )
            return False
        if getattr(上下文, "页面恢复失败", False) or self.停止事件.is_set():
            return False
        if not 检测登录.执行(首次登录=False):
            上下文.页面恢复失败 = True
            上下文.置脚本状态(
                "启动时战斗回营后未能重新确认连接，停止后续任务"
            )
            return False
        上下文._启动时已有战斗 = False
        上下文._启动时战斗页面 = None
        上下文._入口已进入战斗 = False
        上下文._入口已进入结算 = False
        上下文.置脚本状态("启动时已有战斗已回营，允许继续执行任务计划")
        return True

    def _确保主世界主页面(
            self,
            上下文,
            最少ESC次数: int = 0,
            最大ESC次数: int = 1,
    ) -> bool:
        """关闭弹窗/面板并确认主世界主页后，才允许继续点击。

        主世界资源图标本身可能在城墙面板或资源不足弹窗后面仍然可见，
        因此不能只调用“已经在主世界”的世界判断。先用当前截图确认
        主世界主页；已经在主页时绝不发送 ESC。只有确实不是主页时才
        发送一次 ESC 并立即复核，避免第一次关闭面板后第二次 ESC 把
        游戏退到 Android 启动器。确认失败时设置页面恢复失败标志，
        调用方必须停止后续点击。
        """
        上下文.页面恢复失败 = False
        键盘 = getattr(上下文, "键盘", None)
        按字符按压 = getattr(键盘, "按字符按压", None)
        if not callable(按字符按压):
            上下文.页面恢复失败 = True
            上下文.置脚本状态("无法恢复主世界主页：缺少键盘控制器，停止后续点击")
            return False

        识图引擎 = 模板匹配引擎()
        def 宝石提示遮挡(屏幕图像) -> bool:
            from 模块.检测.页面识别器 import 页面识别器

            if 页面识别器.定位哥布林宝石提示关闭按钮(屏幕图像) is None:
                return False
            关 = getattr(上下文, "_关掉哥布林宝石提示", None)
            if callable(关) and 关() is True:
                return False
            上下文.页面恢复失败 = True
            上下文.置脚本状态(
                "主世界被哥布林10宝石提示遮挡，已安全停止；"
                "不点击宝石或底层任务按钮，请关闭提示后重新启动"
            )
            try:
                上下文.停止事件.set()
            except (AttributeError, TypeError):
                pass
            return True

        def 已确认主世界主页(屏幕图像) -> bool:
            """主页锚点同时命中才算可继续；不执行任何输入。"""
            有家乡进攻按钮, _, _ = 识图引擎.执行匹配(
                屏幕图像,
                "家乡进攻图标.bmp|家乡进攻图标1.bmp|家乡进攻图标2.bmp|家乡进攻图标3.bmp",
                相似度阈值=0.75,
            )
            有主世界资源栏, _, _ = 识图引擎.执行匹配(
                屏幕图像,
                "主世界圣水图标.bmp",
                相似度阈值=0.80,
            )
            return bool(有家乡进攻按钮 and 有主世界资源栏)

        def 页面级确认主世界主页() -> bool:
            """允许世界转场的最后一帧通过页级识别安全确认。

            世界切换任务确认成功后，资源栏模板可能还在一帧过渡画面中
            尚未出现。此时直接发送 ESC 会把安全的转场误判成残留面板，
            导致主世界任务被提前终止。页级识别已经要求主页、主世界和
            足够置信度同时成立，因此只读确认不会扩大点击范围。
            """
            识别 = getattr(上下文, "识别点击画面", None)
            if not callable(识别):
                return False
            try:
                try:
                    结果 = 识别(强制=True)
                except TypeError:
                    结果 = 识别()
                return bool(
                    getattr(结果, "页面", "") == "主世界主页"
                    and getattr(结果, "世界", "") == "主世界"
                    and float(getattr(结果, "可信度", 0.0) or 0.0) >= 0.70
                )
            except Exception as 异常:
                上下文.置脚本状态(f"主世界页级确认暂不可用：{异常}")
                return False

        if 最少ESC次数 <= 0:
            try:
                屏幕图像 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
                if 宝石提示遮挡(屏幕图像):
                    return False
                if 已确认主世界主页(屏幕图像):
                    # 主世界 HUD 锚点会透过详情弹窗继续可见；先处理已确认
                    # 的升级/资源详情窗。关闭器只点经几何和页面证据确认的
                    # 红 X，关闭后必须重新取帧并再次确认主页，不能沿用旧帧。
                    关闭升级详情 = getattr(上下文, "关闭升级详情弹窗", None)
                    if callable(关闭升级详情):
                        try:
                            if 关闭升级详情(屏幕图像):
                                try:
                                    屏幕图像 = 上下文.op.获取屏幕图像cv(
                                        0, 0, 800, 600, 强制刷新=True
                                    )
                                except TypeError:
                                    屏幕图像 = 上下文.op.获取屏幕图像cv(
                                        0, 0, 800, 600
                                    )
                                if 宝石提示遮挡(屏幕图像):
                                    return False
                                if not 已确认主世界主页(屏幕图像):
                                    上下文.页面恢复失败 = True
                                    上下文.置脚本状态(
                                        "升级详情关闭后未在新画面确认主世界主页，禁止启动下一步"
                                    )
                                    return False
                                上下文.置脚本状态(
                                    "已安全关闭主世界详情窗，并以新画面确认主页锚点"
                                )
                            elif getattr(上下文, "页面恢复失败", False):
                                return False
                        except Exception as 异常:
                            上下文.页面恢复失败 = True
                            上下文.置脚本状态(
                                f"主世界详情窗安全复核失败，禁止后续点击：{异常}"
                            )
                            return False
                    # 活动/奖励弹窗会保留主页锚点但吞掉后续点击；先关闭
                    # 明确识别到的右上角红色 X，再处理中央教程提示。
                    # 点空草地收面板时点到了超级兵那口锅，「选超级兵」的窗盖在主页上，四周还露着主页的样子
                    清理卡片 = getattr(上下文, "清理选择卡片弹窗", None)
                    if callable(清理卡片) and 清理卡片(屏幕图像) is True:
                        屏幕图像 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
                    清理活动 = getattr(上下文, "清理主世界活动弹窗", None)
                    清理活动次数 = 0
                    if callable(清理活动):
                        for _ in range(4):
                            if not 清理活动(屏幕图像):
                                break
                            清理活动次数 += 1
                            上下文.脚本延时(180)
                            屏幕图像 = 上下文.op.获取屏幕图像cv(
                                0, 0, 800, 600, 强制刷新=True
                            )
                    if 清理活动次数:
                        if not 已确认主世界主页(屏幕图像):
                            上下文.页面恢复失败 = True
                            上下文.置脚本状态(
                                "活动弹窗关闭后未确认主世界主页，禁止启动下一步"
                            )
                            return False
                        上下文.置脚本状态(
                            f"已关闭{清理活动次数}个主世界活动弹窗，确认页面可操作"
                        )
                    # 主世界锚点可能仍露在教程/活动对话框后面。逐页处理
                    # 已确认的中央气泡；每次点击后强制读取新帧，避免把
                    # 被遮挡的旧主页继续交给进攻入口。
                    清理次数 = 0
                    清理提示 = getattr(上下文, "清理中央游戏提示", None)
                    if callable(清理提示):
                        for _ in range(8):
                            if not 清理提示(屏幕图像):
                                break
                            清理次数 += 1
                            上下文.脚本延时(180)
                            屏幕图像 = 上下文.op.获取屏幕图像cv(
                                0, 0, 800, 600, 强制刷新=True
                            )
                    if 清理次数:
                        if 已确认主世界主页(屏幕图像):
                            上下文.置脚本状态(
                                f"已处理{清理次数}页中央提示，确认回到可操作的主世界主页"
                            )
                            return True
                        上下文.页面恢复失败 = True
                        上下文.置脚本状态(
                            "中央提示处理后未确认主世界主页，禁止启动下一步"
                        )
                        return False
                    上下文.置脚本状态("已确认处于主世界主页，不发送ESC，允许启动下一步任务")
                    return True
                # 世界转场确认成功后，模板可能比主页识别晚一至数帧。
                # 在发送 ESC 前给当前画面一个短暂、无输入的稳定窗口；
                # 没有页级识别器时保持旧的单次安全恢复行为。
                if callable(getattr(上下文, "识别点击画面", None)):
                    for _ in range(6):
                        if 页面级确认主世界主页():
                            上下文.置脚本状态(
                                "页面级识别已确认主世界主页，跳过转场期间ESC"
                            )
                            return True
                        上下文.脚本延时(350)
            except Exception as 异常:
                # 主页截图失败时进入一次受限恢复；后续点击仍会经过安全护栏。
                上下文.置脚本状态(f"主世界主页预检失败，准备单次安全恢复：{异常}")

        for ESC次数 in range(1, max(最少ESC次数, 最大ESC次数) + 1):
            安全返回键 = getattr(上下文, "安全返回键", None)
            if callable(安全返回键):
                if not 安全返回键(f"主页面校验第{ESC次数}次"):
                    return False
            else:
                按字符按压("esc")
            上下文.置脚本状态(f"主页面校验：发送第{ESC次数}次ESC关闭残留面板")
            上下文.脚本延时(450)

            屏幕图像 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
            if 宝石提示遮挡(屏幕图像):
                return False
            if (
                ESC次数 >= 最少ESC次数
                and 已确认主世界主页(屏幕图像)
            ):
                上下文.置脚本状态("已确认处于主世界主页，允许启动下一步任务")
                return True

        上下文.页面恢复失败 = True
        上下文.置脚本状态(
            f"主世界主页校验失败：已发送{最大ESC次数}次ESC，禁止继续点击"
        )
        return False

    @staticmethod
    def _任务步骤保活(上下文, 说明: str) -> None:
        """资源循环每一步由任务线程续期心跳。

        rc186 留证：采集点击后的断线复核、英雄面板收尾和资源 OCR 在
        截图均值约 2 秒的高负载下合计 40~66 秒且不写日志，被监控中心
        判成无心跳。这里只在步骤之间续期；若某一步真正卡死在截图、
        OCR 或 ADB 中，将不再续期，监控中心仍按原阈值判定超时。
        """
        保活 = getattr(上下文, "保活心跳", None)
        if not callable(保活):
            return
        try:
            保活(说明, 超时秒=60.0)
        except TypeError:
            保活(说明)
        except Exception:
            记录当前异常()

    def _断线时恢复游戏连接(self, 上下文, 检测登录) -> bool:
        """在世界任务开始/采集后发现断线弹窗时先完成游戏内重连。

        以前只有一场战斗结束后才调用登录检测。若 CoC 在夜世界主页
        空闲超时，资源收集或打开进攻页会先被点击护栏阻止，随后任务在
        未连接页面上继续尝试并安全失败。这里只在轻量页面识别明确返回
        “断线弹窗”时调用已有的游戏内重连流程；其他未知页面不猜测，
        也不发送 ESC、重启 CoC 或切换 Android 应用。
        """
        识别页面 = getattr(上下文, "识别点击画面", None)
        if not callable(识别页面):
            # 旧测试替身/极简适配器没有页面识别能力时，不凭空判定断线；
            # 正式任务上下文始终提供该接口，实际运行仍然走下方护栏。
            return True
        try:
            识别结果 = 识别页面(强制=True)
        except Exception as 异常:
            上下文.置脚本状态(f"连接状态预检失败，禁止继续输入：{异常}")
            上下文.页面恢复失败 = True
            return False
        if getattr(识别结果, "页面", "") != "断线弹窗":
            return True
        上下文.置脚本状态("任务开始前检测到 CoC 断线弹窗，尝试游戏内重新登入")
        if 检测登录.执行(首次登录=False):
            # 断线输入护栏可能已经留下失败标记；登录检测成功且重新
            # 确认主页后，当前调用方才可以安全继续本任务。
            上下文.页面恢复失败 = False
            上下文.置脚本状态("CoC 断线恢复完成，重新确认当前世界后继续任务")
            return True
        上下文.页面恢复失败 = True
        上下文.置脚本状态("CoC 断线恢复失败，保留游戏前台并停止后续点击")
        return False

    def _战后连续确认主世界主页(self, 上下文, 超时秒: float = 30.0) -> bool:
        """在启动下一轮前用连续新帧确认确实已回到主世界。

        结算页点击回营后，测试服偶尔会先渲染一帧带主页底图的过渡画面。
        单帧命中主页特征会让外层资源循环过早开始 OCR/点击，随后就会把
        结算页描述成“自动开启下一轮”。这里只读取页面识别结果，并要求两帧
        连续的主世界主页；识别不到主页就保持当前画面并让上层安全停止。
        唯一的例外是明确识别到胜利之星敲宝箱页（固定槽位的黄色擀面杖）时，
        按用户规则敲开宝箱。
        """
        页面识别 = getattr(上下文, "识别点击画面", None)
        if not callable(页面识别):
            return True
        try:
            超时秒 = max(2.0, float(超时秒))
        except (TypeError, ValueError):
            超时秒 = 10.0
        停止事件 = getattr(上下文, "停止事件", None)
        截止时间 = time.monotonic() + 超时秒
        连续确认 = 0
        上次状态 = None
        from 任务流程.主世界打鱼 import 奖励宝箱

        已试宝箱 = 0
        while time.monotonic() < 截止时间:
            if 停止事件 is not None and 停止事件.is_set():
                return False
            try:
                try:
                    结果 = 页面识别(强制=True)
                except TypeError:
                    结果 = 页面识别()
            except Exception as 异常:
                连续确认 = 0
                if 上次状态 != "识别异常":
                    上下文.置脚本状态(f"战后主页确认暂时失败，继续等待：{异常}")
                    上次状态 = "识别异常"
                if hasattr(上下文, "脚本延时"):
                    上下文.脚本延时(500)
                continue

            页面 = str(getattr(结果, "页面", "未知") or "未知")
            try:
                可信度 = float(getattr(结果, "可信度", 0.0) or 0.0)
            except (TypeError, ValueError):
                可信度 = 0.0
            if 页面 == "主世界主页" and 可信度 >= 0.50:
                连续确认 += 1
                if 连续确认 >= 2:
                    上下文.置脚本状态(
                        f"战后连续确认主世界主页（置信度{可信度:.2f}），允许下一轮"
                    )
                    return True
            else:
                连续确认 = 0
                if 页面 != 上次状态:
                    上下文.置脚本状态(
                        f"战后主页确认中：当前={页面}，置信度{可信度:.2f}"
                    )
                    上次状态 = 页面
                if 页面 == "宝箱领奖页" and not getattr(上下文, "页面恢复失败", False):
                    清理领奖 = getattr(上下文, "清理宝箱领奖页", None)
                    if callable(清理领奖):
                        try:
                            if 清理领奖():
                                截止时间 = max(截止时间, time.monotonic() + 20.0)
                                continue
                        except Exception as 异常:
                            上下文.置脚本状态(f"战后宝箱领奖页处理异常：{异常}")
                # 实机 rc137：领取胜利之星奖励后才出现敲宝箱页，页面识别为“未知”，
                # 30 秒后进入安全待命。看到宝箱页就按用户规则敲开；会接连掉两个（12/27 00:33）。
                if 页面 == "未知" and 已试宝箱 < 奖励宝箱.一场最多几个:
                    try:
                        图像 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
                        if 奖励宝箱.识别宝箱页(图像) is not None:
                            已试宝箱 += 1
                            奖励宝箱.开启奖励宝箱(上下文)
                            截止时间 = max(截止时间, time.monotonic() + 20.0)
                            continue
                    except Exception as 异常:
                        已试宝箱 = 奖励宝箱.一场最多几个
                        上下文.置脚本状态(f"战后宝箱处理异常，继续原流程：{异常}")
            if hasattr(上下文, "脚本延时"):
                高置信主页 = 连续确认 == 1 and 可信度 >= 0.95 and getattr(结果,"世界",None) == "主世界"
                上下文.脚本延时(250 if 高置信主页 else 500)
        上下文.置脚本状态(
            "战后主页确认超时，禁止开始下一轮；保留当前游戏画面"
        )
        return False

    def _执行主世界刷资源计划(self, 上下文, 检测登录) -> bool:
        self._主世界刷资源中 = True
        try:
            return self._主世界刷资源循环(上下文, 检测登录)
        finally:
            上下文._仓库满了只练手 = False
            self._主世界刷资源中 = False
            self._待识别 = False

    def _主世界刷资源循环(self, 上下文, 检测登录) -> bool:
        上下文.置脚本状态("开始执行主世界打鱼任务,当打满资源时结束本项")
        上下文._待命恢复世界 = "主世界"
        上下文._内层让出外层调度 = False
        # True 还表示“军队未满、稍后重试”等可恢复结果，不能让外层
        # 调度器把所有 True 都当成资源已打满。每次进入资源计划先清零，
        # 只有明确识别到容量已满时才置为 True。
        上下文._资源计划已打满 = False
        # 刷墙面板/资源不足弹窗可能仍覆盖在主世界上；先完成世界转场，
        # 再用主页特征确认，避免把“看起来在主世界”的残留画面当成可进攻页面。
        if not self._进入并确认主世界(
            上下文, "刷资源前", 允许模式选择页=True
        ):
            上下文.页面恢复失败 = True
            上下文.置脚本状态("无法进入主世界，禁止启动进攻")
            return False
        if not self._断线时恢复游戏连接(上下文, 检测登录):
            return False
        主世界战斗选择页 = bool(
            getattr(上下文, "_主世界战斗模式选择页", False)
        )
        if 主世界战斗选择页:
            # 多人模式选择层遮住了部分村庄；即使能读到右侧资源栏，
            # 收集任务的地图点击也可能落在遮罩上。保留该已确认页面，
            # 跳过收集并交给进攻入口的双帧按钮识别安全继续。
            上下文.置脚本状态(
                "确认当前停在主世界战斗模式选择页；跳过被遮挡的收集点击，直接恢复普通对战流程"
            )
        elif (
            self._是否托管模式(上下文)
            and (time.monotonic() - float(getattr(上下文, "_上次主世界收集时间", 0.0) or 0.0)) < 600.0
        ):
            上下文.置脚本状态("托管前置内政近期已处理金矿/采集器收集（或仓库已满），跳过重复收集直接准备进攻")
        elif not self._主世界收集资源(上下文):
            上下文.置脚本状态("主世界资源收集未确认完成，停止后续进攻")
            上下文.页面恢复失败 = True
            return False
        主世界进攻次数 = 0
        快速衔接 = getattr(getattr(上下文, "设置", None), "快速衔接", False) is True
        收集间隔 = 10 if 快速衔接 else 5
        前置可复用时间 = getattr(上下文, "_托管前置资源可复用时间", None)
        上下文._托管前置资源可复用时间 = None
        if (
            self._是否托管模式(上下文)
            and not 主世界战斗选择页
            and 前置可复用时间 is not None
            and 0.0 <= (time.monotonic() - float(前置可复用时间)) <= 25.0
        ):
            上下文._战后资源复用时间 = float(前置可复用时间)
        else:
            上下文._战后资源复用时间 = None
        资源未确认连续次数 = 0
        资源识别恢复轮数 = 0
        资源识别恢复上限 = 3
        while not self.停止事件.is_set():
            记录趋势 = getattr(self, "_记录进程资源趋势", None)
            if callable(记录趋势):
                记录趋势(上下文)
            if not self._模拟器占太多就重开(上下文, 检测登录):
                return False
            if getattr(self, "_待识别", False):
                self._待识别 = False
                self._识别玩家数据(上下文)
            # 收集资源或上一场战后可能新打开英雄详情；进入下一轮资源 OCR
            # 之前重新检查连接并用既有英雄专用关闭器收尾，不能让遮挡页
            # 泄漏到打鱼入口。普通主页上关闭器不发送任何输入。
            self._任务步骤保活(上下文, "主世界资源循环：连接复核")
            if not self._断线时恢复游戏连接(上下文, 检测登录):
                return False
            self._任务步骤保活(上下文, "主世界资源循环：英雄面板收尾")
            if not self._清理残留英雄升级详情(上下文):
                上下文.页面恢复失败 = True
                上下文.置脚本状态(
                    "下一场资源读取前英雄详情未安全关闭，禁止进攻"
                )
                return False
            self._任务步骤保活(上下文, "主世界资源循环：部落竞赛检查")
            if not self._打鱼间隙检查部落竞赛(上下文):
                return False
            if self._刚接到夜世界竞赛任务(上下文) and not self._打竞赛夜世界任务(上下文, 检测登录):
                return False
            self._任务步骤保活(上下文, "主世界资源循环：资源识别")
            配兵设置 = getattr(上下文, "设置", None)
            有竞赛覆盖 = isinstance(
                getattr(上下文, "_部落竞赛配兵配置覆盖", None), dict
            )
            if not 有竞赛覆盖:
                # 竞赛临时换兵后留下的原阵容快照：任务结束就必须按快照恢复，
                # 与“按设置自动配兵”开关无关；没有快照时完全不碰军队配置。
                from 任务流程.军队配置.编辑军队 import 有待恢复竞赛快照

                有竞赛覆盖 = 有待恢复竞赛快照(上下文)
            if not 有竞赛覆盖 and getattr(配兵设置, "是否自适应调整配兵", False):
                try:
                    from 模块 import 账号档案
                    from 模块.学习 import 配兵探索

                    探索态 = 配兵探索.读取探索状态(上下文.数据库)
                    self._补对手强弱(上下文, 探索态)
                    候选 = 配兵探索.候选主世界阵容(
                        账号档案.读取最新(), 配兵探索.生效的超级兵(getattr(self, "数据库", None)))
                    选中 = 配兵探索.选择当前阵容(探索态, "主世界", 候选)
                    # rc248：选完要存回去。以前不存，「锁定最佳」永远是空的，
                    # 「明显更好才换」的规则从没生效，评分差 0.2 就换一套军队，
                    # 每换一次重配 3~6 分钟（12/17 飞龙气球狂暴↔闪电雷龙空军来回换）。
                    配兵探索.保存探索状态(上下文.数据库, 探索态)
                    目标阵容 = str(选中.get("阵容名") or "")
                    if 目标阵容:
                        上下文._主世界当前配兵阵容 = 目标阵容
                        if getattr(配兵设置, "阵容预设", "") != 目标阵容 or not getattr(配兵设置, "是否自动配置军队", False):
                            配兵设置.是否自动配置军队 = True
                            配兵设置.阵容预设 = 目标阵容
                            try:
                                上下文.数据库.保存设置(配兵设置)
                            except Exception as 错误:
                                生命周期.报告失败(self, "保存配兵设置", 错误)
                        # 每场战斗前都输出一行自主学习状态，让用户直观看到当前正在试打/收敛哪套阵容
                        上下文.置脚本状态(
                            f"自主学习[{选中.get('阶段', '探索')}]：{选中['原因']}（自动试打法={'开' if getattr(配兵设置, '自动试打法', False) else '关'}）"
                        )
                except Exception as 异常:
                    上下文.置脚本状态(f"主世界自适应配兵选择异常，沿用原设置：{异常}")
            if (
                not 主世界战斗选择页
                and (
                    有竞赛覆盖
                    or (
                        getattr(配兵设置, "是否自动配置军队", False)
                        and (
                            getattr(配兵设置, "配兵兵种", None)
                            or getattr(配兵设置, "配兵法术", None)
                            or getattr(配兵设置, "配兵攻城", "")
                            or getattr(配兵设置, "阵容预设", "自定义勾选") != "自定义勾选"
                        )
                    )
                )
            ):
                # 每场进攻前核对军队配置：竞赛任务覆盖变化时立即切换，任务结束
                # 后在这同一入口恢复设置中的基准阵容。
                if not 编辑军队任务(上下文).执行():
                    上下文.页面恢复失败 = True
                    return False
            if not 主世界战斗选择页:
                # rc280：升级中的英雄占着出战格时换上空闲英雄（新手号；30 分钟最多一次）
                try:
                    from 任务流程.军队配置 import 出战英雄

                    要补, 原因 = 出战英雄.需要补位(上下文)
                    if 要补:
                        上下文.置脚本状态(f"出战英雄：{原因}，去军队页补上")
                        编辑军队任务(上下文).补齐出战英雄()
                        if getattr(上下文, "页面恢复失败", False):
                            return False
                except Exception as 异常:
                    记录当前异常()
                    上下文.置脚本状态(f"出战英雄补位检查出错，跳过：{异常}")
            if self._可复用战后资源识别(上下文):
                本轮资源识别成功 = True
            else:
                上下文._允许待校准快照落盘 = bool(
                    getattr(上下文, "_待校准资源快照", None)
                )
                try:
                    本轮资源识别成功 = 更新家乡资源状态任务(上下文).执行()
                finally:
                    上下文._允许待校准快照落盘 = False
            当前状态 = 上下文.数据库.获取最新完整状态()
            家乡资源 = self._取已确认家乡资源(当前状态)
            if 家乡资源 is None:
                # 首次运行或 OCR 连续失败时，数据库可能还没有这类状态。
                # 不能把缺失状态当作 0，否则会直接误开战；下一轮重试。
                上下文.置脚本状态(
                    "主世界资源尚未确认，禁止判断资源是否打满和发起进攻；稍后重试"
                )
                资源未确认连续次数 += 1
                # OCR/弹窗卡住时主动清理页面并重新确认主页，避免在同一张
                # 残留画面上无限循环。恢复失败则安全退出，不做任何猜测点击。
                if 资源未确认连续次数 >= 3:
                    上下文.置脚本状态("资源连续3次未确认，重新校验主世界主页")
                    if not self._进入并确认主世界(上下文, "资源识别恢复"):
                        上下文.置脚本状态("资源识别恢复失败，停止后续点击")
                        return False
                    资源未确认连续次数 = 0
                    资源识别恢复轮数 += 1
                    if 资源识别恢复轮数 >= 资源识别恢复上限:
                        请求等待 = getattr(上下文, "请求任务计划等待", None)
                        if callable(请求等待):
                            请求等待(60, "主世界资源连续无法识别")
                        else:
                            上下文.任务计划等待秒 = max(
                                60.0,
                                float(getattr(上下文, "任务计划等待秒", 0.0) or 0.0),
                            )
                            上下文._任务计划等待原因 = "主世界资源连续无法识别"
                        上下文.置脚本状态(
                            "主世界资源连续3轮无法确认；已安全退避60秒，稍后重新检查"
                        )
                        return True
                上下文.脚本延时(1500)
                continue
            资源未确认连续次数 = 0
            资源识别恢复轮数 = 0
            历史峰值 = 上下文.数据库.获取近期家乡资源峰值()
            当前优先级 = getattr(
                getattr(self, "设置", None), "战利品优先级", "均衡"
            )
            from 模块.运行节流与复盘 import 主世界黑油上限

            黑油储存上限 = 主世界黑油上限(上下文.数据库, getattr(
                getattr(self, "设置", None), "黑油储存上限", 500_000
            ))
            已满仓 = 是否目标资源打满(
                家乡资源, 当前优先级, 历史峰值, 黑油储存上限
            )
            当前设置 = getattr(self, "设置", None) or getattr(上下文, "设置", None)
            if getattr(当前设置, "满仓自动顺手刷墙", False) or getattr(当前设置, "开启刷墙", False):
                from 模块.运行节流与复盘 import (
                    尝试满仓顺手刷墙,
                    金水是否达到刷墙阈值,
                )

                # 把刚拍到的视觉进度条占比并入判断，即使旧快照未带占比或 OCR 吞掉首位也能立刻识破圣水/金币爆满
                最近占比 = getattr(上下文, "_最近金水进度条占比", None)
                if isinstance(最近占比, dict) and isinstance(家乡资源, dict):
                    家乡资源 = {**家乡资源, **最近占比}
                阈值比例 = getattr(当前设置, "刷墙资源阈值比例", 90)
                金水达标, _ = 金水是否达到刷墙阈值(
                    家乡资源, 阈值比例=阈值比例, 历史峰值=历史峰值
                )
                # 城墙只消耗金币/圣水：仅当金水确实达到刷墙阈值时才触发顺手刷墙，
                # 不再因仅黑油满仓（已满仓=True）而误触发刷墙。
                # rc183：一次触发后若本轮确有升级、金/水仍在阈值以上，就继续下一批
                # （最多 满仓刷墙最多连续批次 批），刷到阈值以下再开战；否则满仓那一边
                # 的战利品白打。任一批未升级（无工人/资源不足/护栏中止）立即停止。
                单次上限配置 = int(getattr(当前设置, "单次顺手刷墙上限", 0) or 0)
                最大连续批次 = 50 if 单次上限配置 <= 0 else self.满仓刷墙最多连续批次
                顺手刷墙批次 = 0
                while (
                    金水达标
                    and 顺手刷墙批次 < 最大连续批次
                    and not self.停止事件.is_set()
                    and not getattr(上下文, "页面恢复失败", False)
                ):
                    顺手刷墙批次 += 1
                    if not 尝试满仓顺手刷墙(self, 上下文, 家乡资源, 历史峰值):
                        break
                    本批块数 = int(getattr(上下文, "_本次顺手刷墙成功块数", 0) or 0)
                    try:
                        if not 更新家乡资源状态任务(上下文).执行():
                            上下文.置脚本状态(
                                f"满仓刷墙第{顺手刷墙批次}批后资源更新失败，停止连续刷墙"
                            )
                            break
                        最新状态 = 上下文.数据库.获取最新完整状态()
                        新资源 = self._取已确认家乡资源(最新状态)
                        if 新资源 is None:
                            上下文.置脚本状态(
                                f"满仓刷墙第{顺手刷墙批次}批后资源未确认，停止连续刷墙"
                            )
                            break
                        家乡资源 = 新资源
                        当前状态 = 最新状态
                        已满仓 = 是否目标资源打满(
                            家乡资源, 当前优先级, 历史峰值, 黑油储存上限
                        )
                    except Exception:
                        记录当前异常()
                        break
                    if 本批块数 <= 0:
                        break
                    金水达标, 命中说明 = 金水是否达到刷墙阈值(
                        家乡资源, 阈值比例=阈值比例, 历史峰值=历史峰值
                    )
                    if 金水达标:
                        上下文.置脚本状态(
                            f"满仓刷墙第{顺手刷墙批次}批后仍达阈值（{', '.join(命中说明)}），继续下一批"
                        )
                    else:
                        上下文.置脚本状态(
                            f"满仓刷墙共{顺手刷墙批次}批，金币/圣水已降到阈值以下，开始进攻"
                        )
            上下文._仓库满了只练手 = False
            if 已满仓:
                self._满仓就地练(上下文)
            if 已满仓 and self._满仓继续打鱼(上下文, "主世界"):
                # 三样都满才算：只有要抢的那一样满了，别的还装得下。为竞赛打的有些要抢够数，照旧看钱。
                上下文._仓库满了只练手 = getattr(self, "_满仓动作覆盖", None) != 只为竞赛 and bool(
                    是否目标资源打满(家乡资源, "均衡", 历史峰值, 黑油储存上限))
            elif 已满仓 and self._满仓继续下一项():
                上下文._资源计划已打满 = False
                上下文._本项请求等待秒 = 300.0
                上下文.置脚本状态(
                    f"战利品优先级[{当前优先级}]对应资源已接近已知储存容量；"
                    "按设置跳过主世界打鱼，直接进行下一项任务（5 分钟后再复查主世界资源）"
                )
                return True
            elif 已满仓:
                上下文._资源计划已打满 = True
                上下文.置脚本状态(
                    f"战利品优先级[{当前优先级}]对应资源已接近已知储存容量；"
                    "按设置进入资源满仓处理，不再启动下一场进攻。"
                )
                上下文.置脚本状态("资源已打满,结束循环家乡打鱼")
                return True

            if not 本轮资源识别成功:
                上下文.置脚本状态(
                    "本轮资源 OCR 失败，继续使用上一份已确认资源快照；不覆盖数据库"
                )

            # 保存本场战斗开始前的资源，回营后再读取一次，形成近似净变化。
            # 该数据用于诊断“目标资源少/摧毁率低/战斗未成功”等问题。
            上下文._最近存在合法消耗 = False
            上下文._资源待校准 = False
            上下文.本场战前资源 = dict(当前状态.状态数据.get("家乡资源", {}))
            已回营 = 快速衔接 and getattr(上下文, "_本次已打过一场", False)
            上下文.脚本延时(250 if 已回营 else random.randint(500, 3000))
            # 用户 2026-12-12：开机要快。玩家数据只在用户按“开始识别”时读；
            # 铸造活动等小事等第一场打完再做，不耽误开打。
            if getattr(上下文, "_本次已打过一场", False):
                from 任务流程.日常 import 每日领取

                上下文._进攻前资源已变 = False
                每日领取.顺手做一遍(上下文, 上下文.本场战前资源, 历史峰值)
                if 上下文._进攻前资源已变:
                    continue  # 收了宝库：重新读一次资源，免得算错本场收益
                if getattr(getattr(self, "设置", None), "是否自动炼金转换", False):
                    from 任务流程.日常 import 炼金转换

                    if 炼金转换.尝试转换(上下文, 上下文.本场战前资源, 历史峰值):
                        continue  # 资源变了，重新读一次再打，免得算错本场收益
            if getattr(getattr(self, "设置", None), "是否自动使用战斗糕点", False) or getattr(
                getattr(self, "设置", None), "是否自动使用其他零食", False
            ):
                from 任务流程.日常 import 战斗糕点

                允许其他 = bool(getattr(getattr(self, "设置", None), "是否自动使用其他零食", False))
                满仓 = 战斗糕点.资源都满了(上下文.本场战前资源, 历史峰值)
                if (not 满仓) or 允许其他:
                    战斗糕点.尝试使用战斗糕点(上下文, 允许其他零食=允许其他, 资源已满=满仓)
            if getattr(self, "_待识别", False):
                continue  # 还在主页就按了“开始识别”：先读再打
            本场战斗成功 = 主世界打鱼任务(上下文).执行()
            # 主世界入口明确发现军队容量未满时，这不是一场已经结束的
            # 战斗。不能进入下面的战后 OCR/资源净变化流程，也不能把
            # 半满兵栏再次带入下一场；把状态提升为本次资源计划已安全
            # 完成，由外层任务计划按请求的 60 秒冷却重新检查。
            if getattr(上下文, "_军队未满待机", False):
                上下文._军队未满待机 = False
                请求等待 = getattr(上下文, "请求任务计划等待", None)
                if callable(请求等待):
                    请求等待(60, "军队容量未满")
                else:
                    上下文.任务计划等待秒 = max(
                        60.0,
                        float(getattr(上下文, "任务计划等待秒", 0.0) or 0.0),
                    )
                    上下文._任务计划等待原因 = "军队容量未满"
                上下文.置脚本状态(
                    "军队容量未满，本轮未发起战斗；等待训练完成后重新检查"
                )
                return True
            # 进攻任务发现画面未就绪时会安全停止，而不是猜测性点击、
            # 发送 ESC 或继续进入登录恢复。这里必须立刻返回，避免在
            # 战斗/过渡画面上又执行下一轮主页检测。
            if getattr(上下文, "页面恢复失败", False) or self.停止事件.is_set():
                上下文.置脚本状态(
                    "本场画面未确认可安全继续，已停止刷资源循环并保留游戏前台"
                )
                return False
            if not 本场战斗成功:
                # 回营任务失败时绝不能把结算页/战斗页当作主世界，
                # 否则下面的“到循环头”会再次点击进攻入口并卡死在结果页。
                上下文.页面恢复失败 = True
                上下文.置脚本状态(
                    "本场战斗未确认回到主世界，禁止开始下一轮；"
                    "保留当前游戏画面等待人工处理"
                )
                return False
            if 本场战斗成功 and not self.停止事件.is_set():
                # 主世界打鱼任务内部已经做过一次回营确认，但外层资源循环
                # 仍然不能把“子任务返回 True”当成“当前画面就是主页”。
                # 真实测试服会在结算按钮点击后短暂露出主页底图、结算遮罩
                # 或过渡帧；如果此时直接进入下一轮，表现就是“结算页直接
                # 开启下一场”。这里在下一轮资源 OCR/入口点击之前再做一层
                # 连续两帧主页确认。没有页面识别接口的旧测试上下文保持原
                # 有行为，真实运行上下文始终具备该接口。
                页面识别 = getattr(上下文, "识别点击画面", None)
                if callable(页面识别):
                    if not self._战后连续确认主世界主页(上下文):
                        上下文.页面恢复失败 = True
                        上下文.置脚本状态(
                            "战斗任务已返回但未连续确认主世界主页，"
                            "禁止进入下一轮并保留当前游戏画面"
                        )
                        return False
                # 雷电的 Android 系统日志显示：上一场大量截图/连点后立刻
                # 打开下一场，guest 会短暂失去响应，LMKD 会杀掉 CoC 并回到
                # 启动器。先释放大截图、给游戏和模拟器 10 秒稳定窗口；
                # 这不是盲等，期间不再运行 OCR/YOLO/ADB 输入。
                for 属性名 in (
                    "_战斗开始兵栏画面", "_本场对手基地画面", "_战斗结束截图", "_点击识别截图",
                    "_部署红色掩码", "当前兵栏清单",
                ):
                    setattr(上下文, 属性名, None)
                gc.collect()
                进度 = getattr(上下文, "_本场主世界进度", None)
                if getattr(上下文, "_搜索阶段自然回营", False) or (
                    进度 is not None and 进度.排除统计
                ):
                    上下文._战后资源复用时间 = None
                    上下文.置脚本状态("本轮未完成有效进攻，跳过首战计数和战后收益统计")
                    到期任务 = self._存在已到检查点的外层任务(上下文)
                    if 到期任务 is not None:
                        上下文._内层让出外层调度 = True
                        上下文.置脚本状态(f"外层任务[{到期任务}]已到检查点，回营后安全让出")
                        return True
                    if getattr(self, "_满仓动作覆盖", None) == 只为练手:
                        return True                    # 只是练手，没搜到人就不耗着
                    self._检查并执行自动休息(上下文, 来源="主世界战局间隙")
                    continue
                上下文._本次已打过一场 = True
                # 连续打鱼可能整晚不退出内层循环，回营后也检查一次按日去重的早报。
                self._检查晨间自动早报(上下文)
                # 等着识别时不用歇：接下来不会马上开打。
                暂停秒 = 0 if getattr(self, "_待识别", False) else self._战后还要歇几秒(上下文)
                上下文._刚回营读资源 = True      # 读之前先看数字停住没有，不靠歇得久
                上下文.置脚本状态(
                    f"战后稳定窗口：已释放截图缓存，暂停{暂停秒:.1f}秒避免模拟器无响应杀掉游戏"
                )
                if 暂停秒 > 0:
                    上下文.脚本延时(int(暂停秒 * 1000))
                if self.停止事件.is_set():
                    return False
                # 战后稳定窗口期间 CoC 可能弹出“因闲置过久而中断连接”。
                # 资源 OCR 对该弹窗拿不到数字，某些 OCR 后端还会抛出
                # ``object of type 'int' has no len()``；先做游戏内断线
                # 恢复，再读取资源，避免把断线弹窗当资源页处理。
                if not self._断线时恢复游戏连接(上下文, 检测登录):
                    return False
                战后资源识别成功 = 更新家乡资源状态任务(上下文).执行()
                战后状态 = 上下文.数据库.获取最新完整状态()
                战后资源 = self._取已确认家乡资源(战后状态)
                战前资源 = getattr(上下文, "本场战前资源", {})
                if getattr(上下文, "_最近存在合法消耗", False):
                    无消耗负跳变字段 = []
                else:
                    from 任务流程.更新主世界账号资源状态 import 检测无消耗大幅负跳变

                    无消耗负跳变字段 = 检测无消耗大幅负跳变(战前资源, 战后资源)
                if (
                    战后资源识别成功
                    and 战后资源
                    and 战前资源
                    and (
                        not self._资源快照变化可信(战前资源, 战后资源)
                        or 无消耗负跳变字段
                    )
                ):
                    # OCR 可能把结果页/过渡帧的数字识别成一组“完整但
                    # 错位”的资源。不能因为字段齐全就写出数百万级负收益，
                    # 否则下一轮会错误判断资源状态。恢复战前已确认快照，
                    # 让下一轮在稳定主世界重新采集。
                    恢复资源 = dict(战前资源)
                    恢复资源["金币"] = int(恢复资源.get("金币", 0) or 0)
                    恢复资源["圣水"] = int(恢复资源.get("圣水", 0) or 0)
                    恢复资源["黑油"] = int(恢复资源.get("黑油", 0) or 0)
                    恢复资源["总资源"] = 恢复资源["金币"] + 恢复资源["圣水"]
                    恢复资源["识别成功"] = True
                    上下文._资源待校准 = True
                    if 无消耗负跳变字段:
                        上下文._待校准资源快照 = dict(战后资源)
                    上下文.数据库.更新状态(
                        "家乡资源", 恢复资源
                    )
                    上下文.置脚本状态(
                        "战后资源 OCR 与战前快照差异异常（或无消耗大幅负跳变），"
                        "已恢复战前资源并标记待校准；本场净变化暂不记录，下一轮重新识别"
                    )
                    战后资源识别成功 = False
                    战后资源 = None
                if (
                    not 战后资源
                    or not 战后资源识别成功
                    or getattr(上下文, "_资源待校准", False)
                ):
                    上下文.置脚本状态(
                        "战后资源 OCR 未确认或待校准，本场资源净变化暂不记录；禁止用异常值覆盖真实数据"
                    )
                    主世界进攻次数 += 1
                    if 主世界进攻次数 % 收集间隔 == 0:
                        if not self._主世界收集资源(上下文):
                            上下文.置脚本状态("战后资源收集未确认完成，停止后续进攻")
                            上下文.页面恢复失败 = True
                            return False
                    if not 检测登录.执行():
                        return False
                    到期任务 = self._存在已到检查点的外层任务(上下文)
                    if 到期任务 is not None:
                        上下文._资源计划已打满 = False
                        上下文._内层让出外层调度 = True
                        上下文.置脚本状态(
                            f"外层任务[{到期任务}]已到检查点，主世界打鱼本场结束后安全让出回外层调度"
                        )
                        return True
                    上下文.置脚本状态("进攻完毕，资源未确认，回到循环头重试")
                    self._检查并执行自动休息(上下文, 来源="主世界战局间隙")
                    if self.停止事件.is_set():
                        return False
                    continue
                净变化 = {
                    资源: int(战后资源.get(资源, 0) or 0) - int(战前资源.get(资源, 0) or 0)
                    for 资源 in ("金币", "圣水", "黑油")
                }
                上下文.数据库.更新状态(
                    "战斗资源分析",
                    {
                        "目标战利品": getattr(上下文, "本场目标战利品", {}),
                        "战前资源": 战前资源,
                        "战后资源": 战后资源,
                        "本场净变化": 净变化,
                        "说明": "净变化为近似值，可能包含收集、升级或其他消耗",
                    },
                )
                上下文.置脚本状态(
                    f"本场资源净变化：金币 {净变化['金币']:+d}，圣水 {净变化['圣水']:+d}，黑油 {净变化['黑油']:+d}"
                )
                self._记录阵容收益(上下文, 净变化)
                from 数据库 import 今日统计
                if not 今日统计.记录收益(上下文.数据库, 净变化):
                    上下文.置脚本状态("本场资源净变化读数不可信，不计入今日收益")
                else:
                    self._记录实际进账(上下文, 净变化)
                # 战后 OCR 已确认且无待校准：循环头在短时间内可直接复用。
                上下文._战后资源复用时间 = time.monotonic()
            主世界进攻次数 += 1
            本场已周期收集 = False
            if 主世界进攻次数 % 收集间隔 == 0:
                # 收集会改变资源，战后读数作废，循环头重新 OCR。
                上下文._战后资源复用时间 = None
                本场已周期收集 = True
                if not self._主世界收集资源(上下文):
                    上下文.置脚本状态("周期资源收集未确认完成，停止后续进攻")
                    上下文.页面恢复失败 = True
                    return False
            轻量复核 = getattr(检测登录, "战后轻量复核", None)
            if 本场战斗成功 and (快速衔接 or not 本场已周期收集) and callable(轻量复核):
                登录已确认 = 轻量复核()
            else:
                登录已确认 = 检测登录.执行()
            if not 登录已确认:
                return False
            到期任务 = self._存在已到检查点的外层任务(上下文)
            if 到期任务 is not None:
                上下文._资源计划已打满 = False
                上下文._内层让出外层调度 = True
                上下文.置脚本状态(
                    f"外层任务[{到期任务}]已到检查点，主世界打鱼本场结束后安全让出回外层调度"
                )
                return True
            if self._是否托管模式(上下文):
                让出原因 = None
                try:
                    from 模块 import 托管巡检日志

                    根目录 = getattr(上下文, "_托管巡检根目录", None)
                    临近完工, 完工说明, _ = 托管巡检日志.检查实验室是否临近完工(根目录=根目录)
                    if 临近完工:
                        让出原因 = 完工说明
                    else:
                        from 任务流程.日常 import 日常公共
                        from 任务流程.日常.保持不闲 import 保持不闲任务

                        不闲 = 保持不闲任务(上下文)
                        # rc302：工人、实验室有空出来的才回外层。以前只看资源涨没涨，账本里一有
                        # 「资源不足」就每打一场都回外层走一圈（确认主页三遍、查刷墙、读资源），
                        # 工人明明 0/5 升不了，每场白花 37 秒。
                        现场说明 = 不闲._现场多出空闲工人(日常公共.读取任务记录(上下文.数据库, "keep_busy"))
                        if 现场说明:
                            让出原因 = f"工人空出来了：{现场说明}"
                            self._工人刚空出来 = time.time()
                        elif 不闲._资源不足项现在能动(根目录):
                            当前状态 = 上下文.数据库.获取最新完整状态()
                            现资源 = self._取已确认家乡资源(当前状态)
                            可复查, 复查说明 = 托管巡检日志.检查资源不足是否可复查(
                                现资源, 根目录=根目录, 建筑最小金水增量=不闲._值得重查的增量())
                            if 可复查:
                                让出原因 = 复查说明
                except Exception:
                    记录当前异常()
                    让出原因 = None
                单批上限 = int(
                    getattr(上下文, "_托管本轮主世界单批上限", None)
                    or self.托管主世界单批最大场次
                )
                if 让出原因 is None and 主世界进攻次数 >= 单批上限:
                    让出原因 = f"托管主世界本批已打 {主世界进攻次数}/{单批上限} 场，回到循环头复查障碍物/收菜/工人/研究所"
                if 让出原因 is None:
                    要换 = self._要换去()
                    if 要换 is not None:
                        让出原因 = f"{要换[1]}，这一场打完就换号"
                if 让出原因 is not None:
                    上下文._资源计划已打满 = False
                    上下文._内层让出外层调度 = True
                    上下文.置脚本状态(f"托管节律让出：{让出原因}")
                    return True
            if self._是否托管模式(上下文):
                self._提前准备(上下文, max(0, int(getattr(上下文, "_托管本轮主世界单批上限", None) or self.托管主世界单批最大场次) - 主世界进攻次数))
            上下文.置脚本状态("进攻完毕,到循环头")
            self._检查并执行自动休息(上下文, 来源="主世界战局间隙")
            if self.停止事件.is_set():
                return False
        return False

    def _战后稳定暂停秒(self, 上下文) -> float:
        """战后稳定窗口（rc183 起可配，默认 3 秒；旧版固定 10 秒，雷电 LMKD 期间设置）。"""
        try:
            秒 = float(getattr(getattr(上下文, "设置", None), "战后稳定暂停秒", 3) or 0)
        except (TypeError, ValueError):
            秒 = 3.0
        return max(0.0, min(30.0, 秒))

    战后最少静置秒 = 1.0

    def _战后还要歇几秒(self, 上下文) -> float:
        """稳定窗口从确认回到主页那一刻算起，后面几次主页复核用掉的时间一起算进去。

        12/21~12/23 统计：确认回营后复核主页、收尾还要 2 秒多，歇完再另外等 3 秒，每场多等约 2 秒。
        放掉大图后仍至少静置 1 秒；没有这次的回营时刻（或隔太久）就照设置的秒数歇。
        """
        总秒 = self._战后稳定暂停秒(上下文)
        时刻 = getattr(上下文, "_回营确认时刻", None)
        上下文._回营确认时刻 = None
        if not isinstance(时刻, (int, float)):
            return 总秒
        已过秒 = time.monotonic() - 时刻
        if not 0 <= 已过秒 <= 30:
            return 总秒
        return max(min(总秒, self.战后最少静置秒), 总秒 - 已过秒)

    def _可复用战后资源识别(self, 上下文) -> bool:
        """循环头复用上一场战后刚确认的资源 OCR（一次性令牌）。

        仅当：战后 OCR 已确认并写库、距今不超过 ``战后资源复用最长秒``、其间没有
        周期收集、没有合法消耗（刷墙/升级）、没有待校准快照；否则照旧重新 OCR。
        """
        记录时间 = getattr(上下文, "_战后资源复用时间", None)
        上下文._战后资源复用时间 = None
        if 记录时间 is None:
            return False
        try:
            已过秒 = time.monotonic() - float(记录时间)
        except (TypeError, ValueError):
            return False
        if not (0 <= 已过秒 <= self.战后资源复用最长秒):
            return False
        if (
            getattr(上下文, "_最近存在合法消耗", False)
            or getattr(上下文, "_资源待校准", False)
            or getattr(上下文, "_待校准资源快照", None)
        ):
            return False
        上下文.置脚本状态(
            f"复用 {已过秒:.0f} 秒前战后已确认的资源读数，跳过重复资源 OCR"
        )
        return True

    def _存在已到检查点的外层任务(self, 上下文) -> str | None:
        """检查除主世界刷资源外，是否有其他已启用外层任务已到执行检查点。

        仅启用 main_resource（或未配置外层任务键）时始终返回 None，确保连打不中断。
        """
        启用任务 = getattr(上下文, "_启用任务键集合", None)
        if not 启用任务 or len(启用任务) <= 1:
            return None
        候选顺序 = getattr(上下文, "_任务计划当前顺序", None) or tuple(启用任务)
        下次检查表 = getattr(上下文, "_外层任务下次检查时间", None)
        if not isinstance(下次检查表, dict):
            下次检查表 = {}
        本轮已完成 = getattr(上下文, "_本轮已完成任务键", None)
        if not isinstance(本轮已完成, (set, frozenset)):
            本轮已完成 = set()
        现在 = time.monotonic()
        现在时间戳 = time.time()
        托管全包调度中 = bool(getattr(上下文, "_当前处于托管全包调度", False))
        托管已跑前置不闲 = bool(
            self._是否托管模式(上下文)
            and getattr(上下文, "_本轮托管前置已完成保持不闲", False)
        )
        for 任务键 in 候选顺序:
            if 任务键 == "main_resource" or 任务键 not in 启用任务:
                continue
            if 任务键 == "account_hosting" and 托管全包调度中:
                # 正在由 24 小时账号托管内部调度本场主世界打鱼：托管自身尚未写入本轮已完成，
                # 不能在刚打完 1 场时就误判“外层任务[account_hosting]已到检查点”把连打踢出循环。
                continue
            if 托管已跑前置不闲 and 任务键 in {"building", "hero", "research", "keep_busy"}:
                # 本轮托管前置内政已完成工人/研究所检查，外层循环也会直接跳过这些重复入口；
                # 若中途有工人/实验室提前空出，下方托管节律分支会实时唤醒，不必每场踢出循环。
                continue
            if 任务键 == "wall" and self._刚读过工人全忙(上下文, 多久内算新=600.0):
                continue
            if 任务键 == "event":
                if "event" in 下次检查表:
                    if 现在 >= float(下次检查表["event"] or 0.0):
                        return "event"
                    continue
                记录 = None
                获取状态 = getattr(
                    getattr(上下文, "数据库", None), "获取最新完整状态", None
                )
                if callable(获取状态):
                    try:
                        完整 = 获取状态()
                        状态数据 = getattr(完整, "状态数据", None)
                        if isinstance(状态数据, dict):
                            记录 = 状态数据.get("部落竞赛检查记录")
                    except Exception:
                        记录当前异常()
                        记录 = None
                if (
                    isinstance(记录, dict)
                    and float(记录.get("下次检查时间", 0) or 0) > 现在时间戳
                ):
                    continue
                if "event" not in 本轮已完成:
                    return "event"
                continue
            if 任务键 in 下次检查表:
                if 现在 >= float(下次检查表[任务键] or 0.0):
                    return 任务键
                continue
            if 任务键 not in 本轮已完成:
                return 任务键
        return None

    @staticmethod
    def _取已确认家乡资源(状态) -> dict | None:
        """从完整状态中取出可用于决策的家乡资源快照。

        缺失、类型错误或字段不完整都代表“未知”，绝不能隐式变成
        金币/圣水/黑油为 0。这样首次 OCR 失败时不会误开战或误判墙体资源不足。
        """
        数据 = getattr(状态, "状态数据", None)
        资源 = 数据.get("家乡资源") if isinstance(数据, dict) else None
        if not isinstance(资源, dict):
            return None
        必要字段 = ("金币", "圣水", "黑油")
        if any(字段 not in 资源 for 字段 in 必要字段):
            return None
        try:
            return {
                字段: int(资源[字段] or 0)
                for 字段 in 必要字段
            }
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _资源快照变化可信(战前资源: dict, 战后资源: dict) -> bool:
        """过滤完整字段但明显错位的战后资源 OCR。

        一场战斗不会把一个十万级以上主资源截断到原来的三分之一；
        这种模式通常是 OCR 读到了过渡画面或错行数字。战斗过程中不会
        执行建筑升级或宝石消费，因此单个资源出现这种数量级下降也不能
        当作正常消耗。阈值只用于诊断和保护状态，不影响战斗结果，也不
        把正常的小幅消费/收集判为错误。
        """
        try:
            资源名 = ("金币", "圣水", "黑油")
            前 = [int(战前资源.get(资源, 0) or 0) for 资源 in 资源名]
            后 = [int(战后资源.get(资源, 0) or 0) for 资源 in 资源名]
        except (AttributeError, TypeError, ValueError):
            return False
        严重下降 = sum(
            之前 >= 100_000
            and 之后 < 之前 * 0.35
            and 之前 - 之后 >= 100_000
            for 之前, 之后 in zip(前, 后)
        )
        return 严重下降 == 0

    _主世界任务键集合 = frozenset({
        "event", "main_resource", "wall", "building", "hero", "pet", "research",
        "account_hosting", "keep_busy", "capital_donate", "capital_raid", "alchemist",
    })
    夜世界单轮最大连续进攻场次 = 15
    夜世界单轮最大持续秒 = 45 * 60.0
    托管主世界单批最大场次 = 3
    托管夜世界单批最大场次 = 4
    夜世界僵持刷墙零消耗轮次 = 3
    夜世界僵持另一资源无增长场次 = 5

    @staticmethod
    def _是否托管模式(上下文) -> bool:
        from 模块 import 账号模式

        return bool(
            账号模式.允许托管派工人(
                getattr(上下文, "账号模式", 账号模式.大号),
                getattr(上下文, "设置", None),
            )
        )

    def _任务计划包含主世界任务(self, 上下文, 当前设置=None) -> bool:
        """判断当前任务计划是否同时包含任意主世界任务（仅此时启用夜世界单轮让出轮换）。"""
        启用任务 = getattr(上下文, "_启用任务键集合", None)
        if 启用任务 is not None:
            return any(键 in self._主世界任务键集合 for 键 in 启用任务)
        if 当前设置 is not None:
            取顺序 = getattr(self, "_任务计划顺序", None)
            if callable(取顺序):
                try:
                    return any(键 in self._主世界任务键集合 for 键 in 取顺序(当前设置))
                except Exception:
                    记录当前异常()
        return False

    def _执行夜世界内政与发育(
        self,
        上下文,
        *,
        阶段: str = "进夜世界",
        强制升级研究: bool = False,
        清障: bool = True,
    ) -> bool:
        """在已确认夜世界主页时顺序执行：时光钟楼免费加速 → 清夜世界障碍物 → 星空实验室研究 → 建筑大师升级。"""
        设置 = getattr(self, "设置", None) or getattr(上下文, "设置", None)
        开启清障 = bool(清障 and getattr(设置, "是否自动清理障碍物", False) is True)
        开启发育 = bool(getattr(设置, "是否夜世界自动发育", False) is True)
        if not (开启清障 or 开启发育):
            return False

        from 任务流程.日常 import 日常公共
        from 模块 import 托管巡检日志

        根目录 = getattr(上下文, "_托管巡检根目录", None)
        轮次 = int(getattr(上下文, "_托管巡检轮次", 1) or 1)
        try:
            from 模块 import 托管决策脑

            夜到期 = 托管决策脑.扫描到期项目(托管决策脑.读取档案(根目录))
            if set(夜到期.get("到期触发任务键") or ()) & {"night_develop_upgrade", "night_lab_research"}:
                强制升级研究 = True
                上下文.置脚本状态(
                    "托管决策脑：检测到夜世界升级/研究倒计时已到，立即验收并续下一项！"
                )
        except Exception:
            记录当前异常()
        任意推进 = False
        发育 = None
        if 开启发育:
            try:
                from 任务流程.夜世界.夜世界发育 import 夜世界发育任务

                发育 = 夜世界发育任务(上下文)
            except Exception as 异常:
                上下文.置脚本状态(f"夜世界自动发育初始化异常，跳过：{异常}")
                发育 = None

        if 发育 is not None and not self.停止事件.is_set():
            try:
                if 发育.尝试免费钟楼加速():
                    任意推进 = True
            except Exception as 异常:
                上下文.置脚本状态(f"夜世界时光钟楼检查异常，跳过：{异常}")

        if 开启清障 and not self.停止事件.is_set():
            try:
                from 任务流程.日常 import 清理障碍物

                夜清记录 = 日常公共.读取任务记录(self.数据库, 清理障碍物.夜世界任务键)
                if 日常公共.冷却剩余秒(夜清记录) <= 0:
                    上下文._最近夜世界障碍物清理结果 = None
                    夜清成功 = bool(清理障碍物.清理夜世界障碍物(上下文))
                    夜清摘要 = getattr(上下文, "_最近夜世界障碍物清理结果", None) or {}
                    夜清状态 = str(夜清摘要.get("状态") or ("成功" if 夜清成功 else "失败"))
                    夜清原因 = str(夜清摘要.get("原因") or ("清理完成" if 夜清成功 else "清理夜世界障碍物未确认完成"))
                    托管巡检日志.记录巡检事件(
                        上下文,
                        阶段=f"夜世界内政({阶段})",
                        任务键=清理障碍物.夜世界任务键,
                        任务名="清理夜世界障碍物",
                        状态=夜清状态,
                        原因=夜清原因,
                        详情=夜清摘要,
                        需要截图=(not 夜清成功 or 夜清状态 in ("无候选", "无目标", "失败")),
                        轮次=轮次,
                        根目录=根目录,
                    )
                    if 夜清状态 == "成功":
                        任意推进 = True
            except Exception as 异常:
                上下文.置脚本状态(f"清理夜世界障碍物异常，跳过继续：{异常}")

        def 记发育结果(键, 名称, 摘要, 成功):
            状态 = str(摘要.get("状态") or ("成功" if 成功 else "跳过"))
            # 没进菜单的轮次不能推迟停摆计时、冲掉连续失败记录。
            if 状态 in ("跳过(冷却中)", "跳过(模式禁止)"):
                return
            原因 = str(摘要.get("原因") or (f"{名称}已启动" if 成功 else f"未启动{名称}"))
            try:
                from 模块 import 托管决策脑

                托管决策脑.记录事项执行(键, 状态, 原因, 根目录=根目录)
            except Exception:
                记录当前异常()
            try:
                托管巡检日志.记录巡检事件(
                    上下文, 阶段=f"夜世界内政({阶段})", 任务键=键, 任务名=名称,
                    状态=状态, 原因=原因, 详情=摘要, 需要截图=状态 in ("失败", "异常"),
                    轮次=轮次, 根目录=根目录,
                )
            except Exception:
                记录当前异常()

        if 发育 is not None:
            for 键, 名称, 方法, 字段 in (
                ("night_lab_research", "夜世界星空实验室研究", "执行夜世界研究", "_最近夜世界研究结果"),
                ("night_develop_upgrade", "夜世界建筑大师升级", "执行夜世界升级", "_最近夜世界升级结果"),
            ):
                if self.停止事件.is_set():
                    break
                try:
                    setattr(上下文, 字段, None)
                    成功 = bool(getattr(发育, 方法)(强制=强制升级研究))
                    摘要 = getattr(上下文, 字段, None) or {}
                    任意推进 = 任意推进 or 成功
                except Exception as 异常:
                    上下文.置脚本状态(f"{名称}异常，跳过继续：{异常}")
                    成功, 摘要 = False, {"状态": "异常", "原因": type(异常).__name__}
                if self.停止事件.is_set() and not 成功:
                    break
                记发育结果(键, 名称, 摘要 if isinstance(摘要, dict) else {}, 成功)

        return 任意推进

    @staticmethod
    def _记都城巡检(上下文, 键: str, 任务, 做成: bool) -> None:
        """都城两项以前不进巡检账本，几天没做成也没人知道（12/23）。"""
        try:
            from 模块 import 托管决策脑, 托管巡检日志

            原因 = str(getattr(任务, "没进去", "") or "")
            托管巡检日志.记录巡检事件(
                上下文, 阶段="日常福利", 任务键=键, 任务名=托管决策脑.事项中文名表[键],
                状态="失败" if not 做成 else "未命中或失败" if 原因 else "成功", 原因=原因, 需要截图=bool(原因) or not 做成)
        except Exception:
            记录当前异常()

    @staticmethod
    def _已在主世界主页(上下文) -> bool:
        识别 = getattr(上下文, "识别点击画面", None)
        if not callable(识别):
            return False
        try:
            结果 = 识别(强制=True)
            return getattr(结果, "页面", "") == "主世界主页" and float(getattr(结果, "可信度", 0.0) or 0.0) >= 0.7
        except Exception:
            记录当前异常()
            return False

    @staticmethod
    def _清理已知残余面板回主页(上下文) -> bool:
        """切世界前兜底关闭已知无害残余面板（我的军队/战斗模式选择/建造菜单展开），避免误进安全待命。"""
        识别 = getattr(上下文, "识别点击画面", None)
        if not callable(识别):
            return False
        try:
            try:
                结果 = 识别(强制=True)
            except TypeError:
                结果 = 识别()
            页面名 = str(getattr(结果, "页面", "") or "")
        except Exception:
            记录当前异常()
            return False
        if 页面名 in {"主世界主页", "夜世界主页"}:
            return True
        if 页面名 in {"部落战地图", "部落战侦察"}:
            from 任务流程.日常 import 面板工具

            上下文.置脚本状态("有人打开了部落战地图，点「回营」回主页")
            面板工具.从战争地图回主页(上下文, 在地图=True)
            return str(getattr(识别(强制=True), "页面", "") or "") == "主世界主页"
        if 页面名 == "部落都城":
            from 任务流程.日常.都城捐金币 import 都城回家

            上下文.置脚本状态("还停在部落都城，点「回营」回主页")
            return 都城回家(上下文)
        if 页面名 == "选援军面板":
            from 任务流程.主世界打鱼.打开进攻页面 import 打开进攻页面任务

            if not 打开进攻页面任务.关掉选援军面板(上下文, 上下文.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)):
                return False
            return bool(打开进攻页面任务._关闭军队配置页回主页(上下文))
        if 页面名 in {"军队配置页", "主世界战斗模式选择"}:
            from 任务流程.主世界打鱼.打开进攻页面 import 打开进攻页面任务

            上下文.置脚本状态(f"切世界前检测到残留{页面名}，自动安全关闭回主页")
            return bool(打开进攻页面任务._关闭军队配置页回主页(上下文))
        if 页面名 == "多按钮弹窗":
            # rc341：排位的「确认进攻」弹窗没人关，后面三次认不出主页就进安全待命，整个挂机停住。
            from 任务流程.主世界打鱼.打开进攻页面 import 打开进攻页面任务

            取图 = getattr(getattr(上下文, "op", None), "获取屏幕图像cv", None)
            图 = 取图(0, 0, 800, 600, 强制刷新=True) if callable(取图) else None
            if 打开进攻页面任务._取消排位进攻弹窗(上下文, 图):
                上下文.置脚本状态("排位「确认进攻」弹窗还留着，点「取消」退回主页，不消耗进攻次数")
                return bool(打开进攻页面任务._关闭军队配置页回主页(上下文))
        依据 = tuple(getattr(结果, "依据", ()) or ())
        if 页面名 == "建造菜单展开" or (
            页面名 == "未知" and any("建造菜单展开候选" in str(项) for 项 in 依据)
        ):
            from 任务流程.建造菜单公共 import 建造菜单助手

            上下文.置脚本状态("切世界前检测到残留建造菜单展开，自动安全关闭回主页")
            建造菜单助手(上下文)._公共_关闭建造菜单(上下文, ESC说明="切世界前关闭残留建造菜单")
            # 只有真的回到主页才算关掉；以前不管关没关都返回 True，待命里每 13 秒重来一次。
            try:
                try:
                    复核 = 识别(强制=True)
                except TypeError:
                    复核 = 识别()
            except Exception:
                记录当前异常()
                return False
            return str(getattr(复核, "页面", "") or "") in {"主世界主页", "夜世界主页"}
        if 页面名 == "选择卡片弹窗":
            清理卡片 = getattr(上下文, "清理选择卡片弹窗", None)
            return callable(清理卡片) and 清理卡片() is True
        # rc376：12/23 17:08 英雄升级窗被认成别的页面，没走到这里，主页确认了三次都不成，整轮停下。
        # 「关闭误开的窗口」自己会核对升级标题，不是升级窗不会点。
        if 页面名 in {"升级详情弹窗", "活动弹窗", "多按钮弹窗", "未知"}:
            关闭误开 = getattr(上下文, "关闭误开的窗口", None)
            if callable(关闭误开):
                try:
                    # 切世界前和待命收尾时没有英雄任务在跑，误开的英雄详情也一起关。
                    if 关闭误开("切世界前关闭残留详情窗", 允许关英雄详情=True):
                        return True
                except Exception:
                    pass
        if 页面名 in {"活动弹窗", "升级详情弹窗", "多按钮弹窗", "未知"}:
            # 兜底关闭残留的普通建筑/陷阱“信息”详情窗（如 隐形弹簧（5级），页面识别器常归为 活动弹窗，
            # 右上角有大红叉且无宝石/购买/商店按钮），避免反复卡死在待命页。
            try:
                op = getattr(上下文, "op", None)
                取图 = getattr(op, "获取屏幕图像cv", None)
                获取ocr = getattr(上下文, "获取OCR引擎", None)
                图 = 取图(0, 0, 800, 600, 强制刷新=True) if callable(取图) else None
                if 图 is not None and getattr(图, "ndim", 0) == 3:
                    import cv2 as _cv2
                    import re as _re
                    from 任务流程.日常 import 每日领取

                    缩图 = _cv2.resize(图, (800, 600), interpolation=_cv2.INTER_AREA)
                    红叉 = 每日领取.找红叉(缩图)
                    if 红叉 is not None and callable(获取ocr):
                        返回 = 获取ocr()(缩图)
                        项们 = 返回[0] if isinstance(返回, tuple) else 返回
                        全文 = "".join(str(x[1] or "") for x in (项们 or []) if isinstance(x, (list, tuple)) and len(x) >= 2)
                        有等级标题 = bool(_re.search(r"[（(]\s*\d+\s*级\s*[）)]", 全文)) or any(
                            词 in 全文 for 词 in ("隐形弹簧", "弹射能力", "触发半径")
                        )
                        无危险词 = not any(
                            危 in 全文 for 危 in ("宝石", "寶石", "商店", "购买", "購買", "确认", "確認", "立即完成", "城墙戒指", "￥", "$")
                        )
                        if 有等级标题 and 无危险词:
                            上下文.置脚本状态(f"检测到残留建筑/陷阱信息弹窗（{页面名}），安全点击右上角红叉({红叉[0]},{红叉[1]})关闭")
                            安全点 = getattr(上下文, "点击已确认安全按钮", None)
                            if callable(安全点):
                                安全点(int(红叉[0]), int(红叉[1]), 延时=900)
                            return True
            except Exception:
                记录当前异常()
        return False

    def _执行夜世界刷资源计划(self, 上下文, 检测登录) -> bool:
        上下文.置脚本状态("开始执行夜世界打鱼任务,当打满资源时结束本项")
        上下文._待命恢复世界 = "主世界"
        # 夜世界入口暂不可用也是 True（表示安全跳过并退避），不能
        # 误触发外层“资源已打满后退出/待机”分支。
        上下文._资源计划已打满 = False
        self._清理已知残余面板回主页(上下文)
        if not 到夜世界任务(上下文).执行():
            if getattr(上下文, "_夜世界入口暂不可用", False):
                # 入口视觉漏检/转场帧暂不可用是可恢复状态。保持主世界，
                # 让任务计划按请求的退避时间重试；绝不能在主世界继续
                # 执行夜世界收集、资源 OCR 或攻击点击。
                请求等待 = getattr(上下文, "请求任务计划等待", None)
                if callable(请求等待):
                    请求等待(60, "夜世界入口暂不可用")
                else:
                    上下文.任务计划等待秒 = max(
                        60.0,
                        float(getattr(上下文, "任务计划等待秒", 0.0) or 0.0),
                    )
                    上下文._任务计划等待原因 = "夜世界入口暂不可用"
                上下文.页面恢复失败 = False
                上下文.置脚本状态(
                    "夜世界入口本轮未确认，已安全跳过夜世界任务；"
                    "保持主世界，稍后自动重试"
                )
                return True
            上下文.页面恢复失败 = True
            上下文.置脚本状态("进入夜世界失败，禁止继续点击和读取资源")
            return False
        上下文._待命恢复世界 = "夜世界"
        if not self._断线时恢复游戏连接(上下文, 检测登录):
            return False
        if not 收集资源任务(上下文).执行():
            上下文.置脚本状态("夜世界资源收集未确认完成，停止后续进攻")
            上下文.页面恢复失败 = True
            return False
        self._任务步骤保活(上下文, "夜世界资源：采集后连接复核")
        if not self._断线时恢复游戏连接(上下文, 检测登录):
            return False
        self._执行夜世界内政与发育(上下文, 阶段="刷资源前", 强制升级研究=False, 清障=True)
        if not self._夜世界照学习换兵(上下文):
            return False
        夜世界成功进攻次数 = 0
        夜世界资源未确认连续次数 = 0
        夜世界计划开始时间 = time.monotonic()
        连续刷墙零消耗轮次 = 0
        另一资源连续无增长场次 = 0
        上次另一资源跟踪: tuple[str, int] | None = None
        while not self.停止事件.is_set():
            self._任务步骤保活(上下文, "夜世界资源循环：资源识别")
            本轮资源识别成功 = 更新夜世界资源状态任务(上下文).执行()
            当前状态 = 上下文.数据库.获取最新完整状态()
            夜世界资源 = self._取已确认夜世界资源(当前状态)
            if 夜世界资源 is None:
                夜世界资源未确认连续次数 += 1
                上下文.置脚本状态(
                    f"夜世界资源尚未确认（第{夜世界资源未确认连续次数}次），"
                    "禁止判断打满和发起下一场进攻"
                )
                if 夜世界资源未确认连续次数 >= 3:
                    上下文.页面恢复失败 = True
                    上下文.置脚本状态(
                        "夜世界资源连续3次未确认，停止任务并保留当前游戏画面"
                    )
                    return False
                上下文.脚本延时(1500)
                continue
            夜世界资源未确认连续次数 = 0
            if not 本轮资源识别成功:
                上下文.置脚本状态(
                    "本轮夜世界资源 OCR 失败，继续使用上一份已确认资源快照"
                )
            当前设置 = getattr(self, "设置", None) or getattr(上下文, "设置", None)
            当前等级 = getattr(上下文, "_夜世界大本营等级", None)
            if 当前等级 is None:
                当前等级 = getattr(当前设置, "夜世界大本营等级", None)
            获取夜世界峰值 = getattr(上下文.数据库, "获取近期夜世界资源峰值", None)
            夜世界历史峰值 = (
                获取夜世界峰值()
                if callable(获取夜世界峰值)
                else None
            )
            满仓状态 = 夜世界资源满仓状态(
                夜世界资源, 历史峰值=夜世界历史峰值, 等级=当前等级
            )
            满仓判断参数 = {"模式": "夜世界", "等级": 当前等级}
            if 夜世界历史峰值:
                满仓判断参数["历史峰值"] = 夜世界历史峰值
            是否资源打满 = bool(
                满仓状态.get("双满仓", False)
                or 是否夜世界资源打满(夜世界资源, **满仓判断参数)
            )
            夜世界刷墙开启 = bool(getattr(当前设置, "夜世界满仓自动刷墙", False))
            防空跑开启 = bool(getattr(当前设置, "夜世界满仓防空跑", True))
            刷墙结果摘要 = "待命（未达满仓线）"
            刷墙最近块数 = 0
            无可用建筑大师 = False
            未找到城墙 = False
            满墙记忆生效 = False

            from 模块 import 灵活参谋

            刷墙冷却剩余 = max(
                float(getattr(上下文, "_夜世界刷墙安全中止冷却至", 0.0) or 0.0) - time.perf_counter(),
                灵活参谋.歇着(上下文.数据库, "night_wall"))
            if 刷墙冷却剩余 > 0 and 夜世界刷墙开启 and (满仓状态.get("任一满仓", False) or 是否资源打满):
                # rc182：刷墙命中安全护栏后冷却一段时间，避免每轮都重开建造菜单、
                # 撞同一个护栏而永远打不到夜世界（护栏本身仍然生效）。
                刷墙结果摘要 = f"安全中止冷却中（剩余{int(刷墙冷却剩余)}秒）"
                上下文.置脚本状态(f"夜世界满仓自动刷墙{刷墙结果摘要}，本轮跳过刷墙")
            elif (满仓状态.get("任一满仓", False) or 是否资源打满) and 夜世界刷墙开启:
                from 任务流程.建造菜单公共 import 满墙记忆是否有效, 读取满墙记忆

                满墙记忆 = 读取满墙记忆(上下文.数据库, 状态键="夜世界满墙记忆")
                满墙记忆生效, 记忆原因 = 满墙记忆是否有效(
                    满墙记忆,
                    大厅等级=当前等级,
                    资源上限指纹=夜世界历史峰值,
                )
                if 满墙记忆生效:
                    未找到城墙 = True
                    刷墙结果摘要 = f"已跳过（{记忆原因}）"
                    上下文.置脚本状态(
                        f"夜世界满仓自动刷墙跳过：{记忆原因}，不再重复打开建造菜单"
                    )
                else:
                    # 满仓刷墙前，先用刚打满的资源强制复查一次星空实验室研究与建筑大师升级
                    if getattr(当前设置, "是否夜世界自动发育", False) is True:
                        try:
                            from 任务流程.夜世界.夜世界发育 import 钱变多了

                            if self._执行夜世界内政与发育(
                                上下文,
                                阶段="满仓刷墙前",
                                强制升级研究=钱变多了(上下文.数据库),
                                清障=False,
                            ):
                                if 更新夜世界资源状态任务(上下文).执行():
                                    最新状态 = 上下文.数据库.获取最新完整状态()
                                    新资源 = self._取已确认夜世界资源(最新状态)
                                    if 新资源 is not None:
                                        夜世界资源 = 新资源
                                        当前状态 = 最新状态
                                        满仓状态 = 夜世界资源满仓状态(
                                            夜世界资源,
                                            历史峰值=夜世界历史峰值,
                                            等级=当前等级,
                                        )
                        except Exception as 异常:
                            上下文.置脚本状态(f"夜世界满仓前复查建筑/研究异常，继续刷墙：{异常}")
                    优先货币 = None
                    if 满仓状态.get("金币满仓") and not 满仓状态.get("圣水满仓"):
                        优先货币 = "金币"
                    elif 满仓状态.get("圣水满仓") and not 满仓状态.get("金币满仓"):
                        优先货币 = "圣水"
                    上下文.置脚本状态(
                        "夜世界资源触及满仓线，尝试自动升级夜世界城墙消耗溢出资源"
                    )
                    夜世界刷墙任务 = None
                    try:
                        夜世界刷墙任务 = 升级夜世界城墙任务(
                            上下文,
                            优先货币=优先货币,
                            历史峰值=夜世界历史峰值,
                            大厅等级=当前等级,
                        )
                        刷墙成功 = bool(夜世界刷墙任务.执行())
                    except Exception as 异常:
                        刷墙成功 = False
                        刷墙结果摘要 = f"异常跳过：{异常}"
                        上下文.置脚本状态(f"夜世界满仓自动刷墙异常，已安全跳过：{异常}")
                    if (
                        getattr(夜世界刷墙任务, "安全中止", False)
                        or getattr(上下文, "刷墙安全中止", False)
                        or getattr(上下文, "页面恢复失败", False)
                    ):
                        上下文.刷墙安全中止 = True
                        上下文._夜世界刷墙安全中止冷却至 = (
                            time.perf_counter() + self.夜世界刷墙安全中止冷却秒
                        )
                        self._记录夜世界刷墙防空跑状态(
                            上下文,
                            刷墙开启=夜世界刷墙开启,
                            防空跑开启=防空跑开启,
                            当前状态="安全中止",
                            最近结果="命中安全护栏，已中止本轮刷墙",
                        )
                        上下文.置脚本状态(
                            "[安全拦截] 夜世界刷墙触发安全中止，本轮立即停手，不再继续后续判断或打鱼"
                        )
                        return False
                    刷墙最近块数 = int(getattr(夜世界刷墙任务, "已升级块数", 0) or 0)
                    无可用建筑大师 = bool(getattr(夜世界刷墙任务, "无可用建筑大师", False))
                    未找到城墙 = bool(getattr(夜世界刷墙任务, "未找到城墙", False))
                    if 刷墙成功:
                        刷墙结果摘要 = f"已升级 {刷墙最近块数} 块城墙"
                        try:
                            if 更新夜世界资源状态任务(上下文).执行():
                                最新状态 = 上下文.数据库.获取最新完整状态()
                                新资源 = self._取已确认夜世界资源(最新状态)
                                if 新资源 is not None:
                                    夜世界资源 = 新资源
                                    当前状态 = 最新状态
                                    满仓状态 = 夜世界资源满仓状态(
                                        夜世界资源,
                                        历史峰值=夜世界历史峰值,
                                        等级=当前等级,
                                    )
                                    满仓判断参数 = {"模式": "夜世界", "等级": 当前等级}
                                    if 夜世界历史峰值:
                                        满仓判断参数["历史峰值"] = 夜世界历史峰值
                                    是否资源打满 = bool(
                                        满仓状态.get("双满仓", False)
                                        or 是否夜世界资源打满(夜世界资源, **满仓判断参数)
                                    )
                        except Exception:
                            记录当前异常()
                    elif 无可用建筑大师:
                        刷墙结果摘要 = "跳过：无空闲建筑大师"
                        try:
                            上下文.数据库.更新状态(
                                "夜世界工人状态",
                                {"空闲": 0, "总数": 2, "更新时间": time.time()},
                            )
                        except Exception:
                            记录当前异常()
                    elif 未找到城墙:
                        刷墙结果摘要 = "跳过：无城墙可升（已记入24h满墙记忆）"
                    elif 刷墙结果摘要 == "待命（未达满仓线）":
                        刷墙结果摘要 = "本轮未升级城墙（安全校验未通过或资源不足）"
            elif 满仓状态.get("任一满仓", False) or 是否资源打满:
                刷墙结果摘要 = "未开启自动刷墙"

            if 是否资源打满:
                # rc381：学习试打就是冲着「满了也打」来的。这里以前直接读设置，看不到 ``_满仓动作覆盖``，
                # 12/24 08:59 起每 50 秒进一次夜世界又被挡回来，一百分钟空转 112 轮、一场没打。
                学着打 = getattr(self, "_满仓动作覆盖", None) == "继续打鱼"
                空了 = self._主世界工人刚空(上下文) if 学着打 and 夜世界成功进攻次数 else ""
                if 学着打 and (空了 or 夜世界成功进攻次数 >= self.托管夜世界单批最大场次 or self._有人点了换号()):
                    上下文._资源计划已打满 = False      # 仓库满着，下面那套「打几场就回去」走不到，在这里收
                    上下文.置脚本状态(f"夜世界学习试打：这批打了 {夜世界成功进攻次数} 场，{空了 + '，回去派活' if 空了 else '先回去看看别的'}")
                    return True
                防空跑 = 防空跑开启 and not 学着打
                动作 = "继续打鱼" if 学着打 else getattr(当前设置, "资源打满后动作", "退出")
                if 动作 == "继续下一项":
                    等待秒 = (
                        self._计算夜世界防空跑等待秒(
                            上下文,
                            无可用建筑大师=无可用建筑大师,
                            未找到城墙=未找到城墙,
                            满墙记忆生效=满墙记忆生效,
                        )
                        if 防空跑
                        else 300.0
                    )
                    等待分钟 = max(1, int(round(等待秒 / 60.0)))
                    上下文._本项请求等待秒 = float(等待秒)
                    上下文._资源计划已打满 = False
                    self._记录夜世界刷墙防空跑状态(
                        上下文,
                        刷墙开启=夜世界刷墙开启,
                        防空跑开启=防空跑开启,
                        当前状态=f"满仓转下一项（约{等待分钟}分钟后复查）",
                        最近结果=f"{刷墙结果摘要}；已跳过夜世界打鱼并直接进行下一项任务",
                        已升级块数=刷墙最近块数,
                        防空跑等待秒=int(等待秒),
                    )
                    上下文.置脚本状态(
                        f"夜世界金币和圣水均已满仓；按设置跳过夜世界打鱼，直接进行下一项任务（约 {等待分钟} 分钟后再复查夜世界）"
                    )
                    return True
                if 防空跑 and 动作 == "继续打鱼":
                    等待秒 = self._计算夜世界防空跑等待秒(
                        上下文,
                        无可用建筑大师=无可用建筑大师,
                        未找到城墙=未找到城墙,
                        满墙记忆生效=满墙记忆生效,
                    )
                    等待分钟 = max(1, int(round(等待秒 / 60.0)))
                    请求等待 = getattr(上下文, "请求任务计划等待", None)
                    if callable(请求等待):
                        请求等待(等待秒, "夜世界满仓防空跑")
                    else:
                        上下文.任务计划等待秒 = max(
                            等待秒,
                            float(getattr(上下文, "任务计划等待秒", 0.0) or 0.0),
                        )
                        上下文._任务计划等待原因 = "夜世界满仓防空跑"
                    上下文._资源计划已打满 = False
                    self._记录夜世界刷墙防空跑状态(
                        上下文,
                        刷墙开启=夜世界刷墙开启,
                        防空跑开启=防空跑开启,
                        当前状态=f"防空跑待机（约{等待分钟}分钟）",
                        最近结果=f"{刷墙结果摘要}；已进入满仓待机节流（{等待分钟}分钟）",
                        已升级块数=刷墙最近块数,
                        防空跑等待秒=int(等待秒),
                    )
                    上下文.置脚本状态(
                        f"夜世界金币和圣水均已满仓且暂无可消耗城墙/空闲建筑大师；"
                        f"已启用夜世界满仓防空跑，跳过本轮夜世界进攻，自适应等待约 {等待分钟} 分钟"
                    )
                    return True
                if not 防空跑 and self._满仓继续打鱼(上下文, "夜世界"):
                    self._记录夜世界刷墙防空跑状态(
                        上下文,
                        刷墙开启=夜世界刷墙开启,
                        防空跑开启=防空跑开启,
                        当前状态="满仓继续打鱼",
                        最近结果=刷墙结果摘要,
                        已升级块数=刷墙最近块数,
                    )
                else:
                    上下文._资源计划已打满 = True
                    self._记录夜世界刷墙防空跑状态(
                        上下文,
                        刷墙开启=夜世界刷墙开启,
                        防空跑开启=防空跑开启,
                        当前状态="资源已打满",
                        最近结果=刷墙结果摘要,
                        已升级块数=刷墙最近块数,
                    )
                    上下文.置脚本状态(
                        "触发夜世界资源已打满条件：金币和圣水均接近已知储存容量。"
                    )
                    上下文.置脚本状态("资源已打满,结束循环夜世界打鱼")
                    return True
            else:
                self._记录夜世界刷墙防空跑状态(
                    上下文,
                    刷墙开启=夜世界刷墙开启,
                    防空跑开启=防空跑开启,
                    当前状态="运行中",
                    最近结果=刷墙结果摘要,
                    已升级块数=刷墙最近块数,
                )
                # rc185：仅当任务计划同时包含主世界任务时，检测夜世界单边满仓僵持或
                # 单轮有界上限（15 场或 45 分钟），安全让出执行权轮换回主世界，杜绝 2.5h 饿死主世界。
                金币满 = bool(满仓状态.get("金币满仓", False))
                圣水满 = bool(满仓状态.get("圣水满仓", False))
                单边满仓 = 金币满 != 圣水满
                if 满仓状态.get("任一满仓", False):
                    if 刷墙最近块数 > 0:
                        连续刷墙零消耗轮次 = 0
                    else:
                        连续刷墙零消耗轮次 += 1
                else:
                    连续刷墙零消耗轮次 = 0
                if 单边满仓:
                    另一资源名 = "圣水" if 金币满 else "金币"
                    try:
                        当前另一资源 = int(夜世界资源.get(另一资源名, 0) or 0)
                    except (TypeError, ValueError, AttributeError):
                        当前另一资源 = 0
                    if 上次另一资源跟踪 is not None and 上次另一资源跟踪[0] == 另一资源名:
                        if 当前另一资源 > 上次另一资源跟踪[1]:
                            另一资源连续无增长场次 = 0
                        else:
                            另一资源连续无增长场次 += 1
                    else:
                        另一资源连续无增长场次 = 0
                    上次另一资源跟踪 = (另一资源名, 当前另一资源)
                else:
                    另一资源连续无增长场次 = 0
                    上次另一资源跟踪 = None

                if self._任务计划包含主世界任务(上下文, 当前设置):
                    # 24h 托管下，若夜世界已有资源满仓且无空闲建筑大师，而主世界尚未满仓，立刻让回主世界不浪费时间
                    from 任务流程.夜世界.摆放新建筑 import 还要攒圣水

                    if (self._是否托管模式(上下文) and 无可用建筑大师 and 满仓状态.get("任一满仓", False)
                            and not 还要攒圣水(上下文.数据库, 夜世界资源)):
                        try:
                            主资源 = self._取已确认家乡资源(当前状态)
                            from 模块.运行节流与复盘 import 金水是否达到刷墙阈值 as _主满判断

                            主满, _ = _主满判断(主资源, 阈值比例=90) if isinstance(主资源, dict) else (False, [])
                        except Exception:
                            记录当前异常()
                            主满 = False
                        if not 主满:
                            上下文._本项请求等待秒 = 1800.0
                            上下文._资源计划已打满 = False
                            上下文.置脚本状态(
                                "夜世界已有资源满仓且无空闲建筑大师，而主世界尚未满仓；立即返回主世界，不再停留在夜世界空刷"
                            )
                            return True
                    已持续秒 = max(0.0, time.monotonic() - 夜世界计划开始时间)
                    单边僵持 = (
                        单边满仓
                        and 连续刷墙零消耗轮次 >= self.夜世界僵持刷墙零消耗轮次
                        and 另一资源连续无增长场次 >= self.夜世界僵持另一资源无增长场次
                    )
                    单轮场次上限 = self.夜世界单轮最大连续进攻场次
                    if self._是否托管模式(上下文):
                        from 模块.任务时序 import 夜世界批次上限

                        数据 = getattr(当前状态, "状态数据", None)
                        数据 = 数据 if isinstance(数据, dict) else {}
                        单轮场次上限 = 夜世界批次上限(
                            数据.get("家乡资源"), 数据.get("工人状态"), 现在=time.time(),
                            常规=self.托管夜世界单批最大场次, 硬上限=单轮场次上限,
                        )
                        if 夜世界成功进攻次数 == self.托管夜世界单批最大场次 < 单轮场次上限:
                            上下文.置脚本状态(f"主世界金水双满且工人全忙，夜世界本批最多打 {单轮场次上限} 场")
                    达到场次上限 = 夜世界成功进攻次数 >= 单轮场次上限
                    达到时长上限 = 已持续秒 >= self.夜世界单轮最大持续秒
                    实验室到期原因 = ""
                    if self._是否托管模式(上下文) and 夜世界成功进攻次数 >= 1:
                        try:
                            from 模块 import 托管巡检日志

                            临近完工, 完工说明, _ = 托管巡检日志.检查实验室是否临近完工(
                                根目录=getattr(上下文, "_托管巡检根目录", None)
                            )
                            if 临近完工:
                                实验室到期原因 = 完工说明
                        except Exception:
                            记录当前异常()
                            实验室到期原因 = ""
                        if not 实验室到期原因 and self._有人点了换号():
                            实验室到期原因 = "要换号了，这一场打完就走"
                        实验室到期原因 = 实验室到期原因 or self._主世界工人刚空(上下文)
                    if 单边僵持 or 达到场次上限 or 达到时长上限 or 实验室到期原因:
                        上下文._资源计划已打满 = False
                        if 实验室到期原因:
                            原因文案 = 实验室到期原因
                        elif 单边僵持:
                            原因文案 = (
                                f"夜世界单边满仓僵持（连续{连续刷墙零消耗轮次}轮刷墙0消耗，"
                                f"另一资源连续{另一资源连续无增长场次}场无增长）"
                            )
                        elif 达到场次上限:
                            原因文案 = (
                                f"夜世界单轮连续进攻已达上限（{夜世界成功进攻次数}/{单轮场次上限}场）"
                            )
                        else:
                            原因文案 = (
                                f"夜世界单轮持续时长已达上限（约{int(已持续秒 // 60)}分钟）"
                            )
                        上下文.置脚本状态(
                            f"{原因文案}，安全让出执行权交还外层任务计划轮换回主世界"
                        )
                        return True

            if 夜世界成功进攻次数 % 5 == 0:
                上下文.置脚本状态(F"夜世界打鱼次数到了{夜世界成功进攻次数},收集圣水车")
                if getattr(上下文, "_夜世界战后跳过拉远", False):
                    # 圣水车按最远视距下的地图坐标找，上一场打完没拉远，这里补上。
                    上下文._夜世界战后跳过拉远 = False
                    try:
                        上下文.游戏内拉远视距(次数=5)
                    except Exception as 异常:
                        上下文.置脚本状态(f"收圣水车前拉远视距失败：{异常}")
                圣水车实例 = 收集圣水车任务(上下文)
                圣水车收集成功 = 圣水车实例.执行()
                本轮未发现圣水车 = (
                    getattr(圣水车实例, "_本轮未发现可收集圣水车", False)
                    is True
                )
                if getattr(上下文, "页面恢复失败", False) is True:
                    上下文.置脚本状态("收车后页面尚未恢复，交给待命复核，不进入夜世界进攻")
                    return False
                if (
                    not 圣水车收集成功
                    and not 本轮未发现圣水车
                    and not self.停止事件.is_set()
                    and self._连续确认夜世界主页(上下文)
                ):
                    # 收车没确认，但画面确实还在夜世界主页：跳过收车继续打，
                    # 不必让整个夜世界任务中断去走安全待命恢复。
                    上下文.置脚本状态("圣水车这次没确认收到，但已连续确认仍在夜世界主页；跳过收车继续进攻")
                    圣水车收集成功 = True
                if (not 圣水车收集成功 and not 本轮未发现圣水车 and not self.停止事件.is_set()
                        and self._已在主世界主页(上下文)):
                    # rc376：车停在船边上，偶尔点到船就回主世界了（12/23 21:44）。人好好的在主页，接着做别的。
                    上下文.置脚本状态("找圣水车时点到了船，已经回到主世界，这次不收了，先做别的，夜世界下一轮再来")
                    return True
                if not 圣水车收集成功 and not 本轮未发现圣水车:
                    # 收集流程会在每个候选点后复核世界。若期间误切回主世界、
                    # 详情页关闭失败或页面识别异常，禁止把后续夜世界坐标
                    # 继续发送到当前画面；由外层任务统一结束本轮并保留画面。
                    上下文.页面恢复失败 = True
                    上下文.置脚本状态(
                        "圣水车任务未确认完成，禁止继续执行夜世界收集和下一场战斗"
                    )
                    return False
                if 本轮未发现圣水车:
                    上下文.置脚本状态(
                        "本轮未发现可安全确认的圣水车，已跳过收集并继续夜世界资源流程"
                    )
                if not 收集资源任务(上下文).执行():
                    上下文.置脚本状态("夜世界周期资源收集未确认完成，停止后续进攻")
                    上下文.页面恢复失败 = True
                    return False
            上下文._夜世界没匹配到 = False
            本场战斗成功 = 夜世界打鱼任务(上下文).执行()
            if (not 本场战斗成功 and 上下文._夜世界没匹配到 is True and not getattr(上下文, "页面恢复失败", False)
                    and not self.停止事件.is_set() and self._连续确认夜世界主页(上下文, 3, 20)):
                # 12/23 20:33：没匹配到就进待命等人工，12/20 连着四次各白等 16 分钟
                上下文._资源计划已打满, 上下文._本项请求等待秒 = False, 600.0
                上下文.置脚本状态("夜世界这会儿打不了（没匹配到对手，或者兵营没补满），先去做别的，等会儿再来")
                return True
            if (
                not 本场战斗成功
                or getattr(上下文, "页面恢复失败", False)
                or self.停止事件.is_set()
            ):
                上下文.页面恢复失败 = True
                上下文.置脚本状态(
                    "夜世界本场战斗未确认完成，禁止开启下一场，保留当前画面"
                )
                return False
            上下文.脚本延时(random.randint(500, 3000))
            轻量复核 = getattr(检测登录, "战后轻量复核", None)
            if getattr(getattr(上下文, "设置", None), "快速衔接", False) is True and callable(轻量复核):
                # rc252：夜世界连打走轻量复核（不扫 20 个弹窗模板、不重新拉远）；
                # 认不准夜世界主页时它自己会回退到完整登录检测。
                if not 轻量复核(世界="夜世界"):
                    return False
            elif not 检测登录.执行():
                return False
            夜世界成功进攻次数 += 1
            self._检查并执行自动休息(上下文, 来源="夜世界战局间隙", 检测登录=检测登录)
            if self.停止事件.is_set():
                return False
        return False

    @staticmethod
    def _连续确认夜世界主页(上下文, 帧数: int = 3, 最多帧: int = 6) -> bool:
        """只截图识别、不发输入：连续多帧都是夜世界主页才返回 True。"""
        from 任务流程.基础任务框架 import 是安全主页结果

        连续 = 0
        try:
            识别器 = 上下文._获取点击页面识别器()
            for _ in range(最多帧):
                上下文.脚本延时(500)
                图像 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
                结果 = 识别器.识别(图像, 战斗中=False)
                连续 = 连续 + 1 if 是安全主页结果(结果) == "夜世界" else 0
                if 连续 >= 帧数:
                    return True
        except Exception:
            记录当前异常()
            return False
        return False

    @staticmethod
    def _计算夜世界防空跑等待秒(
        上下文,
        *,
        无可用建筑大师: bool = False,
        未找到城墙: bool = False,
        满墙记忆生效: bool = False,
    ) -> float:
        """按建筑大师剩余时间或状态自适应计算防空跑等待时长（15–30 分钟，900–1800 秒）。"""
        最小等待秒 = 900.0
        最大等待秒 = 1800.0
        try:
            数据库 = getattr(上下文, "数据库", None)
            获取状态 = getattr(数据库, "获取最新完整状态", None)
            if callable(获取状态):
                状态 = 获取状态()
                数据 = getattr(状态, "状态数据", None)
                if isinstance(数据, dict):
                    for 键 in ("夜世界建筑大师剩余秒", "建筑大师剩余秒"):
                        值 = 数据.get(键)
                        if isinstance(值, (int, float)) and 值 > 0:
                            return max(最小等待秒, min(最大等待秒, float(值)))
                    工人状态 = 数据.get("工人状态")
                    if isinstance(工人状态, dict):
                        剩余秒 = 工人状态.get("最短剩余秒") or 工人状态.get("建筑大师剩余秒")
                        if isinstance(剩余秒, (int, float)) and 剩余秒 > 0:
                            return max(最小等待秒, min(最大等待秒, float(剩余秒)))
        except Exception:
            记录当前异常()
        if 满墙记忆生效 or 未找到城墙:
            return 最大等待秒  # 30 分钟
        if 无可用建筑大师:
            return 1200.0  # 20 分钟
        return 最小等待秒  # 15 分钟

    _防空跑等待步长秒 = 5.0

    def _防空跑满仓待机等待(self, 上下文, 等待秒: float, 提前醒=None) -> bool:
        """防空跑自适应等待：切到满仓待机节流，每步续期心跳并即时响应停止事件。``提前醒``：说有事了就不等满。"""
        总秒 = max(0.0, float(等待秒 or 0.0))
        if 总秒 <= 0.0:
            return True
        步长秒 = max(0.05, float(getattr(self, "_防空跑等待步长秒", 5.0) or 5.0))
        节流设置 = getattr(上下文, "设置运行节流场景", None)
        原节流场景 = getattr(上下文, "_运行节流场景", "活跃")
        保活 = getattr(上下文, "保活心跳", None)
        if callable(节流设置):
            try:
                节流设置("满仓待机")
            except Exception:
                记录当前异常()
        截止 = _安全待命单调时间() + 总秒
        try:
            while True:
                if self.停止事件.is_set():
                    return False
                剩余秒 = 截止 - _安全待命单调时间()
                if 剩余秒 <= 0.0 or (提前醒 is not None and 提前醒()):
                    return True
                self.续期心跳(90.0, "夜世界满仓防空跑待机")
                if callable(保活):
                    try:
                        保活("夜世界满仓防空跑待机")
                    except Exception:
                        记录当前异常()
                if self.停止事件.wait(timeout=min(步长秒, 剩余秒)):
                    return False
        finally:
            if callable(节流设置):
                try:
                    节流设置(原节流场景)
                except Exception:
                    记录当前异常()

    def _记录夜世界刷墙防空跑状态(
        self,
        上下文,
        *,
        刷墙开启: bool,
        防空跑开启: bool,
        当前状态: str,
        最近结果: str,
        已升级块数: int = 0,
        防空跑等待秒: int = 0,
    ) -> None:
        """持久化夜世界满仓刷墙与防空跑状态及最近一次结果，供 UI 概览卡片展示。"""
        更新状态 = getattr(getattr(上下文, "数据库", None), "更新状态", None)
        if not callable(更新状态):
            return
        try:
            更新状态(
                "夜世界刷墙防空跑状态",
                {
                    "夜世界满仓自动刷墙": bool(刷墙开启),
                    "夜世界满仓防空跑": bool(防空跑开启),
                    "当前状态": str(当前状态 or ""),
                    "最近结果": str(最近结果 or ""),
                    "最近升级块数": int(已升级块数 or 0),
                    "防空跑等待秒": int(防空跑等待秒 or 0),
                    "更新时间": time.strftime("%H:%M:%S"),
                },
            )
        except Exception:
            记录当前异常()

    @staticmethod
    def _取已确认夜世界资源(状态) -> dict | None:
        """读取完整且成功确认的夜世界资源，失败时返回未知而不是 0。"""
        数据 = getattr(状态, "状态数据", None)
        资源 = 数据.get("夜世界资源") if isinstance(数据, dict) else None
        if not isinstance(资源, dict):
            return None
        if "识别成功" in 资源 and not bool(资源.get("识别成功")):
            return None
        必要字段 = ("金币", "圣水")
        if any(字段 not in 资源 for 字段 in 必要字段):
            return None
        try:
            结果 = {字段: int(资源[字段] or 0) for 字段 in 必要字段}
        except (TypeError, ValueError):
            return None
        if any(值 < 0 for 值 in 结果.values()):
            return None
        # rc261：带上资源栏实测的容量和进度条占比。以前只留金币、圣水两个数，
        # 满仓判断只能拿「近期峰值」当容量；这台峰值 650 万是 19 本大号夜世界留下的，
        # 16 本号夜世界容量只有 150 万，两边早就满了还一直刷（12/18 04:54 起每轮多打 4 场）。
        for 字段 in ("储罐参考上限", "金币进度条占比", "圣水进度条占比"):
            if 字段 in 资源:
                结果[字段] = 资源[字段]
        return 结果

    def _进入并确认主世界(
        self,
        上下文,
        阶段说明: str = "",
        *,
        允许模式选择页: bool = False,
    ) -> bool:
        """切回主世界并确认主页，防止墙任务误在夜世界继续点击。"""
        if 阶段说明:
            上下文.置脚本状态(f"{阶段说明}：确认主世界主页")
        # rc275：两场之间要确认三遍主页、每遍 4~10 秒；分段计时，慢的时候记一行，找出慢在哪。
        计时 = _分段计时()
        # rc348：登录时停在模式选择页会记下来，后来页面关掉了记号还在，进攻时就去主页上找
        # 「普通战斗」按钮，找不到整轮作废（12/22 19:02、19:04）。下面重新看到了才再记。
        上下文._主世界战斗模式选择页 = False
        if not 允许模式选择页:
            self._清理已知残余面板回主页(上下文)
        计时.记("清残余")
        try:
            识别页面 = getattr(上下文, "识别点击画面", None)
            清理领奖 = getattr(上下文, "清理宝箱领奖页", None)
            if callable(识别页面) and callable(清理领奖):
                try:
                    初始页 = 识别页面(强制=True)
                except TypeError:
                    初始页 = 识别页面()
                if getattr(初始页, "页面", "") == "宝箱领奖页":
                    if not 清理领奖():
                        上下文.页面恢复失败 = True
                        上下文.置脚本状态(
                            f"{阶段说明 or '任务'}：宝箱领奖页未能安全收起，禁止继续"
                        )
                        return False
            if callable(识别页面):
                初始图像 = getattr(上下文, "_点击识别截图", None)
                if 初始图像 is None:
                    取图 = getattr(getattr(上下文, "op", None), "获取屏幕图像cv", None)
                    if callable(取图):
                        try:
                            初始图像 = 取图(0, 0, 800, 600, 强制刷新=True)
                        except TypeError:
                            初始图像 = 取图(0, 0, 800, 600)
                if 初始图像 is not None:
                    from 任务流程.主世界打鱼 import 奖励宝箱
                    if 奖励宝箱.识别宝箱页(初始图像) is not None:
                        清理敲宝箱 = getattr(上下文, "清理敲宝箱页", None)
                        开箱成功 = (
                            bool(清理敲宝箱(初始图像))
                            if callable(清理敲宝箱)
                            else bool(奖励宝箱.开启奖励宝箱(上下文))
                        )
                        if not 开箱成功:
                            上下文.页面恢复失败 = True
                            上下文.置脚本状态(
                                f"{阶段说明 or '任务'}：敲宝箱页未能安全开启，禁止继续"
                            )
                            return False
            if 允许模式选择页 and self._连续确认主世界战斗模式选择页(上下文):
                上下文._主世界战斗模式选择页 = True
                上下文.置脚本状态(
                    f"{阶段说明 or '任务'}：两帧确认主世界战斗模式选择页；不拖动地图，交给普通对战流程"
                )
                return True
            计时.记("首帧检查")
            if not 到主世界任务(上下文).执行():
                上下文.置脚本状态(f"{阶段说明 or '任务'}：主世界转场失败")
                return False
            计时.记("世界识别")
            关闭升级面板 = getattr(上下文, "关闭升级详情弹窗", None)
            if callable(关闭升级面板):
                关闭升级面板()
                if getattr(上下文, "页面恢复失败", False):
                    上下文.置脚本状态(
                        f"{阶段说明 or '任务'}：升级详情弹窗关闭后未确认主世界主页"
                    )
                    return False
            # 英雄详情页与普通建筑详情页共用主页 HUD。通用关闭器会
            # 有意把英雄详情留给英雄任务，但这里若只看主页锚点，仍会
            # 把残留英雄详情误当成可操作主页，随后再次点击顶部入口，
            # 造成英雄任务卡在“识别/寻找”。先用英雄专用收尾器清掉
            # 残留详情，禁止 ESC/BACK 和立即完成/宝石输入。
            计时.记("关详情窗")
            if not self._清理残留英雄升级详情(上下文):
                上下文.页面恢复失败 = True
                上下文.置脚本状态(
                    f"{阶段说明 or '任务'}：残留英雄升级详情未能安全关闭，禁止继续点击"
                )
                return False
            计时.记("英雄残留")
            结果 = self._确保主世界主页面(上下文)
            计时.记("确认主页")
            if 计时.总秒() >= 3.0:
                上下文.置脚本状态(f"[性能] 主页确认用时 {计时.说明()}")
            return 结果
        except Exception as 异常:
            上下文.页面恢复失败 = True
            上下文.置脚本状态(f"{阶段说明 or '任务'}：主世界确认异常：{异常}")
            return False

    @staticmethod
    def _连续确认主世界战斗模式选择页(上下文) -> bool:
        """两帧只读确认重启后保留的普通/排位战斗选择层。"""
        识别 = getattr(上下文, "识别点击画面", None)
        if not callable(识别):
            return False
        连续确认 = 0
        for 序号 in range(2):
            try:
                try:
                    结果 = 识别(强制=True)
                except TypeError:
                    结果 = 识别()
                if not (
                    getattr(结果, "页面", "") == "主世界战斗模式选择"
                    and getattr(结果, "世界", "") == "主世界"
                    and float(getattr(结果, "可信度", 0.0) or 0.0) >= 0.90
                ):
                    return False
                连续确认 += 1
            except Exception as 异常:
                上下文.置脚本状态(
                    f"主世界战斗模式选择页复核失败：{异常}；不发送输入"
                )
                return False
            if 序号 == 0:
                延时 = getattr(上下文, "脚本延时", None)
                if callable(延时):
                    延时(250)
        return 连续确认 >= 2

    def _清理残留英雄升级详情(self, 上下文) -> bool:
        """在任务入口清理英雄详情/殿堂残留，不把它当主页。"""
        if getattr(上下文, "_主世界战斗模式选择页", False):
            return True
        取图 = getattr(getattr(上下文, "op", None), "获取屏幕图像cv", None)
        识别英雄详情 = getattr(上下文, "_当前画面是英雄升级详情", None)
        if not callable(取图) or not callable(识别英雄详情):
            return True
        try:
            try:
                画面 = 取图(0, 0, 800, 600, 强制刷新=True)
            except TypeError:
                画面 = 取图(0, 0, 800, 600)
            是英雄详情 = bool(识别英雄详情(画面))
        except Exception as 异常:
            上下文.置脚本状态(f"残留英雄升级详情预检失败：{异常}")
            return False

        try:
            from 任务流程.建筑升级.升级英雄 import 升级英雄任务
            关闭任务 = 升级英雄任务.__new__(升级英雄任务)
            关闭任务.上下文 = 上下文
            # 这里是轻量收尾器，不能走完整任务构造器反复创建 YOLO；
            # 但英雄殿堂列表复核仍需要共享 OCR 引擎，避免 __new__ 后
            # ``执行OCR识别`` 因缺少 ocr引擎而失败。
            获取OCR = getattr(上下文, "获取OCR引擎", None)
            if callable(获取OCR):
                关闭任务.ocr引擎 = 获取OCR()
            if 是英雄详情:
                上下文.置脚本状态(
                    "检测到残留英雄升级详情，交由英雄专用关闭器安全收尾；"
                    "禁止点击立即完成、宝石和商店"
                )
                return bool(关闭任务.关闭英雄升级页面())

            # 英雄详情关闭后，测试服可能只留下英雄殿堂列表；该列表
            # 仍会露出主页 HUD，页面识别器会误报主世界。只能点击已确认
            # 的顶部英雄入口，不能点右上角相似 X，更不能发送 ESC/BACK。
            if 关闭任务._英雄殿堂文本仍在(最多尝试=1):
                上下文.置脚本状态(
                    "检测到残留英雄殿堂列表，使用顶部英雄入口安全关闭；"
                    "禁止点击立即完成和宝石"
                )
                return bool(关闭任务._安全关闭英雄殿堂入口())
            return True
        except Exception as 异常:
            上下文.置脚本状态(f"残留英雄面板安全收尾失败：{异常}")
            return False

    def _执行升级计划(self, 任务键: str, 上下文, 检测登录=None) -> bool:
        """在任务计划指定的位置执行一次升级任务。"""
        if not self._进入并确认主世界(上下文, f"{任务键}任务前"):
            上下文.页面恢复失败 = True
            上下文.置脚本状态(f"{任务键}任务前未确认主世界，禁止执行升级操作")
            return False
        # CoC 可能在主世界空闲阶段断线。底层主页 HUD 仍可能露在断线
        # 弹窗后面，因此主世界确认不能替代连接确认；升级、刷墙、英雄、
        # 战宠和研究入口前都必须复用游戏内重新登入流程。
        if 检测登录 is not None and not self._断线时恢复游戏连接(上下文, 检测登录):
            上下文.页面恢复失败 = True
            上下文.置脚本状态(
                f"{任务键}任务前断线恢复失败，禁止执行升级操作"
            )
            return False
        if 任务键 == "wall":
            return 城墙升级任务(上下文).执行()
        elif 任务键 in {"building", "hero"}:
            return 建筑升级任务(上下文).执行()
        elif 任务键 == "pet":
            return 战宠升级任务(上下文).执行()
        elif 任务键 == "research":
            return 兵种或法术升级任务(上下文).执行()
        return False

    def _执行刷墙计划(
        self,
        上下文,
        检测登录,
        允许自动刷资源: bool = True,
    ) -> bool:
        """执行刷墙；只有用户同时选中主世界刷资源时才允许补资源。"""
        上下文.刷墙需要资源 = False
        墙体阶段成功 = self._执行升级计划("wall", 上下文, 检测登录)
        if getattr(上下文, "页面恢复失败", False):
            return False
        if not 墙体阶段成功 and not getattr(上下文, "刷墙需要资源", False):
            上下文.置脚本状态(
                "城墙任务异常结束且未确认资源不足，禁止继续其他任务和点击"
            )
            上下文.页面恢复失败 = True
            return False
        if not getattr(上下文, "刷墙需要资源", False) or self.停止事件.is_set():
            # “没有可升级墙段/资源未确认”可以是本轮正常无操作；只有页面
            # 恢复失败才应阻断后续任务，不能把普通 no-op 当作导航故障。
            return not getattr(上下文, "页面恢复失败", False)

        if not 允许自动刷资源:
            上下文.置脚本状态(
                "刷墙：剩下能用的金币、圣水不够再刷一块，等打够了再来"
            )
            请求等待 = getattr(上下文, "请求任务计划等待", None)
            if callable(请求等待):
                请求等待(60, "刷墙资源不足且主世界刷资源未选中")
            else:
                上下文.任务计划等待秒 = max(
                    60.0,
                    float(getattr(上下文, "任务计划等待秒", 0.0) or 0.0),
                )
                上下文._任务计划等待原因 = "刷墙资源不足且主世界刷资源未选中"
            return True

        # 城墙任务已经记录了“最低等级墙段 + 实际费用 + 当前资源”，此处
        # 才切换到刷资源，不再因为起始阈值不足而直接结束机器人线程。
        上下文.刷墙需要资源 = False
        上下文.置脚本状态(
            "城墙升级检测到资源不足，已退出到主世界；"
            "禁止使用宝石和进入商店，启动主世界刷资源"
        )
        # 刷墙任务已经用 ESC 关闭墙体面板；这里仅确认仍在主世界，
        # 不点击商店、宝石或任何立即完成入口。
        资源阶段成功 = self._执行主世界刷资源计划(上下文, 检测登录)
        if (
            self.停止事件.is_set()
            or getattr(上下文, "页面恢复失败", False)
            or not 资源阶段成功
        ):
            if not self.停止事件.is_set() and not 资源阶段成功:
                上下文.置脚本状态("主世界刷资源任务未完成，禁止重新打开城墙面板")
            return False

        上下文.置脚本状态("资源补充阶段结束，重新扫描最低等级城墙")
        self._执行升级计划("wall", 上下文, 检测登录)
        if getattr(上下文, "页面恢复失败", False):
            return False
        if getattr(上下文, "刷墙需要资源", False):
            上下文.置脚本状态("刷资源后仍不足以升级当前最低等级城墙，等待下一次任务计划")
        return not getattr(上下文, "页面恢复失败", False)

    def _检查活动日历提醒(
        self,
        上下文,
        *,
        首轮: bool = False,
        现在=None,
        日历: dict | None = None,
    ) -> list[str]:
        """首轮及跨日检查活动日历，对自动执行=false 的进行中活动按 id 去重写一次只读提醒日志。"""
        from datetime import datetime
        from 任务流程.活动.活动日历 import 获取待提醒活动列表

        当前日期 = (
            现在.strftime("%Y-%m-%d")
            if isinstance(现在, datetime)
            else datetime.now().strftime("%Y-%m-%d")
        )
        上次日期 = getattr(self, "_活动日历提醒上次日期", None)
        if not 首轮 and 上次日期 == 当前日期:
            return []
        self._活动日历提醒上次日期 = 当前日期

        try:
            待提醒 = 获取待提醒活动列表(现在, 日历=日历)
        except Exception:
            记录当前异常()
            return []
        if not 待提醒:
            return []

        已提醒集合 = getattr(self, "_已提醒活动ID集合", None)
        if not isinstance(已提醒集合, set):
            已提醒集合 = set()
            self._已提醒活动ID集合 = 已提醒集合

        数据库 = getattr(上下文, "数据库", None)
        持久化记录 = None
        if 数据库 is not None:
            try:
                from 任务流程.日常 import 日常公共

                持久化记录 = 日常公共.读取任务记录(数据库, "event_calendar_reminders")
                for 旧id in 持久化记录.get("已提醒", []) or []:
                    if isinstance(旧id, str) and 旧id:
                        已提醒集合.add(旧id)
            except Exception:
                记录当前异常()
                持久化记录 = None

        新提醒列表: list[str] = []
        置状态 = getattr(上下文, "置脚本状态", None)
        for 项 in 待提醒:
            活动id = str(项.get("id") or 项.get("名称") or "").strip()
            提醒文案 = str(项.get("提醒") or "").strip()
            if not 活动id or not 提醒文案 or 活动id in 已提醒集合:
                continue
            已提醒集合.add(活动id)
            名称 = str(项.get("名称") or 活动id).strip()
            消息 = f"[活动提醒] {名称}：{提醒文案}"
            if callable(置状态):
                置状态(消息)
            新提醒列表.append(活动id)

        if 新提醒列表 and 数据库 is not None:
            try:
                from 任务流程.日常 import 日常公共

                保存记录 = dict(持久化记录 or {})
                保存记录["已提醒"] = sorted(已提醒集合)
                日常公共.写入任务记录(数据库, "event_calendar_reminders", 保存记录)
            except Exception:
                记录当前异常()
        return 新提醒列表

    def _执行任务计划项(self, 任务键: str, 上下文, 检测登录) -> tuple[bool, bool]:
        """执行一个已规范化的任务键，返回 ``(任务成功, 资源已打满)``。

        任务循环只负责顺序、停止和失败策略；具体任务分派集中在这里，
        防止以后新增任务时把条件分支继续堆进主循环。
        """
        if 任务键 in {
            "account_hosting", "event", "main_resource", "wall", "building", "hero", "pet", "research",
            "keep_busy", "capital_donate", "capital_raid", "alchemist",
        }:
            上下文._待命恢复世界 = "主世界"

        if 任务键 == "account_hosting":
            上下文.置脚本状态("按任务计划执行：24小时账号托管（清障→收菜与日常→工人升级→研究所计时→全自动作业）")
            结果 = self._执行账号托管任务(
                上下文, 检测登录, int(getattr(上下文, "_当前任务轮次", 1) or 1)
            )
            return bool(结果), False
        elif 任务键 == "event":
            结果 = self._执行部落竞赛计划(上下文) and self._打竞赛夜世界任务(上下文, 检测登录)
        elif 任务键 == "main_resource":
            结果 = self._执行主世界刷资源计划(上下文, 检测登录)
        elif 任务键 == "night_resource":
            结果 = self._执行夜世界刷资源计划(上下文, 检测登录)
        elif 任务键 == "wall" and self._刚读过工人全忙(上下文):
            上下文.置脚本状态("刷墙：刚读过工人全忙，刷不了，跳过")
            return True, False
        elif 任务键 == "wall":
            上下文.置脚本状态("按任务计划执行：wall")
            启用任务 = getattr(上下文, "_启用任务键集合", None)
            允许自动刷资源 = (
                True if 启用任务 is None else "main_resource" in 启用任务
            )
            结果 = self._执行刷墙计划(
                上下文,
                检测登录,
                允许自动刷资源=允许自动刷资源,
            )
        elif 任务键 in {"building", "hero", "pet", "research"}:
            if (
                self._是否托管模式(上下文)
                and getattr(上下文, "_本轮托管前置已完成保持不闲", False)
                and 任务键 in {"building", "hero", "research"}
            ):
                上下文.置脚本状态(f"托管本轮前置已完成工人/研究所检查，跳过重复入口：{任务键}")
                return True, False
            上下文.置脚本状态(f"按任务计划执行：{任务键}")
            if self._官方数据显示已满级(任务键, 上下文):
                return True, False
            结果 = self._执行升级计划(任务键, 上下文, 检测登录)
        elif 任务键 == "main_star_bonus":
            上下文.置脚本状态("按任务计划执行：main_star_bonus")
            结果 = self._执行主世界星级奖励计划(上下文, 检测登录)
        elif 任务键 == "ranked_battle":
            上下文.置脚本状态("按任务计划执行：ranked_battle")
            结果 = self._执行排位赛计划(上下文, 检测登录)
        elif 任务键 == "night_star_bonus":
            上下文.置脚本状态("按任务计划执行：night_star_bonus")
            结果 = self._执行夜世界星星计划(上下文, 检测登录)
        elif 任务键 in {"capital_donate", "capital_raid"}:
            上下文.置脚本状态(f"按任务计划执行：{任务键}")
            结果 = self._执行主世界面板日常计划(任务键, 上下文, 检测登录)
        elif 任务键 == "alchemist":
            结果 = self._执行炼金转换计划(上下文, 检测登录)
        elif 任务键 == "keep_busy":
            if (
                self._是否托管模式(上下文)
                and getattr(上下文, "_本轮托管前置已完成保持不闲", False)
            ):
                上下文.置脚本状态("托管本轮前置内政已完成工人与研究所检查，复用本次结果")
                return True, False
            上下文.置脚本状态("按任务计划执行：keep_busy")
            结果 = self._执行保持不闲计划(上下文, 检测登录)
        else:
            上下文.置脚本状态(f"任务计划包含未知任务键：{任务键}")
            return False, False

        资源已打满 = (
            任务键 in {"main_resource", "night_resource"}
            and bool(getattr(上下文, "_资源计划已打满", False))
        )
        return bool(结果), 资源已打满

    @staticmethod
    def _刚读过工人全忙(上下文, 多久内算新: float = 240.0) -> bool:
        """rc302：刷墙要有空闲工人。4 分钟内刚在主页读过 0 空闲，就不用再确认主页、读资源
        （约 6~14 秒）才发现刷不了。工人一空出来，每场战后都会现场看到。"""
        try:
            工人 = 上下文.数据库.获取最新完整状态().状态数据["工人状态"]
            新 = 0 <= time.time() - float(工人["更新时间"]) <= 多久内算新
            return 新 and int(工人["空闲工人"]) == 0 and int(工人["工人总数"]) > 0
        except Exception:
            return False

    @staticmethod
    def _取资源历史峰值(当前状态) -> dict:
        """从运行时完整状态安全提取家乡资源历史峰值字典。"""
        if 当前状态 is None:
            return {}
        数据 = getattr(当前状态, "状态数据", None)
        if not isinstance(数据, dict):
            return {}
        峰值 = 数据.get("家乡资源历史峰值")
        return dict(峰值) if isinstance(峰值, dict) else {}

    def _日常任务前确认主世界(self, 上下文, 检测登录, 阶段: str) -> bool:
        # rc271：先看是不是断线弹窗。以前先「确认主世界」，断线弹窗挡着认不出主页，
        # 直接进安全待命（12/18 07:08 空闲时掉线），断线重连那一步根本轮不到。
        if 检测登录 is not None and not self._断线时恢复游戏连接(上下文, 检测登录):
            上下文.页面恢复失败 = True
            上下文.置脚本状态(f"{阶段}断线恢复失败，禁止继续点击")
            return False
        if not self._进入并确认主世界(上下文, 阶段):
            上下文.页面恢复失败 = True
            上下文.置脚本状态(f"{阶段}未确认主世界，禁止继续点击")
            return False
        if 检测登录 is not None and not self._断线时恢复游戏连接(上下文, 检测登录):
            上下文.页面恢复失败 = True
            上下文.置脚本状态(f"{阶段}断线恢复失败，禁止继续点击")
            return False
        return True

    def _执行排位赛计划(self, 上下文, 检测登录) -> bool:
        """独立排位赛任务：按守门规则执行主世界排位报名与出击，不误打常规战。"""
        if time.monotonic() < float(getattr(上下文, "_排位没就绪到", 0.0) or 0.0):
            上下文.置脚本状态("[排位赛] 刚检查过排位军队未就绪，15 分钟冷却期内跳过（不再反复开模式页）")
            return True
        设置 = getattr(self, "设置", None)
        if 设置 is None and getattr(self, "数据库", None) is not None:
            try:
                设置 = self.数据库.获取设置()
            except Exception:
                记录当前异常()
                设置 = None
        if getattr(self, "数据库", None) is not None and 设置 is not None:
            try:
                from 任务流程.主世界打鱼 import 排位状态
                from 任务流程.日常 import 日常公共

                旧 = 日常公共.读取任务记录(self.数据库, 排位状态.任务键) or {}
                if 旧.get("状态") in {"已打完", "未开放", "可进攻"}:
                    可打, 原因 = 排位状态.托管有待打排位(self.数据库, 设置)
                    if not 可打 and 旧.get("状态") in {"已打完", "未开放"}:
                        上下文.置脚本状态(f"[排位赛] {原因}，本轮跳过")
                        return True
                    if not 可打 and ("0 星" in 原因 or "上限" in 原因 or "打完" in 原因):
                        上下文.置脚本状态(f"[排位赛] {原因}，本轮跳过")
                        return True
                    if 可打 and 排位状态.该重看(旧):
                        上下文.置脚本状态(f"[排位赛] {原因}")
                        上下文._排位下次读取 = 0.0
                        排位状态.记去重看(self.数据库)
            except Exception:
                记录当前异常()

        if not self._进入并确认主世界(上下文, "排位赛任务"):
            上下文.页面恢复失败 = True
            return False
        if 检测登录 is not None and not self._断线时恢复游戏连接(上下文, 检测登录):
            上下文.页面恢复失败 = True
            return False

        # rc290：排位不能重来，开打前先把空闲的英雄换上出战格（以前只有普通战斗会换）。
        try:
            from 任务流程.军队配置 import 出战英雄

            要补, 原因 = 出战英雄.需要补位(上下文)
            if 要补:
                上下文.置脚本状态(f"排位前补英雄：{原因}")
                编辑军队任务(上下文).补齐出战英雄()
                if getattr(上下文, "页面恢复失败", False):
                    return False
        except Exception as 异常:
            记录当前异常()
            上下文.置脚本状态(f"排位前补英雄出错，照常打：{异常}")
        能打, 连着打 = self._排位换最稳阵容(上下文)
        if not 能打:
            上下文.页面恢复失败 = True
            return False
        上下文._仅排位赛任务 = True
        上下文._排位本轮跳过 = False
        try:
            结果 = bool(主世界打鱼任务(上下文).执行())
            for _ in range(self.排位最多连打 - 1 if 连着打 else 0):
                if not 结果 or not self._排位还能接着打(上下文, 设置):
                    break
                if not self._进入并确认主世界(上下文, "排位赛连打"):
                    上下文.页面恢复失败 = True
                    return False
                结果 = bool(主世界打鱼任务(上下文).执行())
            return 结果
        finally:
            上下文._仅排位赛任务 = False
            上下文._排位本轮跳过 = False

    排位最多连打 = 12

    def _排位换最稳阵容(self, 上下文) -> tuple[bool, bool]:
        """rc340：排位不拿还在试打的阵容去打，先换上战绩最好、试满场次的那套。

        返回 (能不能打, 要不要连着打完)。换一次约两分半；正在试别的阵容时，
        打完排位还得换回去，所以排位连着打完再换。
        """
        try:
            设置 = getattr(上下文, "设置", None)
            if (getattr(上下文, "数据库", None) is None
                    or getattr(设置, "是否自适应调整配兵", False) is not True):
                return True, False
            from 任务流程.军队配置.编辑军队 import 有待恢复竞赛快照
            from 模块 import 账号档案
            from 模块.学习 import 配兵探索

            if isinstance(getattr(上下文, "_部落竞赛配兵配置覆盖", None), dict) or 有待恢复竞赛快照(上下文):
                return True, False
            探索态 = 配兵探索.读取探索状态(上下文.数据库)
            候选 = 配兵探索.候选主世界阵容(账号档案.读取最新(), 配兵探索.生效的超级兵(上下文.数据库))
            最稳 = 配兵探索.最稳阵容(探索态, "主世界", 候选)
            if not 最稳:
                return True, False
            # 只是看看平时轮到哪套：选择当前阵容 会改记录（清掉旧成绩、安排复查），拿副本问，不存。
            轮到 = str(配兵探索.选择当前阵容(copy.deepcopy(探索态), "主世界", 候选).get("阵容名") or "")
            if getattr(设置, "阵容预设", "") != 最稳 or not getattr(设置, "是否自动配置军队", False):
                设置.是否自动配置军队 = True
                设置.阵容预设 = 最稳
                上下文.数据库.保存设置(设置)
            上下文._主世界当前配兵阵容 = 最稳
            在试 = bool(轮到) and 轮到 != 最稳
            if 在试:
                上下文.置脚本状态(f"排位用战绩最好的【{最稳}】，不用还在试打的【{轮到}】；换好后把排位连着打完")
        except Exception as 异常:
            记录当前异常()
            上下文.置脚本状态(f"排位前选阵容出错，照常打：{异常}")
            return True, False
        return bool(编辑军队任务(上下文).执行()), 在试

    def _排位还能接着打(self, 上下文, 设置) -> bool:
        停止 = getattr(上下文, "停止事件", None)
        if 停止 is not None and 停止.is_set():
            return False
        if getattr(上下文, "页面恢复失败", False) or getattr(上下文, "_排位本轮跳过", False):
            return False
        if time.monotonic() < float(getattr(上下文, "_排位没就绪到", 0.0) or 0.0):
            return False
        try:
            from 任务流程.主世界打鱼 import 排位状态

            可打, 原因 = 排位状态.托管有待打排位(上下文.数据库, 设置)
        except Exception:
            记录当前异常()
            return False
        上下文.置脚本状态(f"[排位赛] {'接着打下一场' if 可打 else '不再连打'}：{原因}")
        return bool(可打)

    def _空出工人先回去派(self, 上下文) -> bool:
        """打过仗以后，右下角工人比上次派完时多了：这一轮剩下的先不做，回去派活。

        12/23 18:08 主世界空出一个工人，打鱼让出来了，托管却接着把这一轮的夜世界打完，工人白等一批仗。
        同一次派完以后只回去一次：派不出去（缺钱、没得升）也不会来回空转。
        """
        try:
            from 任务流程.日常 import 日常公共
            from 任务流程.日常.保持不闲 import 保持不闲任务

            记录 = 日常公共.读取任务记录(self.数据库, "keep_busy")
            这次 = 记录.get("上次检查")
            if 这次 is None or getattr(上下文, "_为空工人回去过", None) == 这次:
                return False
            话 = 保持不闲任务(上下文)._现场多出空闲工人(记录)
            if not 话:
                return False
            上下文._为空工人回去过 = 这次
            上下文.置脚本状态(f"账号托管：{话}，先回去派活，这一轮剩下的派完再做")
            return True
        except Exception:
            记录当前异常()
            return False

    def _执行账号托管任务(self, 上下文, 检测登录, 轮次: int) -> bool:
        """24小时账号托管完整任务项：
        1. 执行托管前置内政（清障碍物 → 收金矿与日常 → 工人空闲升级 → 研究所升级与计时）；
        2. 若主世界金/水已接近满仓且有空闲工人，自动顺手刷墙（不限块数，刷到资源不足才停）；
        3. 若用户只勾选了「账号托管」而未额外勾选主/夜世界任务组，自动接管执行：
           部落竞赛 → 主世界星级 → 主世界刷资源 → 夜世界星星 → 夜世界刷资源（含第6工人发育），
           确保只开「账号托管」一项也不会空转。
        """
        from 模块 import 停摆检查, 灵活参谋, 账号档案

        停摆检查.查一遍(上下文)
        灵活参谋.每轮(上下文)
        try:
            from 模块 import 成长总结

            成长总结.到时间就写(上下文)
        except Exception:
            记录当前异常()
        前置结果 = self._执行托管前置内政(上下文, 检测登录, 轮次)
        停止事件 = getattr(self, "停止事件", None)
        已停止 = lambda: bool(停止事件 is not None and 停止事件.is_set())
        if not 前置结果 or 已停止() or getattr(上下文, "页面恢复失败", False):
            return bool(前置结果)
        if self._有人点了换号():
            上下文._内层让出外层调度 = True     # 你点了换号：这一轮剩下的不做了，马上回去换
            return True

        外层启用 = getattr(上下文, "_启用任务键集合", None)
        # 单元测试只测分派时未设置 _启用任务键集合，保持仅跑前置内政的轻量契约
        if 外层启用 is None:
            return True

        def _取当前设置():
            try:
                值 = getattr(self, "设置", None)
                if 值 is not None:
                    return 值
            except Exception:
                记录当前异常()
            return getattr(上下文, "设置", None)

        # 托管决策脑：结合刚刚刷新的实时资源与空闲工人数做本轮总决策（满仓先刷墙 / 升级到期优先验收 / 不重复）
        try:
            from 模块 import 托管决策脑
            from 模块.运行节流与复盘 import 尝试满仓顺手刷墙, 金水是否达到刷墙阈值

            根目录 = getattr(上下文, "_托管巡检根目录", None)
            当前状态 = self.数据库.获取最新完整状态() if getattr(self, "数据库", None) is not None else None
            状态数据 = (getattr(当前状态, "状态数据", None) or {}) if 当前状态 is not None else {}
            家乡资源 = self._取已确认家乡资源(当前状态) if 当前状态 is not None else None
            夜世界资源 = self._取已确认夜世界资源(当前状态) if 当前状态 is not None else None
            历史峰值 = self._取资源历史峰值(当前状态) if 当前状态 is not None else {}
            工人状态 = 状态数据.get("工人状态")
            夜世界工人状态 = 状态数据.get("夜世界工人状态")
            原设置 = _取当前设置()
            决策 = 托管决策脑.生成本轮托管决策(
                家乡资源=家乡资源,
                历史峰值=历史峰值,
                工人状态=工人状态,
                夜世界资源=夜世界资源,
                夜世界工人状态=夜世界工人状态,
                设置=原设置,
                根目录=根目录,
            )
            if 托管决策脑.要紧的(决策["摘要"]) != getattr(上下文, "_托管开局要点", None):
                上下文.置脚本状态(f"托管决策脑（第{轮次}轮复核）：{决策['摘要']}")      # 和开局一样就不重复写

            if isinstance(家乡资源, dict):
                达标, 满仓明细 = 金水是否达到刷墙阈值(家乡资源, 阈值比例=90, 历史峰值=历史峰值)
                if (达标 or 决策.get("优先刷墙")) and getattr(原设置, "满仓自动顺手刷墙", False):
                    上下文.置脚本状态(
                        f"托管决策脑：识别到主世界资源已满（{'、'.join(满仓明细 or 决策.get('满仓明细') or [])}），立即优先刷墙！"
                    )
                    刷墙结果 = bool(尝试满仓顺手刷墙(self, 上下文, 家乡资源, 历史峰值))
                    托管决策脑.记录事项执行(
                        "main_wall",
                        "成功" if 刷墙结果 else "跳过",
                        f"满仓优先刷墙({'已消耗溢出资源' if 刷墙结果 else '本轮未提交城墙'})",
                        根目录=根目录,
                    )
        except Exception as 异常:
            上下文.置脚本状态(f"账号托管满仓刷墙检查跳过：{异常}")

        if 已停止() or getattr(上下文, "页面恢复失败", False):
            return not getattr(上下文, "页面恢复失败", False)

        # 若用户只勾选了「账号托管」，外层未启用主/夜世界作业，则由托管自动全包接管，绝不空转！
        from 数据库.任务数据库 import 任务开关已打开
        from 任务流程.日常.每日领取 import 还没解锁

        设置 = _取当前设置()
        托管全包顺序 = self._全包要做的(设置, 外层启用)
        # 独立任务优先。托管内的突袭检查不把冷却传给其他日常或打鱼。
        if ("capital_raid" not in 外层启用 and getattr(上下文, "数据库", None) is not None
                and getattr(设置, "是否开启账号托管", False) is True
                and getattr(设置, "托管参加已开启突袭", False) is True and not 还没解锁("capital_raid")):
            from 任务流程.日常.都城突袭 import 都城突袭任务
            突袭 = 都城突袭任务(上下文)
            突袭.托管检查 = True
            if 突袭.可以运行():
                if 已停止():
                    return True
                if not self._日常任务前确认主世界(上下文, 检测登录, "托管都城突袭前"):
                    return False
                做成 = 突袭.执行()
                self._记都城巡检(上下文, "capital_raid", 突袭, 做成)
                if not 做成 or getattr(上下文, "页面恢复失败", False):
                    return False
                if 已停止():
                    return True
                if not self._日常任务前确认主世界(上下文, 检测登录, "托管都城突袭后"):
                    return False
        # 突袭打完或平时有都城金币时，由托管顺手把都城金币捐掉（不阻塞其他任务）。
        if ("capital_donate" not in 外层启用 and getattr(上下文, "数据库", None) is not None
                and getattr(设置, "是否开启账号托管", False) is True
                and getattr(设置, "托管自动捐都城金币", False) is True):
            from 任务流程.日常.都城捐金币 import 都城捐金币任务
            捐献 = 都城捐金币任务(上下文)
            捐献.托管检查 = True
            if not 还没解锁("capital_donate") and 捐献.可以运行():
                if 已停止():
                    return True
                if not self._日常任务前确认主世界(上下文, 检测登录, "托管都城捐金币前"):
                    return False
                做成 = 捐献.执行()
                self._记都城巡检(上下文, "capital_donate", 捐献, 做成)
                if not 做成 or getattr(上下文, "页面恢复失败", False):
                    return False
                if 已停止():
                    return True
                if not self._日常任务前确认主世界(上下文, 检测登录, "托管都城捐金币后"):
                    return False
        if not 托管全包顺序:
            return True

        # rc318：动态局势评分调度（按当前资源/工人完工倒计时/托管策略模式实时排序，不再机械固定队列）
        策略模式 = str(getattr(设置, "托管策略模式", "均衡发育") or "均衡发育")
        if getattr(设置, "托管动态优先级调度", True) is not False:
            try:
                from 模块 import 托管决策脑

                最新全态 = self.数据库.获取最新完整状态() if getattr(self, "数据库", None) is not None else None
                全态数据 = (getattr(最新全态, "状态数据", None) or {}) if 最新全态 is not None else {}
                当前主资 = self._取已确认家乡资源(最新全态) if 最新全态 is not None else None
                当前夜资 = self._取已确认夜世界资源(最新全态) if 最新全态 is not None else None
                当前主工 = 全态数据.get("工人状态") if isinstance(全态数据, dict) else None
                当前夜工 = 全态数据.get("夜世界工人状态") if isinstance(全态数据, dict) else None
                本轮决策 = locals().get("决策") if isinstance(locals().get("决策"), dict) else {}

                # 明摆着没得做的（排位打完了、竞赛满分了）不参加排名，放到最后自己跳过（12/24 14:27 打完的排位还排第一）
                没得做 = [键 for 键 in 托管全包顺序 if 全态数据 and not self._现在有得做(键, 全态数据, 设置)]
                动态顺序, 评分摘要, 熔断跳过 = 托管决策脑.动态排序托管作业(
                    [键 for 键 in 托管全包顺序 if 键 not in 没得做],
                    决策=本轮决策,
                    策略模式=策略模式,
                    主世界资源=当前主资,
                    主世界工人=当前主工,
                    夜世界资源=当前夜资,
                    夜世界工人=当前夜工,
                )
                if 熔断跳过:
                    上下文.置脚本状态("账号托管局部熔断跳过：" + "；".join(熔断跳过))
                if 动态顺序 or 没得做:
                    托管全包顺序 = [*动态顺序, *没得做]
                上下文.置脚本状态(评分摘要)
                if 托管全包顺序[:1] != ["event"] and "event" in 托管全包顺序 and self._手上的夜世界竞赛任务(上下文):
                    # 12/23 11:28「工人43分内完工冲缺口」排到竞赛前面，398/400 的一单又拖了半小时
                    托管全包顺序 = ["event", *(键 for 键 in 托管全包顺序 if 键 != "event")]
                    上下文.置脚本状态("部落竞赛：手上这一单要去夜世界做，排到最前面，做完再打主世界")

                动态单批, 单批说明 = 托管决策脑.检查是否锁定冲缺口连打(
                    决策=本轮决策,
                    策略模式=策略模式,
                    默认单批场次=self.托管主世界单批最大场次,
                )
                上下文._托管本轮主世界单批上限 = 动态单批
                if 单批说明:
                    上下文.置脚本状态(f"动态连打调节（本批上限 {动态单批} 场）：{单批说明}")
            except Exception:
                记录当前异常()
                上下文._托管本轮主世界单批上限 = self.托管主世界单批最大场次
        else:
            上下文._托管本轮主世界单批上限 = self.托管主世界单批最大场次

        规则排的 = 托管全包顺序
        托管全包顺序 = self._照大脑排(上下文, 规则排的)
        self._提前准备(上下文)
        先做, 上下文._参谋先做 = str(getattr(上下文, "_参谋先做", "") or ""), ""
        if 先做 and 托管全包顺序 is 规则排的:
            from 模块 import 换号参谋

            排过 = 换号参谋.排到前面(托管全包顺序, 先做)
            if 排过 != 托管全包顺序:
                托管全包顺序 = 排过
                上下文.置脚本状态(f"换号参谋：这一轮{换号参谋.先做话(先做)}")
        上下文.置脚本状态(
            "账号托管全包接管作业：" + " → ".join(托管全包顺序)
        )
        原满仓动作 = getattr(设置, "资源打满后动作", "继续下一项")
        上下文._当前处于托管全包调度 = True
        上下文._托管带着竞赛 = (
            "event" in 托管全包顺序 and 灵活参谋.歇着(getattr(self, "数据库", None), "event") <= 0
        )
        try:
            本轮已跑战斗 = False
            for 子键 in 托管全包顺序:
                if 已停止() or getattr(上下文, "页面恢复失败", False):
                    break
                if self._有人点了换号():
                    上下文._内层让出外层调度 = True
                    break
                # rc398：小村子一样活几十秒就完，派完别的还没开打，工人又空了（12/25 15:22 新号），不等打完这一场
                if (本轮已跑战斗 or 账号档案.是小村子()) and 子键 != "event" and self._空出工人先回去派(上下文):
                    上下文._内层让出外层调度 = True
                    break
                if 子键 == "event" and 灵活参谋.歇着(getattr(self, "数据库", None), "event") > 0:
                    continue
                if 子键 in {"night_star_bonus", "night_resource"} and (空了 := self._主世界工人刚空(上下文)):
                    上下文.置脚本状态(f"账号托管：{空了}，先派活，等下再去夜世界")
                    上下文._内层让出外层调度 = True
                    break
                if 子键 in {"night_star_bonus", "night_resource"}:
                    # 出海去夜世界前先检查：若夜世界资源已满（双满仓，或任一满仓且0空闲大师）且主世界未满仓，直接跳过夜世界！
                    try:
                        最新态 = self.数据库.获取最新完整状态() if getattr(self, "数据库", None) is not None else None
                        态数 = (getattr(最新态, "状态数据", None) or {}) if 最新态 is not None else {}
                        夜资 = self._取已确认夜世界资源(最新态) if 最新态 is not None else None
                        主资 = self._取已确认家乡资源(最新态) if 最新态 is not None else None
                        夜工 = 态数.get("夜世界工人状态") if isinstance(态数, dict) else None
                        夜空闲 = int(夜工.get("空闲", -1)) if isinstance(夜工, dict) and 夜工.get("空闲") is not None else -1
                        if isinstance(夜资, dict) and 夜资.get("识别成功") is not False:
                            夜满 = 夜世界资源满仓状态(夜资)
                            from 模块.运行节流与复盘 import 金水是否达到刷墙阈值 as _主满判断

                            主满, _ = _主满判断(主资, 阈值比例=90) if isinstance(主资, dict) else (False, [])
                            夜无事可做 = bool(
                                夜满.get("双满仓", False)
                                or (夜满.get("任一满仓", False) and 夜空闲 == 0)
                            )
                            if 夜无事可做 and not 夜满.get("双满仓", False):
                                # 12/23：金币满、圣水 29 万，兵营等着 200 万圣水，却当成满仓一下午没去打
                                from 任务流程.夜世界.摆放新建筑 import 还要攒圣水

                                等着 = 还要攒圣水(self.数据库, 夜资)
                                if 等着:
                                    夜无事可做 = False
                                    if 子键 == "night_resource":
                                        上下文.置脚本状态(
                                            f"账号托管：夜世界金币满了，但新建筑【{等着}】还差圣水，接着去打夜世界攒圣水")
                            # rc265：夜世界两边都满、建筑大师也忙，去了也只能白打；主世界满了也一样不去。
                            # 以前只在主世界没满时跳过，12/18 05:56 两边都满，照样出海，入口没点中进了待命。
                            夜完全没事 = bool(夜满.get("双满仓", False) and 夜空闲 == 0)
                            该去看 = ""
                            if 夜无事可做 or 夜完全没事:
                                from 任务流程.日常 import 日常公共
                                from 模块 import 托管决策脑

                                该去看 = 托管决策脑.夜世界该去看的理由(
                                    夜工, 托管决策脑.读取档案(getattr(上下文, "_托管巡检根目录", None)),
                                    日常公共.读取任务记录(self.数据库, 托管决策脑.夜世界去过键).get("上次出发") or 0.0,
                                )
                            if 该去看:
                                # rc303：先去「夜世界刷资源」那项派大师、开研究，拿星下一轮再说
                                if 子键 == "night_star_bonus":
                                    上下文.置脚本状态(f"账号托管：{该去看}，先去夜世界派大师、开研究，拿星放到下一轮")
                                    continue
                                上下文.置脚本状态(f"账号托管：{该去看}，去夜世界看一眼大师和实验室")
                                日常公共.写入任务记录(
                                    self.数据库, 托管决策脑.夜世界去过键, {"上次出发": time.time()}
                                )
                                冷却表 = getattr(上下文, "_外层任务下次检查时间", None)
                                if isinstance(冷却表, dict):
                                    冷却表.pop("night_resource", None)
                            elif (夜无事可做 and not 主满) or 夜完全没事:
                                上下文.置脚本状态(
                                    f"账号托管跳过夜世界[{子键}]：夜世界已满仓且无空闲建筑大师，"
                                    + ("主世界也满了，去夜世界只能白打" if 主满 else "而主世界尚未满仓，优先留在主世界打鱼/升建筑/刷墙")
                                )
                                冷却表 = getattr(上下文, "_外层任务下次检查时间", None)
                                if isinstance(冷却表, dict):
                                    冷却表["night_resource"] = max(
                                        float(冷却表.get("night_resource", 0.0) or 0.0),
                                        time.monotonic() + 1800.0,
                                    )
                                continue
                    except Exception:
                        记录当前异常()
                if 子键 in {"main_resource", "night_resource"}:
                    下次检查 = float(getattr(上下文, "_外层任务下次检查时间", {}).get(子键, 0.0) or 0.0)
                    剩余 = 下次检查 - time.monotonic()
                    if 剩余 > 0.0 and 子键 == "main_resource" and self._主世界又有空位(上下文):
                        剩余 = 0.0
                    if 剩余 > 0.0:
                        有待打排位 = False
                        排位说明 = ""
                        if 子键 == "main_resource" and getattr(self, "数据库", None) is not None:
                            try:
                                from 任务流程.主世界打鱼 import 排位状态

                                有待打排位, 排位说明 = 排位状态.托管有待打排位(self.数据库, 设置)
                                if 有待打排位 and 排位说明 == 排位状态.重看话:
                                    # 只是去看新一周开了没有，不能当成「满仓也接着打」跑一批普通战
                                    self._执行排位赛计划(上下文, 检测登录)
                                    if getattr(上下文, "页面恢复失败", False):
                                        return False
                                    有待打排位, 排位说明 = 排位状态.托管有待打排位(self.数据库, 设置)
                            except Exception:
                                记录当前异常()
                                有待打排位 = False
                        if 有待打排位:
                            上下文.置脚本状态(
                                f"账号托管：主世界满仓冷却中，但{排位说明}，继续进入模式页执行排位赛"
                            )
                            if 设置 is not None:
                                设置.资源打满后动作 = "继续打鱼"
                            self._满仓动作覆盖 = "继续打鱼"
                        elif 子键 == "main_resource" and getattr(上下文, "_托管带着竞赛", False) and self._竞赛要在主世界打():
                            上下文.置脚本状态("账号托管：仓库满着，但手上的部落竞赛任务还没做完，接着打")
                        else:
                            上下文.置脚本状态(
                                f"账号托管跳过满仓冷却中的作业[{子键}]（剩余约{max(1, int(round(剩余 / 60.0)))}分钟）"
                            )
                            continue
                if (子键 == "main_resource" and not getattr(self, "_满仓动作覆盖", None)
                        and getattr(上下文, "_托管带着竞赛", False) and self._竞赛要在主世界打()):
                    self._满仓动作覆盖 = 只为竞赛        # 打着打着才满的也一样，不先停半小时
                任务名 = getattr(任务计划定义映射.get(子键), "名称", 子键)
                if self._白跑歇着(子键, 上下文):
                    self._满仓动作覆盖 = None
                    continue
                上下文.置脚本状态(f"账号托管自动执行：{任务名}")
                上下文._本项请求等待秒 = 0.0
                这趟 = self._开始一趟()
                try:
                    成功, 打满 = self._执行任务计划项(子键, 上下文, 检测登录)
                finally:
                    在练手 = getattr(self, "_满仓动作覆盖", None) == 只为练手
                    self._满仓动作覆盖 = None
                self._结一趟(上下文, "学习试打" if 在练手 else 子键, 这趟)
                本轮已跑战斗 = 本轮已跑战斗 or 在练手        # 练过了，后面的「学习试打」这一轮不再来一遍
                请求等待秒 = float(getattr(上下文, "_本项请求等待秒", 0.0) or 0.0)
                if 子键 in {"main_resource", "night_resource"} and not 打满 and 请求等待秒 <= 0.0:
                    本轮已跑战斗 = True
                try:
                    from 模块 import 托管巡检日志

                    托管巡检日志.记录巡检事件(
                        上下文, 阶段="托管全包", 任务键=子键, 任务名=任务名,
                        状态=("满仓切下一项" if (打满 or 请求等待秒 >= 300.0) else ("成功" if 成功 else "未完成")),
                        原因=("资源已打满，自动推进下一项并进入冷却" if (打满 or 请求等待秒 >= 300.0) else ("正常完成" if 成功 else "执行未完成")),
                        轮次=轮次, 需要截图=(not 成功 and not 打满 and 请求等待秒 <= 0.0),
                    )
                except Exception:
                    记录当前异常()
                if (打满 or 请求等待秒 >= 300.0) and 子键 in {"main_resource", "night_resource"}:
                    冷却表 = getattr(上下文, "_外层任务下次检查时间", None)
                    if isinstance(冷却表, dict):
                        冷却表[子键] = time.monotonic() + max(1800.0, 请求等待秒)
                # rc318：单任务局部熔断——非核心支线连续失败 2 次时只隔离该支线 60 分钟，
                # 不让单个支线问题反复触发整机安全待命停机。
                try:
                    from 模块 import 托管决策脑

                    if 成功:
                        托管决策脑.重置支线故障(子键)
                    elif not 打满 and 请求等待秒 <= 0.0 and 子键 in {"night_star_bonus", "night_resource", "event", "ranked_battle"}:
                        已熔断, 失败次 = 托管决策脑.记录支线故障与熔断(
                            子键,
                            原因="本轮执行未完成",
                            连续阈值=2,
                            熔断秒=3600.0,
                        )
                        if 已熔断:
                            上下文.置脚本状态(
                                f"托管支线[{任务名}]连续失败 {失败次} 次，已局部熔断隔离 60 分钟，继续执行其余托管作业"
                            )
                except Exception:
                    记录当前异常()
                if not 成功 and getattr(上下文, "页面恢复失败", False):
                    return False

            # 若主/夜世界都处于满仓冷却没打战斗，检查是否还有未完成的自主学习/配兵探索，
            # 有就主动打一场学习试打（不干等挂机！），但严禁在主世界未满时跑去打满仓夜世界。
            if (
                not 本轮已跑战斗
                and not 已停止()
                and not self._有人点了换号()
                and not getattr(上下文, "页面恢复失败", False)
                and getattr(self, "数据库", None) is not None
            ):
                try:
                    from 模块.学习 import 配兵探索

                    学习任务 = 配兵探索.检查待学习探索(self.数据库)
                    学习打了 = False
                    学习键 = str(学习任务.get("任务键") or "")
                    if (学习任务.get("需要学习") and 学习键 in {"main_resource", "night_resource"}
                            and not self._白跑歇着("学习试打", 上下文)):
                        允许学习 = True
                        if 学习键 == "night_resource":
                            最新态 = self.数据库.获取最新完整状态()
                            主资 = self._取已确认家乡资源(最新态)
                            from 模块.运行节流与复盘 import 金水是否达到刷墙阈值 as _主满判断

                            主满, _ = _主满判断(主资, 阈值比例=90) if isinstance(主资, dict) else (False, [])
                            if not 主满:
                                允许学习 = False
                        if (允许学习 and getattr(设置, "自动试打法", False)
                                and getattr(设置, "是否自适应调整配兵", False)
                                and 任务开关已打开(设置, 学习键)):
                            上下文.置脚本状态(
                                f"账号托管自主学习：主/夜世界均满仓但仍有未完成探索（{学习任务['摘要']}），主动发起学习试打！"
                            )
                            学习打了 = self._满仓也打(学习键, "学习试打", 上下文, 检测登录)
                    if not 学习打了 and 任务开关已打开(设置, "main_resource"):
                        学习打了 = self._空档打仗攒符石(上下文, 检测登录) or self._空档练打法(上下文, 检测登录)
                    if not 学习打了:
                        from 模块 import 托管决策脑

                        放 = 托管决策脑.闲着就提前再试()
                        if 放:
                            上下文.置脚本状态(
                                "账号托管：这轮没别的事可做，提前再试 "
                                + "、".join(str(getattr(任务计划定义映射.get(键), "名称", 键)) for 键 in 放))
                except Exception as 异常:
                    上下文.置脚本状态(f"账号托管自主学习检查跳过：{异常}")
        finally:
            上下文._当前处于托管全包调度 = False
            if 设置 is not None:
                设置.资源打满后动作 = 原满仓动作
        return not getattr(上下文, "页面恢复失败", False)


    def _到期项需要立即复查(self, 前置决策, 现在: float | None = None) -> bool:
        """rc274：到期项在上次查工人/实验室之后才到期，或上次查已过 10 分钟，才清冷却马上查。

        12/18 08:49~ 部落城堡账本里的完工时间比实际早（还在升级），「已到期」挂了快一小时，
        每打完一场都清一次冷却，工人段+研究段各查一遍（每轮多 25 秒）。
        """
        from 任务流程.日常 import 日常公共

        现在 = time.time() if 现在 is None else float(现在)
        try:
            上次检查 = float(日常公共.读取任务记录(self.数据库, "keep_busy").get("上次检查") or 0.0)
        except Exception:
            记录当前异常()
            return True
        if 现在 - 上次检查 >= 600:
            return True
        for 项 in (前置决策 or {}).get("已到期项目") or ():
            try:
                到期时刻 = 现在 + float(项.get("剩余秒", 0) or 0)
            except (TypeError, ValueError):
                return True
            if 到期时刻 > 上次检查:
                return True
        return False

    @staticmethod
    def _金水都满不必收菜(前置决策) -> bool:
        """rc273：只有金币和圣水都满才跳过收菜。

        以前任一满就跳，12/18 08:27 刷墙后金币只剩 250 万、圣水满着，金矿照样不收。
        """
        if not isinstance(前置决策, dict) or not 前置决策.get("资源满仓"):
            return False
        满仓明细 = [str(项) for 项 in (前置决策.get("满仓明细") or ())]
        return all(any(项.startswith(币) for 项 in 满仓明细) for 币 in ("金币", "圣水"))

    def _第一次见先认号(self, 上下文) -> None:
        """rc385：还没读过档案的号先读一次几本、有什么。不然 2 本也照 19 本的例行一件件去找铸币坊、英雄征程，白花几分钟。"""
        from 模块 import 多账号隔离, 账号档案

        现在, 槽 = time.monotonic(), 多账号隔离.当前激活槽键()
        认过 = self.__dict__.setdefault("_上次先认号", {})
        if 账号档案.读取最新() is not None or 现在 - 认过.get(槽, -1e9) < 1800.0:
            return
        认过[槽] = 现在
        try:
            from 任务流程.日常 import 日常公共, 更新账号档案

            if 更新账号档案.尝试更新账号档案(上下文):      # 记下刚读过，待会儿不用马上再读一遍（一次 20 多秒）
                日常公共.写入任务记录(self.数据库, "keep_busy", {
                    **日常公共.读取任务记录(self.数据库, "keep_busy"), "上次账号刷新时间": time.time()})
        except Exception:
            记录当前异常()

    def _执行托管前置内政(self, 上下文, 检测登录, 轮次: int) -> bool:
        """24h 托管每轮开头固定顺序（大号模式不执行）：
        1. 清理障碍物（灌木丛/树/蘑菇/宝石箱）
        2. 领取金矿/圣水/黑油采集器 + 资源车 + 刷新主世界资源 + 免费日常（宝库/战令/成就/帮手/商人/铸造/装备）
        3. 查看工人是否空闲并尝试升级（不足记录）
        4. 查看研究所是否空闲并尝试研究（记录预计完成时间，临近到期自动复查）
        """
        from 任务流程.日常 import 日常公共, 清理障碍物, 每日领取
        from 模块 import 托管决策脑, 托管巡检日志

        上下文._本轮托管前置已完成保持不闲 = False
        根目录 = getattr(上下文, "_托管巡检根目录", None)
        设置 = getattr(上下文, "设置", None)

        上下文.置脚本状态(f"托管前置内政（第{轮次}轮）：开始按顺序检查清障→收菜→工人→研究所")
        if not self._日常任务前确认主世界(上下文, 检测登录, "托管前置内政前"):
            托管巡检日志.记录巡检事件(
                上下文, 阶段="托管内政", 任务键="hosting_prelude", 任务名="托管前置内政",
                状态="失败", 原因="未能进入并确认主世界主页，中止本轮前置内政",
                需要截图=True, 轮次=轮次, 根目录=根目录,
            )
            return False

        # 在读取资源与托管账本前先检测主页左上玩家名：切换游戏账号时自动隔离分槽
        try:
            from 任务流程.日常.切换账号 import 读名片
            from 模块 import 多账号隔离
            多账号隔离.检测并自动切换主页账号(上下文, 读名片=读名片)
        except Exception:
            记录当前异常()

        self._第一次见先认号(上下文)

        # 先 0.3 秒纯 OCR 刷新实时主世界资源，再交给托管决策脑计算满仓/刷墙/收菜决策，避免沿用旧缓存
        前置资源已更新 = False
        前置已发生变动 = False
        前置内政变动资源 = False
        上下文._托管前置资源可复用时间 = None
        try:
            前置资源已更新 = bool(更新家乡资源状态任务(上下文).执行())
        except Exception:
            记录当前异常()

        # 上线前先读持久化账本：核对各项距上次做了几小时几分钟、升级/研究时间是否已到
        前置决策: dict = {}
        try:
            当前态 = self.数据库.获取最新完整状态() if getattr(self, "数据库", None) is not None else None
            缓存资源 = self._取已确认家乡资源(当前态) if 当前态 is not None else None
            缓存峰值 = self._取资源历史峰值(当前态) if 当前态 is not None else {}
            缓存工人 = (getattr(当前态, "状态数据", None) or {}).get("工人状态") if 当前态 is not None else None
            前置决策 = 托管决策脑.生成本轮托管决策(
                家乡资源=缓存资源,
                历史峰值=缓存峰值,
                工人状态=缓存工人,
                设置=设置,
                根目录=根目录,
            )
            上下文.置脚本状态(f"托管决策脑（第{轮次}轮开局）：{前置决策['摘要']}")
            上下文._托管开局要点 = 托管决策脑.要紧的(前置决策["摘要"])
            到期键们 = set(前置决策.get("到期触发任务键") or ())
            if (
                到期键们 & {"builder_upgrade", "lab_upgrade"}
                and getattr(self, "数据库", None) is not None
                and self._到期项需要立即复查(前置决策)
            ):
                # 有建筑或实验室倒计时到期：立即清零 keep_busy 冷却确保马上验收并续升
                日常公共.刷新会话冷却(self.数据库, ("keep_busy",))
        except Exception:
            记录当前异常()
            前置决策 = {}

        # ---------- 步骤 1：先检查是否有灌木丛等普通障碍物需要清理 ----------
        if getattr(设置, "是否自动清理障碍物", False) is True:
            清理记录 = 日常公共.读取任务记录(self.数据库, 清理障碍物.任务键)
            try:
                from 工具包.版本管理 import 获取本地版本号
                当前版本号 = str(获取本地版本号() or "").strip()
            except Exception:
                记录当前异常()
                当前版本号 = ""
            if 当前版本号 and str(清理记录.get("版本") or "") != 当前版本号:
                # 升级新版本后自动失效旧版遗留的长冷却，立刻扫描清理障碍物
                剩余秒 = 0.0
            else:
                剩余秒 = 日常公共.冷却剩余秒(清理记录)
            清障账本评估 = ((前置决策.get("事项评估") or {}).get("clear_obstacles") or {}) if isinstance(前置决策, dict) else {}
            if 剩余秒 > 0:
                托管巡检日志.记录巡检事件(
                    上下文, 阶段="托管内政", 任务键="clear_obstacles", 任务名="清理障碍物",
                    状态="跳过(冷却中)", 原因=f"冷却剩余约 {max(1, int(剩余秒 // 60))} 分钟",
                    轮次=轮次, 根目录=根目录,
                )
            elif 清障账本评估.get("应执行") is False:
                跳过清障说明 = str(清障账本评估.get("原因") or "托管账本退避中，暂不重复清理")
                上下文.置脚本状态(f"托管前置-清理障碍物跳过：{跳过清障说明}")
                托管巡检日志.记录巡检事件(
                    上下文, 阶段="托管内政", 任务键="clear_obstacles", 任务名="清理障碍物",
                    状态="跳过(账本退避)", 原因=跳过清障说明,
                    轮次=轮次, 根目录=根目录,
                )
            else:
                try:
                    前置已发生变动 = True
                    上下文._最近障碍物清理结果 = None
                    清障成功 = bool(清理障碍物.清理障碍物(上下文))
                    清障摘要 = getattr(上下文, "_最近障碍物清理结果", None) or {}
                    清障状态 = str(清障摘要.get("状态") or ("成功" if 清障成功 else "失败"))
                    清障原因 = str(清障摘要.get("原因") or ("清理完成" if 清障成功 else "清理障碍物未确认完成"))
                    托管巡检日志.记录巡检事件(
                        上下文, 阶段="托管内政", 任务键="clear_obstacles", 任务名="清理障碍物",
                        状态=清障状态, 原因=清障原因, 详情=清障摘要,
                        需要截图=(not 清障成功 or 清障状态 in ("无候选", "无目标", "失败")),
                        轮次=轮次, 根目录=根目录,
                    )
                    try:
                        清障下次 = float(日常公共.读取任务记录(self.数据库, 清理障碍物.任务键).get("下次检查时间", 0) or 0)
                        托管决策脑.记录事项执行(
                            "clear_obstacles",
                            清障状态,
                            清障原因,
                            下次时间戳=(清障下次 if 清障下次 > time.time() else None),
                            根目录=根目录,
                        )
                    except Exception:
                        记录当前异常()
                    if not 清障成功:
                        if not 每日领取.关到主页(上下文, 最多=3):
                            try:
                                上下文.安全返回键()
                            except Exception:
                                记录当前异常()
                except Exception as 异常:
                    上下文.置脚本状态(f"托管前置-清理障碍物异常，跳过继续：{异常}")
                    托管巡检日志.记录巡检事件(
                        上下文, 阶段="托管内政", 任务键="clear_obstacles", 任务名="清理障碍物",
                        状态="异常", 原因=str(异常), 需要截图=True, 轮次=轮次, 根目录=根目录,
                    )
        else:
            托管巡检日志.记录巡检事件(
                上下文, 阶段="托管内政", 任务键="clear_obstacles", 任务名="清理障碍物",
                状态="跳过(开关关闭)", 原因="设置项 是否自动清理障碍物 未开启",
                轮次=轮次, 根目录=根目录,
            )

        if self.停止事件.is_set():
            return True

        # ---------- 步骤 2：领取金矿/圣水/黑油采集器 + 资源车 + 刷新资源 + 免费日常 ----------
        跳过收菜原因 = ""
        if isinstance(前置决策, dict) and 前置决策:
            if self._金水都满不必收菜(前置决策):
                跳过收菜原因 = "主世界金/水已满仓，跳过采集器收菜直接进入刷墙/内政"
            else:
                收菜评估 = (前置决策.get("事项评估") or {}).get("collect_resources") or {}
                if 收菜评估.get("应执行") is False:
                    跳过收菜原因 = f"托管账本判定暂不重复收菜（{收菜评估.get('原因') or '未到间隔'}）"

        if 跳过收菜原因:
            上下文._上次主世界收集时间 = time.monotonic()
            上下文.置脚本状态(f"托管前置-领取采集器跳过：{跳过收菜原因}")
            托管巡检日志.记录巡检事件(
                上下文, 阶段="托管内政", 任务键="collect_resources", 任务名="领取金矿与采集器",
                状态="跳过(满仓/不重复)", 原因=跳过收菜原因,
                需要截图=False, 轮次=轮次, 根目录=根目录,
            )
        else:
            try:
                前置已发生变动 = True
                上下文._最近资源收集结果 = None
                收集成功 = bool(self._主世界收集资源(上下文))
                收集摘要 = getattr(上下文, "_最近资源收集结果", None) or {}
                收集状态 = str(收集摘要.get("状态") or ("成功" if 收集成功 else "失败"))
                收集原因 = str(收集摘要.get("原因") or ("采集完成" if 收集成功 else "采集器收集未确认完成"))
                托管巡检日志.记录巡检事件(
                    上下文, 阶段="托管内政", 任务键="collect_resources", 任务名="领取金矿与采集器",
                    状态=收集状态, 原因=收集原因, 详情=收集摘要,
                    需要截图=(not 收集成功 or 收集状态 == "无采集器气泡"),
                    轮次=轮次, 根目录=根目录,
                )
                try:
                    托管决策脑.记录事项执行("collect_resources", 收集状态, 收集原因, 根目录=根目录)
                except Exception:
                    记录当前异常()
                if not 收集成功:
                    上下文.页面恢复失败 = True
                    return False
            except Exception as 异常:
                上下文.置脚本状态(f"托管前置-收集金矿异常：{异常}")
                托管巡检日志.记录巡检事件(
                    上下文, 阶段="托管内政", 任务键="collect_resources", 任务名="领取金矿与采集器",
                    状态="异常", 原因=str(异常), 需要截图=True, 轮次=轮次, 根目录=根目录,
                )
                上下文.页面恢复失败 = True
                return False

        当前资源: dict = {}
        历史峰值: dict = {}
        try:
            if 前置已发生变动 or not 前置资源已更新:
                前置资源已更新 = bool(更新家乡资源状态任务(上下文).执行())
            完整态 = self.数据库.获取最新完整状态()
            当前资源 = self._取已确认家乡资源(完整态) or {}
            历史峰值 = dict((完整态.状态数据 or {}).get("家乡资源历史峰值") or {})
            if 当前资源:
                托管巡检日志.记录资源快照(当前资源, 根目录=根目录)
        except Exception:
            记录当前异常()

        try:
            上下文._进攻前资源已变 = False
            每日领取.顺手做一遍(
                上下文,
                当前资源,
                历史峰值,
                跳过键集合={"clear_obstacles"},
                记录巡检=True,
            )
            if getattr(上下文, "_进攻前资源已变", False):
                前置内政变动资源 = True
                更新家乡资源状态任务(上下文).执行()
                完整态 = self.数据库.获取最新完整状态()
                新资源 = self._取已确认家乡资源(完整态) or {}
                if 新资源:
                    托管巡检日志.记录资源快照(新资源, 根目录=根目录)
        except Exception as 异常:
            上下文.置脚本状态(f"托管前置-免费日常异常，跳过继续：{异常}")
            托管巡检日志.记录巡检事件(
                上下文, 阶段="托管内政", 任务键="daily_extras", 任务名="免费日常集合",
                状态="异常", 原因=str(异常), 需要截图=True, 轮次=轮次, 根目录=根目录,
            )

        if self.停止事件.is_set():
            return True

        # rc267：主世界满仓时先刷墙再派工人。城墙是当场升完的、不占工人，可刷墙要有一个空闲工人；
        # 以前先把空出来的工人派去升建筑/王，轮到刷墙时又是 0/5，仓库一直满着溢出
        # （12/18 凌晨起金币、圣水都 2250 万满仓，一块墙都没刷）。
        if (
            getattr(设置, "满仓自动顺手刷墙", False)
            and isinstance(当前资源, dict) and 当前资源
            and not self.停止事件.is_set()
        ):
            try:
                from 模块.运行节流与复盘 import 尝试满仓顺手刷墙, 金水是否达到刷墙阈值

                from 模块 import 刷墙工人

                # rc303：钱多的时候工人一空出来、仓库过半就先刷一批，再派他去升建筑
                阈值 = 刷墙工人.刷墙阈值(上下文)
                满, 满仓明细 = 金水是否达到刷墙阈值(当前资源, 阈值比例=阈值, 历史峰值=历史峰值)
                if 满 and 阈值 >= 90:              # 离开几小时刚回来的号，「钱多」的记录早过期了
                    刷墙工人.记一笔(self.数据库, "满仓")
                if 满 and 刷墙工人.先派再刷(上下文):
                    上下文.置脚本状态(f"托管前置：主世界钱多（{'、'.join(满仓明细)}），空着的工人不止一个，先派工人，剩下的再刷墙")
                elif 满:
                    上下文.置脚本状态(
                        f"托管前置：主世界{'满仓' if 阈值 >= 90 else '钱多'}（{'、'.join(满仓明细)}），先刷墙再派工人"
                        "（城墙当场升完不占工人）"
                    )
                    前置内政变动资源 = True
                    尝试满仓顺手刷墙(self, 上下文, 当前资源, 历史峰值,
                                 **({} if 阈值 >= 90 else {"阈值比例": 阈值}))
            except Exception as 异常:
                上下文.置脚本状态(f"托管前置满仓刷墙跳过：{异常}")
            if getattr(上下文, "页面恢复失败", False):
                return False

        # ---------- 步骤 3 & 4：先查工人是否空闲并升级 → 再查研究所是否空闲并升级 ----------
        if getattr(设置, "是否保持实验室工人不闲", False) is True:
            上下文._分段唤醒 = 前置决策.get("分段唤醒", {})
            try:
                不闲结果 = self._执行保持不闲计划(上下文, 检测登录)
            finally:
                上下文._分段唤醒 = {}
            上下文._本轮托管前置已完成保持不闲 = bool(不闲结果)
            if not 不闲结果:
                托管巡检日志.记录巡检事件(
                    上下文, 阶段="托管内政", 任务键="keep_busy", 任务名="工人与研究所检查",
                    状态="失败", 原因="工人或研究所检查阶段页面不可信",
                    需要截图=True, 轮次=轮次, 根目录=根目录,
                )
                return False
        else:
            托管巡检日志.记录巡检事件(
                上下文, 阶段="托管内政", 任务键="keep_busy", 任务名="工人与研究所检查",
                状态="跳过(开关关闭)", 原因="设置项 是否保持实验室工人不闲 未开启",
                轮次=轮次, 根目录=根目录,
            )

        if 前置资源已更新 and isinstance(当前资源, dict) and 当前资源 and not 前置内政变动资源:
            上下文._托管前置资源可复用时间 = time.monotonic()
        self._工人刚空出来 = 0.0
        上下文.置脚本状态(f"托管前置内政（第{轮次}轮）完成，开始进入刷资源/星级奖励等作业")
        return True

    @staticmethod
    def _全包要做的(设置, 外层启用) -> list[str]:
        """托管接手哪几项。只看各项自己的开关；整组没勾正是要托管接手的情况：rc239~rc242 用了会看整组的
        ``任务计划是否启用``，只勾托管时一项都不打，12/17 13:45 起一场仗都没打。没到本数的不去找（2 本没有夜世界）。
        """
        from 数据库.任务数据库 import 任务开关已打开
        from 任务流程.日常.每日领取 import 还没解锁

        return [
            键 for 键 in ("event", "main_star_bonus", "ranked_battle", "main_resource", "night_star_bonus", "night_resource")
            if 键 not in 外层启用 and 任务开关已打开(设置, 键) and not 还没解锁(键)
        ]

    def _补对手强弱(self, 上下文, 探索态) -> None:
        """每次开程序看一回：以前的场次没记对手强弱，用战斗档案补上再比阵容。"""
        if getattr(self, "_补过对手强弱", False):
            return
        self._补过对手强弱 = True
        try:
            from 任务流程.主世界打鱼 import 战斗档案
            from 模块.学习 import 配兵探索

            补了 = 配兵探索.补上对手强弱(探索态, 战斗档案.读取())
            if 补了:
                上下文.置脚本状态(f"自主学习：用战斗档案补上了以前场次的对手强弱（{'、'.join(补了)}），阵容重新公平比")
        except Exception:
            记录当前异常()

    def _执行保持不闲计划(self, 上下文, 检测登录) -> bool:
        """D. 实验室和工人不闲。

        - 大号模式：保持原有顺序（研究段 → 重新确认主世界 → 工人段），行为不变。
        - 托管/新手号模式：严格按用户要求「先查工人升级 → 再查研究所升级与计时」，
          附加 G2 任务退避自救、G3 定期重识别与托管巡检日志留证。
        """
        from 任务流程.日常 import 日常公共
        from 任务流程.日常.保持不闲 import 保持不闲任务, 任务键 as 不闲任务键
        from 模块 import 托管守护, 账号模式
        try:
            from 工具包.版本管理 import 获取本地版本号
            当前版本号 = str(获取本地版本号() or "").strip()
        except Exception:
            记录当前异常()
            当前版本号 = ""

        托管模式 = 账号模式.允许托管派工人(
            getattr(上下文, "账号模式", 账号模式.大号),
            getattr(上下文, "设置", None),
        )
        记录 = 日常公共.读取任务记录(self.数据库, 不闲任务键) if 托管模式 else {}
        自救状态 = dict(记录.get("托管自救") or {}) if isinstance(记录.get("托管自救"), dict) else {}

        if 托管模式:
            任务冷却 = 托管守护.任务冷却剩余秒(自救状态, 不闲任务键, 当前版本=当前版本号)
            if 任务冷却 > 0:
                上下文.置脚本状态(
                    f"托管自救：keep_busy 退避冷却中（剩余 {int(任务冷却 // 60)} 分钟），先继续打鱼"
                )
                try:
                    from 模块 import 托管巡检日志

                    托管巡检日志.记录巡检事件(
                        上下文, 阶段="托管内政", 任务键="keep_busy", 任务名="工人与研究所检查",
                        状态="跳过(冷却中)", 原因=f"托管自救退避冷却中（剩余 {int(任务冷却 // 60)} 分钟）",
                    )
                except Exception:
                    记录当前异常()
                日常公共.请求等待(上下文, 任务冷却, "托管自救任务冷却")
                return True

        任务 = 保持不闲任务(上下文)
        if 任务.冷却中():
            if 托管模式:
                try:
                    from 模块 import 托管巡检日志

                    剩余 = 日常公共.冷却剩余秒(日常公共.读取任务记录(self.数据库, 不闲任务键))
                    _, 实验室说明, _ = 托管巡检日志.检查实验室是否临近完工(
                        根目录=getattr(上下文, "_托管巡检根目录", None)
                    )
                    原因 = f"冷却中（剩余约 {max(1, int(剩余 // 60))} 分钟）"
                    if 实验室说明:
                        原因 += f"；{实验室说明}"
                    托管巡检日志.记录巡检事件(
                        上下文, 阶段="托管内政", 任务键="keep_busy", 任务名="工人与研究所检查",
                        状态="跳过(冷却中)", 原因=原因,
                    )
                except Exception:
                    记录当前异常()
            return True

        from 模块 import 账号档案

        if 托管模式 and 托管守护.需要刷新账号档案(
            getattr(上下文, "账号模式", 账号模式.大号),
            记录.get("上次账号刷新时间"),
            间隔秒=托管守护.小村子刷新间隔秒 if 账号档案.是小村子() else 托管守护.默认档案刷新间隔秒,
            档案时间=getattr(账号档案.读取最新(), "时间", 0.0),
        ):
            if self._日常任务前确认主世界(上下文, 检测登录, "托管定期刷新账号档案前"):
                from 任务流程.日常 import 更新账号档案

                try:
                    更新账号档案.尝试更新账号档案(上下文)
                except Exception as 异常:
                    上下文.置脚本状态(f"托管定期刷新账号档案异常，继续本轮：{异常}")
                记录 = 日常公共.读取任务记录(self.数据库, 不闲任务键)
                记录["上次账号刷新时间"] = time.time()
                日常公共.写入任务记录(self.数据库, 不闲任务键, 记录)

        def _记托管失败(原因: str) -> None:
            if not 托管模式:
                return
            新记录 = 日常公共.读取任务记录(self.数据库, 不闲任务键)
            新自救 = dict(新记录.get("托管自救") or {}) if isinstance(新记录.get("托管自救"), dict) else {}
            结果 = 托管守护.记录任务失败(
                新自救, 不闲任务键, 原因=原因, 基础冷却秒=600, 最大冷却秒=1800, 当前版本=当前版本号
            )
            新记录["托管自救"] = 新自救
            日常公共.写入任务记录(self.数据库, 不闲任务键, 新记录)
            try:
                from 模块 import 托管巡检日志

                托管巡检日志.记录巡检事件(
                    上下文, 阶段="托管内政", 任务键="keep_busy", 任务名="工人与研究所检查",
                    状态="失败", 原因=原因, 需要截图=True,
                )
            except Exception:
                记录当前异常()
            if 结果["已冷却"]:
                上下文.置脚本状态(
                    f"托管自救：keep_busy 连续失败 {结果['失败次数']} 次，退避 {int(结果['冷却秒'] // 60)} 分钟"
                )

        if 托管模式:
            唤醒 = getattr(上下文, "_分段唤醒", {})
            for 名, 阶段, 入口 in (("工人","工人不闲升级段前",任务.执行工人段),
                                 ("研究","实验室不闲研究段前",任务.执行研究段)):
                if self.停止事件.is_set():
                    return True
                余 = 唤醒.get(名,0)-time.time() if isinstance(唤醒,dict) else 0
                # 账本上的完工时间会比实际晚（用了加速药水）：工人以右下角读到的为准，
                # 实验室最多隔一小时还是要去看一眼，不能干等到账本时间。
                if 余 > 0 and 名 == "工人" and (任务._读库里工人() or (0, 0))[0] > 0:
                    余 = 0
                if 名 == "研究" and (
                    time.time() - float(getattr(上下文, "_上次查研究段", 0.0) or 0.0) >= 3600
                    or 任务._实验室提前空了() is True
                ):
                    余 = 0
                if 余>0:
                    上下文.置脚本状态(f"{名}仍忙，约 {int(余)} 秒后复查")
                    continue
                if not self._日常任务前确认主世界(上下文, 检测登录, 阶段):
                    _记托管失败(f"{名}段前未确认主世界")
                    return False
                if not 入口():
                    _记托管失败(f"{名}段页面不可信")
                    return False
                if 名 == "研究":
                    上下文._上次查研究段 = time.time()
        else:
            if not self._日常任务前确认主世界(上下文, 检测登录, "实验室不闲研究段前"):
                _记托管失败("研究段前未确认主世界")
                return False
            if not 任务.执行研究段():
                _记托管失败("研究段页面不可信")
                return False
            if self.停止事件.is_set():
                return True
            if not self._日常任务前确认主世界(上下文, 检测登录, "工人不闲升级段前"):
                _记托管失败("工人段前未确认主世界")
                return False
            if not 任务.执行工人段():
                _记托管失败("工人段页面不可信")
                return False

        if 托管模式:
            新记录 = 日常公共.读取任务记录(self.数据库, 不闲任务键)
            新自救 = dict(新记录.get("托管自救") or {}) if isinstance(新记录.get("托管自救"), dict) else {}
            托管守护.记录任务成功(新自救, 不闲任务键)
            新记录["托管自救"] = 新自救
            日常公共.写入任务记录(self.数据库, 不闲任务键, 新记录)
        任务.记录完成()
        return True

    def _执行炼金转换计划(self, 上下文, 检测登录) -> bool:
        """rc279「炼金转换」单独任务：冷却中直接跳过；否则读资源、按选定方向换一次。失败不阻断后续任务。"""
        from 任务流程.日常 import 日常公共, 炼金转换

        if 日常公共.冷却剩余秒(日常公共.读取任务记录(self.数据库, 炼金转换.任务键)) > 0:
            return True
        if not self._日常任务前确认主世界(上下文, 检测登录, "炼金转换前"):
            return False
        try:
            from 模块.运行节流与复盘 import 主世界黑油上限

            更新家乡资源状态任务(上下文).执行()
            完整态 = self.数据库.获取最新完整状态()
            当前资源 = self._取已确认家乡资源(完整态) or {}
            峰值 = dict((完整态.状态数据 or {}).get("家乡资源历史峰值") or {})
            上限 = {
                "金币": int(峰值.get("金币") or 0), "圣水": int(峰值.get("圣水") or 0),
                "黑油": 主世界黑油上限(self.数据库, int(getattr(上下文.设置, "黑油储存上限", 0) or 0)),
            }
            炼金转换.炼金转换任务(上下文).执行(当前资源, 上限)
            上下文.置脚本状态(str(getattr(上下文, "_最近日常说明", "") or "炼金转换：本轮已处理"))
        except Exception as 异常:
            记录当前异常()
            上下文.置脚本状态(f"炼金转换出错，跳过并继续：{异常}")
        return self._日常任务前确认主世界(上下文, 检测登录, "炼金转换后")

    def _执行主世界面板日常计划(self, 任务键: str, 上下文, 检测登录) -> bool:
        """C1 都城捐金币 / C2 都城突袭：未校准/冷却/非突袭周末在确认页面前就安全跳过。"""
        if 任务键 == "capital_raid":
            from 任务流程.日常.都城突袭 import 都城突袭任务 as 任务类
        else:
            from 任务流程.日常.都城捐金币 import 都城捐金币任务 as 任务类
        任务 = 任务类(上下文)
        if not 任务.可以运行():
            return True
        if not self._日常任务前确认主世界(上下文, 检测登录, f"{任务键}前"):
            return False
        任务.可以运行 = lambda: True  # 已检查过，避免重复写日志/等待
        结果 = 任务.执行()
        if not 结果:
            return False
        return self._日常任务前确认主世界(上下文, 检测登录, f"{任务键}后")

    def _执行夜世界星星计划(self, 上下文, 检测登录) -> bool:
        """A. 夜世界打满星星奖励：进夜世界后逐场打，今日领满或到上限即停。"""
        from 任务流程.日常.夜世界星星 import 夜世界星星任务

        任务 = 夜世界星星任务(上下文)
        上下文._待命恢复世界 = "主世界"
        if 任务.今日已完成():
            return True
        if not 到夜世界任务(上下文).执行():
            if getattr(上下文, "_夜世界入口暂不可用", False):
                上下文.页面恢复失败 = False
                请求等待 = getattr(上下文, "请求任务计划等待", None)
                if callable(请求等待):
                    请求等待(60, "夜世界入口暂不可用")
                上下文.置脚本状态("夜世界星星：入口本轮未确认，安全跳过，稍后重试")
                return True
            上下文.页面恢复失败 = True
            上下文.置脚本状态("夜世界星星：进入夜世界失败，禁止继续点击")
            return False
        上下文._待命恢复世界 = "夜世界"
        if not self.停止事件.is_set() and self._断线时恢复游戏连接(上下文, 检测登录):
            self._执行夜世界内政与发育(上下文, 阶段="星星奖励前", 强制升级研究=False, 清障=True)
            if not self._夜世界照学习换兵(上下文):
                return False
        while not self.停止事件.is_set():
            if not self._断线时恢复游戏连接(上下文, 检测登录):
                return False
            上下文._夜世界没匹配到 = False
            结果 = 任务.打一场()
            if (结果 == "失败" and 上下文._夜世界没匹配到 is True and not getattr(上下文, "页面恢复失败", False)
                    and not self.停止事件.is_set() and self._连续确认夜世界主页(上下文, 3, 20)):
                请求等待 = getattr(上下文, "请求任务计划等待", None)
                if callable(请求等待):
                    请求等待(600, "夜世界这会儿打不了")
                上下文.置脚本状态("夜世界星星：这会儿打不了（没匹配到对手，或者兵营没补满），先去做别的，等会儿再来")
                return True
            if 结果 == "完成":
                任务.今日已完成()
                self._执行夜世界内政与发育(上下文, 阶段="星星奖励后", 强制升级研究=True, 清障=False)
                return True
            if 结果 == "失败":
                上下文.页面恢复失败 = True
                上下文.置脚本状态("夜世界星星：本场未确认完成，保留当前画面")
                return False
        return True

    def _夜世界照学习换兵(self, 上下文) -> bool:
        """人在夜世界主页：选这几场用哪套，去「编辑军队」真的换上。返回 False＝画面没收回主页，别再点了。"""
        if not getattr(getattr(self, "设置", None), "是否自适应调整配兵", False):
            return True
        try:
            from 任务流程.夜世界 import 夜世界配兵
            from 模块 import 账号档案
            from 模块.学习 import 配兵探索

            档 = 账号档案.读取最新()
            探索态 = 配兵探索.读取探索状态(上下文.数据库)
            选中 = 配兵探索.选择当前阵容(探索态, "夜世界", 配兵探索.候选夜世界阵容(档))
            配兵探索.保存探索状态(上下文.数据库, 探索态)
            目标 = str(选中.get("阵容名") or "")
            if 目标:
                上下文.置脚本状态(f"自主学习[{选中.get('阶段', '探索')}]：{选中['原因']}")
                夜世界配兵.换夜世界阵容(上下文, 目标, 档=档)
        except Exception as 异常:
            上下文.置脚本状态(f"夜世界自适应配兵检查异常，继续当前阵容：{异常}")
        return not getattr(上下文, "页面恢复失败", False)

    def _执行主世界星级奖励计划(self, 上下文, 检测登录) -> bool:
        """主世界每日先拿满胜利之星奖励：逐场拿星，读到倒计时/开箱/到上限即停。"""
        from 任务流程.日常.主世界星级奖励 import 主世界星级奖励任务

        任务 = 主世界星级奖励任务(上下文)
        上下文._待命恢复世界 = "主世界"
        if 任务.今日已完成():
            return True
        from 模块.任务时序 import 等待英雄秒
        from 任务流程.日常.夜世界星星 import 距下次重置秒
        from 任务流程.日常.日常公共 import 请求等待
        等待 = 等待英雄秒(getattr(上下文,"_本次名称档案",None), time.time(), 距下次重置秒())
        if 等待:
            上下文.置脚本状态(f"主世界拿星：可用英雄不足三个，{int(等待)} 秒后复查")
            请求等待(上下文,等待,"等待英雄回归")
            return True
        if not self._进入并确认主世界(
            上下文, "主世界星级奖励前", 允许模式选择页=True
        ):
            上下文.页面恢复失败 = True
            上下文.置脚本状态("主世界星级奖励：无法确认主世界，禁止进攻")
            return False
        while not self.停止事件.is_set():
            if not self._断线时恢复游戏连接(上下文, 检测登录):
                return False
            if not self._清理残留英雄升级详情(上下文):
                上下文.页面恢复失败 = True
                上下文.置脚本状态("主世界星级奖励：英雄详情未安全关闭，禁止进攻")
                return False
            结果 = 任务.打一场()
            if 结果 in {"完成", "等待"}:
                return True
            if 结果 == "失败":
                上下文.页面恢复失败 = True
                上下文.置脚本状态("主世界星级奖励：本场未确认完成，保留当前画面")
                return False
        return True

    空档没拿到上限 = 5
    空档歇多久秒 = 2 * 3600

    # ------------------------------------------------------------ 空跑看守（``模块/空跑看守``）
    def _现在状态(self) -> dict:
        try:
            态 = getattr(self.数据库.获取最新完整状态(), "状态数据", None)
        except Exception:
            记录当前异常()
            态 = None
        return 态 if isinstance(态, dict) else {}

    def _白跑歇着(self, 键: str, 上下文=None) -> bool:
        """这件事老是白跑，还在歇。部落战、竞赛最后半小时不歇。"""
        from 模块 import 空跑看守

        状态 = self._现在状态()
        剩 = 空跑看守.歇着(self.数据库, 键, 状态) if 状态 else 0.0
        if 剩 <= 0 or self._这个号要收尾():
            return False
        说过 = self.__dict__.setdefault("_说过歇着", {})
        到 = round((time.time() + 剩) / 60)
        if 上下文 is not None and abs(说过.get(键, 0) - 到) > 1:
            说过[键] = 到
            上下文.置脚本状态(f"空跑看守：{空跑看守.名们.get(键, 键)}老是白跑，还要歇 {max(1, 剩 / 60):.0f} 分钟，先做别的")
        return True

    def _开始一趟(self) -> tuple[dict, float]:
        from 模块 import 空跑看守

        return 空跑看守.现况(self._现在状态()), time.monotonic()

    def _结一趟(self, 上下文, 键: str, 这趟: tuple[dict, float], 成: bool | None = None) -> None:
        """这一趟花了多久、干没干成；白跑的歇一阵。中途被叫停、叫去换号、画面没回来的不算它的错。"""
        from 模块 import 大脑, 托管决策脑, 空跑看守

        try:
            状态, (前, 起) = self._现在状态(), 这趟
            if not 状态 or 成 is None and not 前:
                return
            花了 = time.monotonic() - 起
            后 = 空跑看守.现况(状态)
            抢回 = sum((大脑.多了多少(前, 后) or (0, 0, 0, 0))[2:])
            if 成 is None:
                成 = bool(空跑看守.干成了(前, 后))
            else:
                花了 = max(花了, 空跑看守.算一趟最少秒)
            if not 成 and (self.停止事件.is_set() or getattr(上下文, "页面恢复失败", False)
                          or getattr(上下文, "_内层让出外层调度", False) or self._有人点了换号()):
                return
            世 = "夜世界" if 键.startswith("night") else "主世界"
            下个 = [float(项.get("预计完成时间戳") or 0) for 项 in 托管决策脑.读取档案(
                getattr(上下文, "_托管巡检根目录", None))["进行中项目"].values() if 项.get("世界") == 世 or 键 == "学习试打"]
            歇, 连 = 空跑看守.记一趟(self.数据库, 键, 花了, 成, 状态, min((戳 for 戳 in 下个 if 戳 > time.time()), default=0.0), 抢回=抢回,
                                  出门时=str((前.get("局") or {}).get(键) or ""))
            if 歇:
                上下文.置脚本状态(f"空跑看守：{空跑看守.名们.get(键, 键)}花了 {花了:.0f} 秒一件没干成"
                           + (f"（连着 {连} 趟）" if 连 > 1 else "") + f"，歇 {max(1, 歇 / 60):.0f} 分钟，先做别的")
        except Exception:
            记录当前异常()

    def _看空转(self, 上下文) -> None:
        """每一轮开头：上一轮打没打、刷没刷墙、派没派工人。一件都没有就记一轮空转，不管从哪条路绕回来的。"""
        from 模块 import 多账号隔离, 空跑看守

        try:
            现 = 空跑看守.现况(self._现在状态())
            前, self._上轮现况 = getattr(self, "_上轮现况", None), 现
            self._空转轮数 = 0 if 前 is None or 空跑看守.干成了(前, 现) else getattr(self, "_空转轮数", 0) + 1
            if self._空转轮数 >= 空跑看守.几轮算空转:
                self.__dict__.setdefault("_空转过", {})[str(多账号隔离.读取索引().get("当前槽键") or "default")] = time.time()
        except Exception:
            记录当前异常()
            self._空转轮数 = 0

    def _空转换去哪(self, 槽们: list[dict], 设置, 状态: dict, 歇到: float, 现在: float) -> tuple[dict, str] | None:
        """连着几轮没干成事：不等「最短停留」，马上换到另一个号；那边也刚空转过就不去。"""
        from 模块 import 空跑看守, 轮流换号

        轮 = getattr(self, "_空转轮数", 0)
        if 轮 < 空跑看守.几轮算空转 or 现在 < 歇到 <= 现在 + 轮流换号.换不成歇秒 + 60:
            return None
        if 轮 < 空跑看守.手上有事几轮算 and (self._换号前手上的事(设置) or 轮流换号.手上有事(状态, 现在)):
            return None
        空过 = getattr(self, "_空转过", {})
        if any(槽.get("主号") and 槽["当前"] for 槽 in 槽们):      # 重点是主号：刚从副号回来不到一小时，宁可在这边歇着
            槽们 = [槽 for 槽 in 槽们 if 现在 - float(槽.get("更新时间") or 0.0) >= 空跑看守.主号空转多久去一次]
        目标 = 轮流换号.轮到谁([槽 for 槽 in 槽们 if 现在 - 空过.get(槽["槽键"], 0.0) >= 空跑看守.空转过多久不回去], 现在)
        return (目标, f"这边连着 {轮} 轮没干成一件事，不在这里空转") if 目标 else None

    最多睡多久秒, 最少睡多久秒 = 1800.0, 300.0

    def _学够了要歇(self) -> bool:
        """开了「学够就歇」，而且打法都试出结果了。"""
        from 模块.学习 import 学够了

        return getattr(getattr(self, "设置", None), "学够就歇", False) is True and not 学够了.还在学(self.数据库)

    def _学够了就睡(self, 上下文, 检测登录) -> bool:
        """空转、又没有别的号可去，打法也都试出结果了：把游戏放到后台歇着省电，下一件事到点就回来。睡过返回 True。

        用户 12/25：没活时先打着练，「程序学够之后就可以了」。以前一分钟、几分钟地歇，游戏一直开着画面，白耗电。
        """
        from 模块 import 吩咐, 空跑看守

        try:
            现在, 设备 = time.time(), getattr(上下文, "设备", None)
            if (getattr(self, "_空转轮数", 0) < 空跑看守.几轮算空转 or 设备 is None or not self._是否托管模式(上下文)
                    or self._这个号要收尾() or not self._学够了要歇()):
                return False
            事们 = self._接下来(上下文, self._现在状态(), 现在)
            秒 = min([self.最多睡多久秒, *(float(事["多久"]) + 30.0 for 事 in 事们)])
            if 秒 < self.最少睡多久秒 or 上下文.识别点击画面(强制=True).页面 not in ("主世界主页", "夜世界主页"):
                return False
            为 = f"，{事们[0]['话']}之前回来" if 事们 and float(事们[0]["多久"]) + 30.0 <= 秒 + 1 else ""
            上下文.置脚本状态(f"没活可做、仓库也装不下，打法都试出结果了：把游戏放到后台歇 {秒 / 60:.0f} 分钟省电{为}", int(秒) + 180)
            显示 = getattr(设备, "_输入显示参数", list)()              # MuMu 的游戏在另一层显示上
            设备.执行(["shell", " ".join(["input", *显示, "keyevent 3"])], timeout=15)
        except Exception:
            记录当前异常()
            return False
        def 最新一条():
            return max((int(件.get("编") or 0) for 件 in 吩咐.读()), default=0)      # 只留最近 80 条，数条数会数不出新的

        原来 = 最新一条()
        self._防空跑满仓待机等待(上下文, 秒, lambda: self._有人点了换号() or self._这个号要收尾() or 最新一条() != 原来)
        if not self.停止事件.is_set() and not self.继续事件.is_set():
            上下文.等待暂停恢复()                             # 你按了暂停，或者正在用模拟器：等你用完再把游戏拉回来
        if self.停止事件.is_set():
            return True
        上下文.置脚本状态("歇好了，回游戏看看有没有活", 300)
        上下文.安全重启游戏应用()
        if not 检测登录.执行(首次登录=False):
            上下文.页面恢复失败 = True
        return True

    def _空转就歇(self, 上下文) -> None:
        """空转了又换不了号：歇一两分钟再看，不再十几秒一轮原地重复。你点了换号、吩咐了事就马上醒。"""
        from 模块 import 吩咐, 托管决策脑, 空跑看守

        轮 = getattr(self, "_空转轮数", 0)
        秒 = 空跑看守.歇多久(轮)
        if 秒 <= 0 or not self._是否托管模式(上下文) or self._这个号要收尾():
            return
        try:
            下个 = 托管决策脑.扫描到期项目(托管决策脑.读取档案(getattr(上下文, "_托管巡检根目录", None)))["最早完工剩余秒"]
            秒 = min(秒, max(15.0, float(下个))) if 下个 else 秒
        except Exception:
            记录当前异常()
        几件 = len(吩咐.读())
        上下文.置脚本状态(f"空跑看守：连着 {轮} 轮没干成一件事，也没有别的号可去，不原地重复，歇 {秒:.0f} 秒再看")
        self._防空跑满仓待机等待(上下文, 秒, lambda: self._有人点了换号() or len(吩咐.读()) != 几件)

    def _今日打过几场(self) -> tuple[int, int]:
        """（主世界, 夜世界）两天内一共打了几场，用来看刚才那一趟到底打没打。"""
        from 模块 import 大脑

        try:
            按日 = 大脑.每天战绩(getattr(self.数据库.获取最新完整状态(), "状态数据", None) or {}).values()
        except Exception:
            记录当前异常()
            return 0, 0
        return sum(天[0] for 天 in 按日), sum(天[1] for 天 in 按日)

    def _满仓也打(self, 任务键: str, 记作: str, 上下文, 检测登录) -> bool:
        """临时当成「满了也继续打」跑一趟，返回真的打了没有；没打成记一趟白跑，别每一轮再跑一趟。"""
        设置 = getattr(self, "设置", None) or 上下文.设置
        设置.资源打满后动作 = self._满仓动作覆盖 = "继续打鱼"      # 托管那一轮收尾时会把设置改回来
        打前, 这趟 = self._今日打过几场(), self._开始一趟()
        try:
            self._执行任务计划项(任务键, 上下文, 检测登录)
        finally:
            self._满仓动作覆盖 = None
        打了 = self._今日打过几场() != 打前
        self._结一趟(上下文, 记作, 这趟, 成=打了)
        return 打了

    def _满仓就地练(self, 上下文) -> bool:
        """rc383：都走到开打前了才看出满仓，别的又没得做、还有阵容没试完：直接接着打，不退回去再走一遍。

        12/24 14:49 AI 说「仓库满着没别的活，拿来练打法」，走了 44 秒却被「满仓就跳过」挡回来，算成白跑，
        后面的「学习试打」又从确认主页开始重走一遍。
        """
        if getattr(上下文, "_当前处于托管全包调度", False) is not True or getattr(self, "_满仓动作覆盖", None):
            return False
        试 = self._还要练手()
        if 试 is None:
            return False
        上下文.置脚本状态(f"仓库满了，别的也没得做：接着打几场练打法（{试}）")
        self._满仓动作覆盖 = 只为练手                 # 每场重新看还要不要练；这一项做完，外面会清掉
        return True

    def _还要练手(self) -> str | None:
        """还有主世界阵容没试完、这会儿别的都没得做：返回在试什么；不该练返回 None。"""
        from 数据库.任务数据库 import 任务开关已打开
        from 模块 import 大脑
        from 模块.学习 import 配兵探索

        try:
            设置 = self.设置
            if (not (getattr(设置, "自动试打法", False) and getattr(设置, "是否自适应调整配兵", False))
                    or self._白跑歇着("学习试打") or self._这个号要收尾()):
                return None
            学 = 配兵探索.检查待学习探索(self.数据库)
            if not 学.get("需要学习") or 学.get("任务键") != "main_resource":
                return None
            状态 = self._现在状态()
            if any(键 != "main_resource" and 任务开关已打开(设置, 键) and self._值得排(键, 状态, 设置) for 键 in 大脑.键名):
                return None                          # 还有别的能做，先让它们做；轮到最后自然会来练
            return str(学.get("摘要") or "还有阵容没试完")
        except Exception:
            记录当前异常()
            return None

    def _空档练打法(self, 上下文, 检测登录) -> bool:
        """rc381：主号仓库满了、工人全忙，也不空转、不去副号攒钱，接着打几场练打法。

        12/24 用户：「我的重点明明是主号」。兵和法术不花钱，胜利之星照拿，阵容、下兵、法术越打越会，
        工人空出来时仓库也还是满的。副号不练：活派完就回主号。
        """
        from 模块 import 多账号隔离

        设置 = getattr(self, "设置", None) or 上下文.设置
        if not (getattr(设置, "自动试打法", False) and getattr(设置, "是否自适应调整配兵", False)):
            return False
        if getattr(设置, "轮流托管多个账号", False) is True and any(
                槽.get("主号") and not 槽["当前"] for 槽 in 多账号隔离.列出全部账号槽()):
            return False
        if getattr(上下文, "_外层任务下次检查时间", {}).get("main_resource", 0.0) <= time.monotonic():
            return False                              # 不是因为满仓才没打的（在歇、没搜到人）：别绕过去硬打
        if self._这个号要收尾():                     # 部落战、竞赛最后半小时要随时能去看，别被这一批占住
            return False
        if self._白跑歇着("空档练打法", 上下文) or self._学够了要歇():
            return False
        上下文.置脚本状态("空档练打法：仓库满了、工人全忙，不空等，接着打几场，练阵容、下兵和法术")
        return self._满仓也打("main_resource", "空档练打法", 上下文, 检测登录)

    def _空档打仗攒符石(self, 上下文, 检测登录) -> bool:
        """rc289：资源满了、工人也忙，反正闲着，就用拿星打法打一场攒铸造活动的符石。

        符石只有打满三星才给（12/18 实机两场 +67、+47），是铸造活动唯一卡住的材料；别的材料
        全是 1000/1000。攒够 ``每日领取.符石目标`` 就停；连着 5 场没拿到就歇 2 小时。
        """
        from 任务流程.日常 import 日常公共, 每日领取

        设置 = self.设置
        if not getattr(设置, "是否自动铸造活动", False) or not 每日领取.还缺符石(self.数据库):
            return False
        现在 = time.monotonic()
        if 现在 < float(getattr(self, "_空档打仗歇到", 0.0) or 0.0):
            return False
        前 = int(日常公共.读取任务记录(self.数据库, 每日领取.符石键).get("有") or 0)
        上下文.置脚本状态(f"空档打仗：资源满、工人忙，打一场攒铸造活动的符石（现有 {前}，攒到 {每日领取.符石目标}）")
        if not self._进入并确认主世界(上下文, "空档打仗前", 允许模式选择页=True):
            return False
        if not self._断线时恢复游戏连接(上下文, 检测登录) or not self._清理残留英雄升级详情(上下文):
            return False
        from 任务流程.日常 import 战斗糕点

        战斗糕点.用强化零食(上下文, "空档")
        上下文._拿星模式 = 上下文._空档拿星 = True
        try:
            成功 = bool(主世界打鱼任务(上下文).执行())
        finally:
            上下文._拿星模式 = 上下文._空档拿星 = False
        后 = int(日常公共.读取任务记录(self.数据库, 每日领取.符石键).get("有") or 0)
        # 入口会先把没打完的排位打掉；排位本来就不给符石，不算「没拿到」。
        没拿到 = 0 if 后 > 前 else int(getattr(self, "_空档没拿到", 0) or 0) + (not getattr(上下文, "_本场为排位赛", False))
        self._空档没拿到 = 没拿到
        上下文.置脚本状态(f"空档打仗：符石 {前} → {后}")
        if 没拿到 >= self.空档没拿到上限:
            self._空档没拿到 = 0
            self._空档打仗歇到 = time.monotonic() + self.空档歇多久秒
            上下文.置脚本状态(f"空档打仗：连着 {没拿到} 场没拿到符石，歇 {self.空档歇多久秒 // 3600} 小时再打")
        return 成功

    def _主世界又有空位(self, 上下文) -> bool:
        """满仓后定下「半小时后再看」，可中间工人空出来刷墙、升级，把钱花掉了：不用等满，马上接着打。

        12/23 09:37 刷了 10 块墙，金币从 2250 万降到 415 万，冷却还剩半小时。跟打鱼那一步用同一套满仓判断。
        """
        try:
            from 模块.运行节流与复盘 import 主世界黑油上限

            设置 = self.设置
            家乡资源 = self._取已确认家乡资源(self.数据库.获取最新完整状态())
            if 家乡资源 is None or 是否目标资源打满(
                家乡资源, getattr(设置, "战利品优先级", "均衡"), self.数据库.获取近期家乡资源峰值(),
                主世界黑油上限(self.数据库, getattr(设置, "黑油储存上限", 500_000)),
            ):
                return False
        except Exception:
            记录当前异常()
            return False
        冷却表 = getattr(上下文, "_外层任务下次检查时间", None)
        if isinstance(冷却表, dict):
            冷却表.pop("main_resource", None)
        上下文.置脚本状态(
            f"主世界仓库又有空位了（金币 {家乡资源['金币']:,}、圣水 {家乡资源['圣水']:,}），不等满仓冷却，接着打"
        )
        return True

    def _满仓动作(self) -> str:
        """rc262：托管满仓学习试打时临时改成「继续打鱼」。

        以前是改 ``设置`` 对象上的字段，可 ``self.设置`` 每次都从数据库重新读，
        改了不生效：每 50 秒「主动发起学习试打」一次，又被「满仓跳过打鱼」挡回去，
        一场没打（12/18 05:14 起空转）。
        """
        覆盖 = getattr(self, "_满仓动作覆盖", None)
        if 覆盖 == 只为竞赛:                     # 每场都重新看：这一单做完了、换成夜世界的，就停下来
            return "继续打鱼" if self._竞赛要在主世界打() else "继续下一项"
        if 覆盖 == 只为练手:                     # 一样每场重新看：阵容试完了、别的有得做了就停
            return "继续打鱼" if self._还要练手() is not None else "继续下一项"
        if 覆盖:
            return str(覆盖)
        return getattr(self.设置, "资源打满后动作", "退出")

    def _竞赛要在主世界打(self) -> bool:
        try:
            from 任务流程.活动.部落竞赛 import 满仓也要打

            状态 = getattr(self.数据库.获取最新完整状态(), "状态数据", None) or {}
            return 满仓也要打(状态.get("部落竞赛检查记录"), time.time())
        except Exception:
            记录当前异常()
            return False

    def _满仓继续下一项(self) -> bool:
        """资源打满后动作为“继续下一项”时返回 True，跳过当前满仓打鱼直接推进任务计划。"""
        try:
            return self._满仓动作() == "继续下一项"
        except Exception:
            记录当前异常()
            return False

    def _满仓继续打鱼(self, 上下文, 世界: str) -> bool:
        """资源打满后动作为“继续打鱼”时返回 True，调用方照常发起下一场进攻。"""
        try:
            动作 = self._满仓动作()
        except Exception:
            记录当前异常()
            动作 = "退出"
        if 动作 != "继续打鱼":
            return False
        已提示 = getattr(上下文, "_满仓继续打鱼已提示", set())
        if 世界 not in 已提示:
            上下文.置脚本状态(
                f"{世界}资源已接近储存上限；按设置“继续打鱼”照常进攻，"
                "多出的战利品不会入库"
            )
            上下文._满仓继续打鱼已提示 = set(已提示) | {世界}
        return True

    def _打鱼间隙检查部落竞赛(self, 上下文) -> bool:
        """连续打鱼时主世界刷资源不会结束本轮，任务计划里的 event 项
        就再也轮不到。每场进攻前（已在主页）顺带检查一次：模块自带
        冷却，未到时间只读一次数据库、不做任何点击。"""
        # 托管时任务计划里只有「24小时账号托管」，竞赛是托管自己排进去的：不算进来的话
        # 场次从来不加，10 分钟做完的任务也要干等满 30 分钟才去接下一个（12/22 17:18 实机）。
        启用任务 = getattr(上下文, "_启用任务键集合", None) or ()
        托管带着 = getattr(上下文, "_当前处于托管全包调度", False) and getattr(上下文, "_托管带着竞赛", False)
        if "event" not in 启用任务 and not 托管带着:
            return True
        if self._执行部落竞赛计划(上下文, 进攻前=True):
            return True
        上下文.页面恢复失败 = True
        上下文.置脚本状态("打鱼间隙的部落竞赛检查未能确认回到主页，禁止进攻")
        return False

    def _执行部落竞赛计划(self, 上下文, 进攻前: bool = False) -> bool:
        """部落竞赛接任务；冷却、活动结束、识别不清都返回 True 让打鱼继续。"""
        from 任务流程.日常.每日领取 import 还没解锁

        if 还没解锁("clan_games"):            # 6 本才有部落竞赛；2 本号每半小时白点一分半钟
            return True
        from 任务流程.活动.部落竞赛 import 部落竞赛任务

        摘要 = self._同步官方账号数据(上下文)
        回主世界 = None
        if not 进攻前:
            # 任务计划里的 event 项：人在夜世界时先复用通用世界切换安全回主世界，
            # 再看竞赛面板；打鱼间隙调用时本来就在主页，不需要。
            def 回主世界() -> bool:
                return self._进入并确认主世界(上下文, "部落竞赛")
        return 部落竞赛任务(上下文, 官方摘要=摘要, 回主世界=回主世界).执行(进攻前=进攻前)

    竞赛夜世界一趟几场 = 3
    竞赛夜世界最多几场 = 12

    def _手上的夜世界竞赛任务(self, 上下文) -> dict:
        """正在做、要去夜世界打的那一单的记录；没有、或已经打满 12 场不再为它跑的，返回空。"""
        try:
            from 任务流程.活动.部落竞赛 import 夜世界任务类型

            状态 = getattr(上下文.数据库.获取最新完整状态(), "状态数据", None) or {}
            记录 = 状态.get("部落竞赛检查记录") or {}
            if 记录.get("当前任务类型") != 夜世界任务类型 or 记录.get("结果") not in {"已接任务", "已有任务"}:
                return {}
            打过 = 记录.get("夜世界打了") or {}
            打满 = 打过.get("任务") == 记录.get("当前任务时间") and int(打过.get("场") or 0) >= self.竞赛夜世界最多几场
            return {} if 打满 else 记录
        except Exception:
            return {}

    def _刚接到夜世界竞赛任务(self, 上下文) -> bool:
        """打鱼间隙刚接下的一单要在夜世界做：马上去，不等这一批主世界打完（那一批有时要半小时）。"""
        记录 = self._手上的夜世界竞赛任务(上下文)
        return 记录.get("结果") == "已接任务" and 0 <= time.time() - float(记录.get("时间") or 0) < 120

    def _竞赛夜世界去几场(self, 记录: dict, 几场: int) -> int:
        """照这一单打过的几场平均涨多少，算还差几场；没打过、读不到进度就先打一趟。"""
        一趟 = min(self.竞赛夜世界一趟几场, self.竞赛夜世界最多几场 - 几场)
        try:
            现, 要 = (int(数) for 数 in 记录["当前任务进度"])
        except (KeyError, TypeError, ValueError):
            return 一趟
        if 几场 <= 0 or not 0 < 现 < 要:
            return 一趟
        return max(1, min(一趟, math.ceil((要 - 现) * 几场 / 现)))

    def _顺手看钟楼(self, 上下文) -> None:
        """为竞赛到了夜世界，顺手开免费钟楼加速、收宝石矿（rc367）。

        主号两边都满仓时不去夜世界发育，只为竞赛去：12/23 大师全忙，加速正有用，却没人看一眼。
        """
        if self.停止事件.is_set() or getattr(getattr(上下文, "设置", None), "是否夜世界自动发育", False) is not True:
            return
        try:
            from 任务流程.夜世界.夜世界发育 import 夜世界发育任务

            if self._连续确认夜世界主页(上下文, 3, 20):
                夜世界发育任务(上下文).尝试免费钟楼加速()
        except Exception as 异常:
            上下文.置脚本状态(f"顺手看夜世界钟楼时出错，不影响竞赛：{异常}")

    def _打竞赛夜世界任务(self, 上下文, 检测登录) -> bool:
        """手上的竞赛任务要在夜世界做（摧毁 8 个双管加农炮之类）：去打几场，回来马上看进度，做完接着接下一单。

        夜世界仓库满着也照打，为的是积分。一单打了 12 场还没做完就不再为它跑，等它自己到期。
        没做完就接着去，不回主世界打鱼（12/23 11:19 只差 2%，回去打了 37 分钟才又来）；一次最多连打 12 场。
        """
        from 任务流程.活动.部落竞赛 import 夜世界任务类型, 部落竞赛任务
        from 任务流程.夜世界.夜世界打鱼 import 夜世界打鱼任务

        if getattr(上下文, "数据库", None) is None:
            return True
        这次 = 0
        while 这次 < self.竞赛夜世界最多几场:
            竞赛 = 部落竞赛任务(上下文)
            记录 = 竞赛._读状态()
            if (记录.get("当前任务类型") != 夜世界任务类型 or 记录.get("结果") not in {"已接任务", "已有任务"}
                    or self.停止事件.is_set() or self._有人点了换号()):
                return True
            打过 = 记录.get("夜世界打了") if isinstance(记录.get("夜世界打了"), dict) else {}
            几场 = int(打过.get("场") or 0) if 打过.get("任务") == 记录.get("当前任务时间") else 0
            if 几场 >= self.竞赛夜世界最多几场:
                return True
            去几场, 打成 = self._竞赛夜世界去几场(记录, 几场), 0
            上下文.置脚本状态(f"部落竞赛：这一单要在夜世界做，去打 {去几场} 场（{str(记录.get('当前任务文本') or '')[:30]}）")
            if not 到夜世界任务(上下文).执行():
                上下文.页面恢复失败 = False
                上下文.置脚本状态("部落竞赛：这次没找到夜世界入口，下一轮再去")
                return True
            上下文._待命恢复世界 = "夜世界"
            if not 这次:
                self._顺手看钟楼(上下文)
                if not self._夜世界照学习换兵(上下文):
                    return False
            for _场 in range(去几场):
                if self.停止事件.is_set():
                    return True
                if not self._断线时恢复游戏连接(上下文, 检测登录):
                    return False
                # 打完退回夜世界主页要四五秒，慢一点六张图就看不到，后面两场白白不打了（12/23 11:18）
                if not self._连续确认夜世界主页(上下文, 3, 20) or not 夜世界打鱼任务(上下文).执行():
                    if getattr(上下文, "页面恢复失败", False):
                        return False
                    break
                几场, 打成, 这次 = 几场 + 1, 打成 + 1, 这次 + 1
            记录 = 竞赛._读状态()
            记录["夜世界打了"] = {"任务": 记录.get("当前任务时间"), "场": 几场}
            记录["下次检查时间"] = 0          # 回去马上看进度，做完了就接下一单
            竞赛._写状态(记录)
            上下文._待命恢复世界 = "主世界"
            if not self._执行部落竞赛计划(上下文):
                return False
            if not 打成:
                return True      # 一场都打不成，别来回跑，下一轮再去
        return True

    def _记录实际进账(self, 上下文, 净变化: dict) -> None:
        """记下这场实际抢到多少，挑对手就靠它估价；顺便说一声估得准不准。"""
        try:
            from 任务流程.主世界打鱼 import 挑对手

            行 = 挑对手.记收益(净变化)
            估 = getattr(上下文, "本场估计能抢", None)
            if 行 and isinstance(估, tuple):
                得 = 估[1](*行["抢到"].values())
                星话 = f"；估计拿 {估[2]:.1f} 星，实际 {行['星数']} 星" if len(估) > 2 and 估[2] is not None and 行.get("星数") is not None else ""
                钱话 = "仓库满着打，不算钱" if getattr(上下文, "_仓库满了只练手", False) is True else (
                    f"这场估计能抢 {估[0] / 1e4:,.0f} 万，实际抢到 {得 / 1e4:,.0f} 万")
                上下文.置脚本状态(f"[挑对手] {钱话}{星话}")
        except Exception as 异常:
            上下文.置脚本状态(f"实际进账没记成，不影响刷资源：{异常}")

    def _记录阵容收益(self, 上下文, 净变化: dict) -> None:
        """把本场资源净变化记到当前阵容名下；每满 5 场收益输出一次阵容对比。"""
        签名 = str(getattr(上下文, "本场阵容签名", "") or "")
        if not 签名:
            return
        try:
            from 任务流程.主世界打鱼 import 阵容学习
            if not 阵容学习.记录资源收益(上下文.数据库, 签名, 净变化):
                上下文.置脚本状态(f"阵容学习：本场净变化 {净变化} 明显不合理（疑似 OCR 误读），不计入阵容收益")
                return
            学习 = 阵容学习.读取(上下文.数据库)
            if 学习["阵容"].get(签名, {}).get("收益场次", 0) % 5 == 0:
                优先级 = getattr(self.设置, "战利品优先级", "均衡")
                上下文.置脚本状态(阵容学习.对比日志(学习, 签名, 优先级))
        except Exception as 异常:
            上下文.置脚本状态(f"阵容学习：收益记录失败，不影响刷资源：{异常}")

    def _同步官方账号数据(self, 上下文, 强制: bool = False):
        """按间隔读取官方 API 账号数据；未配置或失败时返回 None，不影响任务。"""
        try:
            设置 = self.设置
        except Exception:
            记录当前异常()
            return None
        令牌 = str(getattr(设置, "官方API令牌", "") or "").strip()
        标签 = str(getattr(设置, "玩家标签", "") or "").strip()
        if not 令牌 or not 标签:
            return None
        try:
            间隔秒 = max(5, int(getattr(设置, "官方数据同步间隔分钟", 30))) * 60
        except (TypeError, ValueError):
            间隔秒 = 30 * 60
        上次 = getattr(self, "_官方账号摘要", None)
        if not 强制 and 上次 is not None and time.time() - 上次.同步时间 < 间隔秒:
            return 上次
        from 服务 import 官方API
        try:
            摘要 = 官方API.同步账号(令牌, 标签)
        except Exception as 异常:  # 网络或 Token 问题只降级，不能打断游戏操作
            上下文.置脚本状态(f"[警告] 官方数据同步失败，升级任务按原流程执行：{异常}", 60)
            return 上次
        self._官方账号摘要 = 摘要
        上下文.置脚本状态(摘要.日志文本())
        try:
            上下文.数据库.更新状态("官方账号数据", 摘要.转为字典())
        except Exception as 异常:
            记录当前异常()
            _安全控制台打印(f"保存官方账号数据失败：{异常}")
        return 摘要

    def _官方数据显示已满级(self, 任务键: str, 上下文) -> bool:
        """官方数据确认目标全部满级时返回 True，调用方应跳过该升级任务。

        只在能确定时跳过；目标不在官方数据里、未配置或同步失败都返回 False。
        """
        if 任务键 not in {"hero", "pet", "research"}:
            return False
        摘要 = self._同步官方账号数据(上下文)
        if 摘要 is None:
            return False
        设置 = self.设置
        if 任务键 == "research":
            类别, 目标 = "研究", [getattr(设置, "欲升级的兵种或法术", "")]
        elif 任务键 == "pet":
            类别, 目标 = "战宠", [getattr(设置, "欲升级的战宠", "")]
        else:
            类别, 目标 = "英雄", list(getattr(设置, "欲升级的英雄或建筑", None) or [])
        目标 = [str(名).strip() for 名 in 目标 if str(名).strip()]
        if not 目标 or not all(摘要.是否满级(类别, 名) is True for 名 in 目标):
            return False
        建议 = 摘要.未满级(类别)
        上下文.置脚本状态(
            f"官方数据显示{'、'.join(目标)}已满级，跳过本次{类别}升级"
            + (f"；可改为：{'、'.join(建议[:5])}" if 建议 else f"；所有{类别}均已满级")
        )
        # 满级状态在下次同步前不会变化，避免任务计划每 5 秒重复跳过刷屏。
        try:
            等待秒 = float(max(5, int(getattr(设置, "官方数据同步间隔分钟", 30))) * 60)
        except (TypeError, ValueError):
            等待秒 = 1800.0
        请求等待 = getattr(上下文, "请求任务计划等待", None)
        if callable(请求等待):
            请求等待(等待秒, f"官方数据显示{类别}已满级")
        return True

    def _主世界收集资源(self, 上下文) -> bool:
        """主世界：先点采集器，再收资源车（被打后地图边缘出现）。"""
        if not 收集资源任务(上下文).执行():
            return False
        try:
            上下文._上次主世界收集时间 = time.monotonic()
        except Exception:
            记录当前异常()
        try:
            return bool(收集矿车任务(上下文).执行())
        except Exception as 异常:
            # 资源车只是附加收益；识别异常不影响后续刷资源。
            上下文.置脚本状态(f"资源车收集异常，已跳过：{异常}")
            return not bool(getattr(上下文, "页面恢复失败", False))

    def _初始化任务上下文(self):
        """创建设备、输入控制器和任务上下文。"""
        设置 = self.数据库.获取设置()
        允许实体设备 = bool(getattr(设置, "ADB允许实体设备", False))
        if not (设置.ADB已确认模拟器 or 允许实体设备):
            raise RuntimeError("请先在“模拟器连接”页确认目标是 Android 模拟器（或显式授权实体手机）并保存连接。")
        if not 设置.ADB设备序列号:
            raise RuntimeError("尚未配置 ADB 设备序列号；请先扫描并选择设备。")
        self.设备 = ADB设备操作类(
            设置.ADB路径,
            设置.ADB设备序列号,
            自动检测路径=getattr(设置, "ADB自动检测路径", True),
            内存保护提交额度阈值MB=getattr(设置, "内存保护提交额度阈值MB", 1536),
            允许实体设备=允许实体设备,
        )
        self.设备.设置目标包名(设置.部落冲突包名)
        # 冷启动等待横竖屏稳定时可被停止请求及时打断。
        self.设备.停止事件 = self.停止事件
        self.设备.继续事件 = self.继续事件
        self.设备.检查会话输入 = self._检查会话输入
        self.op = ADB屏幕(self.设备, 日志回调=self.记录日志)
        try:
            from 应用.异常留证 import 安装帧缓存

            安装帧缓存(self.op)
        except Exception:
            记录当前异常()
        return 设置, self._建任务上下文(设置)

    def _建任务上下文(self, 设置, 说模式: bool = True):
        """用现成的设备和屏幕建一份干净的上下文；换账号时只重建这一份，不重连模拟器。"""
        运行鼠标 = 鼠标控制器(self.设备)
        上下文 = 任务上下文(
            消息队列=self.消息队列,
            数据库=self.数据库,
            停止事件=self.停止事件,
            继续事件=self.继续事件,
            置脚本状态=self.记录日志,
            续期心跳=self.续期心跳,
            op=self.op,
            设备=self.设备,
            鼠标=运行鼠标,
            键盘=键盘控制器(self.设备),
        )
        if 说模式 and 上下文.允许派工人():
            上下文.置脚本状态("当前运行于账号托管模式（新手号）：自动按账号方案跟跑工人与研究队列")
        # 所有原始鼠标路径（包括连点、长按、直接按下）共用轻量页面
        # 识别和宝石安全检查；识别结果在极短缓存内复用，避免高频下兵
        # 为每个物理点击重复 ADB screencap。
        运行鼠标._安全点击检查回调 = 上下文.输入前安全检查
        运行鼠标._停止事件 = self.停止事件
        # rc183：本会话尚未确认资源基线；第一次家乡资源 OCR 若与旧快照（可能是
        # 几天前的）大幅不同，首读与独立复读一致即接受为新基线。
        上下文._本会话资源基线已确认 = False
        上下文._维护重试一次, self._维护重试一次 = getattr(self, "_维护重试一次", False), False
        # 上下文.置脚本状态("开始执行",1000)
        # 双击源码入口或从未配置 UTF-8 的控制台启动时，stdout 可能仍是
        # cp1252。设置内容包含中文，不能让辅助日志的编码异常杀死任务线程。
        try:
            _安全控制台打印(f"本次运行模式：{getattr(设置, '账号模式', '大号')}")
        except (UnicodeEncodeError, OSError, ValueError):
            pass
        return 上下文

    def _收尾的事(self, 状态: dict, 现在: float) -> list:
        """部落战、部落竞赛快结束前要回来看一轮的（``模块/收尾排班``）。"""
        from 任务流程.日常 import 部落战进攻
        from 模块 import 收尾排班

        return 收尾排班.事们(状态, 现在, 打部落战=部落战进攻.用户开了(self),
                       做竞赛=getattr(self.设置, "是否部落竞赛接任务", False) is True)

    def _别的号到点(self) -> tuple[dict, str] | None:
        """别的号的部落战、部落竞赛只剩最后半小时，还有机会没用：返回（那个号, 为什么）。一分钟看一次记录，不碰画面。"""
        from 模块 import 多账号隔离, 收尾排班, 轮流换号

        if getattr(getattr(self, "设置", None), "轮流托管多个账号", False) is not True:
            return None
        上次 = getattr(self, "_收尾上次看", None)
        if 上次 and time.monotonic() - 上次[0] < 60:
            return 上次[1]
        现在 = time.time()
        # 刚换过没换成的（「切换ID」里找不到那个号），隔五分钟再试，别每打一场就去开一次
        没换成 = float(多账号隔离.读取索引().get("换号歇到") or 0.0) - 轮流换号.换不成歇秒
        到点 = None if 现在 < 没换成 + 300 else 收尾排班.约好的(
            多账号隔离.列出全部账号槽(),
            lambda 槽键: self._收尾的事((多账号隔离.读快照(槽键) or {}).get("状态") or {}, 现在), 现在)
        self._收尾上次看 = (time.monotonic(), 到点)
        return 到点

    def _这个号要收尾(self) -> bool:
        """现在这个号自己的部落战、部落竞赛到了最后半小时，还没看完、打完：先别换走。"""
        状态 = getattr(self.数据库.获取最新完整状态(), "状态数据", None) or {}
        return any(件.该在场 for 件 in self._收尾的事(状态, time.time()))

    def _有人点了换号(self) -> bool:
        """你点了换号，或者别的号的部落战、部落竞赛快结束了：手上的做完一件就停，马上去换。"""
        try:
            from 模块 import 多账号隔离, 轮流换号

            if self._别的号到点() and not self._这个号要收尾():
                return True
            return 轮流换号.点了要换的(多账号隔离.列出全部账号槽(), 多账号隔离.想换到(), time.time()) is not None
        except Exception:
            记录当前异常()
            return False

    def _要换去(self) -> tuple[dict, str] | None:
        """现在该不该换号：你点的优先，其次按轮流托管的规则和参谋的建议。只看记录，不碰画面。"""
        try:
            from 模块 import 多账号隔离, 换号参谋, 轮流换号

            现在, 设置, 索引 = time.time(), getattr(self, "设置", None), 多账号隔离.读取索引()
            槽们 = 多账号隔离.列出全部账号槽()
            点的 = 轮流换号.点了要换的(槽们, 索引.get("想换到"), 现在)
            if 点的:
                return 点的, "你在界面上点了换号"
            if getattr(设置, "轮流托管多个账号", False) is not True:
                return None
            if not (别处 := 多账号隔离.像在别处用着(现在)):
                if self._这个号要收尾():
                    return None
                if 到点 := self._别的号到点():
                    return 到点
                if 空 := self._空转换去哪(槽们, 设置, self._现在状态(), float(索引.get("换号歇到") or 0.0), 现在):
                    return 空
            # 登录了还没进去过的号也要轮到，不然开了轮流托管却永远不去
            全部 = 槽们 + [{**号, "槽键": "", "当前": False} for 号 in 多账号隔离.没进去过的()]
            状态 = getattr(self.数据库.获取最新完整状态(), "状态数据", None) or {}
            主号有活 = self._看主号(槽们, 设置, 状态, 现在)
            建议 = 换号参谋.有效建议(索引.get("换号建议"), str(索引.get("当前槽键") or "default"), 现在)
            return 轮流换号.该换到(
                全部, 设置, 状态, 主号有活=主号有活,
                有事=self._换号前手上的事(设置), 别处在用=别处,
                歇到=float(索引.get("换号歇到") or 0.0),
                建议=建议, 那边闲着=self._那边闲着(建议, 设置, 状态, 现在), 现在=现在)
        except Exception:
            记录当前异常()
            return None

    def _看主号(self, 槽们: list[dict], 设置, 状态: dict, 现在: float) -> str:
        """人在副号时，主号那边有什么事要做；没有、在主号、不分主副就是空的。"""
        if not any(槽.get("主号") and not 槽["当前"] for 槽 in 槽们):
            return ""
        from 应用 import 多账号概览
        from 模块 import 换号参谋

        留 = getattr(设置, "留一个工人刷墙", False) is True
        卡们 = 多账号概览.全部账号(状态, getattr(设置, "账号模式", "大号"), 现在)
        主 = next((换号参谋.局势(卡, 现在, 留) for 卡 in 卡们 if 卡.主号 and not 卡.当前), None)
        return 换号参谋.主号的活(主) if 主 is not None else ""

    def _那边闲着(self, 建议: dict | None, 设置, 状态: dict, 现在: float) -> bool:
        """建议去的那个号，现在是不是真有工人闲着（留着刷墙的不算）。"""
        键 = 建议.get("槽键") if isinstance(建议, dict) and 建议.get("换") else ""
        if not 键:
            return False
        from 应用 import 多账号概览
        from 模块 import 换号参谋

        留 = getattr(设置, "留一个工人刷墙", False) is True
        for 卡 in 多账号概览.全部账号(状态, getattr(设置, "账号模式", "大号"), 现在):
            if 卡.槽键 == 键:
                return not 卡.没进去过 and bool(换号参谋.局势(卡, 现在, 留)["闲工人"])
        return False

    def _看看要不要换号(self, 上下文, 检测登录) -> None:
        """每轮开头看一眼：用户点了换号，或者这个号没事可做了，就切到另一个已经登录的号。

        切过去以后抛 ``换号后重新开始``，由 ``_任务流程`` 换一份干净的上下文重新进村。
        """
        from 任务流程.日常 import 切换账号
        from 模块 import 多账号隔离, 轮流换号

        try:
            现在, 索引 = time.time(), 多账号隔离.读取索引()
            self._听换号参谋(上下文, 索引, 现在)
            定 = self._要换去()
            看名单 = 定 is None and 轮流换号.该看名单(索引, 现在)
            if 定 is None and not 看名单:
                return
            if not self._日常任务前确认主世界(上下文, 检测登录, "看账号前"):
                return
            if 看名单:
                名单 = 切换账号.看名单(上下文)
                if 名单 is None:
                    多账号隔离.记切换名单([])       # 没绑 Supercell ID 或打不开，明天再看
                elif len(名单) > 1:
                    上下文.置脚本状态(f"这台电脑上登录了 {len(名单)} 个号，总览页的「我的账号」里可以换")
                return
        except Exception as 异常:
            记录当前异常()
            上下文.置脚本状态(f"看账号出错，跳过：{异常}")
            return
        self._换到(上下文, *定)

    def _听换号参谋(self, 上下文, 索引: dict, 现在: float) -> None:
        """有新想好的就写进日志；旧了就在后台再想一次，下一场或下一轮用。"""
        from 应用 import 多账号概览
        from 数据库.任务数据库 import 任务开关已打开
        from 模块 import 多账号隔离, 换号参谋, 轮流换号

        设置 = getattr(self, "设置", None)
        当前槽 = str(索引.get("当前槽键") or "default")
        建议 = 索引.get("换号建议")
        if (isinstance(建议, dict) and 建议.get("从") == 当前槽
                and 建议.get("时间") != getattr(self, "_说过的换号建议", None)):
            self._说过的换号建议 = 建议.get("时间")
            先做完 = ""
            if 建议.get("换"):
                状态 = getattr(self.数据库.获取最新完整状态(), "状态数据", None) or {}
                先做完 = self._换号前手上的事(设置) or 轮流换号.手上有事(状态, 现在)
                if not 先做完 and (差 := 轮流换号.还要待几分钟(
                        多账号隔离.列出全部账号槽(), 设置, 现在, 状态, self._那边闲着(建议, 设置, 状态, 现在))):
                    先做完 = f"这边还要待 {差} 分钟"
            上下文.置脚本状态(换号参谋.说法(建议, 多账号隔离.称呼(建议)) + (f"（{先做完}，先不换）" if 先做完 else ""))
            上下文._参谋先做 = "" if 建议.get("换") else str(建议.get("先做") or "")
        轮流 = getattr(设置, "轮流托管多个账号", False) is True
        if self._叫大脑想(上下文, 设置, 当前槽, 轮流, 现在):
            return
        if 换号参谋.该想了(建议, 当前槽, 轮流, 现在):
            状态 = getattr(self.数据库.获取最新完整状态(), "状态数据", None) or {}
            有事 = self._换号前手上的事(设置)
            卡们 = [卡 for 卡 in 多账号概览.全部账号(状态, getattr(设置, "账号模式", "大号"), 现在)
                  if 卡.当前 or (卡.轮流 and 卡.让开到 <= 现在)]
            到 = 多账号隔离.当前账号信息().get("到达时间") or 现在
            换号参谋.后台想(设置, 卡们, max(0.0, 现在 - 到), 有事 or 轮流换号.手上有事(状态, 现在),
                       [名 for 名, (键, _) in 换号参谋.先做选项.items() if 任务开关已打开(设置, 键) and self._值得排(键, 状态, 设置)])

    def _叫大脑想(self, 上下文, 设置, 当前槽: str, 轮流: bool, 现在: float, 还要打几场: int | None = None) -> bool:
        """让内置 AI 在后台排好先做哪件、资源怎么打、换不换号。返回 True＝这些归它管，不用再问换号参谋。

        ``还要打几场``：手上这一批还在打时先想下一轮用；平时在一轮开头叫，情况跟提前想的一样就不再想。
        没想好、没答上来，这一轮照规则走，不等它。
        """
        from 应用 import 多账号概览
        from 数据库.任务数据库 import 任务开关已打开
        from 模块 import 多账号隔离, 大脑, 换号参谋, 空跑看守

        if not 大脑.开着(设置) or getattr(设置, "是否开启账号托管", False) is not True:
            return False
        try:
            状态 = getattr(self.数据库.获取最新完整状态(), "状态数据", None) or {}
            键们 = [键 for 键 in 大脑.键名 if 任务开关已打开(设置, 键) and self._值得排(键, 状态, 设置)]
            局 = 大脑.收集(self.数据库, 设置, 键们, 现在, self._接下来(上下文, 状态, 现在), 还要打几场 or 0,
                        getattr(上下文, "_托管巡检根目录", None), 记得=空跑看守.记得(self.数据库, 状态, 现在))
            局["提前"] = 还要打几场 is not None
            if not 大脑.该想了(当前槽, 局):
                if 大脑.在想():
                    return True
                有建议 = not 轮流 or 换号参谋.有效建议(
                    多账号隔离.读取索引().get("换号建议"), 当前槽, 现在) is not None
                return 有建议 and 大脑.取安排(当前槽, 现在) is not None      # 换号这题没答上来，就让换号参谋来
            局["上次"], 新话 = 大脑.结上次的账(self.数据库, 局["现状"])
            if 新话:
                上下文.置脚本状态(新话)
            局["交代"] = 大脑.玩家交代(getattr(上下文, "_托管巡检根目录", None))
            卡们 = [卡 for 卡 in 多账号概览.全部账号(状态, getattr(设置, "账号模式", "大号"), 现在)
                  if 卡.当前 or (卡.轮流 and 卡.让开到 <= 现在)] if 轮流 else []
            留 = getattr(设置, "留一个工人刷墙", False) is True
            势们 = [换号参谋.局势(卡, 现在, 留) for 卡 in 卡们[:len(换号参谋.号名)]]
            到 = 多账号隔离.当前账号信息().get("到达时间") or 现在
            if not 局["事"]:
                return False
            大脑.后台想(设置, 局, 当前槽, 卡们, 势们, max(0.0, 现在 - 到))
            return True
        except Exception:
            记录当前异常()
            return False

    def _接下来(self, 上下文, 状态: dict, 现在: float) -> list[dict]:
        """三小时内会发生什么（这个号的工人、研究、星星，另一个号的工人）。没开 AI 也用得上。"""
        from 模块 import 换号参谋, 预告

        设置, 别的 = getattr(self, "设置", None), []
        if getattr(设置, "轮流托管多个账号", False) is True:
            from 应用 import 多账号概览

            for 卡 in 多账号概览.全部账号(状态, getattr(设置, "账号模式", "大号"), 现在):
                if not 卡.当前 and 卡.轮流 and not 卡.没进去过:
                    秒 = 换号参谋.局势(卡, 现在)["下个工人"]
                    if 秒:
                        别的.append((f"{'主号' if 卡.主号 else '副号'}（{卡.大本营} 本）", float(秒)))
        return 预告.收集(self.数据库, 设置, 状态, getattr(上下文, "_托管巡检根目录", None), 别的, 现在)

    def _提前准备(self, 上下文, 还要打几场: int | None = None) -> None:
        """手上这件还在做，就先备好下一件（用户 12/23：「虽然现在在做 1 但是已经在准备 2 了」）。

        1. 两小时内工人或实验室要空出来、下一项要用的钱又不多：现在起专抢那种。没开 AI 也做；
           大脑已经定了专抢哪种的，听大脑的；你自己指定了优先抢哪种的，听你的。
        2. 开了 AI：这一批还在打，就让它先把下一轮想好，做完直接接上。
        """
        try:
            from 模块 import 吩咐, 多账号隔离, 大脑, 预告

            for 话 in 吩咐.核对(self.数据库, getattr(上下文, "_托管巡检根目录", None)):
                上下文.置脚本状态(f"你吩咐的：{话}")
            设置, 现在 = getattr(self, "设置", None), time.time()
            if getattr(设置, "是否开启账号托管", False) is not True or getattr(设置, "托管动态优先级调度", True) is False:
                return
            状态 = getattr(self.数据库.获取最新完整状态(), "状态数据", None) or {}
            事们 = self._接下来(上下文, 状态, 现在)
            话 = 预告.说法(事们)
            资 = 状态.get("家乡资源") if isinstance(状态.get("家乡资源"), dict) else {}
            限 = 资.get("储罐参考上限") or {}
            仓 = {名: int(资[名]) / int(限[名]) for 名 in ("金币", "圣水") if 资.get(名) is not None and 限.get(名)}
            有 = {名: int(资[名]) for 名 in ("金币", "圣水") if 资.get(名) is not None}
            币, 事 = 预告.要备的钱(事们, 仓, 有)
            焦点 = getattr(上下文, "_AI建议战利品优先级", None)
            有定的 = isinstance(焦点, tuple) and len(焦点) == 2 and time.monotonic() < float(焦点[1] or 0.0)
            if 币 and not 有定的 and str(getattr(设置, "战利品优先级", "均衡") or "均衡") == "均衡":
                上下文._AI建议战利品优先级 = (币, time.monotonic() + max(600.0, 事["多久"]))
                上下文._专抢来源 = "提前准备"
                上下文.置脚本状态(f"提前准备：{预告.说法([事])}，"
                             + (预告.差多少(事, 大脑.每场抢多少(状态, 现在).get(币)) or f"现在才 {仓[币]:.0%}") + f"，从这一场起专抢{币}")
            elif 有定的 and not 币 and getattr(上下文, "_专抢来源", "") == "提前准备":
                上下文._AI建议战利品优先级 = None          # 攒够了，或者那件事已经过去
            if 话 and 预告.大意(事们) != getattr(self, "_说过的接下来", None):
                self._说过的接下来 = 预告.大意(事们)
                上下文.置脚本状态(f"接下来：{话}")
            if 还要打几场 is not None and 大脑.开着(设置):
                self._叫大脑想(上下文, 设置, str(多账号隔离.读取索引().get("当前槽键") or "default"),
                            getattr(设置, "轮流托管多个账号", False) is True, 现在, 还要打几场)
        except Exception:
            记录当前异常()

    def _照大脑排(self, 上下文, 规则顺序: list[str]) -> list[str]:
        """托管排先后时用大脑想好的安排；没有就原样返回。"""
        from 模块 import 多账号隔离, 大脑

        try:
            if not 大脑.开着(getattr(self, "设置", None)):
                return 规则顺序
            安排 = 大脑.取安排(str(多账号隔离.读取索引().get("当前槽键") or "default"), 等=大脑.最多等)
            排过 = 大脑.照着排(规则顺序, 安排) if 安排 else []
            if not 排过:
                return 规则顺序
            想过 = set(安排["顺序"])                 # 没得做的（竞赛满分了）没拿去问它，日志里也不写成它安排的
            安排["顺序"] = [键 for 键 in 排过 if 键 in 想过 and 键 not in (安排.get("先放着") or [])] or 排过
            规则里能做的 = [键 for 键 in 规则顺序 if 键 in 想过] or 规则顺序
            if 安排.get("打几场"):
                上下文._托管本轮主世界单批上限 = int(安排["打几场"])
            焦点 = getattr(上下文, "_AI建议战利品优先级", None)
            if 安排.get("专抢") and not (isinstance(焦点, tuple) and len(焦点) == 2 and time.monotonic() < float(焦点[1] or 0.0)
                                       and 焦点[0] == "黑水"):         # 灵活参谋让专抢黑油的，先听它的
                上下文._AI建议战利品优先级 = (安排["专抢"], time.monotonic() + 大脑.安排管多久)
                上下文._专抢来源 = "AI"
            if 安排["时间"] != getattr(self, "_说过的安排", None):
                self._说过的安排 = 安排["时间"]
                上下文.置脚本状态(大脑.说法(安排, 规则里能做的))
                大脑.记账(self.数据库, 安排, 规则里能做的, 安排["现状"])
            return 排过
        except Exception:
            记录当前异常()
            return 规则顺序

    def _现在有得做(self, 键: str, 状态: dict, 设置) -> bool:
        """给参谋挑「先做什么」以前，先把明摆着没得做的拿掉；看不准的留着。

        12/23 夜里主号夜世界满着、大师全忙，参谋还是六次叫先去夜世界，每次白跑一分半。
        """
        try:
            from 任务流程.日常.每日领取 import 还没解锁

            if 还没解锁(键):                     # 2 本没有夜世界、竞赛、排位：AI 排活时也别放进去
                return False
            if 键 == "night_star_bonus":
                from 任务流程.日常 import 日常公共

                记 = 日常公共.读取任务记录(self.数据库, "night_star_bonus")
                return not (记.get("已领满") and 记.get("日期") == time.strftime("%Y-%m-%d")) and self._现在有得做("night_resource", 状态, 设置)
            if 键 == "night_resource":
                满 = 夜世界资源满仓状态(状态.get("夜世界资源") or {})
                大师 = 状态.get("夜世界工人状态") or {}
                if not (满.get("任一满仓") and 大师.get("空闲") == 0):
                    return True
                from 任务流程.夜世界.摆放新建筑 import 还要攒圣水

                return bool(还要攒圣水(self.数据库, 状态.get("夜世界资源")))
            if 键 == "ranked_battle":
                from 任务流程.主世界打鱼 import 排位状态

                return 排位状态.托管有待打排位(self.数据库, 设置)[0]
            if 键 == "main_star_bonus":
                from 任务流程.日常 import 主世界星级奖励

                记录 = 主世界星级奖励.读取记录(self.数据库)
                return float(记录.get("冷却截止") or 0) <= time.time() and int(记录.get("宝箱") or 0) < 1
            if 键 == "event":
                from 任务流程.活动.活动日历 import 当前活动状态
                from 模块 import 收尾排班

                return 当前活动状态("部落竞赛").状态 == "进行中" and 收尾排班.竞赛现在有得做(状态.get("部落竞赛检查记录"))
        except Exception:
            记录当前异常()
        return True

    def _值得排(self, 键: str, 状态: dict, 设置) -> bool:
        return self._现在有得做(键, 状态, 设置) and not self._白跑歇着(键)

    def _主世界工人刚空(self, 上下文) -> str:
        """上次看过工人以后，主世界又有升级到点了：写明是哪个；没有是空的。每一项只说一次。

        12/25 14:06 主号看工人时弓箭女皇还差几秒，接着去夜世界打了 11 分钟（仓库满着，白打），那个工人一直空着。
        """
        try:
            from 模块 import 托管决策脑

            现在 = time.time()
            工人 = (getattr(self.数据库.获取最新完整状态(), "状态数据", None) or {}).get("工人状态") or {}
            看过, 说过 = float(工人.get("更新时间") or 0.0), self.__dict__.setdefault("_说过空了", set())
            项们 = (托管决策脑.读取档案(getattr(上下文, "_托管巡检根目录", None)).get("进行中项目") or {}).values()
            for 项 in 项们:
                if not isinstance(项, dict) or 项.get("世界") != "主世界" or 项.get("类别") != "建筑":
                    continue
                完成 = float(项.get("预计完成时间戳") or 0.0)
                if 看过 and 看过 < 完成 <= 现在 and (项.get("键"), 完成) not in 说过:
                    说过.add((项.get("键"), 完成))
                    return f"主世界的{项.get('名称')}升完了，工人空出来了"
        except Exception:
            记录当前异常()
        return ""

    def _换号前手上的事(self, 设置) -> str:
        # 12/25 13:07 新号刚升到 3 本、两个工人都空了、仓库满着，要派活得等下一轮开头；换号检查排在前面，一个没派就走了
        if 0 <= time.time() - float(getattr(self, "_工人刚空出来", 0.0) or 0.0) <= 900:
            return "工人刚空出来，还没派活"
        try:
            from 任务流程.主世界打鱼 import 排位状态

            可打, _ = 排位状态.托管有待打排位(self.数据库, 设置)
            return "排位还没打完" if 可打 else ""
        except Exception:
            记录当前异常()
            return ""

    def _换到(self, 上下文, 目标: dict, 原因: str) -> None:
        from 任务流程.日常 import 切换账号
        from 模块 import 多账号隔离, 轮流换号

        原来的 = 多账号隔离.当前账号信息()
        if 多账号隔离.像在别处用着():
            多账号隔离.让开(原来的["槽键"])
        上下文.置脚本状态(f"换号：{原因}，切到{多账号隔离.称呼(目标)}")
        结果 = 切换账号.点到(上下文, 目标)
        多账号隔离.想换到(取消=True)
        if 结果 == "点了":
            raise 换号后重新开始(目标, 原来的)
        说 = {"已经是了": "现在就是这个号", "没找到": "「切换ID」里没有这个号，先在游戏里把它登录一次",
             "打不开": "「切换ID」没打开"}.get(结果, 结果)
        上下文.置脚本状态(f"换号没换成：{说}")
        多账号隔离.记换号歇到(time.time() + 轮流换号.换不成歇秒)

    def _换上新账号的上下文(self, 旧上下文, 换: 换号后重新开始):
        """设备和屏幕接着用，其余运行状态全部重来；识字模型也留着，省得再载一次。"""
        from 模块 import 账号模式

        新 = self._建任务上下文(self.数据库.获取设置(), 说模式=False)
        新._锁定账号模式 = 账号模式.大号        # UID 还没核对，先按最保守的来：不升王、不碰宝石
        新._启动检查完成 = True
        for 名 in ("_共享OCR引擎", "_共享YOLO检测器"):
            if getattr(旧上下文, 名, None) is not None:
                setattr(新, 名, getattr(旧上下文, 名))
        新.检查会话输入 = self._检查会话输入
        新._换号 = 换
        新._还没核对是哪个号 = True
        self._当前上下文 = 新
        self._补过对手强弱 = False
        self._官方账号摘要 = None
        self._满仓动作覆盖 = None
        self._空档没拿到 = 0
        self._空档打仗歇到 = 0.0
        self._收尾上次看 = None       # rc383：不清的话，刚换到的号还会被当成「别的号到点了」，自己换自己、锁半小时
        self._上轮现况, self._空转轮数, self._说过歇着 = None, 0, {}
        生命周期.丢弃旧帧(新)
        return 新

    @staticmethod
    def _开机先不认号(上下文) -> None:
        """有两个号以上时，停机期间可能在模拟器里换过号：看过 UID 以前，主页上读到的工人数先别记。

        12/25 09:49 停在 2 本号上切去主号再开机，主号的「0/6」又写进了 2 本号的快照（rc393）。
        """
        from 模块 import 多账号隔离

        try:
            上下文._还没核对是哪个号 = len(多账号隔离.列出全部账号槽()) > 1
        except Exception:
            记录当前异常()

    def _换号后核对(self, 上下文) -> None:
        """进村以后读 UID，把账本、战绩、设置都换成这个号的；在别处开着就马上让开。"""
        from 任务流程.日常 import 切换账号
        from 模块 import 多账号隔离, 大脑, 账号模式, 轮流换号

        换 = getattr(上下文, "_换号", None)
        if 换 is None:
            # 平时开始挂机：有两个号以上才花几秒看一眼 UID，防止停机时在模拟器里换过号
            try:
                片 = 切换账号.读名片(上下文) if len(多账号隔离.列出全部账号槽()) > 1 else None
                if 片 and 切换账号.核对(上下文, 片).get("切换"):
                    上下文.置脚本状态(f"现在是{多账号隔离.称呼(多账号隔离.当前账号信息())}，已接上它自己的账本和战绩")
                多账号隔离.补到达时间()
            except Exception:
                记录当前异常()
            finally:
                上下文._还没核对是哪个号 = False
            return
        上下文._换号 = None
        上下文._参谋先做 = str(换.目标.get("先做") or "")      # 参谋说换过去先忙哪样
        多账号隔离.记换号建议(None)
        大脑.忘掉()                    # 上次待在这个号时排的已经旧了，换号建议也清了，重新想

        try:
            对 = 切换账号.到了核对(上下文, 换.目标)
        finally:
            上下文._还没核对是哪个号 = False
        现 = 多账号隔离.当前账号信息()
        if 对 or getattr(上下文, "_读到UID", False):
            上下文._锁定账号模式 = 账号模式.当前模式(getattr(上下文, "设置", None))
        if not 对:
            上下文.置脚本状态(f"换号：没换过去，现在还是{多账号隔离.称呼(现)}，半小时后再试")
            多账号隔离.记换号歇到(time.time() + 轮流换号.换不成歇秒)
            return
        上下文.置脚本状态(f"换号：已经是{多账号隔离.称呼(现)}，它自己的账本、战绩和设置都接上了，"
                   f"权限按「{getattr(上下文, '_锁定账号模式', 账号模式.大号)}」")
        if 多账号隔离.像在别处用着() and 换.原来的.get("槽键") != 现["槽键"]:
            上下文.置脚本状态("换号：刚进来就连着被挤下线，这个号正在别的设备上玩，让开 2 小时，换回原来的号")
            多账号隔离.让开(现["槽键"])
            回去 = next((项 for 项 in 多账号隔离.列出全部账号槽() if 项["槽键"] == 换.原来的["槽键"]), None)
            if 回去 is not None:
                多账号隔离.清断线()
                self._换到(上下文, 回去, "先让开")

    精准清零最短间隔秒 = 300.0
    夜世界刷墙安全中止冷却秒 = 1800.0
    # rc183：满仓刷墙一次触发最多连续批次（每批受“单次顺手刷墙上限”1-2 块约束）。
    满仓刷墙最多连续批次 = 3
    战后资源复用最长秒 = 60.0

    def _尝试精准清零页面恢复失败(self, 上下文, 任务键: str = "") -> bool:
        """rc182 #9：进入安全待命前先记录来源/原因/时间，并只读复核两帧。

        非致命（非内存/哥布林/宝石保护）且连续两帧确认干净高置信主页时，
        直接精准清零并重新开始本轮，避免残留旧状态把已在主页的机器人
        卡进 10 分钟待命；任何不满足条件的情况都交回原待命流程。
        """
        获取记录 = getattr(上下文, "获取页面恢复失败记录", None)
        尝试清零 = getattr(上下文, "尝试在确认安全主页时清零页面恢复失败", None)
        if not callable(获取记录) or not callable(尝试清零):
            return False
        记录 = 获取记录() or {}
        try:
            时间文本 = time.strftime(
                "%H:%M:%S", time.localtime(float(记录.get("时间") or time.time()))
            )
            上下文.置脚本状态(
                f"[页面恢复失败] 任务={任务键 or '未知'} 来源={记录.get('来源') or '未标注'} "
                f"原因={记录.get('原因') or '未标注'} 时间={时间文本} "
                f"致命={'是' if 记录.get('致命') else '否'}"
            )
        except Exception:
            记录当前异常()
        if (
            记录.get("致命")
            or self.停止事件.is_set()
            or getattr(上下文, "_宝石保护已触发", False)
            or getattr(上下文, "_内存保护已触发", False)
        ):
            return False
        # 限频：同一任务反复失败时不能靠精准清零形成快速重试环；5 分钟内
        # 只放行一次，其余交回原有待命流程（含完整退避与复核）。
        现在 = time.monotonic()
        限频表 = getattr(上下文, "_精准清零最近时间", None)
        if not isinstance(限频表, dict):
            限频表 = {}
            上下文._精准清零最近时间 = 限频表
        上次 = 限频表.get(任务键)
        if 上次 is not None and 现在 - float(上次) < self.精准清零最短间隔秒:
            return False
        for 序号 in range(2):
            if self.停止事件.is_set():
                return False
            if 序号:
                上下文.脚本延时(600)
            try:
                结果 = 上下文.识别点击画面(强制=True)
            except Exception:
                记录当前异常()
                return False
            if 尝试清零(结果, getattr(上下文, "_点击识别截图", None), 0.75, 2) or not getattr(
                上下文, "页面恢复失败", False
            ):
                限频表[任务键] = time.monotonic()
                return True
            if int(getattr(上下文, "_页面恢复安全主页连帧", 0) or 0) <= 0:
                return False
        return False

    def _等待人工恢复主世界(self, 上下文, 检测登录, 允许断线重连: bool = True) -> bool:
        """安全待命入口：待命内部（如断线重连）再次触发宿主机内存保护时，
        暂停请求不能冒泡到线程顶层把线程结束，而要回到预算轮询继续等待。
        用户的停止请求始终优先。

        ``允许断线重连=False`` 供满仓待机使用：满仓时保持离线是既定
        策略，断线弹窗仍只读等待人工处理。"""
        for _ in range(1000):
            try:
                if not 允许断线重连:
                    return self._安全待命单次(
                        上下文, 检测登录, 允许断线重连=False
                    )
                return self._安全待命单次(上下文, 检测登录)
            except 主机内存保护暂停请求 as 内存暂停:
                if self.停止事件.is_set() or self.停止原因:
                    return False
                上下文.置脚本状态(
                    f"安全待命期间再次触发宿主机内存保护，继续只读等待预算恢复：{内存暂停}"
                )
                上下文.页面恢复失败 = True
        self.停止事件.set()
        上下文.置脚本状态("安全待命期间内存保护反复触发，保持停止，需人工复核")
        return False

    待命云层多久就切 = 130.0      # 正常匹配最久 106 秒

    def _待命云层重连(self, 上下文, 页面: str, 图像=None) -> None:
        """待命时一直停在匹配页或断了连接的暗云上：不会自己好，切出去再切回来（一小时有次数上限）。"""
        from 模块.检测.断连云层 import 是断连云层

        切换 = getattr(上下文, "切出去再切回来", None)
        if not callable(切换) or not (页面 == "搜索对手中" or (页面 in ("未知", "") and 是断连云层(图像))):
            self._待命云层起 = None
            return
        现在 = _安全待命单调时间()
        if getattr(self, "_待命云层起", None) is None:
            self._待命云层起 = 现在
        记录 = [t for t in (getattr(self, "_重新打开游戏时间", None) or []) if 现在 - t < 3600.0]
        if 现在 - self._待命云层起 < self.待命云层多久就切 or len(记录) >= self.一小时最多打开几次:
            return
        self._重新打开游戏时间, self._待命云层起 = [*记录, 现在], None
        上下文.置脚本状态(f"安全待命：停在云层 {self.待命云层多久就切:.0f} 秒没动，像是连接断了；切出去再切回来")
        try:
            切换()
        except Exception:
            记录当前异常()

    def _安全待命单次(self, 上下文, 检测登录, 允许断线重连: bool = True) -> bool:
        """任务进入安全停机分支后只读待命，确认回城后再接续任务。"""
        待命恢复世界 = str(
            getattr(上下文, "_待命恢复世界", "主世界") or "主世界"
        ).strip()
        待命恢复世界 = (
            "夜世界" if 待命恢复世界 in {"夜世界", "建筑大师", "Builder Base"}
            else "主世界"
        )
        内存保护已触发 = bool(getattr(上下文, "_内存保护已触发", False))
        检查可恢复 = getattr(上下文, "是否可自动恢复主机内存保护", None)
        可恢复主机内存 = callable(检查可恢复) and bool(检查可恢复())
        if 内存保护已触发 and not 可恢复主机内存:
            # OCR/native 分配失败等未分类内存错误没有可验证的恢复条件；
            # 保留停止状态，不能用截图检查是否“看起来恢复了”。
            self.停止事件.set()
            上下文.置脚本状态(
                "检测到非宿主机预算类型的内存保护，保持停止；不截图、不重连，需人工复核"
            )
            return False

        if self.停止事件.is_set():
            if self.停止原因:
                上下文.置脚本状态(
                    f"收到明确停止请求（{self.停止原因}），不等待页面恢复"
                )
                return False
            # 页面保护分支会先置停止事件以阻止后续点击；这类保护停机
            # 应进入只读复核，不能被同一事件挡在待命循环之外。
            self.停止事件.clear()
            # 与外部停止并发时，停止原因优先，防止清除刚到达的停止信号。
            if self.停止原因:
                self.停止事件.set()
                上下文.置脚本状态(
                    f"等待恢复时收到明确停止请求（{self.停止原因}），保持停止"
                )
                return False
            上下文.置脚本状态(
                "页面保护已进入只读恢复等待；继续复核画面，不发送游戏输入"
            )
        连续安全页面帧 = 0
        连续安全页面键 = None
        连续安全页面开始时间 = None
        连续安全页面上次时间 = None
        # 自动恢复额度按滑动时间窗口计（rc169 夜间现场：旧版上下文级计数
        # 从不清零，整个会话只能自动恢复一次，第二次断线后 901 秒停机）。
        # 窗口内最多 N 次：真正反复失败（恢复后马上又进待命）仍会在额度
        # 用完后保持只读待命；隔了足够久的独立待命事件则重新获得额度。
        自动恢复次数上限 = self._安全待命自动恢复窗口上限()
        安全页面最小帧间隔秒 = 2.5
        安全页面最大帧间隔秒 = 15.0
        安全页面确认最短秒 = 5.0
        自动恢复次数 = self._安全待命窗口内自动恢复次数(上下文)
        自动恢复上限已记录 = False
        上次心跳 = _安全待命单调时间()
        待命开始时间 = 上次心跳
        上次防闲置时间 = 待命开始时间
        self._本次会话待命次数 = int(getattr(self, "_本次会话待命次数", 0) or 0) + 1
        self._更新过夜运行看板(上下文)
        非战斗待命已累计秒 = 0.0
        上次非战斗告警时钟 = 待命开始时间
        已触发待命超时告警 = False
        try:
            待命总时长上限秒 = max(
                0.0, float(getattr(self, "安全待命总时长上限秒", 900.0) or 0.0)
            )
        except (TypeError, ValueError):
            待命总时长上限秒 = 900.0
        待命总时长起点 = 待命开始时间
        已尝试超时重启游戏 = False
        try:
            原始阈值 = getattr(getattr(上下文, "设置", None), "未知页面待命通知秒数", None)
            if 原始阈值 is None and getattr(self, "数据库", None) is not None:
                原始阈值 = getattr(self.设置, "未知页面待命通知秒数", 180)
            待命告警阈值秒 = max(0, int(180 if 原始阈值 is None else 原始阈值))
        except Exception:
            记录当前异常()
            待命告警阈值秒 = 180
        上次截图失败状态 = 0.0
        上次内存状态 = 0.0
        断线页已记录 = False
        断线重连尝试次数 = 0
        断线重连最多次数 = 3
        上次断线重连时间 = None
        结算连续帧 = 0
        结算上次帧时间 = None
        结算回营尝试次数 = 0
        结算回营最多次数 = 4
        换兵弹层收起次数 = 0
        圣水车弹窗关闭已尝试 = False
        待命记着的: dict = {}
        活动宝箱上次检查 = None
        活动宝箱次数 = 0
        星级奖励连续帧 = 0
        星级奖励上次帧时间 = None
        星级奖励确认次数 = 0
        零食弹窗连续帧 = 0
        零食弹窗上次帧时间 = None
        零食弹窗关闭次数 = 0
        误开窗口关闭次数 = 0
        关窗钮点过次数 = 0
        战斗中待命已记录 = False
        最近页面 = getattr(上下文, "_最近点击页面结果", None)
        最近页面名称 = str(getattr(最近页面, "页面", "") or "")
        已确认战后流程 = bool(
            getattr(上下文, "_战斗结束已确认", False)
            or 最近页面名称 in {"战斗结算", "战斗奖励选择", "战斗星级奖励"}
        )
        if 已确认战后流程:
            # 结果页失败后人工点击回营时，可能先出现限时宝箱动画。
            # 安全待命也要在这段窗口识别其明确的“跳过/领取”按钮，
            # 否则只读页面循环会永远停在未知动画页。
            # 进入此分支的证据来自已确认的结果页，不再把该场标记为
            # 仍在战斗；这只影响页面识别分流，不会发送任何输入。
            上下文._战斗中 = False
            上下文._战后星级奖励检查截止时间 = max(
                float(
                    getattr(上下文, "_战后星级奖励检查截止时间", 0.0)
                    or 0.0
                ),
                _安全待命单调时间() + 180.0,
            )
            上下文._战后奖励OCR检查时间 = 0.0
        上下文.置脚本状态(
            f"任务已进入安全待命：暂停所有游戏输入，等待人工处理并确认回到{待命恢复世界}主页"
        )
        self.记录日志("安全待命：等待人工处理或游戏内恢复；当前不发送游戏输入", 120)
        if 自动恢复次数 >= 自动恢复次数上限:
            上下文.置脚本状态(
                f"安全待命自动恢复上限已达{自动恢复次数上限}次（滑动窗口内）；继续只读等待人工确认，防止反复进出待命"
            )
            self.记录日志(
                f"安全待命自动恢复上限已达{自动恢复次数上限}次（滑动窗口内）；保持只读待命",
                120,
            )
            自动恢复上限已记录 = True

        节流设置 = getattr(上下文, "设置运行节流场景", None)
        原节流场景 = getattr(上下文, "_运行节流场景", "活跃")
        if callable(节流设置):
            节流设置("待命观察")
        防休眠 = getattr(self, "_获取防休眠控制器", lambda: None)()
        检查释放 = getattr(上下文, "检查空闲或内存释放识别模型", None)

        try:
          while not self.停止事件.is_set():
            继续事件 = getattr(self, "继续事件", None)
            if 继续事件 is not None and not 继续事件.is_set():
                等待暂停 = getattr(上下文, "等待暂停恢复", None)
                if callable(等待暂停):
                    等待暂停(轮询秒=0.5)
                else:
                    while (
                        not 继续事件.is_set()
                        and not self.停止事件.is_set()
                    ):
                        if 防休眠 is not None:
                            防休眠.允许休眠()
                        if callable(检查释放):
                            检查释放(检查间隔秒=10.0)
                        继续事件.wait(timeout=0.5)
                    if (
                        not self.停止事件.is_set()
                        and 防休眠 is not None
                        and 继续事件.is_set()
                    ):
                        防休眠.保持唤醒()
            if self.停止事件.is_set():
                break
            if 防休眠 is not None and (继续事件 is None or 继续事件.is_set()):
                防休眠.保持唤醒()
            # 仅由待命任务线程在确实通过一轮检查时续期，卡死仍会超时。
            self.续期心跳(120, "安全待命复核")
            if callable(检查释放):
                检查释放(检查间隔秒=10.0)

            if callable(检查可恢复) and 检查可恢复():
                检查预算恢复 = getattr(上下文, "检查主机内存预算恢复", None)
                if not callable(检查预算恢复):
                    self.停止事件.set()
                    上下文.置脚本状态(
                        "主机内存保护恢复接口不可用，保持停止且不截图"
                    )
                    return False
                try:
                    预算已恢复, 内存诊断 = 检查预算恢复()
                except Exception as 异常:
                    记录当前异常()
                    预算已恢复 = False
                    内存诊断 = f"主机内存预算复核异常：{异常}"

                if not 预算已恢复:
                    当前时间 = _安全待命单调时间()
                    if 当前时间 - 上次内存状态 >= 60.0:
                        上下文.置脚本状态(
                            f"主机内存仍未连续恢复，暂不截图：{内存诊断}；10秒后复查"
                        )
                        上次内存状态 = 当前时间
                    if self.停止事件.wait(timeout=10.0):
                        break
                    continue

                # 外部停止在资源检查期间到达时，必须优先于恢复标记清理。
                if self.停止原因 or self.停止事件.is_set():
                    break
                清除内存保护 = getattr(上下文, "清除主机内存保护", None)
                if not callable(清除内存保护):
                    self.停止事件.set()
                    上下文.置脚本状态(
                        "主机内存保护清理接口不可用，保持停止且不截图"
                    )
                    return False
                清除内存保护()
                if getattr(上下文, "_内存保护已触发", False):
                    self.停止事件.set()
                    上下文.置脚本状态(
                        "主机内存保护未能安全清除，保持停止且不截图"
                    )
                    return False
                上下文.置脚本状态(
                    f"主机内存预算已连续恢复：{内存诊断}；开始只读页面复核"
                )
                # 下一轮才允许截图，并且仍需现有的连续双帧目标主页确认。
                continue

            try:
                页面结果 = 上下文.识别点击画面(强制=True)
                截图错 = None
            except 图像获取失败 as 异常:
                页面结果, 截图错 = None, 异常
            # 识别点击画面 自己会接住截图失败、只回 None（12/26 01:04 起十几分钟都走这条，死机判断一次也没叫到），
            # 所以还要看 op 记着的上一次截图是不是断的。
            if 截图错 is not None or (页面结果 is None and getattr(getattr(上下文, "op", None), "截图中断", False) is True):
                当前时间 = _安全待命单调时间()
                if 当前时间 - 上次截图失败状态 >= 60.0:
                    上下文.置脚本状态(
                        f"安全待命期间截图暂不可用，继续低频等待：{截图错 or '上一次没截到'}"
                    )
                    上次截图失败状态 = 当前时间
                if 允许断线重连 and self._死机了就重开(上下文, "", None, 当前时间):
                    待命总时长起点 = _安全待命单调时间()

            # 页面复核截图也可能首次触发宿主机提交额度护栏。上下文会先
            # 设置停止事件来阻断所有截图/点击；这里必须把它转成预算轮询，
            # 否则下一次循环会因停止事件直接退出，绕过上面的安全恢复流程。
            if callable(检查可恢复) and 检查可恢复():
                if self.停止原因:
                    上下文.置脚本状态(
                        f"等待内存预算恢复时收到明确停止请求（{self.停止原因}），保持停止"
                    )
                    return False
                self.停止事件.clear()
                # 与外部停止并发时，停止原因优先，不能清除用户刚发出的停止。
                if self.停止原因:
                    self.停止事件.set()
                    上下文.置脚本状态(
                        f"内存预算复核时收到明确停止请求（{self.停止原因}），保持停止"
                    )
                    return False
                上下文.置脚本状态(
                    "待命截图触发宿主机内存保护；停止截图，切换为低频预算复核"
                )
                continue

            页面 = str(getattr(页面结果, "页面", "") or "")
            世界 = str(getattr(页面结果, "世界", "") or "")
            try:
                可信度 = float(getattr(页面结果, "可信度", 0.0) or 0.0)
            except (TypeError, ValueError):
                可信度 = 0.0
            if 页面结果 is not None and not 待命记着的.get("留过图"):
                from 应用.异常留证 import 留待命开头

                待命记着的["留过图"] = True
                留待命开头(getattr(上下文, "_点击识别截图", None), 页面)

            # rc356：游戏闪退/退到桌面：画面是模拟器桌面，下面那些认窗口、问模型的都没用，直接重新打开。
            # rc376：「战斗结算」也查。12/23 04:24 游戏没了，桌面被认成结算页，点了 4 次回营，晚了 3 分钟才重开。
            if 允许断线重连 and 页面 not in {"主世界主页", "夜世界主页", "战斗中"}:
                刚打开 = self._安全待命游戏不在就打开(上下文, 待命记着的)
                if 刚打开:
                    待命总时长起点 = _安全待命单调时间()
                if 刚打开 is not None:
                    页面 = "游戏不在前台"
                    世界, 可信度 = "", 0.0
                self._待命云层重连(上下文, 页面, getattr(上下文, "_点击识别截图", None))
            if 允许断线重连 and 页面结果 is not None and self._死机了就重开(
                    上下文, 页面, getattr(上下文, "_点击识别截图", None), _安全待命单调时间()):
                待命总时长起点 = _安全待命单调时间()
                continue

            # rc288：活动奖励开出的免费宝箱（「点击！」「跳过」都在原位才算）没人收就一直停在这里
            # （12/18 17:36~17:43）。只点宝箱和「继续」，最多收 3 次，收完关窗回主页。
            if 页面 == "未知" and 活动宝箱次数 < 3:
                当前时间 = _安全待命单调时间()
                if 活动宝箱上次检查 is None or 当前时间 - 活动宝箱上次检查 >= 15.0:
                    活动宝箱上次检查 = 当前时间
                    if self._安全待命收活动宝箱(上下文):
                        活动宝箱次数 += 1
                        continue

            if 页面 == "断线弹窗":
                连续安全页面帧 = 0
                连续安全页面键 = None
                连续安全页面开始时间 = None
                连续安全页面上次时间 = None
                结算连续帧 = 0
                if not 断线页已记录:
                    断线页已记录 = True
                    上下文.置脚本状态(
                        "安全待命检测到断线弹窗；按现有断线重连流程尝试游戏内重新登入"
                        if 允许断线重连
                        else "安全待命只读检测到断线弹窗；满仓待机不自动点击重连，等待人工处理后复核安全页面"
                    )
                当前时间 = _安全待命单调时间()
                if (
                    允许断线重连
                    and 断线重连尝试次数 < 断线重连最多次数
                    and (
                        上次断线重连时间 is None
                        or 当前时间 - 上次断线重连时间 >= 60.0
                    )
                ):
                    断线重连尝试次数 += 1
                    上次断线重连时间 = 当前时间
                    self._安全待命断线重连(
                        上下文, 检测登录, 断线重连尝试次数, 断线重连最多次数
                    )
            elif 页面 == "战斗结算" and 可信度 >= 0.90:
                连续安全页面帧 = 0
                连续安全页面键 = None
                连续安全页面开始时间 = None
                连续安全页面上次时间 = None
                当前时间 = _安全待命单调时间()
                if (
                    结算上次帧时间 is not None
                    and 安全页面最小帧间隔秒
                    <= 当前时间 - 结算上次帧时间
                    <= 安全页面最大帧间隔秒
                ):
                    结算连续帧 += 1
                else:
                    结算连续帧 = 1
                结算上次帧时间 = 当前时间
                if 结算连续帧 >= 2 and 结算回营尝试次数 < 结算回营最多次数:
                    结算回营尝试次数 += 1
                    结算连续帧 = 0
                    self._安全待命结算回营(
                        上下文,
                        待命恢复世界,
                        结算回营尝试次数,
                        结算回营最多次数,
                    )
                elif 结算连续帧 == 1:
                    上下文.置脚本状态(
                        "安全待命识别到战斗结算页；等待下一帧复核后按原流程点击回营"
                    )
            elif 页面 == "更换部队弹窗":
                连续安全页面帧 = 0
                连续安全页面键 = None
                连续安全页面开始时间 = None
                连续安全页面上次时间 = None
                结算连续帧 = 0
                if 换兵弹层收起次数 < 2:
                    换兵弹层收起次数 += 1
                    上下文.置脚本状态(
                        f"安全待命识别到夜世界更换部队弹窗；只收起弹层（第{换兵弹层收起次数}/2次）"
                    )
                    关闭换兵 = getattr(上下文, "关闭更换部队弹窗", None)
                    if callable(关闭换兵):
                        try:
                            关闭换兵()
                        except Exception as 异常:
                            上下文.置脚本状态(
                                f"安全待命收起更换部队弹窗失败，保持只读待命：{异常}"
                            )
            elif 页面 == "战斗星级奖励":
                连续安全页面帧 = 0
                连续安全页面键 = None
                连续安全页面开始时间 = None
                连续安全页面上次时间 = None
                # 夜世界“勝利之星獎勵！”是单按钮确认弹窗：连续两帧确认后
                # 只点“確定”（内部再 OCR 排除宝石/购买/加速并复核消失），
                # 最多 2 次；其余战后奖励页仍只读等待。
                当前时间 = _安全待命单调时间()
                if (
                    星级奖励上次帧时间 is not None
                    and 安全页面最小帧间隔秒
                    <= 当前时间 - 星级奖励上次帧时间
                    <= 安全页面最大帧间隔秒
                ):
                    星级奖励连续帧 += 1
                else:
                    星级奖励连续帧 = 1
                星级奖励上次帧时间 = 当前时间
                确认星级奖励 = getattr(上下文, "安全待命确认战斗星级奖励", None)
                if (
                    可信度 >= 0.90
                    and 星级奖励连续帧 >= 2
                    and 星级奖励确认次数 < 2
                    and callable(确认星级奖励)
                ):
                    星级奖励确认次数 += 1
                    星级奖励连续帧 = 0
                    上下文.置脚本状态(
                        f"安全待命连续两帧确认勝利之星獎勵弹窗，只点確定（第{星级奖励确认次数}/2次）"
                    )
                    try:
                        确认星级奖励()
                    except 主机内存保护暂停请求:
                        raise
                    except Exception as 异常:
                        上下文.置脚本状态(
                            f"安全待命确认星级奖励弹窗失败，保持只读待命：{异常}"
                        )
                    上下文._战斗中 = False
                else:
                    上下文.置脚本状态(
                        "安全待命检测到勝利之星獎勵弹窗；等待下一帧复核后只点確定"
                        if 星级奖励确认次数 < 2
                        else "安全待命只读检测到战后奖励页；不点击或收起，继续等待明确安全页面"
                    )
            elif 页面 in ("升级详情弹窗", "选择卡片弹窗") and 可信度 >= 0.90:
                # 商人、建筑详情这类带红 X 的窗口不会自己关，不处理就会停一整晚。
                # 「选超级兵」也一样：12/25 01:44 主号停在这个窗上 9 分钟，直到自己断线。
                连续安全页面帧 = 0
                连续安全页面键 = None
                连续安全页面开始时间 = None
                连续安全页面上次时间 = None
                是选兵 = 页面 == "选择卡片弹窗"
                关闭误开 = getattr(上下文, "清理选择卡片弹窗" if 是选兵 else "关闭误开的窗口", None)
                if 误开窗口关闭次数 < 3 and callable(关闭误开):
                    误开窗口关闭次数 += 1
                    try:
                        关闭误开() if 是选兵 else 关闭误开("安全待命")
                    except 主机内存保护暂停请求:
                        raise
                    except Exception as 异常:
                        上下文.置脚本状态(f"安全待命关闭窗口失败，保持只读待命：{异常}")
            elif 页面 == "零食提示弹窗":
                连续安全页面帧 = 0
                连续安全页面键 = None
                连续安全页面开始时间 = None
                连续安全页面上次时间 = None
                当前时间 = _安全待命单调时间()
                if (
                    零食弹窗上次帧时间 is not None
                    and 安全页面最小帧间隔秒
                    <= 当前时间 - 零食弹窗上次帧时间
                    <= 安全页面最大帧间隔秒
                ):
                    零食弹窗连续帧 += 1
                else:
                    零食弹窗连续帧 = 1
                零食弹窗上次帧时间 = 当前时间
                清理零食 = getattr(上下文, "清理零食提示弹窗", None)
                if (
                    可信度 >= 0.90
                    and 零食弹窗连续帧 >= 2
                    and 零食弹窗关闭次数 < 2
                    and callable(清理零食)
                ):
                    零食弹窗关闭次数 += 1
                    零食弹窗连续帧 = 0
                    上下文.置脚本状态(
                        f"安全待命连续两帧确认零食提示弹窗，执行安全关闭（第{零食弹窗关闭次数}/2次，绝不使用/兑换）"
                    )
                    try:
                        清理零食()
                    except 主机内存保护暂停请求:
                        raise
                    except Exception as 异常:
                        上下文.置脚本状态(
                            f"安全待命关闭零食提示弹窗失败，保持只读待命：{异常}"
                        )
                else:
                    上下文.置脚本状态(
                        "安全待命检测到零食提示弹窗；等待下一帧复核后执行安全关闭"
                        if 零食弹窗关闭次数 < 2
                        else "安全待命零食提示弹窗关闭已达上限，保持只读待命等待明确安全页面"
                    )
            elif 页面 == "圣水车弹窗":
                连续安全页面帧 = 0
                连续安全页面键 = None
                连续安全页面开始时间 = None
                连续安全页面上次时间 = None
                # 只点右上角关闭 X 回到夜世界主页；待命期间不点“收集”。
                if not 圣水车弹窗关闭已尝试:
                    圣水车弹窗关闭已尝试 = True
                    关闭圣水车 = getattr(上下文, "关闭圣水车弹窗", None)
                    if callable(关闭圣水车):
                        try:
                            关闭圣水车()
                        except Exception as 异常:
                            上下文.置脚本状态(
                                f"安全待命关闭圣水车弹窗失败，保持只读待命：{异常}"
                            )
            elif 页面 == "宝箱领奖页":
                连续安全页面帧 = 0
                连续安全页面键 = None
                连续安全页面开始时间 = None
                连续安全页面上次时间 = None
                上下文.置脚本状态(
                    "安全待命只读检测到宝箱领奖页；不点击领奖按钮，继续等待明确安全页面"
                )
            elif 页面 == "战斗中" and 可信度 >= 0.90:
                # 战斗仍在进行时不能“恢复”：接续任务计划会在战场里开下一
                # 轮（部落竞赛/主世界刷资源），世界识别必然失败并再次待命，
                # 还白白耗掉唯一的自动恢复额度（rc164 11-27 21:57 现场）。
                # 只读等待战斗自然结束，由上面的结算页分支回营，回到
                # 主世界/夜世界主页后再按安全页条件恢复。
                连续安全页面帧 = 0
                连续安全页面键 = None
                连续安全页面开始时间 = None
                连续安全页面上次时间 = None
                结算连续帧 = 0
                if not 战斗中待命已记录:
                    战斗中待命已记录 = True
                    上下文.置脚本状态(
                        "安全待命确认战斗仍在进行；不消耗自动恢复额度，只读等待战斗结束并回营后再恢复"
                    )
            elif (
                (
                    页面 in {"主世界主页", "夜世界主页"}
                    and 世界 == 页面.removesuffix("主页")
                    and 可信度 >= 0.70
                )
                or (
                    页面 == "主世界战斗模式选择"
                    and 世界 == "主世界"
                    and 可信度 >= 0.90
                )
            ):
                # 每帧按滑动窗口重算：长时间待命期间旧的恢复记录可能已过期。
                自动恢复次数 = self._安全待命窗口内自动恢复次数(上下文)
                if 自动恢复次数 >= 自动恢复次数上限:
                    if not 自动恢复上限已记录:
                        上下文.置脚本状态(
                            f"当前已连续识别安全页面{页面}，但自动恢复上限{自动恢复次数上限}次已用完；保持只读待命"
                        )
                        self.记录日志(
                            f"安全页面{页面}达到稳定条件，但自动恢复上限已用完；继续只读待命",
                            120,
                        )
                        自动恢复上限已记录 = True
                    # F7：仅在已确认安全主页且无弹窗/无保护锁、处于只读待命时，
                    # 每 4 分钟执行一次无害微小缩放手势，防止 10 分钟空闲断线。
                    当前防闲置时钟 = _安全待命单调时间()
                    防闲置间隔秒 = float(getattr(self, "安全待命防闲置间隔秒", 240.0) or 240.0)
                    if (
                        页面 in {"主世界主页", "夜世界主页"}
                        and 世界 == 页面.removesuffix("主页")
                        and 可信度 >= 0.70
                        and not bool(getattr(上下文, "_宝石保护已触发", False))
                        and not bool(getattr(上下文, "_内存保护已触发", False))
                        and 当前防闲置时钟 - 上次防闲置时间 >= 防闲置间隔秒
                    ):
                        防闲置 = getattr(上下文, "防闲置安全缩放", None)
                        if callable(防闲置):
                            try:
                                if 防闲置(页面结果=页面结果):
                                    上下文.置脚本状态(
                                        f"安全待命防闲置：已确认{页面}且无弹窗，执行无害缩放手势防止空闲断线"
                                    )
                            except Exception as 异常:
                                上下文.置脚本状态(f"安全待命防闲置手势跳过：{异常}")
                        上次防闲置时间 = 当前防闲置时钟
                    连续安全页面帧 = 0
                    连续安全页面键 = None
                    连续安全页面开始时间 = None
                    连续安全页面上次时间 = None
                else:
                    当前安全页面键 = (页面, 世界)
                    当前时间 = _安全待命单调时间()
                    if 连续安全页面键 != 当前安全页面键:
                        连续安全页面帧 = 1
                        连续安全页面键 = 当前安全页面键
                        连续安全页面开始时间 = 当前时间
                    else:
                        帧间隔 = (
                            当前时间 - 连续安全页面上次时间
                            if 连续安全页面上次时间 is not None
                            else 0.0
                        )
                        if (
                            安全页面最小帧间隔秒
                            <= 帧间隔
                            <= 安全页面最大帧间隔秒
                        ):
                            连续安全页面帧 += 1
                        else:
                            连续安全页面帧 = 1
                            连续安全页面开始时间 = 当前时间
                    连续安全页面上次时间 = 当前时间
                    安全页面持续秒 = (
                        当前时间 - 连续安全页面开始时间
                        if 连续安全页面开始时间 is not None
                        else 0.0
                    )
                    if (
                        连续安全页面帧 >= 3
                        and 安全页面持续秒 >= 安全页面确认最短秒
                    ):
                        自动恢复次数 = self._记录安全待命自动恢复(上下文)
                        是战斗模式选择页 = 页面 == "主世界战斗模式选择"
                        上下文._主世界战斗模式选择页 = 是战斗模式选择页
                        # 只在已确认世界的主页/模式页恢复：任务计划从头接续，
                        # 各任务按 _待命恢复世界 与自身世界复核决定是否走
                        # 现有安全切世界流程（夜世界主页 → 主世界）。
                        上下文._战斗中 = False
                        上下文._待命恢复世界 = 世界
                        if not 是战斗模式选择页:
                            # rc296：主页已连续确认，宝石窗早没了；锁不解开的话恢复后
                            # 第一步就「宝石保护已触发，禁止进入主世界」，5 次后彻底停住。
                            上下文._宝石保护已触发 = False
                        页面说明 = (
                            "主世界战斗模式选择页"
                            if 是战斗模式选择页
                            else 页面
                        )
                        恢复日志 = (
                            f"安全待命自动恢复：连续{连续安全页面帧}帧、"
                            f"跨{安全页面持续秒:.1f}秒确认{页面说明}；"
                            f"自动恢复{自动恢复次数}/{自动恢复次数上限}次，接续任务计划"
                        )
                        上下文.置脚本状态(恢复日志)
                        self.记录日志(恢复日志, 120)
                        return True
            elif 页面 == "游戏不在前台":
                连续安全页面帧 = 0
                连续安全页面键 = None
                连续安全页面开始时间 = None
                连续安全页面上次时间 = None
                结算连续帧 = 0
            else:
                连续安全页面帧 = 0
                连续安全页面键 = None
                连续安全页面开始时间 = None
                连续安全页面上次时间 = None
                结算连续帧 = 0
                # 大本营升级后的剧情引导会隐藏 HUD，页面识别为未知/多按钮
                # 弹窗。只在允许游戏内恢复（非满仓只读待命）时，由剧情引导
                # 识别给出两帧一致的箭头/对话/升级面板 X 才点击；其余保持只读。
                推进剧情 = getattr(上下文, "推进剧情引导", None)
                已推进剧情 = False
                if 允许断线重连 and callable(推进剧情):
                    try:
                        已推进剧情 = bool(推进剧情())
                    except Exception as 异常:
                        上下文.置脚本状态(
                            f"安全待命剧情引导识别异常，保持只读待命：{异常}"
                        )
                # rc344：没见过的窗口先自己找红叉／「取消」关掉。19 次真实卡住里 14 次是这种，
                # 以前只能等模型猜坐标，一张图要等 40 秒还常点到后面那层。
                if (
                    允许断线重连
                    and not 已推进剧情
                    and 非战斗待命已累计秒 >= 12.0
                    and 关窗钮点过次数 < 3
                    and not bool(getattr(上下文, "_宝石保护已触发", False))
                    and self._安全待命关没见过的窗(上下文)
                ):
                    关窗钮点过次数 += 1
                    if self.停止事件.wait(timeout=0.5):
                        break
                    continue
                # rc318：可选本地AI视觉救场——仅当用户主动开启本地模型辅助、常规弹窗/剧情清理
                # 均未恢复且已待命超 25 秒、未触发宝石保护时调用，所有坐标必过本地红线护栏。
                if (
                    允许断线重连
                    and not 已推进剧情
                    and 非战斗待命已累计秒 >= 25.0
                    and not bool(getattr(上下文, "_宝石保护已触发", False))
                    and getattr(getattr(上下文, "设置", None), "是否启用本地模型辅助", False)
                    and getattr(getattr(上下文, "设置", None), "本地模型视觉救场", True)
                    and getattr(上下文, "op", None) is not None
                ):
                    try:
                        from 模块 import 本地模型助手

                        救场图 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600)
                        问 = self._值得再问模型(待命记着的, 救场图)
                        ocr项们: list[tuple[str, tuple[int, int]]] = []
                        获取ocr = getattr(上下文, "获取OCR引擎", None)
                        if 问 and callable(获取ocr):
                            原始ocr = 获取ocr()(救场图)
                            原始ocr = 原始ocr[0] if isinstance(原始ocr, tuple) else 原始ocr
                            for 项 in 原始ocr or []:
                                if isinstance(项, (list, tuple)) and len(项) >= 2:
                                    框 = 项[0]
                                    cx = int(round(sum(float(p[0]) for p in 框) / max(1, len(框))))
                                    cy = int(round(sum(float(p[1]) for p in 框) / max(1, len(框))))
                                    ocr项们.append((str(项[1] or ""), (cx, cy)))
                        建议 = 本地模型助手.分析未知画面安全建议(
                            getattr(上下文, "设置", None),
                            救场图,
                            ocr项们,
                            当前说明=f"安全待命已{int(非战斗待命已累计秒)}秒，当前识别页面={页面}",
                        ) if 问 else None
                        if isinstance(建议, dict):
                            if 建议.get("允许执行") and 建议.get("坐标"):
                                rx, ry = 建议["坐标"]
                                上下文.置脚本状态(
                                    f"安全待命本地AI视觉救场[{建议.get('场景','')}]：通过红线校验，安全点击({rx},{ry})（{建议.get('原因','')}）"
                                )
                                点击安全 = getattr(上下文, "点击已确认安全按钮", None)
                                if callable(点击安全):
                                    点击安全(rx, ry, 延时=900)
                            else:
                                上下文.置脚本状态(
                                    f"安全待命本地AI视觉分析[{建议.get('场景','')}]：{建议.get('原因','保守等待')}"
                                )
                    except Exception as 异常:
                        上下文.置脚本状态(f"安全待命本地AI视觉救场跳过：{异常}")

            # rc385：刚建的号停在新手教程里：跟着箭头和对话框自己走完
            if 允许断线重连 and 页面 != "战斗结算" and getattr(上下文, "op", None) is not None:
                try:
                    from 任务流程 import 新手教程

                    if 新手教程.该接手(上下文):
                        上下文.置脚本状态("安全待命：看到新手教程的箭头或对话，自己走教程")
                        上下文.置脚本状态(f"安全待命：新手教程停下了（{新手教程.走教程(上下文)}）")
                        continue
                except Exception:
                    记录当前异常()

            # 即使页面被判为主世界/夜世界主页，新功能解锁教学箭头（HUD 可见型，如夜世界6本奥仔哨站）
            # 也会把视角锁在特定区域；安全待命期间检测到后自动连续跟跑完教学再恢复挂机。
            if 允许断线重连 and 页面 in {"主世界主页", "夜世界主页"} and getattr(上下文, "op", None) is not None:
                推进连续 = getattr(上下文, "推进连续剧情引导", None)
                if callable(推进连续):
                    try:
                        步数 = 推进连续(最多步数=12, 允许HUD可见=True)
                        if 步数 > 0:
                            上下文.置脚本状态(f"安全待命自动完成新功能解锁引导（推进 {步数} 步），立刻复核主页恢复")
                            continue
                    except Exception as 异常:
                        上下文.置脚本状态(f"安全待命解锁引导推进异常，保持只读待命：{异常}")

            当前时间 = _安全待命单调时间()
            本轮增量秒 = max(0.0, 当前时间 - 上次非战斗告警时钟)
            上次非战斗告警时钟 = 当前时间
            # 战斗自然进行中属于合法等待（单场夜世界战斗本身可达 3 分钟），
            # 不把“战斗中”计入“未知页面待命”告警时长；总时长 900 秒硬上限仍
            # 正常累计，防止战斗永久卡死。
            if not (页面 == "战斗中" and 可信度 >= 0.90):
                非战斗待命已累计秒 += 本轮增量秒
            if 页面 in {"活动弹窗", "升级详情弹窗", "多按钮弹窗", "未知", "军队配置页", "选援军面板", "主世界战斗模式选择", "建造菜单展开", "部落战地图", "部落战侦察", "部落都城"} and getattr(上下文, "op", None) is not None:
                try:
                    上次弹窗清 = float(getattr(上下文, "_上次待命弹窗清理时间", 0.0) or 0.0)
                    if 当前时间 - 上次弹窗清 >= 8.0:
                        上下文._上次待命弹窗清理时间 = 当前时间
                        if 允许断线重连 and 页面 == "未知":
                            from 任务流程.夜世界.进攻面板恢复 import 关闭残留进攻面板

                            if 关闭残留进攻面板(上下文, getattr(上下文, "_点击识别截图", None)):
                                continue
                        if self._清理已知残余面板回主页(上下文):
                            上下文.置脚本状态(f"安全待命自动关闭残余面板（{页面}），立刻复核主页恢复")
                            if self.停止事件.wait(timeout=1.0):
                                break
                            continue
                except Exception:
                    记录当前异常()
            if 页面 in {"未知", "游戏不在前台"}:      # 更新页是 Google Play 的，前台不算游戏
                try:
                    上次强更查 = float(getattr(上下文, "_上次GooglePlay强更检查", 0.0) or 0.0)
                    if 当前时间 - 上次强更查 >= 25.0:
                        上下文._上次GooglePlay强更检查 = 当前时间
                        op = getattr(上下文, "op", None)
                        取图 = getattr(op, "获取屏幕图像cv", None)
                        获取ocr = getattr(上下文, "获取OCR引擎", None)
                        if callable(取图) and callable(获取ocr):
                            强更图 = 取图(0, 0, 800, 600, 强制刷新=True)
                            from 任务流程.基础任务框架 import 任务上下文 as _任务上下文类
                            强更提示 = _任务上下文类.检测GooglePlay强制更新(强更图, 获取ocr())
                            if 强更提示 and self._点游戏更新(上下文, 强更图, 获取ocr(), 当前时间):
                                待命总时长起点 = 当前时间      # 下载要几分钟，重新计时
                                continue
                            if 强更提示:
                                上下文.置脚本状态(强更提示)
                                self.记录日志(强更提示, 120, "警告")
                                self.保存异常现场("游戏强制更新", 强更提示, 当前图像=强更图)
                                self.停止事件.set()
                                return False
                except Exception:
                    记录当前异常()
            if (
                not 已触发待命超时告警
                and 待命告警阈值秒 > 0
                and 非战斗待命已累计秒 >= 待命告警阈值秒
            ):
                已触发待命超时告警 = True
                self._处理待命超时告警(
                    上下文,
                    f"安全待命已超过 {int(非战斗待命已累计秒)} 秒仍未确认回到主世界或夜世界主页"
                    f"（当前页面：{页面 or '未知'}）",
                )
            if (
                待命总时长上限秒 > 0
                and 当前时间 - 待命总时长起点 >= 待命总时长上限秒
            ):
                if not 已尝试超时重启游戏:
                    已尝试超时重启游戏 = True
                    if self._安全待命超时重启游戏(上下文, 待命总时长上限秒, 页面):
                        # 重启成功后重新计时一轮，按原逻辑等待连续安全主页再恢复。
                        待命总时长起点 = _安全待命单调时间()
                        连续安全页面帧 = 0
                        连续安全页面键 = None
                        连续安全页面开始时间 = None
                        连续安全页面上次时间 = None
                        结算连续帧 = 0
                        if self.停止事件.wait(timeout=5.0):
                            break
                        continue
                self._安全待命超时停止(
                    上下文, 当前时间 - 待命开始时间, 页面
                )
                return False
            if 当前时间 - 上次心跳 >= 60.0:
                self.记录日志("安全待命仍在运行：等待主世界或夜世界主页复核", 120)
                上次心跳 = 当前时间

            # Event.wait 不会在等待期间处理异步教程/弹窗，也不会产生输入。
            # 停止和暂停都可及时中断/冻结这段低频页面复核。
            if self.停止事件.wait(timeout=5.0):
                break
        finally:
            if callable(节流设置):
                节流设置(原节流场景)

        return False

    # 安全待命自动恢复的滑动窗口：窗口内最多恢复次数。窗口外的旧记录
    # 自动失效，所以夜间多次相隔较久的断线都能各自自动恢复。
    安全待命自动恢复窗口秒 = 3600.0
    安全待命自动恢复窗口次数 = 5
    # F7：只读待命在确认安全主页时，每 4 分钟（240 秒）执行一次无害缩放保活手势。
    安全待命防闲置间隔秒 = 240.0

    def _更新过夜运行看板(self, 上下文) -> dict:
        """汇总并持久化本次会话的过夜运行看板指标（待命次数、恢复额度、OCR 失败率、平均下兵耗时）。"""
        已用额度 = self._安全待命窗口内自动恢复次数(上下文)
        额度上限 = self._安全待命自动恢复窗口上限()
        剩余额度 = max(0, 额度上限 - 已用额度)
        待命次数 = int(getattr(self, "_本次会话待命次数", 0) or 0)

        ocr总次数 = int(getattr(上下文, "_会话OCR总次数", 0) or 0)
        ocr失败次数 = int(getattr(上下文, "_会话OCR失败次数", 0) or 0)
        ocr失败率 = round((ocr失败次数 / ocr总次数) * 100.0, 1) if ocr总次数 > 0 else 0.0

        下兵耗时列表 = list(getattr(上下文, "_会话下兵耗时列表", None) or [])
        平均下兵耗时秒 = (
            round(sum(float(v) for v in 下兵耗时列表) / len(下兵耗时列表), 1)
            if 下兵耗时列表
            else 0.0
        )
        快照 = {
            "待命次数": 待命次数,
            "恢复已用": 已用额度,
            "恢复上限": 额度上限,
            "恢复剩余": 剩余额度,
            "OCR总次数": ocr总次数,
            "OCR失败次数": ocr失败次数,
            "OCR失败率": ocr失败率,
            "下兵场次": len(下兵耗时列表),
            "平均下兵耗时秒": 平均下兵耗时秒,
            "更新时间": time.strftime("%H:%M:%S"),
        }
        性能 = getattr(self, "_最近性能快照", None)
        if isinstance(性能, dict) and 性能.get("摘要"):
            快照["性能摘要"] = str(性能["摘要"])
            快照["性能更新时间"] = str(性能.get("更新时间", ""))
        更新状态 = getattr(getattr(上下文, "数据库", None), "更新状态", None)
        if callable(更新状态):
            try:
                更新状态("过夜运行看板", 快照)
            except Exception:
                记录当前异常()
        return 快照

    def _生成并落盘过夜早报(
        self,
        上下文,
        触发原因: str,
        *,
        现在: float | None = None,
        按日去重: bool = True,
        窗口小时: float = 12,
        数据根目录=None,
        去重分组: str | None = None,
    ):
        """生成并落盘过夜早报（按触发分组与自然日去重，绝不覆盖或删历史文件）。"""
        try:
            from 应用.过夜早报 import 落盘过夜早报, 规范化早报去重分组
            from 数据库.任务数据库 import 任务数据库

            当前时间 = float(现在 if 现在 is not None else time.time())
            当日 = time.strftime("%Y-%m-%d", time.localtime(当前时间))
            分组键 = 规范化早报去重分组(触发原因, 去重分组)
            已落盘映射 = getattr(self, "_已自动落盘早报记录", None)
            if not isinstance(已落盘映射, dict):
                已落盘映射 = {}
                self._已自动落盘早报记录 = 已落盘映射
            if 按日去重 and 已落盘映射.get(分组键) == 当日:
                return None, None
            数据库 = getattr(上下文, "数据库", None) or getattr(self, "数据库", None)
            目标根目录 = 数据根目录 if 数据根目录 is not None else getattr(上下文, "_早报数据根目录", None)
            if 目标根目录 is None and not isinstance(数据库, 任务数据库):
                return None, None
            if 按日去重 and 数据库 is not None:
                获取状态 = getattr(数据库, "获取最新完整状态", None)
                if callable(获取状态):
                    try:
                        最新 = 获取状态()
                        旧早报 = getattr(最新, "状态数据", {}).get("过夜早报")
                        if isinstance(旧早报, dict):
                            旧分组映射 = 旧早报.get("按分组已落盘日期")
                            if isinstance(旧分组映射, dict):
                                if str(旧分组映射.get(分组键) or "") == 当日:
                                    已落盘映射[分组键] = 当日
                                    return None, None
                            elif (
                                str(旧早报.get("日期") or "") == 当日
                                and 规范化早报去重分组(旧早报.get("触发原因")) == 分组键
                            ):
                                已落盘映射[分组键] = 当日
                                return None, None
                    except Exception:
                        记录当前异常()
            结果, 路径 = 落盘过夜早报(
                数据库,
                窗口小时=窗口小时,
                现在=当前时间,
                触发原因=触发原因,
                数据根目录=目标根目录,
                写入状态=True,
                去重分组=分组键,
            )
            已落盘映射[分组键] = 结果.日期
            return 结果, 路径
        except Exception:
            记录当前异常()
            return None, None

    def _检查晨间自动早报(
        self,
        上下文,
        *,
        现在: float | None = None,
        数据根目录=None,
    ) -> bool:
        """跨晨间 07:30 后首次检查自动生成并落盘当日早报（独立晨间名额，按自然日去重至多 1 次）。"""
        try:
            from 应用.过夜早报 import 是否到达晨间早报时间

            当前时间 = float(现在 if 现在 is not None else time.time())
            if not 是否到达晨间早报时间(当前时间):
                return False
            结果, _ = self._生成并落盘过夜早报(
                上下文,
                "晨间定时汇总",
                现在=当前时间,
                按日去重=True,
                数据根目录=数据根目录,
                去重分组="晨间定时",
            )
            return 结果 is not None
        except Exception:
            记录当前异常()
            return False

    @staticmethod
    def _安全待命收活动宝箱(上下文) -> bool:
        """画面确实是活动奖励宝箱时点开收下，再关掉活动窗口；不是宝箱就什么都不点。"""
        try:
            from 任务流程.主世界打鱼.奖励宝箱 import 是点击宝箱页, 是白锤子宝箱
            from 任务流程.日常 import 每日领取
            from 任务流程.日常.战斗糕点 import _截图

            图 = _截图(上下文)
            if not 是点击宝箱页(图) and not 是白锤子宝箱(图):      # 黄色擀面杖的是胜利之星，另有流程、要记账
                return False
            if not 每日领取._收下活动宝箱(上下文):
                return False
            每日领取.关到主页(上下文)
            return True
        except 主机内存保护暂停请求:
            raise
        except Exception:
            记录当前异常()
            return False

    def _安全待命自动恢复窗口上限(self) -> int:
        try:
            return max(1, int(getattr(self, "安全待命自动恢复窗口次数", 2) or 1))
        except (TypeError, ValueError):
            return 2

    def _安全待命自动恢复记录(self, 上下文) -> list:
        """返回窗口内的自动恢复时间戳（单调时钟），并剪掉过期记录。"""
        try:
            窗口秒 = max(
                0.0, float(getattr(self, "安全待命自动恢复窗口秒", 1800.0))
            )
        except (TypeError, ValueError):
            窗口秒 = 1800.0
        现在 = _安全待命恢复窗口时钟()
        记录 = 生命周期.窗口内记录(getattr(上下文, "_安全待命自动恢复时间", None), 现在, 窗口秒)
        上下文._安全待命自动恢复时间 = 记录
        return 记录

    def _安全待命窗口内自动恢复次数(self, 上下文) -> int:
        return len(self._安全待命自动恢复记录(上下文))

    def _记录安全待命自动恢复(self, 上下文) -> int:
        记录 = self._安全待命自动恢复记录(上下文)
        记录.append(_安全待命恢复窗口时钟())
        上下文._安全待命自动恢复时间 = 记录
        # 兼容旧字段：表示当前窗口内已用的自动恢复次数。
        上下文._安全待命自动恢复次数 = len(记录)
        self._更新过夜运行看板(上下文)
        return len(记录)

    def _安全待命关没见过的窗(self, 上下文) -> bool:
        """最前面那层的红叉，或「取消｜确定」里的「取消」。两张新画面都在同一处才点；关窗不花任何东西。"""
        from 模块 import 找关窗钮

        def 找():
            图 = 上下文.op.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
            if 图 is None or getattr(图, "ndim", 0) != 3:
                return None
            点 = 找关窗钮.找红叉(图)
            if 点 is not None:
                return "红叉", *点
            原 = 上下文.获取OCR引擎()(图)
            原 = 原[0] if isinstance(原, tuple) else 原
            字们 = [
                (str(项[1] or ""), (sum(float(点[0]) for 点 in 项[0]) / len(项[0]), sum(float(点[1]) for 点 in 项[0]) / len(项[0])))
                for 项 in 原 or []
            ]
            点 = 找关窗钮.找取消(图, 字们)
            if 点 is not None:
                return "「取消」", *点
            点 = 找关窗钮.找等待(字们)
            return ("「等待」", *点) if 点 is not None else None

        try:
            甲 = 找()
            if 甲 is None or self.停止事件.wait(timeout=0.4):
                return False
            乙 = 找()
            if 乙 is None or 甲[0] != 乙[0] or max(abs(甲[1] - 乙[1]), abs(甲[2] - 乙[2])) > 6:
                return False
            上下文.置脚本状态(f"安全待命：挡着一个没见过的窗口，点{乙[0]}({乙[1]},{乙[2]})关掉")
            return bool(上下文.点击已确认安全按钮(乙[1], 乙[2], 延时=900))
        except 主机内存保护暂停请求:
            raise
        except Exception:
            记录当前异常()
            return False

    def _安全待命断线重连(self, 上下文, 检测登录, 次数: int, 上限: int) -> bool:
        """安全待命中确认断线弹窗后，复用现有游戏内断线重连流程。

        只在页面识别明确返回“断线弹窗”时调用；其它危险/未知页面仍保持
        只读待命。重连成功后战斗已不存在，清除战斗标记，让后续主页
        复核按非战斗模式识别，再由连续多帧安全页面确认接续任务。
        """
        执行 = getattr(检测登录, "执行", None)
        if not callable(执行):
            上下文.置脚本状态("安全待命断线重连不可用：缺少登录检测流程，保持只读待命")
            return False
        if bool(getattr(上下文, "_宝石保护已触发", False)):
            上下文.置脚本状态("宝石保护已触发，安全待命不自动断线重连，保持只读待命")
            return False
        上下文.置脚本状态(
            f"安全待命确认断线弹窗，执行游戏内断线重连（第{次数}/{上限}次）"
        )
        self.记录日志(f"安全待命断线重连第{次数}/{上限}次", 120)
        # 进入待命前外层已把 页面恢复失败 置 True；登录流程在循环结束后
        # 会检查该标志并返回 False，导致“已经成功登录”仍被记成重连失败。
        # 重连前清掉旧标志，登录流程内部真失败时会自己重新置位。
        上下文.页面恢复失败 = False
        try:
            成功 = bool(执行(首次登录=False))
        except 主机内存保护暂停请求:
            raise
        except Exception as 异常:
            成功 = False
            上下文.置脚本状态(f"安全待命断线重连异常：{异常}")
        if 成功:
            上下文._战斗中 = False
            上下文.页面恢复失败 = False
            上下文.置脚本状态(
                "安全待命断线重连完成；继续用连续新帧复核主页后再接续任务"
            )
        else:
            上下文.页面恢复失败 = True
            上下文.置脚本状态(
                f"安全待命断线重连未成功（第{次数}/{上限}次），保持只读待命"
            )
        return 成功

    同一画面最多问模型几次 = 3

    def _值得再问模型(self, 状态: dict, 图) -> bool:
        """画面跟上次问的时候一样就别一直问：问过 3 次都没用，再问也是一样的答案，白占内存和显卡。"""
        import cv2
        import numpy as np

        if not isinstance(图, np.ndarray) or 图.ndim != 3:
            return False
        小 = cv2.resize(图, (40, 30), interpolation=cv2.INTER_AREA).astype(np.int16)
        旧 = 状态.get("问过的图")
        if 旧 is None or np.abs(小 - 旧).mean() > 4:
            状态["问过的图"], 状态["问过几次"] = 小, 0
        状态["问过几次"] += 1
        return 状态["问过几次"] <= self.同一画面最多问模型几次

    闪退几秒就打开 = 12.0
    停在桌面几秒就打开 = 120.0
    没人碰时停在桌面几秒就打开 = 20.0
    谷歌窗口几秒就切回 = 10.0
    一小时最多打开几次 = 6

    def _安全待命游戏不在就打开(self, 上下文, 状态: dict) -> bool | None:
        """待命时游戏不在前台：闪退了马上重新打开，停在桌面 2 分钟也打开。

        返回 None＝游戏在前台（或查不出来），照原来的做；False＝不在前台、先等着；True＝刚打开。
        12/23 实测：游戏被系统关掉后要等满 15 分钟才重开。前台是别的应用（有人在用）仍等满 15 分钟。
        rc366：谷歌的「是您本人在尝试登录吗」会自己盖上来，十秒后直接切回游戏，窗口里的选项一个都不点。
        """
        设备 = getattr(上下文, "设备", None) or getattr(getattr(上下文, "op", None), "设备", None)
        取前台, 在不在 = getattr(设备, "获取当前前台包名", None), getattr(设备, "应用进程还在", None)
        目标 = str(getattr(设备, "_目标包名", "") or "").strip()
        if not callable(取前台) or not callable(在不在) or not 目标:
            return None
        现在 = _安全待命单调时间()
        if 现在 - 状态.get("上次查", -99.0) < 4.0:
            return 状态.get("上次结果")
        状态["上次查"] = 现在
        状态["上次结果"] = None
        try:
            前台 = str(取前台(强制刷新=True) or "").strip()
        except Exception:
            记录当前异常()
            前台 = ""
        if not 前台:
            状态["上次结果"] = self._模拟器没了就打开(上下文, 设备, 状态, 现在)
            return 状态["上次结果"]
        状态.pop("模拟器没了", None)
        if 前台 == 目标:
            if getattr(上下文, "_不是游戏画面", False) is not True:
                状态.pop("起", None)
                return None
            # rc359：「最近任务」盖在上面时，安卓还说前台是游戏
            if 状态.get("类") != "系统页面" or "起" not in 状态:
                状态.update(类="系统页面", 起=现在)
                上下文.置脚本状态("游戏被手机系统自己的页面（像「最近任务」）盖住了，30 秒没人动就切回游戏")
            状态["上次结果"] = False
            记录 = [t for t in (getattr(self, "_重新打开游戏时间", None) or []) if 现在 - t < 3600.0]
            if 现在 - 状态["起"] < 30.0 or len(记录) >= self.一小时最多打开几次:
                return False
            self._重新打开游戏时间 = [*记录, 现在]
            状态.pop("起", None)
            return bool(上下文.切出去再切回来())
        if 前台 == "com.android.vending" and self._关掉谷歌付款页(上下文, 设备, 状态):
            return False
        进程在 = 在不在(目标)
        桌面等 = self.没人碰时停在桌面几秒就打开 if self._确定没人在用() else self.停在桌面几秒就打开
        类 = "闪退" if 进程在 is False else "桌面" if re.search(r"launcher|\.home$|bluestacks\.gamecenter", 前台.lower()) else (
            "谷歌窗口" if 前台 == "com.google.android.gms" else "别的应用")
        if 状态.get("类") != 类 or "起" not in 状态:
            状态.update(类=类, 起=现在)
            上下文.置脚本状态({
                "闪退": "游戏已经不在运行（像是闪退），马上重新打开",
                "桌面": f"游戏退到桌面了，{桌面等:.0f} 秒内没回来就重新打开",
                "谷歌窗口": "谷歌的窗口盖住了游戏，不点它的选项，10 秒后切回游戏",
                "别的应用": "模拟器前台是别的应用，先不抢，等它让开",
            }[类])
        状态["上次结果"] = False
        等 = {"闪退": self.闪退几秒就打开, "桌面": 桌面等, "谷歌窗口": self.谷歌窗口几秒就切回}.get(类)
        记录 = [t for t in (getattr(self, "_重新打开游戏时间", None) or []) if 现在 - t < 3600.0]
        self._重新打开游戏时间 = 记录
        if 等 is None or 现在 - 状态["起"] < 等 or len(记录) >= self.一小时最多打开几次:
            return False
        if 记录 and 现在 - 记录[-1] < 30.0 * len(记录):      # 一开就退的话越等越久
            return False
        记录.append(现在)
        状态.pop("起", None)
        重启 = getattr(上下文, "安全重启游戏应用", None)
        if not callable(重启) or not 重启():
            return False
        上下文._战斗中 = False
        self.记录日志(f"游戏不在前台（{类}），已重新打开，等它回到主页再接着做", 120)
        return True

    def _关掉谷歌付款页(self, 上下文, 设备, 状态: dict) -> bool:
        """盖着谷歌的付款单、两分钟没有真人碰过：不是用户自己要买，直接关掉，一个字都不点（12/26 19:14）。"""
        关 = getattr(设备, "关掉谷歌付款页", None)
        if not callable(关) or not self._确定没人在用():
            return False
        try:
            关了 = bool(关())
        except Exception:
            记录当前异常()
            return False
        if 关了:
            状态.pop("起", None)
            self.记录日志("弹出了谷歌付款页，没有人在用，已经关掉，没有付钱", 120, "警告")
        return 关了

    def _确定没人在用(self) -> bool:
        """触摸监听开着、两分钟内没有真人碰过。没在听就不敢说没人，照旧等满 2 分钟。"""
        问 = getattr(getattr(self, "_真人监听", None), "多久没人碰", None)
        try:
            秒 = 问() if callable(问) else None
        except Exception:
            记录当前异常()
            return False
        return isinstance(秒, (int, float)) and 秒 >= 120.0

    def _模拟器没了就打开(self, 上下文, 设备, 状态: dict, 现在: float) -> bool | None:
        """模拟器整个没了（macOS 的 BlueStacks）：崩了、被系统因内存不够杀掉的，重新打开；用户自己关的只说一声。

        重开后安卓要几十秒才起来，连上以后停在桌面，由上面那段再把游戏打开。
        """
        from 工具包 import 崩溃看护

        if sys.platform != "darwin" or "bluestacks" not in str(getattr(设备, "adb路径", "") or "").lower() or 崩溃看护.模拟器在跑():
            return None
        if "模拟器没了" not in 状态:
            状态["模拟器没了"] = getattr(self, "_模拟器是我们关的", False) or 崩溃看护.刚被系统关掉("BlueStacks")
            上下文.置脚本状态(
                "模拟器没开着（崩了、内存不够被系统关掉，或者重开没成），重新打开" if 状态["模拟器没了"]
                else "模拟器被关掉了，不是崩溃，先不自动打开；要接着挂，打开 BlueStacks 就行")
        记录 = [t for t in (getattr(self, "_重开模拟器时间", None) or []) if 现在 - t < 3600.0]
        self._重开模拟器时间 = 记录
        if not 状态["模拟器没了"] or len(记录) >= 3 or (记录 and 现在 - 记录[-1] < 180.0):
            return None
        记录.append(现在)
        if not 崩溃看护.打开模拟器():
            return None
        self.记录日志("模拟器已重新打开，等它启动好再接着做", 300)
        return True

    更新最多等秒 = 25 * 60.0

    def _点游戏更新(self, 上下文, 图, 引擎, 现在: float) -> bool:
        """游戏要更新才能进：在 Google Play 的更新页上点一次「Update / 更新」（免费）。

        只点整块字正好是这个词的按钮，点过就等它下载；25 分钟还停在这页，照旧停下来提醒用户。
        返回 True＝点了，或者正在等下载。
        """
        点过 = getattr(self, "_点更新时间", None)
        if 点过 is not None and 现在 - 点过 < 24 * 3600:
            return 现在 - 点过 < self.更新最多等秒
        返回 = 引擎(图)
        中 = [
            项[0] for 项 in ((返回[0] if isinstance(返回, tuple) else 返回) or [])
            if str(项[1] or "").strip().lower() in {"update", "更新"}
        ]
        设备 = getattr(上下文, "设备", None)
        if len(中) != 1 or 设备 is None:
            return False
        宽, 高 = 设备.取屏幕尺寸()
        x = int(sum(float(点[0]) for 点 in 中[0]) / len(中[0]) * 宽 / 图.shape[1])
        y = int(sum(float(点[1]) for 点 in 中[0]) / len(中[0]) * 高 / 图.shape[0])
        self._点更新时间 = 现在
        上下文.置脚本状态("游戏出了新版本，要更新才能进；帮你点了「Update」，下载要几分钟，好了接着挂", 300)
        设备.执行(["shell", "input", "tap", str(x), str(y)], timeout=8)
        return True

    def _模拟器占太多就重开(self, 上下文, 检测登录) -> bool:
        """BlueStacks 开久了会卡死、越占越多（见 ``工具包.模拟器重开``）：到了设置的钟头，或者太大了，就趁停在主页时正常退出、重开一次。

        返回 False＝重开以后没能回到主页，交给原来的待命恢复。
        """
        from 工具包 import 模拟器重开

        现在, 设备 = time.monotonic(), getattr(上下文, "设备", None)
        if 设备 is None or 现在 < getattr(self, "_下次看模拟器", 0.0):
            return True
        self._下次看模拟器 = 现在 + 600.0
        路径, 几时 = getattr(设备, "adb路径", ""), getattr(getattr(上下文, "设置", None), "模拟器几小时重开", 0)
        几时 = 几时 if isinstance(几时, (int, float)) and 几时 > 0 else 0
        开了 = 模拟器重开.开了多久秒(路径) if 几时 else None
        到点 = 开了 is not None and 开了 >= 几时 * 3600.0
        # 刚开就占一大半内存的小电脑，别为了内存没完没了地重开；到点重开不受这个限制
        占 = 模拟器重开.太大了(路径) if 现在 >= getattr(self, "_内存重开歇到", 0.0) else None
        if not 到点 and 占 is None:
            return True
        if 上下文.识别点击画面(强制=True).页面 != "主世界主页":
            self._下次看模拟器 = 现在 + 60.0
            return True
        if 占 is not None:
            self._内存重开歇到 = 现在 + 模拟器重开.至少隔秒
        上下文.置脚本状态((f"模拟器已经跑了 {开了 / 3600:.1f} 小时，跑太久会卡死" if 到点 else f"模拟器开久了，已经占了 {占 / 1024:.1f} GB 内存")
                   + "；现在没在打，关掉重开一次（约一分半钟）", 420)
        return self._关掉重开模拟器(上下文, 检测登录, 现在)

    def _换模拟器帧率(self) -> None:
        """BlueStacks 刚退干净、还没打开：照设置把帧率降到 30，或者改回原来的。改不成不影响重开。"""
        try:
            from 模块 import BlueStacks设置

            省 = getattr(self.数据库.获取设置(), "模拟器省电帧率", False) is True
            状态 = getattr(self.数据库.获取最新完整状态(), "状态数据", None) or {}
            记着 = str(状态.get("模拟器原帧率") or "")
            原 = BlueStacks设置.换帧率(省, 记着)
            if 原 is not None:
                self.数据库.更新状态("模拟器原帧率", 原 if 省 else "")
                self.记录日志(f"模拟器省电：每秒 {原} 帧改成 {'30' if 省 else 记着} 帧", 60)
            elif 记着 and not 省:
                self.数据库.更新状态("模拟器原帧率", "")      # 你自己改过了，旧的别再记着
        except Exception:
            记录当前异常()

    def _关掉重开模拟器(self, 上下文, 检测登录, 起: float) -> bool:
        from 工具包 import 模拟器重开

        设备 = 上下文.设备

        def 睡(秒: float) -> None:
            上下文.保活心跳("等模拟器重开", 超时秒=60.0)
            time.sleep(秒)

        try:
            设备.执行(["shell", "input keyevent 3; sync"], timeout=15)      # 先回桌面，让游戏自己存好
        except Exception:
            记录当前异常()
        if not 模拟器重开.正常退出(睡=睡):
            上下文.置脚本状态("模拟器没退掉，先不重开，接着打")
            上下文.安全重启游戏应用()
            return bool(检测登录.执行(首次登录=False))
        self._模拟器是我们关的 = True
        self._换模拟器帧率()
        连上 = 模拟器重开.打开并等连上(lambda 令: 设备.执行(令, timeout=15), self.停止事件.is_set, 睡=睡)
        self._模拟器是我们关的 = not 连上
        if not 连上:
            上下文.页面恢复失败 = True
            上下文.置脚本状态("模拟器重开后还没连上，先等着")
            return False
        设备.设置目标包名(设备._目标包名)      # 清掉显示层、触摸设备这些旧的记录
        self._听真人触摸(上下文)                             # 关着那一两分钟里听触摸的多半已经放弃了，重新听
        上下文.安全重启游戏应用()
        if not 检测登录.执行(首次登录=True):
            上下文.页面恢复失败 = True
            return False
        剩 = 模拟器重开.占多少MB(getattr(设备, "adb路径", "")) or 0.0
        上下文.置脚本状态(f"模拟器重开好了，用了 {time.monotonic() - 起:.0f} 秒，现在占 {剩 / 1024:.1f} GB，接着做")
        return True

    不算死机的页面 = frozenset({"断线弹窗", "系统维护", "登录页", "游戏不在前台"})      # 本来就不动，另外有人管

    def _死机了就重开(self, 上下文, 页面: str, 图, 现在: float) -> bool:
        """待命时画面两分钟一模一样，或者两分钟都截不到图：游戏或模拟器卡死了，关掉重开。

        正常的游戏画面每一张都不一样。``图`` 是 None＝这一次没截到。返回 True＝刚重开过。
        卡在主页时待命一认出主页就放行，下一步又失败再进待命，所以从哪一刻起没动过要跨着几次待命记。
        """
        from 工具包 import 模拟器重开

        设备 = getattr(上下文, "设备", None)
        if 设备 is None or 模拟器重开.开了多久秒(getattr(设备, "adb路径", "")) is None:
            return False
        指纹 = None if 图 is None else hash(图.tobytes())
        上次 = getattr(self, "_画面没动", None)
        # 截不到图：从第一次失败到现在一张都没截到才算。12/26 电脑很挤，截一次要等 70 秒才报失败，
        # 以前「两次隔不到 60 秒」才算连着，每次都重新数，本来两分钟该重开，拖了十九分钟。
        截到 = getattr(getattr(上下文, "op", None), "上次截到时间", None)
        断了 = 图 is None and 上次 is not None and (现在 - 上次[2] > 60.0 if 截到 is None else 截到 > 上次[1])
        if 页面 in self.不算死机的页面 or 上次 is None or 上次[0] != 指纹 or 断了:
            self._画面没动 = (指纹, 现在, 现在)
            return False
        self._画面没动 = (指纹, 上次[1], 现在)
        停了 = 现在 - 上次[1]
        if 停了 < (模拟器重开.连不上几秒算死机 if 图 is None else 模拟器重开.画面不动几秒算死机):
            return False
        self._画面没动 = None
        return self._强行重开模拟器(设备, "两分钟都截不到画面" if 图 is None else f"画面 {停了:.0f} 秒一动不动", 现在, 上下文)

    def _强行重开模拟器(self, 设备, 怎么了: str, 现在: float, 上下文=None) -> bool:
        """卡死了才走这里：正常退 20 秒退不掉就强行结束。一小时最多三次，两次至少隔十分钟。"""
        from 工具包 import 模拟器重开

        记录 = [t for t in (getattr(self, "_重开模拟器时间", None) or []) if 现在 - t < 3600.0]
        self._重开模拟器时间 = 记录
        if len(记录) >= 3 or (记录 and 现在 - 记录[-1] < 600.0):
            return False
        记录.append(现在)
        self.记录日志(f"游戏像是死机了（{怎么了}），关掉模拟器重新打开", 420)

        def 睡(秒: float) -> None:
            续 = getattr(self, "续期心跳", None)
            if callable(续):
                续(60.0, "等模拟器重开")
            time.sleep(秒)

        if not 模拟器重开.正常退出(等秒=20.0, 睡=睡) and not 模拟器重开.强行结束(睡=睡):
            self.记录日志("模拟器关不掉，要你手动关一下 BlueStacks", 120)
            return False
        self._模拟器是我们关的 = True
        self._换模拟器帧率()
        连上 = 模拟器重开.打开并等连上(lambda 令: 设备.执行(令, timeout=15), lambda: False, 睡=睡)
        self._模拟器是我们关的 = not 连上
        if 上下文 is not None and 连上:
            设备.设置目标包名(设备._目标包名)
            self._听真人触摸(上下文)
            上下文._战斗中 = False
            上下文.安全重启游戏应用()
        self.记录日志("模拟器重开好了，等游戏回到主页再接着做" if 连上 else "模拟器重开后还没连上，先等着", 300)
        return 连上

    def _安全待命超时重启游戏(self, 上下文, 上限秒: float, 页面: str) -> bool:
        """安全待命总时长到上限后，最多一次调用上下文的安全拉起游戏流程。

        只接受上下文显式提供的 ``安全重启游戏应用``（仅在确认游戏不在前台时
        通过 ``am start`` 拉回前台，严禁 force-stop/kill，不点击任何画面）。
        """
        重启 = getattr(上下文, "安全重启游戏应用", None)
        if not callable(重启):
            上下文.置脚本状态(
                f"安全待命已达总时长上限{int(上限秒)}秒（当前页面：{页面 or '未知'}）；"
                "没有可用的安全重启游戏流程"
            )
            return False
        上下文.置脚本状态(
            f"安全待命已达总时长上限{int(上限秒)}秒（当前页面：{页面 or '未知'}）；"
            "尝试一次安全拉起游戏应用（仅 am start 拉回前台，绝不 force-stop）"
        )
        self.记录日志("安全待命超时：尝试一次安全重启游戏应用", 120)
        try:
            成功 = bool(重启())
        except 主机内存保护暂停请求:
            raise
        except Exception as 异常:
            上下文.置脚本状态(f"安全待命超时重启游戏失败：{异常}")
            return False
        if not 成功 and 页面 in {"搜索对手中", "战斗结算"}:
            # rc182 实机：回营/匹配云层卡住 15 分钟以上时游戏仍在前台，上面的拉起会
            # 跳过；切后台再拉回前台（不结束进程）可让游戏重新连接回到主页。
            # 走上下文统一受控入口：停止/宝石/内存保护、会话上限与冷却、前台复核。
            受控重置 = getattr(上下文, "受控重置游戏触控状态", None)
            if callable(受控重置) and not self.停止事件.is_set():
                try:
                    成功, 原因 = 受控重置("安全待命云层超时")
                except 主机内存保护暂停请求:
                    raise
                except Exception as 异常:
                    记录当前异常()
                    成功, 原因 = False, f"异常：{异常}"
                成功 = bool(成功)
                上下文.置脚本状态(f"安全待命超时，停在「{页面}」不动：切后台再拉回前台（不结束进程）：{原因}")
        if not 成功:
            上下文.置脚本状态("安全待命超时重启游戏未成功")
            return False
        上下文._战斗中 = False
        上下文.置脚本状态(
            "安全待命超时重启游戏已完成；继续只读复核，连续确认安全主页后按原逻辑恢复"
        )
        return True

    def _安全待命超时停止(self, 上下文, 已等待秒: float, 页面: str) -> None:
        """总时长上限且重启不可用/已失败：写严重日志并安全停止线程。"""
        消息 = (
            f"[严重] 安全待命已等待{int(已等待秒)}秒仍未回到安全主页"
            f"（当前页面：{页面 or '未知'}），超时重启不可用或未能恢复；"
            "停止机器人线程，需人工处理"
        )
        上下文.页面恢复失败 = True
        上下文.置脚本状态(消息)
        self.记录日志(消息, 120)
        self.停止事件.set()

    def _安全待命结算回营(self, 上下文, 待命恢复世界: str, 次数: int, 上限: int) -> bool:
        """安全待命中连续两帧确认战斗结算页后，按原结算流程点击回营。

        复用夜世界回营任务的 ``尝试点击回营按钮``：强制新截图确认
        “战斗结算”+定位绿色回营按钮 → 记录结算统计 → 停止后台技能线程
        → 再抓一帧复核后才点击回营，并清除结算保护状态。最后一次尝试
        若结算统计仍不完整，只记录警告并照常回营，避免结算页永远卡住。
        """
        from 任务流程.夜世界.夜世界打鱼.等待回营或第二场战斗 import 等待回营或第二次战斗

        # P0 宝石安全红线：在安全待命按“回营”坐标点击前，若能取到真实帧并 OCR，
        # 严禁在护盾/商店/宝石弹窗上执行回营点击（防止误触 150 宝石魔法护盾按钮）。
        try:
            op = getattr(上下文, "op", None)
            取图 = getattr(op, "获取屏幕图像cv", None)
            获取ocr = getattr(上下文, "获取OCR引擎", None)
            图 = None
            if callable(取图):
                try:
                    图 = 取图(0, 0, 800, 600, 强制刷新=True)
                except TypeError:
                    图 = 取图(0, 0, 800, 600)
            import numpy as _np
            if isinstance(图, _np.ndarray) and 图.ndim == 3:
                from 任务流程.日常 import 每日领取
                import cv2 as _cv2

                缩图 = _cv2.resize(图, (800, 600), interpolation=_cv2.INTER_AREA)
                有红叉 = 每日领取.找红叉(缩图) is not None
                全文 = ""
                if callable(获取ocr):
                    ocr返回 = 获取ocr()(缩图)
                    ocr项 = ocr返回[0] if isinstance(ocr返回, tuple) else ocr返回
                    全文 = "".join(
                        str(项[1] or "")
                        for 项 in (ocr项 or ())
                        if isinstance(项, (list, tuple)) and len(项) >= 2
                    )
                商店禁词 = (
                    "魔法护盾", "魔法護盾", "护盾", "護盾", "宝石", "寶石",
                    "商店", "购买", "購買", "冷却时间", "冷卻時間", "每周精选", "每週精選", "礼包", "禮包",
                )
                结算实词 = ("回营", "回營", "返回村庄", "返回村莊", "胜利", "勝利", "失败", "失敗", "摧毁率", "摧毀率", "战利品", "戰利品")
                命中商店 = any(词 in 全文 for 词 in 商店禁词)
                命中结算 = any(词 in 全文 for 词 in 结算实词)
                if 命中商店 or (有红叉 and not 命中结算):
                    上下文._战斗中 = False
                    上下文._战斗结束已确认 = False
                    上下文.置脚本状态(
                        "安全待命结算回营拦截：当前画面为护盾/商店/带红叉弹窗（非战斗结算），禁止按回营点击并尝试安全关闭！"
                    )
                    每日领取.关到主页(上下文, 最多=2, 允许夜世界=(待命恢复世界 == "夜世界"))
                    return False
        except Exception:
            记录当前异常()

        # rc367：12/23 12:58 点了「回营」，服务器没回话，结算页一直转圈，再点几次都没用，
        # 同一场还被重记了两次。刚点过还停在这页，就切出去再切回来，游戏会自己重新连上。
        点过 = float(getattr(上下文, "_点过回营时间", 0.0) or 0.0)
        点过没反应 = 0.0 < 点过 and 8.0 <= time.monotonic() - 点过 <= 300.0
        切换 = getattr(上下文, "切出去再切回来", None)
        刚切过 = time.monotonic() - float(getattr(上下文, "_回营切过时间", -1e9)) < 60.0
        if 点过没反应 and not 刚切过 and callable(切换):
            上下文._回营切过时间 = time.monotonic()
            上下文.置脚本状态("点过「回营」，画面还停在结算页（像是断了线没提示），切出去再切回来")
            上下文._战斗中 = False
            try:
                if 切换():
                    return True
            except 主机内存保护暂停请求:
                raise
            except Exception:
                记录当前异常()

        世界 = "夜世界" if 待命恢复世界 == "夜世界" else "主世界"
        上下文.置脚本状态(
            f"安全待命连续两帧确认{世界}战斗结算页，按原流程点击回营（第{次数}/{上限}次）"
        )
        self.记录日志(f"安全待命结算页回营第{次数}/{上限}次", 120)
        try:
            任务 = 等待回营或第二次战斗(上下文, 只等待回营=True)
            任务.结算战斗世界 = 世界
            # 安全待命已连续两帧确认战斗结算页；允许单帧残留倒计时信号
            # （同时仍严格拒绝放弃按钮+倒计时双信号或星级奖励页）。
            任务.允许单帧战斗信号 = True
            if 点过没反应:
                任务._夜世界结算统计已记录 = True      # 点第一次之前已经记过这场
            if 次数 >= 上限:
                任务._夜世界结算统计已记录 = True
                上下文.置脚本状态(
                    "安全待命最后一次结算回营：跳过结算统计复核，只按新截图确认的回营按钮回营"
                )
            成功 = bool(任务.尝试点击回营按钮())
        except 主机内存保护暂停请求:
            raise
        except Exception as 异常:
            成功 = False
            上下文.置脚本状态(f"安全待命结算回营异常，保持只读待命：{异常}")
        # 待命期间页面识别必须按非战斗模式识别主页；回营任务失败时
        # 会把 _战斗中 置回 True，这会让主页一直被判成“战斗过渡”。
        上下文._战斗中 = False
        if 成功:
            上下文._战斗结束已确认 = False
            上下文.置脚本状态(
                "安全待命结算页已点击回营；继续用连续新帧复核主页后再接续任务"
            )
        else:
            上下文.置脚本状态(
                f"安全待命结算回营未完成（第{次数}/{上限}次），保持只读待命"
            )
        return 成功

    def 保存异常现场(self, 类别: str, 原因: str, 当前图像=None) -> bool:
        """安排一份异常现场（当前画面、前几帧、最近日志）到 EXE 同级 异常现场/。

        不阻塞调用方（心跳停止、任务退出、待命路径）：这里只取最后一帧的
        引用和前序帧快照后入队；判断正式数据库、读设置、读日志、编码、写盘
        和写“已保存”日志都在后台写盘线程里做。不调用 ADB。返回是否已入队。
        只在使用正式数据库时留证；测试/临时数据库不往程序目录写现场。
        """
        try:
            from 应用 import 异常留证

            数据库 = getattr(self, "数据库", None)
            文件路径 = getattr(数据库, "文件路径", None)
            if not isinstance(文件路径, str):
                return False
            if 当前图像 is None:
                # 截图提供器里最后一张真实帧（不触发新的 screencap）。
                当前图像 = getattr(getattr(self, "op", None), "_原始截图缓存", None)
            def 是正式数据库() -> bool:
                return os.path.normcase(os.path.abspath(文件路径)) == os.path.normcase(
                    os.path.abspath(任务数据库.默认数据库路径())
                )

            def 保留份数() -> int:
                return int(getattr(数据库.获取设置(), "异常现场保留份数", 异常留证.默认保留份数))

            def 日志摘要() -> list[str]:
                return 异常留证.格式化日志摘要(数据库.查询日志历史(最大条数=40), 40)

            def 已保存(路径) -> None:
                try:
                    self.记录日志(f"[异常留证] 已保存{类别}现场：{路径}", 300, "警告")
                except Exception:
                    记录当前异常()

            def 留证提示(消息: str) -> None:
                try:
                    self.记录日志(f"[异常留证] {消息}", 300, "警告")
                except Exception:
                    记录当前异常()

            return 异常留证.保存异常现场(
                类别,
                原因,
                当前图像=当前图像,
                日志摘要=日志摘要,
                保留份数=保留份数,
                前置检查=是正式数据库,
                完成回调=已保存,
                日志回调=留证提示,
            )
        except Exception:
            记录当前异常()
            return False

    def _处理待命超时告警(self, 上下文, 原因: str) -> None:
        """待命超阈值后触发一次现场留图与告警日志，绝不抛出异常。"""
        self.保存异常现场("未知页面待命", 原因)
        try:
            保存现场 = getattr(上下文, "保存待命现场截图", None)
            if callable(保存现场):
                保存现场(原因)
                return
            from 任务流程.基础任务框架 import 任务上下文 as _任务上下文类

            _任务上下文类.保存待命现场截图(上下文, 原因)
        except Exception as 异常:
            try:
                self.记录日志(f"待命超时告警处理失败（不影响安全待命）：{异常}", 120, "警告")
            except Exception:
                记录当前异常()

    满仓待机保活间隔秒 = 240.0

    def _满仓待机安全轻拖(self, 上下文, 页面结果) -> bool:
        """仅在确认主世界且长时间满仓待机时轻拖地图，重置游戏闲置计时。"""
        if (
            getattr(页面结果, "页面", "") != "主世界主页"
            or getattr(页面结果, "世界", "") != "主世界"
            or float(getattr(页面结果, "可信度", 0.0) or 0.0) < 0.70
            or getattr(上下文, "页面恢复失败", False)
            or getattr(上下文, "_战斗中", False)
            or self.停止事件.is_set()
        ):
            return False

        继续事件 = getattr(上下文, "继续事件", None)
        if 继续事件 is not None and not 继续事件.is_set():
            return False

        现在 = time.monotonic()
        上次保活 = getattr(上下文, "_满仓待机上次保活时间", None)
        if 上次保活 is None:
            上下文._满仓待机上次保活时间 = 现在
            return False
        try:
            上次保活 = float(上次保活)
        except (TypeError, ValueError):
            上下文._满仓待机上次保活时间 = 现在
            return False
        if 现在 - 上次保活 < self.满仓待机保活间隔秒:
            return False

        设备 = getattr(上下文, "设备", None)
        滑动 = getattr(设备, "滑动", None)
        if not callable(滑动):
            上下文._满仓待机上次保活时间 = 现在
            上下文.置脚本状态("满仓待机保活未执行：模拟器滑动接口不可用，继续安全待机")
            return False

        try:
            # 800×600参考画面中央空地上的短滑动只移动村庄视角，不点击建筑、
            # 战斗入口或资源按钮。ADB 输入层会再次验证 CoC 仍在前台。
            if 滑动((300, 260), (340, 260), 时长毫秒=350) is False:
                上下文._满仓待机上次保活时间 = 现在
                上下文.置脚本状态("满仓待机保活手势被输入层拒绝；继续安全待机")
                return False
        except Exception as 异常:
            上下文._满仓待机上次保活时间 = 现在
            上下文.置脚本状态(f"满仓待机保活手势失败；继续安全待机：{异常}")
            return False

        上下文._满仓待机上次保活时间 = 现在
        上下文.置脚本状态("满仓待机保活：主页已确认，轻拖村庄视角以刷新游戏闲置计时")
        return True

    def _满仓待机安全断线重连(self, 上下文, 检测登录, 页面结果) -> bool:
        """满仓待机期间识别到已视觉确认的断线弹窗时，仅做安全重载并复核主页。

        严守红线：不触碰宝石/商店、不重启 App；仅当页面已视觉确认为断线弹窗
        且宝石保护未触发时调用游戏内重连，重连后必须经强制新帧复核回到安全主页。
        """
        if getattr(页面结果, "页面", "") != "断线弹窗":
            return False
        try:
            可信度 = float(getattr(页面结果, "可信度", 0.0) or 0.0)
        except (TypeError, ValueError):
            可信度 = 0.0
        if 可信度 < 0.85:
            return False
        if bool(getattr(上下文, "_宝石保护已触发", False)):
            上下文.置脚本状态("宝石保护已触发，满仓待机禁止自动断线重连，保持只读待命")
            return False
        执行 = getattr(检测登录, "执行", None)
        if not callable(执行):
            return False
        上下文.置脚本状态(
            "满仓待机检测到已视觉确认的断线弹窗；执行安全重载（仅点重载按钮，不重启App）"
        )
        上下文.页面恢复失败 = False
        try:
            try:
                重连成功 = bool(执行(首次登录=False, 仅恢复连接=True))
            except TypeError:
                重连成功 = bool(执行(首次登录=False))
        except 主机内存保护暂停请求:
            raise
        except Exception as 异常:
            上下文.置脚本状态(f"满仓待机安全断线重连异常：{异常}")
            return False
        if not 重连成功:
            return False
        识别页面 = getattr(上下文, "识别点击画面", None)
        if not callable(识别页面):
            return False
        try:
            复核结果 = 识别页面(强制=True)
        except Exception as 异常:
            上下文.置脚本状态(f"满仓待机重连后主页复核失败：{异常}")
            return False
        复核页面 = str(getattr(复核结果, "页面", "") or "")
        复核世界 = str(getattr(复核结果, "世界", "") or "")
        try:
            复核可信度 = float(getattr(复核结果, "可信度", 0.0) or 0.0)
        except (TypeError, ValueError):
            复核可信度 = 0.0
        if (
            复核页面 in {"主世界主页", "夜世界主页"}
            and 复核世界 == 复核页面.removesuffix("主页")
            and 复核可信度 >= 0.70
        ):
            上下文._战斗中 = False
            上下文.页面恢复失败 = False
            上下文.置脚本状态(
                f"满仓待机断线弹窗已安全重载并复核回到{复核页面}；继续待机，不启动战斗"
            )
            return True
        return False

    @staticmethod
    def _满仓待机可容忍黑油抖动资源(
        上下文, 当前状态, 当前优先级: str
    ) -> dict | None:
        """主世界满仓待机复核仅因黑油 OCR 读 0 抖动失败时，返回降级复核资源。"""
        if str(当前优先级 or "均衡").strip() == "黑油":
            return None
        最近结果 = getattr(上下文, "_最近资源识别结果", None)
        if not isinstance(最近结果, dict):
            return None
        错误信息 = str(最近结果.get("识别错误") or "")
        if "黑油" not in 错误信息 or "金币" in 错误信息 or "圣水" in 错误信息:
            return None
        try:
            新金币 = int(最近结果.get("金币", 0) or 0)
            新圣水 = int(最近结果.get("圣水", 0) or 0)
            新黑油 = int(最近结果.get("黑油", 0) or 0)
        except (TypeError, ValueError):
            return None
        if 新金币 < 1_000 or 新圣水 < 1_000 or 新黑油 > 10:
            return None
        状态数据 = getattr(当前状态, "状态数据", None)
        旧资源 = 状态数据.get("家乡资源") if isinstance(状态数据, dict) else None
        if not isinstance(旧资源, dict):
            return None
        try:
            旧黑油 = int(旧资源.get("黑油", 0) or 0)
        except (TypeError, ValueError):
            旧黑油 = 0
        return {
            "金币": 新金币,
            "圣水": 新圣水,
            "黑油": max(0, 旧黑油),
            "总资源": 新金币 + 新圣水,
            "识别成功": True,
        }

    def _满仓待机并监测断线(self, 上下文, 检测登录) -> bool:
        """满仓待机时复核连接和资源；资源下降后请求任务计划继续刷资源。"""
        待机资源世界 = str(
            getattr(上下文, "_待命恢复世界", "主世界") or "主世界"
        ).strip()
        待机资源世界 = (
            "夜世界" if 待机资源世界 in {"夜世界", "建筑大师", "Builder Base"}
            else "主世界"
        )
        上下文.置脚本状态("资源已达到目标，按设置进入待机；每分钟复核连接，不启动战斗")
        节流设置 = getattr(上下文, "设置运行节流场景", None)
        原节流场景 = getattr(上下文, "_运行节流场景", "活跃")
        if callable(节流设置):
            节流设置("满仓待机")
        try:
          while not self.停止事件.is_set():
            原长时间等待状态 = bool(
                getattr(上下文, "_任务计划长时间等待", False)
            )
            上下文._任务计划长时间等待 = True
            try:
                上下文.脚本延时(60_000)
            finally:
                上下文._任务计划长时间等待 = 原长时间等待状态
            if self.停止事件.is_set():
                break

            识别页面 = getattr(上下文, "识别点击画面", None)
            if not callable(识别页面):
                continue
            try:
                页面结果 = 识别页面(强制=True)
            except Exception as 异常:
                上下文.置脚本状态(f"满仓待机连接复核失败，继续低频等待：{异常}")
                continue

            if getattr(页面结果, "页面", "") != "断线弹窗":
                主页名称 = f"{待机资源世界}主页"
                if not (
                    getattr(页面结果, "页面", "") == 主页名称
                    and getattr(页面结果, "世界", "") == 待机资源世界
                    and float(getattr(页面结果, "可信度", 0.0) or 0.0) >= 0.70
                ):
                    continue

                try:
                    更新任务 = (
                        更新夜世界资源状态任务
                        if 待机资源世界 == "夜世界"
                        else 更新家乡资源状态任务
                    )
                    资源刷新成功 = bool(更新任务(上下文).执行())
                    当前状态 = 上下文.数据库.获取最新完整状态()
                    降级资源 = None
                    if (
                        not 资源刷新成功
                        or (
                            待机资源世界 == "主世界"
                            and getattr(上下文, "_最近资源识别成功", None) is False
                        )
                    ):
                        if 待机资源世界 == "主世界":
                            当前优先级 = getattr(
                                getattr(self, "设置", None), "战利品优先级", "均衡"
                            )
                            降级资源 = self._满仓待机可容忍黑油抖动资源(
                                上下文, 当前状态, 当前优先级
                            )
                        if 降级资源 is None:
                            上下文.置脚本状态(
                                "满仓待机资源复核未成功；保留待机，不基于旧数值启动战斗"
                            )
                            continue
                        上下文.置脚本状态(
                            "满仓待机仅黑油 OCR 读 0 抖动；按最新金水与已确认黑油降级复核"
                        )
                    if 待机资源世界 == "夜世界":
                        当前资源 = self._取已确认夜世界资源(当前状态)
                    else:
                        当前资源 = (
                            降级资源
                            if 降级资源 is not None
                            else self._取已确认家乡资源(当前状态)
                        )
                    if 当前资源 is None:
                        上下文.置脚本状态(
                            "满仓待机未取得完整资源快照；保留待机，不基于未知数值启动战斗"
                        )
                        continue
                    if 待机资源世界 == "夜世界":
                        当前等级 = getattr(上下文, "_夜世界大本营等级", None)
                        if 当前等级 is None:
                            当前等级 = getattr(
                                getattr(self, "设置", None),
                                "夜世界大本营等级",
                                None,
                            )
                        获取夜世界峰值 = getattr(
                            上下文.数据库, "获取近期夜世界资源峰值", None
                        )
                        夜世界历史峰值 = (
                            获取夜世界峰值()
                            if callable(获取夜世界峰值)
                            else None
                        )
                        仍然打满 = 是否夜世界资源打满(
                            当前资源,
                            模式="夜世界",
                            等级=当前等级,
                            历史峰值=夜世界历史峰值,
                        )
                    else:
                        历史峰值 = 上下文.数据库.获取近期家乡资源峰值()
                        当前优先级 = getattr(
                            getattr(self, "设置", None), "战利品优先级", "均衡"
                        )
                        from 模块.运行节流与复盘 import 主世界黑油上限

                        仍然打满 = 是否目标资源打满(
                            当前资源,
                            当前优先级,
                            历史峰值,
                            主世界黑油上限(上下文.数据库, getattr(
                                getattr(self, "设置", None),
                                "黑油储存上限",
                                500_000,
                            )),
                        )
                    if not 仍然打满:
                        上下文.置脚本状态(
                            f"{待机资源世界}资源已从满仓状态下降，返回任务计划继续刷资源"
                        )
                        return True
                    if 待机资源世界 == "主世界":
                        self._满仓待机安全轻拖(上下文, 页面结果)
                except Exception as 异常:
                    上下文.置脚本状态(
                        f"满仓待机资源复核失败；保留待机，不启动战斗：{异常}"
                    )
                continue

            if self._满仓待机安全断线重连(上下文, 检测登录, 页面结果):
                continue

            上下文.置脚本状态(
                "满仓待机断线重连未完成；退回只读安全待命，等待人工处理后复核安全页面"
            )
            上下文.页面恢复失败 = True
            if self._等待人工恢复主世界(上下文, 检测登录, 允许断线重连=False):
                上下文.页面恢复失败 = False
                上下文.置脚本状态("满仓待机中的连接已恢复并复核主页；继续待机，不启动战斗")
                continue
            if self.停止原因 or self.停止事件.is_set():
                break
        finally:
            if callable(节流设置):
                节流设置(原节流场景)

        return False

    _自动休息等待步长秒 = 5.0

    def _检查并执行自动休息(self, 上下文, *, 来源: str = "任务间隙", 检测登录=None) -> bool:
        """仅在任务/战局之间的安全间隙检查并执行自动休息窗口。

        - 默认关闭（``启用自动休息=False``）；绝不在战斗中途打断。
        - 休息期间进入 ``自动休息`` 低频待机、释放识别模型、定期续心跳并清晰播报剩余分钟。
        - 收到 ``停止事件`` 立即退出；休息结束自动重置连续工作计时并恢复运行。
        - 返回 True 表示本次确实执行并完成了自动休息，False 表示未触发或被停止中断。
        """
        if self.停止事件.is_set():
            return False
        if bool(getattr(上下文, "_战斗中", False)) or bool(
            getattr(上下文, "_已确认进入战斗", False)
        ):
            return False
        try:
            设置 = self.设置
        except Exception:
            记录当前异常()
            设置 = getattr(上下文, "设置", None)
        if not bool(getattr(设置, "启用自动休息", False)):
            return False

        try:
            连续分钟 = max(1, int(getattr(设置, "连续运行休息分钟", 90) or 90))
        except (TypeError, ValueError):
            连续分钟 = 90
        try:
            休息分钟 = max(1, int(getattr(设置, "单次休息分钟", 10) or 10))
        except (TypeError, ValueError):
            休息分钟 = 10

        现在 = _自动休息单调时间()
        起始时间 = float(getattr(self, "_自动休息连续工作起始时间", 0.0) or 0.0)
        if 起始时间 <= 0.0:
            self._自动休息连续工作起始时间 = 现在
            return False

        已连续运行秒 = max(0.0, 现在 - 起始时间)
        if 已连续运行秒 < 连续分钟 * 60.0:
            return False

        总休息秒 = 休息分钟 * 60.0
        休息截止 = 现在 + 总休息秒
        步长秒 = max(0.05, float(getattr(self, "_自动休息等待步长秒", 5.0) or 5.0))
        节流设置 = getattr(上下文, "设置运行节流场景", None)
        原节流场景 = getattr(上下文, "_运行节流场景", "活跃")
        原长时等待 = bool(getattr(上下文, "_任务计划长时间等待", False))
        原等待说明 = str(getattr(上下文, "_长时等待说明", "") or "")

        if callable(节流设置):
            try:
                节流设置("自动休息")
            except Exception:
                记录当前异常()
        上下文._任务计划长时间等待 = True
        上下文._长时等待说明 = "自动休息窗口"

        释放模型 = getattr(上下文, "释放识别模型", None)
        if callable(释放模型):
            try:
                释放模型()
                gc.collect()
            except Exception:
                记录当前异常()

        置状态 = getattr(上下文, "置脚本状态", None)
        保活心跳 = getattr(上下文, "保活心跳", None)

        def _写状态(文本: str, 超时秒: float = 120.0) -> None:
            if callable(置状态):
                try:
                    置状态(文本, 超时秒)
                except TypeError:
                    置状态(文本)
                except Exception:
                    记录当前异常()

        上次播报分钟 = 休息分钟
        self._生成并落盘过夜早报(上下文, "进入自动休息窗口", 按日去重=True)
        _写状态(
            f"已连续运行 {int(已连续运行秒 // 60)} 分钟，进入自动休息窗口（{来源}）："
            f"自动休息中，剩余 {休息分钟} 分钟",
            120,
        )
        try:
            while True:
                if self.停止事件.is_set():
                    _写状态("自动休息收到停止请求，立即退出休息窗口", 60)
                    return False
                当前 = _自动休息单调时间()
                剩余秒 = 休息截止 - 当前
                if 剩余秒 <= 0.0:
                    break
                self.续期心跳(90.0, "自动休息中")
                if callable(保活心跳):
                    try:
                        保活心跳("自动休息中")
                    except Exception:
                        记录当前异常()
                剩余分钟 = max(1, int((剩余秒 + 59.999) // 60))
                if 剩余分钟 != 上次播报分钟:
                    上次播报分钟 = 剩余分钟
                    _写状态(f"自动休息中，剩余 {剩余分钟} 分钟", 120)
                睡眠秒 = min(步长秒, 剩余秒)
                if self.停止事件.wait(timeout=睡眠秒):
                    _写状态("自动休息收到停止请求，立即退出休息窗口", 60)
                    return False
        finally:
            上下文._任务计划长时间等待 = 原长时等待
            上下文._长时等待说明 = 原等待说明
            if callable(节流设置):
                try:
                    节流设置(原节流场景)
                except Exception:
                    记录当前异常()

        self._自动休息连续工作起始时间 = _自动休息单调时间()
        _写状态(
            f"自动休息结束（共休息 {休息分钟} 分钟），先复核设备在线与安全主页后再恢复任务",
            90,
        )
        self._自动休息结束后复核在线与安全主页(上下文, 检测登录=检测登录)
        return True

    def _自动休息结束后复核在线与安全主页(self, 上下文, *, 检测登录=None) -> bool:
        """自动休息结束后先复核 ADB 在线状态与安全主页，遇断线弹窗则走安全重连恢复。"""
        置状态 = getattr(上下文, "置脚本状态", None)

        def _记录(文本: str) -> None:
            if callable(置状态):
                try:
                    置状态(文本, 90)
                except TypeError:
                    置状态(文本)
                except Exception:
                    记录当前异常()

        设备 = getattr(上下文, "设备", None) or getattr(getattr(上下文, "op", None), "设备", None)
        确认在线 = getattr(设备, "确认在线", None)
        if callable(确认在线):
            try:
                try:
                    在线 = 确认在线(强制刷新=True)
                except TypeError:
                    在线 = 确认在线()
                if 在线 is False:
                    _记录("自动休息结束复核：ADB 设备离线，标记页面恢复失败")
                    上下文.页面恢复失败 = True
                    return False
            except Exception as 异常:
                _记录(f"自动休息结束复核：ADB 在线检查异常（{异常}），标记页面恢复失败")
                上下文.页面恢复失败 = True
                return False

        识别 = getattr(上下文, "识别点击画面", None)
        if not callable(识别):
            return True

        def _是安全主页(结果) -> bool:
            页面 = str(getattr(结果, "页面", "") or "")
            世界 = str(getattr(结果, "世界", "") or "")
            try:
                可信度 = float(getattr(结果, "可信度", 0.0) or 0.0)
            except (TypeError, ValueError):
                可信度 = 0.0
            return (
                页面 in {"主世界主页", "夜世界主页"}
                and 世界 == 页面.removesuffix("主页")
                and 可信度 >= 0.70
            )

        try:
            页面结果 = 识别(强制=True)
        except Exception as 异常:
            _记录(f"自动休息结束复核：页面识别异常（{异常}），标记页面恢复失败")
            上下文.页面恢复失败 = True
            return False

        if _是安全主页(页面结果):
            _记录(f"自动休息结束复核通过：ADB 在线且已确认 {getattr(页面结果, '页面', '安全主页')}")
            return True

        当前页面 = str(getattr(页面结果, "页面", "") or "未知")
        if 当前页面 == "断线弹窗":
            _记录("自动休息结束检测到断线弹窗，尝试安全登录/重连恢复")
            登录任务 = 检测登录
            if 登录任务 is None:
                try:
                    登录任务 = 检测游戏登录状态任务(上下文)
                except Exception:
                    记录当前异常()
                    登录任务 = None
            if 登录任务 is not None and callable(getattr(登录任务, "执行", None)):
                if self._安全待命断线重连(上下文, 登录任务, 1, 2):
                    try:
                        复核结果 = 识别(强制=True)
                        if _是安全主页(复核结果):
                            _记录(
                                f"自动休息结束断线重连成功，已确认回到 {getattr(复核结果, '页面', '安全主页')}"
                            )
                            return True
                    except Exception:
                        记录当前异常()
            上下文.页面恢复失败 = True
            _记录("自动休息结束断线重连后仍未确认安全主页，转入安全复核流程")
            return False

        _记录(f"自动休息结束复核未确认安全主页（当前：{当前页面}），标记页面恢复失败待后续安全复核")
        上下文.页面恢复失败 = True
        return False

    def _检查会话输入(self):
        生命周期.检查输入(self)

    def _执行会话(self, 上下文):
        if not self.停止事件.is_set():
            if getattr(self, "_只看", False):
                from 模块.学习 import 示范

                示范.记录(上下文)
                return

            检测登录 = 检测游戏登录状态任务(上下文)#检测任务需要重复调用，这里先创建，但是不执行


            阶段日志 = getattr(上下文, "置脚本状态", None) or (lambda *_参数, **_关键字: None)
            if not getattr(上下文, "_启动检查完成", False):
                阶段日志("开始任务：启动游戏")
                if not 启动模拟器任务(上下文).执行():
                    return
                上下文._启动检查完成 = True
                阶段日志("完成任务：启动游戏")

            # 截图与输入始终使用同一个明确选定的 ADB 序列号。

            if not 检查图像任务(上下文).执行():
                return

            # 登录检测和 12 秒稳定性复核期间在后台把 OCR 模型载好，
            # 避免任务计划第一次用 OCR（例如部落竞赛开活动列表）时卡住。
            预热 = getattr(上下文, "后台预热OCR", None)
            if callable(预热):
                try:
                    预热()
                except Exception as 异常:
                    上下文.置脚本状态(f"[警告] 启动 OCR 后台预热失败：{异常}")

            上下文._单独识别 = getattr(self, "_只识别", False)
            self._开机先不认号(上下文)
            if not 检测登录.执行():
                return
            self._换号后核对(上下文)
            if getattr(self, "_只识别", False):
                if getattr(上下文, "_启动时已有战斗", False):
                    阶段日志("单独识别不接管战斗，请回到主世界主页后再试")
                    return
                self._识别玩家数据(上下文)
                return
            if not self._接管启动时战斗(上下文, 检测登录):
                return

            设置 = self.设置
            # 每次重开任务自动刷新清障/日常/托管冷却：确保先实际运行一次后再开启冷却，不被上次遗留冷却挡住
            try:
                from 任务流程.日常 import 日常公共

                已刷新冷却 = 日常公共.刷新会话冷却(self.数据库, 刚做过的不刷新秒=2 * 3600)
                if 已刷新冷却:
                    上下文.置脚本状态(
                        f"重开任务已自动刷新 {len(已刷新冷却)} 项例行冷却（{'、'.join(已刷新冷却[:6])}"
                        f"{'等' if len(已刷新冷却) > 6 else ''}），本轮实际执行后才会重新开始冷却"
                    )
            except Exception as 异常:
                上下文.置脚本状态(f"重开任务刷新冷却跳过：{异常}")
            self._同步官方账号数据(上下文, 强制=True)
            任务顺序 = self._任务计划顺序(设置)
            # 子任务不得越过用户的任务计划调用另一个未选中的任务。
            # 目前唯一存在跨任务补充链的是“刷墙 -> 主世界刷资源”。
            上下文._启用任务键集合 = frozenset(任务顺序)
            上下文._任务计划当前顺序 = tuple(任务顺序)
            上下文._外层任务下次检查时间 = {}
            上下文.置脚本状态("任务计划顺序：" + " → ".join(任务顺序 or ["无启用任务"]))
            是否有资源打满 = False

            if not 任务顺序:
                上下文.置脚本状态("没有启用任务，结束本次运行")
            else:
                self._自动休息连续工作起始时间 = _自动休息单调时间()
                任务轮次 = 0
                while not self.停止事件.is_set():
                    是否有资源打满 = False
                    重新开始本轮 = False
                    任务轮次 += 1
                    生命周期.准备轮次(上下文, 任务轮次)
                    self._看空转(上下文)
                    self._看看要不要换号(上下文, 检测登录)
                    self._学够了就睡(上下文, 检测登录) or self._空转就歇(上下文)
                    if self.停止事件.is_set():
                        break
                    self._模拟器占太多就重开(上下文, 检测登录)
                    托管模式本轮 = self._是否托管模式(上下文)
                    本轮任务状态映射: dict[str, dict] = {}
                    任务名称表 = {
                        键: getattr(任务计划定义映射.get(键), "名称", 键)
                        for 键 in 任务顺序
                    }
                    self._检查活动日历提醒(上下文, 首轮=(任务轮次 == 1))
                    self._记录进程资源趋势(上下文)
                    if 任务轮次 > 1:
                        上下文.置脚本状态(
                            f"第{任务轮次}轮任务计划开始：上一轮未达到结束条件，继续执行"
                        )
                    # 24h 托管模式每轮先按顺序执行：清理障碍物 → 收金矿/免费日常 → 工人升级 → 研究所升级与计时
                    # 若任务计划中已包含 account_hosting 任务项，则由任务计划按用户排序直接执行，避免同轮重复跑两次。
                    if 托管模式本轮 and "account_hosting" not in 任务顺序 and not self.停止事件.is_set():
                        前置结果 = self._执行托管前置内政(上下文, 检测登录, 任务轮次)
                        if not 前置结果 and not self.停止事件.is_set():
                            上下文.页面恢复失败 = True
                            if self._尝试精准清零页面恢复失败(上下文, "hosting_prelude"):
                                continue
                            if self._等待人工恢复主世界(上下文, 检测登录):
                                上下文.页面恢复失败 = False
                                continue
                            上下文.置脚本状态("托管前置内政未确认主世界，安全待命结束")
                            break

                    # 任务计划中的每一个项目只在自己的位置执行，避免旧版固定顺序覆盖用户选择。
                    本轮执行数 = 0
                    最短满仓剩余秒: float | None = None
                    for 任务键 in 任务顺序:
                        if self.停止事件.is_set():
                            break
                        if 本轮执行数 and self._有人点了换号():
                            上下文._内层让出外层调度 = True
                            break
                        任务名称 = getattr(任务计划定义映射.get(任务键), "名称", 任务键)
                        if self._满仓继续下一项() and 任务键 in {"main_resource", "night_resource"}:
                            下次检查 = float(上下文._外层任务下次检查时间.get(任务键, 0.0) or 0.0)
                            剩余秒 = 下次检查 - time.monotonic()
                            if 剩余秒 > 0.0 and 任务键 == "main_resource" and self._主世界又有空位(上下文):
                                剩余秒 = 0.0
                            if 剩余秒 > 0.0:
                                最短满仓剩余秒 = (
                                    剩余秒
                                    if 最短满仓剩余秒 is None
                                    else min(最短满仓剩余秒, 剩余秒)
                                )
                                冷却文案 = f"满仓冷却中（剩余约{max(1, int(round(剩余秒 / 60.0)))}分钟），直接进行下一项任务"
                                上下文.置脚本状态(f"资源任务[{任务名称}]{冷却文案}")
                                本轮任务状态映射[任务键] = {"状态": "跳过(满仓冷却)", "原因": 冷却文案}
                                if 托管模式本轮:
                                    try:
                                        from 模块 import 托管巡检日志

                                        托管巡检日志.记录巡检事件(
                                            上下文, 阶段="任务计划", 任务键=任务键, 任务名=任务名称,
                                            状态="跳过(满仓冷却)", 原因=冷却文案, 轮次=任务轮次,
                                        )
                                    except Exception:
                                        记录当前异常()
                                continue
                        本轮执行数 += 1
                        上下文.置脚本状态(f"开始任务：{任务名称}")
                        上下文._本项请求等待秒 = 0.0
                        try:
                            任务结果, 本项资源打满 = self._执行任务计划项(
                                任务键, 上下文, 检测登录
                            )
                        except 主机内存保护暂停请求 as 内存暂停:
                            上下文.置脚本状态(
                                f"任务[{任务键}]触发宿主机内存保护暂停，转入只读恢复等待：{内存暂停}"
                            )
                            上下文.页面恢复失败 = True
                            任务结果, 本项资源打满 = False, False
                        except 图像获取失败 as 截图异常:
                            判断内存 = getattr(上下文, "是否内存异常", None)
                            if (
                                callable(判断内存)
                                and 判断内存(截图异常)
                                and "主机内存保护已触发" in str(截图异常)
                            ):
                                触发保护 = getattr(上下文, "触发内存保护", None)
                                if callable(触发保护):
                                    触发保护(f"任务[{任务键}]截图", 截图异常)
                                上下文.页面恢复失败 = True
                                任务结果, 本项资源打满 = False, False
                            else:
                                raise
                        except Exception as 异常:
                            # rc366：做到一半游戏闪退或退到桌面，点击会抛错。停下这一项转入待命就行，
                            # 待命里会把游戏重新打开；以前整条线程结束，一分多钟后从头再来。
                            if not 是游戏不在前台(异常):
                                raise
                            上下文.置脚本状态(f"任务[{任务名称}] 做到一半游戏不在前台了，转入待命把游戏重新打开")
                            上下文.页面恢复失败 = True
                            任务结果, 本项资源打满 = False, False
                        if 任务结果:
                            上下文.置脚本状态(f"完成任务：{任务名称}")
                            上下文._本轮已完成任务键.add(任务键)
                            本轮状态名 = (
                                "已复用前置结果"
                                if (
                                    托管模式本轮
                                    and getattr(上下文, "_本轮托管前置已完成保持不闲", False)
                                    and 任务键 in {"keep_busy", "building", "hero", "research"}
                                )
                                else "成功"
                            )
                            本轮原因 = (
                                "本项资源已打满，按托管设置转下一项"
                                if 本项资源打满
                                else ("本轮前置内政已覆盖" if 本轮状态名 == "已复用前置结果" else "任务正常完成")
                            )
                            本轮任务状态映射[任务键] = {"状态": 本轮状态名, "原因": 本轮原因}
                            if 托管模式本轮:
                                try:
                                    from 模块 import 托管巡检日志

                                    托管巡检日志.记录巡检事件(
                                        上下文, 阶段="任务计划", 任务键=任务键, 任务名=任务名称,
                                        状态=本轮状态名, 原因=本轮原因, 轮次=任务轮次,
                                    )
                                except Exception:
                                    记录当前异常()
                            项等待 = float(
                                getattr(上下文, "_本项请求等待秒", 0.0) or 0.0
                            )
                            if 任务键 == "main_resource":
                                if 项等待 > 0.0:
                                    上下文._外层任务下次检查时间[任务键] = (
                                        time.monotonic() + 项等待
                                    )
                            else:
                                if 项等待 > 0.0:
                                    上下文._外层任务下次检查时间[任务键] = (
                                        time.monotonic() + 项等待
                                    )
                                elif 任务键 in {"building", "hero"}:
                                    共享到期 = max(
                                        float(
                                            上下文._外层任务下次检查时间.get("building", 0.0)
                                            or 0.0
                                        ),
                                        float(
                                            上下文._外层任务下次检查时间.get("hero", 0.0)
                                            or 0.0
                                        ),
                                    )
                                    if 共享到期 > time.monotonic():
                                        上下文._外层任务下次检查时间[任务键] = 共享到期
                                    else:
                                        上下文._外层任务下次检查时间[任务键] = (
                                            time.monotonic() + 300.0
                                        )
                                elif 任务键 != "event":
                                    上下文._外层任务下次检查时间[任务键] = (
                                        time.monotonic() + 300.0
                                    )
                        elif not self.停止事件.is_set():
                            上下文.置脚本状态(f"[警告] 任务未完成：{任务名称}", 60)
                            本轮任务状态映射[任务键] = {
                                "状态": "未完成",
                                "原因": "任务返回 False 或触发页面安全保护，本轮后续任务暂停",
                            }
                            if 托管模式本轮:
                                try:
                                    from 模块 import 托管巡检日志

                                    托管巡检日志.记录巡检事件(
                                        上下文, 阶段="任务计划", 任务键=任务键, 任务名=任务名称,
                                        状态="未完成", 原因="任务返回 False 或页面不可信，已截留现场供排查",
                                        需要截图=True, 轮次=任务轮次,
                                    )
                                except Exception:
                                    记录当前异常()
                        是否有资源打满 = 是否有资源打满 or 本项资源打满
                        if not 任务结果 and not getattr(上下文, "页面恢复失败", False):
                            上下文.置脚本状态(
                                f"任务[{任务键}]未完成，停止本轮后续任务，避免在未知页面继续点击"
                            )
                            上下文.页面恢复失败 = True
                        if getattr(上下文, "页面恢复失败", False):
                            if self._尝试精准清零页面恢复失败(上下文, 任务键):
                                重新开始本轮 = True
                                break
                            if self._等待人工恢复主世界(上下文, 检测登录):
                                上下文.页面恢复失败 = False
                                重新开始本轮 = True
                            else:
                                上下文.置脚本状态("安全待命结束，停止后续任务和所有点击")
                            break

                    if 托管模式本轮 and not self.停止事件.is_set():
                        try:
                            from 模块 import 托管巡检日志

                            托管巡检日志.记录轮次覆盖审计(
                                上下文,
                                轮次=任务轮次,
                                计划顺序=任务顺序,
                                本轮状态映射=本轮任务状态映射,
                                任务名称映射=任务名称表,
                            )
                        except Exception:
                            记录当前异常()
                    if self.停止事件.is_set():
                        break
                    if 重新开始本轮:
                        continue
                    if getattr(上下文, "页面恢复失败", False):
                        break
                    if not 是否有资源打满 and self._检查并执行自动休息(上下文, 来源="任务轮次间隙"):
                        if self.停止事件.is_set():
                            break
                        continue
                    if self.停止事件.is_set():
                        break
                    生命周期.安排满仓等待(上下文, 本轮执行数, 最短满仓剩余秒)
                    if 是否有资源打满:
                        if self._满仓继续下一项():
                            上下文.置脚本状态("当前资源项已打满，按设置不退出/不死等，继续推进后续任务计划")
                            是否有资源打满 = False
                            continue
                        try:
                            继续刷资源 = (
                                设置.资源打满后动作 == "待机"
                                and not self.停止事件.is_set()
                                and self._满仓待机并监测断线(上下文, 检测登录)
                            )
                        except 主机内存保护暂停请求 as 内存暂停:
                            上下文.置脚本状态(
                                f"满仓待机期间触发宿主机内存保护暂停，转入只读恢复等待：{内存暂停}"
                            )
                            上下文.页面恢复失败 = True
                            if self._等待人工恢复主世界(上下文, 检测登录):
                                上下文.页面恢复失败 = False
                                是否有资源打满 = False
                                continue
                            break
                        if 继续刷资源:
                            是否有资源打满 = False
                            continue
                        break

                    self._检查晨间自动早报(上下文)
                    if getattr(上下文, "_内层让出外层调度", False):
                        上下文._内层让出外层调度 = False
                        上下文.置脚本状态("主世界打鱼已让出至外层调度，立即继续执行任务计划")
                        continue

                    # 没有达到结束条件时，任务计划完成一轮后自动继续，
                    # 不再把正常完成一轮误标记为线程死亡。研究/战宠等
                    # 冷却型任务可以请求小时级等待，但仍走可中断延时。
                    try:
                        等待秒 = max(5.0, min(
                            3600.0, float(getattr(上下文, "任务计划等待秒", 5.0))
                        ))
                    except (TypeError, ValueError):
                        等待秒 = 5.0
                    等待原因 = str(getattr(上下文, "_任务计划等待原因", "") or "")
                    if 托管模式本轮 and 等待秒 > 60.0:
                        # 托管模式防“太得空”：若还有未满仓冷却的战斗/资源项，或实验室临近完工，
                        # 绝不干等 30~60 分钟，缩短轮次间隔尽快循环复查。
                        from 数据库.任务数据库 import 任务开关已打开
                        from 模块 import 托管决策脑

                        try:
                            from 模块 import 托管巡检日志

                            临近完工, _, 剩余研究秒 = 托管巡检日志.检查实验室是否临近完工(
                                根目录=getattr(上下文, "_托管巡检根目录", None)
                            )
                            if 临近完工:
                                等待秒 = min(等待秒, 15.0)
                                等待原因 = "实验室临近完工复查"
                            elif 剩余研究秒 is not None and 剩余研究秒 > 0:
                                等待秒 = min(等待秒, max(30.0, float(剩余研究秒) - 180.0))
                        except Exception:
                            记录当前异常()
                        仍有活跃打鱼 = any(
                            (键 in 任务顺序 or "account_hosting" in 任务顺序)
                            and 任务开关已打开(设置, 键)
                            and float(上下文._外层任务下次检查时间.get(键, 0.0) or 0.0) <= time.monotonic()
                            and not 托管决策脑.任务是否熔断中(键)[0]      # 隔离着的打不了，别每 15 秒空转一轮
                            and not self._白跑歇着(键)
                            for 键 in ("main_resource", "night_resource")
                        )
                        if not 仍有活跃打鱼 and "account_hosting" in 任务顺序:
                            try:
                                from 模块.学习 import 配兵探索

                                if not self._白跑歇着("学习试打") and 配兵探索.检查待学习探索(self.数据库).get("需要学习"):
                                    仍有活跃打鱼 = True
                                    等待原因 = "自主学习探索待继续"
                            except Exception:
                                记录当前异常()
                        if 仍有活跃打鱼:
                            等待秒 = min(等待秒, 15.0)
                            等待原因 = 等待原因 if "自主学习" in 等待原因 else "托管循环衔接下一轮"
                        elif 等待秒 > 60.0 and "防空跑" not in 等待原因:
                            等待秒 = 60.0
                            等待原因 = (等待原因 + "；托管1分钟主动巡检上限").strip("；")
                    if 等待秒 >= 60:
                        上下文.置脚本状态(
                            f"本轮任务计划完成，约{int(等待秒 // 60)}分钟后重新检查"
                            + (f"（{等待原因}）" if 等待原因 else "")
                        )
                    else:
                        上下文.置脚本状态(
                            f"本轮任务计划完成，{int(等待秒)}秒后自动开始下一轮"
                        )
                    上下文._任务计划长时间等待 = 等待秒 >= 60
                    上下文._长时等待说明 = (
                        (f"任务计划等待（{等待原因}）" if 等待原因 else "任务计划等待")
                        if 上下文._任务计划长时间等待
                        else ""
                    )
                    节流设置 = getattr(上下文, "设置运行节流场景", None)
                    原节流场景 = getattr(上下文, "_运行节流场景", "活跃")
                    是防空跑等待 = "防空跑" in 等待原因
                    if 上下文._任务计划长时间等待 and callable(节流设置):
                        节流设置("满仓待机" if 是防空跑等待 else "长时等待")
                    self._更新过夜运行看板(上下文)
                    self._检查晨间自动早报(上下文)
                    try:
                        if 是防空跑等待:
                            self._防空跑满仓待机等待(上下文, 等待秒)
                        else:
                            上下文.脚本延时(int(等待秒 * 1000))
                    except 主机内存保护暂停请求 as 内存暂停:
                        上下文.置脚本状态(
                            f"轮次等待期间触发宿主机内存保护暂停，转入只读恢复等待：{内存暂停}"
                        )
                        上下文.页面恢复失败 = True
                        if self._等待人工恢复主世界(上下文, 检测登录):
                            上下文.页面恢复失败 = False
                            continue
                        break
                    finally:
                        # 下一轮必须恢复普通维护频率；异常/停止也不能把
                        # 这个运行期标志带入后续任务。
                        上下文._任务计划长时间等待 = False
                        上下文._长时等待说明 = ""
                        if callable(节流设置):
                            节流设置(原节流场景)

            if 是否有资源打满 and 设置.资源打满后动作 != "待机":
                上下文.置脚本状态("资源已达到目标，按设置退出任务")
            #升级英雄(上下文,"野蛮人之王").执行()
           # 建筑升级任务(上下文).执行()
            # 寻找建筑(上下文,["亡灵王子","大守护者","复合机械塔"]).执行()


            _安全控制台打印("-"*10+"任务线程退出"+"-"*10)
            if getattr(上下文, "页面恢复失败", False):
                if not self.停止原因:
                    self.停止原因 = "页面恢复失败，已停止后续任务；请查看最后日志"
            elif not self.停止事件.is_set():
                self.停止原因 = "任务自然完成"
                self._生成并落盘过夜早报(上下文, "过夜运行自然停止", 按日去重=True)
            elif not self.停止原因:
                self.停止原因 = "任务触发停止事件，请查看最后日志"
            self.停止事件.set()  # 标志目前线程已经停止了,以免监控中心一直启动

    def _任务流程(self):
        """主任务逻辑；初始化失败也必须留下可诊断的停止状态。"""
        上下文 = None
        try:
            设置, 上下文 = self._初始化任务上下文()
            self._当前上下文 = 上下文
            上下文.检查会话输入 = self._检查会话输入
            上下文.卡死重开 = lambda 怎么了, 图=None: self._卡死重开(上下文.设备, 怎么了, 图, 上下文)
        except Exception as 异常:
            # 单独识别失败时不能留下“初始化失败”，否则自动重启会去跑整个任务计划。
            self.停止原因 = (
                self.识别结束原因 if getattr(self, "_只识别", False)
                else self.示范结束原因 if getattr(self, "_只看", False)
                else f"初始化失败：{异常}"
            )
            self.停止事件.set()
            try:
                self.记录日志(f"[错误] 机器人初始化失败：{异常}", 300, "错误")
            except Exception:
                记录当前异常()
            _安全控制台打印(f"机器人初始化失败：{异常}")
            try:
                if getattr(self, "op", None) is not None:
                    self.op.安全清理()
            except Exception as 清理异常:
                记录当前异常()
                _安全控制台打印(f"初始化失败后的 ADB 清理失败：{清理异常}")
            return

        try:
            继续事件 = 生命周期.绑定会话(self, 上下文)
            self._听真人触摸(上下文)
            while not self.停止事件.is_set():
                try:
                    if 继续事件 is not None and not 继续事件.is_set():
                        上下文.等待暂停恢复()
                    if self.停止事件.is_set():
                        return
                    self._输入代数 = getattr(self, "_暂停代数", 0)
                    return self._执行会话(上下文)
                except 暂停后重新识别:
                    上下文.置脚本状态("已丢弃暂停前的操作，继续后将重新识别页面")
                    生命周期.丢弃旧帧(上下文)
                except 换号后重新开始 as 换:
                    上下文 = self._听着的上下文 = self._换上新账号的上下文(上下文, 换)
                    继续事件 = 生命周期.绑定会话(self, 上下文)
        except 图像获取失败 as e:
            已请求停止 = self.停止事件.is_set() and bool(self.停止原因)
            if 已请求停止:
                # rc186 留证 20261210_001401：用户先按停止（00:13:48），
                # 随后在 BlueStacks 顶栏点关闭（Close_by_user，00:13:52），
                # 仍在收尾的任务线程截图失败。这是停止后的预期断连，不能把
                # 人工停止原因覆盖成“图像获取失败”、发死亡通知或留异常现场，
                # 否则自动重启策略会把人工停止当成故障去恢复。
                try:
                    self.记录日志(
                        f"停止收尾期间模拟器已断开（{self.停止原因}），"
                        f"按已请求的停止处理，不触发异常恢复：{e}",
                        60,
                    )
                except Exception:
                    记录当前异常()
            else:
                self.停止原因 = f"图像获取失败：{e}"
                上下文.发送死亡通知(f"异常: {str(e)}")
            _安全控制台打印("-"*10+"任务线程因图像异常退出"+"-"*10+f"异常: {str(e)}")
        except 主机内存保护暂停请求 as e:
            if not self.停止原因:
                self.停止原因 = f"宿主机内存保护退出：{e}"
            self.停止事件.set()
            _安全控制台打印("-"*10+"因宿主机内存保护结束待命"+"-"*10)
        except SystemExit as e:
            if not self.停止原因:
                self.停止原因 = "收到外部停止事件"
            _安全控制台打印("-"*10+"任务线程收到停止信号退出"+"-"*10)
            _安全控制台打印(F"具体信息:{str(e)}")
        except Exception as e:
            self.停止原因 = f"未处理异常：{e}"
            import traceback
            诊断信息 = "".join(traceback.format_exception(type(e), e, e.__traceback__))
            _安全控制台打印(诊断信息)
            self.记录日志(f"[错误] 初始化或任务执行失败：{e}", 300, "错误")
            self._写入未处理异常日志(诊断信息)
            self.停止事件.set()
        finally:
            生命周期.结束会话(self, 上下文)

    def _取复核可沿用测速报告(self, 序列号: str):
        """同一设备序列号的最近截图测速报告：机器人线程设备优先，其次上次复核。"""
        线程设备 = getattr(self, "设备", None)
        报告 = getattr(线程设备, "_截图测速报告", None)
        if 报告 is not None and str(getattr(线程设备, "设备序列号", "")) == 序列号:
            return 报告
        if str(getattr(self, "_自动重启复核测速序列号", "")) == 序列号:
            return getattr(self, "_自动重启复核测速报告", None)
        return None

    def 只读确认主世界主页(self, 帧数: int = 2, 间隔秒: float = 2.0) -> tuple[bool, str]:
        """自动重启前的只读复核：连续多帧新截图都是可安全重启的页面才返回 True。

        可安全重启的页面：同一世界的安全主页（主世界主页 / 夜世界主页，
        ≥0.70），或者断线弹窗（重启后首轮 检测登录 会安全点“重新载入”）。
        rc169 00:06：夜世界玩家停在夜世界主页/断线弹窗时旧版只认主世界
        主页，连续 3 次复核失败后放弃自动重启。

        只截图和识别，不点游戏里的任何东西；线程运行中调用直接拒绝。唯一例外（rc367）：
        连着 ``云层看几次就切`` 次都停在云层，没人会这样玩，切出去再切回来一次让游戏重新连上。
        复用机器人线程或上一次复核的截图测速结果，避免每次 2.4 秒测速。
        """
        if not self.停止事件.is_set():
            return False, "机器人仍在运行"
        设置 = self.数据库.获取设置()
        允许实体设备 = bool(getattr(设置, "ADB允许实体设备", False))
        if not (getattr(设置, "ADB已确认模拟器", False) or 允许实体设备) or not getattr(设置, "ADB设备序列号", ""):
            return False, "未配置设备连接"
        设备 = ADB设备操作类(
            设置.ADB路径,
            设置.ADB设备序列号,
            自动检测路径=getattr(设置, "ADB自动检测路径", True),
            内存保护提交额度阈值MB=getattr(设置, "内存保护提交额度阈值MB", 1536),
            允许实体设备=允许实体设备,
        )
        try:
            旧报告 = self._取复核可沿用测速报告(str(设置.ADB设备序列号))
            沿用 = getattr(设备, "沿用截图测速结果", None)
            if 旧报告 is not None and callable(沿用):
                沿用(旧报告)
        except Exception:
            记录当前异常()
        屏幕 = ADB屏幕(设备, 日志回调=self.记录日志)
        try:
            from 任务流程.基础任务框架 import 是安全主页结果
            from 模块 import 找关窗钮
            from 模块.检测.模板匹配器 import 模板匹配引擎
            from 模块.检测.页面识别器 import 页面识别器

            识别器 = 页面识别器(模板匹配引擎())
            说明 = ""
            首帧类别 = ""
            for 序号 in range(max(1, int(帧数))):
                if 序号:
                    time.sleep(max(0.0, float(间隔秒)))
                try:
                    图像 = 屏幕.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
                except TypeError:
                    图像 = 屏幕.获取屏幕图像cv(0, 0, 800, 600)
                self._复核截不到 = 0
                结果 = 识别器.识别(图像, 战斗中=False)
                页面 = str(getattr(结果, "页面", "") or "")
                世界 = str(getattr(结果, "世界", "") or "")
                可信度 = float(getattr(结果, "可信度", 0.0) or 0.0)
                说明 = f"页面={页面 or '未知'} 世界={世界 or '未知'} 置信度={可信度:.2f}"
                if 页面 != "搜索对手中":
                    self._云层看了 = 0
                if 页面 == "系统维护":
                    # rc359：维护好了，这一页也不会自己走，要点一次「再试一次」；以前看到它就永远等下去。
                    self._维护页看了 = getattr(self, "_维护页看了", 0) + 1
                    if self._维护页看了 < self.维护页看几次就再试:
                        return False, f"{说明}；游戏在停服维护，等它好"
                    self._维护页看了, self._维护重试一次 = 0, True
                    return True, f"停服维护页停了 {self.维护页看几次就再试 * 2} 分钟，去点一次「再试一次」"
                安全世界 = 是安全主页结果(结果)
                if 安全世界:
                    类别 = f"{安全世界}主页"
                elif 页面 == "断线弹窗":
                    类别 = "断线弹窗"
                elif 页面 == "未知" and any("主页按钮被遮罩压暗" in str(项) for 项 in (getattr(结果, "依据", ()) or ())):
                    类别 = "主页遮罩"
                    说明 += "；主页按钮被遮罩压暗"
                elif 页面 == "战斗结算" and 可信度 >= 0.90:
                    # rc285：已经打完、停在结算页；启动流程会双帧确认后安全点「回营」，不用空等 10 分钟
                    类别 = "战斗结算"
                elif 页面 == "主世界战斗模式选择" and 世界 == "主世界" and 可信度 >= 0.90:
                    类别 = 页面      # rc349：启动流程能从这页接着跑；它自己不会关，不认就永远等下去（12/22 20:12）
                elif 页面 not in ("战斗中", "搜索对手中", "战斗结算", "系统维护") and 找关窗钮.找红叉(图像):
                    # rc347：停在军队页这类有红叉的窗口，启动流程会自己关掉
                    类别 = "有红叉的窗口"
                    说明 += "；开着一个有红叉的窗口"
                elif 页面 == "搜索对手中":
                    self._云层看了 = getattr(self, "_云层看了", 0) + 1
                    if self._云层看了 >= self.云层看几次就切:
                        self._云层看了 = 0
                        包名 = str(getattr(设置, "部落冲突包名", "") or "")
                        设备.设置目标包名(包名)
                        切了, 原因 = 设备.重置游戏触控状态(包名)
                        说明 += f"；云层停了 {self.云层看几次就切 * 2} 分钟，{'切出去再切回来了' if 切了 else 原因}"
                    return False, 说明
                elif self._画面没人动(图像, 页面):
                    self._复核旧图 = None
                    if self._又停在同一处(图像) and self._卡死重开(设备, "重新启动过一次，又停在同一个画面", 图像):
                        return False, "模拟器关掉重开了，等它开好再看"
                    return True, f"{说明}；画面 {self.没动几次就启动 * 2} 分钟没动过，没人在用"
                else:
                    return False, 说明
                if 首帧类别 and 类别 != 首帧类别:
                    return False, f"{说明}（前后帧不一致：{首帧类别}→{类别}）"
                首帧类别 = 类别
            return True, 说明
        except Exception as 异常:
            记录当前异常()
            self._复核截不到 = getattr(self, "_复核截不到", 0) + 1
            from 工具包 import 模拟器重开

            # 停机后每 2 分钟看一次，连着两次都截不到、模拟器又还开着：它自己卡死了，等多久都不会好
            if self._复核截不到 >= 2 and 模拟器重开.开了多久秒(getattr(设备, "adb路径", "")) is not None:
                self._复核截不到 = 0
                if self._强行重开模拟器(设备, "停机后一直截不到画面", time.monotonic()):
                    return False, "模拟器卡死，已经关掉重开，等它开好再看"
            return False, f"截图/识别失败：{异常}"
        finally:
            try:
                报告 = getattr(设备, "_截图测速报告", None)
                if 报告 is not None and getattr(设备, "_截图测速已完成", False):
                    self._自动重启复核测速报告 = 报告
                    self._自动重启复核测速序列号 = str(设置.ADB设备序列号)
            except Exception:
                记录当前异常()
            try:
                屏幕.安全清理()
            except Exception:
                记录当前异常()

    def _画面没人动(self, 图像, 页面: str) -> bool:
        """停机后卡在认不出的页面：隔 2 分钟看一次，连着几次一模一样就不是有人在玩，也不是在打仗。"""
        import cv2
        import numpy as np

        小 = cv2.resize(图像, (40, 30), interpolation=cv2.INTER_AREA).astype(np.int16)
        旧, 次 = getattr(self, "_复核旧图", None) or (None, 0)
        没动 = 页面 not in ("战斗中", "搜索对手中", "系统维护") and 旧 is not None and float(np.abs(小 - 旧).mean()) < 2.0
        self._复核旧图 = (小, 次 + 1 if 没动 else 0)
        return self._复核旧图[1] >= self.没动几次就启动

    @staticmethod
    def _一样的画面(旧, 图像, 几秒内: float) -> tuple[bool, tuple]:
        import cv2
        import numpy as np

        小, 现在 = cv2.resize(图像, (40, 30), interpolation=cv2.INTER_AREA).astype(np.int16), time.monotonic()
        return 旧 is not None and 现在 - 旧[1] < 几秒内 and float(np.abs(小 - 旧[0]).mean()) < 2.0, (小, 现在)

    def _又停在同一处(self, 图像) -> bool:
        """没人动才重新启动，跑一下又停在一模一样的画面：再启动几次都一样，要换个办法（12/26 这样空转了 77 分钟）。"""
        一样, self._没人动时的图 = self._一样的画面(getattr(self, "_没人动时的图", None), 图像, 3600.0)
        return 一样

    def _卡死重开(self, 设备, 怎么了: str, 图像=None, 上下文=None) -> bool:
        """重开模拟器（只有这台 Mac 上的 BlueStacks 能）。给了 ``图像`` 的：三小时内为同一个画面重开过就不再开，

        要更新、要登录的，重开几次都是那一页。
        """
        from 工具包 import 模拟器重开

        if 模拟器重开.开了多久秒(getattr(设备, "adb路径", "")) is None:
            return False
        图 = None
        if 图像 is not None:
            一样, 图 = self._一样的画面(getattr(self, "_重开时的图", None), 图像, 3 * 3600.0)
            if 一样:
                return False
        if not self._强行重开模拟器(设备, 怎么了, time.monotonic(), 上下文):
            return False
        self._重开时的图 = 图 or getattr(self, "_重开时的图", None)
        return True

    人工停止原因 = frozenset({"控制台关闭", "手动终止", "界面停止按钮", "未启动"})

    # 心跳超时由监控中心在停止前留证；人工停止和任务自然完成不留证。
    _不留证停止原因 = frozenset({"任务自然完成", "无心跳"})

    def _异常退出留证(self, 上下文) -> None:
        try:
            原因 = str(self.停止原因 or "")
            if 原因 in self.人工停止原因 or 原因 in self._不留证停止原因:
                return
            self.保存异常现场("异常退出", 原因)
        except Exception:
            记录当前异常()

    def _还在动(self) -> bool:
        """60 秒没写日志不等于卡死：40 秒内截过图，或者任务线程的步子还在走，就是电脑慢。

        rc347 只看截图；12/22 20:10 负载 35，认一张图 50 秒，差 9 秒认完被停掉。
        """
        时刻 = getattr(getattr(self, "op", None), "_原始截图缓存时间", 0.0)
        现在 = time.monotonic()
        截过 = isinstance(时刻, (int, float)) and 0 < 时刻 and 现在 - 时刻 <= 40.0
        return 截过 or 现在 - getattr(self, "_步子", ((), float("-inf")))[1] <= 40.0

    def _看步子(self) -> None:
        """每秒记一次任务线程正跑到哪一行；跟上次不一样就是还在走。"""
        帧 = sys._current_frames().get(getattr(getattr(self, "主线程", None), "ident", None))
        走到 = []
        while 帧 is not None:
            走到.append((id(帧.f_code), 帧.f_lasti))
            帧 = 帧.f_back
        旧 = getattr(self, "_步子", None)
        if 旧 is None or 旧[0] != 走到:
            self._步子 = (走到, time.monotonic() if 旧 is not None and 走到 else float("-inf"))

    def 检查超时(self) -> tuple[bool, str]:
        """检查是否超时，返回 (是否超时, 原因)。未超时返回 (False, '')"""

        self._看步子()
        最后日志 = self.数据库.读取最后日志()
        # 无历史日志的情况
        if not 最后日志:
            return (False, "无历史日志记录")  # 无日志视为第一次启动,不是超时的异常状态

        # 主动停止不视为超时
        if self.停止事件.is_set():

            return (False, "线程已主动停止,不是异常状态")
        if hasattr(self, "继续事件") and not self.继续事件.is_set():
            return (False, "机器人已暂停，不计算任务心跳超时")

        当前时间 = time.time()
        最后活动时间 = 最后日志.记录时间
        有效截止时间 = 最后日志.下次超时
        状态内容 = 最后日志.日志内容
        心跳续期 = getattr(self, "_最近心跳续期", None)
        if 心跳续期 is not None:
            try:
                续期时间, 续期截止时间, 续期说明 = 心跳续期
                if float(续期截止时间) > float(有效截止时间):
                    最后活动时间 = max(float(最后活动时间), float(续期时间))
                    有效截止时间 = float(续期截止时间)
                    if 续期说明:
                        状态内容 = f"{最后日志.日志内容}；最近保活：{续期说明}"
            except (TypeError, ValueError):
                pass
        宽限截止时间 = 有效截止时间 + self.心跳超时宽限秒数
        if 宽限截止时间 < 当前时间 <= 最后活动时间 + self.还在截图最多宽限秒 and self._还在动():
            return (False, "没写日志但还在动，电脑慢，再等等")
        if 当前时间 > 宽限截止时间:
            实际间隔 = round(当前时间 - 最后活动时间)
            超时阈值 = round(有效截止时间 - 最后活动时间)

            原因 = (
                f"数据库最后日志记录已超时（内容：[{状态内容}]），"
                f"实际间隔 {实际间隔} 秒超过阈值 {超时阈值} 秒（含{self.心跳超时宽限秒数}秒宽限）"
            )

            return True, 原因

        return (False, "")
