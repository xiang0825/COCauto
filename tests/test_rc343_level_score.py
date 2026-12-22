"""「村庄」页的「这一本」：按每一本自己的上限给现在的进度打分（用户 2026-12-22）。"""
import copy

import pytest

from 模块 import 本级进度, 账号档案
from tests.test_t23_townhall import 满十六本


@pytest.fixture
def 页(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from 界面.小工具 import 玩家数据页

    应用 = QApplication.instance() or QApplication([])
    档 = 满十六本()
    monkeypatch.setattr(账号档案, "读取最新", lambda *_: 档)
    monkeypatch.setattr(账号档案, "读取上一天", lambda *_: None)
    页 = 玩家数据页(lambda: None, tmp_path)
    页.应用, 页.档 = 应用, 档
    return 页


def _行(页, 名):
    return next([页.表.item(行, 列).text() for 列 in range(5)] for 行 in range(页.表.rowCount()) if 页.表.item(行, 0).text() == 名)


def test_全满是一百分_差了就写还差什么():
    档 = 满十六本()
    评 = 本级进度.评价(档, 档.时间)
    assert 评.分数 == 100 and not 评.还差 and "可以升大本营" in 评.评语 and not any(评.工期.values())
    王 = next(项 for 项 in 档.某类("英雄") if 项.名称 == "野蛮人之王")
    王.等级 = 40
    评 = 本级进度.评价(档, 档.时间)
    assert 评.分数 < 100 and 评.还差 == ("野蛮人之王未满",) and "可以升" not in 评.评语
    # 40 级的王在 10 本是满的，在 16 本差很多：每一本的上限不一样
    assert dict(评.各本)[10] == 1.0 and dict(评.各本)[16] < 1.0


def test_剩下的工期和费用按一级一级加():
    档 = 满十六本()
    塔 = next(项 for 项 in 档.某类("建筑") if 项.名称 == "箭塔")
    数, 级表 = 塔.数量, 本级进度._建筑资料()["箭塔"]["等级"]
    最后两级 = [级表[str(塔.等级 - 差)] for 差 in (0, 1)]
    塔.等级 -= 2
    工期, 费 = 本级进度.剩余工期(档)
    assert 工期["研究所"] == 工期["战宠小屋"] == 0
    assert 工期["工人"] == 数 * sum(int(级["秒数"]) for 级 in 最后两级)
    assert sum(费.values()) == 数 * sum(int(级["费用"]) for 级 in 最后两级)


def test_研究英雄战宠各排各的队():
    """rc347：英雄占工人，研究所、战宠小屋一次只能升一样；16 本新手号最慢的是研究所。"""
    档 = 满十六本()
    资料 = 本级进度._研究英雄资料()
    for 类, 名, 队 in (("英雄", "野蛮人之王", "工人"), ("兵种", "巨人", "研究所"), ("战宠", "莱希", "战宠小屋")):
        项 = next(项 for 项 in 档.某类(类) if 项.名称 == 名)
        项.等级 -= 1
        工期, 费 = 本级进度.剩余工期(档)
        秒, 钱, 资源 = 资料[名][str(项.等级 + 1)]
        assert 工期[队] == 秒 > 0 and 费 == {资源: 钱}
        项.等级 += 1


def test_常见的兵种英雄战宠都有时长():
    资料 = 本级进度._研究英雄资料()
    for 类 in ("兵种", "法术", "攻城器械", "英雄", "战宠"):
        for 名, (_, 最高) in 本级进度.每本上限(16)[类].items():
            assert all(str(级) in 资料[名] for 级 in range(2, 最高 + 1)), 名


def test_卡片写明谁最慢():
    from dataclasses import replace

    from 界面.本级卡 import 还差文字

    评 = replace(本级进度.评价(满十六本(), 0.0), 还差=("甲",), 费用={"金币": 5_900_000_000},
                工期={"工人": 2724 * 86400, "研究所": 985 * 86400, "战宠小屋": 100 * 86400})
    文 = 还差文字(评, 5)
    assert "最慢的是研究所（一次只能研究一样），还要约 2.7 年；5 个工人（建筑、陷阱、英雄），还要约 1.5 年" in 文
    assert "战宠小屋，还要约 100 天" in 文 and "第 6 个工人能少约 91 天" in 文 and "金币 59.0 亿" in 文
    assert "第 6 个" not in 还差文字(评, 6)


def test_评语看上一本满没满_不是只看分数():
    assert "底子扎实" in 本级进度._评语(55, 1.0, 15, False)
    assert "满 7 本" in 本级进度._评语(55, 0.5, 7, False)
    assert 本级进度._评语(100, 1.0, 18, True, 最高本=True) == "全部满级了"


def test_点一本就跟那一本的上限比(页):
    页.刷新()
    页.类别.setCurrentText("英雄")
    assert not 页.本级卡.isHidden() and 页.本级卡.分.text() == "100"
    assert _行(页, "野蛮人之王")[3:] == ["95", "到上限了"]
    next(项 for 项 in 页.档.某类("英雄") if 项.名称 == "野蛮人之王").等级 = 30
    页.刷新()
    assert _行(页, "野蛮人之王")[3:] == ["95", "还差 65 级"]
    页.本级卡.看哪本.emit(10)
    assert _行(页, "野蛮人之王")[3:] == ["40", "还差 10 级"]
    assert "10 本的上限" in 页.进度.text() and "还差 1 样" in 页.本级卡.还差.text()
    页.本级卡.看哪本.emit(16)
    assert 页._看本 == 0 and _行(页, "野蛮人之王")[3] == "95"


def test_没解锁的也列出来(页):
    项 = next(项 for 项 in 页.档.某类("战宠"))
    页.档.条目.remove(项)
    页.刷新()
    页.类别.setCurrentText("战宠")
    assert _行(页, 项.名称)[1] == "—" and _行(页, 项.名称)[4] == "还没有"


def test_夜世界和读不到资料时不显示评分(页, monkeypatch):
    页.刷新()
    页.世界.setCurrentText("夜世界")
    assert 页.本级卡.isHidden()
    页.世界.setCurrentText("主世界")

    def 坏(*_):
        raise OSError

    monkeypatch.setattr(本级进度, "评价", 坏)
    页.刷新()
    assert 页.本级卡.isHidden() and 页.表.rowCount() > 0


def test_换了更低本的号_不停在旧的选择上(页, monkeypatch):
    页.刷新()
    页.本级卡.看哪本.emit(12)
    新 = copy.deepcopy(页.档)
    新.大本营 = 10
    monkeypatch.setattr(账号档案, "读取最新", lambda *_: 新)
    页.刷新()
    assert 页._看本 == 0
