"""rc360：换号参谋只拿真有得选的去问内置 AI；没得做的先拿掉，只剩一条路就不叫醒它。"""
import time
from types import SimpleNamespace

import pytest

from 应用.多账号概览 import 账号卡
from 应用.总览数据 import 升级项, 资源格
from 数据库.任务数据库 import 玩家设置
from 模块 import 换号参谋 as 参, 灵活参谋
from 线程.自动化机器人 import 自动化机器人

时 = 3600.0


def _卡们(主仓, 副仓, 在主号=True, 主闲=0, 副闲=0):
    现在 = time.time()
    忙 = [升级项("飞龙", "主世界", "实验室", 现在 + 9 * 时, 现在)]
    仓 = lambda 有: [资源格("主世界", 名, 有, 100) for 名 in ("金币", "圣水")]
    主 = 账号卡("主", "名甲", "", 19, 在主号, "大号", True, 现在, 0.0, (主闲, 6), 0, 仓(主仓), 忙, True)
    副 = 账号卡("副", "名乙", "", 16, not 在主号, "大号", True, 现在 - 时 / 2, 0.0, (副闲, 5), 0, 仓(副仓), 忙)
    return [主, 副] if 在主号 else [副, 主]


def _问(monkeypatch, 答):
    问过 = []
    monkeypatch.setattr(灵活参谋, "_问模型", lambda 设, 系统词, 题, 格式: 问过.append((题, 格式)) or (答, "小模型"))
    return 问过


def test_只有一条路_要换号_不问(monkeypatch):
    问过 = _问(monkeypatch, {"去哪": "甲", "先做": "打资源"})
    建 = 参.想(玩家设置(), _卡们(95, 20, 副闲=2), 时)               # 主号没活，副号有工人闲着：一定去副号
    assert 建["换"] and 建["来源"] == "规则" and not 问过
    assert not 参.想(玩家设置(), _卡们(95, 20), 时)["换"]            # 主号满着，也不为了攒钱去副号（rc381）


def test_留定了_先做什么照托管排好的_不问(monkeypatch):
    """12/23 真模型考过：夜世界空着、排位没打完它都答「打资源」，比托管自己排的差。"""
    问过 = _问(monkeypatch, {"去哪": "甲", "先做": "打资源"})
    建 = 参.想(玩家设置(), _卡们(50, 50), 时, 能先做=["打资源", "竞赛任务"])
    assert not 建["换"] and 建["先做"] == "" and 建["来源"] == "主号优先"
    建 = 参.想(玩家设置(), _卡们(50, 50), 时, 能先做=["打资源", "夜世界"])
    assert 建["先做"] == "夜世界" and not 问过                     # 夜世界什么都没在升：先去派活


def test_不能去的号不列给它挑():
    势们 = [参.局势(卡, time.time()) for 卡 in _卡们(50, 50)]
    assert "乙（换过去）" not in 参.出题(势们, 时, 能去={0})[1] and "乙（换过去）" in 参.出题(势们, 时)[1]
    assert 参.回答格式(2, 能去={0})["properties"]["去哪"]["enum"] == ["甲"]


def test_真有得选才两边都给它挑(monkeypatch):
    问过 = _问(monkeypatch, {"去哪": "甲", "先做": "打资源"})
    建 = 参.想(玩家设置(), _卡们(50, 50, 在主号=False, 副闲=2), 时)       # 人在副号，还有工人没派
    assert 问过[0][1]["properties"]["去哪"]["enum"] == ["甲", "乙"] and not 建["换"] and 建["来源"] == "AI"


# ------------------------------------------------------------ 没得做的先拿掉
@pytest.fixture
def 人(monkeypatch):
    from 任务流程.主世界打鱼 import 排位状态
    from 任务流程.日常 import 主世界星级奖励
    from 任务流程.活动 import 活动日历

    态 = {"排位": False, "星": {}, "竞赛": "已结束"}
    monkeypatch.setattr(排位状态, "托管有待打排位", lambda *_: (态["排位"], ""))
    monkeypatch.setattr(主世界星级奖励, "读取记录", lambda *_: 态["星"])
    monkeypatch.setattr(活动日历, "当前活动状态", lambda *_: SimpleNamespace(状态=态["竞赛"]))
    机 = SimpleNamespace(数据库=None)
    机.有 = lambda 键, 状态=None: 自动化机器人._现在有得做(机, 键, 状态 or {}, 玩家设置())
    机.态 = 态
    return 机


def test_夜世界满着又没空大师_不去(人):
    满 = {"金币": 650, "圣水": 650, "储罐参考上限": {"金币": 650, "圣水": 650}}
    空 = {**满, "金币": 10, "圣水": 10}
    assert not 人.有("night_resource", {"夜世界资源": 满, "夜世界工人状态": {"空闲": 0}})
    assert 人.有("night_resource", {"夜世界资源": 满, "夜世界工人状态": {"空闲": 1}})       # 有大师闲着，去派活
    assert 人.有("night_resource", {"夜世界资源": 空, "夜世界工人状态": {"空闲": 0}})       # 还装得下，去打
    assert 人.有("night_resource")                                                    # 没读到就留着


def test_排位星星竞赛_没得做就不列(人):
    assert not 人.有("ranked_battle") and not 人.有("event") and 人.有("main_star_bonus") and 人.有("main_resource")
    人.态.update(排位=True, 竞赛="进行中", 星={"冷却截止": time.time() + 时})
    assert 人.有("ranked_battle") and 人.有("event") and not 人.有("main_star_bonus")
    人.态["星"] = {"宝箱": 1}
    assert not 人.有("main_star_bonus")


@pytest.mark.parametrize("结果,多久前,有事", [("已接任务", 600, True), ("已有任务", 2600, True), ("已有任务", 4 * 时, False), ("已满分", 600, False)])
def test_竞赛任务做到一半_也算手上有事(结果, 多久前, 有事):
    from 模块 import 轮流换号

    现在 = time.time()
    态 = {"部落竞赛检查记录": {"结果": 结果, "当前任务时间": 现在 - 多久前, "当前任务进度": [268, 300]}}
    assert bool(轮流换号.手上有事(态, 现在)) is 有事
