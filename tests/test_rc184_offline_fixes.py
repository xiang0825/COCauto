"""rc184 离线根因修复与回归单测（覆盖全部 7 大项，全程离线不碰模拟器/ADB）。"""
from __future__ import annotations

import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np

from 任务流程.升级城墙 import 城墙升级任务
from 任务流程.基础任务框架 import 任务上下文
from 任务流程.夜世界.升级夜世界城墙 import 升级夜世界城墙任务
from 任务流程.夜世界.夜世界打鱼.打开进攻页面任务 import 打开进攻页面
from 任务流程.夜世界.收集圣水车 import 收集圣水车任务
from 任务流程.建造菜单公共 import _点外围地形取消选中, 选墙后复位视距并取消选中
from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务
from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 页面识别器
from 模块.画面几何 import 点在主页HUD内

证据根 = Path("/Users/xiang/Library/Application Support/COCauto")


def _合成夜世界结算页图像() -> np.ndarray:
    图 = np.full((600, 800, 3), (38, 34, 30), dtype=np.uint8)
    # 底部居中绿色「回营」按钮
    图[475:535, 315:485] = (45, 195, 70)
    return 图


def _合成夜世界VS过场图像() -> np.ndarray:
    图 = np.zeros((600, 800, 3), dtype=np.uint8)
    # 左侧鲜蓝渐变（BGR）
    图[:, :400] = (220, 120, 20)
    # 右侧鲜红渐变（BGR）
    图[:, 400:] = (25, 30, 220)
    return 图


def _合成带干扰的顶部倒计时图像() -> np.ndarray:
    图 = np.full((600, 800, 3), (40, 45, 50), dtype=np.uint8)
    左 = int(800 * 0.32)
    # 两个大号白色数字 '3' 和 '4'（y=37..59）
    图[37:59, 左 + 123:左 + 135] = (245, 245, 245)
    图[38:59, 左 + 138:左 + 152] = (245, 245, 245)
    # 中间 x=132、下方 y=62 处插入一个无关亮色建筑块，复现旧版 zip 相邻比较失效
    图[62:96, 左 + 132:左 + 160] = (240, 240, 240)
    return 图


def _叠加夜世界兵卡栏(图: np.ndarray) -> np.ndarray:
    输出 = 图.copy()
    # HSV 紫色 (H≈142, S≈190, V≈210) -> BGR≈(210, 50, 180)
    输出[489:503, 120:500] = (210, 50, 180)
    return 输出


def _叠加红色放弃按钮(图: np.ndarray) -> np.ndarray:
    输出 = 图.copy()
    # 左下红色放弃按钮区域（参考页面识别器 _红色放弃按钮分数）
    输出[404:436, 20:98] = (25, 30, 220)
    return 输出


def _带空地的城墙选中页() -> np.ndarray:
    # 使用有地图细节的选墙画面，整帧纯色不构成可点击的地图证据。
    return cv2.imread(str(Path(__file__).parent / "fixtures" / "wall_selected_panel.png"))


