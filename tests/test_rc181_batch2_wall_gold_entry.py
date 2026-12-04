import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from 任务流程.升级城墙 import 城墙升级任务


def _造任务() -> 城墙升级任务:
    任务 = 城墙升级任务.__new__(城墙升级任务)
    任务.模板识别 = Mock()
    任务.模板识别.执行匹配 = Mock(return_value=(False, (0, 0), 0.0))
    return 任务


def _造纯黑图() -> np.ndarray:
    return np.zeros((600, 800, 3), dtype=np.uint8)


def _造金币按钮图(cx: int = 470, cy: int = 475) -> np.ndarray:
    图 = np.zeros((600, 800, 3), dtype=np.uint8)
    # BGR 亮金黄色块（H≈25, S≈230, V≈240）
    图[cy - 30:cy + 10, cx - 25:cx + 25] = (30, 200, 245)
    return 图


def _造圣水按钮图(cx: int = 560, cy: int = 475) -> np.ndarray:
    图 = np.zeros((600, 800, 3), dtype=np.uint8)
    # BGR 亮紫/品红色块（H≈150, S≈210, V≈220）
    图[cy - 30:cy + 10, cx - 25:cx + 25] = (210, 45, 220)
    return 图


class 城墙金币入口修复测试(unittest.TestCase):
    def test_等待底部操作条稳定在动画静止后返回(self):
        帧1 = np.zeros((145, 460, 3), dtype=np.uint8)
        帧2 = np.full((145, 460, 3), 80, dtype=np.uint8)
        帧3 = np.full((145, 460, 3), 81, dtype=np.uint8)
        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(side_effect=[帧1, 帧2, 帧3])),
            脚本延时=Mock(),
        )
        稳定 = 城墙升级任务._等待底部操作条稳定(上下文, 最多检测次数=4, 间隔毫秒=160)
        self.assertTrue(稳定)
        self.assertEqual(上下文.op.获取屏幕图像cv.call_count, 3)
        self.assertEqual(上下文.脚本延时.call_count, 2)

    def test_OCR费用回退在空白背景上拒绝点空(self):
        任务 = _造任务()
        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=_造纯黑图())),
            置脚本状态=Mock(),
        )
        # 只有费用数字、没有“升级”文字，触发 y2+38 回退
        OCR结果 = [
            ([[440, 425], [500, 425], [500, 441], [440, 441]], "5000000", 0.95),
        ]
        结果 = 任务.识别城墙升级资源按钮(上下文, OCR结果=OCR结果)
        self.assertFalse(结果["金币"])
        self.assertEqual(结果["金币点击点"], (0, 0))

    def test_OCR费用回退有金币色块复核通过(self):
        任务 = _造任务()
        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=_造金币按钮图(470, 475))),
            置脚本状态=Mock(),
        )
        OCR结果 = [
            ([[440, 425], [500, 425], [500, 441], [440, 441]], "5000000", 0.95),
        ]
        结果 = 任务.识别城墙升级资源按钮(上下文, OCR结果=OCR结果)
        self.assertTrue(结果["金币"])
        self.assertEqual(结果["金币点击点"], (470, 479))
        self.assertTrue(
            any("色块复核" in 调用.args[0] for 调用 in 上下文.置脚本状态.call_args_list)
        )

    def test_OCR费用回退有圣水色块复核通过(self):
        任务 = _造任务()
        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=_造圣水按钮图(565, 475))),
            置脚本状态=Mock(),
        )
        OCR结果 = [
            ([[535, 425], [595, 425], [595, 441], [535, 441]], "5000000", 0.95),
        ]
        结果 = 任务.识别城墙升级资源按钮(上下文, OCR结果=OCR结果)
        self.assertTrue(结果["圣水"])
        self.assertEqual(结果["圣水点击点"], (565, 479))

    def test_OCR费用回退命中城墙戒指禁区严禁点击(self):
        任务 = _造任务()
        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=_造金币按钮图(470, 475))),
            置脚本状态=Mock(),
        )
        OCR结果 = [
            ([[440, 425], [500, 425], [500, 441], [440, 441]], "5000000", 0.95),
            ([[445, 490], [505, 490], [505, 510], [445, 510]], "壁垒之戒", 0.96),
        ]
        结果 = 任务.识别城墙升级资源按钮(上下文, OCR结果=OCR结果)
        self.assertFalse(结果["金币"])
        self.assertEqual(结果["金币点击点"], (0, 0))

    def test_排除升级更多按钮并按金币费用框对齐真实金币入口(self):
        """实机根因回归：单墙选中栏左侧“升级更多”含“升级”二字，绝不能误当成金币入口。"""
        任务 = _造任务()
        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=_造纯黑图())),
            置脚本状态=Mock(),
        )
        OCR结果 = [
            ([[380, 489], [426, 489], [426, 509], [380, 509]], "升级更多", 0.96),
            ([[455, 421], [515, 421], [515, 438], [455, 438]], "4000000", 0.99),
            ([[542, 420], [602, 420], [602, 439], [542, 439]], "4000000", 0.99),
            ([[472, 489], [500, 489], [500, 509], [472, 509]], "升级", 0.99),
            ([[560, 488], [588, 488], [588, 511], [560, 511]], "升级", 1.00),
        ]
        结果 = 任务.识别城墙升级资源按钮(上下文, OCR结果=OCR结果)
        self.assertTrue(结果["金币"])
        self.assertTrue(结果["圣水"])
        self.assertEqual(结果["金币点击点"], (486, 499))
        self.assertEqual(结果["圣水点击点"], (574, 499))

    def test_确认页证据不足时保存一帧现场且绝不盲点确认(self):
        任务 = _造任务()
        任务.执行OCR识别 = Mock(
            return_value=[([[100, 100], [200, 100], [200, 120], [100, 120]], "城墙 15级", 0.95)]
        )
        上下文 = SimpleNamespace(
            置脚本状态=Mock(),
            点击=Mock(return_value=True),
            保存待命现场截图=Mock(),
        )
        结果 = 任务.确认城墙升级提交(上下文)
        self.assertFalse(结果)
        上下文.点击.assert_not_called()
        上下文.保存待命现场截图.assert_called_once_with("城墙升级确认页证据不足")


if __name__ == "__main__":
    unittest.main()
