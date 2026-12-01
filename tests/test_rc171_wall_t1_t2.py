import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import tempfile

from 任务流程.升级城墙 import 城墙升级任务
from 数据库.任务数据库 import 任务数据库, 机器人设置
from 模块.运行节流与复盘 import (
    推断金水储存参考上限,
    金水是否达到刷墙阈值,
    尝试满仓顺手刷墙,
)


def _框(x: int, y: int, w: int = 80, h: int = 18):
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]


class T1_建造菜单刷墙测试(unittest.TestCase):
    def test_T1_建造菜单区域包含顶部标题且仅凭标题即可确认打开(self):
        self.assertEqual(城墙升级任务.建造菜单区域, (585, 0, 800, 540))
        self.assertGreaterEqual(城墙升级任务.建造菜单最大滑动次数, 18)

        # 实机画面仅含顶部标题“建筑和英雄”与普通防御列表（无“升级”字样）
        仅标题列表 = [
            [_框(620, 10), "建筑和英雄", 0.95],
            [_框(620, 120), "滚木手", 0.90],
            [_框(620, 200), "多人箭塔", 0.90],
        ]
        self.assertTrue(城墙升级任务.建造菜单已确认打开(仅标题列表))
        self.assertTrue(
            城墙升级任务.建造菜单已确认打开([[_框(620, 10), "建築和英雄", 0.95]])
        )

    def test_T1_残墙少于15块支持城墙关键词识别且拦截危险词(self):
        OCR = [
            [_框(610, 260), "城墙×5", 0.95],
            [_框(610, 282), "8000000", 0.95],
            [_框(610, 340), "城牆×3", 0.95],
            [_框(610, 362), "6000000", 0.95],
            [_框(610, 420), "wall x2", 0.92],
            [_框(610, 442), "9000000", 0.92],
            [_框(610, 480), "城墙宝石立即完成×20", 0.95],
            [_框(610, 502), "1000", 0.95],
            [_框(610, 520), "城墙炮×2", 0.95],
        ]
        条目 = 城墙升级任务.解析建造菜单城墙条目(OCR)
        self.assertEqual([项["数量"] for 项 in 条目], [3, 5, 2])
        self.assertEqual([项["费用"] for 项 in 条目], [6000000, 8000000, 9000000])
        self.assertFalse(any("宝石" in 项["文本"] for 项 in 条目))
        self.assertFalse(any("城墙炮" in 项["文本"] for 项 in 条目))

    def test_T1_建造菜单滚动循环每轮保活心跳且快速滑动不走未知页慢点击(self):
        任务 = 城墙升级任务.__new__(城墙升级任务)
        设备滑动 = Mock(return_value=True)
        保活 = Mock(return_value=True)
        安全点击 = Mock(return_value=True)
        普通点击 = Mock(return_value=True)

        上下文 = SimpleNamespace(
            停止事件=threading.Event(),
            置脚本状态=Mock(),
            保活心跳=保活,
            点击=普通点击,
            点击已确认安全按钮=安全点击,
            脚本延时=Mock(),
            滑动屏幕=Mock(),
            鼠标=SimpleNamespace(_设备=SimpleNamespace(滑动=设备滑动)),
        )

        # 第 0 轮只有标题和普通建筑，第 1 轮滚出普通建筑，第 2 轮出现残墙×4
        任务._识别建造菜单 = Mock(side_effect=[
            [[_框(620, 10), "建筑和英雄", 0.95], [_框(620, 150), "滚木手", 0.90]],
            [[_框(620, 10), "建筑和英雄", 0.95], [_框(620, 150), "火焰喷射器", 0.90]],
            [
                [_框(620, 10), "建筑和英雄", 0.95],
                [_框(620, 260), "城墙×4", 0.95],
                [_框(620, 282), "7000000", 0.95],
            ],
        ])

        self.assertTrue(任务.通过建造菜单选中城墙(上下文))
        # 每轮均保活心跳
        self.assertEqual(保活.call_count, 3)
        保活.assert_called_with("刷墙建造菜单搜索")
        # 走了快速设备滑动而非慢速贝塞尔滑动
        self.assertEqual(设备滑动.call_count, 2)
        上下文.滑动屏幕.assert_not_called()
        # 打开建造菜单走普通点击，已确认城墙条目与关闭 X 走安全点击
        普通点击.assert_called_once_with(*任务.建造按钮, 延时=1000, 是否精确点击=True)
        self.assertEqual(安全点击.call_count, 2)
        self.assertEqual(安全点击.call_args_list[1].args[:2], 任务.建造菜单关闭按钮)


