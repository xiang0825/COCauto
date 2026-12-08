"""rc186 阶段 1 离线回归单测：
1. P0 主世界满仓刷墙关抽屉过渡帧不误判为战斗结算，且已回主页时不误调安全返回键/不置页面恢复失败；
2. P1 双指拉远视距由近景直接拉到最远视距（新帧已露双侧外围地形）时确定性确认生效，不冗余重试；
3. P2 夜世界收集圣水车二阶段切回一阶段返回“中止”时不置 _本轮未发现可收集圣水车=True。
"""
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np

from 模块.检测.页面识别器 import 页面识别结果, 页面识别器
from 任务流程.升级城墙 import 城墙升级任务
from 任务流程.基础任务框架 import 任务上下文
from 任务流程.夜世界.收集圣水车 import 收集圣水车任务


def _ocr项(x1: int, y1: int, x2: int, y2: int, 文本: str):
    return ([[x1, y1], [x2, y1], [x2, y2], [x1, y2]], 文本, 0.98)


class TestRC186BuildMenuCloseGuard(unittest.TestCase):
    """P0：建造菜单关抽屉过渡帧不误判战斗结算 & 已回主页不误调安全返回键。"""

    def _造识别器(self):
        识别器 = 页面识别器.__new__(页面识别器)
        识别器._奖励选择候选帧 = None
        识别器._奖励选择候选时间 = None
        识别器._奖励候选开始时间 = None
        识别器._建造菜单候选帧 = None
        识别器._建造菜单候选时间 = None
        识别器.奖励选择确认间隔秒 = 0.5
        识别器.奖励选择确认最大间隔秒 = 10.0
        识别器.奖励候选挂起最长秒 = 3.0
        return 识别器

    def test_建造菜单紧邻的关抽屉过渡帧不将宽松结算视觉判为战斗结算(self):
        识别器 = self._造识别器()
        帧1 = np.zeros((600, 800, 3), dtype=np.uint8)
        帧2 = np.ones((600, 800, 3), dtype=np.uint8)
        帧3 = np.full((600, 800, 3), 2, dtype=np.uint8)

        建造候选 = 页面识别结果(
            页面="建造菜单候选",
            世界=None,
            可信度=0.95,
            依据=("右侧建筑和英雄抽屉标题与列表特征", "右上角红色关闭X(775, 6, 797, 33)"),
        )
        宽松结算 = 页面识别结果(
            页面="战斗结算",
            世界=None,
            可信度=0.94,
            依据=("结果横幅+回营视觉0.94", "已排除战斗倒计时0.96"),
        )
        with patch.object(
            识别器, "_识别单帧缓存", side_effect=[建造候选, 宽松结算, 宽松结算]
        ), patch(
            "模块.检测.页面识别器._奖励候选单调时间", side_effect=[100.0, 104.6, 105.2]
        ):
            r1 = 识别器.识别(帧1, 战斗中=False)
            self.assertEqual(r1.页面, "未知")
            # 紧邻的关抽屉过渡帧：仅抑制这 1 帧宽松视觉结算，返回未知而非战斗结算
            r2 = 识别器.识别(帧2, 战斗中=False)
            self.assertEqual(r2.页面, "未知")
            self.assertTrue(any("建造菜单刚关闭过渡帧" in 项 for 项 in r2.依据))
            # 抑制仅生效 1 帧：若下一帧仍是结算页（如真实结算），照常识别为战斗结算
            r3 = 识别器.识别(帧3, 战斗中=False)
            self.assertEqual(r3.页面, "战斗结算")

    def test_真实战斗结算_模板命中或战斗中或超窗绝不抑制(self):
        帧1 = np.zeros((600, 800, 3), dtype=np.uint8)
        帧2 = np.ones((600, 800, 3), dtype=np.uint8)
        建造候选 = 页面识别结果(
            页面="建造菜单候选",
            世界=None,
            可信度=0.95,
            依据=("右侧建筑和英雄抽屉标题与列表特征", "右上角红色关闭X(775, 6, 797, 33)"),
        )
        模板结算 = 页面识别结果(
            页面="战斗结算",
            世界=None,
            可信度=0.96,
            依据=("结算按钮0.96",),
        )
        宽松结算 = 页面识别结果(
            页面="战斗结算",
            世界=None,
            可信度=0.94,
            依据=("结果横幅+回营视觉0.94", "已排除战斗倒计时0.00"),
        )

        # 1) 模板命中结算按钮：立即判战斗结算
        识别器1 = self._造识别器()
        with patch.object(识别器1, "_识别单帧缓存", side_effect=[建造候选, 模板结算]), patch(
            "模块.检测.页面识别器._奖励候选单调时间", side_effect=[100.0, 101.0]
        ):
            识别器1.识别(帧1, 战斗中=False)
            self.assertEqual(识别器1.识别(帧2, 战斗中=False).页面, "战斗结算")

        # 2) 战斗中=True：立即判战斗结算
        识别器2 = self._造识别器()
        with patch.object(识别器2, "_识别单帧缓存", side_effect=[建造候选, 宽松结算]), patch(
            "模块.检测.页面识别器._奖励候选单调时间", side_effect=[100.0, 101.0]
        ):
            识别器2.识别(帧1, 战斗中=False)
            self.assertEqual(识别器2.识别(帧2, 战斗中=True).页面, "战斗结算")

        # 3) 超过 8 秒窗口：立即判战斗结算
        识别器3 = self._造识别器()
        with patch.object(识别器3, "_识别单帧缓存", side_effect=[建造候选, 宽松结算]), patch(
            "模块.检测.页面识别器._奖励候选单调时间", side_effect=[100.0, 112.0]
        ):
            识别器3.识别(帧1, 战斗中=False)
            self.assertEqual(识别器3.识别(帧2, 战斗中=False).页面, "战斗结算")

    def test_关闭建造菜单点击被拒后若已回主世界主页不调安全返回键且不置页面恢复失败(self):
        任务 = 城墙升级任务.__new__(城墙升级任务)
        任务._建造菜单中断原因 = ""
        任务._识别建造菜单 = MagicMock(
            return_value=[
                _ocr项(610, 10, 730, 35, "建筑和英雄"),
                _ocr项(774, 10, 794, 30, "X"),
            ]
        )
        # 复现 16:11:42-16:11:44：确认面板两帧均为未知 -> 点击关闭 X 返回 False ->
        # 发安全返回键前复核：先未知，300ms 后已回到主世界主页
        页面序列 = [
            SimpleNamespace(页面="未知"),
            SimpleNamespace(页面="未知"),
            SimpleNamespace(页面="未知"),
            SimpleNamespace(页面="主世界主页"),
        ]
        ctx = SimpleNamespace(
            页面恢复失败=False,
            置脚本状态=MagicMock(),
            脚本延时=MagicMock(),
            识别点击画面=MagicMock(side_effect=页面序列),
            点击=MagicMock(return_value=False),
            安全返回键=MagicMock(return_value=False),
        )
        任务._关闭建造菜单(ctx)
        ctx.安全返回键.assert_not_called()
        self.assertFalse(ctx.页面恢复失败)

    def test_关闭建造菜单确认已回主页时直接返回不点关闭点不调安全返回键(self):
        for 主页名 in ("主世界主页", "夜世界主页"):
            with self.subTest(主页名=主页名):
                任务 = 城墙升级任务.__new__(城墙升级任务)
                任务._建造菜单中断原因 = ""
                任务._识别建造菜单 = MagicMock(
                    return_value=[
                        _ocr项(610, 10, 730, 35, "建筑和英雄"),
                        _ocr项(774, 10, 794, 30, "X"),
                    ]
                )
                ctx = SimpleNamespace(
                    页面恢复失败=False,
                    置脚本状态=MagicMock(),
                    脚本延时=MagicMock(),
                    识别点击画面=MagicMock(return_value=SimpleNamespace(页面=主页名)),
                    点击=MagicMock(return_value=True),
                    安全返回键=MagicMock(return_value=False),
                )
                任务._关闭建造菜单(ctx)
                ctx.点击.assert_not_called()
                ctx.安全返回键.assert_not_called()
                ctx.置脚本状态.assert_called_once()
                self.assertFalse(ctx.页面恢复失败)

    def test_关闭建造菜单确认未知后点关闭点被拒直接复核已回主页时不调安全返回键(self):
        任务 = 城墙升级任务.__new__(城墙升级任务)
        任务._建造菜单中断原因 = ""
        任务._识别建造菜单 = MagicMock(
            return_value=[
                _ocr项(610, 10, 730, 35, "建筑和英雄"),
                _ocr项(774, 10, 794, 30, "X"),
            ]
        )
        页面序列 = [
            SimpleNamespace(页面="未知"),
            SimpleNamespace(页面="未知"),
            SimpleNamespace(页面="主世界主页"),
        ]
        ctx = SimpleNamespace(
            页面恢复失败=False,
            置脚本状态=MagicMock(),
            脚本延时=MagicMock(),
            识别点击画面=MagicMock(side_effect=页面序列),
            点击=MagicMock(return_value=False),
            安全返回键=MagicMock(return_value=False),
        )
        任务._关闭建造菜单(ctx)
        ctx.点击.assert_called_once()
        ctx.安全返回键.assert_not_called()
        ctx.脚本延时.assert_not_called()
        self.assertFalse(ctx.页面恢复失败)

    def test_关闭建造菜单无关闭点时复核已回主页则不调安全返回键(self):
        for 主页名 in ("主世界主页", "夜世界主页"):
            with self.subTest(主页名=主页名):
                任务 = 城墙升级任务.__new__(城墙升级任务)
                任务._建造菜单中断原因 = ""
                任务._识别建造菜单 = MagicMock(
                    return_value=[
                        _ocr项(610, 10, 730, 35, "建筑和英雄"),
                    ]
                )
                任务._定位建造菜单关闭点 = MagicMock(return_value=None)
                ctx = SimpleNamespace(
                    页面恢复失败=False,
                    置脚本状态=MagicMock(),
                    脚本延时=MagicMock(),
                    识别点击画面=MagicMock(return_value=SimpleNamespace(页面=主页名)),
                    点击=MagicMock(return_value=True),
                    安全返回键=MagicMock(return_value=False),
                )
                任务._关闭建造菜单(ctx)
                ctx.点击.assert_not_called()
                ctx.安全返回键.assert_not_called()
                ctx.置脚本状态.assert_called_once()
                self.assertFalse(ctx.页面恢复失败)

    def test_关闭建造菜单无关闭点且仍在建造菜单展开时仍走安全返回键(self):
        任务 = 城墙升级任务.__new__(城墙升级任务)
        任务._建造菜单中断原因 = ""
        任务._识别建造菜单 = MagicMock(
            return_value=[
                _ocr项(610, 10, 730, 35, "建筑和英雄"),
            ]
        )
        任务._定位建造菜单关闭点 = MagicMock(return_value=None)
        ctx = SimpleNamespace(
            页面恢复失败=False,
            置脚本状态=MagicMock(),
            脚本延时=MagicMock(),
            识别点击画面=MagicMock(return_value=SimpleNamespace(页面="建造菜单展开")),
            点击=MagicMock(return_value=False),
            安全返回键=MagicMock(return_value=True),
        )
        任务._关闭建造菜单(ctx)
        ctx.安全返回键.assert_called_once_with("关闭主世界建造菜单", 已确认可关闭面板=True)

    def test_关闭建造菜单点击被拒且仍在建造菜单展开时仍走安全返回键(self):
        任务 = 城墙升级任务.__new__(城墙升级任务)
        任务._建造菜单中断原因 = ""
        任务._识别建造菜单 = MagicMock(
            return_value=[
                _ocr项(610, 10, 730, 35, "建筑和英雄"),
                _ocr项(774, 10, 794, 30, "X"),
            ]
        )
        ctx = SimpleNamespace(
            页面恢复失败=False,
            置脚本状态=MagicMock(),
            脚本延时=MagicMock(),
            识别点击画面=MagicMock(return_value=SimpleNamespace(页面="建造菜单展开")),
            点击=MagicMock(return_value=False),
            安全返回键=MagicMock(return_value=True),
        )
        任务._关闭建造菜单(ctx)
        ctx.安全返回键.assert_called_once_with("关闭主世界建造菜单", 已确认可关闭面板=True)


