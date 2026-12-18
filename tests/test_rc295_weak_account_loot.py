"""rc295：打强对手吃力的号，刷资源时也优先打得赢的对手、战中要兵（12/18 用实际进账核对）。"""
from types import SimpleNamespace as NS
from unittest.mock import Mock

import numpy as np
import pytest

from 任务流程.主世界打鱼 import 战斗档案
from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务
from 任务流程.基础任务框架 import 任务上下文
from 模块 import 战斗奖励选择 as 奖
from 模块.检测 import 防空识别


@pytest.fixture
def 搜(monkeypatch):
    任务 = 搜索目标敌人任务.__new__(搜索目标敌人任务)
    任务.吃力, 任务.高级 = True, 0
    任务.ctx = NS(日志=[])
    任务.ctx.置脚本状态 = lambda 文, *a, **k: 任务.ctx.日志.append(文)
    monkeypatch.setattr(战斗档案, "打强对手吃力", lambda: 任务.吃力)
    monkeypatch.setattr(防空识别, "高级防空数", lambda *a: 任务.高级)
    return 任务


def _问(任务, 评分, 次=1, 门槛=2_000_000):
    图 = np.zeros((600, 800, 3), np.uint8)
    return 任务._弱对手值得打(任务.ctx, 图, {"战利品评分": 评分, "金币": 1}, 门槛, 次)


def test_没有高级防空_过半门槛就打(搜):
    assert _问(搜, 1_100_000, 3) is True
    assert 搜.ctx.本场目标战利品["金币"] == 1 and 搜.ctx.本场搜索次数 == 3
    assert not _问(搜, 900_000)                      # 太穷的还是不打
    搜.高级 = 2
    assert not _问(搜, 1_900_000)                    # 有高级防空：照原来的门槛和评分走


def test_打得好的号不变(搜):
    搜.吃力 = False
    assert not _问(搜, 1_900_000)


def test_识别出错照原来的走(搜, monkeypatch):
    monkeypatch.setattr(防空识别, "高级防空数", Mock(side_effect=RuntimeError("x")))
    assert not _问(搜, 1_900_000)


@pytest.mark.parametrize("吃力,战中,排位,点x", [(True, True, False, 561), (False, True, False, 401), (True, False, False, 401), (True, True, True, 401)])
def test_刷资源时弱号也要兵(monkeypatch, 吃力, 战中, 排位, 点x):
    卡 = [奖.奖励卡片(1, 401, "金币", 200000, "金币"), 奖.奖励卡片(2, 561, "冰霜大雪怪", None, "兵种")]
    monkeypatch.setattr(奖, "标题确认", lambda *a: True)
    monkeypatch.setattr(奖, "解析奖励卡片", lambda *a: 卡)
    monkeypatch.setattr(奖, "在战斗中弹出", lambda *a: 战中)
    monkeypatch.setattr(战斗档案, "打强对手吃力", lambda: 吃力)
    ctx = 任务上下文.__new__(任务上下文)
    ctx.局部OCR, ctx.置脚本状态, ctx.脚本延时 = Mock(return_value=[]), Mock(), lambda *a, **k: None
    ctx.点击已确认安全按钮 = Mock(return_value=True)
    ctx.识别点击画面 = Mock(return_value=NS(页面="战斗中", 可信度=0.96))
    ctx._获取点击页面识别器 = lambda: NS()
    ctx._拿星模式, ctx._本场为排位赛, ctx._补放奖励兵回调 = False, 排位, Mock()
    assert ctx.尝试选择战斗奖励()
    assert ctx.点击已确认安全按钮.call_args[0][0] == 点x


def test_要先认得出资源建筑才走弱对手这条():
    """rc299：镜头歪时防空也认不出，会被当成「没有高级防空」；先看认没认出建筑。"""
    import inspect

    源 = inspect.getsource(搜索目标敌人任务.执行单次搜索)
    assert "资源建筑数 >= 3 and self._弱对手值得打" in 源
    assert 源.index("检测结果列表 = self.检测器.检测(屏幕图像)") < 源.index("self._弱对手值得打")
