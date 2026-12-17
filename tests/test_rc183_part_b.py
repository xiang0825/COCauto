"""rc183 Part B 1-7：战间开销、刷墙吞吐、夜世界停止阈值、拒点墙组记忆、
夜世界资源 OCR 动画误读、启动资源基线、冰霜大雪怪模板与数量下降反馈。"""
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

import cv2
import numpy as np

from 数据库.任务数据库 import 玩家设置

夹具 = Path(__file__).parent / "fixtures"


def _图(名):
    图 = cv2.imread(str(夹具 / 名))
    assert 图 is not None, 名
    return 图


# ---------------------------------------------------------------- 1. 战间开销
class 登录视距预检测试(unittest.TestCase):
    def _任务(self, 帧名, 主页=True):
        from 任务流程.基础任务框架 import 任务上下文
        from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务

        帧 = _图(帧名)
        上下文 = SimpleNamespace(
            评估最远视距外围地形=任务上下文.评估最远视距外围地形,
            _视距自检确认主世界主页=Mock(return_value=主页),
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=帧)),
            脚本延时=Mock(), 置脚本状态=Mock(),
            游戏内拉远视距=Mock(return_value=True),
        )
        任务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
        任务.上下文 = 上下文
        识图 = SimpleNamespace(执行匹配=Mock(return_value=(False, (0, 0), 0.0)))
        return 任务, 上下文, 识图, 帧

    def test_已在最远视距两帧确认后跳过捏合(self):
        任务, 上下文, 识图, 帧 = self._任务("home_max_zoom_rc182.png")
        self.assertTrue(任务._执行主页视距步骤(帧, 识图))
        上下文.游戏内拉远视距.assert_not_called()
        self.assertEqual(上下文.op.获取屏幕图像cv.call_count, 2)
        self.assertTrue(any("两帧外围地形确认" in str(c.args[0]) for c in 上下文.置脚本状态.call_args_list))

    def test_拉近画面照常捏合(self):
        for 名 in ("home_zoomed_in_rc182.png", "home_zoomed_in_edge_rc182.png"):
            任务, 上下文, 识图, 帧 = self._任务(名)
            self.assertTrue(任务._执行主页视距步骤(帧, 识图))
            上下文.游戏内拉远视距.assert_called_once_with(次数=5)

    def test_非主世界主页不预检照常捏合(self):
        任务, 上下文, 识图, 帧 = self._任务("home_max_zoom_rc182.png", 主页=False)
        self.assertTrue(任务._执行主页视距步骤(帧, 识图))
        上下文.游戏内拉远视距.assert_called_once()
        上下文.op.获取屏幕图像cv.assert_not_called()

    def test_第二帧不再最远则捏合(self):
        任务, 上下文, 识图, 帧 = self._任务("home_max_zoom_rc182.png")
        上下文.op.获取屏幕图像cv.side_effect = [帧, _图("home_zoomed_in_rc182.png")]
        任务._执行主页视距步骤(帧, 识图)
        上下文.游戏内拉远视距.assert_called_once()


class 战后轻量登录复核测试(unittest.TestCase):
    def _任务(self, 页面, 可信度=0.85, 首次=False):
        from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务

        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), np.uint8))),
            置脚本状态=Mock(), 脚本延时=Mock(),
        )
        任务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
        任务.上下文 = 上下文
        任务.第一次检测游戏登录 = 首次
        任务.执行 = Mock(return_value=True)
        任务._执行主页视距步骤 = Mock(return_value=True)
        结果 = SimpleNamespace(页面=页面, 世界="主世界" if 页面 == "主世界主页" else "未知", 可信度=可信度)
        补丁 = patch("任务流程.检测游戏登录状态.页面识别器", return_value=SimpleNamespace(识别=Mock(return_value=结果)))
        return 任务, 补丁

    def test_新帧仍是主页只走视距步骤(self):
        任务, 补丁 = self._任务("主世界主页")
        with 补丁, patch("任务流程.检测游戏登录状态.模板匹配引擎"):
            self.assertTrue(任务.战后轻量复核())
        任务.执行.assert_not_called()
        任务._执行主页视距步骤.assert_called_once()

    def test_非主页或低置信度回退完整登录检测(self):
        for 页面, 可信度 in (("断线弹窗", 0.95), ("主世界主页", 0.55), ("活动弹窗", 0.9)):
            任务, 补丁 = self._任务(页面, 可信度)
            with 补丁, patch("任务流程.检测游戏登录状态.模板匹配引擎"):
                self.assertTrue(任务.战后轻量复核())
            任务.执行.assert_called_once_with(首次登录=False)
            任务._执行主页视距步骤.assert_not_called()

    def test_首次登录未完成不走轻量路径(self):
        任务, 补丁 = self._任务("主世界主页", 首次=True)
        with 补丁, patch("任务流程.检测游戏登录状态.模板匹配引擎"):
            任务.战后轻量复核()
        任务.执行.assert_called_once()