class TestRC186ZoomTransitionConfirmation(unittest.TestCase):
    """P1：双指拉远由近景直接拉到最远视距外围地形时无需冗余重试。"""

    def _造上下文(self, 帧序列):
        ctx = 任务上下文.__new__(任务上下文)
        ctx.设备 = SimpleNamespace(游戏内拉远视距=MagicMock(return_value=True))
        ctx.op = SimpleNamespace(获取屏幕图像cv=MagicMock(side_effect=帧序列))
        ctx.置脚本状态 = MagicMock()
        ctx.脚本延时 = MagicMock()
        ctx.识图引擎 = None
        return ctx

    def test_近景单轮拉远后新帧已达最远视距外围地形即一次确认生效(self):
        近景 = np.zeros((600, 800, 3), dtype=np.uint8)
        远景 = np.full((600, 800, 3), 20, dtype=np.uint8)
        ctx = self._造上下文([近景, 远景])

        with patch.object(
            任务上下文,
            "评估拉远视距视觉效果",
            return_value=(False, "ORB缩放比=1.001(内点=38)，多尺度最佳=0.25(得分=0.31, 原尺度=0.17)"),
        ), patch.object(
            任务上下文,
            "评估最远视距外围地形",
            side_effect=[
                (False, "外围地形占比 上=0.01 左=0.01 左下=0.02 右=0.02"),
                (True, "外围地形占比 上=0.45 左=0.32 左下=0.40 右=0.30"),
            ],
        ):
            ok = ctx.游戏内拉远视距(次数=3, 视觉验证=True, 最大重试次数=2)

        self.assertTrue(ok)
        self.assertEqual(ctx.设备.游戏内拉远视距.call_count, 1)

    def test_拉远后仍未见外围地形且非缩放生效时绝不误判成功(self):
        近景 = np.zeros((600, 800, 3), dtype=np.uint8)
        桌面 = np.full((600, 800, 3), 128, dtype=np.uint8)
        ctx = self._造上下文([近景, 桌面])

        with patch.object(
            任务上下文,
            "评估拉远视距视觉效果",
            return_value=(False, "ORB特征未命中，多尺度最佳=1.00(得分=0.10, 原尺度=0.10)"),
        ), patch.object(
            任务上下文,
            "评估最远视距外围地形",
            return_value=(False, "外围地形占比 上=0.00 左=0.00 左下=0.00 右=0.00"),
        ), patch.object(
            任务上下文,
            "评估拉远前后画面无变化",
            return_value=(False, 0.10),
        ):
            ok = ctx.游戏内拉远视距(次数=3, 视觉验证=True, 最大重试次数=0)

        self.assertFalse(ok)


