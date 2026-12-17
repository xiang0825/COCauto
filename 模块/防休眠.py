"""跨平台防系统自动休眠控制器（Windows SetThreadExecutionState / macOS caffeinate）。"""

from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import ctypes
import os
import shutil
import subprocess
import sys
import threading
from typing import Any, Callable

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002


def _获取Windows执行状态API(平台名称: str | None = None) -> Callable[[int], Any] | None:
    当前平台 = sys.platform if 平台名称 is None else str(平台名称)
    if 当前平台 != "win32":
        return None
    windll = getattr(ctypes, "windll", None)
    if windll is None:
        return None
    kernel32 = getattr(windll, "kernel32", None)
    if kernel32 is None:
        return None
    函数 = getattr(kernel32, "SetThreadExecutionState", None)
    return 函数 if callable(函数) else None


class 防休眠控制器:
    """封装系统防休眠（Windows ``SetThreadExecutionState`` / macOS ``caffeinate``）。"""

    def __init__(
        self,
        执行状态函数: Callable[[int], Any] | None = None,
        *,
        平台名称: str | None = None,
        日志回调: Callable[[str], Any] | None = None,
        进程启动器: Callable[..., Any] | None = None,
        AppNap后端: Any = None,
    ) -> None:
        self._自定义执行函数 = 执行状态函数
        self._平台名称 = sys.platform if 平台名称 is None else str(平台名称)
        self._日志回调 = 日志回调
        self._进程启动器 = 进程启动器
        # rc180 P6：运行期间同时关闭 App Nap。未注入后端时，只有生产路径
        # （未注入进程启动器的真实 macOS）才使用系统 NSProcessInfo；测试注入
        # 进程启动器时保持纯模拟，不触碰系统。
        self._AppNap = None
        if AppNap后端 is not None or 进程启动器 is None:
            from 模块.AppNap import AppNap控制器

            self._AppNap = AppNap控制器(
                "默认" if AppNap后端 is None else AppNap后端, 日志回调=日志回调
            )
        self._caffeinate进程: Any = None
        self._锁 = threading.RLock()
        self._活跃线程集合: set[int] = set()
        self._绑定线程ID: int | None = None
        self._调用记录: list[int] = []
        self._线程调用记录: list[tuple[int, int]] = []

    @property
    def 已禁用AppNap(self) -> bool:
        return bool(self._AppNap is not None and self._AppNap.已禁用AppNap)

    @property
    def 当前已阻止休眠(self) -> bool:
        with self._锁:
            return bool(self._活跃线程集合)

    @property
    def 当前线程已阻止休眠(self) -> bool:
        当前线程 = threading.get_ident()
        with self._锁:
            return 当前线程 in self._活跃线程集合

    @property
    def 活跃线程集合(self) -> frozenset[int]:
        with self._锁:
            return frozenset(self._活跃线程集合)

    @property
    def 绑定线程ID(self) -> int | None:
        with self._锁:
            return self._绑定线程ID

    def 绑定线程(self, 线程ID: int | None = None) -> int:
        """绑定允许修改 SetThreadExecutionState 的唯一工作线程。"""
        目标线程 = threading.get_ident() if 线程ID is None else int(线程ID)
        with self._锁:
            self._绑定线程ID = 目标线程
            return 目标线程

    def 解除绑定线程(self) -> None:
        with self._锁:
            self._绑定线程ID = None

    def _使用macOS模式(self) -> bool:
        return self._自定义执行函数 is None and self._平台名称 == "darwin"

    @property
    def 平台支持(self) -> bool:
        if self._使用macOS模式():
            return self._进程启动器 is not None or shutil.which("caffeinate") is not None
        return self._解析后端() is not None

    def _解析后端(self) -> Callable[[int], Any] | None:
        if self._自定义执行函数 is not None:
            return self._自定义执行函数
        return _获取Windows执行状态API(self._平台名称)

    def _启动macOS防休眠进程(self) -> bool:
        现有 = self._caffeinate进程
        if 现有 is not None:
            try:
                if 现有.poll() is None:
                    return True
            except Exception:
                记录当前异常()
            self._caffeinate进程 = None
        启动器 = self._进程启动器 if self._进程启动器 is not None else subprocess.Popen
        命令 = ["caffeinate", "-i", "-w", str(os.getpid())]
        try:
            self._caffeinate进程 = 启动器(
                命令,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
        except Exception as 异常:
            self._记录日志(f"启动 macOS caffeinate 防休眠失败（忽略并继续运行）：{异常}")
            self._caffeinate进程 = None
            return False

    def _停止macOS防休眠进程(self) -> bool:
        进程 = self._caffeinate进程
        self._caffeinate进程 = None
        if 进程 is None:
            return True
        try:
            if 进程.poll() is None:
                进程.terminate()
                try:
                    进程.wait(timeout=2.0)
                except Exception:
                    记录当前异常()
                    kill = getattr(进程, "kill", None)
                    if callable(kill):
                        kill()
                    进程.wait(timeout=1.0)
            return True
        except Exception as 异常:
            self._记录日志(f"停止 macOS caffeinate 防休眠进程失败（忽略并继续运行）：{异常}")
            return False

    def _记录日志(self, 消息: str) -> None:
        回调 = self._日志回调
        if callable(回调):
            try:
                回调(消息)
            except Exception:
                记录当前异常()

    def _安全调用(self, 标志位: int) -> bool:
        后端 = self._解析后端()
        if 后端 is None:
            return False
        当前线程 = threading.get_ident()
        try:
            结果 = 后端(int(标志位))
            self._调用记录.append(int(标志位))
            self._线程调用记录.append((当前线程, int(标志位)))
            # Windows SetThreadExecutionState 返回 0 (NULL) 表示失败；
            # 测试注入的模拟函数可能返回 True / None / 非零整数。
            if 结果 == 0 and 结果 is not False:
                return False
            if 结果 is False:
                return False
            return True
        except Exception as 异常:
            self._记录日志(f"设置系统防休眠状态失败（忽略并继续运行）：{异常}")
            return False

    def 保持唤醒(self) -> bool:
        """在当前工作线程阻止系统自动进入休眠（允许显示器按电源计划自行息屏）。"""
        当前线程 = threading.get_ident()
        with self._锁:
            if self._绑定线程ID is not None and 当前线程 != self._绑定线程ID:
                self._记录日志(
                    f"拒绝在非工作线程({当前线程})保持唤醒（允许线程={self._绑定线程ID}）"
                )
                return False
            if 当前线程 in self._活跃线程集合:
                return True
            if self._使用macOS模式():
                成功 = self._启动macOS防休眠进程()
                if 成功:
                    self._活跃线程集合.add(当前线程)
                if self._AppNap is not None:
                    self._AppNap.禁用()
                return 成功
            成功 = self._安全调用(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
            if 成功:
                self._活跃线程集合.add(当前线程)
            return 成功

    def 允许休眠(self) -> bool:
        """在当前工作线程恢复系统默认休眠策略。"""
        当前线程 = threading.get_ident()
        with self._锁:
            if self._绑定线程ID is not None and 当前线程 != self._绑定线程ID:
                self._记录日志(
                    f"拒绝在非工作线程({当前线程})调用允许休眠（允许线程={self._绑定线程ID}）"
                )
                return False
            if 当前线程 not in self._活跃线程集合:
                return True
            if self._使用macOS模式():
                self._活跃线程集合.discard(当前线程)
                if not self._活跃线程集合:
                    if self._AppNap is not None:
                        self._AppNap.恢复()
                    return self._停止macOS防休眠进程()
                return True
            成功 = self._安全调用(ES_CONTINUOUS)
            self._活跃线程集合.discard(当前线程)
            return 成功

    def 同步运行状态(self, 运行中: bool) -> bool:
        """按运行/暂停状态同步防休眠状态，并确保当前工作线程状态一致。"""
        if 运行中:
            return self.保持唤醒()
        return self.允许休眠()

    def __enter__(self) -> "防休眠控制器":
        self.保持唤醒()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> bool:
        self.允许休眠()
        return False
