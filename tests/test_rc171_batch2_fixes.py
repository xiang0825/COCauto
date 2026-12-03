"""rc171 第 2 批修复回归测试（T5–T8、B1–B3、F1–F2、T10、M3–M5）。"""
from __future__ import annotations

import os
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np


class T5满仓待机断线安全重载测试(unittest.TestCase):
    @staticmethod
    def _创建机器人():
        from 线程.自动化机器人 import 自动化机器人

        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.机器人标志 = "robot_1"
        机器人.停止事件 = threading.Event()
        机器人.停止原因 = ""
        机器人.继续事件 = threading.Event()
        机器人.继续事件.set()
        机器人.记录日志 = Mock()
        机器人.数据库 = SimpleNamespace(
            获取机器人设置=Mock(return_value=SimpleNamespace(战利品优先级="均衡", 黑油储存上限=500_000))
        )
        return 机器人

    def test_满仓待机遇已视觉确认断线弹窗可安全重载并继续待机(self):
        机器人 = self._创建机器人()
        断线页 = SimpleNamespace(页面="断线弹窗", 世界="未知", 可信度=0.98)
        主页 = SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.85)
        页面序列 = iter([断线页, 主页])
        延时次数 = 0

        def 待机延时(_毫秒):
            nonlocal 延时次数
            延时次数 += 1
            if 延时次数 >= 2:
                机器人.停止事件.set()

        上下文 = SimpleNamespace(
            停止事件=机器人.停止事件,
            页面恢复失败=False,
            _战斗中=False,
            _待命恢复世界="主世界",
            识别点击画面=Mock(side_effect=lambda **_kw: next(页面序列)),
            置脚本状态=Mock(),
            脚本延时=Mock(side_effect=待机延时),
            安全重启游戏应用=Mock(),
        )
        检测登录 = Mock()
        检测登录.执行.return_value = True

        self.assertFalse(机器人._满仓待机并监测断线(上下文, 检测登录))
        检测登录.执行.assert_called_once_with(首次登录=False, 仅恢复连接=True)
        上下文.安全重启游戏应用.assert_not_called()
        self.assertFalse(上下文.页面恢复失败)
        self.assertTrue(
            any("已安全重载并复核回到主世界主页" in c.args[0] for c in 上下文.置脚本状态.call_args_list)
        )

    def test_满仓待机遇非断线弹窗仍严格只读拦截(self):
        机器人 = self._创建机器人()
        卡片弹窗 = SimpleNamespace(页面="选择卡片弹窗", 世界="未知", 可信度=0.97)
        延时次数 = 0

        def 待机延时(_毫秒):
            nonlocal 延时次数
            延时次数 += 1
            if 延时次数 >= 2:
                机器人.停止事件.set()

        上下文 = SimpleNamespace(
            停止事件=机器人.停止事件,
            页面恢复失败=False,
            _待命恢复世界="主世界",
            识别点击画面=Mock(return_value=卡片弹窗),
            置脚本状态=Mock(),
            脚本延时=Mock(side_effect=待机延时),
        )
        检测登录 = Mock()

        self.assertFalse(机器人._满仓待机并监测断线(上下文, 检测登录))
        检测登录.执行.assert_not_called()