class 战后暂停与资源复用测试(unittest.TestCase):
    def _机器人(self):
        from 线程.自动化机器人 import 自动化机器人

        return 自动化机器人.__new__(自动化机器人)

    def test_战后稳定暂停默认3秒且可配并限幅(self):
        机器人 = self._机器人()
        self.assertEqual(玩家设置().战后稳定暂停秒, 3)
        self.assertEqual(机器人._战后稳定暂停秒(SimpleNamespace(设置=玩家设置())), 3.0)
        self.assertEqual(机器人._战后稳定暂停秒(SimpleNamespace(设置=SimpleNamespace(战后稳定暂停秒=10))), 10.0)
        self.assertEqual(机器人._战后稳定暂停秒(SimpleNamespace(设置=SimpleNamespace(战后稳定暂停秒=999))), 30.0)
        self.assertEqual(机器人._战后稳定暂停秒(SimpleNamespace(设置=SimpleNamespace(战后稳定暂停秒="x"))), 3.0)
        self.assertEqual(机器人._战后稳定暂停秒(SimpleNamespace(设置=None)), 3.0)

    def test_设置归一化与界面字段(self):
        设置 = 玩家设置(战后稳定暂停秒=99, 夜世界刷墙停止阈值比例=20)
        self.assertEqual(设置.战后稳定暂停秒, 30)
        self.assertEqual(设置.夜世界刷墙停止阈值比例, 50)
        from 应用.任务计划 import 任务参数表, 高级参数表

        全部字段 = {字段.字段 for 页 in 任务参数表.values() for 字段 in 页.字段}
        self.assertIn("战后稳定暂停秒", 全部字段)
        self.assertIn("夜世界刷墙停止阈值比例", 全部字段)
        高级 = {字段.字段 for 页 in 高级参数表.values() for 字段 in 页.字段}
        self.assertIn("战后稳定暂停秒", 高级)
        self.assertIn("夜世界刷墙停止阈值比例", 高级)

    def test_战后资源读数一次性复用(self):
        机器人 = self._机器人()
        上下文 = SimpleNamespace(置脚本状态=Mock(), _战后资源复用时间=time.monotonic())
        self.assertTrue(机器人._可复用战后资源识别(上下文))
        self.assertIsNone(上下文._战后资源复用时间)
        self.assertFalse(机器人._可复用战后资源识别(上下文))  # 令牌已消费

    def test_过期_消耗_待校准都不复用(self):
        机器人 = self._机器人()
        for 额外 in (
            {"_战后资源复用时间": time.monotonic() - 机器人.战后资源复用最长秒 - 1},
            {"_战后资源复用时间": time.monotonic(), "_最近存在合法消耗": True},
            {"_战后资源复用时间": time.monotonic(), "_资源待校准": True},
            {"_战后资源复用时间": time.monotonic(), "_待校准资源快照": {"金币": 1}},
            {"_战后资源复用时间": None},
        ):
            上下文 = SimpleNamespace(置脚本状态=Mock(), **额外)
            self.assertFalse(机器人._可复用战后资源识别(上下文), 额外)


class 主循环接线测试(unittest.TestCase):
    """跑一场真实的 _执行主世界刷资源计划：暂停 3 秒、战后轻量复核、循环头复用 OCR。"""

    def test_两场之间只做一次资源OCR且暂停3秒(self):
        import tempfile

        from 数据库.任务数据库 import 任务数据库
        from 线程.自动化机器人 import 自动化机器人

        with tempfile.TemporaryDirectory() as 临时目录:
            数据库 = 任务数据库(str(Path(临时目录) / "loop.db"))
            设置 = 玩家设置(资源打满后动作="继续打鱼")
            数据库.保存设置(设置)
            数据库.更新状态("家乡资源", {"金币": 1_000_000, "圣水": 1_000_000, "黑油": 10_000, "识别成功": True})
            机器人 = 自动化机器人.__new__(自动化机器人)
            机器人.数据库 = 数据库
            机器人.停止事件 = threading.Event()
            for 名 in ("_进入并确认主世界", "_断线时恢复游戏连接", "_清理残留英雄升级详情",
                      "_打鱼间隙检查部落竞赛", "_战后连续确认主世界主页"):
                setattr(机器人, 名, Mock(return_value=True))
            机器人._存在已到检查点的外层任务 = Mock(return_value=None)
            机器人._检查并执行自动休息 = Mock()
            上下文 = SimpleNamespace(
                数据库=数据库, 设置=设置, 停止事件=机器人.停止事件,
                置脚本状态=Mock(), 脚本延时=Mock(), 识别点击画面=Mock(),
                op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), np.uint8))),
                _资源计划已打满=False,
            )
            OCR次数 = {"n": 0}
            场次 = {"n": 0}

            def _资源更新(_上下文):
                OCR次数["n"] += 1
                金 = 1_000_000 + OCR次数["n"] * 100_000
                数据库.更新状态("家乡资源", {"金币": 金, "圣水": 金, "黑油": 10_000, "识别成功": True})
                return SimpleNamespace(执行=Mock(return_value=True))

            def _打鱼(_上下文):
                场次["n"] += 1
                if 场次["n"] >= 3:
                    机器人.停止事件.set()
                _上下文.本场战前资源 = {"金币": 1_000_000, "圣水": 1_000_000, "黑油": 10_000}
                return SimpleNamespace(执行=Mock(return_value=True))

            检测登录 = SimpleNamespace(执行=Mock(return_value=True), 战后轻量复核=Mock(return_value=True))
            with patch("线程.自动化机器人.收集资源任务", return_value=SimpleNamespace(执行=Mock(return_value=True))), \
                    patch("线程.自动化机器人.更新家乡资源状态任务", side_effect=_资源更新), \
                    patch("线程.自动化机器人.主世界打鱼任务", side_effect=_打鱼), \
                    patch("数据库.今日统计.记录收益", return_value=True):
                机器人._执行主世界刷资源计划(上下文, 检测登录)
            日志 = [str(c.args[0]) for c in 上下文.置脚本状态.call_args_list if c.args]
            # 第 1 场前 1 次 + 每场战后 1 次；第 2、3 场前复用战后读数
            self.assertEqual(场次["n"], 3)
            self.assertEqual(OCR次数["n"], 1 + 2)
            self.assertEqual(sum("跳过重复资源 OCR" in 行 for 行 in 日志), 2)
            self.assertIn(3000, [c.args[0] for c in 上下文.脚本延时.call_args_list if c.args])
            self.assertNotIn(10_000, [c.args[0] for c in 上下文.脚本延时.call_args_list if c.args])
            self.assertEqual(检测登录.战后轻量复核.call_count, 2)


