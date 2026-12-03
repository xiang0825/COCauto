import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np

from 任务流程.夜世界.升级夜世界城墙 import 升级夜世界城墙任务
from 任务流程.夜世界.夜世界打鱼.打开进攻页面任务 import 打开进攻页面
from 任务流程.夜世界.收集圣水车 import 收集圣水车任务
from 任务流程.夜世界.更新夜世界账号资源状态 import 更新夜世界资源状态任务
from 工具包.工具函数 import (
    夜世界单项资源合理上限,
    夜世界资源满仓状态,
    推断夜世界储存参考上限,
    是否夜世界资源打满,
)
from 数据库.任务数据库 import 任务数据库, 机器人设置
from 线程.自动化机器人 import 自动化机器人


def _ocr项(x1, y1, x2, y2, 文本, 置信度=0.95):
    return [[[x1, y1], [x2, y1], [x2, y2], [x1, y2]], 文本, 置信度]


def _造上下文(**覆盖):
    ctx = SimpleNamespace(
        机器人标志="robot_test",
        停止事件=threading.Event(),
        数据库=MagicMock(),
        op=MagicMock(),
        ocr引擎=MagicMock(),
        模板识别=MagicMock(),
        鼠标=None,
        点击记录=[],
        滑动记录=[],
        状态日志=[],
        心跳记录=[],
        页面恢复失败=False,
        任务计划等待秒=5.0,
        _任务计划等待原因="",
        _资源计划已打满=False,
    )
    ctx.op.获取屏幕图像cv.return_value = np.zeros((600, 800, 3), dtype=np.uint8)
    ctx.置脚本状态 = lambda msg, *a, **kw: ctx.状态日志.append(str(msg))
    ctx.脚本延时 = lambda ms: None
    ctx.保活心跳 = lambda reason="": ctx.心跳记录.append(str(reason))
    ctx.点击 = lambda x, y, 延时=0, 是否精确点击=False: (
        ctx.点击记录.append((int(x), int(y))) or True
    )
    ctx.点击已确认安全按钮 = lambda x, y, 延时=0: (
        ctx.点击记录.append((int(x), int(y))) or True
    )
    ctx.滑动屏幕 = lambda p1, p2: ctx.滑动记录.append((p1, p2))
    ctx.识别点击画面 = lambda 强制=True: SimpleNamespace(
        页面="夜世界主页", 世界="夜世界", 可信度=0.95
    )
    for k, v in 覆盖.items():
        setattr(ctx, k, v)
    return ctx


