import unittest
from pathlib import Path

import cv2

from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 页面识别器

测试目录 = Path(__file__).parent
样本 = 测试目录 / "回放样本" / "16比9" / "battle_mode_menu_grey_ranked_20261211.jpg"


class 灰色排位按钮战斗模式页测试(unittest.TestCase):
    """2026-12 实机：排位“参加锦标赛”是灰色时，模式页曾在原生 1280x720
    帧上被左下橙色“搜索对手”按钮拼成“红色放弃按钮0.93”，误判为战斗中并
    开始下兵（点到“编辑军队”）。"""

    @classmethod
    def setUpClass(cls):
        cls.识别器 = 页面识别器(模板匹配引擎(图片库路径=str(测试目录.parent / "img")))
        cls.图 = cv2.imread(str(样本))

    def test_原生帧识别为战斗模式选择而非战斗中(self):
        for 战斗中 in (False, True):
            结果 = self.识别器.识别(self.图, 战斗中=战斗中)
            self.assertEqual(结果.页面, "主世界战斗模式选择")

    def test_逻辑帧定位左侧普通对战按钮(self):
        图 = cv2.resize(self.图, (800, 600), interpolation=cv2.INTER_AREA)
        坐标 = 页面识别器.定位主世界战斗模式普通按钮(图)
        self.assertIsNotNone(坐标)
        x, y = 坐标
        self.assertTrue(31 <= x <= 214 and 407 <= y <= 483)


if __name__ == "__main__":
    unittest.main()
