"""rc182 实机：夜世界“开战倒计时”准备阶段被误判为升级详情弹窗，兵槽点击整场被拒、白白 0 星。"""
import unittest
from pathlib import Path
import cv2

from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 页面识别器

夹具 = Path(__file__).parent / "fixtures"


class 夜世界准备阶段不误判升级详情测试(unittest.TestCase):
    def setUp(self):
        self.识别器 = 页面识别器(模板匹配引擎(图片库路径=Path(__file__).resolve().parents[1] / "img"))

    def test_准备阶段帧识别为战斗中(self):
        图 = cv2.imread(str(夹具 / "night_battle_prep_countdown_rc182.jpg"))
        self.assertGreaterEqual(self.识别器._夜世界兵卡栏分数(图), 0.90)
        self.assertNotEqual(self.识别器.识别(图).页面, "升级详情弹窗")
        结果 = self.识别器.识别(图, 战斗中=True)
        self.assertEqual(结果.页面, "战斗中", 结果)

    def test_弹窗得分很高时_兵卡栏证据仍能压住(self):
        # 原图右上角的名字那一块会让弹窗得分到 0.96；名字打码后改成直接给这个分数。
        图 = cv2.imread(str(夹具 / "night_battle_prep_countdown_rc182.jpg"))
        self.识别器._升级详情弹窗分数 = lambda _图: 0.96
        self.assertEqual(self.识别器.识别(图, 战斗中=True).页面, "战斗中")

    def test_去掉兵卡栏证据即复现旧误判(self):
        图 = cv2.imread(str(夹具 / "night_battle_prep_countdown_rc182.jpg"))
        self.识别器._升级详情弹窗分数 = lambda _图: 0.96
        self.识别器._夜世界兵卡栏分数 = lambda _图: 0.0
        self.assertEqual(self.识别器.识别(图).页面, "升级详情弹窗")

    def test_真实圣水确认框仍是升级详情弹窗(self):
        图 = cv2.imread(str(夹具 / "night_wall_elixir_confirm_rc182.png"))
        self.assertEqual(self.识别器._夜世界兵卡栏分数(图), 0.0)
        self.assertEqual(self.识别器.识别(图).页面, "升级详情弹窗")


if __name__ == "__main__":
    unittest.main()
