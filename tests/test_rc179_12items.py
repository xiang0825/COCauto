"""rc179 12 项优化专项单元测试（覆盖建议 #3/#4/#5/#7/#8/#9/#10/#12 与 F6/F7/F9/F10）。"""
from __future__ import annotations

import json
import os
import queue
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from 数据库.任务数据库 import 任务数据库, 机器人设置
from 任务流程.建造菜单公共 import (
    建造菜单公共Mixin,
    写入满墙记忆,
    满墙记忆是否有效,
    清除满墙记忆,
    读取满墙记忆,
)
from 任务流程.升级城墙 import 城墙升级任务
from 任务流程.夜世界.升级夜世界城墙 import 升级夜世界城墙任务
from 任务流程.夜世界.夜世界打鱼.下兵 import 下兵 as 夜世界下兵任务
from 任务流程.基础任务框架 import 任务上下文
from 模块.ADB设备操作类 import ADB设备操作类
from 应用 import 问题包
import 线程.自动化机器人 as 自动化机器人模块
from 线程.自动化机器人 import 自动化机器人


def _造最小上下文(db=None):
    日志 = []
    ctx = SimpleNamespace(
        机器人标志="robot_1",
        数据库=db,
        停止事件=threading.Event(),
        置脚本状态=lambda 文本, *a, **k: 日志.append(str(文本)),
        保活心跳=mock.Mock(),
        脚本延时=mock.Mock(),
        点击=mock.Mock(return_value=True),
        页面恢复失败=False,
        刷墙安全中止=False,
        _宝石保护已触发=False,
        _内存保护已触发=False,
        _任务计划等待原因="",
        任务计划等待秒=0.0,
        设置=机器人设置(),
        日志=日志,
    )
    return ctx


