"""rc183 实机：新版建造菜单点城墙分组后抽屉不收起、镜头拉近到选中墙，
整帧被宽松“结果横幅+回营视觉”判成战斗结算 0.94 → 安全返回键拒绝关闭建造菜单、
刷墙中止，回营流程还会去点“回营”（主页同位置是“战斗”按钮）。"""
import unittest
from pathlib import Path

import cv2

from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 页面识别器

夹具 = Path(__file__).parent / "fixtures"
根 = Path(__file__).resolve().parents[1]
实机帧 = (
    "home_wall_selected_build_menu_open_rc183.png",
    "home_wall_selected_build_menu_open2_rc183.png",
)


class 建造菜单选墙帧不是结算页测试(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.识别器 = 页面识别器(模板匹配引擎(图片库路径=根 / "img"))

    def _图(self, 名):
        图 = cv2.imread(str(夹具 / 名))
        self.assertIsNotNone(图, 名)
        return 图

    def test_夹具确实会触发宽松结算视觉(self):
        # 保证夹具复现了实机误判条件，而不是一张普通建造菜单图
        for 名 in 实机帧:
            self.assertGreaterEqual(self.识别器._结算结果视觉分数(self._图(名)), 0.90, 名)

    def test_建造菜单抽屉在场时识别为建造菜单而非战斗结算(self):
        for 名 in 实机帧:
            图 = self._图(名)
            单帧 = self.识别器._识别单帧(图)
            self.assertEqual(单帧.页面, "建造菜单候选", (名, 单帧.依据))
            # 两帧一致后确认为建造菜单展开，安全返回键才会关闭它
            self.识别器.识别(图)
            结果 = self.识别器.识别(图.copy())
            self.assertEqual(结果.页面, "建造菜单展开", (名, 结果.依据))

    def test_战斗中标志下不撤销结算视觉判据(self):
        # 撤销只在非战斗状态生效；战斗中仍走原有战斗/结算优先级
        图 = self._图(实机帧[0])
        结果 = self.识别器._识别单帧(图, 战斗中=True)
        self.assertNotEqual(结果.页面, "建造菜单候选")


class 启动时残留建造菜单测试(unittest.TestCase):
    """rc183 实机：刷墙中止后建造菜单残留，旧登录检测等满 200 秒超时停机。"""

    def _任务(self):
        import threading
        from types import SimpleNamespace
        from unittest.mock import Mock

        from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务

        任务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
        任务.上下文 = SimpleNamespace(
            停止事件=threading.Event(), 置脚本状态=Mock(), 点击=Mock(return_value=True)
        )
        任务._启动建造菜单关闭次数 = 0
        return 任务

    def test_已确认建造菜单只点右上角关闭X且最多两次(self):
        from types import SimpleNamespace

        图 = cv2.imread(str(夹具 / 实机帧[0]))
        任务 = self._任务()
        页 = SimpleNamespace(页面="建造菜单展开")
        self.assertTrue(任务._启动阶段处理建造菜单(图, 页))
        x, y = 任务.上下文.点击.call_args.args[:2]
        self.assertTrue(775 <= x <= 797 and 6 <= y <= 33, (x, y))
        self.assertTrue(任务._启动阶段处理建造菜单(图, 页))
        self.assertFalse(任务._启动阶段处理建造菜单(图, 页))
        self.assertEqual(任务.上下文.点击.call_count, 2)

    def test_其它页面或无关闭X时不点击(self):
        from types import SimpleNamespace

        import numpy as np

        任务 = self._任务()
        图 = cv2.imread(str(夹具 / 实机帧[0]))
        self.assertFalse(任务._启动阶段处理建造菜单(图, SimpleNamespace(页面="主世界主页")))
        self.assertFalse(
            任务._启动阶段处理建造菜单(
                np.zeros((600, 800, 3), np.uint8), SimpleNamespace(页面="建造菜单展开")
            )
        )
        任务.上下文.点击.assert_not_called()

    def test_停止事件置位时不点击(self):
        from types import SimpleNamespace

        任务 = self._任务()
        任务.上下文.停止事件.set()
        图 = cv2.imread(str(夹具 / 实机帧[0]))
        self.assertTrue(任务._启动阶段处理建造菜单(图, SimpleNamespace(页面="建造菜单展开")))
        任务.上下文.点击.assert_not_called()


if __name__ == "__main__":
    unittest.main()
