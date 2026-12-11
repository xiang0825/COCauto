"""rc188 独立评审必修项回归测试。

1. 配兵批量添加不再“每批多点 1 下”补偿（ADB sh -c 引号修好后每下都会入账）。
2. 圣水车候选已打开圣水车弹窗但未成功收尾时，不得把下一个候选坐标点在弹窗上。
"""
from __future__ import annotations

import threading
import unittest
import unittest.mock
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

import 任务流程.军队配置.编辑军队 as 编
from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务
from 任务流程.夜世界.收集圣水车 import 收集圣水车任务


def _配兵任务(上下文):
    任务 = object.__new__(编.编辑军队任务)
    任务.上下文 = 上下文
    任务._逐页 = Mock(return_value=iter([(0, np.zeros((600, 800, 3), np.uint8))]))
    任务._截图 = Mock(return_value=np.zeros((600, 800, 3), np.uint8))
    return 任务


class 配兵批量添加不再多点补偿测试(unittest.TestCase):
    def test_非精确模式总点击数等于计划个数且每批至多三下(self):
        上下文 = SimpleNamespace(
            停止事件=threading.Event(), 置脚本状态=Mock(), 脚本延时=Mock(),
            鼠标=SimpleNamespace(连续点击=Mock(return_value=True)),
        )
        任务 = _配兵任务(上下文)
        with unittest.mock.patch.object(编, "查找兵种卡片", return_value=((100, 400), 0.99)):
            任务._添加兵种({"雷龙": 10, "飞龙": 4}, {})
        次数 = [调用.args[2] for 调用 in 上下文.鼠标.连续点击.call_args_list]
        # 旧版 4+4+4+2 与 4+2 = 20 下，多加约 1/3 并挤掉计划末尾兵种。
        self.assertEqual(sum(次数), 14, 次数)
        self.assertTrue(all(1 <= 次 <= 3 for 次 in 次数), 次数)

    def test_添加兵种不再接受补偿参数(self):
        上下文 = SimpleNamespace(
            停止事件=threading.Event(), 置脚本状态=Mock(), 脚本延时=Mock(),
            鼠标=SimpleNamespace(连续点击=Mock(return_value=True)),
        )
        任务 = _配兵任务(上下文)
        with self.assertRaises(TypeError):
            任务._添加兵种({"雷龙": 1}, {}, 补偿=True)


class 圣水车弹窗未收尾不点下一候选测试(unittest.TestCase):
    def _任务(self, 尝试收集):
        ctx = SimpleNamespace(
            停止事件=threading.Event(),
            置脚本状态=Mock(),
            保活心跳=Mock(),
            脚本延时=Mock(),
            点击=Mock(return_value=True),
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), np.uint8))),
        )
        任务 = 收集圣水车任务.__new__(收集圣水车任务)
        任务.上下文 = ctx
        任务._夜世界仍在前台 = Mock(return_value=True)
        任务._查找圣水车模板 = Mock(return_value=(False, (0, 0), 0.0))
        任务._查找海岸船锚点 = Mock(return_value=(True, (420, 220), 0.92))
        任务.是否在危险区域内 = Mock(return_value=False)
        任务._边缘拖动 = Mock(return_value=True)
        任务._关闭候选详情面板 = Mock(return_value=False)
        任务._关闭圣水车面板并确认主页 = Mock(return_value=True)
        任务.尝试收集圣水 = Mock(side_effect=lambda: 尝试收集(任务))
        return 任务

    def test_前提_同一锚点有多个候选点(self):
        任务 = self._任务(lambda 任务: False)
        self.assertGreaterEqual(len(任务._生成圣水车候选点(420, 220)), 2)

    def test_命中圣水车弹窗但未确认空车时关闭弹窗并结束不点下一候选(self):
        def 未确认空车(任务):
            任务._本次候选命中圣水车弹窗 = True
            return False

        任务 = self._任务(未确认空车)
        self.assertFalse(任务.执行())
        任务.上下文.点击.assert_called_once()
        任务.尝试收集圣水.assert_called_once()
        任务._关闭圣水车面板并确认主页.assert_called_once_with(未确认=True)
        任务._关闭候选详情面板.assert_not_called()

    def test_输入已被拒绝时不再尝试关闭(self):
        def 拒绝(任务):
            任务._本次候选命中圣水车弹窗 = True
            任务._输入已拒绝 = True
            return False

        任务 = self._任务(拒绝)
        self.assertFalse(任务.执行())
        任务.上下文.点击.assert_called_once()
        任务._关闭圣水车面板并确认主页.assert_not_called()

    def test_非圣水车弹窗仍走旁建筑关闭并尝试下一候选(self):
        任务 = self._任务(lambda 任务: False)
        任务._关闭候选详情面板 = Mock(return_value=True)
        任务.执行()
        self.assertGreaterEqual(任务.上下文.点击.call_count, 2)
        任务._关闭圣水车面板并确认主页.assert_not_called()


