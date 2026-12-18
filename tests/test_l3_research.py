from types import SimpleNamespace as NS
from unittest.mock import Mock
from 任务流程.兵种或法术升级.建造菜单研究 import 主世界建造菜单研究任务 as 研究
from 任务流程.兵种或法术升级.打开要升级的兵种或法术 import (
    打开要升级的兵种或法术任务 as 旧研究,
)


def 测试任务(名):
    t = 研究.__new__(研究)
    t.上下文 = NS(置脚本状态=Mock())
    rows = [([640, 130], 名, 0.99)]
    t._公共_打开建造菜单并切换标签 = Mock(return_value=(True, rows))
    t._查询实验室状态 = Mock(return_value=(1, 1))
    t._公共_快速滑动建造菜单 = Mock()
    t._公共_识别建造菜单 = Mock(return_value=rows)
    t._公共_点击建造菜单安全点 = Mock(return_value=False)
    t._尝试提交目标升级 = Mock(return_value=(True, ""))
    t._收尾关闭残留面板 = Mock()
    return t


def test_点击拒绝不再提交():
    t = 测试任务("飛龍")
    t.研究(["飞龙"])
    t._公共_点击建造菜单安全点.assert_called_once()
    t._尝试提交目标升级.assert_not_called()


def test_明确计划不默认改升其他():
    t = 测试任务("雷电飞龙")
    t.研究(["飞龙"])
    t._公共_点击建造菜单安全点.assert_not_called()


def test_旧列表不串名():
    t = 旧研究.__new__(旧研究)
    t.欲升级的兵种或法术 = "飞龙"
    assert t._模糊匹配目标名称(["飛龍"])
    assert not t._模糊匹配目标名称(["飞龙宝宝", "雷电飞龙"])


def test_比价时列表已移动不能点旧坐标():
    t = 测试任务("飞龙")
    t._公共_识别建造菜单.return_value = [([640, 185], "飞龙", 0.99)]
    t.研究(["飞龙"])
    t._公共_点击建造菜单安全点.assert_not_called()


def test_识别与价格绑定():
    t = 测试任务("飛龍")
    t._研究页 = [
        ([[620, 100], [680, 125]], "飛龍", 0.99),
        ([[730, 113], [760, 138]], "500000", 0.99),
    ]
    t.上下文.数据库 = NS(
        获取最新完整状态=lambda: NS(状态数据={"家乡资源": {"圣水": 123}})
    )
    assert t._余额不够("飞龙")