class TestItem3And12BuildMenuAndWallUpgrade(unittest.TestCase):
    def test_12_主夜世界刷墙均继承建造菜单公共Mixin(self):
        self.assertTrue(issubclass(城墙升级任务, 建造菜单公共Mixin))
        self.assertTrue(issubclass(升级夜世界城墙任务, 建造菜单公共Mixin))
        # 共享关闭 X 定位与危险词排除右侧商店 HUD
        ocr = [
            ([[760, 10], [790, 10], [790, 35], [760, 35]], "X", 0.99),
            ([[730, 300], [790, 300], [790, 340], [730, 340]], "商店", 0.95),
        ]
        self.assertEqual(城墙升级任务._查找建造菜单关闭X(ocr), (775, 22))
        self.assertEqual(升级夜世界城墙任务._查找建造菜单关闭X(ocr), (775, 22))
        self.assertIsNone(升级夜世界城墙任务._包含危险词(ocr))
        弹窗宝石 = [([[300, 260], [420, 260], [420, 290], [300, 290]], "使用宝石补足", 0.98)]
        self.assertIsNotNone(升级夜世界城墙任务._包含危险词(弹窗宝石))

    def test_3_主世界刷墙只用满仓达标货币(self):
        # 仅允许金币时，即使圣水足够也不跨用圣水
        res = 城墙升级任务.选择可安全使用的升级资源(
            当前金币=1_000_000,
            当前圣水=9_000_000,
            金币费用=2_000_000,
            圣水费用=2_000_000,
            有金币按钮=True,
            有圣水按钮=True,
            允许资源=("金币",),
        )
        self.assertIsNone(res)
        res2 = 城墙升级任务.选择可安全使用的升级资源(
            当前金币=5_000_000,
            当前圣水=9_000_000,
            金币费用=2_000_000,
            圣水费用=2_000_000,
            有金币按钮=True,
            有圣水按钮=True,
            允许资源=("金币",),
        )
        self.assertEqual(res2, "金币")

    def test_3_夜世界刷墙余额为0或不足时拒绝点击(self):
        ctx = _造最小上下文()
        任务 = 升级夜世界城墙任务(ctx, 优先货币="金币")
        ocr = [
            ([[420, 410], [490, 410], [490, 435], [420, 435]], "金币 500000", 0.98),
            ([[430, 500], [490, 500], [490, 530], [430, 530]], "升级", 0.98),
        ]
        # 余额为 0 也必须拒绝，不能跳过校验
        self.assertIsNone(
            任务._定位夜世界城墙安全升级按钮(ocr, 优先货币="金币", 当前资源={"金币": 0, "圣水": 9_000_000})
        )
        # 余额不足也拒绝
        self.assertIsNone(
            任务._定位夜世界城墙安全升级按钮(ocr, 优先货币="金币", 当前资源={"金币": 499_999, "圣水": 9_000_000})
        )

    def test_3_满墙24小时记忆有效期与自动恢复(self):
        with tempfile.TemporaryDirectory() as d:
            db = 任务数据库(os.path.join(d, "t.db"))
            t0 = 1_700_000_000.0
            写入满墙记忆(db, "robot_1", 大厅等级=9, 配置指纹="cfg1", 资源上限指纹={"金币": 4_000_000}, 当前时间=t0)
            记忆 = 读取满墙记忆(db, "robot_1")
            有效, _ = 满墙记忆是否有效(记忆, 大厅等级=9, 配置指纹="cfg1", 资源上限指纹={"金币": 4_000_000}, 当前时间=t0 + 3600)
            self.assertTrue(有效)
            # 超 24 小时自动恢复
            有效2, _ = 满墙记忆是否有效(记忆, 大厅等级=9, 配置指纹="cfg1", 资源上限指纹={"金币": 4_000_000}, 当前时间=t0 + 24 * 3600 + 1)
            self.assertFalse(有效2)
            # 大厅等级变化自动恢复
            有效3, _ = 满墙记忆是否有效(记忆, 大厅等级=10, 配置指纹="cfg1", 资源上限指纹={"金币": 4_000_000}, 当前时间=t0 + 60)
            self.assertFalse(有效3)
            # 配置变化自动恢复
            有效4, _ = 满墙记忆是否有效(记忆, 大厅等级=9, 配置指纹="cfg2", 资源上限指纹={"金币": 4_000_000}, 当前时间=t0 + 60)
            self.assertFalse(有效4)
            # 清除后失效
            清除满墙记忆(db, "robot_1")
            有效5, _ = 满墙记忆是否有效(读取满墙记忆(db, "robot_1"), 大厅等级=9, 当前时间=t0 + 60)
            self.assertFalse(有效5)

    def test_3_夜世界刷墙OCR为空或异常不写24h记忆_有效扫完无墙才写(self):
        菜单页 = [
            ([[610, 80], [720, 80], [720, 105], [610, 105]], "升级建筑", 0.99),
            ([[610, 150], [720, 150], [720, 175], [610, 175]], "双管加农炮", 0.98),
        ]

        # 1) 滚动后 OCR 返回空 -> 不写入 24h 无墙记忆
        with tempfile.TemporaryDirectory() as d:
            db = 任务数据库(os.path.join(d, "t1.db"))
            ctx = _造最小上下文(db)
            任务 = 升级夜世界城墙任务(ctx, 优先货币="金币")
            with mock.patch.object(任务, "_确认夜世界主页", return_value=True), \
                 mock.patch.object(任务, "_检查建筑大师空闲", return_value=True), \
                 mock.patch.object(任务, "建造菜单已确认打开", return_value=True), \
                 mock.patch.object(任务, "_快速滑动建造菜单"), \
                 mock.patch.object(任务, "_关闭建造菜单"), \
                 mock.patch.object(任务, "_识别建造菜单", side_effect=[菜单页, []]):
                self.assertFalse(任务.执行())
            self.assertFalse(任务.未找到城墙)
            self.assertIsNone(读取满墙记忆(db, "robot_1", 状态键="夜世界满墙记忆"))

        # 2) 滚动后 OCR 抛异常 -> 不写入 24h 无墙记忆
        with tempfile.TemporaryDirectory() as d:
            db = 任务数据库(os.path.join(d, "t2.db"))
            ctx = _造最小上下文(db)
            任务 = 升级夜世界城墙任务(ctx, 优先货币="金币")
            with mock.patch.object(任务, "_确认夜世界主页", return_value=True), \
                 mock.patch.object(任务, "_检查建筑大师空闲", return_value=True), \
                 mock.patch.object(任务, "建造菜单已确认打开", return_value=True), \
                 mock.patch.object(任务, "_快速滑动建造菜单"), \
                 mock.patch.object(任务, "_关闭建造菜单"), \
                 mock.patch.object(任务, "_识别建造菜单", side_effect=[菜单页, RuntimeError("ocr boom")]):
                self.assertFalse(任务.执行())
            self.assertFalse(任务.未找到城墙)
            self.assertIsNone(读取满墙记忆(db, "robot_1", 状态键="夜世界满墙记忆"))

        # 3) OCR 非空且扫到底（内容不再变化）无城墙 -> 写入 24h 无墙记忆
        with tempfile.TemporaryDirectory() as d:
            db = 任务数据库(os.path.join(d, "t3.db"))
            ctx = _造最小上下文(db)
            任务 = 升级夜世界城墙任务(ctx, 优先货币="金币", 大厅等级=9)
            with mock.patch.object(任务, "_确认夜世界主页", return_value=True), \
                 mock.patch.object(任务, "_检查建筑大师空闲", return_value=True), \
                 mock.patch.object(任务, "建造菜单已确认打开", return_value=True), \
                 mock.patch.object(任务, "_快速滑动建造菜单"), \
                 mock.patch.object(任务, "_关闭建造菜单"), \
                 mock.patch.object(任务, "_识别建造菜单", side_effect=[菜单页, 菜单页]):
                self.assertFalse(任务.执行())
            self.assertTrue(任务.未找到城墙)
            记忆 = 读取满墙记忆(db, "robot_1", 状态键="夜世界满墙记忆")
            self.assertIsNotNone(记忆)
            self.assertEqual(记忆.get("大厅等级"), 9)


