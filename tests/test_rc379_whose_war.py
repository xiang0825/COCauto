"""rc379：小号没参战，首页的部落战倒计时要写清是主号的；「观战」不被主页图标盖掉；差很多的阵容不拿来复查。"""
import time
from types import SimpleNamespace as NS
from unittest.mock import Mock

import numpy as np
import pytest

from 任务流程.日常 import 日常公共
from 应用 import 倒计时
from 模块 import 多账号隔离, 收尾排班
from 模块 import 部落战倒计时 as 图标读
from 模块.学习 import 配兵探索 as 探

现在 = time.mktime((2026, 12, 23, 23, 0, 0, 0, 0, -1))
设 = NS(是否自动打部落战=True, 是否部落竞赛接任务=True)


def _战(状态, **多):
    return {"日常任务记录": {"clan_war_state": {"状态": 状态, "来源": "部落战地图", **多}}}


def test_标题写是谁的_没参战的也说一声(monkeypatch):
    截 = 现在 + 14 * 3600
    主 = _战("战斗日")
    主["日常任务记录"] |= {"clan_war_scout": {"战斗截止": 截}, "clan_war_attack": {"战斗截止": 截, "打过": [{"号": 6}]}}
    槽 = [{"槽键": "副", "当前": True, "大本营": 16}, {"槽键": "主", "主号": True, "大本营": 19}]
    monkeypatch.setattr(多账号隔离, "列出全部账号槽", lambda *a: 槽)
    monkeypatch.setattr(多账号隔离, "读快照", lambda 键: {"状态": 主})
    monkeypatch.setattr(收尾排班, "竞赛截止", lambda *a: 0.0)
    战, = 倒计时.列(_战("观战", 截止=现在 + 13 * 3600, 阶段="准备日"), 设, 现在)
    assert 战.标题() == "⚔️ 主号的部落战" and 战.说.endswith("；16 本 没参战，不用管")
    战, = 倒计时.列({}, 设, 现在)
    assert "没参战" not in 战.说
    monkeypatch.setattr(多账号隔离, "列出全部账号槽", lambda *a: [{"槽键": "主", "当前": True, "主号": True, "大本营": 19}])
    assert 倒计时.列(主, 设, 现在)[0].标题() == "⚔️ 部落战"            # 只有一个号就不用写


@pytest.mark.parametrize("阶段, 旧截止, 剩, 应该", [
    ("准备日", 13 * 3600, 13 * 3600 - 900, "观战"),        # 同一场，还在准备
    ("准备日", -600, 24 * 3600 - 1500, "观战"),            # 同一场，开打了
    ("战斗日", -600, 23 * 3600, "准备日"),                 # 打完了，新的一场
    ("战斗日", 5 * 3600, 5 * 3600 - 900, "观战")])
def test_观战不被主页图标盖掉(monkeypatch, 阶段, 旧截止, 剩, 应该):
    旧 = {"状态": "观战", "阶段": 阶段, "截止": 现在 + 旧截止, "来源": "部落战地图", "时间": 现在 - 7 * 3600}
    写 = {}
    monkeypatch.setattr(日常公共, "读取任务记录", lambda *a: dict(旧))
    monkeypatch.setattr(日常公共, "写入任务记录", lambda 库, 键, 值: 写.update(值))
    monkeypatch.setattr(图标读, "读主页", lambda *a: {"类": "部落战", "剩余秒": 剩, "还能打": False})
    图标读.更新(NS(数据库=object(), 获取OCR引擎=lambda: None, 置脚本状态=Mock()), np.zeros((600, 800, 3), np.uint8), 现在)
    assert 写["状态"] == 应该 and 写["截止"] > 现在


def _打(状态, 名, 星们, 时=None):
    for 星 in 星们:
        探.记录阵容战果(状态, "主世界", 名, 星数=星, 摧毁率=50.0, 现在=时 or time.time())


def _锁甲():
    状态 = {}
    _打(状态, "甲", [1, 2, 1] * 5)
    _打(状态, "乙", [1] * 15)
    状态["主世界"].update({"锁定最佳": "甲", "上次锁定": "甲"})
    return 状态


def _选(状态, 候选=("甲", "乙", "丙")):
    return 探.选择当前阵容(状态, "主世界", list(候选))


@pytest.mark.parametrize("几天前, 丙先", [(1, False), (20, True)])
def test_提早淘汰的两周内不拿来复查(几天前, 丙先):
    """实机：巨人法师地面试了 4 场 0、0、2、0，40 场后又要打 8 场。"""
    状态 = _锁甲()
    _打(状态, "丙", [0, 0, 2, 0], time.time() - 几天前 * 86400)
    _选(状态)
    _打(状态, "甲", [1, 2] * 20)
    选 = _选(状态)
    assert (选["阶段"], 选["阵容名"]) == ("复查", "丙" if 丙先 else "乙")


@pytest.mark.parametrize("四场, 停", [([0, 1, 0, 1], True), ([1, 1, 0, 2], False)])
def test_复查四场明显差就停(四场, 停):
    状态 = _锁甲()
    _选(状态, "甲乙")
    _打(状态, "甲", [1, 2] * 20)
    assert _选(状态, "甲乙")["阵容名"] == "乙"
    _打(状态, "乙", 四场[:3])
    assert _选(状态, "甲乙")["阵容名"] == "乙"
    _打(状态, "乙", 四场[3:])
    assert _选(状态, "甲乙")["阵容名"] == ("甲" if 停 else "乙")
