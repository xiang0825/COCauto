"""rc287：装备升级别再每次都点锁住的那件（12/18 13:11~17:13 连续 8 次白跑）。"""
import os
import time
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, Mock

import cv2
import numpy as np
import pytest

from 任务流程.基础任务框架 import 任务上下文
from 任务流程.建造菜单公共 import 建造菜单助手
from 任务流程.日常 import 装备升级 as 装
from 任务流程.日常.战斗糕点 import _读文字

目录 = os.path.join(os.path.dirname(__file__), "fixtures", "rc287")


def _画面(名):
    原 = cv2.imread(os.path.join(目录, 名 + ".png"))
    图 = cv2.resize(原, (800, 600))
    ctx = 任务上下文.__new__(任务上下文)
    ctx.op = NS(获取屏幕图像cv=lambda *a, **k: 图, _原始截图缓存=原)
    return ctx, 图


def _件(名, 主力=False):
    return {"名称": 名, "等级": 1, "上限": 18, "主力装备": 主力}


队列 = [_件("巨型手套", True), _件("治疗胡须", True), _件("暗黑魔球", True), _件("寻踪飞盾", True),
       _件("永恒书卷"), _件("狂暴宝石"), _件("巨型箭矢"), _件("地震金靴"), _件("护卫玩偶"), _件("皇家宝石")]


@pytest.fixture(scope="module")
def 抽屉():
    ctx, 图 = _画面("装备抽屉_前两件锁住")
    行 = []
    for 框, 文, *_ in 建造菜单助手(ctx)._公共_识别建造菜单(ctx):
        xs, ys = [p[0] for p in 框], [p[1] for p in 框]
        行.append((str(文).replace(" ", ""), round((min(xs) + max(xs)) / 2), round((min(ys) + max(ys)) / 2)))
    return 图, 行


def test_实机抽屉_跳过锁住的两件_便宜的先升(抽屉):
    图, 行 = 抽屉
    情况 = {}
    名, x, y = 装.挑抽屉条目(行, 队列, 图, (), 情况)
    assert 名 == "暗黑魔球" and 600 <= x <= 720 and 355 <= y <= 375
    assert set(情况["锁住"]) == {"治疗胡须", "永恒书卷"} and "缺矿" not in 情况
    assert 装.挑抽屉条目(行, 队列, 图, {"暗黑魔球"})[0] == "护卫玩偶"          # 也是 120，排在 1900 前面
    assert 装.挑抽屉条目(行, 队列, 图, {"暗黑魔球", "护卫玩偶"})[0] == "寻踪飞盾"   # 同价看推荐顺序


def test_费用红字的不点(抽屉):
    图, 行 = 抽屉
    红 = 图.copy()
    红[370:384, 765:778] = (90, 90, 250)
    情况 = {}
    assert 装.挑抽屉条目(行, 队列, 红, (), 情况)[0] == "护卫玩偶"
    assert set(情况["缺矿"]) == {"暗黑魔球"}


def test_实机红字价格认得出():
    _, 图 = _画面("抽屉_价格红字")
    assert [装._行费用发红(图, y) for y in (80, 287, 335, 381)] == [False] * 4      # 2500~23750，够
    assert [装._行费用发红(图, y) for y in (430, 477)] == [True, True]             # 525 万、500 万，不够


def test_没人在用又不是推荐的_不花矿石():
    行 = [("尖刺足球", 660, 200), ("120", 775, 212)]
    assert 装.挑抽屉条目(行, [_件("尖刺足球")]) is None
    assert 装.挑抽屉条目(行 + [("已装备", 656, 215)], [_件("尖刺足球")])[0] == "尖刺足球"
    assert 装.挑抽屉条目(行, [_件("尖刺足球", True)])[0] == "尖刺足球"


def test_名字带宝石的装备可以点_真宝石照拦(抽屉):
    图, 行 = 抽屉
    文字 = [(文, (x, y)) for 文, x, y in 行]
    _, x, y = 装.挑抽屉条目(行, [_件("狂暴宝石")], 图)
    assert 装.入口安全(图, 文字, (x, y))
    assert not 装.入口安全(图, 文字 + [("使用宝石", (x, y + 10))], (x, y))


def _上下文(帧们):
    """每点一次确认就换下一帧的假上下文。"""
    ctx = NS(点数=0, 日志=[], 帧们=帧们)
    ctx.置脚本状态 = ctx.日志.append
    ctx.脚本延时 = lambda *a: None

    def 点(*a, **k):
        ctx.点数 += 1
        return True

    ctx.点击已确认安全按钮 = ctx.点击 = 点
    return ctx


def _窗字(名, 级, *多):
    return [(f"将{名}升至{级}级？", (398, 43)), ("确认", (625, 504)), ("1120", (618, 532)), *多]


def _接上(monkeypatch, ctx, 图=None):
    图 = np.zeros((600, 800, 3), np.uint8) if 图 is None else 图
    monkeypatch.setattr(装, "_截图", lambda c: 图)
    monkeypatch.setattr(装, "_读文字", lambda c, i, 区: ctx.帧们[min(ctx.点数, len(ctx.帧们) - 1)])