class TestItem4And5WaitAndRest(unittest.TestCase):
    def test_4_防空跑等待自适应区间与满仓待机节流(self):
        with tempfile.TemporaryDirectory() as d:
            db = 任务数据库(os.path.join(d, "t.db"))
            ctx = _造最小上下文(db)
            # 无墙/24h记忆 -> 1800s；无空闲工人 -> 1200s；默认 -> 900s
            self.assertEqual(自动化机器人._计算夜世界防空跑等待秒(ctx, 未找到城墙=True), 1800.0)
            self.assertEqual(自动化机器人._计算夜世界防空跑等待秒(ctx, 无可用建筑大师=True), 1200.0)
            self.assertEqual(自动化机器人._计算夜世界防空跑等待秒(ctx), 900.0)
            # 建筑大师剩余时间在 900~1800 内按实际值，超出则钳位
            db.更新状态("robot_1", "夜世界建筑大师剩余秒", 1350)
            self.assertEqual(自动化机器人._计算夜世界防空跑等待秒(ctx), 1350.0)
            db.更新状态("robot_1", "夜世界建筑大师剩余秒", 300)
            self.assertEqual(自动化机器人._计算夜世界防空跑等待秒(ctx), 900.0)
            db.更新状态("robot_1", "夜世界建筑大师剩余秒", 5000)
            self.assertEqual(自动化机器人._计算夜世界防空跑等待秒(ctx), 1800.0)

            # 满仓待机节流 + 心跳续期 + 停止事件立即响应
            bot = 自动化机器人("robot_1", queue.Queue(), db, queue.Queue())
            bot.停止事件.clear()
            bot._防空跑等待步长秒 = 0.05
            场景列表 = []
            ctx.设置运行节流场景 = lambda s: 场景列表.append(s)
            ctx._运行节流场景 = "活跃"
            现在 = [100.0]

            def 假wait(timeout=None):
                现在[0] += float(timeout or 0.0)
                if 现在[0] >= 100.15:
                    bot.停止事件.set()
                    return True
                return False

            with mock.patch.object(自动化机器人模块, "_安全待命单调时间", side_effect=lambda: 现在[0]), \
                 mock.patch.object(bot.停止事件, "wait", side_effect=假wait), \
                 mock.patch.object(bot, "续期心跳") as 续期:
                完成 = bot._防空跑满仓待机等待(ctx, 900.0)
            self.assertFalse(完成)
            self.assertEqual(场景列表[0], "满仓待机")
            self.assertEqual(场景列表[-1], "活跃")
            self.assertTrue(续期.called)
            self.assertTrue(ctx.保活心跳.called)

    def test_5_自动休息结束后复核在线与安全主页及断线重连(self):
        with tempfile.TemporaryDirectory() as d:
            db = 任务数据库(os.path.join(d, "t.db"))
            bot = 自动化机器人("robot_1", queue.Queue(), db, queue.Queue())
            # 1) 在线且安全主页 -> 通过
            ctx = _造最小上下文(db)
            ctx.设备 = SimpleNamespace(确认在线=mock.Mock(return_value=True))
            ctx.识别点击画面 = mock.Mock(
                return_value=SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.88)
            )
            self.assertTrue(bot._自动休息结束后复核在线与安全主页(ctx))
            self.assertFalse(ctx.页面恢复失败)

            # 2) ADB 离线 -> 标记页面恢复失败
            ctx2 = _造最小上下文(db)
            ctx2.设备 = SimpleNamespace(确认在线=mock.Mock(return_value=False))
            self.assertFalse(bot._自动休息结束后复核在线与安全主页(ctx2))
            self.assertTrue(ctx2.页面恢复失败)

            # 3) 断线弹窗 -> 安全重连后回到夜世界主页 -> 通过
            ctx3 = _造最小上下文(db)
            ctx3.设备 = SimpleNamespace(确认在线=mock.Mock(return_value=True))
            ctx3.识别点击画面 = mock.Mock(
                side_effect=[
                    SimpleNamespace(页面="断线弹窗", 世界="未知", 可信度=0.95),
                    SimpleNamespace(页面="夜世界主页", 世界="夜世界", 可信度=0.82),
                ]
            )
            假登录 = SimpleNamespace(执行=mock.Mock(return_value=True))
            self.assertTrue(bot._自动休息结束后复核在线与安全主页(ctx3, 检测登录=假登录))
            假登录.执行.assert_called_once()
            self.assertFalse(ctx3.页面恢复失败)