# ---------------------------------------------------------------- 2. 刷墙吞吐
def _菜单OCR(条目):
    """条目：[(文本, y)]，生成建造菜单 OCR 结果（含下一行费用）。"""
    结果 = []
    for 文本, y, 费用 in 条目:
        结果.append([[[600, y - 8], [690, y - 8], [690, y + 8], [600, y + 8]], 文本, 0.95])
        if 费用:
            结果.append([[[680, y + 14], [780, y + 14], [780, y + 30], [680, y + 30]], 费用, 0.95])
    return 结果


class 墙组列表位置记忆测试(unittest.TestCase):
    def setUp(self):
        from 任务流程.升级城墙 import 城墙升级任务

        # 记忆预滑默认关闭（实机更慢）；这些用例验证开启时的行为
        补丁 = patch.object(城墙升级任务, "启用墙组滑动记忆", True)
        补丁.start()
        self.addCleanup(补丁.stop)

    def _任务(self, OCR序列):
        from 任务流程.升级城墙 import 城墙升级任务

        任务 = 城墙升级任务.__new__(城墙升级任务)
        上下文 = SimpleNamespace(
            点击=Mock(return_value=True), 置脚本状态=Mock(), 脚本延时=Mock(),
            停止事件=threading.Event(),
        )
        任务.上下文 = 上下文
        序列 = list(OCR序列)
        任务._识别建造菜单 = Mock(side_effect=lambda *_a, **_k: 序列.pop(0) if len(序列) > 1 else 序列[0])
        任务._公共_重置建造菜单中断 = Mock()
        任务._公共_检测建造菜单中断弹窗 = Mock(return_value=False)
        任务._建造菜单任意标签已打开 = Mock(return_value=True)
        任务._确认建造菜单目标标签 = Mock(return_value=True)
        任务._公共_获取建造菜单最新画面 = Mock(return_value=None)
        任务._建造菜单过滤器已激活 = Mock(return_value=False)
        任务._快速滑动建造菜单 = Mock()
        任务._确认建造菜单条目稳定 = Mock(side_effect=lambda _c, 条目: 条目)
        任务._点击建造菜单安全点 = Mock(return_value=True)
        任务._关闭建造菜单 = Mock()
        return 任务, 上下文

    def test_首次逐屏扫描并记住位置_下次直接预滑(self):
        其它 = _菜单OCR([("加农炮", 200, "1,000,000")])
        墙 = _菜单OCR([("城墙x24", 300, "5,000,000"), ("城墙x70", 360, "6,000,000")])
        任务, 上下文 = self._任务([其它, _菜单OCR([("箭塔", 220, "2,000,000")]), _菜单OCR([("法师塔", 240, "3,000,000")]), 墙])
        self.assertTrue(任务.通过建造菜单选中城墙(上下文))
        self.assertEqual(上下文._主世界墙组滑动次数, 3)
        self.assertEqual(任务._识别建造菜单.call_count, 4)
        任务._点击建造菜单安全点.assert_called_once()
        self.assertEqual(任务._点击建造菜单安全点.call_args.args[1:3], (645, 300))

        # 第二次：预滑 2 屏不 OCR，再 OCR 1 屏 + 滑 1 屏即找到
        任务2, _ = self._任务([其它, _菜单OCR([("法师塔", 240, "3,000,000")]), 墙])
        任务2.上下文 = 上下文
        self.assertTrue(任务2.通过建造菜单选中城墙(上下文))
        self.assertEqual(任务2._识别建造菜单.call_count, 3)
        self.assertEqual(上下文._主世界墙组滑动次数, 3)

    def test_记忆位置滑过头时先向上回看(self):
        末尾 = _菜单OCR([("建筑工人小屋", 200, "")])
        其它 = _菜单OCR([("法师塔", 240, "3,000,000")])
        墙 = _菜单OCR([("城墙x24", 300, "5,000,000")])
        任务, 上下文 = self._任务([末尾, 末尾, 末尾, 其它, 墙])
        上下文._主世界墙组滑动次数 = 6
        # 预滑 5 屏 + 再下 1 屏都没有墙（滑过头）→ 向上回看 2 屏找到；
        # 不再滑到底再甩回顶部重新扫描
        self.assertTrue(任务.通过建造菜单选中城墙(上下文))
        向上 = [c for c in 任务._快速滑动建造菜单.call_args_list if c.args[1] == (692, 140)]
        向下 = [c for c in 任务._快速滑动建造菜单.call_args_list if c.args[1] == (692, 500)]
        self.assertEqual(len(向下), 6)
        self.assertEqual(len(向上), 2)
        self.assertEqual(任务._识别建造菜单.call_count, 5)
        self.assertFalse(any("回滚到列表顶部" in str(c.args[0]) for c in 上下文.置脚本状态.call_args_list))
        self.assertEqual(上下文._主世界墙组滑动次数, 4)
        任务._点击建造菜单安全点.assert_called_once()

    def test_向上回看到顶仍无墙_从当前位置向下扫描(self):
        末尾 = _菜单OCR([("建筑工人小屋", 200, "")])
        墙 = _菜单OCR([("城墙x24", 300, "5,000,000")])
        任务, 上下文 = self._任务([末尾, 末尾, 末尾, 末尾, 墙])
        上下文._主世界墙组滑动次数 = 6
        # 预滑+下一屏都没墙；向上一屏文本不变 → 停止回看 → 向下一屏看到墙
        self.assertTrue(任务.通过建造菜单选中城墙(上下文))
        向上 = [c for c in 任务._快速滑动建造菜单.call_args_list if c.args[1] == (692, 140)]
        self.assertEqual(len(向上), 1)
        self.assertEqual(上下文._主世界墙组滑动次数, 6)
        任务._点击建造菜单安全点.assert_called_once()

    def test_记忆不放宽危险词检查(self):
        危险 = _菜单OCR([("城墙x24 宝石", 300, "5,000,000")])
        任务, 上下文 = self._任务([危险])
        上下文._主世界墙组滑动次数 = 2
        self.assertFalse(任务.通过建造菜单选中城墙(上下文))
        任务._点击建造菜单安全点.assert_not_called()


