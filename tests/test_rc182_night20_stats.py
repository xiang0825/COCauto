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


if __name__ == "__main__":
    unittest.main()
