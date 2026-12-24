"""rc383：agy 审出来、逐条对过代码的几处：换号以后的旧记录、没做成不歇着、弹出要宝石的窗当成升成了。"""
import threading
import time
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from test_daily_capital_raid import 构造
from test_rc241_lab_research_menu import _任务 as 研究任务, _不闲上下文, _框
from test_rc306_medal_potion import _项
from test_rc352_switch_advisor import _卡

from 任务流程.主世界打鱼 import 排位状态 as 排
from 任务流程.建筑升级 import 顺手看工人
from 任务流程.建筑升级.升级安全识别 import 确认后没成
from 任务流程.建筑升级.更新工人状态 import 更新工人状态任务
from 任务流程.日常 import 日常公共
from 任务流程.日常.保持不闲 import 保持不闲任务
from 数据库.任务数据库 import 任务数据库
from 模块 import 多账号隔离 as 隔, 大脑, 托管决策脑 as 脑, 托管巡检日志, 换号参谋 as 参, 灵活参谋, 英雄保留
from 线程.自动化机器人 import 自动化机器人, 换号后重新开始

时, 天 = 3600.0, 86400.0


@pytest.fixture
def 库(tmp_path, monkeypatch):
    monkeypatch.setenv("COCAUTO_DATA_ROOT", str(tmp_path))
    隔.重置内存状态()
    大脑.重置()
    脑.重置支线熔断状态()
    yield 任务数据库(str(tmp_path / "库.db"))
    隔.重置内存状态()
    大脑.重置()
    脑.重置支线熔断状态()


# ------------------------------------------------------------ 排位：上一周的记录过期了
@pytest.mark.parametrize("记录, 看", [
    ({"状态": "已打完", "截止": 天, "时间": -2 * 天}, False),            # 这一周还没过
    ({"状态": "已打完", "截止": -60, "时间": -2 * 天}, True),            # 过了，新的一周可能开了
    ({"状态": "未开放", "截止": -60, "时间": -2 * 天}, True),
    ({"状态": "已打完", "截止": -60, "时间": -600}, False),              # 刚去看过还是老样子，歇半小时
    ({"状态": "已打完", "截止": -60, "时间": -2 * 天, "去重看": -600}, False),
    ({"状态": "已打完", "截止": 0, "时间": -时}, False),                  # 没读到截止：半天看一次
    ({"状态": "已打完", "截止": 0, "时间": -13 * 时}, True),
    ({"状态": "可进攻", "场次": 12, "总场次": 12, "截止": -60, "时间": -天}, True),
    ({"状态": "可进攻", "场次": 12, "总场次": 12, "截止": 天, "时间": -天}, False),
])
def test_排位过了那一周就去重看(库, 记录, 看):
    此刻 = time.time()
    日常公共.写入任务记录(库, 排.任务键, {
        键: 此刻 + 值 if 键 in ("时间", "去重看") or 键 == "截止" and 值 else 值 for 键, 值 in 记录.items()})
    可, 因 = 排.托管有待打排位(库, NS(是否自动报名排位赛=True, 是否自动打排位赛=True))
    assert 可 is 看 and ("去看一眼" in 因) is 看
    if 看:
        排.记去重看(库)
        assert 排.托管有待打排位(库, NS(是否自动报名排位赛=True, 是否自动打排位赛=True))[0] is False


# ------------------------------------------------------------ 换号参谋：离开时在忙、没读到倒计时
@pytest.mark.parametrize("空闲, 研, 没看, 空", [
    (0, None, 时, False), (1, None, 时, True), (None, None, 时, True),
    (0, 9 * 时, 时, False),
    (0, None, 5 * 时, True),                             # 很久没看，该回去看一眼
])
def test_别的号实验室空不空(空闲, 研, 没看, 空):
    现在 = time.time()
    from dataclasses import replace
    卡 = replace(_卡(19, False, (0, 6), 现在, 建完=(9 * 时,), 研=研, 没看=没看), 实验室空闲=空闲)
    assert 参.局势(卡, 现在)["研究空"] is 空
    assert 参.局势(replace(卡, 研究做完了=not 研), 现在)["研究空"] is (研 is None)      # 离开以后到点了：真的空了