class T6结算回营动态定位与滑动窗放宽测试(unittest.TestCase):
    def test_结算页主定位缺失时OCR动态定位回营且拦截宝石词(self):
        from 任务流程.夜世界.夜世界打鱼.等待回营或第二场战斗 import 等待回营或第二次战斗

        图 = np.zeros((600, 800, 3), dtype=np.uint8)
        识别器 = SimpleNamespace(
            识别=Mock(return_value=SimpleNamespace(页面="战斗结算", 可信度=0.94)),
            定位结算回营按钮=Mock(return_value=None),
            _红色放弃按钮分数=Mock(return_value=0.0),
            _战斗星级奖励视觉分数=Mock(return_value=0.0),
        )
        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=图)),
            _获取点击页面识别器=Mock(return_value=识别器),
            置脚本状态=Mock(),
        )
        任务 = 等待回营或第二次战斗.__new__(等待回营或第二次战斗)
        任务.上下文 = 上下文
        任务.允许单帧战斗信号 = True
        任务.模板识别 = SimpleNamespace(执行匹配=Mock(return_value=(False, None, 0.0)))
        任务.ocr引擎 = Mock(
            side_effect=[
                ([([[10, 80], [90, 80], [90, 110], [10, 110]], "回营", 0.96)], None),
            ]
        )

        结果 = 任务._捕获已确认结算画面()
        self.assertIsNotNone(结果)
        _, 坐标 = 结果
        self.assertEqual(坐标[0], 50)
        self.assertGreaterEqual(坐标[1], 440)

        # 含宝石/商店危险词时拒绝定位
        任务.ocr引擎 = Mock(
            return_value=([([[10, 80], [90, 80], [90, 110], [10, 110]], "回营 宝石", 0.96)], None)
        )
        self.assertIsNone(任务._动态定位结算回营按钮(图, 识别器))

    def test_主页滑动窗口每小时上限5次且超限仍保护(self):
        from 线程.自动化机器人 import 自动化机器人

        机器人 = 自动化机器人.__new__(自动化机器人)
        self.assertEqual(机器人.安全待命自动恢复窗口秒, 3600.0)
        self.assertEqual(机器人.安全待命自动恢复窗口次数, 5)
        上下文 = SimpleNamespace()
        for 序号 in range(1, 6):
            self.assertEqual(机器人._记录安全待命自动恢复(上下文), 序号)
        self.assertEqual(
            机器人._安全待命窗口内自动恢复次数(上下文),
            机器人._安全待命自动恢复窗口上限(),
        )


class T7主世界下兵与登录等待心跳保活测试(unittest.TestCase):
    def test_主世界下兵循环定期续心跳且真卡死仍触发超时(self):
        from 任务流程.主世界打鱼.进攻 import 进攻任务
        from 线程.自动化机器人 import 自动化机器人

        保活调用 = []
        上下文 = SimpleNamespace(
            停止事件=threading.Event(),
            保活心跳=Mock(side_effect=lambda 说明, 超时秒=60.0: 保活调用.append((说明, 超时秒))),
            识别点击画面=Mock(
                side_effect=[
                    SimpleNamespace(页面="未知"),
                    SimpleNamespace(页面="战斗中"),
                ]
            ),
            置脚本状态=Mock(),
        )
        任务 = 进攻任务.__new__(进攻任务)
        self.assertEqual(任务.等待战斗画面确认(上下文, 超时秒=5.0), "战斗中")
        self.assertGreaterEqual(len(保活调用), 2)

        # 真卡死不续心跳时监控仍能发现超时
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.机器人标志 = "robot_1"
        机器人.停止事件 = threading.Event()
        机器人.继续事件 = threading.Event()
        机器人.继续事件.set()
        机器人._最近心跳续期 = None
        机器人.数据库 = SimpleNamespace(
            读取最后日志=Mock(
                return_value=SimpleNamespace(
                    日志内容="旧心跳",
                    记录时间=time.time() - 120.0,
                    下次超时=time.time() - 60.0,
                )
            )
        )
        超时, 说明 = 机器人.检查超时()
        self.assertTrue(超时)
        self.assertIn("超过阈值", 说明)

    def test_登录等待循环调用保活心跳且超时窗口不低于60秒(self):
        from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务

        保活调用 = []
        图 = np.zeros((600, 800, 3), dtype=np.uint8)
        停止事件 = threading.Event()

        def 延时后停止(_ms):
            if len(保活调用) >= 1:
                停止事件.set()

        上下文 = SimpleNamespace(
            停止事件=停止事件,
            页面恢复失败=False,
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=图), 设备=None),
            设置=SimpleNamespace(部落冲突包名="com.supercell.clashofclans"),
            保活心跳=Mock(side_effect=lambda 说明, 超时秒=60.0: 保活调用.append((说明, 超时秒))),
            置脚本状态=Mock(),
            脚本延时=Mock(side_effect=延时后停止),
        )
        任务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
        任务.上下文 = 上下文
        任务.第一次检测游戏登录 = True
        任务._断线弹窗恢复次数 = 0
        任务._前台状态已记录 = False

        with patch("任务流程.检测游戏登录状态.模板匹配引擎"), \
                patch("任务流程.检测游戏登录状态.页面识别器") as mock_rec:
            mock_rec.return_value.识别.return_value = SimpleNamespace(
                页面="系统维护", 世界="未知", 可信度=0.98
            )
            任务.执行(首次登录=False)

        self.assertGreaterEqual(len(保活调用), 1)
        self.assertGreaterEqual(保活调用[0][1], 60.0)