class 墙组记忆默认关闭测试(unittest.TestCase):
    def test_默认关闭记忆预滑_从顶部逐屏扫描(self):
        from 任务流程.升级城墙 import 城墙升级任务

        self.assertFalse(城墙升级任务.启用墙组滑动记忆)
        self.assertEqual(
            城墙升级任务._读取墙组滑动记忆(SimpleNamespace(_主世界墙组滑动次数=6)), 0
        )


class 批内只复位一次视距测试(unittest.TestCase):
    def _任务(self, 上限):
        from 任务流程.升级城墙 import 城墙升级任务

        任务 = 城墙升级任务.__new__(城墙升级任务)
        上下文 = SimpleNamespace(停止事件=threading.Event(), 置脚本状态=Mock(), _顺手刷墙模式=True)
        任务.上下文 = 上下文
        任务._默认最大升级块数 = 上限
        任务._默认忽略开关 = True
        任务._建造菜单选墙后复位视距 = Mock(return_value=True)
        批内状态 = []

        def _刷一次墙():
            批内状态.append(任务._批内延迟复位视距)
            任务._待复位视距 = bool(任务._批内延迟复位视距)
            if not 任务._批内延迟复位视距:
                任务._建造菜单选墙后复位视距(上下文)
            return True

        任务.刷一次墙 = _刷一次墙
        return 任务, 批内状态

    def test_两块墙只在批次结束复位一次(self):
        任务, 批内状态 = self._任务(2)
        self.assertTrue(任务.执行())
        self.assertEqual(批内状态, [True, True])
        任务._建造菜单选墙后复位视距.assert_called_once()
        self.assertFalse(任务._待复位视距)

    def test_单块上限照旧每块复位(self):
        任务, 批内状态 = self._任务(1)
        self.assertTrue(任务.执行())
        self.assertEqual(批内状态, [False])
        任务._建造菜单选墙后复位视距.assert_called_once()

    def test_刷一次墙异常也会复位(self):
        任务, _ = self._任务(2)

        def _异常():
            任务._待复位视距 = True
            raise RuntimeError("boom")

        任务.刷一次墙 = _异常
        任务.异常处理 = Mock()
        self.assertFalse(任务.执行())
        任务._建造菜单选墙后复位视距.assert_called_once()


# ---------------------------------------------------------------- 3/4. 夜世界墙
def _夜墙任务(资源序列, **kw):
    from 任务流程.夜世界.升级夜世界城墙 import 升级夜世界城墙任务

    任务 = 升级夜世界城墙任务.__new__(升级夜世界城墙任务)
    任务.上下文 = SimpleNamespace(
        置脚本状态=Mock(), 设置=kw.pop("设置", 玩家设置()), 停止事件=threading.Event(),
    )
    任务.最大升级块数 = 8
    任务.历史峰值 = {"金币": 6_500_000, "圣水": 6_500_000}
    任务.大厅等级 = None
    任务.满仓阈值比例 = 98
    任务.优先货币 = None
    任务.停止阈值比例 = 任务._解析停止阈值比例(任务.上下文, kw.pop("停止阈值比例", None), 98)
    任务.已升级块数 = 0
    任务.安全中止 = False
    任务._是否已停止 = Mock(return_value=False)
    任务._保活 = Mock()
    任务.通过建造菜单选中夜世界城墙 = Mock(return_value=True)
    任务._升级已选中夜世界城墙 = Mock(return_value=True)
    任务._检查建筑大师空闲 = Mock(return_value=True)
    序列 = list(资源序列)
    任务._读取最新夜世界资源 = Mock(side_effect=lambda: dict(序列.pop(0) if len(序列) > 1 else 序列[0], 识别成功=True))
    return 任务


