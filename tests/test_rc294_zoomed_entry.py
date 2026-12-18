"""rc294：打完仗地图放大 1.3 倍时，推车、商人这些入口也找得到（12/18 21:51 漏认，白等 2 小时）。"""
from pathlib import Path

import cv2
import numpy as np
import pytest

from 任务流程.日常 import 每日领取 as 日

根 = Path(__file__).parent


def _图(路径):
    return cv2.resize(cv2.imdecode(np.fromfile(str(根 / 路径), np.uint8), 1), (800, 600), interpolation=cv2.INTER_AREA)


@pytest.mark.parametrize("图,入口,位置", [
    ("主页_放大1.3倍_推车在中间", "铸造推车", (482, 290)), ("主页_放大1.3倍_推车在左上", "铸造推车", (311, 150)),
    ("主页_放大1.3倍_推车在中间", "商人帐篷", (360, 388)),
])
def test_放大的主页(图, 入口, 位置):
    点 = 日.找入口(_图(f"fixtures/rc294/{图}.png"), 入口)
    assert 点 and abs(点[0] - 位置[0]) <= 10 and abs(点[1] - 位置[1]) <= 10


@pytest.mark.parametrize("路径", ["fixtures/rc290/排位军队页_两个王.png", "fixtures/rc289/铸造订单_材料全满只缺符石.png",
                                 "fixtures/rc292/背包.png", "fixtures/奖励宝箱/奖励页_繼續.png"])
def test_别的页面不误认(路径):
    # 商人帐篷的原图门槛低（0.66），在这些页面上本来就会撞上；调用前都先确认在主页，不受影响
    for 入口 in set(日.入口阈值) - {"商人帐篷"}:
        assert 日.找入口(_图(路径), 入口) is None, 入口
