"""rc183 实机 H183D：断线重载后活动弹窗 X 在旧过渡帧上判定，点击时游戏已进入
夜世界主页，(708,108) 落在宝石栏打开了商店。点击前必须两张新帧在同一位置
复现同一类 X，且页面不是夜世界。"""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from 任务流程.基础任务框架 import 任务上下文


def _上下文(新帧页面, 新帧关闭点):
    上下文 = 任务上下文.__new__(任务上下文)
    上下文._战斗中 = False
    上下文.置脚本状态 = Mock()
    上下文.脚本延时 = Mock()
    上下文.页面恢复失败 = False
    上下文.点击已确认安全按钮 = Mock(return_value=True)
    上下文._当前画面是英雄升级详情 = Mock(return_value=False)
    上下文.获取OCR引擎 = Mock(return_value=Mock(return_value=([], None)))
    帧序 = {"n": 0}

    def 截图(*a, **k):
        帧序["n"] += 1
        return np.full((600, 800, 3), 帧序["n"], dtype=np.uint8)

    上下文.op = SimpleNamespace(获取屏幕图像cv=截图, 清理截图缓存=Mock())
    页面序列 = iter([SimpleNamespace(页面="主世界主页", 世界="主世界")] + list(新帧页面))
    识别器 = SimpleNamespace(识别=lambda *a, **k: next(页面序列))
    上下文._获取点击页面识别器 = Mock(return_value=识别器)
    关闭点序列 = iter([(708, 108)] + list(新帧关闭点))
    return 上下文, (lambda 图: next(关闭点序列, None))


class 活动弹窗新帧复核测试(unittest.TestCase):
    def _运行(self, 新帧页面, 新帧关闭点):
        上下文, 检测 = _上下文(新帧页面, 新帧关闭点)
        with patch.object(任务上下文, "_检测主世界活动弹窗关闭点", staticmethod(检测)):
            结果 = 上下文.清理主世界活动弹窗(np.zeros((600, 800, 3), dtype=np.uint8))
        return 结果, 上下文

    def test_新帧已是夜世界主页_不点击宝石栏位置(self):
        结果, 上下文 = self._运行(
            [SimpleNamespace(页面="夜世界主页", 世界="夜世界")], [None]
        )
        self.assertFalse(结果)
        上下文.点击已确认安全按钮.assert_not_called()
        self.assertFalse(上下文.页面恢复失败)

    def test_新帧X消失_不点击(self):
        主 = SimpleNamespace(页面="主世界主页", 世界="主世界")
        结果, 上下文 = self._运行([主, 主], [None])
        self.assertFalse(结果)
        上下文.点击已确认安全按钮.assert_not_called()

    def test_新帧X位置漂移_不点击(self):
        主 = SimpleNamespace(页面="主世界主页", 世界="主世界")
        结果, 上下文 = self._运行([主, 主], [(708, 108), (640, 60)])
        self.assertFalse(结果)
        上下文.点击已确认安全按钮.assert_not_called()

    def test_两张新帧同位置复现_才点击一次(self):
        主 = SimpleNamespace(页面="主世界主页", 世界="主世界")
        结果, 上下文 = self._运行([主, 主], [(709, 107), (707, 109)])
        self.assertTrue(结果)
        上下文.点击已确认安全按钮.assert_called_once_with(708, 108, 延时=260)


if __name__ == "__main__":
    unittest.main()


