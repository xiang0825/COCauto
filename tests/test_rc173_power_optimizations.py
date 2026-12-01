import os
import queue
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
from PySide6.QtWidgets import QApplication

from 任务流程.主世界打鱼.等待战斗结束并回营 import 等待战斗结束并回营任务
from 数据库.任务数据库 import 任务数据库, 机器人设置
from 核心.ADB屏幕 import ADB屏幕
from 模块.ADB设备操作类 import ADB设备操作类
from 模块.运行节流与复盘 import (
    低频在线状态缓存秒,
    低频前台包名缓存秒,
    战斗等待截图间隔秒,
    待命截图间隔秒,
    解析ADB节流配置,
    解析截图节流配置,
)
from 线程 import 自动化机器人 as 自动化机器人模块
from 线程.自动化机器人 import 自动化机器人


def _确保QApp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _构造纯色图(值: int = 10) -> np.ndarray:
    return np.full((600, 800, 3), 值, dtype=np.uint8)


class 主世界战斗等待降频与同帧去重测试(unittest.TestCase):
    def test_主世界等待战斗结束对同一缓存帧不重复匹配且新帧正常回营(self):
        当前单调 = [100.0]

        class _假设备(ADB设备操作类):
            def __init__(self):
                self.参考宽度 = 800
                self.参考高度 = 600
                self.截图次数 = 0

            def 获取屏幕图像cv(self, *args, **kwargs):
                self.截图次数 += 1
                return _构造纯色图(self.截图次数 * 20)

        设备 = _假设备()
        屏幕 = ADB屏幕(设备)
        场景记录: list[str] = []

        def 设置场景(场景: str):
            场景记录.append(场景)
            屏幕.设置截图节流场景(场景)

        延时列表: list[int] = []

        def 假延时(毫秒: int):
            延时列表.append(int(毫秒))
            当前单调[0] += 毫秒 / 1000.0

        页面识别次数 = [0]
        模板匹配次数 = [0]
        ocr次数 = [0]

        class _假页面识别器:
            def _红色放弃按钮分数(self, _图):
                return 0.0

            def _战斗倒计时分数(self, _图):
                return 0.0

            def 识别(self, _图, 战斗中=False):
                页面识别次数[0] += 1
                if 设备.截图次数 >= 2:
                    return SimpleNamespace(页面="战斗结算", 可信度=0.95, 世界="主世界", 依据=())
                return SimpleNamespace(页面="未知", 可信度=0.2, 世界="主世界", 依据=())

            def 定位结算回营按钮(self, _图, 允许单帧战斗信号=False):
                return (400, 520) if 设备.截图次数 >= 2 else None

        假识别器 = _假页面识别器()

        def 假模板匹配(_图, _模板, 相似度阈值=0.8):
            模板匹配次数[0] += 1
            if 设备.截图次数 >= 2:
                return True, (400, 520), 0.92
            return False, (0, 0), 0.10

        def 假OCR(_图, use_cls=False):
            ocr次数[0] += 1
            return [], None

        上下文 = SimpleNamespace(
            op=屏幕,
            停止事件=threading.Event(),
            置脚本状态=Mock(),
            保活心跳=Mock(),
            设置运行节流场景=设置场景,
            _运行节流场景="活跃",
            _获取点击页面识别器=lambda: 假识别器,
            脚本延时=假延时,
            点击已确认安全按钮=Mock(return_value=True),
            清除战斗结算保护状态=Mock(),
            _已确认进入战斗=True,
            _战斗中=True,
            _启动时已有战斗=False,
            _回营模板连续命中=0,
            页面恢复失败=False,
        )

        任务 = 等待战斗结束并回营任务.__new__(等待战斗结束并回营任务)
        任务.上下文 = 上下文
        任务.模板识别 = SimpleNamespace(执行匹配=假模板匹配)
        任务.ocr引擎 = 假OCR
        # 故意把等待轮询设为 700ms（短于 2.2s 战斗等待缓存），验证同帧去重拦截了重复识别。
        任务._战斗等待轮询间隔毫秒 = 700
        任务._同帧跳过轮询间隔毫秒 = 700
        任务.记录战斗结果 = Mock(return_value=True)
        任务.等待主界面就绪 = Mock(return_value=True)

        with patch("time.monotonic", side_effect=lambda: 当前单调[0]), \
             patch("任务流程.主世界打鱼.等待战斗结束并回营.time.monotonic", side_effect=lambda: 当前单调[0]), \
             patch("任务流程.主世界打鱼.等待战斗结束并回营.time.time", side_effect=lambda: 当前单调[0]), \
             patch("任务流程.主世界打鱼.等待战斗结束并回营.检测游戏登录状态任务._检测断线弹窗", return_value=(False, None)):
            self.assertTrue(任务.等待回营地按钮出现(上下文))

        # 进入“战斗等待”低频模式，结算点击切“确认点击”，退出恢复“活跃”
        self.assertEqual(场景记录[0], "战斗等待")
        self.assertIn("确认点击", 场景记录)
        self.assertEqual(场景记录[-1], "活跃")
        # 2.2s 缓存内多次轮询（0.7s + 0.7s + 0.7s + 0.7s = 2.8s），第 1 帧只匹配 1 次，
        # 第 2 帧命中回营后再强制拍第 3 帧最终复核；模板匹配总共只有 2 次（不会因同帧重复触发）。
        self.assertEqual(设备.截图次数, 3)
        self.assertEqual(模板匹配次数[0], 2)
        self.assertEqual(ocr次数[0], 0)
        self.assertGreaterEqual(len(延时列表), 3)
        上下文.点击已确认安全按钮.assert_called_once_with(400, 520)
        self.assertGreaterEqual(上下文.保活心跳.call_count, 3)

    def test_战斗等待默认截图间隔与轮询间隔落在省电区间(self):
        规范场景, 截图间隔, _ = 解析截图节流配置("战斗等待")
        self.assertEqual(规范场景, "低频")
        self.assertAlmostEqual(截图间隔, 战斗等待截图间隔秒)
        self.assertGreaterEqual(截图间隔, 2.0)
        self.assertLessEqual(截图间隔, 2.5)
        self.assertGreaterEqual(等待战斗结束并回营任务._战斗等待轮询间隔毫秒, 2000)


