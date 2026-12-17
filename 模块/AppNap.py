"""macOS App Nap 控制（rc180 P6）。

``caffeinate -i`` 只阻止系统空闲睡眠，不阻止 App Nap：COCauto 窗口被隐藏、最小化或被
BlueStacks 完全遮住时，macOS 可能合并计时器并把线程降到 background QoS，
``停止事件.wait(0.25)`` 会变成秒级，截图/识别间隔被拉长。机器人运行期间用
``NSProcessInfo.beginActivityWithOptions:reason:`` 声明一个用户发起的活动即可关闭
App Nap；停止或暂停时 ``endActivity:``。

实现：优先用 PyObjC（若已打包），否则用 ctypes 直接调用 Objective-C runtime，
不新增依赖。只在 macOS 上生效，其它平台全部是空操作。不影响系统睡眠策略
（选项里保留 AllowingIdleSystemSleep，睡眠仍由 caffeinate 控制）。
"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import ctypes
import ctypes.util
import sys
import threading
from typing import Any

# NSActivityUserInitiatedAllowingIdleSystemSleep = NSActivityUserInitiated & ~NSActivityIdleSystemSleepDisabled
NSActivityIdleSystemSleepDisabled = 1 << 20
NSActivityUserInitiated = 0x00FFFFFF | NSActivityIdleSystemSleepDisabled
NSActivityUserInitiatedAllowingIdleSystemSleep = NSActivityUserInitiated & ~NSActivityIdleSystemSleepDisabled


class _ObjC运行时:
    """最小的 ctypes Objective-C 桥：只用到 NSProcessInfo / NSString。"""

    def __init__(self) -> None:
        objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc") or "/usr/lib/libobjc.A.dylib")
        ctypes.cdll.LoadLibrary(
            "/System/Library/Frameworks/Foundation.framework/Foundation"
        )
        self._objc = objc
        objc.objc_getClass.restype = ctypes.c_void_p
        objc.objc_getClass.argtypes = [ctypes.c_char_p]
        objc.sel_registerName.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        self._发送地址 = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value

    def _函数(self, 返回类型, *参数类型):
        return ctypes.CFUNCTYPE(返回类型, ctypes.c_void_p, ctypes.c_void_p, *参数类型)(self._发送地址)

    def 类(self, 名称: str) -> int:
        return self._objc.objc_getClass(名称.encode())

    def 选择器(self, 名称: str) -> int:
        return self._objc.sel_registerName(名称.encode())

    def 开始活动(self, 原因: str) -> int:
        进程信息 = self._函数(ctypes.c_void_p)(self.类("NSProcessInfo"), self.选择器("processInfo"))
        原因串 = self._函数(ctypes.c_void_p, ctypes.c_char_p)(
            self.类("NSString"), self.选择器("stringWithUTF8String:"), 原因.encode("utf-8")
        )
        令牌 = self._函数(ctypes.c_void_p, ctypes.c_uint64, ctypes.c_void_p)(
            进程信息,
            self.选择器("beginActivityWithOptions:reason:"),
            NSActivityUserInitiatedAllowingIdleSystemSleep,
            原因串,
        )
        if not 令牌:
            raise RuntimeError("beginActivityWithOptions 返回空")
        # 返回值是 autoreleased 对象：显式 retain，避免主线程自动释放池回收后活动意外结束。
        self._函数(ctypes.c_void_p)(令牌, self.选择器("retain"))
        return int(令牌)

    def 结束活动(self, 令牌: int) -> None:
        进程信息 = self._函数(ctypes.c_void_p)(self.类("NSProcessInfo"), self.选择器("processInfo"))
        self._函数(None, ctypes.c_void_p)(进程信息, self.选择器("endActivity:"), ctypes.c_void_p(令牌))
        self._函数(None)(ctypes.c_void_p(令牌), self.选择器("release"))


class _PyObjC后端:
    def __init__(self) -> None:
        from Foundation import NSProcessInfo  # type: ignore[import-not-found]

        self._进程信息 = NSProcessInfo.processInfo()

    def 开始活动(self, 原因: str) -> Any:
        return self._进程信息.beginActivityWithOptions_reason_(
            NSActivityUserInitiatedAllowingIdleSystemSleep, 原因
        )

    def 结束活动(self, 令牌: Any) -> None:
        self._进程信息.endActivity_(令牌)


def 创建默认后端(平台名称: str | None = None):
    """macOS 返回可用后端（PyObjC 优先，其次 ctypes）；其它平台或失败返回 None。"""
    if (sys.platform if 平台名称 is None else 平台名称) != "darwin":
        return None
    try:
        return _PyObjC后端()
    except Exception:
        记录当前异常()
    try:
        return _ObjC运行时()
    except Exception:
        记录当前异常()
        return None


class AppNap控制器:
    """引用式开关：保持中 → 持有一个 NSActivity 令牌；释放 → endActivity。"""

    def __init__(self, 后端: Any = "默认", *, 日志回调=None) -> None:
        self._后端参数 = 后端
        self._后端 = None
        self._令牌: Any = None
        self._锁 = threading.Lock()
        self._日志回调 = 日志回调
        self.后端名称 = ""

    def _取后端(self):
        if self._后端 is None:
            self._后端 = 创建默认后端() if self._后端参数 == "默认" else self._后端参数
            self.后端名称 = type(self._后端).__name__ if self._后端 is not None else "无"
        return self._后端

    @property
    def 已禁用AppNap(self) -> bool:
        return self._令牌 is not None

    def 禁用(self, 原因: str = "COCauto 自动化运行中") -> bool:
        with self._锁:
            if self._令牌 is not None:
                return True
            后端 = self._取后端()
            if 后端 is None:
                return False
            try:
                self._令牌 = 后端.开始活动(原因)
                return True
            except Exception as 异常:
                self._记录(f"关闭 App Nap 失败（忽略并继续运行）：{异常}")
                self._令牌 = None
                return False

    def 恢复(self) -> bool:
        with self._锁:
            令牌, self._令牌 = self._令牌, None
            if 令牌 is None:
                return True
            try:
                self._取后端().结束活动(令牌)
                return True
            except Exception as 异常:
                self._记录(f"恢复 App Nap 失败（忽略）：{异常}")
                return False

    def _记录(self, 消息: str) -> None:
        if callable(self._日志回调):
            try:
                self._日志回调(消息)
            except Exception:
                记录当前异常()
