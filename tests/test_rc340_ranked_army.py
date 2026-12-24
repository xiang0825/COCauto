"""rc340：排位前换上战绩最好、试满场次的阵容；正在试别的阵容时把排位连着打完再换回去。"""
import time
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from 任务流程.主世界打鱼 import 排位状态
from 任务流程.军队配置 import 出战英雄
from 任务流程.日常 import 日常公共
from 数据库.任务数据库 import 任务数据库
from 模块.学习 import 配兵探索
from 线程.自动化机器人 import 自动化机器人

pytestmark = pytest.mark.usefixtures("不试变种")

旧, 新 = "闪电雷龙空军", "超级飞龙气球"


def _项(场, 星):
    return {"场次": 场, "均星": 星, "总星": 场 * 星, "总摧毁": 场 * 70.0, "两星数": int(场 * .6), "三星数": 0,
            "近期星数": [星] * min(场, 10)}


def test_最稳阵容_只认试满的_先认锁定的():
    态 = {"主世界": {"阵容统计": {旧: _项(61, 1.52), "纯飞龙闪电": _项(178, 1.39), 新: _项(2, 3.0)}, "锁定最佳": 旧}}
    assert 配兵探索.最稳阵容(态, "主世界", [旧, "纯飞龙闪电", 新]) == 旧
    态["主世界"]["锁定最佳"] = ""
    assert 配兵探索.最稳阵容(态, "主世界", [旧, "纯飞龙闪电", 新]) == 旧      # 没锁就挑评分高的，不是只打 2 场的
    assert 配兵探索.最稳阵容(态, "主世界", [新]) == ""


@pytest.fixture
def 境(tmp_path, monkeypatch):
    库 = 任务数据库(str(tmp_path / "t.db"))
    设 = 库.获取设置()
    设.是否自适应调整配兵 = True
    设.是否自动打排位赛 = True
    设.阵容预设 = 新
    库.保存设置(设)
    配兵探索.保存探索状态(库, {"主世界": {"阵容统计": {旧: _项(61, 1.52), 新: _项(2, 1.0)}, "锁定最佳": 旧}})
    monkeypatch.setattr(配兵探索, "候选主世界阵容", lambda *a, **k: [旧, 新])
    monkeypatch.setattr(出战英雄, "需要补位", lambda c: (False, ""))
    日常公共.写入任务记录(库, 排位状态.任务键, {
        "状态": "可进攻", "场次": 7, "总场次": 10, "截止": time.time() + 86400})
    说, 顺序 = [], []

    class 假上下文(NS):
        @property
        def 设置(self):          # 和真的一样，每次从库里读
            return 库.获取设置()

    ctx = 假上下文(数据库=库, 置脚本状态=lambda 文, *a, **k: 说.append(文), 停止事件=NS(is_set=lambda: False),
               页面恢复失败=False, _竞赛原阵容快照={})
    机 = 自动化机器人.__new__(自动化机器人)
    机.数据库 = 库
    monkeypatch.setattr(自动化机器人, "设置", None, raising=False)
    机._进入并确认主世界 = Mock(return_value=True)
    monkeypatch.setattr("线程.自动化机器人.编辑军队任务",
                        lambda c: NS(执行=lambda: 顺序.append("配" + c.设置.阵容预设) or True))

    def 打():
        顺序.append("打")
        记 = 日常公共.读取任务记录(库, 排位状态.任务键)
        日常公共.写入任务记录(库, 排位状态.任务键, dict(记, 场次=记["场次"] + 1))
        return True

    monkeypatch.setattr("线程.自动化机器人.主世界打鱼任务", lambda c: NS(执行=打))
    return NS(机=机, ctx=ctx, 库=库, 说=说, 顺序=顺序)


def test_正在试新阵容_换上最好的再把排位连着打完(境):
    assert 境.机._执行排位赛计划(境.ctx, None) is True
    assert 境.顺序 == ["配" + 旧, "打", "打", "打"]              # 7/10 打到 10/10，只换一次阵容
    assert any("不用还在试打的" in 文 for 文 in 境.说)


def test_没在试新阵容_照旧一轮打一场(境):
    配兵探索.保存探索状态(境.库, {"主世界": {"阵容统计": {旧: _项(61, 1.52), 新: _项(30, 1.0)}, "锁定最佳": 旧}})
    assert 境.机._执行排位赛计划(境.ctx, None) is True
    assert 境.顺序 == ["配" + 旧, "打"]


def test_换阵容时页面对不上就不打排位(境, monkeypatch):
    monkeypatch.setattr("线程.自动化机器人.编辑军队任务", lambda c: NS(执行=lambda: False))
    assert 境.机._执行排位赛计划(境.ctx, None) is False
    assert "打" not in 境.顺序 and 境.ctx.页面恢复失败 is True
