"""rc182 #9：页面恢复失败结构化精准清零 & 夜世界圣水车防误点旁建筑单测。"""

from __future__ import annotations

import queue
import threading
from types import SimpleNamespace

import cv2
import numpy as np

from 任务流程.基础任务框架 import 任务上下文
from 任务流程.夜世界.收集圣水车 import 收集圣水车任务


class _假ADB屏幕:
    def __init__(self, 图像=None):
        self._图像 = 图像 if 图像 is not None else np.zeros((600, 800, 3), dtype=np.uint8)

    def 获取屏幕图像cv(self, *args, **kwargs):
        return self._图像


def _构造上下文(日志列表: list[str] | None = None, 屏幕=None) -> 任务上下文:
    日志 = 日志列表 if 日志列表 is not None else []
    return 任务上下文(
        机器人标志="test_bot",
        数据库=SimpleNamespace(),
        消息队列=queue.Queue(),
        继续事件=threading.Event(),
        停止事件=threading.Event(),
        op=_假ADB屏幕(屏幕),
        设备=SimpleNamespace(),
        键盘=SimpleNamespace(),
        鼠标=SimpleNamespace(),
        置脚本状态=lambda 文本, **kwargs: 日志.append(str(文本)),
    )


def test_页面恢复失败结构化记录与向后兼容赋值():
    ctx = _构造上下文()
    assert ctx.页面恢复失败 is False
    assert ctx.获取页面恢复失败记录() is None

    # 向后兼容直接布尔赋值
    ctx.页面恢复失败 = True
    assert ctx.页面恢复失败 is True
    记录 = ctx.获取页面恢复失败记录()
    assert 记录 is not None
    assert 记录["致命"] is False
    assert 记录["时间"] > 0

    # 结构化写入
    ctx.标记页面恢复失败(原因="弹窗关闭超时", 来源="主世界任务", 致命=False)
    记录 = ctx.获取页面恢复失败记录()
    assert 记录["原因"] == "弹窗关闭超时"
    assert 记录["来源"] == "主世界任务"
    assert 记录["致命"] is False

    # 向后兼容直接清零
    ctx.页面恢复失败 = False
    assert ctx.页面恢复失败 is False
    assert ctx.获取页面恢复失败记录() is None


def test_确认安全主页连续两帧精准清零非致命恢复失败():
    日志: list[str] = []
    ctx = _构造上下文(日志)
    ctx._存在中央宝石危险模板 = lambda img: False
    ctx.标记页面恢复失败(原因="过渡帧未知页", 来源="主世界打鱼", 致命=False)

    主页结果 = SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.86)
    空白图 = np.zeros((600, 800, 3), dtype=np.uint8)

    # 第 1 帧不足 2 帧，不提前清零
    assert ctx.尝试在确认安全主页时清零页面恢复失败(主页结果, 空白图) is False
    assert ctx.页面恢复失败 is True

    # 第 2 帧连续确认，精准清零并记录日志
    assert ctx.尝试在确认安全主页时清零页面恢复失败(主页结果, 空白图) is True
    assert ctx.页面恢复失败 is False
    assert any("[页面恢复清零]" in 行 and "过渡帧未知页" in 行 for 行 in 日志)


def test_致命原因或宝石保护激活时绝不自动清零():
    ctx = _构造上下文()
    ctx._存在中央宝石危险模板 = lambda img: False
    主页结果 = SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.90)
    空白图 = np.zeros((600, 800, 3), dtype=np.uint8)

    # 1. 显式致命标记
    ctx.标记页面恢复失败(原因="哥布林工人弹窗阻断", 来源="建造菜单", 致命=True)
    assert ctx.尝试在确认安全主页时清零页面恢复失败(主页结果, 空白图, 连续帧要求=1) is False
    assert ctx.页面恢复失败 is True

    # 2. 关键词自动判致命（内存保护）
    ctx.页面恢复失败 = False
    ctx.标记页面恢复失败(原因="内存保护已触发", 来源="系统")
    assert ctx.获取页面恢复失败记录()["致命"] is True
    assert ctx.尝试在确认安全主页时清零页面恢复失败(主页结果, 空白图, 连续帧要求=1) is False
    assert ctx.页面恢复失败 is True

    # 3. 画面仍有中央宝石危险模板时绝不清零
    ctx.页面恢复失败 = False
    ctx.标记页面恢复失败(原因="普通恢复失败", 来源="测试", 致命=False)
    ctx._存在中央宝石危险模板 = lambda img: True
    assert ctx.尝试在确认安全主页时清零页面恢复失败(主页结果, 空白图, 连续帧要求=1) is False
    assert ctx.页面恢复失败 is True


def test_圣水车回退候选优先紫色特征并跳过已记录旁建筑遮挡偏移():
    # 在偏移3 (船x-118, 船y+46) = (382, 246) 处绘制紫色圣水车特征
    hsv = np.zeros((600, 800, 3), dtype=np.uint8)
    hsv[236:256, 372:392, 0] = 150
    hsv[236:256, 372:392, 1] = 200
    hsv[236:256, 372:392, 2] = 200
    屏幕 = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)

    ctx = _构造上下文(屏幕=屏幕)
    任务 = 收集圣水车任务(ctx)

    候选 = 任务._生成圣水车候选点(500, 200)
    assert 候选[0][2] == "船模板兼容偏移3"

    # 记录偏移1 (-132, 34) 被旁建筑遮挡，应同时过滤紧邻 16px 内的偏移2 (-144, 28)
    任务._记录旁建筑遮挡偏移(-132, 34)
    过滤后 = 任务._生成圣水车候选点(500, 200)
    来源列表 = [项[2] for 项 in 过滤后]
    assert "船模板兼容偏移1" not in 来源列表
    assert "船模板兼容偏移2" not in 来源列表
    assert "船模板兼容偏移3" in 来源列表


def test_圣水车船偏移命中旁建筑后跳过重叠偏移并在两次尝试后安全收手():
    from unittest.mock import Mock

    屏幕 = np.zeros((600, 800, 3), dtype=np.uint8)
    ctx = _构造上下文(屏幕=屏幕)
    ctx.点击 = Mock(return_value=True)
    ctx.脚本延时 = Mock()
    ctx.游戏内拉远视距 = Mock()

    任务 = 收集圣水车任务(ctx)
    任务._夜世界仍在前台 = Mock(return_value=True)
    任务._查找直接圣水车模板 = Mock(return_value=(False, (0, 0), 0.0))
    任务._查找海岸船锚点 = Mock(return_value=(True, (500, 200), 0.95))
    任务.尝试收集圣水 = Mock(return_value=False)
    任务._关闭候选详情面板 = Mock(return_value=True)

    assert 任务.执行() is False
    # 偏移1 (368, 234) 命中旁建筑 -> 跳过紧邻16px内的偏移2 (356, 228) -> 尝试偏移3 (382, 246) -> 达上限2收手
    assert ctx.点击.call_count == 2
    assert (-132, 34) in 任务._获取旁建筑遮挡偏移集合()

