"""rc352：几个号轮流跑时，参谋看两边的情况决定换不换、先做什么；点了换号马上回去换。"""
import json
import threading
import time
from types import SimpleNamespace as NS

import pytest

from 应用.多账号概览 import 账号卡
from 应用.总览数据 import 升级项, 资源格
from 数据库.任务数据库 import 任务数据库, 玩家设置
from 模块 import 多账号隔离 as 隔, 换号参谋 as 参, 账号模式, 轮流换号

时 = 3600.0
甲标, 乙标 = "#2PP0LQ9YR", "#8UV2CJ0GQ"


@pytest.fixture
def 库(tmp_path, monkeypatch):
    monkeypatch.setenv("COCAUTO_DATA_ROOT", str(tmp_path))
    隔.重置内存状态()
    隔.清断线()
    yield 任务数据库(str(tmp_path / "库.db"))
    隔.重置内存状态()
    隔.清断线()


def _卡(本, 当前, 工人, 现在, *, 建完=(), 研=None, 金=0.5, 没看=0.0, 键=None, 夜=0):
    升 = [升级项(f"塔{序}", "主世界", "建筑", 现在 + 秒, 现在 - 1) for 序, 秒 in enumerate(建完)]
    升 += [升级项("飞龙", "主世界", "实验室", 现在 + 研, 现在 - 1)] if 研 else []
    升 += [升级项("加农炮", "夜世界", "建筑", 现在 + 时, 现在 - 1)] * 夜
    return 账号卡(键 if 键 is not None else f"槽{本}", f"名{本}", "", 本, 当前, "大号", True, 现在 - 没看, 0.0, 工人,
               (0 if 研 else 1) if 当前 else None, [资源格("主世界", 名, int(金 * 100), 100) for 名 in ("金币", "圣水")], 升)


def test_局势_算清楚有没有活可派():
    现在 = time.time()
    势 = 参.局势(_卡(16, True, (1, 5), 现在, 建完=(2 * 时, 5 * 时), 研=9 * 时), 现在, 留一个刷墙=True)
    assert 势["闲工人"] == 0 and 势["下个工人"] == 2 * 时 and not 势["研究空"]      # 留着刷墙的那个不算闲
    势 = 参.局势(_卡(19, False, (2, 6), 现在, 建完=(9 * 时,), 没看=3 * 时), 现在)
    assert 势["闲工人"] == 2 and 势["研究空"] and 势["多久没看"] == pytest.approx(3 * 时)
    assert 参.局势(账号卡("", "新", "", 9, False, "大号", True, 0.0, 0.0), 现在)["没看过"]


def _两边(甲闲=0, 乙闲=0, 甲研=9 * 时, 乙研=9 * 时, 甲金=0.4, 乙金=0.6, 没看=1.2 * 时):
    现在 = time.time()
    return [参.局势(卡, 现在) for 卡 in (
        _卡(16, True, (甲闲, 5), 现在, 建完=(3 * 时,), 研=甲研, 金=甲金),
        _卡(19, False, (乙闲, 6), 现在, 建完=(9 * 时,), 研=乙研, 金=乙金, 没看=没看))]


def test_规则挑_那边明显有事才换_差不多就留下():
    assert 参.规则挑(_两边(乙闲=2))["去"] == 1
    assert 参.规则挑(_两边())["去"] == 0
    assert 参.规则挑(_两边(甲闲=1, 乙闲=1))["去"] == 0
    assert 参.规则挑(_两边(甲金=1.0, 乙金=0.2, 没看=9 * 时))["去"] == 1


def test_AI答反了不听_叫法换成几本():
    好 = 参.解析({"去哪": "乙", "原因": "甲号没活，乙号有闲工人", "先做": "打资源"}, _两边(乙闲=2))
    assert 好 == {"去": 1, "原因": "16 本的号没活，19 本的号有闲工人", "先做": "打资源"}
    assert 参.解析({"去哪": "乙", "原因": "去看看"}, _两边()) is None            # 两边都没活干还要换
    assert 参.解析({"去哪": "甲", "原因": "留下"}, _两边(乙闲=3)) is None         # 那边三个工人闲着却说留下
    assert 参.解析({"去哪": "丙"}, _两边()) is None and 参.解析("乱答", _两边()) is None
    assert 参.解析({"去哪": "甲", "先做": "开宝箱"}, _两边())["先做"] == ""        # 不在选项里的不做


