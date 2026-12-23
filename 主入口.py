from 工具包.异常记录 import 记录当前异常
import argparse
import os
import sys
import threading
import queue
import time
from dataclasses import replace
from time import sleep


def _配置稳定的控制台输出():
    """让 Windows 控制台不会因中文日志导致机器人线程崩溃。

    MuMu/CoC 的任务线程会把中文状态打印到 stdout。某些启动方式（尤其
    双击 EXE、旧版 cmd 或被重定向到文件时）会把 stdout 标成 cp1252，
    这时普通 print 会抛出 UnicodeEncodeError，连带结束任务线程。这里
    只调整 Python 文本流的编码和容错，不改变 ADB 或游戏操作。
    """
    for 流 in (getattr(sys, "stdout", None), getattr(sys, "stderr", None)):
        if 流 is None or not hasattr(流, "reconfigure"):
            continue
        try:
            流.reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            # 无控制台/已关闭的重定向流不应阻止程序启动。
            pass


_配置稳定的控制台输出()

from 数据库.任务数据库 import 任务数据库, 玩家设置
from 线程.自动化机器人 import 自动化机器人


class 自动重启策略:
    """非人工停止后的自动重启节流：冷却、连续失败计数、放弃。

    纯状态机，不做 I/O，方便单测；监控中心负责截图复核和真正启动。
    监控线程、复核线程和界面线程都会调用，所有状态读写都在锁内。
    """

    冷却秒 = 600.0
    首次冷却秒 = 60.0
    第二次冷却秒 = 300.0
    同因统计窗口秒 = 1800.0
    自动重启限额窗口秒 = 3600.0
    每小时最多自动重启 = 6
    # rc347：复核只截图、不点东西，没确认主页就 2 分钟后再看一次，也不算失败。
    # 以前隔 10 分钟才看，三次没确认就永远不再重启（12/15～12/21 有四次白停 2～6 小时）。
    未确认冷却秒 = 120.0
    # 连着重启了又停：歇半小时再试一次，不再一直停着等人。
    放弃后歇秒 = 1800.0
    # 自动重启后稳定运行满这么久才清零失败计数；必须大于冷却秒，
    # 否则“每 10 分钟停一次”会被当成稳定而无限重启。
    稳定清零秒 = 3600.0
    最大连续失败 = 3
    人工或终止原因 = frozenset({"", "未启动", "控制台关闭", "手动终止", "界面停止按钮", "任务自然完成", "玩家数据识别结束", "示范记录结束"})

    def __init__(self, 时钟=time.monotonic):
        self._时钟 = 时钟
        self._状态: dict | None = None
        self._锁 = threading.RLock()
        self._同因停机历史: list[tuple[float, str]] = []
        self._自动重启历史: list[float] = []

    def _取(self) -> dict:
        if self._状态 is None:
            self._状态 = {
                "停止线程": None, "停止时间": 0.0, "上次重启": None,
                "上次尝试": None, "连续失败": 0, "已放弃": False, "复核中": False,
                "本次冷却秒": self.首次冷却秒, "暂停中止": False, "放弃原因": "",
                "放弃时刻": 0.0, "未确认次数": 0,
            }
        return self._状态

    @classmethod
    def 原因可自动重启(cls, 原因: str) -> bool:
        原因 = str(原因 or "").strip()
        if 原因 in cls.人工或终止原因:
            return False
        # 内存保护：重启只会再次压垮主机，必须人工处理。
        return "内存" not in 原因

    @staticmethod
    def _同因类别(原因: str) -> str:
        文本 = str(原因 or "").strip()
        for 前缀 in ("图像获取失败", "初始化失败"):
            if 文本.startswith(前缀 + "：") or 文本.startswith(前缀 + ":"):
                return 前缀
        return 文本

    def 记录人工操作(self) -> None:
        """人工开始/停止后清零：人工永远优先，失败计数从头算。"""
        with self._锁:
            self._状态 = None
            self._同因停机历史.clear()

    def 判定(self, 线程标识, 原因: str, 已暂停: bool) -> str:
        """返回 'ignore' | 'wait' | 'give_up' | 'check'。

        线程标识：已停止的主线程对象 id，用来区分“同一次停止”和“新的停止”。
        """
        with self._锁:
            return self._判定(线程标识, 原因, 已暂停)

    def _判定(self, 线程标识, 原因: str, 已暂停: bool) -> str:
        状态 = self._取()
        现在 = self._时钟()
        if not self.原因可自动重启(原因):
            if 原因 not in ("", "未启动"):
                self.记录人工操作()
            return "ignore"
        if 状态["停止线程"] != 线程标识:
            # 新的一次停止。重启后不到稳定清零时间又停了，算这次重启失败。
            状态["停止线程"] = 线程标识
            状态["原因"] = 原因
            状态["停止时间"] = 现在
            状态["未确认次数"] = 0
            状态["上次尝试"] = None
            状态["暂停中止"] = False
            self._同因停机历史 = [
                (时刻, 旧原因) for 时刻, 旧原因 in self._同因停机历史
                if 0 <= 现在 - 时刻 < self.同因统计窗口秒
            ]
            同因 = self._同因类别(原因)
            同因次数 = 1 + sum(旧原因 == 同因 for _, 旧原因 in self._同因停机历史)
            self._同因停机历史.append((现在, 同因))
            状态["本次冷却秒"] = (
                self.首次冷却秒 if 同因次数 == 1 else
                self.第二次冷却秒 if 同因次数 == 2 else self.冷却秒
            )
            if 状态["上次重启"] is not None and 现在 - 状态["上次重启"] < self.稳定清零秒:
                状态["连续失败"] += 1
            elif 状态["上次重启"] is not None:
                状态["连续失败"] = 0
            状态["上次重启"] = None
        if 已暂停:
            状态["暂停中止"] = True
            return "ignore"
        if 状态.get("暂停中止", False) or 状态["复核中"]:
            return "ignore"
        if 状态["已放弃"]:
            if 现在 - 状态.get("放弃时刻", 现在) < self.放弃后歇秒:
                return "ignore"
            状态["已放弃"], 状态["放弃原因"] = False, ""
            状态["连续失败"] = min(状态["连续失败"], self.最大连续失败 - 1)      # 只再给一次机会，又停就再歇
            状态["上次尝试"], 状态["停止时间"], 状态["本次冷却秒"] = None, 现在, 0.0
        self._自动重启历史 = [时刻 for 时刻 in self._自动重启历史 if 0 <= 现在 - 时刻 < self.自动重启限额窗口秒]
        if len(self._自动重启历史) >= self.每小时最多自动重启:
            状态["已放弃"], 状态["放弃时刻"] = True, 现在
            状态["放弃原因"] = "每小时限额"
            return "give_up"
        if 状态["连续失败"] >= self.最大连续失败:
            状态["已放弃"], 状态["放弃时刻"] = True, 现在
            状态["放弃原因"] = "连续失败"
            return "give_up"
        起点 = 状态["上次尝试"] if 状态["上次尝试"] is not None else 状态["停止时间"]
        if 现在 - 起点 < self._等待秒(状态):
            return "wait"
        状态["复核中"] = True
        状态["上次尝试"] = 现在
        return "check"

    def _等待秒(self, 状态: dict) -> float:
        if 状态.get("上次尝试") is not None:
            return self.未确认冷却秒
        return 状态.get("本次冷却秒", self.首次冷却秒)

    def 复核结果(self, 已重启: bool, 人工介入: bool = False, 启动失败: bool = False) -> None:
        """复核线程结束时调用。人工介入、画面没确认都不计失败；点了启动却起不来才算。"""
        with self._锁:
            状态 = self._状态
            if 已重启:
                self._自动重启历史.append(self._时钟())
            if 状态 is None:
                # 复核期间人工操作已清空状态：这次复核作废，不重建、不计数。
                return
            状态["复核中"] = False
            if 人工介入:
                return
            if 已重启:
                状态["上次重启"] = self._时钟()
            elif 启动失败:
                状态["连续失败"] += 1
            else:
                状态["未确认次数"] = 状态.get("未确认次数", 0) + 1

    def 待重启提示(self, 线程):
        with self._锁:
            状态 = self._状态
            if not 状态 or 状态["停止线程"] != id(线程) or 状态["已放弃"]:
                return ""
            if 状态["复核中"]:
                return "正在复核"
            起点 = 状态["上次尝试"] if 状态["上次尝试"] is not None else 状态["停止时间"]
            return f"{max(0, int(起点 + self._等待秒(状态) - self._时钟()))} 秒后复核"

    def 未确认次数(self) -> int:
        with self._锁:
            return int(self._状态.get("未确认次数", 0)) if self._状态 else 0

    def 连续失败(self) -> int:
        with self._锁:
            状态 = self._状态
            return int(状态["连续失败"]) if 状态 else 0

    def 放弃原因(self) -> str:
        with self._锁:
            return str(self._状态.get("放弃原因", "")) if self._状态 else ""


