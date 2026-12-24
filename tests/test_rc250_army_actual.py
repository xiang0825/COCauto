"""rc250：阵容战绩按兵栏里真实的军队记，不按「选了哪套」记。

12/14~12/17 这台 16 本号：战斗档案里纯飞龙闪电实打 23 场均星 1.04，学习里却是
0.58；巨人法师地面一场没真打过，学习里有 15 场。选中的那套配不出来时，游戏里
还是上一套军队，战绩却记到了新选的那套上。
"""

import unittest
from unittest.mock import patch

from 模块.学习 import 配兵探索


class 认实际阵容测试(unittest.TestCase):
    def test_实机三种军队都认得出(self):
        认 = 配兵探索.按实际兵种认阵容
        self.assertEqual(认("气球兵x24+雷龙x6+弓箭女皇+野蛮人之王+飞盾战神"), "闪电雷龙空军")
        self.assertEqual(认("飞龙x12+气球兵x12+大守护者"), "纯飞龙闪电")
        self.assertEqual(认("飞龙x10+气球兵x20+大守护者+弓箭女皇"), "飞龙气球狂暴")

    def test_攻城和英雄不影响(self):
        self.assertEqual(
            配兵探索.按实际兵种认阵容("飞龙x10+气球兵x20+攻城气球+大守护者"), "飞龙气球狂暴"
        )

    def test_对不上或没认出返回空(self):
        self.assertIsNone(配兵探索.按实际兵种认阵容("戈仑石人x10"))
        self.assertEqual(配兵探索.按实际兵种认阵容("野蛮人x50"), "全野蛮人")      # rc385 起低本有这一套
        self.assertIsNone(配兵探索.按实际兵种认阵容(""))
        self.assertIsNone(配兵探索.按实际兵种认阵容("大守护者+弓箭女皇"))

    def test_限定候选时只在候选里找(self):
        self.assertIsNone(
            配兵探索.按实际兵种认阵容("飞龙x12+气球兵x12", ["闪电雷龙空军", "飞龙气球狂暴"])
        )


class 记本场测试(unittest.TestCase):
    def _记(self, 选中, 签名, 已有=None):
        仓 = {"态": 已有 or {}}
        with patch.object(配兵探索, "读取探索状态", lambda 库: 仓["态"]), \
             patch.object(配兵探索, "保存探索状态", lambda 库, 态: 仓.update(态=态)):
            说明 = 配兵探索.记录本场阵容战果(None, "主世界", 选中, 签名, 星数=1, 摧毁率=55.0)
        return 说明, 仓["态"]

    def test_配出来了照常记(self):
        说明, 态 = self._记("闪电雷龙空军", "气球兵x24+雷龙x6+弓箭女皇")
        self.assertEqual(说明, "")
        self.assertEqual(态["主世界"]["阵容统计"]["闪电雷龙空军"]["场次"], 1)

    def test_没配出来记到实际那套并记一次配不出(self):
        说明, 态 = self._记("巨人法师地面", "飞龙x12+气球兵x12+大守护者")
        self.assertIn("实际打的是【纯飞龙闪电】", 说明)
        统计 = 态["主世界"]["阵容统计"]
        self.assertEqual(统计["纯飞龙闪电"]["场次"], 1)
        self.assertNotIn("巨人法师地面", 统计)
        self.assertEqual(态["主世界"]["配不出"]["巨人法师地面"]["次数"], 1)

    def test_兵栏没认出这场不记(self):
        说明, 态 = self._记("纯飞龙闪电", "")
        self.assertIn("不记入", 说明)
        self.assertEqual((态.get("主世界") or {}).get("阵容统计") or {}, {})

    def test_夜世界不核对(self):
        仓 = {"态": {}}
        with patch.object(配兵探索, "读取探索状态", lambda 库: 仓["态"]), \
             patch.object(配兵探索, "保存探索状态", lambda 库, 态: 仓.update(态=态)):
            配兵探索.记录本场阵容战果(None, "夜世界", "野蛮人加农炮", None, 星数=3, 摧毁率=100.0)
        self.assertEqual(仓["态"]["夜世界"]["阵容统计"]["野蛮人加农炮"]["场次"], 1)


class 配不出先不选测试(unittest.TestCase):
    def test_两次配不出就先跳过_换下一套探索(self):
        态 = {}
        候选 = ["巨人法师地面", "纯飞龙闪电"]
        self.assertEqual(配兵探索.选择当前阵容(态, "主世界", 候选)["阵容名"], "巨人法师地面")
        配兵探索.记录配不出(态, "主世界", "巨人法师地面")
        self.assertEqual(配兵探索.选择当前阵容(态, "主世界", 候选)["阵容名"], "巨人法师地面")
        配兵探索.记录配不出(态, "主世界", "巨人法师地面")
        self.assertEqual(配兵探索.选择当前阵容(态, "主世界", 候选)["阵容名"], "纯飞龙闪电")

    def test_三天后再给机会(self):
        态 = {}
        配兵探索.记录配不出(态, "主世界", "巨人法师地面", 现在=0)
        配兵探索.记录配不出(态, "主世界", "巨人法师地面", 现在=0)
        self.assertEqual(配兵探索.配不出的阵容(态, "主世界", 现在=3600), {"巨人法师地面"})
        self.assertEqual(配兵探索.配不出的阵容(态, "主世界", 现在=4 * 86400), set())

    def test_全都配不出就不排除(self):
        态 = {}
        for _ in range(2):
            配兵探索.记录配不出(态, "主世界", "巨人法师地面")
        self.assertEqual(配兵探索.选择当前阵容(态, "主世界", ["巨人法师地面"])["阵容名"], "巨人法师地面")


if __name__ == "__main__":
    unittest.main()
