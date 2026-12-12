"""2026-12-13 01:51 实机：刷墙后点空地误开商人“每周精选”，程序不认识，停了 13 分钟。"""
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np

import test_manual_recovery_wait as _待命
from 任务流程.基础任务框架 import 任务上下文
from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 页面识别器

图目录 = Path(__file__).parent / "fixtures"
商人文字 = ["每周精选", "2天13小时55分钟", "璀璨矿石", "反击卡组", "星辉矿石", "宝石", "突袭奖章", "免费", "英雄之书"]


def _上下文(画面们):
    """真实页面识别 + 假屏幕：点到 X 就换成下一张。"""
    c = 任务上下文.__new__(任务上下文)
    状态 = {"画面": 画面们[0]}
    识别器 = 页面识别器(模板匹配引擎(图片库路径="img"))
    c._战斗中 = c.页面恢复失败 = False
    c.停止事件 = threading.Event()
    c.op = SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: 状态["画面"])
    c.获取OCR引擎 = lambda: (lambda _图: ([[None, 文, 0.99] for 文 in 商人文字], 0))
    c._获取点击页面识别器 = lambda: 识别器
    c.置脚本状态, c.脚本延时 = Mock(), Mock()

    def 点击(_x, _y, 延时=0):
        状态["画面"] = 画面们[1]
        return True

    c.点击已确认安全按钮 = Mock(side_effect=点击)
    return c


class 误开窗口测试(unittest.TestCase):
    def setUp(self):
        self.商人 = cv2.imread(str(图目录 / "trader_window_rc203.jpg"))
        self.主页 = cv2.resize(cv2.imread(str(图目录 / "home_max_zoom_rc182.png")), (800, 600))

    def test_商人页只点红X并回到主页(self):
        c = _上下文([self.商人, self.主页])
        self.assertTrue(c.关闭误开的窗口("测试"))
        c.点击已确认安全按钮.assert_called_once()
        x, y = c.点击已确认安全按钮.call_args.args
        self.assertTrue(abs(x - 693) <= 4 and abs(y - 64) <= 4)
        self.assertFalse(c.页面恢复失败)

    def test_普通点击护栏不放宽(self):
        c = _上下文([self.商人, self.主页])
        self.assertFalse(c.关闭升级详情弹窗())
        c.点击已确认安全按钮.assert_not_called()

    def test_主页和战斗中都不点(self):
        c = _上下文([self.主页, self.主页])
        self.assertFalse(c.关闭误开的窗口())
        c = _上下文([self.商人, self.主页])
        c._战斗中 = True
        self.assertFalse(c.关闭误开的窗口())
        c.点击已确认安全按钮.assert_not_called()

    def test_第二张画面窗口没了就不点(self):
        c = _上下文([self.商人, self.主页])
        帧 = iter([self.商人, np.zeros((600, 800, 3), np.uint8)])
        c.op = SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: next(帧))
        self.assertFalse(c.关闭误开的窗口())
        c.点击已确认安全按钮.assert_not_called()

    def test_安全待命会关窗口再自动恢复(self):
        工具 = _待命.人工安全恢复等待测试("test_要求连续三帧跨至少五秒主世界确认且不处理中间未知页")
        self.addCleanup(工具.doCleanups)
        机器人 = 工具._创建机器人()
        工具._启用虚拟待命时钟(机器人)
        窗口开着 = [True]

        def 关闭(_说明):
            窗口开着[0] = False
            return True

        上下文 = SimpleNamespace(
            识别点击画面=Mock(side_effect=lambda **_k: 工具._页面("升级详情弹窗", None, 0.96)
                        if 窗口开着[0] else 工具._页面("主世界主页", "主世界", 0.86)),
            关闭误开的窗口=Mock(side_effect=关闭), 置脚本状态=Mock(), 脚本延时=Mock(),
        )
        self.assertTrue(机器人._等待人工恢复主世界(上下文, Mock()))
        上下文.关闭误开的窗口.assert_called_once_with("安全待命")


if __name__ == "__main__":
    unittest.main()
