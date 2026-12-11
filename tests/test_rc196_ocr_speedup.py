"""第 12 项 OCR 提速：单行窄条降低检测放大、升级弹窗同帧主页跳过。"""
import unittest
from types import SimpleNamespace

import numpy as np

from 模块.检测 import OCR识别器 as OCR模块
from 模块.检测.OCR识别器 import 是单行窄条


class 单行窄条判定测试(unittest.TestCase):
    def test_判定(self):
        self.assertTrue(是单行窄条(np.zeros((60, 400, 3), np.uint8)))
        self.assertTrue(是单行窄条(np.zeros((42, 240, 3), np.uint8)))
        self.assertFalse(是单行窄条(np.zeros((42, 70, 3), np.uint8)))   # 兵种格
        self.assertFalse(是单行窄条(np.zeros((185, 300, 3), np.uint8)))  # 多行操作栏
        self.assertFalse(是单行窄条(np.zeros((600, 800, 3), np.uint8)))
        self.assertFalse(是单行窄条("不是图像"))


class _假检测器:
    def __init__(self):
        self.limit_side_len = 320
        self.limit_type = "min"


class _假原始引擎:
    def __init__(self):
        self.text_det = _假检测器()
        self.调用时短边 = []

    def _ensure_text_det(self):
        pass

    def __call__(self, 图像, **关键字):
        self.调用时短边.append(self.text_det.limit_side_len)
        return [[[[0, 0], [1, 0], [1, 1], [0, 1]], "字", 0.9]], None


class 引擎临时短边测试(unittest.TestCase):
    def _引擎(self):
        真类 = type(OCR模块.安全OCR引擎())
        引擎 = 真类.__new__(真类)
        import threading
        from collections import OrderedDict

        引擎._操作锁 = threading.Lock()
        引擎._ROI缓存 = OrderedDict()
        引擎._ROI缓存上限 = 16
        引擎._原始引擎 = _假原始引擎()
        return 引擎

    def test_窄条用96且调用后恢复(self):
        引擎 = self._引擎()
        引擎(np.ones((60, 400, 3), np.uint8))
        引擎(np.ones((300, 400, 3), np.uint8))
        self.assertEqual(引擎._原始引擎.调用时短边, [96, 320])
        self.assertEqual(引擎._原始引擎.text_det.limit_side_len, 320)

    def test_只识别不检测时不改(self):
        引擎 = self._引擎()
        引擎(np.ones((60, 400, 3), np.uint8), use_det=False)
        self.assertEqual(引擎._原始引擎.调用时短边, [320])


class 升级弹窗同帧主页测试(unittest.TestCase):
    def _任务(self, 页面, 可信度):
        from 任务流程.基础任务框架 import 任务上下文

        上下文 = 任务上下文.__new__(任务上下文)
        上下文._点击页面识别器 = SimpleNamespace(
            识别=lambda 图: SimpleNamespace(页面=页面, 可信度=可信度)
        )
        return 上下文

    def test_主页高置信跳过(self):
        图 = np.zeros((600, 800, 3), np.uint8)
        self.assertTrue(self._任务("夜世界主页", 0.74)._同帧已确认干净主页(图))
        self.assertFalse(self._任务("夜世界主页", 0.5)._同帧已确认干净主页(图))
        self.assertFalse(self._任务("未知", 0.0)._同帧已确认干净主页(图))
        self.assertFalse(self._任务("主世界主页", 0.9)._同帧已确认干净主页(None))


if __name__ == "__main__":
    unittest.main()