def test_离开以后研究到点_卡上看得出来(库, tmp_path, monkeypatch):
    from 应用 import 多账号概览, 总览数据
    from 应用.总览数据 import 升级项

    现在 = time.time()
    项 = 升级项("飞龙", "主世界", "实验室", 现在 - 60, 现在 - 9 * 时)
    monkeypatch.setattr(总览数据, "正在升级", lambda _账, _档, 时刻, _读: [项] if 项.完成时间 > 时刻 else [])
    槽 = {"槽键": "副", "显示名": "x", "标签": "", "大本营": 16, "当前": False, "角色": "", "轮流": True, "更新时间": 现在 - 时, "让开到": 0.0}
    状态 = {"工人状态": {"空闲工人": 0, "工人总数": 5, "实验室空闲": 0, "更新时间": 现在 - 时}}
    卡 = 多账号概览._一个(槽, 状态, "大号", 现在)
    assert 卡.研究做完了 and 参.局势(卡, 现在)["研究空"]
    assert not 多账号概览._一个({**槽, "更新时间": 现在 - 30}, 状态, "大号", 现在).研究做完了


# ------------------------------------------------------------ 分账号
def test_熔断只管自己那个号(库, monkeypatch):
    号 = ["主"]
    monkeypatch.setattr(隔, "当前激活槽键", lambda *_a: 号[0])
    脑.记录支线故障与熔断("night_resource", "进不去", 连续阈值=1, 现在=1000.0)
    assert 脑.任务是否熔断中("night_resource", 现在=1010.0)[0]
    号[0] = "副"
    assert not 脑.任务是否熔断中("night_resource", 现在=1010.0)[0]
    assert 脑.闲着就提前再试(现在=2500.0) == []               # 不替别的号放出来
    脑.重置支线故障("night_resource")
    号[0] = "主"
    assert 脑.闲着就提前再试(现在=2500.0) == ["night_resource"]


def test_参谋答得晚_换了号就不用在新号上(库, monkeypatch):
    号, 做了 = ["主"], []
    monkeypatch.setattr(隔, "当前激活槽键", lambda *_a: 号[0])
    monkeypatch.setattr(灵活参谋, "执行决定", lambda _c, _记, 答, _现: 做了.append(答["键"]) or "做了")
    ctx = NS(数据库=库, 设置=库.获取设置())
    灵活参谋._回答.clear()
    灵活参谋._回答 += [(f"{库.文件路径}|主", {"键": "甲"}, time.time()), (f"{库.文件路径}|主", {"键": "旧"}, time.time() - 2 * 时)]
    号[0] = "副"
    灵活参谋.每轮(ctx)
    assert 做了 == [] and len(灵活参谋._回答) == 1            # 太旧的丢掉，还新的等它回来
    号[0] = "主"
    灵活参谋.每轮(ctx)
    assert 做了 == ["甲"] and not 灵活参谋._回答


def _机(库):
    人 = 自动化机器人.__new__(自动化机器人)
    人.数据库, 人.停止事件, 人.继续事件 = 库, threading.Event(), threading.Event()
    return 人


def test_换号后不拿旧的到点记录自己换自己(库, monkeypatch):
    人 = _机(库)
    人._收尾上次看 = (time.monotonic(), ({"槽键": "主"}, "部落战还有 20 分钟"))
    人._建任务上下文 = lambda *_a, **_k: NS()
    人._检查会话输入 = lambda: None
    monkeypatch.setattr("线程.自动化机器人.生命周期.丢弃旧帧", lambda *_a: None)
    人._换上新账号的上下文(NS(), 换号后重新开始({"槽键": "主"}, {}))
    assert 人._收尾上次看 is None


@pytest.mark.parametrize("轮流, 有建议, 归它管", [(True, True, True), (True, False, False), (False, False, True)])
def test_大脑没给换号建议_就让换号参谋来(库, monkeypatch, 轮流, 有建议, 归它管):
    人 = _机(库)
    设置 = 库.获取设置()
    设置.是否开启账号托管 = True
    库.保存设置(设置)
    人._接下来 = lambda *_a: []
    人._值得排 = lambda *_a: False
    此刻 = time.time()
    monkeypatch.setattr(大脑, "开着", lambda _设: True)
    monkeypatch.setattr(大脑, "收集", lambda *_a, **_k: {"时间": 此刻, "事": []})
    monkeypatch.setattr(大脑, "该想了", lambda *_a: False)
    monkeypatch.setattr(大脑, "取安排", lambda *_a: {"时间": 此刻})
    monkeypatch.setattr(隔, "读取索引", lambda *_a: {"换号建议": {"从": "default", "时间": 此刻} if 有建议 else None})
    assert 人._叫大脑想(NS(), 人.设置, "default", 轮流, 此刻) is 归它管


