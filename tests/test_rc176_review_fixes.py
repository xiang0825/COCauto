"""rc176 独立复审 6 项修复的回归单测。"""

from __future__ import annotations

import errno
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

import cv2
import numpy as np

from 任务流程.升级城墙 import 城墙升级任务
from 任务流程.基础任务框架 import 任务上下文
from 任务流程.建筑升级.升级安全识别 import 定位安全升级按钮
from 任务流程.夜世界.升级夜世界城墙 import 升级夜世界城墙任务
from 任务流程.夜世界.夜世界打鱼.打开进攻页面任务 import 打开进攻页面
from 数据库.任务数据库 import 任务数据库, 机器人设置
from 界面.单实例 import _获取互斥体, 释放单实例锁
from 线程.自动化机器人 import 自动化机器人


FIXTURE_GEM_FILL = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "night_wall_gem_fill_dialog_rc176.png"
)


def _ocr项(x1, y1, x2, y2, 文本, 置信度=0.95):
    return [[[x1, y1], [x2, y1], [x2, y2], [x1, y2]], 文本, 置信度]


def _造上下文(**覆盖):
    ctx = SimpleNamespace(
        机器人标志="robot_rc176_fix",
        停止事件=threading.Event(),
        数据库=MagicMock(),
        op=MagicMock(),
        ocr引擎=MagicMock(),
        模板识别=MagicMock(),
        鼠标=None,
        点击记录=[],
        安全点击记录=[],
        滑动记录=[],
        状态日志=[],
        心跳记录=[],
        页面恢复失败=False,
        _城墙升级确认中=False,
        刷墙安全中止=False,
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
        ctx.安全点击记录.append((int(x), int(y))) or True
    )
    ctx.滑动屏幕 = lambda p1, p2: ctx.滑动记录.append((p1, p2))
    ctx.识别点击画面 = lambda 强制=True: SimpleNamespace(
        页面="夜世界主页", 世界="夜世界", 可信度=0.95
    )
    for k, v in 覆盖.items():
        setattr(ctx, k, v)
    return ctx