class ADB低频缓存与子进程减负测试(unittest.TestCase):
    def _创建设备(self, 序列号: str = "127.0.0.1:5555", adb路径: str | None = None):
        if adb路径 is None:
            默认路径 = "/Applications/BlueStacks.app/Contents/MacOS/hd-adb"
            adb路径 = 默认路径 if Path(默认路径).is_file() else sys.executable
        调用记录: list[list[str]] = []

        def 假runner(命令, *args, **kwargs):
            调用记录.append(list(命令))
            参数 = list(命令)
            if "devices" in 参数:
                return subprocess.CompletedProcess(
                    参数, 0,
                    stdout=f"List of devices attached\n{序列号}\tdevice product:bluestacks model:BlueStacks\n",
                    stderr="",
                )
            if "top-resumed" in 参数:
                return subprocess.CompletedProcess(
                    参数, 0,
                    stdout="topResumedActivity=ActivityRecord{1 u0 com.supercell.clashofclans/.GameApp t1}\n",
                    stderr="",
                )
            if "screencap" in 参数:
                import cv2
                ok, buf = cv2.imencode(".png", _构造纯色图(42))
                assert ok
                return subprocess.CompletedProcess(参数, 0, stdout=buf.tobytes(), stderr=b"")
            return subprocess.CompletedProcess(参数, 0, stdout="", stderr="")

        设备 = ADB设备操作类(
            adb路径=adb路径,
            设备序列号=序列号,
            runner=假runner,
            自动检测路径=False,
            启用截图测速=False,
        )
        设备._截图使用PNG = True
        设备.设置目标包名("com.supercell.clashofclans")
        return 设备, 调用记录

    def test_低频等待态缓存显著减少hd_adb子进程且切换活跃立即刷新(self):
        当前单调 = [500.0]
        设备, 调用记录 = self._创建设备()
        屏幕 = ADB屏幕(设备)

        with patch("time.monotonic", side_effect=lambda: 当前单调[0]), \
             patch("模块.ADB设备操作类.time.monotonic", side_effect=lambda: 当前单调[0]), \
             patch.object(设备, "_检查主机内存预算", return_value=None):
            # 1. 进入“安全待命”低频场景：截图间隔 2.5s、前台缓存 3.0s、在线缓存 8.0s
            间隔 = 屏幕.设置截图节流场景("安全待命")
            self.assertAlmostEqual(间隔, 待命截图间隔秒)
            self.assertEqual(设备._当前节流场景, "低频")
            self.assertAlmostEqual(设备._前台包名缓存有效秒数, 低频前台包名缓存秒)
            self.assertAlmostEqual(设备._在线状态缓存有效秒数, 低频在线状态缓存秒)

            # 首次截图（触发 1 次 devices + 1 次 screencap）+ 首次前台查询（触发 1 次 dumpsys）
            屏幕.获取屏幕图像cv()
            self.assertEqual(设备.获取当前前台包名(), "com.supercell.clashofclans")
            首次devices数 = sum(1 for c in 调用记录 if "devices" in c)
            首次screencap数 = sum(1 for c in 调用记录 if "screencap" in c)
            首次dumpsys数 = sum(1 for c in 调用记录 if "top-resumed" in c)
            self.assertEqual(首次devices数, 1)
            self.assertEqual(首次screencap数, 1)
            self.assertEqual(首次dumpsys数, 1)

            # 2. 低频等待期内（+1.5s）多次轮询截图、前台包名与在线确认：0 新增子进程！
            当前单调[0] += 1.5
            for _ in range(4):
                屏幕.获取屏幕图像cv()
                self.assertEqual(设备.获取当前前台包名(), "com.supercell.clashofclans")
                self.assertEqual(设备.确认在线().序列号, "127.0.0.1:5555")

            self.assertEqual(sum(1 for c in 调用记录 if "devices" in c), 1)
            self.assertEqual(sum(1 for c in 调用记录 if "screencap" in c), 1)
            self.assertEqual(sum(1 for c in 调用记录 if "top-resumed" in c), 1)

            # 3. 缓存过期后（再 +2.0s，总计 +3.5s > 3.0s）自动刷新截图与前台查询
            当前单调[0] += 2.0
            屏幕.获取屏幕图像cv()
            self.assertEqual(设备.获取当前前台包名(), "com.supercell.clashofclans")
            self.assertEqual(sum(1 for c in 调用记录 if "screencap" in c), 2)
            self.assertEqual(sum(1 for c in 调用记录 if "top-resumed" in c), 2)
            # 刚拿到新截图，在线状态仍在 8s 缓存内，不重复拉起 devices
            self.assertEqual(设备.确认在线().序列号, "127.0.0.1:5555")
            self.assertEqual(sum(1 for c in 调用记录 if "devices" in c), 1)

            # 4. 切换回“确认点击”（活跃场景）：旧缓存立即失效，立刻刷新截图、前台和在线检查
            恢复间隔 = 屏幕.设置截图节流场景("确认点击")
            self.assertAlmostEqual(恢复间隔, 0.50)
            self.assertEqual(设备._当前节流场景, "活跃")
            屏幕.获取屏幕图像cv()
            self.assertEqual(设备.获取当前前台包名(), "com.supercell.clashofclans")
            self.assertEqual(设备.确认在线().序列号, "127.0.0.1:5555")
            self.assertEqual(sum(1 for c in 调用记录 if "screencap" in c), 3)
            self.assertEqual(sum(1 for c in 调用记录 if "top-resumed" in c), 3)
            self.assertEqual(sum(1 for c in 调用记录 if "devices" in c), 2)

    def test_解析ADB节流配置区分活跃与低频场景(self):
        self.assertEqual(解析ADB节流配置("下兵")[0], "活跃")
        self.assertEqual(解析ADB节流配置("确认点击")[0], "活跃")
        for 场景 in ("战斗等待", "满仓待机", "安全待命", "自动休息"):
            规范, 前台秒, 在线秒, 内存秒 = 解析ADB节流配置(场景)
            self.assertEqual(规范, "低频")
            self.assertGreater(前台秒, 1.0)
            self.assertGreater(在线秒, 0.0)
            self.assertGreater(内存秒, 2.0)

    def test_MuMu路径前台查询保持原有独立语义(self):
        设备, _ = self._创建设备(序列号="127.0.0.1:16416", adb路径=sys.executable)
        self.assertTrue(设备._是MuMu连接())
        设备.设置节流场景("安全待命")
        with patch.object(设备, "_获取MuMu焦点包名", side_effect=["com.supercell.clashofclans", "com.android.launcher3"]) as 模拟MuMu:
            self.assertEqual(设备.获取当前前台包名(), "com.supercell.clashofclans")
            self.assertEqual(设备.获取当前前台包名(), "com.android.launcher3")
            self.assertEqual(模拟MuMu.call_count, 2)


