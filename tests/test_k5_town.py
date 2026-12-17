from pathlib import Path

import cv2
import numpy as np
import pytest

from 模块.检测.大本营识别 import 查找大本营

目录 = Path(__file__).parents[1] / "img" / "大本营"


@pytest.mark.parametrize("本", [14, 15, 16, 17])
def test_模板底座和等级(本):
    from 模块.检测.大本营等级 import 识别大本营等级
    图 = np.full((600,800,3), 95, np.uint8)
    图[202:244,312:348] = cv2.imread(str(目录/"分级"/f"{本}.png"))
    assert 识别大本营等级(图, 目录) == 本
    x,y,_ = 查找大本营(图, 目录)
    assert abs(x-330)<=2 and abs(y-238)<=2
    图[202:244,412:448] = 图[202:244,312:348]
    assert 识别大本营等级(图, 目录) is None


def test_等级未知():
    from 模块.检测.大本营等级 import 识别大本营等级
    assert 识别大本营等级(np.zeros((600,800,3),np.uint8), 目录) is None


def test_旧模板弱命中不能抢先返回(monkeypatch):
    from 模块.检测 import 大本营识别
    图 = np.random.default_rng(1).integers(0,255,(600,800,3),np.uint8)
    图[268:310,381:417] = cv2.imread(str(目录/"分级"/"16.png"))
    分 = np.zeros((457,749),np.float32)
    分[351,76] = .56
    monkeypatch.setattr(大本营识别, "_得分图", lambda *a: 分)
    assert 查找大本营(图,目录)[:2] == (399,304)