class 项目1_登录结算页排除中央教程测试(unittest.TestCase):
    def _建上下文(self, ocr结果, 页面名="未知"):
        ctx = 任务上下文.__new__(任务上下文)
        ctx._战斗中 = False
        ctx._中央提示按钮OCR时间 = 0.0
        ctx.置脚本状态 = Mock()
        ctx.获取OCR引擎 = Mock(return_value=Mock(return_value=(ocr结果, None)))
        ctx._获取点击页面识别器 = Mock(
            return_value=SimpleNamespace(
                识别=Mock(return_value=SimpleNamespace(页面=页面名, 世界=None, 可信度=0.92))
            )
        )
        return ctx

    def test_页面识别为战斗结算时直接排除(self):
        图 = _合成夜世界结算页图像()
        ocr = [([[480, 230], [540, 230], [540, 265], [480, 265]], "奖励：", 0.99)]
        ctx = self._建上下文(ocr, 页面名="战斗结算")
        self.assertIsNone(ctx._识别中央游戏提示(图))

    def test_页面未知但OCR含结算特征与奖励时不命中教程气泡(self):
        图 = _合成夜世界结算页图像()
        ocr = [
            ([[260, 235], [340, 235], [340, 265], [260, 265]], "损耗的部队：", 0.98),
            ([[480, 235], [535, 235], [535, 265], [480, 265]], "奖励：", 0.99),
            ([[365, 490], [435, 490], [435, 520], [365, 520]], "回营", 0.99),
        ]
        ctx = self._建上下文(ocr, 页面名="未知")
        self.assertIsNone(ctx._识别中央游戏提示(图))

    def test_真实中央教程继续按钮仍正常命中(self):
        图 = _合成夜世界结算页图像()
        ocr = [
            ([[260, 180], [520, 180], [520, 220], [260, 220]], "首领，欢迎来到村庄", 0.99),
            ([[260, 340], [340, 340], [340, 375], [260, 375]], "继续", 0.99),
        ]
        ctx = self._建上下文(ocr, 页面名="主世界主页")
        命中 = ctx._识别中央游戏提示(图)
        self.assertIsNotNone(命中)
        self.assertEqual(命中["文本"], "继续")

    def test_真实结算页截图不再命中中央教程(self):
        样本 = 证据根 / "异常现场/20261206_162338_375_异常退出/前序_01_162320.jpg"
        if not 样本.exists():
            self.skipTest("本地无实机结算页截图")
        图 = cv2.imread(str(样本))
        rec = 页面识别器(模板匹配引擎())
        ctx = 任务上下文.__new__(任务上下文)
        ctx._战斗中 = False
        ctx._获取点击页面识别器 = Mock(return_value=rec)
        ctx.获取OCR引擎 = Mock(side_effect=AssertionError("结算页应先由页面识别拦截"))
        self.assertIsNone(ctx._识别中央游戏提示(图))


