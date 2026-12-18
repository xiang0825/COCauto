"""rc276：进攻前视距自检——拉远刚确认生效、镜头只是偏到一边时，不再切后台「重置触控」。"""
import time
from pathlib import Path

import cv2
import pytest

from 任务流程.基础任务框架 import 任务上下文

夹具 = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize("详情", [
    "外围地形占比 上=0.30 左=0.41 左下=0.20 右=0.06",   # 12/18 11:14 镜头偏左
    "外围地形占比 上=0.56 左=0.21 左下=0.00 右=0.58",   # 12/18 10:58 镜头偏右上
    "外围地形占比 上=0.08 左=0.03 左下=0.15 右=0.17",   # 12/18 10:44 略偏
])
def test_镜头偏开的最远视距(详情):
    assert 任务上下文.多侧有外围地形(详情)


@pytest.mark.parametrize("名", [
    "home_zoomed_in_rc182.png", "home_zoomed_in_edge_rc182.png", "wall_zoomed_trader.png",
    "rc179_zoom/home_zoomed_in.jpg", "rc179_zoom/home_zoomed_sea_edge.jpg",
    "rc179_zoom/home_zoomed_top_forest.jpg", "rc179_zoom/home_zoomed_wall.jpg",
    "rc179_zoom/night_zoomed_in.jpg", "rc179_zoom/night_zoomed_mid.jpg",
])
def test_拉近的帧不算(名):
    _, 详情 = 任务上下文.评估最远视距外围地形(cv2.imread(str(夹具 / 名)))
    assert not 任务上下文.多侧有外围地形(详情), 详情


def test_要拉远函数刚确认过才放行():
    上下文 = 任务上下文.__new__(任务上下文)
    详情 = "外围地形占比 上=0.30 左=0.41 左下=0.20 右=0.06"
    assert not 上下文._刚确认拉远且镜头只是偏开(详情)
    上下文._最近最远视距确认时间 = time.monotonic()
    assert 上下文._刚确认拉远且镜头只是偏开(详情)
    上下文._最近最远视距确认时间 = time.monotonic() - 60
    assert not 上下文._刚确认拉远且镜头只是偏开(详情)
