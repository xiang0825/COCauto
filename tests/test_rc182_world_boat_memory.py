"""rc182 #1：切夜世界找船记忆、无效拖动让步与阶梯退避。"""

from __future__ import annotations

import importlib
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from 任务流程.世界跳转.到夜世界任务 import 到夜世界任务


def _随机画面(种子: int) -> np.ndarray:
    return np.random.default_rng(种子).integers(0, 255, (600, 800, 3), dtype=np.uint8)


def _构造任务(画面序列, 入口序列):
    模块 = importlib.import_module("任务流程.世界跳转.进入世界基类")
    时钟 = SimpleNamespace(当前时间=0.0)
    画面迭代 = iter(画面序列)
    最后画面 = {"图": 画面序列[-1]}

    def 取图(*_a, **_k):
        try:
            最后画面["图"] = next(画面迭代)
        except StopIteration:
            pass
        return 最后画面["图"]

    上下文 = SimpleNamespace(
        op=SimpleNamespace(获取屏幕图像cv=Mock(side_effect=取图)),
        脚本延时=lambda 毫秒: setattr(时钟, "当前时间", 时钟.当前时间 + 毫秒 / 1000),
        置脚本状态=Mock(),
        页面恢复失败=False,
        点击=Mock(return_value=True),
        请求任务计划等待=Mock(),
    )
    任务 = object.__new__(到夜世界任务)
    任务.上下文 = 上下文
    任务.状态文本 = "夜世界"
    任务.船模板路径 = "船.bmp"
    任务.滑动配置 = SimpleNamespace(起点=(1, 1), 终点=(2, 2))
    任务.滑动屏幕 = Mock(side_effect=lambda *a, **k: setattr(时钟, "当前时间", 时钟.当前时间 + 3))
    任务.是否在目标世界 = Mock(return_value=False)
    任务.识别当前世界 = Mock(return_value=SimpleNamespace(当前世界="主世界"))
    任务._页面级确认目标世界 = Mock(return_value=False)
    任务.查找世界入口 = Mock(side_effect=入口序列)
    任务._等待目标世界确认 = Mock(return_value=True)
    return 模块, 时钟, 上下文, 任务


def _运行(模块, 时钟, 任务):
    原 = 模块.time.time
    模块.time.time = lambda: 时钟.当前时间
    try:
        return 任务.执行()
    finally:
        模块.time.time = 原


def test_成功命中后记住拖动方向下次优先使用():
    画面 = [_随机画面(i) for i in range(40)]
    入口 = [(False, (0, 0), 0.0)] * 2 + [(True, (230, 430), 0.9)]
    模块, 时钟, 上下文, 任务 = _构造任务(画面, 入口)
    assert _运行(模块, 时钟, 任务) is True
    记忆 = 上下文._世界入口搜索记忆["夜世界"]
    # 两次拖动（第 1、2 条路径）后命中 → 记住第 2 条（序号 1）
    assert 记忆["滑动序号"] == 1
    assert 记忆["拖动次数"] == 2
    assert 记忆["坐标"] == (230, 430)
    assert 上下文._世界入口连续失败次数 == 0

    # 第二次切夜：第一条拖动应直接使用记忆方向
    任务.查找世界入口 = Mock(side_effect=[(False, (0, 0), 0.0), (True, (230, 430), 0.9)])
    任务.滑动屏幕.reset_mock()
    任务._获取本轮搜索滑动配置 = Mock(wraps=任务._获取本轮搜索滑动配置)
    assert _运行(模块, 时钟, 任务) is True
    首次序号 = 任务._获取本轮搜索滑动配置.call_args_list[0].args[0]
    assert 首次序号 % len(任务.世界入口搜索滑动路径) == 1


def test_未拖动直接命中不清空已有记忆():
    画面 = [_随机画面(i) for i in range(5)]
    模块, 时钟, 上下文, 任务 = _构造任务(画面, [(True, (230, 430), 0.9)])
    上下文._世界入口搜索记忆 = {"夜世界": {"滑动序号": 4}}
    assert _运行(模块, 时钟, 任务) is True
    assert 上下文._世界入口搜索记忆["夜世界"]["滑动序号"] == 4
    任务.滑动屏幕.assert_not_called()