class TestNightWorldCapacityAndDB(unittest.TestCase):
    def test_历史峰值排除高本账号路过低档位误判满仓(self):
        # BH10 账号历史上到过 6.5M，当前路过 3.5M/3.5M 不应判满仓
        资源 = {"金币": 3_500_000, "圣水": 3_500_000, "识别成功": True}
        峰值 = {"金币": 6_500_000, "圣水": 6_500_000}
        self.assertFalse(是否夜世界资源打满(资源, 模式="夜世界", 历史峰值=峰值))
        状态 = 夜世界资源满仓状态(资源, 历史峰值=峰值)
        self.assertFalse(状态["任一满仓"])
        self.assertFalse(状态["双满仓"])

    def test_单边满仓识别与OCR失败越界均fail_closed(self):
        峰值 = {"金币": 6_500_000, "圣水": 6_500_000}
        单金满 = 夜世界资源满仓状态(
            {"金币": 6_480_000, "圣水": 2_100_000, "识别成功": True},
            历史峰值=峰值,
        )
        self.assertTrue(单金满["金币满仓"])
        self.assertFalse(单金满["圣水满仓"])
        self.assertTrue(单金满["任一满仓"])
        self.assertFalse(单金满["双满仓"])

        # OCR 失败与 8 位数越界（如 17,159,383）必须 fail-closed
        self.assertFalse(
            夜世界资源满仓状态(
                {"金币": 6_500_000, "圣水": 6_500_000, "识别成功": False},
                历史峰值=峰值,
            )["任一满仓"]
        )
        self.assertFalse(
            夜世界资源满仓状态(
                {"金币": 2_303_821, "圣水": 17_159_383, "识别成功": True},
                历史峰值=峰值,
            )["任一满仓"]
        )
        self.assertEqual(
            推断夜世界储存参考上限(
                {"金币": 2_303_821, "圣水": 17_159_383, "识别成功": True}
            ),
            {},
        )

    def test_数据库新配置默认开启且夜世界峰值过滤超上限异常值(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = 任务数据库(str(Path(tmp) / "test.db"))
            默认 = 机器人设置()
            self.assertFalse(默认.夜世界满仓自动刷墙)
            self.assertTrue(默认.夜世界满仓防空跑)

            db.保存机器人设置("robot_1", 默认)
            读取 = db.获取机器人设置("robot_1")
            self.assertFalse(读取.夜世界满仓自动刷墙)
            self.assertTrue(读取.夜世界满仓防空跑)

            db.更新状态(
                "robot_1",
                "夜世界资源",
                {"金币": 6_500_000, "圣水": 3_800_000, "识别成功": True},
            )
            db.更新状态(
                "robot_1",
                "夜世界资源",
                {"金币": 2_300_000, "圣水": 17_159_383, "识别成功": True},
            )
            峰值 = db.获取近期夜世界资源峰值("robot_1")
            self.assertEqual(峰值["金币"], 6_500_000)
            self.assertEqual(峰值["圣水"], 3_800_000)


class TestNightWorldWallUpgrade(unittest.TestCase):
    def test_夜世界刷墙遇宝石和购买危险词严格拦截不点击(self):
        ctx = _造上下文()
        任务 = 升级夜世界城墙任务(ctx, 最大升级块数=1)
        # 按钮区域内含“立即完成/宝石”，必须被 定位安全升级按钮 拦截
        危险OCR = [
            _ocr项(320, 360, 460, 390, "城墙（8级）"),
            _ocr项(420, 415, 510, 445, "金币 2000000"),
            _ocr项(430, 490, 510, 520, "立即完成"),
            _ocr项(435, 525, 505, 550, "使用宝石 250"),
        ]
        任务.执行OCR识别 = MagicMock(return_value=危险OCR)
        self.assertFalse(任务._升级已选中夜世界城墙(优先货币="金币"))
        self.assertTrue(任务.安全中止)
        self.assertEqual(ctx.点击记录, [])

    def test_夜世界刷墙支持金币和圣水双货币并通过安全校验(self):
        ctx = _造上下文()
        任务 = 升级夜世界城墙任务(ctx, 最大升级块数=1, 优先货币="圣水")
        面板OCR = [
            _ocr项(320, 360, 460, 390, "城墙（9级）"),
            _ocr项(410, 420, 510, 450, "金币 4000000"),
            _ocr项(430, 495, 500, 525, "升级"),
            _ocr项(545, 420, 645, 450, "圣水 4000000"),
            _ocr项(565, 495, 635, 525, "升级"),
        ]
        # 第一次返回墙体面板，第二次返回已升级后的墙体面板（9级->10级）
        升级后OCR = [
            _ocr项(320, 360, 460, 390, "城墙（10级）"),
        ]
        任务.执行OCR识别 = MagicMock(side_effect=[面板OCR, 升级后OCR])
        self.assertTrue(任务._升级已选中夜世界城墙(优先货币="圣水"))
        # 应优先点击右侧圣水升级按钮 (600, 510)
        self.assertEqual(len(ctx.点击记录), 1)
        self.assertGreaterEqual(ctx.点击记录[0][0], 528)

    def test_建造菜单滚动查找每轮调用保活心跳防超时(self):
        ctx = _造上下文()
        任务 = 升级夜世界城墙任务(ctx, 最大升级块数=1)
        菜单页1 = [_ocr项(620, 20, 740, 45, "建筑和英雄"), _ocr项(620, 120, 720, 150, "加农炮")]
        菜单页2 = [_ocr项(620, 20, 740, 45, "建筑和英雄"), _ocr项(620, 180, 720, 210, "防空火炮")]
        菜单页3 = [
            _ocr项(620, 20, 740, 45, "建筑和英雄"),
            _ocr项(620, 220, 720, 250, "城墙 ×20"),
            _ocr项(620, 252, 720, 275, "2000000"),
        ]
        任务._识别建造菜单 = MagicMock(side_effect=[菜单页1, 菜单页2, 菜单页3, []])
        self.assertTrue(任务.通过建造菜单选中夜世界城墙())
        # 3 轮迭代应至少保活 3 次心跳，并滑动 2 次
        self.assertGreaterEqual(len(ctx.心跳记录), 3)
        self.assertEqual(len(ctx.滑动记录), 2)


class TestNightWorldSchedulingAntiIdle(unittest.TestCase):
    def _造机器人(self, **设置覆盖):
        bot = 自动化机器人.__new__(自动化机器人)
        bot.机器人标志 = "robot_1"
        bot.停止事件 = threading.Event()
        设置 = 机器人设置(**设置覆盖)
        bot.数据库 = MagicMock()
        bot.数据库.获取机器人设置.return_value = 设置
        return bot

    def test_单边满仓触发刷墙消耗后继续正常打鱼(self):
        bot = self._造机器人(
            是否刷夜世界=True,
            资源打满后动作="继续打鱼",
            夜世界满仓自动刷墙=True,
            夜世界满仓防空跑=True,
        )
        ctx = _造上下文()
        ctx.设置 = bot.设置
        状态序列 = [
            SimpleNamespace(
                状态数据={
                    "夜世界资源": {"金币": 6_490_000, "圣水": 2_000_000, "识别成功": True}
                }
            ),
            SimpleNamespace(
                状态数据={
                    "夜世界资源": {"金币": 2_490_000, "圣水": 2_000_000, "识别成功": True}
                }
            ),
        ]
        ctx.数据库.获取最新完整状态.side_effect = 状态序列
        ctx.数据库.获取近期夜世界资源峰值.return_value = {
            "金币": 6_500_000,
            "圣水": 6_500_000,
        }

        刷墙调用 = []
        进攻调用 = []

        class 假刷墙:
            def __init__(self, 上下文, **kwargs):
                刷墙调用.append(kwargs)
                self.已升级块数 = 1

            def 执行(self):
                return True

        class 假打鱼:
            def __init__(self, 上下文):
                pass

            def 执行(self):
                进攻调用.append(1)
                bot.停止事件.set()
                return True

        检测登录 = SimpleNamespace(执行=lambda: True)
        with (
            patch("线程.自动化机器人.到夜世界任务", return_value=SimpleNamespace(执行=lambda: True)),
            patch("线程.自动化机器人.收集资源任务", return_value=SimpleNamespace(执行=lambda: True)),
            patch("线程.自动化机器人.更新夜世界资源状态任务", return_value=SimpleNamespace(执行=lambda: True)),
            patch("线程.自动化机器人.升级夜世界城墙任务", 假刷墙),
            patch("线程.自动化机器人.收集圣水车任务", return_value=SimpleNamespace(执行=lambda: True, _本轮未发现可收集圣水车=False)),
            patch("线程.自动化机器人.夜世界打鱼任务", 假打鱼),
            patch.object(bot, "_断线时恢复游戏连接", return_value=True),
        ):
            bot._执行夜世界刷资源计划(ctx, 检测登录)

        self.assertEqual(len(刷墙调用), 1)
        self.assertEqual(刷墙调用[0]["优先货币"], "金币")
        self.assertEqual(len(进攻调用), 1)

    def test_双满仓且无工人或刷墙失败时跳过夜世界进攻绝不空跑(self):
        bot = self._造机器人(
            是否刷夜世界=True,
            资源打满后动作="继续打鱼",
            夜世界满仓自动刷墙=True,
            夜世界满仓防空跑=True,
        )
        ctx = _造上下文()
        ctx.设置 = bot.设置
        ctx.数据库.获取最新完整状态.return_value = SimpleNamespace(
            状态数据={
                "夜世界资源": {"金币": 6_500_000, "圣水": 6_500_000, "识别成功": True}
            }
        )
        ctx.数据库.获取近期夜世界资源峰值.return_value = {
            "金币": 6_500_000,
            "圣水": 6_500_000,
        }

        进攻调用 = []

        class 假刷墙无工人:
            def __init__(self, 上下文, **kwargs):
                self.已升级块数 = 0
                self.无可用建筑大师 = True

            def 执行(self):
                return False

        class 假打鱼:
            def __init__(self, 上下文):
                pass

            def 执行(self):
                进攻调用.append(1)
                return True

        检测登录 = SimpleNamespace(执行=lambda: True)
        with (
            patch("线程.自动化机器人.到夜世界任务", return_value=SimpleNamespace(执行=lambda: True)),
            patch("线程.自动化机器人.收集资源任务", return_value=SimpleNamespace(执行=lambda: True)),
            patch("线程.自动化机器人.更新夜世界资源状态任务", return_value=SimpleNamespace(执行=lambda: True)),
            patch("线程.自动化机器人.升级夜世界城墙任务", 假刷墙无工人),
            patch("线程.自动化机器人.夜世界打鱼任务", 假打鱼),
            patch.object(bot, "_断线时恢复游戏连接", return_value=True),
        ):
            结果 = bot._执行夜世界刷资源计划(ctx, 检测登录)

        self.assertTrue(结果)
        self.assertEqual(进攻调用, [])
        self.assertFalse(ctx._资源计划已打满)
        self.assertGreaterEqual(ctx.任务计划等待秒, 300.0)
        self.assertEqual(ctx._任务计划等待原因, "夜世界满仓防空跑")


class TestNightWorldLogFixes(unittest.TestCase):
    def test_夜世界资源OCR拦截8位数异常读数不写库(self):
        ctx = _造上下文()
        ctx.数据库.获取最新完整状态.return_value = SimpleNamespace(
            状态数据={
                "夜世界资源": {
                    "金币": 2_303_821,
                    "圣水": 1_681_249,
                    "识别成功": True,
                }
            }
        )
        任务 = 更新夜世界资源状态任务(ctx)
        假图 = np.zeros((40, 120, 3), dtype=np.uint8)
        任务._截取资源行 = MagicMock(return_value={"金币": 假图, "圣水": 假图})
        with (
            patch(
                "任务流程.夜世界.更新夜世界账号资源状态.单行资源识别",
                side_effect=[2_303_821, 17_159_383],
            ),
            patch(
                "任务流程.夜世界.更新夜世界账号资源状态.估计资源行位数",
                return_value=None,
            ),
        ):
            结果 = 任务.识别当前资源(ctx)

        self.assertFalse(结果["识别成功"])
        self.assertEqual(结果["圣水"], 0)
        self.assertGreater(17_159_383, 夜世界单项资源合理上限)

    def test_夜世界打开进攻页面遇星级奖励弹窗安全确认后重试成功(self):
        ctx = _造上下文()
        星级确认次数 = []
        页面序列 = iter(["夜世界主页", "战斗星级奖励"])
        ctx.识别点击画面 = lambda 强制=True: SimpleNamespace(
            页面=next(页面序列, "夜世界主页"), 世界="夜世界", 可信度=0.96
        )
        ctx.处理战斗星级奖励弹窗 = lambda 强制=True: (
            星级确认次数.append(1) or True
        )
        # 点击顺序：1) 进攻入口 -> True；2) 立即寻找(被星级奖励拦截) -> False；
        # 3) 重开进攻入口 -> True；4) 重试立即寻找 -> True
        点击结果 = iter([True, False, True, True])
        ctx.点击 = lambda x, y, 延时=0, 是否精确点击=False: (
            ctx.点击记录.append((int(x), int(y))) or next(点击结果)
        )

        任务 = 打开进攻页面(ctx)
        任务.是否出现开始进攻 = MagicMock(return_value=True)
        任务.是否出现进攻需要等待 = MagicMock(return_value=False)
        任务._查找立即寻找按钮中心 = MagicMock(return_value=(592, 396))

        self.assertTrue(任务.执行())
        self.assertEqual(len(星级确认次数), 1)
        self.assertEqual(len(ctx.点击记录), 4)

    def test_圣水车关闭候选详情面板等待关闭X消失后再继续(self):
        ctx = _造上下文()
        任务 = 收集圣水车任务(ctx)
        # 场景1：点击关闭后第2帧关闭X消失 -> 返回 True，不标记 _输入已拒绝
        任务._输入已拒绝 = False
        with patch.object(
            任务, "_检测详情面板关闭点", side_effect=[(670, 60), (670, 60), None]
        ):
            self.assertTrue(任务._关闭候选详情面板())
            self.assertFalse(任务._输入已拒绝)

        # 场景2：点击关闭后连续3帧仍未消失 -> 返回 False 并标记 _输入已拒绝阻止误点弹窗
        任务._输入已拒绝 = False
        with patch.object(
            任务,
            "_检测详情面板关闭点",
            side_effect=[(670, 60), (670, 60), (670, 60), (670, 60)],
        ):
            self.assertFalse(任务._关闭候选详情面板())
            self.assertTrue(任务._输入已拒绝)


if __name__ == "__main__":
    unittest.main()
