from pathlib import Path

import pytest

from 模块 import 升级建议, 账号档案, 账号接管


def 满十六本():
    数据 = 账号档案.解析((Path(__file__).parent / "fixtures/account/village.json").read_text())
    数据.大本营 = 16
    表 = 账号档案.编号表()
    for 项 in 数据.条目:
        if 项.世界 == "主世界" and 项.编号 in 表:
            项.完成时间 = None
            项.上限 = 账号档案._上限(表[项.编号], 16, 0)
            项.等级 = 项.上限 or 1
        if 项.名称 == "大本营":
            项.等级 = 16
    return 数据


def test_十六本主力满可建议且冷门兵不影响():
    档 = 满十六本()
    next(项 for 项 in 档.某类("兵种") if 项.名称 == "野蛮人").等级 = 1
    表, 缺 = 升级建议.接管建议(档, 档.时间)
    assert not 缺 and 表["工人"][0].名称 == "大本营"


@pytest.mark.parametrize("名", ["兵营", "实验室", "弓箭女皇", "雷电飞龙", "飞龙", "雷电法术", "攻城训练营", "大本营"])
@pytest.mark.parametrize("状态", ["在升", "缺资料", "未收录上限"])
def test_前置条件不能漏判(名, 状态):
    档 = 满十六本()
    项 = next(x for x in 档.条目 if x.世界 == "主世界" and x.名称 == 名)
    if 状态 == "在升":
        项.完成时间 = 档.时间 + 300
    if 状态 == "缺资料":
        档.条目.remove(项)
    if 状态 == "未收录上限":
        项.上限 = None
    表, 缺 = 升级建议.接管建议(档, 档.时间)
    assert 缺 and all(x.名称 != "大本营" for x in 表["工人"])


def test_接管和界面都提示兵营缺口():
    档 = 满十六本()
    next(x for x in 档.某类("建筑") if x.名称 == "兵营").数量 = 3
    计划 = 账号接管.生成接管计划(档, 现在=档.时间)
    assert "兵营" in str(计划["升17本待办"])
    assert all(x.名称 != "大本营" for x in 计划["升级建议"]["工人"])
    assert any("兵营" in 行 for 行 in 升级建议.现在可以做(档, 现在=档.时间))


def test_缺主力等级时继续研究():
    档 = 满十六本()
    next(x for x in 档.某类("兵种") if x.名称 == "雷电飞龙").等级 -= 1
    表, 缺 = 升级建议.接管建议(档, 档.时间)
    assert 缺 and 表["实验室"][0].名称 == "雷电飞龙"
    assert not any(x.名称 == "大本营" for x in 表["工人"])
