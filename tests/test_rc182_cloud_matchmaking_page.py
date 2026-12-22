"""rc182 实机：服务器匹配慢时新版云层过渡页（白色斜纹云+中央橙色网络图标，匹配中左下
另有“回营”）被宽松的“结果横幅+回营视觉”判为战斗结算 0.94 → 入口 45 秒超时转待命，
待命再把“回营”当结算回营点掉（S182_strat 3 次、S182_retreat 卡 15 分钟后停机）。"""
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np

from 任务流程.主世界打鱼.打开进攻页面 import 打开进攻页面任务
from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 页面识别器

夹具 = Path(__file__).parent / "fixtures"
根 = Path(__file__).resolve().parents[1]


def _图(名):
    图 = cv2.imread(str(夹具 / 名))
    assert 图 is not None, 名
    return 图


class 云层过渡页识别测试(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.识别器 = 页面识别器(模板匹配引擎(图片库路径=根 / "img"))

    def test_匹配云层与回营加载云层识别为搜索对手中而非战斗结算(self):
        for 名 in (
            "cloud_search_with_home_button_rc182.jpg",
            "cloud_loading_dim_icon_rc182.jpg",
            # 网络图标弧线闪烁到几乎无橙色的一帧（实机连拍 16 帧中 6 帧如此）
            "cloud_search_icon_blank_rc182.jpg",
            # “搜索对手…”动画灰卡淡出、只剩放大镜的一帧（30 帧连拍中央非白最低 0.045）
            "cloud_search_magnifier_only_rc182.jpg",
        ):
            图 = _图(名)
            self.assertGreaterEqual(self.识别器._云层过渡页分数(图), 0.90, 名)
            结果 = self.识别器.识别(图)
            self.assertEqual(结果.页面, "搜索对手中", (名, 结果.依据))

    def test_主页与战斗画面不触发云层判据(self):
        for 名 in (
            "home_max_zoom_rc182.png",
            "home_zoomed_in_rc182.png",
            "night_battle_prep_countdown_rc182.jpg",
            "night_wall_selected_base_rc182.png",
        ):
            self.assertEqual(self.识别器._云层过渡页分数(_图(名)), 0.0, 名)

    def test_纯白面板没有中央网络图标不算云层(self):
        白 = np.full((600, 800, 3), 245, dtype=np.uint8)
        self.assertEqual(页面识别器._云层过渡页分数(白), 0.0)


class 入口匹配等待测试(unittest.TestCase):
    def _运行(self, 云层帧数, 之后出现下一个=True):
        任务 = 打开进攻页面任务.__new__(打开进攻页面任务)
        时钟 = [1000.0]
        计数 = [0]
        画面 = np.zeros((600, 800, 3), dtype=np.uint8)

        def 截图(*_a, **_k):
            时钟[0] += 5.0
            计数[0] += 1
            return 画面

        def 走时():
            时钟[0] += 0.05
            return 时钟[0]

        def 既有页面(*_a, **_k):
            return "搜索对手中" if 计数[0] <= 云层帧数 else None

        def 下一个(*_a, **_k):
            return 之后出现下一个 and 计数[0] > 云层帧数

        上下文 = SimpleNamespace(
            停止事件=threading.Event(),
            页面恢复失败=False,
            op=SimpleNamespace(获取屏幕图像cv=Mock(side_effect=截图)),
            识别点击画面=Mock(return_value=SimpleNamespace(页面="未知", 世界=None, 可信度=0.0)),
            点击=Mock(return_value=True),
            点击已确认安全按钮=Mock(return_value=True),
            脚本延时=Mock(),
            置脚本状态=Mock(),
            保活心跳=Mock(return_value=True),
        )
        任务.上下文 = 上下文
        任务.模板识别 = Mock()
        任务._是否出现下一个 = Mock(side_effect=下一个)
        任务._识别已存在的战斗页面 = Mock(side_effect=既有页面)
        with patch("任务流程.主世界打鱼.打开进攻页面.time.monotonic", side_effect=走时):
            结果 = 任务._等待并点击攻击按钮(上下文, 主世界入口已点击=True)
        日志 = [str(c.args[0]) for c in 上下文.置脚本状态.call_args_list]
        return 结果, 上下文, 日志, 时钟[0] - 1000.0

    def test_匹配超过45秒仍在云层时延长等待并在搜索页出现后进入(self):
        结果, 上下文, 日志, 用时 = self._运行(云层帧数=18)  # 约 90 秒云层
        self.assertTrue(结果, 日志)
        self.assertGreater(用时, 45.0)
        self.assertTrue(any("匹配等待页" in m for m in 日志))
        # rc340：每轮都续心跳，不会等 60 秒就被监控当成死机停掉（12/22 14:52 实机）。
        self.assertGreaterEqual(上下文.保活心跳.call_count, 18)
        self.assertTrue(any(
            "主循环采样 20 次（云层 18 次）" in m
            and "取图" in m and "按钮识别" in m and "页面识别" in m
            for m in 日志
        ))
        上下文.点击.assert_not_called()
        上下文.点击已确认安全按钮.assert_not_called()

    def test_云层一直不散时总等待有上限且不点击(self):
        结果, 上下文, 日志, 用时 = self._运行(云层帧数=10_000, 之后出现下一个=False)
        self.assertFalse(结果)
        self.assertLess(用时, 打开进攻页面任务.匹配等待最长秒 + 30.0)
        上下文.点击.assert_not_called()
        上下文.点击已确认安全按钮.assert_not_called()


if __name__ == "__main__":
    unittest.main()


class 下一个按钮匹配等待测试(unittest.TestCase):
    """点“下一个”后服务器匹配慢：等待下一个按钮不能 30 秒就判失败转待命。"""

    def _运行(self, 云层帧数, 之后出现按钮=True):
        from 任务流程.主世界打鱼 import 搜索敌人 as 模块
        任务 = 模块.搜索目标敌人任务.__new__(模块.搜索目标敌人任务)
        任务.模板识别 = Mock()
        云层 = _图("cloud_search_magnifier_only_rc182.jpg")
        黑 = np.zeros((600, 800, 3), dtype=np.uint8)
        时钟 = [1000.0]
        计数 = [0]

        def 截图(*_a, **_k):
            计数[0] += 1
            return 云层 if 计数[0] <= 云层帧数 else 黑

        def 延时(毫秒):
            时钟[0] += 毫秒 / 1000.0 + 1.0

        def 查找(*_a, **_k):
            if 之后出现按钮 and 计数[0] > 云层帧数:
                return True, None, "模板下一个.bmp", 0.9
            return False, None, "", 0.0

        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(side_effect=截图)),
            置脚本状态=Mock(),
            脚本延时=Mock(side_effect=延时),
            点击=Mock(),
        )
        with patch.object(模块.time, "time", side_effect=lambda: 时钟[0]), \
                patch.object(模块.搜索页面识别器, "查找下一个按钮", side_effect=查找), \
                patch.object(模块.搜索页面识别器, "按钮证据可信", return_value=True):
            结果 = 任务.等待下一个按钮出现(上下文)
        return 结果, 上下文, 时钟[0] - 1000.0

    def test_匹配页超过30秒时延长等待并在按钮出现后确认(self):
        结果, 上下文, 用时 = self._运行(云层帧数=50)  # 约 75 秒云层
        self.assertTrue(结果)
        self.assertGreater(用时, 30.0)
        上下文.点击.assert_not_called()

    def test_一直在匹配页时总等待有上限(self):
        from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务
        结果, _, 用时 = self._运行(云层帧数=10_000, 之后出现按钮=False)
        self.assertFalse(结果)
        self.assertLess(用时, 搜索目标敌人任务.匹配等待最长秒 + 30.0)

    def test_非匹配页仍按30秒超时(self):
        结果, _, 用时 = self._运行(云层帧数=0, 之后出现按钮=False)
        self.assertFalse(结果)
        self.assertLess(用时, 35.0)
