"""主世界每日拿满星级奖励（main_star_bonus）：倒计时解析、开箱计数、上限、拿星模式开关。"""
import pathlib
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import cv2

from 任务流程.日常 import 主世界星级奖励 as 星级
from 任务流程.日常 import 日常公共
from 数据库.任务数据库 import 任务计划定义映射, 机器人设置, 默认任务计划顺序

根目录 = pathlib.Path(__file__).resolve().parents[1]
模式页样本 = 根目录 / "tests" / "回放样本" / "16比9" / "battle_mode_menu_grey_ranked_20261211.jpg"


class 假数据库:
    def __init__(self):
        self.状态 = {}

    def 获取最新完整状态(self, 标志):
        return SimpleNamespace(状态数据=dict(self.状态))

    def 更新状态(self, 标志, 类型, 数据):
        self.状态[类型] = 数据


def 构造(每场开箱=(0,), 战斗成功=True, 模式页倒计时秒=None, **设置项):
    上下文 = SimpleNamespace(
        机器人标志="t", 数据库=假数据库(), 设置=机器人设置(**设置项),
        置脚本状态=Mock(), 脚本延时=Mock(), 请求任务计划等待=Mock(),
        _主世界胜利之星宝箱次数=0, _军队未满待机=False,
    )
    开箱 = list(每场开箱)
    记录 = {"n": 0, "拿星模式": []}

    class 假打鱼:
        def __init__(self, 上下文_):
            pass

        def 执行(self):
            记录["拿星模式"].append(上下文._拿星模式)
            增量 = 开箱[min(记录["n"], len(开箱) - 1)]
            记录["n"] += 1
            上下文._主世界胜利之星宝箱次数 += 增量
            if 模式页倒计时秒 is not None and 记录["n"] == 1:
                星级.记录模式页读数(上下文, [[None, f"下次奖励倒计时：{模式页倒计时秒 // 3600}小时5分钟", 0.9]])
            return 战斗成功

    任务 = 星级.主世界星级奖励任务.__new__(星级.主世界星级奖励任务)
    任务.上下文, 任务.数据库, 任务.机器人标志 = 上下文, 上下文.数据库, "t"
    任务.主世界打鱼任务类 = 假打鱼
    return 任务, 上下文, 记录


class 倒计时解析测试(unittest.TestCase):
    def test_解析小时分钟(self):
        self.assertEqual(
            星级.解析冷却秒([[None, "胜利之星奖励", 1], [None, "下次奖励倒计时：8小时22分钟", 1]]),
            (True, 8 * 3600 + 22 * 60),
        )

    def test_只有标题没有倒计时(self):
        self.assertEqual(星级.解析冷却秒([[None, "胜利之星奖励", 1]]), (True, None))
        self.assertEqual(星级.解析冷却秒([]), (False, None))

    @unittest.skipUnless(模式页样本.exists(), "缺少模式页样本")
    def test_实机模式页真实OCR读到倒计时(self):
        from 模块.检测.OCR识别器 import 安全OCR引擎

        图 = cv2.resize(cv2.imread(str(模式页样本)), (800, 600))
        x1, y1, x2, y2 = 星级.模式页星级OCR区域
        结果 = 安全OCR引擎()(图[y1:y2, x1:x2])
        结果 = 结果[0] if isinstance(结果, tuple) else 结果
        看到, 秒 = 星级.解析冷却秒(结果)
        self.assertTrue(看到)
        self.assertEqual(秒, 8 * 3600 + 22 * 60)


class 任务流程测试(unittest.TestCase):
    def test_打到开箱为止且期间开启拿星模式(self):
        任务, 上下文, 记录 = 构造(每场开箱=(0, 0, 1))
        self.assertTrue(任务.执行())
        self.assertEqual(记录["n"], 3)
        self.assertEqual(记录["拿星模式"], [True, True, True])
        self.assertFalse(上下文._拿星模式)
        self.assertTrue(任务.今日已完成())

    def test_模式页读到倒计时立即完成并按倒计时等待(self):
        任务, 上下文, 记录 = 构造(模式页倒计时秒=8 * 3600)
        self.assertTrue(任务.执行())
        self.assertEqual(记录["n"], 1)
        等待秒 = 上下文.请求任务计划等待.call_args[0][0]
        self.assertGreater(等待秒, 7.9 * 3600)

    def test_达到每日上限停止(self):
        任务, 上下文, 记录 = 构造(主世界星级奖励每日最多场次=2)
        self.assertTrue(任务.执行())
        self.assertEqual(记录["n"], 2)

    def test_战斗失败返回失败(self):
        任务, _, _ = 构造(战斗成功=False)
        self.assertEqual(任务.打一场(), "失败")

    def test_跨日重置但保留冷却截止(self):
        任务, 上下文, _ = 构造()
        日常公共.写入任务记录(上下文.数据库, "t", 星级.任务键,
                         {"日期": "2000-01-01", "场次": 9, "宝箱": 1, "冷却截止": time.time() + 600})
        记录 = 任务.读取今日记录()
        self.assertEqual((记录["场次"], 记录["宝箱"]), (0, 0))
        self.assertTrue(任务.今日已完成())


class 注册测试(unittest.TestCase):
    def test_任务注册在主世界刷资源之前且默认关闭(self):
        self.assertIn("main_star_bonus", 任务计划定义映射)
        self.assertLess(默认任务计划顺序.index("main_star_bonus"), 默认任务计划顺序.index("main_resource"))
        self.assertFalse(机器人设置().是否主世界星级奖励)

    def test_拿星模式覆盖生效玩法(self):
        from 任务流程.军队配置.阵容预设 import 生效玩法

        设置 = 机器人设置()
        self.assertEqual(生效玩法(设置, SimpleNamespace(_拿星模式=True)), (True, "稳健三星"))
        self.assertEqual(生效玩法(设置, SimpleNamespace(_拿星模式=False)), 生效玩法(设置))

    def test_拿星模式不提前撤退(self):
        from 任务流程.主世界打鱼 import 提前撤退

        适用, 原因 = 提前撤退.适用本场(SimpleNamespace(设置=机器人设置(), _拿星模式=True))
        self.assertFalse(适用)
        self.assertIn("稳健三星", 原因)


if __name__ == "__main__":
    unittest.main()
