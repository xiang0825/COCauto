import pytest
from 任务流程.建筑升级.寻找建筑 import 寻找建筑
from 任务流程.夜世界.夜世界发育 import 解析建造菜单优先目标 as 解析


@pytest.mark.parametrize("名,错", [("训练营","暗黑训练营"),("加农炮","跳弹加农炮"),("箭塔","多人箭塔"),("法术工厂","暗黑法术工厂")])
def test_建筑不串名(名,错):
    assert not 寻找建筑._建筑候选命中(名,名,错)


def test_字典():
    from 模块.名称识别 import 标准名
    for 名 in ("飛龍","飞 龙","Dragon"):
        assert 标准名(名)=="飞龙"
    assert 标准名("野面人之王")=="野蛮人之王"
    assert 标准名("永恒之书")=="永恒书卷"
    assert 标准名("隱形法術")=="隐形法术"
    assert 标准名("训练营×２")=="训练营"


def test_完整名称胜过子串():
    rows=[([650,120],"雷电飞龙",.99),([650,170],"飛龍",.97)]
    assert 解析(rows,["飞龙"])==("飞龙",(650,170))
    assert 解析(rows[:1],["飞龙"]) is None
    assert 解析(rows,["飞龙"],排除集合={"飛龍"}) is None
