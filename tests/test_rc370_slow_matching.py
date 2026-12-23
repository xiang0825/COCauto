"""rc370：游戏匹配变慢时，边翻边降低「抢多少才值得打」（12/23 17:45 按 7 秒一个算线，实际 25 秒一个，连翻七个没打）。"""
from __future__ import annotations

import time
from types import SimpleNamespace as NS

import pytest

from 任务流程.主世界打鱼 import 挑对手
from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务

各家 = tuple(float(万 * 10_000) for 万 in (91, 95, 100, 105, 111, 115, 120, 126, 130, 135, 140, 151, 160, 170, 184, 200))


def 挑(秒=7.0):
    return 挑对手.挑法(NS(估=lambda 评分, 难, 易=None: 评分 * 0.8), 挑对手.算及格线(list(各家), 秒), None, 各家, 秒)


def test_慢了就降_快了就回来_没翻过不变():
    甲 = 挑()
    assert 甲.照实测(0, 30.0) is 甲
    慢 = 甲.照实测(3, 90.0)
    assert 慢.每翻秒 == pytest.approx(97 / 4) and 慢.及格线 < 甲.及格线 * 0.92
    assert 甲.照实测(3, 12.0).及格线 >= 甲.及格线
    assert 甲.照实测(1, 9999.0).每翻秒 == 挑对手.每翻最慢, "切出去或断线那种久等不能把线拉到底"
    assert 慢.及格线 >= min(各家)


def test_老挑法没带各家_照原来的线():
    老 = 挑对手.挑法(None, 1_690_000.0)
    assert 老.照实测(5, 200.0) is 老


def _搜(monkeypatch, 过了秒, 第几个):
    任务 = object.__new__(搜索目标敌人任务)
    任务._用户门槛, 任务._翻计时起 = 0, 100.0
    monkeypatch.setattr("任务流程.主世界打鱼.搜索敌人.time.perf_counter", lambda: 100.0 + 过了秒)
    monkeypatch.setattr(搜索目标敌人任务, "_看对手", lambda 自, 图: NS(难度=0.0, 高级防空=0, 说法=""))
    monkeypatch.setattr(搜索目标敌人任务, "_记对手", lambda *a: None)
    话, 上下文 = [], NS()
    上下文.置脚本状态 = lambda 文, **k: 话.append(文)
    打 = 任务._这家划算(上下文, 挑(), None, {"战利品评分": 1_750_000}, 7.0, 8, 第几个)      # 估 140 万
    return 打, 话[-1]


def test_同一家_匹配快就再翻_匹配慢就打(monkeypatch):
    打, 话 = _搜(monkeypatch, 14.0, 3)
    assert not 打 and "换下一个" in 话
    打, 话 = _搜(monkeypatch, 60.0, 3)
    assert 打 and "够" in 话


def test_重开程序接着用上次量到的速度_太久的不用():
    任务 = object.__new__(搜索目标敌人任务)

    def 上下文(记):
        return NS(数据库=NS(获取最新完整状态=lambda: NS(状态数据={"搜敌战利品分布": {"每翻秒": 记}})))

    assert 任务._上次每翻秒(上下文([26.0, time.time() - 600])) == 26.0
    assert 任务._上次每翻秒(上下文([26.0, time.time() - 3 * 3600])) == 挑对手.默认每翻秒
    for 坏 in (None, [], "x", [0, time.time()], ["a", 1]):
        assert 任务._上次每翻秒(上下文(坏)) == 挑对手.默认每翻秒


def test_翻过一个就记下速度(monkeypatch):
    上下文 = NS(置脚本状态=lambda *a, **k: None)
    任务 = object.__new__(搜索目标敌人任务)
    任务._用户门槛, 任务._翻计时起 = 0, 100.0
    monkeypatch.setattr("任务流程.主世界打鱼.搜索敌人.time.perf_counter", lambda: 100.0 + 27.0)
    monkeypatch.setattr(搜索目标敌人任务, "_看对手", lambda 自, 图: NS(难度=0.0, 高级防空=0, 说法=""))
    monkeypatch.setattr(搜索目标敌人任务, "_记对手", lambda *a: None)
    任务._这家划算(上下文, 挑(), None, {"战利品评分": 100_000}, 7.0, 8, 1)
    assert not hasattr(上下文, "_每翻秒记录")
    任务._这家划算(上下文, 挑(), None, {"战利品评分": 100_000}, 7.0, 8, 2)
    assert 上下文._每翻秒记录[0] == 17.0
