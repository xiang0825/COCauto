"""rc183 实机 N183D：夜世界结算页回营按钮定位正确但连续 16 分钟点击无效（游戏触控卡住）。
同一次登录检测里回营已点 3 次仍在结算页 → 受控触控重置一次，本轮不再点击。"""
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务


def _任务(重置结果=(True, "已切后台并 am start 拉回前台（未结束进程）")):
    任务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
    帧 = np.zeros((600, 800, 3), dtype=np.uint8)
    上下文 = SimpleNamespace(
        置脚本状态=Mock(), 脚本延时=Mock(), 页面恢复失败=False,
        停止事件=threading.Event(),
        点击已确认安全按钮=Mock(return_value=True),
        受控重置游戏触控状态=Mock(return_value=重置结果),
        op=SimpleNamespace(获取屏幕图像cv=lambda *a, **k: 帧),
    )
    任务.上下文 = 上下文
    任务._结算页回营点击次数 = 0
    识图 = SimpleNamespace(执行匹配=Mock(return_value=(False, (0, 0), 0.0)))
    页面 = SimpleNamespace(
        识别=Mock(return_value=SimpleNamespace(页面="战斗结算")),
        定位结算回营按钮=Mock(return_value=(400, 508)),
    )
    return 任务, 上下文, 帧, 识图, 页面


class 结算页回营无效触控重置测试(unittest.TestCase):
    def test_连点三次仍在结算页_第四轮改为受控重置不再点击(self):
        任务, 上下文, 帧, 识图, 页面 = _任务()
        for _ in range(3):
            self.assertTrue(任务._启动阶段处理结算页(帧, 识图, 页面))
        self.assertEqual(上下文.点击已确认安全按钮.call_count, 3)
        上下文.受控重置游戏触控状态.assert_not_called()

        self.assertTrue(任务._启动阶段处理结算页(帧, 识图, 页面))
        上下文.受控重置游戏触控状态.assert_called_once_with("结算页回营点击无效")
        self.assertEqual(上下文.点击已确认安全按钮.call_count, 3)
        self.assertEqual(任务._结算页回营点击次数, 0)

    def test_重置被拒绝时照常点击_计数清零后重新累计(self):
        任务, 上下文, 帧, 识图, 页面 = _任务(重置结果=(False, "触控重置冷却中"))
        for _ in range(4):
            任务._启动阶段处理结算页(帧, 识图, 页面)
        上下文.受控重置游戏触控状态.assert_called_once()
        self.assertEqual(上下文.点击已确认安全按钮.call_count, 4)
        self.assertEqual(任务._结算页回营点击次数, 1)

    def test_模板命中路径同样计数(self):
        任务, 上下文, 帧, 识图, 页面 = _任务()
        识图.执行匹配 = Mock(return_value=(True, (400, 508), 0.9))
        for _ in range(4):
            任务._启动阶段处理结算页(帧, 识图, 页面)
        self.assertEqual(上下文.点击已确认安全按钮.call_count, 3)
        上下文.受控重置游戏触控状态.assert_called_once()


if __name__ == "__main__":
    unittest.main()