class 自动休息窗口与UI测试(unittest.TestCase):
    def _创建机器人与上下文(self, 设置: 机器人设置):
        数据库 = SimpleNamespace(获取机器人设置=lambda _标志: 设置)
        机器人 = 自动化机器人("bot_rest", queue.Queue(), 数据库, queue.Queue())
        机器人.停止事件.clear()
        机器人.继续事件.set()
        机器人._自动休息等待步长秒 = 1.0

        场景记录: list[str] = []
        状态日志: list[str] = []
        上下文 = SimpleNamespace(
            设置=设置,
            _战斗中=False,
            _已确认进入战斗=False,
            _运行节流场景="活跃",
            _任务计划长时间等待=False,
            _长时等待说明="",
            设置运行节流场景=lambda s: (场景记录.append(s), setattr(上下文, "_运行节流场景", s)),
            释放识别模型=Mock(),
            保活心跳=Mock(),
            置脚本状态=lambda 文本, *_a, **_k: 状态日志.append(str(文本)),
        )
        return 机器人, 上下文, 场景记录, 状态日志

    def test_默认关闭与战斗中不触发自动休息(self):
        设置 = 机器人设置()
        self.assertFalse(设置.启用自动休息)
        self.assertEqual(设置.连续运行休息分钟, 90)
        self.assertEqual(设置.单次休息分钟, 10)

        机器人, 上下文, 场景记录, 状态日志 = self._创建机器人与上下文(设置)
        机器人._自动休息连续工作起始时间 = 100.0
        with patch.object(自动化机器人模块, "_自动休息单调时间", return_value=100.0 + 120 * 60):
            self.assertFalse(机器人._检查并执行自动休息(上下文))
        self.assertEqual(场景记录, [])
        self.assertEqual(状态日志, [])

        # 开启但在战斗中绝不打断
        设置.启用自动休息 = True
        上下文._战斗中 = True
        with patch.object(自动化机器人模块, "_自动休息单调时间", return_value=100.0 + 120 * 60):
            self.assertFalse(机器人._检查并执行自动休息(上下文))
        self.assertEqual(场景记录, [])
        上下文.释放识别模型.assert_not_called()

    def test_达到连续运行时长后进入自动休息并续心跳且结束后重置计时(self):
        设置 = 机器人设置(启用自动休息=True, 连续运行休息分钟=10, 单次休息分钟=2)
        机器人, 上下文, 场景记录, 状态日志 = self._创建机器人与上下文(设置)
        当前时间 = [1000.0]
        机器人._自动休息连续工作起始时间 = 1000.0

        # 未到 10 分钟不触发
        当前时间[0] = 1000.0 + 9 * 60
        with patch.object(自动化机器人模块, "_自动休息单调时间", side_effect=lambda: 当前时间[0]):
            self.assertFalse(机器人._检查并执行自动休息(上下文))

        # 达到 10 分钟后触发 2 分钟自动休息
        当前时间[0] = 1000.0 + 10 * 60

        def 假wait(timeout=None):
            当前时间[0] += 30.0
            return False

        with patch.object(自动化机器人模块, "_自动休息单调时间", side_effect=lambda: 当前时间[0]), \
             patch.object(机器人.停止事件, "wait", side_effect=假wait), \
             patch.object(机器人, "续期心跳", wraps=机器人.续期心跳) as 模拟续期:
            self.assertTrue(机器人._检查并执行自动休息(上下文, 来源="主世界战局间隙"))

        # 低频进入与恢复、模型释放、心跳续期、状态文本、重置计时
        self.assertEqual(场景记录[0], "自动休息")
        self.assertEqual(场景记录[-1], "活跃")
        上下文.释放识别模型.assert_called_once()
        self.assertGreaterEqual(模拟续期.call_count, 4)
        self.assertGreaterEqual(上下文.保活心跳.call_count, 4)
        self.assertTrue(any("自动休息中，剩余 2 分钟" in 文 for 文 in 状态日志))
        self.assertTrue(any("自动休息中，剩余 1 分钟" in 文 for 文 in 状态日志))
        self.assertTrue(any("自动休息结束" in 文 for 文 in 状态日志))
        self.assertAlmostEqual(机器人._自动休息连续工作起始时间, 当前时间[0])

        # 重置计时后再次检查（仅过去 1 分钟），不会重复触发
        当前时间[0] += 60.0
        with patch.object(自动化机器人模块, "_自动休息单调时间", side_effect=lambda: 当前时间[0]):
            self.assertFalse(机器人._检查并执行自动休息(上下文))

    def test_自动休息期间收到停止事件立即退出(self):
        设置 = 机器人设置(启用自动休息=True, 连续运行休息分钟=10, 单次休息分钟=15)
        机器人, 上下文, 场景记录, 状态日志 = self._创建机器人与上下文(设置)
        当前时间 = [1000.0 + 11 * 60]
        机器人._自动休息连续工作起始时间 = 1000.0

        def 首次等待即触发停止(timeout=None):
            机器人.停止事件.set()
            return True

        with patch.object(自动化机器人模块, "_自动休息单调时间", side_effect=lambda: 当前时间[0]), \
             patch.object(机器人.停止事件, "wait", side_effect=首次等待即触发停止):
            self.assertFalse(机器人._检查并执行自动休息(上下文))

        self.assertEqual(场景记录[0], "自动休息")
        self.assertEqual(场景记录[-1], "活跃")
        self.assertTrue(any("收到停止请求" in 文 for 文 in 状态日志))

    def test_自动休息配置持久化与高级设置Qt界面正常渲染保存(self):
        with tempfile.TemporaryDirectory() as 临时目录:
            数据库路径 = os.path.join(临时目录, "test_rest.db")
            数据库 = 任务数据库(数据库路径)
            原始 = 机器人设置(启用自动休息=True, 连续运行休息分钟=120, 单次休息分钟=15)
            数据库.保存机器人设置("bot1", 原始)
            读回 = 数据库.获取机器人设置("bot1")
            self.assertTrue(读回.启用自动休息)
            self.assertEqual(读回.连续运行休息分钟, 120)
            self.assertEqual(读回.单次休息分钟, 15)

            # 越界值安全规范化
            越界 = 机器人设置(启用自动休息=True, 连续运行休息分钟=1, 单次休息分钟=999)
            self.assertEqual(越界.连续运行休息分钟, 10)
            self.assertEqual(越界.单次休息分钟, 180)

        # Qt 高级设置窗口 adv_general 页渲染与保存
        _确保QApp()
        from 界面.高级设置 import 高级设置窗口

        当前设置 = 机器人设置()

        class _假计划:
            def __init__(self):
                self.设置 = 当前设置

            def 保存外部修改(self, 修改函数):
                try:
                    修改函数(self.设置)
                except Exception as e:
                    return str(e)
                return None

        假计划 = _假计划()
        假上下文 = SimpleNamespace(控制器=SimpleNamespace(数据库=None))
        窗口 = 高级设置窗口(
            假上下文, 假计划, "rc173",
            切换主题=lambda: None,
            检查更新=lambda: None,
        )
        窗口.连接页.载入 = lambda: None
        try:
            窗口.载入()
            窗口.打开页("adv_general")
            常规页 = 窗口.页面["adv_general"]
            编辑器 = 常规页.表单.编辑器
            self.assertIn("启用自动休息", 编辑器)
            self.assertIn("连续运行休息分钟", 编辑器)
            self.assertIn("单次休息分钟", 编辑器)

            编辑器["启用自动休息"].setChecked(True)
            编辑器["连续运行休息分钟"].setText("60")
            编辑器["单次休息分钟"].setText("8")
            self.assertTrue(常规页.保存())
            self.assertTrue(当前设置.启用自动休息)
            self.assertEqual(当前设置.连续运行休息分钟, 60)
            self.assertEqual(当前设置.单次休息分钟, 8)
        finally:
            窗口.close()


if __name__ == "__main__":
    unittest.main()
