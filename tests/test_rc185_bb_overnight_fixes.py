"""rc185 夜世界全部 5 项过夜问题离线修复单测（绝不碰模拟器/ADB，CI 无本机截图也可全绿）。"""
from __future__ import annotations

import importlib
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np

from 任务流程.世界跳转.到主世界任务 import 到主世界任务
from 任务流程.世界跳转.进入世界基类 import 进入世界任务基类
from 任务流程.基础任务框架 import 任务上下文
from 任务流程.夜世界.升级夜世界城墙 import 升级夜世界城墙任务
from 任务流程.夜世界.夜世界打鱼.等待回营或第二场战斗 import 等待回营或第二次战斗
from 任务流程.夜世界.收集圣水车 import 收集圣水车任务
from 任务流程.建造菜单公共 import _查找夜世界二阶段山洞岩空白点, _点外围地形取消选中
from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 页面识别器
from 模块.画面几何 import 点在主页HUD内
from 线程.自动化机器人 import 自动化机器人

证据根 = Path("/Users/xiang/Library/Application Support/COCauto")


def _合成二阶段岩图() -> np.ndarray:
    """山洞灰蓝岩地貌（HSV: H≈110, S≈80, V≈105 -> BGR=(105, 84, 72)）。"""
    return np.full((600, 800, 3), (105, 84, 72), dtype=np.uint8)


def _合成一阶段绿草图() -> np.ndarray:
    """夜世界一阶段绿草地貌（HSV: H≈72, S≈110, V≈120 -> BGR=(92, 120, 68)）。"""
    return np.full((600, 800, 3), (92, 120, 68), dtype=np.uint8)


def _合成双低暗区图() -> np.ndarray:
    """暗色崖壁/峡谷水域（grass<0.05 且 rock<0.05）。"""
    return np.full((600, 800, 3), (24, 24, 24), dtype=np.uint8)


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