class 圣水车未确认关闭文案测试(unittest.TestCase):
    def test_未确认关闭回主页时日志不谎称已收集(self):
        日志 = []
        任务 = 收集圣水车任务.__new__(收集圣水车任务)
        任务._输入已拒绝 = False
        识别器 = SimpleNamespace(识别=Mock(return_value=SimpleNamespace(页面="夜世界主页")))
        任务.上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), np.uint8))),
            _获取点击页面识别器=lambda: 识别器,
            置脚本状态=Mock(side_effect=lambda 消息, *a, **k: 日志.append(消息)),
            保活心跳=Mock(),
        )
        任务._保活心跳 = Mock()
        self.assertTrue(任务._关闭圣水车面板并确认主页(未确认=True))
        self.assertFalse(any("已收集" in 条 for 条 in 日志), 日志)


class 搜敌等待超时不凭两帧战斗中交接进攻测试(unittest.TestCase):
    def test_超时前只有3帧战斗中仍按超时处理不进攻(self):
        战斗帧 = SimpleNamespace(页面="战斗中", 可信度=0.96, 依据="红色放弃按钮0.93、战斗倒计时0.96")
        队列 = [战斗帧] * 3

        class 假识别器:
            def 识别(self, _图, 战斗中=False):
                return 队列.pop(0) if 队列 else SimpleNamespace(页面="未知", 可信度=0.0, 依据="")

        上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), np.uint8))),
            页面识别器=假识别器(), 脚本延时=Mock(), 置脚本状态=Mock(), _入口已进入结算=False,
        )
        任务 = 搜索目标敌人任务.__new__(搜索目标敌人任务)
        任务.模板识别 = None
        # 3 帧战斗中之后时间跳到超时（侦察页 + “下一个”模板漏检的场景）。
        假时间 = lambda: 0.0 if 队列 else 31.0
        with patch("任务流程.主世界打鱼.搜索敌人.time.time", side_effect=假时间), \
                patch("任务流程.主世界打鱼.搜索敌人.搜索页面识别器.查找下一个按钮",
                      return_value=(False, None, "", 0.0)):
            with self.assertRaises(RuntimeError):
                任务.执行单次搜索(上下文, 搜索次数=2, 最小资源=300000)
        self.assertFalse(任务._已在战斗界面无下一场)



class 触控诊断只读摘要测试(unittest.TestCase):
    def test_只摘触点状态行且读取失败不抛异常(self):
        from 模块.ADB设备操作类 import ADB设备操作类

        文本 = "\n".join([
            "Input Reader State:",
            "  Device 5: BlueStacks Virtual Touch",
            "      Last Raw Touch: pointerCount=1",
            "        [0]: id=0, x=100, y=200",
            "      Last Cooked Touch: pointerCount=1",
            "Input Dispatcher State:",
            "  TouchStatesByDisplay:",
            "    0: down=true, split=true, deviceId=5, source=0x00001002",
        ])
        摘要 = ADB设备操作类.提取触控诊断摘要(文本)
        self.assertIn("Last Raw Touch: pointerCount=1", 摘要)
        self.assertIn("down=true", 摘要)
        self.assertNotIn("id=0, x=100", 摘要)

        设备 = ADB设备操作类.__new__(ADB设备操作类)
        设备.执行 = Mock(side_effect=RuntimeError("offline"))
        self.assertIn("失败", 设备.读取触控诊断())
        设备.执行 = Mock(return_value=文本.encode())
        self.assertIn("pointerCount=1", 设备.读取触控诊断())
        设备.执行.assert_called_once_with(["shell", "dumpsys", "input"], timeout=8)


if __name__ == "__main__":
    unittest.main()


class 圣水车关闭后过渡帧复核测试(unittest.TestCase):
    """2026-12-12 实机：关闭 X 后过渡帧被认成主世界主页，0.4 秒后是夜世界主页。"""

    def _任务(self, 页面序列):
        日志 = []
        任务 = 收集圣水车任务.__new__(收集圣水车任务)
        任务._输入已拒绝 = False
        队列 = list(页面序列)
        识别器 = SimpleNamespace(
            识别=Mock(side_effect=lambda *a, **k: SimpleNamespace(页面=队列.pop(0)))
        )
        任务.上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), np.uint8))),
            _获取点击页面识别器=lambda: 识别器,
            置脚本状态=Mock(side_effect=lambda 消息, *a, **k: 日志.append(消息)),
            保活心跳=Mock(),
            脚本延时=Mock(),
            点击=Mock(side_effect=AssertionError("过渡帧不应点击")),
        )
        任务._保活心跳 = Mock()
        return 任务, 日志

    def test_单帧主世界主页后回到夜世界主页算成功(self):
        任务, _ = self._任务(["主世界主页", "夜世界主页"])
        self.assertTrue(任务._关闭圣水车面板并确认主页(空车=True))
        self.assertFalse(任务._输入已拒绝)

    def test_连续三帧都不是夜世界主页仍判失败(self):
        任务, 日志 = self._任务(["主世界主页", "未知", "主世界主页"])
        self.assertFalse(任务._关闭圣水车面板并确认主页(空车=True))
        self.assertTrue(任务._输入已拒绝)
        self.assertTrue(any("主世界主页" in 条 for 条 in 日志))
