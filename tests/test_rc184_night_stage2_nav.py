"""rc184 夜世界二阶段（奥仔前哨/山洞区域）安全切回一阶段及回主世界导航单测（纯离线）。"""
from __future__ import annotations

import importlib
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np

from 任务流程.世界跳转.到主世界任务 import 到主世界任务
from 任务流程.基础任务框架 import 任务上下文

回放目录 = Path(__file__).resolve().parent / "回放样本"


def _合成夜世界二阶段画面() -> np.ndarray:
    """合成山洞灰蓝岩地貌（HSV: H≈110, S≈80, V≈105 -> BGR≈(105, 84, 72)）。"""
    图 = np.full((600, 800, 3), (105, 84, 72), dtype=np.uint8)
    return 图


def _合成夜世界一阶段画面() -> np.ndarray:
    """合成夜世界一阶段绿草地貌（HSV: H≈72, S≈110, V≈120 -> BGR≈(92, 120, 68)）。"""
    图 = np.full((600, 800, 3), (92, 120, 68), dtype=np.uint8)
    return 图


def _画红白飞艇(中心x: int, 中心y: int, 底图: np.ndarray) -> np.ndarray:
    画面 = 底图.copy()
    画面[max(0, 中心y - 60):中心y + 60, max(0, 中心x - 60):中心x + 60] = (140, 60, 20)
    for 偏移 in range(-20, 20, 8):
        x = 中心x + 偏移
        画面[max(0, 中心y - 20):中心y + 20, max(0, x):x + 4] = (30, 30, 220)
        画面[max(0, 中心y - 20):中心y + 20, max(0, x + 4):x + 8] = (240, 240, 240)
    return 画面


def _构造到主世界任务(上下文) -> 到主世界任务:
    任务 = object.__new__(到主世界任务)
    任务.上下文 = 上下文
    任务.状态文本 = "主世界"
    任务.船模板路径 = "夜世界的船1.bmp"
    任务.滑动配置 = SimpleNamespace(起点=(595, 182), 终点=(135, 250))
    任务.模板识别 = Mock()
    任务.模板识别.执行最佳匹配 = Mock(return_value=(0.0, (0, 0), None))
    任务.模板识别.执行原尺度优先匹配 = Mock(
        return_value=(False, 0.0, (0, 0), None, (1.0, 1.0), None)
    )
    任务.模板识别._安全加载模板 = Mock(return_value=None)
    任务.滑动屏幕 = Mock()
    任务.异常处理 = Mock()
    return 任务


class 夜世界二阶段地形识别测试(unittest.TestCase):
    def test_合成一二阶段地形准确区分(self):
        任务 = object.__new__(到主世界任务)
        一阶段 = _合成夜世界一阶段画面()
        二阶段 = _合成夜世界二阶段画面()
        全黑 = np.zeros((600, 800, 3), dtype=np.uint8)

        self.assertTrue(任务._是否处于夜世界二阶段(二阶段))
        self.assertFalse(任务._是否处于夜世界一阶段(二阶段))
        self.assertFalse(任务._是否处于夜世界二阶段(一阶段))
        self.assertTrue(任务._是否处于夜世界一阶段(一阶段))
        self.assertFalse(任务._是否处于夜世界二阶段(全黑))

    def test_真实回放样本一二阶段零误判(self):
        任务 = object.__new__(到主世界任务)
        样本期望 = [
            (回放目录 / "16比9/night_battle2_start_20261126_165249.jpg", True),
            (回放目录 / "night_stage2_swap_popup_20261127_152029.png", True),
            (回放目录 / "16比9/night_home_boat_cart_20261126_165733.jpg", False),
            (回放目录 / "16比9/night_battle1_mid_20261126_165206.jpg", False),
            (回放目录 / "standby_night_home_20261127_220053.png", False),
            (回放目录 / "main_home_forge_near_coast_rc170.png", False),
        ]
        for 路径, 期望二阶段 in 样本期望:
            if not 路径.exists():
                continue
            图 = cv2.imdecode(np.fromfile(str(路径), dtype=np.uint8), cv2.IMREAD_COLOR)
            with self.subTest(样本=路径.name):
                self.assertEqual(任务._是否处于夜世界二阶段(图), 期望二阶段)


