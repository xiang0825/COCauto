"""rc363：攻城「0/3！」被读成「0/30」，计划带 30 台，整套换军队作废、改成一个个点兵（12/23 08:39 副号实机）。"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from 任务流程.军队配置 import 编辑军队 as 编
from 模块.检测.OCR识别器 import 安全OCR引擎

图 = cv2.imdecode(np.fromfile(str(Path(__file__).parent / "fixtures" / "rc363" / "军队页_攻城没带_变暗.png"), np.uint8), cv2.IMREAD_COLOR)


def test_感叹号整个抹掉_数字没碰到():
    左, 上, 右, 下 = 编.分区表["攻城"].人口OCR区域
    后 = 编.抹掉红色感叹号(图, (左, 上, 右, 下))
    hsv = cv2.cvtColor(后[上:下, 左:右 + 14], cv2.COLOR_BGR2HSV)
    assert not ((hsv[..., 1] > 130) & (hsv[..., 2] > 100) & ((hsv[..., 0] <= 8) | (hsv[..., 0] >= 172)))[:, 25:].any()
    assert np.array_equal(后[上:下, 左:左 + 28], 图[上:下, 左:左 + 28])
    for 区 in ("兵种", "法术"):                  # 满的没有感叹号，一个像素都不动
        assert np.array_equal(编.抹掉红色感叹号(图, 编.分区表[区].人口OCR区域), 图)


@pytest.mark.parametrize("区, 应该", [("攻城", (0, 3)), ("法术", (11, 11)), ("兵种", (300, 300))])
def test_实机画面读得对(区, 应该):
    引擎 = 安全OCR引擎()
    任务 = SimpleNamespace(上下文=SimpleNamespace(获取OCR引擎=lambda: 引擎, 脚本延时=lambda *_: None), _截图=lambda: 图)
    任务._人口区域 = lambda 区: 编.分区表[区].人口OCR区域
    任务._OCR文本 = lambda 画, 域: 编.编辑军队任务._OCR文本(任务, 画, 域)
    assert 编.编辑军队任务._读取人口(任务, 区) == 应该


@pytest.mark.parametrize("文, 区, 应该", [
    ("0/30", "攻城", (0, 3)), ("2/31", "攻城", (2, 3)), ("3/3", "攻城", (3, 3)), ("0/1", "攻城", (0, 1)),
    ("10/11", "法术", (10, 11)), ("300/352", "兵种", (300, 352)), ("0/30", "兵种", (0, 30)),
])
def test_攻城上限不会是两位数(文, 区, 应该):
    assert 编.解析人口(文, 区) == 应该
