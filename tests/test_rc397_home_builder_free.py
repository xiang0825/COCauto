"""rc397：12/25 14:06 主号弓箭女皇升完，程序在夜世界白打了 11 分钟，工人一直空着。"""

import inspect
import time
from types import SimpleNamespace as NS

import pytest

from 数据库.任务数据库 import 任务数据库
from 模块 import 托管决策脑
from 线程.自动化机器人 import 自动化机器人


@pytest.fixture
def 境(tmp_path, monkeypatch):
    机 = 自动化机器人.__new__(自动化机器人)
    机.数据库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    项们 = {}
    monkeypatch.setattr(托管决策脑, "读取档案", lambda *_: {"进行中项目": 项们})

    def 摆(名, 完成, 世界="主世界", 类="建筑"):
        键 = f"{世界}:{类}:{名}"
        项们[键] = {"键": 键, "世界": 世界, "类别": 类, "名称": 名, "预计完成时间戳": 完成}

    def 看(时刻):
        机.数据库.更新状态("工人状态", {"空闲工人": 0, "工人总数": 6, "更新时间": 时刻})

    return NS(机=机, 摆=摆, 看=看, 空=lambda: 机._主世界工人刚空(NS()))


def test_上次看过以后才升完的_说一次(境):
    现在 = time.time()
    境.看(现在 - 20)
    境.摆("弓箭女皇", 现在 - 5)
    assert "弓箭女皇" in 境.空()
    assert 境.空() == ""                      # 说过一次就好：万一没读到工人数，也不会来回跑
    境.摆("尖刺塔", 现在 - 1)
    assert "尖刺塔" in 境.空()


@pytest.mark.parametrize("改", (
    {"完成差": 60}, {"看过差": 5}, {"世界": "夜世界"}, {"类": "实验室"}, {"看过差": None}))
def test_别的情况不回去(境, 改):
    现在 = time.time()
    if 改.get("看过差", 20) is not None:
        境.看(现在 - 改.get("看过差", 20))
    境.摆("弓箭女皇", 现在 + 改.get("完成差", -10), 改.get("世界", "主世界"), 改.get("类", "建筑"))
    assert 境.空() == ""


def test_去夜世界前和每打完一场都看():
    文 = inspect.getsource(自动化机器人)
    assert 文.count("self._主世界工人刚空(上下文)") == 3
