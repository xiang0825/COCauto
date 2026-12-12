import time
import unittest
import cv2
import numpy as np
import threading
from types import SimpleNamespace
from unittest.mock import Mock

from 任务流程.建筑升级.寻找建筑 import 寻找建筑, 建筑查找模式
from 任务流程.建筑升级.升级普通建筑 import (
    提取建议升级建筑名称,
    提取建议升级建筑,
    升级普通建筑任务,
)
from 任务流程.建筑升级.更新工人状态 import 更新工人状态任务
from 任务流程.建筑升级.升级英雄 import 升级英雄任务
from 任务流程.建筑升级 import 建筑升级任务


class 建筑升级边界测试(unittest.TestCase):
    def test_建议列表没有可安全目标时收敛为安全跳过(self):
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.查找模式 = 建筑查找模式.建议升级中的第一个可用建筑
        任务.建筑列表 = []
        任务.安全跳过 = False
        任务.排除建筑名称 = set()
        任务.上下文 = SimpleNamespace(
            页面恢复失败=False,
            置脚本状态=Mock(),
            脚本延时=Mock(),
        )
        任务.关闭建筑页面 = Mock(return_value=True)
        任务.打开建筑页面 = Mock(return_value=True)
        任务.执行OCR识别 = Mock(return_value=[
            ([[0, 0], [80, 0], [80, 20], [0, 20]], "建議升級", 0.99),
            ([[0, 40], [80, 40], [80, 60], [0, 60]], "復活法術", 0.90),
            ([[0, 80], [80, 80], [80, 100], [0, 100]], "其他升級", 0.99),
        ])
        任务.尝试选中指定建筑 = Mock(return_value=False)

        self.assertFalse(任务.执行())
        self.assertTrue(任务.安全跳过)
        self.assertTrue(any(
            "安全跳过并等待下次检查" in 调用.args[0]
            for 调用 in 任务.上下文.置脚本状态.call_args_list
        ))

    def test_建议列表混入研究项目时建筑任务不点击研究卡片(self):
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.查找模式 = 建筑查找模式.建议升级中的第一个可用建筑
        任务.建筑列表 = []
        任务.安全跳过 = False
        任务.排除建筑名称 = set()
        任务.上下文 = SimpleNamespace(
            页面恢复失败=False,
            置脚本状态=Mock(),
            脚本延时=Mock(),
        )
        任务.关闭建筑页面 = Mock(return_value=True)
        任务.打开建筑页面 = Mock(return_value=True)
        任务.执行OCR识别 = Mock(return_value=[
            ([[0, 0], [80, 0], [80, 20], [0, 20]], "建議升級", 0.99),
            ([[0, 40], [80, 40], [80, 60], [0, 60]], "復活法術", 0.90),
            ([[0, 80], [80, 80], [80, 100], [0, 100]], "頭號殺手", 0.90),
            ([[0, 120], [80, 120], [80, 140], [0, 140]], "其他升級", 0.99),
        ])
        任务.尝试选中指定建筑 = Mock(return_value=False)

        self.assertFalse(任务.执行())
        self.assertTrue(任务.安全跳过)
        任务.尝试选中指定建筑.assert_not_called()
        self.assertTrue(any(
            "只有研究或非建筑项目" in 调用.args[0]
            for 调用 in 任务.上下文.置脚本状态.call_args_list
        ))

    def test_建议列表中的繁体泰坦兵种不会进入建筑点击路径(self):
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.查找模式 = 建筑查找模式.建议升级中的第一个可用建筑
        任务.建筑列表 = []
        任务.安全跳过 = False
        任务.排除建筑名称 = set()
        任务.上下文 = SimpleNamespace(
            页面恢复失败=False,
            置脚本状态=Mock(),
            脚本延时=Mock(),
        )
        任务.关闭建筑页面 = Mock(return_value=True)
        任务.打开建筑页面 = Mock(return_value=True)
        任务.执行OCR识别 = Mock(return_value=[
            ([[0, 0], [80, 0], [80, 20], [0, 20]], "建議升級", 0.99),
            ([[0, 40], [80, 40], [80, 60], [0, 60]], "雷電泰坦", 0.90),
            ([[0, 80], [80, 80], [80, 100], [0, 100]], "其他升級", 0.99),
        ])
        任务.尝试选中指定建筑 = Mock(return_value=False)

        self.assertFalse(任务.执行())
        self.assertTrue(任务.安全跳过)
        任务.尝试选中指定建筑.assert_not_called()
        self.assertTrue(任务._明确非普通建筑("雷電泰坦"))
        for 王 in ("野蠻人之王", "野人之王", "弓箭女皇", "亡靈王子", "飛盾戰神", "大守護者", "飛龍公爵"):
            self.assertTrue(任务._明确非普通建筑(王), 王)
        for 建筑 in ("加农炮", "英雄殿堂", "巨型特斯拉"):
            self.assertFalse(任务._明确非普通建筑(建筑), 建筑)

    def test_建筑扫描收到停止请求后不再OCR或滑动(self):
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.建筑列表 = ["兵营"]
        任务.安全跳过 = False
        任务.上下文 = SimpleNamespace(
            停止事件=threading.Event(),
            置脚本状态=Mock(),
            脚本延时=Mock(),
        )
        任务.上下文.停止事件.set()
        任务.打开建筑页面 = Mock(return_value=True)
        任务.执行OCR识别 = Mock()
        任务.滑动屏幕 = Mock()

        self.assertFalse(任务.找建筑循环())
        self.assertTrue(任务.安全跳过)
        任务.执行OCR识别.assert_not_called()
        任务.滑动屏幕.assert_not_called()

    def test_建筑扫描超时安全跳过而不是杀死线程(self):
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.建筑列表 = ["兵营"]
        任务.安全跳过 = False
        任务.上下文 = SimpleNamespace(
            停止事件=threading.Event(),
            置脚本状态=Mock(),
            脚本延时=Mock(),
        )
        任务.打开建筑页面 = Mock(return_value=True)
        任务.执行OCR识别 = Mock(return_value=[])
        任务.滑动屏幕 = Mock()
        任务.关闭建筑页面 = Mock(return_value=True)

        with unittest.mock.patch.object(
            time, "time", side_effect=[0.0, 121.0]
        ):
            self.assertFalse(任务.找建筑循环())

        self.assertTrue(任务.安全跳过)
        任务.关闭建筑页面.assert_called_once_with()
        self.assertTrue(any(
            "本轮安全跳过" in 调用.args[0]
            for 调用 in 任务.上下文.置脚本状态.call_args_list
        ))

    def test_建筑扫描超过监控周期时持续写入心跳(self):
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.建筑列表 = ["兵营"]
        任务.安全跳过 = False
        任务.上下文 = SimpleNamespace(
            停止事件=threading.Event(),
            置脚本状态=Mock(),
            脚本延时=Mock(),
        )
        任务.打开建筑页面 = Mock(return_value=True)
        任务.执行OCR识别 = Mock(return_value=[])
        任务.滑动屏幕 = Mock()
        任务.关闭建筑页面 = Mock(return_value=True)

        # 模拟面板扫描经过 20/40/60 秒；最后一轮才到达 121 秒超时。
        with unittest.mock.patch.object(
            time, "time", side_effect=[0.0, 1.0, 2.0, 3.0, 121.0]
        ), unittest.mock.patch.object(
            time, "monotonic", side_effect=[0.0, 20.0, 40.0, 60.0]
        ):
            self.assertFalse(任务.找建筑循环())

        心跳 = [
            调用 for 调用 in 任务.上下文.置脚本状态.call_args_list
            if 调用.args and "建筑扫描进行中" in 调用.args[0]
        ]
        self.assertGreaterEqual(len(心跳), 2)
        self.assertTrue(all(调用.args[1] == 60 for 调用 in 心跳))

    def test_建筑扫描首条日志覆盖有界扫描窗口(self):
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.建筑列表 = ["兵营"]
        任务.建筑扫描超时秒 = 120.0
        任务.上下文 = SimpleNamespace(
            置脚本状态=Mock(),
            停止事件=threading.Event(),
            脚本延时=Mock(),
        )
        任务.打开建筑页面 = Mock(return_value=False)

        self.assertFalse(任务.找建筑循环())
        首条日志 = 任务.上下文.置脚本状态.call_args_list[0]
        self.assertIn("开始寻找建筑", 首条日志.args[0])
        self.assertEqual(首条日志.args[1], 180)

    def test_关闭刷资源时建筑入口仍使用主世界坐标(self):
        点击 = Mock()
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.上下文 = SimpleNamespace(
            设置=SimpleNamespace(是否刷主世界=False),
            点击=点击,
            滑动到建筑栏底部=Mock(),
        )

        任务.打开建筑页面(划到底部=False)

        点击.assert_called_once_with(746, 538, 延时=1000)

    def test_关闭刷资源时寻找建筑滑动仍限定右侧建造面板(self):
        鼠标 = SimpleNamespace(
            移动到=Mock(),
            左键按下=Mock(),
            移动相对位置=Mock(),
            左键抬起=Mock(),
        )
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.上下文 = SimpleNamespace(
            设置=SimpleNamespace(是否刷主世界=False),
            鼠标=鼠标,
            脚本延时=Mock(),
            置脚本状态=Mock(),
        )

        任务.滑动屏幕(0)

        鼠标.移动到.assert_called_once_with(700, 140)

    def test_MuMu建筑面板滑动使用单次设备级手势(self):
        设备 = SimpleNamespace(滑动=Mock(return_value=True))
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.上下文 = SimpleNamespace(
            op=SimpleNamespace(设备=设备),
            输入前安全检查=Mock(return_value=False),
            脚本延时=Mock(),
            置脚本状态=Mock(),
        )

        self.assertTrue(任务.滑动到建筑栏底部())
        设备.滑动.assert_called_once_with((700, 440), (700, 140), 时长毫秒=900)

    def test_继续扫描滑动使用新版建造面板内设备手势(self):
        设备 = SimpleNamespace(滑动=Mock(return_value=True))
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.上下文 = SimpleNamespace(
            op=SimpleNamespace(设备=设备),
            输入前安全检查=Mock(return_value=False),
            脚本延时=Mock(),
            置脚本状态=Mock(),
        )

        任务.滑动屏幕(0)

        设备.滑动.assert_called_once_with((700, 140), (700, 440), 时长毫秒=900)

    def test_升级中标题不让建筑列表首轮扫描提前退出(self):
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.建筑列表 = ["兵营"]
        任务.建筑扫描最大轮数 = 3
        任务.建筑扫描心跳间隔秒 = 20
        任务.建筑扫描超时秒 = 120
        任务.上下文 = SimpleNamespace(
            停止事件=None,
            置脚本状态=Mock(),
            脚本延时=Mock(),
        )
        任务.打开建筑页面 = Mock(return_value=True)
        任务.执行OCR识别 = Mock(side_effect=[
            [([], "升级中", 0.99)],
            [([], "兵营", 0.99)],
        ])
        任务.尝试选中指定建筑 = Mock(side_effect=[False, True])
        任务.滑动屏幕 = Mock()

        self.assertTrue(任务.找建筑循环())
        任务.滑动屏幕.assert_called_once()

    def test_连续两轮OCR文本无变化后才停止扫描(self):
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.建筑列表 = ["兵营"]
        任务.建筑扫描最大轮数 = 5
        任务.建筑扫描心跳间隔秒 = 20
        任务.建筑扫描超时秒 = 120
        任务.上下文 = SimpleNamespace(
            停止事件=None,
            置脚本状态=Mock(),
            脚本延时=Mock(),
        )
        任务.打开建筑页面 = Mock(return_value=True)
        任务.执行OCR识别 = Mock(return_value=[([], "升级中", 0.99)])
        任务.尝试选中指定建筑 = Mock(return_value=False)
        任务.滑动屏幕 = Mock(return_value=True)
        任务.关闭建筑页面 = Mock(return_value=True)

        self.assertFalse(任务.找建筑循环())
        self.assertEqual(任务.执行OCR识别.call_count, 3)
        self.assertEqual(任务.滑动屏幕.call_count, 2)
        self.assertTrue(任务.安全跳过)

    def test_局部锤子模板回退要求底部升级文字且搜索区域不越过宝石区(self):
        任务 = 升级普通建筑任务.__new__(升级普通建筑任务)
        任务.上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((130, 55, 3), dtype=np.uint8))),
            置脚本状态=Mock(),
        )
        任务.模板识别 = Mock()
        任务.模板识别.执行最佳匹配.return_value = (0.91, (10, 90), "锤子.bmp")
        任务.执行OCR识别 = Mock(return_value=[])

        self.assertIsNone(任务._局部模板定位升级按钮())
        任务.上下文.op.获取屏幕图像cv.assert_not_called()
        任务.模板识别.执行最佳匹配.assert_not_called()

        任务.执行OCR识别.return_value = [
            ([[475, 485], [505, 485], [505, 510], [475, 510]], "升级", 0.99),
        ]
        self.assertEqual(任务._局部模板定位升级按钮(), (485, 495))
        任务.上下文.op.获取屏幕图像cv.assert_called_once_with(475, 405, 530, 535)

        任务.模板识别.执行最佳匹配.return_value = (0.91, (70, 90), "错误区域.bmp")
        self.assertIsNone(任务._局部模板定位升级按钮())

    def test_建筑升级面板已打开时不会重复点击入口(self):
        点击 = Mock()
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.上下文 = SimpleNamespace(
            设置=SimpleNamespace(是否刷主世界=False),
            点击=点击,
            置脚本状态=Mock(),
            op=SimpleNamespace(),
        )
        任务.执行OCR识别 = Mock(return_value=[
            ([[10, 10], [60, 10], [60, 30], [10, 30]], "升级中", 0.95),
            ([[10, 40], [60, 40], [60, 60], [10, 60]], "建升级", 0.95),
            ([[10, 70], [60, 70], [60, 90], [10, 90]], "可使用", 0.95),
        ])

        任务.打开建筑页面(划到底部=False)

        点击.assert_not_called()
        任务.上下文.置脚本状态.assert_called_once()

    def test_新版建造和英雄侧栏凭标题与分区锚点识别(self):
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.上下文 = SimpleNamespace()
        任务.执行OCR识别 = Mock(return_value=[
            ([[5, 5], [80, 5], [80, 25], [5, 25]], "建造和英雄", 0.99),
            ([[5, 50], [80, 50], [80, 70], [5, 70]], "建造升级", 0.98),
        ])

        self.assertTrue(任务._建筑升级面板已打开())
        任务.执行OCR识别.assert_called_once_with((585, 0, 800, 600))

    def test_新版建筑坐标按右侧面板OCR裁切偏移(self):
        任务 = 寻找建筑.__new__(寻找建筑)

        self.assertEqual(
            任务.解析坐标([[10, 20], [50, 20], [50, 40], [10, 40]]),
            (595, 20, 635, 40),
        )

    def test_主世界单个升级文字不能冒充建筑升级面板(self):
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.上下文 = SimpleNamespace()
        任务.执行OCR识别 = Mock(return_value=[
            ([[10, 10], [60, 10], [60, 30], [10, 30]], "升级中", 0.95),
        ])

        self.assertFalse(任务._建筑升级面板已打开())

    def test_建筑升级入口点击被拒绝时不继续读取列表(self):
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.上下文 = SimpleNamespace(
            设置=SimpleNamespace(是否刷主世界=False),
            点击=Mock(return_value=False),
            置脚本状态=Mock(),
            op=SimpleNamespace(),
        )
        任务._建筑升级面板已打开 = Mock(return_value=False)

        self.assertFalse(任务.打开建筑页面(划到底部=False))
        self.assertTrue(任务.上下文.页面恢复失败)

    def test_建筑入口点击后未确认建筑面板时安全停止(self):
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.安全跳过 = False
        任务.上下文 = SimpleNamespace(
            点击=Mock(return_value=True),
            置脚本状态=Mock(),
            页面恢复失败=False,
        )
        任务._建筑升级面板已打开 = Mock(side_effect=[False, False])

        self.assertFalse(任务.打开建筑页面(划到底部=False))
        self.assertTrue(任务.安全跳过)
        任务.上下文.点击.assert_called_once_with(746, 538, 延时=1000)
        self.assertTrue(any(
            "未确认建筑升级面板" in 调用.args[0]
            for 调用 in 任务.上下文.置脚本状态.call_args_list
        ))

    def test_建筑任务开始前清理残留研究目标页(self):
        任务 = 建筑升级任务.__new__(建筑升级任务)
        任务.上下文 = SimpleNamespace(点击=Mock())
        with unittest.mock.patch(
            "任务流程.建筑升级.打开研究面板任务"
        ) as 研究任务:
            研究任务.return_value._清理残留研究面板.return_value = True
            self.assertTrue(任务._清理残留研究目标页())
        研究任务.return_value._清理残留研究面板.assert_called_once_with()

    def test_建筑候选点击被拒绝时不报告已选中(self):
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.上下文 = SimpleNamespace(
            点击=Mock(return_value=False),
            置脚本状态=Mock(),
        )

        self.assertFalse(任务.选中建筑(100, 100, 140, 140))
        self.assertTrue(任务.上下文.页面恢复失败)

    def test_关闭英雄殿堂只点击新版面板外安全点一次(self):
        点击 = Mock(return_value=True)
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.上下文 = SimpleNamespace(点击=点击, 脚本延时=Mock())

        任务._关闭英雄殿堂()

        self.assertEqual(
            点击.call_args_list,
            [unittest.mock.call(53, 528, 延时=700, 是否精确点击=True)],
        )

    def test_英雄目标首次可见时先OCR不做回顶部滑动(self):
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.上下文 = SimpleNamespace(
            点击=Mock(return_value=True),
            脚本延时=Mock(),
            置脚本状态=Mock(),
        )
        任务.执行OCR识别 = Mock(return_value=[
            ([[10, 10], [80, 10], [80, 30], [10, 30]], "弓箭女皇", 0.99),
        ])
        任务._英雄殿堂已打开 = Mock(return_value=True)
        任务._尝试选中指定英雄 = Mock(return_value=True)
        任务._重置英雄殿堂滚动位置 = Mock()

        self.assertTrue(任务._寻找指定英雄(["弓箭女皇"]))
        任务._重置英雄殿堂滚动位置.assert_not_called()
        任务._尝试选中指定英雄.assert_called_once()

    def test_新版建造菜单未确认英雄页时不重复切换且禁止地图滑动(self):
        点击 = Mock(return_value=True)
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.上下文 = SimpleNamespace(
            点击=点击,
            脚本延时=Mock(),
            置脚本状态=Mock(),
            页面恢复失败=False,
        )
        任务._英雄殿堂已打开 = Mock(return_value=False)
        任务._重置英雄殿堂滚动位置 = Mock()
        任务._滑动英雄殿堂 = Mock()

        self.assertFalse(任务._寻找指定英雄(["弓箭女皇"]))
        self.assertTrue(任务.上下文.页面恢复失败)
        self.assertEqual(
            点击.call_args_list,
            [unittest.mock.call(746, 538, 延时=1000)],
        )
        任务._重置英雄殿堂滚动位置.assert_not_called()
        任务._滑动英雄殿堂.assert_not_called()

    def test_关闭建筑页面被拒绝时标记页面恢复失败(self):
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.上下文 = SimpleNamespace(
            点击=Mock(return_value=False),
            置脚本状态=Mock(),
            页面恢复失败=False,
        )

        self.assertFalse(任务.关闭建筑页面())
        self.assertTrue(任务.上下文.页面恢复失败)

    def test_收起新版建筑面板只点击外侧安全点不点击被遮挡入口(self):
        任务 = 寻找建筑.__new__(寻找建筑)
        点击 = Mock(return_value=True)
        任务.上下文 = SimpleNamespace(
            点击=点击,
            脚本延时=Mock(),
            置脚本状态=Mock(),
            页面恢复失败=False,
        )
        任务._建筑升级面板已打开 = Mock(return_value=False)

        self.assertTrue(任务.关闭建筑页面())
        点击.assert_called_once_with(53, 528, 延时=700, 是否精确点击=True)

    def test_英雄升级详情关闭被拒绝时不继续清除浮层(self):
        任务 = 升级英雄任务.__new__(升级英雄任务)
        任务.上下文 = SimpleNamespace(
            关闭升级详情弹窗=Mock(return_value=False),
            置脚本状态=Mock(),
            页面恢复失败=False,
        )

        self.assertFalse(任务.关闭英雄升级页面())
        任务.上下文.关闭升级详情弹窗.assert_called_once_with()
        self.assertTrue(任务.上下文.页面恢复失败)

    def test_英雄详情关闭后仍有殿堂列表时使用顶部入口收尾(self):
        任务 = 升级英雄任务.__new__(升级英雄任务)
        点击 = Mock(return_value=True)
        主页 = SimpleNamespace(页面="主世界主页", 世界="主世界")
        任务.上下文 = SimpleNamespace(
            关闭升级详情弹窗=Mock(return_value=True),
            点击=点击,
            脚本延时=Mock(),
            识别点击画面=Mock(return_value=主页),
            置脚本状态=Mock(),
            页面恢复失败=False,
        )
        任务.执行OCR识别 = Mock(side_effect=[
            [([[0, 0], [100, 0], [100, 20], [0, 20]], "英雄殿堂 建议升级", 0.99)],
            [],
        ])

        self.assertTrue(任务.关闭英雄升级页面())
        任务.上下文.关闭升级详情弹窗.assert_called_once_with()
        点击.assert_called_once_with(
            53, 528, 延时=700, 是否精确点击=True
        )
        self.assertFalse(任务.上下文.页面恢复失败)

    def test_英雄殿堂首帧为空时等待转场后再识别(self):
        任务 = 升级英雄任务.__new__(升级英雄任务)
        点击 = Mock(return_value=True)
        主页 = SimpleNamespace(页面="主世界主页", 世界="主世界")
        任务.上下文 = SimpleNamespace(
            关闭升级详情弹窗=Mock(return_value=True),
            点击=点击,
            脚本延时=Mock(),
            识别点击画面=Mock(return_value=主页),
            置脚本状态=Mock(),
            页面恢复失败=False,
        )
        任务.执行OCR识别 = Mock(side_effect=[
            [],
            [([[0, 0], [100, 0], [100, 20], [0, 20]], "英雄殿堂 可使用", 0.99)],
        ])

        self.assertTrue(任务.关闭英雄升级页面())
        任务.上下文.脚本延时.assert_any_call(250)
        点击.assert_called_once_with(
            53, 528, 延时=700, 是否精确点击=True
        )

    def test_建议列表跳过本轮已提交的项目(self):
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.建筑列表 = ["头号杀手", "攻城车"]
        任务.排除建筑名称 = {"头号杀手"}
        任务.上下文 = SimpleNamespace(置脚本状态=Mock())
        任务.检查升级条件 = Mock(return_value=True)
        任务.选中建筑 = Mock(return_value=True)

        OCR = [
            ([[10, 10], [70, 10], [70, 30], [10, 30]], "头号杀手", 0.99),
            ([[80, 10], [130, 10], [130, 30], [80, 30]], "攻城车", 0.99),
        ]
        self.assertTrue(任务.尝试选中指定建筑(OCR))
        任务.选中建筑.assert_called_once()
        self.assertIn("跳过本轮已提交", " ".join(
            调用.args[0] for 调用 in 任务.上下文.置脚本状态.call_args_list
        ))

    def test_指定建筑OCR简繁体和x5规范后返回配置名(self):
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.建筑列表 = ["加农炮"]
        任务.排除建筑名称 = set()
        任务.上下文 = SimpleNamespace(置脚本状态=Mock())
        任务.检查升级条件 = Mock(return_value=True)
        任务.选中建筑 = Mock(return_value=True)
        OCR = [
            ([[10, 10], [90, 10], [90, 30], [10, 30]], "加農砲 x5", 0.99),
        ]

        self.assertTrue(任务.尝试选中指定建筑(OCR))

        self.assertEqual(任务.当前建筑, "加农炮")
        任务.选中建筑.assert_called_once()

    def test_建筑名称规范覆盖常见繁体和全角x5(self):
        for OCR名称, 配置名称 in (
            ("法師塔 Ｘ５", "法师塔"),
            ("建築工人小屋", "建筑工人小屋"),
            ("氣球工廠x3", "气球工厂"),
        ):
            with self.subTest(OCR名称=OCR名称):
                self.assertEqual(
                    寻找建筑._规范候选名称(OCR名称),
                    寻找建筑._规范候选名称(配置名称),
                )

    def test_指定建筑排除集合规范繁体与x5后缀(self):
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.建筑列表 = ["圣水收集器"]
        任务.排除建筑名称 = {"圣水收集器"}
        任务.上下文 = SimpleNamespace(置脚本状态=Mock())
        任务.检查升级条件 = Mock(return_value=True)
        任务.选中建筑 = Mock(return_value=True)
        OCR = [
            ([[10, 10], [90, 10], [90, 30], [10, 30]], "聖水收集器 Ｘ5", 0.99),
        ]

        self.assertFalse(任务.尝试选中指定建筑(OCR))

        任务.选中建筑.assert_not_called()

    def test_指定建筑扫描在最大轮数后安全收尾(self):
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.建筑列表 = ["兵营"]
        任务.建筑扫描最大轮数 = 3
        任务.安全跳过 = False
        任务.上下文 = SimpleNamespace(
            置脚本状态=Mock(),
            脚本延时=Mock(),
        )
        任务.打开建筑页面 = Mock(return_value=True)
        任务.执行OCR识别 = Mock(side_effect=[
            [([[10, 10], [70, 10], [70, 30], [10, 30]], f"其他建筑{序号}", 0.99)]
            for 序号 in range(3)
        ])
        任务.尝试选中指定建筑 = Mock(return_value=False)
        任务.滑动屏幕 = Mock()
        任务.关闭建筑页面 = Mock(return_value=True)

        self.assertFalse(任务.找建筑循环())

        self.assertEqual(任务.执行OCR识别.call_count, 3)
        self.assertEqual(任务.滑动屏幕.call_count, 3)
        任务.关闭建筑页面.assert_called_once_with()
        self.assertTrue(任务.安全跳过)

    def test_主世界单独出现升级中不会被当成建筑面板(self):
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.上下文 = SimpleNamespace(
            设置=SimpleNamespace(是否刷主世界=False),
            点击=Mock(),
            置脚本状态=Mock(),
        )
        任务.执行OCR识别 = Mock(return_value=[
            ([[10, 10], [60, 10], [60, 30], [10, 30]], "升级中", 0.95),
        ])

        self.assertFalse(任务._建筑升级面板已打开())

    def test_OCR只定位底部升级按钮不接受升级中文字(self):
        任务 = 升级普通建筑任务.__new__(升级普通建筑任务)
        任务.上下文 = SimpleNamespace(op=SimpleNamespace())
        任务.执行OCR识别 = Mock(return_value=[
            ([[10, 10], [60, 10], [60, 30], [10, 30]], "升级中", 0.99),
            ([[508, 492], [532, 492], [532, 511], [508, 511]], "升级", 0.99),
        ])

        self.assertEqual(任务._OCR定位升级按钮(), (520, 502))

    def test_缩放模板只在限定区域且达到新版阈值时返回坐标(self):
        任务 = 升级普通建筑任务.__new__(升级普通建筑任务)
        区域 = {}
        任务.上下文 = SimpleNamespace(
            op=SimpleNamespace(
                获取屏幕图像cv=lambda *范围: 区域.setdefault("范围", 范围) or object()
            ),
            置脚本状态=Mock(),
        )
        任务.模板识别 = SimpleNamespace(
            执行最佳匹配=Mock(return_value=(0.65, (42, 58), "建筑升级界面锤子[1].bmp"))
        )
        任务.执行OCR识别 = Mock(return_value=[
            ([[475, 490], [505, 490], [505, 515], [475, 515]], "升级", 0.99),
        ])

        self.assertEqual(任务._局部模板定位升级按钮(), (517, 463))
        self.assertEqual(区域["范围"], (475, 405, 530, 535))

        任务.模板识别.执行最佳匹配.return_value = (0.63, (42, 58), "建筑升级界面锤子[1].bmp")
        self.assertIsNone(任务._局部模板定位升级按钮())

    def test_绿色确认按钮返回底部卡片中心(self):
        任务 = 升级普通建筑任务.__new__(升级普通建筑任务)
        任务.上下文 = SimpleNamespace(
            op=SimpleNamespace(), 置脚本状态=Mock()
        )
        任务.执行OCR识别 = Mock(return_value=[
            ([[475, 490], [505, 490], [505, 515], [475, 515]], "升级", 0.99),
            ([[450, 430], [485, 430], [485, 450], [450, 450]], "500000", 0.99),
            ([[488, 430], [510, 430], [510, 450], [488, 450]], "金币", 0.99),
        ])

        self.assertEqual(任务._定位升级确认按钮(), (490, 502))

    def test_建筑升级页面关闭时明确授权已确认面板(self):
        返回 = Mock(return_value=True)
        任务 = 升级普通建筑任务.__new__(升级普通建筑任务)
        任务.上下文 = SimpleNamespace(安全返回键=返回)

        任务.关闭建筑升级页面()

        返回.assert_called_once_with(
            "关闭建筑升级页面", 已确认可关闭面板=True
        )

    def test_建筑升级页面优先点击主世界空白区域不发送返回键(self):
        点击 = Mock(return_value=True)
        返回 = Mock(return_value=True)
        状态 = Mock()
        任务 = 升级普通建筑任务.__new__(升级普通建筑任务)
        任务.上下文 = SimpleNamespace(点击=点击, 安全返回键=返回, 置脚本状态=状态)

        self.assertTrue(任务.关闭建筑升级页面())
        点击.assert_called_once_with(700, 300, 延时=700, 是否精确点击=True)
        返回.assert_not_called()

    def test_详情关闭器未命中时继续清除建筑选中面板(self):
        关闭详情 = Mock(return_value=False)
        点击 = Mock(return_value=True)
        任务 = 升级普通建筑任务.__new__(升级普通建筑任务)
        任务.上下文 = SimpleNamespace(
            关闭升级详情弹窗=关闭详情,
            点击=点击,
            置脚本状态=Mock(),
        )

        self.assertTrue(任务._安全关闭当前建筑面板())
        关闭详情.assert_called_once_with()
        点击.assert_called_once_with(700, 300, 延时=700, 是否精确点击=True)

    def test_安全空白点击后主页复核会清除详情器遗留失败标志(self):
        任务 = 升级普通建筑任务.__new__(升级普通建筑任务)
        上下文 = SimpleNamespace(
            关闭升级详情弹窗=Mock(return_value=False),
            点击=Mock(return_value=True),
            识别点击画面=Mock(
                return_value=SimpleNamespace(页面="主世界主页", 世界="主世界")
            ),
            页面恢复失败=True,
            置脚本状态=Mock(),
        )
        任务.上下文 = 上下文

        self.assertTrue(任务._安全关闭当前建筑面板())
        self.assertFalse(上下文.页面恢复失败)
        上下文.识别点击画面.assert_called_once_with(强制=True)

    def test_绿色立即完成区域不会被当成资源确认按钮(self):
        任务 = 升级普通建筑任务.__new__(升级普通建筑任务)
        任务.上下文 = SimpleNamespace(
            op=SimpleNamespace(), 置脚本状态=Mock()
        )
        任务.执行OCR识别 = Mock(return_value=[
            ([[423, 492], [467, 492], [467, 510], [423, 510]], "立即完成", 0.99),
        ])

        self.assertIsNone(任务._定位升级确认按钮())

    def test_升级进行中面板不会被当成新的升级按钮(self):
        任务 = 升级普通建筑任务.__new__(升级普通建筑任务)
        任务.上下文 = SimpleNamespace(op=SimpleNamespace(), 置脚本状态=Mock())
        任务.执行OCR识别 = Mock(return_value=[
            ([[300, 30], [500, 30], [500, 60], [300, 60]], "正在進行升級", 0.99),
            ([[420, 490], [470, 490], [470, 515], [420, 515]], "立即完成", 0.99),
        ])

        self.assertTrue(任务._当前已在升级中())
        self.assertIsNone(任务._定位升级确认按钮())

    def test_建筑升级入口点击被拒绝时不继续识别确认按钮(self):
        任务 = 升级普通建筑任务.__new__(升级普通建筑任务)
        点击 = Mock(return_value=False)
        任务.上下文 = SimpleNamespace(
            点击=点击,
            置脚本状态=Mock(),
        )
        任务.要升级的建筑 = "测试建筑"
        任务.相似度阈值 = 0.8
        任务.安全跳过 = False
        任务._当前已在升级中 = Mock(return_value=False)
        任务._当前是英雄或研究详情 = Mock(return_value=False)
        任务.是否出现图片 = Mock(return_value=(True, (480, 500)))
        任务._OCR定位升级按钮 = Mock(return_value=(480, 500))
        任务._升级确认按钮可用 = Mock(return_value=True)
        任务._安全关闭当前建筑面板 = Mock(return_value=True)

        self.assertFalse(任务.执行())
        任务._升级确认按钮可用.assert_not_called()
        任务._安全关闭当前建筑面板.assert_called_once_with()

    def test_建筑升级确认点击被拒绝时不报告提交成功(self):
        任务 = 升级普通建筑任务.__new__(升级普通建筑任务)
        点击 = Mock(side_effect=[True, False])
        任务.上下文 = SimpleNamespace(
            点击=点击,
            置脚本状态=Mock(),
        )
        任务.要升级的建筑 = "测试建筑"
        任务.相似度阈值 = 0.8
        任务.安全跳过 = False
        任务._当前已在升级中 = Mock(return_value=False)
        任务._当前是英雄或研究详情 = Mock(return_value=False)
        任务.是否出现图片 = Mock(return_value=(True, (480, 500)))
        任务._OCR定位升级按钮 = Mock(return_value=(480, 500))
        任务._升级确认按钮可用 = Mock(side_effect=[True])
        任务._定位升级确认按钮 = Mock(return_value=(500, 500))
        任务._安全关闭当前建筑面板 = Mock(return_value=True)

        self.assertFalse(任务.执行())
        任务._安全关闭当前建筑面板.assert_called_once_with()

    def test_英雄研究详情不会走普通建筑锤子模板(self):
        任务 = 升级普通建筑任务.__new__(升级普通建筑任务)
        任务.上下文 = SimpleNamespace(op=SimpleNamespace(), 置脚本状态=Mock())
        任务.执行OCR识别 = Mock(return_value=[
            ([[500, 470], [560, 470], [560, 500], [500, 500]], "研究", 0.99),
            ([[300, 470], [360, 470], [360, 500], [300, 500]], "等待", 0.99),
        ])

        self.assertTrue(任务._当前是英雄或研究详情())

    def test_全屏锤子命中但没有底部升级文字时禁止点击(self):
        任务 = 升级普通建筑任务.__new__(升级普通建筑任务)
        点击 = Mock()
        关闭 = Mock()
        任务.要升级的建筑 = "测试建筑"
        任务.相似度阈值 = 0.8
        任务.上下文 = SimpleNamespace(
            置脚本状态=Mock(), 点击=点击, 处理异常=Mock(),
            关闭升级详情弹窗=关闭,
        )
        任务.是否出现图片 = Mock(return_value=(True, (500, 500)))
        任务._当前已在升级中 = Mock(return_value=False)
        任务._当前是英雄或研究详情 = Mock(return_value=False)
        任务._OCR定位升级按钮 = Mock(return_value=None)
        任务.关闭建筑升级页面 = 关闭

        self.assertFalse(任务.执行())
        点击.assert_not_called()
        self.assertEqual(关闭.call_count, 2)

    def test_确认标题不能替代按钮标签和币种OCR(self):
        任务 = 升级普通建筑任务.__new__(升级普通建筑任务)
        任务.上下文 = SimpleNamespace(op=SimpleNamespace(), 置脚本状态=Mock())
        任务.执行OCR识别 = Mock(return_value=[
            ([[312, 29], [483, 29], [483, 60], [312, 60]], "将聖水收集器升至17级？", 0.95),
            ([[548, 494], [574, 494], [574, 514], [548, 514]], "雅韧", 0.66),
        ])

        self.assertIsNone(任务._定位升级确认按钮())

    def test_真实升级文字位于资源卡片时允许点击且不覆盖宝石卡片(self):
        任务 = 升级普通建筑任务.__new__(升级普通建筑任务)
        任务.上下文 = SimpleNamespace(op=SimpleNamespace(), 置脚本状态=Mock())
        任务.执行OCR识别 = Mock(return_value=[
            ([[475, 490], [505, 490], [505, 512], [475, 512]], "升级", 0.99),
            ([[440, 430], [480, 430], [480, 450], [440, 450]], "500000", 0.99),
            ([[485, 430], [520, 430], [520, 450], [485, 450]], "圣水", 0.99),
            ([[548, 490], [580, 490], [580, 512], [548, 512]], "立即完成", 0.99),
        ])

        self.assertEqual(任务._定位升级确认按钮(), (490, 501))

    def test_英雄按钮需要完整标签和明确费用币种(self):
        OCR = [
            ([[550, 490], [590, 490], [590, 515], [550, 515]], "確認", 0.99),
            ([[525, 430], [560, 430], [560, 450], [525, 450]], "195000", 0.99),
            ([[565, 430], [600, 430], [600, 450], [565, 450]], "黑油", 0.99),
        ]

        self.assertEqual(升级英雄任务._定位英雄升级按钮(OCR), (570, 502))

        OCR[-1] = ([[565, 430], [600, 430], [600, 450], [565, 450]], "宝石", 0.99)
        self.assertIsNone(升级英雄任务._定位英雄升级按钮(OCR))

    def test_英雄左侧灰色确认按钮不会被点击(self):
        任务 = 升级普通建筑任务.__new__(升级普通建筑任务)
        任务.上下文 = SimpleNamespace(op=SimpleNamespace(), 置脚本状态=Mock())
        任务.执行OCR识别 = Mock(return_value=[
            ([[420, 490], [460, 490], [460, 515], [420, 515]], "確", 0.99),
        ])

        self.assertIsNone(任务._定位升级确认按钮())

    def test_建筑坐标右边界跟随OCR框而不是固定值(self):
        任务 = 寻找建筑.__new__(寻找建筑)

        self.assertEqual(
            任务.解析坐标([[10, 20], [50, 20], [50, 40], [10, 40]]),
            (595, 20, 635, 40),
        )

    def test_空OCR坐标被拒绝(self):
        任务 = 寻找建筑.__new__(寻找建筑)

        with self.assertRaises(ValueError):
            任务.解析坐标([])

    def test_建议升级标题被截断且没有其他升级标题时仍提取建筑(self):
        OCR = [
            ([[50, 20], [100, 20], [100, 40], [50, 40]], "升级中", 0.96),
            ([[50, 60], [100, 60], [100, 80], [50, 80]], "建升级", 0.98),
            ([[50, 90], [150, 90], [150, 110], [50, 110]], "圣水收集器x5", 0.96),
            ([[250, 90], [320, 90], [320, 110], [250, 110]], "8000000", 0.99),
            ([[50, 120], [130, 120], [130, 140], [50, 140]], "可使用", 0.99),
            ([[50, 150], [130, 150], [130, 170], [50, 170]], "野蛮人之王", 0.95),
        ]

        self.assertEqual(
            提取建议升级建筑名称(OCR),
            ["圣水收集器x5", "野蛮人之王"],
        )
        self.assertEqual(
            [项目[1] for 项目 in 提取建议升级建筑(OCR)],
            ["圣水收集器x5", "野蛮人之王"],
        )

    def test_繁体建筑名置信度七成仍可作为建议升级候选(self):
        OCR = [
            ([[2, 40], [50, 40], [50, 58], [2, 58]], "建升级", 0.91),
            ([[2, 70], [60, 70], [60, 88], [2, 88]], "頭號殺手", 0.77),
            ([[2, 100], [50, 100], [50, 118], [2, 118]], "其他升级", 0.97),
        ]

        self.assertEqual(
            提取建议升级建筑名称(OCR, 最低置信度=0.70),
            ["頭號殺手"],
        )


