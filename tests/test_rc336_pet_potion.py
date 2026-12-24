"""rc336：战宠药水自动用（12/22 12:31 实机背包、使用窗、确认窗）。"""
import time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 任务流程.基础任务框架 import 任务上下文
from 任务流程.战宠升级 import 建造菜单战宠 as 宠
from 任务流程.日常 import 日常公共, 面板工具
from 任务流程.日常 import 魔法物品 as 药
from 任务流程.日常.战斗糕点 import _读文字
from 数据库.任务数据库 import 任务数据库
from 模块 import 托管决策脑, 账号档案, 账号模式

夹具 = Path(__file__).parent / "fixtures"


def _图(路径):
    return cv2.imdecode(np.fromfile(str(夹具 / 路径), np.uint8), cv2.IMREAD_COLOR)


图 = {名: _图(f"rc336/{名}.png") for 名 in ("背包", "战宠药水窗", "战宠确认窗")}


@pytest.fixture(scope="module")
def 字():
    ctx = 任务上下文.__new__(任务上下文)
    return {名: _读文字(ctx, 画, 药.全屏) for 名, 画 in 图.items()}


def test_背包里认得战宠药水_灰的和别的药水不算():
    x, y = 药.找药水(图["背包"], "战宠药水")
    assert abs(x - 501) <= 4 and abs(y - 216) <= 6
    assert 药.找药水(图["背包"], "研究药水") is None and 药.找药水(图["背包"], "建筑工人药水") is None
    灰 = cv2.cvtColor(cv2.cvtColor(图["背包"], cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
    assert 药.找药水(灰, "战宠药水") is None
    assert 药.找药水(_图("rc292/背包.png"), "战宠药水") is None      # 那里只有很像的时光钟楼药水（0.949）
    只剩钟楼 = 图["背包"].copy()
    只剩钟楼[180:260, 460:540] = 只剩钟楼[320:400, 460:540]
    assert 药.找药水(只剩钟楼, "战宠药水") is None


def test_使用窗和确认窗都对才点(字):
    x, y = 药.使用按钮(字["战宠药水窗"], "战宠药水")
    assert x > 480 and 470 <= y <= 515                     # 左边是红色「出售」
    assert 药.使用按钮(字["战宠药水窗"], "研究药水") is None
    assert 药.确认窗可点(图["战宠确认窗"], 字["战宠确认窗"], "战宠药水")
    assert not 药.确认窗可点(图["战宠确认窗"], 字["战宠确认窗"], "研究药水")


def test_战宠还剩一天左右才用():
    忙 = {"空闲工人": 0, "工人总数": 5, "更新时间": time.time()}
    assert 药.该用的药水(None, None, 战宠剩秒=24 * 3600) == ["战宠药水"]
    assert 药.该用的药水(None, None, 战宠剩秒=22 * 3600) == []
    assert 药.该用的药水(忙, None, 战宠剩秒=30 * 3600) == ["建筑工人药水", "战宠药水"]


@pytest.fixture
def 库(tmp_path, monkeypatch):
    monkeypatch.setattr(账号档案, "读取最新", lambda *a, **k: None)
    monkeypatch.setattr(托管决策脑, "读取档案", lambda 根=None: None)
    return 任务数据库(str(tmp_path / "t.db"))


def test_剩多久_先看送去时记的_没有才看账号档案(库, monkeypatch):
    现在 = time.time()
    assert 药.战宠还剩秒(库) == 0
    项 = [NS(类别="战宠", 完成时间=现在 + 30 * 3600), NS(类别="英雄", 完成时间=现在 + 90 * 3600)]
    monkeypatch.setattr(账号档案, "读取最新", lambda *a, **k: NS(升级中=lambda 时: 项))
    assert 药.战宠还剩秒(库, 现在) == pytest.approx(30 * 3600)
    日常公共.写入任务记录(库, "pet_upgrade", {"完成时间戳": 现在 + 5 * 3600})
    assert 药.战宠还剩秒(库, 现在) == pytest.approx(5 * 3600)      # 用过药水的新时间，不被旧档案盖掉


def _上下文(库):
    return NS(数据库=库, 账号模式=账号模式.新手号, 置脚本状态=Mock(), op=NS(_原始截图缓存=None))


@pytest.mark.parametrize("秒,马上用", [(24 * 3600, True), (12 * 3600, False)])
def test_送战宠去升级就记完工时间_还剩一天就马上看药水(库, monkeypatch, 秒, 马上用):
    库.更新状态("家乡资源", {"金币": 1, "圣水": 1, "黑油": 244_378, "识别成功": True})
    日常公共.写入任务记录(库, 药.任务键, {"下次检查时间": time.time() + 9999})
    monkeypatch.setattr(宠, "建造菜单战宠任务",
                        lambda c: NS(升一只=lambda 黑油: ("已提交", {"名": "闪枭", "价": 15000, "秒": 秒})))
    assert 宠.自动升战宠(_上下文(库)) is True
    assert 药.战宠还剩秒(库) == pytest.approx(秒, abs=5)
    assert (日常公共.冷却剩余秒(日常公共.读取任务记录(库, 药.任务键)) == 0) is 马上用


@pytest.mark.parametrize("剩时,再看时", [(23.5, 1), (40, 17)])
def test_用掉一瓶就提早派下一只(库, monkeypatch, 剩时, 再看时):
    日常公共.写入任务记录(库, "pet_upgrade", {
        "上次": "已送", "下次检查时间": time.time() + 剩时 * 3600, "完成时间戳": time.time() + 剩时 * 3600})
    monkeypatch.setattr(药, "_是主世界主页", lambda c, i: True)
    monkeypatch.setattr(药, "_截图", lambda c: 图["背包"])
    monkeypatch.setattr(面板工具, "关到主页", lambda c, **k: True)
    monkeypatch.setattr(药, "_点", lambda *a, **k: True)
    用了 = []
    monkeypatch.setattr(药, "_用一瓶", lambda c, 名: 用了.append(名) or "用了")
    assert 药.用加速药水(_上下文(库)) is True and 用了 == ["战宠药水"]
    assert 日常公共.冷却剩余秒(日常公共.读取任务记录(库, "pet_upgrade")) == pytest.approx(再看时 * 3600 + 60, abs=5)
    assert 药.战宠还剩秒(库) < 药.研究至少还剩秒                    # 同一只不会接着再用第二瓶