class TestIssue1GemFillGuardAndCurrencyFallback(unittest.TestCase):
    def test_确认后新帧出现宝石补足弹窗fixture零额外点击并安全退出且锁住本轮(self):
        self.assertTrue(FIXTURE_GEM_FILL.is_file(), f"缺少弹窗测试图 fixture: {FIXTURE_GEM_FILL}")
        图像 = cv2.imread(str(FIXTURE_GEM_FILL))
        self.assertIsNotNone(图像)
        self.assertEqual(图像.shape[:2], (600, 800))

        from 模块.检测.OCR识别器 import 安全OCR引擎

        真实OCR = 安全OCR引擎()
        弹窗OCR, _ = 真实OCR(图像)
        self.assertTrue(弹窗OCR)

        ctx = _造上下文()
        ctx._城墙升级确认中 = True
        护栏调用时确认标记 = []

        def 假检查危险页(强制=False):
            护栏调用时确认标记.append((bool(强制), bool(ctx._城墙升级确认中)))
            return True

        ctx.检查宝石商店危险页面 = MagicMock(side_effect=假检查危险页)
        任务 = 升级夜世界城墙任务(ctx, 最大升级块数=2, 优先货币="金币")

        面板OCR = [
            _ocr项(320, 360, 460, 390, "城墙（8级）"),
            _ocr项(410, 420, 510, 450, "金币 2000000"),
            _ocr项(430, 495, 500, 525, "升级"),
        ]
        确认弹窗OCR = [
            _ocr项(260, 160, 540, 200, "将城墙升至9级？"),
            _ocr项(420, 410, 560, 445, "金币 2000000"),
            _ocr项(500, 500, 590, 535, "确认"),
        ]
        # 1) 城墙面板 -> 2) 二次确认弹窗 -> 3) 确认后新帧出现真实 fixture OCR「资源不足/使用宝石补足」
        任务.执行OCR识别 = MagicMock(side_effect=[面板OCR, 确认弹窗OCR, 弹窗OCR])

        self.assertFalse(任务._升级已选中夜世界城墙(优先货币="金币"))
        # 只点了升级按钮 + 确认按钮，出现宝石补足弹窗后零额外点击
        self.assertEqual(len(ctx.点击记录), 2)
        self.assertEqual(ctx.安全点击记录, [])
        # 必须临时解除 _城墙升级确认中 并调用 检查宝石商店危险页面(强制=True)
        self.assertEqual(护栏调用时确认标记, [(True, False)])
        # 退出后锁住本轮刷墙
        self.assertTrue(任务.安全中止)
        self.assertTrue(ctx.刷墙安全中止)
        self.assertEqual(任务.已升级块数, 0)

    def test_上层机器人检测到刷墙安全中止本轮立即停手不打鱼(self):
        bot = 自动化机器人.__new__(自动化机器人)
        bot.机器人标志 = "robot_abort"
        bot.停止事件 = threading.Event()
        设置 = 机器人设置(
            是否刷夜世界=True,
            资源打满后动作="继续打鱼",
            夜世界满仓自动刷墙=True,
            夜世界满仓防空跑=True,
        )
        bot.数据库 = MagicMock()
        bot.数据库.获取机器人设置.return_value = 设置

        ctx = _造上下文()
        ctx.设置 = 设置
        ctx.数据库.获取最新完整状态.return_value = SimpleNamespace(
            状态数据={"夜世界资源": {"金币": 6_490_000, "圣水": 2_000_000, "识别成功": True}}
        )
        ctx.数据库.获取近期夜世界资源峰值.return_value = {
            "金币": 6_500_000,
            "圣水": 6_500_000,
        }

        进攻调用 = []

        class 假安全中止刷墙:
            def __init__(self, 上下文, **kwargs):
                self.上下文 = 上下文
                self.安全中止 = False

            def 执行(self):
                self.安全中止 = True
                self.上下文.刷墙安全中止 = True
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
            patch("线程.自动化机器人.升级夜世界城墙任务", 假安全中止刷墙),
            patch("线程.自动化机器人.夜世界打鱼任务", 假打鱼),
            patch.object(bot, "_断线时恢复游戏连接", return_value=True),
        ):
            结果 = bot._执行夜世界刷资源计划(ctx, 检测登录)

        self.assertFalse(结果)
        self.assertTrue(ctx.刷墙安全中止)
        self.assertEqual(进攻调用, [])

    def test_仅金币满仓时不回退到圣水卡或单卡且费用超余额拒绝点击(self):
        ctx = _造上下文()
        任务 = 升级夜世界城墙任务(ctx, 最大升级块数=1, 优先货币="金币")
        # 画面上只有圣水卡和单卡，没有金币卡
        仅圣水OCR = [
            _ocr项(320, 360, 460, 390, "城墙（8级）"),
            _ocr项(545, 420, 645, 450, "圣水 2000000"),
            _ocr项(565, 495, 635, 525, "升级"),
        ]
        self.assertIsNone(
            任务._定位夜世界城墙安全升级按钮(
                仅圣水OCR,
                优先货币="金币",
                当前资源={"金币": 6_500_000, "圣水": 1_500_000, "识别成功": True},
            )
        )

        # 有金币卡但费用高于当前金币余额，必须拒绝点击
        金币不足OCR = [
            _ocr项(320, 360, 460, 390, "城墙（8级）"),
            _ocr项(410, 420, 510, 450, "金币 4000000"),
            _ocr项(430, 495, 500, 525, "升级"),
        ]
        self.assertIsNone(
            任务._定位夜世界城墙安全升级按钮(
                金币不足OCR,
                优先货币="金币",
                当前资源={"金币": 3_500_000, "圣水": 6_500_000, "识别成功": True},
            )
        )

    def test_危险词表补全并兼容繁简与英文大小写(self):
        新增危险词 = (
            "补足", "補足", "不足", "缺少", "重置",
            "reset", "RESET", "boost", "Boost",
            "gem", "gems", "GEMS", "skip", "finish", "FINISH",
        )
        for 词 in 新增危险词:
            # 1) 升级安全识别.定位安全升级按钮 拦截
            ocr = [
                _ocr项(410, 420, 510, 450, f"金币 2000000 {词}"),
                _ocr项(430, 495, 500, 525, "升级"),
            ]
            self.assertIsNone(
                定位安全升级按钮(
                    ocr,
                    按钮区域=升级夜世界城墙任务.金币按钮区域,
                    费用区域=升级夜世界城墙任务.金币费用区域,
                    按钮标签=升级夜世界城墙任务.升级按钮标签,
                ),
                f"升级安全识别未拦截危险词: {词}",
            )
            # 2) 夜世界建造菜单危险词 拦截
            self.assertIsNotNone(
                升级夜世界城墙任务._包含危险词([_ocr项(200, 200, 400, 240, f"提示：{词}")]),
                f"夜世界刷墙未拦截危险词: {词}",
            )
            # 3) 主世界建造菜单条目解析 过滤
            条目 = 城墙升级任务.解析建造菜单城墙条目(
                [_ocr项(620, 200, 740, 230, f"城墙 {词} ×20")]
            )
            self.assertEqual(条目, [], f"主世界建造菜单未过滤危险词: {词}")


