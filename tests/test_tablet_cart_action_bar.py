"""实体平板复测：圣水车候选点选中普通建筑后，下一候选不得落在建筑操作栏（误点升级）。"""
from __future__ import annotations

import threading
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from 任务流程.收集资源 import 点在建筑操作栏内
from 任务流程.夜世界.收集圣水车 import 收集圣水车任务


def _任务():
    ctx = SimpleNamespace(
        停止事件=threading.Event(),
        置脚本状态=Mock(),
        保活心跳=Mock(),
        脚本延时=Mock(),
        点击=Mock(return_value=True),
        op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), np.uint8))),
    )
    任务 = 收集圣水车任务.__new__(收集圣水车任务)
    任务.上下文 = ctx
    任务._夜世界仍在前台 = Mock(return_value=True)
    任务._查找圣水车模板 = Mock(return_value=(False, (0, 0), 0.0))
    任务._查找海岸船锚点 = Mock(return_value=(True, (420, 220), 0.92))
    任务.是否在危险区域内 = Mock(return_value=False)
    任务._边缘拖动 = Mock(return_value=True)
    # 选中普通建筑只弹底部操作栏，没有红色关闭 X 可关。
    任务._关闭候选详情面板 = Mock(return_value=False)
    任务._关闭圣水车面板并确认主页 = Mock(return_value=True)
    任务.尝试收集圣水 = Mock(return_value=False)
    # 复现实机：第 1 点选中防空火炮，第 2 点(454,479)正落在“升级”按钮上。
    任务._生成圣水车候选点 = Mock(return_value=[
        (382, 524, "船锚西南紫水车定位"),
        (454, 479, "船锚西南紫水车定位"),
        (539, 294, "船模板兼容偏移3"),
    ])
    return 任务


def test_首个候选之后落在建筑操作栏的候选一律跳过():
    assert 点在建筑操作栏内(454, 479)
    任务 = _任务()
    任务.执行()
    已点 = [(调用.args[0], 调用.args[1]) for 调用 in 任务.上下文.点击.call_args_list]
    assert (454, 479) not in 已点
    assert 已点[0] == (382, 524)
    assert all(not 点在建筑操作栏内(x, y) for x, y in 已点[1:])


def test_非16比9实体手机跳过圣水车且不发任何点击():
    任务 = _任务()
    任务.上下文.op.设备 = SimpleNamespace(_是实体设备连接=lambda: True, _原生画面映射=object())
    assert 任务.执行() is True
    任务.上下文.点击.assert_not_called()
    assert 任务._本轮未发现可收集圣水车


def test_模拟器或16比9设备照常收集():
    任务 = _任务()
    任务.上下文.op.设备 = SimpleNamespace(_是实体设备连接=lambda: False, _原生画面映射=None)
    任务.执行()
    任务.上下文.点击.assert_called()
