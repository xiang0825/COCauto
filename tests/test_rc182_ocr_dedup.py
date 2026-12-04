"""rc182 #2：同帧 OCR 去重与黑油 OCR 次数压降。"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from 工具包.工具函数 import OCR区域近似不变
from 模块.检测.OCR识别器 import 安全OCR引擎


def _假引擎():
    引擎 = object.__new__(安全OCR引擎.__wrapped__)
    import threading
    from collections import OrderedDict

    引擎._操作锁 = threading.Lock()
    引擎._ROI缓存上限 = 4
    引擎._ROI缓存 = OrderedDict()
    计数 = {"n": 0}

    def 原始(图, **_k):
        计数["n"] += 1
        return ([[str(int(图.sum()) % 997), 0.99]], None)

    引擎._原始引擎 = 原始
    return 引擎, 计数


def test_空结果不缓存():
    引擎, 计数 = _假引擎()
    引擎._原始引擎 = lambda 图, **k: (计数.__setitem__("n", 计数["n"] + 1), (None, None))[1]
    图 = np.full((4, 4, 3), 1, dtype=np.uint8)
    assert 引擎(图) == ([], None)
    assert 引擎(图) == ([], None)
    assert 计数["n"] == 2


def test_同一ROI命中缓存且返回副本防污染():
    引擎, 计数 = _假引擎()
    图 = np.full((20, 60, 3), 7, dtype=np.uint8)
    结果1, _ = 引擎(图, use_det=False)
    结果1[0][0] = "被调用方改写"
    结果2, _ = 引擎(图.copy(), use_det=False)
    assert 计数["n"] == 1
    assert 结果2[0][0] != "被调用方改写"


def test_改一个像素或改参数即失效():
    引擎, 计数 = _假引擎()
    图 = np.full((20, 60, 3), 7, dtype=np.uint8)
    引擎(图, use_det=False)
    图2 = 图.copy()
    图2[5, 5, 0] = 8
    引擎(图2, use_det=False)
    引擎(图, use_det=True)
    assert 计数["n"] == 3


def test_LRU容量有界():
    引擎, 计数 = _假引擎()
    for i in range(10):
        引擎(np.full((4, 4, 3), i, dtype=np.uint8))
    assert len(引擎._ROI缓存) == 4
    引擎(np.full((4, 4, 3), 0, dtype=np.uint8))  # 已被淘汰
    assert 计数["n"] == 11


def test_近似不变判定不会吞掉单个数字变化():
    底 = np.full((40, 200, 3), 80, dtype=np.uint8)
    assert OCR区域近似不变(底, 底.copy())
    # 只改一个小数字笔画（占比很小，平均差 <1.5，但必须判为变化）
    变 = 底.copy()
    变[12:28, 100:103] = 200
    assert float(np.mean(np.abs(变.astype(int) - 底.astype(int)))) < 1.5
    assert not OCR区域近似不变(变, 底)
    # 轻微噪声仍视为不变
    噪 = 底.copy()
    噪[0, 0] = 85
    assert OCR区域近似不变(噪, 底)
    assert not OCR区域近似不变(底, 底[:, :100])
    assert not OCR区域近似不变(None, 底)


def _资源任务(单行返回, 整栏返回=None):
    from 任务流程.更新主世界账号资源状态 import 更新家乡资源状态任务

    任务 = object.__new__(更新家乡资源状态任务)
    任务.ocr引擎 = Mock()
    任务.主资源读数上限 = 50_000_000
    任务._完整资源栏复核 = Mock(return_value=整栏返回)
    任务._识别黑油增强 = Mock(return_value=0)
    上下文 = SimpleNamespace(
        op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((140, 180, 3), np.uint8))),
        置脚本状态=Mock(),
        脚本延时=Mock(),
    )
    单行 = Mock(side_effect=list(单行返回))
    return 任务, 上下文, 单行


def test_黑油位数经像素估计确认后不再触发整栏和完整OCR():
    任务, 上下文, 单行 = _资源任务([8_123_456, 7_654_321, 62_117])
    with patch("任务流程.更新主世界账号资源状态.单行资源识别", 单行), patch(
        "任务流程.更新主世界账号资源状态.估计资源数字位数", return_value=5
    ):
        结果 = 任务.识别当前资源(上下文)
    assert 结果["黑油"] == 62_117
    assert 单行.call_count == 3
    任务._完整资源栏复核.assert_not_called()


def test_黑油位数估计不一致或不可用时保留整栏复核():
    from 任务流程.更新主世界账号资源状态 import 黑油读数位数可信

    图 = np.zeros((40, 180, 3), np.uint8)
    with patch("任务流程.更新主世界账号资源状态.估计资源数字位数", return_value=6):
        assert 黑油读数位数可信(图, 9_249) is False  # 漏首位
    with patch("任务流程.更新主世界账号资源状态.估计资源数字位数", return_value=None):
        assert 黑油读数位数可信(图, 62_117) is False
    with patch("任务流程.更新主世界账号资源状态.估计资源数字位数", return_value=3):
        assert 黑油读数位数可信(图, 520) is False  # <1000 一律不信
    任务, 上下文, 单行 = _资源任务([8_123_456, 7_654_321, 9_249], (8_123_456, 7_654_321, 409_724))
    with patch("任务流程.更新主世界账号资源状态.单行资源识别", 单行), patch(
        "任务流程.更新主世界账号资源状态.估计资源数字位数", return_value=6
    ):
        结果 = 任务.识别当前资源(上下文)
    assert 结果["黑油"] == 409_724
    任务._完整资源栏复核.assert_called_once()


def test_黑油疑似截断仍触发整栏复核():
    任务, 上下文, 单行 = _资源任务([8_123_456, 7_654_321, 7], (8_123_456, 7_654_321, 52_059))
    with patch("任务流程.更新主世界账号资源状态.单行资源识别", 单行):
        结果 = 任务.识别当前资源(上下文)
    assert 结果["黑油"] == 52_059
    任务._完整资源栏复核.assert_called_once()
    assert 任务._连续整栏复核次数 == 1


def test_连续两次需要整栏时直接整栏一次():
    任务, 上下文, 单行 = _资源任务([], (8_123_456, 7_654_321, 52_059))
    任务._连续整栏复核次数 = 2
    with patch("任务流程.更新主世界账号资源状态.单行资源识别", 单行):
        结果 = 任务.识别当前资源(上下文)
    assert 结果["黑油"] == 52_059
    assert 单行.call_count == 0
    任务._完整资源栏复核.assert_called_once()
