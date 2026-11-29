"""rc171：敌方战利品 OCR 按千分位分组（F3）校验位数。

rc170 11:41 现场：搜索页切换残帧被读成 金币=7,013,853，复读又得到
圣水=43，旧逻辑只看上限，43 这类位数明显不符的读数被当作可信值参与
选目标。画面样本 enemy_loot_search_rc170.png 的真值为
517 863 / 631 954 / 3 182。
"""
from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np

from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务

样本 = Path(__file__).resolve().parent / "fixtures" / "enemy_loot_search_rc170.png"


def _行(中心y: int, 文本: str):
    return ([[0, 中心y - 4], [40, 中心y - 4], [40, 中心y + 4], [0, 中心y + 4]], 文本, 0.98)


class 敌方资源位数校验测试(unittest.TestCase):
    def setUp(self):
        self.画面 = cv2.imread(str(样本))
        self.assertIsNotNone(self.画面)
        self.任务 = 搜索目标敌人任务.__new__(搜索目标敌人任务)
        self.任务.资源异常复读延时毫秒 = 1
        self.日志: list[str] = []
        self.上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=self.画面)),
            数据库=SimpleNamespace(
                获取机器人设置=Mock(return_value=SimpleNamespace(战利品优先级="均衡"))
            ),
            机器人标志="robot_1",
            置脚本状态=self.日志.append,
            脚本延时=Mock(),
            是否内存异常=lambda _异常: False,
            触发内存保护=Mock(),
        )
        self.任务.上下文 = self.上下文

    def _设置OCR序列(self, 序列: list[tuple[str, str, str]]):
        计数 = {"次": 0}

        def 模拟OCR(_图):
            金, 水, 油 = 序列[min(计数["次"], len(序列) - 1)]
            计数["次"] += 1
            return ([_行(16, 金), _行(51, 水), _行(86, 油)], None)

        self.任务.ocr引擎 = Mock(side_effect=模拟OCR)

    def test_实机样本位数校验与真值一致(self):
        资源图 = self.画面[67:190, 14:151]
        self.assertEqual(
            搜索目标敌人任务.校验敌方资源位数(资源图, (517863, 631954, 3182)),
            (True, True, None),
        )
        # 7 013 853 / 43 与画面 6 位数字不符；黑油 4 位单组无法估计不约束。
        self.assertEqual(
            搜索目标敌人任务.校验敌方资源位数(资源图, (7013853, 43, 3182)),
            (False, False, None),
        )

    def test_位数正确时不复读(self):
        self._设置OCR序列([("517863", "631954", "3182")])
        结果 = self.任务.识别当前资源(self.上下文, self.画面)
        self.assertEqual((结果["金币"], 结果["圣水"], 结果["黑油"]), (517863, 631954, 3182))
        self.assertEqual(self.任务.ocr引擎.call_count, 1)
        self.assertFalse(结果.get("资源识别异常", False))

    def test_复读中位数不符的读数不参与选值(self):
        # rc170 11:41：首读 7,013,853 超上限，复读 圣水=43 位数不符。
        self._设置OCR序列([
            ("7013853", "953110", "3182"),
            ("517863", "43", "3182"),
            ("517863", "631954", "3182"),
        ])
        结果 = self.任务.识别当前资源(self.上下文, self.画面)
        self.assertEqual(结果["金币"], 517863)
        self.assertEqual(结果["圣水"], 631954)
        self.assertEqual(结果["黑油"], 3182)
        self.assertFalse(结果.get("资源识别异常", False))

    def test_上限内但位数不符也触发复读(self):
        # 701 385 在上限内，但画面是 517 863 那一行的 6 位——位数一致，
        # 这里换成 70 138（5 位）模拟 CTC 吞位，必须复读而不是直接采纳。
        self._设置OCR序列([
            ("70138", "631954", "3182"),
            ("517863", "631954", "3182"),
        ])
        结果 = self.任务.识别当前资源(self.上下文, self.画面)
        self.assertEqual(结果["金币"], 517863)
        self.assertGreaterEqual(self.任务.ocr引擎.call_count, 2)
        self.assertTrue(any("位数与画面千分位分组不一致" in 项 for 项 in self.日志))

    def test_复读后仍不可信时不用于选目标(self):
        self._设置OCR序列([
            ("7013853", "43", "3182"),
            ("701385", "43", "3182"),
            ("7013853", "43", "3182"),
        ])
        结果 = self.任务.识别当前资源(self.上下文, self.画面)
        self.assertTrue(结果.get("资源识别异常"))
        self.assertEqual(结果["战利品评分"], 0)
        self.assertTrue(any("读数不可信" in 项 for 项 in self.日志))

    def test_无法估计位数的画面保持旧行为(self):
        全黑 = np.zeros((600, 800, 3), dtype=np.uint8)
        self.上下文.op.获取屏幕图像cv = Mock(return_value=全黑)
        self._设置OCR序列([("500000", "320000", "4500")])
        结果 = self.任务.识别当前资源(self.上下文, 全黑)
        self.assertEqual((结果["金币"], 结果["圣水"], 结果["黑油"]), (500000, 320000, 4500))
        self.assertEqual(self.任务.ocr引擎.call_count, 1)


if __name__ == "__main__":
    unittest.main()
