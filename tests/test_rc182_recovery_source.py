"""rc182 #9：页面恢复失败自动来源/原因/时间与机器人精准清零。"""

from __future__ import annotations

import queue
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from 任务流程.基础任务框架 import 任务上下文


def _上下文(日志):
    return 任务上下文(
        机器人标志="t",
        数据库=SimpleNamespace(),
        消息队列=queue.Queue(),
        继续事件=threading.Event(),
        停止事件=threading.Event(),
        op=SimpleNamespace(获取屏幕图像cv=lambda *a, **k: np.zeros((600, 800, 3), np.uint8)),
        设备=SimpleNamespace(),
        键盘=SimpleNamespace(),
        鼠标=SimpleNamespace(),
        置脚本状态=lambda 文本, *a, **k: 日志.append(str(文本)),
    )


def _某业务函数(ctx):
    ctx.页面恢复失败 = True
    ctx.置脚本状态("活动弹窗关闭后未确认主世界主页，禁止启动下一步")


def test_旧式布尔赋值自动记录调用方与紧随原因():
    日志: list[str] = []
    ctx = _上下文(日志)
    开始 = time.time()
    _某业务函数(ctx)
    记录 = ctx.获取页面恢复失败记录()
    assert "test_rc182_recovery_source.py" in 记录["来源"]
    assert "_某业务函数" in 记录["来源"]
    assert 记录["原因"].startswith("活动弹窗关闭后未确认")
    assert 记录["时间"] >= 开始
    assert 记录["致命"] is False
    # 再写别的状态不会覆盖已补记的原因
    ctx.置脚本状态("其它消息")
    assert ctx.获取页面恢复失败记录()["原因"].startswith("活动弹窗")
    assert 日志[-1] == "其它消息"


def test_紧随原因含宝石保护升级为致命且不可精准清零():
    日志: list[str] = []
    ctx = _上下文(日志)
    ctx.页面恢复失败 = True
    ctx.置脚本状态("触发宝石保护，停止")
    assert ctx.获取页面恢复失败记录()["致命"] is True
    主页 = SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.9)
    for _ in range(3):
        assert ctx.尝试在确认安全主页时清零页面恢复失败(主页, np.zeros((600, 800, 3), np.uint8)) is False
    assert ctx.页面恢复失败 is True


def _机器人():
    from 线程.自动化机器人 import 自动化机器人

    机器人 = object.__new__(自动化机器人)
    机器人.停止事件 = threading.Event()
    return 机器人


def test_机器人进入待命前两帧确认主页即精准清零并限频():
    日志: list[str] = []
    ctx = _上下文(日志)
    ctx._存在中央宝石危险模板 = lambda img: False
    ctx.脚本延时 = Mock()
    ctx.识别点击画面 = Mock(return_value=SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.86))
    ctx._点击识别截图 = np.zeros((600, 800, 3), np.uint8)
    _某业务函数(ctx)
    机器人 = _机器人()
    assert 机器人._尝试精准清零页面恢复失败(ctx, "main_resource") is True
    assert ctx.页面恢复失败 is False
    assert any("[页面恢复失败] 任务=main_resource 来源=" in 行 for 行 in 日志)
    assert any("[页面恢复清零]" in 行 for 行 in 日志)

    # 5 分钟内同一任务再次失败：交回原待命流程
    _某业务函数(ctx)
    assert 机器人._尝试精准清零页面恢复失败(ctx, "main_resource") is False
    assert ctx.页面恢复失败 is True


def test_机器人非主页或低置信不清零():
    日志: list[str] = []
    ctx = _上下文(日志)
    ctx._存在中央宝石危险模板 = lambda img: False
    ctx.脚本延时 = Mock()
    ctx._点击识别截图 = np.zeros((600, 800, 3), np.uint8)
    机器人 = _机器人()
    for 结果 in (
        SimpleNamespace(页面="未知", 世界="", 可信度=0.0),
        SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.70),
    ):
        _某业务函数(ctx)
        ctx.识别点击画面 = Mock(return_value=结果)
        assert 机器人._尝试精准清零页面恢复失败(ctx, f"k{结果.可信度}") is False
        assert ctx.页面恢复失败 is True


def test_停止事件或宝石保护时不清零():
    日志: list[str] = []
    ctx = _上下文(日志)
    ctx.识别点击画面 = Mock(return_value=SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.9))
    ctx.脚本延时 = Mock()
    _某业务函数(ctx)
    ctx._宝石保护已触发 = True
    assert _机器人()._尝试精准清零页面恢复失败(ctx, "a") is False
    ctx._宝石保护已触发 = False
    机器人 = _机器人()
    机器人.停止事件.set()
    assert 机器人._尝试精准清零页面恢复失败(ctx, "b") is False
    ctx.识别点击画面.assert_not_called()


def test_真实宝石检测返回元组时按首项判断():
    日志: list[str] = []
    ctx = _上下文(日志)
    ctx.页面恢复失败 = True
    ctx.置脚本状态("过渡帧未知页")
    主页 = SimpleNamespace(页面="主世界主页", 世界="主世界", 可信度=0.9)
    图 = np.zeros((600, 800, 3), np.uint8)
    ctx._存在中央宝石危险模板 = lambda img: (False, "")
    assert ctx.尝试在确认安全主页时清零页面恢复失败(主页, 图) is False
    assert ctx.尝试在确认安全主页时清零页面恢复失败(主页, 图) is True
    ctx.页面恢复失败 = True
    ctx._存在中央宝石危险模板 = lambda img: (True, "宝石")
    for _ in range(3):
        assert ctx.尝试在确认安全主页时清零页面恢复失败(主页, 图) is False