class TestIssue2BuildMenuCloseAndSafeButtonLocks(unittest.TestCase):
    def test_夜世界关闭建造菜单已关闭时不盲点且仍开时不绕过护栏(self):
        # 场景1：菜单已自动关闭 -> 零点击、零安全点击、零返回键
        ctx1 = _造上下文()
        ctx1.安全返回键 = MagicMock(return_value=True)
        任务1 = 升级夜世界城墙任务(ctx1)
        任务1._识别建造菜单 = MagicMock(return_value=[])
        任务1._关闭建造菜单()
        self.assertEqual(ctx1.点击记录, [])
        self.assertEqual(ctx1.安全点击记录, [])
        ctx1.安全返回键.assert_not_called()

        # 场景2：菜单仍开且识别到关闭 X -> 走普通带护栏点击，绝不走 点击已确认安全按钮
        ctx2 = _造上下文(
            识别点击画面=lambda 强制=True: SimpleNamespace(
                页面="建造菜单展开", 世界="夜世界", 可信度=0.95
            )
        )
        ctx2.安全返回键 = MagicMock(return_value=True)
        任务2 = 升级夜世界城墙任务(ctx2)
        任务2._识别建造菜单 = MagicMock(
            return_value=[
                _ocr项(610, 10, 730, 35, "建筑和英雄"),
                _ocr项(772, 8, 796, 30, "×"),
            ]
        )
        任务2._关闭建造菜单()
        self.assertEqual(ctx2.点击记录, [(784, 19)])
        self.assertEqual(ctx2.安全点击记录, [])
        ctx2.安全返回键.assert_not_called()

        # 场景3：菜单仍开但未识别到 X -> 走安全返回键 ESC，绝不走 点击已确认安全按钮
        ctx3 = _造上下文(
            识别点击画面=lambda 强制=True: SimpleNamespace(
                页面="建造菜单展开", 世界="夜世界", 可信度=0.95
            )
        )
        ctx3.安全返回键 = MagicMock(return_value=True)
        任务3 = 升级夜世界城墙任务(ctx3)
        任务3._识别建造菜单 = MagicMock(
            return_value=[
                _ocr项(610, 10, 730, 35, "建筑和英雄"),
                _ocr项(610, 120, 720, 150, "加农炮"),
            ]
        )
        任务3._关闭建造菜单()
        self.assertEqual(ctx3.点击记录, [])
        self.assertEqual(ctx3.安全点击记录, [])
        ctx3.安全返回键.assert_called_once()

    def test_主世界关闭建造菜单已关闭时不盲点且仍开时不绕过护栏(self):
        任务 = 城墙升级任务.__new__(城墙升级任务)

        # 已关闭：不点击
        ctx1 = _造上下文()
        ctx1.安全返回键 = MagicMock(return_value=True)
        任务._识别建造菜单 = MagicMock(return_value=[])
        任务._关闭建造菜单(ctx1)
        self.assertEqual(ctx1.点击记录, [])
        self.assertEqual(ctx1.安全点击记录, [])
        ctx1.安全返回键.assert_not_called()

        # 仍开且有 X：走普通带护栏点击
        ctx2 = _造上下文(
            识别点击画面=lambda 强制=True: SimpleNamespace(
                页面="建造菜单展开", 世界="主世界", 可信度=0.95
            )
        )
        ctx2.安全返回键 = MagicMock(return_value=True)
        任务._识别建造菜单 = MagicMock(
            return_value=[
                _ocr项(610, 10, 730, 35, "建筑和英雄"),
                _ocr项(774, 10, 794, 30, "X"),
            ]
        )
        任务._关闭建造菜单(ctx2)
        self.assertEqual(ctx2.点击记录, [(784, 20)])
        self.assertEqual(ctx2.安全点击记录, [])

        # 仍开无 X：走安全返回键 ESC
        ctx3 = _造上下文(
            识别点击画面=lambda 强制=True: SimpleNamespace(
                页面="建造菜单展开", 世界="主世界", 可信度=0.95
            )
        )
        ctx3.安全返回键 = MagicMock(return_value=True)
        任务._识别建造菜单 = MagicMock(
            return_value=[
                _ocr项(610, 10, 730, 35, "建筑和英雄"),
                _ocr项(610, 120, 720, 150, "加农炮"),
            ]
        )
        任务._关闭建造菜单(ctx3)
        self.assertEqual(ctx3.点击记录, [])
        self.assertEqual(ctx3.安全点击记录, [])
        ctx3.安全返回键.assert_called_once()

    def test_点击已确认安全按钮仅拦截宝石与内存保护锁_待命页面恢复失败仍允许回营与确定(self):
        # 1) 宝石保护 / 内存保护激活时必须严格拒绝点击
        for 锁属性 in ("_宝石保护已触发", "_内存保护已触发"):
            ctx = 任务上下文.__new__(任务上下文)
            ctx.停止事件 = threading.Event()
            ctx.鼠标 = MagicMock()
            ctx.鼠标.点击已确认坐标 = MagicMock(return_value=True)
            ctx.置脚本状态 = MagicMock()
            ctx.脚本延时 = MagicMock()
            ctx._宝石保护已触发 = False
            ctx._内存保护已触发 = False
            ctx.页面恢复失败 = False
            setattr(ctx, 锁属性, True)

            结果 = ctx.点击已确认安全按钮(260, 380, 延时=1)
            self.assertFalse(结果, f"{锁属性}=True 时应拒绝点击")
            ctx.鼠标.点击已确认坐标.assert_not_called()
            ctx.鼠标.移动到.assert_not_called()
            ctx.鼠标.左键点击.assert_not_called()

        # 2) 安全待命置 页面恢复失败=True 时，结算页回营与星级奖励确定仍可点击
        ctx_standby = 任务上下文.__new__(任务上下文)
        ctx_standby.停止事件 = threading.Event()
        ctx_standby.鼠标 = MagicMock()
        ctx_standby.鼠标.点击已确认坐标 = MagicMock(return_value=True)
        ctx_standby.置脚本状态 = MagicMock()
        ctx_standby.脚本延时 = MagicMock()
        ctx_standby._宝石保护已触发 = False
        ctx_standby._内存保护已触发 = False
        ctx_standby.页面恢复失败 = True

        self.assertTrue(ctx_standby.点击已确认安全按钮(400, 515, 延时=1))  # 结算页回营
        self.assertTrue(ctx_standby.点击已确认安全按钮(400, 430, 延时=1))  # 星级奖励确定
        self.assertEqual(
            ctx_standby.鼠标.点击已确认坐标.call_args_list,
            [((400, 515),), ((400, 430),)],
        )


