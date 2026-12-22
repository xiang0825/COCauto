"""非人工停止后的自动重启：人工优先、分级冷却、连续失败放弃。"""
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

from 主入口 import 机器人监控中心, 自动重启策略


class _时钟:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class 策略测试(unittest.TestCase):
    def setUp(self):
        self.时钟 = _时钟()
        self.策略 = 自动重启策略(时钟=self.时钟)

    def test_人工停止和自然完成和内存保护不重启(self):
        for 原因 in ("界面停止按钮", "控制台关闭", "手动终止", "任务自然完成", "未启动", "宿主机内存保护退出：x"):
            self.时钟.t += 1000
            self.assertEqual(self.策略.判定(object(), 原因, False), "ignore", 原因)

    def test_暂停中不重启(self):
        线程 = object()
        self.策略.判定(线程, "无心跳", True)
        self.时钟.t = 700
        self.assertEqual(self.策略.判定(线程, "无心跳", True), "ignore")

    def test_首次冷却一分钟后复核且复核期间不重复(self):
        线程 = object()
        self.assertEqual(self.策略.判定(线程, "未处理异常：x", False), "wait")
        self.时钟.t = 59
        self.assertEqual(self.策略.判定(线程, "未处理异常：x", False), "wait")
        self.时钟.t = 60
        self.assertEqual(self.策略.判定(线程, "未处理异常：x", False), "check")
        self.assertEqual(self.策略.判定(线程, "未处理异常：x", False), "ignore")

    def test_第一次一分钟就复核_没确认不计失败_之后两分钟一次(self):
        线程 = object()
        self.assertEqual(self.策略.判定(线程, "无心跳", False), "wait")
        self.时钟.t = 59
        self.assertEqual(self.策略.判定(线程, "无心跳", False), "wait")
        self.时钟.t = 60
        self.assertEqual(self.策略.判定(线程, "无心跳", False), "check")
        self.策略.复核结果(已重启=False)
        self.assertEqual(self.策略.连续失败(), 0)
        self.时钟.t = 179
        self.assertEqual(self.策略.判定(线程, "无心跳", False), "wait")
        self.时钟.t = 180
        self.assertEqual(self.策略.判定(线程, "无心跳", False), "check")
        self.策略.复核结果(已重启=False)
        self.assertEqual((self.策略.连续失败(), self.策略.未确认次数()), (0, 2))

    def test_快速重启后很快又无心跳_不再走一分钟(self):
        线程1, 线程2 = object(), object()
        self.策略.判定(线程1, "无心跳", False)
        self.时钟.t = 60
        self.策略.判定(线程1, "无心跳", False)
        self.策略.复核结果(已重启=True)
        self.时钟.t = 200
        self.assertEqual(self.策略.判定(线程2, "无心跳", False), "wait")
        self.时钟.t = 300
        self.assertEqual(self.策略.判定(线程2, "无心跳", False), "wait")

    def test_一直没确认主页_就一直每两分钟看_不放弃(self):
        线程 = object()
        self.assertEqual(self.策略.判定(线程, "未处理异常：x", False), "wait")
        for _ in range(60):
            self.时钟.t += 120
            self.assertEqual(self.策略.判定(线程, "未处理异常：x", False), "check")
            self.策略.复核结果(已重启=False)
        self.assertEqual(self.策略.连续失败(), 0)

    def test_连着起不来三次_提醒一次_歇半小时再试(self):
        线程 = object()
        self.assertEqual(self.策略.判定(线程, "未处理异常：x", False), "wait")
        for 次 in range(3):
            self.时钟.t += 120
            self.assertEqual(self.策略.判定(线程, "未处理异常：x", False), "check")
            self.策略.复核结果(已重启=False, 启动失败=True)
        self.时钟.t += 120
        self.assertEqual(self.策略.判定(线程, "未处理异常：x", False), "give_up")
        self.时钟.t += 1799
        self.assertEqual(self.策略.判定(线程, "未处理异常：x", False), "ignore")
        self.时钟.t += 1
        self.assertEqual(self.策略.判定(线程, "未处理异常：x", False), "check")
        self.策略.复核结果(已重启=False, 启动失败=True)      # 又起不来：再歇半小时，不是永远放弃
        self.时钟.t += 120
        self.assertEqual(self.策略.判定(线程, "未处理异常：x", False), "give_up")
        self.时钟.t += 1800
        self.assertEqual(self.策略.判定(线程, "未处理异常：x", False), "check")

    def test_重启后很快又停算失败_稳定运行后清零(self):
        线程1, 线程2, 线程3 = object(), object(), object()
        self.策略.判定(线程1, "无心跳", False)
        self.时钟.t = 600
        self.策略.判定(线程1, "无心跳", False)
        self.策略.复核结果(已重启=True)
        self.时钟.t = 700  # 重启 100 秒后又停
        self.策略.判定(线程2, "无心跳", False)
        self.assertEqual(self.策略.连续失败(), 1)
        self.时钟.t = 1300
        self.assertEqual(self.策略.判定(线程2, "无心跳", False), "check")
        self.策略.复核结果(已重启=True)
        self.时钟.t = 1300 + 3600  # 稳定跑了一小时再停
        self.策略.判定(线程3, "无心跳", False)
        self.assertEqual(self.策略.连续失败(), 0)

    def test_人工操作清零计数(self):
        线程 = object()
        self.策略.判定(线程, "无心跳", False)
        self.策略.复核结果(已重启=False)
        self.策略.记录人工操作()
        self.assertEqual(self.策略.连续失败(), 0)

    def test_稳定清零阈值大于冷却_十分钟后又停仍算失败(self):
        self.assertGreater(自动重启策略.稳定清零秒, 自动重启策略.冷却秒)
        self.assertEqual(自动重启策略.稳定清零秒, 3600.0)
        线程 = [object() for _ in range(5)]
        self.策略.判定(线程[0], "无心跳", False)
        self.时钟.t = 600
        self.assertEqual(self.策略.判定(线程[0], "无心跳", False), "check")
        self.策略.复核结果(已重启=True)
        # 每次重启后跑 10 分钟多一点就停：旧逻辑（清零阈值=冷却 600s）会清零导致无限重启。
        for 次 in range(1, 4):
            self.时钟.t += 601
            动作 = self.策略.判定(线程[次], "无心跳", False)
            self.assertEqual(self.策略.连续失败(), 次)
            if 次 < 3:
                self.assertEqual(动作, "wait")
                self.时钟.t += 300  # 30 分钟窗口内同一原因的第二次，等待 5 分钟。
                self.assertEqual(self.策略.判定(线程[次], "无心跳", False), "check")
                self.策略.复核结果(已重启=True)
            else:
                self.assertEqual(动作, "give_up")

    def test_复核时人工介入不计失败只解除复核中(self):
        线程 = object()
        self.策略.判定(线程, "无心跳", False)
        self.时钟.t = 600
        self.assertEqual(self.策略.判定(线程, "无心跳", False), "check")
        self.策略.复核结果(已重启=False, 人工介入=True)
        self.assertEqual(self.策略.连续失败(), 0)
        self.assertFalse(self.策略._状态["复核中"])

    def test_复核期间状态被人工清空则不重建不计数(self):
        线程 = object()
        self.策略.判定(线程, "无心跳", False)
        self.时钟.t = 600
        self.策略.判定(线程, "无心跳", False)
        self.策略.记录人工操作()
        self.策略.复核结果(已重启=False)
        self.assertIsNone(self.策略._状态)
        self.assertEqual(self.策略.连续失败(), 0)

    def test_多线程并发判定和复核不丢计数(self):
        策略 = 自动重启策略(时钟=lambda: 0.0)
        策略.最大连续失败 = 10**9
        策略._取()
        屏障 = threading.Barrier(8)

        def 工作():
            屏障.wait()
            for _ in range(2000):
                策略.复核结果(已重启=False, 启动失败=True)
                策略.判定("同一停止", "无心跳", False)

        线程们 = [threading.Thread(target=工作) for _ in range(8)]
        for t in 线程们:
            t.start()
        for t in 线程们:
            t.join()
        self.assertEqual(策略.连续失败(), 8 * 2000)

    def test_所有公开方法都在锁内(self):
        锁 = mock.MagicMock()
        self.策略._锁 = 锁
        self.策略.判定(object(), "无心跳", False)
        self.策略.复核结果(已重启=False)
        self.策略.连续失败()
        self.策略.记录人工操作()
        self.assertEqual(锁.__enter__.call_count, 4)