class 夜世界刷墙停止阈值测试(unittest.TestCase):
    def test_默认刷到90以下才停(self):
        # 显式设停止阈值=90 时：6.1M(94%) 继续 → 5.7M(88%)/5.9M(91%) 仍继续 → 5.5M/5.5M 停
        资源 = [
            {"金币": 6_100_000, "圣水": 6_500_000},
            {"金币": 5_700_000, "圣水": 6_100_000},
            {"金币": 5_700_000, "圣水": 5_900_000},
            {"金币": 5_500_000, "圣水": 5_500_000},
        ]
        任务 = _夜墙任务(资源, 设置=玩家设置(夜世界刷墙停止阈值比例=90))
        self.assertEqual(任务.停止阈值比例, 90)
        with patch("任务流程.夜世界.升级夜世界城墙.更新夜世界资源状态任务") as 更新:
            更新.return_value.执行.return_value = True
            任务._刷墙循环(None)
        self.assertEqual(任务.已升级块数, 4)
        self.assertTrue(any("停止阈值 90%" in str(c.args[0]) for c in 任务.上下文.置脚本状态.call_args_list))

    def test_按设置停止阈值_且优先仍高的货币(self):
        任务 = _夜墙任务(
            [{"金币": 6_100_000, "圣水": 5_000_000}, {"金币": 5_000_000, "圣水": 5_000_000}],
            设置=玩家设置(夜世界刷墙停止阈值比例=93),
        )
        self.assertEqual(任务.停止阈值比例, 93)
        with patch("任务流程.夜世界.升级夜世界城墙.更新夜世界资源状态任务") as 更新:
            更新.return_value.执行.return_value = True
            任务._刷墙循环(None)
        self.assertEqual(任务.已升级块数, 2)
        self.assertEqual(任务._升级已选中夜世界城墙.call_args_list[1].kwargs["优先货币"], "金币")

    def test_停止阈值不高于满仓线且读数无效即停(self):
        from 任务流程.夜世界.升级夜世界城墙 import 升级夜世界城墙任务

        self.assertEqual(升级夜世界城墙任务._解析停止阈值比例(None, 100, 98), 98)
        self.assertEqual(升级夜世界城墙任务._解析停止阈值比例(None, 10, 98), 50)
        self.assertEqual(升级夜世界城墙任务._解析停止阈值比例(SimpleNamespace(设置=None), None, 98), 0)
        任务 = _夜墙任务([{"金币": 0, "圣水": 6_400_000}], 设置=玩家设置(夜世界刷墙停止阈值比例=90))
        self.assertEqual(任务._仍高于停止阈值({"金币": 0, "圣水": 6_400_000, "识别成功": True})[0], False)


class _假库:
    def __init__(self):
        self.状态 = {}

    def 获取最新完整状态(self):
        return SimpleNamespace(状态数据=dict(self.状态))

    def 更新状态(self, 键, 值):
        self.状态[键] = 值


class 夜世界拒点墙组记忆测试(unittest.TestCase):
    def _任务(self):
        from 任务流程.夜世界.升级夜世界城墙 import 升级夜世界城墙任务

        任务 = 升级夜世界城墙任务.__new__(升级夜世界城墙任务)
        任务.上下文 = SimpleNamespace(置脚本状态=Mock(), 数据库=_假库())
        return 任务

    def test_记住后24小时内跳过_过期恢复(self):
        任务 = self._任务()
        条目 = [{"文本": "城墙", "费用": 50000, "坐标": (630, 404)},
              {"文本": "城墙x12", "费用": 400000, "坐标": (630, 460)}]
        任务._记住拒绝分组(任务._分组记忆键(条目[0]))
        self.assertEqual([项["费用"] for 项 in 任务._过滤已拒绝分组(条目)], [400000])
        # 25 小时前的记忆失效
        记忆 = 任务.上下文.数据库.状态[任务.拒绝分组记忆状态键]["条目"]
        for 键 in 记忆:
            记忆[键] = time.time() - 25 * 3600
        self.assertEqual(len(任务._过滤已拒绝分组(条目)), 2)

    def test_无费用或无文本不记忆(self):
        任务 = self._任务()
        self.assertIsNone(任务._分组记忆键({"文本": "城墙", "费用": None}))
        self.assertIsNone(任务._分组记忆键({"文本": "", "费用": 50000}))
        任务._记住拒绝分组(None)
        self.assertNotIn(任务.拒绝分组记忆状态键, 任务.上下文.数据库.状态)

    def _升级任务(self, 定位结果, 临时):
        任务 = self._任务()
        任务.上下文.脚本延时 = Mock()
        任务.执行OCR识别 = Mock(return_value=[[[[0, 0], [1, 0], [1, 1], [0, 1]], "城墙", 0.9]])
        任务._建筑大师不可用 = Mock(return_value=False)
        任务._解析城墙等级 = Mock(return_value=5)
        任务._读取最新夜世界资源 = Mock(return_value={"金币": 6_500_000, "圣水": 6_500_000})
        任务._获取建造菜单最新画面 = Mock(return_value=None)
        任务._包含危险词 = Mock(return_value=None)
        任务._本次选中分组 = "城墙|50000"

        def _定位(*_a, **_k):
            任务._拒绝原因为临时 = 临时
            return 定位结果

        任务._定位夜世界城墙安全升级按钮 = _定位
        任务._保活 = Mock()
        return 任务

    def test_面板拒点写记忆_余额等临时原因不写(self):
        任务 = self._升级任务(None, False)
        self.assertFalse(任务._升级已选中夜世界城墙())
        self.assertIn("城墙|50000", 任务._读取拒绝分组记忆())
        任务 = self._升级任务(None, True)
        self.assertFalse(任务._升级已选中夜世界城墙())
        self.assertEqual(任务._读取拒绝分组记忆(), {})

    def test_记忆只让机器人少点_不点击被记忆的组(self):
        from 任务流程.夜世界.升级夜世界城墙 import 升级夜世界城墙任务

        任务 = 升级夜世界城墙任务.__new__(升级夜世界城墙任务)
        库 = _假库()
        任务.上下文 = SimpleNamespace(
            置脚本状态=Mock(), 数据库=库, 点击=Mock(return_value=True),
            停止事件=threading.Event(),
        )
        任务._记住拒绝分组("城墙|50000")
        菜单 = [[[[600, 396], [660, 396], [660, 412], [600, 412]], "城墙", 0.95],
              [[[680, 418], [780, 418], [780, 434], [680, 434]], "50,000", 0.95]]
        任务._公共_重置建造菜单中断 = Mock()
        任务._识别建造菜单 = Mock(return_value=菜单)
        任务._建造菜单任意标签已打开 = Mock(return_value=True)
        任务._确认建造菜单目标标签 = Mock(return_value=True)
        任务._公共_获取建造菜单最新画面 = Mock(return_value=None)
        任务._建造菜单过滤器已激活 = Mock(return_value=False)
        任务._公共_检测建造菜单中断弹窗 = Mock(return_value=False)
        任务._确认建造菜单条目稳定 = Mock(side_effect=lambda 条目: 条目)
        任务._快速滑动建造菜单 = Mock()
        任务._点击建造菜单安全点 = Mock(return_value=True)
        任务._关闭建造菜单 = Mock()
        任务._是否已停止 = Mock(return_value=False)
        任务._保活 = Mock()
        任务.未找到城墙 = False
        self.assertFalse(任务.通过建造菜单选中夜世界城墙())
        任务._点击建造菜单安全点.assert_not_called()
        self.assertFalse(任务.未找到城墙)  # 不写 24h 满墙记忆


