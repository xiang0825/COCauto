"""rc183：主世界满仓刷墙一次触发后，若金/水仍在阈值以上就继续下一批，
刷到阈值以下再开战；任一批没有升级（无工人/资源不足/护栏）立即停止，且总批次有上限。"""
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from 数据库.任务数据库 import 任务数据库, 机器人设置
from 线程.自动化机器人 import 自动化机器人


def _跑一轮(资源序列, 每批块数):
    """资源序列：每次资源 OCR 依次返回的 (金币, 圣水)；每批块数：每次刷墙批次的升级块数。"""
    with tempfile.TemporaryDirectory() as 临时目录:
        数据库 = 任务数据库(str(Path(临时目录) / "loop.db"))
        设置 = 机器人设置(
            开启刷墙=False, 满仓自动顺手刷墙=True, 刷墙资源阈值比例=90,
            单次顺手刷墙上限=2, 资源打满后动作="继续打鱼", 黑油储存上限=500_000,
        )
        数据库.保存机器人设置("bot", 设置)
        数据库.更新状态("bot", "工人状态", {"空闲工人": 1, "工人总数": 6, "更新时间": time.time()})
        # 历史峰值含实机残留的误读 72,789,449（rc183 第一处修复的回归覆盖）
        数据库.更新状态("bot", "家乡资源", {"金币": 72_789_449, "圣水": 18_000_000, "黑油": 500_000, "识别成功": True})
        数据库.更新状态("bot", "家乡资源", {"金币": 31_000_000, "圣水": 31_000_000, "黑油": 400_000, "识别成功": True})

        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.机器人标志 = "bot"
        机器人.数据库 = 数据库
        机器人.停止事件 = threading.Event()
        for 名 in ("_进入并确认主世界", "_断线时恢复游戏连接", "_清理残留英雄升级详情",
                  "_打鱼间隙检查部落竞赛", "_战后连续确认主世界主页"):
            setattr(机器人, 名, Mock(return_value=True))
        机器人._满仓继续打鱼 = Mock(return_value=True)
        上下文 = SimpleNamespace(
            机器人标志="bot", 数据库=数据库, 设置=设置, 停止事件=机器人.停止事件,
            置脚本状态=Mock(), 脚本延时=Mock(),
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), np.uint8))),
            _资源计划已打满=False,
        )
        序列 = list(资源序列)

        def _资源更新(_上下文):
            金, 水 = 序列.pop(0) if len(序列) > 1 else 序列[0]
            数据库.更新状态("bot", "家乡资源", {"金币": 金, "圣水": 水, "黑油": 400_000, "识别成功": True})
            return SimpleNamespace(执行=Mock(return_value=True))

        def _打鱼(_上下文):
            机器人.停止事件.set()
            return SimpleNamespace(执行=Mock(return_value=True))

        批块 = list(每批块数)
        with patch("线程.自动化机器人.收集资源任务", return_value=SimpleNamespace(执行=Mock(return_value=True))), \
                patch("线程.自动化机器人.更新家乡资源状态任务", side_effect=_资源更新), \
                patch("线程.自动化机器人.主世界打鱼任务", side_effect=_打鱼) as 进攻, \
                patch("任务流程.升级城墙.城墙升级任务") as 墙类:
            def _刷墙(**_kw):
                上下文._本次顺手刷墙成功块数 = 批块.pop(0) if 批块 else 0
                return True
            墙类.return_value.执行.side_effect = _刷墙
            机器人._执行主世界刷资源计划(上下文, SimpleNamespace(执行=Mock(return_value=True)))
        日志 = [str(c.args[0]) for c in 上下文.置脚本状态.call_args_list if c.args]
        return 墙类.return_value.执行.call_count, 进攻.call_count, 日志


