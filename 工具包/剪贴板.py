"""读写电脑剪贴板的文字；macOS 用系统命令，Windows 直接调用系统接口。

不用 Qt 的剪贴板：任务线程不能碰界面对象。其他系统一律当作没有剪贴板。
"""
from __future__ import annotations

import subprocess
import sys
import time

_文字格式 = 13      # CF_UNICODETEXT


def 可用() -> bool:
    return sys.platform in ("darwin", "win32")


def 读文字() -> str:
    """剪贴板里没有文字（比如是图片）时返回空字符串。"""
    if sys.platform == "darwin":
        return subprocess.run(["pbpaste"], capture_output=True, timeout=5).stdout.decode("utf-8", "replace")
    if sys.platform == "win32":
        return _Windows读()
    return ""


def 写文字(文本: str) -> None:
    if sys.platform == "darwin":
        subprocess.run(["pbcopy"], input=文本.encode("utf-8"), timeout=5)
    elif sys.platform == "win32":
        _Windows写(文本)


def _Windows接口():
    import ctypes
    from ctypes import wintypes

    用户, 内核 = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    用户.OpenClipboard.argtypes = [wintypes.HWND]
    用户.GetClipboardData.argtypes, 用户.GetClipboardData.restype = [wintypes.UINT], wintypes.HANDLE
    用户.SetClipboardData.argtypes, 用户.SetClipboardData.restype = [wintypes.UINT, wintypes.HANDLE], wintypes.HANDLE
    内核.GlobalAlloc.argtypes, 内核.GlobalAlloc.restype = [wintypes.UINT, ctypes.c_size_t], wintypes.HGLOBAL
    内核.GlobalLock.argtypes, 内核.GlobalLock.restype = [wintypes.HGLOBAL], wintypes.LPVOID
    内核.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    内核.GlobalFree.argtypes = [wintypes.HGLOBAL]
    return ctypes, 用户, 内核


def _打开(用户) -> None:
    """别的程序正占用时会失败，等一下再试。"""
    for _ in range(20):
        if 用户.OpenClipboard(None):
            return
        time.sleep(0.05)
    raise OSError("剪贴板被其他程序占用")


def _Windows读() -> str:
    ctypes, 用户, 内核 = _Windows接口()
    _打开(用户)
    try:
        句柄 = 用户.GetClipboardData(_文字格式)
        地址 = 内核.GlobalLock(句柄) if 句柄 else None
        if not 地址:
            return ""
        try:
            return ctypes.wstring_at(地址)
        finally:
            内核.GlobalUnlock(句柄)
    finally:
        用户.CloseClipboard()


def _Windows写(文本: str) -> None:
    ctypes, 用户, 内核 = _Windows接口()
    数据 = 文本.encode("utf-16-le") + b"\0\0"
    句柄 = 内核.GlobalAlloc(0x0002, len(数据))      # GMEM_MOVEABLE
    if not 句柄:
        raise OSError("剪贴板内存申请失败")
    ctypes.memmove(内核.GlobalLock(句柄), 数据, len(数据))
    内核.GlobalUnlock(句柄)
    try:
        _打开(用户)
    except OSError:
        内核.GlobalFree(句柄)
        raise
    try:
        用户.EmptyClipboard()
        if not 用户.SetClipboardData(_文字格式, 句柄):      # 成功后内存归系统管
            内核.GlobalFree(句柄)
            raise OSError("写剪贴板失败")
    finally:
        用户.CloseClipboard()