class 问题1_夜世界回主世界找船路径与二区黑名单测试(unittest.TestCase):
    def test_回主世界拖动路径无x130以下死点且前4步单调奔向东北海岸(self):
        路径 = 到主世界任务.世界入口搜索滑动路径
        self.assertEqual(len(路径), 6)
        for 配置 in 路径:
            self.assertGreater(配置.起点[0], 130)
            self.assertGreater(配置.终点[0], 130)
            self.assertGreaterEqual(配置.起点[1], 140)
            self.assertLessEqual(配置.起点[1], 460)
            self.assertGreaterEqual(配置.终点[1], 140)
            self.assertLessEqual(配置.终点[1], 460)
        # 前 4 步均单调向东北/向东推进（dx < 0 且 dy >= 0），后 2 步沿东岸/北岸微扫
        for 配置 in 路径[:4]:
            self.assertLess(配置.终点[0] - 配置.起点[0], 0)
            self.assertGreaterEqual(配置.终点[1] - 配置.起点[1], 0)
        方向 = [进入世界任务基类._滑动方向标签(p) for p in 路径]
        self.assertEqual(方向[4:], ["南", "西"])

    def test_回主世界取消记忆起点续扫并保留耗时观测统计(self):
        模块 = importlib.import_module("任务流程.世界跳转.进入世界基类")
        时钟 = SimpleNamespace(当前时间=0.0)
        有船图 = _画红白飞艇(320, 260, _合成一阶段绿草图())
        无船图 = _合成一阶段绿草图()
        rng = np.random.default_rng(7)
        无船图2 = rng.integers(50, 180, size=(600, 800, 3), dtype=np.uint8)
        状态 = {"世界": "夜世界", "步": 0}

        def 取图(*_a, **_k):
            return 无船图 if 状态["步"] == 0 else 有船图

        def 滑动(*_a, **_k):
            状态["步"] += 1

        def 点击(*_a, **_k):
            状态["世界"] = "主世界"
            return True

        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(side_effect=lambda *a, **k: 无船图2 if 状态["步"] == 1 else 取图())),
            脚本延时=lambda ms: setattr(时钟, "当前时间", 时钟.当前时间 + ms / 1000.0),
            置脚本状态=Mock(),
            停止事件=threading.Event(),
            页面恢复失败=False,
            点击=Mock(side_effect=点击),
            _世界入口搜索记忆={"主世界": {"滑动序号": 4}},
        )
        任务 = _构造到主世界任务(上下文)
        任务.是否在目标世界 = Mock(side_effect=lambda: 状态["世界"] == "主世界")
        任务.识别当前世界 = Mock(side_effect=lambda: SimpleNamespace(当前世界=状态["世界"]))
        任务.查找世界入口 = Mock(side_effect=[(False, (0, 0), 0.0), (True, (320, 260), 0.92)])
        任务.滑动屏幕 = Mock(side_effect=滑动)

        self.assertEqual(任务._读取入口搜索记忆起点(上下文), 0)
        原时间 = 模块.time.time
        模块.time.time = lambda: 时钟.当前时间
        try:
            self.assertTrue(任务.执行())
        finally:
            模块.time.time = 原时间
        # 即使记忆为 4，首次拖动仍从 idx=0（向北）开始
        首次起点, 首次终点 = 任务.滑动屏幕.call_args_list[0].args[1:3]
        self.assertEqual((首次起点, 首次终点), (到主世界任务.世界入口搜索滑动路径[0].起点, 到主世界任务.世界入口搜索滑动路径[0].终点))
        self.assertTrue(getattr(上下文, "_世界入口找船耗时记录", []))

    def test_连续两步同向顶边无位移立即跳至下一正交方向(self):
        模块 = importlib.import_module("任务流程.世界跳转.进入世界基类")
        时钟 = SimpleNamespace(当前时间=0.0)
        静止图 = _合成一阶段绿草图()
        rng = np.random.default_rng(11)
        移动图 = rng.integers(40, 200, size=(600, 800, 3), dtype=np.uint8)
        拖动历史: list[str] = []
        状态 = {"世界": "夜世界"}

        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=静止图)),
            脚本延时=lambda ms: setattr(时钟, "当前时间", 时钟.当前时间 + ms / 1000.0),
            置脚本状态=Mock(),
            停止事件=threading.Event(),
            页面恢复失败=False,
            点击=Mock(side_effect=lambda *a, **k: (状态.__setitem__("世界", "主世界") or True)),
        )
        任务 = _构造到主世界任务(上下文)
        # 构造连续 3 条向北 + 1 条向东的路径：第 1、2 条向北均顶边无位移，第 3 次应立刻跳到向东
        from 任务流程.世界跳转.进入世界基类 import 滑动配置
        任务.世界入口搜索滑动路径 = (
            滑动配置((660, 150), (660, 450)),  # 北
            滑动配置((660, 150), (660, 450)),  # 北
            滑动配置((660, 150), (660, 450)),  # 北（应被跳过）
            滑动配置((640, 180), (180, 180)),  # 东（正交方向）
        )
        任务.入口搜索连续无效拖动上限 = 4
        任务.是否在目标世界 = Mock(side_effect=lambda: 状态["世界"] == "主世界")
        任务.识别当前世界 = Mock(side_effect=lambda: SimpleNamespace(当前世界=状态["世界"]))
        任务.查找世界入口 = Mock(
            side_effect=[(False, (0, 0), 0.0)] * 3 + [(True, (320, 260), 0.92)]
        )

        def 记录滑动(_ctx, 起点, 终点):
            拖动历史.append(进入世界任务基类._滑动方向标签(滑动配置(起点, 终点)))
            if 拖动历史[-1] == "东":
                上下文.op.获取屏幕图像cv.return_value = 移动图

        任务.滑动屏幕 = Mock(side_effect=记录滑动)
        原时间 = 模块.time.time
        模块.time.time = lambda: 时钟.当前时间
        try:
            self.assertTrue(任务.执行())
        finally:
            模块.time.time = 原时间
        self.assertEqual(拖动历史, ["北", "北", "东"])

    def test_双低暗区连续拖动3次后允许最多1次一区优先锚点复位(self):
        暗图 = _合成双低暗区图()
        任务 = object.__new__(到主世界任务)
        self.assertTrue(任务._是否处于双低暗区(暗图))
        self.assertEqual(任务._是否需要强制一区锚点(暗图, 连续双低拖动次数=2, 已执行双低复位=False), (False, ""))
        self.assertEqual(任务._是否需要强制一区锚点(暗图, 连续双低拖动次数=3, 已执行双低复位=False), (True, "双低暗区"))
        self.assertEqual(任务._是否需要强制一区锚点(暗图, 连续双低拖动次数=5, 已执行双低复位=True), (False, ""))

        # 若本机存在过夜暗区现场截图，一并只读验证
        for 目录名 in ("20261208_053141_403_未知页面待命", "20261208_064431_260_未知页面待命"):
            路径 = 证据根 / "异常现场" / 目录名 / "当前.jpg"
            if 路径.exists():
                图 = cv2.imread(str(路径))
                self.assertTrue(任务._是否处于双低暗区(图), f"{目录名} 应识别为双低暗区")

    def test_一阶段优先锚点强化且不放宽宝石危险词与二区黑名单跨轮跳过(self):
        # 优先词包含宝石矿井、圣水车、战争直升机，且不误拦截宝石矿井、但严格拦截付费宝石词
        ocr_优先 = [
            ([[600, 100], [740, 100], [740, 130], [600, 130]], "使用宝石", 0.99),
            ([[600, 140], [740, 140], [740, 170], [600, 170]], "宝石购买", 0.99),
            ([[600, 180], [740, 180], [740, 210], [600, 210]], "防空火炮", 0.99),
            ([[600, 220], [740, 220], [740, 250], [600, 250]], "宝石矿井", 0.99),
        ]
        命中 = 到主世界任务._查找夜世界一阶段菜单条目(ocr_优先)
        self.assertIsNotNone(命中)
        self.assertEqual(命中[1], "宝石矿井")

        # 只有危险词时必须返回 None
        ocr_危险 = [
            ([[600, 100], [740, 100], [740, 130], [600, 130]], "使用宝石", 0.99),
            ([[600, 140], [740, 140], [740, 170], [600, 170]], "奥仔前哨", 0.99),
        ]
        self.assertIsNone(到主世界任务._查找夜世界一阶段菜单条目(ocr_危险))

        # 会话级二区建筑黑名单：第 1 轮点防空火炮后仍在二区 -> 写入黑名单 -> 第 2 轮跳过防空火炮改选加农炮
        二阶段图 = _合成二阶段岩图()
        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=二阶段图)),
            脚本延时=Mock(),
            置脚本状态=Mock(),
            停止事件=threading.Event(),
            页面恢复失败=False,
            识别点击画面=Mock(return_value=SimpleNamespace(页面="夜世界主页", 世界="夜世界", 可信度=0.90)),
            点击已确认安全按钮=Mock(return_value=True),
        )
        菜单OCR = [
            ([[600, 140], [740, 140], [740, 170], [600, 170]], "防空火炮", 0.99),
            ([[600, 200], [740, 200], [740, 230], [600, 230]], "加农炮", 0.99),
        ]
        任务1 = _构造到主世界任务(上下文)
        任务1._公共_打开建造菜单并切换标签 = Mock(return_value=(True, 菜单OCR))
        任务1._公共_关闭建造菜单 = Mock()
        任务1._公共_识别建造菜单 = Mock(return_value=[])
        任务1._等待夜世界一阶段确认 = Mock(return_value=False)
        with patch("任务流程.世界跳转.到主世界任务.选墙后复位视距并取消选中", return_value=True):
            self.assertEqual(任务1._通过建造菜单切回夜世界一阶段(上下文), "失败")
        self.assertIn("防空火炮", 到主世界任务._获取会话二区建筑黑名单(上下文))

        # 新建第 2 轮任务（同一会话上下文）：自动跳过防空火炮，直接选择加农炮
        任务2 = _构造到主世界任务(上下文)
        禁用 = 任务2._获取已尝试菜单条目集合() | 任务2._获取会话二区建筑黑名单(上下文)
        命中2 = 任务2._查找夜世界一阶段菜单条目(菜单OCR, 已尝试条目=禁用)
        self.assertIsNotNone(命中2)
        self.assertEqual(命中2[1], "加农炮")


