"""rc394：Mac 的 BlueStacks 用录屏流拿画面，不再一张张 screencap（每截一次它漏一块内存，一天 1.6 GB）。"""
import subprocess
import time
from unittest.mock import Mock

import numpy as np
import pytest

import 模块.ADB设备操作类 as 设备模
import 模块.实体手机录屏流 as 流模
from test_phone_screenrecord_stream import _rgb帧, _假进程, _慢管道
from 模块.ADB设备操作类 import ADB设备操作类
from 模块.实体手机录屏流 import 录屏流截图器, 录屏流错误, 画面没动, 闲着停了

蓝叠 = "/Applications/BlueStacks.app/Contents/MacOS/hd-adb"


@pytest.fixture(autouse=True)
def _不真的调用adb(monkeypatch):
    monkeypatch.setattr(流模.subprocess, "run", Mock())


def _流(帧们, *, 间隔=0.02, **参):
    进程 = _假进程(_慢管道(帧们, 间隔=间隔))
    return 录屏流截图器(["adb", "-s", "X"], 20, 10, 缩放=1.0, popen=Mock(return_value=进程), **参)


def test_一段最多180秒_在模拟器里接着录_关的时候都停掉():
    命令 = 录屏流截图器(["adb", "-s", "SER"], 1280, 720, 缩放=1.0, 每段秒=180).构造命令()[-1]
    assert "--size 1280x720 --time-limit 180" in 命令 and 命令.startswith("(while true; do screenrecord")
    assert "|| exit 1" in 命令 and "cat >/dev/null; kill $P" in 命令 and "pkill -INT screenrecord" in 命令


def test_原尺寸不缩放_颜色对():
    流 = _流([_rgb帧(20, 10, (200, 30, 10))] * 30, 每段秒=180).启动()
    图 = 流.截图(新鲜秒=0.02)
    流.关闭()
    assert 图.shape == (10, 20, 3) and tuple(图[3, 3]) == (10, 30, 200)


def test_好一阵没有新画面_要抛出来让人截真的():
    流 = _流([_rgb帧(20, 10, (90, 90, 90))], 间隔=0.0, 每段秒=180).启动()
    assert 流.截图(新鲜秒=0.01, 最长等待秒=0.05).shape == (10, 20, 3)
    time.sleep(0.15)
    with pytest.raises(画面没动):
        流.截图(新鲜秒=0.01, 最长等待秒=0.05, 最久没动秒=0.1)
    流.关闭()


def test_没人要图就自己停():
    流 = _流([_rgb帧(20, 10, (90, 90, 90))] * 3000, 间隔=0.01, 每段秒=180, 闲置秒=60).启动()
    assert 流.存活
    流._上次要图 -= 61
    截止 = time.monotonic() + 10
    while 流.存活 and time.monotonic() < 截止:
        time.sleep(0.02)
    assert not 流.存活 and 流._退出原因 == 闲着停了


# ------------------------------------------------------------ 设备层
def _机(monkeypatch, *, 平台="darwin", 路径=蓝叠, 跑=None, 尺寸=(20, 10)):
    monkeypatch.setattr(设备模.sys, "platform", 平台)
    机 = ADB设备操作类.__new__(ADB设备操作类)
    机.adb路径, 机.设备序列号, 机._runner = 路径, "emulator-5554", 跑 or 设备模.subprocess.run
    机._最近截图尺寸, 机._原生屏幕尺寸 = 尺寸, None
    机._是实体设备连接 = lambda: False
    机._ADB子进程环境 = lambda: {}
    机.日志 = []
    机._记录截图日志 = lambda 文, *a, **k: 机.日志.append(文)
    机.启用录屏流截图 = True
    return 机


class _假流:
    造 = []

    def __init__(self, 前缀, 宽, 高, **参):
        self.原生宽, self.原生高, self.流宽, self.流高, self.参 = 宽, 高, 宽, 高, 参
        self.存活, self.抛, self._最新到达 = True, None, time.monotonic()
        self.造.append(self)

    def 启动(self):
        return self

    def 关闭(self):
        self.存活 = False

    def 截图(self, **_参):
        if self.抛:
            raise self.抛
        return np.zeros((10, 20, 3), np.uint8)


@pytest.fixture
def 假(monkeypatch):
    _假流.造 = []
    monkeypatch.setattr(流模, "录屏流截图器", _假流)
    return _假流


def test_Mac的BlueStacks用录屏流_别的照旧(monkeypatch, 假):
    机 = _机(monkeypatch)
    assert 机._录屏流取帧() is not None and 假.造[0].参["每段秒"] == 180 and 假.造[0].参["缩放"] == 1.0
    assert 机._录屏流取帧() is not None and len(假.造) == 1 and len(机.日志) == 1      # 同一条流接着用
    for 改 in ({"平台": "win32"}, {"路径": "/opt/adb"}, {"跑": Mock()}, {"尺寸": None}, {"尺寸": (10, 20)}):
        assert _机(monkeypatch, **改)._录屏流取帧() is None
    机.启用录屏流截图 = False
    assert 机._录屏流取帧() is None


def test_画面没动_这张截真的_久了重开(monkeypatch, 假):
    机 = _机(monkeypatch)
    机._录屏流取帧()
    流 = 假.造[0]
    流.抛 = 画面没动("3 秒没有新画面")
    assert 机._录屏流取帧() is None and 流.存活 and 机._录屏流 is 流
    流._最新到达 -= 60
    assert 机._录屏流取帧() is None and not 流.存活
    assert 机._录屏流取帧() is not None and len(假.造) == 2                 # 不用等冷却


def test_闲着停掉的_要图时马上重开_不算出错(monkeypatch, 假):
    机 = _机(monkeypatch)
    机._录屏流取帧()
    假.造[0].抛 = 录屏流错误(闲着停了)
    assert 机._录屏流取帧() is None and 机._录屏流取帧() is not None and len(假.造) == 2
    假.造[1].存活 = False                                                  # 已经停好了的
    assert 机._录屏流取帧() is not None and len(假.造) == 3


def test_流断了_半分钟内照旧截图_模拟器重开完再用(monkeypatch, 假):
    机 = _机(monkeypatch)
    机._录屏流取帧()
    假.造[0].抛 = 录屏流错误("录屏输出结束")
    assert 机._录屏流取帧() is None and 机._录屏流取帧() is None and len(假.造) == 1
    monkeypatch.setattr(_假流, "启动", lambda self: (_ for _ in ()).throw(录屏流错误("4 秒内没有首帧")))
    for _ in range(3):
        机._录屏流冷却截止 = 0.0
        assert 机._录屏流取帧() is None
    机._录屏流冷却截止, 造了 = 0.0, len(假.造)
    assert 机._录屏流取帧() is None and len(假.造) == 造了                    # 连着三次起不来，先不试
    monkeypatch.setattr(_假流, "启动", lambda self: self)
    机._录屏流上次失败 -= 700
    assert 机._录屏流取帧() is not None                                    # 过了十分钟再试，不会一整天都用不上
