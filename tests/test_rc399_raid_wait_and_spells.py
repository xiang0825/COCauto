"""rc399：12/25 第一次真打突袭时漏掉的两处：进攻发出去后网络慢就走开了；选中的法术被当成没有了。"""
import numpy as np
import pytest
from test_capital_rc311 import 构造

from 任务流程.日常 import 都城突袭 as 突


def _按钮(灰):
    图 = np.zeros((600, 800, 3), np.uint8)
    图[505:560, 430:512] = (95, 95, 95) if 灰 else (50, 50, 230)
    return 图


def test_进攻按钮变灰才算打出去():
    assert 突.进攻按钮变灰(_按钮(True)) and not 突.进攻按钮变灰(_按钮(False)) and not 突.进攻按钮变灰(None)


def _准备(monkeypatch, 变灰, 第几秒进战斗):
    t, c, g = 构造()
    t.参数["新版突袭地图"] = True
    钟 = [0.0]
    monkeypatch.setattr(突.time, "monotonic", lambda: 钟[0])
    monkeypatch.setattr(t, "_立即进攻点", lambda 图: (661, 346))
    monkeypatch.setattr(t, "_资格受限", lambda 图: False)
    t.截图 = lambda: _按钮(变灰)
    c.脚本延时 = lambda 毫秒: 钟.__setitem__(0, 钟[0] + 毫秒 / 1000)
    monkeypatch.setattr(t, "_战斗页在", lambda 图: 钟[0] >= 第几秒进战斗)
    monkeypatch.setattr(t, "_突袭页在", lambda 图: True)
    return t, 钟


def test_进攻已经发出去_网络慢就一直等到进战斗(monkeypatch):
    t, 钟 = _准备(monkeypatch, True, 80)
    assert t._确认出击() == "完成" and 80 <= 钟[0] < 82


def test_进攻发出去了却一直进不去_最多等两分半(monkeypatch):
    t, 钟 = _准备(monkeypatch, True, 9999)
    assert t._确认出击() == "失败" and 149 <= 钟[0] < 153


def test_按钮没变灰_照旧十六秒放弃(monkeypatch):
    t, 钟 = _准备(monkeypatch, False, 9999)
    assert t._确认出击() == "无次数" and 16 <= 钟[0] < 19


@pytest.mark.parametrize("占比, 有", [(0.37, True), (0.17, True), (0.0, False)])
def test_法术卡选中后紫色变少_照样算有(占比, 有):
    图 = np.zeros((600, 800, 3), np.uint8)
    带 = np.zeros((16 * 44, 3), np.uint8)
    带[:] = (40, 60, 200) if 有 else (90, 90, 90)
    带[: int(len(带) * 占比)] = (220, 60, 150)
    图[496:512, 345 - 22 : 345 + 22] = 带.reshape(16, 44, 3)
    assert 突.槽位仍有余量(图, (345, 540), 是法术=True) is 有


@pytest.mark.parametrize("读到, 看几次, 果", [([None, 0], 2, "无次数"), ([None, None, None, 3], 3, "无次数")])
def test_画面还在切时没读到剩余次数_多看两眼(读到, 看几次, 果):
    t, _, _ = 构造()
    次 = iter(读到)
    看 = []
    t._读剩余次数 = lambda 图: 看.append(1) or next(次)
    assert t._出击一次() == 果 and len(看) == 看几次
    assert t.次数用完 is (读到[-1] == 0)