class 问题2_夜世界二区城墙增强与调度安全让出测试(unittest.TestCase):
    def test_选墙点击延时1600ms且关闭抽屉最多复核2次(self):
        ctx = SimpleNamespace(
            停止事件=threading.Event(),
            置脚本状态=Mock(),
            保活心跳=Mock(),
            脚本延时=Mock(),
            点击=Mock(return_value=True),
            页面恢复失败=False,
            机器人标志="r1",
            数据库=None,
        )
        任务 = 升级夜世界城墙任务.__new__(升级夜世界城墙任务)
        任务.上下文 = ctx
        任务.安全中止 = False
        任务.未找到城墙 = False
        菜单OCR = [
            ([[600, 30], [740, 30], [740, 60], [600, 60]], "建筑和英雄", 0.99),
            ([[600, 200], [720, 200], [720, 230], [600, 230]], "城墙x21", 0.99),
            ([[730, 200], [790, 200], [790, 230], [730, 230]], "150000", 0.99),
        ]
        # 打开后识别到城墙；关闭抽屉第 1 次仍开着，第 2 次彻底收起
        任务._识别建造菜单 = Mock(side_effect=[菜单OCR, 菜单OCR, []])
        任务._获取建造菜单最新画面 = Mock(return_value=np.zeros((600, 800, 3), dtype=np.uint8))
        任务._公共_获取建造菜单最新画面 = Mock(return_value=np.zeros((600, 800, 3), dtype=np.uint8))
        任务._公共_检测建造菜单中断弹窗 = Mock(return_value=None)
        任务._确认建造菜单条目稳定 = Mock(side_effect=lambda x: x)
        任务._点击建造菜单安全点 = Mock(return_value=True)
        任务._关闭建造菜单 = Mock()

        self.assertTrue(任务.通过建造菜单选中夜世界城墙())
        self.assertEqual(任务._点击建造菜单安全点.call_args.kwargs.get("延时"), 1600)
        self.assertEqual(任务._关闭建造菜单.call_count, 2)

    def test_二区未确认城墙打印摘要并原地重选1次_连败2次写入60分钟冷却(self):
        状态存储: dict = {}
        数据库 = SimpleNamespace(
            获取最新完整状态=Mock(side_effect=lambda _id: SimpleNamespace(状态数据=dict(状态存储))),
            更新状态=Mock(side_effect=lambda _id, 键, 值: 状态存储.__setitem__(键, 值)),
        )
        日志列表: list[str] = []
        ctx = SimpleNamespace(
            停止事件=threading.Event(),
            置脚本状态=Mock(side_effect=lambda msg, **_k: 日志列表.append(str(msg))),
            保活心跳=Mock(),
            脚本延时=Mock(),
            页面恢复失败=False,
            刷墙安全中止=False,
            机器人标志="r1",
            数据库=数据库,
        )
        任务 = 升级夜世界城墙任务.__new__(升级夜世界城墙任务)
        任务.上下文 = ctx
        任务.最大升级块数 = 5
        任务.已升级块数 = 0
        任务.安全中止 = False
        任务.无可用建筑大师 = False
        任务.未找到城墙 = False
        任务.通过建造菜单选中夜世界城墙 = Mock(
            side_effect=lambda: (setattr(任务, "_本次选中分组", "城墙x21|150000") or True)
        )
        任务._获取建造菜单最新画面 = Mock(return_value=_合成二阶段岩图())
        任务.执行OCR识别 = Mock(
            return_value=[([[300, 420], [420, 420], [420, 450], [300, 450]], "奥仔前哨", 0.99)]
        )

        with patch("任务流程.建造菜单公共.存在建筑选中操作条", return_value=False):
            任务._刷墙循环(当前优先货币="金币")

        # 第 1 次失败触发二区原地重选（1/1），第 2 次失败达到本轮阈值 2 -> 写入 60 分钟冷却，不再继续循环
        self.assertEqual(任务.通过建造菜单选中夜世界城墙.call_count, 2)
        self.assertTrue(any("底部y>=360 OCR=[奥仔前哨@435]" in s and "存在选中操作条=False" in s for s in 日志列表))
        记忆条目 = 状态存储[任务.拒绝分组记忆状态键]["条目"]["城墙x21|150000"]
        self.assertIsInstance(记忆条目, dict)
        self.assertEqual(记忆条目["有效秒"], 3600.0)
        # 60 分钟内过滤跳过，超 60 分钟后自动恢复
        self.assertEqual(任务._过滤已拒绝分组([{"文本": "城墙x21", "费用": 150000}]), [])
        记忆条目["时间"] = time.time() - 3700.0
        self.assertEqual(len(任务._过滤已拒绝分组([{"文本": "城墙x21", "费用": 150000}])), 1)

    def test_夜世界单边满仓僵持或达场次上限时仅在含主世界计划下安全让出(self):
        机器人 = object.__new__(自动化机器人)
        机器人.机器人标志 = "r1"
        机器人.停止事件 = threading.Event()
        假设置 = SimpleNamespace(
            夜世界满仓自动刷墙=False,
            夜世界满仓防空跑=True,
            资源打满后动作="继续打鱼",
            夜世界大本营等级=10,
        )
        机器人.数据库 = SimpleNamespace(获取机器人设置=Mock(return_value=假设置))
        机器人._断线时恢复游戏连接 = Mock(return_value=True)
        机器人._记录夜世界刷墙防空跑状态 = Mock()
        机器人._检查并执行自动休息 = Mock()
        机器人._取已确认夜世界资源 = Mock(return_value={"金币": 6500000, "圣水": 5844910, "识别成功": True})

        def _跑一轮(启用任务集合, 最大攻击上限=15):
            机器人.夜世界单轮最大连续进攻场次 = 最大攻击上限
            ctx = SimpleNamespace(
                _启用任务键集合=启用任务集合,
                置脚本状态=Mock(),
                脚本延时=Mock(),
                页面恢复失败=False,
                设置=假设置,
                数据库=SimpleNamespace(
                    获取最新完整状态=Mock(return_value=SimpleNamespace(状态数据={})),
                    获取近期夜世界资源峰值=Mock(return_value={"金币": 6500000, "圣水": 6500000}),
                ),
            )
            检测登录 = SimpleNamespace(执行=Mock(return_value=True))
            攻击计数 = {"n": 0}

            def 假打鱼():
                攻击计数["n"] += 1
                if 攻击计数["n"] >= 8 and "main_resource" not in 启用任务集合:
                    机器人.停止事件.set()
                return True

            with patch("线程.自动化机器人.到夜世界任务") as t_in, \
                 patch("线程.自动化机器人.收集资源任务") as t_col, \
                 patch("线程.自动化机器人.更新夜世界资源状态任务") as t_upd, \
                 patch("线程.自动化机器人.收集圣水车任务") as t_cart, \
                 patch("线程.自动化机器人.夜世界打鱼任务") as t_atk:
                t_in.return_value.执行.return_value = True
                t_col.return_value.执行.return_value = True
                t_upd.return_value.执行.return_value = True
                t_cart.return_value.执行.return_value = True
                t_atk.return_value.执行.side_effect = 假打鱼
                结果 = 机器人._执行夜世界刷资源计划(ctx, 检测登录)
            机器人.停止事件.clear()
            return 结果, ctx, 攻击计数["n"]

        # 场景 A：含主世界任务，金币满仓 + 圣水连续 5 场无增长 + 刷墙 0 消耗 -> 第 6 轮前安全让出返回 True 且 _资源计划已打满=False
        ok, ctx, n = _跑一轮({"main_resource", "night_resource"})
        self.assertTrue(ok)
        self.assertFalse(ctx._资源计划已打满)
        self.assertEqual(n, 5)

        # 场景 B：仅勾选夜世界任务（无主世界任务）-> 不触发单边僵持让出，持续打到停止信号
        ok2, _ctx2, n2 = _跑一轮({"night_resource"})
        self.assertFalse(ok2)
        self.assertEqual(n2, 8)


