"""rc182 #7：资源搜敌门槛自适应微调。"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock

from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务


def _任务():
    return object.__new__(搜索目标敌人任务)


def _ctx(历史=None):
    return SimpleNamespace(置脚本状态=Mock(), 设置=None, 数据库=None, 机器人标志="t", _搜敌自适应历史=历史 or [])


def test_样本不足保持原参数():
    间隔, 降幅, 说明 = _任务().计算自适应递减参数(_ctx(), 10, 0.10, None)
    assert (间隔, 降幅, 说明) == (10, 0.10, "")


def test_近期普遍很慢放大降幅且有上限():
    历史 = [{"次数": 40, "单次秒": 4.0, "命中": True}] * 6
    间隔, 降幅, _ = _任务().计算自适应递减参数(_ctx(历史), 10, 0.10, None)
    assert 间隔 == 10 and abs(降幅 - 0.15) < 1e-9
    _, 降幅, _ = _任务().计算自适应递减参数(_ctx(历史), 10, 0.18, None)
    assert 降幅 <= 0.20


def test_近期命中很快降幅减半但不低于3个百分点():
    历史 = [{"次数": 3, "单次秒": 4.0, "命中": True}] * 6
    _, 降幅, 说明 = _任务().计算自适应递减参数(_ctx(历史), 10, 0.10, None)
    assert abs(降幅 - 0.05) < 1e-9 and "较快" in 说明
    _, 降幅, _ = _任务().计算自适应递减参数(_ctx(历史), 10, 0.04, None)
    assert 降幅 == 0.03


def test_单次搜索高耗时缩短递减间隔且不低于下限():
    间隔, _, 说明 = _任务().计算自适应递减参数(_ctx(), 10, 0.10, 9.0)
    assert 间隔 == 7 and "偏慢" in 说明
    间隔, _, _ = _任务().计算自适应递减参数(_ctx(), 10, 0.10, 30.0)
    assert 间隔 == 5
    间隔, _, _ = _任务().计算自适应递减参数(_ctx(), 10, 0.10, 3.0)
    assert 间隔 == 10


def test_历史有界且记录命中与未命中():
    任务 = _任务()
    ctx = _ctx()
    for i in range(30):
        任务._记录搜索历史(ctx, i + 1, (i + 1) * 4.0, i % 2 == 0)
    assert len(ctx._搜敌自适应历史) == 任务.自适应历史长度
    assert ctx._搜敌自适应历史[-1]["单次秒"] == 4.0


def test_按阶段计算目标不低于下限():
    任务 = _任务()
    ctx = _ctx()
    任务._读取配置数值 = Mock(return_value=100_000)
    assert 任务.按阶段计算搜索目标(ctx, 1_000_000, 2, 0.15, 20) == 700_000
    assert 任务.按阶段计算搜索目标(ctx, 1_000_000, 20, 0.15, 200) == 100_000


def test_关闭开关回到原行为():
    ctx = SimpleNamespace(设置=SimpleNamespace(启用搜索门槛自适应=False))
    assert 搜索目标敌人任务._是否启用搜索门槛自适应(ctx) is False
    ctx = SimpleNamespace(设置=None, 数据库=None)
    assert 搜索目标敌人任务._是否启用搜索门槛自适应(ctx) is True
