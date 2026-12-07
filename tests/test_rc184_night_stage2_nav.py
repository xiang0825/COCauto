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


if __name__ == "__main__":
    unittest.main()
