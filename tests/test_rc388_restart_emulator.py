"""rc388：模拟器跑太久会死机（用户 12/25），到设定的钟头就关掉重开；已经死机的不等到点。"""
from __future__ import annotations

import sys
import threading
from types import SimpleNamespace as NS

import numpy as np
import pytest

from 工具包 import 崩溃看护, 模拟器重开 as 库, 进程内存
from 线程 import 自动化机器人 as 机器

BS = 库.程序.replace("MacOS/BlueStacks", "MacOS/hd-adb")


@pytest.mark.parametrize("文,秒", [("02:35:54\n", 9354), ("   05:07", 307), ("1-00:00:10", 86410), ("", None), ("坏了", None)])
def test_reads_how_long_a_process_has_been_open(monkeypatch, 文, 秒):
    monkeypatch.setattr(进程内存.subprocess, "run", lambda *a, **k: NS(stdout=文))
    assert 进程内存.开了多久秒(1) == 秒


def _人(monkeypatch, *, 开了=4 * 3600.0, 占=None, 几时=3, 页="主世界主页", 退得掉=True):
    做, 说, 钟 = [], [], [1000.0]
    monkeypatch.setattr(机器.time, "monotonic", lambda: 钟[0])
    monkeypatch.setattr(库, "开了多久秒", lambda 路: 开了)
    monkeypatch.setattr(库, "太大了", lambda 路: 占)
    monkeypatch.setattr(库, "占多少MB", lambda 路: 3300.0)
    monkeypatch.setattr(库, "正常退出", lambda **k: 做.append("退") or 退得掉)
    monkeypatch.setattr(库, "强行结束", lambda **k: 做.append("强退") or True)
    monkeypatch.setattr(库, "打开并等连上", lambda *a, **k: 做.append("开") or True)
    设备 = NS(adb路径=BS, _目标包名="包", 执行=lambda 令, **k: 做.append("回桌面"), 设置目标包名=lambda 名: None)
    上 = NS(设备=设备, 设置=NS(模拟器几小时重开=几时), 识别点击画面=lambda **k: NS(页面=页), 置脚本状态=lambda 文, *a: 说.append(文),
           页面恢复失败=False, 安全重启游戏应用=lambda: 做.append("进游戏") or True)
    登 = NS(执行=lambda 首次登录=True: 做.append("登录") or True)
    人 = 机器.自动化机器人.__new__(机器.自动化机器人)
    人.停止事件 = threading.Event()
    人.记录日志 = lambda 文, *a: 说.append(文)
    return 人, 上, 登, 做, 说, 钟


def test_restarts_on_the_hour_the_player_set(monkeypatch):
    人, 上, 登, 做, 说, 钟 = _人(monkeypatch)
    assert 人._模拟器占太多就重开(上, 登) and 做 == ["回桌面", "退", "开", "进游戏", "登录"]
    assert "已经跑了 4.0 小时" in 说[0]


@pytest.mark.parametrize("改", [{"几时": 0}, {"几时": 5}, {"开了": None}, {"几时": "坏的"}])
def test_leaves_it_alone_before_the_hour_or_when_switched_off(monkeypatch, 改):
    人, 上, 登, 做, *_ = _人(monkeypatch, **改)
    assert 人._模拟器占太多就重开(上, 登) and 做 == []


def test_waits_for_the_home_screen_and_looks_again_in_a_minute(monkeypatch):
    人, 上, 登, 做, _, 钟 = _人(monkeypatch, 页="战斗中")
    assert 人._模拟器占太多就重开(上, 登) and 做 == []
    上.识别点击画面 = lambda **k: NS(页面="主世界主页")
    钟[0] += 61
    assert 人._模拟器占太多就重开(上, 登) and "开" in 做


def test_memory_limit_keeps_its_twelve_hours_but_the_clock_does_not_wait(monkeypatch):
    人, 上, 登, 做, 说, 钟 = _人(monkeypatch, 占=9500.0, 开了=600.0)
    人._模拟器占太多就重开(上, 登)
    assert 做.count("开") == 1 and "9.3 GB" in 说[0]
    钟[0] += 3600
    人._模拟器占太多就重开(上, 登)
    assert 做.count("开") == 1                                   # 刚开就占一大半的小电脑，不为内存一直重开
    monkeypatch.setattr(库, "开了多久秒", lambda 路: 3.1 * 3600)
    钟[0] += 700
    人._模拟器占太多就重开(上, 登)
    assert 做.count("开") == 2


图 = np.zeros((6, 8, 3), np.uint8)


def _看(人, 上, 钟, 几次, 隔=10.0, 页面="未知", 画=lambda 次: 图):
    for 次 in range(几次):
        if 人._死机了就重开(上, 页面, 画(次), 钟[0]):
            return 次
        钟[0] += 隔
    return None


def test_frozen_picture_restarts_even_if_it_must_be_killed(monkeypatch):
    人, 上, _, 做, 说, 钟 = _人(monkeypatch, 退得掉=False)
    assert _看(人, 上, 钟, 20) == 12                              # 两分钟一动不动
    assert 做 == ["退", "强退", "开", "进游戏"] and any("死机" in 话 for 话 in 说)
    assert _看(人, 上, 钟, 45) is None and 做.count("开") == 1        # 十分钟内不再重开


def test_moving_pictures_and_known_still_pages_are_not_frozen(monkeypatch):
    人, 上, _, 做, _, 钟 = _人(monkeypatch)
    assert _看(人, 上, 钟, 40, 画=lambda 次: np.full((6, 8, 3), 次 % 7, np.uint8)) is None
    for 页 in ("断线弹窗", "系统维护", "登录页"):
        assert _看(人, 上, 钟, 40, 页面=页) is None
    assert 做 == []


def test_no_picture_at_all_counts_only_when_it_keeps_failing(monkeypatch):
    人, 上, _, 做, _, 钟 = _人(monkeypatch)
    assert _看(人, 上, 钟, 5, 隔=400.0, 画=lambda 次: None) is None and 做 == []      # 隔很久各失败一次
    assert _看(人, 上, 钟, 20, 画=lambda 次: None) is not None and "开" in 做


def test_no_more_than_three_times_an_hour_and_other_emulators_are_left_alone(monkeypatch):
    人, 上, _, 做, _, 钟 = _人(monkeypatch)
    次数 = sum(人._强行重开模拟器(上.设备, "死机", 钟[0] + 隔, 上) for 隔 in (0, 300, 700, 1400, 2100, 2800))
    assert 次数 == 3
    monkeypatch.setattr(库, "开了多久秒", lambda 路: None)            # Windows、别的模拟器、没开着
    做.clear()
    assert _看(人, 上, 钟, 40) is None and 做 == []


def test_kill_only_touches_that_one_process(monkeypatch):
    杀, 在 = [], [True]
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(进程内存, "找进程", lambda 名: 4321)
    monkeypatch.setattr(库.os, "kill", lambda 号, 信: 杀.append((号, int(信))) or 在.__setitem__(0, len(杀) < 2))
    monkeypatch.setattr(崩溃看护, "模拟器在跑", lambda *a: 在[0])
    assert 库.强行结束(睡=lambda 秒: None) and 杀 == [(4321, 15), (4321, 9)]


def test_setting_is_on_the_settings_page_and_defaults_to_three_hours():
    from 应用 import 任务计划
    from 数据库.任务数据库 import 玩家设置

    assert 玩家设置().模拟器几小时重开 == 3
    assert any(字段.字段 == "模拟器几小时重开" for 字段 in 任务计划.高级参数表["adv_general"].字段)
