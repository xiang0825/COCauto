"""通过明确指定的 ADB 序列号访问 Android 模拟器。

所有设备命令均使用 ``adb -s <serial>``，不使用桌面鼠标、窗口消息或全局键盘输入。
"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import os
import ctypes
import ipaddress
import logging
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

_原始Popen = subprocess.Popen

from 核心.异常 import ADB异常
from 模块 import 性能计数器 as _性能
from 模块.截图后端 import (
    BACKEND_ADB_PNG,
    BACKEND_ADB_RAW,
    BACKEND_ADB_RAW_GZIP,
    BACKEND_ADB_SHELL_PNG,
    BACKEND_MUMU_IPC,
    后端测速结果,
    截图测速报告,
    默认ADB候选顺序,
    默认后端优先级,
    校验截图帧,
    构造ADB截图命令参数,
    画面像素一致,
    解码Gzip原始截图,
    解码PNG截图,
    解码原始截图,
)

_LOGGER = logging.getLogger(__name__)


class ADB错误(ADB异常, RuntimeError):
    """ADB 连接/截图失败；属于安全锁异常，禁止自动恢复。"""


@dataclass(frozen=True)
class ADB设备信息:
    序列号: str
    状态: str
    描述: str = ""
    已确认模拟器: bool = False

    @property
    def 显示文本(self) -> str:
        return f"{self.序列号}  [{self.状态}]" + (f"  {self.描述}" if self.描述 else "")

    @property
    def 是本机BlueStacks候选端口(self) -> bool:
        """BlueStacks 5/Air 默认监听本机 5555-5585 端口。"""
        序列号 = self.序列号.strip().lower()
        if not 序列号.startswith(("127.0.0.1:", "localhost:")):
            return False
        try:
            端口 = int(序列号.rsplit(":", 1)[1])
        except (ValueError, IndexError):
            return False
        return 5555 <= 端口 <= 5585

    @property
    def 疑似实体设备(self) -> bool:
        if self.已确认模拟器:
            return False
        # Android Emulator、MuMu 某些版本以及部分兼容层会使用
        # ``emulator-<port>`` 作为 serial，但描述可能伪装成手机型号。
        # serial 本身是 ADB 的虚拟设备标识，不能再被后面的 Samsung/SM
        # 型号规则误判为实体手机。
        if re.fullmatch(r"emulator-\d+", self.序列号.strip().lower()):
            return False
        描述 = self.描述.lower().replace("_", "-")
        模拟器标记 = ("ldplayer", "mumu", "bluestacks", "nox", "genymotion", "sdk-gphone", "android-sdk")
        if any(标记 in 描述 for 标记 in 模拟器标记):
            return False
        # MuMu Android 15 的 ADB 设备描述会伪装成手机型号（例如
        # product:a55x model:SM_A5560），但其连接仍是本机 MuMu 的
        # 16384-16499 端口。仅放行这个明确的本机模拟器端口范围，
        # 不放宽普通 USB/网络真机的安全拦截。
        if self.序列号.startswith(("127.0.0.1:", "localhost:")):
            try:
                端口 = int(self.序列号.rsplit(":", 1)[1])
            except (ValueError, IndexError):
                端口 = -1
            if 16384 <= 端口 <= 16499:
                return False
        # USB 传输只可能是实体设备：模拟器全部走 emulator-N 或 host:port 网络连接。
        # 型号不在品牌清单里的手机（如 HONOR ELP-NX9：product:ELP-NX9 model:ELP_NX9
        # device:HNELPX）以前会漏判成“模拟器”，被 rc187 自动绑定后直接控制。
        if re.search(r"(?:^|\s)usb:", 描述):
            return True
        if ":" not in self.序列号.strip():
            # 既不是 emulator-N 也不是 host:port 的 serial 是 USB 硬件序列号。
            return True
        实体标记 = ("samsung", "model:sm-", "model:sm", "pixel", "xiaomi", "redmi", "oneplus",
                    "huawei", "honor", "oppo", "vivo", "motorola", "sony", "realme")
        return any(标记 in 描述 for 标记 in 实体标记)


@dataclass(frozen=True)
class 游戏设备评估:
    设备: "ADB设备信息"
    已安装: bool
    前台: bool
    评分: int


def 解析ADB设备列表(文本: str) -> list[ADB设备信息]:
    设备列表 = []
    for 行 in 文本.splitlines():
        行 = 行.strip()
        if not 行 or 行.startswith("List of devices") or 行.startswith("* daemon"):
            continue
        匹配 = re.match(r"^(\S+)\s+(\S+)(?:\s+(.*))?$", 行)
        if 匹配:
            设备列表.append(ADB设备信息(匹配.group(1), 匹配.group(2), 匹配.group(3) or ""))
    return 设备列表


class ADB设备操作类:
    """一个固定绑定到指定 ADB 序列号的设备适配器。"""

    参考宽度 = 800
    参考高度 = 600
    # CoC 使用独立 ADB server，避免与 MuMu/SDK 的默认 5037 服务互相重启。
    ADB服务器端口 = 5038
    # Android 的系统/电视功能键不能用于 CoC 的画面操作；误发时可能
    # 离开游戏、切换到启动器或打开模拟器的其他应用。底层再次拦截，
    # 防止绕过键盘控制器的调用把这类按键发送出去。
    禁止系统按键码 = frozenset({3, 82, 187, *range(131, 143)})
    # 同一个模拟器的 ADB server/transport 不适合被多个线程同时执行
    # screencap、dumpsys 和 input。使用按设备共享的可重入锁，既兼容
    # UI 连接检测和机器人线程并存，也避免多个 adb.exe 同时抢占通道。
    _设备命令锁容器: dict[tuple[str, str], threading.RLock] = {}
    _设备命令锁容器锁 = threading.Lock()
    # 不同的 ADB 适配器可能绑定同一服务（例如机器人线程和 UI 连接检测）。
    # kill-server/start-server 不是设备级操作，不能让多个适配器并发执行，
    # 否则容易把正在恢复的 transport 再次打断，造成设备反复掉线。
    _ADB服务重置锁 = threading.Lock()
    _全局最近ADB服务重置时间 = 0.0
    # 按 (规范adb路径, 序列号, 设备描述) 缓存本机 5555-5585 端口的 BlueStacks
    # 只读探测结果，避免每次扫描设备重复执行 getprop（单次最长超时 5s）。
    # 仅缓存确定性判定；超时或传输异常不缓存，且设备离线/消失、重置 ADB 服务、
    # 切换设备或显式清缓存时失效，防止同端口复用造成误判。
    _BlueStacks探测缓存: dict[tuple[str, str, str], tuple[bool, float]] = {}
    _BlueStacks探测缓存锁 = threading.Lock()
    _BlueStacks探测缓存秒数 = 300.0

    _MACOS内存保护最低可用百分比 = 10
    _MACOS内存保护极端可用百分比 = 5
    _MACOS内存保护最低可用物理MB = 512
    _MACOS回退内存保护最高负载百分比 = 95

    @classmethod
    def _获取macOS主机内存状态(cls) -> dict[str, Any] | None:
        """读取 macOS 主机内存预算：优先 sysctl kern.memorystatus_level，配合/回退 vm_stat（含 file-backed 与 purgeable）。"""
        try:
            总内存输出 = subprocess.run(
                ["sysctl", "-n", "hw.memsize"],
                capture_output=True,
                text=True,
                timeout=2.0,
                check=False,
            )
            if 总内存输出.returncode != 0:
                return None
            总物理内存 = int((总内存输出.stdout or "").strip())
            if 总物理内存 <= 0:
                return None

            系统可用百分比: int | None = None
            try:
                级别输出 = subprocess.run(
                    ["sysctl", "-n", "kern.memorystatus_level"],
                    capture_output=True,
                    text=True,
                    timeout=2.0,
                    check=False,
                )
                if 级别输出.returncode == 0 and (级别输出.stdout or "").strip():
                    原始级别 = int(级别输出.stdout.strip())
                    if 0 <= 原始级别 <= 100:
                        系统可用百分比 = 原始级别
            except (OSError, ValueError, subprocess.SubprocessError):
                系统可用百分比 = None

            vm可用物理内存: int | None = None
            try:
                vm输出 = subprocess.run(
                    ["vm_stat"],
                    capture_output=True,
                    text=True,
                    timeout=2.0,
                    check=False,
                )
                if vm输出.returncode == 0 and vm输出.stdout:
                    页大小匹配 = re.search(r"page size of\s+(\d+)\s+bytes", vm输出.stdout, re.IGNORECASE)
                    if 页大小匹配:
                        页大小 = int(页大小匹配.group(1))
                    else:
                        try:
                            页大小 = int(os.sysconf("SC_PAGE_SIZE"))
                        except (AttributeError, ValueError, OSError):
                            页大小 = 4096
                    if 页大小 > 0:
                        页计数: dict[str, int] = {}
                        for 行 in vm输出.stdout.splitlines():
                            if ":" not in 行:
                                continue
                            键, 值 = 行.split(":", 1)
                            数字匹配 = re.search(r"(\d+)", 值)
                            if 数字匹配:
                                页计数[键.strip().lower()] = int(数字匹配.group(1))

                        if any(
                            键 in 页计数
                            for 键 in ("pages free", "pages inactive", "file-backed pages", "pages purgeable")
                        ):
                            可用页数 = (
                                页计数.get("pages free", 0)
                                + 页计数.get("pages inactive", 0)
                                + 页计数.get("pages speculative", 0)
                                + 页计数.get("file-backed pages", 0)
                                + 页计数.get("pages purgeable", 0)
                            )
                            锁定字节 = 页计数.get("pages wired down", 0) * 页大小
                            可回收上限 = max(0, 总物理内存 - 锁定字节)
                            vm可用物理内存 = max(0, min(总物理内存, 可回收上限, 可用页数 * 页大小))
            except (OSError, ValueError, subprocess.SubprocessError):
                vm可用物理内存 = None

            if 系统可用百分比 is None and vm可用物理内存 is None:
                return None

            if 系统可用百分比 is not None:
                内存负载 = max(0, min(100, 100 - 系统可用百分比))
                按级别可用物理 = max(0, min(总物理内存, round(总物理内存 * 系统可用百分比 / 100)))
                可用物理内存 = vm可用物理内存 if vm可用物理内存 is not None else 按级别可用物理
            else:
                assert vm可用物理内存 is not None
                可用物理内存 = vm可用物理内存
                内存负载 = max(0, min(100, round((总物理内存 - 可用物理内存) * 100 / 总物理内存)))

            return {
                "平台": "darwin",
                "总物理内存": int(总物理内存),
                "内存负载": int(内存负载),
                "可用物理内存": int(可用物理内存),
                "系统可用内存百分比": 系统可用百分比,
                "跳过提交额度判定": True,
            }
        except (OSError, ValueError, subprocess.SubprocessError):
            return None

    @staticmethod
    def _获取Linux主机内存状态() -> dict[str, int] | None:
        """在 Linux 下通过 /proc/meminfo 只读查询可用内存。"""
        try:
            文本 = Path("/proc/meminfo").read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return None
        字段: dict[str, int] = {}
        for 行 in 文本.splitlines():
            匹配 = re.match(r"^([^:]+):\s*(\d+)\s*kB", 行.strip(), re.IGNORECASE)
            if 匹配:
                字段[匹配.group(1).strip()] = int(匹配.group(2)) * 1024
        总物理内存 = 字段.get("MemTotal", 0)
        if 总物理内存 <= 0:
            return None
        if "MemAvailable" in 字段:
            可用物理内存 = 字段["MemAvailable"]
        elif "MemFree" in 字段:
            可用物理内存 = (
                字段.get("MemFree", 0)
                + 字段.get("Buffers", 0)
                + 字段.get("Cached", 0)
            )
        else:
            return None
        可用物理内存 = max(0, min(总物理内存, 可用物理内存))
        内存负载 = max(0, min(100, round((总物理内存 - 可用物理内存) * 100 / 总物理内存)))
        可用交换内存 = max(0, 字段.get("SwapFree", 0))
        return {
            "内存负载": int(内存负载),
            "可用物理内存": int(可用物理内存),
            "可用提交额度": int(可用物理内存 + 可用交换内存),
        }

    @classmethod
    def _获取主机内存状态(cls) -> dict[str, Any] | None:
        """读取宿主机的实际可用内存和提交额度，不依赖额外第三方库。"""
        if os.name == "nt":
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            状态 = MEMORYSTATUSEX()
            状态.dwLength = ctypes.sizeof(状态)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(状态)):
                return None
            return {
                "内存负载": int(状态.dwMemoryLoad),
                "可用物理内存": int(状态.ullAvailPhys),
                "可用提交额度": int(状态.ullAvailPageFile),
            }
        if sys.platform == "darwin":
            return cls._获取macOS主机内存状态()
        if sys.platform.startswith("linux"):
            return cls._获取Linux主机内存状态()
        return None

    def __init__(
            self,
            adb路径: str = "",
            设备序列号: str = "",
            runner: Callable = subprocess.run,
            自动检测路径: bool = True,
            内存保护提交额度阈值MB: int = 1536,
            启用截图测速: bool | None = None,
            日志回调: Callable[[str], None] | None = None,
            允许实体设备: bool = False,
    ):
        self.自动检测路径 = bool(自动检测路径)
        self.允许实体设备 = bool(允许实体设备)
        self.adb路径 = self.解析ADB路径(
            adb路径,
            自动检测=self.自动检测路径,
            允许实体设备=self.允许实体设备,
        )
        self.设备序列号 = (设备序列号 or "").strip()
        self._runner = runner
        self.内存保护提交额度阈值MB = self._规范化内存保护提交额度阈值MB(
            内存保护提交额度阈值MB
        )
        # 测试注入假 runner 时默认保持单次直连行为，避免打乱已有测试的命令序列；
        # 真实运行（subprocess.run）或显式传入 启用截图测速=True 时启用启动自动测速。
        self.启用截图测速 = (
            (runner is subprocess.run)
            if 启用截图测速 is None
            else bool(启用截图测速)
        )
        self._日志回调 = 日志回调
        self._屏幕尺寸: tuple[int, int] | None = None
        # 保留最近一次有效截图的真实宽高；_标记目标未验证() 不会清空它，
        # 避免 BlueStacks Air 等原生竖屏模拟器在重连或缓存命中后退回竖屏 wm size。
        self._最近截图尺寸: tuple[int, int] | None = None
        # 实体手机原生长宽比映射：截图按原生尺寸合成虚拟 16:9 画面，点击按同一
        # 映射换算回原生坐标；绝不修改手机分辨率/DPI。
        self._原生画面映射 = None
        self._原生屏幕尺寸: tuple[int, int] | None = None
        self._截图色域P3: bool | None = None
        self._截图显示ID: str | None = None
        self._截图显示ID更新时间 = 0.0
        # MuMu 转场期间 dumpsys window/display 可能短暂返回空内容。
        # 保留最近一次已确认的映射用于有限时间的重试；真实 transport
        # 失败、设备变化或目标包变化时会显式清空，绝不回退到 display 0。
        self._最近有效截图显示ID: str | None = None
        self._最近有效截图显示ID时间 = 0.0
        # MuMu Android 15 可能同时存在启动器 display 0 和游戏 display 7。
        # screencap 使用的是 SurfaceFlinger 物理 ID，而 input -d 使用的是
        # dumpsys window 的逻辑 display ID；两者必须分别缓存，不能混用。
        self._输入显示ID: str | None = None
        self._输入显示ID更新时间 = 0.0
        # 前台校验和 MuMu display 映射通常在同一个操作前连续发生；短时
        # 复用同一份 window displays 输出，避免重复 ADB 查询和状态错位。
        self._MuMu窗口状态缓存 = ""
        self._MuMu窗口状态缓存时间 = 0.0
        # 某些 MuMu 版本会把同一实例暴露为 emulator-* serial，不能只按
        # 本机端口判断；识别结果短时缓存，避免每帧截图重复 dumpsys。
        self._MuMu连接判定: bool | None = None
        self._MuMu连接判定序列号 = ""
        self._MuMu连接判定时间 = 0.0
        self._MuMu连接判定缓存秒数 = 30.0
        self._最近有效输入显示ID: str | None = None
        self._最近有效输入显示ID时间 = 0.0
        self._显示层缓存有效秒数 = 30.0
        # MuMu 的 display/window 服务失效时，旧的 display ID 不能继续用于
        # screencap。否则会反复创建超时 adb.exe，拖垮宿主机和模拟器。
        self._MuMu显示服务缺失时间 = 0.0
        self._MuMu显示服务缺失冷却秒数 = 10.0
        self._触摸事件设备: str | None = None
        self._触摸事件原始尺寸: tuple[int, int] | None = None
        self._触摸事件更新时间 = 0.0
        self._目标已验证 = False
        # 运行期输入只能发给这个包所在的前台窗口。空值表示兼容仅做
        # ADB/截图的工具调用；正式机器人启动时会立即设置为 CoC 包名。
        self._目标包名 = ""
        self._前台包名缓存 = ""
        self._前台包名缓存时间 = 0.0
        self._前台包名缓存有效秒数 = 1.0
        self._当前节流场景 = "活跃"
        self._在线状态缓存有效秒数 = 0.0
        self._最近在线确认设备: ADB设备信息 | None = None
        self._最近在线确认时间 = 0.0
        self._最近成功截图时间 = 0.0
        self._主机内存检查间隔秒 = 2.0
        self._连续传输失败次数 = 0
        self._ADB熔断截止时间 = 0.0
        self._最近恢复时间 = 0.0
        self._恢复冷却秒数 = 8.0
        self._最近ADB服务重置时间 = 0.0
        self._ADB服务重置冷却秒数 = 20.0
        self._ADB熔断秒数 = 30.0
        self._主机内存状态缓存: dict[str, int] | None = None
        self._主机内存检查时间 = 0.0
        # 截图失败时采用有限重试，而不是把一次短暂的模拟器画面抖动
        # 直接升级成机器人线程死亡。这里刻意比 MAA 的 20 次上限更保守，
        # 因为本项目每次 ADB 调用都会创建 adb.exe 子进程；重试必须有界，
        # 避免在雷电卡顿时继续堆积进程拖垮宿主机。
        self._截图重试上限 = 3
        # 默认用 screencap 原始像素（不带 -p）：省掉设备端 PNG 压缩，
        # MuMu 1280×720 实测约 270ms，对比 PNG 约 500ms。某台设备一旦
        # 返回无法解析的原始数据，就永久改回 PNG，保持旧行为。
        self._截图使用PNG = False
        # MuMu 渲染器高速截图（约 7ms/张）。按 (序列号, 包名) 建立，第一次
        # 使用前要和 adb 截图交叉核对一次，确认是同一个实例和显示层。
        self._高速截图 = None
        self._高速截图键: tuple[str, str] | None = None
        self._高速截图已核对 = False
        self._截图测速已完成 = False
        self._截图测速报告: 截图测速报告 | None = None
        self._可用截图后端顺序: list[str] = []
        self._已选截图后端: str | None = None
        self._永久禁用截图后端: set[str] = set()
        self._截图后端冷却截止: dict[str, float] = {}
        self._截图后端连续失败: dict[str, int] = {}
        self._截图后端冷却秒数 = 15.0
        self._测速采样帧数 = 2
        # 参考 UmamusumeAss DeviceSession：记录会话代数、几何代数与调用诊断
        self._会话代数 = 1
        self._几何代数 = 0
        self._ADB调用总次数 = 0
        self._ADB重连次数 = 0
        self._最近截图耗时ms = 0.0
        锁键 =(os.path.normcase(os.path.abspath(self.adb路径)), self.设备序列号)
        with self._设备命令锁容器锁:
            self._命令锁 = self._设备命令锁容器.setdefault(锁键, threading.RLock())

    @classmethod
    def _ADB子进程环境(cls) -> dict[str, str]:
        """为每个 ADB 子进程指定 CoC 专用 server 并修正失效 TMPDIR，绝不修改宿主进程环境。

        macOS/Linux 上 adb 守护进程会在 ``$TMPDIR/adb.<uid>.log`` 写启动日志；
        若父进程继承了已被清理的临时会话目录（如 ``/tmp/oacp-*/run-*``），adb
        会直接 abort 并报 ``cannot open .../adb.501.log: No such file or directory``。
        """
        环境 = os.environ.copy()
        环境["ANDROID_ADB_SERVER_PORT"] = str(cls.ADB服务器端口)
        if os.name != "nt":
            临时目录 = str(环境.get("TMPDIR") or "").strip()
            if (
                not 临时目录
                or "/oacp-" in 临时目录
                or not os.path.isdir(临时目录)
                or not os.access(临时目录, os.W_OK)
            ):
                环境["TMPDIR"] = "/tmp"
        else:
            for 键 in ("TEMP", "TMP"):
                值 = str(环境.get(键) or "").strip()
                if 值 and not os.path.isdir(值):
                    try:
                        os.makedirs(值, exist_ok=True)
                    except OSError:
                        环境.pop(键, None)
        return 环境

    @staticmethod
    def _候选ADB路径(允许实体设备: bool = False) -> list[Path]:
        """返回常见模拟器和 Android SDK 的 adb 客户端位置。

        默认模式（允许实体设备=False）保持原有优先级（macOS 下 BlueStacks hd-adb 优先）；
        显式开启允许实体设备=True 时，优先选择标准 Android SDK adb（如
        ``~/Library/Android/sdk/platform-tools/adb``），避免 hd-adb 与 USB 真机不兼容。
        """
        adb文件名 = "adb.exe" if os.name == "nt" else "adb"
        候选: list[Path] = []
        if sys.platform == "darwin":
            用户目录 = Path.home()
            标准候选: list[Path] = [
                用户目录 / "Library" / "Android" / "sdk" / "platform-tools" / "adb",
            ]
            if os.environ.get("ANDROID_HOME"):
                标准候选.append(Path(os.environ["ANDROID_HOME"]) / "platform-tools" / adb文件名)
            if os.environ.get("ANDROID_SDK_ROOT"):
                标准候选.append(Path(os.environ["ANDROID_SDK_ROOT"]) / "platform-tools" / adb文件名)
            系统路径 = shutil.which("adb")
            if 系统路径:
                标准候选.append(Path(系统路径))
            标准候选.extend([
                Path("/opt/homebrew/bin/adb"),
                Path("/usr/local/bin/adb"),
            ])
            模拟器候选: list[Path] = [
                # BlueStacks Air (macOS) 自带 hd-adb
                Path("/Applications/BlueStacks.app/Contents/MacOS/hd-adb"),
                用户目录 / "Applications" / "BlueStacks.app" / "Contents" / "MacOS" / "hd-adb",
                # MuMuPlayer / MuMuPlayer Pro
                Path("/Applications/MuMuPlayer.app/Contents/MacOS/tools/adb"),
                Path("/Applications/MuMuPlayer.app/Contents/MacOS/MuMuEmulator.app/Contents/MacOS/tools/adb"),
                Path("/Applications/MuMuPlayerPro.app/Contents/MacOS/tools/adb"),
                Path("/Applications/MuMuPlayerPro.app/Contents/MacOS/MuMuEmulator.app/Contents/MacOS/tools/adb"),
                Path("/Applications/MuMuAndroidDevice.app/Contents/MacOS/tools/adb"),
                用户目录 / "Applications" / "MuMuPlayer.app" / "Contents" / "MacOS" / "tools" / "adb",
                用户目录 / "Applications" / "MuMuPlayerPro.app" / "Contents" / "MacOS" / "tools" / "adb",
            ]
            if 允许实体设备:
                候选.extend(标准候选)
                候选.extend(模拟器候选)
            else:
                候选.extend([
                    # 1. BlueStacks Air (macOS) 自带 hd-adb
                    Path("/Applications/BlueStacks.app/Contents/MacOS/hd-adb"),
                    用户目录 / "Applications" / "BlueStacks.app" / "Contents" / "MacOS" / "hd-adb",
                    # 2. Android SDK platform-tools
                    用户目录 / "Library" / "Android" / "sdk" / "platform-tools" / "adb",
                ])
                # 3. PATH 中的 adb
                if 系统路径:
                    候选.append(Path(系统路径))
                候选.extend([
                    # 4. 其他已有 macOS 候选路径：MuMuPlayer / MuMuPlayer Pro / Homebrew
                    Path("/Applications/MuMuPlayer.app/Contents/MacOS/tools/adb"),
                    Path("/Applications/MuMuPlayer.app/Contents/MacOS/MuMuEmulator.app/Contents/MacOS/tools/adb"),
                    Path("/Applications/MuMuPlayerPro.app/Contents/MacOS/tools/adb"),
                    Path("/Applications/MuMuPlayerPro.app/Contents/MacOS/MuMuEmulator.app/Contents/MacOS/tools/adb"),
                    Path("/Applications/MuMuAndroidDevice.app/Contents/MacOS/tools/adb"),
                    用户目录 / "Applications" / "MuMuPlayer.app" / "Contents" / "MacOS" / "tools" / "adb",
                    用户目录 / "Applications" / "MuMuPlayerPro.app" / "Contents" / "MacOS" / "tools" / "adb",
                    Path("/opt/homebrew/bin/adb"),
                    Path("/usr/local/bin/adb"),
                ])
        else:
            程序文件目录 = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
            程序文件目录x86 = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
            本地应用目录 = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
            用户应用目录 = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")))
            if 允许实体设备:
                候选.append(本地应用目录 / "Android" / "Sdk" / "platform-tools" / adb文件名)
                if os.environ.get("ANDROID_HOME"):
                    候选.append(Path(os.environ["ANDROID_HOME"]) / "platform-tools" / adb文件名)
                if os.environ.get("ANDROID_SDK_ROOT"):
                    候选.append(Path(os.environ["ANDROID_SDK_ROOT"]) / "platform-tools" / adb文件名)
                系统路径 = shutil.which("adb")
                if 系统路径:
                    候选.append(Path(系统路径))
            候选.extend([
                # BlueStacks
                程序文件目录 / "BlueStacks_nxt" / "HD-Adb.exe",
                程序文件目录x86 / "BlueStacks_nxt" / "HD-Adb.exe",
                程序文件目录 / "BlueStacks" / "HD-Adb.exe",
                # MuMu
                程序文件目录 / "Netease" / "MuMuPlayer" / "nx_main" / "adb.exe",
                程序文件目录 / "Netease" / "MuMuPlayer-12.0" / "shell" / "adb.exe",
                程序文件目录x86 / "Netease" / "MuMuPlayer" / "nx_main" / "adb.exe",
                本地应用目录 / "Netease" / "MuMuPlayer-12.0" / "shell" / "adb.exe",
                用户应用目录 / "Netease" / "MuMuPlayer-12.0" / "shell" / "adb.exe",
                # 雷电
                Path(r"E:\LDPlayer\LDPlayer14\adb.exe"),
                Path(r"E:\LDPlayer\LDPlayer9\adb.exe"),
                Path(r"C:\LDPlayer\LDPlayer14\adb.exe"),
                Path(r"C:\LDPlayer\LDPlayer9\adb.exe"),
                Path(r"C:\leidian\LDPlayer9\adb.exe"),
                程序文件目录 / "LDPlayer" / "LDPlayer9" / "adb.exe",
                程序文件目录x86 / "LDPlayer" / "LDPlayer9" / "adb.exe",
                # 夜神、逍遥和 Genymotion
                程序文件目录 / "Nox" / "bin" / "nox_adb.exe",
                程序文件目录x86 / "Nox" / "bin" / "nox_adb.exe",
                程序文件目录 / "Microvirt" / "MEmu" / "adb.exe",
                程序文件目录x86 / "Microvirt" / "MEmu" / "adb.exe",
                程序文件目录 / "Genymobile" / "Genymotion" / "tools" / "adb.exe",
                # Android SDK
                本地应用目录 / "Android" / "Sdk" / "platform-tools" / adb文件名,
            ])

        if os.environ.get("ANDROID_HOME"):
            候选.append(Path(os.environ["ANDROID_HOME"]) / "platform-tools" / adb文件名)
        if os.environ.get("ANDROID_SDK_ROOT"):
            候选.append(Path(os.environ["ANDROID_SDK_ROOT"]) / "platform-tools" / adb文件名)

        雷电目录 = os.environ.get("COC_LDPLAYER_DIR", "").strip()
        if 雷电目录:
            候选.insert(0, Path(雷电目录) / adb文件名)

        去重 = []
        已见 = set()
        for 路径 in 候选:
            if not str(路径) or str(路径) == ".":
                continue
            标准路径 = os.path.normcase(os.path.abspath(str(路径)))
            if 标准路径 not in 已见:
                已见.add(标准路径)
                去重.append(路径)
        return 去重

    @classmethod
    def 查找ADB路径(
        cls,
        adb路径: str = "",
        自动检测: bool = True,
        允许实体设备: bool = False,
    ) -> list[str]:
        """查找可用的 adb.exe；显式路径优先，自动检测时再查常见模拟器/SDK 目录。"""
        候选 = (adb路径 or os.environ.get("ANDROID_ADB", "")).strip().strip('"')
        if 候选:
            路径 = Path(候选)
            if 路径.is_dir():
                路径 = 路径 / ("adb.exe" if os.name == "nt" else "adb")
            if 路径.is_file():
                return [str(路径.resolve())]
            系统候选 = shutil.which(候选)
            if 系统候选:
                return [str(Path(系统候选).resolve())]
            raise ADB错误(f"ADB 路径不存在：{候选}")
        if not 自动检测:
            raise ADB错误("未启用 ADB 自动检测，请填写模拟器自带的 adb.exe 路径。")
        可执行路径 = []
        for 路径 in cls._候选ADB路径(允许实体设备=允许实体设备):
            if 路径.is_file():
                可执行路径.append(str(路径.resolve()))
        系统路径 = shutil.which("adb")
        if 系统路径:
            可执行路径.append(str(Path(系统路径).resolve()))
        去重 = list(dict.fromkeys(可执行路径))
        if 去重:
            return 去重
        raise ADB错误("找不到 adb.exe。请在“模拟器连接”页选择模拟器自带的 adb.exe。")

    @classmethod
    def 解析ADB路径(
        cls,
        adb路径: str = "",
        自动检测: bool = True,
        允许实体设备: bool = False,
    ) -> str:
        return cls.查找ADB路径(adb路径, 自动检测=自动检测, 允许实体设备=允许实体设备)[0]

    @staticmethod
    def 构造设备命令(adb路径: str, 序列号: str, 参数: Iterable[str]) -> list[str]:
        if not 序列号 or not 序列号.strip():
            raise ADB错误("尚未选择 ADB 设备；请先扫描并明确选择 Android 模拟器。")
        return [adb路径, "-s", 序列号.strip(), *map(str, 参数)]

    @staticmethod
    def 校验远端触控路径(路径: str) -> bool:
        """参考 UmamusumeAss TouchOptions：严格校验设备端 /data/local/tmp/ 辅助路径，防御注入与越界。"""
        文本 = str(路径 or "")
        前缀 = "/data/local/tmp/"
        if not 文本.startswith(前缀) or len(文本) > 192 or 文本.endswith("/"):
            return False
        if ".." in 文本:
            return False
        if not re.fullmatch(r"/data/local/tmp/[A-Za-z0-9/_\-.]+", 文本):
            return False
        for 段 in 文本[len(前缀):].split("/"):
            if not 段 or 段 in {".", ".."}:
                return False
        return True

    @staticmethod
    def _是否TCP网络序列号(序列号: str) -> bool:
        """判断序列号是否为 host:port 形式的模拟器 TCP 端点（如 127.0.0.1:5555）。"""
        串 = str(序列号 or "").strip()
        if ":" not in 串 or 串.startswith("emulator-"):
            return False
        主机, _, 端口 = 串.rpartition(":")
        if not 主机 or not 端口.isdigit():
            return False
        端口值 = int(端口)
        return 1 <= 端口值 <= 65535

    def 获取ADB诊断摘要(self) -> dict[str, Any]:
        """返回参考 UmamusumeAss DeviceSession 的轻量会话/几何/耗时诊断摘要。"""
        return {
            "序列号": self.设备序列号,
            "会话代数": int(getattr(self, "_会话代数", 1)),
            "几何代数": int(getattr(self, "_几何代数", 0)),
            "屏幕尺寸": getattr(self, "_屏幕尺寸", None) or getattr(self, "_最近截图尺寸", None),
            "截图后端": getattr(self, "_已选截图后端", None) or ("adb_png" if getattr(self, "_截图使用PNG", False) else "adb_raw"),
            "ADB调用总次数": int(getattr(self, "_ADB调用总次数", 0)),
            "ADB重连次数": int(getattr(self, "_ADB重连次数", 0)),
            "最近截图耗时ms": round(float(getattr(self, "_最近截图耗时ms", 0.0)), 1),
            "连续传输失败次数": int(getattr(self, "_连续传输失败次数", 0)),
        }

    @staticmethod
    def _终止ADB进程树(进程ID: int) -> None:
        """超时后清理 adb 客户端及其可能残留的子进程（POSIX 优先按进程组终止）。"""
        if not 进程ID:
            return
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(int(进程ID)), "/T", "/F"],
                    capture_output=True,
                    timeout=3,
                    check=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            else:
                try:
                    os.killpg(int(进程ID), 9)
                except OSError:
                    os.kill(int(进程ID), 9)
        except (OSError, subprocess.TimeoutExpired, ValueError):
            pass

    def _运行ADB命令(self, 命令: list[str], timeout: float, *, binary: bool,
                   startupinfo, creationflags):
        """运行默认 ADB 时显式回收超时进程；测试 runner 保持原有注入行为。"""
        if self._runner is not subprocess.run:
            return self._runner(
                命令,
                capture_output=True,
                timeout=timeout,
                check=False,
                startupinfo=startupinfo,
                creationflags=creationflags,
                env=self._ADB子进程环境(),
            )
        开始 = time.perf_counter()
        套接字结果 = self._尝试套接字执行(命令, timeout)
        if 套接字结果 is not None:
            _性能.记录("ADB命令", (time.perf_counter() - 开始) * 1000.0)
            return 套接字结果
        try:
            return self._子进程运行ADB命令(
                命令,
                timeout,
                startupinfo=startupinfo,
                creationflags=creationflags,
                最大输出字节=(24 * 1024 * 1024 if binary else 4 * 1024 * 1024),
            )
        finally:
            _性能.记录("ADB命令", (time.perf_counter() - 开始) * 1000.0)

    @classmethod
    def 套接字通道已启用(cls) -> bool:
        """rc180 P9：macOS 默认直连 adb server；COCAUTO_ADB_SOCKET=0/1 可强制关/开。"""
        开关 = os.environ.get("COCAUTO_ADB_SOCKET", "").strip()
        if 开关 in {"0", "1"}:
            return 开关 == "1"
        return sys.platform == "darwin"

    def _尝试套接字执行(self, 命令: list[str], timeout: float):
        """能走套接字就返回 CompletedProcess；命令未执行前出错返回 None（改走子进程）。"""
        if not self.套接字通道已启用():
            return None
        if len(命令) < 4 or 命令[0] != self.adb路径 or 命令[1] != "-s":
            return None
        # 测试替换了 Popen、或 adb 路径不是真实可执行文件时，保持旧路径的全部语义。
        if subprocess.Popen is not _原始Popen or not os.path.isfile(str(self.adb路径)):
            return None
        from 模块.ADB套接字 import 获取客户端, 翻译命令, 需要回退

        if 翻译命令(list(命令[3:])) is None:
            return None
        客户端 = 获取客户端(self.ADB服务器端口)
        if not 客户端.可用():
            return None
        try:
            return 客户端.执行(命令[2], list(命令[3:]), timeout, 完整命令=命令)
        except 需要回退:
            return None

    def _子进程运行ADB命令(
        self,
        命令: list[str],
        timeout: float,
        *,
        startupinfo,
        creationflags,
        最大输出字节: int = 24 * 1024 * 1024,
    ):
        额外参数 = {"start_new_session": True} if os.name != "nt" else {}
        进程 = subprocess.Popen(
            命令,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            startupinfo=startupinfo,
            creationflags=creationflags,
            env=self._ADB子进程环境(),
            **额外参数,
        )
        try:
            标准输出, 标准错误 = 进程.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            self._终止ADB进程树(进程.pid)
            try:
                标准输出, 标准错误 = 进程.communicate(timeout=3)
            except subprocess.TimeoutExpired:
                进程.kill()
                标准输出, 标准错误 = 进程.communicate()
            raise
        if 最大输出字节 > 0 and isinstance(标准输出, (bytes, bytearray)) and len(标准输出) > 最大输出字节:
            标准输出 = bytes(标准输出[:最大输出字节])
        return subprocess.CompletedProcess(
            命令, 进程.returncode, 标准输出, 标准错误
        )

    @staticmethod
    def 解析屏幕尺寸(文本: str) -> tuple[int, int] | None:
        # 兼容 wm size 输出中的 Physical size 与 Override size。
        匹配项 = re.findall(r"(?:Physical|Override) size:\s*(\d+)x(\d+)", 文本)
        if not 匹配项:
            匹配项 = re.findall(r"(\d+)x(\d+)", 文本)
        if not 匹配项:
            return None
        宽, 高 = map(int, 匹配项[-1])
        return (宽, 高) if 宽 > 0 and 高 > 0 else None

    @staticmethod
    def _设备shell脚本参数(脚本: str) -> list[str]:
        """把多条命令脚本作为 ``sh -c`` 的单个参数传给设备。

        ``adb shell`` 只把参数用空格拼接后交给设备端 sh 解析，不做转义：旧写法
        ``["shell", "sh", "-c", 脚本]`` 在设备上变成 ``sh -c input tap 1 2; ...``，
        ``sh -c`` 只执行第一个单词（无参数的 ``input``/``sendevent`` 报错），
        每批连续点击第一下丢失、双指捏合的首个复位事件丢失（rc188 实机
        ``sendevent: Need 4 arguments``）。这里整体引号包裹。
        """
        return ["shell", "sh -c " + shlex.quote(str(脚本))]

    def 执行(self, 参数: Iterable[str], *, timeout: float = 10, binary: bool = False,
           允许重试: bool = True):
        参数 = list(参数)
        是输入 = 参数[:1] == ["shell"] and any(
            "input " in str(x) or x == "input" or "sendevent " in str(x) for x in 参数[1:]
        )
        # 快捏合是用 dd 整包写触摸设备的，命令里没有 input/sendevent，也算自己的动作
        自己在动 = 是输入 or any("of=/dev/input/event" in str(x) for x in 参数)
        self._拒绝危险结束命令(参数)
        self._拒绝实体设备系统设置命令(参数)
        self._ADB调用总次数 = int(getattr(self, "_ADB调用总次数", 0)) + 1
        命令 = self.构造设备命令(self.adb路径, self.设备序列号, 参数)
        with self._命令锁:
            当前时间 = time.monotonic()
            if 当前时间 < self._ADB熔断截止时间:
                剩余 = max(1, int(self._ADB熔断截止时间 - 当前时间))
                raise ADB错误(
                    f"ADB 传输连续失败，已进入{剩余}秒安全冷却；"
                    "不会继续创建 adb 进程，避免电脑和模拟器被拖垮。"
                )

            for 尝试次数 in range(2 if 允许重试 else 1):
                # transport 失败后，第一次重试先重新确认原来选择的
                # 设备仍在线；不能只 reconnect 后继续使用失效 serial。
                if 尝试次数 > 0 and not self._目标已验证:
                    self.确认在线()
                startupinfo = None
                creationflags = 0
                if os.name == "nt":
                    startupinfo = subprocess.STARTUPINFO()
                    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                try:
                    if 是输入:
                        self._检查输入许可()
                    if 自己在动:
                        self.自己动作起止 = (time.monotonic(), 0.0)      # 真人触摸监听拿它分辨是谁点的
                    try:
                        结果 = self._运行ADB命令(
                            命令,
                            timeout,
                            binary=binary,
                            startupinfo=startupinfo,
                            creationflags=creationflags,
                        )
                    finally:
                        if 自己在动:
                            self.自己动作起止 = (self.自己动作起止[0], time.monotonic())
                except FileNotFoundError as 异常:
                    raise ADB错误(f"无法启动 ADB：{self.adb路径}") from 异常
                except subprocess.TimeoutExpired as 异常:
                    # 截图超时意味着底层 transport 可能已经卡住。最多恢复
                    # 一次；第二次失败立即熔断，避免长时间运行时不断创建
                    # adb.exe、reconnect 和 screencap 进程，把整台电脑拖死。
                    self._记录传输失败()
                    if 允许重试 and 尝试次数 == 0:
                        self._尝试恢复ADB连接()
                        continue
                    raise ADB错误(f"ADB 命令超时：{' '.join(命令[1:])}") from 异常

                stdout = 结果.stdout or (b"" if binary else "")
                stderr = 结果.stderr or (b"" if binary else "")
                if not 结果.returncode:
                    self._连续传输失败次数 = 0
                    self._ADB熔断截止时间 = 0.0
                    # MuMu 的 cmd/dumpsys 在 Android 服务缺失时可能退出码仍
                    # 为 0，却把诊断写到 stdout 或 stderr。必须把这类明确的
                    # 系统故障继续向上抛出，避免启动流程把空输出当成“应用
                    # 尚未前台”并反复尝试打开 CoC。
                    if not binary:
                        for 服务诊断 in (stdout, stderr):
                            if self._是Android系统服务缺失错误(服务诊断):
                                if isinstance(服务诊断, bytes):
                                    服务诊断 = 服务诊断.decode("utf-8", errors="replace")
                                raise ADB错误(str(服务诊断).strip())
                    return stdout

                if isinstance(stderr, bytes):
                    错误文本 = stderr.decode("utf-8", errors="replace").strip()
                else:
                    错误文本 = str(stderr).strip()
                if (
                    允许重试 and 尝试次数 == 0
                    and self._是ADB传输错误(错误文本)
                ):
                    self._记录传输失败()
                    # 先走 reconnect，再由下一轮的确认在线决定是否需要
                    # 重置 server。这样已有其他设备在线时不会被 stale
                    # serial 的错误连带断开。
                    self._尝试恢复ADB连接()
                    continue
                if self._是ADB传输错误(错误文本):
                    self._记录传输失败()
                raise ADB错误(错误文本 or f"ADB 命令失败，退出码 {结果.returncode}")

        raise ADB错误(f"ADB 命令失败：{' '.join(命令[1:])}")

    @staticmethod
    def _是ADB传输错误(错误文本: str) -> bool:
        """判断是否为模拟器 ADB 通道短暂断线，而非业务命令错误。"""
        文本 = str(错误文本 or "").lower()
        return any(
            标记 in 文本
            for 标记 in (
                "device offline",
                "device not found",
                "protocol fault",
                "connection reset",
                "cannot connect",
                "closed",
            )
        )

    @staticmethod
    def _是Android系统服务缺失错误(错误文本) -> bool:
        """识别 Android cmd/dumpsys 的明确 Binder 服务缺失诊断。"""
        文本 = str(错误文本 or "").lower()
        return "can't find service:" in 文本

    @staticmethod
    def _需要重置ADB服务(错误文本: str) -> bool:
        """设备从列表消失时，单纯 reconnect 往往无法唤醒 adb server。"""
        文本 = str(错误文本 or "").lower()
        return any(
            标记 in 文本
            for 标记 in (
                "device not found",
                "no devices/emulators found",
                "cannot connect",
                "adb server",
            )
        )

    def _运行ADB服务命令(self, 子命令: str, *, timeout: float = 8) -> None:
        """运行 adb server 控制命令；不向 Android 发送任何输入。"""
        命令 = [self.adb路径, 子命令]
        startupinfo = None
        creationflags = 0
        if os.name == "nt":
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self._runner(
            命令,
            capture_output=True,
            timeout=timeout,
            check=False,
            startupinfo=startupinfo,
            creationflags=creationflags,
            env=self._ADB子进程环境(),
        )

    def _重置ADB服务(self) -> None:
        """仅重启 CoC 专用 ADB server，不影响默认 server、游戏或模拟器。"""
        当前时间 = time.monotonic()
        if 当前时间 - self._最近ADB服务重置时间 < self._ADB服务重置冷却秒数:
            return
        # 冷却时间必须是进程级的：每个适配器各自记录时间会让多个
        # 适配器在同一秒内重复 kill-server，正是长期运行时 ADB 抖动的
        # 常见来源。锁内再次检查，避免等待锁期间重复重置。
        with self._ADB服务重置锁:
            当前时间 = time.monotonic()
            if 当前时间 - self._最近ADB服务重置时间 < self._ADB服务重置冷却秒数:
                return
            if 当前时间 - type(self)._全局最近ADB服务重置时间 < self._ADB服务重置冷却秒数:
                self._最近ADB服务重置时间 = 当前时间
                return
            self._最近ADB服务重置时间 = 当前时间
            type(self)._全局最近ADB服务重置时间 = 当前时间
            type(self).清除BlueStacks探测缓存()
            try:
                self._运行ADB服务命令("kill-server")
                self._运行ADB服务命令("start-server")
            except Exception:
                # 后续的 devices 查询会给出更准确的最终错误；这里不吞掉查询结果。
                记录当前异常()
            time.sleep(0.35)

    @staticmethod
    def _是局域网网络地址(序列号: str) -> bool:
        """判断序列号是否为合法的本机或局域网 host:port（拒绝公网 IP）。"""
        文本 = str(序列号 or "").strip()
        if ":" not in 文本 or 文本.count(":") != 1:
            return False
        主机, 端口文本 = 文本.rsplit(":", 1)
        主机 = 主机.strip().lower()
        try:
            端口 = int(端口文本)
        except ValueError:
            return False
        if not (1 <= 端口 <= 65535) or not 主机:
            return False
        if 主机 == "localhost" or re.fullmatch(r"[a-z0-9][a-z0-9.-]*\.local", 主机):
            return True
        try:
            地址 = ipaddress.ip_address(主机)
        except ValueError:
            return False
        return bool(地址.is_private or 地址.is_loopback or 地址.is_link_local)

    def _是可重连网络地址(self, 序列号: str | None = None) -> bool:
        目标 = self.设备序列号 if 序列号 is None else str(序列号 or "").strip()
        if self.允许实体设备:
            return self._是局域网网络地址(目标)
        return bool(re.fullmatch(r"(?:127\.0\.0\.1|localhost):\d+", 目标))

    def _连接已保存网络设备(self) -> None:
        """网络 ADB 从设备列表消失时重连已保存地址；默认仅本机模拟器，允许实体设备时兼容局域网 host:port。"""
        if self.允许实体设备:
            if not self._是局域网网络地址(self.设备序列号):
                return
        else:
            是本机BlueStacks = ADB设备信息(self.设备序列号, "device", "").是本机BlueStacks候选端口
            if (
                not (self._是MuMu连接() or 是本机BlueStacks)
                or not re.fullmatch(r"(?:127\.0\.0\.1|localhost):\d+", self.设备序列号)
            ):
                return
        startupinfo = None
        creationflags = 0
        if os.name == "nt":
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self._runner(
                [self.adb路径, "connect", self.设备序列号],
                capture_output=True,
                timeout=8,
                check=False,
                startupinfo=startupinfo,
                creationflags=creationflags,
                env=self._ADB子进程环境(),
            )
        except (OSError, subprocess.TimeoutExpired):
            pass

    def _尝试恢复ADB连接(self, *, 重置ADB服务: bool = False) -> None:
        """优先恢复 transport；设备消失时再重置 adb server，不动游戏或模拟器。"""
        当前时间 = time.monotonic()
        if 当前时间 - self._最近恢复时间 < self._恢复冷却秒数:
            return
        self._最近恢复时间 = 当前时间
        self._会话代数 = int(getattr(self, "_会话代数", 1)) + 1
        self._ADB重连次数 = int(getattr(self, "_ADB重连次数", 0)) + 1
        命令 = [self.adb路径, "reconnect", "offline"]
        startupinfo = None
        creationflags = 0
        if os.name == "nt":
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            if 重置ADB服务:
                self._重置ADB服务()
            else:
                self._runner(
                    命令,
                    capture_output=True,
                    timeout=5,
                    check=False,
                    startupinfo=startupinfo,
                    creationflags=creationflags,
                    env=self._ADB子进程环境(),
                )
            # 参考 UmamusumeAss AdbRunner.ConnectAsync：TCP 模拟器（BlueStacks/MuMu/雷电）
            # 断线后仅 reconnect offline 常无法恢复，显式补一次 adb connect <host:port>。
            if self._是否TCP网络序列号(self.设备序列号):
                self._runner(
                    [self.adb路径, "connect", self.设备序列号],
                    capture_output=True,
                    timeout=5,
                    check=False,
                    startupinfo=startupinfo,
                    creationflags=creationflags,
                    env=self._ADB子进程环境(),
                )
        except Exception:
            # 恢复命令失败时让原始命令的第二次尝试给出最终错误。
            记录当前异常()
        time.sleep(0.35)

    def _记录传输失败(self) -> None:
        """记录 ADB transport 失败，并在连续失败时短暂熔断。"""
        self._标记目标未验证()
        # transport 失败可能意味着 MuMu 实例或显示层已经变化，不能把
        # 旧 display 映射带到另一条 ADB 通道。
        self._最近有效截图显示ID = None
        self._最近有效截图显示ID时间 = 0.0
        self._最近有效输入显示ID = None
        self._最近有效输入显示ID时间 = 0.0
        self._连续传输失败次数 += 1
        if self._连续传输失败次数 >= 2:
            self._ADB熔断截止时间 = time.monotonic() + self._ADB熔断秒数

    @staticmethod
    def _拒绝危险结束命令(参数: Iterable[str]) -> None:
        """阻止任务流程意外结束游戏、清空数据或关闭 Android。"""
        参数 = [str(项).lower() for 项 in 参数]
        if "shell" not in 参数:
            return
        shell参数 = 参数[参数.index("shell") + 1:]
        if shell参数 == ["am", "force-stop", ADB设备操作类.谷歌商店包名]:
            return      # 只有「关掉谷歌付款页」会用；关的是谷歌商店，不是游戏
        危险序列 = (("am", "force-stop"), ("am", "kill"), ("pm", "clear"), ("reboot",))
        for 序列 in 危险序列:
            if all(项 in shell参数 for 项 in 序列):
                raise ADB错误(
                    f"安全保护已拦截 ADB 结束命令：{' '.join(shell参数)}；"
                    "当前模式不会主动关闭游戏或模拟器。"
                )

    _实体设备禁止命令模式 = re.compile(
        r"(?:^|[\s;&|(])(?:"
        r"wm\s+(?:size|density|overscan|scaling|set-user-rotation|fixed-to-user-rotation)\s+\S"
        r"|settings\s+(?:put|delete|reset)\b"
        r"|cmd\s+(?:settings|window|display)\b"
        r"|content\s+(?:insert|update|delete)\b"
        r"|(?:pm|cmd\s+package)\s+(?:install|uninstall|disable|enable|hide|grant|revoke)\b"
        r")",
        re.IGNORECASE,
    )

    def _拒绝实体设备系统设置命令(self, 参数: Iterable[str]) -> None:
        """实体手机只读：拒绝任何修改分辨率/DPI/旋转/系统设置/安装应用的 shell 命令。

        实体手机是用户的个人设备，软件只允许截图、启动 CoC 与在 CoC 内输入；
        ``wm size``/``wm density`` 等只读查询（不带参数）仍然允许。
        """
        if not getattr(self, "允许实体设备", False):
            return
        参数 = [str(项) for 项 in 参数]
        if "shell" not in 参数:
            return
        try:
            是实体设备 = self._是实体设备连接()
        except Exception:
            记录当前异常()
            是实体设备 = True
        if not 是实体设备:
            return
        shell文本 = " ".join(参数[参数.index("shell") + 1:])
        if self._实体设备禁止命令模式.search(shell文本):
            raise ADB错误(
                f"安全保护已拦截实体手机系统设置命令：{shell文本}；"
                "实体手机只允许截图、启动 CoC 和在 CoC 内操作，绝不修改分辨率、DPI 或系统设置。"
            )

    @staticmethod
    def _解析BlueStacks属性输出(文本: str) -> bool:
        """从 ``getprop`` 输出识别明确的 BlueStacks 特征，绝不放宽普通三星真机。"""
        内容 = str(文本 or "")
        for 匹配 in re.finditer(
            r"(?mi)^\s*\[ro\.bluestacks\.[^\]]*\]\s*:\s*\[([^\]]*)\]",
            内容,
        ):
            if 匹配.group(1).strip():
                return True
        for 匹配 in re.finditer(r"(?mi)^\s*ro\.bluestacks\.[^=\s]+\s*=\s*(\S+)", 内容):
            if 匹配.group(1).strip():
                return True
        for 匹配 in re.finditer(
            r"(?mi)^\s*\[ro\.product\.brand\]\s*:\s*\[([^\]]*)\]",
            内容,
        ):
            if "bluestacks" in 匹配.group(1).lower():
                return True
        for 匹配 in re.finditer(r"(?mi)^\s*ro\.product\.brand\s*=\s*(\S+)", 内容):
            if "bluestacks" in 匹配.group(1).lower():
                return True
        return False

    @classmethod
    def 清除BlueStacks探测缓存(cls, 序列号: str | None = None) -> None:
        """清理 BlueStacks 只读探测缓存；传入序列号时仅清理该设备。"""
        目标序列号 = str(序列号 or "").strip().lower()
        with cls._BlueStacks探测缓存锁:
            if not 目标序列号:
                cls._BlueStacks探测缓存.clear()
                return
            待删 = [键 for 键 in cls._BlueStacks探测缓存 if 键[1] == 目标序列号]
            for 键 in 待删:
                cls._BlueStacks探测缓存.pop(键, None)

    @staticmethod
    def _BlueStacks探测缓存键(
            adb路径: str,
            序列号: str,
            描述: str = "",
    ) -> tuple[str, str, str]:
        return (
            os.path.normcase(os.path.abspath(str(adb路径 or ""))),
            str(序列号 or "").strip().lower(),
            str(描述 or "").strip(),
        )

    @classmethod
    def _清理离线BlueStacks探测缓存(
            cls,
            adb路径: str,
            设备列表: Iterable[ADB设备信息],
    ) -> None:
        """移除已不在当前在线列表或描述已变化的缓存项，避免端口复用误判。"""
        规范adb路径 = os.path.normcase(os.path.abspath(str(adb路径 or "")))
        在线集合 = {
            (设备.序列号.strip().lower(), 设备.描述.strip())
            for 设备 in 设备列表
            if 设备.状态 == "device"
        }
        with cls._BlueStacks探测缓存锁:
            待删 = [
                键 for 键 in cls._BlueStacks探测缓存
                if 键[0] == 规范adb路径 and (键[1], 键[2]) not in 在线集合
            ]
            for 键 in 待删:
                cls._BlueStacks探测缓存.pop(键, None)

    @classmethod
    def _探测BlueStacks设备(
            cls,
            adb路径: str,
            序列号: str,
            runner: Callable = subprocess.run,
            *,
            描述: str = "",
            使用缓存: bool = True,
    ) -> bool:
        """仅对本机 5555-5585 端口做只读 BlueStacks 白名单判定。"""
        信息 = ADB设备信息(序列号, "device", 描述)
        if not 信息.是本机BlueStacks候选端口:
            return False
        缓存键 = cls._BlueStacks探测缓存键(adb路径, 序列号, 描述)
        当前时间 = time.monotonic()
        if 使用缓存:
            with cls._BlueStacks探测缓存锁:
                缓存项 = cls._BlueStacks探测缓存.get(缓存键)
                if 缓存项 is not None:
                    缓存判定, 缓存时间 = 缓存项
                    if 当前时间 - 缓存时间 < cls._BlueStacks探测缓存秒数:
                        return 缓存判定
                    cls._BlueStacks探测缓存.pop(缓存键, None)
        startupinfo = None
        creationflags = 0
        if os.name == "nt":
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        def 执行探测(参数: list[str]) -> tuple[int, str, str]:
            命令 = cls.构造设备命令(adb路径, 序列号, 参数)
            结果 = runner(
                命令,
                capture_output=True,
                timeout=5,
                check=False,
                startupinfo=startupinfo,
                creationflags=creationflags,
                env=cls._ADB子进程环境(),
            )
            stdout = 结果.stdout or b""
            stderr = 结果.stderr or b""
            if isinstance(stdout, bytes):
                stdout = stdout.decode("utf-8", errors="replace")
            if isinstance(stderr, bytes):
                stderr = stderr.decode("utf-8", errors="replace")
            return int(getattr(结果, "returncode", 1)), str(stdout), str(stderr)

        def 写入缓存(判定: bool) -> bool:
            if 使用缓存:
                with cls._BlueStacks探测缓存锁:
                    cls._BlueStacks探测缓存[缓存键] = (判定, time.monotonic())
            return 判定

        getprop成功 = False
        try:
            返回码, 输出, _ = 执行探测(["shell", "getprop"])
            getprop成功 = 返回码 == 0
            if getprop成功 and cls._解析BlueStacks属性输出(输出):
                return 写入缓存(True)
        except (ADB错误, OSError, subprocess.TimeoutExpired):
            return False

        try:
            返回码, 输出, 错误 = 执行探测(["shell", "ls", "/data/.bluestacks.prop"])
            合并低 = f"{输出}\n{错误}".lower()
            if (
                返回码 == 0
                and "/data/.bluestacks.prop" in 输出
                and "no such file" not in 合并低
                and "permission denied" not in 合并低
            ):
                return 写入缓存(True)
            if getprop成功 and (
                返回码 == 0
                or "no such file" in 合并低
                or "permission denied" in 合并低
            ):
                return 写入缓存(False)
        except (ADB错误, OSError, subprocess.TimeoutExpired):
            return False
        return False

    @classmethod
    def 扫描设备(
            cls,
            adb路径: str = "",
            runner: Callable = subprocess.run,
            自动检测路径: bool = True,
    ) -> list[ADB设备信息]:
        临时适配器 = cls(
            adb路径,
            "_scan_placeholder",
            runner=runner,
            自动检测路径=自动检测路径,
        )
        命令 = [临时适配器.adb路径, "devices", "-l"]
        startupinfo = None
        creationflags = 0
        if os.name == "nt":
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            结果 = runner(命令, capture_output=True, timeout=10, check=False,
                          startupinfo=startupinfo, creationflags=creationflags,
                          env=cls._ADB子进程环境())
        except (FileNotFoundError, subprocess.TimeoutExpired) as 异常:
            raise ADB错误(f"扫描 ADB 设备失败：{异常}") from 异常
        if 结果.returncode:
            错误 = (结果.stderr or b"")
            if isinstance(错误, bytes):
                错误 = 错误.decode("utf-8", errors="replace")
            raise ADB错误(str(错误).strip() or "扫描 ADB 设备失败")
        输出 = 结果.stdout or ""
        if isinstance(输出, bytes):
            输出 = 输出.decode("utf-8", errors="replace")
        设备列表 = 解析ADB设备列表(输出)
        cls._清理离线BlueStacks探测缓存(临时适配器.adb路径, 设备列表)
        结果列表: list[ADB设备信息] = []
        for 设备 in 设备列表:
            if (
                设备.状态 == "device"
                and 设备.疑似实体设备
                and 设备.是本机BlueStacks候选端口
                and cls._探测BlueStacks设备(
                    临时适配器.adb路径,
                    设备.序列号,
                    runner=runner,
                    描述=设备.描述,
                )
            ):
                结果列表.append(ADB设备信息(设备.序列号, 设备.状态, 设备.描述, 已确认模拟器=True))
            else:
                结果列表.append(设备)
        return 结果列表

    @classmethod
    def 自动选择游戏设备(
            cls,
            adb路径: str = "",
            包名: str = "com.supercell.clashofclans",
            runner: Callable = subprocess.run,
            自动检测路径: bool = True,
            允许实体设备: bool = False,
    ) -> ADB设备信息:
        """在未保存 serial 时安全选择当前运行目标游戏的设备。

        默认只允许状态为 ``device`` 且不像实体手机的设备参与候选；仅当显式传入
        ``允许实体设备=True`` 时才放行实体手机。候选评分依次考虑目标包是否已安装、
        目标包是否在前台。若最高分并列则拒绝自动选择，避免把输入发到另一台设备；
        调用方可以让用户在连接页手动确认。
        """
        已解析路径 = cls.解析ADB路径(
            adb路径,
            自动检测=自动检测路径,
            允许实体设备=允许实体设备,
        )
        设备列表 = cls.扫描设备(
            已解析路径,
            runner=runner,
            自动检测路径=False,
        )
        候选 = [
            设备 for 设备 in 设备列表
            if 设备.状态 == "device" and (允许实体设备 or not 设备.疑似实体设备)
        ]
        if not 候选:
            可用 = "、".join(设备.显示文本 for 设备 in 设备列表) or "无"
            raise ADB错误(
                f"没有可自动绑定的模拟器；当前 ADB 设备：{可用}。"
                "请在连接页确认模拟器已启动并开启 ADB 调试。"
            )

        评估 = cls.评估游戏设备(已解析路径, 候选, 包名, runner)
        if not 评估:
            raise ADB错误(
                f"无法在候选模拟器上确认游戏包 {包名}；"
                "请在连接页手动扫描并选择设备。"
            )
        最高分 = 评估[0].评分
        最佳 = [项.设备 for 项 in 评估 if 项.评分 == 最高分]
        if len(最佳) != 1 or 最高分 <= 0:
            并列 = "、".join(设备.显示文本 for 设备 in 最佳)
            raise ADB错误(
                f"自动检测到多个可能的 CoC 模拟器，无法安全选择：{并列}。"
                "请在连接页手动选择并确认目标。"
            )
        return 最佳[0]

    @classmethod
    def 评估游戏设备(
            cls,
            已解析路径: str,
            候选: list[ADB设备信息],
            包名: str = "com.supercell.clashofclans",
            runner: Callable = subprocess.run,
    ) -> list[游戏设备评估]:
        """对候选设备逐台检查游戏是否安装、是否在前台，按评分从高到低返回。

        同一台模拟器的多个 ADB 别名（网络 serial 与 emulator-*）按 guest
        身份合并，只保留一条。无法通信的设备直接跳过。
        """
        def 解码(值) -> str:
            if isinstance(值, bytes):
                return 值.decode("utf-8", errors="replace")
            return str(值 or "")

        评分结果 = []
        for 设备 in 候选:
            适配器 = cls(
                已解析路径,
                设备.序列号,
                runner=runner,
                自动检测路径=False,
            )
            try:
                已安装 = 包名 in 解码(
                    适配器.执行(
                        ["shell", "pm", "list", "packages", 包名],
                        timeout=5,
                    )
                )
                if 适配器._是MuMu连接():
                    前台文本 = 解码(适配器._获取MuMu窗口状态())
                    当前前台 = (
                        cls._解析MuMu焦点包名(前台文本, 包名) == 包名
                    )
                else:
                    前台文本 = 解码(
                        适配器.执行(
                            ["shell", "dumpsys", "activity", "top-resumed"],
                            timeout=5,
                        )
                    )
                    当前前台 = cls._前台是否为包名(前台文本, 包名)
            except (ADB错误, OSError, subprocess.TimeoutExpired):
                continue
            评分 = (100 if 当前前台 else 0) + (10 if 已安装 else 0)
            # MuMu 有时会同时把同一实例暴露为网络 serial 和
            # emulator-* serial。读取 guest 唯一标识后再去重，避免同一
            # 台模拟器的两个别名被错误当成“两台设备”而拒绝启动。
            try:
                身份输出 = 解码(
                    适配器.执行(["shell", "getprop", "ro.serialno"], timeout=5)
                ).strip().splitlines()
            except (ADB错误, OSError, subprocess.TimeoutExpired):
                身份输出 = []
            身份 = 身份输出[0].strip() if 身份输出 else ""
            if not 身份 or 身份.startswith("package:") or 身份 in {"unknown", "null"}:
                # MuMu Android 15 的 ro.serialno 可能为空；android_id
                # 仍能稳定标识同一 guest，用于合并网络 serial 与
                # emulator-* serial 两个 ADB 别名。
                try:
                    身份输出 = 解码(
                        适配器.执行(
                            ["shell", "settings", "get", "secure", "android_id"],
                            timeout=5,
                        )
                    ).strip().splitlines()
                except (ADB错误, OSError, subprocess.TimeoutExpired):
                    身份输出 = []
                身份 = 身份输出[0].strip() if 身份输出 else ""
            if not 身份 or 身份.startswith("package:") or 身份 in {"unknown", "null"}:
                身份 = ""
            评分结果.append((评分, 设备, 身份, 已安装, 当前前台))

        去重结果: dict[str, tuple] = {}
        for 分数, 设备, 身份, 已安装, 当前前台 in 评分结果:
            分组键 = f"identity:{身份}" if 身份 else f"serial:{设备.序列号}"
            现有 = 去重结果.get(分组键)
            if 现有 is None:
                去重结果[分组键] = (分数, 设备, 已安装, 当前前台)
                continue
            现有分数, 现有设备 = 现有[0], 现有[1]
            def 序列号优先级(序列号: str) -> int:
                if re.fullmatch(r"(?:127\.0\.0\.1|localhost):\d+", 序列号):
                    try:
                        端口 = int(序列号.rsplit(":", 1)[1])
                    except (ValueError, IndexError):
                        端口 = -1
                    if 16384 <= 端口 <= 16499:
                        return 2
                if re.fullmatch(r"emulator-\d+", 序列号.lower()):
                    return 1
                return 0
            if (
                分数 > 现有分数
                or (
                    分数 == 现有分数
                    and 序列号优先级(设备.序列号) > 序列号优先级(现有设备.序列号)
                )
            ):
                去重结果[分组键] = (分数, 设备, 已安装, 当前前台)

        结果 = [
            游戏设备评估(设备=项[1], 已安装=bool(项[2]), 前台=bool(项[3]), 评分=项[0])
            for 项 in 去重结果.values()
        ]
        结果.sort(key=lambda 项: 项.评分, reverse=True)
        return 结果

    @staticmethod
    def _前台是否为包名(窗口状态文本: str, 包名: str) -> bool:
        """只按当前焦点字段判断前台应用，不扫描整个 dumpsys 历史。"""
        包名 = str(包名 or "").strip()
        if not 包名:
            return False
        # dumpsys activity/window 会同时列出后台任务栈、最近任务和历史
        # Activity。仅在当前焦点字段或 top-resumed 单行中匹配，避免
        # “后台曾打开过 CoC”把模拟器错误打成前台候选。
        当前字段 = re.compile(
            r"(?:FocusedWindows|mCurrentFocus|mFocusedApp|mResumedActivity|ResumedActivity)\s*[:=].*"
        )
        return any(
            包名 in 行 and (
                当前字段.search(行)
                or re.search(r"^\s*packageName\s*=", 行)
            )
            for 行 in str(窗口状态文本 or "").splitlines()
        )

    @classmethod
    def 连接网络设备(
            cls,
            adb路径: str,
            地址: str,
            runner: Callable = subprocess.run,
            自动检测路径: bool = True,
    ) -> str:
        地址 = (地址 or "").strip()
        匹配 = re.fullmatch(r"([^:\s]+):(\d{1,5})", 地址)
        if not 匹配 or not 1 <= int(匹配.group(2)) <= 65535:
            raise ADB错误("地址格式应为 host:port，例如 127.0.0.1:5555。")
        主机 = 匹配.group(1)
        try:
            ipaddress.ip_address(主机)
        except ValueError:
            if not re.fullmatch(r"[A-Za-z0-9.-]+", 主机):
                raise ADB错误("地址格式应为 host:port，例如 127.0.0.1:5555。")
        可执行文件 = cls.解析ADB路径(adb路径, 自动检测=自动检测路径)
        命令 = [可执行文件, "connect", 地址]
        startupinfo = None
        creationflags = 0
        if os.name == "nt":
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            结果 = runner(命令, capture_output=True, timeout=10, check=False,
                          startupinfo=startupinfo, creationflags=creationflags,
                          env=cls._ADB子进程环境())
        except (FileNotFoundError, subprocess.TimeoutExpired) as 异常:
            raise ADB错误(f"ADB 网络连接失败：{异常}") from 异常
        输出 = 结果.stdout or b""
        错误 = 结果.stderr or b""
        if isinstance(输出, bytes):
            输出 = 输出.decode("utf-8", errors="replace")
        if isinstance(错误, bytes):
            错误 = 错误.decode("utf-8", errors="replace")
        文本 = str(输出).strip() or str(错误).strip()
        if 结果.returncode or "unable" in 文本.lower() or "failed" in 文本.lower():
            raise ADB错误(文本 or "ADB 网络连接失败。")
        return 文本 or f"已连接 {地址}"

    def 设置节流场景(self, 场景: str) -> str:
        """按运行场景调整前台包名、在线确认与主机内存检查缓存窗口。

        低频等待态（如 ``战斗等待`` / ``满仓待机`` / ``安全待命`` / ``自动休息``）
        适当拉长只读缓存，减少 ``hd-adb`` / ``dumpsys`` / ``devices`` 子进程启停；
        切回活跃场景时立即失效旧缓存，保障下兵与宝石护栏实时性。
        """
        from 模块.运行节流与复盘 import 场景_活跃, 解析ADB节流配置

        原场景 = str(getattr(self, "_当前节流场景", 场景_活跃) or 场景_活跃)
        规范场景, 前台缓存秒, 在线缓存秒, 内存间隔秒 = 解析ADB节流配置(场景)
        self._当前节流场景 = 规范场景
        self._前台包名缓存有效秒数 = 前台缓存秒
        self._在线状态缓存有效秒数 = 在线缓存秒
        self._主机内存检查间隔秒 = 内存间隔秒
        if 原场景 != 场景_活跃 and 规范场景 == 场景_活跃:
            self._前台包名缓存时间 = 0.0
            self._最近在线确认时间 = 0.0
            self._主机内存检查时间 = 0.0
        return 规范场景

    def 确认在线(self, *, 强制刷新: bool = False) -> ADB设备信息:
        if not self.设备序列号:
            raise ADB错误("尚未选择设备序列号。")
        if not 强制刷新 and self._目标已验证:
            在线缓存秒 = float(getattr(self, "_在线状态缓存有效秒数", 0.0) or 0.0)
            已确认设备 = getattr(self, "_最近在线确认设备", None)
            if (
                在线缓存秒 > 0.0
                and 已确认设备 is not None
                and 已确认设备.序列号 == self.设备序列号
                and 已确认设备.状态 == "device"
            ):
                最近有效时间 = max(
                    float(getattr(self, "_最近在线确认时间", 0.0) or 0.0),
                    float(getattr(self, "_最近成功截图时间", 0.0) or 0.0),
                )
                if 最近有效时间 > 0.0 and (time.monotonic() - 最近有效时间) <= 在线缓存秒:
                    return 已确认设备
        # 每次重新确认都从当前 ADB 列表开始，不能沿用上一次成功的
        # transport 状态；模拟器重启后旧 serial 可能已经失效。
        self._标记目标未验证()
        设备列表 = self.扫描设备(
            self.adb路径,
            runner=self._runner,
            自动检测路径=self.自动检测路径,
        )
        当前设备 = next((设备 for 设备 in 设备列表 if 设备.序列号 == self.设备序列号), None)
        if 当前设备 is None:
            # 只有完全没有设备时才重置 adb server。若列表中已有其他设备，
            # 说明当前 serial 已失效；重置 server 会无谓断开仍在线的 MuMu
            # 或其他设备，必须直接报告并禁止误切换。
            if not 设备列表:
                self._重置ADB服务()
                self._连接已保存网络设备()
                设备列表 = self.扫描设备(
                    self.adb路径,
                    runner=self._runner,
                    自动检测路径=self.自动检测路径,
                )
                当前设备 = next((设备 for 设备 in 设备列表 if 设备.序列号 == self.设备序列号), None)
            elif (
                self.允许实体设备
                and self._已保存序列号是USB硬件序列号()
                and not any(re.search(r"(?:^|\s)usb:", 设备.描述 or "") for 设备 in 设备列表)
            ):
                # 列表里一台 USB 设备都没有：5038 端口的 server 很可能是
                # BlueStacks hd-adb 拉起的，它只连本机模拟器、看不到 USB 手机。
                # 用自己的 adb 重启专用 server（有全局冷却），模拟器会自动重新出现。
                self._重置ADB服务()
                设备列表 = self.扫描设备(
                    self.adb路径,
                    runner=self._runner,
                    自动检测路径=self.自动检测路径,
                )
                当前设备 = next((设备 for 设备 in 设备列表 if 设备.序列号 == self.设备序列号), None)
            elif self._是可重连网络地址(self.设备序列号):
                # 已有其他设备在线时，仅尝试重连已保存的网络地址，
                # 不重启共享的 adb server。
                self._连接已保存网络设备()
                设备列表 = self.扫描设备(
                    self.adb路径,
                    runner=self._runner,
                    自动检测路径=self.自动检测路径,
                )
                当前设备 = next((设备 for 设备 in 设备列表 if 设备.序列号 == self.设备序列号), None)
        if (
            当前设备 is None
            and self.自动检测路径
            and self._目标包名
            and not self._已保存序列号是USB硬件序列号()
        ):
            # 模拟器重启、版本升级或端口转发变化后，MuMu 可能把同一台
            # 实例重新登记成 emulator-5556 等 serial。只有在包名/前台
            # 评分能够唯一选出一台允许的设备时才自动切换，绝不按列表第一项
            # 猜测；默认模式下仍绝不触碰实体 Android 设备。
            try:
                # 自动修复只用于模拟器 serial 漂移；即使开了实体手机开关也
                # 只在模拟器里挑，绝不把输入改发到另一台实体手机。
                新设备 = self.自动选择游戏设备(
                    self.adb路径,
                    self._目标包名,
                    runner=self._runner,
                    自动检测路径=False,
                    允许实体设备=False,
                )
            except (ADB错误, OSError, subprocess.TimeoutExpired):
                新设备 = None
            if 新设备 is not None:
                旧序列号 = self.设备序列号
                self.设备序列号 = 新设备.序列号
                if 旧序列号 and 旧序列号 != self.设备序列号:
                    self.清除BlueStacks探测缓存(旧序列号)
                self._最近截图尺寸 = None
                self._MuMu连接判定 = None
                self._MuMu连接判定序列号 = ""
                self._MuMu连接判定时间 = 0.0
                self._最近有效截图显示ID = None
                self._最近有效截图显示ID时间 = 0.0
                self._最近有效输入显示ID = None
                self._最近有效输入显示ID时间 = 0.0
                self._重置截图测速状态()
                锁键 = (os.path.normcase(os.path.abspath(self.adb路径)), self.设备序列号)
                with self._设备命令锁容器锁:
                    self._命令锁 = self._设备命令锁容器.setdefault(锁键, threading.RLock())
                当前设备 = 新设备
        if 当前设备 is None:
            可用设备 = "、".join(设备.显示文本 for 设备 in 设备列表) or "无"
            if self.允许实体设备 and self._已保存序列号是USB硬件序列号():
                raise ADB错误(
                    f"实体手机 {self.设备序列号} 未出现在 CoC 专用 ADB（端口 {self.ADB服务器端口}）设备列表中；"
                    f"当前可用设备：{可用设备}。请确认手机已用数据线连接、已允许 USB 调试；"
                    "若电脑上还开着 Android Studio、scrcpy 或其它 adb 工具，它们的 adb server"
                    "（默认端口 5037）会独占 USB 手机，请先关闭（或执行 adb kill-server）再启动。"
                    "程序不会把操作发送到其他设备。"
                )
            raise ADB错误(
                f"所选设备 {self.设备序列号} 未出现在当前 ADB 设备列表中；"
                f"当前可用设备：{可用设备}。请重新扫描并选择 MuMu 模拟器，"
                "程序不会把操作发送到其他设备。"
            )
        if 当前设备.状态 != "device":
            raise ADB错误(f"所选设备状态为“{当前设备.状态}”；请检查模拟器 ADB 调试授权。")
        if 当前设备.疑似实体设备 and not self.允许实体设备:
            raise ADB错误(
                f"目标 {当前设备.序列号} 报告为实体 Android 设备（{当前设备.描述}），"
                "为避免触碰真实手机，已阻止截图和控制。请连接 MuMu、雷电或 BlueStacks 模拟器。"
            )
        self._目标已验证 = True
        self._最近在线确认设备 = 当前设备
        self._最近在线确认时间 = time.monotonic()
        return 当前设备

    def _标记目标未验证(self) -> None:
        """使下一次重试先重新扫描设备，避免复用掉线的旧 transport。

        不清空 ``_最近截图尺寸``，避免 BlueStacks Air 等原生竖屏模拟器在
        重连或命中截图缓存后退回竖屏 ``wm size`` 导致点击映射错位。
        """
        self._目标已验证 = False
        self._最近在线确认设备 = None
        self._最近在线确认时间 = 0.0
        self._屏幕尺寸 = None
        self._截图显示ID = None
        self._截图显示ID更新时间 = 0.0
        self._输入显示ID = None
        self._输入显示ID更新时间 = 0.0
        self._触摸事件设备 = None
        self._触摸事件原始尺寸 = None
        self._触摸事件更新时间 = 0.0

    def _已保存序列号是USB硬件序列号(self) -> bool:
        """USB 实体手机的 serial 是固定硬件序列号，掉线后不会换号，不做自动换设备。"""
        序列号 = str(self.设备序列号 or "").strip()
        return bool(序列号) and ":" not in 序列号 and not re.fullmatch(r"emulator-\d+", 序列号.lower())

    def _验证目标(self) -> None:
        if not self._目标已验证:
            self.确认在线()

    def 设置目标包名(self, 包名: str) -> None:
        """绑定运行期输入目标；不执行启动、切换或关闭应用。"""
        新包名 = str(包名 or "").strip()
        if 新包名 != getattr(self, "_目标包名", ""):
            self._重置截图测速状态()
        self._目标包名 = 新包名
        self._前台包名缓存 = ""
        self._前台包名缓存时间 = 0.0
        self._截图显示ID = None
        self._截图显示ID更新时间 = 0.0
        self._最近有效截图显示ID = None
        self._最近有效截图显示ID时间 = 0.0
        self._输入显示ID = None
        self._输入显示ID更新时间 = 0.0
        self._MuMu窗口状态缓存 = ""
        self._MuMu窗口状态缓存时间 = 0.0
        self._最近有效输入显示ID = None
        self._最近有效输入显示ID时间 = 0.0
        self._触摸事件设备 = None
        self._触摸事件原始尺寸 = None
        self._触摸事件更新时间 = 0.0

    def _是Mac版BlueStacks连接(self) -> bool:
        """只有 macOS 上的 BlueStacks Air 走 sendevent 双指捏合（rc179 实机验证过）。

        Windows 版 BlueStacks（hd-adb.exe）未在 sendevent 路径上验证，保持
        42291b7 之前的旧缩放路径。
        """
        if sys.platform != "darwin":
            return False
        路径 = str(self.adb路径 or "").lower().replace("\\", "/")
        if 路径.endswith(".exe"):
            return False
        return self._是BlueStacks连接()

    def _是BlueStacks连接(self) -> bool:
        """识别 BlueStacks / BlueStacks Air ADB 连接。"""
        路径 = str(self.adb路径 or "").lower().replace("\\", "/")
        可执行名 = 路径.rsplit("/", 1)[-1]
        return "bluestacks" in 路径 or 可执行名 in {"hd-adb", "hd-adb.exe"}

    def _是实体设备连接(self) -> bool:
        """当前连接是否为显式授权的实体 Android 手机。"""
        if not getattr(self, "允许实体设备", False):
            return False
        序列号 = self.设备序列号.strip().lower()
        if not 序列号:
            return False
        # USB/Wi-Fi 实体手机的 serial 绝不会是本机回环地址或 emulator-N；
        # MuMu(7555/16384+)、夜神(62001)、逍遥(21503)、BlueStacks 等一律按模拟器处理。
        if re.fullmatch(r"emulator-\d+", 序列号):
            return False
        主机 = 序列号.rsplit(":", 1)[0] if ":" in 序列号 else ""
        if 主机 in {"127.0.0.1", "localhost", "::1", "[::1]"} or 主机.startswith("127."):
            return False
        if self._是MuMu连接() or self._是BlueStacks连接():
            return False
        最近设备 = getattr(self, "_最近在线确认设备", None)
        if 最近设备 is not None:
            # 已知在线设备信息时以其实体判定为准；型号不在品牌清单里的 USB 真机
            # 由 ``usb:`` 传输标记兜底（模拟器的网络/emulator 连接没有该标记）。
            return bool(
                最近设备.疑似实体设备
                or re.search(r"(?:^|\s)usb:", str(最近设备.描述 or "").lower())
            )
        return True

    @staticmethod
    def _解析多点触控事件设备(文本: str) -> tuple[str, int, int] | None:
        """从 ``getevent -lp`` 输出中解析支持 MT Protocol-B 的触摸屏设备与原始轴上限。"""
        候选列表: list[tuple[int, str, int, int]] = []
        当前设备 = ""
        当前名称 = ""
        有槽位 = False
        有追踪ID = False
        最大X: int | None = None
        最大Y: int | None = None

        def 提交当前():
            if not 当前设备 or not 有槽位 or not 有追踪ID:
                return
            if 最大X is None or 最大Y is None or 最大X <= 0 or 最大Y <= 0:
                return
            名称小写 = 当前名称.lower()
            优先级 = 0
            if "bluestacks" in 名称小写 and "touch" in 名称小写:
                优先级 = 3
            elif "touch" in 名称小写:
                优先级 = 2
            else:
                优先级 = 1
            候选列表.append((优先级, 当前设备, 最大X, 最大Y))

        for 原始行 in (文本 or "").splitlines():
            行 = 原始行.strip()
            匹配设备 = re.match(r"^add device \d+:\s*(/dev/input/event\d+)$", 行)
            if 匹配设备:
                提交当前()
                当前设备 = 匹配设备.group(1)
                当前名称 = ""
                有槽位 = False
                有追踪ID = False
                最大X = None
                最大Y = None
                continue
            if not 当前设备:
                continue
            if 行.startswith("name:"):
                当前名称 = 行.split(":", 1)[1].strip().strip('"')
                continue
            if "ABS_MT_SLOT" in 行:
                有槽位 = True
            elif "ABS_MT_TRACKING_ID" in 行:
                有追踪ID = True
            elif "ABS_MT_POSITION_X" in 行:
                匹配 = re.search(r"\bmax\s+(\d+)", 行)
                if 匹配:
                    最大X = int(匹配.group(1))
            elif "ABS_MT_POSITION_Y" in 行:
                匹配 = re.search(r"\bmax\s+(\d+)", 行)
                if 匹配:
                    最大Y = int(匹配.group(1))

        提交当前()
        if not 候选列表:
            return None
        候选列表.sort(key=lambda 项: 项[0], reverse=True)
        _, 设备路径, 原始宽, 原始高 = 候选列表[0]
        return 设备路径, 原始宽, 原始高

    def _获取BlueStacks触摸事件设备(self) -> tuple[str, int, int] | None:
        当前时间 = time.monotonic()
        缓存 = getattr(self, "_BlueStacks触摸设备缓存", None)
        缓存时间 = float(getattr(self, "_BlueStacks触摸设备更新时间", 0.0) or 0.0)
        if 缓存 is not None and 当前时间 - 缓存时间 < 60.0:
            return 缓存
        try:
            输出 = self.执行(["shell", "getevent", "-lp"], timeout=8).decode(
                "utf-8", errors="ignore"
            )
            解析结果 = self._解析多点触控事件设备(输出)
            if 解析结果 is not None:
                self._BlueStacks触摸设备缓存 = 解析结果
                self._BlueStacks触摸设备更新时间 = 当前时间
            return 解析结果
        except (ADB错误, ValueError, TypeError, re.error):
            return None

    @staticmethod
    def _生成通用双指缩放脚本(
        事件设备: str,
        原始宽度: int,
        原始高度: int,
        *,
        步数: int = 12,
        追踪基数: int = 1600,
        对角方向: int = 0,
    ) -> str:
        """生成单次标准 MT Protocol-B 安全中心区双指向内捏合脚本。

        - 使用 ``4294967295``（0xffffffff）替代 ``-1`` 释放 ``ABS_MT_TRACKING_ID``，
          避免 Android toybox ``sendevent`` 把 ``-1`` 当成命令行选项报错而残留触点；
        - 按 Android InputReader / ScaleGestureDetector 规范分帧注入：
          先落指 slot 0（BTN_TOUCH=1 + SYN_REPORT）再落指 slot 1（SYN_REPORT），
          双指沿安全内区对角线向内同步收拢并停留一帧，最后分帧先抬 slot 1 再抬
          slot 0 并释放 BTN_TOUCH=0，避免同帧双指落抬被游戏吞掉手势；
        - 落点严格位于安全中心内区（X: 26%..74%, Y: 28%..72% -> 44%..56%），
          避开四周 HUD 与边缘按钮，绝不触发商店/宝石点击。
        """
        if int(对角方向) % 2 == 0:
            起X1, 起Y1 = round(原始宽度 * 0.26), round(原始高度 * 0.28)
            起X2, 起Y2 = round(原始宽度 * 0.74), round(原始高度 * 0.72)
            终X1, 终Y1 = round(原始宽度 * 0.44), round(原始高度 * 0.44)
            终X2, 终Y2 = round(原始宽度 * 0.56), round(原始高度 * 0.56)
        else:
            起X1, 起Y1 = round(原始宽度 * 0.74), round(原始高度 * 0.28)
            起X2, 起Y2 = round(原始宽度 * 0.26), round(原始高度 * 0.72)
            终X1, 终Y1 = round(原始宽度 * 0.56), round(原始高度 * 0.44)
            终X2, 终Y2 = round(原始宽度 * 0.44), round(原始高度 * 0.56)
        总步数 = max(4, min(20, int(步数)))

        命令列表: list[str] = []

        def 事件(类型: int, 代码: int, 值: int):
            实值 = 4294967295 if 值 < 0 else int(值)
            命令列表.append(f"sendevent {事件设备} {类型} {代码} {实值}")

        def 同步():
            命令列表.append(f"sendevent {事件设备} 0 0 0")

        # 先安全复位 slot 0/1 与 BTN_TOUCH，防止历史残留触点干扰多指识别。
        事件(3, 47, 0)
        事件(3, 57, -1)
        事件(3, 47, 1)
        事件(3, 57, -1)
        事件(1, 330, 0)
        同步()

        # 分帧落指：slot 0 先按下触发 ACTION_DOWN，随后 slot 1 按下触发 ACTION_POINTER_DOWN。
        事件(3, 47, 0)
        事件(3, 57, int(追踪基数))
        事件(3, 53, 起X1)
        事件(3, 54, 起Y1)
        事件(1, 330, 1)
        同步()
        命令列表.append("sleep 0.02")

        事件(3, 47, 1)
        事件(3, 57, int(追踪基数) + 1)
        事件(3, 53, 起X2)
        事件(3, 54, 起Y2)
        同步()
        命令列表.append("sleep 0.03")

        for 步 in range(1, 总步数 + 1):
            比例 = 步 / 总步数
            当前X1 = round(起X1 + (终X1 - 起X1) * 比例)
            当前Y1 = round(起Y1 + (终Y1 - 起Y1) * 比例)
            当前X2 = round(起X2 + (终X2 - 起X2) * 比例)
            当前Y2 = round(起Y2 + (终Y2 - 起Y2) * 比例)
            事件(3, 47, 0)
            事件(3, 53, 当前X1)
            事件(3, 54, 当前Y1)
            事件(3, 47, 1)
            事件(3, 53, 当前X2)
            事件(3, 54, 当前Y2)
            同步()
            命令列表.append("sleep 0.02")

        # 终态短暂停留后分帧抬起：先抬 slot 1（ACTION_POINTER_UP），再抬 slot 0（ACTION_UP）。
        命令列表.append("sleep 0.02")
        事件(3, 47, 1)
        事件(3, 57, -1)
        同步()
        命令列表.append("sleep 0.015")

        事件(3, 47, 0)
        事件(3, 57, -1)
        事件(1, 330, 0)
        同步()
        return "; ".join(命令列表)

    def _是MuMu连接(self) -> bool:
        """识别 MuMu ADB；不把普通网络/USB Android 设备当成模拟器。"""
        路径 = str(self.adb路径 or "").lower().replace("\\", "/")
        序列号 = str(self.设备序列号 or "").strip()
        if "mumuplayer" in 路径 or "mumuandroiddevice" in 路径:
            return True
        if 序列号.startswith(("127.0.0.1:", "localhost:")):
            try:
                端口 = int(序列号.rsplit(":", 1)[1])
            except (ValueError, IndexError):
                端口 = -1
            if 16384 <= 端口 <= 16499:
                return True

        # MuMu Android 15 可能把网络 serial 别名成 emulator-5556；其
        # dumpsys display 仍会暴露 mumuscreen 物理显示层。只对 emulator-*
        # 且使用标准 adb/adb.exe 可执行文件时查询，并缓存结果，兼容 macOS/POSIX
        # 无 .exe 后缀的 adb，同时避免测试桩或非 adb 路径误触发探测。
        可执行名 = 路径.rsplit("/", 1)[-1]
        if (
            可执行名 not in {"adb", "adb.exe"}
            or not re.fullmatch(r"emulator-\d+", 序列号, flags=re.IGNORECASE)
        ):
            return False
        当前时间 = time.monotonic()
        if (
            self._MuMu连接判定序列号 == 序列号
            and self._MuMu连接判定 is not None
            and 当前时间 - self._MuMu连接判定时间 < self._MuMu连接判定缓存秒数
        ):
            return bool(self._MuMu连接判定)
        判定 = False
        try:
            输出 = self.执行(["shell", "dumpsys", "display"], timeout=8)
            if isinstance(输出, bytes):
                输出 = 输出.decode("utf-8", errors="replace")
            判定 = "mumuscreen" in str(输出).lower()
        except (ADB错误, OSError, subprocess.TimeoutExpired):
            判定 = False
        self._MuMu连接判定序列号 = 序列号
        self._MuMu连接判定 = 判定
        self._MuMu连接判定时间 = 当前时间
        return 判定

    @staticmethod
    def _解析MuMu物理显示ID(显示输出: str, 逻辑显示ID: str) -> str | None:
        """把 Android logical display 映射为 MuMu ``screencap -d`` 的 ID。

        Android 15 的 ``dumpsys display`` 格式和旧版不同：旧版通常有
        ``mPrimaryDisplayDevice=...(local:...)``，新版则把映射放在
        ``mViewports`` 的 ``DisplayViewport`` 中。两种格式都支持，避免
        在多显示 MuMu 中误截到启动器的主屏。
        """
        文本 = str(显示输出 or "")
        逻辑显示ID = str(逻辑显示ID or "").strip()
        if not 逻辑显示ID:
            return None

        # Android 15/MuMu 当前格式，例如：
        # DisplayViewport{..., displayId=6, uniqueId='local:4619827203584079877', ...}
        for 匹配 in re.finditer(r"DisplayViewport\{([^}]*)\}", 文本, flags=re.S):
            内容 = 匹配.group(1)
            逻辑匹配 = re.search(r"\bdisplayId\s*=\s*(\d+)", 内容)
            物理匹配 = re.search(r"\buniqueId\s*=\s*['\"]local:(\d+)", 内容)
            if 逻辑匹配 and 物理匹配 and 逻辑匹配.group(1) == 逻辑显示ID:
                return 物理匹配.group(1)

        # 兼容旧版 dumpsys display 输出。
        模式 = rf"mDisplayId={re.escape(逻辑显示ID)}\b.*?mPrimaryDisplayDevice=.*?\(local:(\d+)\)"
        匹配 = re.search(模式, 文本, flags=re.S)
        return 匹配.group(1) if 匹配 else None

    @staticmethod
    def _解析MuMu截图逻辑显示ID(窗口输出: str, 目标包名: str = "") -> str | None:
        """解析只供截图使用的游戏 display；不用于授权触控输入。

        MuMu 维护或重连画面可能保留 CoC 的 FocusedApplications 和独立
        游戏显示层，同时把 FocusedWindows 焦点交给启动器。截图可以继续
        读取该游戏层以识别维护状态；输入仍必须单独通过真实焦点校验。
        """
        文本 = str(窗口输出 or "")
        目标包名 = str(目标包名 or "").strip()
        if not 目标包名:
            return None

        if re.search(r"(?m)^\s*FocusedWindows:\s*$", 文本):
            焦点 = ADB设备操作类._解析MuMu输入焦点(文本)
            if 焦点 and 焦点[1] == 目标包名:
                return 焦点[0]

            区段 = re.search(
                r"(?ms)^\s*FocusedApplications:\s*\n(.*?)(?=^\s*[A-Za-z][A-Za-z0-9 _-]*:\s*$|\Z)",
                文本,
            )
            if not 区段:
                return None
            for 行 in 区段.group(1).splitlines():
                匹配 = re.search(
                    r"\bdisplayId\s*=\s*(\d+)\s*,\s*name\s*=\s*['\"]([^'\"]*)",
                    行,
                )
                if not 匹配:
                    continue
                逻辑ID, 名称 = 匹配.groups()
                if re.search(
                    rf"(?<![A-Za-z0-9_.$-]){re.escape(目标包名)}(?:/|\b)",
                    名称,
                ):
                    return 逻辑ID
            return None

        # 旧版 MuMu 输出仍按原来的 display 分块规则解析。
        return ADB设备操作类._解析MuMu逻辑显示ID(文本, 目标包名)

    def _获取MuMu截图显示ID(self) -> str | None:
        """返回当前前台应用所在 MuMu 虚拟显示的 SurfaceFlinger ID。"""
        当前时间 = time.monotonic()
        # 已明确收到 ``Can't find service: display/window`` 时，不能因为
        # 最近一次缓存尚未过期而把截图发到失效层。
        if self._MuMu显示服务仍缺失():
            self._截图显示ID = None
            return None
        # 失败结果不能在3秒缓存；MuMu 战斗过渡时 dumpsys window/display
        # 可能短暂返回空内容，缓存 None 会让这一帧之后的所有截图都失败。
        if self._截图显示ID and 当前时间 - self._截图显示ID更新时间 < 3.0:
            return self._截图显示ID
        上次有效显示ID = self._截图显示ID or self._最近有效截图显示ID
        上次有效时间 = (
            self._截图显示ID更新时间
            if self._截图显示ID
            else self._最近有效截图显示ID时间
        )
        for 尝试次数 in range(3):
            self._截图显示ID更新时间 = time.monotonic()
            try:
                选中逻辑ID = self._获取MuMu输入显示ID()
                if not 选中逻辑ID:
                    self._输入显示ID更新时间 = 0.0
                    窗口输出 = self._获取MuMu窗口状态()
                    选中逻辑ID = self._解析MuMu截图逻辑显示ID(
                        窗口输出 or "", self._目标包名
                    )
                if not 选中逻辑ID:
                    raise ADB错误("暂未确认 CoC 的 MuMu 截图显示层")

                显示输出 = self.执行(["shell", "dumpsys", "display"], timeout=8)
                if isinstance(显示输出, bytes):
                    显示输出 = 显示输出.decode("utf-8", errors="replace")
                if self._是MuMu显示服务缺失错误(显示输出):
                    raise ADB错误(str(显示输出).strip())
                self._MuMu显示服务缺失时间 = 0.0
                物理ID = self._解析MuMu物理显示ID(str(显示输出), 选中逻辑ID)
                if 物理ID:
                    self._截图显示ID = 物理ID
                    self._最近有效截图显示ID = 物理ID
                    self._最近有效截图显示ID时间 = time.monotonic()
                    return 物理ID
                raise ADB错误(f"MuMu display {选中逻辑ID} 暂无可用物理显示层")
            except (ADB错误, ValueError, TypeError, re.error) as 异常:
                # 仅截图允许短暂沿用上一次已确认的物理 display；它不参与
                # input 坐标。这样窗口 dumpsys 抖动不会把战斗流程直接打死，
                # 但新建连接/长期失效时仍然 fail-closed，不回退到 display 0。
                self._截图显示ID = 上次有效显示ID
                self._输入显示ID更新时间 = 0.0
                if self._是MuMu显示服务缺失错误(异常):
                    self._MuMu显示服务缺失时间 = time.monotonic()
                    self._最近有效截图显示ID = None
                    self._最近有效截图显示ID时间 = 0.0
                if self._MuMu显示服务仍缺失():
                    self._最近有效截图显示ID = None
                    self._最近有效截图显示ID时间 = 0.0
                    break
                if 尝试次数 < 2:
                    time.sleep(0.12 * (尝试次数 + 1))
        if self._MuMu显示服务仍缺失():
            self._截图显示ID = None
            return None
        if (
            上次有效显示ID
            and 上次有效时间
            and time.monotonic() - 上次有效时间 <= self._显示层缓存有效秒数
        ):
            self._截图显示ID = 上次有效显示ID
            self._截图显示ID更新时间 = 上次有效时间
            return 上次有效显示ID
        self._截图显示ID = None
        return None

    @staticmethod
    def _解析MuMu逻辑显示ID(窗口输出: str, 目标包名: str = "") -> str | None:
        """从 MuMu 多显示状态中选出目标应用所在的逻辑 display ID。"""
        目标包名 = str(目标包名 or "").strip()
        if re.search(r"(?m)^\s*FocusedWindows:\s*$", str(窗口输出 or "")):
            焦点 = ADB设备操作类._解析MuMu输入焦点(窗口输出)
            if not 焦点:
                return None
            逻辑ID, 包名 = 焦点
            if 目标包名 and 包名 != 目标包名:
                return None
            return 逻辑ID
        # MuMu Android 15 的 window service dump 可能令 system_server 崩溃。
        # 保留解析旧版缓存/诊断文本的兼容，但不再调用完整活动栈查询。
        活动分块 = re.split(
            r"\n\s*Display #(\d+) \(activities from top to bottom\):",
            "\n" + str(窗口输出 or ""),
        )
        if len(活动分块) > 1:
            for 序号 in range(1, len(活动分块), 2):
                逻辑ID = 活动分块[序号]
                内容 = 活动分块[序号 + 1]
                if any(
                    目标包名 in 行
                    for 行 in 内容.splitlines()
                    if "topResumedActivity=" in 行
                ) and 目标包名:
                    return 逻辑ID
            return None
        目标逻辑ID = None
        候选逻辑ID = []
        分块 = re.split(r"\n\s*Display:\s*mDisplayId=", "\n" + str(窗口输出 or ""))
        for 块 in 分块[1:]:
            匹配 = re.match(r"(\d+)", 块)
            if not 匹配:
                continue
            逻辑ID = 匹配.group(1)
            # 游戏 display 可能没有 mCurrentFocus，但 mFocusedApp 会指向
            # CoC；两者都不看会错误选中 MuMu 启动器 display 0。
            有窗口焦点 = bool(re.search(r"mCurrentFocus=(?!null\b)", 块))
            有应用焦点 = bool(re.search(r"mFocusedApp=(?!null\b)", 块))
            if 有窗口焦点 or 有应用焦点:
                候选逻辑ID.append(逻辑ID)
                if 目标包名 and 目标包名 in 块:
                    目标逻辑ID = 逻辑ID
        return 目标逻辑ID or (候选逻辑ID[-1] if 候选逻辑ID else None)

    def _获取MuMu输入显示ID(self) -> str | None:
        """返回 ``input -d`` 使用的逻辑 display ID。"""
        当前时间 = time.monotonic()
        if self._MuMu显示服务仍缺失():
            self._输入显示ID = None
            return None
        if self._输入显示ID and 当前时间 - self._输入显示ID更新时间 < 3.0:
            return self._输入显示ID
        self._输入显示ID更新时间 = 当前时间
        try:
            窗口输出 = self._获取MuMu窗口状态()
            if 窗口输出 is None:
                raise ADB错误("暂未取得 MuMu 窗口显示状态")
            if self._是MuMu显示服务缺失错误(窗口输出):
                raise ADB错误(str(窗口输出).strip())
            self._MuMu显示服务缺失时间 = 0.0
            self._输入显示ID = self._解析MuMu逻辑显示ID(窗口输出, self._目标包名)
            if self._输入显示ID:
                self._最近有效输入显示ID = self._输入显示ID
                self._最近有效输入显示ID时间 = time.monotonic()
                return self._输入显示ID
        except (ADB错误, ValueError, TypeError, re.error) as 异常:
            self._输入显示ID = None
            if self._是MuMu显示服务缺失错误(异常):
                self._MuMu显示服务缺失时间 = time.monotonic()
                self._最近有效输入显示ID = None
                self._最近有效输入显示ID时间 = 0.0
        # MuMu 转场时窗口焦点字段可能暂时为空。输入路径仍会通过
        # _验证输入前台 检查目标包名，因此在短时窗口内复用最近映射不
        # 会把触控发送到启动器；超过窗口则继续 fail-closed。
        if (
            self._最近有效输入显示ID
            and self._最近有效输入显示ID时间
            and 当前时间 - self._最近有效输入显示ID时间 <= self._显示层缓存有效秒数
        ):
            self._输入显示ID = self._最近有效输入显示ID
            self._输入显示ID更新时间 = self._最近有效输入显示ID时间
            return self._输入显示ID
        return None

    @staticmethod
    def _是MuMu显示服务缺失错误(异常: BaseException) -> bool:
        """判断 dumpsys 明确报告 Android display/window 服务不存在。"""
        文本 = str(异常 or "").lower()
        return "can't find service: display" in 文本 or "can't find service: window" in 文本

    def _MuMu显示服务仍缺失(self) -> bool:
        时间 = float(getattr(self, "_MuMu显示服务缺失时间", 0.0) or 0.0)
        return bool(
            时间
            and time.monotonic() - 时间 < float(self._MuMu显示服务缺失冷却秒数)
        )

    def 获取目标显示ID(self) -> str | None:
        """返回当前 CoC 输入/点击使用的逻辑 display ID，供状态日志使用。"""
        if not self._是MuMu连接():
            return None
        return self._获取MuMu输入显示ID()

    def _输入显示参数(self) -> list[str]:
        """生成 ``input`` 的 display 参数；非 MuMu 保持系统默认行为。"""
        if not self._是MuMu连接():
            return []
        显示ID = self._获取MuMu输入显示ID()
        if not 显示ID:
            raise ADB错误(
                "未确认 CoC 所在的 MuMu 输入显示层，已拒绝发送无 display 输入。"
            )
        return ["-d", 显示ID]

    @staticmethod
    def _解析MuMu触摸事件设备(输入状态: str, 逻辑显示ID: str) -> str | None:
        """从 ``dumpsys input`` 找到指定 MuMu display 对应的触摸 event。"""
        文本 = str(输入状态 or "")
        逻辑显示ID = str(逻辑显示ID or "").strip()
        if not 文本 or not 逻辑显示ID:
            return None

        # Event Hub State 先给出 hub id 到 /dev/input/eventN 的映射。
        hub到路径: dict[str, str] = {}
        行列表 = 文本.splitlines()
        for 索引, 行 in enumerate(行列表):
            匹配 = re.match(r"^\s*(\d+):\s+Xiaomi Touchscreen\s*$", 行)
            if not 匹配:
                continue
            for 后续 in 行列表[索引 + 1:索引 + 12]:
                路径匹配 = re.match(r"^\s*Path:\s+(/dev/input/event\d+)\s*$", 后续)
                if 路径匹配:
                    hub到路径[匹配.group(1)] = 路径匹配.group(1)
                    break

        # Input Reader State 把 hub id 和逻辑 display 关联起来。
        设备块列表 = re.finditer(
            r"(?ms)^\s*Device\s+\d+:\s+Xiaomi Touchscreen.*?"
            r"(?=^\s*Device\s+\d+:|\Z)",
            文本,
        )
        for 设备块 in 设备块列表:
            内容 = 设备块.group(0)
            显示匹配 = re.search(
                r"Viewport INTERNAL:\s*displayId=(\d+)", 内容
            )
            hub匹配 = re.search(
                r"EventHub Devices:\s*\[\s*(\d+)\s*\]", 内容
            )
            if (
                显示匹配
                and hub匹配
                and 显示匹配.group(1) == 逻辑显示ID
                and hub匹配.group(1) in hub到路径
            ):
                return hub到路径[hub匹配.group(1)]
        return None

    def _获取MuMu触摸事件设备(self) -> tuple[str, int, int] | None:
        """返回 CoC display 对应的触摸设备和原始轴尺寸。"""
        当前时间 = time.monotonic()
        if (
            self._触摸事件设备
            and self._触摸事件原始尺寸
            and 当前时间 - self._触摸事件更新时间 < 30.0
        ):
            return (
                self._触摸事件设备,
                self._触摸事件原始尺寸[0],
                self._触摸事件原始尺寸[1],
            )
        try:
            逻辑显示ID = self._获取MuMu输入显示ID()
            if not 逻辑显示ID:
                return None
            输入状态 = self.执行(["shell", "dumpsys", "input"], timeout=10)
            if isinstance(输入状态, bytes):
                输入状态 = 输入状态.decode("utf-8", errors="replace")
            事件设备 = self._解析MuMu触摸事件设备(str(输入状态), 逻辑显示ID)
            if not 事件设备:
                return None
            轴状态 = self.执行(["shell", "getevent", "-lp", 事件设备], timeout=8)
            if isinstance(轴状态, bytes):
                轴状态 = 轴状态.decode("utf-8", errors="replace")
            x匹配 = re.search(
                r"ABS_MT_POSITION_X\s*:.*?\bmax\s+(\d+)", str(轴状态)
            )
            y匹配 = re.search(
                r"ABS_MT_POSITION_Y\s*:.*?\bmax\s+(\d+)", str(轴状态)
            )
            if not x匹配 or not y匹配:
                return None
            原始尺寸 = (int(x匹配.group(1)), int(y匹配.group(1)))
            if 原始尺寸[0] <= 0 or 原始尺寸[1] <= 0:
                return None
            self._触摸事件设备 = 事件设备
            self._触摸事件原始尺寸 = 原始尺寸
            self._触摸事件更新时间 = 当前时间
            return 事件设备, 原始尺寸[0], 原始尺寸[1]
        except (ADB错误, ValueError, TypeError, re.error):
            return None

    @staticmethod
    def _生成MuMu缩放脚本(
            事件设备: str,
            原始宽度: int,
            原始高度: int,
            屏幕宽度: int,
            屏幕高度: int,
            次数: int,
    ) -> str:
        """生成 MuMu 触摸屏 protocol-B 的双指向内手势。"""
        # CoC 在模拟器中使用双指捏合缩小视野；MuMu 的触摸轴通常是
        # 720×1280 竖向，而游戏 display 是 1280×720 横向，需要按
        # Rotation270 做坐标转换。非该布局时退回线性缩放。
        def 转原始坐标(x: float, y: float) -> tuple[int, int]:
            if 原始宽度 == 屏幕高度 and 原始高度 == 屏幕宽度:
                原始x = 原始宽度 - round(y * 原始宽度 / max(1, 屏幕高度))
                原始y = round(x * 原始高度 / max(1, 屏幕宽度))
            else:
                原始x = round(x * 原始宽度 / max(1, 屏幕宽度))
                原始y = round(y * 原始高度 / max(1, 屏幕高度))
            return (
                max(0, min(原始宽度, 原始x)),
                max(0, min(原始高度, 原始y)),
            )

        def 事件(类型: int, 代码: int, 值: int):
            命令列表.append(f"sendevent {事件设备} {类型} {代码} {值}")

        def 同步():
            命令列表.append(f"sendevent {事件设备} 0 0 0")

        命令列表: list[str] = []
        中心x, 中心y = 屏幕宽度 / 2, 屏幕高度 / 2
        # 起点较远、终点靠近中心，保证一次手势就能明显拉远。
        起点1 = 转原始坐标(中心x - 屏幕宽度 * 0.15, 中心y - 屏幕高度 * 0.15)
        起点2 = 转原始坐标(中心x + 屏幕宽度 * 0.15, 中心y + 屏幕高度 * 0.15)
        终点1 = 转原始坐标(中心x - 屏幕宽度 * 0.055, 中心y - 屏幕高度 * 0.055)
        终点2 = 转原始坐标(中心x + 屏幕宽度 * 0.055, 中心y + 屏幕高度 * 0.055)
        步数 = 16
        手势次数 = max(1, min(3, int(次数)))

        for 手势序号 in range(手势次数):
            追踪ID1, 追踪ID2 = 100 + 手势序号 * 2, 101 + 手势序号 * 2
            事件(1, 330, 1)  # BTN_TOUCH down
            事件(1, 325, 1)  # BTN_TOOL_FINGER down
            事件(3, 47, 0)  # ABS_MT_SLOT 0
            事件(3, 57, 追踪ID1)
            事件(3, 53, 起点1[0])
            事件(3, 54, 起点1[1])
            事件(3, 47, 1)  # ABS_MT_SLOT 1
            事件(3, 57, 追踪ID2)
            事件(3, 53, 起点2[0])
            事件(3, 54, 起点2[1])
            同步()

            for 步 in range(1, 步数 + 1):
                比例 = 步 / 步数
                点1 = (
                    round(起点1[0] + (终点1[0] - 起点1[0]) * 比例),
                    round(起点1[1] + (终点1[1] - 起点1[1]) * 比例),
                )
                点2 = (
                    round(起点2[0] + (终点2[0] - 起点2[0]) * 比例),
                    round(起点2[1] + (终点2[1] - 起点2[1]) * 比例),
                )
                事件(3, 47, 0)
                事件(3, 53, 点1[0])
                事件(3, 54, 点1[1])
                事件(3, 47, 1)
                事件(3, 53, 点2[0])
                事件(3, 54, 点2[1])
                同步()
                命令列表.append("sleep 0.02")

            事件(3, 47, 0)
            事件(3, 57, -1)
            事件(3, 47, 1)
            事件(3, 57, -1)
            事件(1, 325, 0)
            事件(1, 330, 0)
            同步()
            if 手势序号 + 1 < 手势次数:
                命令列表.append("sleep 0.08")
        return "; ".join(命令列表)

    @staticmethod
    def _MuMu原始触摸坐标(
            x: float,
            y: float,
            屏幕宽度: int,
            屏幕高度: int,
            原始宽度: int,
            原始高度: int,
    ) -> tuple[int, int]:
        """把 CoC 画布坐标转换为 MuMu 触摸 event 的原始坐标。

        MuMu 当前多显示实例的截图是横向 1280×720，但 Xiaomi
        Touchscreen event 仍报告为旋转后的 720×1280。直接执行
        ``input -d`` 在这类 organized display 上不会把触摸送进游戏；
        这里沿用拉远视距已经验证过的 protocol-B 坐标变换。
        """
        if 原始宽度 == 屏幕高度 and 原始高度 == 屏幕宽度:
            原始x = 原始宽度 - round(float(y) * 原始宽度 / max(1, 屏幕高度))
            原始y = round(float(x) * 原始高度 / max(1, 屏幕宽度))
        else:
            原始x = round(float(x) * 原始宽度 / max(1, 屏幕宽度))
            原始y = round(float(y) * 原始高度 / max(1, 屏幕高度))
        return (
            max(0, min(原始宽度, 原始x)),
            max(0, min(原始高度, 原始y)),
        )

    @staticmethod
    def _生成MuMu单指触控脚本(
            事件设备: str,
            原始宽度: int,
            原始高度: int,
            屏幕宽度: int,
            屏幕高度: int,
            点位: Iterable[tuple[int, int]],
            间隔毫秒: int = 0,
            长按毫秒: int = 0,
    ) -> str:
        """生成 MuMu display 专属的单指点击/长按脚本。"""
        坐标列表 = [
            ADB设备操作类._MuMu原始触摸坐标(
                x, y, 屏幕宽度, 屏幕高度, 原始宽度, 原始高度
            )
            for x, y in 点位
        ]
        命令列表: list[str] = []
        间隔毫秒 = max(0, min(80, int(间隔毫秒)))
        if len(坐标列表) > 1:
            间隔毫秒 = max(40, 间隔毫秒)
        长按毫秒 = max(0, min(1500, int(长按毫秒)))

        for 序号, (x, y) in enumerate(坐标列表):
            追踪ID = 100 + 序号
            命令列表.extend([
                f"sendevent {事件设备} 1 330 1",
                f"sendevent {事件设备} 1 325 1",
                f"sendevent {事件设备} 3 47 0",
                f"sendevent {事件设备} 3 57 {追踪ID}",
                f"sendevent {事件设备} 3 53 {x}",
                f"sendevent {事件设备} 3 54 {y}",
                f"sendevent {事件设备} 0 0 0",
            ])
            if 长按毫秒:
                命令列表.append(f"sleep {长按毫秒 / 1000:.3f}")
            命令列表.extend([
                f"sendevent {事件设备} 3 57 -1",
                f"sendevent {事件设备} 1 325 0",
                f"sendevent {事件设备} 1 330 0",
                f"sendevent {事件设备} 0 0 0",
            ])
            if 序号 + 1 < len(坐标列表) and 间隔毫秒:
                命令列表.append(f"sleep {间隔毫秒 / 1000:.3f}")
        return "; ".join(命令列表)

    @staticmethod
    def _生成MuMu滑动脚本(
            事件设备: str,
            原始宽度: int,
            原始高度: int,
            屏幕宽度: int,
            屏幕高度: int,
            起点: tuple[int, int],
            终点: tuple[int, int],
            时长毫秒: int,
    ) -> str:
        """生成 MuMu display 专属的一指滑动脚本。"""
        步数 = max(4, min(16, round(max(1, int(时长毫秒)) / 35)))
        点位 = []
        for 序号 in range(步数 + 1):
            比例 = 序号 / 步数
            点位.append((
                round(起点[0] + (终点[0] - 起点[0]) * 比例),
                round(起点[1] + (终点[1] - 起点[1]) * 比例),
            ))
        命令列表: list[str] = []
        原始点位 = [
            ADB设备操作类._MuMu原始触摸坐标(
                x, y, 屏幕宽度, 屏幕高度, 原始宽度, 原始高度
            )
            for x, y in 点位
        ]
        起始x, 起始y = 原始点位[0]
        命令列表.extend([
            f"sendevent {事件设备} 1 330 1",
            f"sendevent {事件设备} 1 325 1",
            f"sendevent {事件设备} 3 47 0",
            f"sendevent {事件设备} 3 57 100",
            f"sendevent {事件设备} 3 53 {起始x}",
            f"sendevent {事件设备} 3 54 {起始y}",
            f"sendevent {事件设备} 0 0 0",
        ])
        每步毫秒 = max(8, min(80, int(max(1, int(时长毫秒)) / 步数)))
        for x, y in 原始点位[1:]:
            命令列表.extend([
                f"sendevent {事件设备} 3 53 {x}",
                f"sendevent {事件设备} 3 54 {y}",
                f"sendevent {事件设备} 0 0 0",
                f"sleep {每步毫秒 / 1000:.3f}",
            ])
        命令列表.extend([
            f"sendevent {事件设备} 3 57 -1",
            f"sendevent {事件设备} 1 325 0",
            f"sendevent {事件设备} 1 330 0",
            f"sendevent {事件设备} 0 0 0",
        ])
        return "; ".join(命令列表)

    def _执行MuMu触控脚本(self, 脚本: str, timeout: float = 8) -> None:
        """执行已通过前台校验的 MuMu display 专属触摸脚本。"""
        if not 脚本:
            return
        self.执行(self._设备shell脚本参数(脚本), timeout=timeout)

    def _检查输入许可(self):
        检查 = getattr(self, "检查会话输入", None)
        if callable(检查):
            检查()
        停止 = getattr(self, "停止事件", None)
        继续 = getattr(self, "继续事件", None)
        if (停止 is not None and 停止.is_set()) or (继续 is not None and not 继续.is_set()):
            raise ADB错误("当前任务已暂停或停止，取消设备输入")

    def _验证输入前台(self) -> None:
        """拒绝把触控/按键发给启动器或其他 Android 应用。"""
        self._检查输入许可()
        目标包名 = str(getattr(self, "_目标包名", "") or "")
        if not 目标包名:
            return
        当前时间 = time.monotonic()
        if 当前时间 - self._前台包名缓存时间 <= self._前台包名缓存有效秒数:
            当前包名 = self._前台包名缓存
        else:
            当前包名 = self.获取当前前台包名()
            self._前台包名缓存 = 当前包名
            self._前台包名缓存时间 = 当前时间
        if 当前包名 != 目标包名:
            raise ADB错误(
                f"安全保护已拒绝输入：CoC不在前台（当前={当前包名 or '未知'}，"
                f"目标={目标包名}）；不会点击其他应用或发送返回键。"
            )

    def _获取高速截图器(self):
        """返回可用的 MuMu 高速截图器；不满足条件时返回 None。"""
        # 测试里的假 runner 绝不能连到本机真实模拟器。
        if (
            getattr(self, "_runner", None) is not subprocess.run
            or os.environ.get("COC_DISABLE_MUMU_IPC") == "1"
        ):
            return None
        if not self._目标包名 or not self._是MuMu连接():
            return None
        键 = (self.设备序列号, self._目标包名)
        if self._高速截图键 != 键:
            # 设备或目标包变化：旧连接作废，重新核对。
            if self._高速截图 is not None:
                self._高速截图.关闭()
            self._高速截图 = None
            self._高速截图键 = 键
            self._高速截图已核对 = False
            self._高速截图核对失败次数 = 0
            from 模块.MuMu高速截图 import MuMu高速截图, 查找MuMu截图库, 解析MuMu实例号
            实例号 = 解析MuMu实例号(self.设备序列号)
            库 = 查找MuMu截图库(self.adb路径)
            if 实例号 is not None and 库 is not None:
                self._高速截图 = MuMu高速截图(库[0], 库[1], 实例号, self._目标包名)
        截图器 = self._高速截图
        if 截图器 is None or 截图器.已停用:
            return None
        return 截图器

    def _核对高速截图(self, adb画面) -> None:
        """用一张刚取得的 adb 截图确认高速截图连的是同一实例和显示层。"""
        截图器 = self._获取高速截图器()
        if 截图器 is None or self._高速截图已核对:
            return
        高速画面 = 截图器.截图()
        if 高速画面 is None:
            return
        import numpy as np
        if 高速画面.shape == adb画面.shape:
            差异 = float(np.abs(高速画面.astype(np.int16) - adb画面.astype(np.int16)).mean())
            # 两次截图之间游戏可能有动画，允许少量差异；不同实例或
            # 不同显示层的画面差异会远大于这个阈值。
            if 差异 < 12.0:
                self._高速截图已核对 = True
                return
        # 单次不一致可能只是两次截图之间正好切换了画面；连续 3 次对不上
        # 才判定连错了实例/显示层并停用。
        self._高速截图核对失败次数 = getattr(self, "_高速截图核对失败次数", 0) + 1
        if self._高速截图核对失败次数 >= 3:
            截图器.关闭()

    # 录屏流（screenrecord raw-frames）：首帧仍走 screencap 测速以确定原生尺寸与映射，
    # 之后实体手机游戏内截图从 1.3–2.3 秒降到 ~0.1 秒；Mac 的 BlueStacks 从 160～300 毫秒降到约 0.1 秒。
    启用录屏流截图 = os.environ.get("COCAUTO_NO_STREAM", "") != "1"
    录屏流冷却秒数 = 30.0
    录屏流最多启动失败次数 = 3
    录屏流失败多久再试 = 600.0          # 模拟器每天重开一次，重开那阵连着起不来不能就此不用
    模拟器每段秒, 模拟器闲置秒 = 180, 30.0
    流多久没动就截一张, 流多久没动就重开 = 2.0, 10.0

    def _能用录屏流的模拟器(self) -> bool:
        """Mac 上的 BlueStacks；测试注入假 runner 的不算，免得真去连模拟器。"""
        return (sys.platform == "darwin" and self._runner is subprocess.run
                and str(self.adb路径 or "").startswith("/Applications/BlueStacks.app/"))

    def _录屏流取帧(self):
        """实体手机、Mac 的 BlueStacks：从录屏流取原生尺寸 sRGB 帧；不可用时返回 None（照常 screencap）。"""
        if not getattr(self, "启用录屏流截图", False):
            return None
        try:
            实体 = self._是实体设备连接()
            if not 实体 and not self._能用录屏流的模拟器():
                return None
        except Exception:
            记录当前异常()
            return None
        尺寸 = getattr(self, "_原生屏幕尺寸" if 实体 else "_最近截图尺寸", None)
        if not 尺寸 or int(尺寸[1]) > int(尺寸[0]):
            # 还没截过原生横屏帧（或当前是竖屏）：先用 screencap 建立映射。
            return None
        if time.monotonic() < float(getattr(self, "_录屏流冷却截止", 0.0) or 0.0):
            return None
        from 模块.实体手机录屏流 import 录屏流截图器, 录屏流错误, 画面没动, 闲着停了

        宽, 高 = int(尺寸[0]), int(尺寸[1])
        流 = getattr(self, "_录屏流", None)
        哪种 = "实体手机" if 实体 else "录屏流"
        try:
            if 流 is not None and ((流.原生宽, 流.原生高) != (宽, 高) or not 流.存活):
                流.关闭()
                流 = self._录屏流 = None
            if 流 is None:
                if int(getattr(self, "_录屏流启动失败次数", 0)) >= self.录屏流最多启动失败次数:
                    if 实体 or time.monotonic() - float(getattr(self, "_录屏流上次失败", 0.0)) < self.录屏流失败多久再试:
                        return None
                    self._录屏流启动失败次数 = 0
                流 = 录屏流截图器(
                    self.构造设备命令(self.adb路径, self.设备序列号, []),
                    宽,
                    高,
                    环境=self._ADB子进程环境(),
                    **({} if 实体 else {"缩放": 1.0, "每段秒": self.模拟器每段秒, "闲置秒": self.模拟器闲置秒}),
                ).启动()
                self._录屏流 = 流
                self._录屏流启动失败次数 = 0
                if 实体 or not getattr(self, "_说过用录屏流", False):
                    self._说过用录屏流 = True
                    self._记录截图日志(
                        f"[{哪种}] 已启用录屏流截图：{流.流宽}×{流.流高} 原始帧持续推送（sRGB），"
                        "游戏内截图不再等待 screencap"
                    )
            return 流.截图() if 实体 else 流.截图(最久没动秒=self.流多久没动就截一张)
        except 画面没动:
            # 真静止还是卡住了分不清：这一张照旧 screencap；太久没动就把流重开，静止的画面重开也会马上推一张
            if time.monotonic() - 流._最新到达 > self.流多久没动就重开:
                流.关闭()
                self._录屏流 = None
            return None
        except 录屏流错误 as 异常:
            if str(异常) == 闲着停了:
                self._录屏流 = None
                return None
            if 流 is None or getattr(self, "_录屏流", None) is None:
                self._录屏流启动失败次数 = int(getattr(self, "_录屏流启动失败次数", 0)) + 1
                self._录屏流上次失败 = time.monotonic()
            if "黑带" in str(异常):
                # 竖屏锁屏/桌面：本帧走 screencap（会识别为竖屏并停用映射），流保留。
                return None
            if 流 is not None:
                流.关闭()
            self._录屏流 = None
            self._录屏流冷却截止 = time.monotonic() + float(self.录屏流冷却秒数)
            self._记录截图日志(f"[{哪种}] 录屏流暂不可用（{异常}），{int(self.录屏流冷却秒数)}秒内改用 screencap", 警告=True)
            return None

    def 关闭录屏流(self) -> None:
        流 = getattr(self, "_录屏流", None)
        self._录屏流 = None
        if 流 is not None:
            流.关闭()

    def 关闭高速截图(self) -> None:
        self.关闭录屏流()
        if self._高速截图 is not None:
            self._高速截图.关闭()
        self._高速截图 = None
        self._高速截图键 = None
        self._高速截图已核对 = False
        self._待核对高速截图 = False
        self._截图测速已完成 = False
        if getattr(self, "_已选截图后端", None) == BACKEND_MUMU_IPC:
            self._已选截图后端 = None

    def 设置日志回调(self, 日志回调: Callable[[str], None] | None) -> None:
        """设置截图测速与回退日志回调（由 ADB屏幕 注入）。"""
        self._日志回调 = 日志回调

    def _记录截图日志(self, 消息: str, *, 警告: bool = False) -> None:
        if 警告:
            _LOGGER.warning(消息)
        else:
            _LOGGER.info(消息)
        回调 = getattr(self, "_日志回调", None)
        if callable(回调):
            try:
                回调(消息)
            except Exception:
                记录当前异常()

    def _确保测速字段(self) -> None:
        """兼容通过 ``__new__`` 构造的测试实例，惰性补齐测速/回退字段。"""
        if not hasattr(self, "_可用截图后端顺序"):
            self._可用截图后端顺序 = []
        if not hasattr(self, "_永久禁用截图后端"):
            self._永久禁用截图后端 = set()
        if not hasattr(self, "_截图后端冷却截止"):
            self._截图后端冷却截止 = {}
        if not hasattr(self, "_截图后端连续失败"):
            self._截图后端连续失败 = {}
        if not hasattr(self, "_截图后端冷却秒数"):
            self._截图后端冷却秒数 = 15.0
        if not hasattr(self, "_测速采样帧数"):
            self._测速采样帧数 = 2
        if not hasattr(self, "_截图测速已完成"):
            self._截图测速已完成 = False
        if not hasattr(self, "_截图测速报告"):
            self._截图测速报告 = None
        if not hasattr(self, "_已选截图后端"):
            self._已选截图后端 = None

    def _重置截图测速状态(self) -> None:
        self._截图测速已完成 = False
        self._截图测速报告 = None
        self._可用截图后端顺序 = []
        self._已选截图后端 = None
        self._永久禁用截图后端 = set()
        self._截图后端冷却截止 = {}
        self._截图后端连续失败 = {}
        self._待核对高速截图 = False

    @staticmethod
    def _解析原始截图(数据: bytes):
        """解析 ``screencap``（不带 -p）的原始像素，返回 BGR 图像或 None。"""
        return 解码原始截图(数据)

    @staticmethod
    def _是MuMu游戏显示层未确认错误(异常: object) -> bool:
        """判断异常是否为 MuMu 多显/后台视图未能定位 CoC 游戏显示层。"""
        return "未确认 CoC 所在的 MuMu 游戏显示层" in str(异常 or "")

    def _获取当前ADB截图显示ID(self) -> str | None:
        if not self._是MuMu连接():
            return None
        显示ID = self._获取MuMu截图显示ID()
        # MuMu 可能同时存在启动器 display 0 和 CoC 游戏 display。
        # 解析不到游戏 display 时不能退回默认截图：默认层可能是
        # 模拟器桌面，后续页面识别会把桌面当成未知/过渡页，造成
        # 任务状态机误判。输入路径本来就会拒绝无 display 的操作，
        # 截图也必须同样 fail-closed，等待下一次在线复核。
        if not 显示ID:
            raise ADB错误(
                "未确认 CoC 所在的 MuMu 游戏显示层，已拒绝使用默认 display 截图"
            )
        return 显示ID

    def _采集ADB原始字节(self, 后端: str) -> bytes:
        显示ID = self._获取当前ADB截图显示ID()
        截图参数 = 构造ADB截图命令参数(后端, 显示ID)
        原始数据 = self.执行(截图参数, timeout=15, binary=True)
        if len(原始数据) > 20 * 1024 * 1024:
            raise ADB错误("ADB 截图数据异常过大，已拒绝继续解码以保护内存。")
        if not 原始数据:
            raise ADB错误(
                "ADB 截图返回空数据；设备可能刚刚断开，已停止解码并准备重新验证。"
            )
        return 原始数据

    @staticmethod
    def _只收到一部分就报错(原始数据: bytes) -> None:
        """传到一半断了的图和「这台设备不支持这种截图」要分开：前者只是偶尔一次，不能因此把最快的通道停掉。"""
        if len(原始数据) > 4096:
            raise ADB错误(f"ADB 截图只收到一部分（{len(原始数据)} 字节），换个通道重取。")

    def _解码ADB后端字节(self, 后端: str, 原始数据: bytes, *, 测速模式: bool = False):
        if 后端 in (BACKEND_ADB_PNG, BACKEND_ADB_SHELL_PNG):
            图像 = 解码PNG截图(原始数据)
            if 图像 is None:
                raise ADB错误("ADB 截图返回的内容不是有效 PNG，已停止解码并准备重试。")
            return 图像
        if 后端 == BACKEND_ADB_RAW:
            # 某些设备/mock 即使不传 -p 也会直接返回 PNG 签名。
            if b"\x89PNG\r\n\x1a\n" in 原始数据:
                图像 = 解码PNG截图(原始数据)
            else:
                图像 = self._解析原始截图(原始数据)
            if 图像 is None:
                self._只收到一部分就报错(原始数据)
                if not 测速模式:
                    self._截图使用PNG = True
                raise ADB错误("ADB 原始截图无法解析，已改用 PNG 截图并准备重试。")
            return 图像
        if 后端 == BACKEND_ADB_RAW_GZIP:
            图像 = 解码Gzip原始截图(原始数据)
            if 图像 is None:
                self._只收到一部分就报错(原始数据)
                raise ADB错误("ADB 压缩原始截图无法解析。")
            return 图像
        raise ADB错误(f"未知的截图后端：{后端}")

    def _采集单帧按后端(
            self,
            后端: str,
            *,
            测速模式: bool = False,
            允许全黑: bool = False,
            期望尺寸: tuple[int, int] | None = None,
    ):
        if 后端 == BACKEND_MUMU_IPC:
            截图器 = self._获取高速截图器()
            if 截图器 is None:
                raise ADB错误("MuMu 高速截图当前不可用。")
            if not getattr(self, "_高速截图已核对", False):
                raise ADB错误("MuMu 高速截图尚未通过跨屏核对。")
            图像 = 截图器.截图()
            合法, 原因 = 校验截图帧(图像, 期望尺寸=期望尺寸, 允许全黑=允许全黑)
            if not 合法:
                raise ADB错误(f"MuMu 高速截图画面无效：{原因}")
            return 图像

        原始数据 = self._采集ADB原始字节(后端)
        图像 = self._解码ADB后端字节(后端, 原始数据, 测速模式=测速模式)
        合法, 原因 = 校验截图帧(图像, 期望尺寸=期望尺寸, 允许全黑=允许全黑)
        if not 合法:
            raise ADB错误(f"截图后端 {后端} 画面无效：{原因}")
        return 图像

    # 冷启动时游戏仍在从竖屏转横屏（rc170 try0_coldboot：期望1080x1920，
    # 实际1920x1080），测速样本会前后尺寸不一致导致所有后端被淘汰。这类
    # 失败只是方向尚未稳定：等待后重新测速，而不是让任务异常退出。
    截图方向稳定重试次数 = 4
    截图方向稳定等待秒 = 1.5

    @staticmethod
    def _测速失败仅因画面方向变化(报告) -> bool:
        """所有失败原因都是宽高互换的尺寸不一致时，视为横竖屏切换中。"""
        结果列表 = list(getattr(报告, "结果列表", None) or ())
        if not 结果列表 or getattr(报告, "可用后端顺序", None):
            return False
        有方向变化 = False
        for 项 in 结果列表:
            原因 = str(getattr(项, "原因", "") or "")
            匹配 = re.search(r"尺寸不一致: 期望(\d+)x(\d+)，实际(\d+)x(\d+)", 原因)
            if 匹配 is None:
                return False
            期望宽, 期望高, 实际宽, 实际高 = (int(值) for 值 in 匹配.groups())
            if (期望宽, 期望高) != (实际高, 实际宽):
                return False
            有方向变化 = True
        return 有方向变化

    # 机器人线程把自己的停止事件挂到设备上；方向稳定等待可被停止及时打断。
    停止事件 = None

    def _等待方向稳定(self, 秒数: float) -> bool:
        """等待指定秒数；返回 True 表示期间收到停止请求。"""
        停止事件 = getattr(self, "停止事件", None)
        if 停止事件 is not None and callable(getattr(停止事件, "wait", None)):
            return bool(停止事件.wait(timeout=max(0.0, 秒数)))
        time.sleep(秒数)
        return False

    _进程级截图测速缓存锁 = threading.Lock()
    _进程级截图测速缓存: dict[tuple, 截图测速报告] = {}

    @classmethod
    def 清空进程级截图测速缓存(cls) -> None:
        with cls._进程级截图测速缓存锁:
            cls._进程级截图测速缓存.clear()

    def _获取截图测速缓存键(self) -> tuple | None:
        """进程级测速缓存键：adb 路径 + 序列号 + 目标包名 + runner + 分辨率 + 方向。

        同一设备、同一游戏包、同一分辨率与横竖屏的重连/新实例直接复用最快通道；
        换设备、换包（MuMu 高速截图按包名绑定）、分辨率或方向变化、或注入了测试
        runner 时互不串用。分辨率取不到时不缓存（返回 None）。"""
        序列号 = str(getattr(self, "设备序列号", "") or "").strip()
        if not 序列号:
            return None
        包名 = str(getattr(self, "_目标包名", "") or "").strip()
        adb路径 = str(getattr(self, "adb路径", "") or "").strip()
        规范adb = os.path.normcase(os.path.abspath(adb路径)) if adb路径 else ""
        runner = getattr(self, "_runner", None)
        if runner is None or runner is subprocess.run:
            runner标识 = "default"
        else:
            runner标识 = f"custom:{id(runner)}"
        try:
            # 不用 取屏幕尺寸()：它在查询失败时回退到参考尺寸，会让键与真实画面不符。
            尺寸 = getattr(self, "_最近截图尺寸", None) or self.查询屏幕尺寸()
            宽, 高 = int(尺寸[0]), int(尺寸[1])
        except Exception:
            记录当前异常()
            return None
        if 宽 <= 0 or 高 <= 0:
            return None
        方向 = "横屏" if 宽 >= 高 else "竖屏"
        return (规范adb, 序列号, 包名, runner标识, 宽, 高, 方向)

    def _读取进程级截图测速缓存(self) -> 截图测速报告 | None:
        键 = self._获取截图测速缓存键()
        if 键 is None:
            return None
        with self._进程级截图测速缓存锁:
            return self._进程级截图测速缓存.get(键)

    def _写入进程级截图测速缓存(self, 报告: 截图测速报告) -> None:
        if 报告 is None or not getattr(报告, "可用后端顺序", None):
            return
        键 = self._获取截图测速缓存键()
        if 键 is None:
            return
        with self._进程级截图测速缓存锁:
            self._进程级截图测速缓存[键] = 报告

    def _作废进程级截图测速缓存(self) -> None:
        键 = self._获取截图测速缓存键()
        if 键 is None:
            return
        with self._进程级截图测速缓存锁:
            self._进程级截图测速缓存.pop(键, None)

    def _运行截图测速(
            self,
            *,
            采样帧数: int = 2,
            强制重测: bool = False,
            返回首发帧: bool = False,
    ):
        """测速择优；冷启动横竖屏切换导致的尺寸不一致会等待方向稳定后重测。"""
        self._确保测速字段()
        if self._截图测速已完成 and not 强制重测:
            return self._截图测速报告, None
        if not 强制重测:
            缓存报告 = self._读取进程级截图测速缓存()
            if (
                缓存报告 is not None
                and getattr(缓存报告, "首选后端", None)
                and getattr(缓存报告, "可用后端顺序", None)
                and 缓存报告.首选后端 not in getattr(self, "_永久禁用截图后端", set())
                and self.沿用截图测速结果(缓存报告)
            ):
                self._本次通道来自进程缓存 = True
                顺序文本 = " -> ".join(缓存报告.可用后端顺序)
                self._记录截图日志(
                    f"[截图测速] 复用已选最快通道：{缓存报告.首选后端}（可用顺序：{顺序文本}）"
                )
                return 缓存报告, None
        self._本次通道来自进程缓存 = False
        重试上限 = max(0, int(getattr(self, "截图方向稳定重试次数", 0) or 0))
        for 序号 in range(重试上限 + 1):
            报告, 首发帧 = self._运行截图测速单次(
                采样帧数=采样帧数,
                强制重测=True,
                返回首发帧=返回首发帧,
            )
            if 序号 >= 重试上限 or not self._测速失败仅因画面方向变化(报告):
                return 报告, 首发帧
            self._记录截图日志(
                "[截图测速] 画面宽高在测速期间互换（游戏仍在横竖屏切换），"
                f"等待{self.截图方向稳定等待秒:.1f}秒后重新测速"
                f"（{序号 + 1}/{重试上限}）"
            )
            if self._等待方向稳定(float(self.截图方向稳定等待秒)):
                self._记录截图日志("[截图测速] 等待方向稳定期间收到停止请求，放弃重测")
                return 报告, 首发帧
            # 方向切换后缓存的屏幕尺寸可能仍是旧方向，重测前清除。
            self._屏幕尺寸 = None
        return 报告, 首发帧

    def _运行截图测速单次(
            self,
            *,
            采样帧数: int = 2,
            强制重测: bool = False,
            返回首发帧: bool = False,
    ):
        """对当前可用截图后端进行轻量测速择优，只测速一次并缓存可用顺序。"""
        import cv2

        self._确保测速字段()
        if self._截图测速已完成 and not 强制重测:
            return self._截图测速报告, None

        self._验证目标()
        self._重置截图测速状态()
        总开始 = time.perf_counter()
        帧数 = max(1, min(3, int(采样帧数)))
        结果列表: list[后端测速结果] = []
        参考尺寸: tuple[int, int] | None = None
        参考ADB画面 = None
        各后端最后帧: dict[str, object] = {}

        # 若是 MuMu 设备，先确认游戏 display 存在；确认不到时立即 fail-closed，
        # 绝不在启动测速时退回默认 display 0 截到启动器。
        if self._是MuMu连接():
            self._获取当前ADB截图显示ID()

        for 后端 in 默认ADB候选顺序:
            if (
                self._MuMu显示服务仍缺失()
                or time.monotonic() < float(getattr(self, "_ADB熔断截止时间", 0.0) or 0.0)
            ):
                结果列表.append(后端测速结果(后端, False, 0.0, 0.0, None, "ADB 处于冷却或显示服务缺失"))
                continue
            耗时列表: list[float] = []
            最后有效帧 = None
            失败原因 = ""
            for _ in range(帧数):
                self._检查主机内存预算()
                开始 = time.perf_counter()
                try:
                    画面 = self._采集单帧按后端(
                        后端,
                        测速模式=True,
                        允许全黑=False,
                        期望尺寸=参考尺寸,
                    )
                    耗时ms = (time.perf_counter() - 开始) * 1000.0
                    耗时列表.append(耗时ms)
                    最后有效帧 = 画面
                    if 参考尺寸 is None:
                        参考尺寸 = (int(画面.shape[1]), int(画面.shape[0]))
                    if 参考ADB画面 is None:
                        参考ADB画面 = 画面
                except (ADB错误, cv2.error, ValueError, TypeError) as 异常:
                    # 主机内存保护和 MuMu 多显未定位游戏层必须立即向上抛出，不能吞掉护栏异常。
                    if "主机内存保护" in str(异常) or self._是MuMu游戏显示层未确认错误(异常):
                        raise
                    失败原因 = str(异常)
                    break
            if 耗时列表 and not 失败原因 and 最后有效帧 is not None:
                结果列表.append(
                    后端测速结果(
                        后端=后端,
                        可用=True,
                        最短耗时ms=min(耗时列表),
                        平均耗时ms=sum(耗时列表) / len(耗时列表),
                        分辨率=(int(最后有效帧.shape[1]), int(最后有效帧.shape[0])),
                    )
                )
                各后端最后帧[后端] = 最后有效帧
            else:
                结果列表.append(
                    后端测速结果(
                        后端=后端,
                        可用=False,
                        最短耗时ms=0.0,
                        平均耗时ms=0.0,
                        分辨率=None,
                        原因=失败原因 or "采样失败",
                    )
                )

        高速截图器 = self._获取高速截图器()
        if 高速截图器 is not None:
            if 参考ADB画面 is None and not self._高速截图已核对:
                结果列表.append(
                    后端测速结果(
                        BACKEND_MUMU_IPC,
                        False,
                        0.0,
                        0.0,
                        None,
                        "缺少基准 ADB 画面，无法交叉核对实例与显示层",
                    )
                )
            else:
                耗时列表 = []
                最后有效帧 = None
                失败原因 = ""
                可稍后复核 = False
                for _ in range(帧数):
                    self._检查主机内存预算()
                    开始 = time.perf_counter()
                    画面 = 高速截图器.截图()
                    耗时ms = (time.perf_counter() - 开始) * 1000.0
                    if 画面 is None:
                        失败原因 = "MuMu IPC 暂未返回有效画面"
                        可稍后复核 = not getattr(高速截图器, "已停用", True)
                        break
                    合法, 原因 = 校验截图帧(画面, 期望尺寸=参考尺寸, 允许全黑=False)
                    if not 合法:
                        失败原因 = 原因
                        break
                    if not self._高速截图已核对:
                        if 画面像素一致(画面, 参考ADB画面, 最大平均差异=12.0):
                            self._高速截图已核对 = True
                        else:
                            self._高速截图核对失败次数 = getattr(self, "_高速截图核对失败次数", 0) + 1
                            if self._高速截图核对失败次数 >= 3:
                                高速截图器.关闭()
                            失败原因 = "与 ADB 画面交叉核对不一致"
                            break
                    耗时列表.append(耗时ms)
                    最后有效帧 = 画面
                if 耗时列表 and not 失败原因 and 最后有效帧 is not None:
                    结果列表.append(
                        后端测速结果(
                            后端=BACKEND_MUMU_IPC,
                            可用=True,
                            最短耗时ms=min(耗时列表),
                            平均耗时ms=sum(耗时列表) / len(耗时列表),
                            分辨率=参考尺寸 or (int(最后有效帧.shape[1]), int(最后有效帧.shape[0])),
                        )
                    )
                    各后端最后帧[BACKEND_MUMU_IPC] = 最后有效帧
                else:
                    if 可稍后复核:
                        self._待核对高速截图 = True
                    结果列表.append(
                        后端测速结果(
                            BACKEND_MUMU_IPC,
                            False,
                            0.0,
                            0.0,
                            None,
                            失败原因 or "MuMu IPC 不可用",
                        )
                    )

        可用项 = [项 for 项 in 结果列表 if 项.可用]
        可用项.sort(
            key=lambda 项: (
                项.平均耗时ms,
                项.最短耗时ms,
                默认后端优先级.get(项.后端, 99),
            )
        )
        可用顺序 = [项.后端 for 项 in 可用项]
        首选 = 可用顺序[0] if 可用顺序 else None
        总耗时ms = (time.perf_counter() - 总开始) * 1000.0
        报告 = 截图测速报告(
            首选后端=首选,
            可用后端顺序=tuple(可用顺序),
            结果列表=tuple(结果列表),
            总耗时ms=总耗时ms,
        )
        self._可用截图后端顺序 = 可用顺序
        self._已选截图后端 = 首选
        self._截图测速报告 = 报告
        self._截图测速已完成 = bool(可用顺序)
        self._本次通道来自进程缓存 = False
        if bool(可用顺序):
            self._写入进程级截图测速缓存(报告)
        self._记录截图日志(报告.摘要文本(), 警告=(首选 is None))
        首发帧 = 各后端最后帧.get(首选) if (返回首发帧 and 首选) else None
        return 报告, 首发帧

    def 沿用截图测速结果(self, 报告) -> bool:
        """沿用同一设备之前的截图测速结果，跳过一次完整测速（约 2.4 秒）。

        只接受带可用后端顺序的报告；后端在实际截图时仍按原有回退/冷却
        逻辑工作，所以沿用的顺序失效时会自动退回 adb_png 并重新择优。
        """
        self._确保测速字段()
        顺序 = [
            str(后端) for 后端 in (getattr(报告, "可用后端顺序", None) or ())
            if 后端
        ]
        if not 顺序:
            return False
        self._可用截图后端顺序 = 顺序
        self._已选截图后端 = getattr(报告, "首选后端", None) or 顺序[0]
        self._截图测速报告 = 报告
        self._截图测速已完成 = True
        return True

    def 测速选择截图后端(self, *, 采样帧数: int = 2, 强制重测: bool = False) -> 截图测速报告:
        """公开测速入口：对可用截图后端测速择优并缓存结果。"""
        报告, _ = self._运行截图测速(
            采样帧数=采样帧数,
            强制重测=强制重测,
            返回首发帧=False,
        )
        self.启用截图测速 = True
        return 报告

    def _生成本帧后端尝试顺序(self) -> list[str]:
        self._确保测速字段()
        现在 = time.monotonic()
        有效列表 = [
            后端
            for 后端 in self._可用截图后端顺序
            if 后端 not in self._永久禁用截图后端
        ]
        非冷却 = [
            后端
            for 后端 in 有效列表
            if 现在 >= float(self._截图后端冷却截止.get(后端, 0.0) or 0.0)
        ]
        冷却中 = [
            后端
            for 后端 in 有效列表
            if 现在 < float(self._截图后端冷却截止.get(后端, 0.0) or 0.0)
        ]
        尝试顺序 = 非冷却 + 冷却中
        if BACKEND_ADB_PNG not in 尝试顺序 and BACKEND_ADB_PNG not in self._永久禁用截图后端:
            尝试顺序.append(BACKEND_ADB_PNG)
        # 参考 UmamusumeAss 4 级截图兜底：exec-out 全部失败时自动回退 shell screencap -p
        if (
            BACKEND_ADB_SHELL_PNG not in 尝试顺序
            and BACKEND_ADB_SHELL_PNG not in self._永久禁用截图后端
        ):
            尝试顺序.append(BACKEND_ADB_SHELL_PNG)
        return 尝试顺序

    def _按测速通道获取完整画面(self):
        import cv2

        self._确保测速字段()
        if not self._截图测速已完成:
            self._检查主机内存预算()
            报告, 首发帧 = self._运行截图测速(
                采样帧数=getattr(self, "_测速采样帧数", 2),
                返回首发帧=True,
            )
            if 首发帧 is not None:
                return 首发帧
            if not 报告.可用后端顺序:
                失败说明 = next(
                    (项.原因 for 项 in 报告.结果列表 if 项.原因),
                    "所有截图后端均不可用或返回黑屏/无效画面",
                )
                raise ADB错误(f"截图测速未找到可用后端：{失败说明}")

        最后错误 = None
        for 轮次 in range(self._截图重试上限):
            本轮后端 = self._生成本帧后端尝试顺序()
            if not 本轮后端:
                break
            for 序号, 后端 in enumerate(本轮后端):
                if 轮次 > 0 and not self._目标已验证:
                    self.确认在线()
                if time.monotonic() < float(getattr(self, "_ADB熔断截止时间", 0.0) or 0.0):
                    剩余 = max(1, int(self._ADB熔断截止时间 - time.monotonic()))
                    raise ADB错误(
                        f"ADB 传输连续失败，已进入{剩余}秒安全冷却；"
                        "不会继续创建 adb 进程，避免电脑和模拟器被拖垮。"
                    )
                if self._MuMu显示服务仍缺失():
                    break
                self._检查主机内存预算()
                是最后后端 = 序号 == len(本轮后端) - 1
                try:
                    图像 = self._采集单帧按后端(
                        后端,
                        测速模式=False,
                        允许全黑=是最后后端,
                    )
                    self._截图后端连续失败[后端] = 0
                    self._截图后端冷却截止.pop(后端, None)
                    if self._已选截图后端 != 后端:
                        self._记录截图日志(f"[截图通道] 当前截图后端切换为：{后端}")
                        self._已选截图后端 = 后端
                    if (
                        后端 != BACKEND_MUMU_IPC
                        and getattr(self, "_待核对高速截图", False)
                        and not self._高速截图已核对
                    ):
                        self._核对高速截图(图像)
                        if self._高速截图已核对:
                            self._待核对高速截图 = False
                            if BACKEND_MUMU_IPC not in self._可用截图后端顺序:
                                self._可用截图后端顺序.insert(0, BACKEND_MUMU_IPC)
                            self._已选截图后端 = BACKEND_MUMU_IPC
                            self._记录截图日志("[截图通道] MuMu 高速截图核对通过，已自动切换为首选通道")
                    return 图像
                except (ADB错误, cv2.error, ValueError, TypeError) as 异常:
                    if "主机内存保护" in str(异常) or "安全冷却" in str(异常):
                        raise
                    最后错误 = 异常 if isinstance(异常, ADB错误) else ADB错误(f"ADB 截图解码失败：{异常}")
                    if self._MuMu显示服务仍缺失() or self._是MuMu游戏显示层未确认错误(异常):
                        break
                    失败次数 = int(self._截图后端连续失败.get(后端, 0)) + 1
                    self._截图后端连续失败[后端] = 失败次数
                    错误文本 = str(异常)
                    缓存首选 = getattr(getattr(self, "_截图测速报告", None), "首选后端", None)
                    if (
                        失败次数 >= 2
                        and 后端 == 缓存首选
                        and getattr(self, "_本次通道来自进程缓存", False)
                    ):
                        self._作废进程级截图测速缓存()
                        self._本次通道来自进程缓存 = False
                        self._截图测速已完成 = False
                        self._记录截图日志(
                            f"[截图测速] 复用通道 {后端} 连续失败 {失败次数} 次，"
                            "已自动失效进程级缓存并将在下次截图触发重测",
                            警告=True,
                        )
                    if 后端 == BACKEND_MUMU_IPC:
                        高速器 = self._获取高速截图器()
                        if 高速器 is None or getattr(高速器, "已停用", False):
                            self._永久禁用截图后端.add(后端)
                        elif "画面全黑" in 错误文本 and 失败次数 >= 3:
                            高速器.关闭()
                            self._永久禁用截图后端.add(后端)
                        else:
                            self._截图后端冷却截止[后端] = time.monotonic() + float(self._截图后端冷却秒数)
                    elif 后端 in (BACKEND_ADB_RAW, BACKEND_ADB_RAW_GZIP) and (
                        "无法解析" in 错误文本 or ("只收到一部分" in 错误文本 and 失败次数 >= 3)
                    ):
                        self._永久禁用截图后端.add(后端)
                        if 后端 == BACKEND_ADB_RAW:
                            self._截图使用PNG = True
                    else:
                        self._截图后端冷却截止[后端] = time.monotonic() + float(self._截图后端冷却秒数)

                    if 序号 + 1 < len(本轮后端):
                        下一后端 = 本轮后端[序号 + 1]
                        self._记录截图日志(
                            f"[截图回退] 后端 {后端} 失败（{错误文本}），自动回退到 {下一后端}",
                            警告=True,
                        )
                        if self._已选截图后端 == 后端:
                            self._已选截图后端 = 下一后端

            if self._MuMu显示服务仍缺失():
                break
            if time.monotonic() < float(getattr(self, "_ADB熔断截止时间", 0.0) or 0.0):
                break
            if 轮次 + 1 < self._截图重试上限:
                self._标记目标未验证()
                self._尝试恢复ADB连接()
                time.sleep(0.35 * (轮次 + 1))

        raise 最后错误 or ADB错误("ADB 截图失败。")

    def 获取屏幕图像cv(self, 左边: int = 0, 顶边: int = 0, 右边: int = 2000, 底边: int = 2000):
        import cv2
        import numpy as np

        # 先验证目标设备，再读取主机内存。这样在实体手机、未授权设备等
        # 不应被触碰的目标上，始终返回明确的设备安全错误，而不会被主机
        # 当前内存状态遮蔽；通过验证后才允许创建截图缓冲。
        截图开始 = time.perf_counter()
        self._验证目标()
        最后错误 = None
        图像 = self._录屏流取帧()
        self._本帧来自录屏流 = 图像 is not None
        if 图像 is not None:
            pass
        elif getattr(self, "启用截图测速", False):
            图像 = self._按测速通道获取完整画面()
        else:
            # MuMu 渲染器高速截图：只在已和 adb 截图核对过之后使用；拿不到
            # 画面（CoC 不在任何显示层、IPC 出错等）就照常走下面的 adb 流程。
            高速截图器 = self._获取高速截图器()
            if 高速截图器 is not None and self._高速截图已核对:
                self._检查主机内存预算()
                图像 = 高速截图器.截图()
            for 尝试次数 in range(0 if 图像 is not None else self._截图重试上限):
                if 尝试次数 > 0 and not self._目标已验证:
                    self.确认在线()
                # 内存保护必须在每一次重试前重新检查；不能为了等待模拟器
                # 恢复而绕过宿主机保护。
                self._检查主机内存预算()
                try:
                    截图参数 = ["exec-out", "screencap"]
                    if self._是MuMu连接():
                        显示ID = self._获取MuMu截图显示ID()
                        # MuMu 可能同时存在启动器 display 0 和 CoC 游戏 display。
                        # 解析不到游戏 display 时不能退回默认截图：默认层可能是
                        # 模拟器桌面，后续页面识别会把桌面当成未知/过渡页，造成
                        # 任务状态机误判。输入路径本来就会拒绝无 display 的操作，
                        # 截图也必须同样 fail-closed，等待下一次在线复核。
                        if not 显示ID:
                            raise ADB错误(
                                "未确认 CoC 所在的 MuMu 游戏显示层，已拒绝使用默认 display 截图"
                            )
                        截图参数.extend(["-d", 显示ID])
                    使用PNG = getattr(self, "_截图使用PNG", False)
                    if 使用PNG:
                        截图参数.append("-p")
                    原始数据 = self.执行(截图参数, timeout=15, binary=True)
                    if len(原始数据) > 20 * 1024 * 1024:
                        raise ADB错误("ADB 截图数据异常过大，已拒绝继续解码以保护内存。")
                    if not 原始数据:
                        raise ADB错误(
                            "ADB 截图返回空数据；设备可能刚刚断开，已停止解码并准备重新验证。"
                        )
                    # MuMu Android 15 的 adb.exe 在 exec-out 输出前会把
                    # “Multiple displays were found...” 警告写到 stdout。PNG 和
                    # 原始像素两种解析都会跳过数据前面的这段诊断文本，
                    # 不放宽大小限制，也不吞掉真正的空响应。
                    PNG签名 = b"\x89PNG\r\n\x1a\n"
                    PNG起点 = 原始数据.find(PNG签名)
                    if PNG起点 >= 0:
                        图像 = cv2.imdecode(
                            np.frombuffer(原始数据[PNG起点:], dtype=np.uint8), cv2.IMREAD_COLOR
                        )
                    elif 使用PNG:
                        raise ADB错误("ADB 截图返回的内容不是有效 PNG，已停止解码并准备重试。")
                    else:
                        图像 = self._解析原始截图(原始数据)
                        if 图像 is None:
                            # 下一次重试（以及之后所有截图）改回 PNG。
                            self._截图使用PNG = True
                            raise ADB错误("ADB 原始截图无法解析，已改用 PNG 截图并准备重试。")
                    if 图像 is None or 图像.size == 0:
                        raise ADB错误("ADB 截图无法解码；请确认设备已启动并允许 ADB 调试。")
                    if 高速截图器 is not None and not self._高速截图已核对:
                        self._核对高速截图(图像)
                    break
                except ADB错误 as 异常:
                    最后错误 = 异常
                except (cv2.error, ValueError, TypeError) as 异常:
                    最后错误 = ADB错误(f"ADB 截图解码失败：{异常}")

                # MuMu 已明确报告 display/window 服务不存在时，继续 reconnect
                # 或重复 screencap 没有恢复意义，只会制造更多 adb 进程。
                if self._MuMu显示服务仍缺失():
                    break
                if 尝试次数 + 1 < self._截图重试上限:
                    self._标记目标未验证()
                    # 参考 MAA 的“重新连接后重试原命令”语义，但等待和次数
                    # 受控；不会重启模拟器、结束游戏或切换 Android 前台。
                    self._尝试恢复ADB连接()
                    time.sleep(0.35 * (尝试次数 + 1))

        if 图像 is None:
            raise 最后错误 or ADB错误("ADB 截图失败。")
        self._最近截图耗时ms = (time.perf_counter() - 截图开始) * 1000.0
        self._最近成功截图时间 = time.monotonic()
        图像 = self._原生画面转虚拟16比9(图像)
        高, 宽 = 图像.shape[:2]
        self.记录截图尺寸(宽, 高)
        from 模块.画面几何 import 记录设备尺寸

        记录设备尺寸(宽, 高)
        # 2000×2000 是上层“请求完整截图”的兼容哨兵，而不是裁剪上限。
        # screencap 已经返回了完整 PNG；设备超过 2000 像素时必须保留整张，
        # 否则后续自适应映射会丢失右侧画面。
        if int(左边) == 0 and int(顶边) == 0 and int(右边) >= 2000 and int(底边) >= 2000:
            return 图像.copy()
        # 任务坐标统一使用 800×600 参考画布。点击路径已经通过
        # ``参考坐标转设备坐标`` 映射到真实分辨率；截图也必须走同一套
        # 映射，否则在 MuMu 的 1280×720 画面上请求 (0,0,800,600)
        # 会只裁出左上角 800×600，右侧攻击按钮/资源栏直接消失。
        # 裁剪后缩放回请求区域尺寸，让模板和几何阈值继续使用参考坐标。
        原始左, 原始上 = int(左边), int(顶边)
        原始右, 原始下 = int(右边), int(底边)
        请求宽度 = 原始右 - 原始左
        请求高度 = 原始下 - 原始上
        if 请求宽度 <= 0 or 请求高度 <= 0:
            raise ADB错误(f"截图区域超出设备屏幕 {宽}×{高}：{左边},{顶边},{右边},{底边}")
        参考宽度 = max(1, int(self.参考宽度))
        参考高度 = max(1, int(self.参考高度))
        左边 = round(原始左 * 宽 / 参考宽度)
        顶边 = round(原始上 * 高 / 参考高度)
        右边 = round(原始右 * 宽 / 参考宽度)
        底边 = round(原始下 * 高 / 参考高度)
        左边, 顶边 = max(0, min(宽, 左边)), max(0, min(高, 顶边))
        右边, 底边 = max(左边, min(宽, 右边)), max(顶边, min(高, 底边))
        if 右边 <= 左边 or 底边 <= 顶边:
            raise ADB错误(
                f"截图参考区域超出设备屏幕 {宽}×{高}："
                f"{原始左},{原始上},{原始右},{原始下}"
            )
        裁剪 = 图像[顶边:底边, 左边:右边]
        if 裁剪.shape[1] == 请求宽度 and 裁剪.shape[0] == 请求高度:
            return 裁剪.copy()
        return cv2.resize(
            裁剪,
            (请求宽度, 请求高度),
            interpolation=cv2.INTER_AREA,
        )

    @staticmethod
    def _规范化内存保护提交额度阈值MB(阈值: object) -> int:
        try:
            数值 = int(阈值)
        except (TypeError, ValueError, OverflowError):
            数值 = 1536
        return max(256, min(32768, 数值))

    def _检查主机内存预算(self) -> None:
        """在创建 screencap/OCR 临时缓冲前拒绝低内存状态。

        雷电发生低虚拟内存时继续发起截图会让 ADB 客户端堆积，最终连
        模拟器主进程也可能被拖垮。这里每两秒检查一次；若接近耗尽，只
        停止本次自动化，不关闭 Android、CoC 或模拟器。
        """
        当前时间 = time.monotonic()
        检查间隔 = float(getattr(self, "_主机内存检查间隔秒", 2.0) or 2.0)
        if 当前时间 - self._主机内存检查时间 >= 检查间隔:
            self._主机内存状态缓存 = self._获取主机内存状态()
            self._主机内存检查时间 = 当前时间
        状态 = self._主机内存状态缓存
        if not 状态:
            return
        MB = 1024 * 1024
        if 状态.get("平台") == "darwin" or 状态.get("跳过提交额度判定"):
            # macOS 跳过提交额度（swap 按需增长）判定，按 macOS 自身语义：
            # 仅在 kern.memorystatus_level 极低且物理可用极低（或极端 <=5%）时触发保护，
            # 回退到 vm_stat 时要求负载 >= 95% 且可用物理内存（含 file-backed/purgeable）< 512MB。
            系统可用百分比 = 状态.get("系统可用内存百分比")
            可用物理内存 = int(状态.get("可用物理内存", 0))
            内存负载 = int(状态.get("内存负载", 0))
            物理极低 = 可用物理内存 < self._MACOS内存保护最低可用物理MB * MB
            if 系统可用百分比 is not None:
                触发保护 = (
                    系统可用百分比 <= self._MACOS内存保护极端可用百分比
                    or (系统可用百分比 <= self._MACOS内存保护最低可用百分比 and 物理极低)
                )
                指标说明 = (
                    f"macOS可用内存{系统可用百分比}%（负载{内存负载}%），"
                    f"可用物理内存{可用物理内存 // MB}MB"
                )
            else:
                触发保护 = (
                    内存负载 >= self._MACOS回退内存保护最高负载百分比
                    and 物理极低
                )
                指标说明 = (
                    f"macOS内存负载{内存负载}%，"
                    f"可用物理内存{可用物理内存 // MB}MB"
                )
            if 触发保护:
                raise ADB错误(
                    f"主机内存保护已触发：{指标说明}（跳过提交额度判定）；"
                    "禁止继续截图/OCR，已保留模拟器和游戏进程。"
                )
            return

        提交额度阈值MB = self._规范化内存保护提交额度阈值MB(
            getattr(self, "内存保护提交额度阈值MB", 1536)
        )
        物理内存不足 = 状态["可用物理内存"] < 900 * MB
        提交额度不足 = 状态["可用提交额度"] < 提交额度阈值MB * MB
        负载过高 = 状态["内存负载"] >= 92
        if 物理内存不足 or 提交额度不足 or 负载过高:
            raise ADB错误(
                "主机内存保护已触发："
                f"负载{状态['内存负载']}%，"
                f"可用物理内存{状态['可用物理内存'] // MB}MB，"
                f"可用提交额度{状态['可用提交额度'] // MB}MB；"
                "禁止继续截图/OCR，已保留模拟器和游戏进程。"
            )

    def 检查主机内存预算(self, 强制刷新: bool = True) -> tuple[bool, str]:
        """只读检查宿主机截图预算，不执行任何 ADB 命令。"""
        if 强制刷新:
            self._主机内存检查时间 = float("-inf")

        try:
            self._检查主机内存预算()
        except ADB错误 as 异常:
            诊断 = str(异常)
            if "主机内存保护已触发" in 诊断:
                return False, 诊断
            raise

        状态 = self._主机内存状态缓存
        if not 状态:
            if os.name == "nt":
                return False, "主机内存状态暂不可用，不能确认截图预算安全"
            return True, "当前平台主机内存状态暂不可用，按安全回退放行"

        MB = 1024 * 1024
        if 状态.get("平台") == "darwin" or 状态.get("跳过提交额度判定"):
            系统可用百分比 = 状态.get("系统可用内存百分比")
            if 系统可用百分比 is not None:
                return True, (
                    f"主机内存预算健康：macOS可用内存{系统可用百分比}%（负载{状态['内存负载']}%），"
                    f"可用物理内存{状态['可用物理内存'] // MB}MB（跳过提交额度判定）"
                )
            return True, (
                f"主机内存预算健康：macOS内存负载{状态['内存负载']}%，"
                f"可用物理内存{状态['可用物理内存'] // MB}MB（跳过提交额度判定）"
            )
        return True, (
            f"主机内存预算健康：负载{状态['内存负载']}%，"
            f"可用物理内存{状态['可用物理内存'] // MB}MB，"
            f"可用提交额度{状态['可用提交额度'] // MB}MB"
        )

    def 记录截图尺寸(self, 宽度: int, 高度: int) -> None:
        """记录最近一次有效截图的真实宽高；尺寸变化时递增几何代数（参考 UmamusumeAss）。"""
        宽度, 高度 = int(宽度), int(高度)
        if 宽度 > 0 and 高度 > 0:
            旧尺寸 = getattr(self, "_屏幕尺寸", None) or getattr(self, "_最近截图尺寸", None)
            if 旧尺寸 != (宽度, 高度):
                self._几何代数 = int(getattr(self, "_几何代数", 0)) + 1
            self._屏幕尺寸 = (宽度, 高度)
            self._最近截图尺寸 = (宽度, 高度)

    def 取屏幕尺寸(self) -> tuple[int, int]:
        if self._屏幕尺寸 is None:
            最近尺寸 = getattr(self, "_最近截图尺寸", None)
            if 最近尺寸:
                self._屏幕尺寸 = 最近尺寸
                return self._屏幕尺寸
            self._验证目标()
            try:
                self._屏幕尺寸 = self.查询屏幕尺寸()
            except ADB错误:
                self._屏幕尺寸 = None
            if not self._屏幕尺寸:
                # 测试/兼容设备的安全默认值；真实截图成功后会更新为实际尺寸。
                self._屏幕尺寸 = (self.参考宽度, self.参考高度)
        return self._屏幕尺寸

    def _确保输入屏幕尺寸(self) -> tuple[int, int]:
        """点击/滑动前确保已知真实尺寸；尺寸未知时先保守截一帧拿到真实宽高。"""
        if self._屏幕尺寸 is not None:
            return self._屏幕尺寸
        最近尺寸 = getattr(self, "_最近截图尺寸", None)
        if 最近尺寸:
            self._屏幕尺寸 = 最近尺寸
            return self._屏幕尺寸
        try:
            self.获取屏幕图像cv(0, 0, 2000, 2000)
        except ADB错误 as 异常:
            if any(词 in str(异常) for 词 in ("主机内存保护", "安全冷却", "实体 Android 设备")):
                raise
        return self.取屏幕尺寸()

    def _使用原生比例映射(self) -> bool:
        """仅显式授权的实体手机按原生长宽比映射；模拟器路径完全不变。"""
        if not getattr(self, "允许实体设备", False):
            return False
        try:
            return bool(self._是实体设备连接())
        except Exception:
            记录当前异常()
            return False

    def _原生画面转虚拟16比9(self, 图像):
        """实体手机：记录原生尺寸，非 16:9 时合成虚拟 16:9 画面；其它设备原样返回。"""
        if not self._使用原生比例映射():
            return 图像
        from 模块.画面几何 import 计算原生画面映射

        高, 宽 = 图像.shape[:2]
        映射 = getattr(self, "_原生画面映射", None)
        if 高 > 宽:
            # CoC 只有横屏：竖屏帧是锁屏/桌面/通知栏等，不属于游戏画面。
            # 不建映射（否则会合成 4800×2700 的巨型虚拟帧），原样交给页面识别
            # 判为未知；回到横屏后按新尺寸重新建映射。
            if self._原生屏幕尺寸 != (宽, 高):
                self._记录截图日志(
                    f"[实体手机] 截到竖屏画面 {宽}×{高}（锁屏/桌面/通知栏，非 CoC），不做 16:9 映射"
                )
            self._原生画面映射 = None
            self._原生屏幕尺寸 = (宽, 高)
            return 图像
        if self._原生屏幕尺寸 != (宽, 高) or (映射 is not None and 映射.原生尺寸 != (宽, 高)):
            映射 = 计算原生画面映射(宽, 高)
            from 模块.画面几何 import 长屏画面映射

            if 映射 is not None and not isinstance(映射, 长屏画面映射):
                # 比 16:9 窄的平板（HONOR HEY-W09 2000×1200 实测）：CoC 的 UI
                # 约为 720p 参考的 1.40 倍，按宽度映射是 1.56 倍、按高度 1.67 倍，
                # 不缩放拷贝的 UI 层与 16:9 校准不符——兵卡间距错位（下兵点空）、
                # 圣水车候选落到建筑“升级”按钮上。UI 缩放校准完成前一律拒绝控制。
                self._原生画面映射 = None
                self._原生屏幕尺寸 = None
                raise ADB错误(
                    f"实体设备画面 {宽}×{高} 比 16:9 窄（平板），当前版本尚未校准平板的 UI 缩放，"
                    "为避免点错按钮（如误点升级），已拒绝控制。请使用 16:9 或长屏手机，或使用模拟器。"
                )
            self._原生画面映射 = 映射
            self._原生屏幕尺寸 = (宽, 高)
            if 映射 is not None:
                self._记录截图日志(
                    f"[实体手机] 原生画面 {宽}×{高} 非 16:9，按 {映射.缩放基准} 基准映射为虚拟 "
                    f"{映射.虚拟宽}×{映射.虚拟高}（不修改手机分辨率）"
                )
        if 映射 is not None:
            图像 = 映射.合成虚拟画面(图像)
        if not getattr(self, "_本帧来自录屏流", False) and self._截图是显示P3():
            from 模块.画面几何 import 显示P3转sRGB

            图像 = 显示P3转sRGB(图像)
        return 图像

    def _截图是显示P3(self) -> bool:
        """实体手机截图是否为 Display P3 色域（每次连接只探测一次，失败按 sRGB）。

        ``screencap`` 原始输出头为 宽、高、格式、dataspace 四个 uint32；
        dataspace=2 表示 Display P3。只读 16 字节，不保存任何文件。
        """
        已知 = getattr(self, "_截图色域P3", None)
        if 已知 is not None:
            return 已知
        结果 = False
        try:
            输出 = self.执行(["shell", "screencap | head -c 16 | od -An -tu4"], timeout=10)
            if isinstance(输出, bytes):
                输出 = 输出.decode("utf-8", errors="replace")
            数值 = [int(v) for v in str(输出 or "").split()]
            结果 = len(数值) >= 4 and 数值[3] == 2
        except (ADB错误, ValueError):
            结果 = False
        self._截图色域P3 = 结果
        if 结果:
            self._记录截图日志("[实体手机] 截图为 Display P3 色域，已按 sRGB 转换后再识别（颜色阈值按 sRGB 校准）")
        return 结果

    def 参考坐标转设备坐标(self, x: int | float, y: int | float) -> tuple[int, int]:
        """把任务参考坐标映射到实际 ADB 屏幕；实际尺寸由截图自动更新。"""
        if self._使用原生比例映射():
            if self._原生屏幕尺寸 is None:
                # 尚未拿到原生截图时先截一帧确定映射，绝不按 wm size 猜测。
                self.获取屏幕图像cv(0, 0, 2000, 2000)
            映射 = getattr(self, "_原生画面映射", None)
            if 映射 is not None:
                虚拟宽, 虚拟高 = 映射.虚拟尺寸
                return 映射.虚拟到原生(
                    float(x) * 虚拟宽 / self.参考宽度,
                    float(y) * 虚拟高 / self.参考高度,
                )
        宽度, 高度 = self._确保输入屏幕尺寸()
        设备x = round(float(x) * 宽度 / self.参考宽度)
        设备y = round(float(y) * 高度 / self.参考高度)
        return max(0, min(宽度 - 1, 设备x)), max(0, min(高度 - 1, 设备y))

    def 触控(self, x: int, y: int) -> bool:
        self._验证目标()
        self._验证输入前台()
        # MuMu organized display 的单指点击实际支持 ``input -d``；实机
        # 验证表明 protocol-B sendevent 在 Android 15 多显示层上会返回
        # 成功但游戏不响应。直接绑定当前 CoC 逻辑 display 也更接近 MAA
        # 的通用 ADB 输入路径，并省掉 dumpsys input/getevent 的额外开销。
        x, y = self.参考坐标转设备坐标(x, y)
        self.执行(["shell", "input", *self._输入显示参数(), "tap", str(x), str(y)], timeout=8)
        return True

    def 连续触控(self, 位置列表: Iterable[tuple[int, int]], 间隔毫秒: int = 0) -> bool:
        """在一次 ADB shell 会话内连续点击多个位置，减少逐次启动 adb 的开销。"""
        self._验证目标()
        self._验证输入前台()
        try:
            点位 = [(int(位置[0]), int(位置[1])) for 位置 in 位置列表]
        except (TypeError, ValueError, IndexError) as 异常:
            raise ADB错误("连续触控坐标非法。") from 异常
        if not 点位:
            return True
        if len(点位) > 32:
            raise ADB错误("单次连续触控最多支持 32 个点。")

        # 雷电 Android 14 在短时间内连续 fork ``input tap`` 会把 guest
        # 标记为无响应，LMKD 随后可能直接杀掉正在前台的 CoC。多点输入
        # 统一保留至少 40ms 的呼吸间隔；单点不额外延迟。
        间隔毫秒 = max(0, min(80, int(间隔毫秒)))
        if len(点位) > 1:
            间隔毫秒 = max(40, 间隔毫秒)
        点位 = [self.参考坐标转设备坐标(x, y) for x, y in 点位]
        间隔命令 = f"; sleep {间隔毫秒 / 1000:.3f}" if 间隔毫秒 else ""
        显示参数 = " ".join(self._输入显示参数())
        输入前缀 = f"input {显示参数} " if 显示参数 else "input "
        # 绑定任务时每次只提交一个点。暂停不能撤回已交给系统的 shell 脚本。
        批量 = 1 if getattr(self, "继续事件", None) is not None else len(点位)
        for 起 in range(0, len(点位), 批量):
            批 = 点位[起:起 + 批量]
            脚本 = "; ".join(
                f"{输入前缀}tap {x} {y}{间隔命令 if 起 + 序号 < len(点位) - 1 else ''}"
                for 序号, (x, y) in enumerate(批)
            )
            self._检查输入许可()
            self.执行(self._设备shell脚本参数(脚本), timeout=max(8, len(批) * 2))
        return True

    def 长按触控(self, x: int, y: int, 时长毫秒: int = 220) -> bool:
        """通过同点 swipe 发送一次短长按，供游戏的按住连续部署手势使用。"""
        self._验证目标()
        self._验证输入前台()
        时长毫秒 = max(120, min(1500, int(时长毫秒)))
        x, y = self.参考坐标转设备坐标(x, y)
        self.执行([
            "shell", "input", *self._输入显示参数(), "swipe", str(int(x)), str(int(y)),
            str(int(x)), str(int(y)), str(时长毫秒),
        ], timeout=max(8, 时长毫秒 / 1000 + 5))
        return True

    def 滑动(self, 起点: tuple[int, int], 终点: tuple[int, int], 时长毫秒: int = 350) -> bool:
        self._验证目标()
        self._验证输入前台()
        if self._是MuMu连接():
            # MuMu organized display 的 Xiaomi Touchscreen event 轴是旋转
            # 后的 720×1280。旧的 protocol-B sendevent 坐标变换在实机上
            # 会把地图拖动投到左下 HUD，实际打开军队/星级页面；点击和
            # 双指缩放仍使用各自已验证的专用路径，单指地图滑动改用
            # Android input display 坐标，和 screenshot 的 1280×720 方向
            # 一致，并由 ADB 子进程超时保护。
            起点 = self.参考坐标转设备坐标(*起点)
            终点 = self.参考坐标转设备坐标(*终点)
            self.执行([
                "shell", "input", *self._输入显示参数(), "swipe",
                str(int(起点[0])), str(int(起点[1])),
                str(int(终点[0])), str(int(终点[1])),
                str(max(1, int(时长毫秒))),
            ], timeout=10)
            return True
        起点 = self.参考坐标转设备坐标(*起点)
        终点 = self.参考坐标转设备坐标(*终点)
        self.执行(["shell", "input", *self._输入显示参数(), "swipe", str(起点[0]), str(起点[1]),
                    str(终点[0]), str(终点[1]), str(max(1, int(时长毫秒)))], timeout=10)
        return True

    def 按键(self, 按键码: int | str) -> bool:
        self._验证目标()
        try:
            数字按键码 = int(按键码)
        except (TypeError, ValueError) as 异常:
            raise ADB错误(f"ADB 输入按键非法：{按键码}") from 异常
        if 数字按键码 in self.禁止系统按键码:
            # 这是安全拒绝，不抛异常，避免把一次无效的缩放请求升级成
            # 任务重启；调用方会自然继续当前识别流程。
            return False
        self._验证输入前台()
        self.执行(["shell", "input", *self._输入显示参数(), "keyevent", str(数字按键码)], timeout=8)
        return True

    def 获取属性(self, 属性名: str) -> str:
        输出 = self.执行(["shell", "getprop", 属性名], timeout=8)
        return 输出.decode("utf-8", errors="replace").strip() if isinstance(输出, bytes) else str(输出).strip()

    @staticmethod
    def _解析逻辑视口尺寸(文本: str, 逻辑显示ID: str | None = None) -> tuple[int, int] | None:
        """解析 ``dumpsys display`` / ``dumpsys input`` 的 logicalFrame 尺寸。"""
        内容 = str(文本 or "")
        候选块: list[tuple[bool, str]] = []
        for 匹配块 in re.finditer(r"DisplayViewport\{([^}]*)\}", 内容, re.S):
            块 = 匹配块.group(1)
            命中 = (
                bool(re.search(rf"\bdisplayId\s*=\s*{re.escape(逻辑显示ID)}\b", 块))
                if 逻辑显示ID is not None
                else bool(re.search(r"\bdisplayId\s*=\s*0\b", 块))
            )
            候选块.append((命中, 块))
        for 行 in 内容.splitlines():
            if "logicalFrame" not in 行:
                continue
            if "Viewport" in 行 or "displayId" in 行:
                命中 = (
                    bool(re.search(rf"\bdisplayId\s*=\s*{re.escape(逻辑显示ID)}\b", 行))
                    if 逻辑显示ID is not None
                    else bool(re.search(r"\bdisplayId\s*=\s*0\b", 行))
                )
                候选块.append((命中, 行))

        def 提取框(片段: str) -> tuple[int, int] | None:
            for 模式 in (
                r"\blogicalFrame=Rect\(\s*(\d+)\s*,\s*(\d+)\s*-\s*(\d+)\s*,\s*(\d+)\s*\)",
                r"\blogicalFrame=\[\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\]",
            ):
                匹配 = re.search(模式, 片段)
                if 匹配:
                    左, 上, 右, 下 = map(int, 匹配.groups())
                    宽, 高 = 右 - 左, 下 - 上
                    if 宽 > 0 and 高 > 0:
                        return 宽, 高
            return None

        # 指定 displayId 时只接受匹配项；未指定时优先 valid!=false 且 displayId=0，再退回首个有效项。
        def 优先排序(项: tuple[bool, str]) -> tuple[int, int]:
            命中, 片段 = 项
            无效 = bool(re.search(r"\bvalid\s*=\s*false\b", 片段, re.IGNORECASE))
            return (0 if not 无效 else 1, 0 if 命中 else 1)

        已排序 = sorted(候选块, key=优先排序)
        for 命中, 片段 in 已排序:
            if 命中:
                尺寸 = 提取框(片段)
                if 尺寸:
                    return 尺寸
        if 逻辑显示ID is None:
            for _, 片段 in 已排序:
                尺寸 = 提取框(片段)
                if 尺寸:
                    return 尺寸
            return 提取框(内容)
        return None

    @staticmethod
    def _解析当前旋转方向(文本: str) -> int | None:
        """解析 ``dumpsys window`` 的旋转角度（0/1/2/3）。"""
        内容 = str(文本 or "")
        映射 = {
            "0": 0, "90": 1, "180": 2, "270": 3,
            "1": 1, "2": 2, "3": 3,
        }
        for 模式 in (
            r"\bmCurrentRotation\s*=\s*(?:ROTATION_)?(\d+)\b",
            r"\bSurfaceOrientation\s*:\s*(\d+)\b",
        ):
            匹配 = re.search(模式, 内容, re.IGNORECASE)
            if 匹配:
                return 映射.get(匹配.group(1))
        return None

    def 查询屏幕尺寸(self) -> tuple[int, int] | None:
        if self._是MuMu连接():
            # MuMu organized display 的 ``wm size`` 可能只返回竖向物理
            # 尺寸 720×1280，而 CoC 实际所在 display 的窗口已经是
            # 横向 1280×720。输入坐标必须跟当前逻辑 display 一致，优先
            # 读取 display viewport 的逻辑尺寸，避免调用 MuMu Android 15
            # 上可能令 system_server 崩溃的 dumpsys window displays。
            try:
                逻辑显示ID = self._获取MuMu输入显示ID()
                if 逻辑显示ID:
                    输出 = self.执行(["shell", "dumpsys", "display"], timeout=8)
                    if isinstance(输出, bytes):
                        输出 = 输出.decode("utf-8", errors="replace")
                    尺寸 = self._解析逻辑视口尺寸(输出, 逻辑显示ID)
                    if 尺寸:
                        return 尺寸
            except (ADB错误, ValueError, TypeError, re.error):
                pass
        else:
            # 非 MuMu 设备（如 BlueStacks Air 原生竖屏）``wm size`` 报的是未旋转
            # 物理尺寸 1080×1920，优先读取 dumpsys display/input 的 logicalFrame。
            for 子命令 in (["shell", "dumpsys", "display"], ["shell", "dumpsys", "input"]):
                try:
                    输出 = self.执行(子命令, timeout=8)
                    if isinstance(输出, bytes):
                        输出 = 输出.decode("utf-8", errors="replace")
                    尺寸 = self._解析逻辑视口尺寸(输出)
                    if 尺寸:
                        return 尺寸
                except ADB错误 as 异常:
                    if "安全冷却" in str(异常):
                        raise
                except (ValueError, TypeError, re.error):
                    pass

        输出 = self.执行(["shell", "wm", "size"], timeout=8)
        if isinstance(输出, bytes):
            输出 = 输出.decode("utf-8", errors="replace")
        尺寸 = self.解析屏幕尺寸(输出)
        if 尺寸 and not self._是MuMu连接():
            try:
                窗口输出 = self.执行(["shell", "dumpsys", "window"], timeout=8)
                if isinstance(窗口输出, bytes):
                    窗口输出 = 窗口输出.decode("utf-8", errors="replace")
                旋转 = self._解析当前旋转方向(窗口输出)
                if 旋转 in (1, 3):
                    return 尺寸[1], 尺寸[0]
            except ADB错误 as 异常:
                if "安全冷却" in str(异常):
                    raise
            except (ValueError, TypeError, re.error):
                pass
        return 尺寸

    def 设置屏幕尺寸(self, 宽度: int = 800, 高度: int = 600) -> None:
        self._验证目标()
        宽度, 高度 = int(宽度), int(高度)
        if not 320 <= 宽度 <= 4096 or not 240 <= 高度 <= 4096:
            raise ADB错误("分辨率超出安全范围：宽度 320–4096，高度 240–4096。")
        self.执行(["shell", "wm", "size", f"{宽度}x{高度}"], timeout=8)
        self._屏幕尺寸 = (宽度, 高度)
        self._最近截图尺寸 = None

    def 恢复屏幕尺寸(self) -> None:
        self._验证目标()
        self.执行(["shell", "wm", "size", "reset"], timeout=8)
        self._屏幕尺寸 = None
        self._最近截图尺寸 = None

    def 是否已启动(self) -> bool:
        return self.获取属性("sys.boot_completed") == "1"

    def 是否进入安卓(self) -> bool:
        return self.是否已启动()

    def 打开应用(self, 包名: str) -> None:
        self._验证目标()
        if not 包名:
            raise ADB错误("游戏包名为空。")
        if self._是MuMu连接():
            # dumpsys activity activities 会遍历每个显示层的整份任务栈，
            # 在 MuMu Android 15 上曾触发 system_server 崩溃。输入服务的
            # FocusedWindows 同时给出真正焦点包名和逻辑 display，且不遍历栈。
            MuMu前台 = self._获取MuMu焦点包名()
            if MuMu前台 == 包名:
                return
        else:
            当前前台 = self.执行(
                ["shell", "dumpsys", "activity", "top-resumed"], timeout=8
            )
            if isinstance(当前前台, bytes):
                当前前台 = 当前前台.decode("utf-8", errors="replace")
            前台包名列表 = self._解析前台包名列表(当前前台)
            if 包名 in 前台包名列表:
                return
        # 不 force-stop：已运行的游戏进程不会被反复杀掉重启。
        # 部分雷电镜像没有 monkey 命令，先解析 MAIN/LAUNCHER Activity，
        # 再用系统自带的 am start 启动，兼容精简 Android 镜像。
        解析输出 = self.执行([
            "shell", "cmd", "package", "resolve-activity", "--brief",
            "-a", "android.intent.action.MAIN",
            "-c", "android.intent.category.LAUNCHER", 包名
        ], timeout=15)
        if isinstance(解析输出, bytes):
            解析输出 = 解析输出.decode("utf-8", errors="replace")
        组件 = next(
            (
                行.strip()
                for 行 in str(解析输出).splitlines()
                if "/" in 行
                and not 行.strip().startswith("priority=")
                # resolve-activity 的输出必须属于目标包名；不能因为
                # 厂商 ROM 返回额外组件行就把其他应用切到前台。
                and 行.strip().split("/", 1)[0] == 包名
            ),
            "",
        )
        if 组件:
            self.执行(["shell", "am", "start", "-n", 组件], timeout=20)
            return
        # 某些旧系统没有 resolve-activity 子命令，但仍支持按包名启动。
        self.执行([
            "shell", "am", "start", "-a", "android.intent.action.MAIN",
            "-c", "android.intent.category.LAUNCHER", "-p", 包名
        ], timeout=20)

    def 打开军队链接(self, 链接: str) -> None:
        """游戏已在前台时打开官方「军队分享链接」；只认这一种网址，别的一律不开。"""
        self._验证目标()
        self._验证输入前台()
        if not re.fullmatch(r"https://link\.clashofclans\.com/en\?action=CopyArmy&army=[a-z0-9_-]{4,400}", str(链接)):
            raise ADB错误("不是军队分享链接，拒绝打开")
        if (self._目标包名 or "com.supercell.clashofclans") != "com.supercell.clashofclans":
            raise ADB错误("军队分享链接只有国际服能开")
        # 网址里有 &，要整条加引号交给设备上的 shell
        self.执行(["shell", f"am start -a android.intent.action.VIEW -d '{链接}' com.supercell.clashofclans"], timeout=15)

    谷歌商店包名 = "com.android.vending"

    def 谷歌付款页开着(self) -> bool:
        """盖在最前面的是不是谷歌的付款单（只是在逛谷歌商店、更新游戏的不算）。"""
        出 = self.执行(["shell", "dumpsys", "activity", "top-resumed"], timeout=8)
        文 = 出.decode("utf-8", errors="replace") if isinstance(出, bytes) else str(出 or "")
        return any(
            f"{self.谷歌商店包名}/" in 行 and re.search(r"billing|acquire|purchase", 行, re.I)
            for 行 in 文.splitlines() if re.search(r"ResumedActivity|mActivityComponent=|cmp=", 行))

    def 关掉谷歌付款页(self) -> bool:
        """不碰屏幕：直接结束谷歌商店，付款单跟着消失，等于没买。"""
        if not self.谷歌付款页开着():
            return False
        self.执行(["shell", "am", "force-stop", self.谷歌商店包名], timeout=8)
        time.sleep(1.5)
        self._前台包名缓存 = ""
        return not self.谷歌付款页开着()

    def 获取当前前台包名(self, *, 强制刷新: bool = False) -> str:
        """读取当前前台 Activity 所属包名，不执行任何切换操作。"""
        if self._是MuMu连接():
            MuMu前台 = self._获取MuMu焦点包名()
            # MuMu 查询不明确时 fail closed；不能回退到后台历史 Activity。
            return MuMu前台 or ""
        当前时间 = time.monotonic()
        if (
            not 强制刷新
            and str(getattr(self, "_当前节流场景", "活跃")) == "低频"
            and getattr(self, "_前台包名缓存", "")
            and (当前时间 - float(getattr(self, "_前台包名缓存时间", 0.0) or 0.0))
            <= float(getattr(self, "_前台包名缓存有效秒数", 1.0) or 1.0)
        ):
            return self._前台包名缓存
        当前前台 = self.执行(
            ["shell", "dumpsys", "activity", "top-resumed"], timeout=8
        )
        if isinstance(当前前台, bytes):
            当前前台 = 当前前台.decode("utf-8", errors="replace")
        前台包名列表 = self._解析前台包名列表(当前前台)
        # 多显示下优先返回当前任务的目标包名，避免把 MuMu 启动器的
        # 辅助显示层当成真实前台，进而误拒绝 CoC 输入。
        if self._目标包名 and self._目标包名 in 前台包名列表:
            结果 = self._目标包名
        else:
            结果 = 前台包名列表[0] if 前台包名列表 else ""
        if 结果:
            self._前台包名缓存 = 结果
            self._前台包名缓存时间 = 当前时间
        return 结果

    def _获取MuMu焦点包名(self) -> str | None:
        """从 MuMu 输入服务的 FocusedWindows 读取真实焦点包名。"""
        try:
            输出 = self._获取MuMu窗口状态()
            if 输出 is None:
                return None
            return self._解析MuMu焦点包名(输出, self._目标包名)
        except (ADB错误, OSError, subprocess.TimeoutExpired):
            return None

    def _获取MuMu窗口状态(self) -> str | None:
        """读取并短暂缓存输入焦点；避免遍历 MuMu 的多显示 Activity 栈。"""
        当前时间 = time.monotonic()
        if (
            self._MuMu窗口状态缓存
            and 当前时间 - self._MuMu窗口状态缓存时间 <= 0.20
        ):
            return self._MuMu窗口状态缓存
        输出 = self.执行(["shell", "dumpsys", "input"], timeout=8)
        if isinstance(输出, bytes):
            输出 = 输出.decode("utf-8", errors="replace")
        self._MuMu窗口状态缓存 = str(输出)
        self._MuMu窗口状态缓存时间 = 当前时间
        return self._MuMu窗口状态缓存

    @staticmethod
    def _解析MuMu焦点包名(窗口输出: str, 目标包名: str = "") -> str | None:
        """解析 MuMu 输入服务的当前焦点；保留旧格式的只读兼容。"""
        文本 = str(窗口输出 or "")
        目标包名 = str(目标包名 or "").strip()
        if re.search(r"(?m)^\s*FocusedWindows:\s*$", 文本):
            焦点 = ADB设备操作类._解析MuMu输入焦点(文本)
            if not 焦点:
                return ""
            _逻辑ID, 包名 = 焦点
            return 包名 or ""
        活动分块 = re.split(
            r"\n\s*Display #(\d+) \(activities from top to bottom\):",
            "\n" + 文本,
        )
        if len(活动分块) > 1:
            前台包名 = []
            for 序号 in range(1, len(活动分块), 2):
                for 行 in 活动分块[序号 + 1].splitlines():
                    if "topResumedActivity=" not in 行:
                        continue
                    匹配 = re.search(r"\bu\d+\s+([A-Za-z0-9_.$-]+)/", 行)
                    if 匹配 and 匹配.group(1) not in 前台包名:
                        前台包名.append(匹配.group(1))
            if 目标包名 in 前台包名:
                return 目标包名
            return 前台包名[0] if 前台包名 else ""
        分块 = re.split(r"\n\s*Display:\s*mDisplayId=", "\n" + 文本)
        if len(分块) <= 1:
            return None

        当前焦点包名: list[str] = []
        应用焦点包名: list[str] = []

        def 提取包名(行: str) -> str:
            if "=null" in 行 or "= null" in 行:
                return ""
            匹配 = re.search(r"\bu\d+\s+([A-Za-z0-9_.$-]+)/", 行)
            return 匹配.group(1) if 匹配 else ""

        for 块 in 分块[1:]:
            for 行 in 块.splitlines():
                行 = 行.strip()
                if 行.startswith("mCurrentFocus="):
                    包名 = 提取包名(行)
                    if 包名 and 包名 not in 当前焦点包名:
                        当前焦点包名.append(包名)
                elif 行.startswith("mFocusedApp="):
                    包名 = 提取包名(行)
                    if 包名 and 包名 not in 应用焦点包名:
                        应用焦点包名.append(包名)

        if 目标包名 and 目标包名 in 当前焦点包名:
            return 目标包名
        if 目标包名 and 目标包名 in 应用焦点包名:
            return 目标包名
        if 当前焦点包名:
            return 当前焦点包名[0]
        if 应用焦点包名:
            return 应用焦点包名[0]
        return ""

    @staticmethod
    def _解析MuMu输入焦点(输出: str) -> tuple[str, str] | None:
        """从 dumpsys input 的 FocusedWindows 字段读取焦点 display 与包名。"""
        文本 = str(输出 or "")
        行列表 = 文本.splitlines()
        区段内 = False
        for 行 in 行列表:
            清理行 = 行.strip()
            if 清理行 == "FocusedWindows:":
                区段内 = True
                continue
            if not 区段内:
                continue
            if re.fullmatch(r"[A-Za-z][A-Za-z0-9 _-]*:", 清理行):
                break
            匹配 = re.match(
                r"displayId\s*=\s*(\d+)\s*,\s*name\s*=\s*['\"]([^'\"]*)['\"]",
                清理行,
            )
            if not 匹配:
                continue
            显示ID, 窗口名 = 匹配.groups()
            包名匹配 = re.search(
                r"(?:^|\s)(?:u\d+\s+)?([A-Za-z0-9_.$-]+)/[A-Za-z0-9_.$/-]+",
                窗口名,
            )
            return 显示ID, 包名匹配.group(1) if 包名匹配 else ""
        return None

    @staticmethod
    def _解析前台包名列表(文本: str) -> list[str]:
        """从 top-resumed 或旧版 dumpsys 输出中提取前台 Activity 包名。"""
        结果 = []
        for 行 in str(文本 or "").splitlines():
            包名字段 = re.match(r"^\s*packageName\s*=\s*([^\s]+)", 行)
            if 包名字段:
                包名 = 包名字段.group(1)
                if 包名 and 包名 not in 结果:
                    结果.append(包名)
                continue
            if "mResumedActivity" not in 行 and "topResumedActivity" not in 行:
                continue
            # 兼容 ActivityRecord{... u0 package/activity ...}，并保留
            # 不带 uN 的旧 Android 输出格式。
            匹配 = re.search(r"(?:\bu\d+\s+)?([A-Za-z0-9_.$-]+)/", 行)
            if 匹配 and 匹配.group(1) not in 结果:
                结果.append(匹配.group(1))
        return 结果

    def 游戏内拉远视距(self, 次数: int = 5, 间隔毫秒: int = 180, *, 连续参数=None) -> bool:
        """向已确认在前台的 CoC 发送真实双指捏合以拉远视距。

        CoC 的缩放是多点触控手势，MuMu 的 ``input keyevent F5`` 虽然返回
        成功，但不会改变游戏画面。MuMu 多显示下先定位 CoC 对应的
        ``/dev/input/eventN``，再注入 protocol-B 双指事件；找不到明确的
        触摸设备时不发送任何猜测输入，避免误触启动器或其他显示层。
        """
        self._验证目标()
        次数 = max(1, min(3, int(次数)))
        if 连续参数 is None:
            连续参数 = getattr(self, "连续捏合参数", None)
        if 连续参数 is not None and (self._是MuMu连接() or not self._是Mac版BlueStacks连接()):
            raise ValueError("连续二进制捏合目前仅支持 Mac 版 BlueStacks")

        if self._是MuMu连接():
            self._验证输入前台()
            触摸设备 = self._获取MuMu触摸事件设备()
            if not 触摸设备:
                raise ADB错误(
                    "无法定位 CoC display 对应的 MuMu 触摸设备；"
                    "已禁止发送无 display 目标的缩放输入。"
                )
            事件设备, 原始宽度, 原始高度 = 触摸设备
            屏幕宽度, 屏幕高度 = self.取屏幕尺寸()
            脚本 = self._生成MuMu缩放脚本(
                事件设备,
                原始宽度,
                原始高度,
                屏幕宽度,
                屏幕高度,
                次数,
            )
            self.执行(self._设备shell脚本参数(脚本), timeout=max(15, 次数 * 15))
            return True

        if self._是Mac版BlueStacks连接():
            self._验证输入前台()
            触摸设备 = self._获取BlueStacks触摸事件设备()
            if not 触摸设备:
                raise ADB错误(
                    "无法定位 BlueStacks 多点触控设备；"
                    "已禁止发送无效 F5 按键作为拉远视距。"
                )
            事件设备, 原始宽度, 原始高度 = 触摸设备
            当前基数 = int(getattr(self, "_BlueStacks捏合追踪序号", 1600) or 1600)
            for 序号 in range(次数):
                if 连续参数 is not None:
                    from 模块.连续捏合 import 执行捏合

                    self._BlueStacks捏合追踪序号 = 1600 + ((当前基数 - 1600 + 2) % 50000)
                    if not 执行捏合(self, 触摸设备, 连续参数, 当前基数, 序号):
                        return False
                    当前基数 = self._BlueStacks捏合追踪序号
                    continue
                快 = self._快捏合(触摸设备, 当前基数, 序号)
                if 快 == "停止":
                    return False
                if 快 == "好了":
                    当前基数 = 1600 + ((当前基数 - 1600 + 2) % 50000)
                    self._BlueStacks捏合追踪序号 = 当前基数
                    if 序号 >= 1:
                        return True      # 快手势捏两次就到最远
                    time.sleep(0.08)
                    continue
                self._验证输入前台()
                脚本 = self._生成通用双指缩放脚本(
                    事件设备,
                    原始宽度,
                    原始高度,
                    追踪基数=当前基数,
                    对角方向=序号,
                )
                当前基数 = 1600 + ((当前基数 - 1600 + 2) % 50000)
                self._BlueStacks捏合追踪序号 = 当前基数
                self.执行(self._设备shell脚本参数(脚本), timeout=20)
                if 序号 + 1 < 次数:
                    time.sleep(0.08)
            return True

        if self._是实体设备连接():
            self._验证输入前台()
            # scrcpy 注入使用原生显示坐标；虚拟 16:9 尺寸只给识别管线用。
            if self._原生屏幕尺寸 is None:
                self.获取屏幕图像cv(0, 0, 2000, 2000)
            屏幕宽度, 屏幕高度 = self._原生屏幕尺寸 or self.取屏幕尺寸()
            from 模块.Scrcpy控制 import Scrcpy错误, 双指拉远视距 as scrcpy双指拉远视距

            try:
                return scrcpy双指拉远视距(
                    self.adb路径,
                    self.设备序列号,
                    屏幕宽度,
                    屏幕高度,
                    次数=次数,
                    间隔毫秒=间隔毫秒,
                    前置检查=self._验证输入前台,
                    adb环境=self._ADB子进程环境(),
                    runner=self._runner,
                )
            except Scrcpy错误 as 异常:
                raise ADB错误(f"实体手机 Scrcpy 双指拉远视距失败：{异常}") from 异常

        # 非 MuMu/BlueStacks/实体手机设备保留旧兼容路径；当前项目的 MuMu、
        # BlueStacks Air 与实体手机均走上面的真实多点触控实现，不再把无效 F5 当成成功。
        间隔毫秒 = max(80, min(500, int(间隔毫秒)))
        for 序号 in range(次数):
            self._验证输入前台()
            self.执行(["shell", "input", "keyevent", "135"], timeout=8)
            if 序号 + 1 < 次数:
                time.sleep(间隔毫秒 / 1000)
        return True

    def _快捏合(self, 触摸设备, 追踪基数: int, 方向: int) -> str:
        """rc337：整包写触摸事件，一次约 0.8 秒（逐条 sendevent 一次约 3.2 秒，一天要拉远约 170 次）。

        12/22 实机：从最近处捏两次就到最远，6 次都和旧手势停在同一画面，没有残留触点。
        写不进去就记住，这次运行都改用旧手势；上一次没拉远成功的重试也用旧手势。
        """
        if getattr(self, "_快捏合不可用", False) or getattr(self, "_重试用旧捏合", False):
            return "用旧的"
        from 模块.连续捏合 import 执行捏合, 捏合参数

        try:
            return "好了" if 执行捏合(self, 触摸设备, 捏合参数(), 追踪基数, 方向) else "停止"
        except (ADB错误, ValueError):
            记录当前异常()
            self._快捏合不可用 = True
            return "用旧的"

    # dumpsys input 里能区分“Android 层残留按下触点”与“游戏内部幽灵触点”的行。
    _触控诊断关键词 = (
        "Last Raw Touch", "Last Cooked Touch", "TouchStatesByDisplay", "TouchStates",
        "pointerIds", "PointerIds", "down=", "Pointers:",
    )

    @classmethod
    def 提取触控诊断摘要(cls, 文本: str, 最多行数: int = 12) -> str:
        """从 ``dumpsys input`` 输出中只摘取触点状态相关行（只读诊断用）。"""
        行列表: list[str] = []
        for 原始行 in str(文本 or "").splitlines():
            行 = " ".join(原始行.split())
            if 行 and any(词 in 行 for 词 in cls._触控诊断关键词):
                行列表.append(行[:160])
                if len(行列表) >= 最多行数:
                    break
        return " | ".join(行列表) if 行列表 else "未找到触点状态行"

    def 读取触控诊断(self) -> str:
        """只读：``dumpsys input`` 触点状态摘要，不发送任何输入。

        rc188 实机首个双指拉远后触控卡住（单击 UI 正常、地图下兵与捏合无效，
        切后台无效、游戏内重新载入才恢复）。若此处仍有按下的触点，说明 Android
        层（InputReader/Dispatcher）残留；若全为 0 则是游戏内部的幽灵触点。
        """
        try:
            输出 = self.执行(["shell", "dumpsys", "input"], timeout=8)
            if isinstance(输出, bytes):
                输出 = 输出.decode("utf-8", errors="ignore")
            return self.提取触控诊断摘要(输出)
        except Exception as 异常:  # 诊断失败绝不影响主流程
            记录当前异常()
            return f"触控诊断读取失败：{type(异常).__name__}"

    def 重置游戏触控状态(self, 包名: str | None = None) -> tuple[bool, str]:
        """把前台 CoC 切到后台再 ``am start`` 拉回，让游戏重置内部触控状态；严禁 force-stop/kill。

        rc182 实机：人工 ``input swipe`` 与机器人 sendevent 拖动重叠后，游戏内部残留
        一个“未抬起”的触点，此后所有双指捏合都被当成单指平移，视距无法拉远
        （进攻侦察页同样拉近，搜敌一直识别不到资源建筑）。``input motionevent CANCEL``
        无效；只有 Activity onPause/onResume 能清掉。HOME 在 ``禁止系统按键码`` 中，
        这里是唯一受控例外：仅当目标游戏已在前台时发送，随后立即 ``am start`` 拉回，
        并复核前台包名；调用方负责冷却与主页确认。
        """
        self._验证目标()
        目标包名 = str(包名 or self._目标包名 or "").strip()
        if not 目标包名:
            return False, "游戏包名为空，不做触控重置"
        try:
            当前前台 = str(self.获取当前前台包名(强制刷新=True) or "").strip()
        except Exception as 异常:
            记录当前异常()
            return False, f"前台包名查询失败，不做触控重置：{异常}"
        if 当前前台 != 目标包名:
            return False, f"游戏不在前台（当前：{当前前台 or '未知'}），不做触控重置"
        self._验证输入前台()
        self.执行(["shell", "input", *self._输入显示参数(), "keyevent", "3"], timeout=8)
        time.sleep(2.0)
        self.打开应用(目标包名)
        for _ in range(5):
            time.sleep(1.0)
            try:
                if str(self.获取当前前台包名(强制刷新=True) or "").strip() == 目标包名:
                    return True, "已切后台并 am start 拉回前台（未结束进程）"
            except Exception:
                记录当前异常()
                continue
        self.打开应用(目标包名)
        return False, "切后台后未能确认游戏回到前台，已再次 am start"

    def 应用进程还在(self, 包名: str | None = None) -> bool | None:
        """游戏进程在不在；查不出来返回 None（不当成闪退）。"""
        目标包名 = str(包名 or self._目标包名 or "").strip()
        if not 目标包名:
            return None
        try:
            出 = self.执行(["shell", f"pidof {目标包名}; echo end"], timeout=8)
        except Exception:
            记录当前异常()
            return None
        if isinstance(出, bytes):
            出 = 出.decode("utf-8", errors="replace")
        行们 = str(出 or "").split()
        if not 行们 or 行们[-1] != "end" or not all(行.isdigit() for 行 in 行们[:-1]):
            return None
        return len(行们) > 1

    退出原因说法 = {1: "游戏自己退出", 2: "被手机系统结束", 3: "模拟器内存不够，被系统关掉", 4: "游戏崩溃", 5: "游戏崩溃",
              6: "游戏没有响应，被关掉", 10: "有人或别的程序把它关了", 11: "有人或别的程序把它关了", 13: "被手机系统结束"}

    def 最近一次退出(self, 包名: str | None = None, 几秒内: float = 900.0) -> str:
        """问安卓（11 起）游戏上一次为什么退出，只读；不是刚退出的、查不到的都返回空字。

        rc377：12/23 凌晨几次「闪退」猜了一天，查这个才知道是测试时用命令关掉的，不是游戏不稳。
        """
        目标包名 = str(包名 or self._目标包名 or "").strip()
        if not 目标包名:
            return ""
        try:
            出 = self.执行(["shell", f"date '+now=%Y-%m-%d %H:%M:%S'; dumpsys activity exit-info {目标包名}"], timeout=8)
            文 = 出.decode("utf-8", errors="replace") if isinstance(出, bytes) else str(出 or "")
            现在 = re.search(r"now=(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)", 文)
            if 现在 is None:
                return ""
            转 = lambda 字: time.mktime(time.strptime(字, "%Y-%m-%d %H:%M:%S"))  # noqa: E731
            最近 = None
            for 段 in 文.split("ApplicationExitInfo #")[1:]:
                时, 因 = re.search(r"timestamp=(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)", 段), re.search(r"process=(\S+) reason=(\d+)", 段)
                if 时 and 因 and 因.group(1) == 目标包名 and (最近 is None or 时.group(1) > 最近[0]):      # 内嵌网页也有自己的一条，不算
                    最近 = (时.group(1), int(因.group(2)))
            if 最近 is None or not -5.0 <= 转(现在.group(1)) - 转(最近[0]) <= 几秒内:
                return ""
            return f"{最近[0][11:]} {self.退出原因说法.get(最近[1], f'原因代号 {最近[1]}')}"
        except Exception:
            记录当前异常()
            return ""

    def 安全拉起游戏应用(self, 包名: str | None = None) -> tuple[bool, str]:
        """仅在确认目标游戏不在前台时，通过 ``am start`` 拉回前台；严禁 force-stop/kill。

        若游戏已经在前台，直接返回 ``(False, 原因)`` 不做任何多余操作。
        """
        self._验证目标()
        目标包名 = str(包名 or self._目标包名 or "").strip()
        if not 目标包名:
            return False, "游戏包名为空，无法拉起"
        try:
            当前前台 = str(self.获取当前前台包名(强制刷新=True) or "").strip()
        except Exception as 异常:
            记录当前异常()
            return False, f"前台包名查询失败，跳过 am start：{异常}"
        if not 当前前台:
            return False, "前台包名查询为空，无法确认游戏不在前台，跳过 am start"
        if 当前前台 == 目标包名:
            return False, f"游戏（{目标包名}）已在前台，无需重新拉起"
        退出 = self.最近一次退出(目标包名)
        self.打开应用(目标包名)
        return True, f"已通过 am start 将 {目标包名} 拉回前台（原前台：{当前前台}）" + (f"；安卓记录：{退出}" if 退出 else "")

    def 关闭模拟器中的应用(self, 包名: str) -> None:
        raise ADB错误(
            f"安全保护已阻止结束应用：{包名 or '未知包名'}。"
            "ADB 模式不会主动关闭游戏，请从模拟器界面手动退出。"
        )

