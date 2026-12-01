import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np
from PySide6.QtCore import QAbstractAnimation
from PySide6.QtWidgets import QApplication

from 任务流程.夜世界.夜世界打鱼.等待回营或第二场战斗 import 等待回营或第二次战斗
from 核心.ADB屏幕 import ADB屏幕
from 模块.ADB设备操作类 import ADB设备操作类
from 模块.检测.模板匹配器 import 配置OpenCV线程上限
from 模块.防休眠 import 防休眠控制器
from 界面.单实例 import _获取互斥体, 释放单实例锁
from 界面.方案A部件 import 运行光条
from 界面.高级主题 import 呼吸状态指示灯


def _确保QApp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class T3_节能与去重测试(unittest.TestCase):
    def test_T3_夜世界等待对同一缓存帧不重复触发模板匹配和OCR(self):
        当前单调 = [100.0]

        class _假设备(ADB设备操作类):
            def __init__(self):
                self.参考宽度 = 800
                self.参考高度 = 600
                self.截图次数 = 0

            def 获取屏幕图像cv(self, *args, **kwargs):
                self.截图次数 += 1
                return np.zeros((600, 800, 3), dtype=np.uint8)

        设备 = _假设备()
        屏幕 = ADB屏幕(设备)
        场景记录: list[str] = []

        def 设置场景(场景: str):
            场景记录.append(场景)
            屏幕.设置截图节流场景(场景)

        识别次数 = {"页面": 0, "换兵": 0, "回营": 0}
        延时列表: list[int] = []

        def 假识别画面():
            识别次数["页面"] += 1
            屏幕.获取屏幕图像cv()
            return SimpleNamespace(页面="战斗中", 可信度=0.95)

        def 假延时(毫秒: int):
            延时列表.append(int(毫秒))
            当前单调[0] += 毫秒 / 1000.0

        上下文 = SimpleNamespace(
            op=屏幕,
            停止事件=threading.Event(),
            置脚本状态=Mock(),
            保活心跳=Mock(),
            设置运行节流场景=设置场景,
            识别点击画面=假识别画面,
            脚本延时=假延时,
            页面恢复失败=False,
            _战斗中=True,
        )

        任务 = 等待回营或第二次战斗.__new__(等待回营或第二次战斗)
        任务.上下文 = 上下文
        任务.只等待回营 = False
        任务.是否出现换兵种箭头 = Mock(side_effect=lambda: (识别次数.__setitem__("换兵", 识别次数["换兵"] + 1) or False))
        任务._第二场开始倒计时已出现 = Mock(return_value=False)

        def 假回营():
            识别次数["回营"] += 1
            # 第 2 次真正拿到新帧时回营结束循环
            return 识别次数["回营"] >= 2

        任务.尝试点击回营按钮 = Mock(side_effect=假回营)

        with patch("time.monotonic", side_effect=lambda: 当前单调[0]), \
             patch("任务流程.夜世界.夜世界打鱼.等待回营或第二场战斗.time.time", side_effect=lambda: 当前单调[0]), \
             patch("任务流程.夜世界.夜世界打鱼.等待回营或第二场战斗.停止并等待英雄技能线程", return_value=True):
            self.assertTrue(任务.执行())

        # 进入战斗等待低频模式，退出恢复活跃
        self.assertEqual(场景记录[0], "战斗等待")
        self.assertEqual(场景记录[-1], "活跃")
        # 轮询间隔为 800ms（不再是 50ms），中间有至少 2 次同缓存帧被跳过
        self.assertTrue(all(ms >= 800 for ms in 延时列表))
        self.assertGreaterEqual(len(延时列表), 3)
        # 在 2.0s 低频缓存内，只对 2 张真正的新帧各跑了 1 次页面/换兵/回营匹配
        self.assertEqual(设备.截图次数, 2)
        self.assertEqual(识别次数["页面"], 2)
        self.assertEqual(识别次数["换兵"], 2)
        self.assertEqual(识别次数["回营"], 2)

    def test_T3_窗口隐藏时运行光条与呼吸指示灯自动暂停动画(self):
        _确保QApp()
        光条 = 运行光条()
        指示灯 = 呼吸状态指示灯("待机", 尺寸=14)
        try:
            光条.show()
            指示灯.show()
            光条.设置状态("运行中")
            指示灯.设置状态("运行中")
            self.assertEqual(光条._动画.state(), QAbstractAnimation.Running)
            self.assertEqual(指示灯._动画.state(), QAbstractAnimation.Running)

            # 隐藏后自动停止动画
            光条.hide()
            指示灯.hide()
            self.assertNotEqual(光条._动画.state(), QAbstractAnimation.Running)
            self.assertNotEqual(指示灯._动画.state(), QAbstractAnimation.Running)

            # 重新显示后自动恢复动画
            光条.show()
            指示灯.show()
            self.assertEqual(光条._动画.state(), QAbstractAnimation.Running)
            self.assertEqual(指示灯._动画.state(), QAbstractAnimation.Running)
        finally:
            光条.close()
            指示灯.close()

    def test_T3_OpenCV线程上限配置与环境变量覆盖(self):
        with patch("模块.检测.模板匹配器.cv2.setNumThreads") as 模拟设置:
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("COCAUTO_CV2_THREADS", None)
                self.assertEqual(配置OpenCV线程上限(2), 2)
                模拟设置.assert_called_with(2)
            with patch.dict(os.environ, {"COCAUTO_CV2_THREADS": "1"}):
                self.assertEqual(配置OpenCV线程上限(2), 1)
                模拟设置.assert_called_with(1)

    def test_T3_前台包名缓存有效期1秒且避免重复dumpsys(self):
        设备 = ADB设备操作类(
            adb路径=sys.executable,
            设备序列号="emulator-5554",
            自动检测路径=False,
            启用截图测速=False,
        )
        self.assertGreaterEqual(设备._前台包名缓存有效秒数, 1.0)
        设备._目标包名 = "com.supercell.clashofclans"
        当前单调 = [500.0]
        设备.获取当前前台包名 = Mock(return_value="com.supercell.clashofclans")

        with patch("模块.ADB设备操作类.time.monotonic", side_effect=lambda: 当前单调[0]):
            设备._验证输入前台()
            self.assertEqual(设备.获取当前前台包名.call_count, 1)
            # 0.8s 内命中 1.0s 缓存，不再重复查 dumpsys
            当前单调[0] = 500.8
            设备._验证输入前台()
            self.assertEqual(设备.获取当前前台包名.call_count, 1)
            # 超过 1.0s 后刷新前台包名
            当前单调[0] = 501.2
            设备._验证输入前台()
            self.assertEqual(设备.获取当前前台包名.call_count, 2)