class 项目2_夜世界VS过场与战斗误判修复测试(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.识别器 = 页面识别器(模板匹配引擎())

    def test_合成VS过场识别为战斗过渡而非星级奖励(self):
        图 = _合成夜世界VS过场图像()
        结果 = self.识别器.识别(图, 战斗中=False)
        self.assertEqual(结果.页面, "战斗过渡")
        self.assertEqual(结果.世界, "夜世界")
        self.assertGreaterEqual(结果.可信度, 0.90)

    def test_带干扰建筑块的顶部倒计时仍可识别(self):
        图 = _合成带干扰的顶部倒计时图像()
        self.assertGreaterEqual(self.识别器._战斗倒计时分数(图), 0.90)
        结果 = self.识别器.识别(图, 战斗中=True)
        self.assertEqual(结果.页面, "战斗中")

    def test_强战斗证据排除选择卡片弹窗与升级详情弹窗误判(self):
        # 情况 A：准备阶段无红放弃按钮，但倒计时 + 夜世界兵卡栏同时成立 -> 不判选择卡片弹窗
        图_准备 = _叠加夜世界兵卡栏(_合成带干扰的顶部倒计时图像())
        with patch.object(self.识别器, "_选择卡片弹窗分数", return_value=0.97):
            结果 = self.识别器.识别(图_准备, 战斗中=True)
        self.assertEqual(结果.页面, "战斗中")

        # 情况 B：战斗中倒计时抖动为 0，但红色放弃按钮 + 夜世界兵卡栏同时成立 -> 不判升级详情弹窗
        图_战斗 = _叠加红色放弃按钮(_叠加夜世界兵卡栏(np.full((600, 800, 3), 30, dtype=np.uint8)))
        with patch.object(self.识别器, "_升级详情弹窗分数", return_value=0.96):
            结果2 = self.识别器.识别(图_战斗, 战斗中=True)
        self.assertEqual(结果2.页面, "战斗中")

        # 情况 C：真实弹窗（无强战斗 HUD）仍严格识别拦截
        图_弹窗1 = np.full((600, 800, 3), 30, dtype=np.uint8)
        图_弹窗2 = np.full((600, 800, 3), 31, dtype=np.uint8)
        with patch.object(self.识别器, "_升级详情弹窗分数", return_value=0.96):
            self.assertEqual(self.识别器.识别(图_弹窗1, 战斗中=False).页面, "升级详情弹窗")
        with patch.object(self.识别器, "_选择卡片弹窗分数", return_value=0.97):
            self.assertEqual(self.识别器.识别(图_弹窗2, 战斗中=False).页面, "选择卡片弹窗")

    def test_打开进攻页面点立即寻找后已进VS过渡视为成功(self):
        ctx = SimpleNamespace(
            点击=Mock(side_effect=[True, False]),
            脚本延时=Mock(),
            置脚本状态=Mock(),
            停止事件=threading.Event(),
            页面恢复失败=False,
            识别点击画面=Mock(
                side_effect=[
                    SimpleNamespace(页面="夜世界主页"),
                    SimpleNamespace(页面="战斗过渡"),
                ]
            ),
        )
        任务 = 打开进攻页面.__new__(打开进攻页面)
        任务.上下文 = ctx
        任务.是否出现开始进攻 = Mock(return_value=True)
        任务.是否出现进攻需要等待 = Mock(return_value=False)
        任务._查找立即寻找按钮中心 = Mock(return_value=(592, 396))
        self.assertTrue(任务.执行())

    def test_真实待命现场截图回归验证(self):
        样本表 = [
            ("数据集/待命现场/night_打开进攻页面_20261207_200035_775.jpg", False, "战斗过渡"),
            ("数据集/待命现场/night_下兵_20261207_203953_485.jpg", True, "战斗中"),
            ("数据集/待命现场/night_下兵_20261207_184623_201.jpg", True, "战斗中"),
            ("数据集/待命现场/night_下兵_20261207_193758_660.jpg", True, "战斗中"),
            ("数据集/待命现场/night_下兵_20261206_053638_806.jpg", True, "战斗中"),
            ("数据集/待命现场/night_下兵_20261206_095903_956.jpg", True, "战斗中"),
        ]
        任意存在 = False
        for 相对, 战斗中, 期望页面 in 样本表:
            路径 = 证据根 / 相对
            if not 路径.exists():
                continue
            任意存在 = True
            图 = cv2.imread(str(路径))
            with self.subTest(样本=路径.name):
                self.assertEqual(self.识别器.识别(图, 战斗中=战斗中).页面, 期望页面)
        if not 任意存在:
            self.skipTest("本地无实机待命现场截图")


class 项目3_零食提示弹窗与星级奖励区分测试(unittest.TestCase):
    def test_战斗星级奖励弹窗不被误判为零食提示(self):
        图 = np.zeros((600, 800, 3), dtype=np.uint8)
        ocr = [
            ([[260, 120], [540, 120], [540, 160], [260, 160]], "战斗星级奖励", 0.99),
            ([[260, 180], [540, 180], [540, 210], [260, 210]], "胜利之星奖励", 0.98),
            ([[730, 520], [790, 520], [790, 560], [730, 560]], "商店", 0.99),
        ]
        解析 = 任务上下文._解析零食提示弹窗OCR(图, ocr)
        self.assertFalse(解析["命中"])

    def test_真实零食弹窗命中硬危险词仍严格拦截(self):
        图 = np.zeros((600, 800, 3), dtype=np.uint8)
        ocr = [
            ([[260, 140], [540, 140], [540, 180], [260, 180]], "魔法零食包", 0.99),
            ([[660, 110], [700, 110], [700, 145], [660, 145]], "×", 0.99),
            ([[350, 420], [450, 420], [450, 460], [350, 460]], "商店", 0.99),
        ]
        解析 = 任务上下文._解析零食提示弹窗OCR(图, ocr)
        self.assertTrue(解析["命中"])
        self.assertFalse(解析["可安全关闭"])
        self.assertIn("商店", 解析["原因"])

    def test_清理零食提示弹窗遇到已识别战斗星级奖励直接跳过(self):
        ctx = 任务上下文.__new__(任务上下文)
        ctx._正在清理零食提示弹窗 = False
        ctx._零食提示弹窗安全关闭次数 = 0
        ctx.置脚本状态 = Mock()
        ctx._获取点击页面识别器 = Mock(
            return_value=SimpleNamespace(
                识别=Mock(return_value=SimpleNamespace(页面="战斗星级奖励"))
            )
        )
        ctx.获取OCR引擎 = Mock(side_effect=AssertionError("星级奖励应直接跳过零食 OCR"))
        self.assertFalse(ctx.清理零食提示弹窗(np.zeros((600, 800, 3), dtype=np.uint8)))
        ctx.置脚本状态.assert_not_called()


class 项目4_夜世界圣水车HUD禁区避让拖动测试(unittest.TestCase):
    def test_船锚靠左导致候选全落入HUD时右移地图重试且不缩小HUD(self):
        # 确认 (12, 207) 与 (31, 231) 仍在 HUD 禁区内（红线：绝不缩小禁区）
        self.assertTrue(点在主页HUD内(12, 207))
        self.assertTrue(点在主页HUD内(31, 231))

        ctx = SimpleNamespace(
            停止事件=threading.Event(),
            置脚本状态=Mock(),
            保活心跳=Mock(),
            脚本延时=Mock(),
            点击=Mock(return_value=True),
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), dtype=np.uint8))),
        )
        任务 = 收集圣水车任务.__new__(收集圣水车任务)
        任务.上下文 = ctx
        任务._夜世界仍在前台 = Mock(return_value=True)
        任务._查找圣水车模板 = Mock(return_value=(False, (0, 0), 0.0))
        # 第 1 轮船锚靠左 (135, 173) -> 偏移全部落入左 HUD；拖动后第 2 轮船锚移到 (380, 173) -> 命中安全区
        任务._查找海岸船锚点 = Mock(
            side_effect=[
                (True, (135, 173), 0.82),
                (True, (380, 173), 0.85),
            ]
        )
        任务.是否在危险区域内 = Mock(return_value=False)
        任务._边缘拖动 = Mock(return_value=True)
        任务.尝试收集圣水 = Mock(return_value=True)

        self.assertTrue(任务.执行())
        # 第 1 轮因 HUD 全部跳过，触发了一次向右避让拖动
        任务._边缘拖动.assert_called_once()
        避让路径 = 任务._边缘拖动.call_args[0][0]
        self.assertGreater(避让路径.终点[0], 避让路径.起点[0])
        # 第 2 轮在安全区成功点击（x > 200）
        ctx.点击.assert_called_once()
        self.assertGreater(ctx.点击.call_args[0][0], 200)