def test_换号前就在想的_想好了也不要(库, monkeypatch):
    放行, 写了 = threading.Event(), []
    monkeypatch.setattr(大脑, "想", lambda *_a: 放行.wait(5) and {"时间": time.time(), "换号建议": {"换": True}})
    monkeypatch.setattr(隔, "记换号建议", 写了.append)
    assert 大脑.后台想(None, {"时间": time.time()}, "default")
    大脑.忘掉()
    放行.set()
    大脑._线.join(5)
    assert 大脑.取安排("default") is None and not 写了 and not 大脑.在想()


def test_换号后大脑重新想():
    大脑._想好["default"], 大脑._没成["default"] = {"时间": time.time()}, time.time()
    大脑.忘掉()
    assert 大脑.取安排("default") is None and not 大脑._没成


# ------------------------------------------------------------ 都城没做成要歇着
def test_突袭没做成又回不了家_歇半小时():
    务, ctx, _ = 构造(剩余=2)
    务._流程 = lambda: False
    务._自己回家 = lambda: False
    assert 务.执行() is False and ctx.页面恢复失败
    差 = 务.读取记录()["下次检查时间"] - time.time()
    assert 1700 < 差 <= 1800
    ctx.页面恢复失败 = False
    务._流程 = Mock(side_effect=AssertionError("歇着的时候不该再进去"))
    assert 务.执行() is True


def test_突袭被停下_不算没做成():
    务, _, _ = 构造(剩余=2)
    务._流程 = lambda: False
    务.已停止 = lambda: True
    务._自己回家 = Mock(side_effect=AssertionError("停了就不再动"))
    assert 务.执行() is True and not 务.读取记录().get("下次检查时间")


# ------------------------------------------------------------ 实验室忙闲
@pytest.mark.parametrize("字, 期望", [("0/61/2", (0, 2)), ("0/60/2", (0, 2)), ("0/62/2", (2, 2)), ("0/61/1", (1, 1))])
def test_哥布林研究员在时_一半空着就是实验室在忙(字, 期望):
    assert 更新工人状态任务.解析实验室计数([_项(字)]) == 期望


def test_这一下没读到实验室_不把旧的当成刚看到(tmp_path):
    库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    此刻 = time.time()
    库.更新状态("工人状态", {"空闲工人": 0, "工人总数": 5, "实验室空闲": 1, "实验室总数": 1, "更新时间": 此刻 - 900})
    ctx = NS(数据库=库, 设置=库.获取设置(), _托管巡检根目录=tmp_path, 置脚本状态=Mock())
    任务 = 保持不闲任务(ctx)
    托管巡检日志.记录实验室研究中(剩余秒=72000, 根目录=tmp_path)
    顺手看工人._写(ctx, {"空闲工人": 0, "工人总数": 5}, 此刻)
    存 = 库.获取最新完整状态().状态数据["工人状态"]
    assert 存["实验室空闲"] == 1 and 存["实验室时间"] == 此刻 - 900 and 存["更新时间"] == 此刻
    assert 任务._实验室提前空了() is False
    顺手看工人._写(ctx, {"空闲工人": 0, "工人总数": 5, "实验室空闲": 1, "实验室总数": 1}, 此刻 + 1)
    assert 任务._实验室提前空了() is True


@pytest.mark.parametrize("计数, 忙", [((1, 2), True), (None, True), ((1, 1), False), ((2, 2), False)])
def test_顶上写着正在研究_就不再点(计数, 忙):
    任务 = 研究任务(实验室状态=计数)
    状态 = 任务.研究(["隐形法术"])[0]
    assert (状态 == "忙碌") is 忙 and 任务._公共_点击建造菜单安全点.called is not 忙
    assert 任务.看到空着 is not 忙


