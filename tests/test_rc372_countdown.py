"""rc372：首页的倒计时——部落战、部落竞赛还有多久、还剩什么机会、几点回去看一轮；竞赛最后半小时也去看。"""
import os
import time
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from 任务流程.活动 import 部落竞赛 as 赛模
from 应用 import 倒计时
from 模块 import 多账号隔离, 收尾排班
from 模块.检测 import 进度条倒计时 as 条倒

现在 = time.mktime((2026, 12, 23, 19, 30, 0, 0, 0, -1))
设 = NS(是否自动打部落战=True, 是否部落竞赛接任务=True)


@pytest.fixture
def 两个号(monkeypatch):
    截 = 现在 + 17 * 3600 + 56 * 60
    主 = {"日常任务记录": {"clan_war_state": {"状态": "战斗日", "来源": "部落战地图"}, "clan_war_scout": {"战斗截止": 截},
                   "clan_war_attack": {"战斗截止": 截, "打过": [{"号": 6}]}}, "部落竞赛检查记录": {"个人积分": [10000, 10000]}}
    副 = {"部落竞赛检查记录": {"个人积分": [9100, 10000], "结果": "已有任务"}}
    monkeypatch.setattr(多账号隔离, "列出全部账号槽", lambda *a: [
        {"槽键": "副", "当前": True, "大本营": 16}, {"槽键": "主", "当前": False, "主号": True, "大本营": 19}])
    monkeypatch.setattr(多账号隔离, "读快照", lambda 键: {"状态": 主})
    monkeypatch.setattr(收尾排班, "竞赛截止", lambda *a: 现在 + 4 * 86400 + 20 * 3600)
    return 副


def test_倒计时写清楚哪个号还剩什么(两个号):
    战, 赛 = 倒计时.列(两个号, 设, 现在)
    assert (战.名, 战.剩余(现在)) == ("部落战", "17:56:00")
    assert 战.说 == "还剩 1 次进攻，明天 12:56 看一轮再打" and 战.标题() == "⚔️ 主号的部落战"
    assert (赛.名, 赛.剩余(现在)) == ("部落竞赛", "4 天 20 小时")
    assert 赛.说.startswith("主号 已经满分 · 16 本 积分 9100/10000；") and "15:00 每个号再看一轮" in 赛.说
    assert not 战.急(现在) and 战.急(战.截止 - 1700) and "现在就看一轮" in 倒计时.列(两个号, 设, 战.截止 - 1700)[0].说
    assert "自己进游戏打" in 倒计时.列(两个号, NS(), 现在)[0].说


def test_总览页上跳秒_到点变红(两个号, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from 界面.页面_总览 import 总览页

    app = QApplication.instance() or QApplication([])
    页 = 总览页(NS(), lambda *a: None, lambda: ([], []), lambda: None)
    页._倒计时 = 倒计时.列(两个号, 设, 现在)
    页._写倒计时(现在)
    assert [块.剩.text() for 块 in 页.倒计时们] == ["17:56:00", "4 天 20 小时"]
    页._写倒计时(现在 + 1)
    assert 页.倒计时们[0].剩.text() == "17:55:59" and 页.倒计时们[0].property("urgent") is False
    页._写倒计时(页._倒计时[0].截止 - 60)
    assert 页.倒计时们[0].property("urgent") is True and "0:01:00" == 页.倒计时们[0].剩.text()
    页._写倒计时(页._倒计时[0].截止 + 1)
    assert "部落竞赛" in 页.倒计时们[0].名.text() and 页.倒计时们[1].isHidden()
    页.deleteLater()
    app.processEvents()


@pytest.mark.parametrize("剩, 看过, 要看", [(1700, False, True), (1700, True, False), (2000, False, False)])
def test_竞赛最后半小时没到复查时间也去看一轮(monkeypatch, 剩, 看过, 要看):
    任务 = 赛模.部落竞赛任务.__new__(赛模.部落竞赛任务)
    任务._活动日历, 任务._现在 = None, lambda: __import__("datetime").datetime.now()
    monkeypatch.setattr(赛模, "查询活动日历状态", Mock(return_value=NS(状态="进行中", 距结束秒=剩)))
    时 = time.time()
    果 = 任务._最后一轮({"最后一轮": 时 + 剩} if 看过 else {}, 时)
    assert bool(果) is 要看 and (not 要看 or abs(果 - 时 - 剩) < 1)


# ---------------------------------------------------------------- 研究倒计时读花
@pytest.mark.parametrize("整句, 数字, 秒", [
    ("17小时7分钟", "", 61620), ("17013分钟", "17.13", 61980), ("1天18小时", "", 151200), ("32分钟44秒", "", 1964),
    ("26分", "", None), ("17013分钟", "17", None), ("17小时73分", "", None), ("", "17 13", None)])
def test_倒计时按样子定单位(整句, 数字, 秒):
    assert 条倒.读时间(整句, 数字) == 秒


def _项(文, x, y):
    return [[(x - 8, y - 5), (x + 8, y - 5), (x + 8, y + 5), (x - 8, y + 5)], 文, 0.9]


def test_读出来的换掉读花的_没读出来的半截不要():
    """12/23 账本写着飞龙还剩半小时，其实还要 17 小时：只读到了后半截「26分」。"""
    项们 = [_项("飞龙", 612, 60), _项("26分", 770, 61), _项("建议升级", 695, 86)]
    新 = 条倒.换掉读花的(项们, [(60.0, 61980)])
    assert [项[1] for 项 in 新] == ["飞龙", "建议升级", "17小时13分钟"]
    assert [项[1] for 项 in 条倒.换掉读花的(项们, [(60.0, None)])] == ["飞龙", "建议升级"]
    全 = [_项("飞龙", 612, 60), _项("1天2小时", 760, 60)]
    assert 条倒.换掉读花的(全, [(60.0, None)]) == 全                       # 本来就读得完整的留着