class 项目5_夜世界刷墙与活动弹窗关闭修复测试(unittest.TestCase):
    def test_夜世界刷墙确认后第2次延时复核确认资源变化(self):
        ctx = SimpleNamespace(
            停止事件=threading.Event(),
            置脚本状态=Mock(),
            保活心跳=Mock(),
            脚本延时=Mock(),
            点击=Mock(return_value=True),
            _城墙升级确认中=False,
            _城墙升级确认放行日志=False,
        )
        任务 = 升级夜世界城墙任务.__new__(升级夜世界城墙任务)
        任务.上下文 = ctx
        任务.安全中止 = False
        任务.无可用建筑大师 = False
        任务._获取建造菜单最新画面 = Mock(return_value=np.zeros((600, 800, 3), dtype=np.uint8))
        确认页OCR = [
            ([[260, 180], [540, 180], [540, 210], [260, 210]], "将城墙升至第5级", 0.99),
            ([[460, 480], [560, 480], [560, 520], [460, 520]], "升级", 0.99),
            ([[440, 410], [560, 410], [560, 445], [440, 445]], "150000金币", 0.99),
        ]
        # 确认后立即 OCR、第 1 次延时 OCR 均未变，第 2 次延时 OCR 墙级升至 5 级
        任务.执行OCR识别 = Mock(
            side_effect=[
                确认页OCR,
                [([[300, 400], [420, 400], [420, 430], [300, 430]], "城墙4级", 0.99)],
                [([[300, 400], [420, 400], [420, 430], [300, 430]], "城墙4级", 0.99)],
                [([[300, 400], [420, 400], [420, 430], [300, 430]], "城墙5级", 0.99)],
            ]
        )
        任务._读取最新夜世界资源 = Mock(return_value={"金币": 2000000, "圣水": 2000000})

        with patch("任务流程.夜世界.升级夜世界城墙.更新夜世界资源状态任务") as 刷新类:
            刷新类.return_value.执行.return_value = True
            self.assertTrue(
                任务._处理二次确认弹窗(升级前等级=4, 升级前资源={"金币": 2000000, "圣水": 2000000}, 优先货币="金币")
            )

    def test_镜头位于右上角外围时允许在安全外围窗口取消选中(self):
        self.assertEqual(
            任务上下文.镜头位于地图角落外围窗口("上=0.92 左=0.10 左下=0.08 右=0.90"),
            ("上", "右"),
        )
        self.assertEqual(
            任务上下文.镜头位于地图角落外围窗口("上=0.20 左=0.10 左下=0.08 右=0.91"),
            ("右",),
        )
        ctx = SimpleNamespace(
            点击=Mock(return_value=True),
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), dtype=np.uint8))),
        )
        with patch.object(
            任务上下文, "评估最远视距外围地形", return_value=(False, "上=0.92 左=0.10 左下=0.08 右=0.91")
        ), patch.object(
            任务上下文, "查找外围地形空白点", return_value=(660, 120)
        ) as 找点:
            self.assertTrue(_点外围地形取消选中(ctx, "夜世界刷墙", Mock(), 仅角落=True))
        找点.assert_called_once()
        self.assertEqual(找点.call_args.kwargs.get("窗口"), ("上", "右"))
        ctx.点击.assert_called_once_with(660, 120, 延时=300, 是否精确点击=True)

    def test_活动弹窗断线重连后同点节流且过渡页标记未复现(self):
        ctx = 任务上下文.__new__(任务上下文)
        ctx._战斗中 = False
        ctx.置脚本状态 = Mock()
        ctx.脚本延时 = Mock()
        ctx.页面恢复失败 = False
        ctx.点击已确认安全按钮 = Mock(return_value=True)
        ctx._当前画面是英雄升级详情 = Mock(return_value=False)
        ctx.获取OCR引擎 = Mock(return_value=Mock(return_value=([], None)))
        ctx.op = SimpleNamespace(
            获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), dtype=np.uint8)),
            清理截图缓存=Mock(),
        )
        # 情况 1：页面已切到夜世界主页、OCR 非活动 -> 标记 _活动关闭点未复现=True
        ctx._获取点击页面识别器 = Mock(
            return_value=SimpleNamespace(
                识别=Mock(return_value=SimpleNamespace(页面="夜世界主页", 世界="夜世界"))
            )
        )
        self.assertFalse(ctx.清理主世界活动弹窗(np.zeros((600, 800, 3), dtype=np.uint8)))
        self.assertTrue(ctx._活动关闭点未复现)

        # 情况 2：同一关闭点 20 秒内已点 3 次，第 4 次拒绝连点并标记未复现
        ctx._获取点击页面识别器 = Mock(
            return_value=SimpleNamespace(
                识别=Mock(return_value=SimpleNamespace(页面="主世界主页", 世界="主世界"))
            )
        )
        with patch.object(任务上下文, "_检测主世界活动弹窗关闭点", staticmethod(lambda _图: (708, 108))), patch.object(
            ctx, "_活动关闭点新帧复核", return_value=True
        ):
            for _ in range(3):
                self.assertTrue(ctx.清理主世界活动弹窗(np.zeros((600, 800, 3), dtype=np.uint8)))
            self.assertFalse(ctx.清理主世界活动弹窗(np.zeros((600, 800, 3), dtype=np.uint8)))
            self.assertTrue(ctx._活动关闭点未复现)
        self.assertEqual(ctx.点击已确认安全按钮.call_count, 3)


