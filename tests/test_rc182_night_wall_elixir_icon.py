"""rc182 实机：夜世界城墙圣水二次确认框（黄绿大按钮+紫色圣水图标）不应被货币鉴定误拒。"""
import unittest
from pathlib import Path

import cv2
import numpy as np

from 任务流程.夜世界.升级夜世界城墙 import 升级夜世界城墙任务

夹具 = Path(__file__).parent / "fixtures" / "night_wall_elixir_confirm_rc182.png"
# 实机 OCR 在 800×600 画面上给出的 “400 000” 数字框
实机数字框 = (330.0, 506.0, 436.0, 540.0)


def _按钮底色画面(图标BGR):
    """黄绿按钮底 + 数字右侧 28px 图标块的合成画面。"""
    图 = np.zeros((600, 800, 3), np.uint8)
    图[490:560, 300:500] = (40, 230, 190)  # 黄绿按钮底（BGR）
    图[508:538, 440:462] = 图标BGR
    return 图


class 夜世界城墙圣水图标鉴定测试(unittest.TestCase):
    def test_实机圣水二次确认框判为圣水(self):
        图 = cv2.imread(str(夹具))
        self.assertIsNotNone(图)
        self.assertEqual(升级夜世界城墙任务._鉴定费用图标货币(图, 实机数字框), "圣水")

    def test_黄绿按钮上的金币图标仍判金币(self):
        图 = _按钮底色画面((0, 200, 255))  # 金黄
        self.assertEqual(升级夜世界城墙任务._鉴定费用图标货币(图, 实机数字框), "金币")

    def test_宝石图标仍然拒绝(self):
        图 = _按钮底色画面((60, 200, 40))  # 宝石绿
        self.assertIsNone(升级夜世界城墙任务._鉴定费用图标货币(图, 实机数字框))

    def test_紫色不足时不判圣水(self):
        图 = _按钮底色画面((40, 230, 190))
        图[530:538, 440:462] = (200, 40, 160)  # 少量紫色
        self.assertIsNone(升级夜世界城墙任务._鉴定费用图标货币(图, 实机数字框))


if __name__ == "__main__":
    unittest.main()
