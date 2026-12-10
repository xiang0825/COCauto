"""慢截图设备（实体手机 screencap 约 1.4 秒）的帧缓存计时。

缓存窗口必须从截图完成时刻起算；否则新帧到手时已超出窗口，下兵和点击
护栏的连续读取每次都重新截全屏（实测 20:9 实体手机一个下兵点约 10 秒，
3 分钟战斗只投放 3/23 个单位）。
"""
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from 核心.ADB屏幕 import ADB屏幕
from 任务流程.基础任务框架 import 任务上下文

截图耗时秒 = 1.4


def _慢设备(时钟: list[float]):
    次数 = []

    def 截图(*_a, **_k):
        次数.append(1)
        时钟[0] += 截图耗时秒
        return np.full((720, 1280, 3), len(次数), dtype=np.uint8)

    return SimpleNamespace(参考宽度=800, 参考高度=600, 获取屏幕图像cv=截图), 次数


def _屏幕(设备) -> ADB屏幕:
    屏幕 = ADB屏幕.__new__(ADB屏幕)
    屏幕.设备 = 设备
    屏幕.是否已绑定 = True
    屏幕._原始截图缓存 = None
    屏幕._原始截图缓存时间 = 0.0
    屏幕._参考帧缓存 = None
    屏幕._帧序号 = 0
    屏幕._日志回调 = None
    屏幕._已告警分辨率 = set()
    屏幕._默认最短截图间隔秒 = 0.50
    屏幕._最短截图间隔秒 = 0.50
    屏幕._当前节流场景 = "活跃"
    return 屏幕


def test_慢截图帧在完成后的最短间隔内复用_强制刷新仍取新帧():
    时钟 = [100.0]
    设备, 次数 = _慢设备(时钟)
    屏幕 = _屏幕(设备)
    with patch("time.monotonic", side_effect=lambda: 时钟[0]):
        一 = 屏幕.获取屏幕图像cv(0, 0, 800, 600)
        时钟[0] += 0.2  # 识别/计算耗时
        二 = 屏幕.获取屏幕图像cv(0, 0, 800, 600)
        assert len(次数) == 1
        np.testing.assert_array_equal(一, 二)
        # 点击后的反馈读取显式强制刷新，绝不复用点击前的帧
        屏幕.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=True)
        assert len(次数) == 2
        # 超出窗口（从完成时刻起算）后重新截图
        时钟[0] += 0.6
        屏幕.获取屏幕图像cv(0, 0, 800, 600)
        assert len(次数) == 3


def test_战斗中点击护栏截图按完成时刻复用():
    时钟 = [500.0]
    设备, 次数 = _慢设备(时钟)
    上下文 = object.__new__(任务上下文)
    上下文.op = _屏幕(设备)
    上下文._战斗中 = True
    上下文._运行节流场景 = "活跃"
    with patch("time.monotonic", side_effect=lambda: 时钟[0]):
        上下文._获取点击识别截图()
        时钟[0] += 0.3
        上下文._获取点击识别截图()
        assert len(次数) == 1
        时钟[0] += 0.6
        上下文._获取点击识别截图()
        assert len(次数) == 2


def test_快截图模拟器行为不变():
    """模拟器截图约 0.1 秒：窗口语义与改动前基本一致。"""
    时钟 = [0.0]
    次数 = []

    def 截图(*_a, **_k):
        次数.append(1)
        时钟[0] += 0.1
        return np.zeros((720, 1280, 3), dtype=np.uint8)

    屏幕 = _屏幕(SimpleNamespace(参考宽度=800, 参考高度=600, 获取屏幕图像cv=截图))
    with patch("time.monotonic", side_effect=lambda: 时钟[0]):
        屏幕.获取屏幕图像cv()
        时钟[0] += 0.45
        屏幕.获取屏幕图像cv()
        assert len(次数) == 1
        时钟[0] += 0.1
        屏幕.获取屏幕图像cv()
        assert len(次数) == 2
