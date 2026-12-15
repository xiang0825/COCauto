"""rc211 综合回归测试：
1. 建造菜单升级中条目过滤与升级详情关闭露出建造菜单恢复；
2. 刷墙/清障/成就/战令无人工上限（刷到不够资源或无目标才停止）；
3. MAA 风格镜像回退下载与 Windows 脚本自更新回退；
4. UmamusumeAss 风格 ADB 强化（shell_png CRLF 修复、TCP connect 重连、触控路径校验、诊断摘要）。
"""
from __future__ import annotations

import hashlib
import io
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np


class 建造菜单与升级恢复测试(unittest.TestCase):
    def test_寻找建筑跳过顶部升级中区并选中下方带建造时长的可升级目标(self):
        from 任务流程.建筑升级.寻找建筑 import 寻找建筑, 建筑查找模式

        上下文 = SimpleNamespace(数据库=None, 置脚本状态=Mock(), 页面恢复失败=False)
        任务 = 寻找建筑(上下文, ["小队训练营", "战宠小屋"], 查找模式=建筑查找模式.指定建筑)
        任务.检查升级条件 = Mock(return_value=True)
        任务.选中建筑 = Mock(return_value=True)

        # 实机 rc211 截图还原：顶部“建议升级”之上是正在升级中的“小队训练营”，
        # 下方“其他升级”中的“战宠小园”带 2天 建造时长与费用，属于可升级项（不能误跳！）
        ocr = [
            ([[10, 48], [95, 48], [95, 68], [10, 68]], "小队训练营", 0.96),
            ([[115, 50], [185, 50], [185, 68], [115, 68]], "1小时13分钟", 0.95),
            ([[60, 82], [140, 82], [140, 100], [60, 100]], "建议升级", 0.98),
            ([[60, 265], [140, 265], [140, 285], [60, 285]], "其他升级", 0.98),
            ([[10, 460], [95, 460], [95, 482], [10, 482]], "战宠小园", 0.95),
            ([[120, 462], [170, 462], [170, 480], [120, 480]], "2天", 0.95),
            ([[120, 482], [190, 482], [190, 500], [120, 500]], "3500000", 0.95),
        ]
        self.assertTrue(任务.尝试选中指定建筑(ocr))
        self.assertEqual(任务.当前建筑, "战宠小屋")
        任务.选中建筑.assert_called_once()

    def test_三按钮建筑升级入口居中偏左也可被OCR安全定位且绝不越界到宝石区(self):
        from 任务流程.建筑升级.升级普通建筑 import 升级普通建筑任务

        ctx = SimpleNamespace(数据库=None, 置脚本状态=Mock())
        任务 = 升级普通建筑任务(ctx, "英雄殿堂")
        任务.执行OCR识别 = Mock(return_value=[
            ([[375, 495], [415, 495], [415, 520], [375, 520]], "升级", 0.96),
        ])
        self.assertEqual(任务._OCR定位升级按钮(), (395, 508))
        # 右侧宝石区（x > 530）必须继续拒绝
        任务.执行OCR识别 = Mock(return_value=[
            ([[550, 495], [590, 495], [590, 520], [550, 520]], "升级", 0.96),
        ])
        self.assertIsNone(任务._OCR定位升级按钮())

    def test_新版建造菜单展开态识别为已打开英雄列表(self):
        from 任务流程.建筑升级.寻找建筑 import 寻找建筑, 建筑查找模式

        ctx = SimpleNamespace(
            数据库=None,
            置脚本状态=Mock(),
            _最近点击页面结果=SimpleNamespace(页面="建造菜单展开"),
        )
        任务 = 寻找建筑(ctx, ["飞盾战神"], 查找模式=建筑查找模式.指定建筑)
        任务.执行OCR识别 = Mock(return_value=[
            ([[10, 10], [90, 10], [90, 30], [10, 30]], "建明和英择", 0.9),
            ([[10, 80], [90, 80], [90, 100], [10, 100]], "建议升级", 0.96),
            ([[10, 270], [90, 270], [90, 290], [10, 290]], "飞盾战神", 0.96),
        ])
        self.assertTrue(任务._英雄殿堂已打开())

    def test_账号托管作为主任务列表一项与账号模式双向同步(self):
        from 数据库.任务数据库 import 任务组定义映射, 任务计划定义映射, 任务计划是否启用, 玩家设置
        from 应用.任务计划 import 主界面参数表, 设置任务开关

        self.assertIn("account_hosting", 任务计划定义映射)
        self.assertIn("hosting", 任务组定义映射)
        self.assertIn("account_hosting", 主界面参数表)

        默认 = 玩家设置()
        self.assertFalse(默认.是否开启账号托管)
        self.assertEqual(默认.账号模式, "大号")
        self.assertFalse(任务计划是否启用(默认, "account_hosting"))

        开启 = 玩家设置(是否开启账号托管=True)
        self.assertEqual(开启.账号模式, "新手号")
        self.assertTrue(任务计划是否启用(开启, "account_hosting"))

        旧新手 = 玩家设置(账号模式="新手号")
        self.assertTrue(旧新手.是否开启账号托管)
        self.assertTrue(任务计划是否启用(旧新手, "account_hosting"))

        设置任务开关(旧新手, "account_hosting", False)
        self.assertFalse(旧新手.是否开启账号托管)
        self.assertEqual(旧新手.账号模式, "大号")

    def test_英雄殿堂升级确认窗不被误判为英雄且精准命中绿色资源确认避开蓝色建筑之锤(self):
        from 任务流程.基础任务框架 import 任务上下文
        from 任务流程.建筑升级.升级普通建筑 import 升级普通建筑任务

        # 构造模拟确认弹窗：左蓝（建筑之锤）+ 中绿（4750000资源确认）
        图 = np.full((600, 800, 3), (40, 40, 40), dtype=np.uint8)
        图[486:558, 376:490] = (230, 120, 30)  # BGR 蓝色（建筑之锤）
        图[486:558, 498:626] = (40, 200, 60)   # BGR 绿色（资源确认）
        ocr = [
            ([[324, 31], [475, 31], [475, 57], [324, 57]], "将英雄殿堂升至8级？", 0.98),
            ([[421, 492], [446, 492], [446, 514], [421, 514]], "确认", 0.99),
            ([[395, 524], [444, 524], [444, 545], [395, 545]], "建筑之锤", 0.97),
            ([[549, 493], [573, 493], [573, 514], [549, 514]], "确认", 0.99),
            ([[507, 509], [590, 509], [590, 536], [507, 536]], "4750000", 0.99),
        ]
        self.assertFalse(任务上下文._OCR确认英雄升级详情(ocr))

        ctx = SimpleNamespace(
            数据库=None,
            置脚本状态=Mock(),
            脚本延时=Mock(),
            点击已确认安全按钮=Mock(return_value=True),
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=图)),
        )
        任务 = 升级普通建筑任务(ctx, "英雄殿堂")
        任务.执行OCR识别 = Mock(return_value=ocr)
        是弹窗, 点, 说明 = 任务._识别直接升级确认弹窗()
        self.assertTrue(是弹窗)
        self.assertIsNotNone(点)
        self.assertTrue(498 <= 点[0] <= 626 and 486 <= 点[1] <= 558)
        self.assertIn("4750000", 说明)

    def test_只勾选账号托管时自动全包接管主夜世界作业且新版本清旧退避(self):
        from 模块 import 托管守护
        from 线程.自动化机器人 import 自动化机器人

        # 1) 旧版本记录的退避冷却，升级新版本后必须立即失效
        状态 = {}
        for _ in range(4):
            托管守护.记录任务失败(状态, "keep_busy", 原因="旧bug", 现在=1000.0, 当前版本="rc214")
        self.assertGreater(托管守护.任务冷却剩余秒(状态, "keep_busy", 现在=1010.0, 当前版本="rc214"), 0.0)
        self.assertEqual(托管守护.任务冷却剩余秒(状态, "keep_busy", 现在=1010.0, 当前版本="rc215"), 0.0)

        # 2) 外层仅启用 account_hosting 时，自动全包执行 event → main_star_bonus → main_resource → night_star_bonus → night_resource
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = SimpleNamespace(is_set=lambda: False)
        机器人.数据库 = None
        假设置 = SimpleNamespace(满仓自动顺手刷墙=False, 夜世界满仓自动刷墙=False, 资源打满后动作="退出")
        机器人._执行托管前置内政 = Mock(return_value=True)
        执行过: list[str] = []

        def 假分派(键, _ctx, _det):
            执行过.append(键)
            return True, False

        机器人._执行任务计划项 = Mock(side_effect=假分派)
        ctx = SimpleNamespace(
            置脚本状态=Mock(),
            页面恢复失败=False,
            _启用任务键集合={"account_hosting"},
            _外层任务下次检查时间={},
            设置=假设置,
        )
        self.assertTrue(机器人._执行账号托管任务(ctx, object(), 1))
        self.assertEqual(
            执行过,
            ["event", "main_star_bonus", "ranked_battle", "main_resource", "night_star_bonus", "night_resource"],
        )

    def test_开启账号托管一键全开全部托管与自主学习开关且满仓主动发起学习试打(self):
        from 数据库.任务数据库 import 玩家设置
        from 应用.任务计划 import 设置任务开关, 启用账号托管全量默认开关
        from 模块.学习 import 配兵探索
        from 线程.自动化机器人 import 自动化机器人

        # 1) 旧库遗留 2 块刷墙限制 / 90% 夜墙早停 / 关闭学习与星级，一旦开启账号托管立刻全部补齐
        设置 = 玩家设置(
            单次顺手刷墙上限=2,
            夜世界刷墙停止阈值比例=90,
            满仓自动顺手刷墙=False,
            是否自适应调整配兵=False,
            自动试打法=False,
            是否部落竞赛接任务=False,
            是否主世界星级奖励=False,
            是否夜世界星星奖励=False,
            资源打满后动作="退出",
        )
        设置任务开关(设置, "account_hosting", True)
        self.assertTrue(设置.是否开启账号托管)
        self.assertEqual(设置.账号模式, "新手号")
        self.assertEqual(设置.资源打满后动作, "继续下一项")
        self.assertEqual(设置.单次顺手刷墙上限, 0)
        self.assertEqual(设置.夜世界刷墙停止阈值比例, 0)
        self.assertTrue(设置.满仓自动顺手刷墙 and 设置.夜世界满仓自动刷墙 and 设置.开启刷墙)
        self.assertTrue(设置.是否自适应调整配兵 and 设置.自动试打法 and 设置.是否试战统计胜率)
        self.assertTrue(设置.是否部落竞赛接任务 and 设置.是否主世界星级奖励 and 设置.是否夜世界星星奖励)
        self.assertTrue(设置.是否自动清理障碍物 and 设置.是否自动领战令免费奖励 and 设置.是否自动领成就宝石)

        # 2) 满仓冷却时若配兵探索未完成，账号托管不干等，主动发起学习试打
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = SimpleNamespace(is_set=lambda: False)
        机器人.数据库 = SimpleNamespace(获取最新完整状态=Mock(return_value=None))
        机器人._执行托管前置内政 = Mock(return_value=True)
        执行过: list[str] = []
        机器人._执行任务计划项 = Mock(side_effect=lambda 键, _c, _d: (执行过.append(键) or True, False))
        未来 = time.monotonic() + 1200.0
        ctx = SimpleNamespace(
            置脚本状态=Mock(),
            页面恢复失败=False,
            _启用任务键集合={"account_hosting"},
            _外层任务下次检查时间={"main_resource": 未来, "night_resource": 未来},
            设置=设置,
        )
        with patch.object(
            配兵探索,
            "检查待学习探索",
            return_value={"需要学习": True, "世界": "主世界", "任务键": "main_resource", "摘要": "主世界探索【闪电雷龙空军】0/6"},
        ):
            self.assertTrue(机器人._执行账号托管任务(ctx, object(), 1))
        self.assertIn("main_resource", 执行过)

    def test_升级收尾遇到残留建造菜单自动收起回到主页且外围树干环带放宽(self):
        from 任务流程.建筑升级 import 建筑升级任务
        from 任务流程.日常 import 清理障碍物

        # 1) 连续升级收尾首帧若为“未知(建造菜单展开候选)”或“建造菜单展开”，自动关红X再连续确认主页
        帧序列 = iter([
            SimpleNamespace(页面="未知", 世界="未知", 可信度=0.0, 依据="建造菜单展开候选需两帧一致确认"),
            SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.88, 依据="主世界资源栏"),
            SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.88, 依据="主世界资源栏"),
        ])
        ctx = SimpleNamespace(
            数据库=None,
            置脚本状态=Mock(),
            脚本延时=Mock(),
            页面恢复失败=False,
            识别点击画面=Mock(side_effect=lambda **_kw: next(帧序列)),
        )
        任务 = 建筑升级任务.__new__(建筑升级任务)
        任务.上下文 = ctx
        with patch("任务流程.建造菜单公共.建造菜单助手._公共_关闭建造菜单", return_value=True) as 关菜单:
            self.assertTrue(任务._升级提交后确认主世界())
        关菜单.assert_called_once()

        # 2) 右上角草地边界树干坐标 (540, 112) / (584, 151) 落在外环探测范围内
        self.assertTrue(清理障碍物._在草地外环内(540, 112))
        self.assertTrue(清理障碍物._在草地外环内(584, 151))
        self.assertLessEqual(清理障碍物.无候选冷却秒, 1800)

    def test_每次重开任务自动刷新例行冷却且保留每日计数与探索数据(self):
        from 数据库.任务数据库 import 任务数据库
        from 任务流程.日常 import 日常公共

        with tempfile.TemporaryDirectory() as 临时目录:
            库 = 任务数据库(str(Path(临时目录) / "cooldown.db"))
            未来 = time.time() + 7200
            日常公共.写入任务记录(库, "clear_obstacles", {"日期": 日常公共.今天(), "已清理": 3, "下次检查时间": 未来})
            日常公共.写入任务记录(库, "treasury", {"下次检查时间": 未来})
            日常公共.写入任务记录(库, "keep_busy", {"下次检查时间": 未来, "托管自救": {"任务失败": {"keep_busy": {"冷却至": 未来}}}})
            日常公共.写入任务记录(库, "adaptive_army_explorer", {"主世界": {"当前阵容": "闪电雷龙空军"}})

            已刷新 = 日常公共.刷新会话冷却(库)
            self.assertEqual(set(已刷新), {"clear_obstacles", "treasury", "keep_busy"})
            # 冷却全部归零，但已清理计数和自主配兵探索记录完整保留
            清障 = 日常公共.读取任务记录(库, "clear_obstacles")
            self.assertEqual(日常公共.冷却剩余秒(清障), 0.0)
            self.assertEqual(清障["已清理"], 3)
            self.assertEqual(日常公共.冷却剩余秒(日常公共.读取任务记录(库, "treasury")), 0.0)
            不闲 = 日常公共.读取任务记录(库, "keep_busy")
            self.assertEqual(日常公共.冷却剩余秒(不闲), 0.0)
            self.assertEqual(不闲["托管自救"]["任务失败"], {})
            self.assertEqual(
                日常公共.读取任务记录(库, "adaptive_army_explorer")["主世界"]["当前阵容"],
                "闪电雷龙空军",
            )

    def test_关闭升级详情后露出建造菜单自动收起回到主页(self):
        from 任务流程.上下文_弹窗清理 import 弹窗清理Mixin

        class 假上下文(弹窗清理Mixin):
            def __init__(self):
                self.页面恢复失败 = False
                self._战斗中 = False
                self._点击识别截图 = None
                self._点击识别截图时间 = 0.0
                self._最近点击页面结果 = None
                self.状态日志: list[str] = []
                self.点击记录: list[tuple[int, int]] = []
                self.op = SimpleNamespace(
                    获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), dtype=np.uint8))
                )
                self._页面序列 = iter([
                    SimpleNamespace(页面="升级详情弹窗", 世界="主世界", 可信度=0.96, 摘要=lambda: "升级详情弹窗"),
                    SimpleNamespace(页面="建造菜单展开", 世界="主世界", 可信度=0.96, 摘要=lambda: "建造菜单展开"),
                    SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.98, 摘要=lambda: "主世界主页"),
                ])

            def 置脚本状态(self, 文本, *_args):
                self.状态日志.append(str(文本))

            def 脚本延时(self, _ms):
                pass

            def 点击已确认安全按钮(self, x, y, **_kw):
                self.点击记录.append((int(x), int(y)))
                return True

            def _检测升级详情弹窗关闭点(self, _图):
                return None

            def _当前画面是英雄升级详情(self, _图):
                return False

            def 获取OCR引擎(self):
                return lambda _图: ([], None)

            def _OCR确认升级详情页(self, _结果):
                return False

            def _获取点击页面识别器(self):
                return SimpleNamespace(识别=lambda *_a, **_kw: next(self._页面序列))

        ctx = 假上下文()
        ctx._检测升级详情弹窗关闭点 = Mock(side_effect=[(706, 47), None, None])
        with patch("任务流程.建造菜单公共.建造菜单助手._公共_关闭建造菜单", return_value=True) as 关菜单:
            self.assertTrue(ctx.关闭升级详情弹窗(np.zeros((600, 800, 3), dtype=np.uint8)))
        self.assertFalse(ctx.页面恢复失败)
        关菜单.assert_called_once()

    def test_关闭建筑升级页面遇到建造菜单展开走红X而非空白点(self):
        from 任务流程.建筑升级.升级普通建筑 import 升级普通建筑任务

        ctx = SimpleNamespace(
            数据库=None,
            置脚本状态=Mock(),
            脚本延时=Mock(),
            点击=Mock(return_value=False),
            页面恢复失败=False,
            _最近点击页面结果=SimpleNamespace(页面="建造菜单展开"),
        )
        任务 = 升级普通建筑任务(ctx, "铁匠铺")
        with patch("任务流程.建造菜单公共.建造菜单助手._公共_关闭建造菜单", return_value=True) as 关菜单:
            self.assertTrue(任务.关闭建筑升级页面())
        关菜单.assert_called_once()
        ctx.点击.assert_not_called()
        self.assertFalse(ctx.页面恢复失败)