class 满仓刷墙多批测试(unittest.TestCase):
    def test_一批未降到阈值以下继续下一批然后开战(self):
        # 战前 31/31 → 第1批只升了金币墙 26/31 仍达标 → 第2批 26/26 → 开战
        批次, 进攻, 日志 = _跑一轮(
            [(31_000_000, 31_000_000), (26_000_000, 31_000_000), (26_000_000, 26_000_000)],
            [1, 1],
        )
        self.assertEqual(批次, 2)
        self.assertEqual(进攻, 1)
        self.assertTrue(any("继续下一批" in 行 for 行 in 日志))
        self.assertTrue(any("已降到阈值以下" in 行 for 行 in 日志))

    def test_一批即降到阈值以下不再追加(self):
        批次, 进攻, _ = _跑一轮([(31_000_000, 31_000_000), (26_000_000, 26_000_000)], [2])
        self.assertEqual(批次, 1)
        self.assertEqual(进攻, 1)

    def test_本批未升级立即停止不空转(self):
        批次, 进攻, _ = _跑一轮([(31_000_000, 31_000_000)], [0, 0, 0])
        self.assertEqual(批次, 1)
        self.assertEqual(进攻, 1)

    def test_批次有上限(self):
        批次, 进攻, _ = _跑一轮([(31_000_000, 31_000_000)], [1, 1, 1, 1, 1])
        self.assertEqual(批次, 自动化机器人.满仓刷墙最多连续批次)
        self.assertEqual(进攻, 1)

    def test_批后资源更新返回False立即停止不再进入下一批(self):
        with tempfile.TemporaryDirectory() as 临时目录:
            数据库 = 任务数据库(str(Path(临时目录) / "loop.db"))
            设置 = 机器人设置(
                开启刷墙=False, 满仓自动顺手刷墙=True, 刷墙资源阈值比例=90,
                单次顺手刷墙上限=2, 资源打满后动作="继续打鱼", 黑油储存上限=500_000,
            )
            数据库.保存机器人设置("bot", 设置)
            数据库.更新状态("bot", "工人状态", {"空闲工人": 1, "工人总数": 6, "更新时间": time.time()})
            数据库.更新状态("bot", "家乡资源", {"金币": 31_000_000, "圣水": 31_000_000, "黑油": 400_000, "识别成功": True})

            机器人 = 自动化机器人.__new__(自动化机器人)
            机器人.机器人标志 = "bot"
            机器人.数据库 = 数据库
            机器人.停止事件 = threading.Event()
            for 名 in ("_进入并确认主世界", "_断线时恢复游戏连接", "_清理残留英雄升级详情",
                      "_打鱼间隙检查部落竞赛", "_战后连续确认主世界主页"):
                setattr(机器人, 名, Mock(return_value=True))
            机器人._满仓继续打鱼 = Mock(return_value=True)
            上下文 = SimpleNamespace(
                机器人标志="bot", 数据库=数据库, 设置=设置, 停止事件=机器人.停止事件,
                置脚本状态=Mock(), 脚本延时=Mock(),
                op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), np.uint8))),
                _资源计划已打满=False,
            )
            更新结果 = [True, False]

            def _资源更新(_上下文):
                成功 = 更新结果.pop(0) if 更新结果 else False
                return SimpleNamespace(执行=Mock(return_value=成功))

            def _打鱼(_上下文):
                机器人.停止事件.set()
                return SimpleNamespace(执行=Mock(return_value=True))

            with patch("线程.自动化机器人.收集资源任务", return_value=SimpleNamespace(执行=Mock(return_value=True))), \
                    patch("线程.自动化机器人.更新家乡资源状态任务", side_effect=_资源更新), \
                    patch("线程.自动化机器人.主世界打鱼任务", side_effect=_打鱼) as 进攻, \
                    patch("任务流程.升级城墙.城墙升级任务") as 墙类:
                def _刷墙(**_kw):
                    上下文._本次顺手刷墙成功块数 = 1
                    return True
                墙类.return_value.执行.side_effect = _刷墙
                机器人._执行主世界刷资源计划(上下文, SimpleNamespace(执行=Mock(return_value=True)))

            self.assertEqual(墙类.return_value.执行.call_count, 1)
            self.assertEqual(进攻.call_count, 1)
            日志 = [str(c.args[0]) for c in 上下文.置脚本状态.call_args_list if c.args]
            self.assertTrue(any("资源更新失败，停止连续刷墙" in 行 for 行 in 日志))

    def test_批后新资源为None立即停止不再进入下一批(self):
        with tempfile.TemporaryDirectory() as 临时目录:
            数据库 = 任务数据库(str(Path(临时目录) / "loop.db"))
            设置 = 机器人设置(
                开启刷墙=False, 满仓自动顺手刷墙=True, 刷墙资源阈值比例=90,
                单次顺手刷墙上限=2, 资源打满后动作="继续打鱼", 黑油储存上限=500_000,
            )
            数据库.保存机器人设置("bot", 设置)
            数据库.更新状态("bot", "工人状态", {"空闲工人": 1, "工人总数": 6, "更新时间": time.time()})
            数据库.更新状态("bot", "家乡资源", {"金币": 31_000_000, "圣水": 31_000_000, "黑油": 400_000, "识别成功": True})

            机器人 = 自动化机器人.__new__(自动化机器人)
            机器人.机器人标志 = "bot"
            机器人.数据库 = 数据库
            机器人.停止事件 = threading.Event()
            for 名 in ("_进入并确认主世界", "_断线时恢复游戏连接", "_清理残留英雄升级详情",
                      "_打鱼间隙检查部落竞赛", "_战后连续确认主世界主页"):
                setattr(机器人, 名, Mock(return_value=True))
            机器人._满仓继续打鱼 = Mock(return_value=True)
            上下文 = SimpleNamespace(
                机器人标志="bot", 数据库=数据库, 设置=设置, 停止事件=机器人.停止事件,
                置脚本状态=Mock(), 脚本延时=Mock(),
                op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), np.uint8))),
                _资源计划已打满=False,
            )
            原取资源 = 机器人._取已确认家乡资源
            调用次 = {"n": 0}

            def _取资源(状态):
                调用次["n"] += 1
                if 调用次["n"] == 1:
                    return 原取资源(状态)
                return None

            机器人._取已确认家乡资源 = _取资源

            def _打鱼(_上下文):
                机器人.停止事件.set()
                return SimpleNamespace(执行=Mock(return_value=True))

            with patch("线程.自动化机器人.收集资源任务", return_value=SimpleNamespace(执行=Mock(return_value=True))), \
                    patch("线程.自动化机器人.更新家乡资源状态任务", return_value=SimpleNamespace(执行=Mock(return_value=True))), \
                    patch("线程.自动化机器人.主世界打鱼任务", side_effect=_打鱼) as 进攻, \
                    patch("任务流程.升级城墙.城墙升级任务") as 墙类:
                def _刷墙(**_kw):
                    上下文._本次顺手刷墙成功块数 = 1
                    return True
                墙类.return_value.执行.side_effect = _刷墙
                机器人._执行主世界刷资源计划(上下文, SimpleNamespace(执行=Mock(return_value=True)))

            self.assertEqual(墙类.return_value.执行.call_count, 1)
            self.assertEqual(进攻.call_count, 1)
            日志 = [str(c.args[0]) for c in 上下文.置脚本状态.call_args_list if c.args]
            self.assertTrue(any("资源未确认，停止连续刷墙" in 行 for 行 in 日志))