class TestItem7And8DeployMemoryAndVersionStats(unittest.TestCase):
    def test_7_夜世界清仓方向记忆与成功率排序保留兜底(self):
        ctx = _造最小上下文()
        任务 = 夜世界下兵任务(ctx)
        # 方向 2 成功率高，方向 0 失败两次
        任务._记录方向投放结果(0, False)
        任务._记录方向投放结果(0, False)
        任务._记录方向投放结果(2, True)
        任务._记录方向投放结果(2, True)
        任务._记录方向投放结果(3, True)
        顺序 = 任务._排序清仓方向(首选方向=1)
        # 本场首选方向 1 最前，其次最近成功方向 3，然后高成功率方向 2，失败方向 0 垫底，且保留全部方向兜底
        self.assertEqual(len(顺序), len(任务.可下兵点))
        self.assertEqual(set(顺序), set(range(len(任务.可下兵点))))
        self.assertEqual(顺序[0], 1)
        self.assertEqual(顺序[1], 3)
        self.assertLess(顺序.index(2), 顺序.index(0))

    def test_8_按版本号累计三星率与平均摧毁率复用单行快照(self):
        with tempfile.TemporaryDirectory() as d:
            db = 任务数据库(os.path.join(d, "t.db"))
            db.更新版本战斗统计("robot_1", 版本号="rc178 · 1234abcd", 世界="主世界", 星数=3, 摧毁率=100)
            db.更新版本战斗统计("robot_1", 版本号="rc178", 世界="主世界", 星数=2, 摧毁率=80)
            db.更新版本战斗统计("robot_1", 版本号="rc179", 世界="夜世界", 星数=3, 摧毁率=100)
            统计 = db.获取版本战斗统计("robot_1")
            self.assertIn("rc178", 统计)
            self.assertIn("rc179", 统计)
            self.assertEqual(统计["rc178"]["主世界"]["场次"], 2)
            self.assertEqual(统计["rc178"]["主世界"]["三星率"], 50.0)
            self.assertEqual(统计["rc178"]["主世界"]["平均摧毁率"], 90.0)
            self.assertEqual(统计["rc179"]["夜世界"]["三星率"], 100.0)
            # 确认运行时状态表里该状态类型只有单行（不膨胀）
            with db._获取连接() as conn:
                行数 = conn.execute(
                    "SELECT COUNT(*) FROM 运行时状态 WHERE 机器人标志=? AND 状态类型=?",
                    ("robot_1", "版本战斗统计"),
                ).fetchone()[0]
            self.assertEqual(行数, 1)