# ---------------------------------------------------------------- 5. 夜世界 OCR
class 夜世界资源计数动画测试(unittest.TestCase):
    def _任务(self, 帧序列, 旧资源=None, 峰值=None):
        from 任务流程.夜世界.更新夜世界账号资源状态 import 更新夜世界资源状态任务

        任务 = 更新夜世界资源状态任务.__new__(更新夜世界资源状态任务)
        数据 = {}
        if 旧资源:
            数据["夜世界资源"] = dict(旧资源, 识别成功=True)
        上下文 = SimpleNamespace(
            置脚本状态=Mock(), 脚本延时=Mock(), 
            数据库=SimpleNamespace(
                获取最新完整状态=Mock(return_value=SimpleNamespace(状态数据=数据)),
                获取近期夜世界资源峰值=Mock(return_value=峰值 or {}),
            ),
        )
        任务.上下文 = 上下文
        任务.ocr引擎 = Mock()
        序列 = list(帧序列)
        任务._截取资源行 = Mock(side_effect=lambda _c: 序列.pop(0) if len(序列) > 1 else 序列[0])
        return 任务, 上下文

    @staticmethod
    def _帧(亮度):
        行 = np.full((51, 200, 3), 亮度, np.uint8)
        return {"金币": 行, "圣水": 行.copy()}

    def test_等两帧一致再识别(self):
        任务, 上下文 = self._任务([self._帧(10), self._帧(60), self._帧(120), self._帧(120)])
        结果 = 任务._截取稳定资源行(上下文)
        self.assertEqual(int(结果["金币"][0, 0, 0]), 120)
        self.assertEqual(任务._截取资源行.call_count, 4)

    def test_画面静止只多取一帧(self):
        任务, 上下文 = self._任务([self._帧(50)])
        任务._截取稳定资源行(上下文)
        self.assertEqual(任务._截取资源行.call_count, 2)

    def test_一直变化最多截5帧并提示(self):
        任务, 上下文 = self._任务([self._帧(i * 40) for i in range(6)])
        任务._截取稳定资源行(上下文)
        self.assertEqual(任务._截取资源行.call_count, 5)
        self.assertTrue(any("仍在变化" in str(c.args[0]) for c in 上下文.置脚本状态.call_args_list))

    def test_同位数骤降需稳定帧双路复读一致(self):
        # 实机：6,236,000 读成 2,360,000（同为 7 位，位数校验抓不到）
        from 任务流程.夜世界 import 更新夜世界账号资源状态 as 模块

        旧 = {"金币": 6_236_000, "圣水": 6_024_000}
        任务, 上下文 = self._任务([self._帧(50)], 旧资源=旧, 峰值={"金币": 6_500_000, "圣水": 6_500_000})
        读数 = iter([2_360_000, 6_024_000, 6_236_000, 6_236_000])
        with patch.object(模块, "单行资源识别", side_effect=lambda *a, **k: next(读数)), \
                patch.object(模块, "估计资源行位数", return_value=7):
            结果 = 任务.识别当前资源(上下文)
        self.assertEqual(结果["金币"], 6_236_000)
        self.assertTrue(结果["识别成功"])

        任务, 上下文 = self._任务([self._帧(50)], 旧资源=旧, 峰值={"金币": 6_500_000, "圣水": 6_500_000})
        读数 = iter([2_360_000, 6_024_000, 6_236_000, 2_360_000])
        with patch.object(模块, "单行资源识别", side_effect=lambda *a, **k: next(读数)), \
                patch.object(模块, "估计资源行位数", return_value=7):
            结果 = 任务.识别当前资源(上下文)
        self.assertEqual(结果["金币"], 0)
        self.assertFalse(结果["识别成功"])

    def test_正常刷墙消耗与超峰值判定(self):
        from 任务流程.夜世界.更新夜世界账号资源状态 import 更新夜世界资源状态任务 as 类

        self.assertIsNone(类._读数跳变可疑(6_100_000, 6_500_000, 6_500_000))  # 一块墙 400k
        self.assertIsNotNone(类._读数跳变可疑(2_360_000, 6_236_000, 6_500_000))
        self.assertIsNotNone(类._读数跳变可疑(7_200_000, 6_400_000, 6_500_000))
        self.assertIsNone(类._读数跳变可疑(500_000, 1_200_000, 0))  # 低于 1M 绝对值门槛


