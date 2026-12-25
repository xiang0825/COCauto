"""rc396：12/25 13:49 副号空着 2 个工人、金币 2100 万，开头先刷掉 2400 万的墙，大脑挑好的建筑就没钱升了。"""

import inspect
import time
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from 数据库.任务数据库 import 任务数据库
from 模块 import 刷墙工人, 账号模式
from 线程.自动化机器人 import 自动化机器人


@pytest.fixture
def 境(tmp_path):
    库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    设置 = 库.获取设置()
    设置.账号模式, 设置.是否保持实验室工人不闲, 设置.满仓自动顺手刷墙 = 账号模式.新手号, True, True
    ctx = NS(数据库=库, 设置=设置, 账号模式=账号模式.新手号, 置脚本状态=Mock())
    ctx.工人 = lambda 空闲, 总数=5, 前=0: 库.更新状态("工人状态", {"空闲工人": 空闲, "工人总数": 总数, "更新时间": time.time() - 前})
    return ctx


def test_空着两个以上才先派(境):
    刷墙工人.记一笔(境.数据库, "满仓")
    for 空闲, 总数, 先派 in ((2, 5, True), (5, 5, True), (1, 5, False), (0, 5, False), (2, 7, False), (3, 7, True), (2, 2, False)):
        境.工人(空闲, 总数)
        assert 刷墙工人.先派再刷(境) is 先派, (空闲, 总数)
    境.工人(2, 前=1000)                      # 太久以前读的人数不算数，照旧先刷
    assert not 刷墙工人.先派再刷(境)


def test_钱不多或不留人刷墙的_照旧先刷(境):
    境.工人(2)
    assert not 刷墙工人.先派再刷(境)          # 没满过仓：派完不会留人刷墙，墙就没人刷了
    刷墙工人.记一笔(境.数据库, "满仓")
    assert 刷墙工人.先派再刷(境)
    境.设置.留一个工人刷墙 = False
    assert not 刷墙工人.先派再刷(境)


def test_刚回来的号满仓先记一笔_再决定先后():
    """「钱多」只看六小时内满过仓；离开七小时回来，要先记这一次的满仓，不然还是先刷墙。"""
    文 = inspect.getsource(自动化机器人._执行托管前置内政)
    assert 文.index('刷墙工人.记一笔(self.数据库, "满仓")') < 文.index("刷墙工人.先派再刷(上下文)") < 文.index("先刷墙再派工人\"")