class 无限制刷墙与清障测试(unittest.TestCase):
    def test_主世界顺手刷墙默认不限块数且不挂阈值早停钩子(self):
        from 数据库.任务数据库 import 玩家设置
        from 模块.运行节流与复盘 import 尝试满仓顺手刷墙

        设置 = 玩家设置(满仓自动顺手刷墙=True)
        self.assertEqual(设置.单次顺手刷墙上限, 0)
        上下文 = SimpleNamespace(置脚本状态=Mock(), 刷墙需要资源=False, 数据库=None)
        机器人 = SimpleNamespace(设置=设置)
        记录 = {}

        class 假墙:
            def __init__(self, ctx, 最大升级块数=None, **_kw):
                记录["最大升级块数"] = 最大升级块数
                记录["钩子"] = getattr(ctx, "_顺手刷墙已降到阈值以下", None)

            def 执行(self, **_kw):
                上下文._本次顺手刷墙成功块数 = 7
                return True

        with patch("模块.运行节流与复盘.检查是否存在可用工人", return_value=(True, "可用建筑工人 2/5")):
            self.assertTrue(尝试满仓顺手刷墙(
                机器人, 上下文,
                {"金币": 20_000_000, "圣水": 20_000_000, "识别成功": True},
                {"金币": 20_000_000, "圣水": 20_000_000},
                墙任务类=假墙,
            ))
        self.assertIsNone(记录["最大升级块数"])
        self.assertIsNone(记录["钩子"])

    def test_夜世界刷墙默认不设停止阈值一直刷到无资源(self):
        from 数据库.任务数据库 import 玩家设置
        from 任务流程.夜世界.升级夜世界城墙 import 升级夜世界城墙任务

        self.assertEqual(玩家设置().夜世界刷墙停止阈值比例, 0)
        ctx = SimpleNamespace(
            设置=玩家设置(),
            置脚本状态=Mock(),
            停止事件=SimpleNamespace(is_set=lambda: False),
            数据库=None,
        )
        任务 = 升级夜世界城墙任务(ctx)
        self.assertEqual(任务.停止阈值比例, 0)
        self.assertEqual(任务.最大升级块数, 200)
        仍继续, 状态 = 任务._仍高于停止阈值({"金币": 300_000, "圣水": 100_000})
        self.assertTrue(仍继续)
        self.assertTrue(状态["金币满仓"] and 状态["圣水满仓"])

    def test_清理障碍物不限每日上限且单轮连续清理多个直到弹窗或清完(self):
        from 任务流程.日常 import 清理障碍物

        self.assertEqual(清理障碍物.每日最多清理数, 0)
        ctx = SimpleNamespace(
            数据库=None,
            停止事件=SimpleNamespace(is_set=lambda: False),
            置脚本状态=Mock(),
            点击已确认安全按钮=Mock(),
            脚本延时=Mock(),
        )
        假图 = np.zeros((600, 800, 3), dtype=np.uint8)
        with patch.object(清理障碍物, "_截图", return_value=假图), \
             patch.object(清理障碍物, "_是主世界主页", return_value=True), \
             patch.object(清理障碍物, "查找障碍物候选点", return_value=[(310, 120), (410, 110), (520, 130)]), \
             patch.object(清理障碍物, "_读文字", return_value=[]), \
             patch.object(
                 清理障碍物,
                 "查找安全移除按钮",
                 side_effect=[
                     ((400, 500), "灌木丛"),
                     ((400, 500), "蘑菇"),
                     ((400, 500), "倒下的树干"),
                 ],
             ):
            self.assertTrue(清理障碍物.清理障碍物(ctx))
        结果 = ctx._最近障碍物清理结果
        self.assertEqual(结果["状态"], "成功")
        self.assertEqual(结果["本轮清理数"], 3)


class MAA自动更新与镜像回退测试(unittest.TestCase):
    def test_候选下载地址直连优先加加速镜像兜底(self):
        from 工具包.更新检查器 import 构造候选下载地址

        原地址 = "https://github.com/xiang0825/COCauto/releases/download/v2026.12.14-rc211/COCauto-macOS-2026-12-14-rc211.zip"
        with patch.dict(os.environ, {"COCAUTO_UPDATE_MIRROR": "https://mirror.example.com"}, clear=False):
            列表 = 构造候选下载地址(原地址)
        self.assertEqual(列表[0], 原地址)
        self.assertEqual(列表[1], f"https://mirror.example.com/{原地址}")
        self.assertGreaterEqual(len(列表), 3)

    def test_断点下载直连失败自动切镜像并完成(self):
        from 应用.应用内更新 import 断点下载文件

        数据 = b"COCauto-rc211-payload"
        调用地址: list[str] = []

        class 假响应:
            status = 200
            headers = {"Content-Length": str(len(数据))}

            def __init__(self):
                self._buf = io.BytesIO(数据)

            def read(self, n=-1):
                return self._buf.read(n)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def 假打开(req, timeout=30, context=None):
            调用地址.append(req.full_url)
            if len(调用地址) == 1:
                raise OSError("direct github timeout")
            return 假响应()

        with tempfile.TemporaryDirectory() as 临时目录:
            目标 = Path(临时目录) / "pkg.zip"
            with patch("urllib.request.urlopen", side_effect=假打开), patch("time.sleep"):
                断点下载文件(
                    "https://github.com/xiang0825/COCauto/releases/download/v2026.12.14-rc211/test.zip",
                    目标,
                    最大重试=1,
                )
            self.assertEqual(目标.read_bytes(), 数据)
        self.assertGreaterEqual(len(调用地址), 2)
        self.assertTrue(调用地址[0].startswith("https://github.com/"))
        self.assertNotEqual(调用地址[1], 调用地址[0])

    def test_Windows无预编译包时允许应用内脚本自更新(self):
        from 工具包.更新检查器 import 版本发布
        from 应用.应用内更新 import 可Windows脚本自更新

        发布 = 版本发布("rc211", "v2026.12.14-rc211", "rc211", "", "https://github.com/xiang0825/COCauto/releases/tag/v2026.12.14-rc211", "")
        ok_win, _ = 可Windows脚本自更新(发布, 平台="win32")
        ok_mac, _ = 可Windows脚本自更新(发布, 平台="darwin")
        self.assertTrue(ok_win)
        self.assertFalse(ok_mac)

    def test_Windows与Mac替换脚本带日志去隔离与正确进程标志(self):
        from 应用.应用内更新 import 生成Mac替换脚本, 生成Windows替换脚本, 启动Windows脚本自更新

        with tempfile.TemporaryDirectory() as 临时目录:
            目录 = Path(临时目录)
            mac脚本 = 生成Mac替换脚本(
                目录 / "COCauto.app",
                目录 / "stage" / "COCauto.app",
                12345,
                目录 / "回滚",
                目录 / "update.sh",
                日志文件=目录 / "last-update.log",
            )
            mac文本 = mac脚本.read_text(encoding="utf-8")
            self.assertIn("com.apple.quarantine", mac文本)
            self.assertIn("codesign --force --deep --sign -", mac文本)
            self.assertIn("last-update.log", mac文本)

            win脚本 = 生成Windows替换脚本(
                目录 / "install",
                目录 / "stage",
                12345,
                目录 / "update.ps1",
            )
            self.assertIn("last-update.log", win脚本.read_text(encoding="utf-8-sig"))

            假脚本 = 目录 / "COCauto-Windows.cmd"
            假脚本.write_text("@echo off\r\nrem COCauto xiang0825/COCauto\r\n" + "x" * 120, encoding="utf-8")
            with patch("应用.应用内更新.定位或下载Windows更新脚本", return_value=假脚本), \
                 patch("subprocess.Popen") as 假启动:
                批处理 = 启动Windows脚本自更新(
                    当前进程PID=54321,
                    当前可执行路径=目录 / "部落冲突.exe",
                    平台="win32",
                )
            self.assertTrue(批处理.name.endswith(".cmd"))
            批处理文本 = 批处理.read_text(encoding="utf-8")
            self.assertIn("COC_AUTO_UPDATE=1", 批处理文本)
            self.assertIn("COC_INSTALL_DIR=", 批处理文本)
            假启动.assert_called_once()
            args = 假启动.call_args[0][0]
            self.assertEqual(args[0], "cmd.exe")
            批处理.unlink(missing_ok=True)