class 工人状态容错测试(unittest.TestCase):
    def _创建任务(self, 状态):
        任务 = 更新工人状态任务.__new__(更新工人状态任务)
        任务.数据库 = SimpleNamespace(
            获取最新完整状态=Mock(return_value=SimpleNamespace(状态数据=状态))
        )
        任务.上下文 = SimpleNamespace(置脚本状态=Mock())
        return 任务

    def test_工人状态缺字段时返回False而不是抛异常(self):
        任务 = self._创建任务({"工人状态": {"空闲工人": 1}})

        self.assertFalse(任务.是否有空闲工人())
        日志 = " ".join(调用.args[0] for 调用 in 任务.上下文.置脚本状态.call_args_list)
        self.assertIn("字段缺失或无效", 日志)

    def test_工人状态字段格式错误时返回False(self):
        任务 = self._创建任务({
            "工人状态": {
                "空闲工人": "?",
                "工人总数": 5,
                "更新时间": time.time(),
            }
        })

        self.assertFalse(任务.是否有空闲工人())

    def test_实机顶部建筑工人计数使用左侧1加斜线2区域(self):
        任务 = 更新工人状态任务.__new__(更新工人状态任务)
        任务.执行OCR识别 = Mock(return_value=[
            ([[12, 12], [38, 12], [38, 34], [12, 34]], "1/2", 0.99),
        ])
        任务.数据库 = SimpleNamespace(更新状态=Mock())
        任务.上下文 = SimpleNamespace(置脚本状态=Mock())

        self.assertTrue(任务.识别当前工人状态写入数据库())
        任务.执行OCR识别.assert_called_once_with((690, 415, 799, 495))
        self.assertEqual(
            任务.数据库.更新状态.call_args.args[1]["工人总数"],
            2,
        )

    def test_右下HUD取最左计数为工人而不是实验室(self):
        # 实机（MuMu 1280×720，2026-11）：右下 HUD 左侧哥布林图标是建筑工人
        # 1/7，右侧药水图标是实验室 1/1。必须取左侧的工人计数。
        任务 = 更新工人状态任务.__new__(更新工人状态任务)
        任务.执行OCR识别 = Mock(side_effect=[
            [],
            [
                ([[85, 10], [105, 10], [105, 34], [85, 34]], "0/1", 0.99),
                ([[40, 10], [60, 10], [60, 34], [40, 34]], "1/7", 0.88),
            ],
        ])
        任务.数据库 = SimpleNamespace(更新状态=Mock())
        任务.上下文 = SimpleNamespace(置脚本状态=Mock())

        self.assertTrue(任务.识别当前工人状态写入数据库())
        self.assertEqual(任务.执行OCR识别.call_args_list[1].args[0], (680, 405, 799, 510))
        self.assertEqual(
            任务.数据库.更新状态.call_args.args[1]["空闲工人"],
            1,
        )

    def test_工人首帧转场漏识别时有限重试后成功(self):
        任务 = 更新工人状态任务.__new__(更新工人状态任务)
        任务.执行OCR识别 = Mock(side_effect=[
            [], [],
            [], [],
            [([[12, 12], [38, 12], [38, 34], [12, 34]], "1/2", 0.99)],
        ])
        任务.数据库 = SimpleNamespace(更新状态=Mock())
        任务.上下文 = SimpleNamespace(置脚本状态=Mock(), 脚本延时=Mock())

        self.assertTrue(任务.识别当前工人状态写入数据库())
        self.assertEqual(任务.执行OCR识别.call_count, 5)
        任务.上下文.脚本延时.assert_any_call(350)

    def test_工人斜线漏识别时使用放大OCR恢复计数(self):
        任务 = 更新工人状态任务.__new__(更新工人状态任务)
        任务.执行OCR识别 = Mock(return_value=[])
        任务._放大工人区域OCR = Mock(return_value=[
            ([[49, 22], [78, 18], [81, 42], [52, 46]], "1/1", 0.95),
        ])
        任务.数据库 = SimpleNamespace(更新状态=Mock())
        任务.上下文 = SimpleNamespace(置脚本状态=Mock(), 脚本延时=Mock())

        self.assertTrue(任务.识别当前工人状态写入数据库())
        任务._放大工人区域OCR.assert_called()
        self.assertEqual(
            任务.数据库.更新状态.call_args.args[1]["工人总数"],
            1,
        )

    def test_MuMu对顶部1加斜线2误识别前导减号仍解析为1加斜线2(self):
        任务 = 更新工人状态任务.__new__(更新工人状态任务)

        self.assertEqual(
            任务.解析工人计数([
                ([[0, 0], [42, 0], [42, 30], [0, 30]], "-1/2", 0.87),
            ]),
            (1, 2),
        )

    def test_非法负数和英雄栏文本不会成为工人状态(self):
        任务 = 更新工人状态任务.__new__(更新工人状态任务)

        with self.assertRaises(ValueError):
            任务.解析工人计数([
                ([[0, 0], [42, 0], [42, 30], [0, 30]], "-8/2", 0.99),
                ([[0, 0], [42, 0], [42, 30], [0, 30]], "英雄升级中", 0.99),
            ])