class 问题3_圣水车船锚颜色校验与顶边右拖位移检测测试(unittest.TestCase):
    def test_海岸船锚拒绝左侧x小于180及无红白颜色假锚点_接受真实红白船(self):
        ctx = SimpleNamespace(
            置脚本状态=Mock(),
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=_合成二阶段岩图())),
        )
        任务 = 收集圣水车任务.__new__(收集圣水车任务)
        任务.上下文 = ctx
        任务.模板识别 = Mock()
        任务.模板识别.执行多尺度最佳匹配 = Mock(return_value=(0.0, (0, 0), None))

        # 1) (135, 153) 分数 0.80 -> x < 180 直接拒绝
        任务.模板识别.执行最佳匹配 = Mock(return_value=(0.80, (55, 153), "夜世界的船5.bmp"))
        命中, _, _ = 任务._查找海岸船锚点()
        self.assertFalse(命中)

        # 2) (660, 180) 分数 0.85 但纯岩石无红白船体颜色 -> 拒绝
        任务.模板识别.执行最佳匹配 = Mock(return_value=(0.85, (580, 180), "夜世界的船5.bmp"))
        命中2, _, _ = 任务._查找海岸船锚点()
        self.assertFalse(命中2)

        # 3) (660, 180) 分数 0.92 且含真实红白帆+水面 -> 接受
        ctx.op.获取屏幕图像cv.return_value = _画红白飞艇(660, 180, _合成一阶段绿草图())
        任务.模板识别.执行最佳匹配 = Mock(return_value=(0.92, (580, 180), "夜世界的船1.bmp"))
        命中3, 坐标3, _ = 任务._查找海岸船锚点()
        self.assertTrue(命中3)
        self.assertEqual(坐标3, (660, 180))

        # 4) 顶部 y=6..80 真红白船帆（避开右上资源栏）-> 接受；落入右上资源栏/宝石栏 HUD -> 严格拒绝
        ctx.op.获取屏幕图像cv.return_value = _画红白飞艇(520, 42, _合成一阶段绿草图())
        任务.模板识别.执行最佳匹配 = Mock(return_value=(0.88, (440, 42), "夜世界的船1.bmp"))
        命中4, 坐标4, _ = 任务._查找海岸船锚点()
        self.assertTrue(命中4)
        self.assertEqual(坐标4, (520, 42))

        ctx.op.获取屏幕图像cv.return_value = _画红白飞艇(660, 60, _合成一阶段绿草图())
        任务.模板识别.执行最佳匹配 = Mock(return_value=(0.95, (580, 60), "夜世界的船1.bmp"))
        命中_hud, _, _ = 任务._查找海岸船锚点()
        self.assertFalse(命中_hud)

    def test_圣水车搜索路径8步收敛东北海岸不偏西北海峡且二阶段前置安全处理(self):
        路径 = 收集圣水车任务.圣水车搜索拖动路径
        self.assertEqual(收集圣水车任务.最大边缘拖动次数, 8)
        self.assertEqual(len(路径), 8)
        for 配置 in 路径:
            self.assertGreater(配置.起点[0], 130)
            self.assertGreater(配置.终点[0], 130)
            self.assertGreaterEqual(配置.起点[1], 140)
            self.assertLessEqual(配置.起点[1], 460)
            self.assertGreaterEqual(配置.终点[1], 140)
            self.assertLessEqual(配置.终点[1], 460)
        # 前 4 步单调向东北/向东收敛（dx < 0, dy >= 0），绝不向西北偏移（无 dx > 0 且 dy > 0）
        for 配置 in 路径[:4]:
            self.assertLess(配置.终点[0] - 配置.起点[0], 0)
            self.assertGreaterEqual(配置.终点[1] - 配置.起点[1], 0)
        for 配置 in 路径:
            dx = 配置.终点[0] - 配置.起点[0]
            dy = 配置.终点[1] - 配置.起点[1]
            self.assertFalse(dx > 0 and dy > 0, f"搜索路径不应向西北海峡偏移: {配置}")

        # 二阶段调用前置：切回失败时不空拖，清晰标记 _本轮未发现可收集圣水车 并返回 False
        ctx = SimpleNamespace(
            停止事件=threading.Event(),
            置脚本状态=Mock(),
            保活心跳=Mock(),
            脚本延时=Mock(),
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=_合成二阶段岩图())),
        )
        任务 = 收集圣水车任务.__new__(收集圣水车任务)
        任务.上下文 = ctx
        任务._夜世界仍在前台 = Mock(return_value=True)
        任务._尝试切回夜世界一阶段 = Mock(return_value="失败")
        任务._边缘拖动 = Mock(return_value=True)
        self.assertFalse(任务.执行())
        任务._尝试切回夜世界一阶段.assert_called_once()
        任务._边缘拖动.assert_not_called()
        self.assertTrue(任务._本轮未发现可收集圣水车)

    def test_船锚西南紫水车定位优先于木栈道近偏移且落入左HUD时先右拖避让(self):
        # 构造带绿草岸线 + 西南紫色圣水车(220, 390) + 船锚(500, 140) 的画面
        画面 = _画红白飞艇(500, 140, _合成一阶段绿草图())
        cv2.circle(画面, (220, 368), 12, (180, 50, 210), -1)  # 紫色气泡 (H≈145)
        ctx = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=画面)),
            置脚本状态=Mock(),
        )
        任务 = 收集圣水车任务.__new__(收集圣水车任务)
        任务.上下文 = ctx
        候选 = 任务._生成圣水车候选点(500, 140)
        self.assertTrue(候选)
        self.assertEqual(候选[0][2], "船锚西南紫水车定位")
        self.assertAlmostEqual(候选[0][0], 220, delta=6)
        self.assertAlmostEqual(候选[0][1], 390, delta=6)

        # 当船锚偏左(339, 140)导致紫水车落在左侧 HUD (51, 390) 时，安全候选为空但允许HUD内可检出
        左画面 = _画红白飞艇(339, 140, _合成一阶段绿草图())
        cv2.circle(左画面, (51, 368), 12, (180, 50, 210), -1)
        self.assertEqual(任务._定位船西南紫水车(左画面, 339, 140, 允许HUD内=False), [])
        self.assertTrue(任务._定位船西南紫水车(左画面, 339, 140, 允许HUD内=True))

    def test_右拖顶死左边界无位移时第2次自动切回东北搜索路径且不缩小HUD(self):
        self.assertTrue(点在主页HUD内(12, 207))
        self.assertTrue(点在主页HUD内(31, 231))

        静止图 = _合成一阶段绿草图()
        ctx = SimpleNamespace(
            停止事件=threading.Event(),
            置脚本状态=Mock(),
            保活心跳=Mock(),
            脚本延时=Mock(),
            点击=Mock(return_value=True),
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=静止图)),
        )
        任务 = 收集圣水车任务.__new__(收集圣水车任务)
        任务.上下文 = ctx
        任务._夜世界仍在前台 = Mock(return_value=True)
        任务._查找圣水车模板 = Mock(return_value=(False, (0, 0), 0.0))
        # 前两轮锚点死锁在 (135, 153) 无位移，第 3 轮切回东北路径后移到安全区 (400, 200)
        任务._查找海岸船锚点 = Mock(
            side_effect=[
                (True, (135, 153), 0.80),
                (True, (135, 153), 0.80),
                (True, (400, 200), 0.92),
            ]
        )
        任务.是否在危险区域内 = Mock(return_value=False)
        任务._边缘拖动 = Mock(return_value=True)
        任务.尝试收集圣水 = Mock(return_value=True)

        self.assertTrue(任务.执行())
        self.assertEqual(任务._边缘拖动.call_count, 2)
        第一次路径 = 任务._边缘拖动.call_args_list[0].args[0]
        第二次路径 = 任务._边缘拖动.call_args_list[1].args[0]
        # 第 1 次尝试右拖避让；无位移后第 2 次立即切回东北搜索路径首条
        self.assertGreater(第一次路径.终点[0], 第一次路径.起点[0])
        self.assertEqual(第二次路径, 收集圣水车任务.圣水车搜索拖动路径[0])