def test_题目不写名字和UID():
    现在 = time.time()
    卡们 = [_卡(16, True, (0, 5), 现在, 研=时), _卡(19, False, (1, 6), 现在, 没看=时)]
    文 = "".join(参.出题([参.局势(卡, 现在) for 卡 in 卡们], 时, "排位还没打完"))
    assert "名16" not in 文 and "槽19" not in 文 and "#" not in 文 and "排位还没打完" in 文
    assert "乙号（19 本，另一个号）：【有活没派】" in 文 and "甲号（16 本，现在就在这个号" in 文


def test_想_没开AI按规则_开了用AI的(monkeypatch):
    from 模块 import 灵活参谋

    现在 = time.time()
    卡们 = [_卡(16, True, (0, 5), 现在, 建完=(3 * 时,), 研=时), _卡(19, False, (2, 6), 现在, 研=时)]
    建 = 参.想(玩家设置(), 卡们, 时, 现在=现在)
    assert 建["换"] and 建["来源"] == "规则" and 建["槽键"] == "槽19" and 建["从"] == "槽16"
    monkeypatch.setattr(灵活参谋, "_问模型", lambda *_: ({"去哪": "乙", "原因": "乙号有闲工人", "先做": "夜世界"}, "小模型"))
    建 = 参.想(玩家设置(), 卡们, 时, 现在=现在)
    assert 建["来源"] == "AI" and 建["先做"] == "夜世界" and "19 本的号" in 建["原因"]
    assert "名19" not in 参.说法(建, 隔.称呼(建))
    json.dumps(建, ensure_ascii=False)


def test_建议多久作数_多久再想():
    建 = {"从": "甲", "时间": 1000.0}
    assert 参.有效建议(建, "甲", 1000 + 参.建议管多久 - 1) and not 参.有效建议(建, "甲", 1001 + 参.建议管多久)
    assert not 参.有效建议(建, "乙", 1001)
    assert not 参.该想了(建, "甲", True, 1500) and 参.该想了(建, "甲", True, 1700) and not 参.该想了(建, "甲", False, 1700)
    assert 参.该想了(建, "乙", True, 1001) and 参.该想了(None, "甲", False, 0)


def test_先做的排到最前_没开的不管():
    assert 参.排到前面(["event", "main_resource", "night_resource"], "夜世界") == ["night_resource", "event", "main_resource"]
    assert 参.排到前面(["event"], "夜世界") == ["event"] and 参.排到前面(["event"], "") == ["event"]


# ------------------------------------------------------------ 接进轮流换号
def _槽(键, 当前=False, 看=0.0, 到=0.0, **其他):
    return {"槽键": 键, "显示名": 键, "标签": "", "大本营": 0, "当前": 当前, "更新时间": 看, "到达时间": 到, "角色": "",
            "轮流": True, "让开到": 0.0, **其他}


def test_看情况时听参谋的_但守住边界():
    现在 = time.time()
    设 = 玩家设置(轮流托管多个账号=True)
    assert 设.换号时机 == "AI 看情况"
    换 = lambda 建, 到=现在 - 2 * 时, 乙=None, **他: 轮流换号.该换到([_槽("甲", True, 到=到), 乙 or _槽("乙")], 设, {}, 建议=建, 现在=现在, **他)
    好 = {"换": True, "槽键": "乙", "原因": "那边有闲工人", "先做": "夜世界", "来源": "AI"}
    目标, 因 = 换(好)
    assert 目标["槽键"] == "乙" and 目标["先做"] == "夜世界" and "AI" in 因
    assert 换(None) is None and 换({**好, "换": False}) is None
    assert 换(好, 到=现在 - 600) is None and 换(好, 有事="排位还没打完") is None       # 刚到、手上有事：不听
    assert 换({**好, "换": False}, 到=现在 - 5 * 时) is not None                    # 待太久：不管参谋怎么说都换
    assert 换(好, 乙=_槽("乙", 让开到=现在 + 时)) is None and 换(好, 乙=_槽("乙", 轮流=False)) is None
    没去过 = {"换": True, "槽键": "", "名": "新号", "大本营": 9, "来源": "规则"}
    assert 轮流换号.该换到([_槽("甲", True, 到=现在 - 2 * 时), {"槽键": "", "名": "新号", "当前": False}], 设, {},
                     建议=没去过, 现在=现在)[0]["名"] == "新号"


def _机器人(monkeypatch, 库):
    from 线程.自动化机器人 import 自动化机器人

    人 = object.__new__(自动化机器人)
    人.数据库, 人.停止事件, 人.继续事件 = 库, threading.Event(), threading.Event()
    人.继续事件.set()
    monkeypatch.setattr(自动化机器人, "_日常任务前确认主世界", lambda *_: True)
    monkeypatch.setattr(自动化机器人, "_换号前手上的事", lambda *_: "")
    return 人


