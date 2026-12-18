"""rc274：已到期的升级项上次检查时已经查过（工人仍忙），不再每打完一场就清 keep_busy 冷却。"""
from types import SimpleNamespace
from unittest.mock import patch

from 线程.自动化机器人 import 自动化机器人


def _机器人(上次检查):
    机器人 = 自动化机器人.__new__(自动化机器人)
    机器人.数据库 = SimpleNamespace()
    return 机器人, {"上次检查": 上次检查}


def _判(上次检查, 剩余秒们, 现在=10_000.0):
    机器人, 记录 = _机器人(上次检查)
    决策 = {"已到期项目": [{"名称": "部落城堡", "剩余秒": 秒} for 秒 in 剩余秒们]}
    with patch("任务流程.日常.日常公共.读取任务记录", return_value=记录):
        return 机器人._到期项需要立即复查(决策, 现在=现在)


def test_到期后已经查过一次_三分钟后不再清冷却():
    # 城堡 30 分钟前就「到期」了，3 分钟前刚查过工人
    assert _判(上次检查=10_000 - 180, 剩余秒们=[-1800]) is False


def test_上次检查之后才到期的要马上查():
    assert _判(上次检查=10_000 - 180, 剩余秒们=[-60]) is True


def test_即将到期的也马上查():
    assert _判(上次检查=10_000 - 180, 剩余秒们=[120]) is True


def test_上次检查超过十分钟就再查():
    assert _判(上次检查=10_000 - 700, 剩余秒们=[-1800]) is True


def test_读记录出错时照旧马上查():
    机器人, _ = _机器人(0)
    with patch("任务流程.日常.日常公共.读取任务记录", side_effect=RuntimeError("坏")):
        assert 机器人._到期项需要立即复查({"已到期项目": [{"剩余秒": -10}]}, 现在=1.0) is True