# ==== 监控中心 ====
class 机器人监控中心:
    """管理唯一的任务引擎（一个模拟器里的一个游戏）：心跳、自动重启、关闭。"""

    # 关窗时等待主线程退出的总时长上限（秒）。
    关闭等待主线程秒 = 5.0

    def __init__(self, 日志队列=None, *, 数据库=None):
        self.机器人: 自动化机器人 | None = None
        # UI 停顿或窗口缩放时，日志不能无限堆积到内存；数据库仍保留
        # 日志历史，队列只承担实时显示职责。
        self.日志队列 = 日志队列 or queue.Queue(maxsize=2000)
        # 监控消息只是短暂的内部通知，设置上限避免异常线程持续产生日志时
        # 把消息无限堆进内存；详细历史仍由数据库保存。
        self.全局消息队列 = queue.Queue(maxsize=500)
        self.数据库 = 数据库 if 数据库 is not None else 任务数据库()
        self.运行标志 = True  # 用于控制监控线程退出的标志
        self.自动重启 = 自动重启策略()

        # 启动监控线程，监控任务引擎的心跳
        self.监控线程 = threading.Thread(
            target=self._监控循环,
            name="机器人监控线程",
            daemon=True
        )
        self.监控线程.start()

    def 创建机器人(self, 初始设置: 玩家设置 = None) -> 自动化机器人:
        """创建任务引擎（只有一个；已创建时直接返回）。"""
        if 初始设置 is not None:
            # 兼容传入完整对象的调用者。仅本次会话使用差异，不能将临时策略写回。
            基线 = getattr(初始设置, "_原始字段", None)
            if 基线 is None:
                基线 = vars(self.数据库.获取设置())
            self.数据库.设置临时覆盖({
                名: 值 for 名, 值 in vars(初始设置).items()
                if 名 in 基线 and 值 != 基线[名]
            })
        if self.机器人 is None:
            self.机器人 = 自动化机器人(self.全局消息队列, self.数据库, self.日志队列)
        return self.机器人

    def 创建并启动机器人(self, 初始设置: 玩家设置 = None):
        """创建任务引擎并启动"""
        self.创建机器人(初始设置)
        self.启动机器人()

    def 启动机器人(self):
        if self.机器人 is None:
            raise ValueError("任务引擎尚未创建")
        self.机器人.启动()
        # 人工启动（界面/F1）把自动重启的失败计数清零。
        策略 = getattr(self, "自动重启", None)
        if 策略 is not None:
            策略.记录人工操作()

    def 关闭(self):
        """关闭监控中心，确保桌面程序退出时不留下后台进程。"""
        self.运行标志 = False
        机器人 = self.机器人
        if 机器人 is not None:
            try:
                机器人.停止("控制台关闭", 等待=False)
            except Exception:
                pass
            # 先等主线程收尾（写完最后几条日志），调用方随后才轮转/清空日志。
            主线程 = getattr(机器人, "主线程", None)
            if 主线程 is not None and 主线程 is not threading.current_thread():
                try:
                    if 主线程.is_alive():
                        主线程.join(timeout=self.关闭等待主线程秒)
                except Exception:
                    pass
        if hasattr(self, "监控线程") and self.监控线程.is_alive():
            # 监控循环最多每秒检查一次；短等待即可释放数据库和互斥锁。
            self.监控线程.join(timeout=2)

    def _监控循环(self):
        """持续监控任务引擎的状态"""
        while self.运行标志:
            try:
                线程 = self.机器人
                self._睡醒了就等等(线程)
                if 线程 is not None:
                    超时状态, 原因 = 线程.检查超时()
                    if 超时状态:
                        self._加入全局消息队列("机器人 " + 原因)
                        留证 = getattr(线程, "保存异常现场", None)
                        if callable(留证):
                            留证("心跳超时", 原因)
                        线程.停止("无心跳")
                        # 无心跳时画面可能正处于战斗、结算或 ADB 断连的中间态。
                        # 这里绝不把任意应用拉到前台，也不立即重建线程；只有
                        # 冷却后只读确认回到主世界主页，才由自动重启策略重启。
                        self._加入全局消息队列(
                            "机器人已安全停止；不切换、重启或关闭任何 Android 应用，"
                            "确认回到主世界主页后才会自动重启。"
                        )

                    try:
                        self._检查自动重启(线程)
                    except Exception as 异常:
                        print(f"[监控中心] 自动重启检查失败：{异常}")
                self._每日备份()
                self._处理消息()
            except Exception as 异常:
                # 12/23：读库出一次错，这个看门的线程就没了，之后心跳停了也没人管。
                记录当前异常()
                print(f"[监控中心] 这一轮检查出错，下一秒再看：{异常}")
            time.sleep(1)

    睡醒后等几秒 = 180.0

    def _睡醒了就等等(self, 机器人) -> None:
        """这里每秒看一次；隔了半分钟以上，是电脑合盖睡着过，时间往回走是被人调过。

        睡着时任务线程也没在跑，一醒来就按「无心跳」停掉，要白等十分钟才会自己重开。
        """
        现在, 上次 = time.time(), getattr(self, "_上次看钟", None)
        self._上次看钟 = 现在
        续期 = getattr(机器人, "续期心跳", None)
        if 上次 is None or -5 <= 现在 - 上次 <= 30 or not callable(续期):
            return
        if 续期(self.睡醒后等几秒, "电脑刚睡醒，或者时间被调过"):
            print(f"[监控中心] 隔了 {现在 - 上次:.0f} 秒才轮到检查，像是电脑睡着过或时间被调过，先等任务自己接上")

    备份检查间隔秒 = 1800.0

    def _每日备份(self) -> None:
        """每半小时看一眼要不要备份数据库（一天一份，留 3 份）。"""
        现在 = time.monotonic()
        if 现在 < getattr(self, "_下次看备份", 0.0):
            return
        self._下次看备份 = 现在 + self.备份检查间隔秒
        路径 = getattr(self.数据库, "文件路径", None)
        if not isinstance(路径, (str, os.PathLike)) or str(路径) == ":memory:":
            return
        from 数据库.自动备份 import 备份一次

        备份一次(路径)

    def _检查自动重启(self, 机器人) -> None:
        if getattr(机器人, "_取消重启", False):
            self.自动重启.记录人工操作()
            return
        停止事件 = getattr(机器人, "停止事件", None)
        if 停止事件 is None or not 停止事件.is_set() or not self.运行标志:
            return
        主线程 = getattr(机器人, "主线程", None)
        if 主线程 is None or 主线程.is_alive():
            return
        try:
            允许 = bool(getattr(self.数据库.获取设置(), "非人工停止后自动重启", True))
        except Exception:
            记录当前异常()
            允许 = False
        if not 允许:
            self.自动重启.记录人工操作()
            return
        继续事件 = getattr(机器人, "继续事件", None)
        已暂停 = (继续事件 is not None and not 继续事件.is_set()) or bool(
            getattr(机器人, "_人工中止自动恢复", False)
        )
        原因 = str(getattr(机器人, "停止原因", "") or "")
        动作 = self.自动重启.判定(id(主线程), 原因, 已暂停)
        if 动作 == "give_up":
            if self.自动重启.放弃原因() == "每小时限额":
                文本 = (f"过去一小时已自动重启 {self.自动重启.每小时最多自动重启} 次，"
                      f"先歇 30 分钟再试；最后停止原因：{原因}")
            else:
                文本 = (f"自动重启后很快又停，已经连着 {self.自动重启.最大连续失败} 次，"
                      f"先歇 30 分钟再试；最后停止原因：{原因}")
            self._记录机器人日志(机器人, 文本)
        elif 动作 == "check":
            threading.Thread(
                target=self._复核并自动重启, args=(机器人, 原因, 主线程),
                name="自动重启复核", daemon=True,
            ).start()

    def _复核并自动重启(self, 机器人, 原因: str, 原线程) -> None:
        已重启 = False
        人工介入 = False
        启动失败 = False
        try:
            确认, 说明 = 机器人.只读确认主世界主页()
            # 复核期间人工点了开始/停止/暂停：人工优先，放弃这次自动重启。
            继续事件 = getattr(机器人, "继续事件", None)
            人工介入 = (
                getattr(机器人, "主线程", None) is not 原线程
                or str(getattr(机器人, "停止原因", "") or "") != 原因
                or (继续事件 is not None and not 继续事件.is_set())
                or bool(getattr(机器人, "_人工中止自动恢复", False))
                or not self.运行标志
            )
            if 人工介入:
                return
            if not 确认:
                if self.自动重启.未确认次数() % 5 == 0:      # 第一次和之后每 10 分钟写一次，别刷屏
                    self._记录机器人日志(
                        机器人, f"自动重启前先看画面：还不能重启（{说明}），每 2 分钟再看一次")
                return
            with getattr(机器人, "_启停锁", threading.RLock()):
                if (not self.运行标志 or getattr(机器人, "_取消重启", False)
                        or 机器人.主线程 is not 原线程 or not 机器人.停止事件.is_set()
                        or 机器人.停止原因 != 原因
                        or (继续事件 is not None and not 继续事件.is_set())
                        or not getattr(self.数据库.获取设置(), "非人工停止后自动重启", True)):
                    人工介入 = True
                    return
                self._记录机器人日志(机器人, f"非人工停止（{原因}）后已确认可安全重启（{说明}），自动重启任务计划")
                if getattr(机器人, "_取消重启", False):
                    人工介入 = True
                    return
                机器人._复核启动中 = True
                try:
                    机器人.启动()
                finally:
                    机器人._复核启动中 = False
            已重启 = True
        except Exception as 异常:
            启动失败 = True
            self._记录机器人日志(机器人, f"自动重启失败：{异常}")
        finally:
            self.自动重启.复核结果(已重启, 人工介入=人工介入, 启动失败=启动失败)

    @staticmethod
    def _记录机器人日志(机器人, 文本: str) -> None:
        try:
            机器人.记录日志(文本, 300, "警告")
        except Exception:
            print(f"[监控中心] {文本}")

    def _处理消息(self):
        """处理来自任务引擎的消息"""
        while True:
            try:
                消息 = self.全局消息队列.get_nowait()
            except queue.Empty:
                break
            if isinstance(消息, dict) and 消息.get("类型") == "死亡通知":
                self.处理死亡通知(消息.get("原因", ""))
            else:
                print(f"[监控中心消息] {time.ctime()}: {消息}")
            self.全局消息队列.task_done()

    def _加入全局消息队列(self, 消息) -> None:
        """队列满时丢弃最旧通知，保证监控线程不被消息阻塞。"""
        try:
            self.全局消息队列.put_nowait(消息)
        except queue.Full:
            try:
                self.全局消息队列.get_nowait()
                self.全局消息队列.task_done()
            except queue.Empty:
                pass
            try:
                self.全局消息队列.put_nowait(消息)
            except queue.Full:
                pass

    def 处理死亡通知(self, 死亡原因: str):
        """处理任务引擎发起的死亡通知

        注意：任务线程会自己设置停止事件并退出；连接、超时和战斗
        中异常只安全停止，不把 Android 前台切走或自动重启游戏。
        """
        self._加入全局消息队列(f"机器人报告死亡，原因：{死亡原因}")
        from 核心.异常 import 文本命中安全锁

        实例 = getattr(self, "机器人", None)
        if (实例 is not None and getattr(self, "自动重启", None) is not None
                and not getattr(实例, "_取消重启", False)
                and 自动重启策略.原因可自动重启(死亡原因)):
            self._加入全局消息队列("已停止任务。开启自动重启时将先复核主页，可点停止取消重启。")
            return
        if 文本命中安全锁(死亡原因):
            self._加入全局消息队列(
                "机器人因连接、超时或战斗安全锁停止；已禁止自动重启以避免切换游戏页面。"
                "修复连接或确认页面后请从界面手动启动。"
            )
            return
        # 未分类异常也不能自动重建。未知错误时页面、ADB 前台和
        # 游戏状态都没有得到确认；自动重启会把一次异常放大成重复点击、
        # 反复切前台，甚至触发 CoC 的退出/断线流程。保留原实例和现场，
        # 由用户确认模拟器画面后从 UI 手动继续。
        self._加入全局消息队列(
            "机器人因未分类任务异常安全停止；已禁止自动重启，"
            "请确认模拟器页面和 ADB 状态后从界面手动启动。"
        )


