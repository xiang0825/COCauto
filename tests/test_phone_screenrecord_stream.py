"""实体手机录屏流截图：取帧、新鲜度、黑带回退、失败冷却回退 screencap。"""
from __future__ import annotations

import io
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from 模块.实体手机录屏流 import 录屏流截图器, 录屏流错误, 计算流尺寸, 帧像侧边黑带


class _慢管道(io.RawIOBase):
    """按节奏吐出若干帧 RGB 数据的假 stdout。"""

    def __init__(self, 帧列表, 间隔=0.02, 结束后阻塞=True):
        self._数据 = b"".join(帧列表)
        self._位置 = 0
        self._间隔 = 间隔
        self._帧长 = len(帧列表[0]) if 帧列表 else 1
        self._结束后阻塞 = 结束后阻塞
        self.停止 = threading.Event()

    def readable(self):
        return True

    def readinto(self, b):
        if self._位置 >= len(self._数据):
            if self._结束后阻塞:
                self.停止.wait(2)
            return 0
        if self._位置 % self._帧长 == 0:
            time.sleep(self._间隔)
        n = min(len(b), self._帧长 - self._位置 % self._帧长, len(self._数据) - self._位置)
        b[:n] = self._数据[self._位置:self._位置 + n]
        self._位置 += n
        return n


class _假进程:
    def __init__(self, stdout):
        self.stdout = stdout
        self.stdin = None
        self._退出 = None

    def poll(self):
        return self._退出

    def terminate(self):
        self._退出 = -15
        self.stdout.停止.set()

    def kill(self):
        self.terminate()

    def wait(self, timeout=None):
        return self._退出


def _rgb帧(宽, 高, 颜色):
    帧 = np.zeros((高, 宽, 3), np.uint8)
    帧[:] = 颜色
    return 帧.tobytes()


def _流(帧列表, **kw):
    管道 = _慢管道(帧列表, **kw)
    进程 = _假进程(管道)
    popen = Mock(return_value=进程)
    流 = 录屏流截图器(["adb", "-s", "X"], 40, 20, popen=popen)
    流.关闭后命令 = []
    return 流, popen, 进程


@pytest.fixture(autouse=True)
def _不真的调用adb(monkeypatch):
    import 模块.实体手机录屏流 as 模块

    monkeypatch.setattr(模块.subprocess, "run", Mock())


def test_流尺寸取原生一半且为偶数():
    assert 计算流尺寸(2700, 1224) == (1350, 612)
    assert 计算流尺寸(2001, 1201) == (1000, 600)


def test_命令为_raw_frames_一半尺寸_无时长限制_随stdin关闭结束():
    流 = 录屏流截图器(["adb", "-s", "SER"], 2700, 1224)
    命令 = 流.构造命令()
    assert 命令[:5] == ["adb", "-s", "SER", "shell", "-T"]
    assert "cat >/dev/null; kill -INT $P" in 命令[-1]
    assert "--output-format=raw-frames" in 命令[-1]
    assert "--size 1350x612" in 命令[-1] and "--time-limit 0" in 命令[-1]


def test_取帧返回原生尺寸BGR且为调用后到达的帧():
    帧们 = [_rgb帧(20, 10, (200, 10, 10))] + [_rgb帧(20, 10, (10, 10, 200))] * 30
    流, _, _ = _流(帧们, 间隔=0.02)
    流.启动()
    图 = 流.截图(新鲜秒=0.05, 最长等待秒=0.5)
    assert 图.shape == (20, 40, 3)
    # RGB(10,10,200) → BGR 第 0 通道为蓝 200
    assert 图[5, 5, 0] == 200 and 图[5, 5, 2] == 10
    流.关闭()


def test_画面静止时等满最长等待后返回最新帧():
    流, _, _ = _流([_rgb帧(20, 10, (90, 90, 90))], 间隔=0.0)
    流.启动()
    开始 = time.monotonic()
    图 = 流.截图(新鲜秒=0.05, 最长等待秒=0.2)
    assert 0.15 <= time.monotonic() - 开始 < 1.0
    assert 图[0, 0, 0] == 90
    流.关闭()


def test_进程结束后取帧报错():
    流, _, _ = _流([_rgb帧(20, 10, (90, 90, 90))], 间隔=0.0, 结束后阻塞=False)
    流.启动()
    time.sleep(0.1)
    with pytest.raises(录屏流错误):
        流.截图(最长等待秒=0.1)


def test_没有首帧时启动失败并关闭():
    流, _, 进程 = _流([], 间隔=0.0, 结束后阻塞=False)
    with pytest.raises(录屏流错误):
        流.启动(首帧超时秒=0.3)
    assert 进程.poll() is not None or not 流.存活


def test_两侧纯黑带判为竖屏内容():
    帧 = np.zeros((20, 100, 3), np.uint8)
    帧[:, 30:70] = 120
    assert 帧像侧边黑带(帧)
    帧[:] = 120
    assert not 帧像侧边黑带(帧)
    assert not 帧像侧边黑带(np.zeros((20, 100, 3), np.uint8))  # 全黑交给常规校验


def _设备(实体=True, 尺寸=(40, 20)):
    from 模块.ADB设备操作类 import ADB设备操作类

    设备 = ADB设备操作类.__new__(ADB设备操作类)
    设备.adb路径 = "adb"
    设备.设备序列号 = "SER"
    设备._是实体设备连接 = lambda: 实体
    设备._原生屏幕尺寸 = 尺寸
    设备._记录截图日志 = Mock()
    return 设备


def test_模拟器不使用录屏流():
    设备 = _设备(实体=False)
    assert 设备._录屏流取帧() is None


def test_尚无原生横屏尺寸时先走screencap():
    assert _设备(尺寸=None)._录屏流取帧() is None
    assert _设备(尺寸=(20, 40))._录屏流取帧() is None


def test_录屏流启动失败后冷却并回退screencap(monkeypatch):
    import 模块.实体手机录屏流 as 模块

    启动 = Mock(side_effect=模块.录屏流错误("录屏流 4 秒内没有首帧"))
    monkeypatch.setattr(模块.录屏流截图器, "启动", 启动)
    设备 = _设备()
    assert 设备._录屏流取帧() is None
    assert 设备._录屏流冷却截止 > time.monotonic()
    assert 设备._录屏流取帧() is None  # 冷却中不再启动
    assert 启动.call_count == 1
    设备._录屏流冷却截止 = 0.0
    设备._录屏流取帧()
    设备._录屏流冷却截止 = 0.0
    设备._录屏流取帧()
    设备._录屏流冷却截止 = 0.0
    设备._录屏流取帧()
    assert 启动.call_count == 3  # 连续 3 次启动失败后本次连接不再尝试


def test_录屏流帧跳过P3转换():
    设备 = _设备()
    设备._使用原生比例映射 = lambda: True
    设备._原生画面映射 = None
    设备._原生屏幕尺寸 = (40, 20)
    设备._截图是显示P3 = Mock(return_value=True)
    图 = np.full((20, 40, 3), 100, np.uint8)
    设备._本帧来自录屏流 = True
    with pytest.MonkeyPatch.context() as m:
        import 模块.画面几何 as 几何

        m.setattr(几何, "计算原生画面映射", lambda *a, **k: None)
        m.setattr(几何, "显示P3转sRGB", Mock(side_effect=AssertionError("不应转换")))
        assert 设备._原生画面转虚拟16比9(图) is 图
