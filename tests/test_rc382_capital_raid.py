"""rc382：12/25 突袭周末前修的几处：抖几个像素不算变、战区被抢先就换一个、打完一定回得来、捐了就记上。"""
from types import SimpleNamespace as NS
from unittest.mock import Mock

import numpy as np
import pytest
from test_daily_capital_raid import 参数, 构造, 点

from 任务流程.日常 import 日常公共, 都城捐金币 as 捐, 都城突袭 as 突


@pytest.mark.parametrize("甲, 乙, 对", [
    (("进攻", (680.0, 560.25)), ("进攻", (683.5, 557.0)), True),
    (("进攻", (680, 560)), ("进攻", (700, 560)), False),
    (("法师山谷", 20, (360, 260)), ("法师山谷", 35, (360, 260)), False),      # 进度变了＝有人在打
    (("进攻", (680, 560)), None, False),
    ((None,), ((1, 2),), False),
])
def test_同一处(甲, 乙, 对):
    assert 突._同一处(甲, 乙) is 对


def test_入口字框抖几个像素_照样进得去():
    务, ctx, 游戏 = 构造(剩余=1)
    原, 次 = 务.OCR, []

    def 抖(图, 区):
        出 = 原(图, 区)
        if 出 and tuple(区) == tuple(务.参数["突袭入口区域"]):
            次.append(1)
            return [(文, (心[0] + len(次) % 3, 心[1])) for 文, 心 in 出]
        return 出

    务.OCR, ctx.点击.side_effect = 抖, lambda x, y, **k: 游戏.点击(700 if 695 < x < 705 else x, y, **k)
    assert 务.执行() and 务.本轮出击 == 1


def test_战区被队友抢先_重选几次_不是当成次数用完():
    务, _, _ = 构造(剩余=3)
    果 = iter(["重选", "重选", "完成", "无次数"])
    次 = []
    务._出击一次 = lambda: 次.append(1) or next(果)
    assert 务.执行() and len(次) == 4
    务, _, _ = 构造(剩余=3)
    务._出击一次 = lambda: 次.append(1) or "重选"
    次.clear()
    assert 务.执行() and len(次) == 1 + 突.都城突袭任务.最多重选      # 一直被抢也不会没完没了


def test_下兵和结算回营_核对过就不再下下走通用护栏():
    务, ctx, 游戏 = 构造(剩余=1)
    过 = []
    ctx.点击已确认安全按钮 = lambda x, y, **k: 过.append((游戏.页面, (x, y))) or 游戏.点击(x, y)
    assert 务.执行() and 务.本轮出击 == 1
    # 两格各选一次、各下两个，一共六下：头一下走通用的看整屏，隔几秒才再走一次
    assert ("结算", (400, 520)) in 过 and [页 for 页, _ in 过].count("战斗") == 5
    assert (400, 520) not in 点(ctx)


def test_下兵时整屏护栏没过_这一点不点_下一点还是先看整屏(monkeypatch):
    务, _, 游戏 = 构造(剩余=1)
    游戏.页面, 钟, 走, 准 = "战斗", [100.0], [], [False]
    monkeypatch.setattr(突, "time", NS(monotonic=lambda: 钟[0]))
    务._战斗页在 = lambda 图: True
    务.点击前护栏 = lambda *a: True
    务.点击 = lambda x, y, 说, 等待毫秒=0, 已确认=False: 走.append(已确认) or 已确认 or 准[0]
    下 = lambda: 务._战斗中安全点击((50, 300), 8, 8, "下兵", 100)      # noqa: E731
    assert [下(), 下()] == ["跳过", "跳过"] and 走 == [False, False]
    准[0] = True
    assert [下(), 下()] == ["已点", "已点"] and 走[2:] == [False, True]
    钟[0] += 务.整屏复核秒
    assert 下() == "已点" and 走[-1] is False


def test_结算页停稳那一下按钮没了_重新看_不拿旧位置点():
    务, ctx, _ = 构造(剩余=1, 游戏参数=参数(新版突袭地图=True, 战果区域=[0, 0, 10, 10], 战斗最长秒=30))
    钮, 点了 = iter([("回营", (400, 520))]), []
    务.区域有关键词 = lambda 图, 区, 词: next(钮, None)
    务._战斗页在, 看 = (lambda 图: False), iter([False, True])
    务._突袭页在 = lambda 图: next(看, True)
    务.点击前护栏 = lambda *a: True
    务.点击 = lambda *a, **k: 点了.append(a) or True
    assert 务._等待结算并回营() and not 点了


def test_刚才没选成的战区先换别的_都不行才回头():
    务, _, 游戏 = 构造(游戏参数=参数(新版突袭地图=True, 战区列表=[{"名称": "法师山谷"}, {"名称": "气球兵湖"}]))
    务.OCR = lambda 图, 区: [("法师山谷", (300, 260)), ("80%", (300, 240)), ("气球兵湖", (500, 260)), ("20%", (500, 240))] if tuple(区)[:2] == (100, 152) else []
    assert 务._候选战区(游戏.图)[0] == "法师山谷"
    务._先不选.add("法师山谷")
    assert 务._候选战区(游戏.图)[0] == "气球兵湖"


