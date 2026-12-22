"""rc359：误按到「最近任务」，安卓还说前台是游戏、画面被认成战斗结算；现在认得出不是游戏，30 秒没人动就切回去。"""
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 任务流程.基础任务框架 import 任务上下文
from 模块.检测.公共图像判断 import 像系统画面
from 模块.检测.页面识别器 import 页面识别结果
from 线程 import 自动化机器人 as 机器

夹具 = Path(__file__).parent / "fixtures"


def _图(路):
    return cv2.imdecode(np.fromfile(str(夹具 / 路), np.uint8), 1)


def test_只认系统自己的画面():
    assert 像系统画面(_图("rc359/最近任务.png"))
    黑 = np.zeros((600, 800, 3), np.uint8)
    assert not 像系统画面(黑) and not 像系统画面(None) and not 像系统画面(黑[:300])      # 黑屏是在载入
    for 路 in ("rc293/主页_部落战准备日.png", "rc289/主页_拖回以后.png", "rc288/三选一_三星后_符石.png"):
        assert not 像系统画面(_图(路)), 路


def test_最近任务不当成战斗结算():
    上 = object.__new__(任务上下文)
    上.__dict__.update(设备=NS(_最近截图尺寸=(1280, 720)), _战斗中=False, 置脚本状态=Mock(), _本场结算视觉时间=0.0)
    上._获取点击页面识别器 = lambda: NS(识别=lambda 图, **k: 页面识别结果("战斗结算", None, 0.94, ("结果横幅+回营视觉0.94",)))
    上._识别战后奖励按钮 = lambda *a: None
    上._获取点击识别截图 = lambda **k: _图("rc359/最近任务.png")
    assert 上.识别点击画面(强制=True).页面 == "未知" and 上._不是游戏画面
    上._获取点击识别截图 = lambda **k: np.zeros((600, 800, 3), np.uint8)
    assert 上.识别点击画面(强制=True).页面 == "战斗结算" and not 上._不是游戏画面


@pytest.mark.parametrize("盖着", [True, False])
def test_盖住三十秒就切回游戏(monkeypatch, 盖着):
    时, 切, 说 = [100.0], [], []
    monkeypatch.setattr(机器, "_安全待命单调时间", lambda: 时[0])
    人 = 机器.自动化机器人.__new__(机器.自动化机器人)
    设备 = NS(_目标包名="包", 获取当前前台包名=lambda **k: "包", 应用进程还在=lambda 名: True)
    上 = NS(设备=设备, _不是游戏画面=盖着, 置脚本状态=lambda 文, *a: 说.append(文), 切出去再切回来=lambda: 切.append(时[0]) or True)
    状态, 回 = {}, []
    while 时[0] < 145:
        回.append(人._安全待命游戏不在就打开(上, 状态))
        时[0] += 5
        if 切:
            上._不是游戏画面 = False
    assert 切 == ([130.0] if 盖着 else []) and len(说) == (1 if 盖着 else 0)
    assert 回[0] is (False if 盖着 else None) and 回[-1] is None


def test_一小时最多切六次(monkeypatch):
    时, 切 = [0.0], []
    monkeypatch.setattr(机器, "_安全待命单调时间", lambda: 时[0])
    人 = 机器.自动化机器人.__new__(机器.自动化机器人)
    设备 = NS(_目标包名="包", 获取当前前台包名=lambda **k: "包", 应用进程还在=lambda 名: True)
    上, 状态 = NS(设备=设备, _不是游戏画面=True, 置脚本状态=lambda *a: None, 切出去再切回来=lambda: 切.append(1) or False), {}
    while 时[0] < 3500:
        人._安全待命游戏不在就打开(上, 状态)
        时[0] += 5
    assert len(切) == 6
