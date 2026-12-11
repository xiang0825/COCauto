"""第 11 项：搜得太容易时按近期战利品分布抬高起始门槛（只抬不降，有上限）。"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock

from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务


class _库:
    def __init__(self, 旧评分=None):
        self.写入 = []
        self._状态 = {"搜敌战利品分布": {"评分": 旧评分}} if 旧评分 else {}

    def 获取最新完整状态(self, 标志):
        return SimpleNamespace(状态数据=dict(self._状态))

    def 更新状态(self, 标志, 类型, 数据):
        self.写入.append((类型, 数据))


def _任务():
    return object.__new__(搜索目标敌人任务)


def _ctx(库=None, **设置):
    return SimpleNamespace(
        置脚本状态=Mock(), 设置=SimpleNamespace(**设置) if 设置 else None,
        数据库=库 or _库(), 机器人标志="t",
    )


def test_样本不足不抬():
    任务, ctx = _任务(), _ctx()
    for v in range(10):
        任务._记录战利品评分(ctx, 3_000_000)
    assert 任务.计算起始门槛(ctx, 700_000) == (700_000, "")


def test_按60分位抬高且不超过3倍():
    任务, ctx = _任务(), _ctx()
    for v in range(1, 31):
        任务._记录战利品评分(ctx, v * 100_000)  # 10万..300万
    门槛, 说明 = 任务.计算起始门槛(ctx, 700_000)
    assert 门槛 == 1_900_000 and "700000→1900000" in 说明
    for v in range(30):
        任务._记录战利品评分(ctx, 9_000_000)
    门槛, _ = 任务.计算起始门槛(ctx, 700_000)
    assert 门槛 == 2_100_000  # 3 倍上限


def test_绝对上限与只抬不降():
    任务, ctx = _任务(), _ctx()
    for v in range(40):
        任务._记录战利品评分(ctx, 9_000_000)
    assert 任务.计算起始门槛(ctx, 2_000_000)[0] == 4_000_000
    低 = _ctx()
    for v in range(40):
        任务._记录战利品评分(低, 300_000)
    assert 任务.计算起始门槛(低, 700_000) == (700_000, "")


def test_分布有界_每10个落盘一次_跨重启读回():
    任务, 库 = _任务(), _库()
    ctx = _ctx(库)
    for v in range(95):
        任务._记录战利品评分(ctx, 1_000_000 + v)
    assert len(ctx._搜敌战利品分布) == 任务.战利品分布长度
    assert len(库.写入) == 9 and 库.写入[-1][0] == "搜敌战利品分布"
    新ctx = _ctx(_库(旧评分=库.写入[-1][1]["评分"]))
    assert len(任务._战利品分布(新ctx)) == 60


def test_无效评分不记录():
    任务, ctx = _任务(), _ctx()
    for v in (0, None, "x", -5):
        任务._记录战利品评分(ctx, v)
    assert 任务._战利品分布(ctx) == []


def test_开关读取():
    assert 搜索目标敌人任务._是否启用门槛自动抬升(_ctx(启用搜索门槛自动抬升=False)) is False
    assert 搜索目标敌人任务._是否启用门槛自动抬升(_ctx(启用搜索门槛自动抬升=True)) is True


def _跑搜索(ctx, 命中条件, 最多=40):
    """驱动 执行()：执行单次搜索 由 命中条件(次数, 门槛) 决定，返回每次用的门槛。"""
    任务 = _任务()
    任务.上下文 = ctx
    任务._读取搜索限制配置 = lambda c: (最多, 9999.0, 10)
    任务._是否启用搜索门槛自适应 = staticmethod(lambda c: False)
    用过 = []

    def 单次(c, 次数, 门槛):
        用过.append(门槛)
        return 命中条件(次数, 门槛)

    任务.执行单次搜索 = 单次
    任务.异常处理 = Mock(side_effect=AssertionError)
    ctx.脚本延时 = Mock()
    ctx.停止事件 = None
    return 任务.执行(), 用过


def test_执行_抬高门槛一个周期后回到用户门槛():
    库 = _库(旧评分=[2_000_000] * 30)
    ctx = _ctx(库, 启用搜索门槛自动抬升=True)
    ctx.数据库.获取机器人设置 = lambda 标志: SimpleNamespace(
        欲进攻的最小资源=700_000, 搜索目标递减间隔次数=10, 搜索目标每次降幅比例=0.1,
        搜索目标最低下限=100_000, 启用搜索门槛自适应=False, 启用搜索门槛自动抬升=True,
    )
    结果, 用过 = _跑搜索(ctx, lambda 次数, 门槛: 次数 == 12)
    assert 结果 is True
    assert 用过[:10] == [2_000_000] * 10
    assert 用过[10:12] == [700_000, 700_000]