def test_等结算时断线_不白等四分钟():
    务, ctx, _ = 构造(剩余=1, 会结算=False, 游戏参数=参数(战斗最长秒=240))
    钟 = [0.0]
    务._战斗页在 = lambda 图: False
    ctx.识别点击画面 = lambda 强制=False: NS(页面="断线弹窗")
    ctx.脚本延时 = lambda *_: 钟.__setitem__(0, 钟[0] + 5)
    突.time, 原 = NS(monotonic=lambda: 钟[0], time=突.time.time, sleep=lambda 秒: None), 突.time
    try:
        assert not 务._等待结算并回营() and 钟[0] <= 15
    finally:
        突.time = 原


@pytest.mark.parametrize("到家", [True, False])
def test_没打完_先自己回主页_回得去就不停手(到家, monkeypatch):
    务, ctx, _ = 构造(剩余=1)
    monkeypatch.setattr(突, "都城回家", lambda 上: 到家)
    def 流程():
        务.已进入都城 = True
        return False
    务._流程 = 流程
    assert 务.执行() is 到家 and ctx.页面恢复失败 is not 到家
    assert 日常公共.冷却剩余秒(务.读取记录()) > (1800 if 到家 else 0)      # rc383：回不了家也歇半小时，免得恢复一次又马上来


def test_还在打_绝不乱点回家(monkeypatch):
    务, ctx, 游戏 = 构造(剩余=1)
    monkeypatch.setattr(突, "都城回家", lambda 上: pytest.fail("不该点"))
    务.已进入都城, 游戏.页面 = True, "战斗"
    assert not 务._自己回家()


def test_退出突袭地图_等云层散():
    务, _, 游戏 = 构造()
    游戏.页面, 看 = "突袭", []
    务.安全关闭 = lambda *a, **k: 看.append("关") or True
    务.都城页在 = lambda 图: len(看) > 4 or (看.append("云") and False)
    assert 务._退出突袭页() and len(看) > 4


@pytest.mark.parametrize("经过", [
    ["城区", "云", "云", "都城", "云", "主页"],
    ["云", "云", "都城", "云", "主页"],                      # 一上来就在云层里：等它散
    ["城区", "城区", "都城", "云", "云", "主页"],            # 第一下没点着，第三下点完也要等云层
])
def test_回家_从城区出来先过都城再到主页(经过, monkeypatch):
    画 = iter(经过)
    现 = [next(画)]

    def 走(*_):
        现[0] = next(画, 现[0])

    monkeypatch.setattr(捐, "在都城", lambda 图: 现[0] in ("城区", "都城"))
    monkeypatch.setattr(捐, "读取参数", lambda: {})
    monkeypatch.setattr(捐.都城导航, "截图", lambda 自: np.zeros((2, 2, 3), np.uint8))
    monkeypatch.setattr(捐.都城导航, "OCR或空", lambda 自, 图, 区: [("回营", (50, 540))])
    monkeypatch.setattr(捐.都城导航, "点击前护栏", lambda 自, *a: True)
    monkeypatch.setattr(捐.都城导航, "已停止", lambda 自: False)
    monkeypatch.setattr(捐.都城导航, "点击", lambda 自, *a, **k: 走() or True)
    ctx = NS(脚本延时=走, 识别点击画面=lambda 强制: NS(页面="主世界主页" if 现[0] == "主页" else "未知"))
    assert 捐.都城回家(ctx) and 现[0] == "主页"


def test_本来就不在都城_不等也不点(monkeypatch):
    monkeypatch.setattr(捐, "在都城", lambda 图: False)
    monkeypatch.setattr(捐, "读取参数", lambda: {})
    monkeypatch.setattr(捐.都城导航, "截图", lambda 自: np.zeros((2, 2, 3), np.uint8))
    monkeypatch.setattr(捐.都城导航, "点击", lambda 自, *a, **k: pytest.fail("不该点"))
    等 = []
    ctx = NS(脚本延时=等.append, 识别点击画面=lambda 强制: NS(页面="夜世界主页"))
    assert not 捐.都城回家(ctx) and not 等


def test_捐了就记上_回家路上出岔子也不再飞一趟(monkeypatch):
    写 = []
    monkeypatch.setattr(捐.日常公共, "今日记录", lambda 库, 键: dict(写[-1]) if 写 else {})
    monkeypatch.setattr(捐.日常公共, "写入任务记录", lambda 库, 键, 值: 写.append(dict(值)))
    务 = 捐.都城捐金币任务.__new__(捐.都城捐金币任务)
    写.append({"待复核": False, "今日捐献次数": 1})
    务.上下文 = NS(设置=NS(都城捐献检查间隔分钟=360), 置脚本状态=lambda *a: None, 请求任务计划等待=Mock())
    务.数据库, 务.参数, 务.已捐献 = None, {}, True
    务.记录完成()
    assert 写[-1]["今日捐献次数"] == 1 and 写[-1]["下次检查时间"] > 0
