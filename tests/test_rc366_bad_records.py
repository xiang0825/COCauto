"""rc366：存下来的记录里有一项坏了，只当那一项没记过；磁盘满、时间回调、睡醒都不停挂机。"""
import copy
import json
import math
import time
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from 任务流程.日常 import 切换账号, 日常公共
from 任务流程.活动.部落竞赛 import 部落竞赛任务
from 数据库 import 今日统计, 日志统计归档
from 数据库.任务数据库 import 任务数据库
from 模块 import 内置AI, 多账号隔离, 托管决策脑, 托管巡检日志, 账号档案, 资源分配, 轮流换号
from 模块.学习 import 技能学习, 配兵探索
from 工具包.洗记录 import 洗, 洗表

坏值们 = [None, "abc", "", [1, 2], {"x": 1}, float("nan"), float("inf")]
坏名 = [repr(值)[:8] for 值 in 坏值们]
时 = 3600.0


@pytest.fixture
def 库(tmp_path):
    任务数据库._待补状态.clear()
    库 = 任务数据库(str(tmp_path / "库.db"))
    yield 库
    库.关闭本线程连接()


def test_只丢坏的那一项():
    项 = {"场次": 3, "总星": "x", "近": [1, 2], "强": [1, None], "名": "甲"}
    assert 洗(项, ("场次", "总星"), ("近",), ("强",)) == {"场次": 3, "近": [1, 2], "强": [1, None], "名": "甲"}
    assert 项["总星"] == "x", "不改别人手上的那份"
    assert "近" not in 洗({"近": [1, None]}, 串=("近",)) and "强" not in 洗({"强": "abc"}, 可空串=("强",))
    assert 洗(None) == {} and 洗表([1]) == {} and 洗表({"甲": 3, "乙": {}}) == {"乙": {}}


@pytest.mark.parametrize("坏", 坏值们, ids=坏名)
@pytest.mark.parametrize("键", ["场次", "总星", "星平方和", "总摧毁", "近期星数", "近星", "近强"])
def test_阵容战绩坏一项_照样选得出阵容_照样记得进去(库, 键, 坏):
    候选 = ["甲", "乙"]
    态 = {}
    for 名 in 候选:
        for _ in range(8):
            配兵探索.记录阵容战果(态, "主世界", 名, 星数=2, 摧毁率=80, 强敌=True)
    态["主世界"]["阵容统计"]["甲"][键] = 坏
    态["主世界"].update({"早退": {"乙": 坏}, "配不出": {"乙": {"次数": 坏, "时间": 坏}}, "复查": {"名": "乙", "起": 坏}})
    配兵探索.保存探索状态(库, 态)
    读 = 配兵探索.读取探索状态(库)
    assert 配兵探索.选择当前阵容(读, "主世界", 候选)["阵容名"] in 候选
    assert 配兵探索.记录阵容战果(读, "主世界", "甲", 星数=3, 摧毁率=100)["场次"] in (1, 9)
    assert 读["主世界"]["阵容统计"]["乙"]["场次"] == 8, "好的那套一场都不能丢"
    配兵探索.生成学习界面数据(库)


@pytest.mark.parametrize("坏", 坏值们, ids=坏名)
@pytest.mark.parametrize("键", ["场次", "总星", "近期摧毁", "近期强敌"])
def test_技能战绩坏一项_下兵时照样选得出时机(库, 键, 坏):
    名 = next(iter(技能学习.主世界技能策略表))
    技能学习.记录技能战果(库, "主世界", 名, 星数=3, 摧毁率=100, 强敌=1)
    态 = 技能学习.读取学习状态(库)
    态["主世界"]["统计"][名][键] = 坏
    技能学习.保存学习状态(库, 态)
    assert 技能学习.选择本场策略(库, "主世界")
    assert 技能学习.记录技能战果(库, "主世界", 名, 星数=1, 摧毁率=50)["场次"] in (1, 2)
    配兵探索.生成学习界面数据(库)