class 登录阶段活动X未复现不停机测试(unittest.TestCase):
    def _任务(self, 清理结果, 未复现):
        import threading

        from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务

        任务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)

        def 清理(_图):
            任务.上下文._活动关闭点未复现 = 未复现
            return 清理结果

        任务.上下文 = SimpleNamespace(
            置脚本状态=Mock(), 脚本延时=Mock(), 页面恢复失败=False,
            停止事件=threading.Event(), 清理主世界活动弹窗=清理,
        )
        return 任务

    def test_X未在新帧复现_继续观察不停机(self):
        任务 = self._任务(False, True)
        with patch.object(任务上下文, "_检测主世界活动弹窗关闭点", staticmethod(lambda 图: (708, 108))):
            self.assertTrue(任务._启动阶段处理主世界活动弹窗(np.zeros((600, 800, 3), dtype=np.uint8)))
        self.assertFalse(任务.上下文.停止事件.is_set())
        self.assertFalse(任务.上下文.页面恢复失败)

    def test_真正关闭失败仍停机(self):
        任务 = self._任务(False, False)
        with patch.object(任务上下文, "_检测主世界活动弹窗关闭点", staticmethod(lambda 图: (708, 108))):
            self.assertTrue(任务._启动阶段处理主世界活动弹窗(np.zeros((600, 800, 3), dtype=np.uint8)))
        self.assertTrue(任务.上下文.停止事件.is_set())
        self.assertTrue(任务.上下文.页面恢复失败)

    def test_X未在新帧复现超过上限后不再返回True重置计时(self):
        任务 = self._任务(False, True)
        上限 = 任务.活动弹窗未复现观察上限
        图 = np.zeros((600, 800, 3), dtype=np.uint8)
        with patch.object(任务上下文, "_检测主世界活动弹窗关闭点", staticmethod(lambda _: (708, 108))):
            for _ in range(上限):
                self.assertTrue(任务._启动阶段处理主世界活动弹窗(图))
                self.assertFalse(任务.上下文.停止事件.is_set())
            # 超过上限后返回 False，不再重置登录计时
            self.assertFalse(任务._启动阶段处理主世界活动弹窗(图))
            self.assertFalse(任务._启动阶段处理主世界活动弹窗(图))
        self.assertFalse(任务.上下文.停止事件.is_set())
        self.assertFalse(任务.上下文.页面恢复失败)

    def test_未达上限且恢复正常或成功关闭时计数复位(self):
        任务 = self._任务(False, True)
        图 = np.zeros((600, 800, 3), dtype=np.uint8)
        # 连续未复现 3 次（未达上限 5）
        with patch.object(任务上下文, "_检测主世界活动弹窗关闭点", staticmethod(lambda _: (708, 108))):
            for _ in range(3):
                self.assertTrue(任务._启动阶段处理主世界活动弹窗(图))
        self.assertEqual(任务._活动弹窗未复现次数, 3)

        # 正常帧无关闭点 → 计数复位
        with patch.object(任务上下文, "_检测主世界活动弹窗关闭点", staticmethod(lambda _: None)):
            self.assertFalse(任务._启动阶段处理主世界活动弹窗(图))
        self.assertEqual(任务._活动弹窗未复现次数, 0)

        # 再次未复现 2 次后成功关闭 → 计数复位
        with patch.object(任务上下文, "_检测主世界活动弹窗关闭点", staticmethod(lambda _: (708, 108))):
            self.assertTrue(任务._启动阶段处理主世界活动弹窗(图))
            self.assertTrue(任务._启动阶段处理主世界活动弹窗(图))
        self.assertEqual(任务._活动弹窗未复现次数, 2)

        任务.上下文.清理主世界活动弹窗 = lambda _图: True
        with patch.object(任务上下文, "_检测主世界活动弹窗关闭点", staticmethod(lambda _: (708, 108))):
            self.assertTrue(任务._启动阶段处理主世界活动弹窗(图))
        self.assertEqual(任务._活动弹窗未复现次数, 0)

    def test_登录循环持续命中未复现X最终落回200秒超时安全停机(self):
        import threading

        from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务

        任务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
        任务.第一次检测游戏登录 = True
        任务._断线弹窗恢复次数 = 0
        任务._前台状态已记录 = True
        任务._活动弹窗未复现次数 = 0
        图 = np.zeros((600, 800, 3), dtype=np.uint8)

        def 清理(_图):
            任务.上下文._活动关闭点未复现 = True
            return False

        任务.上下文 = SimpleNamespace(
            置脚本状态=Mock(),
            脚本延时=Mock(),
            页面恢复失败=False,
            停止事件=threading.Event(),
            清理主世界活动弹窗=清理,
            清理零食提示弹窗=Mock(return_value=False),
            清理中央游戏提示=Mock(return_value=False),
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=图), 设备=None),
            设置=SimpleNamespace(部落冲突包名=""),
        )
        任务._检测断线弹窗 = Mock(return_value=(None, None))
        任务._启动阶段处理英雄升级详情 = Mock(return_value=False)
        任务._启动阶段处理部落竞赛面板 = Mock(return_value=False)
        任务._启动阶段处理残留建造菜单 = Mock(return_value=False)
        任务._启动阶段处理结算页 = Mock(return_value=False)
        任务._启动阶段处理军队配置页 = Mock(return_value=False)
        任务._超时前双帧复核主世界 = Mock(return_value=False)

        当前时间 = {"t": 0.0}

        def 假时间():
            当前时间["t"] += 50.0
            return 当前时间["t"]

        假识别器 = SimpleNamespace(
            识别=Mock(return_value=SimpleNamespace(页面="未知", 世界="未知", 可信度=0.0))
        )
        假识图 = SimpleNamespace(执行匹配=Mock(return_value=(False, (0, 0), 0.0)))

        with patch("任务流程.检测游戏登录状态.time.monotonic", side_effect=假时间), \
                patch("任务流程.检测游戏登录状态.模板匹配引擎", return_value=假识图), \
                patch("任务流程.检测游戏登录状态.页面识别器", return_value=假识别器), \
                patch.object(任务上下文, "_检测主世界活动弹窗关闭点", staticmethod(lambda _: (708, 108))):
            结果 = 任务._执行登录检测(首次登录=True)

        self.assertFalse(结果)
        self.assertTrue(任务.上下文.页面恢复失败)
        self.assertTrue(任务.上下文.停止事件.is_set())
        日志 = [str(c.args[0]) for c in 任务.上下文.置脚本状态.call_args_list if c.args]
        self.assertTrue(any("不再重置登录计时" in 行 for 行 in 日志))
        self.assertTrue(any("登录识别超过200秒" in 行 for 行 in 日志))
