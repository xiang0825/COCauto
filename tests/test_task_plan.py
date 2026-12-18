import unittest
import threading
import sys
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import cv2

from 数据库.任务数据库 import (
    玩家设置,
    默认任务计划顺序,
    任务计划定义列表,
)
from 应用.日志模型 import 去掉实时前缀
from 应用.任务计划 import 生成任务计划
from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务
from 线程.自动化机器人 import 自动化机器人
from 工具包.工具函数 import 是否夜世界资源打满
from 任务流程.夜世界.更新夜世界账号资源状态 import 更新夜世界资源状态任务
from 任务流程.夜世界.收集圣水车 import 收集圣水车任务
from 任务流程.夜世界.夜世界打鱼.下兵 import 下兵
from 任务流程.夜世界.夜世界打鱼.等待进入战斗 import 等待进入战斗
from 任务流程.夜世界.夜世界打鱼.等待回营或第二场战斗 import 等待回营或第二次战斗
from 任务流程.建筑升级.寻找建筑 import 建筑查找模式
from 任务流程.兵种或法术升级 import 兵种或法术升级任务
from 任务流程.战宠升级 import 战宠升级任务
from 任务流程.建筑升级 import 建筑升级任务
from 任务流程.基础任务框架 import 任务上下文
from 核心.核心异常们 import 图像获取失败


