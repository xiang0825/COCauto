"""rc182 第 10 项：夜世界 2.0 胜率统计口径校准离线单测。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from 应用.战报服务 import 战报服务
from 数据库 import 今日统计
from 数据库.任务数据库 import 任务数据库
from 任务流程.主世界打鱼.等待战斗结束并回营 import 等待战斗结束并回营任务


class 夜世界20统计口径测试(unittest.TestCase):
    def setUp(self):
        self._临时目录 = tempfile.TemporaryDirectory()
        self.库 = 任务数据库(str(Path(self._临时目录.name) / "test_night20.db"))
        self.机器人 = "robot_night20"

    def tearDown(self):
        self._临时目录.cleanup()

    def _构造任务与上下文(self, 星数, 摧毁率, 结果="未知"):
        任务 = 等待战斗结束并回营任务.__new__(等待战斗结束并回营任务)
        任务._画面仍在战斗 = Mock(return_value=False)
        任务.识别结算帧 = Mock(return_value=([], f"摧毁率{摧毁率}%", 结果, 摧毁率))
        任务.识别星数 = Mock(return_value=星数)
        任务.保存战斗结果截图 = Mock()
        任务.更新战斗学习 = Mock(return_value={})
        任务.生成战斗诊断 = Mock(return_value="测试诊断")
        上下文 = SimpleNamespace(
            数据库=self.库,
            机器人标志=self.机器人,
            置脚本状态=Mock(),
            本场实时摧毁率=摧毁率 or 0,
            本场最高实时摧毁率=摧毁率 or 0,
            本场目标战利品={},
            英雄技能状态={},
        )
        return 任务, 上下文

    def test_0至6星与0至200摧毁率分布及三星达成率累计准确(self):
        样本 = [
            (0, 35, "失败"),
            (1, 58, "未知"),
            (2, 88, "未知"),
            (3, 100, "未知"),
            (4, 132, "未知"),
            (5, 175, "未知"),
            (6, 200, "未知"),
        ]
        帧 = np.zeros((600, 800, 3), dtype=np.uint8)
        for 星数, 摧毁率, 结果 in 样本:
            任务, 上下文 = self._构造任务与上下文(星数, 摧毁率, 结果)
            self.assertTrue(
                任务.记录战斗结果(上下文, 帧, 结算页已复核=True, 战斗世界="夜世界")
            )

        最新 = self.库.获取最新完整状态(self.机器人).状态数据["夜世界战斗胜率"]
        self.assertEqual(最新["完成场次"], 7)
        self.assertEqual(最新["统计口径"], "夜世界2.0星数摧毁率")
        self.assertIsNone(最新["胜率"])
        self.assertEqual(
            最新["星数分布"],
            {"0": 1, "1": 1, "2": 1, "3": 1, "4": 1, "5": 1, "6": 1},
        )
        self.assertEqual(
            最新["摧毁率分布"],
            {"<50%": 1, "50-99%": 2, "100%": 1, "101-199%": 2, "200%": 1},
        )
        # (0+1+2+3+4+5+6)/7 = 3.0
        self.assertEqual(最新["平均星数"], 3.0)
        # (35+58+88+100+132+175+200)/7 = 788/7 = 112.57
        self.assertAlmostEqual(最新["平均摧毁率"], round(788 / 7, 2), places=2)
        # >=3★ 为 3,4,5,6 共 4/7 = 57.1%
        self.assertEqual(最新["三星期望达成率"], 57.1)

        # 今日统计与战报服务同步聚合
        今日夜 = 今日统计.读取今日夜世界(self.库, self.机器人)
        self.assertEqual(今日夜.场次, 7)
        self.assertEqual(今日夜.平均星数, 3.0)
        self.assertEqual(今日夜.三星期望达成率, 57.1)
        self.assertEqual(今日夜.星数分布["6"], 1)
        self.assertEqual(今日夜.摧毁率分布["200%"], 1)

        夜战报 = 战报服务(self.库).获取夜世界战绩(self.机器人)
        self.assertEqual(夜战报.完成场次, 7)
        self.assertEqual(夜战报.平均星数, 3.0)
        self.assertEqual(夜战报.三星期望达成率, 57.1)
        self.assertEqual(夜战报.统计口径, "夜世界2.0星数摧毁率")

    def test_夜世界1星不输出误导性100胜率(self):
        任务, 上下文 = self._构造任务与上下文(1, 55, "未知")
        帧 = np.zeros((600, 800, 3), dtype=np.uint8)
        self.assertTrue(
            任务.记录战斗结果(上下文, 帧, 结算页已复核=True, 战斗世界="夜世界")
        )

        日志列表 = [str(c.args[0]) for c in 上下文.置脚本状态.call_args_list]
        汇总日志 = "\n".join(日志列表)
        self.assertIn("夜世界战绩：本次 1★ 55%", 汇总日志)
        self.assertIn("≥3★ 占比 0.0%", 汇总日志)
        self.assertNotIn("当前胜率：100", 汇总日志)
        self.assertNotIn("100.0%", 汇总日志)

        最新 = self.库.获取最新完整状态(self.机器人).状态数据["夜世界战斗胜率"]
        self.assertIsNone(最新["胜率"])
        self.assertEqual(最新["三星期望达成率"], 0.0)
        self.assertEqual(最新["星数分布"]["1"], 1)

    def test_主世界胜率统计零回归(self):
        帧 = np.zeros((600, 800, 3), dtype=np.uint8)
        for 星数, 摧毁率, 结果 in [(2, 72, "胜利"), (0, 38, "失败")]:
            任务, 上下文 = self._构造任务与上下文(星数, 摧毁率, 结果)
            self.assertTrue(
                任务.记录战斗结果(上下文, 帧, 结算页已复核=True, 战斗世界="主世界")
            )
            日志 = "\n".join(str(c.args[0]) for c in 上下文.置脚本状态.call_args_list)
            self.assertIn("当前胜率：", 日志)

        主统计 = self.库.获取最新完整状态(self.机器人).状态数据["战斗胜率"]
        self.assertEqual(主统计["完成场次"], 2)
        self.assertEqual(主统计["胜场"], 1)
        self.assertEqual(主统计["负场"], 1)
        self.assertEqual(主统计["胜率"], 50.0)
        今日 = 今日统计.读取今日(self.库, self.机器人)
        self.assertEqual(今日.场次, 2)
        self.assertEqual(今日.胜, 1)
        self.assertEqual(今日.负, 1)

    def test_夜世界双阶段真实样本200回放落入6星及单双阶段星数折算(self):
        import cv2
        from 模块.检测.OCR识别器 import 安全OCR引擎

        样本路径 = Path(__file__).resolve().parent / "回放样本" / "night_200_result_20261127_195602.png"
        原图 = cv2.imdecode(np.fromfile(str(样本路径), dtype=np.uint8), cv2.IMREAD_COLOR)
        self.assertIsNotNone(原图)
        if 原图.shape[:2] != (600, 800):
            原图 = cv2.resize(原图, (800, 600), interpolation=cv2.INTER_AREA)

        # 走真实 OCR + 识别结算帧 + 识别星数 + 记录战斗结果完整链路
        任务 = 等待战斗结束并回营任务.__new__(等待战斗结束并回营任务)
        任务.ocr引擎 = 安全OCR引擎()
        任务._画面仍在战斗 = Mock(return_value=False)
        任务.保存战斗结果截图 = Mock()
        任务.更新战斗学习 = Mock(return_value={})
        任务.生成战斗诊断 = Mock(return_value="夜世界200%真实回放")
        上下文 = SimpleNamespace(
            数据库=self.库,
            机器人标志=self.机器人,
            置脚本状态=Mock(),
            本场实时摧毁率=40,
            本场最高实时摧毁率=40,
            本场目标战利品={},
            英雄技能状态={},
        )
        self.assertTrue(等待战斗结束并回营任务.检测两阶段银星证据(原图))
        self.assertTrue(
            任务.记录战斗结果(上下文, 原图, 结算页已复核=True, 战斗世界="夜世界")
        )

        最新 = self.库.获取最新完整状态(self.机器人).状态数据["夜世界战斗胜率"]
        self.assertEqual(最新["最近摧毁率"], 200)
        self.assertEqual(最新["最近星数"], 6)
        self.assertEqual(最新["星数分布"]["6"], 1)
        self.assertEqual(最新["摧毁率分布"]["200%"], 1)

        # 补充验证 101~199% 有银星证据时单阶段 1/2 银星折算为 4/5★，以及 <=100% 保持 0~3★
        帧 = np.zeros((600, 800, 3), dtype=np.uint8)
        银星帧 = self._构造银星帧()
        for 识别星数, 摧毁率, 期望星数, 测试帧 in [
            (1, 150, 4, 银星帧),
            (2, 180, 5, 银星帧),
            (2, 88, 2, 帧),
            (3, 100, 3, 帧),
        ]:
            t, c = self._构造任务与上下文(识别星数, 摧毁率, "未知")
            self.assertTrue(
                t.记录战斗结果(c, 测试帧, 结算页已复核=True, 战斗世界="夜世界")
            )
            状态 = self.库.获取最新完整状态(self.机器人).状态数据["夜世界战斗胜率"]
            self.assertEqual(状态["最近星数"], 期望星数)

        最终 = self.库.获取最新完整状态(self.机器人).状态数据["夜世界战斗胜率"]
        self.assertEqual(最终["星数分布"]["6"], 1)
        self.assertEqual(最终["星数分布"]["5"], 1)
        self.assertEqual(最终["星数分布"]["4"], 1)
        self.assertEqual(最终["星数分布"]["3"], 1)
        self.assertEqual(最终["星数分布"]["2"], 1)
        self.assertEqual(最终["摧毁率分布"]["200%"], 1)
        self.assertEqual(最终["摧毁率分布"]["101-199%"], 2)
        self.assertEqual(最终["摧毁率分布"]["100%"], 1)
        self.assertEqual(最终["摧毁率分布"]["50-99%"], 1)

    @staticmethod
    def _构造银星帧() -> np.ndarray:
        """构造在三角星位带有第二阶段银星像素特征的 800x600 测试帧。"""
        import cv2

        帧 = np.zeros((600, 800, 3), dtype=np.uint8)
        cv2.circle(帧, (round(800 * 0.388), round(600 * 0.300)), 28, (235, 235, 235), -1)
        return 帧

    def test_夜世界双阶段折算需银星证据或200门槛防误读145放大(self):
        # 1) 纯折算规则校验
        self.assertEqual(
            等待战斗结束并回营任务.折算夜世界双阶段星数(2, 145, 有银星证据=False), 2
        )
        self.assertEqual(
            等待战斗结束并回营任务.折算夜世界双阶段星数(2, 145, 有银星证据=True), 5
        )
        self.assertEqual(
            等待战斗结束并回营任务.折算夜世界双阶段星数(3, 200, 有银星证据=False), 6
        )

        # 2) 记录战斗结果端到端校验（无银星帧 vs 银星帧 vs 200% 门槛）
        无银星帧 = np.zeros((600, 800, 3), dtype=np.uint8)
        银星帧 = self._构造银星帧()
        self.assertFalse(等待战斗结束并回营任务.检测两阶段银星证据(无银星帧))
        self.assertTrue(等待战斗结束并回营任务.检测两阶段银星证据(银星帧))

        for 识别星数, 摧毁率, 测试帧, 期望星数 in [
            (2, 145, 无银星帧, 2),
            (2, 145, 银星帧, 5),
            (3, 200, 无银星帧, 6),
        ]:
            任务, 上下文 = self._构造任务与上下文(识别星数, 摧毁率, "未知")
            self.assertTrue(
                任务.记录战斗结果(上下文, 测试帧, 结算页已复核=True, 战斗世界="夜世界")
            )
            最新 = self.库.获取最新完整状态(self.机器人).状态数据["夜世界战斗胜率"]
            self.assertEqual(最新["最近星数"], 期望星数)

    def test_旧库夜世界战斗胜率迁移后首场均值不爆表(self):
        # 预置旧版夜世界战斗胜率（有累计星数/累计摧毁率/识别场次，但无分布字段与新口径）
        self.库.更新状态(
            self.机器人,
            "夜世界战斗胜率",
            {
                "完成场次": 10,
                "识别场次": 10,
                "胜场": 8,
                "负场": 2,
                "累计星数": 20,
                "累计摧毁率": 950,
            },
        )
        帧 = np.zeros((600, 800, 3), dtype=np.uint8)
        任务, 上下文 = self._构造任务与上下文(2, 70, "未知")
        self.assertTrue(
            任务.记录战斗结果(上下文, 帧, 结算页已复核=True, 战斗世界="夜世界")
        )

        最新 = self.库.获取最新完整状态(self.机器人).状态数据["夜世界战斗胜率"]
        self.assertEqual(最新["统计口径"], "夜世界2.0星数摧毁率")
        self.assertTrue(0.0 <= 最新["平均星数"] <= 6.0, 最新["平均星数"])
        self.assertTrue(0.0 <= 最新["平均摧毁率"] <= 200.0, 最新["平均摧毁率"])
        self.assertEqual(最新["平均星数"], 2.0)
        self.assertEqual(最新["平均摧毁率"], 70.0)
        self.assertEqual(最新["星数分布"]["2"], 1)
        self.assertEqual(最新["摧毁率分布"]["50-99%"], 1)
        self.assertEqual(最新["旧口径迁移记录"]["识别场次"], 10)
        self.assertEqual(最新["旧口径迁移记录"]["累计星数"], 20)
        self.assertEqual(最新["旧口径迁移记录"]["累计摧毁率"], 950)


if __name__ == "__main__":
    unittest.main()


class 夜世界本场进入第二段证据测试(unittest.TestCase):
    """rc182 实机：两段合计 120% 但银星模板漏检，旧逻辑记成 1★；本场确已打到第二段应折算为 3★。"""

    setUp = 夜世界20统计口径测试.setUp
    tearDown = 夜世界20统计口径测试.tearDown
    _构造任务与上下文 = 夜世界20统计口径测试._构造任务与上下文

    def test_进入第二段标志作为两段折算证据(self):
        帧 = np.zeros((600, 800, 3), dtype=np.uint8)
        for 已进入第二场, 期望星数 in ((True, 3), (False, 1)):
            任务, 上下文 = self._构造任务与上下文(0, 120, "未知")
            上下文._夜世界本场已进入第二场 = 已进入第二场
            self.assertTrue(任务.记录战斗结果(上下文, 帧, 结算页已复核=True, 战斗世界="夜世界"))
            最新 = self.库.获取最新完整状态(self.机器人).状态数据["夜世界战斗胜率"]
            self.assertEqual(最新["最近星数"], 期望星数, 已进入第二场)

    def test_下兵第一段重置第二段标志(self):
        import importlib
        import inspect

        下兵类 = importlib.import_module("任务流程.夜世界.夜世界打鱼.下兵").下兵
        源码 = inspect.getsource(下兵类.执行)
        self.assertIn('self.上下文._夜世界本场已进入第二场 = bool(getattr(self, "第二场", False))', 源码)
