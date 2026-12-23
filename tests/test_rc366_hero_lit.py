"""军队页英雄格：一身白的飞龙公爵算亮着；升级中的灰卡、没放英雄的空格子不算。"""
from pathlib import Path

import cv2
import numpy as np
import pytest

from 任务流程.军队配置 import 出战英雄

夹具 = Path(__file__).parent / "fixtures"


def _图(名):
    图 = cv2.imdecode(np.fromfile(str(夹具 / 名), np.uint8), 1)
    return 图 if 图.shape == (600, 800, 3) else cv2.resize(图, (800, 600), interpolation=cv2.INTER_AREA)


@pytest.mark.parametrize("名,亮", [
    ("coc_army_config_live_ui.png", [0, 1, 2, 3]),        # 第 4 格是飞龙公爵，以前只数出 3 个
    ("rc301/军队页_飞龙公爵没战宠.jpg", [0, 1, 2]),
    ("rc301/选择英雄_点第4格.jpg", [0, 1, 2]),             # 开着小窗整页变暗，以前只数出 2 个
    ("rc301/选择战宠_点第3格.jpg", [0, 1, 2]),             # 第 4 格是灰卡，被小窗挡了一半
    ("rc279/军队页_英雄1of4_三个在升级.png", [0]),
    ("rc279/军队页_选择英雄_亡灵王子可用.png", [0]),
    ("军队编辑/g2.png", [3]),                               # 只剩飞龙公爵亮着，以前数出 0 个
    ("军队编辑/s2.png", [3]),
    ("军队编辑/w1.png", [3]),
])
def test_哪几格亮着(名, 亮):
    图 = _图(名)
    assert [序 for 序, x in enumerate(出战英雄.英雄卡x) if 出战英雄._亮着(图, x)] == 亮
    assert 出战英雄.亮英雄格数(图) == len(亮)


def test_没放英雄的空格子不算亮着():
    图 = np.full((600, 800, 3), (48, 62, 94), np.uint8)         # 实机空格子的棕色底
    assert 出战英雄.亮英雄格数(图) == 0 and 出战英雄.灰英雄格(图) == []
    assert 出战英雄.空战宠格(图) == []
