from types import SimpleNamespace as NS
from unittest.mock import Mock
import numpy as np
from 任务流程.兵种或法术升级.建造菜单研究 import 主世界建造菜单研究任务 as T


def test_菜单完全相同才复用_结果互不污染():
    t = T.__new__(T)
    t.上下文 = NS(置脚本状态=Mock(), op=NS(设备=NS(设备序列号="甲")))
    t.ocr引擎 = Mock(
        return_value=(
            [([[20, 100], [90, 100], [90, 115], [20, 115]], "飞龙", 0.98)],
            None,
        )
    )
    im = np.zeros((600, 800, 3), np.uint8)

    def read():
        return t._公共_识别建造菜单(t.上下文, 屏幕图像=im)

    read()[0][0][0][0] = 0
    assert read()[0][0][0][0] == 605
    assert t.ocr引擎.call_count == 1
    im[150, 765] = 1
    read()
    t.上下文.op.设备.设备序列号 = "乙"
    read()
    assert t.ocr引擎.call_count == 3


def test_卡片像素变化必须重新匹配(monkeypatch):
    import importlib

    m = importlib.import_module("任务流程.军队配置.编辑军队")
    图 = np.random.default_rng(4).integers(0, 255, (600, 800, 3), np.uint8)
    monkeypatch.setattr(m, "分区单位", lambda 区: ("飞龙",))
    模板 = Mock(return_value=[图[170:203, 353:389].copy()])
    monkeypatch.setattr(m, "_主页卡片模板", 模板)
    assert m.识别阵容卡片(图, "兵种", 0)[0] == "飞龙"
    次数 = 模板.call_count
    assert m.识别阵容卡片(图.copy(), "兵种", 0)[0] == "飞龙"
    assert 模板.call_count == 次数
    图[169, 351] ^= 1
    m.识别阵容卡片(图, "兵种", 0)
    assert 模板.call_count > 次数
