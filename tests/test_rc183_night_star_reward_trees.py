"""rc183 实机 H183E：夜世界海岸暗色松树+蓝紫悬崖被误判为“战斗星级奖励”，
机器人在找船拖动期间反复点击 (311,504)。确定按钮必须是实心亮绿矩形。"""
import unittest
from pathlib import Path

import cv2

from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 页面识别器

根 = Path(__file__).resolve().parent


def _读(路径):
    图 = cv2.imread(str(根 / 路径))
    assert 图 is not None, 路径
    return cv2.resize(图, (800, 600), interpolation=cv2.INTER_AREA)


class 夜世界松树非星级奖励测试(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.识别器 = 页面识别器(模板匹配引擎())

    def test_海岸松树悬崖画面不是星级奖励(self):
        图 = _读("fixtures/night_home_cliff_trees_not_star_reward_rc183.png")
        self.assertIsNone(self.识别器.定位战斗星级奖励确定按钮(图))
        结果 = self.识别器.识别(图, 战斗中=False)
        self.assertNotEqual(结果.页面, "战斗星级奖励")
        self.assertEqual(结果.世界, "夜世界")

    def test_真实星级奖励仍可识别(self):
        for 路径 in (
            "回放样本/night_star_reward_20261127_195902.png",
            "回放样本/16比9/night_star_reward_20261126_165536.jpg",
        ):
            with self.subTest(路径=路径):
                图 = _读(路径)
                self.assertEqual(self.识别器.识别(图, 战斗中=False).页面, "战斗星级奖励")
                self.assertIsNotNone(self.识别器.定位战斗星级奖励确定按钮(图))


if __name__ == "__main__":
    unittest.main()
