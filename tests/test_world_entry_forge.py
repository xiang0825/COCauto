"""rc170 实机：夜世界入口多尺度匹配不得把铸币坊当成船点击。"""
import pathlib
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import cv2

from 任务流程.世界跳转.到夜世界任务 import 到夜世界任务
from 模块.检测.模板匹配器 import 模板匹配引擎

根目录 = pathlib.Path(__file__).resolve().parents[1]


def _任务():
    任务 = 到夜世界任务.__new__(到夜世界任务)
    任务.模板识别 = 模板匹配引擎(图片库路径=根目录 / "img")
    任务.上下文 = SimpleNamespace(置脚本状态=Mock())
    任务.船模板路径 = "|".join(f"夜世界的船{序号}.bmp" for 序号 in range(1, 13))
    任务.状态文本 = "夜世界"
    return 任务


class 铸币坊入口误判测试(unittest.TestCase):
    def test_铸币坊不被当成夜世界入口点击(self):
        图像 = cv2.imread(str(根目录 / "tests" / "回放样本" / "main_home_forge_near_coast_rc170.png"))
        任务 = _任务()
        self.assertTrue(任务._铸币坊排除框(图像))
        命中, 坐标, _ = 任务.查找世界入口(图像)
        self.assertFalse(命中, 坐标)
        self.assertTrue(any(
            "铸币坊" in 调用.args[0] for 调用 in 任务.上下文.置脚本状态.call_args_list
        ))

    def test_无铸币坊的画面不产生排除框(self):
        for 名称 in ("standby_night_home_20261127_220053.png", "standby_20261126_elixir_cart.png"):
            with self.subTest(名称=名称):
                图像 = cv2.imread(str(根目录 / "tests" / "回放样本" / 名称))
                图像 = cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA)
                self.assertEqual(_任务()._铸币坊排除框(图像), [])


if __name__ == "__main__":
    unittest.main()
