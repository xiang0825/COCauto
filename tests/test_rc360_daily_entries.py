"""rc360：副号的日常一直没做成——收起箭头位置不固定、查完宝库镜头停在近处、「1/3」读成「v/3」。"""
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from 任务流程.日常 import 奖章换药水 as 换, 每日领取 as 日, 面板工具
from 任务流程.日常.铸币坊 import 图标条展开, 收起箭头

夹具 = Path(__file__).resolve().parent / "fixtures"


def _图(名):
    图 = cv2.imdecode(np.fromfile(str(next(夹具.rglob(名))), np.uint8), 1)
    return 图 if 图.shape[:2] == (600, 800) else cv2.resize(图, (800, 600))


@pytest.mark.parametrize("名,位置", [("主页_图标条展开.png", 339), ("wall_zoomed_trader.png", 388)])
def test_图标条长短不同_都点在箭头上(名, 位置):
    图 = _图(名)
    点 = 收起箭头(图)
    assert 图标条展开(图) and 点 and abs(点[0] - 位置) <= 2 and 点[1] == 558


def test_没有箭头就不点():
    assert 收起箭头(_图("主页_图标条收起.png")) is None and 收起箭头(None) is None


@pytest.mark.parametrize("读成,还能换", [("1/3", 1), ("1v3", 1), ("v/3", 1), ("v3", 1), ("3/3", 3), ("0/3", 0)])
def test_还能换几瓶_1读成v也认得(读成, 还能换):
    货 = 换.找货([("研究药水", (463, 314)), (读成, (463, 345))], "研究药水")
    assert 货 == ((463, 399), 还能换)


@pytest.mark.parametrize("读成", ["wi", "vi", "3", "v/5"])
def test_别的限额照旧不认(读成):
    assert 换.找货([("研究药水", (463, 314)), (读成, (463, 345))], "研究药水") is None


def test_镜头近着找不到_先拉到最远再找_不拖地图(monkeypatch):
    态 = {"远": False, "拉": 0}

    def 拉(次数=5):
        态["远"], 态["拉"] = True, 态["拉"] + 1
        return True
    ctx = SimpleNamespace(游戏内拉远视距=拉)
    monkeypatch.setattr(面板工具, "截图", lambda c: None)
    monkeypatch.setattr(面板工具, "是主世界主页", lambda c, i: True)
    monkeypatch.setattr(面板工具, "找入口", lambda i, 名: (377, 523) if 态["远"] else None)
    monkeypatch.setattr(面板工具, "_拖地图", lambda *a: pytest.fail("不该拖"))
    assert 日._拖着找入口(ctx, "铸币坊", ()) == (377, 523) and 态["拉"] == 1
    assert 日._拖着找入口(ctx, "铸币坊", ()) == (377, 523) and 态["拉"] == 1        # 看得见就不拉


def test_铸造活动结束以后不再每两小时记一次失败(monkeypatch):
    记 = []
    monkeypatch.setattr(日, "铸造活动进行中", lambda *_: False)
    monkeypatch.setattr(日, "_记", lambda c, 键, 秒: 记.append((键, 秒)))
    monkeypatch.setattr(日, "_打开", lambda *a: pytest.fail("活动没开，不该去找推车"))
    ctx = SimpleNamespace()
    assert 日.铸造活动(ctx) is True and 记 == [("craft_event", 12 * 3600)] and "没有这个活动" in ctx._最近日常说明


def test_城堡标题压在城墙上读不出来_看见宝库按钮也算选中(monkeypatch):
    """12/23 05:57 主号实机读到的字：标题没有，按钮都在。以前当没点中，又点一下把选中取消了。"""
    读到 = [("31500000", (241, 438)), ("信息", (168, 500)), ("升级", (246, 501)), ("请求", (322, 497)), ("宝库", (557, 500))]
    monkeypatch.setattr(日, "_截图", lambda c: None)
    monkeypatch.setattr(日, "_读文字", lambda c, 图, 区: 读到)
    assert 日._选中栏(None, "部落城堡") == 读到
    读到 = 读到[:-1]                                   # 别的建筑没有「宝库」按钮
    assert 日._选中栏(None, "部落城堡") is None
    读到 = [("宝库", (400, 350))]                      # 不在按钮那一排
    assert 日._选中栏(None, "部落城堡") is None


def test_帮手都在冷却时到点就回来():
    from types import SimpleNamespace as NS

    from 任务流程.日常 import 帮手指派
    from 模块 import 账号模式

    现在 = 1_760_000_000.0
    档 = NS(帮手冷却={"实验助手": 现在 + 2 * 3600, "建筑工人学徒": 现在 + 1800, "炼金术士": 现在 + 60})
    # 炼金术士没人用，不看它；大号不派学徒，只看实验助手
    assert 帮手指派.没帮手时等多久(档, 模式=账号模式.新手号, 现在=现在) == 1800 + 120
    assert 帮手指派.没帮手时等多久(档, 模式=账号模式.大号, 现在=现在) == 2 * 3600 + 120
    # 还早、已经好了（没研究所以没派）、没档案：照旧 3 小时
    远 = NS(帮手冷却={"实验助手": 现在 + 20 * 3600, "建筑工人学徒": 现在 - 5})
    assert 帮手指派.没帮手时等多久(远, 模式=账号模式.新手号, 现在=现在) == 3 * 3600
    assert 帮手指派.没帮手时等多久(None, 现在=现在) == 3 * 3600
