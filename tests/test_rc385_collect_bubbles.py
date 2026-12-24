"""rc385：低级的矿和收集器模型认不出来，直接找收集气泡。"""
from pathlib import Path

import cv2
import numpy as np
import pytest

from 任务流程.收集资源 import 全图找气泡

夹 = Path(__file__).parent / "fixtures"


def 图(名):
    return cv2.resize(cv2.imdecode(np.fromfile(str(夹 / 名), np.uint8), 1), (800, 600))


@pytest.mark.parametrize("类, 们", [("金矿", ((403, 299), (430, 217))), ("圣水采集器", ((383, 272), (369, 300)))])
def test_二本的四个气泡找得到(类, 们):
    点 = 全图找气泡(图("home_th2_bubbles.jpg"), 类)
    assert any(abs(点[0] - x) <= 4 and abs(点[1] - y) <= 4 for x, y in 们)


def test_没有气泡的画面不乱认():
    画 = 图("home_th2_bubbles.jpg").copy()
    画[180:340, 330:490] = (70, 200, 170)
    assert 全图找气泡(画, "金矿") is None and 全图找气泡(画, "圣水采集器") is None      # 资源栏、商店图标都不算
    assert 全图找气泡(图("home_th2_bubbles.jpg"), "暗黑重油钻井") is None and 全图找气泡(None, "金矿") is None