class 批内降到阈值以下即停测试(unittest.TestCase):
    """实机 H183_home_wall5：第 1 块后金/水已是 27M/26M（<90%），旧逻辑仍按上限再花 5M。"""

    def _任务(self, 判定):
        from 任务流程.升级城墙 import 城墙升级任务

        上下文 = SimpleNamespace(
            停止事件=threading.Event(), 置脚本状态=Mock(), _顺手刷墙模式=True,
            _顺手刷墙已降到阈值以下=判定,
        )
        任务 = 城墙升级任务.__new__(城墙升级任务)
        任务.上下文 = 上下文
        任务._默认最大升级块数 = 2
        任务._默认忽略开关 = True
        任务.刷一次墙 = Mock(return_value=True)
        return 任务, 上下文

    def test_第一块后已降到阈值以下不升第二块(self):
        判定 = Mock(return_value=True)
        任务, 上下文 = self._任务(判定)
        self.assertTrue(任务.执行())
        self.assertEqual(任务.刷一次墙.call_count, 1)
        self.assertEqual(上下文._本次顺手刷墙成功块数, 1)
        判定.assert_called_once()

    def test_仍达阈值按上限继续_判定异常不影响(self):
        任务, 上下文 = self._任务(Mock(return_value=False))
        self.assertTrue(任务.执行())
        self.assertEqual(任务.刷一次墙.call_count, 2)
        任务, 上下文 = self._任务(Mock(side_effect=RuntimeError("OCR")))
        self.assertTrue(任务.执行())
        self.assertEqual(任务.刷一次墙.call_count, 2)

    def test_尝试满仓顺手刷墙结束后恢复判定钩子(self):
        from 模块.运行节流与复盘 import 尝试满仓顺手刷墙

        上下文 = SimpleNamespace(置脚本状态=Mock(), 刷墙需要资源=False, 数据库=None)
        机器人 = SimpleNamespace(设置=机器人设置(满仓自动顺手刷墙=True))
        看到的 = {}

        class 假墙:
            def __init__(self, ctx, **_kw):
                看到的["钩子"] = getattr(ctx, "_顺手刷墙已降到阈值以下", None)

            def 执行(self, **_kw):
                上下文._本次顺手刷墙成功块数 = 1
                return True

        with patch("模块.运行节流与复盘.检查是否存在可用工人", return_value=(True, "可用建筑工人 1/6")):
            self.assertTrue(尝试满仓顺手刷墙(
                机器人, 上下文, {"金币": 31_000_000, "圣水": 31_000_000, "识别成功": True},
                {"金币": 31_000_000, "圣水": 31_000_000}, 墙任务类=假墙,
            ))
        self.assertTrue(callable(看到的["钩子"]))
        self.assertTrue(看到的["钩子"]())  # 无数据库时 fail-closed，停止继续刷墙
        self.assertIsNone(getattr(上下文, "_顺手刷墙已降到阈值以下"))

    def _获取阈值钩子(self, 数据库):
        from 模块.运行节流与复盘 import 尝试满仓顺手刷墙

        上下文 = SimpleNamespace(
            机器人标志="bot", 置脚本状态=Mock(), 刷墙需要资源=False, 数据库=数据库
        )
        机器人 = SimpleNamespace(
            设置=机器人设置(满仓自动顺手刷墙=True, 刷墙资源阈值比例=90)
        )
        看到的 = {}

        class 假墙:
            def __init__(self, ctx, **_kw):
                看到的["钩子"] = getattr(ctx, "_顺手刷墙已降到阈值以下", None)

            def 执行(self, **_kw):
                上下文._本次顺手刷墙成功块数 = 1
                return True

        with patch("模块.运行节流与复盘.检查是否存在可用工人", return_value=(True, "可用建筑工人 1/6")):
            self.assertTrue(尝试满仓顺手刷墙(
                机器人, 上下文, {"金币": 31_000_000, "圣水": 31_000_000, "识别成功": True},
                {"金币": 31_000_000, "圣水": 31_000_000}, 墙任务类=假墙,
            ))
        return 看到的["钩子"]

    def test_已降到阈值以下_读取失败fail_closed停止_正常按阈值判定(self):
        with tempfile.TemporaryDirectory() as 临时目录:
            数据库 = 任务数据库(str(Path(临时目录) / "hook.db"))
            数据库.更新状态("bot", "家乡资源", {"金币": 31_000_000, "圣水": 31_000_000, "黑油": 400_000, "识别成功": True})
            钩子 = self._获取阈值钩子(数据库)

            # (b1) OCR 更新返回 False → fail-closed 返回 True（停止）
            with patch("任务流程.更新主世界账号资源状态.更新家乡资源状态任务") as 更新类:
                更新类.return_value.执行.return_value = False
                self.assertTrue(钩子())

            # (b2) OCR 更新抛异常 → fail-closed 返回 True（停止）
            with patch("任务流程.更新主世界账号资源状态.更新家乡资源状态任务") as 更新类:
                更新类.return_value.执行.side_effect = RuntimeError("OCR crash")
                self.assertTrue(钩子())

            # (b3) 读取到的资源 识别成功=False → fail-closed 返回 True（停止）
            数据库.更新状态("bot", "家乡资源", {"金币": 31_000_000, "圣水": 31_000_000, "黑油": 400_000, "识别成功": False})
            with patch("任务流程.更新主世界账号资源状态.更新家乡资源状态任务") as 更新类:
                更新类.return_value.执行.return_value = True
                self.assertTrue(钩子())

            # (c1) 正常高于阈值（90% * 31M = 27.9M）→ 返回 False（继续）
            数据库.更新状态("bot", "家乡资源", {"金币": 29_000_000, "圣水": 26_000_000, "黑油": 400_000, "识别成功": True})
            with patch("任务流程.更新主世界账号资源状态.更新家乡资源状态任务") as 更新类:
                更新类.return_value.执行.return_value = True
                self.assertFalse(钩子())

            # (c2) 正常低于阈值 → 返回 True（停止）
            数据库.更新状态("bot", "家乡资源", {"金币": 26_000_000, "圣水": 26_000_000, "黑油": 400_000, "识别成功": True})
            with patch("任务流程.更新主世界账号资源状态.更新家乡资源状态任务") as 更新类:
                更新类.return_value.执行.return_value = True
                self.assertTrue(钩子())


if __name__ == "__main__":
    unittest.main()
