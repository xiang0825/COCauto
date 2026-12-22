"""这一本没全满，哪个入口都不准升大本营（用户 2026-12-22：不可以速本）。"""
from types import SimpleNamespace

import pytest

from 模块 import 本级进度
from tests.test_t23_townhall import 满十六本


@pytest.fixture
def 不准升(monkeypatch):
    monkeypatch.setattr(本级进度, "可以升大本营", lambda 现在=None: (False, "16 本还有 3 样没升满"))


def _上下文():
    话 = []
    return SimpleNamespace(置脚本状态=话.append, 话=话, 数据库=None, 设置=SimpleNamespace())


def test_全满才放行_差一样就拦():
    档 = 满十六本()
    assert 本级进度.升本缺口(档, 档.时间) == []
    城墙 = next(项 for 项 in 档.某类("城墙"))
    城墙.等级 -= 1
    assert 本级进度.升本缺口(档, 档.时间) == ["城墙未满"]


def test_漏建也拦_但工人小屋要宝石不算():
    档 = 满十六本()
    for 名 in ("建筑工人小屋", "部落城堡"):
        档.条目.remove(next(项 for 项 in 档.某类("建筑") if 项.名称 == 名))
    assert 本级进度.升本缺口(档, 档.时间) == ["部落城堡数量待核实（应有1）"]


def test_档案旧_读不到_资料缺都不放行(monkeypatch):
    档 = 满十六本()
    monkeypatch.setattr(本级进度.账号档案, "读取最新", lambda: 档)
    assert 本级进度.可以升大本营(档.时间 + 60)[0]
    assert not 本级进度.可以升大本营(档.时间 + 25 * 3600)[0]
    monkeypatch.setattr(本级进度, "每本上限", lambda 本: {类: {} for 类 in 本级进度.升本要满的})
    assert not 本级进度.可以升大本营(档.时间 + 60)[0]
    monkeypatch.setattr(本级进度.账号档案, "读取最新", lambda: None)
    assert not 本级进度.可以升大本营(档.时间 + 60)[0]

    def 坏():
        raise OSError

    monkeypatch.setattr(本级进度.账号档案, "读取最新", 坏)
    assert not 本级进度.可以升大本营(档.时间 + 60)[0]


def test_活动兵和超级兵不算没满():
    上限 = 本级进度.每本上限(16)
    assert not {"超级飞龙", "骷髅巨人", "派对法师"} & set(上限["兵种"])
    assert {"攻城战车", "攻城训练营"} <= set(上限["攻城器械"]) and "攻城战车" not in 上限["兵种"]
    assert 上限["英雄"]["野蛮人之王"] == (1, 95) and 本级进度.每本上限(10)["英雄"]["野蛮人之王"] == (1, 40)


def test_每一本的上限跟公开资料对得上():
    """clashguideswithdusk.net 的 10 本、16 本上限表（2026-12-22 核对）。"""
    十 = 本级进度.每本上限(10)
    assert {名: 十["建筑"][名][1] for 名 in ("加农炮", "箭塔", "法师塔", "迫击炮", "防空火箭", "地狱之塔", "兵营", "实验室")} == {
        "加农炮": 13, "箭塔": 13, "法师塔": 9, "迫击炮": 8, "防空火箭": 8, "地狱之塔": 3, "兵营": 8, "实验室": 8}
    assert 十["城墙"]["城墙"][1] == 11 and 十["兵种"]["飞龙"][1] == 5 and 十["法术"]["雷电法术"][1] == 7
    十六 = 本级进度.每本上限(16)
    assert 十六["城墙"]["城墙"][1] == 17 and 十六["兵种"]["飞龙"][1] == 11 and 十六["战宠"]["闪枭"][1] == 15


def test_名单里的大本营拿掉_全满才留(monkeypatch, 不准升):
    话 = []
    assert 本级进度.去掉大本营(["兵营", "大本营", "加农炮"], 话.append) == ["兵营", "加农炮"]
    assert "没升满" in 话[0]
    assert 本级进度.去掉大本营(["建筑大师大本营"]) == ["建筑大师大本营"]
    monkeypatch.setattr(本级进度, "可以升大本营", lambda 现在=None: (True, ""))
    assert 本级进度.去掉大本营(["兵营", "大本营"]) == ["兵营", "大本营"]


def test_游戏建议列表里的大本营也不点(不准升):
    from 任务流程.建筑升级.寻找建筑 import 寻找建筑, 建筑查找模式

    上下文 = _上下文()
    点了 = []
    上下文.点击 = lambda *位置, **_: 点了.append(位置)
    任务 = 寻找建筑(上下文, None, 建筑查找模式.建议升级中的第一个可用建筑)
    任务.建筑列表 = ["大本營"]
    框 = [[300, 200], [380, 200], [380, 220], [300, 220]]
    assert not 任务.尝试选中指定建筑([(框, "大本營", 0.99)])
    assert not 点了 and "先不升大本营" in 上下文.话[-1]


@pytest.mark.parametrize("名", ["大本营", "大本營"])
def test_最后一道门_到了升级页也关掉(monkeypatch, 不准升, 名):
    from 任务流程.建筑升级.升级普通建筑 import 升级普通建筑任务

    关了 = []
    monkeypatch.setattr(升级普通建筑任务, "_安全关闭当前建筑面板", lambda self: 关了.append(1) or True)
    for 方法 in ("_当前已在升级中", "_尝试提交直接确认弹窗"):
        monkeypatch.setattr(升级普通建筑任务, 方法, lambda self: pytest.fail("不该再往下走"))
    任务 = 升级普通建筑任务(_上下文(), 名)
    assert 任务.执行() is False and 任务.安全跳过 and 关了


def test_工人名单和锤子都不带大本营():
    from pathlib import Path

    根 = Path(__file__).resolve().parents[1]
    assert '"精制台", "大本营"}' in (根 / "任务流程/日常/保持不闲.py").read_text(encoding="utf-8")
    assert "本级进度.去掉大本营(方案)" in (根 / "任务流程/日常/建筑之锤.py").read_text(encoding="utf-8")
