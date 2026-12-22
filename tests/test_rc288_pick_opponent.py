"""rc288：拿星时跳过有高级防空、多半拿不到星的对手（12/18 用 125 场对照）。"""
import time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 任务流程.主世界打鱼 import 战斗档案
from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务
from 任务流程.主世界打鱼.进攻 import 进攻任务
from 模块.检测 import 防空识别

根 = Path(__file__).resolve().parents[1]
模板 = 根 / "img" / "防空火箭"
顶点 = [(点.x, 点.y) for 点 in 进攻任务.地图边界顶点]


# 143306 是 17 本防空、163712 是 16 本、140339 是 18 和 19 本、135835 是 18 本（rc355 起跟自己的本数比）。
@pytest.mark.parametrize("名,十六本,十九本", [
    ("143306", 4, 0), ("163712", 4, 0), ("140339", 4, 4), ("135835", 4, 4), ("171101", 0, 0)])
def test_实机对手_高级防空数(名, 十六本, 十九本):
    图 = cv2.imread(str(根 / "tests" / "fixtures" / "air_defense" / f"{名}.jpg"))
    assert 防空识别.高级防空数(图, 模板, 顶点, 19) == 十九本
    数, 高级 = 防空识别.高级防空数(图, 模板, 顶点), 十六本
    assert 数 == 高级 and type(数) is int        # 要写进 JSON 战斗档案，numpy 整数会让整条档案丢掉
    assert 高级 <= len(防空识别.查找防空火箭(图, 模板, 顶点))      # 原来的识别不变


def test_坏图不算():
    assert 防空识别.高级防空数(None, 模板) == 0
    assert 防空识别.高级防空数(np.zeros((600, 800, 3), np.uint8), 模板, 顶点) == 0


def _场(星, 高级=None, 天前=0.1):
    项 = {"时间": time.time() - 天前 * 86400, "星数": 星}
    if 高级 is not None:
        项["高级防空数"] = 高级
    return 项


def test_打得好的号不挑_弱号才挑():
    吃力 = 战斗档案.打强对手吃力
    assert 吃力([_场(0), _场(0), _场(1), _场(0)])
    assert not 吃力([_场(2), _场(1), _场(3), _场(0)])              # 大号：强对手也能拿星
    assert not 吃力([_场(0)] * 3)                                   # 场数太少，先照打
    assert not 吃力([_场(0, 天前=4)] * 12)                          # 太旧的不算，隔几天重新试
    assert 吃力([_场(0, 4)] * 5 + [_场(3, 0)] * 12)                 # 打弱对手赢的不能说明强对手打得过


@pytest.fixture
def 搜索(monkeypatch):
    任务 = 搜索目标敌人任务.__new__(搜索目标敌人任务)
    ctx = NS(_拿星模式=True, 日志=[], op=NS(获取屏幕图像cv=lambda *a, **k: np.zeros((600, 800, 3), np.uint8)),
            设置=NS(是否采集进攻界面图像=False))
    ctx.置脚本状态 = lambda 文, *a, **k: ctx.日志.append(文)
    任务.上下文 = ctx
    任务.等待下一个按钮出现 = lambda c: True
    任务.识别当前资源 = lambda c, i: {"金币": 1, "圣水": 1, "黑油": 1}
    任务.已出现图片 = lambda *a, **k: (False, (0, 0))
    任务.点击下一个按钮 = Mock(return_value=True)
    任务._读取搜索限制配置 = lambda c: (60, 600.0, 5)
    任务.吃力, 任务.高级, 任务.认不出 = True, 4, False
    任务._一个资源建筑都认不出 = lambda 图: 任务.认不出
    monkeypatch.setattr(战斗档案, "打强对手吃力", lambda: 任务.吃力)
    monkeypatch.setattr(防空识别, "高级防空数", lambda *a: 任务.高级)
    return 任务


def test_难打的换下一个_好打的就打(搜索):
    assert 搜索.执行单次搜索(搜索.上下文, 1, 0) is False
    assert "4 座高级防空" in 搜索.上下文.日志[-1]
    搜索.点击下一个按钮.assert_called_once()
    搜索.高级 = 0
    assert 搜索.执行单次搜索(搜索.上下文, 2, 0) is True
    assert 搜索.上下文.本场搜索次数 == 2
    搜索.点击下一个按钮.assert_called_once()


def test_翻够了还没有就照打(搜索):
    assert 搜索.执行单次搜索(搜索.上下文, 搜索.拿星最多挑几个, 0) is True
    搜索._读取搜索限制配置 = lambda c: (5, 600.0, 5)
    assert 搜索.执行单次搜索(搜索.上下文, 2, 0) is False
    assert 搜索.执行单次搜索(搜索.上下文, 3, 0) is True            # 总次数上限更小时也先照打，不触发搜索安全退出


def test_打得过的号见谁打谁(搜索):
    搜索.吃力 = False
    assert 搜索.执行单次搜索(搜索.上下文, 1, 0) is True


def test_识别出错照打(搜索, monkeypatch):
    monkeypatch.setattr(防空识别, "高级防空数", Mock(side_effect=RuntimeError("x")))
    assert 搜索.执行单次搜索(搜索.上下文, 1, 0) is True


def test_镜头歪了一个建筑都认不出_不开打(搜索):
    """rc299：12/19 01:52 镜头歪着认出 0 个资源建筑也开打，进去不敢下兵，白等 4 分钟。"""
    搜索.高级, 搜索.认不出 = 0, True
    搜索._读取搜索限制配置 = lambda c: (60, 600.0, 3)
    assert 搜索.执行单次搜索(搜索.上下文, 1, 0) is False
    assert "认不出资源建筑" in 搜索.上下文.日志[-1]
    assert 搜索.执行单次搜索(搜索.上下文, 2, 0) is False
    assert 搜索.点击下一个按钮.call_count == 2
    assert 搜索.执行单次搜索(搜索.上下文, 3, 0) is False       # 连着 3 个都认不出：退回主页重新拉远
    assert "镜头可能歪了" in 搜索._搜索熔断原因 and 搜索.点击下一个按钮.call_count == 2