class 夜世界二阶段安全导航恢复测试(unittest.TestCase):
    def test_二阶段通过建造菜单安全切回一阶段后找到飞艇回主世界(self):
        模块 = importlib.import_module("任务流程.世界跳转.进入世界基类")
        时钟 = SimpleNamespace(当前时间=0.0)
        二阶段图 = _合成夜世界二阶段画面()
        一阶段有船图 = _画红白飞艇(320, 260, _合成夜世界一阶段画面())
        状态 = {"阶段": 2, "世界": "夜世界"}

        def 延时(毫秒: int):
            时钟.当前时间 += 毫秒 / 1000.0

        def 取图(*_a, **_k):
            return 二阶段图 if 状态["阶段"] == 2 else 一阶段有船图

        def 识别画面(强制=False):
            if 状态["世界"] == "主世界":
                return SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.95)
            return SimpleNamespace(页面="夜世界主页", 世界="夜世界", 可信度=0.90)

        点击记录 = []

        def 点击(x, y, **_k):
            点击记录.append((int(x), int(y)))
            if (int(x), int(y)) == (328, 280):
                状态["世界"] = "主世界"
            return True

        def 安全点击(x, y, **_k):
            点击记录.append(("安全", int(x), int(y)))
            # 点击“建筑大师大本营”后切回夜世界一阶段
            状态["阶段"] = 1
            return True

        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(side_effect=取图)),
            脚本延时=延时,
            置脚本状态=Mock(),
            停止事件=threading.Event(),
            页面恢复失败=False,
            识别点击画面=Mock(side_effect=识别画面),
            点击=Mock(side_effect=点击),
            点击已确认安全按钮=Mock(side_effect=安全点击),
        )
        任务 = _构造到主世界任务(上下文)
        任务.是否在目标世界 = Mock(side_effect=lambda: 状态["世界"] == "主世界")
        任务.识别当前世界 = Mock(side_effect=lambda: SimpleNamespace(当前世界=状态["世界"]))
        任务._公共_打开建造菜单并切换标签 = Mock(
            return_value=(
                True,
                [
                    ([[600, 120], [740, 120], [740, 150], [600, 150]], "奥仔前哨", 0.99),
                    ([[600, 180], [760, 180], [760, 210], [600, 210]], "建筑大师大本营", 0.99),
                ],
            )
        )
        任务.模板识别.执行最佳匹配 = Mock(
            side_effect=lambda *_a, **_k: (
                (0.92, (240, 260), "夜世界的船1.bmp") if 状态["阶段"] == 1 else (0.0, (0, 0), None)
            )
        )
        任务.模板识别._安全加载模板 = Mock(return_value=np.zeros((18, 18, 3), dtype=np.uint8))

        原时间 = 模块.time.time
        模块.time.time = lambda: 时钟.当前时间
        try:
            with patch("任务流程.世界跳转.到主世界任务.选墙后复位视距并取消选中", return_value=True) as 复位mock:
                结果 = 任务.执行()
        finally:
            模块.time.time = 原时间

        self.assertTrue(结果)
        self.assertEqual(状态["阶段"], 1)
        self.assertEqual(状态["世界"], "主世界")
        # 必须优先选中“建筑大师大本营”而非“奥仔前哨”
        self.assertIn(("安全", 680, 195), 点击记录)
        self.assertNotIn(("安全", 670, 135), 点击记录)
        复位mock.assert_called_once()
        任务.滑动屏幕.assert_not_called()

    def test_二阶段命中山洞入口模板安全点击切回一阶段并拒绝HUD重叠候选(self):
        二阶段图 = _合成夜世界二阶段画面()
        一阶段图 = _合成夜世界一阶段画面()
        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=一阶段图)),
            脚本延时=Mock(),
            置脚本状态=Mock(),
            停止事件=threading.Event(),
            页面恢复失败=False,
            识别点击画面=Mock(
                return_value=SimpleNamespace(页面="夜世界主页", 世界="夜世界", 可信度=0.90)
            ),
            点击=Mock(return_value=True),
        )
        任务 = _构造到主世界任务(上下文)
        任务.识别当前世界 = Mock(return_value=SimpleNamespace(当前世界="夜世界"))
        任务.山洞入口模板路径 = "夜世界山洞入口.bmp"
        任务.模板识别._安全加载模板 = Mock(return_value=np.zeros((20, 20, 3), dtype=np.uint8))

        # 1) 落在右侧商店 HUD 内 -> 必须拒绝
        任务.模板识别.执行最佳匹配 = Mock(return_value=(0.95, (670, 240), "夜世界山洞入口.bmp"))
        命中, _, _ = 任务._查找夜世界山洞入口(二阶段图)
        self.assertFalse(命中)

        # 2) 落在地图安全区 -> 允许点击并确认切回一阶段
        任务.模板识别.执行最佳匹配 = Mock(return_value=(0.91, (220, 180), "夜世界山洞入口.bmp"))
        结果 = 任务._尝试从夜世界二阶段切回一阶段(上下文, 二阶段图)
        self.assertEqual(结果, "成功")
        上下文.点击.assert_called_once_with(300, 240)

    def test_二阶段切回连续失败达到上限后安全中止不盲点不死循环(self):
        模块 = importlib.import_module("任务流程.世界跳转.进入世界基类")
        时钟 = SimpleNamespace(当前时间=0.0)
        二阶段图 = _合成夜世界二阶段画面()

        def 延时(毫秒: int):
            时钟.当前时间 += 毫秒 / 1000.0

        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=二阶段图)),
            脚本延时=延时,
            置脚本状态=Mock(),
            停止事件=threading.Event(),
            页面恢复失败=False,
            识别点击画面=Mock(
                return_value=SimpleNamespace(页面="夜世界主页", 世界="夜世界", 可信度=0.90)
            ),
            点击=Mock(return_value=True),
        )
        任务 = _构造到主世界任务(上下文)
        任务.夜世界二阶段切回最大尝试次数 = 2
        任务.夜世界二阶段切回冷却秒 = 4.0
        任务.是否在目标世界 = Mock(return_value=False)
        任务.识别当前世界 = Mock(return_value=SimpleNamespace(当前世界="夜世界"))
        任务._公共_打开建造菜单并切换标签 = Mock(return_value=(False, []))

        原时间 = 模块.time.time
        模块.time.time = lambda: 时钟.当前时间
        try:
            self.assertFalse(任务.执行())
        finally:
            模块.time.time = 原时间

        # 最多尝试 2 次后立刻跳出，不盲点、不死循环、不做二阶段无效拖图
        self.assertEqual(任务._公共_打开建造菜单并切换标签.call_count, 2)
        任务.滑动屏幕.assert_not_called()
        上下文.点击.assert_not_called()
        self.assertLess(时钟.当前时间, 30.0)

    def test_遇到危险弹窗或停止信号时二阶段切回立即中止不点击(self):
        二阶段图 = _合成夜世界二阶段画面()

        # 场景 A：危险弹窗（升级详情弹窗）
        上下文_弹窗 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=二阶段图)),
            脚本延时=Mock(),
            置脚本状态=Mock(),
            停止事件=threading.Event(),
            页面恢复失败=False,
            识别点击画面=Mock(
                return_value=SimpleNamespace(页面="升级详情弹窗", 世界="夜世界", 可信度=0.95)
            ),
            点击=Mock(return_value=True),
        )
        任务_弹窗 = _构造到主世界任务(上下文_弹窗)
        任务_弹窗._公共_打开建造菜单并切换标签 = Mock()
        self.assertEqual(任务_弹窗._尝试从夜世界二阶段切回一阶段(上下文_弹窗, 二阶段图), "中止")
        任务_弹窗._公共_打开建造菜单并切换标签.assert_not_called()
        上下文_弹窗.点击.assert_not_called()

        # 场景 B：收到停止信号
        停止 = threading.Event()
        停止.set()
        上下文_停止 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=二阶段图)),
            脚本延时=Mock(),
            置脚本状态=Mock(),
            停止事件=停止,
            页面恢复失败=False,
            识别点击画面=Mock(
                return_value=SimpleNamespace(页面="夜世界主页", 世界="夜世界", 可信度=0.95)
            ),
            点击=Mock(return_value=True),
        )
        任务_停止 = _构造到主世界任务(上下文_停止)
        任务_停止.是否在目标世界 = Mock(return_value=False)
        任务_停止.识别当前世界 = Mock(return_value=SimpleNamespace(当前世界="夜世界"))
        self.assertFalse(任务_停止.执行())
        上下文_停止.点击.assert_not_called()

    def test_建造菜单危险词与二阶段条目全部过滤不误点(self):
        ocr = [
            ([[600, 100], [740, 100], [740, 130], [600, 130]], "奥仔前哨", 0.99),
            ([[600, 140], [740, 140], [740, 170], [600, 170]], "城墙", 0.99),
            ([[600, 180], [740, 180], [740, 210], [600, 210]], "城墙戒指", 0.99),
            ([[600, 220], [740, 220], [740, 250], [600, 250]], "购买宝石", 0.99),
            ([[600, 260], [740, 260], [740, 290], [600, 290]], "立即完成", 0.99),
            ([[600, 300], [740, 300], [740, 330], [600, 330]], "商店", 0.99),
        ]
        self.assertIsNone(到主世界任务._查找夜世界一阶段菜单条目(ocr))

    def test_正常夜世界一阶段直达找船不受影响(self):
        一阶段有船图 = _画红白飞艇(320, 260, _合成夜世界一阶段画面())
        状态 = {"世界": "夜世界"}

        def 点击(x, y, **_k):
            状态["世界"] = "主世界"
            return True

        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=一阶段有船图)),
            脚本延时=Mock(),
            置脚本状态=Mock(),
            停止事件=threading.Event(),
            页面恢复失败=False,
            识别点击画面=Mock(
                side_effect=lambda **_k: SimpleNamespace(
                    页面=f"{状态['世界']}主页", 世界=状态["世界"], 可信度=0.95
                )
            ),
            点击=Mock(side_effect=点击),
        )
        任务 = _构造到主世界任务(上下文)
        任务.是否在目标世界 = Mock(side_effect=lambda: 状态["世界"] == "主世界")
        任务.识别当前世界 = Mock(side_effect=lambda: SimpleNamespace(当前世界=状态["世界"]))
        任务._尝试从夜世界二阶段切回一阶段 = Mock(side_effect=AssertionError("一阶段不应触发二阶段切回"))
        任务.模板识别.执行最佳匹配 = Mock(return_value=(0.93, (240, 260), "夜世界的船1.bmp"))
        任务.模板识别._安全加载模板 = Mock(return_value=np.zeros((18, 18, 3), dtype=np.uint8))

        self.assertTrue(任务.执行())
        上下文.点击.assert_called_once_with(328, 280)
        任务.滑动屏幕.assert_not_called()

    def test_镜头位于地图角落外围窗口精简后行为一致(self):
        self.assertEqual(
            任务上下文.镜头位于地图角落外围窗口("上=0.92 左=0.91 左下=0.88 右=0.20"),
            ("上",),
        )
        self.assertEqual(
            任务上下文.镜头位于地图角落外围窗口("上=0.92 左=0.10 左下=0.08 右=0.90"),
            ("上", "右"),
        )
        self.assertEqual(
            任务上下文.镜头位于地图角落外围窗口("上=0.20 左=0.91 左下=0.88 右=0.90"),
            ("右",),
        )
        self.assertEqual(
            任务上下文.镜头位于地图角落外围窗口("上=0.20 左=0.91 左下=0.88 右=0.20"),
            (),
        )

    def test_真实建造菜单链路_ROI提取_翻页重截图与切回一阶段(self):
        """端到端走真实 _公共_打开建造菜单并切换标签 / _提取建造菜单ROI / _公共_快速滑动建造菜单 / 重截图。"""
        模块 = importlib.import_module("任务流程.世界跳转.进入世界基类")
        时钟 = SimpleNamespace(当前时间=0.0)
        二阶段图_首页 = _合成夜世界二阶段画面()
        二阶段图_翻页后 = _合成夜世界二阶段画面()
        二阶段图_翻页后[100:200, 600:780] = (115, 92, 80)
        一阶段有船图 = _画红白飞艇(320, 260, _合成夜世界一阶段画面())
        状态 = {"阶段": 2, "世界": "夜世界", "已翻页": False}

        def 延时(毫秒: int):
            时钟.当前时间 += 毫秒 / 1000.0

        取图调用 = []

        def 取图(*args, **kwargs):
            取图调用.append((args, kwargs))
            if 状态["阶段"] == 1:
                return 一阶段有船图
            return 二阶段图_翻页后 if 状态["已翻页"] else 二阶段图_首页

        def 识别画面(强制=False):
            if 状态["世界"] == "主世界":
                return SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.95)
            return SimpleNamespace(页面="夜世界主页", 世界="夜世界", 可信度=0.92)

        滑动记录 = []

        def 滑动(起点, 终点):
            滑动记录.append((起点, 终点))
            状态["已翻页"] = True

        点击记录 = []

        def 点击(x, y, **_k):
            点击记录.append((int(x), int(y)))
            if (int(x), int(y)) == (328, 280):
                状态["世界"] = "主世界"
            return True

        def 安全点击(x, y, **_k):
            点击记录.append(("安全", int(x), int(y)))
            状态["阶段"] = 1
            return True

        # OCR 接收的是建造菜单 ROI (585..800, 0..540) 局部图，返回 ROI 局部坐标
        def 假ocr(roi图):
            # 确认 ROI 尺寸与 _提取建造菜单ROI 一致：(540, 215, 3)
            self.assertEqual(roi图.shape[:2], (540, 215))
            if not 状态["已翻页"]:
                return (
                    [
                        ([[15, 10], [130, 10], [130, 35], [15, 35]], "建筑和英雄", 0.99),
                        ([[15, 120], [150, 120], [150, 150], [15, 150]], "奥仔前哨", 0.99),
                        ([[170, 10], [200, 10], [200, 35], [170, 35]], "×", 0.99),
                    ],
                    0.01,
                )
            return (
                [
                    ([[15, 10], [130, 10], [130, 35], [15, 35]], "建筑和英雄", 0.99),
                    ([[15, 180], [175, 180], [175, 210], [15, 210]], "建筑大师大本营", 0.99),
                    ([[170, 10], [200, 10], [200, 35], [170, 35]], "×", 0.99),
                ],
                0.01,
            )

        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(side_effect=取图)),
            脚本延时=延时,
            置脚本状态=Mock(),
            停止事件=threading.Event(),
            页面恢复失败=False,
            _宝石保护已触发=False,
            _内存保护已触发=False,
            识别点击画面=Mock(side_effect=识别画面),
            点击=Mock(side_effect=点击),
            点击已确认安全按钮=Mock(side_effect=安全点击),
            滑动屏幕=Mock(side_effect=滑动),
        )
        任务 = _构造到主世界任务(上下文)
        任务.ocr引擎 = 假ocr
        任务.是否在目标世界 = Mock(side_effect=lambda: 状态["世界"] == "主世界")
        任务.识别当前世界 = Mock(side_effect=lambda: SimpleNamespace(当前世界=状态["世界"]))
        任务.模板识别.执行最佳匹配 = Mock(
            side_effect=lambda *_a, **_k: (
                (0.92, (240, 260), "夜世界的船1.bmp") if 状态["阶段"] == 1 else (0.0, (0, 0), None)
            )
        )
        任务.模板识别._安全加载模板 = Mock(return_value=np.zeros((18, 18, 3), dtype=np.uint8))

        原时间 = 模块.time.time
        模块.time.time = lambda: 时钟.当前时间
        try:
            with patch("任务流程.世界跳转.到主世界任务.选墙后复位视距并取消选中", return_value=True) as 复位mock:
                结果 = 任务.执行()
        finally:
            模块.time.time = 原时间

        self.assertTrue(结果)
        self.assertEqual(状态["阶段"], 1)
        self.assertEqual(状态["世界"], "主世界")
        # 真实调用了带起终点坐标的翻页滑动
        self.assertEqual(滑动记录, [((692, 500), (692, 140))])
        # 至少存在带 强制刷新=True 的建造菜单重截图
        self.assertTrue(any(kwargs.get("强制刷新") is True for _, kwargs in 取图调用))
        # ROI 局部坐标 (15..175, 180..210) 还原全局中心为 (585+95, 195) = (680, 195)
        self.assertIn(("安全", 680, 195), 点击记录)
        复位mock.assert_called_once()

    def test_真实建造菜单翻页到底部无变化时停止并真实关闭菜单(self):
        二阶段图 = _合成夜世界二阶段画面()
        点击记录 = []
        滑动记录 = []

        def 假ocr(roi图):
            self.assertEqual(roi图.shape[:2], (540, 215))
            return (
                [
                    ([[15, 10], [130, 10], [130, 35], [15, 35]], "建筑和英雄", 0.99),
                    ([[15, 120], [150, 120], [150, 150], [15, 150]], "奥仔前哨", 0.99),
                    ([[180, 10], [205, 10], [205, 35], [180, 35]], "×", 0.99),
                ],
                0.01,
            )

        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=二阶段图)),
            脚本延时=Mock(),
            置脚本状态=Mock(),
            停止事件=threading.Event(),
            页面恢复失败=False,
            _宝石保护已触发=False,
            _内存保护已触发=False,
            识别点击画面=Mock(
                side_effect=lambda **_k: SimpleNamespace(
                    页面="建造菜单展开" if 点击记录 else "夜世界主页",
                    世界="夜世界",
                    可信度=0.92,
                )
            ),
            点击=Mock(side_effect=lambda x, y, **_k: (点击记录.append((int(x), int(y))), True)[1]),
            滑动屏幕=Mock(side_effect=lambda s, e: 滑动记录.append((s, e))),
        )
        任务 = _构造到主世界任务(上下文)
        任务.ocr引擎 = 假ocr
        任务.夜世界二阶段建造菜单最大翻页 = 3

        结果 = 任务._通过建造菜单切回夜世界一阶段(上下文)

        self.assertEqual(结果, "失败")
        # 翻页 1 次后文本指纹无变化即检测到到底部，不再无意义继续翻页
        self.assertEqual(len(滑动记录), 1)
        # _公共_关闭建造菜单 真实通过 _提取建造菜单ROI 与 OCR 找到关闭 X (585+192=777, 22) 并点击
        self.assertTrue(any(x >= 740 and y <= 60 for x, y in 点击记录))

    def test_宝石保护与内存保护触发时立即拦截不点击(self):
        二阶段图 = _合成夜世界二阶段画面()
        内存标志 = threading.Event()
        内存标志.set()

        场景表 = [
            ("宝石保护属性", {"_宝石保护已触发": True, "_内存保护已触发": False}),
            ("内存保护布尔属性", {"_宝石保护已触发": False, "_内存保护已触发": True}),
            ("内存保护Event标志", {"_宝石保护已触发": False, "_内存保护已触发": False, "内存保护标志": 内存标志}),
        ]
        for 名称, 属性 in 场景表:
            with self.subTest(场景=名称):
                上下文 = SimpleNamespace(
                    op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=二阶段图)),
                    脚本延时=Mock(),
                    置脚本状态=Mock(),
                    停止事件=threading.Event(),
                    页面恢复失败=False,
                    识别点击画面=Mock(
                        return_value=SimpleNamespace(页面="夜世界主页", 世界="夜世界", 可信度=0.95)
                    ),
                    点击=Mock(return_value=True),
                    **属性,
                )
                任务 = _构造到主世界任务(上下文)
                任务.是否在目标世界 = Mock(return_value=False)
                任务.识别当前世界 = Mock(return_value=SimpleNamespace(当前世界="夜世界"))
                任务._公共_打开建造菜单并切换标签 = Mock()

                self.assertEqual(任务._尝试从夜世界二阶段切回一阶段(上下文, 二阶段图), "中止")
                self.assertFalse(任务.执行())
                任务._公共_打开建造菜单并切换标签.assert_not_called()
                上下文.点击.assert_not_called()

    def test_取消选中失败置位城墙选中未取消时立即中止不点击入口(self):
        二阶段图 = _合成夜世界二阶段画面()
        一阶段有船图 = _画红白飞艇(320, 260, _合成夜世界一阶段画面())
        状态 = {"阶段": 2}

        def 取图(*_a, **_k):
            return 二阶段图 if 状态["阶段"] == 2 else 一阶段有船图

        def 安全点击(*_a, **_k):
            状态["阶段"] = 1
            return True

        def 假复位失败(上下文, *_a, **_k):
            上下文._城墙选中未取消 = True
            return False

        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(side_effect=取图)),
            脚本延时=Mock(),
            置脚本状态=Mock(),
            停止事件=threading.Event(),
            页面恢复失败=False,
            _城墙选中未取消=False,
            识别点击画面=Mock(
                return_value=SimpleNamespace(页面="夜世界主页", 世界="夜世界", 可信度=0.92)
            ),
            点击=Mock(return_value=True),
            点击已确认安全按钮=Mock(side_effect=安全点击),
        )
        任务 = _构造到主世界任务(上下文)
        任务.是否在目标世界 = Mock(return_value=False)
        任务.识别当前世界 = Mock(return_value=SimpleNamespace(当前世界="夜世界"))
        任务._公共_打开建造菜单并切换标签 = Mock(
            return_value=(
                True,
                [
                    ([[600, 180], [760, 180], [760, 210], [600, 210]], "建筑大师大本营", 0.99),
                ],
            )
        )
        任务.模板识别.执行最佳匹配 = Mock(
            side_effect=lambda *_a, **_k: (
                (0.95, (240, 260), "夜世界的船1.bmp") if 状态["阶段"] == 1 else (0.0, (0, 0), None)
            )
        )
        任务.模板识别._安全加载模板 = Mock(return_value=np.zeros((18, 18, 3), dtype=np.uint8))

        with patch("任务流程.世界跳转.到主世界任务.选墙后复位视距并取消选中", side_effect=假复位失败):
            结果 = 任务.执行()

        self.assertFalse(结果)
        self.assertTrue(上下文._城墙选中未取消)
        # 绝不能带着未收起的操作条去点击世界入口
        上下文.点击.assert_not_called()

    def test_基类循环内切回返回成功但城墙选中未取消仍立即中止不点船(self):
        二阶段图 = _合成夜世界二阶段画面()
        一阶段有船图 = _画红白飞艇(320, 260, _合成夜世界一阶段画面())
        状态 = {"阶段": 2}

        上下文 = SimpleNamespace(
            op=SimpleNamespace(
                获取屏幕图像cv=Mock(side_effect=lambda *_a, **_k: 二阶段图 if 状态["阶段"] == 2 else 一阶段有船图)
            ),
            脚本延时=Mock(),
            置脚本状态=Mock(),
            停止事件=threading.Event(),
            页面恢复失败=False,
            _城墙选中未取消=False,
            识别点击画面=Mock(
                return_value=SimpleNamespace(页面="夜世界主页", 世界="夜世界", 可信度=0.92)
            ),
            点击=Mock(return_value=True),
        )
        任务 = _构造到主世界任务(上下文)
        任务.是否在目标世界 = Mock(return_value=False)
        任务.识别当前世界 = Mock(return_value=SimpleNamespace(当前世界="夜世界"))

        def 假切回返回成功但留选中(ctx, _图):
            状态["阶段"] = 1
            ctx._城墙选中未取消 = True
            return "成功"

        任务._尝试从夜世界二阶段切回一阶段 = Mock(side_effect=假切回返回成功但留选中)
        任务.模板识别.执行最佳匹配 = Mock(
            side_effect=lambda *_a, **_k: (
                (0.95, (240, 260), "夜世界的船1.bmp") if 状态["阶段"] == 1 else (0.0, (0, 0), None)
            )
        )
        任务.模板识别._安全加载模板 = Mock(return_value=np.zeros((18, 18, 3), dtype=np.uint8))

        self.assertFalse(任务.执行())
        上下文.点击.assert_not_called()

    def test_灰蓝雪景一阶段本帧已找到飞艇时不误触发二阶段切回(self):
        灰蓝有船图 = _画红白飞艇(320, 260, _合成夜世界二阶段画面())
        状态 = {"世界": "夜世界"}

        def 点击(x, y, **_k):
            状态["世界"] = "主世界"
            return True

        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=灰蓝有船图)),
            脚本延时=Mock(),
            置脚本状态=Mock(),
            停止事件=threading.Event(),
            页面恢复失败=False,
            识别点击画面=Mock(
                side_effect=lambda **_k: SimpleNamespace(
                    页面=f"{状态['世界']}主页", 世界=状态["世界"], 可信度=0.95
                )
            ),
            点击=Mock(side_effect=点击),
        )
        任务 = _构造到主世界任务(上下文)
        # 确认该图在地形启发式下会命中灰蓝岩阈值
        self.assertTrue(任务._是否处于夜世界二阶段(灰蓝有船图))
        任务.是否在目标世界 = Mock(side_effect=lambda: 状态["世界"] == "主世界")
        任务.识别当前世界 = Mock(side_effect=lambda: SimpleNamespace(当前世界=状态["世界"]))
        任务._尝试从夜世界二阶段切回一阶段 = Mock(
            side_effect=AssertionError("本帧已找到合法飞艇，不应误触发二阶段切回")
        )
        任务.模板识别.执行最佳匹配 = Mock(return_value=(0.93, (240, 260), "夜世界的船1.bmp"))
        任务.模板识别._安全加载模板 = Mock(return_value=np.zeros((18, 18, 3), dtype=np.uint8))

        self.assertTrue(任务.执行())
        上下文.点击.assert_called_once_with(328, 280)
        任务._尝试从夜世界二阶段切回一阶段.assert_not_called()

    def test_已尝试备用锚点条目跳过不重复点击(self):
        二阶段图 = _合成夜世界二阶段画面()
        一阶段图 = _合成夜世界一阶段画面()
        状态 = {"阶段": 2}
        点击坐标 = []

        def 安全点击(x, y, **_k):
            点击坐标.append((int(x), int(y)))
            # 第 1 个备用条目“圣水收集器”(670, 135) 摆在二阶段，不切阶段；
            # 第 2 个备用条目“金矿”(670, 195) 摆在一阶段，成功切回。
            if (int(x), int(y)) == (670, 195):
                状态["阶段"] = 1
            return True

        上下文 = SimpleNamespace(
            op=SimpleNamespace(
                获取屏幕图像cv=Mock(side_effect=lambda *_a, **_k: 二阶段图 if 状态["阶段"] == 2 else 一阶段图)
            ),
            脚本延时=Mock(),
            置脚本状态=Mock(),
            停止事件=threading.Event(),
            页面恢复失败=False,
            识别点击画面=Mock(
                return_value=SimpleNamespace(页面="夜世界主页", 世界="夜世界", 可信度=0.92)
            ),
            点击=Mock(return_value=True),
            点击已确认安全按钮=Mock(side_effect=安全点击),
        )
        任务 = _构造到主世界任务(上下文)
        任务.识别当前世界 = Mock(return_value=SimpleNamespace(当前世界="夜世界"))
        任务._公共_打开建造菜单并切换标签 = Mock(
            return_value=(
                True,
                [
                    ([[600, 120], [740, 120], [740, 150], [600, 150]], "圣水收集器", 0.99),
                    ([[600, 180], [740, 180], [740, 210], [600, 210]], "金矿", 0.99),
                ],
            )
        )

        with patch("任务流程.世界跳转.到主世界任务.选墙后复位视距并取消选中", return_value=True):
            第一次 = 任务._通过建造菜单切回夜世界一阶段(上下文)
            第二次 = 任务._通过建造菜单切回夜世界一阶段(上下文)

        self.assertEqual(第一次, "失败")
        self.assertEqual(第二次, "成功")
        self.assertEqual(点击坐标, [(670, 135), (670, 195)])

    def test_满级号建造菜单防御建筑锚点命中且排除博仔棚屋新建筑与奥仔哨站(self):
        # 实机满级号建造菜单仅列出未满级防御建筑，且可能包含“博仔棚屋+新”和“奥仔哨站”。
        ocr结果 = [
            ([[600, 145], [700, 145], [700, 168], [600, 168]], "博仔棚屋", 0.99),
            ([[615, 166], [640, 166], [640, 182], [615, 182]], "新", 0.99),
            ([[600, 200], [700, 200], [700, 224], [600, 224]], "奥仔哨站", 0.99),
            # 假设“加农炮”行下方紧邻“新”标签，也必须跳过。
            ([[600, 240], [700, 240], [700, 264], [600, 264]], "加农炮", 0.99),
            ([[615, 260], [640, 260], [640, 276], [615, 276]], "新", 0.99),
            ([[600, 300], [720, 300], [720, 324], [600, 324]], "撼地巨石×2", 0.99),
        ]
        命中 = 到主世界任务._查找夜世界一阶段菜单条目(ocr结果)
        self.assertIsNotNone(命中)
        self.assertEqual(命中[1], "撼地巨石×2")

    def test_点击一阶段条目后先关闭建造抽屉再复位视距并取消选中(self):
        一阶段图 = _合成夜世界一阶段画面()
        调用顺序 = []
        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=一阶段图)),
            脚本延时=Mock(),
            置脚本状态=Mock(),
            停止事件=threading.Event(),
            页面恢复失败=False,
            识别点击画面=Mock(
                return_value=SimpleNamespace(页面="夜世界主页", 世界="夜世界", 可信度=0.92)
            ),
            点击=Mock(return_value=True),
            点击已确认安全按钮=Mock(side_effect=lambda *_a, **_k: (调用顺序.append("点条目"), True)[1]),
        )
        任务 = _构造到主世界任务(上下文)
        任务.识别当前世界 = Mock(return_value=SimpleNamespace(当前世界="夜世界"))
        任务._公共_打开建造菜单并切换标签 = Mock(
            return_value=(
                True,
                [([[600, 100], [720, 100], [720, 125], [600, 125]], "加农炮", 0.99)],
            )
        )
        任务._公共_关闭建造菜单 = Mock(side_effect=lambda *_a, **_k: 调用顺序.append("关菜单"))
        任务._公共_识别建造菜单 = Mock(return_value=[])

        with patch(
            "任务流程.世界跳转.到主世界任务.选墙后复位视距并取消选中",
            side_effect=lambda *_a, **_k: (调用顺序.append("复位取消选中"), True)[1],
        ):
            结果 = 任务._通过建造菜单切回夜世界一阶段(上下文)

        self.assertEqual(结果, "成功")
        self.assertEqual(调用顺序, ["点条目", "关菜单", "复位取消选中"])

    def test_二阶段低分假船候选不压过二阶段切回(self):
        二阶段图 = _合成夜世界二阶段画面()
        一阶段图 = _合成夜世界一阶段画面()
        状态 = {"阶段": 2, "世界": "夜世界"}

        def 切回(_上下文, _图):
            状态["阶段"] = 1
            return "成功"

        def 点击(_x, _y):
            状态["世界"] = "主世界"
            return True

        上下文 = SimpleNamespace(
            op=SimpleNamespace(
                获取屏幕图像cv=Mock(side_effect=lambda *_a, **_k: 二阶段图 if 状态["阶段"] == 2 else 一阶段图)
            ),
            脚本延时=Mock(),
            置脚本状态=Mock(),
            停止事件=threading.Event(),
            页面恢复失败=False,
            点击=Mock(side_effect=点击),
        )
        任务 = _构造到主世界任务(上下文)
        任务.是否在目标世界 = Mock(side_effect=lambda: 状态["世界"] == "主世界")
        任务.识别当前世界 = Mock(side_effect=lambda: SimpleNamespace(当前世界=状态["世界"]))
        # 二阶段时返回 0.79 低分假船候选（应被二阶段过滤），切回一阶段后返回 0.93 真飞艇。
        任务.查找世界入口 = Mock(
            side_effect=lambda _图: (True, (320, 420), 0.79)
            if 状态["阶段"] == 2
            else (True, (328, 280), 0.93)
        )
        任务._尝试从夜世界二阶段切回一阶段 = Mock(side_effect=切回)

        self.assertTrue(任务.执行())
        任务._尝试从夜世界二阶段切回一阶段.assert_called_once()
        上下文.点击.assert_called_once_with(328, 280)

    def test_建造菜单展开态优先于活动弹窗与主世界主页且兼容抗锯齿红X(self):
        from 模块.检测.页面识别器 import 页面识别器

        # 构造一张带有 800x600 抗锯齿红 X（暗像素占比约 0.085）和右侧抽屉结构的画面
        图 = np.zeros((600, 800, 3), dtype=np.uint8)
        # 标题栏灰褐（S<=75, V∈[45,165]）
        图[4:36, 628:766] = (80, 90, 100)
        # 列表棕褐（H∈[6,30], S∈[30,170], V∈[40,195]）+ 8 条暗色水平分隔线
        图[44:530, 586:796] = (70, 105, 145)
        for y in range(80, 500, 50):
            图[y : y + 3, 586:796] = (20, 30, 40)
        # 底栏灰褐
        图[542:596, 588:796] = (75, 80, 85)
        # 右上角红 X（红底占比 > 0.30，暗描边占比约 0.085 ∈ [0.06, 0.10)）
        图[6:32, 774:797] = (30, 30, 210)
        图[15:18, 776:795] = (20, 20, 20)  # 3*19=57 像素 / (30*27=810) ≈ 0.070

        关闭框 = 页面识别器.定位建造菜单关闭按钮(图)
        self.assertIsNotNone(关闭框)

        识别器 = 页面识别器(None)
        with patch.object(识别器, "_检测活动弹窗关闭点", return_value=(660, 55)), patch.object(
            识别器, "_强战斗视觉证据", return_value=False
        ):
            结果 = 识别器._识别单帧(图, 战斗中=False)
        self.assertEqual(结果.页面, "建造菜单候选")

    def test_夜世界二阶段刷墙后安全山洞岩空白点取消选中且不盲点高纹理建筑(self):
        from 任务流程.建造菜单公共 import _查找夜世界二阶段山洞岩空白点, _点外围地形取消选中

        # 构造纯夜世界二阶段灰蓝岩画面（中心区与左上安全窗口均为平滑灰蓝岩）
        二阶段纯岩图 = _合成夜世界二阶段画面()
        点 = _查找夜世界二阶段山洞岩空白点(二阶段纯岩图)
        self.assertIsNotNone(点)
        self.assertGreaterEqual(点[0], 120)
        self.assertLessEqual(点[0], 340)
        self.assertGreaterEqual(点[1], 12)
        self.assertLessEqual(点[1], 240)

        # 若全部安全窗口（左上与右侧）均被高纹理/高饱和建筑覆盖，必须 fail-closed 返回 None
        杂乱图 = 二阶段纯岩图.copy()
        rng = np.random.default_rng(42)
        杂乱图[0:260, 100:360] = rng.integers(0, 256, size=(260, 260, 3), dtype=np.uint8)
        杂乱图[190:350, 550:700] = rng.integers(0, 256, size=(160, 150, 3), dtype=np.uint8)
        self.assertIsNone(_查找夜世界二阶段山洞岩空白点(杂乱图))

        # 端到端通过 _点外围地形取消选中（场景包含“夜世界”）安全点击该点
        日志列表 = []
        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=二阶段纯岩图)),
            点击=Mock(return_value=True),
        )
        ok = _点外围地形取消选中(上下文, "夜世界刷墙", 日志列表.append)
        self.assertTrue(ok)
        上下文.点击.assert_called_once_with(点[0], 点[1], 延时=300, 是否精确点击=True)
        self.assertTrue(any("夜世界二阶段灰蓝岩地貌" in s for s in 日志列表))


if __name__ == "__main__":
    unittest.main()
