from datetime import timedelta
import pytest
from test_daily_capital_raid import 构造, 点, 周六
from 任务流程.日常 import 都城突袭 as raid, 日常公共


@pytest.mark.parametrize("词", ["突袭周末", "突袭周未"])
def test_资格拒绝本周不再试且不扣次数(词):
    t, c, g = 构造()
    t.OCR = lambda *_: [
        ("只有在" + 词 + "开始前就已加入部落的成员可以发动进攻。", (399, 150))
    ]
    assert t._资格受限(g.图)
    t._保存(完成=True)
    记录 = 日常公共.读取任务记录(c.数据库, "capital_raid")
    assert 记录["资格受限"] and not 记录["次数用完"] and 记录["出击次数"] == 0
    记录["下次检查时间"] = 0
    日常公共.写入任务记录(c.数据库, "capital_raid", 记录)
    assert not t.可以运行()
    t.现在 = 周六 + timedelta(days=7)
    assert t.可以运行() and not 点(c)


@pytest.mark.parametrize(
    "文本,按钮,正确",
    [
        ("部队：250/250", "进攻", True),
        ("部队：240/250", "进攻", False),
        ("部队：250/250", "编辑军队", False),
        ("部队：250/250", "发起突袭", False),
        ("部队：250/250", "进攻10宝石", False),
    ],
)
def test_立即进攻只认满编绿色按钮(文本, 按钮, 正确):
    t, c, g = 构造()
    g.图[323:369, 610:708] = (40, 212, 80)
    t.OCR = lambda 图, 区: {
        (300, 50, 520, 122): [("要立即进攻吗？", (399, 90))],
        (580, 301, 731, 379): [(按钮, (660, 345))],
        (60, 120, 360, 330): [(文本, (150, 150)), ("法术：7/7", (133, 303))],
        (65, 450, 746, 524): [("请确保做好准备再发动进攻！", (400, 490))],
    }.get(tuple(区), [])
    assert bool(t._立即进攻点(g.图)) is 正确
    assert not 点(c)


def test_只有确认栏的进度计入():
    t, c, g = 构造()
    t.OCR = lambda *_: [
        ("99%★★★", (263, 514)),
        ("飞成悬崖", (268, 552)),
        ("0%", (173, 566)),
        ("侦察", (389, 534)),
        ("进攻", (473, 533)),
        ("详细信息", (556, 534)),
    ]
    g.图[490:575, 185:615] = 193
    for 序, x in enumerate((261, 282, 304)):
        g.图[510:521, x - 5 : x + 5] = 255 if 序 < 2 else 55
    assert t._选中战区相符(g.图, ("飞龙悬崖", 99, None))
    assert not t._选中战区相符(g.图, ("飞龙悬崖", 0, None))


def test_活动时刻():
    from datetime import datetime, timezone

    时间 = datetime(2026, 12, 19, 20, 24, tzinfo=timezone.utc)
    assert raid.活动时间表(时间) == (
        "2026-12-18 15:00",
        "2026-12-21 15:00",
        "2026-12-25 15:00",
    )


def test_同一场只确认一次且拒绝后正常收尾(monkeypatch):
    t, c, g = 构造()
    t.参数["新版突袭地图"] = True
    monkeypatch.setattr(t, "_立即进攻点", lambda 图: (661, 346))
    monkeypatch.setattr(t, "_战斗页在", lambda 图: False)
    t.OCR = lambda 图, 区: [
        ("只有在突袭周末开始前就已加入部落的成员可以发动进攻。", (400, 150))
    ]
    assert t._确认出击() == "无次数"
    assert t.本周受限 and t.本轮出击 == 0 and 点(c) == [(661, 346)]


def test_周末更替时不沿用旧冷却():
    t, c, g = 构造()
    日常公共.写入任务记录(
        c.数据库,
        "capital_raid",
        {"周末": t._周末(), "下次检查时间": 10**10, "资格受限": True},
    )
    t.现在 = 周六 + timedelta(days=7)
    assert t.可以运行()


def test_不允许重复确认或编辑():
    t, c, g = 构造()
    from unittest.mock import Mock

    t._立即进攻点 = Mock(side_effect=[(661, 346), (690, 346)])
    assert t._确认出击() == "失败" and not 点(c)
