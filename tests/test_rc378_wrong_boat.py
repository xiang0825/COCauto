"""rc378：回主世界时镜头很近，把城墙认成船点了一下：先取消选中、拉远再找，不再选着城墙拖两分钟地图。"""
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from tests.test_rc304_boat_search import _任务, _随机图, 没有
from 任务流程 import 建造菜单公共 as 公共
from 任务流程.世界跳转 import 进入世界基类 as 模块

图 = Path(__file__).parent / "fixtures" / "rc378" / "夜世界_点中一排城墙的操作条.jpg"


def test_直接点中一排城墙_只有整排旋转和升级_也认得():
    from 模块.检测.OCR识别器.rapidocr_onnxruntime import RapidOCR

    引擎 = RapidOCR()
    画 = cv2.imdecode(np.fromfile(图, np.uint8), cv2.IMREAD_COLOR)
    assert 公共.存在建筑选中操作条(NS(获取OCR引擎=lambda: 引擎), 画) is True
    assert 公共.存在建筑选中操作条(NS(获取OCR引擎=lambda: 引擎), np.full_like(画, 60)) is False


def _回主世界(找, 画面数=40):
    任务, 上, 时 = _任务([_随机图(i) for i in range(画面数)], 找)
    任务.状态文本 = "主世界"
    任务.识别当前世界 = Mock(return_value=NS(当前世界="夜世界"))
    任务._是否处于夜世界二阶段 = lambda *_: False
    任务._是否需要强制一区锚点 = lambda *_a, **_k: (False, "")
    次序 = []
    上.游戏内拉远视距 = lambda *a, **k: 次序.append("拉远") or True
    任务.滑动屏幕 = Mock(side_effect=lambda *a: 次序.append("拖"))
    上.点击 = Mock(side_effect=lambda x, y: 次序.append((x, y)) or True)
    return 任务, 上, 时, 次序


@pytest.mark.parametrize("选中了, 该有", [
    (True, [(275, 228), "取消选中", (600, 90)]),                       # 点中城墙：取消选中（里面会拉远）再找
    (False, [(275, 228), (600, 90)]),                                 # 没选中东西：照旧接着找
])
def test_点错船先取消选中再找(monkeypatch, 选中了, 该有):
    任务, 上, 时, 次序 = _回主世界([(None, (True, (275, 228), 0.80)), (None, (True, (600, 90), 0.95))])
    任务._等待目标世界确认 = Mock(side_effect=[False, True])
    monkeypatch.setattr(公共, "存在建筑选中操作条", lambda *_: 选中了)
    monkeypatch.setattr(公共, "选墙后复位视距并取消选中", lambda 上, 场景, **k: 次序.append("取消选中") or "夜世界" in 场景)
    monkeypatch.setattr(模块.time, "time", lambda: 时.现)
    assert 任务.执行() is True and 次序 == 该有


def test_取消不掉就停_不带着选中的城墙乱点(monkeypatch):
    任务, 上, 时, 次序 = _回主世界([(None, (True, (275, 228), 0.80))] * 5)
    任务._等待目标世界确认 = Mock(return_value=False)
    monkeypatch.setattr(公共, "存在建筑选中操作条", lambda *_: True)
    monkeypatch.setattr(公共, "选墙后复位视距并取消选中", lambda 上, *a, **k: setattr(上, "_城墙选中未取消", True))
    monkeypatch.setattr(模块.time, "time", lambda: 时.现)
    assert 任务.执行() is False and 次序 == [(275, 228)]


def test_回主世界拖两次还没见到船才拉远(monkeypatch):
    任务, 上, 时, 次序 = _回主世界([(None, 没有)] * 3 + [(None, (True, (600, 90), 0.95))])
    monkeypatch.setattr(模块.time, "time", lambda: 时.现)
    assert 任务.执行() is True and 次序 == ["拖", "拖", "拉远", (600, 90)]