def 停止机器人(监控系统, 超时秒: float = 10.0) -> bool:
    """停止并限时等待任务引擎主线程退出；返回是否已退出。"""
    监控系统.运行标志 = False
    机器人实例 = getattr(监控系统, "机器人", None)
    主线程 = getattr(机器人实例, "主线程", None)
    if 主线程 is None or not 主线程.is_alive():
        return True
    try:
        机器人实例.停止("手动终止", 等待=False)
    except TypeError:
        机器人实例.停止("手动终止")
    if 主线程.is_alive():
        主线程.join(timeout=超时秒)
    return not 主线程.is_alive()


def _解析覆盖项(参数列表) -> dict:
    参数字典 = {}
    for 项 in 参数列表 or ():
        if "=" in 项:
            键, 值 = 项.split("=", 1)
            参数字典[键] = 值
        else:
            # 布尔参数
            参数字典[项] = True
    return 参数字典


def _会话补丁(参数字典: dict) -> dict:
    """从旧设置复制后只覆盖命令行明确传入的字段。

    重新构造 dataclass 会让漏掉的开关回到默认值（例如传“刷墙”会意外打开
    “建议建筑”任务），导致任务计划被悄悄改变。
    """
    if not 参数字典:
        return {}
    from 应用.任务计划 import 校验策略值, 服务器选项

    映射 = {"服务器": "服务器", "最小资源": "欲进攻的最小资源", "刷墙": "开启刷墙",
          "边缘比例": "欲进攻资源建筑靠近地图边缘最小比例", "刷墙金币": "刷墙起始金币",
          "刷墙圣水": "刷墙起始圣水", "刷主世界": "是否刷主世界", "刷夜世界": "是否刷夜世界"}
    补丁 = {字段: 参数字典[键] for 键, 字段 in 映射.items() if 键 in 参数字典}
    if "服务器" in 补丁 and 补丁["服务器"] not in 服务器选项:
        raise ValueError("服务器无效")
    if "英雄" in 参数字典:
        if not isinstance(参数字典["英雄"], str):
            raise ValueError("英雄必须是逗号分隔的文字")
        补丁["欲升级的英雄或建筑"] = [项.strip() for 项 in 参数字典["英雄"].split(",") if 项.strip()]
    return 校验策略值(补丁)


