"""rc364：托管里手上有主世界的竞赛任务，刚发现仓库满就接着打，不先停半小时（12/23 09:18 副号先跑去了夜世界）。"""
import threading
import time
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from 任务流程.活动.部落竞赛 import 夜世界任务类型
from 数据库.任务数据库 import 任务数据库
from 线程.自动化机器人 import 只为竞赛, 自动化机器人


@pytest.fixture
def 境(tmp_path):
    库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    设置 = 库.获取设置()
    设置.满仓自动顺手刷墙, 设置.是否刷夜世界, 设置.是否夜世界星星奖励, 设置.是否部落竞赛接任务, 设置.是否刷主世界 = False, False, False, True, True
    设置.黑油储存上限 = 260_000
    库.保存设置(设置)
    库.更新状态("家乡资源", {"识别成功": True, "可信": True, "位数已校验": True, "金币": 22_500_000, "圣水": 22_500_000,
                        "黑油": 260_000, "储罐参考上限": {"金币": 22_500_000, "圣水": 22_500_000}})
    库.更新状态("工人状态", {"空闲工人": 0, "工人总数": 5, "更新时间": time.time()})
    机 = 自动化机器人.__new__(自动化机器人)
    机.数据库, 机.停止事件 = 库, threading.Event()
    机._执行托管前置内政 = lambda *a: True
    机._空档打仗攒符石 = Mock(return_value=True)
    机.做过 = []
    机._执行任务计划项 = lambda 键, c, d: 机.做过.append((键, getattr(机, "_满仓动作覆盖", None))) or (True, False)
    机.ctx = NS(数据库=库, 设置=设置, _托管巡检根目录=tmp_path, 置脚本状态=Mock(), 页面恢复失败=False,
              _启用任务键集合={"account_hosting"}, _外层任务下次检查时间={})
    机.竞赛 = lambda **改: 库.更新状态("部落竞赛检查记录", {
        "结果": "已有任务", "时间": time.time() - 60, "当前任务时间": time.time() - 900, "当前任务类型": "未知",
        "当前任务进度": [7, 12], "进攻计数": 58, "看时进攻计数": 58, "进度基线": {"进度": 0, "进攻计数": 56}, **改})
    return 机


def _主世界(机):
    机.做过.clear()
    机._执行账号托管任务(机.ctx, None, 1)
    assert getattr(机, "_满仓动作覆盖", None) is None      # 打完要还原，不影响别的
    return [覆盖 for 键, 覆盖 in 机.做过 if 键 == "main_resource"]


def test_有竞赛任务_刚满和冷却中都接着打(境):
    境.竞赛()
    assert _主世界(境) == [只为竞赛]
    境.ctx._外层任务下次检查时间["main_resource"] = time.monotonic() + 1500
    assert _主世界(境) == [只为竞赛]
    assert any("接着打" in str(调.args[0]) for 调 in 境.ctx.置脚本状态.call_args_list)


def test_没有竞赛任务_照旧满仓就停(境):
    assert _主世界(境) == [None]
    境.竞赛(当前任务类型=夜世界任务类型)
    assert _主世界(境) == [None]
    境.ctx._外层任务下次检查时间["main_resource"] = time.monotonic() + 1500
    assert _主世界(境) == []


def test_钱花掉了_满仓冷却马上作废(境):
    """12/23 09:37 刷墙花掉 1800 万，满仓时定的「半小时后再看」还压着不打。"""
    境.ctx._外层任务下次检查时间["main_resource"] = time.monotonic() + 1500
    assert _主世界(境) == []                                            # 还满着：照旧等
    境.数据库.更新状态("家乡资源", {"识别成功": True, "可信": True, "位数已校验": True, "金币": 4_150_000, "圣水": 10_500_000,
                          "黑油": 260_000, "储罐参考上限": {"金币": 22_500_000, "圣水": 22_500_000}})
    assert _主世界(境) == [None] and "main_resource" not in 境.ctx._外层任务下次检查时间
    assert any("又有空位" in str(调.args[0]) for 调 in 境.ctx.置脚本状态.call_args_list)
