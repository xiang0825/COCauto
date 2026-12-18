"""rc291：排位 12/12 打完后，模式页右边没有按钮，仍要认得出（12/18 21:22 停进安全待命 10 分钟）。"""
from pathlib import Path

import cv2
import numpy as np
import pytest

from 任务流程.主世界打鱼 import 排位状态
from 任务流程.基础任务框架 import 任务上下文
from 任务流程.日常.战斗糕点 import _读文字
from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 页面识别器

夹具 = Path(__file__).parent / "fixtures" / "rc291"
名们 = ["模式页_排位已打完", "模式页_排位已打完_像放弃按钮"]      # 后一张背景动画被当成红色「放弃」


@pytest.mark.parametrize("名", 名们)
def test_认成模式页_只给左边常规战的坐标(名):
    图 = cv2.imread(str(夹具 / f"{名}.png"))
    for 战斗中 in (False, True):
        结果 = 页面识别器(模板匹配引擎()).识别(图, 战斗中=战斗中)
        assert (结果.页面, 结果.世界) == ("主世界战斗模式选择", "主世界") and 结果.可信度 >= 0.90
    x, y = 页面识别器.定位主世界战斗模式普通按钮(图)
    assert 33 <= x <= 214 and 407 <= y <= 482


def test_少了编辑军队按钮就不认():
    图 = cv2.imread(str(夹具 / "模式页_排位已打完.png"))
    图[535:600, :120] = (40, 60, 90)
    assert 页面识别器.定位主世界战斗模式普通按钮(图) is None
    assert 页面识别器.定位主世界战斗模式普通按钮(np.zeros((600, 800, 3), np.uint8)) is None


def test_读得出已打完():
    ctx = 任务上下文.__new__(任务上下文)
    状态 = 排位状态.解析(_读文字(ctx, cv2.imread(str(夹具 / "模式页_排位已打完.png")), 排位状态.排位卡区域))
    assert 状态["状态"] == "已打完" and (状态["场次"], 状态["总场次"]) == (12, 12)
