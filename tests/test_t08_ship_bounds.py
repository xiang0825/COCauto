from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 任务流程.世界跳转.到主世界任务 import 到主世界任务


@pytest.mark.parametrize("数", [1, 3, 12])
def test_并行仍需全区最佳点与水域护栏(数):
    t = object.__new__(到主世界任务)
    t.状态文本 = "主世界"
    t.船模板路径 = ["船.bmp"] * 数
    t.世界入口多尺度比例 = (1.0,)
    模板 = np.zeros((32,32,3),np.uint8)
    模板[:, :16] = (0,0,220)
    模板[:, 16:] = 240
    t.模板识别 = SimpleNamespace(_安全加载模板=lambda _: 模板)
    图 = np.zeros((600,800,3),np.uint8)
    图[260:340,330:460] = (150,70,20)
    图[284:316,384:416] = 模板
    图[284:289,384:399] = 40
    assert t._多尺度入口匹配(图)[0]
    图[120:152,530:562] = 模板  # 分数更高但没有水域
    assert not t._多尺度入口匹配(图)[0]


@pytest.mark.parametrize("串行回退", [False, True])
def test_同分按模板原顺序且保留回退(monkeypatch, 串行回退):
    t = object.__new__(到主世界任务)
    t.状态文本 = "主世界"
    t.船模板路径 = "1|2|3"
    t.世界入口多尺度比例 = (1.0,)
    t.模板识别 = SimpleNamespace(_安全加载模板=lambda 名: np.full((20,20,3),int(名),np.uint8))
    if 串行回退:
        monkeypatch.setattr("concurrent.futures.ThreadPoolExecutor", Mock(side_effect=RuntimeError))
    def 匹配(图, 模板, 算法):
        分数 = np.zeros((300,500),np.float32)
        分数[250, 150 + int(模板[0,0,0]) * 100] = 0.9
        return 分数
    monkeypatch.setattr(cv2, "matchTemplate", 匹配)
    t._主世界飞艇候选颜色可信 = lambda *_: True
    assert t._多尺度入口匹配(np.zeros((600,800,3),np.uint8))[1] == (348,280)
