"""测试全局设置。

rc180 P9：ADB 默认在 macOS 上直连 adb server 套接字。测试一律关闭该通道，
确保任何测试都不会把命令发到本机真实运行的模拟器上；套接字通道由
tests/test_rc180_perf.py 用本地假 server 单独覆盖。
"""
import os

os.environ.setdefault("COCAUTO_ADB_SOCKET", "0")
