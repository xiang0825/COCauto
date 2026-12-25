"""rc394：12/25 11:29～11:44 新号卡了一刻钟：停在 2 本的进攻页不认得，等到断线，又嫌断线窗形状不对不肯点。"""
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, Mock

import cv2
import numpy as np
import pytest

import 任务流程  # noqa: F401  # 登记页面识别端口
from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务
from 模块.检测.公共图像判断 import 检测断线弹窗
from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 页面识别器

夹 = Path(__file__).parent / "fixtures"


def _图(名):
    return cv2.imread(str(夹 / 名))


@pytest.fixture(scope="module")
def 器():
    return 页面识别器(模板匹配引擎())


@pytest.mark.parametrize("登录", [True, False])
def test_弹窗背后也是深色_照样找得到重新载入(登录):
    有, (x, y) = 检测断线弹窗(_图("rc394/idle_disconnect_over_th2_battle.jpg"), 登录=登录)
    assert 有 and abs(x - 242) <= 8 and abs(y - 386) <= 8


def test_二本的进攻页认得_点的还是搜索对手(器):
    图 = _图("rc394/battle_mode_th2.jpg")
    果 = 器.识别(图)
    assert 果.页面 == "主世界战斗模式选择" and 果.世界 == "主世界" and 果.可信度 >= 0.90
    x, y = 页面识别器.定位主世界战斗模式普通按钮(图)
    assert abs(x - 167) <= 6 and abs(y - 445) <= 6


def test_没有左下编辑军队按钮_不算进攻页():
    图 = _图("rc394/battle_mode_th2.jpg")
    图[535:598, 0:130] = (60, 80, 120)
    assert 页面识别器.定位主世界战斗模式普通按钮(图) is None


# ------------------------------------------------------------ 形状对不上时照着字找
def _框(x, y, 半=50):
    return [[x - 半, y - 10], [x + 半, y - 10], [x + 半, y + 10], [x - 半, y + 10]]


@pytest.mark.parametrize("字们, 该是", [
    ([("还在吗?", 100, 20), ("重新载入游戏", 102, 236)], (True, (242, 386))),
    ([("重新載入遊戲", 102, 236)], (True, (242, 386))),
    ([("重试", 60, 200)], (True, (200, 350))),
    ([("重新载入游戏可能要花一点时间", 100, 200), ("商店", 300, 100)], (False, (0, 0))),
    ([], (False, (0, 0))),
])
def test_整行字对得上才点(字们, 该是):
    务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
    务.上下文 = NS(获取OCR引擎=lambda: lambda 图: ([[_框(x, y), 字, 0.9] for 字, x, y in 字们], None))
    assert 务._照字找重新载入(np.zeros((600, 800, 3), np.uint8)) == 该是


def test_找字出错也不炸():
    务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
    务.上下文 = NS(获取OCR引擎=Mock(side_effect=RuntimeError("没装好")))
    assert 务._照字找重新载入(np.zeros((600, 800, 3), np.uint8)) == (False, (0, 0))