class T8满仓黑油OCR增强与待机抖动容忍测试(unittest.TestCase):
    def test_深紫底色满仓黑油增强识别(self):
        from 任务流程.更新主世界账号资源状态 import 更新家乡资源状态任务

        # 构造深紫底色黑油条（BGR 深紫 + 白色数字区）
        黑油图 = np.full((56, 210, 3), (70, 20, 60), dtype=np.uint8)
        cv2.putText(黑油图, "500000", (70, 38), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)

        任务 = 更新家乡资源状态任务.__new__(更新家乡资源状态任务)
        任务.ocr引擎 = Mock(return_value=([("500 000", 0.96)], None))
        候选图 = 任务._提取黑油高对比图像(黑油图)
        self.assertGreaterEqual(len(候选图), 2)
        self.assertEqual(任务._识别黑油增强(黑油图), 500_000)

    def test_满仓待机单次黑油读0抖动不锁死待机(self):
        from 线程.自动化机器人 import 自动化机器人

        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.机器人标志 = "robot_1"
        机器人.停止事件 = threading.Event()
        机器人.停止原因 = ""
        机器人.继续事件 = threading.Event()
        机器人.继续事件.set()
        机器人.数据库 = SimpleNamespace(
            获取机器人设置=Mock(return_value=SimpleNamespace(战利品优先级="均衡", 黑油储存上限=500_000))
        )

        主页 = SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.88)
        上下文 = SimpleNamespace(
            停止事件=机器人.停止事件,
            页面恢复失败=False,
            _待命恢复世界="主世界",
            _最近资源识别成功=False,
            _最近资源识别结果={
                "金币": 20_000_000,
                "圣水": 20_000_000,
                "黑油": 0,
                "识别成功": False,
                "识别错误": "无刷墙/升级消耗记录下黑油大幅负跳变，已复读并标记待校准",
            },
            识别点击画面=Mock(return_value=主页),
            数据库=SimpleNamespace(
                获取最新完整状态=Mock(
                    return_value=SimpleNamespace(
                        状态数据={
                            "家乡资源": {
                                "金币": 31_000_000,
                                "圣水": 31_000_000,
                                "黑油": 500_000,
                                "识别成功": True,
                            }
                        }
                    )
                ),
                获取近期家乡资源峰值=Mock(
                    return_value={"金币": 31_000_000, "圣水": 31_000_000, "黑油": 500_000}
                ),
            ),
            置脚本状态=Mock(),
            脚本延时=Mock(),
        )
        with patch("线程.自动化机器人.更新家乡资源状态任务") as mock_upd:
            mock_upd.return_value.执行.return_value = False
            # 金水已从 31M 降到 20M，虽黑油 OCR 抖动读 0，仍应降级复核并立即退出待机恢复刷资源
            self.assertTrue(机器人._满仓待机并监测断线(上下文, Mock()))


class B1主世界开场重置结算视觉时间测试(unittest.TestCase):
    def test_主世界开场调用重置结算后战斗复核状态(self):
        from 任务流程.主世界打鱼.进攻 import 进攻任务

        图 = np.zeros((600, 800, 3), dtype=np.uint8)
        上下文 = SimpleNamespace(
            停止事件=threading.Event(),
            页面恢复失败=False,
            _本场结算视觉时间=time.monotonic(),
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=图)),
            置脚本状态=Mock(),
        )

        def 重置():
            上下文._本场结算视觉时间 = 0.0

        上下文._重置结算后战斗复核状态 = Mock(side_effect=重置)
        任务 = 进攻任务.__new__(进攻任务)
        任务.上下文 = 上下文
        任务.模板识别 = Mock()
        任务.检测器 = SimpleNamespace(检测=Mock(return_value=[]))
        任务.检查当前配兵 = Mock(return_value=[])
        任务.整理自动配兵清单 = Mock(return_value=[])
        任务._记录本场阵容 = Mock()
        任务.筛选有效目标 = Mock(return_value=[])
        任务.选择集中进攻目标 = Mock(return_value=[])

        任务.执行()
        上下文._重置结算后战斗复核状态.assert_called_once()
        self.assertEqual(上下文._本场结算视觉时间, 0.0)