def test_一次打开连着升_等级真的变了才算(monkeypatch):
    ctx = _上下文([_窗字("暗黑魔球", 级) for 级 in (2, 3, 4)] + [[("主页", (1, 1))]])
    _接上(monkeypatch, ctx)
    升了, 原因 = 装._在窗里连升(ctx, np.zeros((600, 800, 3), np.uint8), ctx.帧们[0], "暗黑魔球", 队列)
    assert (升了, 原因, ctx.点数) == (3, "", 3)

    ctx = _上下文([_窗字("暗黑魔球", 2)])           # 点了等级不变：只点一次就停，不算升成
    _接上(monkeypatch, ctx)
    升了, 原因 = 装._在窗里连升(ctx, np.zeros((600, 800, 3), np.uint8), ctx.帧们[0], "暗黑魔球", 队列)
    assert 升了 == 0 and "没变" in 原因 and ctx.点数 == 1

    ctx = _上下文([_窗字("暗黑魔球", 级) for 级 in range(2, 20)])
    _接上(monkeypatch, ctx)
    assert 装._在窗里连升(ctx, np.zeros((600, 800, 3), np.uint8), ctx.帧们[0], "暗黑魔球", 队列)[0] == 装.一窗最多连升


def test_实机升级窗_能升的给按钮_锁住的说清原因():
    ctx, 图 = _画面("升级窗_地震金靴7级")
    字 = _读文字(ctx, 图, 装.窗口区域)
    assert 装._窗口目标(字, 队列) == ("地震金靴", 7)
    按钮, _ = 装.查找安全装备升级按钮(图, 字, "地震金靴")
    assert 按钮 is not None and 580 <= 按钮[0] <= 670

    ctx, 图 = _画面("升级窗_治疗胡须等铁匠铺")
    字 = _读文字(ctx, 图, 装.窗口区域)
    ctx.点击已确认安全按钮 = Mock(side_effect=AssertionError("锁住的不能点"))
    assert 装._在窗里连升(ctx, 图, 字, "治疗胡须", 队列) == (0, "铁匠铺等级不够")


@pytest.fixture
def 主流程(monkeypatch):
    记录 = {}
    monkeypatch.setattr(装.账号档案, "读取最新", lambda: object())
    monkeypatch.setattr(装, "规划装备升级队列", lambda 档: 队列)
    monkeypatch.setattr(装, "_是主世界主页", lambda *a: True)
    monkeypatch.setattr(装, "关到主页", lambda *a, **k: True)
    monkeypatch.setattr(装.日常公共, "写入任务记录", lambda 库, 键, 值: 记录.update(值))
    return 记录


def test_都锁住或缺矿_不算失败_六小时后再看(monkeypatch, 主流程):
    def 进(ctx, 队, 排除, 情况):
        情况["锁住"] = {"治疗胡须": "x"}
        情况["缺矿"] = {"暗黑魔球": "x"}
        return False

    monkeypatch.setattr(装, "_通过建造菜单进入铁匠铺", 进)
    ctx = _上下文([[]])
    ctx.数据库 = object()
    _接上(monkeypatch, ctx)
    assert 装.升级英雄装备(ctx) is True
    assert "治疗胡须" in ctx._最近日常说明 and "暗黑魔球" in ctx._最近日常说明
    assert 5.9 * 3600 < 主流程["下次检查时间"] - time.time() <= 6 * 3600
    assert 主流程["上次升级装备"] is None


def test_入口没找到_照旧算失败(monkeypatch, 主流程):
    monkeypatch.setattr(装, "_通过建造菜单进入铁匠铺", lambda *a: False)
    ctx = _上下文([[]])
    ctx.数据库 = object()
    _接上(monkeypatch, ctx)
    assert 装.升级英雄装备(ctx) is False
    assert "未定位到" in ctx.日志[-1]


def test_点开才发现升不了_换下一件(monkeypatch, 主流程):
    进过 = []

    def 进(ctx, 队, 排除, 情况):
        进过.append(set(排除))
        return True

    monkeypatch.setattr(装, "_通过建造菜单进入铁匠铺", 进)
    ctx = _上下文([[]])
    ctx.数据库 = None
    图 = np.zeros((600, 800, 3), np.uint8)
    monkeypatch.setattr(装, "_截图", lambda c: 图)

    def 读(c, i, 区):
        if len(进过) == 1:
            return _窗字("治疗胡须", 16, ("需要7级铁匠铺。", (421, 453)))
        return _窗字("暗黑魔球", 2) if ctx.点数 == 0 else [("主页", (1, 1))]

    monkeypatch.setattr(装, "_读文字", 读)
    assert 装.升级英雄装备(ctx) is True
    assert 进过 == [set(), {"治疗胡须"}] and ctx.点数 == 1
    assert "暗黑魔球 升了 1 级" in ctx.日志[-1]
