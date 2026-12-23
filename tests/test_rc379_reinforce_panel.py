"""rc379：军队页还在弹出来就点「进攻」，点偏打开了选援军的面板，不认得、没人关，待命 8 分钟（12/23 23:47）。"""
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 任务流程.主世界打鱼.打开进攻页面 import 打开进攻页面任务
from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务
from 模块.检测.页面识别器 import 页面识别器
from 线程.自动化机器人 import 自动化机器人

图 = cv2.imdecode(np.fromfile(str(Path(__file__).parent / "fixtures/rc379/选援军面板.jpg"), np.uint8), 1)
空 = np.zeros((600, 800, 3), np.uint8)


def test_认得出_不会当成夜世界():
    器 = 页面识别器.__new__(页面识别器)
    结 = 页面识别器.识别(器, 图)
    assert (结.页面, 结.世界) == ("选援军面板", None)
    assert not 页面识别器.是选援军面板(空) and not 页面识别器.是选援军面板(None)
    assert 页面识别器.定位军队配置页攻击按钮(图) is None


@pytest.mark.parametrize("画面, 收下, 成", [(图, True, True), (图, False, False), (空, True, False)])
def test_认准了才按返回(画面, 收下, 成):
    上 = NS(置脚本状态=Mock(), 脚本延时=Mock(), 安全返回键=Mock(return_value=收下))
    assert 打开进攻页面任务.关掉选援军面板(上, 画面) is 成
    assert 上.安全返回键.call_count == (1 if 画面 is 图 else 0)
    if 画面 is 图:
        assert 上.安全返回键.call_args.kwargs == {"已确认可关闭面板": True}


def test_进攻不在老位置_两帧一样才点():
    任 = 打开进攻页面任务.__new__(打开进攻页面任务)
    assert 任._攻击点稳了((707, 535)) and 任._攻击点稳了((700, 530))
    assert not 任._攻击点稳了((565, 474)) and not 任._攻击点稳了((640, 505))      # 还在弹出来，每帧都不一样
    assert 任._攻击点稳了((641, 506))                                            # 别的屏幕比例：停在那里了，照点


def test_待命时也会关_再把军队页关掉(monkeypatch):
    关了 = []
    monkeypatch.setattr(打开进攻页面任务, "关掉选援军面板", staticmethod(lambda 上, 画: 关了.append("援军") or True))
    monkeypatch.setattr(打开进攻页面任务, "_关闭军队配置页回主页", staticmethod(lambda 上: 关了.append("军队页") or True))
    上 = NS(识别点击画面=lambda 强制=False: NS(页面="选援军面板", 依据=()), op=NS(获取屏幕图像cv=lambda *a, **k: 图), 置脚本状态=Mock())
    assert 自动化机器人._清理已知残余面板回主页(上) and 关了 == ["援军", "军队页"]


def test_重开程序时面板还在_先关它():
    任 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
    任.上下文 = NS(置脚本状态=Mock(), 脚本延时=Mock(), 安全返回键=Mock(return_value=True))
    assert 任._启动阶段处理军队配置页(图) and 任.上下文.安全返回键.call_count == 1
