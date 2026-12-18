"""rc275：捏合后画面不变 + 左右两侧都有外围地形 = 已在最远视距（12/18 镜头略偏，右侧 0.16~0.17 卡门槛 0.18）。"""
from pathlib import Path

import cv2
import pytest

from 任务流程.基础任务框架 import 任务上下文

夹具 = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize("详情", [
    "外围地形占比 上=0.08 左=0.03 左下=0.15 右=0.17",   # 12/18 10:44:52
    "外围地形占比 上=0.09 左=0.04 左下=0.17 右=0.18",   # 12/18 10:40:54
    "外围地形占比 上=0.08 左=0.03 左下=0.15 右=0.16",   # 12/18 10:41:26
])
def test_实机略偏的最远视距放行(详情):
    assert 任务上下文.无变化时两侧有外围地形(详情)


@pytest.mark.parametrize("名", [
    "home_zoomed_in_rc182.png", "home_zoomed_in_edge_rc182.png", "wall_zoomed_trader.png",
    "rc179_zoom/home_zoomed_in.jpg", "rc179_zoom/home_zoomed_sea_edge.jpg",
    "rc179_zoom/home_zoomed_top_forest.jpg", "rc179_zoom/home_zoomed_wall.jpg",
    "rc179_zoom/night_zoomed_in.jpg", "rc179_zoom/night_zoomed_mid.jpg",
])
def test_拉近的帧不放行(名):
    图 = cv2.imread(str(夹具 / 名))
    assert 图 is not None
    _, 详情 = 任务上下文.评估最远视距外围地形(图)
    assert not 任务上下文.无变化时两侧有外围地形(详情), 详情


def test_缺数据不放行():
    assert not 任务上下文.无变化时两侧有外围地形("")
    assert not 任务上下文.无变化时两侧有外围地形("外围地形占比 右=0.30")