class B2停止事件即时中断等待测试(unittest.TestCase):
    def test_搜索与回营与都城突袭收到停止事件立即退出(self):
        from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务
        from 任务流程.主世界打鱼.等待战斗结束并回营 import 等待战斗结束并回营任务
        from 任务流程.日常.都城突袭 import 都城突袭任务

        停止事件 = threading.Event()
        停止事件.set()
        上下文 = SimpleNamespace(
            停止事件=停止事件,
            机器人标志="robot_1",
            数据库=SimpleNamespace(
                获取机器人设置=Mock(return_value=SimpleNamespace(是否快速刷资源=False))
            ),
            置脚本状态=Mock(),
            脚本延时=Mock(),
            识别点击画面=Mock(),
            op=SimpleNamespace(获取屏幕图像cv=Mock()),
        )
        t0 = time.monotonic()
        self.assertFalse(搜索目标敌人任务.等待搜索失效后自然回营(上下文, 最长等待秒=60.0))
        self.assertLess(time.monotonic() - t0, 0.5)

        回营任务 = 等待战斗结束并回营任务.__new__(等待战斗结束并回营任务)
        回营任务.上下文 = 上下文
        t0 = time.monotonic()
        self.assertFalse(回营任务.执行())
        self.assertLess(time.monotonic() - t0, 0.5)

        都城 = 都城突袭任务.__new__(都城突袭任务)
        都城.上下文 = 上下文
        都城.参数 = {"战斗最长秒": 60, "结算轮询毫秒": 2000}
        都城.已停止 = Mock(return_value=True)
        t0 = time.monotonic()
        self.assertTrue(都城._等待结算并回营())
        self.assertLess(time.monotonic() - t0, 0.5)


class B3搜索按钮不可用瞬态恢复与真回营快退测试(unittest.TestCase):
    def test_瞬态不可用重试恢复(self):
        from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务

        图 = np.zeros((600, 800, 3), dtype=np.uint8)
        上下文 = SimpleNamespace(
            停止事件=threading.Event(),
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=图)),
            置脚本状态=Mock(),
            脚本延时=Mock(),
            识别点击画面=Mock(return_value=SimpleNamespace(页面="未知", 世界="未知", 可信度=0.0)),
            推进剧情引导=Mock(),
            点击已确认搜索按钮=Mock(return_value=True),
        )
        任务 = 搜索目标敌人任务.__new__(搜索目标敌人任务)
        任务.模板识别 = Mock()
        任务._等待下一场画面变化 = Mock(return_value=True)
        任务._计算稳定区域指纹 = Mock(return_value=b"fp")

        with patch("任务流程.主世界打鱼.搜索敌人.搜索页面识别器.查找下一个按钮") as mock_find, \
                patch("任务流程.主世界打鱼.搜索敌人.搜索页面识别器.按钮证据可信", return_value=True):
            mock_find.side_effect = [
                (False, (0, 0), "无按钮", 0.0),
                (True, (720, 440), "模板+OCR", 0.95),
            ]
            self.assertTrue(任务.点击下一个按钮(上下文))
        上下文.点击已确认搜索按钮.assert_called_once_with(720, 440)

    def test_真已回营两帧快速退出不死等(self):
        from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务

        主页 = SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.86)
        上下文 = SimpleNamespace(
            停止事件=threading.Event(),
            置脚本状态=Mock(),
            脚本延时=Mock(),
            识别点击画面=Mock(return_value=主页),
        )
        self.assertTrue(搜索目标敌人任务.等待搜索失效后自然回营(上下文, 最长等待秒=180.0))
        self.assertEqual(上下文.识别点击画面.call_count, 3)


class F1采集器HUD禁区过滤测试(unittest.TestCase):
    def test_HUD禁区内坐标被跳过合法坐标正常点击(self):
        from 任务流程.收集资源 import 收集资源任务

        图 = np.zeros((600, 800, 3), dtype=np.uint8)
        点击记录 = []
        上下文 = SimpleNamespace(
            游戏内拉远视距=Mock(),
            脚本延时=Mock(),
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=图)),
            置脚本状态=Mock(),
            点击=Mock(side_effect=lambda x, y, *_a, **_kw: 点击记录.append((x, y)) or True),
        )
        任务 = 收集资源任务.__new__(收集资源任务)
        任务.上下文 = 上下文
        任务.检测器 = SimpleNamespace(
            检测=Mock(
                return_value=[
                    # 位于右上角资源 HUD 禁区内，必须跳过
                    {"类别名称": "金矿", "置信度": 0.95, "裁剪坐标": (680, 10, 760, 60)},
                    # 位于地图中央合法区域，正常点击
                    {"类别名称": "金矿", "置信度": 0.90, "裁剪坐标": (380, 280, 420, 320)},
                    # 暗黑重油钻井合法区域
                    {"类别名称": "暗黑重油钻井", "置信度": 0.88, "裁剪坐标": (300, 240, 340, 280)},
                ]
            )
        )
        self.assertTrue(任务.执行())
        self.assertEqual(点击记录, [(400, 300), (320, 260)])