class 问题4_高星结算页倒计时误报与回营修复测试(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.识别器 = 页面识别器(模板匹配引擎())

    def test_战斗倒计时分数过滤大宽白星标横幅且保留真实白红倒计时(self):
        # 1) 复现高星结算页顶部大宽白星标 (w=50, h=42) + 旁侧亮块 -> 不应误报
        假星标图 = np.full((600, 800, 3), (35, 35, 35), dtype=np.uint8)
        假星标图[66:108, 359:409] = (245, 245, 245)  # w=50 > 36
        假星标图[81:101, 432:457] = (245, 245, 245)  # w=25
        self.assertEqual(self.识别器._战斗倒计时分数(假星标图), 0.0)

        # 2) 真实白色两位倒计时数字 (w=12, w=14) -> 仍 >= 0.90
        真实白字图 = np.full((600, 800, 3), (35, 35, 35), dtype=np.uint8)
        左 = int(800 * 0.32)
        真实白字图[36:58, 左 + 120:左 + 132] = (245, 245, 245)
        真实白字图[36:58, 左 + 136:左 + 150] = (245, 245, 245)
        self.assertGreaterEqual(self.识别器._战斗倒计时分数(真实白字图), 0.90)

        # 3) 真实红色最后 30s 倒计时 -> 仍 >= 0.90
        真实红字图 = np.full((600, 800, 3), (35, 35, 35), dtype=np.uint8)
        for i in range(4):
            真实红字图[12:28, 左 + 70 + i * 16:左 + 80 + i * 16] = (20, 25, 235)
        真实红字图[36:60, 左 + 110:左 + 124] = (20, 25, 235)
        self.assertGreaterEqual(self.识别器._战斗倒计时分数(真实红字图), 0.90)

    def test_捕获已确认结算画面在允许单帧或已记录统计时不被单帧倒计时挡住且双信号仍拦截(self):
        结算图 = np.full((600, 800, 3), (38, 34, 30), dtype=np.uint8)
        结算图[475:535, 315:485] = (45, 195, 70)

        ctx = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=结算图)),
            置脚本状态=Mock(),
            _获取点击页面识别器=Mock(return_value=self.识别器),
        )
        任务 = 等待回营或第二次战斗.__new__(等待回营或第二次战斗)
        任务.上下文 = ctx
        任务.模板识别 = self.识别器.模板识别

        # 单帧倒计时误报 0.96，但放弃按钮 0.0、结算视觉 0.94：
        with patch.object(self.识别器, "_战斗倒计时分数", return_value=0.96), \
             patch.object(self.识别器, "_红色放弃按钮分数", return_value=0.0), \
             patch.object(self.识别器, "_结算结果视觉分数", return_value=0.94), \
             patch.object(self.识别器, "_战斗星级奖励视觉分数", return_value=0.0), \
             patch.object(self.识别器, "定位结算回营按钮", return_value=(400, 507)) as 定位mock:
            # 1) 允许单帧战斗信号=True -> 放行
            任务.允许单帧战斗信号 = True
            任务._夜世界结算统计已记录 = False
            结果1 = 任务._捕获已确认结算画面()
            self.assertIsNotNone(结果1)
            self.assertEqual(结果1[1], (400, 507))
            self.assertTrue(定位mock.call_args.kwargs.get("允许单帧战斗信号"))

            # 2) 已记录结算统计=True -> 放行
            任务.允许单帧战斗信号 = False
            任务._夜世界结算统计已记录 = True
            结果2 = 任务._捕获已确认结算画面()
            self.assertIsNotNone(结果2)
            self.assertEqual(结果2[1], (400, 507))

        # 3) 双信号（放弃按钮>=0.90 + 倒计时>=0.90）实时战斗 -> 即使允许单帧也必须严格拒绝
        with patch.object(self.识别器, "_战斗倒计时分数", return_value=0.96), \
             patch.object(self.识别器, "_红色放弃按钮分数", return_value=0.95), \
             patch.object(self.识别器, "_结算结果视觉分数", return_value=0.94):
            任务.允许单帧战斗信号 = True
            self.assertIsNone(任务._捕获已确认结算画面())

    def test_真实过夜高星结算截图不再误报倒计时并精准定位回营按钮(self):
        样本列表 = [
            证据根 / "数据集/待命现场/night_等待回营或第二次战斗_20261208_050626_355.jpg",
            证据根 / "异常现场/20261208_050931_045_未知页面待命/当前.jpg",
        ]
        任意存在 = False
        for 路径 in 样本列表:
            if not 路径.exists():
                continue
            任意存在 = True
            图 = cv2.imread(str(路径))
            with self.subTest(样本=路径.name):
                self.assertEqual(self.识别器._战斗倒计时分数(图), 0.0)
                self.assertEqual(self.识别器.识别(图, 战斗中=True).页面, "战斗结算")
                ctx = SimpleNamespace(
                    op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=图)),
                    置脚本状态=Mock(),
                    _获取点击页面识别器=Mock(return_value=self.识别器),
                )
                任务 = 等待回营或第二次战斗.__new__(等待回营或第二次战斗)
                任务.上下文 = ctx
                任务.模板识别 = self.识别器.模板识别
                任务.允许单帧战斗信号 = False
                任务._夜世界结算统计已记录 = False
                捕获 = 任务._捕获已确认结算画面()
                self.assertIsNotNone(捕获)
        if not 任意存在:
            self.skipTest("本地无 20261208 高星结算截图")