def 应用覆盖项(旧设置: 玩家设置, 参数字典: dict) -> 玩家设置:
    新设置 = replace(旧设置, **_会话补丁(参数字典))
    新设置._原始字段 = getattr(旧设置, "_原始字段", vars(旧设置)).copy()
    return 新设置


# ==== 命令行入口 ====
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="不打开界面，直接按已保存的任务计划开始运行")
    parser.add_argument(
        "覆盖项",
        nargs="*",
        help="""可选，临时覆盖已保存的设置，例如：
    服务器=国际服 最小资源=200000 刷墙 英雄=弓箭女皇,亡灵王子
    刷墙/刷主世界/刷夜世界可单独传入开启，传入刷墙=false 可临时关闭""",
    )
    args = parser.parse_args()

    机器人监控系统 = 机器人监控中心()
    机器人监控系统.数据库.设置临时覆盖(_会话补丁(_解析覆盖项(args.覆盖项)))
    机器人监控系统.创建并启动机器人()
    print("已启动机器人")

    # 等待任务线程结束
    try:
        确认次数 = 10  # 连续 10 秒没有活动线程才退出，用于确认没有自动重启

        空闲计数 = 0
        while True:
            主线程 = getattr(机器人监控系统.机器人, "主线程", None)
            if 主线程 is None or not 主线程.is_alive():
                空闲计数 += 1
            else:
                空闲计数 = 0  # 有线程活动，重置计数

            if 空闲计数 >= 确认次数:
                print("任务线程已结束，监控系统退出")
                break

            sleep(1)
    except KeyboardInterrupt:
        print("收到退出信号，停止机器人")
        if 停止机器人(机器人监控系统, 超时秒=10.0):
            print("机器人已安全停止，退出程序")
        else:
            print("机器人主线程等待超时未退出")