class TestItemF6IssueBundle(unittest.TestCase):
    def test_F6_问题包包含前后2分钟日志与脱敏DB片段及截图(self):
        with tempfile.TemporaryDirectory() as d:
            根 = Path(d)
            db_dir = 根 / "数据库"
            db_dir.mkdir()
            db = 任务数据库(str(db_dir / "任务系统.db"))
            设置 = 机器人设置(
                官方API令牌="eyJ_SUPER_SECRET_TOKEN_123456789",
                ADB设备序列号="127.0.0.1:5555",
            )
            db.保存机器人设置("robot_1", 设置)
            db.更新状态("robot_1", "过夜运行看板", {"待命次数": 2, "恢复已用": 1, "恢复上限": 5, "恢复剩余": 4})

            中心 = 1_700_000_500.0
            with db._获取连接() as conn:
                conn.execute(
                    "INSERT INTO 任务日志 (机器人标志, 日志内容, 记录时间, 下次超时) VALUES (?, ?, ?, ?)",
                    ("robot_1", "窗口内关键日志 token=secret99999999", 中心 - 30, 中心 + 30),
                )
                conn.execute(
                    "INSERT INTO 任务日志 (机器人标志, 日志内容, 记录时间, 下次超时) VALUES (?, ?, ?, ?)",
                    ("robot_1", "窗口外旧日志", 中心 - 600, 中心 - 540),
                )
                conn.commit()
            (db_dir / "上次日志.bak.jsonl").write_text(
                json.dumps({"记录时间": 中心 - 10, "机器人标志": "robot_1", "日志内容": "备份窗口内日志"}, ensure_ascii=False)
                + "\n"
                + json.dumps({"记录时间": 中心 - 500, "机器人标志": "robot_1", "日志内容": "备份窗口外日志"}, ensure_ascii=False)
                + "\n",
                encoding="utf-8",
            )

            假图 = np.zeros((60, 80, 3), dtype=np.uint8)
            zip_path = 问题包.导出问题包(
                db, 根目录=根, 现在=中心, 包含截图=True, 当前截图=假图
            )
            self.assertTrue(zip_path.is_file())
            with zipfile.ZipFile(zip_path, "r") as zf:
                names = set(zf.namelist())
                self.assertIn("日志/前后2分钟日志.txt", names)
                self.assertIn("db片段/数据库关键表片段.json", names)
                self.assertIn("异常现场/当前截图.png", names)
                窗口文本 = zf.read("日志/前后2分钟日志.txt").decode("utf-8")
                self.assertIn("窗口内关键日志", 窗口文本)
                self.assertIn("备份窗口内日志", 窗口文本)
                self.assertNotIn("窗口外旧日志", 窗口文本)
                self.assertNotIn("备份窗口外日志", 窗口文本)
                self.assertNotIn("secret99999999", 窗口文本)
                db片段文本 = zf.read("db片段/数据库关键表片段.json").decode("utf-8")
                self.assertNotIn("eyJ_SUPER_SECRET_TOKEN_123456789", db片段文本)
                self.assertNotIn("127.0.0.1:5555", db片段文本)
                片段 = json.loads(db片段文本)
                self.assertEqual(片段["机器人设置"]["robot_1"]["官方API令牌"], 问题包.已去除)
                self.assertIn("过夜运行看板", 片段["运行时状态"]["robot_1"])

    def test_F6_macOS打包默认输出目录(self):
        with tempfile.TemporaryDirectory() as fake_home:
            with mock.patch("应用.问题包.sys.platform", "darwin"), \
                 mock.patch.object(问题包.sys, "frozen", True, create=True), \
                 mock.patch("应用.问题包.Path.home", return_value=Path(fake_home)):
                目录 = 问题包.默认输出目录()
            self.assertEqual(
                目录,
                Path(fake_home) / "Library" / "Application Support" / "COCauto" / "问题包",
            )
            self.assertTrue(目录.is_dir())


