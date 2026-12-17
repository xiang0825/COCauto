"""rc262：满仓学习试打要真的打。

托管发现主/夜世界都满了、还有没试完的阵容，就「主动发起学习试打」，并把
「资源打满后动作」临时改成「继续打鱼」。可改的是一份设置对象，打鱼时
``self.设置`` 每次从数据库重新读，改动不生效：每 50 秒发起一次，又被「满仓跳过打鱼」
挡回去，一场没打（12/18 05:14 起空转）。
"""

from types import SimpleNamespace as NS
from unittest.mock import Mock

from 线程.自动化机器人 import 自动化机器人


def _机器人(设置动作):
    机 = 自动化机器人.__new__(自动化机器人)
    type(机)  # noqa: B018
    机.__dict__["_测试设置"] = NS(资源打满后动作=设置动作)
    return 机


def test_没有覆盖时按设置走(monkeypatch):
    monkeypatch.setattr(自动化机器人, "设置", property(lambda self: self.__dict__["_测试设置"]))
    机 = _机器人("继续下一项")
    assert 机._满仓继续下一项() is True
    assert 机._满仓继续打鱼(NS(置脚本状态=Mock()), "主世界") is False


def test_学习试打覆盖成继续打鱼(monkeypatch):
    monkeypatch.setattr(自动化机器人, "设置", property(lambda self: self.__dict__["_测试设置"]))
    机 = _机器人("继续下一项")
    机._满仓动作覆盖 = "继续打鱼"
    上下文 = NS(置脚本状态=Mock())
    assert 机._满仓继续下一项() is False
    assert 机._满仓继续打鱼(上下文, "主世界") is True
    机._满仓动作覆盖 = None
    assert 机._满仓继续下一项() is True
