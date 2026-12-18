"""rc299：启动时镜头在村庄外面（12/19 01:42 停机）。"""
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import numpy as np
import pytest

from 任务流程.基础任务框架 import 任务上下文


class 假地图:
    """镜头坐标 (x, y)，村庄在原点；离得越远，外围地形越多。"""

    def __init__(self, x, y, 选中=False):
        self.x, self.y, self.选中, self.拖过 = x, y, 选中, 0

    def 滑动(self, 起, 止, _毫秒):
        self.拖过 += 1
        self.x -= (止[0] - 起[0]) / 170          # 手指往右拖，镜头往左走
        self.y -= (止[1] - 起[1]) / 130

    def 详情(self):
        远 = min(0.9, 0.12 + 0.2 * (abs(self.x) + abs(self.y)))
        return f"外围地形占比 上={远:.2f} 左={远:.2f} 左下={远:.2f} 右={远:.2f}"


def _ctx(图):
    c = 任务上下文.__new__(任务上下文)
    c.鼠标 = NS(_设备=NS(滑动=图.滑动))
    c.op = NS(获取屏幕图像cv=lambda *a, **k: np.zeros((600, 800, 3), np.uint8))
    c.置脚本状态, c.脚本延时, c._战斗中 = Mock(), Mock(), False
    c.识别点击画面 = lambda **k: NS(页面="主世界主页")
    c.有选中建筑 = lambda _图: 图.选中
    c._获取点击页面识别器 = lambda: NS(识别=lambda _图: NS(页面="主世界主页"))
    c.评估最远视距外围地形 = lambda _图: (True, 图.详情())
    c.外围地形过多 = lambda 文: float(文.split("上=")[1][:4]) > 0.5
    return c


@pytest.mark.parametrize("x,y", [(2, 2), (-2, 2), (2, -2), (-2, -2), (3, 1)])
def test_哪个方向都找得回村庄(x, y):
    图 = 假地图(x, y)
    assert _ctx(图)._满屏树林找村庄(np.zeros((600, 800, 3), np.uint8)) is not None
    assert abs(图.x) + abs(图.y) < abs(x) + abs(y) and 图.拖过 <= 21


def test_选中着建筑绝不拖():
    图 = 假地图(2, 2, 选中=True)
    assert _ctx(图)._满屏树林找村庄(np.zeros((600, 800, 3), np.uint8)) is None and 图.拖过 == 0


def test_拉远前先取消选中():
    图 = 假地图(0, 0, 选中=True)
    c, 画面 = _ctx(图), np.zeros((600, 800, 3), np.uint8)
    with patch("任务流程.建造菜单公共._点外围地形取消选中", return_value=True) as 点:
        assert c._拉远前取消选中(画面) is True
        点.assert_called_once()
        图.选中 = False
        assert c._拉远前取消选中(画面) is False
        点.assert_called_once()
