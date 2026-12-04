"""rc182 实机：夜世界刷墙命中安全护栏后冷却，下一轮跳过刷墙继续正常打鱼，不再无限撞护栏。"""
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from 数据库.任务数据库 import 机器人设置
from 线程.自动化机器人 import 自动化机器人
from tests.test_night_wall_rc176 import _造上下文


class 夜世界刷墙安全中止冷却测试(unittest.TestCase):
    def _造机器人(self):
        bot = 自动化机器人.__new__(自动化机器人)
        bot.机器人标志 = "robot_1"
        bot.停止事件 = threading.Event()
        bot.数据库 = MagicMock()
        bot.数据库.获取机器人设置.return_value = 机器人设置(
            是否刷夜世界=True,
            资源打满后动作="继续打鱼",
            夜世界满仓自动刷墙=True,
            夜世界满仓防空跑=False,
        )
        return bot

    def _跑一轮(self, bot, ctx, 刷墙调用, 进攻调用):
        class 假刷墙安全中止:
            def __init__(self, 上下文, **kwargs):
                刷墙调用.append(kwargs)
                self.已升级块数 = 0
                self.安全中止 = True

            def 执行(self):
                return False

        class 假打鱼:
            def __init__(self, 上下文):
                pass

            def 执行(self):
                进攻调用.append(1)
                bot.停止事件.set()
                return True

        with (
            patch("线程.自动化机器人.到夜世界任务", return_value=SimpleNamespace(执行=lambda: True)),
            patch("线程.自动化机器人.收集资源任务", return_value=SimpleNamespace(执行=lambda: True)),
            patch("线程.自动化机器人.更新夜世界资源状态任务", return_value=SimpleNamespace(执行=lambda: True)),
            patch("线程.自动化机器人.升级夜世界城墙任务", 假刷墙安全中止),
            patch("线程.自动化机器人.收集圣水车任务", return_value=SimpleNamespace(执行=lambda: True, _本轮未发现可收集圣水车=False)),
            patch("线程.自动化机器人.夜世界打鱼任务", 假打鱼),
            patch.object(bot, "_断线时恢复游戏连接", return_value=True),
        ):
            return bot._执行夜世界刷资源计划(ctx, SimpleNamespace(执行=lambda: True))

    def test_安全中止后冷却期内跳过刷墙并继续打鱼(self):
        bot = self._造机器人()
        ctx = _造上下文()
        ctx.数据库.获取最新完整状态.return_value = SimpleNamespace(
            状态数据={"夜世界资源": {"金币": 6_050_000, "圣水": 6_500_000, "识别成功": True}}
        )
        ctx.数据库.获取近期夜世界资源峰值.return_value = {"金币": 6_500_000, "圣水": 6_500_000}
        刷墙调用, 进攻调用 = [], []

        self.assertFalse(self._跑一轮(bot, ctx, 刷墙调用, 进攻调用))
        self.assertEqual(len(刷墙调用), 1)
        self.assertEqual(进攻调用, [])
        self.assertGreater(ctx._夜世界刷墙安全中止冷却至, 0)

        # 第二轮：恢复流程已清掉页面恢复失败/刷墙安全中止，冷却仍在
        ctx.页面恢复失败 = False
        ctx.刷墙安全中止 = False
        self._跑一轮(bot, ctx, 刷墙调用, 进攻调用)
        self.assertEqual(len(刷墙调用), 1, "冷却期内不得再次打开建造菜单刷墙")
        self.assertEqual(进攻调用, [1])
        self.assertTrue(any("安全中止冷却中" in 行 for 行 in ctx.状态日志))

    def test_冷却过期后恢复刷墙(self):
        bot = self._造机器人()
        ctx = _造上下文()
        ctx._夜世界刷墙安全中止冷却至 = 0.0
        ctx.数据库.获取最新完整状态.return_value = SimpleNamespace(
            状态数据={"夜世界资源": {"金币": 6_050_000, "圣水": 6_500_000, "识别成功": True}}
        )
        ctx.数据库.获取近期夜世界资源峰值.return_value = {"金币": 6_500_000, "圣水": 6_500_000}
        刷墙调用, 进攻调用 = [], []
        self._跑一轮(bot, ctx, 刷墙调用, 进攻调用)
        self.assertEqual(len(刷墙调用), 1)


if __name__ == "__main__":
    unittest.main()
