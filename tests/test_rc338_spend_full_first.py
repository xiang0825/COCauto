"""rc338：哪种资源快满就先升花它的；规则算得出的不再问本地模型。"""
import inspect
from types import SimpleNamespace as NS

import pytest

from 任务流程.日常 import 保持不闲, 建筑之锤, 装备升级
from 任务流程.战宠升级 import 建造菜单战宠
from 模块 import 本地模型助手, 账号档案

花费 = {"兵营": "圣水", "储金罐": "圣水", "圣水瓶": "金币", "箭塔": "金币", "弓箭女皇": "黑油", "暗黑重油罐": "圣水"}
方案 = ["兵营", "暗黑重油罐", "弓箭女皇", "储金罐", "箭塔", "圣水瓶"]


@pytest.fixture
def 段(monkeypatch):
    def 造(资源, 上限=None):
        上限 = 上限 or {"金币": 22_500_000, "圣水": 22_500_000, "黑油": 320_000}
        状态 = NS(状态数据={"家乡资源": 资源, "储罐容量档案": {"主世界": {币: {"上限": 值} for 币, 值 in 上限.items()}}})
        日志 = []
        甲 = NS(数据库=NS(获取最新完整状态=lambda: 状态), 上下文=NS(置脚本状态=日志.append), 日志=日志)
        类 = next(c for c in vars(保持不闲).values() if inspect.isclass(c) and hasattr(c, "_先花快满的"))
        甲._当前资源快照 = lambda: 类._当前资源快照(甲)
        甲.排 = lambda 名单: 类._先花快满的(甲, 名单)
        return 甲

    编号 = {名: 序 for 序, 名 in enumerate(花费)}
    monkeypatch.setattr(账号档案, "编号表", lambda: {编号[名]: {"资源": 币} for 名, 币 in 花费.items()})
    monkeypatch.setattr(账号档案, "读取最新", lambda *a, **k: NS(
        某类=lambda 类, 世界="主世界": [NS(名称=名, 编号=号) for 名, 号 in 编号.items()
                                if (名 == "弓箭女皇") == (类 == "英雄")]))
    return 造


def test_金币黑油满_圣水六成_先花金币黑油(段):
    甲 = 段({"金币": 22_500_000, "圣水": 13_529_313, "黑油": 320_000})
    assert 甲.排(方案) == ["弓箭女皇", "箭塔", "圣水瓶", "兵营", "暗黑重油罐", "储金罐"]
    assert "金币、黑油快满了" in 甲.日志[0]


@pytest.mark.parametrize("资源", [
    {"金币": 9_000_000, "圣水": 9_000_000, "黑油": 100_000},           # 都没满：照原来的顺序
    {"金币": 22_500_000, "圣水": 22_000_000, "黑油": 320_000},         # 全满：也照原来的顺序
    {},
])
def test_没有偏向就不改顺序(段, 资源):
    甲 = 段(资源)
    assert 甲.排(方案) == 方案 and 甲.日志 == []


def test_没有容量或档案就不改(段, monkeypatch):
    assert 段({"金币": 22_500_000}, {"圣水": 1}).排(方案) == 方案
    monkeypatch.setattr(账号档案, "读取最新", lambda *a, **k: None)
    assert 段({"金币": 22_500_000}).排(方案) == 方案


def test_规则算得出的四件事不再问模型():
    for 模块 in (保持不闲, 建筑之锤, 装备升级, 建造菜单战宠):
        assert "本地模型助手" not in inspect.getsource(模块)
    for 名 in ("智能选升排序", "评估魔法物品时机", "协同排优战宠与装备"):
        assert not hasattr(本地模型助手, 名)