@pytest.mark.parametrize("空着, 还说在研究", [(True, False), (False, True)])
def test_买不起也把旧的研究中去掉(tmp_path, 空着, 还说在研究):
    ctx = _不闲上下文(tmp_path)
    任务 = 保持不闲任务(ctx)
    任务._托管自救启用 = lambda: True
    假 = Mock()
    假.return_value.研究.return_value = ("资源不足", "飞龙", "圣水不够")
    假.return_value.看到空着 = 空着
    任务.建造菜单研究类 = 假
    托管巡检日志.记录实验室研究中(剩余秒=72000, 根目录=tmp_path)
    任务.执行研究段()
    assert (托管巡检日志.读取账本(tmp_path)["实验室追踪"]["状态"] == "研究中") is 还说在研究


# ------------------------------------------------------------ 点了确认、弹出要宝石的窗
@pytest.mark.parametrize("字, 没成", [
    ("缺少资源！", True), ("購買缺少的資源？", True), ("所有建筑工人都在忙！", True), ("資源不足", True),
    ("立即完成", False), ("建议升级", False), ("建筑大师基地", False), ("加速", False), ("圣水收集器", False),
])
def test_弹出来的是不是没升成(字, 没成):
    assert bool(确认后没成([_框(400, 200, 字)])) is 没成
    assert 确认后没成(None) == ""


# ------------------------------------------------------------ 刚派的建筑不算读过菜单
@pytest.mark.parametrize("刚派, 还在升", [(True, True), (False, False)])
def test_刚派了别的建筑_英雄不会被当成升完(刚派, 还在升):
    现在 = time.time()
    档 = NS(时间=现在 - 9 * 时, 某类=lambda 类: [NS(名称="弓箭女皇", 完成时间=0)] if 类 == "英雄" else [])
    账本 = {"进行中项目": {"a": {"世界": "主世界", "类别": "建筑", "名称": "兵营", "记录时间戳": 现在 - 60,
                          "预计完成时间戳": 现在 + 时, **({"刚派": True} if 刚派 else {})}}}
    _, 升 = 英雄保留.英雄出战情况(档, 账本, 提交记录={"弓箭女皇": {"时间": 现在 - 时}}, 现在=现在)
    assert ("弓箭女皇" in 升) is 还在升


def test_派出去时记着是刚派的_翻菜单读到就去掉(tmp_path):
    记 = lambda **k: 脑.记录进行中项目(世界="主世界", 类别="建筑", 名称="兵营", 剩余秒=时, 根目录=tmp_path, **k)
    assert 记(新派=True)["刚派"] is True
    assert "刚派" not in 记()


# ------------------------------------------------------------ 黑油攒够了就再点开王
@pytest.mark.parametrize("黑油涨, 留", [(0, ["防空火箭"]), (60_000, ["弓箭女皇", "防空火箭"])])
def test_黑油涨了_王再点开看(tmp_path, 黑油涨, 留):
    ctx = _不闲上下文(tmp_path)
    有 = {"金币": 100_000, "圣水": 100_000, "黑油": 20_000}
    for 名 in ("弓箭女皇", "大守护者"):
        托管巡检日志.记录资源不足("建筑", 名, 当前资源=有, 根目录=tmp_path)
    ctx.数据库.更新状态("家乡资源", {**有, "黑油": 有["黑油"] + 黑油涨, "识别成功": True,
                              "储罐参考上限": {"金币": 22_500_000, "圣水": 22_500_000}})
    assert 保持不闲任务(ctx)._去掉刚确认买不起的(["弓箭女皇", "大守护者", "防空火箭"]) == 留      # 大守护者花圣水，不看黑油


def test_关着的任务不会让它每15秒空转():
    """源码层面守着：判断「还有仗打」要看开关。"""
    from pathlib import Path

    文 = (Path(__file__).parents[1] / "线程" / "自动化机器人.py").read_text(encoding="utf-8")
    段 = 文[文.index("仍有活跃打鱼 = any("):][:700]
    assert "任务开关已打开(设置, 键)" in 段


def test_繁体的确定也认得():
    from 任务流程.升级城墙 import 城墙升级任务

    任务 = 城墙升级任务.__new__(城墙升级任务)
    任务.解析OCR坐标 = lambda 框: (460, 380, 520, 400)
    assert 任务.定位整行城墙确认按钮([[None, "確定", 0.9]]) == (490, 390)
    assert 任务.定位整行城墙确认按钮([[None, "取消", 0.9]]) is None