# ---------------------------------------------------------------- 6. 启动基线
class 启动资源基线测试(unittest.TestCase):
    def _构造(self, 本会话已确认):
        from 任务流程.更新主世界账号资源状态 import 更新家乡资源状态任务

        原资源 = {"金币": 20_000_000, "圣水": 20_000_000, "黑油": 271_819, "识别成功": True}
        新读数 = {"金币": 15_000_000, "圣水": 20_100_000, "黑油": 48_100, "识别成功": True}
        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((160, 210, 3), np.uint8))),
            脚本延时=Mock(), 置脚本状态=Mock(), _最近存在合法消耗=False,
            数据库=SimpleNamespace(
                获取最新完整状态=Mock(return_value=SimpleNamespace(状态数据={"家乡资源": 原资源})),
                更新状态=Mock(),
            ),
        )
        if 本会话已确认 is not None:
            上下文._本会话资源基线已确认 = 本会话已确认
        任务 = 更新家乡资源状态任务.__new__(更新家乡资源状态任务)
        任务.上下文 = 上下文
        任务.ocr引擎 = Mock()
        任务.识别当前资源 = Mock(side_effect=[新读数, 新读数])
        任务._完整资源栏复核 = Mock(return_value=(新读数["金币"], 新读数["圣水"], 新读数["黑油"]))
        return 任务, 上下文

    def test_本会话首读与复读一致即接受新基线(self):
        任务, 上下文 = self._构造(False)
        self.assertTrue(任务.执行())
        调用 = 上下文.数据库.更新状态.call_args_list
        资源, = [次.args[1] for 次 in 调用 if 次.args[0] == "家乡资源"]
        峰值, = [次.args[1] for 次 in 调用 if 次.args[0] == "家乡资源历史峰值"]
        self.assertEqual(峰值, {币: 资源[币] for 币 in ("金币", "圣水")})
        self.assertEqual(资源["金币"], 15_000_000)
        self.assertTrue(上下文._本会话资源基线已确认)
        self.assertFalse(上下文._资源待校准)

    def test_会话中途仍按无消耗负跳变护栏待校准(self):
        for 标记 in (True, None):
            任务, 上下文 = self._构造(标记)
            self.assertFalse(任务.执行())
            上下文.数据库.更新状态.assert_not_called()
            self.assertTrue(上下文._资源待校准)

    def test_机器人创建上下文时标记本会话未确认(self):
        import inspect

        from 线程.自动化机器人 import 自动化机器人

        self.assertIn("_本会话资源基线已确认 = False", inspect.getsource(自动化机器人._初始化任务上下文))


# ---------------------------------------------------------------- 7. 冰霜大雪怪
class 冰霜大雪怪模板测试(unittest.TestCase):
    卡片 = [(58, 114), (119, 175), (179, 235), (239, 295), (311, 367)]  # 800×600 坐标，兵栏 y 493-594

    def _卡(self, 序号):
        条 = _图("home_tray_frost_yeti_rc183.png")
        x1, x2 = self.卡片[序号]
        return 条[13:114, x1:x2]

    def test_模板已登记且只命中大雪怪卡(self):
        from 任务流程.主世界打鱼.进攻 import 进攻任务

        self.assertIn("兵种_冰霜大雪怪.bmp", 进攻任务.兵种模板列表)
        模板 = cv2.imread(str(Path(__file__).parent.parent / "img" / "兵种_冰霜大雪怪.bmp"))
        self.assertIsNotNone(模板)
        分数 = [float(cv2.minMaxLoc(cv2.matchTemplate(self._卡(i), 模板, cv2.TM_CCOEFF_NORMED))[1]) for i in range(5)]
        self.assertGreaterEqual(分数[3], 0.9)
        for i in (0, 1, 2, 4):
            self.assertLess(分数[i], 0.6, i)

    def test_槽位最佳模板识别为冰霜大雪怪且为肉盾(self):
        from 任务流程.主世界打鱼.进攻 import 进攻任务
        from 模块.检测.模板匹配器 import 模板匹配引擎

        任务 = 进攻任务.__new__(进攻任务)
        任务.模板识别 = 模板匹配引擎()
        名称, 分数 = 任务._槽位最佳模板(self._卡(3), 进攻任务.兵种模板列表)
        self.assertEqual(名称, "兵种_冰霜大雪怪")
        self.assertGreaterEqual(分数, 0.9)
        self.assertIn("雪怪", 名称)


class 未匹配兵数量下降反馈测试(unittest.TestCase):
    def _任务(self, 前数量, 后数量):
        from 任务流程.主世界打鱼.进攻 import 进攻任务

        任务 = 进攻任务.__new__(进攻任务)
        数量 = {id(None): None}
        前 = np.zeros((101, 56, 3), np.uint8)
        后 = 前.copy()
        后[40:80, 10:50] = 200  # 选中高亮：大面积像素变化
        数量[id(前)] = 前数量
        数量[id(后)] = 后数量
        任务._识别槽位文本 = Mock(side_effect=lambda 图: id(图))
        任务._识别槽位数量 = Mock(side_effect=lambda 图, 文本: 数量.get(文本))
        任务.是否为灰色图片 = Mock(return_value=False)
        return 任务, 前, 后

    def test_未匹配兵数量未降_像素变化也不算接受(self):
        任务, 前, 后 = self._任务(30, 30)
        self.assertFalse(任务.判断下兵反馈(前, 后, {"类别": "兵种", "名称": "未匹配模板"}))

    def test_未匹配兵数量下降算接受(self):
        任务, 前, 后 = self._任务(30, 29)
        self.assertTrue(任务.判断下兵反馈(前, 后, {"类别": "兵种", "名称": "未匹配兵种模板"}))

    def test_数量读不到时沿用像素反馈_已匹配兵不受影响(self):
        任务, 前, 后 = self._任务(None, None)
        self.assertTrue(任务.判断下兵反馈(前, 后, {"类别": "兵种", "名称": "未匹配模板"}))
        任务, 前, 后 = self._任务(30, 30)
        self.assertTrue(任务.判断下兵反馈(前, 后, {"类别": "兵种", "名称": "兵种_雷龙"}))
        任务._识别槽位数量.assert_not_called()


