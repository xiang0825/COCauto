"""游戏控制服务：界面和快捷键共用的启停入口。

控制台只控制一个游戏（一个模拟器里的一个 CoC），类似 MAA 的单实例
模式：一份连接设置、一份任务计划、一组开始/暂停/停止按钮。
旧版本存过多份配置的数据库，打开时由数据库层一次性迁移成单账号。
"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import threading
import time
from dataclasses import dataclass

from 数据库 import 今日统计
from 数据库.任务数据库 import 任务数据库, 玩家设置
from 应用.任务计划 import 已启用任务名称

状态运行中 = "运行中"
状态暂停中 = "暂停中"
状态已停止 = "已停止"
状态停止中 = "停止中"


class 日志清理中错误(RuntimeError):
    """停止后的日志导出/清空正在进行，暂不允许启动新会话。"""


@dataclass(frozen=True)
class 日志清理结果:
    """停止后清空日志的结果。只有 ``已清空`` 时界面才能清空日志显示。

    状态：已清空 / 失败（导出或归档出错，数据库日志保留）/ 跳过（有机器人在运行或
    清理期间被重新启动）/ 线程未退出（任务线程超时仍存活，线程退出后再清）。
    """

    状态: str
    条数: int = 0
    截止: float = 0.0
    原因: str = ""

    @property
    def 成功(self) -> bool:
        return self.状态 == "已清空"


@dataclass(frozen=True)
class 运行快照:
    """界面一次刷新所需的只读状态，避免界面直接访问线程对象。"""

    状态: str
    停止原因: str
    设备序列号: str
    设备已确认: bool
    已选任务: tuple[str, ...]
    最近日志: str
    最近日志时间: float | None = None
    已运行秒: float | None = None

    @property
    def 设备描述(self) -> str:
        if self.设备序列号 and self.设备已确认:
            return f"已确认 · {self.设备序列号}"
        if self.设备序列号:
            return f"未确认 · {self.设备序列号}"
        return "未配置"


@dataclass(frozen=True)
class 今日概况:
    今日: 今日统计.今日数据
    竞赛: dict

    @property
    def 竞赛积分(self) -> tuple[int, int] | None:
        积分 = self.竞赛.get("个人积分")
        if isinstance(积分, (list, tuple)) and len(积分) == 2:
            try:
                return int(积分[0]), int(积分[1])
            except (TypeError, ValueError):
                return None
        return None


class 应用控制器:
    """包装 ``机器人监控中心``，只暴露一个游戏实例。所有方法可在界面线程调用。"""

    def __init__(self, 监控中心, 数据库: 任务数据库 | None = None):
        self.监控中心 = 监控中心
        self.数据库 = 数据库 or getattr(监控中心, "数据库", None) or 任务数据库()
        self._设置缓存: tuple[float, 玩家设置] | None = None
        self._开始时间: float | None = None
        self._概况缓存: tuple[float, 今日概况] | None = None
        self._上次状态 = 状态已停止
        self._日志清理中 = False
        # 启动与“停止后清空日志”的同步：清理的最后检查+导出+删除在锁内完成，
        # 启动也要拿这把锁；启动代数变化说明清理等待期间又开始了，清理放弃。
        self._清理锁 = threading.Lock()
        self._启动代数 = 0
        self._清理代数 = 0
        self._待清理 = False

    # ---------------------------------------------------------- 初始化
    def 准备(self) -> None:
        """第一次运行时写入默认设置，并创建任务引擎。"""
        if not self.数据库.已有设置():
            self.数据库.保存设置(玩家设置())
        if getattr(self.监控中心, "机器人", None) is None:
            self.监控中心.创建机器人()

    @property
    def _实例(self):
        return getattr(self.监控中心, "机器人", None)

    # ---------------------------------------------------------- 设置
    def 获取设置(self) -> 玩家设置:
        return self.数据库.获取设置()

    # 连接字段只由设备服务和引擎（自动绑定模拟器）直接写库；界面手里的设置对象
    # 可能是很久以前载入的，保存任务参数时不能把较新的连接信息改回去。
    连接字段 = (
        "ADB路径",
        "ADB自动检测路径",
        "ADB设备序列号",
        "ADB已确认模拟器",
        "ADB允许实体设备",
    )

    def 保存任务设置(self, 设置: 玩家设置) -> None:
        """界面保存任务参数用：连接字段沿用库里的最新值，其余按传入对象保存。"""
        if isinstance(self.数据库, 任务数据库):
            设置.__post_init__()
            self.数据库.保存设置(设置, 仅字段=vars(设置).keys() - set(self.连接字段))
            self.设置已变更()
            return
        库中 = self.数据库.获取设置()
        if 库中 is not None:
            for 字段 in self.连接字段:
                if hasattr(库中, 字段):
                    setattr(设置, 字段, getattr(库中, 字段))
        self.保存设置(设置)

    def 保存设置(self, 设置: 玩家设置) -> None:
        post = getattr(设置, "__post_init__", None)
        if callable(post):
            post()
        self.数据库.保存设置(设置)
        self._设置缓存 = None

    def 设置已变更(self) -> None:
        """其它服务直接写了数据库（例如连接页保存设备）后调用，刷新快照。"""
        self._设置缓存 = None

    def _缓存设置(self, 最长秒: float = 3.0) -> 玩家设置:
        现在 = time.monotonic()
        版本 = getattr(self.数据库, "设置版本", None)
        if self._设置缓存 and getattr(self, "_缓存版本", None) == 版本 and 现在 - self._设置缓存[0] < 最长秒:
            return self._设置缓存[1]
        设置 = self.数据库.获取设置()
        self._缓存版本 = 版本
        self._设置缓存 = (现在, 设置)
        return 设置

    # ---------------------------------------------------------- 运行控制
    @property
    def 状态(self) -> str:
        实例 = self._实例
        return str(getattr(实例, "当前状态", 状态已停止)) if 实例 else 状态已停止

    def 启动(self) -> None:
        if self._实例 is None:
            raise RuntimeError("控制台尚未初始化完成")
        if self.状态 == 状态停止中 or (
            self.状态 == 状态已停止 and self._任务线程存活()
        ):
            raise RuntimeError("任务正在停止中（等待上一轮线程退出），请稍后再开始；若长时间（超过约1分钟）仍显示“停止中”，说明上一轮卡在设备调用里，请重启本程序")
        if not self._清理锁.acquire(blocking=False):
            raise 日志清理中错误("正在导出并清空上次的运行日志，请几秒后再开始")
        try:
            self._启动代数 += 1
            self._待清理 = False
            self.监控中心.启动机器人()
            self._开始时间 = time.time()
        finally:
            self._清理锁.release()

    def 暂停(self) -> None:
        if self._实例 is not None:
            self._实例.暂停()

    # ---------------------------------------------------------- 玩家数据识别
    @property
    def 识别中(self) -> bool:
        return getattr(self._实例, "识别中", False) is True

    def 识别玩家数据(self) -> str:
        """“开始识别”按钮：停着就单独读一次；正在打就等这场打完读。返回给用户看的一句话。"""
        实例 = self._实例
        if 实例 is None:
            return "控制台还没准备好，请稍等"
        if self.识别中:
            return "已经在识别了，请稍等"
        if self.状态 == 状态运行中:
            if 实例.打完就识别():
                return "好的，这场打完回到村庄就读（约 30 秒），读完接着打"
            return "现在的任务不在主世界打鱼，请先按“停止”再识别"
        if self.状态 == 状态暂停中:
            return "现在是暂停状态，请先按“停止”或“继续”再识别"
        if self.状态 == 状态停止中 or self._任务线程存活():
            return "上一轮还在停止，请过几秒再按"
        if not self._清理锁.acquire(blocking=False):
            return "正在整理上次的日志，请几秒后再按"
        try:
            self._启动代数 += 1
            self._待清理 = False
            实例.开始识别玩家数据()
            self._开始时间 = time.time()
        except Exception as 异常:
            记录当前异常()
            return f"没法开始：{异常}"
        finally:
            self._清理锁.release()
        return "正在识别，约 1 分钟，期间不要点模拟器"

    @property
    def 自动试打法(self) -> bool:
        return getattr(self._缓存设置(), "自动试打法", False) is True

    def 设自动试打法(self, 开: bool) -> None:
        设置 = self.数据库.获取设置()
        设置.自动试打法 = bool(开)
        self.保存设置(设置)

    @property
    def 示范中(self) -> bool:
        return getattr(self._实例, "示范中", False) is True

    def 记录示范(self) -> str:
        """“记录我手动打”按钮。返回给用户看的一句话。"""
        实例 = self._实例
        if 实例 is None:
            return "控制台还没准备好，请稍等"
        if self.示范中:
            return "已经在记录了，你直接去打就行"
        if self.状态 in (状态运行中, 状态暂停中):
            return "程序正在挂机，请先按“停止”，再来记录"
        if self.状态 == 状态停止中 or self._任务线程存活():
            return "上一轮还在停止，请过几秒再按"
        if not self._清理锁.acquire(blocking=False):
            return "正在整理上次的日志，请几秒后再按"
        try:
            self._启动代数 += 1
            self._待清理 = False
            实例.开始记录示范()
            self._开始时间 = time.time()
        except Exception as 异常:
            记录当前异常()
            return f"没法开始：{异常}"
        finally:
            self._清理锁.release()
        return "开始记录。现在去模拟器里自己打，程序只截图、不点任何东西；打完按“停止记录”"

    def 继续(self) -> None:
        实例 = self._实例
        if 实例 is None:
            return
        if self.状态 in (状态已停止, 状态停止中):
            # 已退出的线程不能“继续”，必须重新走启动护栏。
            self.启动()
            return
        实例.继续()

    def 待重启提示(self):
        策略 = getattr(self.监控中心, "自动重启", None)
        实例 = self._实例
        if 实例 is None or not 策略 or getattr(实例, "_取消重启", False):
            return ""
        return 策略.待重启提示(getattr(实例, "主线程", None))

    def 停止(self, 原因: str = "界面停止按钮") -> threading.Thread | None:
        """在后台线程中停止并等待任务线程退出，界面不会卡住。"""
        实例 = self._实例
        if 实例 is None:
            return None
        # 在新线程排队前撤回意图，阻止同时完成的主页复核启动旧会话。
        实例._取消重启 = True
        策略 = getattr(self.监控中心, "自动重启", None)
        if 策略 is not None:
            策略.记录人工操作()
        线程 = threading.Thread(
            target=实例.停止, args=(原因,), name="停止任务", daemon=True,
        )
        线程.start()
        return 线程

    # ---------------------------------------------------------- 停止后清空日志
    停止后清空等待秒 = 2.0
    等待线程退出秒 = 60.0

    def 检测到停止(self) -> bool:
        """界面每秒调用：从运行/暂停变为已停止的那一次返回 True（之后不重复）。

        停止按钮、任务计划正常结束、异常/无心跳停止都会走到这里；清理正在
        进行时不再触发第二次。
        """
        状态 = self.状态
        上次, self._上次状态 = self._上次状态, 状态
        if 状态 != 状态已停止 or self._日志清理中:
            return False
        刚停止 = 上次 in (状态运行中, 状态暂停中, 状态停止中)
        if 刚停止 and getattr(self._实例, "停止原因", "") in ("玩家数据识别结束", "示范记录结束"):
            return False      # 只是识别了一次：日志留着，别把上次打鱼的备份顶掉
        # 上次因线程超时未退出而没清：线程真正退出后再触发一次。
        补清 = self._待清理 and not self._任务线程存活()
        if 刚停止 or 补清:
            self._日志清理中 = True
            self._待清理 = False
            self._清理代数 = self._启动代数
            return True
        return False

    def _任务线程存活(self) -> bool:
        主线程 = getattr(self._实例, "主线程", None)
        try:
            return bool(主线程 is not None and 主线程.is_alive())
        except Exception:
            记录当前异常()
            return False

    def _记录控制器日志(self, 文本: str) -> None:
        print(f"[控制器] {文本}")
        try:
            self.数据库.记录日志(文本, time.time() + 60)
        except Exception:
            记录当前异常()

    def 记到日志(self, 文本: str) -> None:
        self._记录控制器日志(文本)

    def _有机器人在运行(self) -> bool:
        机器人 = self._实例
        return 机器人 is not None and str(getattr(机器人, "当前状态", 状态已停止)) != 状态已停止

    def 停止后清空日志(self, 睡眠=time.sleep) -> 日志清理结果:
        """后台线程执行：确认任务线程已退出后导出备份（只留上一份）并清空任务日志。

        - “已停止”只表示停止事件已置位，线程可能还在收尾：必须 join 并核验
          ``is_alive() == False`` 才清；超时仍存活就不清、写日志，线程退出后由
          ``检测到停止`` 补一次。
        - 最后的运行检查、导出和删除都在清理锁内；期间点“开始”会被拒绝，
          等待期间已经重新开始（启动代数变化）则放弃本次清理。
        - 只动 任务日志 表（导出前先归档统计行），运行时状态等其它表不碰。
        """
        try:
            主线程 = getattr(self._实例, "主线程", None)
            if 主线程 is not None and 主线程 is not threading.current_thread():
                try:
                    主线程.join(timeout=self.等待线程退出秒)
                except RuntimeError:
                    pass
            if self._任务线程存活():
                self._待清理 = True
                原因 = f"任务线程 {int(self.等待线程退出秒)} 秒内未退出，暂不清空日志，线程退出后再清"
                self._记录控制器日志(原因)
                return 日志清理结果("线程未退出", 原因=原因)
            # 留一点时间给停止前最后几条日志落库、异常留证读取日志摘要。
            睡眠(self.停止后清空等待秒)
            with self._清理锁:
                if self._启动代数 != self._清理代数:
                    return 日志清理结果("跳过", 原因="清理等待期间已重新开始")
                if self._有机器人在运行() or self._任务线程存活():
                    print("[控制器] 有任务仍在运行，本次不清空日志")
                    return 日志清理结果("跳过", 原因="有任务仍在运行")
                from 数据库.日志轮转 import 停止后导出并清空

                截止 = time.time()
                条数 = 停止后导出并清空(getattr(self.数据库, "文件路径", 任务数据库.默认数据库路径()))
                if 条数 is None:
                    return 日志清理结果("失败", 截止=截止, 原因="导出/归档失败，日志已保留")
                return 日志清理结果("已清空", 条数=int(条数), 截止=截止)
        finally:
            self._日志清理中 = False

    def 开始或继续(self) -> bool:
        """F1：只启动已停止的任务，或恢复已暂停的任务。"""
        if self._实例 is None:
            return False
        if self.状态 == 状态暂停中:
            self.继续()
            return True
        if self.状态 == 状态已停止:
            self.启动()
            return True
        return False

    def 仅暂停(self) -> bool:
        """F2：只暂停正在运行的任务，不会误启动。"""
        if self.状态 != 状态运行中:
            return False
        self.暂停()
        return True

    # ---------------------------------------------------------- 快照
    def 快照(self) -> 运行快照:
        实例 = self._实例
        try:
            设置 = self._缓存设置()
        except Exception:
            记录当前异常()
            设置 = 玩家设置()
        try:
            日志 = self.数据库.读取最后日志()
        except Exception:
            记录当前异常()
            日志 = None
        return 运行快照(
            状态=self.状态,
            停止原因=str(getattr(实例, "停止原因", "") or ""),
            设备序列号=str(getattr(设置, "ADB设备序列号", "") or "").strip(),
            设备已确认=bool(
                getattr(设置, "ADB已确认模拟器", False)
                or getattr(设置, "ADB允许实体设备", False)
            ),
            已选任务=tuple(已启用任务名称(设置)),
            最近日志=(str(日志.日志内容)[:200] if 日志 else ""),
            最近日志时间=(float(日志.记录时间) if 日志 else None),
            已运行秒=(
                time.time() - self._开始时间
                if self._开始时间 is not None and self.状态 != 状态已停止 else None
            ),
        )

    def 今日概况(self, 最长秒: float = 5.0) -> "今日概况":
        """今日战斗/收益与部落竞赛进度；界面每秒调用，内部最多每 5 秒查一次库。"""
        现在 = time.monotonic()
        if self._概况缓存 and 现在 - self._概况缓存[0] < 最长秒:
            return self._概况缓存[1]
        概况 = 今日概况(
            今日=今日统计.读取今日(self.数据库),
            竞赛=今日统计.读取部落竞赛(self.数据库),
        )
        self._概况缓存 = (现在, 概况)
        return 概况

    def 关闭(self) -> None:
        try:
            self.监控中心.关闭()
        except Exception:
            self.监控中心.运行标志 = False
