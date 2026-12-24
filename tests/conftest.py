"""测试全局设置。

rc180 P9：ADB 默认在 macOS 上直连 adb server 套接字。测试一律关闭该通道，
确保任何测试都不会把命令发到本机真实运行的模拟器上；套接字通道由
tests/test_rc180_perf.py 用本地假 server 单独覆盖。
"""
import os

os.environ.setdefault("COCAUTO_ADB_SOCKET", "0")


import pytest

import 任务流程  # noqa: F401  # 登记任务端口，下层模块单独测试时也取得到任务


@pytest.fixture(scope="session", autouse=True)
def _隔离CoreML编译缓存(tmp_path_factory):
    """CoreML 测试仍使用真实后端，但不把编译结果写进用户数据目录。"""
    from 模块.检测.YOLO检测器 import 线程安全YOLO检测器

    根目录 = tmp_path_factory.mktemp("coreml-cache")
    原方法 = vars(线程安全YOLO检测器)["_CoreML缓存目录"]

    def 临时缓存目录(摘要):
        名称 = str(摘要)
        if not 名称 or any(字符 not in "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-_" for 字符 in 名称):
            return None
        目录 = 根目录 / 名称
        目录.mkdir(parents=True, exist_ok=True)
        return str(目录)

    线程安全YOLO检测器._CoreML缓存目录 = staticmethod(临时缓存目录)
    try:
        yield
    finally:
        线程安全YOLO检测器._CoreML缓存目录 = 原方法


@pytest.fixture(autouse=True)
def _隔离进程级截图测速缓存():
    """rc182 #4：截图测速结果按设备+包名在进程内复用；测试之间必须互不串用。"""
    from 模块.ADB设备操作类 import ADB设备操作类

    ADB设备操作类.清空进程级截图测速缓存()
    yield
    ADB设备操作类.清空进程级截图测速缓存()


@pytest.fixture(scope="session", autouse=True)
def _隔离并行测试的用户目录(tmp_path_factory):
    """并行的 macOS 测试进程不能同时编译或清理同一份 CoreML 缓存。"""
    import sys
    if sys.platform != "darwin" or "PYTEST_XDIST_WORKER" not in os.environ:
        yield
        return
    with pytest.MonkeyPatch.context() as 环境:
        环境.setenv("HOME", str(tmp_path_factory.mktemp("worker-home")))
        yield


@pytest.fixture(scope="session", autouse=True)
def _待命留图写到临时目录(tmp_path_factory):
    from 应用 import 异常留证

    原, 异常留证.待命开头目录 = 异常留证.待命开头目录, tmp_path_factory.mktemp("standby-first")
    yield
    异常留证.待命开头目录 = 原


@pytest.fixture
def 不试变种(monkeypatch):
    """锁定以后会接着试变种（rc381）；只想验别的规矩的测试用这个关掉。"""
    from 模块.公共 import 阵容预设

    monkeypatch.setattr(阵容预设, "变种表", {})