class TestIssue3StarBonusPopupVerification(unittest.TestCase):
    def test_星级奖励弹窗仍开着时返回False且不继续盲点(self):
        ctx = _造上下文()
        ctx.处理战斗星级奖励弹窗 = MagicMock(return_value=True)
        # 处理后重读页面仍然是 "战斗星级奖励"
        ctx.识别点击画面 = MagicMock(
            return_value=SimpleNamespace(页面="战斗星级奖励", 世界="夜世界", 可信度=0.96)
        )
        任务 = 打开进攻页面(ctx)
        self.assertFalse(任务._尝试关闭星级奖励弹窗("打开进攻页面前"))
        self.assertFalse(任务.执行())
        self.assertEqual(ctx.点击记录, [])

    def test_星级奖励弹窗确认后识别为空页面或非主页时返回False(self):
        for 返回值 in (
            SimpleNamespace(页面="", 世界="", 可信度=0.0),
            None,
            SimpleNamespace(页面="未知", 世界="", 可信度=0.1),
        ):
            ctx = _造上下文()
            ctx.处理战斗星级奖励弹窗 = MagicMock(return_value=True)
            ctx.识别点击画面 = MagicMock(return_value=返回值)
            任务 = 打开进攻页面(ctx)
            self.assertFalse(
                任务._尝试关闭星级奖励弹窗("打开进攻页面前"),
                f"返回 {返回值!r} 时不应视为星级奖励弹窗已关闭",
            )

    def test_星级奖励弹窗确认关闭后返回True(self):
        ctx = _造上下文()
        ctx.处理战斗星级奖励弹窗 = MagicMock(return_value=True)
        ctx.识别点击画面 = MagicMock(
            return_value=SimpleNamespace(页面="夜世界主页", 世界="夜世界", 可信度=0.96)
        )
        任务 = 打开进攻页面(ctx)
        self.assertTrue(任务._尝试关闭星级奖励弹窗("打开进攻页面前"))

    def test_开始进攻标题OCR误识为开始进政时需联合立即寻找按钮确认(self):
        ctx = _造上下文()
        任务 = 打开进攻页面(ctx)
        任务.是否出现图片 = MagicMock(return_value=(False, (0, 0)))

        # 标题误识“开始进政” + 右下存在“立即寻找！”按钮 -> 联合确认通过
        任务.执行OCR识别 = MagicMock(
            side_effect=[
                [_ocr项(180, 30, 320, 70, "开始进政", 0.87)],
                [_ocr项(120, 60, 230, 100, "立即寻找！", 0.97)],
            ]
        )
        self.assertTrue(任务.是否出现开始进攻())

        # 仅有标题误识“开始进政”但无“立即寻找”按钮 -> 拒绝放行
        任务.执行OCR识别 = MagicMock(
            side_effect=[
                [_ocr项(180, 30, 320, 70, "开始进政", 0.87)],
                [],
            ]
        )
        self.assertFalse(任务.是否出现开始进攻())


