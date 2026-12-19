import pytest
from test_daily_capital_raid import 参数, 构造, 点
from 任务流程.日常.都城突袭 import 都城突袭任务


def 模拟收尾(奖励, 战果="100%", 剩余=5):
    p = 参数(
        战区列表=[{"名称": "法师山谷", "区域": [200, 180, 450, 300]}],
        战果区域=[230, 60, 590, 140],
    )
    t, c, g = 构造(游戏参数=p, 剩余=剩余)
    原 = t.OCR

    def 识别(图, 区):
        if tuple(区) == tuple(p["战区列表"][0]["区域"]):
            return [("法师山谷", (280, 200)), ("99%", (320, 230)), ("可进攻", (360, 260))]
        if tuple(区) == tuple(p["突袭页确认区域"]) and g.页面 == "突袭":
            return [("法师山谷", (380, 40)), ("突袭周末", (300, 40))]
        if tuple(区) == tuple(p["战果区域"]):
            return [(战果, (415, 110))]
        return 原(图, 区)

    def 点击(x, y, **kw):
        if (x, y) == (400, 520) and g.页面 == "结算":
            g.剩余 += 奖励.get(点(c).count((400, 520)), 0)
        return g.点击(x, y, **kw)

    t.OCR = 识别
    c.点击.side_effect = 点击
    return t, c, g


@pytest.mark.parametrize("剩余", [1, 5])
def test_收尾返还一次(剩余):
    t, c, g = 模拟收尾({1: 1}, 剩余=剩余)
    assert t.执行()
    assert t.本轮出击 == 剩余 + 1
    assert t.读取记录()["已核对奖励"]
    assert t.本轮战果[0]["新增摧毁率"] == 1


@pytest.mark.parametrize("奖励,战果,次数", [
    ({1: 1}, "99%", 1), ({1: 1}, "未知", 1), ({1: 2}, "100%", 1),
    ({1: 1, 2: 1}, "100%", 2), ({2: 1}, "100%", 2),
])
def test_异常或重复奖励停止(奖励, 战果, 次数):
    t, c, g = 模拟收尾(奖励, 战果)
    assert t.执行()
    assert t.本轮出击 == 次数


def test_跨轮仅一次持平():
    t, c, g = 模拟收尾({1: 1, 2: 1})
    c.设置.都城突袭每轮最多出击 = 1
    assert t.执行() and t.本轮出击 == 1
    for 预期 in (1, 0):
        新 = 都城突袭任务(c, t.参数, 现在=t.现在)
        新.OCR = t.OCR
        新.可以运行 = lambda: True  # 跳过两轮间冷却
        assert 新.执行() and 新.本轮出击 == 预期


def test_第二次才首次清区():
    t, c, g = 模拟收尾({2: 1})
    原 = t.OCR

    def 识别(图, 区):
        if tuple(区) == tuple(t.参数["战果区域"]) and t.本轮出击 == 1:
            return [("99%", (415, 110))]
        return 原(图, 区)

    t.OCR = 识别
    assert t.执行() and t.本轮出击 == 6
    assert t.本轮战果[0]["新增星数"] is None


def test_奖励第二帧不一致停止():
    t, c, g = 模拟收尾({1: 1})
    原 = t._读剩余次数
    读数 = iter([5, 4])

    def 识别(图):
        return next(读数) if t.本轮出击 else 原(图)

    t._读剩余次数 = 识别
    assert t.执行() and t.本轮出击 == 1
    assert not t.读取记录()["已核对奖励"]
