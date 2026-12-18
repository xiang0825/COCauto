import pytest
from 任务流程.建筑升级.寻找建筑 import 寻找建筑
from 任务流程.夜世界.夜世界发育 import 解析建造菜单优先目标 as 解析


@pytest.mark.parametrize(
    "名,错",
    [
        ("训练营", "暗黑训练营"),
        ("加农炮", "跳弹加农炮"),
        ("箭塔", "多人箭塔"),
        ("法术工厂", "暗黑法术工厂"),
    ],
)
def test_建筑不串名(名, 错):
    assert not 寻找建筑._建筑候选命中(名, 名, 错)


def test_字典():
    from 模块.名称识别 import 标准名

    for 名 in ("飛龍", "飞 龙", "Dragon"):
        assert 标准名(名) == "飞龙"
    assert 标准名("野面人之王") == "野蛮人之王"
    assert 标准名("永恒之书") == "永恒书卷"
    assert 标准名("隱形法術") == "隐形法术"
    assert 标准名("训练营×２") == "训练营"


def test_完整名称胜过子串():
    rows = [([650, 120], "雷电飞龙", 0.99), ([650, 170], "飛龍", 0.97)]
    assert 解析(rows, ["飞龙"]) == ("飞龙", (650, 170))
    assert 解析(rows[:1], ["飞龙"]) is None
    assert 解析(rows, ["飞龙"], 排除集合={"飛龍"}) is None


def test_游戏编号表全量交叉():
    from 模块.账号档案 import 编号表, 研究类别

    for 类 in (研究类别, {"建筑", "陷阱"}):
        名单 = {
            项["名"]
            for 项 in 编号表().values()
            if 项["村"] == "主世界" and 项["类"] in 类 and 项.get("名")
        }
        assert len(名单) >= 50
        for 名 in 名单:
            for 行 in 名单:
                if 类 == 研究类别:
                    结果 = 解析([([650, 120], 行, 0.99)], [名])
                else:
                    结果 = 寻找建筑._建筑候选命中(名, 名, 行)
                assert bool(结果) == (名 == 行), (名, 行)