class 监控中心接线测试(unittest.TestCase):
    def _中心(self, 允许=True):
        中心 = 机器人监控中心.__new__(机器人监控中心)
        中心.自动重启 = 自动重启策略(时钟=lambda: 10_000.0)
        中心.运行标志 = True
        中心.机器人 = None
        中心.数据库 = SimpleNamespace(获取设置=lambda : SimpleNamespace(非人工停止后自动重启=允许))
        return 中心

    def _机器人(self, 原因="无心跳", 确认=(True, "页面=主世界主页")):
        已结束 = threading.Thread(target=lambda: None)
        已结束.start()
        已结束.join()
        机器人 = SimpleNamespace(
            停止事件=threading.Event(), 继续事件=threading.Event(), 主线程=已结束, 停止原因=原因,
            只读确认主世界主页=mock.Mock(return_value=确认), 启动=mock.Mock(), 记录日志=mock.Mock(),
        )
        机器人.停止事件.set()
        机器人.继续事件.set()
        return 机器人

    def test_确认主页后自动启动(self):
        中心 = self._中心()
        机器人 = self._机器人()
        中心.自动重启._取()  # 停止时间=0，已过冷却
        中心.自动重启._状态.update(停止线程=id(机器人.主线程), 停止时间=0.0)
        with mock.patch("threading.Thread") as 线程类:
            中心._检查自动重启(机器人)
        参数 = 线程类.call_args.kwargs["args"]
        中心._复核并自动重启(*参数)
        机器人.启动.assert_called_once()

    def test_未确认主页不启动(self):
        中心 = self._中心()
        机器人 = self._机器人(确认=(False, "页面=战斗中"))
        中心.自动重启._取()
        中心._复核并自动重启(机器人, "无心跳", 机器人.主线程)
        机器人.启动.assert_not_called()
        self.assertEqual((中心.自动重启.连续失败(), 中心.自动重启.未确认次数()), (0, 1))
        for _ in range(4):
            中心._复核并自动重启(机器人, "无心跳", 机器人.主线程)
        机器人.记录日志.assert_called_once()                # 每 2 分钟看一次，日志 10 分钟才写一条

    def test_复核期间人工暂停则放弃这次重启(self):
        中心 = self._中心()
        机器人 = self._机器人()

        def 复核():
            机器人.继续事件.clear()  # 用户按了 F2
            return True, "主页"

        机器人.只读确认主世界主页 = 复核
        中心.自动重启._取()["复核中"] = True
        中心._复核并自动重启(机器人, "无心跳", 机器人.主线程)
        机器人.启动.assert_not_called()
        # 人工介入不算自动重启失败，且复核标记已解除。
        self.assertEqual(中心.自动重启.连续失败(), 0)
        self.assertFalse(中心.自动重启._状态["复核中"])

    def test_关闭时先等机器人主线程退出(self):
        中心 = self._中心()
        放行 = threading.Event()
        已退出 = []

        def 主线程体():
            放行.wait(3)
            已退出.append(True)

        主线程 = threading.Thread(target=主线程体, daemon=True)
        主线程.start()
        机器人 = SimpleNamespace(主线程=主线程, 停止=mock.Mock(side_effect=lambda *_a, **_k: 放行.set()))
        中心.机器人 = 机器人
        中心.关闭()
        机器人.停止.assert_called_once_with("控制台关闭", 等待=False)
        self.assertFalse(主线程.is_alive())
        self.assertEqual(已退出, [True])

    def test_关闭等待有上限(self):
        中心 = self._中心()
        中心.关闭等待主线程秒 = 0.2
        卡住 = threading.Event()
        主线程 = threading.Thread(target=lambda: 卡住.wait(5), daemon=True)
        主线程.start()
        self.addCleanup(卡住.set)
        中心.机器人 = SimpleNamespace(主线程=主线程, 停止=mock.Mock())
        开始 = __import__("time").monotonic()
        中心.关闭()
        self.assertLess(__import__("time").monotonic() - 开始, 2.0)

    def test_设置关闭时不检查(self):
        中心 = self._中心(允许=False)
        机器人 = self._机器人()
        with mock.patch("threading.Thread") as 线程类:
            中心._检查自动重启(机器人)
        线程类.assert_not_called()

    def test_放弃时写日志(self):
        中心 = self._中心()
        机器人 = self._机器人(原因="未处理异常：x")
        中心.自动重启._状态 = {
            "停止线程": id(机器人.主线程), "停止时间": 0.0, "上次重启": None,
            "上次尝试": 0.0, "连续失败": 3, "已放弃": False, "复核中": False,
        }
        with mock.patch("threading.Thread") as 线程类:
            中心._检查自动重启(机器人)
        线程类.assert_not_called()
        self.assertIn("歇 30 分钟再试", 机器人.记录日志.call_args[0][0])