class T2_刷墙阈值与顺手刷墙测试(unittest.TestCase):
    def test_T2_独立刷墙未达起始阈值不执行且日志打印正确金币阈值(self):
        任务 = 城墙升级任务.__new__(城墙升级任务)
        设置 = 机器人设置(
            开启刷墙=True,
            刷墙起始金币=8_000_000,
            刷墙起始圣水=9_000_000,
        )
        状态记录 = []
        上下文 = SimpleNamespace(
            机器人标志="bot_t2",
            停止事件=threading.Event(),
            置脚本状态=lambda msg: 状态记录.append(str(msg)),
            数据库=SimpleNamespace(获取机器人设置=Mock(return_value=设置)),
        )
        任务.上下文 = 上下文
        任务.检查功能开启 = Mock(return_value=True)
        任务.刷一次墙 = Mock(return_value=True)
        任务.获取当前墙体资源 = Mock(return_value=(3_000_000, 4_000_000))

        with patch("任务流程.升级城墙.更新家乡资源状态任务") as 假更新:
            假更新.return_value.执行.return_value = True
            self.assertTrue(任务.执行())

        任务.刷一次墙.assert_not_called()
        self.assertTrue(
            any("8000000" in msg and "9000000" in msg for msg in 状态记录),
            f"日志未分别打印金币与圣水起始阈值: {状态记录}",
        )

    def test_T2_独立刷墙资源达标后正常执行(self):
        任务 = 城墙升级任务.__new__(城墙升级任务)
        设置 = 机器人设置(
            开启刷墙=True,
            刷墙起始金币=8_000_000,
            刷墙起始圣水=9_000_000,
        )
        上下文 = SimpleNamespace(
            机器人标志="bot_t2",
            停止事件=threading.Event(),
            置脚本状态=Mock(),
            数据库=SimpleNamespace(获取机器人设置=Mock(return_value=设置)),
        )
        任务.上下文 = 上下文
        任务.检查功能开启 = Mock(return_value=True)
        任务.刷一次墙 = Mock(side_effect=[True, False])
        任务.获取当前墙体资源 = Mock(return_value=(8_500_000, 1_000_000))

        with patch("任务流程.升级城墙.更新家乡资源状态任务") as 假更新:
            假更新.return_value.执行.return_value = True
            self.assertTrue(任务.执行())

        self.assertEqual(任务.刷一次墙.call_count, 2)

    def test_T2_31M账号路过20M不误吸附为满仓(self):
        # 场景1：历史金币已见 31M（或 30.9M），当前圣水路过 20M、金币 20M -> 64% < 90%，不触发
        历史 = {"金币": 30_911_479, "圣水": 20_000_000}
        资源 = {"金币": 20_000_000, "圣水": 20_000_000, "黑油": 500_000, "识别成功": True}
        参考上限 = 推断金水储存参考上限(资源, 历史峰值=历史)
        self.assertEqual(参考上限["金币"], 31_000_000)
        self.assertEqual(参考上限["圣水"], 31_000_000)
        达标, _ = 金水是否达到刷墙阈值(资源, 阈值比例=90, 历史峰值=历史)
        self.assertFalse(达标)

        # 场景2：无历史峰值，单边金币路过 20M 容差带（19.8M），圣水 12M -> 不吸附、不触发
        单边资源 = {"金币": 19_800_000, "圣水": 12_000_000, "黑油": 500_000, "识别成功": True}
        self.assertEqual(推断金水储存参考上限(单边资源, 历史峰值=None), {})
        self.assertFalse(金水是否达到刷墙阈值(单边资源, 阈值比例=90, 历史峰值=None)[0])

        # 场景3：仅黑油满仓，金水远未达标 -> 顺手刷墙不触发
        仅黑油满 = {"金币": 10_000_000, "圣水": 10_000_000, "黑油": 500_000, "识别成功": True}
        with tempfile.TemporaryDirectory() as 临时目录:
            数据库 = 任务数据库(str(Path(临时目录) / "t2.db"))
            数据库.更新状态("bot_t2", "工人状态", {"空闲工人": 2, "工人总数": 6, "更新时间": time.time()})
            设置 = 机器人设置(满仓自动顺手刷墙=True, 刷墙资源阈值比例=90)
            机器人 = SimpleNamespace(设置=设置)
            上下文 = SimpleNamespace(
                机器人标志="bot_t2",
                数据库=数据库,
                设置=设置,
                停止事件=threading.Event(),
                置脚本状态=Mock(),
            )
            假墙任务 = Mock()
            self.assertFalse(
                尝试满仓顺手刷墙(机器人, 上下文, 仅黑油满, 历史峰值=历史, 墙任务类=假墙任务)
            )
            假墙任务.assert_not_called()

        # 场景4：资源 OCR 失败 -> fail-closed
        失败资源 = {"金币": 31_000_000, "圣水": 31_000_000, "识别成功": False}
        self.assertFalse(金水是否达到刷墙阈值(失败资源, 阈值比例=90, 历史峰值=历史)[0])


if __name__ == "__main__":
    unittest.main()