class Uma风格ADB强化测试(unittest.TestCase):
    def test_shell_png_CRLF损坏自动修复解码(self):
        from 模块.截图后端 import BACKEND_ADB_SHELL_PNG, 构造ADB截图命令参数, 解码PNG截图

        self.assertEqual(构造ADB截图命令参数(BACKEND_ADB_SHELL_PNG), ["shell", "screencap", "-p"])
        图像 = np.full((32, 48, 3), (12, 180, 90), dtype=np.uint8)
        ok, buf = cv2.imencode(".png", 图像)
        self.assertTrue(ok)
        损坏字节 = buf.tobytes().replace(b"\n", b"\r\n")
        解码后 = 解码PNG截图(损坏字节)
        self.assertIsNotNone(解码后)
        self.assertEqual(解码后.shape, (32, 48, 3))

    def test_校验远端触控路径与TCP重连及诊断摘要(self):
        from 模块.ADB设备操作类 import ADB设备操作类

        self.assertTrue(ADB设备操作类.校验远端触控路径("/data/local/tmp/minitouch"))
        self.assertFalse(ADB设备操作类.校验远端触控路径("/data/local/tmp/../evil"))
        self.assertFalse(ADB设备操作类.校验远端触控路径("/system/bin/sh"))
        self.assertFalse(ADB设备操作类.校验远端触控路径("/data/local/tmp/a;rm -rf /"))

        调用命令: list[list[str]] = []

        def 假runner(cmd, **_kw):
            调用命令.append(list(cmd))
            return subprocess.CompletedProcess(cmd, 0, b"", b"")

        设备 = ADB设备操作类(
            adb路径=sys.executable,
            设备序列号="127.0.0.1:5555",
            runner=假runner,
            自动检测路径=False,
            启用截图测速=False,
        )
        设备._恢复冷却秒数 = 0.0
        with patch("time.sleep"):
            设备._尝试恢复ADB连接()
        self.assertTrue(any(c[1:] == ["connect", "127.0.0.1:5555"] for c in 调用命令))
        设备.记录截图尺寸(1280, 720)
        设备.记录截图尺寸(1920, 1080)
        摘要 = 设备.获取ADB诊断摘要()
        self.assertEqual(摘要["会话代数"], 2)
        self.assertEqual(摘要["几何代数"], 2)
        self.assertEqual(摘要["ADB重连次数"], 1)
        self.assertEqual(摘要["屏幕尺寸"], (1920, 1080))

    def test_ADB子进程环境自动修复失效或短命TMPDIR(self):
        from 模块.ADB设备操作类 import ADB设备操作类

        if os.name == "nt":
            return
        with patch.dict(
            os.environ,
            {"TMPDIR": "/tmp/oacp-501/f7869cf6/run-EIz1Oi"},
            clear=False,
        ):
            环境 = ADB设备操作类._ADB子进程环境()
            self.assertEqual(环境["TMPDIR"], "/tmp")
            self.assertEqual(环境["ANDROID_ADB_SERVER_PORT"], str(ADB设备操作类.ADB服务器端口))

    def test_夜世界发育任务可实例化且建筑大师升级与星空实验室研究均可安全提交(self):
        import threading
        from 数据库.任务数据库 import 任务数据库
        from 任务流程.夜世界.夜世界发育 import 夜世界发育任务, 解析建造菜单优先目标
        from 模块 import 账号模式

        with tempfile.TemporaryDirectory() as 临时目录:
            库 = 任务数据库(str(Path(临时目录) / "night_dev.db"))
            点击记录: list[tuple[int, int]] = []
            日志: list[str] = []

            # 1) 验证“建议升级”之上的正在升级中条目会被跳过，且兜底可选安全建筑
            菜单ocr = [
                ([[610, 60], [720, 60], [720, 82], [610, 82]], "宝石矿井"),
                ([[610, 105], [700, 105], [700, 125], [610, 125]], "建议升级"),
                ([[610, 150], [700, 150], [700, 175], [610, 175]], "城墙 x 18"),
                ([[610, 210], [720, 210], [720, 235], [610, 235]], "熔岩火炮"),
            ]
            # 宝石矿井在建议升级上方（升级中）不应被选中，兜底应命中 熔岩火炮
            命中 = 解析建造菜单优先目标(菜单ocr, ["宝石矿井"], 允许兜底=True)
            self.assertIsNotNone(命中)
            self.assertEqual(命中[0], "熔岩火炮")

            # 2) 验证直接实例化不会再抛抽象类 TypeError，且建筑大师 + 星空实验室都走绿色直接确认弹窗提交
            确认图 = np.zeros((600, 800, 3), dtype=np.uint8)
            # 亮绿按钮 (BGR 40, 215, 65 -> H≈63, S≈207, V≈215) 放在 (495..625, 480..555)
            确认图[480:555, 495:625] = (40, 215, 65)
            # 蓝色建筑之锤按钮 (BGR 220, 110, 30 -> H≈108) 放在 (230..360, 480..555)
            确认图[480:555, 230:360] = (220, 110, 30)

            确认ocr = [
                ([[280, 30], [520, 30], [520, 65], [280, 65]], "将飞龙宝宝升至12级？"),
                ([[265, 492], [325, 492], [325, 514], [265, 514]], "建筑之锤"),
                ([[535, 492], [585, 492], [585, 514], [535, 514]], "确认"),
                ([[525, 520], [595, 520], [595, 542], [525, 542]], "1500000"),
            ]
            弹窗步数 = {"n": 0}

            def 假执行OCR(区域):
                if 区域 == (0, 0, 800, 600):
                    弹窗步数["n"] += 1
                    # 奇数次识别到确认弹窗，偶数次确认已关闭
                    return 确认ocr if 弹窗步数["n"] % 2 == 1 else []
                return [([[720, 550], [770, 550], [770, 580], [720, 580]], "1/1")]

            上下文 = SimpleNamespace(
                数据库=库,
                账号模式=账号模式.新手号,
                停止事件=threading.Event(),
                op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_kw: 确认图),
                置脚本状态=lambda 文, *_a, **_kw: 日志.append(str(文)),
                脚本延时=lambda *_a, **_kw: None,
                点击=lambda x, y, *_a, **_kw: (点击记录.append((int(x), int(y))), True)[1],
                点击已确认安全按钮=lambda x, y, *_a, **_kw: (点击记录.append((int(x), int(y))), True)[1],
                识别点击画面=lambda **_kw: SimpleNamespace(页面="夜世界主页", 世界="夜世界", 依据="夜世界主页"),
            )
            任务 = 夜世界发育任务(上下文)
            任务.执行OCR识别 = 假执行OCR
            任务._公共_关闭建造菜单 = Mock(return_value=True)
            任务._公共_快速滑动建造菜单 = Mock()

            # 2a) 星空实验室研究：打开「军队升级」标签并点击绿确认提交 飞龙宝宝
            军队ocr = [
                ([[610, 100], [700, 100], [700, 120], [610, 120]], "建议升级"),
                ([[610, 160], [720, 160], [720, 185], [610, 185]], "飞龙宝宝"),
            ]
            任务._公共_打开建造菜单并切换标签 = Mock(return_value=(True, 军队ocr))
            with patch("任务流程.夜世界.夜世界发育._截图", return_value=确认图):
                self.assertTrue(任务.执行夜世界研究(强制=True))
            # 确认点了绿色确认按钮 (560, 523)，绝未点左侧蓝色建筑之锤 (295, 503)
            self.assertTrue(any(520 <= x <= 600 and 500 <= y <= 545 for x, y in 点击记录))
            self.assertFalse(any(230 <= x <= 360 and 480 <= y <= 555 for x, y in 点击记录))

            # 2b) 星空实验室 0/1 忙碌时安全关闭不点击
            点击记录.clear()
            任务._查询星空实验室状态 = Mock(return_value=(0, 1))
            self.assertFalse(任务.执行夜世界研究(强制=True))
            self.assertEqual(点击记录, [])

            # 2c) 建筑大师 1/2 空闲时升级建筑
            任务._查询建筑大师状态 = Mock(side_effect=[(1, 2), (0, 2)])
            任务._公共_打开建造菜单并切换标签 = Mock(return_value=(True, 菜单ocr))
            with patch("任务流程.夜世界.夜世界发育._截图", return_value=确认图):
                self.assertTrue(任务.执行夜世界升级(强制=True))
            self.assertTrue(any(520 <= x <= 600 and 500 <= y <= 545 for x, y in 点击记录))

    def test_清理障碍物草地不误报宝石_首个弹窗跳过继续且支持夜世界清理(self):
        import threading
        from 数据库.任务数据库 import 任务数据库
        from 任务流程.日常 import 日常公共, 清理障碍物

        # 1) 主世界亮绿草地 (BGR 75, 185, 115 -> H≈43) 绝不误触发宝石绿拦截
        草地图 = np.full((600, 800, 3), (75, 185, 115), dtype=np.uint8)
        self.assertFalse(清理障碍物._按钮区含宝石绿(草地图, (400, 505)))
        # 超级部队强化小屋 (301, 164) 与铸造工坊 (385, 80) 已在主世界排除区内
        self.assertTrue(清理障碍物._在排除区内(301, 164))
        self.assertTrue(清理障碍物._在排除区内(385, 80))
        # 夜世界新增障碍物白名单与保护黑名单
        self.assertTrue(清理障碍物.判断障碍物名称("高草")[0])
        self.assertTrue(清理障碍物.判断障碍物名称("小树林")[0])
        self.assertFalse(清理障碍物.判断障碍物名称("古老的野蛮人雕像")[0])
        self.assertFalse(清理障碍物.判断障碍物名称("巨石")[0])

        with tempfile.TemporaryDirectory() as 临时目录:
            库 = 任务数据库(str(Path(临时目录) / "obs_rc219.db"))
            点击记录: list[tuple[int, int]] = []
            上下文 = SimpleNamespace(
                数据库=库,
                停止事件=threading.Event(),
                点击已确认安全按钮=lambda x, y, *_a, **_kw: 点击记录.append((int(x), int(y))),
                脚本延时=lambda *_a, **_kw: None,
                置脚本状态=lambda *_a, **_kw: None,
                查找外围地形空白点=lambda _图: (700, 260),
            )
            # 2) 主世界第 1 个候选点触发弹窗，关回主页后继续清理第 2 个候选点（灌木丛）
            主页状态序列 = iter([True, False, True, True, True])
            with patch("任务流程.日常.清理障碍物._截图", return_value=草地图), \
                 patch("任务流程.日常.清理障碍物._是主世界主页", side_effect=lambda *_a, **_kw: next(主页状态序列)), \
                 patch("任务流程.日常.清理障碍物.关到主页", return_value=True) as 关主页, \
                 patch("任务流程.日常.清理障碍物.查找障碍物候选点", return_value=[(450, 140), (602, 411)]), \
                 patch("任务流程.日常.清理障碍物._读文字", return_value=[("灌木丛", (400, 410)), ("移除", (412, 508)), ("500", (412, 482))]):
                self.assertTrue(清理障碍物.清理障碍物(上下文))
            关主页.assert_called_once()
            self.assertIn((602, 411), 点击记录)
            self.assertIn((412, 508), 点击记录)
            self.assertEqual(日常公共.今日记录(库, 清理障碍物.任务键)["已清理"], 1)

            # 3) 夜世界清理：清理高草成功，且所有夜世界冷却键随重开自动刷新
            点击记录.clear()
            with patch("任务流程.日常.清理障碍物._截图", return_value=草地图), \
                 patch("任务流程.日常.清理障碍物._是夜世界主页", return_value=True), \
                 patch("任务流程.日常.清理障碍物._检查夜世界建筑大师空闲", return_value=True), \
                 patch("任务流程.日常.清理障碍物.查找夜世界障碍物候选点", return_value=[(600, 210)]), \
                 patch("任务流程.日常.清理障碍物._读文字", return_value=[("高草", (400, 410)), ("移除", (415, 508)), ("1000", (415, 482))]):
                self.assertTrue(清理障碍物.清理夜世界障碍物(上下文))
            self.assertIn((600, 210), 点击记录)
            self.assertIn((415, 508), 点击记录)
            self.assertEqual(日常公共.今日记录(库, 清理障碍物.夜世界任务键)["已清理"], 1)

            未来 = time.time() + 3600
            for 键 in ("night_clear_obstacles", "night_develop_upgrade", "night_lab_research", "night_clock_tower"):
                日常公共.写入任务记录(库, 键, {"下次检查时间": 未来})
            已刷新 = set(日常公共.刷新会话冷却(库))
            self.assertTrue({"night_clear_obstacles", "night_develop_upgrade", "night_lab_research", "night_clock_tower"}.issubset(已刷新))

    def test_夜世界纯数字绿按钮确认弹窗实机样张与双层面板收尾防待命(self):
        import threading
        import cv2
        from 任务流程.夜世界.夜世界发育 import 夜世界发育任务, 解析建造菜单优先目标

        # 1) 实机夜世界“确定升至7级吗？”纯数字亮绿按钮（400 000 + 圣水图标，无“确认”文字）必须精准识别
        样张路径 = Path(__file__).resolve().parent / "fixtures" / "night_wall_elixir_confirm_rc182.png"
        样张 = cv2.imread(str(样张路径))
        self.assertIsNotNone(样张)
        假ocr = [
            ([[305, 22], [445, 22], [445, 58], [305, 58]], "确定升至7级吗？"),
            ([[335, 505], [435, 505], [435, 540], [335, 540]], "400 000"),
        ]
        上下文 = SimpleNamespace(
            数据库=None,
            停止事件=threading.Event(),
            op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_kw: 样张),
            置脚本状态=Mock(),
            脚本延时=Mock(),
            点击=Mock(return_value=True),
            点击已确认安全按钮=Mock(return_value=True),
        )
        任务 = 夜世界发育任务(上下文)
        任务.执行OCR识别 = lambda _区域: 假ocr
        with patch("任务流程.夜世界.夜世界发育._截图", return_value=样张):
            是弹窗, 点, 说明 = 任务._识别直接升级确认弹窗()
        self.assertTrue(是弹窗)
        self.assertIsNotNone(点, 说明)
        self.assertTrue(340 <= 点[0] <= 460 and 495 <= 点[1] <= 550, f"坐标偏差：{点}")

        # 2) 建造菜单蓝卡“博仔棚屋”必须被忽略
        蓝卡ocr = [
            ([[610, 100], [700, 100], [700, 120], [610, 120]], "建议升级"),
            ([[610, 160], [700, 160], [700, 185], [610, 185]], "博仔棚屋"),
        ]
        self.assertIsNone(解析建造菜单优先目标(蓝卡ocr, ["博仔棚屋"], 允许兜底=True))

        # 3) 收尾必须同时关掉顶层升级弹窗 + 底层建造菜单（绝不留着建造菜单进入安全待命）
        页面序 = iter([
            SimpleNamespace(页面="升级详情弹窗", 世界="未知", 依据="中央升级标题栏"),
            SimpleNamespace(页面="未知", 世界="未知", 依据="建造菜单展开候选需两帧一致确认"),
            SimpleNamespace(页面="夜世界主页", 世界="夜世界", 依据="夜世界主页"),
        ])
        上下文.识别点击画面 = Mock(side_effect=lambda **_kw: next(页面序))
        任务._公共_关闭建造菜单 = Mock(return_value=True)
        with patch("任务流程.夜世界.夜世界发育.关到主页", return_value=True) as 关弹窗:
            任务._收尾关闭残留面板("测试双层收尾")
        关弹窗.assert_called_once()
        任务._公共_关闭建造菜单.assert_called_once()

    def test_刷墙拆分标题城墙6级可识别且托管历史峰值不报错(self):
        from 任务流程.升级城墙 import 城墙升级任务
        from 线程.自动化机器人 import 自动化机器人

        task = 城墙升级任务.__new__(城墙升级任务)
        # 实机 RapidOCR 将 “城墙（6级）” 拆成水平相邻两个框
        拆分ocr = [
            ([[354, 389], [391, 389], [391, 412], [354, 412]], "城墙", 1.0),
            ([[401, 388], [434, 388], [434, 411], [401, 411]], "6级", 1.0),
            ([[464, 421], [517, 421], [517, 443], [464, 443]], "25000", 1.0),
            ([[551, 421], [603, 421], [603, 442], [551, 442]], "25000", 1.0),
            ([[475, 489], [503, 489], [503, 511], [475, 511]], "升级", 0.98),
        ]
        self.assertEqual(task.解析城墙等级(拆分ocr), 6)
        状态 = task.解析城墙状态(拆分ocr, 当前金币=22500000, 当前圣水=22500000)
        self.assertEqual(状态["状态"], "可升级")
        self.assertEqual(状态["等级"], 6)
        self.assertEqual(状态["金币费用"], 25000)
        self.assertEqual(状态["圣水费用"], 25000)

        # 悬浮标签上下两框（城墙在上、6级在下）也可识别
        悬浮ocr = [
            ([[275, 225], [305, 225], [305, 240], [275, 240]], "城墙", 0.98),
            ([[278, 242], [302, 242], [302, 258], [278, 258]], "6级", 0.98),
        ]
        self.assertEqual(task.解析城墙等级(悬浮ocr), 6)

        # 远离城墙的不相干建筑等级（如 “6级” 在很远位置）绝不能误拼成城墙等级
        远隔ocr = [
            ([[100, 100], [140, 100], [140, 120], [100, 120]], "城墙", 0.99),
            ([[500, 400], [540, 400], [540, 420], [500, 420]], "6级", 0.99),
        ]
        self.assertIsNone(task.解析城墙等级(远隔ocr))

        # _取资源历史峰值 静态辅助方法存在且安全读取
        假状态 = SimpleNamespace(状态数据={"家乡资源历史峰值": {"金币": 22500000, "圣水": 22500000}})
        self.assertEqual(自动化机器人._取资源历史峰值(假状态)["金币"], 22500000)
        self.assertEqual(自动化机器人._取资源历史峰值(None), {})

    def test_rc222_主世界实验室顶部倒计时与放大重读_托管空军一字线_满级钟楼与宝库满仓明细(self):
        import threading
        from 数据库.任务数据库 import 任务数据库
        from 应用.任务计划 import 启用账号托管全量默认开关
        from 任务流程.兵种或法术升级.打开研究面板 import 打开研究面板任务
        from 任务流程.主世界打鱼.进攻 import 进攻任务
        from 任务流程.夜世界.夜世界发育 import 夜世界发育任务, 钟楼任务键
        from 任务流程.日常 import 日常公共, 清理障碍物, 每日领取

        # 1) 主世界实验室：建议升级上方有倒计时直接判忙碌并给出精确剩余秒数
        忙碌菜单ocr = [
            ([[610, 60], [700, 60], [700, 82], [610, 82]], "飞龙"),
            ([[705, 60], [775, 60], [775, 82], [705, 82]], "1天12小时"),
            ([[610, 110], [700, 110], [700, 130], [610, 130]], "建议升级"),
            ([[610, 160], [700, 160], [700, 182], [610, 182]], "冰冻法术"),
        ]
        剩余秒 = 打开研究面板任务._检测建造菜单顶部研究忙碌(忙碌菜单ocr)
        self.assertIsInstance(剩余秒, float)
        self.assertGreater(剩余秒, 35 * 3600)

        空闲菜单ocr = [
            ([[610, 60], [700, 60], [700, 80], [610, 80]], "建议升级"),
            ([[610, 110], [700, 110], [700, 132], [610, 132]], "飞龙"),
            ([[705, 110], [775, 110], [775, 132], [705, 132]], "2天"),
        ]
        self.assertIs(打开研究面板任务._检测建造菜单顶部研究忙碌(空闲菜单ocr), False)

        # 1b) 计数徽章 2x 放大回退：原读 '6/1' 失败时放大重读出 '0/1'
        ctx_lab = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_kw: np.zeros((40, 50, 3), dtype=np.uint8)),
            获取OCR引擎=lambda: (lambda _img: ([([[5, 5], [35, 5], [35, 25], [5, 25]], "0/1", 0.95)], None)),
            置脚本状态=Mock(),
        )
        lab_task = 打开研究面板任务.__new__(打开研究面板任务)
        lab_task.上下文 = ctx_lab
        lab_task.执行OCR识别 = lambda _区域: [([[5, 5], [35, 5], [35, 25], [5, 25]], "6/1", 0.7)]
        self.assertEqual(lab_task._读取建造菜单实验室计数((638, 536, 694, 598)), (0, 1))

        # 2) 账号托管自动启用空军一字线铺开与按布局换边，非托管保持 False；清外围模式切为轮流对比
        大号ctx = SimpleNamespace(设置=SimpleNamespace(是否开启账号托管=False))
        托管ctx = SimpleNamespace(设置=SimpleNamespace(是否开启账号托管=True))
        self.assertFalse(进攻任务._是否启用分阵容策略(大号ctx, "启用空军一字线铺开"))
        self.assertTrue(进攻任务._是否启用分阵容策略(托管ctx, "启用空军一字线铺开"))
        self.assertTrue(进攻任务._是否启用分阵容策略(托管ctx, "启用空军低星自动换边"))

        with tempfile.TemporaryDirectory() as 临时目录:
            库 = 任务数据库(str(Path(临时目录) / "rc222.db"))
            设置 = 库.获取设置()
            self.assertEqual(设置.清外围模式, "不清")
            启用账号托管全量默认开关(设置)
            self.assertEqual(设置.清外围模式, "轮流对比")
            # 保留用户主动选的“每场都清”
            设置.清外围模式 = "每场都清"
            启用账号托管全量默认开关(设置)
            self.assertEqual(设置.清外围模式, "每场都清")

            # 3) 满级时光钟楼（不在建造菜单内）：通过缓存坐标点击触发“免费加速”
            日常公共.写入任务记录(库, 钟楼任务键, {"上次坐标": [375, 355], "下次检查时间": 0})
            点击们: list[tuple[int, int]] = []
            干净图 = np.full((600, 800, 3), (80, 110, 95), dtype=np.uint8)
            ctx_ct = SimpleNamespace(
                数据库=库,
                停止事件=threading.Event(),
                op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_kw: 干净图),
                置脚本状态=Mock(),
                脚本延时=Mock(),
                点击=lambda x, y, *_a, **_kw: (点击们.append((int(x), int(y))), True)[1],
                点击已确认安全按钮=lambda x, y, *_a, **_kw: (点击们.append((int(x), int(y))), True)[1],
                识别点击画面=lambda **_kw: SimpleNamespace(页面="夜世界主页", 世界="夜世界", 依据="夜世界主页"),
            )
            发育 = 夜世界发育任务(ctx_ct)
            with patch("任务流程.夜世界.夜世界发育._截图", return_value=干净图), \
                 patch("任务流程.夜世界.夜世界发育._读文字", return_value=[("时光钟楼", (400, 405)), ("免费加速", (420, 500))]):
                self.assertTrue(发育.尝试免费钟楼加速())
            self.assertIn((375, 355), 点击们)
            self.assertIn((420, 500), 点击们)

            # 4) 主世界右侧草地树干开放探测，商店与建造按钮仍严格排除
            self.assertFalse(清理障碍物._在排除区内(690, 300))
            self.assertTrue(清理障碍物._在草地外环内(690, 300))
            self.assertTrue(清理障碍物._在排除区内(760, 300))
            self.assertTrue(清理障碍物._在排除区内(745, 535))

            # 5) 宝库满仓前置保护：不误报失败，写入清晰原因
            日志: list[str] = []
            ctx_tr = SimpleNamespace(数据库=库, 置脚本状态=lambda 文, *_a, **_kw: 日志.append(str(文)))
            ok = 每日领取.收宝库(
                ctx_tr,
                {"金币": 22500000, "圣水": 22500000},
                {"金币": 22500000, "圣水": 22500000},
            )
            self.assertTrue(ok)
            self.assertIn("满仓", getattr(ctx_tr, "_最近日常说明", ""))

    def test_rc223_2250万满仓识别与24小时托管持久化账本决策脑(self):
        from 模块 import 托管决策脑
        from 模块.运行节流与复盘 import 金水是否达到刷墙阈值
        from 工具包.工具函数 import 是否家乡资源打满

        # 1) 实机 22,500,000 / 22,500,000 满仓必须精准判满并触发优先刷墙
        满仓资源 = {"金币": 22_500_000, "圣水": 22_500_000, "黑油": 260_000, "识别成功": True}
        达标, 明细 = 金水是否达到刷墙阈值(满仓资源, 阈值比例=90)
        self.assertTrue(达标, 明细)
        self.assertTrue(是否家乡资源打满(满仓资源, 黑油储存上限=260_000))

        # 单边路过未知档位不会误判满仓
        路过资源 = {"金币": 19_000_000, "圣水": 5_000_000, "黑油": 100_000, "识别成功": True}
        self.assertFalse(金水是否达到刷墙阈值(路过资源, 阈值比例=90)[0])

        # 2) 解析建造菜单顶部正在升级中的真实倒计时并写入持久化账本
        菜单ocr = [
            ([[610, 50], [700, 50], [700, 72], [610, 72]], "战宠小屋"),
            ([[705, 50], [775, 50], [775, 72], [705, 72]], "1天23小时"),
            ([[610, 95], [700, 95], [700, 117], [610, 117]], "铁匠铺"),
            ([[705, 95], [775, 95], [775, 117], [705, 117]], "2小时30分钟"),
            ([[610, 145], [700, 145], [700, 165], [610, 165]], "建议升级"),
            ([[610, 195], [700, 195], [700, 217], [610, 217]], "部落城堡"),
            ([[705, 195], [775, 195], [775, 217], [705, 217]], "3天12小时"),
        ]
        顶部项 = 托管决策脑.解析建造菜单顶部升级中项目(菜单ocr)
        self.assertEqual([x[0] for x in 顶部项], ["战宠小屋", "铁匠铺"])
        self.assertEqual(顶部项[1][1], 2 * 3600 + 30 * 60)

        with tempfile.TemporaryDirectory() as 临时目录:
            基准时间 = 1_800_000_000.0
            托管决策脑.批量同步建造菜单升级中项目("主世界", "建筑", 顶部项, 根目录=临时目录, 现在=基准时间)
            托管决策脑.记录事项执行(
                "achievements_claim", "成功", "当前无待领成就",
                下次间隔秒=6 * 3600, 根目录=临时目录, 现在=基准时间,
            )

            # 2a) 15 分钟后再次上线：成就不重复、建筑未到期、但满仓+1空闲工人→立刻优先刷墙
            决策1 = 托管决策脑.生成本轮托管决策(
                家乡资源=满仓资源,
                工人状态={"空闲工人": 1, "工人总数": 5},
                设置=SimpleNamespace(开启刷墙=True, 满仓自动顺手刷墙=True, 刷墙资源阈值比例=90),
                根目录=临时目录,
                现在=基准时间 + 15 * 60,
            )
            self.assertTrue(决策1["优先刷墙"])
            self.assertIn("优先刷墙", 决策1["摘要"])
            self.assertFalse(决策1["事项评估"]["achievements_claim"]["应执行"])
            self.assertIn("15分钟", 决策1["事项评估"]["achievements_claim"]["原因"])
            self.assertEqual(决策1["到期触发任务键"], [])

            # 2b) 2 小时 30 分钟后：铁匠铺倒计时已到期 → 立刻触发 builder_upgrade 验收续升！
            决策2 = 托管决策脑.生成本轮托管决策(
                家乡资源={"金币": 5_000_000, "圣水": 5_000_000, "识别成功": True},
                工人状态={"空闲工人": 0, "工人总数": 5},
                设置=SimpleNamespace(开启刷墙=True, 满仓自动顺手刷墙=True, 刷墙资源阈值比例=90),
                根目录=临时目录,
                现在=基准时间 + 2 * 3600 + 31 * 60,
            )
            self.assertIn("builder_upgrade", 决策2["到期触发任务键"])
            self.assertTrue(决策2["事项评估"]["builder_upgrade"]["应执行"])
            self.assertIn("铁匠铺", 决策2["摘要"])
            self.assertTrue(托管决策脑.账本文件路径(临时目录, 创建=False).is_file())

    def test_rc224_下兵节奏_选择整行刷墙_视距缓存_账本看板_大本营灰度与建造菜单兜底(self):
        import threading
        from pathlib import Path
        from unittest.mock import MagicMock, Mock, patch
        import cv2
        import numpy as np

        from 任务流程.升级城墙 import 城墙升级任务
        from 任务流程.基础任务框架 import 任务上下文
        from 任务流程.日常 import 每日领取, 装备升级
        from 界面.页面_运行 import 格式化托管账本摘要
        from 模块 import 托管决策脑
        from 模块.检测 import 大本营识别

        # 1) Opt #1: 前置闪电预算收紧至 12s，且空军英雄殿后不再被 按职责下兵 屏蔽
        进攻源码 = (Path(__file__).resolve().parents[1] / "任务流程" / "主世界打鱼" / "进攻.py").read_text(encoding="utf-8")
        self.assertIn("前置闪电最长秒数 = 12.0", 进攻源码)
        空军行 = next((行 for 行 in 进攻源码.splitlines() if "空军英雄殿后 =" in 行), "")
        self.assertTrue(空军行)
        self.assertNotIn("按职责下兵", 空军行)
        self.assertIn("return (0, 0)", 进攻源码)  # 气球最先探雷
        self.assertIn('return (4, 0 if "大守护者" in 名 else 1)', 进攻源码)  # 大守护者优先于其他英雄

        # 2) Opt #2: 批量刷墙支持安全“选择整行”并在整行费用超额时自动退回单块
        假ctx = SimpleNamespace(
            设置=SimpleNamespace(刷墙使用资源="金币与圣水"),
            置脚本状态=Mock(),
            点击=Mock(return_value=True),
            脚本延时=Mock(),
            _本批禁用选择整行=False,
        )
        任务 = 城墙升级任务.__new__(城墙升级任务)
        任务.上下文 = 假ctx
        任务._批内延迟复位视距 = True
        假行ocr = [([[420, 480], [500, 480], [500, 520], [420, 520]], "250000", 0.99)]
        任务.执行OCR识别 = Mock(return_value=假行ocr)
        任务.解析城墙状态 = Mock(return_value={"状态": "可升级", "金币费用": 250_000, "圣水费用": 250_000})
        行按钮ocr = [([[280, 480], [360, 480], [360, 520], [280, 520]], "选择整行", 0.99)]
        命中结果 = 任务._尝试选择整行升级(
            假ctx, 行按钮ocr, {"等级": 6, "金币费用": 25_000, "圣水费用": 25_000}, 20_000_000, 20_000_000
        )
        self.assertEqual(命中结果, 假行ocr)
        self.assertFalse(假ctx._本批禁用选择整行)

        # 资源不足以升整行时应标记本批禁用选择整行并退回单块
        任务.解析城墙状态 = Mock(return_value={"状态": "资源不足", "金币费用": 50_000_000, "圣水费用": 50_000_000})
        失败结果 = 任务._尝试选择整行升级(
            假ctx, 行按钮ocr, {"等级": 6, "金币费用": 25_000, "圣水费用": 25_000}, 20_000_000, 20_000_000
        )
        self.assertIsNone(失败结果)
        self.assertTrue(假ctx._本批禁用选择整行)

        # 3) Opt #3: 运行页托管账本实时看板格式化
        现在 = 1_800_000_000.0
        假档案 = {
            "进行中项目": {
                "主世界:建筑:箭塔": {
                    "世界": "主世界", "类别": "建筑", "名称": "箭塔",
                    "预计完成时间戳": 现在 + 3900,
                },
                "夜世界:实验室:飞龙宝宝": {
                    "世界": "夜世界", "类别": "实验室", "名称": "飞龙宝宝",
                    "预计完成时间戳": 现在 + 1800,
                },
            },
            "最近决策": {"摘要": "满仓有空工→优先刷墙"},
        }
        with patch("time.time", return_value=现在):
            主文, 提示 = 格式化托管账本摘要(假档案)
        self.assertIn("飞龙宝宝", 主文)
        self.assertIn("箭塔", 提示)
        self.assertIn("优先刷墙", 主文)

        # 4) Opt #4: 45秒最远视距缓存复用（二次同画面 0 次捏合）
        夹具图 = cv2.imread(
            str(Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "rc179_zoom" / "home_max_0107_a.jpg")
        )
        self.assertIsNotNone(夹具图)
        日志: list[str] = []
        缩放ctx = 任务上下文.__new__(任务上下文)
        缩放ctx.设备 = SimpleNamespace(游戏内拉远视距=Mock(return_value=True))
        缩放ctx.op = SimpleNamespace(
            设备=缩放ctx.设备,
            获取屏幕图像cv=Mock(side_effect=[夹具图.copy(), 夹具图.copy(), 夹具图.copy()]),
        )
        缩放ctx.置脚本状态 = lambda s, *a, **k: 日志.append(str(s))
        缩放ctx.脚本延时 = Mock()
        缩放ctx.识图引擎 = None
        self.assertTrue(缩放ctx.游戏内拉远视距(次数=5))
        self.assertEqual(缩放ctx.设备.游戏内拉远视距.call_count, 1)
        # 第二次在 45 秒内同画面直接命中缓存，不再发双指手势
        self.assertTrue(缩放ctx.游戏内拉远视距(次数=5))
        self.assertEqual(缩放ctx.设备.游戏内拉远视距.call_count, 1)
        self.assertTrue(any("跳过重复缩放" in m for m in 日志))

        # 5) Opt #5: 大本营灰度唯一峰兜底（把高本截图去色偏暗仍能识别，云层仍为 None）
        测试图 = cv2.imread(
            str(Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "air_defense" / "134128.jpg")
        )
        偏色图 = 测试图.copy()
        偏色图[:, :, 0] = np.clip(偏色图[:, :, 0].astype(np.int32) * 0.65 + 45, 0, 255).astype(np.uint8)
        偏色图[:, :, 2] = np.clip(偏色图[:, :, 2].astype(np.int32) * 0.55, 0, 255).astype(np.uint8)
        大本目录 = Path(__file__).resolve().parents[1] / "img" / "大本营"
        命中 = 大本营识别.查找大本营(偏色图, 大本目录)
        self.assertIsNotNone(命中)
        self.assertLessEqual(abs(命中[0] - 420), 6)
        self.assertLessEqual(abs(命中[1] - 293), 6)

        # 6) Opt #6: 宝库与铁匠铺建造菜单跨本兜底安全定位
        彩图 = np.random.default_rng(7).integers(30, 220, (600, 800, 3), dtype=np.uint8)
        假助手 = MagicMock()
        假助手._公共_打开建造菜单并切换标签.return_value = (
            True,
            [([[610, 200], [720, 200], [720, 224], [610, 224]], "部落城堡")],
        )
        假助手._公共_文本包含危险词.return_value = None
        假助手._公共_点击建造菜单安全点.return_value = True
        假宝库ctx = SimpleNamespace(点击=Mock(return_value=True))
        with patch("任务流程.日常.每日领取._截图", return_value=彩图), \
             patch("任务流程.日常.每日领取._是主世界主页", return_value=True), \
             patch("任务流程.日常.每日领取._选中栏", return_value=[("部落城堡", (400, 400))]), \
             patch("任务流程.建造菜单公共.建造菜单助手", return_value=假助手):
            选中结果 = 每日领取._通过建造菜单定位部落城堡(假宝库ctx)
        self.assertIsNotNone(选中结果)
        假助手._公共_点击建造菜单安全点.assert_called_once()

        假装备助手 = MagicMock()
        假装备助手._公共_打开建造菜单并切换标签.return_value = (
            True,
            [([[610, 210], [720, 210], [720, 234], [610, 234]], "永恒书卷")],
        )
        假装备助手._公共_文本包含危险词.return_value = None
        假装备助手._公共_点击建造菜单安全点.return_value = True
        假装备ctx = SimpleNamespace(点击=Mock(return_value=True))
        with patch("任务流程.日常.装备升级._截图", return_value=彩图), \
             patch("任务流程.日常.装备升级._读文字", return_value=[("铁匠铺", (400, 60)), ("永恒书卷", (300, 220))]), \
             patch("任务流程.建造菜单公共.建造菜单助手", return_value=假装备助手):
            ok = 装备升级._通过建造菜单进入铁匠铺(假装备ctx, [{"名称": "永恒书卷", "等级": 10}])
        self.assertTrue(ok)
        假装备助手._公共_点击建造菜单安全点.assert_called_once()

    def test_rc225_配兵心跳_建造菜单标签放行_雪地商人_低星解封(self):
        import threading
        from pathlib import Path
        from unittest.mock import Mock
        import cv2
        import numpy as np

        from 任务流程.基础任务框架 import 任务上下文
        from 任务流程.军队配置.编辑军队 import 编辑军队任务
        from 任务流程.日常 import 每日领取
        from 模块.学习 import 配兵探索

        # 1) 自动配兵心跳：每 12 秒上报一次状态，防止 60s 无心跳看门狗误杀
        日志: list[str] = []
        配兵 = 编辑军队任务.__new__(编辑军队任务)
        配兵.上下文 = SimpleNamespace(置脚本状态=日志.append)
        配兵._上次配兵心跳时间 = 0.0
        配兵._发配兵心跳("添加飞龙（余 6）", 最小间隔秒=12.0)
        配兵._发配兵心跳("添加飞龙（余 3）", 最小间隔秒=12.0)  # 12s 内节流不刷屏
        self.assertEqual(len(日志), 1)
        self.assertIn("添加飞龙", 日志[0])

        # 2) 建造菜单展开时：未授权点击仍拦截，短暂置位 _建造菜单内安全点击中 时放行
        护栏ctx = 任务上下文.__new__(任务上下文)
        护栏ctx.停止事件 = threading.Event()
        护栏ctx._内存保护已触发 = False
        护栏ctx._正在开启奖励宝箱 = False
        护栏ctx.检查宝石商店危险页面 = Mock(return_value=False)
        护栏ctx._最近点击页面结果 = SimpleNamespace(页面="建造菜单展开")
        护栏ctx._建造菜单展开放行当前点击 = Mock(return_value=False)
        护栏ctx._建造菜单内安全点击中 = False
        self.assertTrue(护栏ctx.输入前安全检查())  # 未授权：阻断
        护栏ctx._建造菜单内安全点击中 = True
        self.assertFalse(护栏ctx.输入前安全检查())  # 公共标签/条目安全点击：放行

        # 3) 冬季雪地/暗色背景商人帐篷左上崖壁灰度兜底（空白黑图仍返回 None）
        self.assertIsNone(每日领取.找入口(np.zeros((600, 800, 3), dtype=np.uint8), "商人帐篷"))
        实拍 = Path.home() / "Library/Application Support/COCauto/托管巡检/截图/20261215_091621_R001_trader_free_未命中或失败.png"
        if 实拍.exists():
            冬图 = cv2.resize(cv2.imread(str(实拍)), (800, 600), interpolation=cv2.INTER_AREA)
            命中 = 每日领取.找入口(冬图, "商人帐篷")
            self.assertIsNotNone(命中)
            self.assertTrue(175 <= 命中[0] <= 220 and 90 <= 命中[1] <= 135)

        # 4) 主世界长期低星（<1.0 星）锁定阵容自动解除锁定并重测挑战者
        探索态 = {
            "主世界": {
                "锁定最佳": "纯飞龙闪电",
                "当前阵容": "纯飞龙闪电",
                "阵容统计": {
                    "纯飞龙闪电": {"场次": 10, "总星": 7.0, "均星": 0.70, "总摧毁": 550.0, "两星数": 1, "三星数": 0, "近期星数": [1, 0, 1, 1, 0, 1, 0, 1]},
                    "飞龙气球狂暴": {"场次": 6, "总星": 3.0, "均星": 0.50, "总摧毁": 300.0, "两星数": 0, "三星数": 0, "近期星数": [0, 1, 0, 1, 0, 1]},
                },
            }
        }
        重测 = 配兵探索.选择当前阵容(探索态, "主世界", ["纯飞龙闪电", "飞龙气球狂暴"])
        self.assertEqual(重测["阶段"], "探索试打")
        self.assertEqual(重测["阵容名"], "飞龙气球狂暴")

    def test_rc226_护盾不误判结算_清障排除护盾商店_红叉关闭_安全待命护栏与防死循环(self):
        import threading
        import tempfile
        from pathlib import Path
        from unittest.mock import Mock, patch
        import cv2
        import numpy as np

        from 数据库.任务数据库 import 任务数据库
        from 任务流程.基础任务框架 import 任务上下文
        from 任务流程.日常 import 清理障碍物, 每日领取
        from 模块 import 托管决策脑, 账号模式
        from 模块.检测.模板匹配器 import 模板匹配引擎
        from 模块.检测.页面识别器 import 页面识别器
        from 线程.自动化机器人 import 自动化机器人

        # 1) 清障排除区覆盖：顶部栏、右上新护盾条、右侧商店与发光边、夜世界右上边（同时保留 x=690 右侧草地树干）
        for x, y in ((673, 199), (707, 206), (722, 225), (715, 349), (720, 312), (372, 16)):
            self.assertTrue(清理障碍物._在排除区内(x, y), f"({x},{y}) 必须在主世界排除区内")
        self.assertFalse(清理障碍物._在排除区内(690, 300))
        self.assertTrue(清理障碍物._在夜世界排除区内(610, 156))

        # 2) 深红框弹窗右上角红叉（S=136）可被 找红叉 与 页面识别器._存在弹窗右上红叉 稳定检出
        假弹窗 = np.full((600, 800, 3), 60, dtype=np.uint8)
        # 在 (751, 22) 画一个 35×46 的 S≈136 暗红底白叉（复现护盾商店 X@770,44）
        红块 = cv2.cvtColor(np.full((46, 35, 3), (2, 136, 207), dtype=np.uint8), cv2.COLOR_HSV2BGR)
        假弹窗[22:68, 751:786] = 红块
        cv2.line(假弹窗, (758, 30), (779, 58), (255, 255, 255), 4)
        cv2.line(假弹窗, (779, 30), (758, 58), (255, 255, 255), 4)
        叉点 = 每日领取.找红叉(假弹窗)
        self.assertIsNotNone(叉点)
        self.assertTrue(755 <= 叉点[0] <= 785 and 30 <= 叉点[1] <= 60)
        self.assertTrue(页面识别器._存在弹窗右上红叉(假弹窗))

        # 实机护盾商店截图若存在，验证绝不被误判成战斗结算
        实机护盾 = Path.home() / "Library/Application Support/COCauto/托管巡检/截图/20261215_105422_R001_account_hosting_未完成.png"
        if 实机护盾.exists():
            护盾图 = cv2.resize(cv2.imread(str(实机护盾)), (800, 600), interpolation=cv2.INTER_AREA)
            识别器 = 页面识别器(模板匹配引擎(图片库路径=str(Path(__file__).resolve().parents[1] / "img")))
            结果 = 识别器.识别(护盾图, 战斗中=False)
            self.assertNotEqual(结果.页面, "战斗结算")

        # 实机冬季雪地最远视距截图若存在，验证四边外围地形判据直接通过
        实机雪地 = Path.home() / "Library/Application Support/COCauto/托管巡检/截图/20261215_105557_R001_cycle_audit_存在未运行项.png"
        if 实机雪地.exists():
            雪地图 = cv2.resize(cv2.imread(str(实机雪地)), (800, 600), interpolation=cv2.INTER_AREA)
            ok_z, _ = 任务上下文.评估最远视距外围地形(雪地图)
            self.assertTrue(ok_z)

        # 3) P0 宝石护栏：安全待命回营在护盾商店 OCR 下必须强行拦截，绝不调 尝试点击回营按钮
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.记录日志 = Mock()
        假待命ctx = SimpleNamespace(
            _战斗中=False,
            _战斗结束已确认=False,
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=假弹窗)),
            获取OCR引擎=lambda: (lambda _img: ([([[0, 0]], "两天魔法护盾"), ([[0, 0]], "150"), ([[0, 0]], "冷却时间：")], None)),
            置脚本状态=Mock(),
        )
        with patch("任务流程.日常.每日领取.关到主页", return_value=True) as mock_close, \
             patch("任务流程.夜世界.夜世界打鱼.等待回营或第二场战斗.等待回营或第二次战斗.尝试点击回营按钮") as mock_ret:
            self.assertFalse(机器人._安全待命结算回营(假待命ctx, "主世界", 1, 4))
            mock_ret.assert_not_called()
            mock_close.assert_called_once()

        # 4) 清障碍刚失败 1 分钟时，托管前置内政遵守托管决策脑退避，不再死循环重入
        with tempfile.TemporaryDirectory() as 临时目录:
            库 = 任务数据库(文件路径=str(Path(临时目录) / "t.db"))
            设置 = 库.获取设置()
            设置.账号模式 = 账号模式.新手号
            设置.是否自动清理障碍物 = True
            设置.是否保持实验室工人不闲 = False
            库.保存设置(设置)
            托管决策脑.记录事项执行("clear_obstacles", "失败", "测试失败退避", 根目录=临时目录)

            实例 = 自动化机器人.__new__(自动化机器人)
            实例.数据库 = 库
            实例.停止事件 = threading.Event()
            实例._日常任务前确认主世界 = Mock(return_value=True)
            实例._主世界收集资源 = Mock(return_value=True)
            ctx = SimpleNamespace(
                数据库=库,
                设置=设置,
                账号模式=账号模式.新手号,
                _托管巡检根目录=临时目录,
                _当前任务轮次=2,
                _本轮巡检事件=[],
                页面恢复失败=False,
                停止事件=实例.停止事件,
                op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: np.zeros((600, 800, 3), dtype=np.uint8)),
                置脚本状态=Mock(),
                请求任务计划等待=Mock(),
            )
            with patch("任务流程.日常.清理障碍物.清理障碍物") as mock_clear, \
                 patch("任务流程.日常.每日领取.顺手做一遍", return_value=0), \
                 patch("线程.自动化机器人.更新家乡资源状态任务", return_value=SimpleNamespace(执行=lambda: True)):
                self.assertTrue(实例._执行托管前置内政(ctx, object(), 2))
                mock_clear.assert_not_called()

    def test_rc227_建造菜单助手兼容真实任务上下文OCR且绝不残留打开抽屉(self):
        from pathlib import Path
        import cv2
        import numpy as np

        from 任务流程.基础任务框架 import 任务上下文
        from 任务流程.建造菜单公共 import 建造菜单助手
        from 任务流程.日常 import 每日领取
        from 模块.检测.OCR识别器 import 安全OCR引擎
        from 模块.检测.模板匹配器 import 模板匹配引擎
        from 模块.检测.页面识别器 import 页面识别器

        # 构造真实 任务上下文 实例（不含 .ocr引擎 属性，仅通过 获取OCR引擎() 提供）
        假ocr = lambda _img: ([
            ([[620, 12], [750, 12], [750, 34], [620, 34]], "建筑和英雄", 0.96),
            ([[775, 8], [795, 8], [795, 30], [775, 30]], "X", 0.99),
            ([[615, 190], [720, 190], [720, 214], [615, 214]], "建议升级", 0.95),
            ([[615, 230], [720, 230], [720, 254], [615, 254]], "箭塔", 0.94),
        ], None)
        真实ctx = 任务上下文.__new__(任务上下文)
        self.assertFalse(hasattr(真实ctx, "ocr引擎"))
        真实ctx.获取OCR引擎 = lambda: 假ocr
        真实ctx.置脚本状态 = lambda *_a, **_k: None
        真实ctx.脚本延时 = lambda *_a, **_k: None
        真实ctx.op = SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: np.full((600, 800, 3), 80, dtype=np.uint8))

        # 1) 真实 建造菜单助手(真实ctx) 必须通过 获取OCR引擎() 正常识别，绝不抛 AttributeError
        助手 = 建造菜单助手(真实ctx)
        self.assertIs(助手.ocr引擎, 假ocr)
        识别结果 = 助手._公共_识别建造菜单(真实ctx)
        self.assertTrue(助手._建造菜单任意标签已打开(识别结果))

        # 2) 若本机有实机建造菜单截图，验证真实 OCR + 真实页面识别器 + 关到主页 1 下点红 X 关回主页
        实机菜单 = Path.home() / "Library/Application Support/COCauto/托管巡检/截图/20261215_112647_R001_treasury_未命中或失败.png"
        实机主页 = Path.home() / "Library/Application Support/COCauto/托管巡检/截图/20261215_105557_R001_cycle_audit_存在未运行项.png"
        if 实机菜单.exists() and 实机主页.exists():
            菜单图 = cv2.resize(cv2.imread(str(实机菜单)), (800, 600), interpolation=cv2.INTER_AREA)
            主页图 = cv2.resize(cv2.imread(str(实机主页)), (800, 600), interpolation=cv2.INTER_AREA)
            ocr = 安全OCR引擎()
            识别器 = 页面识别器(模板匹配引擎(图片库路径=str(Path(__file__).resolve().parents[1] / "img")))
            状态 = {"图": 菜单图}
            点击列表 = []

            def 假点击(x, y, **_k):
                点击列表.append((x, y))
                if x >= 760 and y <= 45:
                    状态["图"] = 主页图
                return True

            实测ctx = 任务上下文.__new__(任务上下文)
            实测ctx.获取OCR引擎 = lambda: ocr
            实测ctx._获取点击页面识别器 = lambda: 识别器
            实测ctx.点击 = 假点击
            实测ctx.点击已确认安全按钮 = lambda x, y, 延时=100: 假点击(x, y, 延时=延时)
            实测ctx.脚本延时 = lambda *_a, **_k: None
            实测ctx.置脚本状态 = lambda *_a, **_k: None
            实测ctx.op = SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: 状态["图"])

            实测助手 = 建造菜单助手(实测ctx)
            ocr结果 = 实测助手._公共_识别建造菜单(实测ctx)
            self.assertTrue(实测助手._建造菜单任意标签已打开(ocr结果))
            实测助手._公共_关闭建造菜单(实测ctx)
            self.assertEqual(识别器.识别(状态["图"], 战斗中=False).页面, "主世界主页")

            状态["图"] = 菜单图
            点击列表.clear()
            self.assertTrue(每日领取.关到主页(实测ctx, 最多=3))
            self.assertEqual(len(点击列表), 1)
            self.assertTrue(点击列表[0][0] >= 760 and 点击列表[0][1] <= 45)

    def test_rc228_军队未满关闭配置页清签名与切世界前清残余面板(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import Mock
        import cv2

        from 数据库.任务数据库 import 任务数据库
        from 任务流程.主世界打鱼.打开进攻页面 import 打开进攻页面任务
        from 任务流程.军队配置.编辑军队 import 状态类型
        from 模块.检测.模板匹配器 import 模板匹配引擎
        from 模块.检测.页面识别器 import 页面识别器
        from 线程.自动化机器人 import 自动化机器人

        # 1) 军队未满时必须清除陈旧配兵签名（防止下轮仍误判“已是上次配好的军队”）
        with tempfile.TemporaryDirectory() as 临时目录:
            库 = 任务数据库(文件路径=str(Path(临时目录) / "t.db"))
            库.更新状态(状态类型, {"签名": "旧签名", "人口": [300, 300]})
            ctx = SimpleNamespace(
                设置=SimpleNamespace(是否自动配置军队=True),
                数据库=库,
                _本次运行已配兵签名="旧签名",
                _本次运行配兵尝试={"旧签名": 1},
            )
            打开进攻页面任务._清除陈旧自动配兵签名(ctx)
            self.assertIsNone(ctx._本次运行已配兵签名)
            self.assertEqual(ctx._本次运行配兵尝试, {})
            self.assertEqual(库.获取最新完整状态().状态数据.get(状态类型), {})

        # 2) 用今早 11:48 实机“我的军队(120/300)”截图端到端验证安全关闭回主页
        实机军队 = Path.home() / "Library/Application Support/COCauto/托管巡检/截图/20261215_114847_R001_night_resource_未完成.png"
        实机主页 = Path.home() / "Library/Application Support/COCauto/托管巡检/截图/20261215_105557_R001_cycle_audit_存在未运行项.png"
        if 实机军队.exists() and 实机主页.exists():
            军队图 = cv2.resize(cv2.imread(str(实机军队)), (800, 600), interpolation=cv2.INTER_AREA)
            主页图 = cv2.resize(cv2.imread(str(实机主页)), (800, 600), interpolation=cv2.INTER_AREA)
            识别器 = 页面识别器(模板匹配引擎(图片库路径=str(Path(__file__).resolve().parents[1] / "img")))
            状态 = {"图": 军队图}
            点击列表 = []
            esc次数 = [0]

            def 假点击(x, y, **_k):
                点击列表.append((x, y))
                if 755 <= x <= 790 and 40 <= y <= 70:
                    状态["图"] = 主页图
                return True

            def 假按键(键):
                if 键 == "esc":
                    esc次数[0] += 1
                    状态["图"] = 主页图

            实测ctx = SimpleNamespace(
                识别点击画面=lambda 强制=False: 识别器.识别(状态["图"], 战斗中=False),
                op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: 状态["图"]),
                点击已确认安全按钮=假点击,
                键盘=SimpleNamespace(按键按压=假按键),
                脚本延时=lambda *_a: None,
                置脚本状态=Mock(),
            )
            self.assertEqual(识别器.识别(军队图, 战斗中=False).页面, "军队配置页")
            self.assertTrue(自动化机器人._清理已知残余面板回主页(实测ctx))
            self.assertEqual(len(点击列表), 1)
            self.assertTrue(760 <= 点击列表[0][0] <= 785 and 45 <= 点击列表[0][1] <= 65)
            self.assertEqual(识别器.识别(状态["图"], 战斗中=False).页面, "主世界主页")

    def test_rc229_选墙偏左上最远视距可取上缘纯外围取消选中(self):
        from pathlib import Path
        import cv2
        from 任务流程.基础任务框架 import 任务上下文

        # 1) 实机 13:15:56 选 14 级墙偏左上方：上=0.50 左=0.70 左下=0.64 右=0.12
        详情 = "外围地形占比 上=0.50 左=0.70 左下=0.64 右=0.12"
        self.assertEqual(任务上下文.镜头位于地图角落外围窗口(详情, 已最远视距=False), ())
        self.assertEqual(任务上下文.镜头位于地图角落外围窗口(详情, 已最远视距=True), ("上", "左上"))
        # 原 rc185 夹具（上=0.30 左=0.78）仍保持仅返回 ("左上",)
        self.assertEqual(
            任务上下文.镜头位于地图角落外围窗口("外围地形占比 上=0.30 左=0.78 左下=0.80 右=0.00", 已最远视距=True),
            ("左上",),
        )
        # 实机 13:15:56 截图若存在，验证在 ("上", "左上") 窗口内立刻找到上方纯外围空白点取消选中
        实机墙图 = Path.home() / "Library/Application Support/COCauto/托管巡检/截图/20261215_131556_R010_wall_未完成.png"
        if 实机墙图.exists():
            图 = cv2.resize(cv2.imread(str(实机墙图)), (800, 600), interpolation=cv2.INTER_AREA)
            点 = 任务上下文.查找外围地形空白点(图, 窗口=("上", "左上"))
            self.assertIsNotNone(点)
            self.assertTrue(150 <= 点[0] <= 440 and 18 <= 点[1] <= 80)

    def test_rc230_Windows修复_远程主机上报与受保护自动排位赛(self):
        import json
        import socket
        import tempfile
        from pathlib import Path
        from unittest.mock import Mock
        import cv2
        import numpy as np

        from 数据库.任务数据库 import 任务数据库
        from 任务流程.基础任务框架 import 任务上下文
        from 任务流程.日常 import 清理障碍物
        from 任务流程.主世界打鱼 import 排位状态
        from 任务流程.主世界打鱼.打开进攻页面 import 打开进攻页面任务
        from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务
        from 模块 import 远程上报
        from 线程.自动化机器人 import 自动化机器人

        # 1) Google Play 强制更新识别（暗黑底 + 英文/中文强更关键词；亮色正常画面不误报）
        暗底图 = np.full((600, 800, 3), 18, dtype=np.uint8)
        亮底图 = np.full((600, 800, 3), 140, dtype=np.uint8)
        强更ocr = lambda _img: ([
            ([[260, 220], [540, 220], [540, 245], [260, 245]], "Clash of Clans needs an update", 0.99),
            ([[260, 255], [460, 255], [460, 280], [260, 280]], "Download size: 572 MB", 0.98),
            ([[340, 520], [460, 520], [460, 550], [340, 550]], "Google Play", 0.99),
        ], None)
        self.assertIn("强制更新", 任务上下文.检测GooglePlay强制更新(暗底图, 强更ocr))
        self.assertIsNone(任务上下文.检测GooglePlay强制更新(亮底图, 强更ocr))

        # 2) 夜世界清障碍内圈收紧（0.66），避开内圈满级建筑；拉远视距期间主动保活心跳
        self.assertFalse(清理障碍物._在夜世界草地外环内(400, 300))
        self.assertFalse(清理障碍物._在夜世界草地外环内(460, 340))
        心跳次数 = [0]
        缩放ctx = 任务上下文.__new__(任务上下文)
        缩放ctx.设备 = SimpleNamespace(游戏内拉远视距=Mock(return_value=True))
        黑帧 = np.zeros((600, 800, 3), dtype=np.uint8)
        缩放ctx.op = SimpleNamespace(
            设备=缩放ctx.设备,
            获取屏幕图像cv=Mock(return_value=黑帧),
        )
        缩放ctx.保活心跳 = lambda _备注="": 心跳次数.__setitem__(0, 心跳次数[0] + 1)
        缩放ctx.置脚本状态 = Mock()
        缩放ctx.脚本延时 = Mock()
        缩放ctx.识图引擎 = None
        缩放ctx.游戏内拉远视距(次数=1)
        self.assertGreaterEqual(心跳次数[0], 2)

        # 3) 残余建筑/陷阱信息弹窗（隐形弹簧（5级）+ 右上红 X）安全关闭，遇到宝石/购买严格拒绝
        弹窗图 = np.full((600, 800, 3), 50, dtype=np.uint8)
        红块 = cv2.cvtColor(np.full((34, 34, 3), (2, 160, 215), dtype=np.uint8), cv2.COLOR_HSV2BGR)
        弹窗图[92:126, 650:684] = 红块
        cv2.line(弹窗图, (656, 98), (678, 120), (255, 255, 255), 3)
        cv2.line(弹窗图, (678, 98), (656, 120), (255, 255, 255), 3)
        点击点 = []
        安全弹窗ctx = SimpleNamespace(
            识别点击画面=lambda 强制=False: SimpleNamespace(页面="未知"),
            op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: 弹窗图),
            获取OCR引擎=lambda: (lambda _img: ([([[280, 100], [500, 100], [500, 130], [280, 130]], "隐形弹簧（5级）", 0.98)], None)),
            点击已确认安全按钮=lambda x, y, 延时=100: (点击点.append((x, y)), True)[1],
            脚本延时=lambda *_a: None,
            置脚本状态=Mock(),
        )
        self.assertTrue(自动化机器人._清理已知残余面板回主页(安全弹窗ctx))
        self.assertEqual(len(点击点), 1)
        self.assertTrue(645 <= 点击点[0][0] <= 690 and 88 <= 点击点[0][1] <= 130)

        危险弹窗ctx = SimpleNamespace(
            识别点击画面=lambda 强制=False: SimpleNamespace(页面="未知"),
            op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: 弹窗图),
            获取OCR引擎=lambda: (lambda _img: ([([[280, 100], [500, 100], [500, 130], [280, 130]], "隐形弹簧（5级）购买宝石", 0.98)], None)),
            点击已确认安全按钮=Mock(return_value=True),
            脚本延时=lambda *_a: None,
            置脚本状态=Mock(),
        )
        self.assertFalse(自动化机器人._清理已知残余面板回主页(危险弹窗ctx))
        危险弹窗ctx.点击已确认安全按钮.assert_not_called()

        # 4) 远程主机接收服务 + 脱敏自动上报端到端测试
        with tempfile.TemporaryDirectory() as 临时目录:
            主机目录 = Path(临时目录) / "host"
            客户目录 = Path(临时目录) / "client"
            异常目录 = 客户目录 / "异常现场" / "20261215_150000_心跳超时"
            异常目录.mkdir(parents=True, exist_ok=True)
            (异常目录 / "摘要.txt").write_text(
                "路径 C:\\Users\\demo\\AppData\\Local\\COCauto\\x.log IP 192.168.1.99",
                encoding="utf-8",
            )
            cv2.imwrite(str(异常目录 / "当前.jpg"), 弹窗图)
            (客户目录 / "托管巡检").mkdir(parents=True, exist_ok=True)
            (客户目录 / "托管巡检" / "巡检摘要.log").write_text("巡检正常行1\n", encoding="utf-8")
            (客户目录 / "托管巡检" / "托管档案账本.json").write_text('{"最近决策":{"摘要":"测试"}}', encoding="utf-8")

            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(("127.0.0.1", 0))
                自由端口 = s.getsockname()[1]

            ok_srv, msg_srv = 远程上报.启动主机接收服务(
                端口=自由端口, 密钥="rc230-token", 保存根目录=主机目录
            )
            try:
                self.assertTrue(ok_srv, msg_srv)
                地址 = f"http://127.0.0.1:{自由端口}"
                # 密钥错误必须 401 拒绝
                self.assertFalse(远程上报.测试主机连接(地址, "wrong-token")[0])
                # 密钥正确连通
                self.assertTrue(远程上报.测试主机连接(地址, "rc230-token")[0])

                载荷 = 远程上报.构造上报载荷(
                    类别="心跳超时",
                    原因="测试超时",
                    设备名="win-pc-01",
                    附带截图=True,
                    当前图像=弹窗图,
                    摘要文本=(异常目录 / "摘要.txt").read_text(encoding="utf-8"),
                    根目录=客户目录,
                )
                self.assertNotIn("demo", 载荷.get("摘要文本", ""))
                self.assertTrue(bool(载荷.get("截图_b64")))

                ok_up, msg_up = 远程上报.上报至主机(地址, 载荷, 密钥="rc230-token", 超时秒=5.0)
                self.assertTrue(ok_up, msg_up)
                总览 = 主机目录 / "远程上报" / "远程上报总览.log"
                self.assertTrue(总览.is_file())
                self.assertIn("win-pc-01", 总览.read_text(encoding="utf-8"))
                保存目录们 = list((主机目录 / "远程上报" / "win-pc-01").iterdir())
                self.assertEqual(len(保存目录们), 1)
                self.assertTrue((保存目录们[0] / "当前.jpg").is_file())
                self.assertTrue((保存目录们[0] / "元信息.json").is_file())
                元信息 = json.loads((保存目录们[0] / "元信息.json").read_text(encoding="utf-8"))
                self.assertEqual(元信息["类别"], "心跳超时")
            finally:
                远程上报.停止主机接收服务()

        # 5) 实机大号排位赛：解析“搜索对手 + 0/12 / 12/12”、默认关闭、开启守门、连续 2 场 0 星熔断、满兵100%与禁止跳过
        实机排位ocr = [
            ("排位战", (347, 387)),
            ("搜索对手", (349, 437)),
            ("0/12", (350, 463)),
            ("剩余时间", (303, 497)),
            ("5天22小时", (406, 498)),
        ]
        解析开放 = 排位状态.解析(实机排位ocr)
        self.assertEqual(解析开放["状态"], "可进攻")
        self.assertEqual((解析开放["场次"], 解析开放["总场次"]), (0, 12))
        self.assertEqual(解析开放["剩余秒"], 5 * 86400 + 22 * 3600)

        解析打完 = 排位状态.解析([("排位战", (347, 387)), ("搜索对手", (349, 437)), ("12/12", (350, 463))])
        self.assertEqual(解析打完["状态"], "已打完")

        with tempfile.TemporaryDirectory() as 临时目录:
            库 = 任务数据库(文件路径=str(Path(临时目录) / "ranked.db"))
            设置 = 库.获取设置()
            self.assertFalse(设置.是否自动打排位赛)
            self.assertFalse(设置.是否自动报名排位赛)
            排位ctx = SimpleNamespace(数据库=库, 设置=设置, 置脚本状态=Mock())

            # 默认关闭绝不点排位
            self.assertEqual(排位状态.检查是否可打排位(排位ctx, 文字们=实机排位ocr)["动作"], "无")

            # 开启自动报名 → 识别“参加锦标赛”
            设置.是否自动报名排位赛 = True
            报名决策 = 排位状态.检查是否可打排位(
                排位ctx,
                文字们=[("排位战", (347, 387)), ("参加锦标赛", (348, 447))],
            )
            self.assertEqual(报名决策["动作"], "报名")
            self.assertEqual(报名决策["坐标"], (348, 447))

            # 高风险词（宝石）必须拦截
            self.assertEqual(
                排位状态.检查是否可打排位(
                    排位ctx,
                    文字们=[("排位战", (347, 387)), ("搜索对手", (349, 437)), ("150宝石", (350, 463))],
                )["动作"],
                "无",
            )

            # 开启自动打排位 → 正常放行
            设置.是否自动打排位赛 = True
            开打决策 = 排位状态.检查是否可打排位(排位ctx, 文字们=实机排位ocr)
            self.assertEqual(开打决策["动作"], "进攻")
            self.assertEqual(开打决策["坐标"], (349, 437))

            # 连续两场 0 星 → 触发守门熔断，自动停止排位
            排位状态.记录排位战果(排位ctx, 0, 28)
            self.assertEqual(排位状态.检查是否可打排位(排位ctx, 文字们=实机排位ocr)["动作"], "进攻")
            排位状态.记录排位战果(排位ctx, 0, 35)
            熔断决策 = 排位状态.检查是否可打排位(排位ctx, 文字们=实机排位ocr)
            self.assertEqual(熔断决策["动作"], "无")
            self.assertTrue(熔断决策.get("需要提醒用户"))

        # 排位赛要求 100% 满兵：290/300 在排位模式被拦截，常规模式放行
        入口任务 = 打开进攻页面任务.__new__(打开进攻页面任务)
        入口任务._军队容量上次检查时间 = 0.0
        入口任务._最近军队容量状态 = None
        入口任务._上次军队容量日志 = None
        满兵ocr = lambda _img: ([([[10, 10], [80, 10], [80, 30], [10, 30]], "290/300", 0.99)], None)
        排位满兵ctx = SimpleNamespace(
            获取OCR引擎=lambda: 满兵ocr,
            置脚本状态=Mock(),
            请求任务计划等待=Mock(),
            _排位要求满兵=True,
            _军队未满待机=False,
        )
        self.assertFalse(入口任务._检查军队容量(排位满兵ctx, 亮底图))
        入口任务._军队容量上次检查时间 = 0.0
        排位满兵ctx._排位要求满兵 = False
        self.assertTrue(入口任务._检查军队容量(排位满兵ctx, 亮底图))

        # 排位赛搜索阶段绝不点击“下一个”
        搜敌 = 搜索目标敌人任务.__new__(搜索目标敌人任务)
        搜敌.点击下一个按钮 = Mock(side_effect=AssertionError("排位赛禁止跳过对手"))
        搜敌.上下文 = SimpleNamespace(
            _本场为排位赛=True,
            停止事件=None,
            识别点击画面=lambda 强制=False: SimpleNamespace(页面="战斗中"),
            置脚本状态=Mock(),
            脚本延时=Mock(),
        )
        self.assertTrue(搜敌.执行())
        搜敌.点击下一个按钮.assert_not_called()

    def test_rc231_排位确认弹窗_托管排位接入与手机级零配置局域网自动发现(self):
        import socket
        import tempfile
        from pathlib import Path
        from unittest.mock import Mock
        import numpy as np

        from 数据库.任务数据库 import 任务数据库
        from 应用.任务计划 import 启用账号托管全量默认开关
        from 任务流程.主世界打鱼 import 排位状态
        from 任务流程.主世界打鱼.打开进攻页面 import 打开进攻页面任务
        from 任务流程.主世界打鱼.进攻 import 进攻任务
        from 任务流程.日常 import 日常公共
        from 模块 import 远程上报

        # 1) 排位二次确认弹窗（兼容 CoC 艺术字体把“进攻！”读成“进政！”），含宝石词严格拦截
        假图 = np.full((600, 800, 3), 40, dtype=np.uint8)
        点击点 = []
        排位弹窗ocr = lambda _img: ([
            ([[150, 30], [250, 30], [250, 50], [150, 50]], "确认进攻", 0.99),
            ([[80, 120], [320, 120], [320, 145], [80, 145]], "请确保您已做好准备！继续操作将消耗一次进攻机", 0.99),
            ([[100, 270], [150, 270], [150, 292], [100, 292]], "取消", 0.99),
            ([[250, 270], [300, 270], [300, 292], [250, 292]], "进政！", 0.93),
        ], None)
        弹窗ctx = SimpleNamespace(
            获取OCR引擎=lambda: 排位弹窗ocr,
            点击已确认安全按钮=lambda x, y, 延时=100: (点击点.append((x, y)), True)[1],
            置脚本状态=Mock(),
        )
        self.assertTrue(打开进攻页面任务._检测并确认排位进攻弹窗(弹窗ctx, 假图))
        self.assertEqual(点击点, [(475, 401)])

        危险弹窗ocr = lambda _img: ([
            ([[150, 30], [250, 30], [250, 50], [150, 50]], "确认进攻", 0.99),
            ([[80, 120], [320, 120], [320, 145], [80, 145]], "消耗150宝石做好准备", 0.99),
            ([[250, 270], [300, 270], [300, 292], [250, 292]], "进攻！", 0.95),
        ], None)
        危险ctx = SimpleNamespace(
            获取OCR引擎=lambda: 危险弹窗ocr,
            点击已确认安全按钮=Mock(return_value=True),
            置脚本状态=Mock(),
        )
        self.assertFalse(打开进攻页面任务._检测并确认排位进攻弹窗(危险ctx, 假图))
        危险ctx.点击已确认安全按钮.assert_not_called()

        # 2) 排位赛自动启用分阵容精细下兵（空军一字线铺开 + 布局选边），非排位大号保持关闭
        普通大号ctx = SimpleNamespace(设置=SimpleNamespace(是否开启账号托管=False), _本场为排位赛=False)
        排位大号ctx = SimpleNamespace(设置=SimpleNamespace(是否开启账号托管=False), _本场为排位赛=True)
        self.assertFalse(进攻任务._是否启用分阵容策略(普通大号ctx, "启用空军一字线铺开"))
        self.assertTrue(进攻任务._是否启用分阵容策略(排位大号ctx, "启用空军一字线铺开"))

        # 3) 账号托管全量默认自动启用受保护排位赛，且满仓时识别待打排位、连两场0星熔断拦截
        with tempfile.TemporaryDirectory() as 临时目录:
            库 = 任务数据库(文件路径=str(Path(临时目录) / "host_ranked.db"))
            设置 = 库.获取设置()
            self.assertTrue(设置.是否自动发现局域网主机)
            self.assertTrue(设置.是否开启远程上报)
            启用账号托管全量默认开关(设置)
            self.assertTrue(设置.是否自动报名排位赛)
            self.assertTrue(设置.是否自动打排位赛)
            日常公共.写入任务记录(库, 排位状态.任务键, {"状态": "可进攻", "场次": 1, "总场次": 12})
            可打, _ = 排位状态.托管有待打排位(库, 设置)
            self.assertTrue(可打)
            排位ctx = SimpleNamespace(数据库=库, 设置=设置, 置脚本状态=Mock())
            排位状态.记录排位战果(排位ctx, 0, 20)
            排位状态.记录排位战果(排位ctx, 0, 25)
            熔断后, 熔断原因 = 排位状态.托管有待打排位(库, 设置)
            self.assertFalse(熔断后)
            self.assertIn("0 星", 熔断原因)

        # 4) 手机级零配置局域网 UDP 自动发现 + 默认内置配对密钥 + 主机不自传
        with tempfile.TemporaryDirectory() as 临时目录:
            主机目录 = Path(临时目录) / "host"
            客户目录 = Path(临时目录) / "client"
            (客户目录 / "托管巡检").mkdir(parents=True, exist_ok=True)
            (客户目录 / "托管巡检" / "巡检摘要.log").write_text("巡检第1轮正常\n", encoding="utf-8")
            (客户目录 / "托管巡检" / "托管档案账本.json").write_text('{"最近决策":{"摘要":"排位中"}}', encoding="utf-8")

            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s_http:
                s_http.bind(("127.0.0.1", 0))
                http端口 = s_http.getsockname()[1]
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s_udp:
                s_udp.bind(("127.0.0.1", 0))
                udp端口 = s_udp.getsockname()[1]

            ok_srv, msg_srv = 远程上报.启动主机接收服务(
                端口=http端口,
                密钥="",
                保存根目录=主机目录,
                启用局域网发现=True,
                发现端口=udp端口,
            )
            try:
                self.assertTrue(ok_srv, msg_srv)
                # 本机作为主机且未填外部地址时，不会自己上报给自己
                自传设置 = SimpleNamespace(
                    是否开启远程上报=True,
                    是否自动发现局域网主机=True,
                    远程上报地址="",
                    远程上报密钥="",
                )
                self.assertFalse(远程上报.异步上报至主机(自传设置, "定期巡检", "防自传检查"))

                # 分机免配置 UDP 自动发现主机并用内置默认密钥直连回传
                发现 = 远程上报.自动发现局域网主机(
                    超时秒=1.5,
                    发现端口=udp端口,
                    广播地址列表=("127.0.0.1",),
                )
                self.assertIsNotNone(发现)
                self.assertEqual(发现["port"], http端口)
                本机直连 = f"http://127.0.0.1:{http端口}"
                self.assertTrue(远程上报.测试主机连接(本机直连, 远程上报.默认内置配对密钥)[0])
                载荷 = 远程上报.构造上报载荷(
                    "定期巡检", "零配置同步测试", 设备名="win-auto", 附带截图=False, 根目录=客户目录
                )
                ok_up, msg_up = 远程上报.上报至主机(本机直连, 载荷, 密钥=远程上报.默认内置配对密钥)
                self.assertTrue(ok_up, msg_up)
                self.assertTrue((主机目录 / "远程上报" / "远程上报总览.log").is_file())
            finally:
                远程上报.停止主机接收服务()

    def test_rc233_独立排位赛任务项_12场已打完识别与开箱回主页不空等10分钟(self):
        import time
        from unittest.mock import Mock
        import numpy as np

        from 数据库.任务数据库 import 任务计划定义映射, 任务组定义映射
        from 应用.任务计划 import 主界面参数表
        from 任务流程.主世界打鱼 import 排位状态
        from 任务流程.主世界打鱼.等待战斗结束并回营 import 等待战斗结束并回营任务

        # 1) 主界面“主世界”任务组内必须直接有独立可勾选的 ranked_battle（排位赛）任务与参数页
        self.assertIn("ranked_battle", 任务计划定义映射)
        self.assertIn("ranked_battle", 任务组定义映射["main"].子任务)
        self.assertIn("ranked_battle", 主界面参数表)

        # 2) 实机 12/12 打完卡片“排位战 + 进攻已完成！ + 12/12”精准识别为 已打完
        实机打完 = [
            ("排位战", (347, 389)),
            ("进攻已完成！", (346, 430)),
            ("12/12", (345, 463)),
            ("剩余时间：", (305, 497)),
            ("5天20小时", (405, 497)),
        ]
        结果 = 排位状态.解析(实机打完)
        self.assertEqual(结果["状态"], "已打完")
        self.assertEqual((结果["场次"], 结果["总场次"]), (12, 12))
        self.assertEqual(排位状态.解析([("排位战", (347, 389)), ("进攻已完成！", (346, 430))])["状态"], "已打完")

        # 3) 战后敲开宝箱耗时超 30 秒回到主页时，等待主界面就绪必须重置计时窗并立刻确认返回 True，不再空等 10 分钟
        假图 = np.zeros((600, 800, 3), dtype=np.uint8)
        调用次 = [0]
        假识别器 = SimpleNamespace(
            识别=lambda _img, 战斗中=False: (
                SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.86, 依据=("主世界资源栏0.94", "新版战斗入口0.98"))
                if 调用次[0] >= 2
                else SimpleNamespace(页面="战斗星级奖励", 世界="未知", 可信度=0.99, 依据=())
            )
        )
        假ctx = SimpleNamespace(
            _战后宝箱已开回主页时间=0.0,
            _获取点击页面识别器=lambda: 假识别器,
            置脚本状态=Mock(),
            op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: 假图),
        )

        def 模拟延时(_ms):
            调用次[0] += 1
            if 调用次[0] == 1:
                # 模拟敲完宝箱回主页的瞬间（更新时间戳）
                假ctx._战后宝箱已开回主页时间 = time.monotonic()

        假ctx.脚本延时 = 模拟延时
        回营 = 等待战斗结束并回营任务.__new__(等待战斗结束并回营任务)
        回营.模板识别 = Mock()
        # 模拟第 1 次循环结束时墙钟已经超过 35 秒（旧代码此时会直接退出循环返回 False！）
        时钟 = [1000.0]

        def 假time():
            if 调用次[0] == 1:
                时钟[0] = 1036.0
            return 时钟[0]

        with patch("任务流程.主世界打鱼.等待战斗结束并回营.time.time", side_effect=假time), \
             patch("任务流程.主世界打鱼.等待战斗结束并回营.检测游戏登录状态任务._检测断线弹窗", return_value=(False, None)), \
             patch("任务流程.主世界打鱼.等待战斗结束并回营.奖励宝箱.识别宝箱页", return_value=None):
            self.assertTrue(回营.等待主界面就绪(假ctx))

    def test_rc234_整行刷墙二次确认_默认无门槛刷到没资源与圣水单边快满优先泄洪(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import Mock, patch
        from 数据库.任务数据库 import 任务数据库, 玩家设置
        from 任务流程.升级城墙 import 城墙升级任务
        from 模块.运行节流与复盘 import 尝试满仓顺手刷墙

        # 1) 默认起始门槛不设 0（初值 100,000），并按上次检测到的最低城墙价格自动校准、每日刷新
        默认 = 玩家设置()
        self.assertEqual(默认.刷墙起始金币, 100000)
        self.assertEqual(默认.刷墙起始圣水, 100000)

        with tempfile.TemporaryDirectory() as 临时目录:
            库 = 任务数据库(文件路径=str(Path(临时目录) / "wall_price.db"))
            设置 = 库.获取设置()
            ctx_p = SimpleNamespace(数据库=库, 设置=设置, 置脚本状态=Mock())
            # 实测检测到最便宜城墙为 1,000,000（13级）→ 自动同步到刷墙起始金币/圣水与当日状态
            城墙升级任务._自动更新最低刷墙门槛(ctx_p, 1_000_000, 1_000_000, 等级=13)
            同步后 = 库.获取设置()
            self.assertEqual(同步后.刷墙起始金币, 1_000_000)
            self.assertEqual(同步后.刷墙起始圣水, 1_000_000)
            价格态 = 库.获取最新完整状态().状态数据.get("城墙最低价格")
            self.assertEqual(价格态["金币"], 1_000_000)

            # 跨日（昨日记录）→ 即使资源暂低于旧价，今日首次检查也会放行进场刷新最新最低墙价
            库.更新状态("城墙最低价格", {"日期": "2026-12-14", "金币": 2_000_000, "圣水": 2_000_000})
            同步后.刷墙起始金币 = 2_000_000
            同步后.刷墙起始圣水 = 2_000_000
            库.保存设置(同步后)
            刷墙 = 城墙升级任务.__new__(城墙升级任务)
            刷墙.上下文 = SimpleNamespace(数据库=库, 设置=同步后, 置脚本状态=Mock())
            刷墙.获取当前墙体资源 = Mock(return_value=(420_000, 380_000))
            with patch("任务流程.升级城墙.更新家乡资源状态任务") as 假更新:
                假更新.return_value.执行.return_value = True
                self.assertTrue(刷墙.已够资源升级())
                # 同一天内未再次跨日且未达 2M → 不重复空跑
                self.assertFalse(刷墙.已够资源升级())

        # 2) 实机 20:25 整行刷墙确认框（升级城墙 / 您确定要花费9350000个金币升级选中的城墙吗？ / 取消 / 确定）
        实机整行ocr = [
            ([[360, 175], [442, 175], [442, 195], [360, 195]], "升级城墙", 0.99),
            ([[250, 245], [552, 245], [552, 269], [250, 269]], "您确定要花费9350000个金币升级选中的城墙", 0.99),
            ([[380, 277], [418, 277], [418, 297], [380, 297]], "吗？", 0.99),
            ([[290, 378], [334, 378], [334, 400], [290, 400]], "取消", 0.99),
            ([[464, 380], [508, 380], [508, 402], [464, 402]], "确定", 0.99),
        ]
        主页ocr = [([[50, 560], [80, 560], [80, 585], [50, 585]], "战斗", 0.99)]
        任务 = 城墙升级任务.__new__(城墙升级任务)
        任务.执行OCR识别 = Mock(side_effect=[实机整行ocr, 主页ocr, 主页ocr])
        点击点 = []
        假ctx = SimpleNamespace(
            置脚本状态=Mock(),
            脚本延时=Mock(),
            点击已确认安全按钮=lambda x, y, 延时=650: (点击点.append((x, y)), True)[1],
            点击=Mock(return_value=True),
            刷墙安全中止=False,
        )
        self.assertTrue(任务.确认城墙升级提交(假ctx))
        self.assertEqual(点击点, [(486, 391)])

        # 含城墙戒指/宝石词的弹窗必须严格拒绝
        戒指ocr = [
            ([[360, 175], [442, 175], [442, 195], [360, 195]], "升级城墙", 0.99),
            ([[250, 245], [552, 245], [552, 269], [250, 269]], "您确定要花费1个城墙戒指升级选中的城墙", 0.99),
            ([[464, 380], [508, 380], [508, 402], [464, 402]], "确定", 0.99),
        ]
        任务.执行OCR识别 = Mock(return_value=戒指ocr)
        假ctx2 = SimpleNamespace(
            置脚本状态=Mock(),
            脚本延时=Mock(),
            点击已确认安全按钮=Mock(return_value=True),
            点击=Mock(return_value=True),
            刷墙安全中止=False,
        )
        self.assertFalse(任务.确认城墙升级提交(假ctx2))
        self.assertTrue(假ctx2.刷墙安全中止)
        假ctx2.点击已确认安全按钮.assert_not_called()

        # 3) 圣水单边快满（21M/22.5M = 93%）而金币未满（5M/22.5M = 22%）：
        # 触发顺手刷墙且不锁死金币（_满仓刷墙限定资源=None），开刷后先花圣水再顺手一起把金币也刷了
        捕获限定 = []

        class 假墙任务:
            def __init__(self, ctx, **_k):
                self.ctx = ctx

            def 执行(self, **_k):
                捕获限定.append(getattr(self.ctx, "_满仓刷墙限定资源", None))
                return True

        设置 = 玩家设置(开启刷墙=True, 满仓自动顺手刷墙=False, 刷墙资源阈值比例=90, 单次顺手刷墙上限=0)
        机器人 = SimpleNamespace(设置=设置)
        ctx = SimpleNamespace(设置=设置, 置脚本状态=Mock(), 刷墙需要资源=False)
        with patch("模块.运行节流与复盘.检查是否存在可用工人", return_value=(True, "可用建筑工人 1/5")):
            ok = 尝试满仓顺手刷墙(
                机器人,
                ctx,
                {"金币": 5_000_000, "圣水": 21_000_000, "识别成功": True},
                历史峰值={"金币": 22_500_000, "圣水": 22_500_000},
                墙任务类=假墙任务,
            )
        self.assertTrue(ok)
        self.assertEqual(捕获限定, [None])
        # 余额选择顺序：圣水更多时先花圣水，圣水花完后再花金币
        self.assertEqual(
            城墙升级任务.选择可安全使用的升级资源(5_000_000, 21_000_000, 1_000_000, 1_000_000, True, True),
            "圣水",
        )
        self.assertEqual(
            城墙升级任务.选择可安全使用的升级资源(5_000_000, 500_000, 1_000_000, 1_000_000, True, True),
            "金币",
        )

    def test_rc236_视觉进度条识别圣水爆满与隐形弹簧活动弹窗秒关防重复点(self):
        from pathlib import Path
        from unittest.mock import Mock
        import cv2
        import numpy as np

        from 模块.运行节流与复盘 import 读取主世界金水进度条占比, 金水是否达到刷墙阈值
        from 线程.自动化机器人 import 自动化机器人

        # 1) 真实夹具 home.jpg（圣水 29.8M/31M = 96%，金币 14.7M/31M = 48%）视觉进度条直判圣水满仓（零历史峰值）
        夹具 = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "account" / "home.jpg"
        self.assertTrue(夹具.is_file())
        主图 = cv2.resize(cv2.imread(str(夹具)), (800, 600), interpolation=cv2.INTER_AREA)
        占比全屏 = 读取主世界金水进度条占比(主图, 仅资源栏区域=False)
        占比裁剪 = 读取主世界金水进度条占比(主图[0:140, 590:800], 仅资源栏区域=True)
        self.assertGreaterEqual(占比全屏["圣水进度条占比"], 0.90)
        self.assertLess(占比全屏["金币进度条占比"], 0.65)
        self.assertGreaterEqual(占比裁剪["圣水进度条占比"], 0.90)

        # 即使无历史峰值、甚至 OCR 吞掉首位导致 识别成功=False，圣水进度条 >=90% 仍必须立刻判达标触发刷墙
        达标, 说明 = 金水是否达到刷墙阈值(
            {"金币": 15_146_097, "圣水": 4_043_057, "识别成功": False, **占比裁剪},
            阈值比例=90,
            历史峰值={},
        )
        self.assertTrue(达标)
        self.assertTrue(any("圣水进度条" in s for s in 说明))

        # 2) 页面识别器把 隐形弹簧（5级） 归为“活动弹窗”时，_清理已知残余面板回主页 必须立刻点红叉关闭
        弹窗图 = np.full((600, 800, 3), 50, dtype=np.uint8)
        红块 = cv2.cvtColor(np.full((46, 38, 3), (2, 165, 220), dtype=np.uint8), cv2.COLOR_HSV2BGR)
        弹窗图[16:62, 650:688] = 红块
        cv2.line(弹窗图, (656, 22), (682, 56), (255, 255, 255), 3)
        cv2.line(弹窗图, (682, 22), (656, 56), (255, 255, 255), 3)
        点击点 = []
        弹簧ctx = SimpleNamespace(
            识别点击画面=lambda 强制=False: SimpleNamespace(页面="活动弹窗"),
            op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: 弹窗图),
            获取OCR引擎=lambda: (lambda _img: ([([[280, 30], [500, 30], [500, 60], [280, 60]], "隐形弹簧（5级）弹射能力：4", 0.99)], None)),
            点击已确认安全按钮=lambda x, y, 延时=100: (点击点.append((x, y)), True)[1],
            脚本延时=lambda *_a: None,
            置脚本状态=Mock(),
        )
        self.assertTrue(自动化机器人._清理已知残余面板回主页(弹簧ctx))
        self.assertEqual(len(点击点), 1)
        self.assertTrue(648 <= 点击点[0][0] <= 690 and 15 <= 点击点[0][1] <= 65)

    def test_rc237_按本按世界独立识别储罐峰值与90触发线_支持切号自动重校准(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import Mock

        from 数据库.任务数据库 import 任务数据库
        from 工具包.工具函数 import 夜世界资源满仓状态
        from 模块.运行节流与复盘 import (
            校准单世界储罐容量,
            更新储罐容量档案,
            金水是否达到刷墙阈值,
        )

        # 1) 同一大本营金库/圣水瓶等级不同（金币峰值 16.5M，圣水峰值 14M）：各自独立算 90% 触发线
        主档案, 变更 = 校准单世界储罐容量(
            "主世界",
            {
                "金币": 16_500_000, "圣水": 14_000_000, "识别成功": True,
                "金币进度条占比": 0.98, "圣水进度条占比": 0.99,
            },
            {},
        )
        self.assertTrue(变更)
        self.assertEqual(主档案["金币"]["上限"], 16_500_000)
        self.assertEqual(主档案["金币"]["触发90"], 14_850_000)
        self.assertEqual(主档案["圣水"]["上限"], 14_000_000)
        self.assertEqual(主档案["圣水"]["触发90"], 12_600_000)

        # 圣水到 12.8M（>=90%线 12.6M）但金币 10M（<90%线 14.85M）→ 精准命中圣水 90%
        达标, 说明 = 金水是否达到刷墙阈值(
            {
                "金币": 10_000_000, "圣水": 12_800_000, "识别成功": True,
                "储罐参考上限": {"金币": 16_500_000, "圣水": 14_000_000},
            },
            阈值比例=90,
        )
        self.assertTrue(达标)
        self.assertTrue(any("圣水" in s and "12,600,000" in s for s in 说明))

        # 2) 从 31M 大号切换到 14M 小号：实测满仓（占比 0.98）必须自动向下重校准为 14M，不再卡死在旧 31M
        大号档案 = {
            "金币": {"上限": 31_000_000, "触发90": 27_900_000, "来源": "实测满仓"},
            "圣水": {"上限": 31_000_000, "触发90": 27_900_000, "来源": "实测满仓"},
        }
        切号后, 切变更 = 校准单世界储罐容量(
            "主世界",
            {
                "金币": 10_000_000, "圣水": 14_000_000, "识别成功": True,
                "金币进度条占比": 0.62, "圣水进度条占比": 0.98,
            },
            大号档案,
        )
        self.assertTrue(切变更)
        self.assertEqual(切号后["圣水"]["上限"], 14_000_000)
        self.assertEqual(切号后["圣水"]["触发90"], 12_600_000)
        self.assertLess(切号后["金币"]["上限"], 20_000_000)

        # 3) 夜世界与主世界完全独立：BH10（2.79M @ 39% -> 7M 上限）vs BH6（1.5M @ 98% -> 1.5M 上限）
        with tempfile.TemporaryDirectory() as 临时目录:
            库 = 任务数据库(文件路径=str(Path(临时目录) / "caps.db"))
            日志 = []
            ctx = SimpleNamespace(数据库=库, 置脚本状态=日志.append)
            主上限 = 更新储罐容量档案(
                ctx, "主世界",
                {"金币": 14_128_136, "圣水": 12_376_500, "识别成功": True, "金币进度条占比": 0.60, "圣水进度条占比": 0.51},
            )
            夜10上限 = 更新储罐容量档案(
                ctx, "夜世界",
                {"金币": 2_793_484, "圣水": 2_689_611, "识别成功": True, "金币进度条占比": 0.39, "圣水进度条占比": 0.377},
            )
            self.assertEqual(主上限["金币"], 22_500_000)
            self.assertEqual(夜10上限["金币"], 7_000_000)
            self.assertEqual(夜10上限["圣水"], 7_000_000)

            # 夜世界单边圣水到达 90%（1.4M / 1.5M）而金币仅 40%（0.8M / 2M）→ 独立识别圣水满仓
            夜态 = 夜世界资源满仓状态(
                {
                    "金币": 800_000, "圣水": 1_400_000, "识别成功": True,
                    "储罐参考上限": {"金币": 2_000_000, "圣水": 1_500_000},
                },
                阈值比例=90,
            )
            self.assertTrue(夜态["圣水满仓"])
            self.assertFalse(夜态["金币满仓"])
            self.assertTrue(夜态["任一满仓"])
            self.assertFalse(夜态["双满仓"])

    def test_rc238_直读资源栏最大储量_整行圣水按钮_托管派工与夜世界防滞留_技能自学习(self):
        """rc238 综合回归：
        1. 点击右上角资源栏直读「最大储量」精确上限（主/夜世界完全独立，不被粗略进度条覆盖）；
        2. 城墙「选择整行」3 按钮居中排版（x=404/486 均 < 528）正确读出左右金/水费用与右侧圣水按钮；
        3. 开启 24h 账号托管时即使为「大号」也允许派工人/实验室，且仍严禁花宝石；
        4. 夜世界满仓且 0 空闲建筑大师时，若主世界未满，托管决策与出海门禁自动跳过夜世界；
        5. 英雄/兵种技能接入知识库（装备差异化时机）与战绩闭环自学习。
        """
        import numpy as np
        from types import SimpleNamespace
        from 数据库.任务数据库 import 任务数据库, 玩家设置
        from 模块 import 账号模式, 托管决策脑
        from 模块.学习 import 技能学习
        from 模块.运行节流与复盘 import (
            校准单世界储罐容量,
            直读资源栏最大储量,
            解析资源栏储量弹窗,
        )
        from 任务流程.升级城墙 import 城墙升级任务

        # 1) 资源栏弹窗 OCR 解析（实机原样：最大储量：+ 22 500 000）
        模拟弹窗ocr = [
            [[[560, 52], [635, 52], [635, 72], [560, 72]], "最大储量：", 0.99],
            [[[660, 52], [760, 52], [760, 72], [660, 72]], "22 500 000", 0.98],
            [[[555, 115], [628, 115], [628, 135], [555, 135]], "宝库中：", 0.98],
            [[[670, 115], [755, 115], [755, 135], [670, 135]], "5200000", 0.98],
        ]
        解析 = 解析资源栏储量弹窗(模拟弹窗ocr)
        self.assertEqual(解析["最大储量"], 22_500_000)
        self.assertEqual(解析["宝库中"], 5_200_000)

        # 直读资源栏最大储量：主世界与夜世界完全独立存储，且实测值不被粗略进度条反推覆盖
        with tempfile.TemporaryDirectory() as 临时目录:
            db = 任务数据库(str(Path(临时目录) / "rc238.db"))
            日志 = []
            假图 = np.zeros((215, 375, 3), dtype=np.uint8)
            调用序 = {"n": 0}
            点击列表 = []

            def _假点击(x, y, 延时=100, 是否精确点击=True):
                点击列表.append((x, y))
                return True

            主世界序列 = [
                ([[[560, 52], [635, 52], [635, 72], [560, 72]], "最大储量：", 0.99],
                 [[[660, 52], [760, 52], [760, 72], [660, 72]], "22 500 000", 0.98]),
                ([[[560, 92], [635, 92], [635, 112], [560, 112]], "最大储量：", 0.99],
                 [[[660, 92], [760, 92], [760, 112], [660, 112]], "22 500 000", 0.98]),
                ([[[590, 134], [660, 134], [660, 154], [590, 154]], "最大储量：", 0.99],
                 [[[710, 134], [785, 134], [785, 154], [710, 154]], "260 000", 0.98]),
            ]
            夜世界序列 = [
                ([[[560, 52], [635, 52], [635, 72], [560, 72]], "最大储量：", 0.99],
                 [[[660, 52], [760, 52], [760, 72], [660, 72]], "1 500 000", 0.98]),
                ([[[560, 92], [635, 92], [635, 112], [560, 112]], "最大储量：", 0.99],
                 [[[660, 92], [760, 92], [760, 112], [660, 112]], "1 500 000", 0.98]),
            ]
            当前序列 = {"items": 主世界序列}

            def _假ocr(_img):
                idx = 调用序["n"]
                调用序["n"] += 1
                return list(当前序列["items"][idx % len(当前序列["items"])]), 0.01

            ctx = SimpleNamespace(
                数据库=db,
                op=SimpleNamespace(获取屏幕图像cv=lambda *a, **k: 假图),
                点击已确认安全按钮=_假点击,
                脚本延时=lambda _ms: None,
                置脚本状态=日志.append,
            )
            主限 = 直读资源栏最大储量(ctx, "主世界", 强制=True, ocr引擎=_假ocr)
            self.assertEqual(主限["金币"], 22_500_000)
            self.assertEqual(主限["圣水"], 22_500_000)
            self.assertEqual(主限["黑油"], 260_000)

            当前序列["items"] = 夜世界序列
            调用序["n"] = 0
            夜限 = 直读资源栏最大储量(ctx, "夜世界", 强制=True, ocr引擎=_假ocr)
            self.assertEqual(夜限["金币"], 1_500_000)
            self.assertEqual(夜限["圣水"], 1_500_000)

            档案 = db.获取最新完整状态().状态数据["储罐容量档案"]
            self.assertEqual(档案["主世界"]["金币"]["上限"], 22_500_000)
            self.assertEqual(档案["主世界"]["金币"]["来源"], "资源栏实测")
            self.assertEqual(档案["夜世界"]["金币"]["上限"], 1_500_000)
            self.assertEqual(档案["夜世界"]["金币"]["来源"], "资源栏实测")

            # 粗略进度条估算（18M）不能覆盖已实测的 22.5M！
            校准后, 有变 = 校准单世界储罐容量(
                "主世界",
                {"金币": 11_000_000, "圣水": 16_827_258, "识别成功": True, "金币进度条占比": 0.61, "圣水进度条占比": 0.877},
                档案["主世界"],
            )
            self.assertFalse(有变)
            self.assertEqual(校准后["金币"]["上限"], 22_500_000)
            self.assertEqual(校准后["圣水"]["上限"], 22_500_000)

        # 2) 城墙「选择整行」3 按钮居中布局（实机 x=404 金币 / x=486 圣水）必须同时读出左右双币与圣水点击点
        墙任务 = 城墙升级任务.__new__(城墙升级任务)
        整行ocr = [
            [[[360, 388], [430, 388], [430, 412], [360, 412]], "城墙（9级）", 0.99],
            [[[372, 418], [436, 418], [436, 442], [372, 442]], "9200000", 0.99],
            [[[454, 418], [518, 418], [518, 442], [454, 442]], "9200000", 0.99],
            [[[285, 488], [345, 488], [345, 512], [285, 512]], "整排旋转", 0.99],
            [[[382, 488], [422, 488], [422, 512], [382, 512]], "升级", 0.99],
            [[[468, 488], [508, 488], [508, 512], [468, 512]], "升级", 0.99],
        ]
        金费, 水费 = 墙任务.解析城墙升级费用(整行ocr)
        self.assertEqual(金费, 9_200_000)
        self.assertEqual(水费, 9_200_000)
        行态 = 墙任务.解析城墙状态(整行ocr, 当前金币=1_255_265, 当前圣水=16_827_258)
        self.assertEqual(行态["状态"], "可升级")

        # 3) 大号显式开启 24h 账号托管时允许派工人，但依然严禁花宝石
        大号托管设置 = 玩家设置(账号模式=账号模式.大号, 是否开启账号托管=True)
        self.assertTrue(账号模式.允许托管派工人(账号模式.大号, 大号托管设置))
        self.assertFalse(账号模式.可以花宝石(账号模式.大号, "买工人小屋"))
        大号不托管 = 玩家设置(账号模式=账号模式.大号, 是否开启账号托管=False)
        self.assertFalse(账号模式.允许托管派工人(账号模式.大号, 大号不托管))

        # 4) 托管决策脑同时感知主/夜世界：夜世界满仓+0大师且主世界未满 → 明确建议跳过夜世界
        with tempfile.TemporaryDirectory() as 临时目录:
            决策 = 托管决策脑.生成本轮托管决策(
                家乡资源={"金币": 2_000_000, "圣水": 5_000_000, "识别成功": True, "储罐参考上限": {"金币": 22_500_000, "圣水": 22_500_000}},
                工人状态={"空闲工人": 6, "工人总数": 6},
                夜世界资源={"金币": 1_500_000, "圣水": 1_500_000, "识别成功": True, "储罐参考上限": {"金币": 1_500_000, "圣水": 1_500_000}},
                夜世界工人状态={"空闲": 0, "总数": 2},
                设置=大号托管设置,
                根目录=临时目录,
            )
            self.assertFalse(决策["资源满仓"])
            self.assertTrue(决策["夜世界双满仓"])
            self.assertTrue(决策["跳过夜世界"])

        # 5) 英雄/兵种技能知识库接入与战绩闭环自学习
        女皇巨箭 = 技能学习.计算主世界英雄技能参数("弓箭女皇", "知识库均衡", 装备列表=["巨型箭矢", "隐身药瓶"])
        女皇常规 = 技能学习.计算主世界英雄技能参数("弓箭女皇", "知识库均衡", 装备列表=["隐身药瓶", "弓箭手玩偶"])
        self.assertLess(女皇巨箭["最长秒"], 女皇常规["最长秒"])
        self.assertGreater(女皇巨箭["血量阈值"], 0.90)

        with tempfile.TemporaryDirectory() as 临时目录:
            db = 任务数据库(str(Path(临时目录) / "skill.db"))
            # 模拟主世界三套技能策略各打 4 场，验证自动收敛到高星方案
            for 策略, 星 in (("知识库均衡", 2), ("提前核心爆发", 3), ("残血保命续航", 1)):
                for _ in range(技能学习.默认试打场次):
                    技能学习.记录技能战果(db, "主世界", 策略, 星数=星, 摧毁率=星 * 33.0)
            收敛 = 技能学习.选择本场策略(db, "主世界")
            self.assertEqual(收敛["阶段"], "已收敛")
            self.assertEqual(收敛["策略"], "提前核心爆发")


if __name__ == "__main__":
    unittest.main()
