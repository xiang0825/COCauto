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


def _窗字(名, 级, *多, 字="确认"):
    标题 = f"将{名}升至{级}级？" if 字 == "确认" else f"{级}级{名}"
    return [(标题, (398, 43)), (字, (625, 504)), ("1120", (618, 532)), *多]


class 假窗:
    """按 12/18 17:48 实机连拍：确认 → 动画「已升至N级！」→ 资料页（按钮「升级」）→ 下一级确认页。"""

    def __init__(self, 名="暗黑魔球", 级=2, 点了没用=False, 升完关窗=False):
        self.名, self.级, self.页 = 名, 级, "确认"
        self.点了没用, self.升完关窗 = 点了没用, 升完关窗
        self.点过, self.日志 = [], []

    def 读(self, *_):
        if self.页 == "关了":
            return [("主页", (1, 1))]
        if self.页 == "确认":
            return _窗字(self.名, self.级)
        多 = [(f"{self.名}已升至{self.级}级！", (395, 420))] if self.页 == "动画" else []
        return _窗字(self.名, self.级, *多, 字="升级")

    def 置脚本状态(self, 文):
        self.日志.append(文)

    def 脚本延时(self, 毫秒):
        if self.页 == "动画" and 毫秒 == 900:
            self.页 = "资料"

    def 点击已确认安全按钮(self, x, y, **k):
        self.点过.append(self.页)
        if self.页 == "确认" and not self.点了没用:
            self.页 = "关了" if self.升完关窗 else "动画"
        elif self.页 == "资料":
            self.页, self.级 = "确认", self.级 + 1
        return True

    点击 = 点击已确认安全按钮


黑图 = np.zeros((600, 800, 3), np.uint8)


def _接上(monkeypatch, ctx):
    monkeypatch.setattr(装, "_截图", lambda c: 黑图)
    monkeypatch.setattr(装, "_读文字", lambda c, i, 区: c.读())


def test_一次打开连着升_等级真的变了才算(monkeypatch):
    窗 = 假窗()
    _接上(monkeypatch, 窗)
    assert 装._在窗里连升(窗, 黑图, 窗.读(), "暗黑魔球", 队列) == (装.一窗最多连升, "")
    assert 窗.级 == 6 and 窗.点过.count("确认") == 5 and "动画" not in 窗.点过     # 动画没完不乱点

    窗 = 假窗(点了没用=True)               # 点了等级不变：只点一次就停，不算升成
    _接上(monkeypatch, 窗)
    升了, 原因 = 装._在窗里连升(窗, 黑图, 窗.读(), "暗黑魔球", 队列)
    assert 升了 == 0 and 原因 == 装.没看到新等级 and 窗.点过 == ["确认"]

    窗 = 假窗(升完关窗=True)
    _接上(monkeypatch, 窗)
    assert 装._在窗里连升(窗, 黑图, 窗.读(), "暗黑魔球", 队列) == (0, 装.没看到新等级)      # 窗自己关了不算成功，等档案复核


def test_升到一半矿石不够_升了的照算(monkeypatch):
    窗 = 假窗()
    红 = 黑图.copy()
    红[526:538, 605:635] = (90, 90, 250)          # 费用在「升级」两个字下面，红字
    monkeypatch.setattr(装, "_截图", lambda c: 红 if c.页 == "资料" else 黑图)
    monkeypatch.setattr(装, "_读文字", lambda c, i, 区: c.读())
    升了, 原因 = 装._在窗里连升(窗, 黑图, 窗.读(), "暗黑魔球", 队列)
    assert 升了 == 1 and "矿石不足" in 原因


def test_实机升完的画面_动画和资料页():
    读到 = {}
    for 名 in ("升级动画_暗黑魔球3级", "升级后资料页_暗黑魔球3级"):
        图 = cv2.imread(os.path.join(目录, "..", "rc288", 名 + ".png"))
        ctx = 任务上下文.__new__(任务上下文)
        ctx.op = NS(获取屏幕图像cv=lambda *a, **k: 图, _原始截图缓存=None)
        字 = _读文字(ctx, 图, 装.窗口区域)
        assert 装._窗口目标(字, 队列) == ("暗黑魔球", 3, False)
        读到[名] = (any("已升至" in 文 for 文, _ in 字), 装.查找安全装备升级按钮(图, 字, "暗黑魔球")[0])
    assert 读到["升级动画_暗黑魔球3级"][0] and not 读到["升级后资料页_暗黑魔球3级"][0]
    assert 读到["升级后资料页_暗黑魔球3级"][1] == (625, 504)


def test_实机升级窗_能升的给按钮_锁住的说清原因():
    ctx, 图 = _画面("升级窗_地震金靴7级")
    字 = _读文字(ctx, 图, 装.窗口区域)
    assert 装._窗口目标(字, 队列) == ("地震金靴", 7, True)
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
    ctx = 假窗()
    ctx.页, ctx.数据库 = "关了", object()
    _接上(monkeypatch, ctx)
    assert 装.升级英雄装备(ctx) is True
    assert "治疗胡须" in ctx._最近日常说明 and "暗黑魔球" in ctx._最近日常说明
    assert 5.9 * 3600 < 主流程["下次检查时间"] - time.time() <= 6 * 3600
    assert 主流程["上次升级装备"] is None


def test_入口没找到_照旧算失败(monkeypatch, 主流程):
    monkeypatch.setattr(装, "_通过建造菜单进入铁匠铺", lambda *a: False)
    ctx = 假窗()
    ctx.页, ctx.数据库 = "关了", object()
    _接上(monkeypatch, ctx)
    assert 装.升级英雄装备(ctx) is False
    assert "未定位到" in ctx.日志[-1]


def test_点开才发现升不了_换下一件(monkeypatch, 主流程):
    进过 = []

    def 进(ctx, 队, 排除, 情况):
        进过.append(set(排除))
        return True

    monkeypatch.setattr(装, "_通过建造菜单进入铁匠铺", 进)
    ctx = 假窗()
    ctx.数据库 = None
    monkeypatch.setattr(装, "_截图", lambda c: 黑图)
    monkeypatch.setattr(装, "_读文字", lambda c, i, 区: (
        _窗字("治疗胡须", 16, ("需要7级铁匠铺。", (421, 453))) if len(进过) == 1 else c.读()))
    assert 装.升级英雄装备(ctx) is True
    assert 进过 == [set(), {"治疗胡须"}] and ctx.点过.count("确认") == 装.一窗最多连升
    assert f"暗黑魔球 升了 {装.一窗最多连升} 级" in ctx.日志[-1]
