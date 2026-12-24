"""rc385：低本有自己的阵容可以试；高本不会拿低本那几套去浪费场次。"""
from types import SimpleNamespace

import pytest

from 模块.公共 import 兵种资料, 阵容预设
from 模块.学习 import 配兵探索


def 档(本, 会的):
    兵 = [SimpleNamespace(名称=名, 等级=级, 上限=max(级, 3)) for 名, 级 in 会的.items()]
    return SimpleNamespace(大本营=本, 某类=lambda 类, 世界=None: 兵 if 类 == "兵种" else [])


@pytest.mark.parametrize("本, 会的, 有, 没有", [
    (2, {"野蛮人": 1}, {"全野蛮人"}, {"野蛮人弓箭手"}),
    (2, {"野蛮人": 1, "弓箭手": 1}, {"全野蛮人", "野蛮人弓箭手"}, {"巨人弓箭手"}),
    (3, {"野蛮人": 2, "弓箭手": 2, "巨人": 1, "哥布林": 1}, {"野蛮人弓箭手", "巨人弓箭手", "哥布林弓箭手"}, {"全野蛮人", "巨人法师地面"}),
    (19, {"野蛮人": 12, "弓箭手": 12, "巨人": 13, "哥布林": 9, "炸弹人": 12, "气球兵": 11, "飞龙": 12, "法师": 12},
     {"飞龙气球狂暴", "纯飞龙闪电", "巨人法师地面"}, {"全野蛮人", "野蛮人弓箭手", "巨人弓箭手", "哥布林弓箭手", "气球兵弓箭手", "巨人炸弹人弓箭手"}),
])
def test_几本会什么兵就试什么(本, 会的, 有, 没有):
    名单 = set(配兵探索.候选主世界阵容(档(本, 会的)))
    assert 有 <= 名单 and not (没有 & 名单)


def test_一套都凑不出来_低本不给空军():
    assert 配兵探索.候选主世界阵容(档(1, {"哥布林": 1})) == ["全野蛮人"]
    assert "纯飞龙闪电" in 配兵探索.候选主世界阵容(None)


def test_低本阵容的兵都认得_也会自己改比例去试():
    低 = [方案 for 方案 in 阵容预设.预设列表 if 方案.最高本 < 99]
    assert len(低) >= 6
    for 方案 in 低:
        assert set(方案.兵种权重) <= {项.名称 for 项 in 兵种资料.兵种列表} if hasattr(兵种资料, "兵种列表") else True
        assert not 方案.法术个数 and set(方案.关键兵种) <= set(方案.兵种权重)
        for 变 in 阵容预设.变种表[方案.名称]:
            assert 变.最高本 == 方案.最高本
    assert 阵容预设.变种表["野蛮人弓箭手"]


@pytest.mark.parametrize("营", [20, 30, 40, 70, 80, 130, 150, 200])
def test_小军营也配得满(营):
    低 = [方 for 方 in 阵容预设.预设映射.values() if 方.最高本 < 99]
    assert len(低) > 6                     # 连改出来的比例一起
    for 方 in 低:
        人口表 = {名: 兵种资料.人口(名) for 名 in 方.兵种权重}
        计划 = 兵种资料.补上凑数兵(兵种资料.按权重分配(方.兵种权重, 营, 人口表), 营, 人口表)
        assert sum(兵种资料.人口(名) * 数 for 名, 数 in 计划.items()) == 营, (方.名称, 计划)
        assert 营 < 30 or all(计划.get(名) for 名 in 方.关键兵种), (方.名称, 计划)


# ---------------------------------------------------------------- 最低资源门槛跟着本号仓库走
def _搜(monkeypatch, 本):
    from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务
    from 模块 import 账号档案

    档案 = None if 本 is None else SimpleNamespace(大本营=本, 某类=lambda 类, 世界=None: [])
    monkeypatch.setattr(账号档案, "读取最新", lambda 目录=None: 档案)
    话 = []
    上下文 = SimpleNamespace(置脚本状态=lambda 文, **k: 话.append(文), 设置=SimpleNamespace(),
                          数据库=SimpleNamespace(获取设置=lambda: SimpleNamespace(搜索目标最低下限=100_000)))
    搜 = 搜索目标敌人任务.__new__(搜索目标敌人任务)
    搜.上下文 = 上下文
    return 搜, 上下文, 话


@pytest.mark.parametrize("本, 最少, 最多", [(2, 300, 1000), (3, 2000, 10000), (5, 40_000, 100_000), (7, 150_000, 400_000)])
def test_低本不照19本的70万挑对手(monkeypatch, 本, 最少, 最多):
    搜, 上下文, 话 = _搜(monkeypatch, 本)
    线 = 搜._压到本号合适(上下文, 700_000)
    assert 最少 <= 线 <= 最多 and 话
    assert 搜.按阶段计算搜索目标(上下文, 线, 8, 0.1, 80) == 线 // 5 or 线 > 100_000      # 搜不到还会往下降


@pytest.mark.parametrize("本", [None, 9, 16, 19])
def test_高本和没档案的照设置(monkeypatch, 本):
    搜, 上下文, 话 = _搜(monkeypatch, 本)
    assert 搜._压到本号合适(上下文, 700_000) == 700_000 and not 话
    assert 搜.按阶段计算搜索目标(上下文, 700_000, 20, 0.1, 200) == 100_000
