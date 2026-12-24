"""rc385：默认草地地图认「已经拉到最远」、没到本数的例行不去找、没档案的号先认一次几本。"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np
import pytest

from 任务流程.日常 import 每日领取
from 模块 import 默认地图
from 线程.自动化机器人 import 自动化机器人

夹具 = Path(__file__).parent / "fixtures"


def _图(名):
    图 = cv2.imdecode(np.fromfile(str(夹具 / 名), np.uint8), cv2.IMREAD_COLOR)
    return cv2.resize(图, (800, 600))


def _放大(图, 倍):
    高, 宽 = 图.shape[:2]
    裁高, 裁宽 = int(高 / 倍), int(宽 / 倍)
    上, 左 = (高 - 裁高) // 2, (宽 - 裁宽) // 2
    return cv2.resize(图[上:上 + 裁高, 左:左 + 裁宽], (宽, 高))


def test_far_view_of_the_grass_map_is_recognised():
    图 = _图("home_th2_bubbles.jpg")
    assert "默认草地地图" in 默认地图.已经最远(图)
    assert 默认地图.已经最远(_放大(图, 1.6)) == ""


@pytest.mark.parametrize("名", ["army_page_th2.jpg", "coc_army_config_live_ui.png"])
def test_windows_are_not_the_grass_map(名):
    assert 默认地图.已经最远(_图(名)) == ""


@pytest.mark.parametrize("图", [None, np.zeros((600, 800, 3), np.uint8)])
def test_bad_pictures_say_no(图):
    with patch("模块.默认地图.记录当前异常"):
        assert 默认地图.已经最远(图) == ""


@pytest.mark.parametrize("本, 该跳", [(2, {"treasury", "capital_forge_free", "clan_games", "equipment_upgrade"}), (19, set()), (None, set())])
def test_things_that_do_not_exist_yet_are_skipped(本, 该跳):
    with patch("模块.账号档案.自己几本", return_value=本):
        跳 = {键 for 键 in 每日领取.几本才有 if 每日领取.还没解锁(键)}
    assert 该跳 <= 跳 and (该跳 or not 跳)


@pytest.mark.parametrize("有档案, 读成, 记下", [(True, True, False), (False, True, True), (False, False, False)])
def test_unknown_account_is_read_once_first(有档案, 读成, 记下):
    机器人 = SimpleNamespace(数据库=Mock())
    with patch("模块.账号档案.读取最新", return_value=object() if 有档案 else None), \
            patch("任务流程.日常.更新账号档案.尝试更新账号档案", return_value=读成) as 读, \
            patch("任务流程.日常.日常公共.读取任务记录", return_value={"旧": 1}), \
            patch("任务流程.日常.日常公共.写入任务记录") as 写:
        自动化机器人._第一次见先认号(机器人, Mock())
        自动化机器人._第一次见先认号(机器人, Mock())      # 半小时内不再读第二次
    assert 读.call_count == (0 if 有档案 else 1)
    assert 写.called is 记下
    if 记下:
        assert 写.call_args.args[1] == "keep_busy" and 写.call_args.args[2]["旧"] == 1
