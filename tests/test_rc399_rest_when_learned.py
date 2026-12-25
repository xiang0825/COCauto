"""rc399：没活时先打着练，学够了就把游戏放到后台歇着，到点自己回来（用户 12/25）。"""

import threading
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from 数据库.任务数据库 import 任务数据库, 玩家设置
from 模块 import 吩咐, 空跑看守
from 模块.学习 import 学够了, 战斗学习, 技能学习, 配兵探索
from 线程.自动化机器人 import 自动化机器人


@pytest.fixture
def 学着(monkeypatch):
    料 = {"阵容": {"需要学习": False}, "心得": {"甲": {"话": "集中一边打", "结论": "留下"}, "乙": {"话": "龙先下", "结论": "差不多"}}, "技能": {"主世界", "夜世界"}}
    monkeypatch.setattr(配兵探索, "检查待学习探索", lambda *_: 料["阵容"])
    monkeypatch.setattr(战斗学习, "读心得", lambda: {"现在": 料["心得"], "经过": []})
    monkeypatch.setattr(技能学习, "试够了", lambda _, 世: 世 in 料["技能"])
    return 料


def test_都有结论才算学够(学着):
    assert 学够了.还在学(None) == ""
    学着["心得"]["乙"]["结论"] = "在试"
    assert "龙先下" in 学够了.还在学(None)
    学着["心得"] = {}
    assert "还没有结论" in 学够了.还在学(None)
    学着["心得"] = {"甲": {"话": "x", "结论": "留下"}}
    学着["技能"] = {"主世界"}
    assert "夜世界" in 学够了.还在学(None)
    学着["阵容"] = {"需要学习": True, "摘要": "夜世界还差一套"}
    assert 学够了.还在学(None) == "夜世界还差一套"


def test_读不出来当还在学(monkeypatch):
    monkeypatch.setattr(配兵探索, "检查待学习探索", Mock(side_effect=ValueError))
    assert 学够了.还在学(None)


def test_技能要每套都打够(monkeypatch, tmp_path):
    库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    assert not 技能学习.试够了(库, "主世界")
    monkeypatch.setattr(技能学习, "读取学习状态", lambda _: {"主世界": {"统计": {"甲": {}}}})
    monkeypatch.setattr(技能学习.对照, "明显差的", lambda 分: {"丙"})
    for 几场, 够 in ((技能学习.默认试打场次, True), (技能学习.默认试打场次 - 1, False)):
        monkeypatch.setattr(技能学习, "近期成绩", lambda *_, 几场=几场: {"甲": [1.0] * 20, "乙": [1.0] * 几场, "丙": [0.0]})
        assert 技能学习.试够了(库, "主世界") is 够


@pytest.fixture
def 机(monkeypatch, 学着):
    器, 做 = 自动化机器人.__new__(自动化机器人), []
    monkeypatch.setattr(自动化机器人, "设置", NS(学够就歇=True))
    器.数据库, 器.停止事件, 器.继续事件 = None, threading.Event(), threading.Event()
    器.继续事件.set()
    器._空转轮数, 器._是否托管模式, 器._这个号要收尾 = 空跑看守.几轮算空转, lambda _: True, lambda: False
    器._现在状态, 器._有人点了换号 = dict, lambda: False
    器._接下来 = lambda *_: 器.事们
    器.事们 = []
    器._防空跑满仓待机等待 = lambda 上, 秒, 醒: 做.append(("歇", round(秒))) or True
    monkeypatch.setattr(吩咐, "读", lambda: [])
    器.上 = NS(设备=NS(执行=lambda 令, **_: 做.append("后台" if "keyevent 3" in 令[-1] else 令)), 识别点击画面=lambda **_: NS(页面=器.页),
             置脚本状态=lambda 文, *_: 做.append(文), 安全重启游戏应用=lambda: 做.append("回来"), 页面恢复失败=False)
    器.页, 器.做 = "主世界主页", 做
    器.睡 = lambda 登=True: 器._学够了就睡(器.上, NS(执行=lambda **_: 登))
    return 器


def test_没活又学够了_放到后台_最多半小时(机):
    assert 机.睡()
    assert [项 for 项 in 机.做 if not isinstance(项, str) or len(项) < 5] == ["后台", ("歇", 1800), "回来"]


def test_歇着时你按了暂停_等你用完才把游戏拉回来(机):
    机.继续事件.clear()
    机.上.等待暂停恢复 = lambda: 机.做.append("等你")
    assert 机.睡() and 机.做.index("等你") < 机.做.index("回来")


def test_收尾到点_或新吩咐_提前醒(机, monkeypatch):
    醒 = []
    机._防空跑满仓待机等待 = lambda 上, 秒, 醒着: 醒.append(醒着)
    们 = [{"编": 号} for 号 in range(1, 81)]
    monkeypatch.setattr(吩咐, "读", lambda: 们)
    assert 机.睡() and not 醒[0]()
    们[:] = [{"编": 号} for 号 in range(2, 82)]      # 只留 80 条：条数没变，最新的换了
    assert 醒[0]()
    们[:] = [{"编": 号} for 号 in range(1, 81)]
    机._这个号要收尾 = lambda: True
    assert 醒[0]()


def test_下一件事之前就回来(机):
    机.事们 = [{"多久": 900.0, "话": "尖刺塔升完"}, {"多久": 5000.0, "话": "别的"}]
    assert 机.睡() and ("歇", 930) in 机.做 and any("尖刺塔升完之前回来" in str(项) for 项 in 机.做)


@pytest.mark.parametrize("改", ("还在学", "没开", "没空转", "快有事", "不在主页", "要收尾"))
def test_这些时候不睡(机, 学着, 改):
    if 改 == "还在学":
        学着["心得"]["乙"]["结论"] = "在试"
    elif 改 == "没开":
        机.设置.学够就歇 = False
    elif 改 == "没空转":
        机._空转轮数 = 空跑看守.几轮算空转 - 1
    elif 改 == "快有事":
        机.事们 = [{"多久": 200.0, "话": "工人空"}]
    elif 改 == "不在主页":
        机.页 = "未知"
    else:
        机._这个号要收尾 = lambda: True
    assert not 机.睡() and "后台" not in 机.做


def test_回不到游戏交给原来的恢复(机):
    assert 机.睡(登=False) and 机.上.页面恢复失败 is True


def test_默认不开():
    assert 玩家设置().学够就歇 is False