@pytest.mark.parametrize("坏", 坏值们, ids=坏名)
def test_今天的战绩坏一个数_后面的照样记得进去(库, 坏):
    今日统计.记录战斗(库, "胜利", 3)
    今日统计.记录夜世界战斗(库, 4, 120)
    全 = 今日统计.读取全部(库)
    天 = 全["按日"][今日统计.今天()]
    天["场次"] = 天["夜世界"]["场次"] = 天["夜世界"]["星数分布"]["4"] = 坏
    库.更新状态(今日统计.状态类型, 全)
    assert 今日统计.记录战斗(库, "胜利", 2) and 今日统计.记录夜世界战斗(库, 5, 150)
    assert 今日统计.读取今日(库).胜 == 2 and 今日统计.读取今日夜世界(库).星数分布["5"] == 1


def test_价格记录坏了当没读到():
    def 档(存的):
        return 资源分配.读取预算档案(NS(数据库=NS(获取最新完整状态=lambda: NS(状态数据={资源分配.预算状态类型: 存的}))))
    好 = {"费用": {"甲": 5}, "研究优先队列": ["甲"], "英雄等级": {"乙": 3}}
    assert 档(copy.deepcopy(好)) == 好
    坏 = 档({"费用": {"甲": 5, "乙": "x"}, "研究优先队列": [{}], "英雄优先队列": None, "英雄等级": []})
    assert 坏 == {"费用": {"甲": 5}, "英雄等级": {}}
    资源分配.分配资源(坏, {"金币": 1}, {"金币": 9}, None)


def test_村庄数据里有读不懂的_当成没导出过(tmp_path):
    from pathlib import Path

    原 = json.loads((Path(__file__).parent / "fixtures/account/village.json").read_text(encoding="utf-8"))
    (tmp_path / "最新.json").write_text(json.dumps(原), encoding="utf-8")
    assert 账号档案.读取最新(tmp_path) is not None
    for 改 in ({"heroes": 7}, {"buildings": [{"data": {"x": 1}}]}, {"buildings": [5]}, {"timestamp": "x"}):
        (tmp_path / "最新.json").write_text(json.dumps({**原, **改}), encoding="utf-8")
        assert 账号档案.读取最新(tmp_path) is None
        with pytest.raises(账号档案.导出格式错误):
            账号档案.解析(json.dumps({**原, **改}))


@pytest.mark.parametrize("坏", 坏值们, ids=坏名)
def test_托管账本坏一项_别的照用(tmp_path, 坏):
    脑 = 托管决策脑
    脑.记录事项执行("treasury", "完成", 根目录=tmp_path), 脑.记录事项执行("events_page", "完成", 根目录=tmp_path)
    脑.记录进行中项目(世界="主世界", 类别="建筑", 名称="加农炮", 剩余秒=9000, 根目录=tmp_path)
    档 = 脑.读取档案(tmp_path)
    档["事项账本"]["treasury"].update({"下次计划时间戳": 坏, "上次执行时间戳": 坏})
    档["进行中项目"].update({"坏1": 坏, "坏2": {"类别": 坏, "预计完成时间戳": time.time() + 99}})
    脑.保存档案(档, tmp_path)
    决 = 脑.生成本轮托管决策(根目录=tmp_path)
    assert 决 and list(脑.读取档案(tmp_path)["事项账本"]) == ["treasury", "events_page"]
    assert 脑.多记了几个(0, 根目录=tmp_path) == 1
    托管巡检日志.记录资源不足("建筑", "加农炮", 当前资源={"金币": 5}, 根目录=tmp_path)
    账 = 托管巡检日志.读取账本(tmp_path)
    账["资源不足记录"].update({"x": 坏, "y": {"当时资源": {"金币": 坏}}})
    账["实验室追踪"].update({"状态": "研究中", "预计完成时间戳": 坏})
    托管巡检日志.保存账本(账, tmp_path)
    托管巡检日志.检查资源不足是否可复查({"金币": 10 ** 8}, 根目录=tmp_path)
    托管巡检日志.检查实验室是否临近完工(根目录=tmp_path)


