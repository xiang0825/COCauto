"""W6 识别提速回归：确保省掉的 OCR 与重复视觉计算不影响原有判定与测试桩。"""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from 任务流程.基础任务框架 import 任务上下文
from 任务流程.主世界打鱼.进攻 import 进攻任务
from 模块.检测.页面识别器 import 页面识别器


def test_无右上角红X的主页不触发建筑详情全图OCR():
    上下文 = 任务上下文.__new__(任务上下文)
    ocr = Mock(return_value=([], None))
    上下文.获取OCR引擎 = Mock(return_value=ocr)
    纯暗图 = np.full((600, 800, 3), 40, dtype=np.uint8)
    assert 上下文._检测主世界建筑详情关闭点(纯暗图) is None
    ocr.assert_not_called()


def test_无弹窗关闭点时不触发英雄详情全图OCR():
    上下文 = 任务上下文.__new__(任务上下文)
    上下文._战斗中 = False
    上下文.页面恢复失败 = False
    上下文.置脚本状态 = Mock()
    上下文._检测升级详情弹窗关闭点 = Mock(return_value=None)
    上下文._当前画面是英雄升级详情 = Mock(return_value=False)
    上下文._检测主世界活动弹窗关闭点 = Mock(return_value=None)
    上下文._检测主世界建筑详情关闭点 = Mock(return_value=None)
    纯图 = np.zeros((600, 800, 3), dtype=np.uint8)
    assert 上下文.关闭升级详情弹窗(纯图) is False
    上下文._当前画面是英雄升级详情.assert_not_called()


def test_槽位有xN或仅读数量时跳过下半区OCR():
    任务 = 进攻任务.__new__(进攻任务)
    区域图 = np.zeros((100, 56, 3), dtype=np.uint8)
    调用次数 = []

    def 假OCR(图, use_cls=False):
        调用次数.append(图.shape[:2])
        if len(调用次数) == 1:
            return [([[0, 0], [10, 0], [10, 10], [0, 10]], "x11", 0.99)], None
        return [([[0, 0], [10, 0], [10, 10], [0, 10]], "6", 0.99)], None

    任务.ocr引擎 = 假OCR
    assert 任务._识别槽位文本(区域图) == "x11|"
    assert 调用次数 == [(42, 56)]

    # 仅数量区=True 时就算上方没读到 xN 也不读下半区
    调用次数.clear()
    任务.ocr引擎 = lambda 图, use_cls=False: (调用次数.append(图.shape[:2]), ([], None))[1]
    assert 任务._识别槽位文本(区域图, 仅数量区=True) == "|"
    assert 调用次数 == [(42, 56)]

    # 仅数量区=False 且上方无 xN（如攻城器械/英雄）时仍读下半区
    调用次数.clear()
    assert 任务._识别槽位文本(区域图, 仅数量区=False) == "|"
    assert 调用次数 == [(42, 56), (58, 56)]


def test_读取槽位显示兵量兼容单参数测试桩():
    任务 = 进攻任务.__new__(进攻任务)
    上下文 = SimpleNamespace(
        op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: np.zeros((100, 56, 3), dtype=np.uint8))
    )
    任务._识别槽位文本 = lambda _图: "x7|12"
    assert 任务.读取槽位显示兵量(上下文, (58, 493, 114, 593)) == 7


def test_断线弹窗分数保持静态类调用与单帧双向结果一致():
    纯图 = np.zeros((600, 800, 3), dtype=np.uint8)
    assert 页面识别器._断线弹窗分数(纯图, 多按钮=True) == 0.0
    assert 页面识别器._断线弹窗分数(纯图, 多按钮=False) == 0.0
    assert 页面识别器._断线弹窗双向分数(纯图) == (0.0, 0.0)
