"""rc361：库里某一项设置、某一条记录坏了，程序照样打得开，其余的照用。"""
import json
import sqlite3

import pytest

from 数据库.任务数据库 import 任务数据库, 玩家设置


def _改设置(路径, **坏):
    with sqlite3.connect(路径) as 连:
        数 = json.loads(连.execute("SELECT 设置JSON FROM 机器人设置").fetchone()[0])
        连.execute("UPDATE 机器人设置 SET 设置JSON=?", (json.dumps({**数, **坏}),))


@pytest.fixture
def 路径(tmp_path):
    任务数据库._提醒过的坏设置.clear()
    文件 = str(tmp_path / "库.db")
    设 = 玩家设置()
    设.开启刷墙, 设.最大搜索次数 = True, 33
    任务数据库(文件).保存设置(设)
    return 文件


@pytest.mark.parametrize("键, 坏值", [
    ("是否开启账号托管", "乱写"), ("是否开启账号托管", None), ("换号最短停留分钟", 10**12), ("换号最短停留分钟", "x"),
    ("ADB路径", 5), ("部落竞赛任务白名单", "不是列表"), ("最大搜索次数", -1),
])
def test_一项坏了用默认值_别的照用(路径, 键, 坏值, capsys):
    _改设置(路径, **{键: 坏值})
    库 = 任务数据库(路径)
    设 = 库.获取设置()
    assert getattr(设, 键) == getattr(玩家设置(), 键)
    assert 设.开启刷墙 is True
    if 键 != "最大搜索次数":
        assert 设.最大搜索次数 == 33
    库.获取设置()
    assert capsys.readouterr().out.count(键) == 1      # 只提醒一次，不刷屏
    # 改回来就好了，别的字段也没丢
    设 = 库.获取设置()
    设.开启刷墙 = False
    库.保存设置(设)
    assert 库.获取设置().开启刷墙 is False


def test_权限类坏了一律当没开(路径):
    _改设置(路径, 是否自动打排位赛="yes", 是否开启账号托管=2)
    设 = 任务数据库(路径).获取设置()
    assert not 设.是否自动打排位赛 and not 设.是否开启账号托管


def test_写进去的仍然严格(路径):
    库 = 任务数据库(路径)
    设 = 库.获取设置()
    设.最大搜索次数 = "乱写"
    with pytest.raises(ValueError):
        库.保存设置(设)
    assert 库.获取设置().最大搜索次数 == 33


def test_一条记录坏了只跳过它(路径):
    库 = 任务数据库(路径)
    库.更新状态("甲", {"数": 1})
    库.更新状态("乙", {"数": 2})
    库.更新状态("丙", {"数": 3})
    with sqlite3.connect(路径) as 连:
        连.execute("INSERT INTO 运行时状态 (记录时间, 状态类型, 状态值) VALUES (1, '乙', '{\"数\": ')")
        连.execute("UPDATE 运行时状态 SET 状态值='' WHERE 状态类型='丙'")
    数据 = 库.获取最新完整状态().状态数据
    assert 数据["甲"] == {"数": 1} and 数据["乙"] == {"数": 2} and "丙" not in 数据
    assert [项["数据"]["数"] for 项 in 库.获取状态历史(状态类型="乙")] == [2]


@pytest.mark.parametrize("坏文", ["", "{\"状态\": ", "[1]", "{\"状态\": 5}"])
def test_账号快照坏了用副本_不当成新号(tmp_path, 坏文):
    from 模块 import 多账号隔离

    库 = 任务数据库(str(tmp_path / "库.db"))
    库.更新状态("日常任务记录", {"配兵探索": {"打过": 15}})
    多账号隔离._保存数据库槽快照("acc_1", 库, 基础根=tmp_path)
    正本 = 多账号隔离.槽位数据目录("acc_1", tmp_path) / "运行状态快照.json"
    正本.write_text(坏文, encoding="utf-8")
    库.更新状态("日常任务记录", {})
    assert 多账号隔离._恢复或重置数据库槽快照("acc_1", 库, 基础根=tmp_path) is True
    assert 库.获取最新完整状态().状态数据["日常任务记录"] == {"配兵探索": {"打过": 15}}
    assert 多账号隔离.读快照("没有这个号", tmp_path) is None
    assert not (tmp_path / "账号分档" / "没有这个号").exists()      # 只是看看，不建目录
