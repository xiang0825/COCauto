"""单实例：Windows 使用命名互斥体，macOS/类 Unix 使用 fcntl.flock 文件锁，本地套接字用来唤醒已有窗口。

Windows 上 QLocalServer 允许同名重复监听，不能单独作为锁；互斥体与
fcntl.flock 文件锁均由操作系统在进程退出（包括崩溃）时自动释放，
不会留下永久的“孤立锁”。
"""
from __future__ import annotations

import ctypes
import errno
import logging
import os
import sys
import tempfile
import time
from pathlib import Path

from PySide6.QtNetwork import QLocalServer, QLocalSocket

_日志 = logging.getLogger(__name__)

名称 = "COCAUTO_DESKTOP_CONSOLE"
锁文件名 = "cocauto.lock"
_互斥体 = None
_文件锁句柄 = None


def 获取单实例锁文件路径(锁目录: str | Path | None = None) -> Path:
    """返回非 Windows 平台的单实例锁文件路径，优先放在用户数据目录下。"""
    if 锁目录 is not None:
        目录 = Path(锁目录)
        目录.mkdir(parents=True, exist_ok=True)
        return 目录 / 锁文件名
    if sys.platform == "darwin":
        try:
            from 工具包.运行路径 import 获取macOS数据根目录
            目录 = 获取macOS数据根目录(创建=True)
            目录.mkdir(parents=True, exist_ok=True)
            return 目录 / 锁文件名
        except Exception:
            pass
    return Path(tempfile.gettempdir()) / 锁文件名


def 释放单实例锁() -> None:
    """显式释放当前进程持有的非 Windows 文件锁（主要用于退出清理与单测）。"""
    global _文件锁句柄
    句柄 = _文件锁句柄
    _文件锁句柄 = None
    if 句柄 is not None:
        try:
            import fcntl
            fcntl.flock(句柄.fileno(), fcntl.LOCK_UN)
        except Exception:
            pass
        try:
            句柄.close()
        except Exception:
            pass


def _获取互斥体(锁路径: str | Path | None = None) -> bool:
    """返回 True 表示本进程是唯一实例。"""
    global _互斥体, _文件锁句柄
    if sys.platform == "win32":
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        _互斥体 = kernel32.CreateMutexW(None, False, f"Local\\{名称}")
        if not _互斥体:
            return True
        return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS

    if _文件锁句柄 is not None:
        return True
    try:
        import fcntl
    except ImportError:
        return True

    try:
        目标路径 = Path(锁路径) if 锁路径 is not None else 获取单实例锁文件路径()
        目标路径.parent.mkdir(parents=True, exist_ok=True)
        句柄 = open(目标路径, "a+", encoding="utf-8")
    except OSError as 异常:
        _日志.warning("无法打开单实例锁文件 %s，按允许启动继续：%s", 锁路径 or 锁文件名, 异常)
        return True
    try:
        fcntl.flock(句柄.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as 异常:
        try:
            句柄.close()
        except Exception:
            pass
        if 异常.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
            return False
        _日志.warning(
            "单实例文件锁 flock 异常（errno=%s），按允许启动继续：%s",
            异常.errno,
            异常,
        )
        return True
    try:
        句柄.seek(0)
        句柄.truncate()
        句柄.write(f"{os.getpid()}\n")
        句柄.flush()
    except Exception:
        pass
    _文件锁句柄 = 句柄
    return True


def 唤醒已有实例(等待秒: float = 10.0) -> bool:
    """通知已有实例显示窗口。已有实例可能还在启动，最多等待几秒。"""
    截止 = time.monotonic() + 等待秒
    while time.monotonic() < 截止:
        套接字 = QLocalSocket()
        套接字.connectToServer(名称)
        if 套接字.waitForConnected(300):
            套接字.write(b"show")
            套接字.flush()
            套接字.waitForBytesWritten(300)
            套接字.disconnectFromServer()
            return True
        time.sleep(0.2)
    return False


class 单实例服务:
    def __init__(self, 唤醒回调):
        self._回调 = 唤醒回调
        self._服务 = QLocalServer()
        QLocalServer.removeServer(名称)
        self._服务.listen(名称)
        self._服务.newConnection.connect(self._新连接)

    def _新连接(self):
        while self._服务.hasPendingConnections():
            连接 = self._服务.nextPendingConnection()
            连接.readyRead.connect(连接.readAll)
            连接.disconnected.connect(连接.deleteLater)
            self._回调()

    def 关闭(self):
        self._服务.close()
        释放单实例锁()


def 抢占单实例(锁路径: str | Path | None = None) -> bool:
    """本进程获得单实例锁返回 True；否则尝试唤醒已有窗口并返回 False。"""
    if _获取互斥体(锁路径=锁路径):
        return True
    唤醒已有实例()
    return False