@pytest.mark.parametrize("坏", 坏值们, ids=坏名)
def test_账号索引坏一项_两个号都还在(tmp_path, 坏):
    隔 = 多账号隔离
    隔.保存索引({"版本": 1, "当前槽键": "甲", "槽位表": {
        "甲": {"显示名": "甲", "标签": "#AAA", "到达时间": 坏, "更新时间": 坏, "大本营": 坏, "规范名们": 坏},
        "乙": {"显示名": "乙", "标签": "#BBB", "大本营": 16, "让开到": 坏}},
        "时段": [[0.0, "甲"], [坏, "乙"], 坏], "切换名单": {"账号": 坏}}, tmp_path)
    assert {项["槽键"] for 项 in 隔.列出全部账号槽(tmp_path)} == {"甲", "乙"}
    assert 隔.归属(tmp_path)(5.0) == "甲" and 隔.当前账号信息(tmp_path)["标签"] == "#AAA"
    隔.没进去过的(tmp_path), 隔.补到达时间(基础根=tmp_path)
    assert 隔.当前账号信息(tmp_path)["到达时间"] > 0


def test_日志归档里有坏行_照样能归档():
    现在 = time.time()
    日 = time.strftime("%Y-%m-%d", time.localtime(现在))
    出 = 日志统计归档.合并归档({日: [[现在 - 5, "好"], ["x", "坏"], [None, "坏"]]}, [(现在, "新")], 现在)
    assert [文 for _, 文 in 出[日]] == ["好", "新"]


# ---- 电脑时间快了又调回来 ----
def test_时间往回调_冷却不再等():
    现在 = 1_000_000.0
    记 = {"下次检查时间": 现在 + 9 * 时, "写入时间": 现在 + 8 * 时}
    assert 日常公共.冷却剩余秒(记, 现在) == 0.0
    assert 日常公共.冷却剩余秒({"下次检查时间": 现在 + 60, "写入时间": 现在 - 5}, 现在) == 60.0
    assert 日常公共.冷却剩余秒({"下次检查时间": 现在 + 60}, 现在) == 60.0      # 老记录没写时间，照旧


def test_时间往回调_重开也刷新得了冷却(库):
    日常公共.写入任务记录(库, "treasury", {"下次检查时间": time.time() + 9 * 时})
    全 = 库.获取最新完整状态().状态数据[日常公共.记录状态类型]
    assert "treasury" not in 日常公共.刷新会话冷却(库, 刚做过的不刷新秒=2 * 时)      # 刚做过，不用重做
    全["treasury"]["写入时间"] = time.time() + 8 * 时
    库.更新状态(日常公共.记录状态类型, 全)
    assert "treasury" in 日常公共.刷新会话冷却(库, 刚做过的不刷新秒=2 * 时)


def test_时间往回调_账本竞赛夜世界换号都不傻等(tmp_path, monkeypatch):
    现在 = 2_000_000.0
    账 = {"事项账本": {"treasury": {"上次执行时间戳": 现在 + 8 * 时, "下次计划时间戳": 现在 + 9 * 时}}}
    assert 托管决策脑.评估事项间隔(账, "treasury", 现在=现在)["应执行"]
    账["事项账本"]["treasury"]["上次执行时间戳"] = 现在 - 5
    assert not 托管决策脑.评估事项间隔(账, "treasury", 现在=现在)["应执行"]

    竞 = object.__new__(部落竞赛任务)
    assert 竞._已到检查时机({"时间": 现在 + 8 * 时, "下次检查时间": 现在 + 9 * 时}, 现在)
    assert not 竞._已到检查时机({"时间": 现在 - 5, "下次检查时间": 现在 + 60}, 现在)

    assert "还没看过" in 托管决策脑.夜世界该去看的理由({"更新时间": 现在 + 8 * 时}, {}, 现在=现在)
    assert not 托管决策脑.夜世界该去看的理由({"更新时间": 现在 - 60}, {}, 现在=现在)

    隔 = 多账号隔离
    真 = time.time()
    隔.保存索引({"当前槽键": "甲", "槽位表": {"甲": {"到达时间": 真 + 8 * 时}, "乙": {"让开到": 真 + 10 * 时},
                                         "丙": {"让开到": 真 + 1 * 时}}}, tmp_path)
    隔.补到达时间(基础根=tmp_path)
    assert abs(隔.当前账号信息(tmp_path)["到达时间"] - 真) < 60
    到 = {项["槽键"]: 项["让开到"] for 项 in 隔.列出全部账号槽(tmp_path)}
    assert 到["乙"] == 0.0 and 到["丙"] > 真

    def 换(歇到):
        槽们 = [{"槽键": "甲", "当前": True, "到达时间": 现在 - 9 * 时}, {"槽键": "乙", "当前": False}]
        return 轮流换号.该换到(槽们, NS(轮流托管多个账号=True), {}, 歇到=歇到, 现在=现在)
    assert 换(现在 + 9 * 时) and 换(现在 + 600) is None


