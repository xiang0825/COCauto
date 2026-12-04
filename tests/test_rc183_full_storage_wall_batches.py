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


if __name__ == "__main__":
    unittest.main()