class 项目6a_主世界批量刷墙第2块前轻量收起选中栏测试(unittest.TestCase):
    def test_第1块升级后轻量点击纯草地收起选中栏且保留延迟视距复位(self):
        ctx = SimpleNamespace(
            置脚本状态=Mock(),
            脚本延时=Mock(),
            点击=Mock(return_value=True),
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=_带空地的城墙选中页())),
            _最近资源识别成功=True,
            _城墙选中未取消=True,
        )
        任务 = 城墙升级任务.__new__(城墙升级任务)
        任务.上下文 = ctx
        任务._批内延迟复位视距 = True
        任务._待复位视距 = False
        任务.进入城墙界面 = Mock(return_value=True)
        任务._检查主世界建筑工人空闲 = Mock(return_value=True)
        任务.获取当前墙体资源 = Mock(return_value=(5000000, 5000000))
        任务.通过建造菜单选中城墙 = Mock(return_value=True)
        任务._升级已选中城墙 = Mock(return_value=True)
        任务._建造菜单选墙后复位视距 = Mock(return_value=True)

        with patch("任务流程.升级城墙.更新家乡资源状态任务") as 资源任务:
            资源任务.return_value.执行.return_value = True
            self.assertTrue(任务.刷一次墙())

        # 第 1 块后点击纯草地收起选中栏，未调用耗时的完整拉远，且标记待批末复位
        ctx.点击.assert_called_once()
        x, y = ctx.点击.call_args.args[:2]
        b, g, r = ctx.op.获取屏幕图像cv.return_value[y, x]
        self.assertGreater(g, max(b, r))
        任务._建造菜单选墙后复位视距.assert_not_called()
        self.assertFalse(ctx._城墙选中未取消)
        self.assertTrue(任务._待复位视距)


