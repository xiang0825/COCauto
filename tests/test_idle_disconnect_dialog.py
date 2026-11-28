"""rc170 实机：空闲断线“还在吗？”对话框与被遮罩压暗的主页不得当作安全主页。"""
import pathlib
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import cv2

from 任务流程.基础任务框架 import 是安全主页结果
from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务
from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 主页HUD被遮罩变暗, 页面识别器

根目录 = pathlib.Path(__file__).resolve().parents[1]
样本 = 根目录 / "tests" / "fixtures"


def 读取(名称):
    return cv2.imread(str(样本 / 名称))


class 空闲断线对话框测试(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.识别器 = 页面识别器(模板匹配引擎(图片库路径=根目录 / "img"))

    def test_还在吗对话框识别为断线弹窗(self):
        图像 = 读取("idle_still_there_disconnect_rc170.png")
        for 战斗中 in (False, True):
            with self.subTest(战斗中=战斗中):
                结果 = self.识别器.识别(图像, 战斗中=战斗中)
                self.assertEqual(结果.页面, "断线弹窗", 结果.摘要())
                self.assertFalse(是安全主页结果(结果, 允许空世界=True))

    def test_登录检测定位重新载入按钮(self):
        命中, (x, y) = 检测游戏登录状态任务._检测断线弹窗(
            读取("idle_still_there_disconnect_rc170.png")
        )
        self.assertTrue(命中)
        # “重新载入游戏”文字位于对话框左下（800×600 逻辑坐标）。
        self.assertTrue(210 <= x <= 290 and 345 <= y <= 370, (x, y))

    def test_遮罩压暗的主页不算安全主页(self):
        for 名称 in ("attack_panel_dimmed_night_rc170.png", "welcome_back_dimmed_main_rc170.png"):
            with self.subTest(名称=名称):
                图像 = 读取(名称)
                self.assertTrue(主页HUD被遮罩变暗(图像))
                for 战斗中 in (False, True):
                    结果 = self.识别器.识别(图像, 战斗中=战斗中)
                    self.assertNotIn(结果.页面, {"主世界主页", "夜世界主页"}, 结果.摘要())
                    self.assertFalse(是安全主页结果(结果, 允许空世界=True))

    def test_未遮罩的夜世界主页照常识别(self):
        图像 = 读取("night_home_clear_rc170.png")
        self.assertFalse(主页HUD被遮罩变暗(图像))
        结果 = self.识别器.识别(图像)
        self.assertEqual((结果.页面, 结果.世界), ("夜世界主页", "夜世界"), 结果.摘要())

    def test_旧版主页与断线回放样本不受遮罩判断影响(self):
        for 名称 in ("coc_home_18_647_5.png", "coc_idle_disconnect_18_647_5.png"):
            with self.subTest(名称=名称):
                self.assertFalse(主页HUD被遮罩变暗(读取(名称)))

    def test_安全待命遇到还在吗对话框走断线重连不自动恢复(self):
        from 线程.自动化机器人 import 自动化机器人

        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        机器人.停止事件.wait = Mock(side_effect=lambda timeout=None: 机器人.停止事件.is_set())
        机器人.继续事件 = threading.Event()
        机器人.继续事件.set()
        机器人.停止原因 = ""
        机器人.记录日志 = Mock()
        图像 = 读取("idle_still_there_disconnect_rc170.png")
        调用 = [0]

        def 识别页面(**_k):
            调用[0] += 1
            if 调用[0] >= 4:
                机器人.停止事件.set()
            return self.识别器.识别(图像)

        上下文 = SimpleNamespace(
            _待命恢复世界="夜世界", 识别点击画面=Mock(side_effect=识别页面),
            置脚本状态=Mock(), 脚本延时=Mock(),
        )
        检测登录 = Mock()
        检测登录.执行.return_value = False
        self.assertFalse(机器人._等待人工恢复主世界(上下文, 检测登录))
        检测登录.执行.assert_called()
        self.assertFalse(getattr(上下文, "_安全待命自动恢复时间", []))


class 欢迎回来战报遮罩测试(unittest.TestCase):
    def test_遮罩主页上的欢迎回来战报两帧确认后点确定(self):
        from 模块.检测.OCR识别器 import 安全OCR引擎

        图像 = 读取("welcome_back_dimmed_main_rc170.png")
        引擎 = 安全OCR引擎()
        上下文 = SimpleNamespace(
            获取OCR引擎=lambda: 引擎,
            op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: 图像),
            脚本延时=Mock(), 置脚本状态=Mock(),
            点击已确认安全按钮=Mock(return_value=True),
        )
        任务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
        任务.上下文 = 上下文
        self.assertEqual(任务._处理欢迎回来战报(上下文, 图像), "已关闭")
        x, y = 上下文.点击已确认安全按钮.call_args.args[:2]
        self.assertTrue(370 <= x <= 450 and 480 <= y <= 520, (x, y))


if __name__ == "__main__":
    unittest.main()
