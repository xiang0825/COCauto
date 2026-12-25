"""rc399：突袭还有次数时飞艇顶上有红角标，照样要认得出来。"""
from pathlib import Path

import cv2
import numpy as np

from 任务流程.日常.都城捐金币 import 定位飞艇

夹具 = Path(__file__).parent / "fixtures"


def 图(名):
    return cv2.imdecode(np.fromfile(str(夹具 / (名 + ".png")), np.uint8), cv2.IMREAD_COLOR)


def test_有剩余次数角标的飞艇认得出来():
    x, y = 定位飞艇(图("airship_with_raid_badge_rc399"))
    assert abs(x - 268) <= 8 and abs(y - 480) <= 8


def test_被图标条盖住时不乱认():
    assert 定位飞艇(图("airship_hidden_by_icons_rc399")) is None


def test_突袭图认成都城_不再当成战斗结算():
    from 模块.检测.模板匹配器 import 模板匹配引擎
    from 模块.检测.页面识别器 import 页面识别器
    from 模块.检测.都城识别 import 在都城

    图 = cv2.imdecode(np.fromfile(str(夹具 / "raid_map_rc399.jpg"), np.uint8), cv2.IMREAD_COLOR)
    结果 = 页面识别器(模板匹配引擎()).识别(图)
    assert 结果.页面 == "部落都城" and 在都城(图), 结果