class M1_macOS防休眠测试(unittest.TestCase):
    def test_M1_macOS_caffeinate启动幂等与停止释放(self):
        启动记录 = []

        class _假进程:
            def __init__(self, 命令):
                self.命令 = 命令
                self.已终止 = False
                self.已等待 = False

            def poll(self):
                return 0 if self.已终止 else None

            def terminate(self):
                self.已终止 = True

            def wait(self, timeout=None):
                self.已等待 = True
                return 0

        def _假启动(命令, **_kwargs):
            proc = _假进程(命令)
            启动记录.append(proc)
            return proc

        控制器 = 防休眠控制器(平台名称="darwin", 进程启动器=_假启动)
        self.assertTrue(控制器.平台支持)
        self.assertTrue(控制器.保持唤醒())
        self.assertTrue(控制器.当前已阻止休眠)
        self.assertEqual(len(启动记录), 1)
        self.assertEqual(启动记录[0].命令, ["caffeinate", "-i", "-w", str(os.getpid())])

        # 幂等：重复保持唤醒不再启动第二个 caffeinate
        self.assertTrue(控制器.保持唤醒())
        self.assertEqual(len(启动记录), 1)

        # 允许休眠：礼貌 terminate 并 wait
        self.assertTrue(控制器.允许休眠())
        self.assertFalse(控制器.当前已阻止休眠)
        self.assertTrue(启动记录[0].已终止)
        self.assertTrue(启动记录[0].已等待)

        # 重复允许休眠幂等
        self.assertTrue(控制器.允许休眠())


class M2_非Windows单实例锁测试(unittest.TestCase):
    @unittest.skipIf(sys.platform == "win32", "fcntl.flock 仅用于非 Windows 平台")
    def test_M2_flock第二实例抢锁返回False且释放后可重新获取(self):
        释放单实例锁()
        with tempfile.TemporaryDirectory() as 临时目录:
            锁文件 = Path(临时目录) / "cocauto.lock"
            try:
                # 第一实例拿到锁
                self.assertTrue(_获取互斥体(锁路径=锁文件))
                # 同进程幂等返回 True
                self.assertTrue(_获取互斥体(锁路径=锁文件))

                # 独立子进程模拟第二实例抢锁，必须返回 False（退出码 10）
                子进程代码 = (
                    "import sys; "
                    "from pathlib import Path; "
                    "from 界面.单实例 import _获取互斥体; "
                    f"ok = _获取互斥体(锁路径=Path({str(锁文件)!r})); "
                    "sys.exit(0 if ok else 10)"
                )
                结果 = subprocess.run(
                    [sys.executable, "-c", 子进程代码],
                    cwd=str(Path(__file__).resolve().parents[1]),
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                self.assertEqual(结果.returncode, 10, f"第二实例不应拿到锁: stdout={结果.stdout} stderr={结果.stderr}")

                # 第一实例释放锁后，子进程可重新获取成功（退出码 0）
                释放单实例锁()
                结果2 = subprocess.run(
                    [sys.executable, "-c", 子进程代码],
                    cwd=str(Path(__file__).resolve().parents[1]),
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                self.assertEqual(结果2.returncode, 0, f"释放后应可重新获取锁: stdout={结果2.stdout} stderr={结果2.stderr}")
            finally:
                释放单实例锁()


if __name__ == "__main__":
    unittest.main()