class TestItemF10SafeRestartAndF7Keepalive(unittest.TestCase):
    def test_F10_ADB安全拉起仅在不在前台时am_start且绝不force_stop(self):
        设备 = ADB设备操作类.__new__(ADB设备操作类)
        设备._目标包名 = "com.supercell.clashofclans"
        设备._验证目标 = mock.Mock()
        设备.打开应用 = mock.Mock()
        设备.关闭模拟器中的应用 = mock.Mock()

        # 已在前台 -> 直接返回 False，不调用 打开应用
        设备.获取当前前台包名 = mock.Mock(return_value="com.supercell.clashofclans")
        ok, 原因 = 设备.安全拉起游戏应用()
        self.assertFalse(ok)
        self.assertIn("已在前台", 原因)
        设备.打开应用.assert_not_called()
        设备.关闭模拟器中的应用.assert_not_called()

        # 不在前台 -> 仅调用 打开应用（am start），绝不 force-stop
        设备.获取当前前台包名 = mock.Mock(return_value="com.android.launcher3")
        ok2, 原因2 = 设备.安全拉起游戏应用()
        self.assertTrue(ok2)
        self.assertIn("am start", 原因2)
        设备.打开应用.assert_called_once_with("com.supercell.clashofclans")
        设备.关闭模拟器中的应用.assert_not_called()

    def test_F10_ADB安全拉起前台查询失败或空串返回False且不am_start(self):
        设备 = ADB设备操作类.__new__(ADB设备操作类)
        设备._目标包名 = "com.supercell.clashofclans"
        设备._验证目标 = mock.Mock()
        设备.打开应用 = mock.Mock()

        for 假返回 in ("", "   ", None):
            设备.获取当前前台包名 = mock.Mock(return_value=假返回)
            ok, 原因 = 设备.安全拉起游戏应用()
            self.assertFalse(ok)
            self.assertIn("为空", 原因)
            设备.打开应用.assert_not_called()

        设备.获取当前前台包名 = mock.Mock(side_effect=RuntimeError("adb timeout"))
        ok_err, 原因_err = 设备.安全拉起游戏应用()
        self.assertFalse(ok_err)
        self.assertIn("查询失败", 原因_err)
        设备.打开应用.assert_not_called()

    def test_F10_上下文安全重启游戏应用受保护锁拦截(self):
        ctx = 任务上下文.__new__(任务上下文)
        ctx._宝石保护已触发 = True
        ctx._内存保护已触发 = False
        ctx.置脚本状态 = mock.Mock()
        ctx.设备 = SimpleNamespace(安全拉起游戏应用=mock.Mock(return_value=(True, "ok")))
        self.assertFalse(ctx.安全重启游戏应用())
        ctx.设备.安全拉起游戏应用.assert_not_called()

    def test_F7_防闲置安全缩放仅在确认安全主页且无弹窗时执行(self):
        ctx = 任务上下文.__new__(任务上下文)
        ctx._宝石保护已触发 = False
        ctx._内存保护已触发 = False
        ctx.停止事件 = threading.Event()
        ctx.设备 = SimpleNamespace(游戏内拉远视距=mock.Mock(return_value=True))
        ctx.鼠标 = None

        # 非安全主页 -> 拒绝
        self.assertFalse(
            ctx.防闲置安全缩放(SimpleNamespace(页面="未知页面", 世界="未知", 可信度=0.95))
        )
        # 有弹窗 -> 拒绝
        self.assertFalse(
            ctx.防闲置安全缩放(SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.95, 有弹窗=True))
        )
        # 宝石保护锁 -> 拒绝
        ctx._宝石保护已触发 = True
        self.assertFalse(
            ctx.防闲置安全缩放(SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.95))
        )
        ctx.设备.游戏内拉远视距.assert_not_called()

        # 确认安全主页且无弹窗/无保护锁 -> 执行一次无害缩放
        ctx._宝石保护已触发 = False
        self.assertTrue(
            ctx.防闲置安全缩放(SimpleNamespace(页面="夜世界主页", 世界="夜世界", 可信度=0.88))
        )
        ctx.设备.游戏内拉远视距.assert_called_once_with(次数=1)

    def test_F7_防闲置安全缩放绝不触发单指拖动兜底(self):
        安全主页 = SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.92)
        for 设备替身 in (
            SimpleNamespace(游戏内拉远视距=mock.Mock(return_value=False)),
            SimpleNamespace(游戏内拉远视距=mock.Mock(side_effect=RuntimeError("zoom failed"))),
            None,
        ):
            ctx = 任务上下文.__new__(任务上下文)
            ctx._宝石保护已触发 = False
            ctx._内存保护已触发 = False
            ctx.停止事件 = threading.Event()
            ctx.设备 = 设备替身
            ctx.op = None
            ctx.鼠标 = SimpleNamespace(拖动=mock.Mock(return_value=True))
            self.assertFalse(ctx.防闲置安全缩放(安全主页))
            ctx.鼠标.拖动.assert_not_called()


