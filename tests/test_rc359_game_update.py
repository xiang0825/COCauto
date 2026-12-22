"""rc359：游戏出新版本、要更新才能进：在 Google Play 更新页点一次「Update」，等它下好接着挂；点不了照旧停下提醒。"""
from types import SimpleNamespace as NS

import numpy as np
import pytest

from 线程 import 自动化机器人 as 机器


def _字(文, x, y):
    return [[[x - 30, y - 10], [x + 30, y - 10], [x + 30, y + 10], [x - 30, y + 10]], 文, 0.98]


def _跑(字们, 时刻们, 人=None):
    点, 说 = [], []
    人 = 人 or 机器.自动化机器人.__new__(机器.自动化机器人)
    上 = NS(设备=NS(取屏幕尺寸=lambda: (1280, 720), 执行=lambda 令, **k: 点.append(令[3:])), 置脚本状态=lambda 文, *a: 说.append(文))
    return [人._点游戏更新(上, np.zeros((600, 800, 3), np.uint8), lambda 图: (字们, 0.1), t) for t in 时刻们], 点, 说


def test_只点一次_等下载_太久就放弃():
    页 = [_字("Google Play", 200, 60), _字("Clash of Clans needs an update", 400, 200), _字("Update", 500, 450)]
    结果, 点, 说 = _跑(页, [1000.0, 1030.0, 1000.0 + 24 * 60, 1000.0 + 26 * 60, 1000.0 + 3 * 3600])
    assert 结果 == [True, True, True, False, False] and 点 == [["800", "540"]] and len(说) == 1


@pytest.mark.parametrize("字们", [
    [_字("Clash of Clans needs an update", 400, 200)],                      # 没看到按钮
    [_字("Update", 500, 450), _字("更新", 300, 450)],                        # 有两个，不猜
    [_字("Update all 1.99", 500, 450)],                                     # 不是正好这个词
])
def test_看不准就不点(字们):
    结果, 点, _ = _跑(字们, [1000.0])
    assert 结果 == [False] and 点 == []