class 项目6b_夜世界开局与缩放卡触控受控重置测试(unittest.TestCase):
    def test_尝试触控重置后复核夜世界主页并重试拉远(self):
        ctx = 任务上下文.__new__(任务上下文)
        ctx.停止事件 = threading.Event()
        ctx.置脚本状态 = Mock()
        ctx.脚本延时 = Mock()
        ctx.主页视距触控重置等待主页秒 = 5.0
        ctx.受控重置游戏触控状态 = Mock(return_value=(True, "已切后台并拉回前台"))
        ctx.识别点击画面 = Mock(
            return_value=SimpleNamespace(页面="夜世界主页", 世界="夜世界", 可信度=0.92)
        )
        ctx.游戏内拉远视距 = Mock(return_value=True)

        self.assertTrue(ctx.尝试触控重置后复核主页拉远("登录拉远视距", 期望世界="夜世界", 拉远次数=5))
        ctx.受控重置游戏触控状态.assert_called_once_with("登录拉远视距")
        ctx.游戏内拉远视距.assert_called_once_with(次数=5)

    def test_登录拉远失败时走统一触控重置恢复(self):
        任务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
        任务.上下文 = SimpleNamespace(
            置脚本状态=Mock(),
            游戏内拉远视距=Mock(return_value=False),
            尝试触控重置后复核主页拉远=Mock(return_value=True),
        )
        任务._两帧确认已在最远视距 = Mock(return_value=(False, "未达最远"))
        识图 = SimpleNamespace(执行匹配=Mock(return_value=(False, (0, 0), 0.0)))
        self.assertTrue(任务._执行主页视距步骤(np.zeros((600, 800, 3), dtype=np.uint8), 识图))
        任务.上下文.尝试触控重置后复核主页拉远.assert_called_once_with("登录拉远视距", 拉远次数=5)

    def test_夜世界刷墙视距复位失败时走统一触控重置恢复(self):
        ctx = SimpleNamespace(
            置脚本状态=Mock(),
            停止事件=threading.Event(),
            识别点击画面=Mock(return_value=SimpleNamespace(页面="夜世界主页", 世界="夜世界", 可信度=0.90)),
            游戏内拉远视距=Mock(return_value=False),
            尝试触控重置后复核主页拉远=Mock(return_value=True),
            点击=Mock(return_value=True),
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), dtype=np.uint8))),
        )
        with patch("任务流程.建造菜单公共._点外围地形取消选中", return_value=True):
            self.assertTrue(选墙后复位视距并取消选中(ctx, "夜世界刷墙"))
        ctx.尝试触控重置后复核主页拉远.assert_called_once_with(
            "夜世界刷墙视距复位", 期望世界="夜世界", 拉远次数=5
        )

        ctx2 = SimpleNamespace(
            置脚本状态=Mock(),
            停止事件=threading.Event(),
            识别点击画面=Mock(return_value=SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.90)),
            游戏内拉远视距=Mock(return_value=False),
            尝试触控重置后复核主页拉远=Mock(return_value=True),
            点击=Mock(return_value=True),
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), dtype=np.uint8))),
        )
        with patch("任务流程.建造菜单公共._点外围地形取消选中", return_value=True):
            self.assertTrue(选墙后复位视距并取消选中(ctx2, "主世界刷墙"))
        ctx2.尝试触控重置后复核主页拉远.assert_called_once_with(
            "主世界刷墙视距复位", 期望世界="主世界", 拉远次数=5
        )


if __name__ == "__main__":
    unittest.main()