def test_原地切号_上一个号的价格和刚提交过都清掉():
    from 模块.切号刷新 import 刷新下游模块缓存
    from 模块.升级验收 import 暂缓, 登记
    from 模块.资源分配 import 读取预算档案

    ctx = NS(升级预算档案={"费用": {"飞龙": 5_000_000}}, _上次查研究段=time.time(), _最近存在合法消耗=True, _排位没就绪到=9e9,
             数据库=NS(获取最新完整状态=lambda: NS(状态数据={})))
    登记(ctx, "研究", "飞龙")
    assert 暂缓(ctx, "研究", "飞龙")
    刷新下游模块缓存(上下文=ctx, 基础根="别动真目录")
    assert not 暂缓(ctx, "研究", "飞龙") and 读取预算档案(ctx) == {} and ctx._最近存在合法消耗 is False
    assert float(ctx._上次查研究段 or 0) == 0 == float(ctx._排位没就绪到 or 0)


# ------------------------------------------------------------ 满仓了，走到开打前才看出来：就地接着打
@pytest.mark.parametrize("改, 练", [
    ({}, True),
    ({"还能做": "event"}, False),             # 别的还有得做，先让它
    ({"调度": False}, False),                 # 不是托管排进来的
    ({"覆盖": "只为竞赛"}, False),             # 已经有别的理由接着打
    ({"学": {"需要学习": False}}, False),
    ({"学": {"需要学习": True, "任务键": "night_resource"}}, False),
    ({"歇着": True}, False),
    ({"试打": False}, False),
])
def test_满仓了别的没得做_就地接着练(库, monkeypatch, 改, 练):
    from 模块.学习 import 配兵探索

    人 = _机(库)
    设置 = 库.获取设置()
    设置.自动试打法, 设置.是否自适应调整配兵, 设置.资源打满后动作 = 改.get("试打", True), True, "继续下一项"
    设置.是否部落竞赛接任务 = True
    库.保存设置(设置)
    monkeypatch.setattr(配兵探索, "检查待学习探索",
                        lambda _库: 改.get("学", {"需要学习": True, "任务键": "main_resource", "摘要": "飞龙多 6/15 场"}))
    人._满仓动作覆盖 = 改.get("覆盖")
    人._白跑歇着 = lambda *_a: 改.get("歇着", False)
    人._这个号要收尾 = lambda: False
    人._现在有得做 = lambda 键, *_a: 键 == 改.get("还能做")
    日志 = []
    ctx = NS(_当前处于托管全包调度=改.get("调度", True), 置脚本状态=日志.append)
    assert 人._满仓就地练(ctx) is 练
    if 改.get("覆盖") is None:
        assert 人._满仓继续打鱼(ctx, "主世界") is 练 and 人._满仓继续下一项() is not 练
        assert ("飞龙多 6/15 场" in " ".join(日志)) is 练
    if 练:                                   # 每一场重新看：别的有得做了就停
        人._现在有得做 = lambda 键, *_a: 键 == "event"
        assert not 人._满仓继续打鱼(ctx, "主世界") and 人._满仓继续下一项()


def test_满仓冷却时排位该重看_只去看一眼_不跟着打一批普通战():
    """源码层面守着：重看走 ``_执行排位赛计划``，看完重新判断有没有得打。"""
    from pathlib import Path

    文 = (Path(__file__).parents[1] / "线程" / "自动化机器人.py").read_text(encoding="utf-8")
    段 = 文[文.index("排位说明 == 排位状态.重看话"):][:700]
    assert 段.index("self._执行排位赛计划(上下文, 检测登录)") < 段.index("有待打排位, 排位说明 = 排位状态.托管有待打排位")


@pytest.mark.parametrize("字, 因", [("所有建筑工人都在忙！", "工人都在忙"), ("缺少资源！", "资源不足")])
def test_工人都在忙不记成资源不足(字, 因):
    from 任务流程.建筑升级 import 升级普通建筑 as 普

    任务 = 普.升级普通建筑任务.__new__(普.升级普通建筑任务)
    任务.要升级的建筑 = "兵营"
    任务.上下文 = NS(置脚本状态=Mock(), 点击已确认安全按钮=Mock(return_value=True), 脚本延时=Mock())
    次 = []

    def 看():
        次.append(1)
        任务._整屏字 = [_框(400, 200, 字)]
        return (True, (400, 500), "费用=1") if len(次) == 1 else (False, None, "")

    任务._识别直接升级确认弹窗, 任务._安全关闭当前建筑面板 = 看, Mock()
    assert 任务._尝试提交直接确认弹窗() is False and 任务.跳过原因 == 因