def test_只登录过没进去过的号_开了轮流也会轮到(monkeypatch, 库):
    人 = _机器人(monkeypatch, 库)
    隔.按标签绑定(甲标, "AlphaKing", 数据库=库, 现在=time.time() - 9 * 时)
    隔.补到达时间(time.time() - 9 * 时)
    隔.记切换名单([{"名": "AlphaKing", "大本营": 16}, {"名": "BetaAlt", "大本营": 19}])
    assert 人._要换去() is None                                   # 没开轮流：不动
    设 = 库.获取设置()
    设.轮流托管多个账号 = True
    库.保存设置(设)
    assert 人._要换去()[0]["名"] == "BetaAlt"
    隔.按标签绑定(乙标, "BetaAlt", 数据库=库)
    assert 隔.当前账号信息()["大本营"] == 19                        # 几本从名单里带过来，日志才写得清


def test_参谋的话写进日志_留下时先做也照办(monkeypatch, 库):
    人 = _机器人(monkeypatch, 库)
    隔.按标签绑定(甲标, "AlphaKing", 数据库=库)
    想了 = []
    monkeypatch.setattr(参, "后台想", lambda *参数: 想了.append(参数))
    说, 上下文 = [], NS()
    上下文.置脚本状态 = lambda 文, *_: 说.append(文)
    人._听换号参谋(上下文, 隔.读取索引(), time.time())
    assert len(想了) == 1 and not 说
    隔.记换号建议({"从": "default", "时间": time.time(), "换": False, "槽键": "default", "名": "AlphaKing", "标签": 甲标,
              "大本营": 16, "原因": "这边还有事", "先做": "夜世界", "来源": "AI"})
    for _ in range(2):
        人._听换号参谋(上下文, 隔.读取索引(), time.time())
    assert len(说) == 1 and "留在这个号" in 说[0] and "AlphaKing" not in 说[0]     # 同一条只说一次，不写名字
    assert 上下文._参谋先做 == "夜世界" and len(想了) == 1


def test_换号途中先按大号权限_核对完才放开(monkeypatch, 库):
    from 任务流程.日常 import 切换账号
    from 核心.异常 import 换号后重新开始

    人 = _机器人(monkeypatch, 库)
    隔.按标签绑定(甲标, "AlphaKing", 数据库=库)
    隔.设置账号选项("default", 角色="新手号")
    设 = 库.获取设置()
    设.账号模式 = "新手号"
    库.保存设置(设)
    monkeypatch.setattr(type(人), "_建任务上下文", lambda self, 设, 说模式=True: NS(op=NS(), 设置=设, _锁定账号模式="新手号"))
    新 = 人._换上新账号的上下文(NS(), 换号后重新开始({"标签": 甲标}, {}))
    assert 新._锁定账号模式 == 账号模式.大号
    新.置脚本状态 = lambda *_: None
    新.数据库 = 库
    monkeypatch.setattr(切换账号, "读名片", lambda _: None)
    monkeypatch.setattr(隔, "检测并自动切换主页账号", lambda *_, **__: {})
    新._换号 = 换号后重新开始({"标签": 乙标}, {})
    人._换号后核对(新)
    assert 新._锁定账号模式 == 账号模式.大号                      # UID 没读到又不是目标：继续按大号
    monkeypatch.setattr(切换账号, "读名片", lambda _: {"名": "AlphaKing", "标签": 甲标})
    新._换号 = 换号后重新开始({"标签": 甲标}, {})
    人._换号后核对(新)
    assert 新._锁定账号模式 == 账号模式.新手号


def test_界面写参谋的建议():
    from 界面.账号卡片 import 建议话

    现在 = time.time()
    卡们 = [_卡(16, True, (0, 5), 现在, 键="甲"), _卡(19, False, (1, 6), 现在, 键="乙")]
    建 = {"从": "甲", "时间": 现在 - 120, "换": True, "名": "名19", "大本营": 19, "原因": "有 1 个工人闲着", "先做": "打资源", "来源": "AI"}
    assert 建议话(建, 卡们, 现在).startswith("🤖 AI 建议：换到 19 本的「名19」，先打资源")
    assert "留在这个号" in 建议话({**建, "换": False, "来源": "规则"}, 卡们, 现在)
    assert not 建议话({**建, "从": "乙"}, 卡们, 现在) and not 建议话({**建, "时间": 现在 - 8000}, 卡们, 现在)
