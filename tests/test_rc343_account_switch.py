"""2026-12-22 16:31：收资源的动画盖住名字，读成两个字，同一秒看了两遍就把账号切走，学习记录和储罐全清空。"""
import pytest

from 数据库.任务数据库 import 任务数据库
from 模块 import 多账号隔离 as 隔


@pytest.fixture
def 号(monkeypatch, tmp_path):
    monkeypatch.setenv("COCAUTO_DATA_ROOT", str(tmp_path))
    隔.重置内存状态()
    db = 任务数据库(str(tmp_path / "t.db"))

    def 看(名, 秒):
        return 隔.切换或绑定账号(名, 数据库=db, 现在=1_000_000.0 + 秒)

    看("CHN-Main", 0)
    for i in range(1, 6):
        看("CHN-Main", i * 180)
    db.更新状态("战斗学习", {"场次": 88})
    看.db = db
    yield 看
    隔.重置内存状态()


def _场次(看):
    return (看.db.获取最新完整状态().状态数据.get("战斗学习") or {}).get("场次")


def test_同一秒看两遍只算一次(号):
    assert 号("收果", 1000)["待复核"]
    for 秒 in (1000.1, 1000.6, 1002.0):
        r = 号("收果", 秒)
        assert not r["切换"] and r["同一刻"]
    assert 隔.当前激活槽键() == "default" and _场次(号) == 88


def test_新名字三次但挤在一起也不切(号):
    for 秒 in (1000, 1010, 1020, 1030):
        assert not 号("收果", 秒)["切换"]
    assert 隔.当前激活槽键() == "default"


def test_中间认到原来的名字就清零(号):
    号("收果", 1000), 号("收果", 1040)
    assert not 号("CHN-Main", 1060)["切换"]
    assert 号("收果", 1100)["待复核"]
    assert 号("收果", 1140)["待复核"]
    assert _场次(号) == 88


def test_真换了新账号_隔三分钟看一次也能切(号):
    assert 号("BetaAlt", 1000)["待复核"]
    assert 号("BetaAlt", 1180)["待复核"]
    r = 号("BetaAlt", 1360)
    assert r["切换"] and r["是新账号"] and not _场次(号)


def test_切错了_认到老账号原名马上切回(号):
    for 秒 in (1000, 1180, 1360):
        号("收果", 秒)
    assert 隔.当前激活槽键() != "default"
    r = 号("CHN-Main", 1400)
    assert r["切换"] and r["槽键"] == "default" and r["已恢复快照"]
    assert _场次(号) == 88
    assert [x["显示名"] for x in 隔.列出全部账号槽()] == ["CHN-Main"]
    # 认错建出来的槽没坐实，下次再读错仍按新名字从严
    assert 号("收果", 1500)["待复核"] and 号("收果", 1520)["待复核"]
    assert 隔.当前激活槽键() == "default"


def test_两个坐实的账号来回切_看两次(号):
    for 秒 in (1000, 1180, 1360):
        号("BetaAlt", 秒)
    for i in range(1, 6):
        号("BetaAlt", 1360 + i * 180)
    assert 号("CHN-Main", 3000)["待复核"]
    assert 号("CHN-Main", 3180)["切换"]
    assert 号("BetaAlt", 3400)["待复核"]
    assert 号("BetaAlt", 3410)["切换"]


def test_头一次绑定就认错_改名不另开空档案(monkeypatch, tmp_path):
    monkeypatch.setenv("COCAUTO_DATA_ROOT", str(tmp_path))
    隔.重置内存状态()
    隔.切换或绑定账号("收果", 现在=0.0)
    for 秒 in (60.0, 240.0):
        assert 隔.切换或绑定账号("CHN-Main", 现在=秒)["待复核"]
    r = 隔.切换或绑定账号("CHN-Main", 现在=420.0)
    assert r["改名"] and r["槽键"] == "default"
    assert [x["显示名"] for x in 隔.列出全部账号槽()] == ["CHN-Main"]
    隔.重置内存状态()


def test_老版本建的槽当作坐实(号):
    索引 = 隔.读取索引()
    索引["槽位表"]["default"].pop("见过次数")
    隔.保存索引(索引)
    号("CHN-Main", 990)
    assert "见过次数" not in 隔.读取索引()["槽位表"]["default"]
    for 秒 in (1000, 1180, 1360):
        r = 号("BetaAlt", 秒)
    assert r["切换"]
