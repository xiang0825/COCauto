"""rc352：换号进去时那个号正在挨打，停在「防守」结算页；回营是左下角米色卡片，要认得并点掉。"""
from pathlib import Path
from types import SimpleNamespace as NS

import cv2
import pytest

from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务

图目录 = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def 人():
    from 模块.检测.OCR识别器 import 安全OCR引擎

    引擎 = 安全OCR引擎()
    人 = object.__new__(检测游戏登录状态任务)
    人.上下文 = NS(获取OCR引擎=lambda: 引擎)
    return 人


def test_防守结算认得左下角回营(人):
    x, y = 人._定位防守结算回营(cv2.imread(str(图目录 / "defense_result_rc352.jpg")))
    assert 15 <= x <= 95 and 480 <= y <= 585


def test_主页_没有防守两个字的都不点(人):
    图 = cv2.imread(str(图目录 / "defense_result_rc352.jpg"))
    盖 = 图.copy()
    盖[40:100, 220:620] = 30
    assert 人._定位防守结算回营(盖) is None
    主页 = cv2.resize(cv2.imread(str(图目录 / "home_max_zoom_rc182.png")), (800, 600))
    assert 人._定位防守结算回营(主页) is None
    assert 人._定位防守结算回营(None) is None