class TestIssue4UpgradeConfirmationVerification(unittest.TestCase):
    def test_二次确认OCR为空或标题不匹配且无变化时不计入刷墙次数(self):
        面板OCR = [
            _ocr项(320, 360, 460, 390, "城墙（8级）"),
            _ocr项(410, 420, 510, 450, "金币 2000000"),
            _ocr项(430, 495, 500, 525, "升级"),
        ]

        # 场景1：二次确认 OCR 为空 -> 返回 False，已升级块数保持 0
        ctx1 = _造上下文()
        任务1 = 升级夜世界城墙任务(ctx1, 最大升级块数=1, 优先货币="金币")
        任务1.通过建造菜单选中夜世界城墙 = MagicMock(return_value=True)
        任务1._检查建筑大师空闲 = MagicMock(return_value=True)
        任务1.执行OCR识别 = MagicMock(side_effect=[面板OCR, []])
        self.assertFalse(任务1.执行())
        self.assertEqual(任务1.已升级块数, 0)

        # 场景2：二次确认标题不匹配且墙等级未变化 -> 返回 False，已升级块数保持 0
        ctx2 = _造上下文()
        任务2 = 升级夜世界城墙任务(ctx2, 最大升级块数=1, 优先货币="金币")
        任务2.通过建造菜单选中夜世界城墙 = MagicMock(return_value=True)
        任务2._检查建筑大师空闲 = MagicMock(return_value=True)
        任务2.执行OCR识别 = MagicMock(
            side_effect=[面板OCR, [_ocr项(320, 360, 460, 390, "城墙（8级）")]]
        )
        self.assertFalse(任务2.执行())
        self.assertEqual(任务2.已升级块数, 0)

    def test_点击确认后确认框消失且墙等级或资源变化才计入成功(self):
        面板OCR = [
            _ocr项(320, 360, 460, 390, "城墙（8级）"),
            _ocr项(410, 420, 510, 450, "金币 2000000"),
            _ocr项(430, 495, 500, 525, "升级"),
        ]
        确认弹窗OCR = [
            _ocr项(260, 160, 540, 200, "将城墙升至9级？"),
            _ocr项(420, 410, 560, 445, "金币 2000000"),
            _ocr项(500, 500, 590, 535, "确认"),
        ]

        # 场景1：确认后确认框消失且墙等级 8 -> 9 -> 成功计数 +1
        ctx1 = _造上下文()
        任务1 = 升级夜世界城墙任务(ctx1, 最大升级块数=1, 优先货币="金币")
        任务1.通过建造菜单选中夜世界城墙 = MagicMock(return_value=True)
        任务1._检查建筑大师空闲 = MagicMock(return_value=True)
        任务1.执行OCR识别 = MagicMock(
            side_effect=[面板OCR, 确认弹窗OCR, [_ocr项(320, 360, 460, 390, "城墙（9级）")]]
        )
        with patch("任务流程.夜世界.升级夜世界城墙.更新夜世界资源状态任务") as mock_upd:
            mock_upd.return_value.执行.return_value = False
            self.assertTrue(任务1.执行())
        self.assertEqual(任务1.已升级块数, 1)

        # 场景2：确认后确认框消失但资源减少 -> 成功计数 +1
        ctx2 = _造上下文()
        ctx2.数据库.获取最新完整状态.side_effect = [
            SimpleNamespace(状态数据={"夜世界资源": {"金币": 6_500_000, "圣水": 2_000_000, "识别成功": True}}),
            SimpleNamespace(状态数据={"夜世界资源": {"金币": 4_500_000, "圣水": 2_000_000, "识别成功": True}}),
        ]
        任务2 = 升级夜世界城墙任务(ctx2, 最大升级块数=1, 优先货币="金币")
        任务2.通过建造菜单选中夜世界城墙 = MagicMock(return_value=True)
        任务2._检查建筑大师空闲 = MagicMock(return_value=True)
        任务2.执行OCR识别 = MagicMock(side_effect=[面板OCR, 确认弹窗OCR, []])
        with patch("任务流程.夜世界.升级夜世界城墙.更新夜世界资源状态任务") as mock_upd:
            mock_upd.return_value.执行.return_value = False
            self.assertTrue(任务2.执行())
        self.assertEqual(任务2.已升级块数, 1)


