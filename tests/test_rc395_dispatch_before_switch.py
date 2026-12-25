"""rc395：12/25 13:07 新号升到 3 本、两个工人都空出来，一个活没派就因为「副号待够了」换走。"""

import time
from types import SimpleNamespace as NS

import pytest

from 模块 import 轮流换号
from 任务流程.主世界打鱼 import 排位状态
from 线程.自动化机器人 import 自动化机器人


@pytest.fixture
def 机(monkeypatch):
    monkeypatch.setattr(排位状态, "托管有待打排位", lambda *_: (False, ""))
    器 = 自动化机器人.__new__(自动化机器人)
    器.数据库 = None
    return 器


def _该换(机, 待了):
    现在 = time.time()
    槽们 = [{"槽键": "主", "主号": True, "当前": False}, {"槽键": "新", "当前": True, "到达时间": 现在 - 待了}]
    设 = NS(轮流托管多个账号=True, 换号最短停留分钟=60, 换号最长停留分钟=240, 换号时机=轮流换号.时机_看情况)
    return 轮流换号.该换到(槽们, 设, {}, 有事=机._换号前手上的事(设), 现在=现在)


def test_工人刚空出来先派活再换号(机):
    assert 机._换号前手上的事(None) == "" and _该换(机, 1900)[0]["槽键"] == "主"
    机._工人刚空出来 = time.time() - 5
    assert "还没派活" in 机._换号前手上的事(None) and _该换(机, 1900) is None


def test_派完或者隔久了照旧换走(机):
    机._工人刚空出来 = 0.0
    assert _该换(机, 1900)[0]["槽键"] == "主"
    机._工人刚空出来 = time.time() - 1000            # 一直没派成，也不能赖着不走
    assert _该换(机, 1900)[0]["槽键"] == "主"
    机._工人刚空出来 = time.time() - 5
    assert _该换(机, 3700)[0]["槽键"] == "主"         # 最多多待半小时