if __name__ == "__main__":
    unittest.main()


# ---------------------------------------------------------------- 实机补充（N183B）
class 实机补充修复测试(unittest.TestCase):
    """N183B 05:35：夜世界“6 350 000”读成 3 500 000；选墙后火焰建筑被判“战斗中”。"""

    def test_夜世界金币首位G读成6(self):
        from 工具包.工具函数 import 单行资源识别
        from 模块.检测.OCR识别器 import 安全OCR引擎

        栏 = _图("night_resource_bar_6350000_rc183.png")
        行高 = 栏.shape[0] // 2
        引擎 = 安全OCR引擎()
        self.assertEqual(单行资源识别(引擎, 栏[:行高], 裁到数字范围=True), 6_350_000)
        self.assertEqual(单行资源识别(引擎, 栏[:行高], 允许完整识别=True, 裁到数字范围=True), 6_350_000)
        self.assertEqual(单行资源识别(引擎, 栏[行高:行高 * 2], 裁到数字范围=True), 6_024_000)

    def test_丢首位形态判定(self):
        from 任务流程.夜世界.更新夜世界账号资源状态 import 更新夜世界资源状态任务 as 类

        self.assertTrue(类._疑似丢首位(3_500_000, 6_500_000))
        self.assertTrue(类._疑似丢首位(2_360_000, 6_236_000))
        self.assertFalse(类._疑似丢首位(6_100_000, 6_500_000))
        self.assertFalse(类._疑似丢首位(3_500_001, 6_500_000))
        self.assertFalse(类._疑似丢首位(3_500_000, None))

    def test_丢首位复读一致也不采用_延时重读正确则采用(self):
        from 任务流程.夜世界.更新夜世界账号资源状态 import 更新夜世界资源状态任务

        任务 = 更新夜世界资源状态任务.__new__(更新夜世界资源状态任务)
        上下文 = SimpleNamespace(置脚本状态=Mock(), 脚本延时=Mock())
        任务._独立复读 = Mock(side_effect=[(3_500_000, 3_500_000), (3_500_000, 3_500_000)])
        self.assertEqual(任务._跳变复核(上下文, "金币", 3_500_000, "骤降", 6_500_000), 0)
        任务._独立复读 = Mock(side_effect=[(3_500_000, 3_500_000), (6_350_000, 6_350_000)])
        self.assertEqual(任务._跳变复核(上下文, "金币", 3_500_000, "骤降", 6_500_000), 6_350_000)

    def test_主页黄色战斗入口撤销红色放弃按钮兜底(self):
        from 模块.检测.模板匹配器 import 模板匹配引擎
        from 模块.检测.页面识别器 import 页面识别器

        识别器 = 页面识别器(模板匹配引擎())
        图 = _图("night_wall_selected_fire_red_rc183.png")
        self.assertGreaterEqual(识别器._红色放弃按钮分数(图), 0.90)  # 火焰建筑仍会拼出红块
        for 战斗中 in (False, True):
            self.assertEqual(识别器.识别(图, 战斗中=战斗中).页面, "夜世界主页")
        self.assertEqual(识别器.识别(_图("night_deploy_hp_bar_rc170.png"), 战斗中=True).页面, "战斗中")


class 新记忆后本轮重试测试(unittest.TestCase):
    def test_刚记住被拒分组本轮重选一次(self):
        任务 = _夜墙任务([{"金币": 5_000_000, "圣水": 5_000_000}], 设置=玩家设置(夜世界刷墙停止阈值比例=90))
        结果 = iter([False, True])

        def _升级(**_kw):
            ok = next(结果)
            if not ok:
                任务._刚记住拒绝分组 = True
            return ok

        任务._升级已选中夜世界城墙 = Mock(side_effect=_升级)
        with patch("任务流程.夜世界.升级夜世界城墙.更新夜世界资源状态任务") as 更新:
            更新.return_value.执行.return_value = True
            任务._刷墙循环(None)
        self.assertEqual(任务.通过建造菜单选中夜世界城墙.call_count, 2)
        self.assertEqual(任务.已升级块数, 1)

    def test_临时原因拒绝不重试_且块数上限不变(self):
        任务 = _夜墙任务([{"金币": 6_500_000, "圣水": 6_500_000}])
        任务._升级已选中夜世界城墙 = Mock(return_value=False)
        任务._刷墙循环(None)
        self.assertEqual(任务.通过建造菜单选中夜世界城墙.call_count, 1)
        任务 = _夜墙任务([{"金币": 6_500_000, "圣水": 6_500_000}])
        任务.最大升级块数 = 3
        with patch("任务流程.夜世界.升级夜世界城墙.更新夜世界资源状态任务") as 更新:
            更新.return_value.执行.return_value = True
            任务._刷墙循环(None)
        self.assertEqual(任务.已升级块数, 3)
