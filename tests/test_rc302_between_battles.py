"""rc302：每打一场不再白回外层走一圈（12/19 03:13 实机：工人 0/5，还因「资源增长」回去复查，多花 37 秒）。"""
import time
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from 任务流程.日常 import 日常公共
from 任务流程.日常.保持不闲 import 保持不闲任务
from 数据库.任务数据库 import 任务数据库
from 模块 import 托管巡检日志, 账号模式
from 线程.自动化机器人 import 自动化机器人


def _库(tmp_path, 空闲, 多久前=10):
    库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    库.更新状态("工人状态", {"空闲工人": 空闲, "工人总数": 5, "更新时间": time.time() - 多久前})
    return 库


@pytest.mark.parametrize("空闲,多久前,全忙", [(0, 10, True), (1, 10, False), (0, 600, False)])
def test_刚读过全忙才跳过刷墙(tmp_path, 空闲, 多久前, 全忙):
    assert 自动化机器人._刚读过工人全忙(NS(数据库=_库(tmp_path, 空闲, 多久前))) is 全忙


def test_没读过工人照常去刷墙(tmp_path):
    assert 自动化机器人._刚读过工人全忙(NS(数据库=任务数据库(文件路径=str(tmp_path / "t.db")))) is False


def test_工人全忙时资源涨了也不算能动(tmp_path):
    库 = _库(tmp_path, 0)
    托管巡检日志.记录资源不足("建筑", "法术工厂", 当前资源={"金币": 1, "圣水": 1, "黑油": 1}, 根目录=tmp_path)
    ctx = NS(数据库=库, 设置=库.获取设置(), 账号模式=账号模式.新手号, 置脚本状态=Mock())
    不闲 = 保持不闲任务(ctx)
    assert 不闲._资源不足项现在能动(tmp_path) is False
    库.更新状态("工人状态", {"空闲工人": 1, "工人总数": 5, "更新时间": time.time()})
    assert 不闲._资源不足项现在能动(tmp_path) is True


def test_战后先看工人再看资源():
    import inspect

    源 = inspect.getsource(自动化机器人)
    段 = 源[源.index("if 临近完工:\n                        让出原因 = 完工说明"):源.index("托管节律让出：")]
    assert 段.index("_现场多出空闲工人") < 段.index("_资源不足项现在能动") < 段.index("检查资源不足是否可复查(")


# ---------- 弱号碰到强对手要肥得多才打 ----------

@pytest.fixture
def 搜(monkeypatch):
    import numpy as np

    from 任务流程.主世界打鱼 import 战斗档案
    from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务
    from 模块.检测 import 防空识别

    任务 = 搜索目标敌人任务.__new__(搜索目标敌人任务)
    任务.高级, 任务.吃力, 任务.评分 = 4, True, 2_500_000
    日志 = []
    任务.上下文 = NS(
        设置=NS(是否采集进攻界面图像=False, 战利品优先级="均衡", 是否自动配兵=False, 自动配兵玩法=""),
        op=NS(获取屏幕图像cv=lambda *a, **k: np.zeros((600, 800, 3), np.uint8)), 日志=日志,
        置脚本状态=lambda 文, *a, **k: 日志.append(文),
        数据库=NS(获取设置=lambda: NS(欲进攻资源建筑靠近地图边缘最小比例=0.3, 战利品优先级="均衡")))
    任务.等待下一个按钮出现 = lambda c: True
    任务.识别当前资源 = lambda c, i: {"金币": 1, "圣水": 1, "黑油": 1, "战利品评分": 任务.评分}
    任务.已出现图片 = lambda *a, **k: (False, (0, 0))
    任务.点击下一个按钮 = Mock(return_value=True)
    任务._读取搜索限制配置 = lambda c: (60, 600.0, 5)
    任务._检测器替身 = NS(检测=lambda i: [])
    monkeypatch.setattr(搜索目标敌人任务, "检测器", property(lambda self: self._检测器替身), raising=False)
    任务.计算资源易窃取评分 = lambda *a, **k: (9.0, {"资源建筑数": 6, "储存建筑数": 0})
    任务.是否有足够资源建筑靠近边缘 = lambda *a, **k: True
    任务.获取自适应资源筛选门槛 = lambda *a: (5.0, None, "")
    任务.打印状态信息 = 任务._记录战利品评分 = lambda *a, **k: None
    monkeypatch.setattr(战斗档案, "打强对手吃力", lambda: 任务.吃力)
    monkeypatch.setattr(战斗档案, "留对手图", lambda c: None)
    monkeypatch.setattr(防空识别, "高级防空数", lambda *a: 任务.高级)
    return 任务


def test_弱号遇强对手_刚过门槛不打_肥得多才打(搜):
    assert 搜.执行单次搜索(搜.上下文, 1, 2_000_000) is False
    assert "4 座高级防空" in 搜.上下文.日志[-1]
    搜.评分 = 3_300_000
    assert 搜.执行单次搜索(搜.上下文, 2, 2_000_000) is True


def test_高级防空只有一座或打得好的号_门槛不变(搜):
    搜.高级 = 1
    assert 搜.执行单次搜索(搜.上下文, 1, 2_000_000) is True
    搜.高级, 搜.吃力 = 4, False
    assert 搜.执行单次搜索(搜.上下文, 1, 2_000_000) is True
