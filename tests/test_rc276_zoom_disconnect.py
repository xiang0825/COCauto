"""rc276：启动拉远时画面是断线弹窗，先回登录检测重连，不当成「捏合没生效」去重置触控。"""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务


def _任务(断线序列):
    任务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
    日志 = []
    任务.上下文 = SimpleNamespace(
        置脚本状态=lambda 文, *_a, **_k: 日志.append(文),
        游戏内拉远视距=Mock(return_value=False),
        尝试触控重置后复核主页拉远=Mock(return_value=False),
        op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), np.uint8))),
    )
    任务._两帧确认已在最远视距 = Mock(return_value=(False, "外围地形占比 上=0.07 左=0.03 左下=0.00 右=0.17"))
    序列 = iter(断线序列)
    任务._检测断线弹窗 = Mock(side_effect=lambda _图: (next(序列, False), (0, 0)))
    任务.执行 = Mock(return_value=True)
    引擎 = SimpleNamespace(执行匹配=Mock(return_value=(False, (0, 0), None)))
    return 任务, 引擎, 日志


def test_拉远前就是断线窗_先重连不捏合():
    任务, 引擎, 日志 = _任务([True])
    assert 任务._执行主页视距步骤(np.zeros((600, 800, 3), np.uint8), 引擎) is True
    任务.执行.assert_called_once_with(首次登录=False)
    任务.上下文.游戏内拉远视距.assert_not_called()
    任务.上下文.尝试触控重置后复核主页拉远.assert_not_called()


def test_捏合没反应后才看到断线窗_也先重连不重置触控():
    任务, 引擎, _ = _任务([False, True])
    assert 任务._执行主页视距步骤(np.zeros((600, 800, 3), np.uint8), 引擎) is True
    任务.上下文.游戏内拉远视距.assert_called_once()
    任务.上下文.尝试触控重置后复核主页拉远.assert_not_called()
    任务.执行.assert_called_once_with(首次登录=False)


def test_没断线照旧走触控重置():
    任务, 引擎, _ = _任务([False, False])
    assert 任务._执行主页视距步骤(np.zeros((600, 800, 3), np.uint8), 引擎) is False
    任务.上下文.尝试触控重置后复核主页拉远.assert_called_once()
    任务.执行.assert_not_called()


def test_连续断线最多重来两次():
    任务, 引擎, 日志 = _任务([True])
    任务._视距断线重来次数 = 2
    assert 任务._执行主页视距步骤(np.zeros((600, 800, 3), np.uint8), 引擎) is False
    任务.执行.assert_not_called()


def test_稳定复核遇断线窗回登录检测重连():
    from types import SimpleNamespace as NS

    任务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
    识别 = NS(识别=lambda *_a, **_k: NS(页面="断线弹窗", 世界="", 可信度=0.98, 依据=("中央断线弹窗0.98",)))
    已确认, 详情 = 任务._启动稳定主页复核(np.zeros((600, 800, 3), np.uint8), 识别)
    assert not 已确认 and 详情 == 任务.被弹窗遮住
    低 = NS(识别=lambda *_a, **_k: NS(页面="断线弹窗", 世界="", 可信度=0.5, 依据=()))
    assert 任务._启动稳定主页复核(np.zeros((600, 800, 3), np.uint8), 低)[1] != 任务.被弹窗遮住