class TestItem9And10AndF9UiAndDashboard(unittest.TestCase):
    def test_F9_过夜运行看板指标汇总(self):
        with tempfile.TemporaryDirectory() as d:
            db = 任务数据库(os.path.join(d, "t.db"))
            bot = 自动化机器人("robot_1", queue.Queue(), db, queue.Queue())
            bot._本次会话待命次数 = 3
            ctx = _造最小上下文(db)
            ctx._会话OCR总次数 = 20
            ctx._会话OCR失败次数 = 2
            ctx._会话下兵耗时列表 = [12.0, 18.0]
            bot._记录安全待命自动恢复(ctx)
            快照 = bot._更新过夜运行看板(ctx)
            self.assertEqual(快照["待命次数"], 3)
            self.assertEqual(快照["恢复已用"], 1)
            self.assertEqual(快照["恢复上限"], 5)
            self.assertEqual(快照["恢复剩余"], 4)
            self.assertEqual(快照["OCR失败率"], 10.0)
            self.assertEqual(快照["平均下兵耗时秒"], 15.0)
            读回 = db.获取最新完整状态("robot_1").状态数据["过夜运行看板"]
            self.assertEqual(读回["平均下兵耗时秒"], 15.0)

    def test_9_10_F9_UI展示合盖提示与夜世界状态与过夜看板(self):
        try:
            from PySide6.QtCore import QSettings
            from PySide6.QtWidgets import QApplication
        except ImportError:
            self.skipTest("未安装 PySide6")
        app = QApplication.instance() or QApplication([])
        from 应用.控制器 import 应用控制器
        from 界面.主窗口 import 主窗口

        with tempfile.TemporaryDirectory() as d:
            ini = os.path.join(d, "ui.ini")
            db = 任务数据库(os.path.join(d, "t.db"))
            db.更新状态(
                "robot_1",
                "夜世界刷墙防空跑状态",
                {
                    "夜世界满仓自动刷墙": True,
                    "夜世界满仓防空跑": True,
                    "当前状态": "防空跑待机（约20分钟）",
                    "最近结果": "已升级 3 块城墙",
                },
            )
            db.更新状态(
                "robot_1",
                "过夜运行看板",
                {
                    "待命次数": 2,
                    "恢复已用": 1,
                    "恢复上限": 5,
                    "恢复剩余": 4,
                    "OCR失败率": 5.0,
                    "平均下兵耗时秒": 14.5,
                },
            )
            池 = {}

            def 创建(机器人标志, 初始设置=None):
                池[机器人标志] = SimpleNamespace(
                    机器人标志=机器人标志, 当前状态="已停止", 停止原因="未启动",
                    停止=mock.Mock(), 暂停=mock.Mock(), 继续=mock.Mock(),
                )

            监控 = SimpleNamespace(
                机器人池=池, 数据库=db, 创建机器人=创建,
                启动机器人=mock.Mock(), 关闭=mock.Mock(), 运行标志=True,
            )
            控制器 = 应用控制器(监控)
            with mock.patch("界面.主窗口.界面设置", lambda: QSettings(ini, QSettings.IniFormat)), \
                 mock.patch("界面.主窗口.全局快捷键"), \
                 mock.patch("PySide6.QtWidgets.QMessageBox.critical", side_effect=AssertionError), \
                 mock.patch("PySide6.QtWidgets.QMessageBox.warning", side_effect=AssertionError):
                窗口 = 主窗口(控制器, queue.Queue(), "rc179-test")
                with mock.patch.object(窗口, "_检查更新"):
                    窗口.show()
                    窗口.载入()
                    窗口.打开高级设置("adv_general")
                app.processEvents()
                try:
                    # #9 合盖提示
                    self.assertIn("合盖会停止运行", 窗口.运行页.合盖提示标签.text())
                    self.assertIn("合盖会停止运行", 窗口._高级设置.合盖提示标签.text())
                    # #10 夜世界满仓刷墙与防空跑状态
                    夜世界文本 = 窗口.运行页.夜世界状态标签.text()
                    self.assertIn("夜世界满仓刷墙：开", 夜世界文本)
                    self.assertIn("防空跑：开", 夜世界文本)
                    self.assertIn("已升级 3 块城墙", 夜世界文本)
                    # F9 过夜运行看板
                    看板文本 = 窗口.运行页.过夜看板标签.text()
                    self.assertIn("待命 2 次", 看板文本)
                    self.assertIn("恢复额度 1/5（剩 4）", 看板文本)
                    self.assertIn("OCR 失败率 5.0%", 看板文本)
                    self.assertIn("平均下兵 14.5s", 看板文本)
                finally:
                    窗口._关闭中 = True
                    窗口._刷新计时.stop()
                    窗口._日志计时.stop()
                    窗口._历史计时.stop()
                    if 窗口._高级设置 is not None:
                        窗口._高级设置.close()
                    窗口.close()
                    app.processEvents()

    def test_9_合盖提示仅在macOS显示_非Mac平台隐藏(self):
        try:
            from PySide6.QtCore import QSettings
            from PySide6.QtWidgets import QApplication
        except ImportError:
            self.skipTest("未安装 PySide6")
        app = QApplication.instance() or QApplication([])
        from 应用.控制器 import 应用控制器
        from 界面.主窗口 import 主窗口

        for 平台, 期望隐藏 in (("darwin", False), ("win32", True), ("linux", True)):
            with tempfile.TemporaryDirectory() as d:
                ini = os.path.join(d, "ui.ini")
                db = 任务数据库(os.path.join(d, "t.db"))
                池 = {}

                def 创建(机器人标志, 初始设置=None):
                    池[机器人标志] = SimpleNamespace(
                        机器人标志=机器人标志, 当前状态="已停止", 停止原因="未启动",
                        停止=mock.Mock(), 暂停=mock.Mock(), 继续=mock.Mock(),
                    )

                监控 = SimpleNamespace(
                    机器人池=池, 数据库=db, 创建机器人=创建,
                    启动机器人=mock.Mock(), 关闭=mock.Mock(), 运行标志=True,
                )
                控制器 = 应用控制器(监控)
                with mock.patch("界面.页面_运行.sys.platform", 平台), \
                     mock.patch("界面.高级设置.sys.platform", 平台), \
                     mock.patch("界面.主窗口.界面设置", lambda: QSettings(ini, QSettings.IniFormat)), \
                     mock.patch("界面.主窗口.全局快捷键"), \
                     mock.patch("PySide6.QtWidgets.QMessageBox.critical", side_effect=AssertionError), \
                     mock.patch("PySide6.QtWidgets.QMessageBox.warning", side_effect=AssertionError):
                    窗口 = 主窗口(控制器, queue.Queue(), "rc179-test")
                    with mock.patch.object(窗口, "_检查更新"):
                        窗口.show()
                        窗口.载入()
                        窗口.打开高级设置("adv_general")
                    app.processEvents()
                    try:
                        self.assertEqual(窗口.运行页.合盖提示标签.isHidden(), 期望隐藏, f"平台={平台}")
                        self.assertEqual(窗口._高级设置.合盖提示标签.isHidden(), 期望隐藏, f"平台={平台}")
                    finally:
                        窗口._关闭中 = True
                        窗口._刷新计时.stop()
                        窗口._日志计时.stop()
                        窗口._历史计时.stop()
                        if 窗口._高级设置 is not None:
                            窗口._高级设置.close()
                        窗口.close()
                        app.processEvents()


if __name__ == "__main__":
    unittest.main()