class TestRC186NightCartStage2Abort(unittest.TestCase):
    """P2：收集圣水车二阶段切回一阶段返回“中止”时不置 _本轮未发现可收集圣水车=True。"""

    def _造任务(self):
        任务 = 收集圣水车任务.__new__(收集圣水车任务)
        任务.上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=MagicMock(return_value=np.zeros((600, 800, 3), dtype=np.uint8))),
            置脚本状态=MagicMock(),
        )
        任务._本轮未发现可收集圣水车 = False
        return 任务

    def test_切回一阶段返回中止时不置未发现标记(self):
        任务 = self._造任务()
        with patch(
            "任务流程.世界跳转.到主世界任务.到主世界任务._计算夜世界地形占比",
            return_value=(0.05, 0.45),
        ), patch.object(任务, "_尝试切回夜世界一阶段", return_value="中止"):
            ok = 任务._确认处于夜世界一阶段()

        self.assertFalse(ok)
        self.assertFalse(任务._本轮未发现可收集圣水车)

    def test_切回一阶段返回失败时置未发现标记(self):
        任务 = self._造任务()
        with patch(
            "任务流程.世界跳转.到主世界任务.到主世界任务._计算夜世界地形占比",
            return_value=(0.05, 0.45),
        ), patch.object(任务, "_尝试切回夜世界一阶段", return_value="失败"):
            ok = 任务._确认处于夜世界一阶段()

        self.assertFalse(ok)
        self.assertTrue(任务._本轮未发现可收集圣水车)

    def test_切回一阶段返回成功时返回True且不置未发现标记(self):
        任务 = self._造任务()
        with patch(
            "任务流程.世界跳转.到主世界任务.到主世界任务._计算夜世界地形占比",
            return_value=(0.05, 0.45),
        ), patch.object(任务, "_尝试切回夜世界一阶段", return_value="成功"):
            ok = 任务._确认处于夜世界一阶段()

        self.assertTrue(ok)
        self.assertFalse(任务._本轮未发现可收集圣水车)


if __name__ == "__main__":
    unittest.main()