def test_地图无位移时提前停止空拖并阶梯退避():
    同一画面 = np.full((600, 800, 3), 90, dtype=np.uint8)
    模块, 时钟, 上下文, 任务 = _构造任务([同一画面], [(False, (0, 0), 0.0)] * 50)
    assert _运行(模块, 时钟, 任务) is False
    # 连续 3 次无位移即停，不会把 120 秒都耗在空拖上
    assert 任务.滑动屏幕.call_count == 任务.入口搜索连续无效拖动上限
    # 每个方向只拖一次，不重复无效方向
    路径 = [(c.args[1], c.args[2]) for c in 任务.滑动屏幕.call_args_list]
    assert len(set(路径)) == len(路径)
    上下文.请求任务计划等待.assert_called_once_with(60, "夜世界入口暂不可用")

    # 第二、三、四次失败：60 → 180 → 300 → 300
    for 期望 in (180, 300, 300):
        上下文.请求任务计划等待.reset_mock()
        任务.滑动屏幕.reset_mock()
        任务.查找世界入口 = Mock(return_value=(False, (0, 0), 0.0))
        assert _运行(模块, 时钟, 任务) is False
        上下文.请求任务计划等待.assert_called_once_with(期望, "夜世界入口暂不可用")


def test_拖动有位移时不误判空拖():
    画面 = [_随机画面(i) for i in range(400)]
    模块, 时钟, 上下文, 任务 = _构造任务(画面, [(False, (0, 0), 0.0)] * 400)
    assert _运行(模块, 时钟, 任务) is False
    # 画面一直在变：按原 120 秒预算轮换拖动，多于空拖上限
    assert 任务.滑动屏幕.call_count > 任务.入口搜索连续无效拖动上限
    日志 = " ".join(str(c.args[0]) for c in 上下文.置脚本状态.call_args_list)
    assert "地图无位移" not in 日志


def test_读图失败按有位移处理():
    任务 = object.__new__(到夜世界任务)
    上下文 = SimpleNamespace(op=SimpleNamespace(获取屏幕图像cv=Mock(side_effect=RuntimeError("x"))))
    缩略 = 任务._地图区缩略图(np.zeros((600, 800, 3), dtype=np.uint8))
    assert 任务._拖动无地图位移(上下文, 缩略) is False
    assert 任务._拖动无地图位移(上下文, None) is False


def _真实入口任务():
    from 模块.检测.模板匹配器 import 模板匹配引擎

    任务 = object.__new__(到夜世界任务)
    任务.上下文 = SimpleNamespace(置脚本状态=Mock())
    任务.状态文本 = "夜世界"
    任务.船模板路径 = (
        "夜世界的船1.bmp|夜世界的船5.bmp|夜世界的船7.bmp|"
        "夜世界的船16比9_1.bmp|夜世界的船16比9_2.bmp"
    )
    任务.模板识别 = 模板匹配引擎()
    return 任务


def _读图(名):
    import cv2
    from pathlib import Path

    return cv2.imread(str(Path(__file__).resolve().parent / "fixtures" / 名))


def test_新版16比9整船模板命中实机画面并点船身():
    任务 = _真实入口任务()
    命中, (x, y), 分数 = 任务.查找世界入口(_读图("home_boat_visible_rc182.png"))
    assert 命中 and 分数 >= 0.9
    # 船身在 (186..226, 395..440)，点击点必须落在船身内，不能沿用旧的 (-25,+26)
    assert 186 <= x <= 226 and 400 <= y <= 440


def test_船被底栏遮住时新模板不误命中():
    任务 = _真实入口任务()
    命中, _, _ = 任务.查找世界入口(_读图("home_boat_hidden_rc182.png"))
    assert not 命中


def test_整船模板点击偏移只作用于新模板():
    任务 = object.__new__(到夜世界任务)
    assert 任务._整船模板点击偏移("img/夜世界的船16比9_1.bmp") == (0, 6)
    assert 任务._整船模板点击偏移("夜世界的船16比9_2.bmp") == (5, 12)
    assert 任务._整船模板点击偏移("夜世界的船1.bmp") is None
    assert 任务._整船模板点击偏移(None) is None
    import inspect

    源码 = inspect.getsource(到夜世界任务.__init__)
    assert "夜世界的船16比9_1.bmp" in 源码 and "夜世界的船16比9_2.bmp" in 源码