class F2与T10夜世界入口与英雄技能线程测试(unittest.TestCase):
    def test_夜世界打开进攻页面已进入战斗过渡直接成功(self):
        from 任务流程.夜世界.夜世界打鱼.打开进攻页面任务 import 打开进攻页面

        上下文 = SimpleNamespace(
            页面恢复失败=False,
            识别点击画面=Mock(return_value=SimpleNamespace(页面="战斗过渡", 可信度=0.90)),
            点击=Mock(),
            置脚本状态=Mock(),
            脚本延时=Mock(),
        )
        任务 = 打开进攻页面.__new__(打开进攻页面)
        任务.上下文 = 上下文
        self.assertTrue(任务.执行())
        上下文.点击.assert_not_called()

    def test_战斗结束已确认后夜世界英雄技能线程静默退出不再点击(self):
        from 任务流程.夜世界.夜世界打鱼.下兵 import 下兵

        上下文 = SimpleNamespace(
            _战斗结束已确认=True,
            _战斗中=False,
            停止事件=threading.Event(),
            点击=Mock(),
            置脚本状态=Mock(),
        )
        任务 = 下兵.__new__(下兵)
        任务.上下文 = 上下文
        with patch("任务流程.夜世界.夜世界打鱼.下兵.random.randint", return_value=0):
            任务.启动后台放英雄技能()
            线程 = getattr(上下文, "英雄技能线程", None)
            if 线程 is not None:
                线程.join(timeout=2.0)
        上下文.点击.assert_not_called()


class M3数据库夜世界去重与WAL测试(unittest.TestCase):
    def test_夜世界快照去重与资源历史上限与WAL开启(self):
        from 数据库.任务数据库 import 任务数据库, 历史状态最大保留条数

        with tempfile.TemporaryDirectory() as 临时目录:
            路径 = os.path.join(临时目录, "test_m3.db")
            库 = 任务数据库(路径)
            for i in range(5):
                库.更新状态("robot_1", "夜世界战斗学习", {"场次": i})
                库.更新状态("robot_1", "夜世界战斗胜率", {"胜率": i * 10})

            with sqlite3.connect(路径) as conn:
                学习数 = conn.execute(
                    "SELECT COUNT(*) FROM 运行时状态 WHERE 状态类型 = '夜世界战斗学习'"
                ).fetchone()[0]
                胜率数 = conn.execute(
                    "SELECT COUNT(*) FROM 运行时状态 WHERE 状态类型 = '夜世界战斗胜率'"
                ).fetchone()[0]
                模式 = conn.execute("PRAGMA journal_mode").fetchone()[0]

            self.assertEqual(学习数, 1)
            self.assertEqual(胜率数, 1)
            self.assertEqual(str(模式).lower(), "wal")

            # 验证资源历史上限维护（仅保留最近 N 条，不删库文件）
            with patch.dict(历史状态最大保留条数, {"家乡资源": 3}):
                for i in range(6):
                    库.更新状态("robot_1", "家乡资源", {"金币": i * 1000})
            with sqlite3.connect(路径) as conn:
                资源条数 = conn.execute(
                    "SELECT COUNT(*) FROM 运行时状态 WHERE 状态类型 = '家乡资源'"
                ).fetchone()[0]
            self.assertEqual(资源条数, 3)
            self.assertTrue(os.path.isfile(路径))


