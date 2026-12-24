"""rc385：低本号的小数目（12/24 18:14 新号实机：金币 1,521 读成 521；还没有黑油，三四百几千被当成漏读）。"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np
import pytest

from 任务流程.建筑升级.升级普通建筑 import 看起来像建筑
from 任务流程.更新主世界账号资源状态 import 更新家乡资源状态任务
from 模块.名称识别 import 标准名
from 模块.检测.OCR识别器 import 安全OCR引擎

夹具 = Path(__file__).parent / "fixtures"


def _任务(引擎=None):
    任务 = 更新家乡资源状态任务.__new__(更新家乡资源状态任务)
    任务.ocr引擎 = 引擎 or 安全OCR引擎()
    return 任务


def test_leading_digit_outside_the_yellow_bar_is_kept():
    图 = cv2.imdecode(np.fromfile(str(夹具 / "home_th2_resource_bar.png"), np.uint8), cv2.IMREAD_COLOR)
    assert _任务()._完整资源栏复核(图) == (1521, 1061, 303)


@pytest.mark.parametrize("再读, 把握, 要", [
    ("1521", 0.9, "1521"), ("1521", 0.5, "521"), ("15213", 0.9, "521"), ("521", 0.9, "521"),
    ("921521", 0.9, "521"), ("", 0.9, "521"),
])
def test_only_a_longer_reading_with_the_same_tail_counts(再读, 把握, 要):
    任务 = _任务(Mock(return_value=([[再读, 把握]], 0.0)))
    点 = [(148, 22), (175, 22), (175, 38), (148, 38)]
    assert 任务._补回首位(np.zeros((160, 210, 3), np.uint8), 点, "521") == 要


def test_long_numbers_are_not_read_twice():
    引擎 = Mock()
    点 = [(100, 22), (175, 22), (175, 38), (100, 38)]
    assert _任务(引擎)._补回首位(np.zeros((160, 210, 3), np.uint8), 点, "18765432") == "18765432"
    引擎.assert_not_called()


@pytest.mark.parametrize("没黑油", [True, False])
def test_small_village_numbers_are_real(没黑油):
    """121 金币、793 圣水、303 宝石：没有黑油的号照样算数；有黑油的号还是当漏读。"""
    任务 = _任务(Mock(return_value=(None, 0.0)))
    图 = np.zeros((160, 210, 3), np.uint8)
    上下文 = SimpleNamespace(op=SimpleNamespace(获取屏幕图像cv=lambda *_位, **_名: 图), 置脚本状态=Mock())
    with patch.object(任务, "_完整资源栏复核", return_value=(121, 793, 303)), \
            patch.object(任务, "_还没有黑油", return_value=没黑油), patch("time.sleep"):
        结果 = 任务.识别当前资源(上下文)
    assert bool(结果.get("识别成功")) is 没黑油
    if 没黑油:
        assert (结果["金币"], 结果["圣水"], 结果["黑油"]) == (121, 793, 0)


@pytest.mark.parametrize("字", ["加农炮", "如农炮", "加炮", "加衣炮", "加表炮"])
def test_cannon_misreads_are_one_building(字):
    assert 标准名(字) == "加农炮"


@pytest.mark.parametrize("字", ["多管加农炮", "迫击炮", "巨型加农炮"])
def test_other_cannons_stay_apart(字):
    assert 标准名(字) != "加农炮"


@pytest.mark.parametrize("字, 是", [("免费", False), ("500 电", False), ("1 000", False), ("X弩", True), ("金矿", True)])
def test_prices_are_not_buildings(字, 是):
    assert 看起来像建筑(字) is 是
