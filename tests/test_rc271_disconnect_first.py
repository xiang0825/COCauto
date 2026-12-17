"""rc271：日常任务前先处理断线弹窗，再确认主世界。"""

from types import SimpleNamespace as NS
from unittest.mock import Mock

from 线程.自动化机器人 import 自动化机器人


def test_先断线重连再确认主世界():
    机 = 自动化机器人.__new__(自动化机器人)
    顺序 = []
    机._断线时恢复游戏连接 = Mock(side_effect=lambda *a: 顺序.append("断线") or True)
    机._进入并确认主世界 = Mock(side_effect=lambda *a: 顺序.append("主世界") or True)
    上下文 = NS(页面恢复失败=False, 置脚本状态=Mock())
    assert 机._日常任务前确认主世界(上下文, object(), "测试") is True
    assert 顺序[:2] == ["断线", "主世界"]


def test_断线恢复失败就停():
    机 = 自动化机器人.__new__(自动化机器人)
    机._断线时恢复游戏连接 = Mock(return_value=False)
    机._进入并确认主世界 = Mock(return_value=True)
    上下文 = NS(页面恢复失败=False, 置脚本状态=Mock())
    assert 机._日常任务前确认主世界(上下文, object(), "测试") is False
    机._进入并确认主世界.assert_not_called()
    assert 上下文.页面恢复失败 is True
