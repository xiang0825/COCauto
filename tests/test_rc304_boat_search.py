"""rc304：找去夜世界的船，拖动起点不能压在按钮上；船压在按钮下时把地图往里拖。

12/19 04:36 实机：第一帧船在 (83,446)，压在战斗按钮旁边；接着竖向路线的起点全压在按钮上，
地图不动，日志写「已到边缘」，拖了 2 分钟没找到。从空地往上拖两下船就在 (187,240)、0.93 分。
"""
from types import SimpleNamespace as NS
from unittest.mock import Mock

import numpy as np
import pytest

from 任务流程.世界跳转 import 进入世界基类 as 模块
from 任务流程.世界跳转.到主世界任务 import 到主世界任务
from 任务流程.世界跳转.到夜世界任务 import 到夜世界任务
from 模块.画面几何 import 点在主页HUD内


@pytest.mark.parametrize("类", [到夜世界任务, 到主世界任务])
def test_每条拖动路线的起点都在空地上(类):
    for 路 in 类.世界入口搜索滑动路径:
        for dx in (-5, 5):                       # 滑动屏幕会随机偏 5
            for dy in (-5, 5):
                assert not 点在主页HUD内(路.起点[0] + dx, 路.起点[1] + dy, 边距=0), 路


def test_先往西南海岸找():
    第一, 第二 = 到夜世界任务.世界入口搜索滑动路径[:2]
    for 路 in (第一, 第二):                        # 手指往右上拖＝镜头往左下走
        assert 路.终点[0] > 路.起点[0] and 路.终点[1] < 路.起点[1] - 200


@pytest.mark.parametrize("船", [(83, 446), (181, 543), (760, 470), (640, 60), (60, 300)])
def test_压着的船往画面中间拖(船):
    路 = 进入 = 模块.进入世界任务基类._拉船出来(船)
    assert 进入 is 路
    for dx in (-5, 5):
        for dy in (-5, 5):
            assert not 点在主页HUD内(路.起点[0] + dx, 路.起点[1] + dy, 边距=0)
    新 = (船[0] + 路.终点[0] - 路.起点[0], 船[1] + 路.终点[1] - 路.起点[1])
    assert not 点在主页HUD内(*新), 新


def _任务(画面, 找):
    任务 = object.__new__(到夜世界任务)
    时 = NS(现=0.0)
    ctx = NS(op=NS(获取屏幕图像cv=Mock(side_effect=画面)), 置脚本状态=Mock(), 页面恢复失败=False,
             脚本延时=lambda 毫秒: setattr(时, "现", 时.现 + 毫秒 / 1000), 点击=Mock(return_value=True),
             请求任务计划等待=Mock())
    任务.上下文, 任务.状态文本 = ctx, "夜世界"
    任务.滑动屏幕 = Mock(side_effect=lambda *a: ctx.脚本延时(1000))
    任务.是否在目标世界 = Mock(return_value=False)
    任务.识别当前世界 = Mock(return_value=NS(当前世界="主世界"))
    任务._页面级确认目标世界 = Mock(return_value=False)
    任务._等待目标世界确认 = Mock(return_value=True)
    次 = iter(找)

    def 查找(图):
        压着, 结果 = next(次)
        任务._HUD内入口候选 = 压着
        return 结果

    任务.查找世界入口 = 查找
    return 任务, ctx, 时


def _随机图(n):
    return np.random.default_rng(n).integers(0, 255, (600, 800, 3), dtype=np.uint8)


没有 = (False, (0, 0), 0.7)


def test_船压在按钮下_拖出来就点(monkeypatch):
    任务, ctx, 时 = _任务([_随机图(i) for i in range(20)], [((83, 446), 没有), (None, (True, (300, 300), 0.93))])
    monkeypatch.setattr(模块.time, "time", lambda: 时.现)
    assert 任务.执行() is True
    路 = 任务._拉船出来((83, 446))
    assert 任务.滑动屏幕.call_args_list[0].args[1:] == (路.起点, 路.终点)
    ctx.点击.assert_called_once_with(300, 300)


def test_拖不动就改走固定路线(monkeypatch):
    同 = np.full((600, 800, 3), 90, np.uint8)
    任务, ctx, 时 = _任务([同] * 60, [((83, 446), 没有)] * 50)
    monkeypatch.setattr(模块.time, "time", lambda: 时.现)
    assert 任务.执行() is False
    起终 = [c.args[1:] for c in 任务.滑动屏幕.call_args_list]
    拉 = 任务._拉船出来((83, 446))
    assert 起终[0] == (拉.起点, 拉.终点) and 起终.count((拉.起点, 拉.终点)) == 1
    assert 起终[1] == (任务.世界入口搜索滑动路径[0].起点, 任务.世界入口搜索滑动路径[0].终点)


def test_第一眼没看到船先拉远一次再拖(monkeypatch):
    """rc308：点过建造菜单条目后镜头是拉近的，12/19 07:05 拖满 2 分钟没找到。"""
    任务, ctx, 时 = _任务([_随机图(i) for i in range(30)],
                      [(None, 没有), (None, 没有), (None, (True, (300, 300), 0.93))])
    次序 = []
    ctx.游戏内拉远视距 = lambda *a, **k: 次序.append("拉远") or True
    任务.滑动屏幕 = Mock(side_effect=lambda *a: 次序.append("拖"))
    monkeypatch.setattr(模块.time, "time", lambda: 时.现)
    assert 任务.执行() is True
    assert 次序 == ["拉远", "拖"]


def test_船压在按钮下不用拉远直接往里拖(monkeypatch):
    任务, ctx, 时 = _任务([_随机图(i) for i in range(20)], [((83, 446), 没有), (None, (True, (300, 300), 0.93))])
    ctx.游戏内拉远视距 = Mock()
    monkeypatch.setattr(模块.time, "time", lambda: 时.现)
    assert 任务.执行() is True
    ctx.游戏内拉远视距.assert_not_called()