# ---- 合盖睡醒 ----
@pytest.mark.parametrize("隔多久, 宽限", [(1.0, False), (12.0, False), (1800.0, True), (-3600.0, True)])
def test_睡醒了先等等_平时不放宽(monkeypatch, 隔多久, 宽限):
    import 主入口

    中心 = 主入口.机器人监控中心.__new__(主入口.机器人监控中心)
    钟, 人 = [5000.0], NS(续期心跳=Mock(return_value=1.0))
    monkeypatch.setattr(主入口.time, "time", lambda: 钟[0])
    中心._睡醒了就等等(人)
    钟[0] += 隔多久
    中心._睡醒了就等等(人)
    assert 人.续期心跳.called is 宽限
    中心._睡醒了就等等(None)      # 还没建机器人也不报错


def test_睡醒后不判无心跳_真卡死照样判(monkeypatch):
    import threading

    import 主入口
    from 线程 import 自动化机器人 as 机

    钟 = [10_000.0]
    monkeypatch.setattr(机.time, "time", lambda: 钟[0])
    人 = 机.自动化机器人.__new__(机.自动化机器人)
    人.停止事件, 人.继续事件, 人._最近心跳续期 = threading.Event(), threading.Event(), None
    人.继续事件.set()
    人.数据库 = NS(读取最后日志=lambda: NS(记录时间=10_000.0, 下次超时=10_060.0, 日志内容="打鱼"))
    人._还在动 = lambda: False
    中心 = 主入口.机器人监控中心.__new__(主入口.机器人监控中心)
    中心._睡醒了就等等(人)
    钟[0] += 1800
    中心._睡醒了就等等(人)
    assert 人.检查超时()[0] is False
    for _ in range(200):
        钟[0] += 1
        中心._睡醒了就等等(人)
    assert 人.检查超时()[0] is True      # 三分钟还没动静就是真的卡死


# ---- 磁盘满、断线 ----
def test_内置AI开起来了却记不下进程号_不丢下它(monkeypatch, tmp_path):
    class 假进程:
        pid = 4242

        def poll(self):
            return None
    记 = Mock()
    记.write_text.side_effect = OSError(28, "No space left on device")
    for 名, 值 in {"装好了": lambda: True, "_清上次剩下的": lambda: None, "_记录": lambda: 记, "目录": lambda: tmp_path,
                 "推理程序": lambda: tmp_path / "x", "_通了": lambda *a: True, "_进程": None, "_地址": ""}.items():
        monkeypatch.setattr(内置AI, 名, 值)
    monkeypatch.setattr(内置AI.subprocess, "Popen", lambda *a, **k: 假进程())
    assert 内置AI.确保启动(5) is not None and 内置AI._进程 is not None and 内置AI._进程.pid == 4242


def test_点账号卡片时断线_当成可能点到了(monkeypatch):
    关 = []
    for 名, 值 in {"_打开设置": lambda 上: {"标签": "#AAA"}, "核对": lambda *a: {}, "挑卡片": lambda *a: {"y": 300},
                 "_打开名单": lambda 上: [{"名": "乙"}], "_关闭": lambda 上: 关.append(1)}.items():
        monkeypatch.setattr(切换账号, 名, 值)
    monkeypatch.setattr(多账号隔离, "记切换名单", lambda *a: None)
    上 = NS(点击已确认安全按钮=Mock(side_effect=RuntimeError("device offline")), 脚本延时=lambda *_: None)
    assert 切换账号.点到(上, {"标签": "#BBB"}) == "点了"      # 重新进村核对 UID，不接着用旧号的账本
    assert not 关, "可能正在换号载入，别再乱点"


def test_坏值里真有算不了的():
    assert any(isinstance(值, float) and math.isnan(值) for 值 in 坏值们)
