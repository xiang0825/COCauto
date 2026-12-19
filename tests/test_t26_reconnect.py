from types import SimpleNamespace as NS
from unittest.mock import Mock
import threading
import time

import numpy as np
import pytest

from 任务流程.主世界打鱼 import 匹配等待
from 任务流程.主世界打鱼.打开进攻页面 import 打开进攻页面任务
from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务, 搜索页面识别器
from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务


图 = np.zeros((600, 800, 3), np.uint8)


def 场景(*行):
    引擎 = Mock(return_value=([([], 文, .98) for 文 in 行], 0))
    return NS(
        _重连复核截止=time.monotonic() + 210, 停止事件=threading.Event(),
        获取OCR引擎=Mock(return_value=引擎), 置脚本状态=Mock(), 脚本延时=Mock(),
        点击=Mock(), 点击已确认安全按钮=Mock(), 请求任务计划等待=Mock(),
        op=NS(获取屏幕图像cv=Mock(return_value=图)),
        识别点击画面=Mock(return_value=NS(页面="主世界主页", 世界="主世界", 可信度=.99)),
    )


@pytest.mark.parametrize("提示,命中", [
    ("请等待上一场战斗结束后再搜索对手", True),
    ("請等待上一場戰鬥結束", True),
    ("上一场进攻仍在进行中", True),
    ("Please wait for your previous battle to finish", True),
    ("上一场战斗已结束", False), ("等待搜索对手", False),
    ("商店购买请等待上一场战斗结束", False), ("上一场战斗回放", False),
])
def test_提示(提示, 命中):
    assert 匹配等待.仍在上场战斗(场景(提示), 图, time.monotonic()) is 命中


def test_重连成功才复核且过期后零识别():
    c = 场景("请等待上一场战斗结束")
    del c._重连复核截止
    assert not 匹配等待.仍在上场战斗(c, 图, time.monotonic())
    t = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
    t.上下文, t._断线弹窗恢复次数 = c, 0
    assert t._执行断线恢复点击(10, 10)
    assert not 匹配等待.仍在上场战斗(c, 图, c._重连复核截止)
    c.获取OCR引擎.assert_not_called()
    assert 匹配等待.仍在上场战斗(c, 图, time.monotonic())


@pytest.mark.parametrize("入口", [True, False])
def test_双帧回家正常等待不点击(入口, monkeypatch):
    c = 场景("请等待上一场", "战斗结束")
    if 入口:
        t = 打开进攻页面任务.__new__(打开进攻页面任务)
        t._是否出现下一个 = Mock(return_value=False)
        t._识别已存在的战斗页面 = Mock(return_value=None)
        assert t._等待并点击攻击按钮(c, True)
    else:
        t = 搜索目标敌人任务.__new__(搜索目标敌人任务)
        t.模板识别 = Mock()
        monkeypatch.setattr(搜索页面识别器, "查找下一个按钮", lambda *_: (False, None, "", 0))
        assert t.执行单次搜索(c, 1, 100)
    assert c._搜索阶段自然回营 and c.识别点击画面.call_count == 2
    c.请求任务计划等待.assert_called_once_with(30, "等待上一场战斗结束")
    c.点击.assert_not_called()
    c.点击已确认安全按钮.assert_not_called()


def test_未知画面长等待后能恢复搜索(monkeypatch):
    c = 场景("上一场战斗尚未结束")
    c.识别点击画面.return_value = NS(页面="未知")
    t = 打开进攻页面任务.__new__(打开进攻页面任务)
    t._是否出现下一个 = lambda *_: c.op.获取屏幕图像cv.call_count > 40
    t._识别已存在的战斗页面 = Mock(return_value=None)
    时 = [1000.]
    monkeypatch.setattr(time, "monotonic", lambda: 时[0])
    c._重连复核截止 = 1210
    c.脚本延时.side_effect = lambda ms: 时.__setitem__(0, 时[0] + ms / 1000)
    assert t._等待并点击攻击按钮(c, True)
    assert 45 < 时[0] - 1000 < 180
    c.请求任务计划等待.assert_not_called()
    c.点击.assert_not_called()


def test_重连失败不启动复核():
    c = 场景("上一场战斗尚未结束")
    del c._重连复核截止
    c.点击已确认安全按钮.return_value = False
    t = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
    t.上下文, t._断线弹窗恢复次数 = c, 0
    assert not t._执行断线恢复点击(10, 10)
    assert not hasattr(c, "_重连复核截止")


def test_等待收到停止不再进入搜索():
    c = 场景("上一场战斗尚未结束")
    c.识别点击画面.return_value = NS(页面="未知")
    c.脚本延时.side_effect = lambda ms: c.停止事件.set()
    t = 打开进攻页面任务.__new__(打开进攻页面任务)
    t._是否出现下一个 = Mock(return_value=False)
    t._识别已存在的战斗页面 = Mock(return_value=None)
    assert not t._等待并点击攻击按钮(c, True)
    assert c.op.获取屏幕图像cv.call_count == 1
    c.点击.assert_not_called()