class 任务计划测试(unittest.TestCase):
    def test_满仓待机检测到资源已下降后重新执行任务计划(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        机器人.停止原因 = ""
        设置 = 玩家设置(资源打满后动作="待机")
        机器人.数据库 = SimpleNamespace(
            获取设置=Mock(return_value=设置),
        )
        上下文 = SimpleNamespace(
            页面恢复失败=False,
            置脚本状态=Mock(),
            释放识别模型=Mock(),
            op=SimpleNamespace(安全清理=Mock()),
            脚本延时=Mock(),
        )
        机器人._初始化任务上下文 = Mock(return_value=(设置, 上下文))
        机器人._任务计划顺序 = Mock(return_value=["main_resource"])
        机器人._接管启动时战斗 = Mock(return_value=True)
        机器人._满仓待机并监测断线 = Mock(return_value=True)
        执行轮次 = 0

        def 执行任务项(*_参数):
            nonlocal 执行轮次
            执行轮次 += 1
            if 执行轮次 == 2:
                机器人.停止事件.set()
            return True, 执行轮次 == 1

        机器人._执行任务计划项 = Mock(side_effect=执行任务项)

        with patch("线程.自动化机器人.检测游戏登录状态任务") as 检测登录, \
                patch("线程.自动化机器人.启动模拟器任务") as 启动模拟器, \
                patch("线程.自动化机器人.检查图像任务") as 检查图像:
            检测登录.return_value.执行.return_value = True
            启动模拟器.return_value.执行.return_value = True
            检查图像.return_value.执行.return_value = True

            机器人._任务流程()

        self.assertEqual(机器人._执行任务计划项.call_count, 2)
        机器人._满仓待机并监测断线.assert_called_once()

    def test_全新机器人默认不启用业务任务(self):
        设置 = 玩家设置()
        机器人 = 自动化机器人.__new__(自动化机器人)
        self.assertEqual(机器人._任务计划顺序(设置), [])
        self.assertFalse(设置.是否刷主世界)
        self.assertFalse(设置.是否升级建议升级的建筑)
        self.assertEqual(设置.欲升级的英雄或建筑, [])

    def test_空任务计划拒绝启动且不连接设备(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.数据库 = SimpleNamespace(获取设置=Mock(return_value=玩家设置()))
        with patch("线程.自动化机器人.ADB设备操作类") as 设备类:
            with self.assertRaisesRegex(RuntimeError, "没有启用任何任务"):
                机器人.启动()
        设备类.assert_not_called()

    def test_启动早期检查返回时线程状态会收尾(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        机器人.停止原因 = ""
        机器人._初始化任务上下文 = Mock()
        上下文 = SimpleNamespace(
            op=SimpleNamespace(安全清理=Mock()),
            释放识别模型=Mock(),
        )
        机器人._初始化任务上下文.return_value = (玩家设置(), 上下文)

        with patch("线程.自动化机器人.检测游戏登录状态任务"), \
             patch("线程.自动化机器人.启动模拟器任务") as 启动模拟器, \
             patch("线程.自动化机器人.检查图像任务") as 检查图像:
            启动模拟器.return_value.执行.return_value = True
            检查图像.return_value.执行.return_value = False
            机器人._任务流程()

        self.assertTrue(机器人.停止事件.is_set())
        self.assertEqual(机器人.当前状态, "已停止")
        self.assertIn("提前结束", 机器人.停止原因)
        上下文.op.安全清理.assert_called_once()

    def test_截图异常退出时保留异常原因并标记已停止(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        机器人.停止原因 = ""
        上下文 = SimpleNamespace(
            op=SimpleNamespace(安全清理=Mock()),
            释放识别模型=Mock(),
            发送死亡通知=Mock(),
        )
        机器人._初始化任务上下文 = Mock(
            return_value=(玩家设置(), 上下文)
        )

        with patch("线程.自动化机器人.检测游戏登录状态任务"), \
             patch("线程.自动化机器人.启动模拟器任务") as 启动模拟器:
            启动模拟器.return_value.执行.side_effect = 图像获取失败("截图超时")
            机器人._任务流程()

        self.assertEqual(机器人.当前状态, "已停止")
        self.assertIn("截图超时", 机器人.停止原因)
        上下文.发送死亡通知.assert_called_once()

    def test_人工回到主世界后页面恢复失败会重新开始任务计划(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        机器人.停止原因 = ""
        设置 = 玩家设置()
        机器人.数据库 = SimpleNamespace(获取设置=Mock(return_value=设置))
        上下文 = SimpleNamespace(
            op=SimpleNamespace(安全清理=Mock()),
            释放识别模型=Mock(),
            置脚本状态=Mock(),
            页面恢复失败=False,
        )
        机器人._初始化任务上下文 = Mock(return_value=(设置, 上下文))
        机器人._接管启动时战斗 = Mock(return_value=True)
        机器人._任务计划顺序 = Mock(return_value=["main_resource"])
        调用次数 = 0

        def 执行任务项(*_参数):
            nonlocal 调用次数
            调用次数 += 1
            if 调用次数 == 1:
                return False, False
            机器人.停止事件.set()
            return True, False

        机器人._执行任务计划项 = Mock(side_effect=执行任务项)
        机器人._等待人工恢复主世界 = Mock(return_value=True)

        with patch("线程.自动化机器人.检测游戏登录状态任务") as 检测登录, \
             patch("线程.自动化机器人.启动模拟器任务") as 启动模拟器, \
             patch("线程.自动化机器人.检查图像任务") as 检查图像:
            检测登录.return_value.执行.return_value = True
            启动模拟器.return_value.执行.return_value = True
            检查图像.return_value.执行.return_value = True
            机器人._任务流程()

        self.assertEqual(机器人.当前状态, "已停止")
        self.assertNotIn("页面恢复失败", 机器人.停止原因)
        self.assertNotEqual(机器人.停止原因, "任务自然完成")
        self.assertEqual(机器人._执行任务计划项.call_count, 2)
        机器人._等待人工恢复主世界.assert_called_once_with(
            上下文, 检测登录.return_value
        )

    def test_下一场资源读取前英雄详情未关闭则不进攻(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        机器人._进入并确认主世界 = Mock(return_value=True)
        机器人._断线时恢复游戏连接 = Mock(return_value=True)
        机器人._清理残留英雄升级详情 = Mock(return_value=False)
        上下文 = SimpleNamespace(页面恢复失败=False, 置脚本状态=Mock())

        with patch("线程.自动化机器人.收集资源任务") as 收集资源, \
             patch("线程.自动化机器人.更新家乡资源状态任务") as 读取资源, \
             patch("线程.自动化机器人.主世界打鱼任务") as 打鱼:
            收集资源.return_value.执行.return_value = True
            self.assertFalse(机器人._执行主世界刷资源计划(上下文, Mock()))

        self.assertTrue(上下文.页面恢复失败)
        读取资源.assert_not_called()
        打鱼.assert_not_called()

    def test_残留英雄详情交给英雄专用关闭器而不当作主页(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        画面 = object()
        取图 = Mock(return_value=画面)
        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=取图),
            _当前画面是英雄升级详情=Mock(return_value=True),
            置脚本状态=Mock(),
        )

        with patch(
            "任务流程.建筑升级.升级英雄.升级英雄任务.关闭英雄升级页面",
            return_value=True,
        ) as 关闭器:
            self.assertTrue(机器人._清理残留英雄升级详情(上下文))

        取图.assert_called_once()
        关闭器.assert_called_once()
        self.assertTrue(any(
            "残留英雄升级详情" in 调用.args[0]
            for 调用 in 上下文.置脚本状态.call_args_list
        ))

    def test_残留英雄殿堂列表使用顶部入口收尾(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        画面 = object()
        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=画面)),
            _当前画面是英雄升级详情=Mock(return_value=False),
            置脚本状态=Mock(),
        )

        with patch(
            "任务流程.建筑升级.升级英雄.升级英雄任务._英雄殿堂文本仍在",
            return_value=True,
        ), patch(
            "任务流程.建筑升级.升级英雄.升级英雄任务._安全关闭英雄殿堂入口",
            return_value=True,
        ) as 关闭器:
            self.assertTrue(机器人._清理残留英雄升级详情(上下文))

        关闭器.assert_called_once()
        self.assertTrue(any(
            "英雄殿堂列表" in 调用.args[0]
            for 调用 in 上下文.置脚本状态.call_args_list
        ))

    def test_战后主页确认必须连续两帧(self):
        """结算过渡帧不能被当作下一轮入口。"""
        机器人 = 自动化机器人.__new__(自动化机器人)
        上下文 = SimpleNamespace(
            停止事件=threading.Event(),
            识别点击画面=Mock(side_effect=[
                SimpleNamespace(页面="主世界主页", 可信度=0.78),
                SimpleNamespace(页面="战斗结算", 可信度=0.92),
                SimpleNamespace(页面="主世界主页", 可信度=0.78),
                SimpleNamespace(页面="主世界主页", 可信度=0.78),
            ]),
            置脚本状态=Mock(),
            脚本延时=Mock(),
        )

        self.assertTrue(机器人._战后连续确认主世界主页(上下文))
        self.assertEqual(上下文.识别点击画面.call_count, 4)
        self.assertTrue(
            any("连续确认主世界主页" in 调用.args[0]
                for 调用 in 上下文.置脚本状态.call_args_list)
        )

    def test_世界任务开始时发现断线会先走游戏内重连(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        上下文 = SimpleNamespace(
            页面恢复失败=False,
            识别点击画面=Mock(
                return_value=SimpleNamespace(页面="断线弹窗")
            ),
            置脚本状态=Mock(),
        )
        检测登录 = Mock()
        检测登录.执行.return_value = True

        self.assertTrue(机器人._断线时恢复游戏连接(上下文, 检测登录))
        检测登录.执行.assert_called_once_with(首次登录=False)
        self.assertFalse(上下文.页面恢复失败)
        self.assertTrue(any("重新登入" in 调用.args[0] for 调用 in 上下文.置脚本状态.call_args_list))

    def test_升级任务开始前发现断线不会把弹窗当主页继续点击(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        上下文 = SimpleNamespace(页面恢复失败=False, 置脚本状态=Mock())
        机器人._进入并确认主世界 = Mock(return_value=True)
        机器人._断线时恢复游戏连接 = Mock(return_value=False)
        检测登录 = Mock()

        with patch("线程.自动化机器人.建筑升级任务") as 建筑任务:
            结果 = 机器人._执行升级计划("building", 上下文, 检测登录)

        self.assertFalse(结果)
        self.assertTrue(上下文.页面恢复失败)
        机器人._断线时恢复游戏连接.assert_called_once_with(上下文, 检测登录)
        建筑任务.assert_not_called()
        self.assertTrue(any("禁止执行升级操作" in 调用.args[0]
                            for 调用 in 上下文.置脚本状态.call_args_list))

    def test_战后资源识别前发现断线不会调用OCR(self):
        """战后断线弹窗必须先恢复，不能让 OCR 解析弹窗并抛异常。"""
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        状态 = SimpleNamespace(
            状态数据={"家乡资源": {"金币": 1000000, "圣水": 1000000, "黑油": 10000}}
        )
        上下文 = SimpleNamespace(
            页面恢复失败=False,
            数据库=SimpleNamespace(获取最新完整状态=Mock(return_value=状态), 获取近期家乡资源峰值=Mock(return_value={})),
            置脚本状态=Mock(),
            脚本延时=Mock(),
        )
        检测登录 = Mock()
        # 进入主世界、收集后两次通过；战斗结束后的预检发现断线并失败。
        机器人._断线时恢复游戏连接 = Mock(side_effect=[True, True, False])
        机器人._进入并确认主世界 = Mock(return_value=True)

        with patch("线程.自动化机器人.收集资源任务") as 收集资源, \
                patch("线程.自动化机器人.更新家乡资源状态任务") as 更新资源, \
                patch("线程.自动化机器人.主世界打鱼任务") as 打鱼, \
                patch("线程.自动化机器人.是否目标资源打满", return_value=False):
            更新资源.return_value.执行.return_value = True
            打鱼.return_value.执行.return_value = True
            结果 = 机器人._执行主世界刷资源计划(上下文, 检测登录)

        self.assertFalse(结果)
        self.assertEqual(更新资源.return_value.执行.call_count, 1)
        self.assertEqual(机器人._断线时恢复游戏连接.call_count, 3)

    def test_主世界战斗模式选择页跳过遮挡下的资源收集点击(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        上下文 = SimpleNamespace(
            页面恢复失败=False,
            _主世界战斗模式选择页=True,
            置脚本状态=Mock(),
            脚本延时=Mock(),
        )
        机器人._进入并确认主世界 = Mock(return_value=True)
        机器人._断线时恢复游戏连接 = Mock(side_effect=[True, False])

        with patch("线程.自动化机器人.收集资源任务") as 收集资源:
            结果 = 机器人._执行主世界刷资源计划(上下文, Mock())

        self.assertFalse(结果)
        收集资源.return_value.执行.assert_not_called()
        self.assertEqual(机器人._断线时恢复游戏连接.call_count, 2)

    def test_军队未满时资源计划不进入战后处理(self):
        """半满军队只请求冷却，不得伪装成一场已完成战斗。"""
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        状态 = SimpleNamespace(
            状态数据={"家乡资源": {"金币": 1000000, "圣水": 1000000, "黑油": 10000}}
        )
        上下文 = SimpleNamespace(
            页面恢复失败=False,
            数据库=SimpleNamespace(获取最新完整状态=Mock(return_value=状态), 获取近期家乡资源峰值=Mock(return_value={})),
            置脚本状态=Mock(),
            脚本延时=Mock(),
            请求任务计划等待=Mock(),
            任务计划等待秒=5.0,
        )
        检测登录 = Mock()
        with patch("线程.自动化机器人.收集资源任务") as 收集资源, \
                patch("线程.自动化机器人.更新家乡资源状态任务") as 更新资源, \
                patch("线程.自动化机器人.主世界打鱼任务") as 打鱼, \
                patch("线程.自动化机器人.是否目标资源打满", return_value=False):
            收集资源.return_value.执行.return_value = True
            更新资源.return_value.执行.return_value = True

            def 模拟半满入口():
                上下文._军队未满待机 = True
                return True

            打鱼.return_value.执行.side_effect = 模拟半满入口
            机器人._进入并确认主世界 = Mock(return_value=True)
            机器人._断线时恢复游戏连接 = Mock(side_effect=[True, True])

            self.assertTrue(
                机器人._执行主世界刷资源计划(上下文, 检测登录)
            )

        self.assertEqual(打鱼.return_value.执行.call_count, 1)
        上下文.请求任务计划等待.assert_called_once_with(60, "军队容量未满")
        self.assertFalse(getattr(上下文, "_军队未满待机", False))
        self.assertFalse(getattr(上下文, "_资源计划已打满", False))
        self.assertEqual(更新资源.return_value.执行.call_count, 1)
        self.assertFalse(上下文.页面恢复失败)

    def test_搜敌自然回营不算首战或收益并安全让出调度(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        状态 = SimpleNamespace(
            状态数据={"家乡资源": {"金币": 1000000, "圣水": 1000000, "黑油": 10000}}
        )
        上下文 = SimpleNamespace(
            页面恢复失败=False,
            数据库=SimpleNamespace(
                获取最新完整状态=Mock(return_value=状态),
                获取近期家乡资源峰值=Mock(return_value={}),
                更新状态=Mock(),
            ),
            置脚本状态=Mock(),
            脚本延时=Mock(),
            识别点击画面=Mock(),
        )
        机器人._进入并确认主世界 = Mock(return_value=True)
        机器人._断线时恢复游戏连接 = Mock(return_value=True)
        机器人._主世界收集资源 = Mock(return_value=True)
        机器人._清理残留英雄升级详情 = Mock(return_value=True)
        机器人._打鱼间隙检查部落竞赛 = Mock(return_value=True)
        机器人._战后连续确认主世界主页 = Mock(return_value=True)
        机器人._存在已到检查点的外层任务 = Mock(return_value="night_star")
        机器人._记录阵容收益 = Mock()

        def 搜敌自然回营():
            上下文._搜索阶段自然回营 = True
            return True

        with patch("线程.自动化机器人.更新家乡资源状态任务") as 更新资源, \
                patch("线程.自动化机器人.主世界打鱼任务") as 打鱼, \
                patch("线程.自动化机器人.是否目标资源打满", return_value=False):
            更新资源.return_value.执行.return_value = True
            打鱼.return_value.执行.side_effect = 搜敌自然回营
            self.assertTrue(机器人._执行主世界刷资源计划(上下文, Mock()))

        机器人._战后连续确认主世界主页.assert_called_once_with(上下文)
        self.assertTrue(上下文._内层让出外层调度)
        self.assertFalse(getattr(上下文, "_本次已打过一场", False))
        self.assertEqual(更新资源.return_value.执行.call_count, 1)
        上下文.数据库.更新状态.assert_not_called()
        机器人._记录阵容收益.assert_not_called()

    def test_主世界资源连续无法确认会安全退避(self):
        """资源 OCR 持续失败时必须退出当前轮并交给任务计划冷却。"""
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        状态 = SimpleNamespace(状态数据={})
        上下文 = SimpleNamespace(
            页面恢复失败=False,
            数据库=SimpleNamespace(
                获取最新完整状态=Mock(return_value=状态),
            ),
            置脚本状态=Mock(),
            脚本延时=Mock(),
            请求任务计划等待=Mock(),
        )
        延时次数 = {"值": 0}

        def 模拟延时(_毫秒):
            延时次数["值"] += 1
            if 延时次数["值"] >= 10:
                机器人.停止事件.set()

        上下文.脚本延时.side_effect = 模拟延时
        机器人._进入并确认主世界 = Mock(return_value=True)
        机器人._断线时恢复游戏连接 = Mock(return_value=True)
        机器人._清理残留英雄升级详情 = Mock(return_value=True)

        with patch("线程.自动化机器人.收集资源任务") as 收集资源, \
                patch("线程.自动化机器人.更新家乡资源状态任务") as 更新资源, \
                patch("线程.自动化机器人.主世界打鱼任务") as 打鱼:
            收集资源.return_value.执行.return_value = True
            更新资源.return_value.执行.return_value = False

            结果 = 机器人._执行主世界刷资源计划(上下文, Mock())

        self.assertTrue(结果)
        self.assertEqual(更新资源.return_value.执行.call_count, 9)
        上下文.请求任务计划等待.assert_called_once_with(
            60, "主世界资源连续无法识别"
        )
        打鱼.return_value.执行.assert_not_called()
        self.assertFalse(上下文.页面恢复失败)
        self.assertFalse(getattr(上下文, "_资源计划已打满", False))

    def test_明确资源打满才设置资源计划完成标志(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        机器人.数据库 = SimpleNamespace(
            获取设置=Mock(return_value=玩家设置(战利品优先级="均衡"))
        )
        状态 = SimpleNamespace(
            状态数据={"家乡资源": {"金币": 1000000, "圣水": 1000000, "黑油": 10000}}
        )
        上下文 = SimpleNamespace(
            页面恢复失败=False,
            数据库=SimpleNamespace(获取最新完整状态=Mock(return_value=状态), 获取近期家乡资源峰值=Mock(return_value={})),
            置脚本状态=Mock(),
            脚本延时=Mock(),
        )
        with patch("线程.自动化机器人.收集资源任务") as 收集资源, \
                patch("线程.自动化机器人.更新家乡资源状态任务") as 更新资源, \
                patch("线程.自动化机器人.主世界打鱼任务") as 打鱼, \
                patch("线程.自动化机器人.是否目标资源打满", return_value=True):
            收集资源.return_value.执行.return_value = True
            更新资源.return_value.执行.return_value = True
            机器人._进入并确认主世界 = Mock(return_value=True)
            机器人._断线时恢复游戏连接 = Mock(return_value=True)

            self.assertTrue(机器人._执行主世界刷资源计划(上下文, Mock()))

        self.assertTrue(getattr(上下文, "_资源计划已打满", False))
        打鱼.return_value.执行.assert_not_called()

    def test_黑水优先且黑水满仓时禁止发起下一场(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        机器人.数据库 = SimpleNamespace(
            获取设置=Mock(return_value=玩家设置(
                战利品优先级="黑水",
                黑油储存上限=480_000,
            ))
        )
        状态 = SimpleNamespace(状态数据={"家乡资源": {
            "金币": 17_090_286,
            "圣水": 25_000_000,
            "黑油": 480_000,
            "识别成功": True,
        }})
        上下文 = SimpleNamespace(
            页面恢复失败=False,
            数据库=SimpleNamespace(
                获取最新完整状态=Mock(return_value=状态),
                获取近期家乡资源峰值=Mock(return_value={}),
            ),
            置脚本状态=Mock(),
            脚本延时=Mock(),
        )
        机器人._进入并确认主世界 = Mock(return_value=True)
        机器人._断线时恢复游戏连接 = Mock(return_value=True)

        with patch("线程.自动化机器人.收集资源任务") as 收集资源, \
                patch("线程.自动化机器人.更新家乡资源状态任务") as 更新资源, \
                patch("线程.自动化机器人.主世界打鱼任务") as 打鱼:
            收集资源.return_value.执行.return_value = True
            更新资源.return_value.执行.return_value = True

            self.assertTrue(机器人._执行主世界刷资源计划(上下文, Mock()))

        self.assertTrue(getattr(上下文, "_资源计划已打满", False))
        打鱼.return_value.执行.assert_not_called()

    def test_满仓且设置继续打鱼时照常发起进攻(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        机器人.数据库 = SimpleNamespace(
            获取设置=Mock(return_value=玩家设置(
                战利品优先级="均衡", 资源打满后动作="继续打鱼",
            ))
        )
        状态 = SimpleNamespace(状态数据={"家乡资源": {
            "金币": 31_000_000, "圣水": 31_000_000, "黑油": 500_000, "识别成功": True,
        }})
        上下文 = SimpleNamespace(
            页面恢复失败=False,
            数据库=SimpleNamespace(
                获取最新完整状态=Mock(return_value=状态),
                获取近期家乡资源峰值=Mock(return_value={}),
            ),
            置脚本状态=Mock(),
            脚本延时=Mock(),
        )
        机器人._进入并确认主世界 = Mock(return_value=True)
        机器人._断线时恢复游戏连接 = Mock(return_value=True)

        def 打一场后停止():
            机器人.停止事件.set()
            return True

        with patch("线程.自动化机器人.收集资源任务") as 收集资源, \
                patch("线程.自动化机器人.更新家乡资源状态任务") as 更新资源, \
                patch("线程.自动化机器人.主世界打鱼任务") as 打鱼, \
                patch("线程.自动化机器人.是否目标资源打满", return_value=True):
            收集资源.return_value.执行.return_value = True
            更新资源.return_value.执行.return_value = True
            打鱼.return_value.执行.side_effect = 打一场后停止
            机器人._执行主世界刷资源计划(上下文, Mock())

        self.assertFalse(getattr(上下文, "_资源计划已打满", False))
        打鱼.return_value.执行.assert_called()
        日志 = " ".join(str(调用) for 调用 in 上下文.置脚本状态.call_args_list)
        self.assertIn("继续打鱼", 日志)

    def test_资源打满后动作接受继续打鱼(self):
        self.assertEqual(玩家设置(资源打满后动作="继续打鱼").资源打满后动作, "继续打鱼")
        self.assertEqual(玩家设置(资源打满后动作="乱填").资源打满后动作, "退出")

    def test_启动时已有战斗先回营再执行任务计划(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        上下文 = SimpleNamespace(
            _启动时已有战斗=True,
            页面恢复失败=False,
            置脚本状态=Mock(),
        )
        检测登录 = Mock()
        检测登录.执行.return_value = True
        with patch("任务流程.主世界打鱼.等待战斗结束并回营.等待战斗结束并回营任务") as 战斗任务:
            战斗任务.return_value.执行.return_value = True
            self.assertTrue(机器人._接管启动时战斗(上下文, 检测登录))

        战斗任务.return_value.执行.assert_called_once_with()
        检测登录.执行.assert_called_once_with(首次登录=False)
        self.assertFalse(上下文._启动时已有战斗)
        self.assertFalse(上下文._入口已进入战斗)
        self.assertTrue(any("允许继续执行任务计划" in 调用.args[0]
                            for 调用 in 上下文.置脚本状态.call_args_list))

    def test_启动时战斗开始倒计时会先接管下兵再回营(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        上下文 = SimpleNamespace(
            _启动时已有战斗=True,
            _启动时战斗需要部署=True,
            页面恢复失败=False,
            置脚本状态=Mock(),
        )
        检测登录 = Mock()
        检测登录.执行.return_value = True
        with patch("任务流程.主世界打鱼.进攻.进攻任务") as 进攻, \
                patch("任务流程.主世界打鱼.等待战斗结束并回营.等待战斗结束并回营任务") as 战斗任务:
            进攻.return_value.执行.return_value = True
            战斗任务.return_value.执行.return_value = True
            self.assertTrue(机器人._接管启动时战斗(上下文, 检测登录))

        进攻.return_value.执行.assert_called_once_with()
        战斗任务.return_value.执行.assert_called_once_with()

    def test_计划状态来自机器人配置(self):
        设置 = 玩家设置(
            是否刷主世界=True,
            是否刷夜世界=False,
            开启刷墙=True,
            欲升级的战宠="莱希",
            欲升级的兵种或法术="雷电法术",
        )

        计划 = {项["名称"]: 项 for 项 in 生成任务计划(设置)}

        self.assertEqual(计划["主世界刷资源"]["状态"], "已启用")
        self.assertEqual(计划["夜世界刷资源"]["状态"], "未启用")
        self.assertEqual(计划["刷墙"]["状态"], "已启用")
        self.assertIn("莱希", 计划["战宠升级"]["说明"])
        self.assertIn("雷电法术", 计划["兵种或法术研究"]["说明"])

    def test_空配置不生成任务(self):
        self.assertEqual(生成任务计划(None), [])

    def test_资源打满动作和任务顺序有默认值并可规范化(self):
        设置 = 玩家设置(资源打满后动作="未知值", 任务计划顺序=["night_resource", "night_resource", "unknown"])

        self.assertEqual(设置.资源打满后动作, "退出")
        self.assertEqual(设置.任务计划顺序[0], "night_resource")
        self.assertEqual(设置.任务计划顺序.count("night_resource"), 1)
        self.assertIn("main_resource", 设置.任务计划顺序)

    def test_旧天鹰任务键会被迁移掉(self):
        设置 = 玩家设置(任务计划顺序=["eagle", "main_resource", "eagle"])

        self.assertNotIn("eagle", 默认任务计划顺序)
        self.assertNotIn("eagle", 设置.任务计划顺序)

    def test_所有可选任务都有对应的计划入口(self):
        设置 = 玩家设置(
            是否刷主世界=True,
            是否部落竞赛接任务=True,
            是否刷夜世界=True,
            开启刷墙=True,
            是否升级建议升级的建筑=True,
            欲升级的英雄或建筑=["野蛮人之王"],
            欲升级的战宠="莱希",
            欲升级的兵种或法术="雷电法术",
        )
        机器人 = 自动化机器人.__new__(自动化机器人)

        self.assertEqual(
            set(机器人._任务计划顺序(设置)),
            {"event", "main_resource", "night_resource", "wall", "building", "hero", "pet", "research"},
        )

    def test_任务注册表同时覆盖默认顺序和实际分派(self):
        注册表键 = {定义.键 for 定义 in 任务计划定义列表}
        self.assertEqual(注册表键, set(默认任务计划顺序))

        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人._执行主世界刷资源计划 = Mock(return_value=True)
        机器人._执行夜世界刷资源计划 = Mock(return_value=True)
        机器人._执行刷墙计划 = Mock(return_value=True)
        机器人._执行升级计划 = Mock(return_value=True)
        机器人._执行部落竞赛计划 = Mock(return_value=True)
        机器人._执行保持不闲计划 = Mock(return_value=True)
        机器人._执行夜世界星星计划 = Mock(return_value=True)
        机器人._执行主世界星级奖励计划 = Mock(return_value=True)
        机器人._执行排位赛计划 = Mock(return_value=True)
        机器人._执行主世界面板日常计划 = Mock(return_value=True)
        机器人._执行炼金转换计划 = Mock(return_value=True)
        机器人._执行托管前置内政 = Mock(return_value=True)
        上下文 = SimpleNamespace(
            _资源计划已打满=False,
            置脚本状态=Mock(),
        )
        for 任务键 in 注册表键:
            结果, 资源打满 = 机器人._执行任务计划项(任务键, 上下文, object())
            self.assertTrue(结果, 任务键)
            self.assertFalse(资源打满, 任务键)

        未知结果 = 机器人._执行任务计划项("unknown", 上下文, object())
        self.assertEqual(未知结果, (False, False))

    def test_夜世界任务后主世界任务分派会恢复待命世界(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        上下文 = SimpleNamespace(
            _待命恢复世界="夜世界",
            _资源计划已打满=False,
            置脚本状态=Mock(),
        )

        def 检查主世界(*_args, **_kwargs):
            self.assertEqual(上下文._待命恢复世界, "主世界")
            return True

        机器人._执行刷墙计划 = Mock(side_effect=检查主世界)
        机器人._执行升级计划 = Mock(side_effect=检查主世界)
        机器人._执行部落竞赛计划 = Mock(side_effect=检查主世界)
        机器人._执行主世界刷资源计划 = Mock(side_effect=检查主世界)
        机器人._官方数据显示已满级 = Mock(return_value=False)

        for 任务键 in (
            "event", "main_resource", "wall", "building", "hero", "pet", "research"
        ):
            with self.subTest(任务键=任务键):
                上下文._待命恢复世界 = "夜世界"
                结果, 资源打满 = 机器人._执行任务计划项(任务键, 上下文, object())
                self.assertEqual((结果, 资源打满), (True, False))
                self.assertEqual(上下文._待命恢复世界, "主世界")

        def 检查夜世界(*_args, **_kwargs):
            self.assertEqual(上下文._待命恢复世界, "夜世界")
            return True

        机器人._执行夜世界刷资源计划 = Mock(side_effect=检查夜世界)
        上下文._待命恢复世界 = "夜世界"
        self.assertEqual(
            机器人._执行任务计划项("night_resource", 上下文, object()),
            (True, False),
        )

    def test_注册表每个任务都有可导入的实际执行入口(self):
        入口 = {
            "account_hosting": ("任务流程.日常.保持不闲", "保持不闲任务"),
            "event": ("任务流程.活动.部落竞赛", "部落竞赛任务"),
            "main_resource": ("任务流程.主世界打鱼", "主世界打鱼任务"),
            "night_resource": ("任务流程.夜世界.夜世界打鱼", "夜世界打鱼任务"),
            "wall": ("任务流程.升级城墙", "城墙升级任务"),
            "building": ("任务流程.建筑升级", "建筑升级任务"),
            "hero": ("任务流程.建筑升级", "建筑升级任务"),
            "pet": ("任务流程.战宠升级", "战宠升级任务"),
            "research": ("任务流程.兵种或法术升级", "兵种或法术升级任务"),
            "keep_busy": ("任务流程.日常.保持不闲", "保持不闲任务"),
            "night_star_bonus": ("任务流程.日常.夜世界星星", "夜世界星星任务"),
            "main_star_bonus": ("任务流程.日常.主世界星级奖励", "主世界星级奖励任务"),
            "ranked_battle": ("任务流程.主世界打鱼", "主世界打鱼任务"),
            "capital_donate": ("任务流程.日常.都城捐金币", "都城捐金币任务"),
            "capital_raid": ("任务流程.日常.都城突袭", "都城突袭任务"),
            "alchemist": ("任务流程.日常.炼金转换", "炼金转换任务"),
        }
        for 定义 in 任务计划定义列表:
            模块名, 对象名 = 入口[定义.键]
            执行入口 = getattr(import_module(模块名), 对象名)
            self.assertTrue(callable(执行入口), 定义.键)
            self.assertTrue(callable(getattr(执行入口, "执行", None)), 定义.键)

    def test_ADB初始化失败会安全停止并留下错误日志(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        机器人.数据库 = SimpleNamespace(
            获取设置=Mock(
                return_value=玩家设置(
                    ADB已确认模拟器=True,
                    ADB设备序列号="127.0.0.1:16416",
                )
            )
        )
        机器人.记录日志 = Mock()

        with patch(
            "线程.自动化机器人.ADB设备操作类",
            side_effect=RuntimeError("模拟 ADB 初始化失败"),
        ):
            机器人._任务流程()

        self.assertTrue(机器人.停止事件.is_set())
        self.assertIn("初始化失败", 机器人.停止原因)
        机器人.记录日志.assert_called_once()

    def test_旧配置里的通知字段读取时被忽略(self):
        from 数据库.任务数据库 import 任务数据库

        旧设置 = {
            "桌面通知": False,
            "企业微信webhook": "https://example.invalid/webhook",
            "状态上报间隔分钟": 30,
            "每日完成通知": True,
            "每日通知时间": "23:30",
            "开启刷墙": True,
        }
        规范化 = 任务数据库._规范化玩家设置JSON(旧设置)
        self.assertEqual(规范化, {"开启刷墙": True})
        设置 = 玩家设置(**规范化)
        for 字段 in 旧设置:
            if 字段 != "开启刷墙":
                self.assertFalse(hasattr(设置, 字段))

    def test_战利品优先级和自动配兵配置有安全默认值(self):
        设置 = 玩家设置(
            战利品优先级="未知",
            自动配兵玩法="未知",
            高速下兵方式="未知",
        )

        self.assertEqual(设置.战利品优先级, "均衡")
        self.assertEqual(设置.自动配兵玩法, "资源优先")
        self.assertTrue(设置.是否启用高速下兵)
        self.assertEqual(设置.高速下兵方式, "快速连点")

    def test_战利品评分会随优先级改变(self):
        金币优先 = 搜索目标敌人任务.计算战利品评分(800000, 100000, 1000, "金币")
        黑水优先 = 搜索目标敌人任务.计算战利品评分(100000, 100000, 8000, "黑水")

        self.assertGreater(金币优先, 700000)
        self.assertGreater(黑水优先, 700000)

    def test_日志面板会去掉实时消息时间前缀(self):
        self.assertEqual(
            去掉实时前缀("[14:33:41] 下兵成功"),
            "下兵成功",
        )
        self.assertEqual(去掉实时前缀("普通历史日志"), "普通历史日志")

    def test_刷墙资源不足会自动刷资源后重试一次(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        上下文 = SimpleNamespace(
            刷墙需要资源=False,
            置脚本状态=Mock(),
        )
        调用次数 = {"wall": 0}

        def 模拟升级(任务键, 当前上下文, _检测登录):
            调用次数[任务键] += 1
            当前上下文.刷墙需要资源 = 调用次数[任务键] == 1

        机器人._执行升级计划 = Mock(side_effect=模拟升级)
        机器人._执行主世界刷资源计划 = Mock(return_value=True)

        with patch("线程.自动化机器人.到主世界任务") as 回主世界:
            机器人._执行刷墙计划(上下文, object())

        self.assertEqual(调用次数["wall"], 2)
        机器人._执行主世界刷资源计划.assert_called_once()
        # 进入主世界已经由被测的主世界刷资源流程统一负责，避免重复点击。
        回主世界.assert_not_called()
        self.assertFalse(机器人.停止事件.is_set())

    def test_未选中主世界刷资源时刷墙不会越权调用(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        上下文 = SimpleNamespace(
            刷墙需要资源=False,
            页面恢复失败=False,
            _启用任务键集合=frozenset({"wall"}),
            置脚本状态=Mock(),
            请求任务计划等待=Mock(),
        )

        def 模拟刷墙(_任务键, 当前上下文, _检测登录):
            当前上下文.刷墙需要资源 = True
            return False

        机器人._执行升级计划 = Mock(side_effect=模拟刷墙)
        机器人._执行主世界刷资源计划 = Mock(return_value=True)

        结果, _ = 机器人._执行任务计划项("wall", 上下文, object())

        self.assertTrue(结果)
        机器人._执行主世界刷资源计划.assert_not_called()
        机器人._执行升级计划.assert_called_once_with("wall", 上下文, unittest.mock.ANY)
        上下文.请求任务计划等待.assert_called_once_with(
            60, "刷墙资源不足且主世界刷资源未选中"
        )
        self.assertTrue(any(
            "主世界刷资源未选中" in 调用.args[0]
            for 调用 in 上下文.置脚本状态.call_args_list
        ))

    def test_夜世界圣水车未完成时禁止继续下一场战斗(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        状态 = SimpleNamespace(
            状态数据={"夜世界资源": {"金币": 123456, "圣水": 234567, "识别成功": True}}
        )
        上下文 = SimpleNamespace(
            页面恢复失败=False,
            _夜世界大本营等级=7,
            数据库=SimpleNamespace(获取最新完整状态=Mock(return_value=状态), 获取近期家乡资源峰值=Mock(return_value={})),
            识别点击画面=Mock(return_value=SimpleNamespace(页面="夜世界主页")),
            置脚本状态=Mock(),
            脚本延时=Mock(),
        )

        with patch("线程.自动化机器人.到夜世界任务") as 回夜世界, \
                patch("线程.自动化机器人.收集资源任务"), \
                patch("线程.自动化机器人.更新夜世界资源状态任务") as 更新资源, \
                patch("线程.自动化机器人.收集圣水车任务") as 收集圣水车, \
                patch("线程.自动化机器人.夜世界打鱼任务") as 打鱼, \
                patch("线程.自动化机器人.是否夜世界资源打满", return_value=False) as 判断满仓:
            回夜世界.return_value.执行.return_value = True
            更新资源.return_value.执行.return_value = True
            收集圣水车.return_value.执行.return_value = False

            结果 = 机器人._执行夜世界刷资源计划(上下文, Mock())

        self.assertFalse(结果)
        self.assertTrue(上下文.页面恢复失败)
        打鱼.return_value.执行.assert_not_called()
        判断满仓.assert_called_once_with(
            {"金币": 123456, "圣水": 234567}, 模式="夜世界", 等级=7
        )
        self.assertTrue(
            any("禁止继续执行夜世界收集和下一场战斗" in 调用.args[0]
                for 调用 in 上下文.置脚本状态.call_args_list)
        )

    def test_夜世界没有圣水车时跳过收集但继续战斗(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        状态 = SimpleNamespace(
            状态数据={"夜世界资源": {"金币": 123456, "圣水": 234567, "识别成功": True}}
        )
        上下文 = SimpleNamespace(
            页面恢复失败=False,
            数据库=SimpleNamespace(获取最新完整状态=Mock(return_value=状态), 获取近期家乡资源峰值=Mock(return_value={})),
            识别点击画面=Mock(return_value=SimpleNamespace(页面="夜世界主页")),
            置脚本状态=Mock(),
            脚本延时=Mock(),
        )

        with patch("线程.自动化机器人.到夜世界任务") as 回夜世界, \
                patch("线程.自动化机器人.收集资源任务") as 收集资源, \
                patch("线程.自动化机器人.更新夜世界资源状态任务") as 更新资源, \
                patch("线程.自动化机器人.收集圣水车任务") as 收集圣水车, \
                patch("线程.自动化机器人.夜世界打鱼任务") as 打鱼:
            回夜世界.return_value.执行.return_value = True
            更新资源.return_value.执行.return_value = True
            收集资源.return_value.执行.return_value = True
            收集圣水车.return_value.执行.return_value = False
            收集圣水车.return_value._本轮未发现可收集圣水车 = True

            def 只测试一场战斗():
                机器人.停止事件.set()
                return True

            打鱼.return_value.执行.side_effect = 只测试一场战斗
            结果 = 机器人._执行夜世界刷资源计划(上下文, Mock())

        self.assertFalse(结果)
        self.assertTrue(上下文.页面恢复失败)
        self.assertEqual(收集资源.return_value.执行.call_count, 2)
        打鱼.return_value.执行.assert_called_once_with()
        self.assertTrue(
            any("跳过收集并继续夜世界资源流程" in 调用.args[0]
                for 调用 in 上下文.置脚本状态.call_args_list)
        )

    def test_夜世界入口暂不可用时保留主世界并请求退避(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        上下文 = SimpleNamespace(
            页面恢复失败=False,
            _夜世界入口暂不可用=True,
            置脚本状态=Mock(),
            请求任务计划等待=Mock(),
        )

        with patch("线程.自动化机器人.到夜世界任务") as 回夜世界:
            回夜世界.return_value.执行.return_value = False
            结果 = 机器人._执行夜世界刷资源计划(上下文, Mock())

        self.assertTrue(结果)
        self.assertFalse(上下文.页面恢复失败)
        上下文.请求任务计划等待.assert_called_once_with(60, "夜世界入口暂不可用")
        self.assertFalse(getattr(上下文, "_资源计划已打满", False))
        self.assertTrue(
            any("安全跳过夜世界任务" in 调用.args[0]
                for 调用 in 上下文.置脚本状态.call_args_list)
        )

    def test_刷墙普通无操作不会被当成页面故障(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        上下文 = SimpleNamespace(
            刷墙需要资源=False,
            页面恢复失败=False,
        )
        机器人._执行升级计划 = Mock(return_value=True)

        结果 = 机器人._执行刷墙计划(上下文, Mock())

        self.assertTrue(结果)
        self.assertFalse(上下文.页面恢复失败)

    def test_夜世界没有确认下兵时停止后续英雄点击(self):
        任务 = 下兵.__new__(下兵)
        上下文 = SimpleNamespace(
            页面恢复失败=False,
            脚本延时=Mock(),
            置脚本状态=Mock(),
        )
        任务.上下文 = 上下文
        任务.执行下兵操作 = Mock(return_value=False)

        self.assertFalse(任务.执行())
        self.assertTrue(上下文.页面恢复失败)
        任务.执行下兵操作.assert_called_once()

    def test_夜世界星级奖励过渡不会被当成战斗开始(self):
        任务 = 等待进入战斗.__new__(等待进入战斗)
        页面序列 = iter([
            SimpleNamespace(页面="战斗星级奖励"),
            SimpleNamespace(页面="战斗中"),
        ])
        上下文 = SimpleNamespace(
            页面恢复失败=False,
            _战斗中=False,
            识别点击画面=Mock(side_effect=lambda: next(页面序列)),
            处理战斗星级奖励弹窗=Mock(return_value=True),
            点击=Mock(return_value=True),
            置脚本状态=Mock(),
            脚本延时=Mock(),
            停止事件=threading.Event(),
        )
        任务.上下文 = 上下文

        self.assertTrue(任务.执行())
        上下文.处理战斗星级奖励弹窗.assert_called_once_with()
        self.assertTrue(上下文._战斗中)
        上下文.点击.assert_called_once_with(
            150, 520, 是否精确点击=True
        )
        self.assertTrue(any(
            "星级奖励过渡" in 调用.args[0]
            for 调用 in 上下文.置脚本状态.call_args_list
        ))

    def test_夜世界未知过渡经专用倒计时复核后才允许下兵(self):
        任务 = 等待进入战斗.__new__(等待进入战斗)
        上下文 = SimpleNamespace(
            页面恢复失败=False,
            _战斗中=False,
            识别点击画面=Mock(return_value=SimpleNamespace(页面="未知")),
            点击=Mock(return_value=True),
            置脚本状态=Mock(),
            脚本延时=Mock(),
            停止事件=threading.Event(),
        )
        任务.上下文 = 上下文
        任务._页面已确认夜世界战斗 = Mock(return_value=True)

        self.assertTrue(任务.执行())
        任务._页面已确认夜世界战斗.assert_called_once()
        上下文.点击.assert_called_once_with(
            150, 520, 是否精确点击=True
        )

    def test_夜世界换兵箭头点击被拒绝时不确认进入战斗(self):
        任务 = 等待进入战斗.__new__(等待进入战斗)
        上下文 = SimpleNamespace(
            点击=Mock(return_value=False),
            置脚本状态=Mock(),
        )
        任务.上下文 = 上下文
        任务.是否出现图片 = Mock(return_value=(True, (200, 520)))

        self.assertFalse(任务.是否出现换兵种箭头())
        上下文.点击.assert_called_once_with(182, 492)
        self.assertTrue(any(
            "换兵种箭头点击被安全输入层拒绝" in 调用.args[0]
            for 调用 in 上下文.置脚本状态.call_args_list
        ))

    def test_夜世界后台英雄技能点击被拒绝时停止线程(self):
        class 假事件:
            def __init__(self):
                self.等待次数 = 0
                self.已停止 = False

            def wait(self, _超时):
                self.等待次数 += 1
                return self.已停止 or self.等待次数 > 3

            def set(self):
                self.已停止 = True

        import pathlib
        import cv2

        满格帧 = cv2.imread(str(
            pathlib.Path(__file__).resolve().parent / "fixtures" / "night_hero_charge_full_rc188.jpg"
        ))
        任务 = 下兵.__new__(下兵)
        # rc188：只在连续两帧 3 级满格时点击英雄卡中心（旧版盲点 42,554 点空）。
        上下文 = SimpleNamespace(
            点击=Mock(return_value=False),
            置脚本状态=Mock(),
            op=SimpleNamespace(获取屏幕图像cv=Mock(side_effect=lambda *a, **k: 满格帧.copy())),
        )
        任务.上下文 = 上下文
        线程 = Mock()

        with patch(
            "任务流程.夜世界.夜世界打鱼.下兵.threading.Event",
            return_value=假事件(),
        ), patch(
            "任务流程.夜世界.夜世界打鱼.下兵.threading.Thread",
            return_value=线程,
        ) as 创建线程:
            任务.启动后台放英雄技能()
            工作函数 = 创建线程.call_args.kwargs["target"]
            事件 = 上下文.英雄技能标志
            工作函数()

        上下文.点击.assert_called_once_with(80, 540)
        self.assertTrue(事件.已停止)
        self.assertTrue(any(
            "英雄技能点击被安全输入层拒绝" in 调用.args[0]
            for 调用 in 上下文.置脚本状态.call_args_list
        ))

    def test_夜世界圣水车收集按钮被拒绝时不关闭面板并报告失败(self):
        任务 = 收集圣水车任务.__new__(收集圣水车任务)
        上下文 = SimpleNamespace(
            点击=Mock(return_value=False),
            脚本延时=Mock(),
            置脚本状态=Mock(),
        )
        任务.上下文 = 上下文
        任务.执行OCR识别 = Mock(return_value=[])
        任务._是否圣水车标题 = Mock(return_value=True)
        任务._查找OCR文本中心 = Mock(return_value=(588, 507))

        self.assertFalse(任务.尝试收集圣水())
        上下文.点击.assert_called_once_with(588, 507)
        self.assertTrue(any(
            "圣水车收集按钮点击被安全输入层拒绝" in 调用.args[0]
            for 调用 in 上下文.置脚本状态.call_args_list
        ))

    def test_圣水车收集后只在确认圣水车页面时点击关闭(self):
        任务 = 收集圣水车任务.__new__(收集圣水车任务)
        页面识别器 = SimpleNamespace(
            识别=Mock(side_effect=[
                SimpleNamespace(页面="圣水车弹窗"),
                SimpleNamespace(页面="夜世界主页"),
            ]),
            定位圣水车弹窗按钮=Mock(return_value={"关闭": (650, 40, 690, 80)}),
        )
        截图 = np.zeros((600, 800, 3), dtype=np.uint8)
        点击关闭 = Mock(return_value=True)
        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=截图)),
            _获取点击页面识别器=lambda: 页面识别器,
            点击已确认安全按钮=点击关闭,
            脚本延时=Mock(),
            置脚本状态=Mock(),
        )
        任务.上下文 = 上下文

        self.assertTrue(任务._关闭圣水车面板并确认主页())

        页面识别器.定位圣水车弹窗按钮.assert_called_once_with(截图)
        点击关闭.assert_called_once_with(670, 60, 延时=180)
        self.assertEqual(页面识别器.识别.call_count, 2)

    def test_圣水车收集后识别到升级面板不点其关闭按钮(self):
        任务 = 收集圣水车任务.__new__(收集圣水车任务)
        页面识别器 = SimpleNamespace(
            识别=Mock(return_value=SimpleNamespace(页面="升级详情弹窗")),
            定位圣水车弹窗按钮=Mock(return_value=None),
        )
        截图 = np.zeros((600, 800, 3), dtype=np.uint8)
        点击关闭 = Mock(return_value=True)
        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=截图)),
            _获取点击页面识别器=lambda: 页面识别器,
            点击已确认安全按钮=点击关闭,
            脚本延时=Mock(),
            置脚本状态=Mock(),
        )
        任务.上下文 = 上下文

        self.assertFalse(任务._关闭圣水车面板并确认主页())

        self.assertTrue(任务._输入已拒绝)
        页面识别器.定位圣水车弹窗按钮.assert_not_called()
        点击关闭.assert_not_called()

    def test_夜世界第二场下兵失败不会继续等待回营点击(self):
        任务 = 等待回营或第二次战斗.__new__(等待回营或第二次战斗)
        上下文 = SimpleNamespace(
            页面恢复失败=False,
            置脚本状态=Mock(),
            脚本延时=Mock(),
        )
        任务.上下文 = 上下文
        任务.是否出现换兵种箭头 = Mock(return_value=True)
        任务.尝试点击回营按钮 = Mock(return_value=False)

        with patch("任务流程.夜世界.夜世界打鱼.等待回营或第二场战斗.下兵") as 下兵任务:
            下兵任务.return_value.执行.return_value = False
            self.assertFalse(任务.执行())

        self.assertTrue(上下文.页面恢复失败)
        任务.尝试点击回营按钮.assert_not_called()

    def test_夜世界回营星级奖励不会触发第二场下兵(self):
        任务 = 等待回营或第二次战斗.__new__(等待回营或第二次战斗)
        页面序列 = iter([
            SimpleNamespace(页面="战斗星级奖励"),
            SimpleNamespace(页面="战斗结算"),
        ])
        上下文 = SimpleNamespace(
            页面恢复失败=False,
            _战斗中=True,
            识别点击画面=Mock(side_effect=lambda: next(页面序列)),
            处理战斗星级奖励弹窗=Mock(return_value=True),
            置脚本状态=Mock(),
            脚本延时=Mock(),
        )
        任务.上下文 = 上下文
        任务.是否出现换兵种箭头 = Mock(return_value=True)
        任务.尝试点击回营按钮 = Mock(return_value=True)

        with patch("任务流程.夜世界.夜世界打鱼.等待回营或第二场战斗.下兵") as 下兵任务:
            self.assertTrue(任务.执行())

        上下文.处理战斗星级奖励弹窗.assert_called_once_with()
        下兵任务.assert_not_called()
        任务.是否出现换兵种箭头.assert_not_called()
        self.assertTrue(any(
            "阻止第二场下兵" in 调用.args[0]
            for 调用 in 上下文.置脚本状态.call_args_list
        ))

    def test_官方评分弹窗只定位稍后按钮(self):
        OCR结果 = [
            ([[250, 230], [550, 230], [550, 265], [250, 265]],
             "為《部落衡突》分", 0.9),
            ([[230, 290], [570, 290], [570, 325], [230, 325]],
             "請在GooglePlay中為《部落衢突》分或發表", 0.9),
            ([[190, 345], [280, 345], [280, 385], [190, 385]],
             "稍後", 0.9),
            ([[430, 345], [570, 345], [570, 385], [430, 385]],
             "不再顯示", 0.9),
        ]
        坐标 = 任务上下文._定位官方评分弹窗稍后按钮(OCR结果)
        self.assertEqual(坐标, (235, 365))

    def test_官方评分弹窗只点击稍后并阻断当前输入(self):
        OCR结果 = [
            ([[250, 230], [550, 230], [550, 265], [250, 265]],
             "為《部落衡突》分", 0.9),
            ([[230, 290], [570, 290], [570, 325], [230, 325]],
             "請在GooglePlay中為《部落衢突》分或發表", 0.9),
            ([[190, 345], [280, 345], [280, 385], [190, 385]],
             "稍後", 0.9),
            ([[430, 345], [570, 345], [570, 385], [430, 385]],
             "不再顯示", 0.9),
        ]
        上下文 = SimpleNamespace(
            _战斗中=False,
            _内存保护已触发=False,
            _定位官方评分弹窗稍后按钮=任务上下文._定位官方评分弹窗稍后按钮,
            是否内存异常=任务上下文.是否内存异常,
            获取OCR引擎=Mock(return_value=Mock(return_value=(OCR结果, None))),
            点击已确认安全按钮=Mock(return_value=True),
            置脚本状态=Mock(),
        )

        self.assertTrue(任务上下文.清理官方评分弹窗(上下文, object()))
        上下文.点击已确认安全按钮.assert_called_once_with(235, 365, 延时=350)
        self.assertTrue(any(
            "禁止点击评论和不再显示" in 调用.args[0]
            for 调用 in 上下文.置脚本状态.call_args_list
        ))

    def test_夜世界回营不再使用裸低阈值模板坐标(self):
        任务 = 等待回营或第二次战斗.__new__(等待回营或第二次战斗)
        屏幕 = object()
        识别器 = Mock()
        识别器.识别.return_value = SimpleNamespace(页面="主世界主页")
        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=屏幕)),
            _获取点击页面识别器=Mock(return_value=识别器),
            点击=Mock(),
            置脚本状态=Mock(),
        )
        任务.上下文 = 上下文
        任务.是否出现图片 = Mock(return_value=(True, (400, 490)))

        self.assertFalse(任务.尝试点击回营按钮())
        任务.是否出现图片.assert_not_called()
        上下文.点击.assert_not_called()

    def test_夜世界结算视觉确认后使用安全回营按钮(self):
        任务 = 等待回营或第二次战斗.__new__(等待回营或第二次战斗)
        识别器 = Mock()
        识别器.识别.return_value = SimpleNamespace(页面="战斗结算")
        识别器.定位结算回营按钮.return_value = (400, 508)
        安全点击 = Mock(return_value=True)
        获取屏幕 = Mock(return_value=object())
        上下文 = SimpleNamespace(
            _战斗中=True,
            op=SimpleNamespace(获取屏幕图像cv=获取屏幕),
            _获取点击页面识别器=Mock(return_value=识别器),
            点击已确认安全按钮=安全点击,
            置脚本状态=Mock(),
            清除战斗结算保护状态=Mock(),
        )
        任务.上下文 = 上下文
        任务.是否出现图片 = Mock(return_value=(False, (0, 0)))

        self.assertTrue(任务.尝试点击回营按钮())
        self.assertEqual(识别器.定位结算回营按钮.call_count, 2)
        self.assertEqual(获取屏幕.call_count, 2)
        self.assertTrue(all(
            调用.kwargs.get("强制刷新") is True
            for 调用 in 获取屏幕.call_args_list
        ))
        安全点击.assert_called_once_with(400, 508, 延时=300)
        self.assertFalse(上下文._战斗中)
        上下文.清除战斗结算保护状态.assert_called_once_with()

    def test_星级奖励弹窗使用中央安全确定按钮(self):
        上下文 = 任务上下文.__new__(任务上下文)
        上下文._内存保护已触发 = False
        上下文._战斗中 = False
        上下文._战斗结束已确认 = True
        上下文._获取点击页面识别器 = Mock(return_value=SimpleNamespace(
            识别=Mock(return_value=SimpleNamespace(页面="战斗星级奖励")),
            定位战斗星级奖励确定按钮=Mock(return_value=(400, 468)),
        ))
        上下文._获取点击识别截图 = Mock(return_value=object())
        上下文.点击已确认安全按钮 = Mock(return_value=True)
        上下文.置脚本状态 = Mock()

        self.assertTrue(上下文.处理战斗星级奖励弹窗())
        上下文.点击已确认安全按钮.assert_called_once_with(400, 468, 延时=300)
        self.assertFalse(上下文._战斗结束已确认)
        self.assertIsNone(上下文._最近点击页面结果)

    def test_夜世界有限批次下兵不依赖旧版完成模板(self):
        任务 = 下兵.__new__(下兵)
        上下文 = SimpleNamespace(
            停止事件=threading.Event(),
            点击=Mock(return_value=True),
            置脚本状态=Mock(),
        )
        任务.上下文 = 上下文

        self.assertTrue(任务.执行下兵操作())
        self.assertEqual(上下文.点击.call_count, len(下兵.兵种槽位) * 13)
        self.assertTrue(any(
            "有限批次下兵" in 调用.args[0]
            for 调用 in 上下文.置脚本状态.call_args_list
        ))

    def test_夜世界部分下兵成功后拒绝仍禁止英雄和后续槽位(self):
        for 拒绝序号 in (3, 14):
            with self.subTest(拒绝序号=拒绝序号):
                任务 = 下兵.__new__(下兵)
                上下文 = SimpleNamespace(
                    停止事件=threading.Event(), 页面恢复失败=False,
                    点击=Mock(side_effect=[True] * (拒绝序号 - 1) + [False]),
                    置脚本状态=Mock(), 脚本延时=Mock(),
                )
                任务.上下文 = 上下文
                任务._等待真实战斗画面 = Mock(return_value=True)
                任务.异常处理 = Mock()
                任务.启动后台放英雄技能 = Mock()
                self.assertFalse(任务.执行())
                self.assertEqual(上下文.点击.call_count, 拒绝序号)
                self.assertTrue(上下文.页面恢复失败)
                任务.异常处理.assert_not_called()
                任务.启动后台放英雄技能.assert_not_called()

    def test_夜世界结算出现在兵槽切换时交给回营流程(self):
        任务 = 下兵.__new__(下兵)
        上下文 = SimpleNamespace(
            停止事件=threading.Event(), 页面恢复失败=False,
            点击=Mock(side_effect=[True] * 13 + [False]),
            识别点击画面=Mock(return_value=SimpleNamespace(页面="战斗结算")),
            置脚本状态=Mock(), 脚本延时=Mock(),
        )
        任务.上下文 = 上下文
        任务._等待真实战斗画面 = Mock(return_value=True)
        任务.异常处理 = Mock()
        任务.启动后台放英雄技能 = Mock()

        self.assertTrue(任务.执行())
        self.assertFalse(上下文.页面恢复失败)
        self.assertEqual(上下文.点击.call_count, 14)
        任务.启动后台放英雄技能.assert_not_called()
        self.assertTrue(any(
            "交给回营流程" in 调用.args[0]
            for 调用 in 上下文.置脚本状态.call_args_list
        ))

    def test_夜世界一批下兵中收到停止请求不继续点下一兵(self):
        任务 = 下兵.__new__(下兵)
        停止 = threading.Event()
        def 点击(*args, **kwargs):
            if 上下文.点击.call_count == 2:
                停止.set()
            return True
        上下文 = SimpleNamespace(
            停止事件=停止, 点击=Mock(side_effect=点击), 置脚本状态=Mock(),
        )
        任务.上下文 = 上下文
        self.assertFalse(任务.执行下兵操作())
        self.assertEqual(上下文.点击.call_count, 2)

    def test_非主页时最多单次ESC并确认主世界主页(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        键盘 = Mock()
        上下文 = SimpleNamespace(
            键盘=键盘,
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=object())),
            脚本延时=Mock(),
            置脚本状态=Mock(),
        )
        with patch("线程.自动化机器人.模板匹配引擎") as 引擎工厂:
            引擎工厂.return_value.执行匹配.side_effect = [
                (False, (0, 0), None),
                (False, (0, 0), None),
                (True, (0, 0), None),
                (True, (0, 0), None),
            ]
            self.assertTrue(机器人._确保主世界主页面(上下文))

        self.assertEqual(键盘.按字符按压.call_count, 1)
        self.assertFalse(上下文.页面恢复失败)

    def test_已经是主世界主页时不发送ESC(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        键盘 = Mock()
        上下文 = SimpleNamespace(
            键盘=键盘,
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=object())),
            脚本延时=Mock(),
            置脚本状态=Mock(),
        )
        with patch("线程.自动化机器人.模板匹配引擎") as 引擎工厂:
            引擎工厂.return_value.执行匹配.return_value = (True, (0, 0), None)
            self.assertTrue(机器人._确保主世界主页面(上下文))

        键盘.按字符按压.assert_not_called()
        self.assertFalse(上下文.页面恢复失败)

    def test_主页上方详情弹窗会先安全关闭并重新取帧(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        键盘 = Mock()
        初始画面, 关闭后画面 = object(), object()
        获取画面 = Mock(side_effect=[初始画面, 关闭后画面])
        关闭详情 = Mock(return_value=True)
        上下文 = SimpleNamespace(
            键盘=键盘,
            op=SimpleNamespace(获取屏幕图像cv=获取画面),
            关闭升级详情弹窗=关闭详情,
            脚本延时=Mock(),
            置脚本状态=Mock(),
        )

        with patch("线程.自动化机器人.模板匹配引擎") as 引擎工厂:
            引擎工厂.return_value.执行匹配.return_value = (True, (0, 0), None)
            self.assertTrue(机器人._确保主世界主页面(上下文))

        关闭详情.assert_called_once_with(初始画面)
        self.assertEqual(获取画面.call_count, 2)
        键盘.按字符按压.assert_not_called()

    def test_哥布林宝石提示露出主页锚点仍安全停止(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        画面 = np.zeros((600, 800, 3), dtype=np.uint8)
        cv2.rectangle(画面, (365, 100), (740, 412), (220, 220, 220), -1)
        cv2.rectangle(画面, (700, 108), (730, 150), (20, 20, 210), -1)
        cv2.rectangle(画面, (490, 326), (613, 398), (60, 210, 80), -1)
        上下文 = SimpleNamespace(
            键盘=Mock(),
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=画面)),
            停止事件=threading.Event(),
            脚本延时=Mock(),
            置脚本状态=Mock(),
        )
        with patch("线程.自动化机器人.模板匹配引擎") as 引擎工厂:
            引擎工厂.return_value.执行匹配.return_value = (True, (0, 0), None)
            self.assertFalse(机器人._确保主世界主页面(上下文))
            引擎工厂.return_value.执行匹配.assert_not_called()
        self.assertTrue(上下文.页面恢复失败)
        self.assertTrue(上下文.停止事件.is_set())
        上下文.键盘.按字符按压.assert_not_called()

    def test_世界转场后页级主页确认会跳过ESC(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        键盘 = Mock()
        页面结果 = [
            SimpleNamespace(页面="未知", 世界="未知", 可信度=0.0),
            SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.78),
        ]
        上下文 = SimpleNamespace(
            键盘=键盘,
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=object())),
            识别点击画面=Mock(side_effect=页面结果),
            脚本延时=Mock(),
            置脚本状态=Mock(),
        )
        with patch("线程.自动化机器人.模板匹配引擎") as 引擎工厂:
            引擎工厂.return_value.执行匹配.return_value = (False, (0, 0), None)
            self.assertTrue(机器人._确保主世界主页面(上下文))

        键盘.按字符按压.assert_not_called()
        self.assertFalse(上下文.页面恢复失败)

    def test_进入主世界已处于模式选择页时不搜索飞艇(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        模式页 = SimpleNamespace(
            页面="主世界战斗模式选择", 世界="主世界", 可信度=0.96
        )
        上下文 = SimpleNamespace(
            识别点击画面=Mock(return_value=模式页),
            脚本延时=Mock(),
            置脚本状态=Mock(),
        )

        with patch("线程.自动化机器人.到主世界任务") as 世界任务:
            self.assertTrue(
                机器人._进入并确认主世界(
                    上下文, "测试", 允许模式选择页=True
                )
            )

        世界任务.return_value.执行.assert_not_called()
        self.assertTrue(上下文._主世界战斗模式选择页)

    def test_主世界主页确认失败时禁止继续(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        键盘 = Mock()
        上下文 = SimpleNamespace(
            键盘=键盘,
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=object())),
            脚本延时=Mock(),
            置脚本状态=Mock(),
        )
        with patch("线程.自动化机器人.模板匹配引擎") as 引擎工厂:
            引擎工厂.return_value.执行匹配.return_value = (False, (0, 0), None)
            self.assertFalse(机器人._确保主世界主页面(上下文, 2, 3))

        self.assertEqual(键盘.按字符按压.call_count, 3)
        self.assertTrue(上下文.页面恢复失败)

    def test_战斗回营失败时禁止开启下一轮(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        机器人._进入并确认主世界 = Mock(return_value=True)
        机器人._取已确认家乡资源 = Mock(
            return_value={"金币": 1, "圣水": 1, "黑油": 0}
        )
        状态 = SimpleNamespace(状态数据={"家乡资源": {"金币": 1, "圣水": 1, "黑油": 0}})
        上下文 = SimpleNamespace(
            数据库=SimpleNamespace(获取最新完整状态=Mock(return_value=状态), 获取近期家乡资源峰值=Mock(return_value={})),
            识别点击画面=Mock(return_value=SimpleNamespace(页面="主世界主页")),
            置脚本状态=Mock(),
            脚本延时=Mock(),
        )
        检测登录 = Mock()

        with patch("线程.自动化机器人.收集资源任务"), \
             patch("线程.自动化机器人.更新家乡资源状态任务") as 更新资源, \
             patch("线程.自动化机器人.主世界打鱼任务") as 打鱼, \
             patch("线程.自动化机器人.是否目标资源打满", return_value=False):
            更新资源.return_value.执行.return_value = True
            打鱼.return_value.执行.return_value = False

            结果 = 机器人._执行主世界刷资源计划(上下文, 检测登录)

        self.assertFalse(结果)
        self.assertTrue(上下文.页面恢复失败)
        打鱼.return_value.执行.assert_called_once()
        检测登录.assert_not_called()
        self.assertTrue(
            any("禁止开始下一轮" in 调用.args[0] for 调用 in 上下文.置脚本状态.call_args_list)
        )

    def test_刷墙任务异常结束且非资源不足时禁止继续任务计划(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        机器人._执行升级计划 = Mock(return_value=False)
        上下文 = SimpleNamespace(
            页面恢复失败=False,
            刷墙需要资源=False,
            置脚本状态=Mock(),
        )

        结果 = 机器人._执行刷墙计划(上下文, Mock())

        self.assertFalse(结果)
        self.assertTrue(上下文.页面恢复失败)
        机器人._执行升级计划.assert_called_once_with("wall", 上下文, unittest.mock.ANY)
        self.assertTrue(any(
            "禁止继续其他任务和点击" in 调用.args[0]
            for 调用 in 上下文.置脚本状态.call_args_list
        ))

    def test_刷墙补资源失败返回明确失败而不是隐式None(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()

        def 模拟刷墙(_任务键, 上下文, _检测登录):
            上下文.刷墙需要资源 = True
            return False

        机器人._执行升级计划 = Mock(side_effect=模拟刷墙)
        机器人._执行主世界刷资源计划 = Mock(return_value=False)
        上下文 = SimpleNamespace(
            页面恢复失败=False,
            刷墙需要资源=False,
            置脚本状态=Mock(),
        )

        结果 = 机器人._执行刷墙计划(上下文, Mock())

        self.assertFalse(结果)
        机器人._执行主世界刷资源计划.assert_called_once()
        self.assertTrue(any(
            "禁止重新打开城墙面板" in 调用.args[0]
            for 调用 in 上下文.置脚本状态.call_args_list
        ))

    def test_夜世界资源缺失或识别失败不会被当成零资源(self):
        self.assertIsNone(
            自动化机器人._取已确认夜世界资源(
                SimpleNamespace(状态数据={})
            )
        )

    def test_战后资源同时大幅下降时判为OCR错位(self):
        self.assertFalse(
            自动化机器人._资源快照变化可信(
                {"金币": 4_077_019, "圣水": 29_080_484, "黑油": 294_101},
                {"金币": 480_441, "圣水": 596_149, "黑油": 300_149},
            )
        )

    def test_战后单项资源大幅下降也判为OCR错位(self):
        self.assertFalse(
            自动化机器人._资源快照变化可信(
                {"金币": 1_273_187, "圣水": 220_943_231, "黑油": 359_340},
                {"金币": 12_943_637, "圣水": 2_132_062, "黑油": 364_450},
            )
        )
        self.assertFalse(
            自动化机器人._资源快照变化可信(
                {"金币": 13_380_831, "圣水": 211_262, "黑油": 364_450},
                {"金币": 13_808_831, "圣水": 21_282_648, "黑油": 703},
            )
        )

    def test_资源小幅变化仍然可信(self):
        self.assertTrue(
            自动化机器人._资源快照变化可信(
                {"金币": 4_077_019, "圣水": 2_080_484, "黑油": 294_101},
                {"金币": 3_500_000, "圣水": 1_900_000, "黑油": 300_149},
            )
        )
        self.assertIsNone(
            自动化机器人._取已确认夜世界资源(
                SimpleNamespace(状态数据={
                    "夜世界资源": {
                        "金币": 0,
                        "圣水": 0,
                        "识别成功": False,
                    }
                })
            )
        )

    def test_夜世界资源打满必须同时确认金币和圣水(self):
        self.assertFalse(是否夜世界资源打满({"金币": 1000000, "圣水": 123456}))
        self.assertTrue(是否夜世界资源打满({"金币": 1000000, "圣水": 2000000}))

    def test_夜世界资源识别失败不会覆盖数据库(self):
        上下文 = SimpleNamespace(
            置脚本状态=Mock(),
            数据库=Mock(),
        )
        任务 = 更新夜世界资源状态任务.__new__(更新夜世界资源状态任务)
        任务.上下文 = 上下文
        任务.识别当前资源 = Mock(return_value={
            "金币": 0,
            "圣水": 0,
            "总资源": 0,
            "识别成功": False,
        })

        self.assertFalse(任务.执行())
        上下文.数据库.更新状态.assert_not_called()

    def test_夜世界资源仅单项非零时不算识别成功(self):
        上下文 = SimpleNamespace(
            op=SimpleNamespace(
                获取屏幕图像cv=Mock(return_value=np.zeros((102, 200, 3), dtype=np.uint8))
            ),
            置脚本状态=Mock(),
        )
        任务 = 更新夜世界资源状态任务.__new__(更新夜世界资源状态任务)
        任务.上下文 = 上下文
        任务.ocr引擎 = object()

        with patch(
            "任务流程.夜世界.更新夜世界账号资源状态.单行资源识别",
            side_effect=[0, 1_000_000],
        ):
            结果 = 任务.识别当前资源(上下文)

        self.assertFalse(结果["识别成功"])

    def test_研究实验室不可用时作为正常跳过不阻断任务计划(self):
        上下文 = SimpleNamespace(
            设置=玩家设置(欲升级的兵种或法术="雷电法术"),
            页面恢复失败=False,
            置脚本状态=Mock(),
            数据库=Mock(),
        )
        任务 = 兵种或法术升级任务.__new__(兵种或法术升级任务)
        任务.上下文 = 上下文
        任务.数据库 = 上下文.数据库
        任务._检查冷却时间 = Mock(return_value=True)
        with patch("任务流程.兵种或法术升级.打开研究面板任务") as 打开研究面板:
            打开研究面板.return_value.执行.return_value = False
            self.assertTrue(任务.执行())

        self.assertFalse(上下文.页面恢复失败)
        self.assertTrue(
            any("实验室不可用或已有升级中" in 调用.args[0]
                for 调用 in 上下文.置脚本状态.call_args_list)
        )

    def test_战宠小屋不可用时作为正常跳过不阻断任务计划(self):
        上下文 = SimpleNamespace(
            设置=玩家设置(欲升级的战宠="莱希"),
            页面恢复失败=False,
            置脚本状态=Mock(),
            数据库=Mock(
                获取最新完整状态=Mock(return_value=SimpleNamespace(状态数据={}))
            ),
        )
        任务 = 战宠升级任务.__new__(战宠升级任务)
        任务.上下文 = 上下文
        任务.数据库 = 上下文.数据库
        with patch("任务流程.战宠升级.寻找战宠小屋任务") as 寻找小屋:
            寻找小屋.return_value.执行.return_value = False
            self.assertTrue(任务.执行())

        self.assertFalse(上下文.页面恢复失败)

    def test_建筑和英雄未配置时作为正常跳过不阻断任务计划(self):
        上下文 = SimpleNamespace(
            设置=玩家设置(
                欲升级的英雄或建筑=[],
                是否升级建议升级的建筑=False,
            ),
            置脚本状态=Mock(),
        )
        任务 = 建筑升级任务.__new__(建筑升级任务)
        任务.上下文 = 上下文

        self.assertTrue(任务.执行())
        self.assertTrue(
            any("跳过升级建筑任务" in 调用.args[0]
                for 调用 in 上下文.置脚本状态.call_args_list)
        )

    def test_固定建筑英雄目标和建议列表同轮执行且第二个别名不重复扫描(self):
        def 请求等待(秒数, 原因=""):
            上下文.任务计划等待秒 = max(上下文.任务计划等待秒, 秒数)
            上下文._任务计划等待原因 = 原因

        上下文 = SimpleNamespace(
            设置=玩家设置(
                欲升级的英雄或建筑=["兵营"],
                是否升级建议升级的建筑=True,
                建筑升级检查间隔=0,
            ),
            页面恢复失败=False,
            任务计划等待秒=5.0,
            置脚本状态=Mock(),
            请求任务计划等待=请求等待,
        )
        数据库 = Mock(
            获取最新完整状态=Mock(return_value=SimpleNamespace(状态数据={})),
            更新状态=Mock(),
        )
        任务 = 建筑升级任务.__new__(建筑升级任务)
        任务.上下文 = 上下文
        任务.数据库 = 数据库
        任务._清理残留研究目标页 = Mock(return_value=True)
        任务._升级提交后确认主世界 = Mock(return_value=True)

        with patch("任务流程.建筑升级.更新工人状态任务") as 工人状态, \
             patch("任务流程.建筑升级.寻找建筑") as 寻找, \
             patch("任务流程.建筑升级.升级普通建筑任务") as 升级建筑:
            工人状态.return_value.执行.return_value = True
            工人状态.return_value.是否有空闲工人.side_effect = [True, True, False]
            寻找.side_effect = [
                SimpleNamespace(执行=Mock(return_value=True), 当前建筑="兵营", 建筑列表=[]),
                SimpleNamespace(执行=Mock(return_value=True), 当前建筑="箭塔", 建筑列表=["箭塔"]),
            ]
            升级建筑.return_value.执行.return_value = True

            self.assertTrue(任务.执行())
            第二个别名 = 建筑升级任务.__new__(建筑升级任务)
            第二个别名.上下文 = 上下文
            第二个别名.数据库 = 数据库
            self.assertTrue(第二个别名.执行())

        self.assertEqual(寻找.call_count, 2)
        self.assertEqual(
            [调用.args[2] for 调用 in 寻找.call_args_list],
            [建筑查找模式.指定建筑, 建筑查找模式.建议升级中的第一个可用建筑],
        )
        self.assertGreaterEqual(上下文.任务计划等待秒, 60)

    def test_英雄当前不可升级安全跳过且不记录建筑任务失败(self):
        上下文 = SimpleNamespace(
            设置=玩家设置(
                欲升级的英雄或建筑=["野蛮人之王"],
                是否升级建议升级的建筑=False,
                建筑升级检查间隔=0,
            ),
            页面恢复失败=False,
            置脚本状态=Mock(),
        )
        数据库 = Mock(
            获取最新完整状态=Mock(return_value=SimpleNamespace(状态数据={})),
            更新状态=Mock(),
        )
        任务 = 建筑升级任务.__new__(建筑升级任务)
        任务.上下文 = 上下文
        任务.数据库 = 数据库

        with patch("任务流程.建筑升级.更新工人状态任务") as 工人状态, \
             patch("任务流程.建筑升级.寻找建筑") as 寻找, \
             patch("任务流程.建筑升级.升级英雄任务") as 升级英雄:
            工人状态.return_value.执行.return_value = True
            工人状态.return_value.是否有空闲工人.return_value = True
            寻找.return_value.执行.return_value = True
            寻找.return_value.当前建筑 = "野蛮人之王"
            升级英雄.return_value.执行.return_value = False
            升级英雄.return_value.安全跳过 = True

            self.assertTrue(任务.执行())

        self.assertFalse(any(
            "建筑升级失败记录已写入数据库" in 调用.args[0]
            for 调用 in 上下文.置脚本状态.call_args_list
        ))
        self.assertTrue(any(
            "不阻断后续任务" in 调用.args[0]
            for 调用 in 上下文.置脚本状态.call_args_list
        ))

    def test_建议建筑无安全目标时请求检查退避而不是五秒重试(self):
        上下文 = SimpleNamespace(
            设置=玩家设置(
                欲升级的英雄或建筑=[],
                是否升级建议升级的建筑=True,
                建筑升级检查间隔=0,
            ),
            页面恢复失败=False,
            置脚本状态=Mock(),
            请求任务计划等待=Mock(),
        )
        数据库 = Mock(
            获取最新完整状态=Mock(return_value=SimpleNamespace(状态数据={})),
            更新状态=Mock(),
        )
        任务 = 建筑升级任务.__new__(建筑升级任务)
        任务.上下文 = 上下文
        任务.数据库 = 数据库

        with patch("任务流程.建筑升级.更新工人状态任务") as 工人状态, \
             patch("任务流程.建筑升级.寻找建筑") as 寻找:
            工人状态.return_value.执行.return_value = True
            工人状态.return_value.是否有空闲工人.return_value = True
            寻找.return_value.执行.return_value = False
            寻找.return_value.安全跳过 = True

            self.assertTrue(任务.执行())

        上下文.请求任务计划等待.assert_called_once()
        self.assertGreaterEqual(
            上下文.请求任务计划等待.call_args.args[0], 60
        )

    def test_建议候选全部安全跳过后不再做转场工人OCR(self):
        """本轮候选处理完后直接退避，不能把转场空帧记录成任务失败。"""
        上下文 = SimpleNamespace(
            设置=玩家设置(
                欲升级的英雄或建筑=[],
                是否升级建议升级的建筑=True,
                建筑升级检查间隔=0,
            ),
            页面恢复失败=False,
            置脚本状态=Mock(),
            请求任务计划等待=Mock(),
        )
        数据库 = Mock(
            获取最新完整状态=Mock(return_value=SimpleNamespace(状态数据={})),
            更新状态=Mock(),
        )
        任务 = 建筑升级任务.__new__(建筑升级任务)
        任务.上下文 = 上下文
        任务.数据库 = 数据库

        第一个候选 = SimpleNamespace(
            执行=Mock(return_value=True),
            当前建筑="頭號殺手",
            建筑列表=["頭號殺手", "復活法術"],
        )
        第二个候选 = SimpleNamespace(
            执行=Mock(return_value=True),
            当前建筑="復活法術",
            建筑列表=["頭號殺手", "復活法術"],
        )
        第一个升级 = SimpleNamespace(执行=Mock(return_value=False), 安全跳过=True)
        第二个升级 = SimpleNamespace(执行=Mock(return_value=False), 安全跳过=True)

        with patch("任务流程.建筑升级.更新工人状态任务") as 工人状态, \
             patch("任务流程.建筑升级.寻找建筑", side_effect=[第一个候选, 第二个候选]) as 寻找, \
             patch("任务流程.建筑升级.升级普通建筑任务", side_effect=[第一个升级, 第二个升级]):
            工人状态.return_value.执行.side_effect = [True, True]
            工人状态.return_value.是否有空闲工人.return_value = True

            self.assertTrue(任务.执行())

        self.assertEqual(工人状态.return_value.执行.call_count, 2)
        上下文.请求任务计划等待.assert_called_once()
        self.assertGreaterEqual(
            上下文.请求任务计划等待.call_args.args[0], 60
        )
        self.assertFalse(any(
            "建筑升级失败记录已写入数据库" in 调用.args[0]
            for 调用 in 上下文.置脚本状态.call_args_list
        ))

    def test_固定建筑提交后先收尾面板再结束任务(self):
        上下文 = SimpleNamespace(
            设置=玩家设置(
                欲升级的英雄或建筑=["兵营"],
                是否升级建议升级的建筑=False,
                建筑升级检查间隔=0,
            ),
            置脚本状态=Mock(),
            请求任务计划等待=Mock(),
        )
        数据库 = Mock(
            获取最新完整状态=Mock(return_value=SimpleNamespace(状态数据={})),
            更新状态=Mock(),
        )
        任务 = 建筑升级任务.__new__(建筑升级任务)
        任务.上下文 = 上下文
        任务.数据库 = 数据库

        with patch("任务流程.建筑升级.更新工人状态任务") as 工人状态, \
             patch("任务流程.建筑升级.寻找建筑") as 寻找, \
             patch("任务流程.建筑升级.升级普通建筑任务") as 升级建筑:
            工人状态.return_value.执行.return_value = True
            工人状态.return_value.是否有空闲工人.return_value = True
            寻找.return_value.执行.return_value = True
            寻找.return_value.当前建筑 = "兵营"
            升级建筑.return_value.执行.return_value = True
            任务._升级提交后确认主世界 = Mock(return_value=True)

            self.assertTrue(任务.执行())

        任务._升级提交后确认主世界.assert_called_once_with()
        上下文.请求任务计划等待.assert_called_once()


class 满仓内层调度与净变化防护测试(unittest.TestCase):
    def _构造记忆数据库(self, 初始家乡资源):
        状态数据 = {"家乡资源": dict(初始家乡资源)}
        记录历史 = []

        def 更新状态(键, 值):
            if 值 is None:
                状态数据.pop(键, None)
            else:
                状态数据[键] = dict(值) if isinstance(值, dict) else 值
            记录历史.append((键, 值))

        return (
            SimpleNamespace(
                获取最新完整状态=Mock(side_effect=lambda : SimpleNamespace(状态数据=dict(状态数据))),
                获取近期家乡资源峰值=Mock(return_value={}),
                更新状态=Mock(side_effect=更新状态),
            ),
            状态数据,
            记录历史,
        )

    def test_无消耗战后大幅负跳变恢复战前快照且禁止写入净变化(self):
        战前 = {"金币": 20_000_000, "圣水": 20_000_000, "黑油": 200_000, "识别成功": True}
        战后错读 = {"金币": 15_000_000, "圣水": 20_100_000, "黑油": 201_000, "识别成功": True}
        数据库, 状态数据, 记录历史 = self._构造记忆数据库(战前)
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        机器人.数据库 = SimpleNamespace(
            获取设置=Mock(return_value=玩家设置(资源打满后动作="继续打鱼"))
        )
        机器人._进入并确认主世界 = Mock(return_value=True)
        机器人._断线时恢复游戏连接 = Mock(return_value=True)
        机器人._清理残留英雄升级详情 = Mock(return_value=True)
        机器人._记录进程资源趋势 = Mock(return_value=False)
        机器人._记录阵容收益 = Mock()

        上下文 = SimpleNamespace(
            数据库=数据库,
            设置=玩家设置(资源打满后动作="继续打鱼"),
            停止事件=机器人.停止事件,
            页面恢复失败=False,
            置脚本状态=Mock(),
            脚本延时=Mock(),
            本场阵容签名="test_army",
        )

        # 第1次(战前)返回战前，第2次(战后)写入战后错读，并在第2次资源读取后停止下一轮。
        def 模拟更新资源(_ctx):
            次数 = getattr(模拟更新资源, "n", 0) + 1
            模拟更新资源.n = 次数
            if 次数 == 1:
                数据库.更新状态("家乡资源", 战前)
                return SimpleNamespace(执行=Mock(return_value=True))
            def 战后错读执行():
                数据库.更新状态("家乡资源", 战后错读)
                机器人.停止事件.set()
                return True
            return SimpleNamespace(执行=Mock(side_effect=战后错读执行))

        with patch("线程.自动化机器人.收集资源任务", return_value=SimpleNamespace(执行=Mock(return_value=True))), \
             patch("线程.自动化机器人.更新家乡资源状态任务", side_effect=模拟更新资源), \
             patch("线程.自动化机器人.主世界打鱼任务", return_value=SimpleNamespace(执行=Mock(return_value=True))):
            机器人._执行主世界刷资源计划(上下文, SimpleNamespace(执行=Mock(return_value=True)))

        self.assertFalse(any(键 == "战斗资源分析" for 键, _ in 记录历史))
        机器人._记录阵容收益.assert_not_called()
        self.assertTrue(上下文._资源待校准)
        self.assertEqual(状态数据["家乡资源"]["金币"], 战前["金币"])

    def test_正常正收益战斗照常写入净变化并记录阵容收益(self):
        战前 = {"金币": 20_000_000, "圣水": 20_000_000, "黑油": 200_000, "识别成功": True}
        战后 = {"金币": 20_800_000, "圣水": 20_500_000, "黑油": 205_000, "识别成功": True}
        数据库, 状态数据, 记录历史 = self._构造记忆数据库(战前)
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        机器人.数据库 = SimpleNamespace(
            获取设置=Mock(return_value=玩家设置(资源打满后动作="继续打鱼"))
        )
        机器人._进入并确认主世界 = Mock(return_value=True)
        机器人._断线时恢复游戏连接 = Mock(return_value=True)
        机器人._清理残留英雄升级详情 = Mock(return_value=True)
        机器人._记录进程资源趋势 = Mock(return_value=False)
        机器人._记录阵容收益 = Mock()

        上下文 = SimpleNamespace(
            数据库=数据库,
            设置=玩家设置(资源打满后动作="继续打鱼"),
            停止事件=机器人.停止事件,
            页面恢复失败=False,
            置脚本状态=Mock(),
            脚本延时=Mock(),
            本场阵容签名="test_army",
        )

        def 模拟更新资源(_ctx):
            次数 = getattr(模拟更新资源, "n", 0) + 1
            模拟更新资源.n = 次数
            if 次数 == 1:
                return SimpleNamespace(执行=Mock(return_value=True))
            def 战后执行():
                数据库.更新状态("家乡资源", 战后)
                机器人.停止事件.set()
                return True
            return SimpleNamespace(执行=Mock(side_effect=战后执行))

        with patch("线程.自动化机器人.收集资源任务", return_value=SimpleNamespace(执行=Mock(return_value=True))), \
             patch("线程.自动化机器人.更新家乡资源状态任务", side_effect=模拟更新资源), \
             patch("线程.自动化机器人.主世界打鱼任务", return_value=SimpleNamespace(执行=Mock(return_value=True))):
            机器人._执行主世界刷资源计划(上下文, SimpleNamespace(执行=Mock(return_value=True)))

        分析列表 = [值 for 键, 值 in 记录历史 if 键 == "战斗资源分析"]
        self.assertEqual(len(分析列表), 1)
        self.assertEqual(分析列表[0]["本场净变化"], {"金币": 800_000, "圣水": 500_000, "黑油": 5_000})
        机器人._记录阵容收益.assert_called_once()

    def test_内层循环周期调用进程观测并在仅主资源或未到期时流畅连打到期后安全让出(self):
        战前 = {"金币": 31_000_000, "圣水": 31_000_000, "黑油": 500_000, "识别成功": True}
        数据库, _, _ = self._构造记忆数据库(战前)
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        机器人.数据库 = SimpleNamespace(
            获取设置=Mock(return_value=玩家设置(资源打满后动作="继续打鱼"))
        )
        机器人._进入并确认主世界 = Mock(return_value=True)
        机器人._断线时恢复游戏连接 = Mock(return_value=True)
        机器人._清理残留英雄升级详情 = Mock(return_value=True)
        机器人._记录进程资源趋势 = Mock(return_value=True)

        import time as _time
        上下文 = SimpleNamespace(
            数据库=数据库,
            设置=玩家设置(资源打满后动作="继续打鱼"),
            停止事件=机器人.停止事件,
            页面恢复失败=False,
            置脚本状态=Mock(),
            脚本延时=Mock(),
            _启用任务键集合=frozenset({"building", "main_resource"}),
            _任务计划当前顺序=("building", "main_resource"),
            _本轮已完成任务键={"building"},
            _外层任务下次检查时间={"building": _time.monotonic() + 600.0},
        )

        # 第1场完成时 building 仍未到期 -> 不让出继续第2场；第2场开始后让 building 到期 -> 安全让出并跳过后续循环。
        战斗场次 = 0

        def 模拟战斗():
            nonlocal 战斗场次
            战斗场次 += 1
            if 战斗场次 == 2:
                上下文._外层任务下次检查时间["building"] = _time.monotonic() - 1.0
            return True

        with patch("线程.自动化机器人.收集资源任务", return_value=SimpleNamespace(执行=Mock(return_value=True))), \
             patch("线程.自动化机器人.更新家乡资源状态任务", return_value=SimpleNamespace(执行=Mock(return_value=True))), \
             patch("线程.自动化机器人.主世界打鱼任务", return_value=SimpleNamespace(执行=Mock(side_effect=模拟战斗))):
            结果 = 机器人._执行主世界刷资源计划(上下文, SimpleNamespace(执行=Mock(return_value=True)))

        self.assertTrue(结果)
        self.assertEqual(战斗场次, 2)
        self.assertTrue(上下文._内层让出外层调度)
        self.assertFalse(上下文._资源计划已打满)
        self.assertGreaterEqual(机器人._记录进程资源趋势.call_count, 2)

        # 仅开 main_resource 时永不因其他任务让出（可连续打到停止）。
        上下文2 = SimpleNamespace(
            _启用任务键集合=frozenset({"main_resource"}),
            _任务计划当前顺序=("main_resource",),
        )
        self.assertIsNone(机器人._存在已到检查点的外层任务(上下文2))

    def test_外层任务循环在主世界让出后立即调度到期任务并记录冷却(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        机器人.停止原因 = ""
        设置 = 玩家设置(资源打满后动作="继续打鱼")
        机器人.数据库 = SimpleNamespace(获取设置=Mock(return_value=设置))
        上下文 = SimpleNamespace(
            页面恢复失败=False,
            置脚本状态=Mock(),
            释放识别模型=Mock(),
            op=SimpleNamespace(安全清理=Mock()),
            脚本延时=Mock(),
        )
        机器人._初始化任务上下文 = Mock(return_value=(设置, 上下文))
        机器人._同步官方账号数据 = Mock(return_value=None)
        机器人._任务计划顺序 = Mock(return_value=["main_resource", "building"])
        机器人._接管启动时战斗 = Mock(return_value=True)
        执行序列 = []

        def 模拟执行项(任务键, ctx, _检测):
            执行序列.append(任务键)
            if 任务键 == "main_resource" and 执行序列.count("main_resource") == 1:
                ctx._内层让出外层调度 = True
                return True, False
            if 任务键 == "building":
                ctx._本项请求等待秒 = 600.0
                return True, False
            if 任务键 == "main_resource" and 执行序列.count("main_resource") == 2:
                机器人.停止事件.set()
                return True, False
            return True, False

        机器人._执行任务计划项 = Mock(side_effect=模拟执行项)

        with patch("线程.自动化机器人.检测游戏登录状态任务") as 检测登录, \
             patch("线程.自动化机器人.启动模拟器任务") as 启动模拟器, \
             patch("线程.自动化机器人.检查图像任务") as 检查图像:
            检测登录.return_value.执行.return_value = True
            启动模拟器.return_value.执行.return_value = True
            检查图像.return_value.执行.return_value = True
            机器人._任务流程()

        self.assertEqual(执行序列, ["main_resource", "building", "main_resource"])
        self.assertIn("building", 上下文._外层任务下次检查时间)
        # main_resource 第1轮让出后，第2轮应立即开始，不得因 building 的 600s 退避睡眠。
        上下文.脚本延时.assert_not_called()


if __name__ == "__main__":
    unittest.main()
