"""rc301：「选择英雄／战宠」窗跟着所点的格子挪位置（12/19 02:42 实机）。"""
from pathlib import Path

import cv2
import numpy as np
import pytest

from 任务流程.军队配置 import 出战英雄 as 英

夹具 = Path(__file__).parent / "fixtures" / "rc301"


def _图(名):
    return cv2.imdecode(np.fromfile(夹具 / f"{名}.jpg", np.uint8), 1)


@pytest.fixture(scope="module")
def 引擎():
    from 模块.检测.OCR识别器.rapidocr_onnxruntime import RapidOCR

    return RapidOCR()


@pytest.mark.parametrize("名,标题,偏移", [
    ("选择英雄_点第4格", "选择英雄", 163), ("选择英雄_点第3格", "选择英雄", 81), ("选择战宠_点第3格", "选择战宠", 81),
])
def test_点第三四格也读得到窗(引擎, 名, 标题, 偏移):
    左, 上, 右, 下 = 英.选择窗标题区域
    assert 英.窗偏移(引擎(_图(名)[上:下, 左:右])[0], 标题) == 偏移


def test_没有窗或别的标题不算(引擎):
    左, 上, 右, 下 = 英.选择窗标题区域
    assert 英.窗偏移(引擎(_图("军队页_飞龙公爵没战宠")[上:下, 左:右])[0], "选择英雄") is None
    assert 英.窗偏移(None, "选择英雄") is None


def test_第三格的空闲战宠按偏移找():
    assert [x for x, _ in 英.空闲战宠(_图("选择战宠_点第3格"), 81)] == [367, 429, 491]      # 第一只给了蛮王
    assert 英.空闲战宠(_图("选择战宠_点第3格")) != [(367, 302), (429, 302), (491, 302)]


def test_在升级的英雄没得换():
    assert 英.可选英雄(_图("选择英雄_点第4格"), 163) == []


def test_白色的飞龙公爵算亮着_要配战宠():
    图 = _图("军队页_飞龙公爵没战宠")
    assert 英.亮英雄格数(图) == 3
    assert 英.空战宠格(图) == [1, 2]
    assert 英.灰英雄格(图) == [3]
