"""rc367：为竞赛去夜世界，顺手看一眼钟楼（免费加速、宝石矿）；每一趟只看一次，出错不影响竞赛。"""
from types import SimpleNamespace as NS

import pytest

from tests.test_rc352_clan_games_night import 场景


def _场(monkeypatch, 开发育=True, 出错=False, **多):
    场, 看了 = 场景(monkeypatch, **多), []

    def 看钟楼():
        看了.append(场.打了)
        if 出错:
            raise RuntimeError("截图坏了")

    monkeypatch.setattr("任务流程.夜世界.夜世界发育.夜世界发育任务", lambda _: NS(尝试免费钟楼加速=看钟楼))
    场.上下文.设置 = NS(是否夜世界自动发育=开发育)
    return 场, 看了


def test_到了先看钟楼_来回几趟也只看一次(monkeypatch):
    场, 看了 = _场(monkeypatch, 几场做完=99)
    assert 场.跑() and 场.打了 == 12 and 看了 == [0]


def test_没开夜世界发育_不看(monkeypatch):
    场, 看了 = _场(monkeypatch, 开发育=False)
    assert 场.跑() and 场.打了 == 3 and not 看了


@pytest.mark.parametrize("找得到船", [True, False])
def test_看钟楼出错照样打_没到夜世界不看(monkeypatch, 找得到船):
    场, 看了 = _场(monkeypatch, 出错=True, 找得到船=找得到船)
    assert 场.跑() and 场.打了 == (3 if 找得到船 else 0) and len(看了) == int(找得到船)