class 英雄升级确认页测试(unittest.TestCase):
    def test_英雄殿堂右上角关闭按钮自适应识别(self):
        屏幕 = np.zeros((600, 800, 3), dtype=np.uint8)
        cv2.rectangle(屏幕, (720, 40), (780, 100), (0, 0, 220), -1)
        cv2.line(屏幕, (735, 55), (765, 85), (255, 255, 255), 5)
        cv2.line(屏幕, (765, 55), (735, 85), (255, 255, 255), 5)

        结果 = 升级英雄任务._检测英雄殿堂关闭点(屏幕)

        self.assertIsNotNone(结果)
        self.assertAlmostEqual(结果[0], 750, delta=5)
        self.assertAlmostEqual(结果[1], 70, delta=5)

    def test_1280x720英雄详情内侧关闭点回退到通用升级检测器(self):
        """实机详情 X 约在 0.884W，不能因不在最右侧而遗留宝石面板。"""
        屏幕 = np.zeros((720, 1280, 3), dtype=np.uint8)
        cv2.rectangle(屏幕, (1100, 18), (1162, 86), (0, 0, 220), -1)
        cv2.rectangle(屏幕, (100, 25), (1050, 100), (90, 90, 90), -1)
        cv2.line(屏幕, (1115, 33), (1147, 71), (255, 255, 255), 5)
        cv2.line(屏幕, (1147, 33), (1115, 71), (255, 255, 255), 5)

        结果 = 升级英雄任务._检测英雄殿堂关闭点(屏幕)

        self.assertIsNotNone(结果)
        self.assertAlmostEqual(结果[0], 707, delta=8)
        self.assertAlmostEqual(结果[1], 44, delta=8)

    def test_普通主世界没有英雄殿堂关闭按钮(self):
        屏幕 = np.zeros((600, 800, 3), dtype=np.uint8)
        self.assertIsNone(升级英雄任务._检测英雄殿堂关闭点(屏幕))

    def test_繁体标题和绿色资源按钮可以确认升级页(self):
        屏幕 = np.zeros((600, 800, 3), dtype=np.uint8)
        屏幕[465:570, 465:640] = (40, 190, 100)
        OCR = [
            ([[0, 0], [180, 0], [180, 30], [0, 30]], "將野人之王升至84级？", 0.92),
            ([[525, 430], [560, 430], [560, 450], [525, 450]], "195000", 0.99),
            ([[565, 430], [600, 430], [600, 450], [565, 450]], "黑油", 0.99),
            ([[550, 490], [590, 490], [590, 515], [550, 515]], "確認", 0.99),
        ]

        self.assertTrue(
            升级英雄任务._识别英雄升级确认页(OCR, 屏幕, "野蛮人之王")
        )

    def test_宝石或立即完成文字会阻断英雄升级确认(self):
        屏幕 = np.zeros((600, 800, 3), dtype=np.uint8)
        屏幕[465:570, 465:640] = (40, 190, 100)
        OCR = [
            ([[0, 0], [180, 0], [180, 30], [0, 30]], "將野人之王升至84级？", 0.92),
            ([[525, 430], [560, 430], [560, 450], [525, 450]], "195000", 0.99),
            ([[565, 430], [600, 430], [600, 450], [565, 450]], "黑油", 0.99),
            ([[550, 490], [590, 490], [590, 515], [550, 515]], "立即完成", 0.99),
        ]

        self.assertFalse(
            升级英雄任务._识别英雄升级确认页(OCR, 屏幕, "野蛮人之王")
        )

    def test_英雄升级确认点击被拒绝时不报告成功(self):
        任务 = 升级英雄任务.__new__(升级英雄任务)
        任务.上下文 = SimpleNamespace(
            op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), dtype=np.uint8))),
            点击=Mock(return_value=False),
            置脚本状态=Mock(),
        )
        任务.要升级的英雄 = "野蛮人之王"
        任务.执行OCR识别 = Mock(return_value=[])
        任务._识别英雄升级确认页 = Mock(return_value=True)
        任务.关闭英雄升级页面 = Mock(return_value=True)
        任务.安全跳过 = False

        self.assertFalse(任务.执行())
        任务.关闭英雄升级页面.assert_called_once_with()


    def test_重置英雄殿堂滚动位置遇到停止或暂停立即退出(self):
        for 停止, 暂停 in ((True, False), (False, True)):
            with self.subTest(停止=停止, 暂停=暂停):
                停止事件 = threading.Event()
                继续事件 = threading.Event()
                if 停止:
                    停止事件.set()
                if not 暂停:
                    继续事件.set()
                鼠标 = SimpleNamespace(
                    移动到=Mock(), 左键按下=Mock(), 移动相对位置=Mock(), 左键抬起=Mock(),
                )
                任务 = 寻找建筑.__new__(寻找建筑)
                任务.上下文 = SimpleNamespace(
                    停止事件=停止事件,
                    继续事件=继续事件,
                    鼠标=鼠标,
                    脚本延时=Mock(),
                )

                self.assertFalse(任务._重置英雄殿堂滚动位置())
                鼠标.移动到.assert_not_called()
                鼠标.左键按下.assert_not_called()
                鼠标.移动相对位置.assert_not_called()
                鼠标.左键抬起.assert_not_called()
                任务.上下文.脚本延时.assert_not_called()

    def test_重置英雄殿堂滚动位置拒绝无效上下文并保留正常手势(self):
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.上下文 = None
        self.assertFalse(任务._重置英雄殿堂滚动位置())

        鼠标 = SimpleNamespace(
            移动到=Mock(), 左键按下=Mock(), 移动相对位置=Mock(), 左键抬起=Mock(),
        )
        任务.上下文 = SimpleNamespace(
            停止事件=threading.Event(),
            继续事件=threading.Event(),
            鼠标=鼠标,
            脚本延时=Mock(),
        )
        任务.上下文.继续事件.set()

        self.assertTrue(任务._重置英雄殿堂滚动位置())
        self.assertEqual(鼠标.移动到.call_count, 4)
        self.assertEqual(鼠标.左键按下.call_count, 4)
        self.assertEqual(鼠标.移动相对位置.call_count, 128)
        self.assertEqual(鼠标.左键抬起.call_count, 4)


    def test_英雄殿堂滚动过程中暂停会退出并抬起鼠标(self):
        继续事件 = threading.Event()
        继续事件.set()
        鼠标 = SimpleNamespace(
            移动到=Mock(), 左键按下=Mock(), 移动相对位置=Mock(), 左键抬起=Mock(),
        )
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.上下文 = SimpleNamespace(
            停止事件=threading.Event(),
            继续事件=继续事件,
            鼠标=鼠标,
            脚本延时=Mock(side_effect=lambda _毫秒: 继续事件.clear()),
        )

        self.assertFalse(任务._重置英雄殿堂滚动位置())
        鼠标.左键按下.assert_called_once_with()
        鼠标.移动相对位置.assert_called_once_with(0, 8)
        鼠标.左键抬起.assert_called_once_with()

    def test_英雄殿堂滚动安全层拒绝按下时不再松开(self):
        继续事件 = threading.Event()
        继续事件.set()
        鼠标 = SimpleNamespace(
            移动到=Mock(),
            左键按下=Mock(return_value=False),
            移动相对位置=Mock(),
            左键抬起=Mock(),
        )
        任务 = 寻找建筑.__new__(寻找建筑)
        任务.上下文 = SimpleNamespace(
            停止事件=threading.Event(),
            继续事件=继续事件,
            鼠标=鼠标,
            脚本延时=Mock(),
        )

        self.assertFalse(任务._重置英雄殿堂滚动位置())
        鼠标.左键按下.assert_called_once_with()
        鼠标.移动相对位置.assert_not_called()
        鼠标.左键抬起.assert_not_called()
        任务.上下文.脚本延时.assert_not_called()


if __name__ == "__main__":
    unittest.main()
