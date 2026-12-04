"""rc182 #5：外围打光提前撤退判定与严格两步护栏。"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from 任务流程.主世界打鱼 import 提前撤退 as 撤
from 任务流程.主世界打鱼.提前撤退 import 提前撤退判定, 提前撤退参数
from 数据库.任务数据库 import 机器人设置


def _判定():
    return 提前撤退判定(初始金币=400_000, 初始圣水=400_000, 初始黑油=4_000, 开始时间=0.0)


def test_默认关闭():
    assert 机器人设置().启用外围打光提前撤退 is False
    ctx = SimpleNamespace(设置=机器人设置(), 数据库=None)
    assert 撤.是否启用提前撤退(ctx) is False
    回营 = Mock()
    assert 撤.监控并执行提前撤退(回营, ctx) == "未启用"
    回营.点击放弃战斗按钮.assert_not_called()


def test_观测期内与仍在推进时不触发():
    判 = _判定()
    判.加入样本(5, 20_000, 5_000, 100, 60)
    判.加入样本(16, 20_000, 5_000, 100, 60)
    assert 判.判定(16)[0] is False  # 观测期未过
    判 = _判定()
    判.加入样本(20, 300_000, 300_000, 3_000, 30)
    判.加入样本(31, 200_000, 250_000, 2_500, 38)
    触发, 说明 = 判.判定(31)
    assert 触发 is False and "仍在推进" in 说明


def test_打光且停滞触发():
    判 = _判定()
    判.加入样本(20, 25_000, 3_000, 100, 62)
    判.加入样本(31, 24_000, 3_000, 100, 62)
    触发, 说明 = 判.判定(31)
    assert 触发 and "近打光" in 说明


def test_有剩余但长时间停滞也触发且保星区间不触发():
    判 = _判定()
    for t in range(20, 60, 3):
        判.加入样本(t, 150_000, 150_000, 2_000, 33)
    assert 判.判定(59)[0] is True
    判 = _判定()
    for t in range(20, 60, 3):
        判.加入样本(t, 150_000, 150_000, 2_000, 45)
    触发, 说明 = 判.判定(59)
    assert 触发 is False and "接近一星" in 说明


def test_剩余不低但停滞未满长停滞不触发():
    判 = _判定()
    判.加入样本(20, 150_000, 150_000, 2_000, 33)
    判.加入样本(31, 150_000, 150_000, 2_000, 33)
    assert 判.判定(31)[0] is False


def _上下文(确认率=100.0, 玩法设置=None):
    设置 = 玩法设置 or 机器人设置(启用外围打光提前撤退=True)
    return SimpleNamespace(
        设置=设置,
        数据库=None,
        机器人标志="t",
        本场目标战利品={"金币": 400_000, "圣水": 400_000, "黑油": 4_000},
        置脚本状态=Mock(),
        脚本延时=Mock(),
        停止事件=None,
        _确认率=确认率,
    )


def test_单位未全部投放或速刷不适用():
    ctx = _上下文()
    with patch("任务流程.主世界打鱼.进攻.进攻任务.汇总本场投放确认率", return_value={"总确认率": 80.0}):
        assert 撤.适用本场(ctx)[0] is False
    with patch("任务流程.主世界打鱼.进攻.进攻任务.汇总本场投放确认率", return_value={"总确认率": 100.0}):
        assert 撤.适用本场(ctx)[0] is True
        ctx.设置 = 机器人设置(启用外围打光提前撤退=True, 是否快速刷资源=True)
        assert 撤.适用本场(ctx)[0] is False


def _回营(确认点=(500, 330), ocr文本="要结束战斗吗？确定"):
    回营 = Mock()
    回营._定位放弃确认按钮 = Mock(return_value=确认点)
    回营.ocr引擎 = Mock(return_value=([[[[0, 0]], ocr文本, 0.9]], None))
    回营.点击放弃战斗按钮 = Mock(return_value=True)
    回营._当前已确认结算页 = Mock(return_value=False)
    return 回营


def _战斗中上下文():
    ctx = _上下文()
    ctx.识别点击画面 = Mock(return_value=SimpleNamespace(页面="战斗中"))
    ctx.op = SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), np.uint8)))
    ctx._存在中央宝石危险模板 = Mock(return_value=(False, ""))
    ctx.点击已确认安全按钮 = Mock(return_value=True)
    return ctx


def test_两步撤退正常路径只点一次结束和一次确定():
    ctx = _战斗中上下文()
    回营 = _回营()
    assert 撤._执行两步撤退(回营, ctx, "x") == "已撤退"
    回营.点击放弃战斗按钮.assert_called_once()
    ctx.点击已确认安全按钮.assert_called_once_with(500, 330, 延时=100)
    assert ctx._本场提前撤退 is True


def test_确认框有宝石或危险词绝不点确定():
    ctx = _战斗中上下文()
    ctx._存在中央宝石危险模板 = Mock(return_value=(True, "宝石"))
    assert 撤._执行两步撤退(_回营(), ctx, "x") == "中止"
    ctx.点击已确认安全按钮.assert_not_called()

    ctx = _战斗中上下文()
    assert 撤._执行两步撤退(_回营(ocr文本="使用宝石跳过"), ctx, "x") == "中止"
    ctx.点击已确认安全按钮.assert_not_called()

    ctx = _战斗中上下文()
    assert 撤._执行两步撤退(_回营(确认点=None), ctx, "x") == "中止"
    ctx.点击已确认安全按钮.assert_not_called()


def test_点击前已非战斗中不点击任何按钮():
    ctx = _战斗中上下文()
    ctx.识别点击画面 = Mock(return_value=SimpleNamespace(页面="战斗结算"))
    回营 = _回营()
    assert 撤._执行两步撤退(回营, ctx, "x") == "中止"
    回营.点击放弃战斗按钮.assert_not_called()


def test_第一步后已进入结算直接交回回营链():
    ctx = _战斗中上下文()
    回营 = _回营()
    回营._当前已确认结算页 = Mock(return_value=True)
    assert 撤._执行两步撤退(回营, ctx, "x") == "已撤退"
    ctx.点击已确认安全按钮.assert_not_called()


def test_回营任务执行时无论是否撤退都走原结算链():
    from 任务流程.主世界打鱼.等待战斗结束并回营 import 等待战斗结束并回营任务

    任务 = object.__new__(等待战斗结束并回营任务)
    任务.上下文 = SimpleNamespace(
        数据库=SimpleNamespace(获取机器人设置=lambda _: SimpleNamespace(是否快速刷资源=False)),
        机器人标志="t",
        置脚本状态=Mock(),
    )
    任务.等待回营地按钮出现 = Mock(return_value=True)
    for 返回 in ("已撤退", "未触发", "中止"):
        with patch("任务流程.主世界打鱼.提前撤退.监控并执行提前撤退", return_value=返回):
            assert 任务.执行() is True
    assert 任务.等待回营地按钮出现.call_count == 3
    with patch("任务流程.主世界打鱼.提前撤退.监控并执行提前撤退", side_effect=RuntimeError("boom")):
        assert 任务.执行() is True
