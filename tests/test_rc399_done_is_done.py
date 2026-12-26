"""rc399：竞赛打满了就等到结束再来（用户 12/26）；截不到图的死机两分钟就认出来。"""
from __future__ import annotations

import time
from types import SimpleNamespace as NS

import pytest

from 模块 import 收尾排班
from 线程 import 自动化机器人 as 机器
from tests.test_clan_games import 构造任务, 模拟游戏
from tests.test_rc388_restart_emulator import _人, _看

时 = 3600.0
现在 = 1_800_000_000.0


@pytest.mark.parametrize("记录, 满", [
    ({"结果": "已满分", "时间": 现在 - 40 * 时}, True),
    ({"结果": "入口异常", "时间": 现在 - 时, "个人积分": [10000, 10000], "个人积分时间": 现在 - 50 * 时}, True),    # 12/26 副号
    ({"结果": "已满分", "时间": 现在 - 25 * 24 * 时}, False),                                                    # 上个月的
    ({"结果": "已接任务", "时间": 现在 - 时, "个人积分": [10000, 10000], "个人积分时间": 现在 - 25 * 24 * 时}, False),   # 分数是上个月的
    ({"结果": "已有任务", "时间": 现在 - 时, "个人积分": [9100, 10000], "个人积分时间": 现在 - 时}, False),
    ({"结果": "已满分", "时间": 现在 + 50 * 时 - 6.9 * 24 * 时}, True),                                            # 七天的特别期，第一天就打满
    ({}, False), (None, False),
])
def test_这一期打满了才等到结束(记录, 满):
    到 = 现在 + 50 * 时
    assert 收尾排班.竞赛打满到(记录, 现在, 到) == (到 if 满 else 0.0)
    assert 收尾排班.竞赛打满到(记录, 到 + 1, 到) == 0.0 and 收尾排班.竞赛打满到(记录, 现在, 0.0) == 0.0


def test_上一期的满分不挡这一期(monkeypatch):
    旧 = {"结果": "非活动期", "时间": 现在 - 时, "个人积分": [10000, 10000], "个人积分时间": 现在 - 25 * 24 * 时, "下次检查时间": 0}
    新 = {**旧, "结果": "已有任务", "个人积分时间": 现在 - 时}
    monkeypatch.setattr(收尾排班, "竞赛截止", lambda *a: 现在 + 50 * 时)
    assert 收尾排班.竞赛现在有得做(旧, 现在) and not 收尾排班.竞赛现在有得做(新, 现在)
    还 = [收尾排班.事们({"部落竞赛检查记录": 记}, 现在, 打部落战=False, 做竞赛=True)[0].还能做 for 记 in (旧, 新)]
    assert 还[0] and not 还[1]


def _任务(monkeypatch, 记录, 剩秒):
    任务, 上下文, 日志, *_ = 构造任务(模拟游戏(个人积分="10000/10000"))
    上下文.数据库.状态["部落竞赛检查记录"] = 记录
    monkeypatch.setattr(任务, "_距结束秒", lambda: 剩秒)
    return 任务, 上下文, 日志


def test_打满以后不开面板_也不在最后半小时回去看(monkeypatch):
    for 剩 in (50 * 时, 20 * 60.0):
        任务, 上下文, _ = _任务(monkeypatch, {"结果": "已满分", "时间": time.time() - 30 * 时, "下次检查时间": 0}, 剩)
        说 = []
        monkeypatch.setattr(任务, "_日志", 说.append)
        monkeypatch.setattr(任务, "_流程", lambda: pytest.fail("打满了不该再开面板"))
        assert 任务.执行() and 任务.执行(进攻前=True)
        assert len(说) == 1 and "结束后再回来看领奖" in 说[0]                  # 只说一次，不再每场写一行


def test_刚看到打满_下次就排到结束(monkeypatch):
    任务, 上下文, _ = _任务(monkeypatch, {}, 50 * 时)
    assert 任务.执行() and 任务.结果 == "已满分"
    下次 = 上下文.数据库.状态["部落竞赛检查记录"]["下次检查时间"]
    assert 50 * 时 <= 下次 - time.time() <= 50 * 时 + 120


def test_截一次要等七十秒的死机_两分钟就重开(monkeypatch):
    人, 上, _, 做, _, 钟 = _人(monkeypatch)
    上.op = NS(上次截到时间=900.0)
    assert _看(人, 上, 钟, 5, 隔=70.0, 画=lambda 次: None) == 2 and "开" in 做


def test_第一张都没截到过也算(monkeypatch):
    from 核心.ADB屏幕 import ADB屏幕

    人, 上, _, 做, _, 钟 = _人(monkeypatch)
    上.op = ADB屏幕(NS(参考宽度=800, 参考高度=600))
    assert 上.op.上次截到时间 == 0.0
    assert _看(人, 上, 钟, 5, 隔=70.0, 画=lambda 次: None) == 2 and "开" in 做


def test_待命里截不到图会叫到死机判断():
    """识别点击画面 自己接住截图失败、只回 None：12/26 就是这样，死机判断从来没被叫到。"""
    from tests.test_manual_recovery_wait import 人工安全恢复等待测试

    架 = 人工安全恢复等待测试()
    人 = 架._创建机器人()
    架._启用虚拟待命时钟(人)
    问过 = []

    def 看(上下文, 页面, 图, 现在):
        问过.append((页面, 图))
        人.停止原因 = "测完了"
        人.停止事件.set()
        return False

    人._死机了就重开 = 看
    上 = NS(识别点击画面=lambda 强制=False: None, op=NS(截图中断=True), 置脚本状态=lambda *a: None, 页面恢复失败=True)
    try:
        assert 人._安全待命单次(上, None) is False and 问过 == [("", None)]
    finally:
        架.doCleanups()


def test_中间截到过就重新数(monkeypatch):
    人, 上, _, 做, _, 钟 = _人(monkeypatch)
    上.op = NS(上次截到时间=900.0)
    for _ in range(6):
        assert not 人._死机了就重开(上, "", None, 钟[0])
        钟[0] += 70.0
        上.op.上次截到时间 = 钟[0] - 5.0                                  # 两次失败中间截到过一张
    assert 做 == [] and 机器._安全待命单调时间 is not None
