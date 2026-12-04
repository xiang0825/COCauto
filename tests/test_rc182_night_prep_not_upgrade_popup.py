"""rc182 实机：夜世界“开战倒计时”准备阶段被误判为升级详情弹窗，兵槽点击整场被拒、白白 0 星。"""
import unittest
from pathlib import Path
from unittest.mock import MagicMock

import cv2

from 模块.检测.页面识别器 import 页面识别器

夹具 = Path(__file__).parent / "fixtures"


class 夜世界准备阶段不误判升级详情测试(unittest.TestCase):
    def setUp(self):
        self.识别器 = 页面识别器(MagicMock())

    def test_准备阶段帧识别为战斗中(self):
        图 = cv2.imread(str(夹具 / "night_battle_prep_countdown_rc182.jpg"))
        self.assertGreaterEqual(self.识别器._夜世界兵卡栏分数(图), 0.90)
        for 战斗中 in (False, True):
            结果 = self.识别器.识别(图, 战斗中=战斗中)
            self.assertNotEqual(结果.页面, "升级详情弹窗", 结果)
            self.assertEqual(结果.页面, "战斗中", 结果)

    def test_去掉兵卡栏证据即复现旧误判(self):
        图 = cv2.imread(str(夹具 / "night_battle_prep_countdown_rc182.jpg"))
        self.识别器._夜世界兵卡栏分数 = lambda _图: 0.0
        self.assertEqual(self.识别器.识别(图).页面, "升级详情弹窗")

    def test_真实圣水确认框仍是升级详情弹窗(self):
        图 = cv2.imread(str(夹具 / "night_wall_elixir_confirm_rc182.png"))
        self.assertEqual(self.识别器._夜世界兵卡栏分数(图), 0.0)
        self.assertEqual(self.识别器.识别(图).页面, "升级详情弹窗")


if __name__ == "__main__":
    unittest.main()