class M4截图上限停写与日志多份备份测试(unittest.TestCase):
    def test_待命现场与奖励宝箱达上限停写且不删旧图(self):
        from 任务流程.主世界打鱼.奖励宝箱 import _保存截图
        from 任务流程.夜世界.夜世界打鱼.现场截图 import 保存夜世界现场截图

        图 = np.zeros((40, 40, 3), dtype=np.uint8)
        with tempfile.TemporaryDirectory() as 临时目录:
            宝箱目录 = Path(临时目录) / "奖励宝箱"
            宝箱目录.mkdir()
            (宝箱目录 / "old_1.png").write_bytes(b"old1")
            (宝箱目录 / "old_2.png").write_bytes(b"old2")
            self.assertFalse(_保存截图(图, "step1", 目录=宝箱目录, 最大留图数=2))
            self.assertEqual(sorted(p.name for p in 宝箱目录.glob("*.png")), ["old_1.png", "old_2.png"])

            待命目录 = Path(临时目录) / "待命现场"
            待命目录.mkdir()
            for i in range(3):
                (待命目录 / f"night_old_{i}.png").write_bytes(b"old")
            上下文 = SimpleNamespace(置脚本状态=Mock())
            self.assertIsNone(
                保存夜世界现场截图(上下文, "测试", 图, 截图目录=待命目录, 最大留图数=3)
            )
            self.assertEqual(len(list(待命目录.glob("*.png"))), 3)

    def test_日志轮转保留最近3份历史备份(self):
        from 数据库.任务数据库 import 任务数据库
        from 数据库.日志轮转 import 导出并清空任务日志

        with tempfile.TemporaryDirectory() as 临时目录:
            目录 = Path(临时目录)
            库路径 = 目录 / "任务系统.db"
            库 = 任务数据库(str(库路径))
            for 会话 in range(1, 5):
                库.记录日志("robot_1", f"会话{会话}", 0)
                导出并清空任务日志(库路径)

            备份列表 = sorted(p.name for p in 目录.glob("上次日志*.jsonl"))
            self.assertEqual(
                备份列表,
                ["上次日志.bak.jsonl", "上次日志.bak2.jsonl", "上次日志.bak3.jsonl"],
            )
            self.assertIn("会话4", (目录 / "上次日志.bak.jsonl").read_text(encoding="utf-8"))
            self.assertIn("会话3", (目录 / "上次日志.bak2.jsonl").read_text(encoding="utf-8"))
            self.assertIn("会话2", (目录 / "上次日志.bak3.jsonl").read_text(encoding="utf-8"))


class M5日志视图防重复重建与不可见跳过测试(unittest.TestCase):
    def test_内容未变不重复调用setHtml内容变化正常刷新(self):
        from dataclasses import replace
        from PySide6.QtWidgets import QApplication
        from 应用.日志模型 import 渲染结果
        from 界面.主题 import 深色
        from 界面.日志视图 import 日志视图

        _app = QApplication.instance() or QApplication([])
        色1 = 深色
        色2 = replace(深色)  # 不同实例但同配色内容
        视图 = 日志视图(色1)
        条目1 = SimpleNamespace(时间戳=100.0, 时间文本="12:00:00", 内容="搜索目标完成", 级别="信息", 重复次数=1)
        结果1 = 渲染结果(条目=(条目1,), 模式="全部", 过滤后数量=1, 异常数量=0, 总数量=1)

        with patch.object(视图, "setHtml", wraps=视图.setHtml) as mock_html:
            视图.显示(结果1, 色1)
            视图.显示(结果1, 色2)  # 内容未变且配色相同，不应重绘
            self.assertEqual(mock_html.call_count, 1)

            条目2 = SimpleNamespace(时间戳=101.0, 时间文本="12:00:01", 内容="开始进攻", 级别="信息", 重复次数=1)
            结果2 = 渲染结果(条目=(条目1, 条目2), 模式="全部", 过滤后数量=2, 异常数量=0, 总数量=2)
            视图.显示(结果2, 色1)
            # rc180 P4：末尾追加走增量（不再整表 setHtml），内容照常刷新。
            self.assertEqual(mock_html.call_count, 1)
            self.assertIn("开始进攻", 视图.toPlainText())

            # 隐藏状态跳过刷新，重新显示后补刷
            视图.show()
            视图.hide()
            条目3 = SimpleNamespace(时间戳=102.0, 时间文本="12:00:02", 内容="回营完成", 级别="信息", 重复次数=1)
            结果3 = 渲染结果(条目=(条目1, 条目2, 条目3), 模式="全部", 过滤后数量=3, 异常数量=0, 总数量=3)
            视图.显示(结果3, 色1)
            self.assertEqual(mock_html.call_count, 1)
            self.assertNotIn("回营完成", 视图.toPlainText())
            视图.show()
            self.assertEqual(mock_html.call_count, 1)
            self.assertIn("回营完成", 视图.toPlainText())


if __name__ == "__main__":
    unittest.main()
