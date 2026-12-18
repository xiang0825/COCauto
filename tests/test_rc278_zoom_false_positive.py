"""rc278：拉远「成功」后画面仍是近景不算成功；触控重置前清掉最远视距缓存（12/18 12:07 带近景搜敌 20 多个）。"""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import cv2

from 任务流程.基础任务框架 import 任务上下文

夹具 = Path(__file__).parent / "fixtures"


def _上下文():
    上下文 = 任务上下文.__new__(任务上下文)
    return 上下文


def test_近景帧四周几乎没有外围地形():
    上下文 = _上下文()
    for 名 in ("home_zoomed_in_rc182.png", "rc179_zoom/home_zoomed_in.jpg", "rc179_zoom/night_zoomed_in.jpg"):
        assert 上下文._四周几乎没有外围地形(cv2.imread(str(夹具 / 名))), 名
    for 名 in ("home_max_zoom_rc182.png", "rc179_zoom/home_max_0107_a.jpg", "rc179_zoom/night_max_a.jpg",
              "rc277/主页_金矿有气泡.png"):
        assert not 上下文._四周几乎没有外围地形(cv2.imread(str(夹具 / 名))), 名


def test_多尺度说拉远了但还是近景_不算成功也不写缓存():
    近景 = cv2.imread(str(夹具 / "home_zoomed_in_rc182.png"))
    上下文 = _上下文()
    上下文.设备 = SimpleNamespace(游戏内拉远视距=Mock(return_value=True))
    上下文.op = SimpleNamespace(设备=上下文.设备, 获取屏幕图像cv=Mock(return_value=近景.copy()))
    日志 = []
    上下文.置脚本状态 = lambda 文, *_a, **_k: 日志.append(str(文))
    上下文.脚本延时 = Mock()
    上下文.识图引擎 = None
    上下文.评估拉远视距视觉效果 = lambda 前, 后: (True, "多尺度视觉缩放比=0.25（匹配度=0.42 > 原尺度0.24）")
    assert not 上下文.游戏内拉远视距(次数=3)
    assert float(getattr(上下文, "_最近最远视距确认时间", 0.0) or 0.0) == 0.0
    assert any("仍像近景" in 行 for 行 in 日志), 日志


def test_清除缓存():
    上下文 = _上下文()
    上下文._最近最远视距确认时间 = 123.0
    上下文._最近最远视距帧 = object()
    上下文._清除最远视距缓存()
    assert 上下文._最近最远视距确认时间 == 0.0 and 上下文._最近最远视距帧 is None