class TestIssue5DefaultDisabled(unittest.TestCase):
    def test_夜世界满仓自动刷墙默认关闭(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = 任务数据库(str(Path(tmp) / "test_default.db"))
            默认 = 机器人设置()
            self.assertFalse(默认.夜世界满仓自动刷墙)
            db.保存机器人设置("robot_default", 默认)
            读取 = db.获取机器人设置("robot_default")
            self.assertFalse(读取.夜世界满仓自动刷墙)


class TestIssue6SingleInstanceLockExceptions(unittest.TestCase):
    @unittest.skipIf(sys.platform == "win32", "fcntl.flock 仅用于非 Windows 平台")
    def test_open失败记日志并允许启动_flock仅EAGAIN和EWOULDBLOCK判已有实例(self):
        释放单实例锁()
        with tempfile.TemporaryDirectory() as tmp:
            锁文件 = Path(tmp) / "cocauto.lock"

            # 1) open 抛 PermissionError -> 记日志并返回 True（允许启动不崩溃）
            with (
                patch("builtins.open", side_effect=PermissionError("no permission")),
                self.assertLogs("界面.单实例", level="WARNING"),
            ):
                self.assertTrue(_获取互斥体(锁路径=锁文件))

            # 2) flock 抛 EAGAIN -> 返回 False（判定已有实例）
            with patch("fcntl.flock", side_effect=OSError(errno.EAGAIN, "busy")):
                self.assertFalse(_获取互斥体(锁路径=锁文件))

            # 3) flock 抛 EWOULDBLOCK -> 返回 False（判定已有实例）
            with patch("fcntl.flock", side_effect=OSError(errno.EWOULDBLOCK, "would block")):
                self.assertFalse(_获取互斥体(锁路径=锁文件))

            # 4) flock 抛 ENOLCK -> 记日志并返回 True（按允许启动处理）
            with (
                patch("fcntl.flock", side_effect=OSError(errno.ENOLCK, "no locks available")),
                self.assertLogs("界面.单实例", level="WARNING"),
            ):
                self.assertTrue(_获取互斥体(锁路径=锁文件))
            释放单实例锁()


if __name__ == "__main__":
    unittest.main()