class 自动重启只读复核页面测试(unittest.TestCase):
    """rc169 00:06：夜世界主页/断线弹窗时自动重启复核永远失败。"""

    def _运行复核(self, 页面序列, 线程设备=None):
        from 线程.自动化机器人 import 自动化机器人

        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.停止事件 = threading.Event()
        机器人.停止事件.set()
        机器人.记录日志 = mock.Mock()
        机器人.数据库 = SimpleNamespace(获取设置=lambda : SimpleNamespace(
            ADB已确认模拟器=True, ADB设备序列号="emu-1", ADB路径="adb",
        ))
        if 线程设备 is not None:
            机器人.设备 = 线程设备
        新设备 = mock.Mock()
        新设备._截图测速报告 = SimpleNamespace(可用后端顺序=("adb_raw_gzip",))
        新设备._截图测速已完成 = True
        识别器 = mock.Mock()
        识别器.识别.side_effect = 页面序列
        屏幕 = mock.Mock()
        with mock.patch("线程.自动化机器人.ADB设备操作类", return_value=新设备), \
                mock.patch("线程.自动化机器人.ADB屏幕", return_value=屏幕), \
                mock.patch("模块.检测.页面识别器.页面识别器", return_value=识别器), \
                mock.patch("模块.检测.模板匹配器.模板匹配引擎"), \
                mock.patch("线程.自动化机器人.time.sleep"):
            结果 = 机器人.只读确认主世界主页()
        return 结果, 新设备, 机器人

    def test_夜世界主页与断线弹窗允许自动重启(self):
        for 页面 in (
            SimpleNamespace(页面="夜世界主页", 世界="夜世界", 可信度=0.74),
            SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.78),
            SimpleNamespace(页面="断线弹窗", 世界="", 可信度=0.98),
        ):
            with self.subTest(页面=页面.页面):
                (确认, _说明), _设备, _机器人 = self._运行复核([页面, 页面])
                self.assertTrue(确认)

    def test_战斗页或前后帧不一致不重启(self):
        夜页 = SimpleNamespace(页面="夜世界主页", 世界="夜世界", 可信度=0.74)
        for 序列 in (
            [SimpleNamespace(页面="战斗中", 世界="", 可信度=0.96)] * 2,
            [夜页, SimpleNamespace(页面="断线弹窗", 世界="", 可信度=0.98)],
            [SimpleNamespace(页面="夜世界主页", 世界="主世界", 可信度=0.90)] * 2,
        ):
            with self.subTest(序列=[项.页面 for 项 in 序列]):
                (确认, _说明), _设备, _机器人 = self._运行复核(序列)
                self.assertFalse(确认)

    def test_复用线程设备的截图测速结果并缓存给下次复核(self):
        报告 = SimpleNamespace(可用后端顺序=("adb_raw",))
        线程设备 = SimpleNamespace(设备序列号="emu-1", _截图测速报告=报告)
        页 = SimpleNamespace(页面="断线弹窗", 世界="", 可信度=0.98)
        _结果, 新设备, 机器人 = self._运行复核([页, 页], 线程设备)
        新设备.沿用截图测速结果.assert_called_once_with(报告)
        self.assertIs(机器人._自动重启复核测速报告, 新设备._截图测速报告)

    def test_设备沿用测速结果后不再完整测速(self):
        from 模块.ADB设备操作类 import ADB设备操作类

        设备 = ADB设备操作类.__new__(ADB设备操作类)
        报告 = SimpleNamespace(可用后端顺序=("adb_raw_gzip", "adb_png"), 首选后端="adb_raw_gzip")
        self.assertTrue(设备.沿用截图测速结果(报告))
        self.assertEqual(设备._运行截图测速(), (报告, None))
        self.assertFalse(设备.沿用截图测速结果(SimpleNamespace(可用后端顺序=())))


if __name__ == "__main__":
    unittest.main()