class 问题5_偏西南偏右角落取消选中补齐测试(unittest.TestCase):
    def test_已最远视距且左外围达标时启用左上安全窗口且远离HUD与左下码头(self):
        详情 = "外围地形占比 上=0.30 左=0.78 左下=0.80 右=0.00"
        self.assertEqual(任务上下文.镜头位于地图角落外围窗口(详情, 已最远视距=False), ())
        self.assertEqual(任务上下文.镜头位于地图角落外围窗口(详情, 已最远视距=True), ("左上",))

        # 构造纯森林外围图（BGR=(18, 120, 35) -> HSV 森林），确认左上安全窗口找到纯空白点且不压 HUD
        纯森林图 = np.full((600, 800, 3), (18, 120, 35), dtype=np.uint8)
        点 = 任务上下文.查找外围地形空白点(纯森林图, 窗口=("左上",))
        self.assertIsNotNone(点)
        self.assertGreaterEqual(点[0], 130)
        self.assertLessEqual(点[0], 240)
        self.assertGreaterEqual(点[1], 12)
        self.assertLessEqual(点[1], 120)
        self.assertFalse(点在主页HUD内(点[0], 点[1]))

        # 高纹理噪声覆盖左上窗口 -> 严格拒绝返回 None
        噪声图 = 纯森林图.copy()
        rng = np.random.default_rng(99)
        噪声图[0:140, 100:260] = rng.integers(0, 256, size=(140, 160, 3), dtype=np.uint8)
        self.assertIsNone(任务上下文.查找外围地形空白点(噪声图, 窗口=("左上",)))

    def test_二阶段山洞岩空白点新增右侧安全窗口且全乱时fail_closed(self):
        二阶段图 = _合成二阶段岩图()
        rng = np.random.default_rng(123)
        # 仅弄脏原左上两个窗口，保留右侧安全窗口 (560, 200, 690, 340)
        二阶段图[0:260, 100:360] = rng.integers(0, 256, size=(260, 260, 3), dtype=np.uint8)
        点 = _查找夜世界二阶段山洞岩空白点(二阶段图)
        self.assertIsNotNone(点)
        self.assertGreaterEqual(点[0], 560)
        self.assertLessEqual(点[0], 690)
        self.assertGreaterEqual(点[1], 200)
        self.assertLessEqual(点[1], 340)
        self.assertFalse(点在主页HUD内(点[0], 点[1]))

        # 右侧窗口也弄脏 -> 返回 None
        二阶段图[190:350, 550:700] = rng.integers(0, 256, size=(160, 150, 3), dtype=np.uint8)
        self.assertIsNone(_查找夜世界二阶段山洞岩空白点(二阶段图))

    def test_未找到空白点时打印诊断_无操作条返回True_有操作条夜世界轻滑1次重试(self):
        纯黑图 = np.zeros((600, 800, 3), dtype=np.uint8)
        纯森林图 = np.full((600, 800, 3), (18, 120, 35), dtype=np.uint8)

        # 场景 1：底部已无选中操作条 -> 视为已取消选中返回 True，不点不滑
        日志1: list[str] = []
        ctx1 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=纯黑图)),
            点击=Mock(return_value=True),
            滑动屏幕=Mock(),
        )
        with patch("任务流程.建造菜单公共.存在建筑选中操作条", return_value=False):
            self.assertTrue(_点外围地形取消选中(ctx1, "夜世界刷墙", 日志1.append))
        ctx1.点击.assert_not_called()
        ctx1.滑动屏幕.assert_not_called()
        self.assertTrue(any("外围地形占比" in s for s in 日志1))

        # 场景 2：底部仍有操作条 -> 夜世界沿安全边缘轻滑 1 次后露出外围地形并成功点击
        日志2: list[str] = []
        帧序 = [纯黑图, 纯森林图]
        ctx2 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(side_effect=lambda *a, **k: 帧序.pop(0) if len(帧序) > 1 else 帧序[0])),
            点击=Mock(return_value=True),
            滑动屏幕=Mock(),
            脚本延时=Mock(),
            识别点击画面=Mock(return_value=SimpleNamespace(页面="夜世界主页", 世界="夜世界", 可信度=0.92)),
        )
        with patch("任务流程.建造菜单公共.存在建筑选中操作条", return_value=True):
            self.assertTrue(_点外围地形取消选中(ctx2, "夜世界刷墙", 日志2.append))
        ctx2.滑动屏幕.assert_called_once_with((660, 160), (660, 360))
        ctx2.点击.assert_called_once()


if __name__ == "__main__":
    unittest.main()
