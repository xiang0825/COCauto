"""测试全局设置。

rc180 P9：ADB 默认在 macOS 上直连 adb server 套接字。测试一律关闭该通道，
确保任何测试都不会把命令发到本机真实运行的模拟器上；套接字通道由
tests/test_rc180_perf.py 用本地假 server 单独覆盖。
"""
import os

os.environ.setdefault("COCAUTO_ADB_SOCKET", "0")


import pytest


@pytest.fixture(autouse=True)
def _隔离进程级截图测速缓存():
    """rc182 #4：截图测速结果按设备+包名在进程内复用；测试之间必须互不串用。"""
    from 模块.ADB设备操作类 import ADB设备操作类

    ADB设备操作类.清空进程级截图测速缓存()
    yield
    ADB设备操作类.清空进程级截图测速缓存()
