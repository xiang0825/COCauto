"""每日领取：真实截图走完整路线；刷新宝石、付费令牌、交换、升级、探矿者都不许点。"""
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from 任务流程.日常 import 每日领取 as 领, 面板工具
from 模块.检测.OCR识别器 import 安全OCR引擎
from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 页面识别器

根 = Path(__file__).parents[1]
夹具 = 根 / "tests" / "fixtures" / "account"


def _图(名):
    return cv2.resize(cv2.imread(str(夹具 / f"{名}.jpg")), (800, 600), interpolation=cv2.INTER_AREA)


@pytest.fixture(scope="module")
def 引擎():
    return 安全OCR引擎(), 页面识别器(模板匹配引擎(图片库路径=str(根 / "img")))


def _场景(引擎, 转移, 画面=None, **设置):
    ocr, 识别器 = 引擎
    状态, 点击, 日志, 库 = {"页": "home_panned"}, [], [], {}
    画面 = 画面 or {}

    def 点(x, y, **_k):
        页 = 状态["页"]
        点击.append((页, x, y))
        新 = 转移(页, x, y)
        if 新 is None:
            raise AssertionError(f"点到了不该点的地方：{页} {x},{y}")
        状态["页"] = 新
        return True

    上下文 = SimpleNamespace(
        op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: 画面[状态["页"]] if 状态["页"] in 画面 else _图(状态["页"])),
        获取OCR引擎=lambda: ocr, _获取点击页面识别器=lambda: 识别器, 点击已确认安全按钮=点,
        脚本延时=lambda _毫秒: None, 置脚本状态=日志.append, 设置=SimpleNamespace(黑油储存上限=500_000, **设置),
        数据库=SimpleNamespace(
            获取最新完整状态=lambda: SimpleNamespace(状态数据=dict(库)), 更新状态=lambda 键, 值: 库.update({键: 值})),
    )
    return 上下文, 状态, 点击, 日志


在 = lambda x, y, 左, 上, 右, 下: 左 <= x <= 右 and 上 <= y <= 下
推车 = lambda x, y: 在(x, y, 275, 130, 312, 170)
帐篷 = lambda x, y: 在(x, y, 188, 210, 212, 242)
城堡 = lambda x, y: 在(x, y, 165, 338, 205, 385)


def test_入口在真实主页上都找得到_别的页面找不到():
    for 图 in (_图("home"), _图("home_panned")):
        for 名 in ("铸造推车", "部落城堡", "帮手小屋"):
            assert 领.找入口(图, 名), 名
    assert 领.找入口(_图("home_panned"), "商人帐篷")
    for 页 in ("settings", "craft_orders", "trader_sold_out", "alchemist", "request_dialog"):
        for 名 in 领.入口阈值:
            assert 领.找入口(_图(页), 名) is None, (页, 名)


@pytest.mark.parametrize("页,位置", [
    ("craft_orders", (763, 61)), ("craft_rewards", (763, 61)), ("trader_sold_out", (692, 64)),
    ("treasury", (625, 95)), ("alchemist", (707, 46)), ("settings", (699, 48)),
])
def test_找到右上角红叉(页, 位置):
    叉 = 领.找红叉(_图(页))
    assert 叉 and abs(叉[0] - 位置[0]) < 8 and abs(叉[1] - 位置[1]) < 8
    assert 领.找红叉(_图("home_panned")) is None


# ---------------------------------------------------------------- 铸造活动
def _读(引擎, 图):
    return 领._读文字(SimpleNamespace(获取OCR引擎=lambda: 引擎[0]), 图, 领.全屏)


def _材料够(图):
    """把不够的红色“60”改成白色。"""
    图 = 图.copy()
    块 = 图[218:236, 572:604]
    hsv = cv2.cvtColor(块, cv2.COLOR_BGR2HSV)
    块[(hsv[:, :, 1] > 60) & (hsv[:, :, 2] > 200) & ((hsv[:, :, 0] < 10) | (hsv[:, :, 0] > 170))] = (250, 250, 250)
    return 图


def test_只认材料够的免费订单(引擎):
    图 = _图("craft_orders")
    assert 领.可交订单(图, _读(引擎, 图)) == []      # 紫色材料 24/60，不够
    够 = _材料够(图)
    位置 = 领.可交订单(够, _读(引擎, 够))
    assert len(位置) == 1 and 在(*位置[0], 500, 260, 575, 285)      # 付费那张(720,427)不算
    assert 领.订单刷新秒(_读(引擎, 图)) == 19 * 3600 + 14 * 60


def test_读铸造积分(引擎):
    assert 领.铸造积分(_读(引擎, _图("craft_orders"))) == 2419
    assert 领.铸造积分([("1000/1000", (104, 527)), ("24/250", (538, 526))]) is None


def test_交完原地换新订单_看积分不误报(引擎, monkeypatch):
    """同一格马上出现新订单、按钮没变：积分涨了就算交成；积分没动就停下。"""
    monkeypatch.setattr(领, "铸造活动进行中", lambda: True)
    for 后分, 期望 in ((2925, "交了 4 个"), (2419, "没确认交付")):
        积分 = iter([2419, 后分] + [后分, 后分 + 500, 后分 + 500, 后分 + 900, 后分 + 900, 后分 + 1400])
        monkeypatch.setattr(领, "铸造积分", lambda _文: next(积分, 9999))
        上下文, 状态, _, 日志 = _场景(
            引擎, lambda 页, x, y: "craft_orders" if 页 == "craft_orders" and 在(x, y, 485, 255, 585, 290) else _铸造转移(页, x, y),
            _铸造画面(), 是否自动铸造活动=True)
        领.顺手做一遍(上下文)
        assert any(期望 in 文 for 文 in 日志), 日志


def _铸造转移(页, x, y):
    if 页 == "home_panned" and 推车(x, y):
        return "craft_orders"
    if 页 in ("craft_orders", "交完", "craft_rewards", "领一", "领二"):
        if 在(x, y, 745, 40, 785, 85):
            return "home_panned"
        if 在(x, y, 270, 60, 325, 85):
            return 页 if 页 in ("craft_orders", "交完") else None
        if 在(x, y, 475, 60, 530, 85):
            return "craft_rewards"
    if 页 == "craft_orders" and 在(x, y, 485, 255, 585, 290):
        return "交完"
    if 页 == "craft_rewards" and 在(x, y, 30, 440, 110, 478):
        return "领一"
    if 页 == "领一" and 在(x, y, 205, 440, 285, 478):
        return "领二"
    return None


def _铸造画面():
    交完 = _图("craft_orders")
    交完[250:295, 480:650] = _图("craft_orders")[416:461, 480:650]      # 右上变成“刷新 25”
    领一, 领二 = _图("craft_rewards"), _图("craft_rewards")
    领一[436:482, 28:112] = (190, 200, 200)
    领二[436:482, 28:288] = (190, 200, 200)
    return {"craft_orders": _材料够(_图("craft_orders")), "交完": 交完, "领一": 领一, "领二": 领二}


def test_交订单领奖励再回主页(引擎, monkeypatch):
    monkeypatch.setattr(领, "铸造活动进行中", lambda: True)
    上下文, 状态, 点击, 日志 = _场景(引擎, _铸造转移, _铸造画面(), 是否自动铸造活动=True)
    assert 领.顺手做一遍(上下文) == 1, 日志
    assert 状态["页"] == "home_panned"
    assert "交了 1 个免费订单，领了 2 份免费奖励" in 日志[-1] and "都交完了" in 日志[-1]
    次数 = len(点击)
    assert 领.顺手做一遍(上下文) == 0 and len(点击) == 次数      # 冷却中不再进去


def test_滚到左边外面的奖励会滑回来领(引擎, monkeypatch):
    monkeypatch.setattr(领, "铸造活动进行中", lambda: True)
    滚走 = _图("craft_rewards")
    滚走[436:482, 28:288] = (190, 200, 200)
    滚走[444:474, 29:54] = (88, 204, 149)      # 实机截到的绿色按钮边
    画面 = {**_铸造画面(), "craft_orders": _图("craft_orders"), "滚走": 滚走}
    上下文, 状态, _, 日志 = _场景(
        引擎, lambda 页, x, y: "滚走" if 页 == "craft_orders" and 在(x, y, 475, 60, 530, 85) else _铸造转移(页, x, y),
        画面, 是否自动铸造活动=True)

    def 滑(起, 止, _毫秒):
        assert 状态["页"] == "滚走" and 止[0] > 起[0]
        状态["页"] = "craft_rewards"

    上下文.鼠标 = SimpleNamespace(_设备=SimpleNamespace(滑动=滑))
    assert 领.顺手做一遍(上下文) == 1 and "领了 2 份免费奖励" in 日志[-1]
    assert "材料还不够" in 日志[-1] and 状态["页"] == "home_panned"


def test_活动结束后不进去(引擎, monkeypatch):
    from datetime import datetime, timezone
    assert 领.铸造活动进行中(datetime(2026, 12, 13, tzinfo=timezone.utc))
    assert not 领.铸造活动进行中(datetime(2026, 12, 22, 9, tzinfo=timezone.utc))
    monkeypatch.setattr(领, "铸造活动进行中", lambda: False)
    上下文, _, 点击, _ = _场景(引擎, _铸造转移, 是否自动铸造活动=True)
    assert 领.顺手做一遍(上下文) == 1 and 点击 == []          # 没活动也算查过了，12 小时后再看


@pytest.fixture(autouse=True)
def _商店另测(monkeypatch):
    """这些主页截图的商店图标上正好写着「免费！」，商店那项在 test_rc337_shop_free.py 单独测。"""
    monkeypatch.setattr(领, "_领商店免费", lambda _上下文: False)


# ---------------------------------------------------------------- 商人
def test_商人售罄就关掉(引擎):
    def 转移(页, x, y):
        if 页 == "home_panned" and 帐篷(x, y):
            return "trader_sold_out"
        return "home_panned" if 页 == "trader_sold_out" and 在(x, y, 675, 45, 710, 85) else None

    上下文, 状态, 点击, _ = _场景(引擎, 转移, 是否自动领商人免费货品=True)
    assert 领.顺手做一遍(上下文) == 1
    assert 状态["页"] == "home_panned" and len(点击) == 2


def test_商人只认价格写免费且没售罄的格子():
    货架 = [("每周精选", (399, 64)), ("免费", (306, 306)), ("1500", (463, 302)), ("免费！", (758, 326))]
    assert 领.免费货品(货架) == (306, 306)
    assert 领.免费货品([*货架, ("售馨！", (304, 243))]) is None
    assert 领.免费货品([("150", (306, 306)), ("免费！", (758, 326))]) is None


# ---------------------------------------------------------------- 部落城堡
def _城堡转移(页, x, y):
    if 页 == "home_panned" and 城堡(x, y):
        return "castle_bar"
    if 页 == "castle_bar" and 在(x, y, 525, 480, 590, 515):
        return "treasury"
    if 页 == "castle_bar" and 在(x, y, 290, 480, 355, 515):
        return "request_dialog"
    if 页 == "treasury" and 在(x, y, 350, 415, 465, 465):
        return "treasury_confirm"
    if 页 in ("treasury", "收完") and 在(x, y, 605, 75, 645, 115):
        return "home_panned"
    if 页 == "treasury_confirm" and 在(x, y, 435, 360, 545, 420):
        return "收完"
    if 页 == "treasury_confirm" and 在(x, y, 240, 360, 390, 420):
        return "treasury"
    if 页 == "request_dialog" and 在(x, y, 425, 385, 560, 450):
        return "home_panned"
    return None


def test_宝库装得下才收(引擎):
    现有 = {"金币": 1_000_000, "圣水": 1_000_000, "黑油": 61_590}
    峰 = {"金币": 31_000_000, "圣水": 31_000_000}
    收完 = _图("treasury")
    收完[246:266, 395:530] = (110, 100, 95)      # 黑油那行的数字没了
    上下文, 状态, 点击, 日志 = _场景(引擎, _城堡转移, {"收完": 收完}, 是否自动收宝库=True)
    assert 领.顺手做一遍(上下文, 现有, 峰) == 1, 日志
    assert "已收集 黑油6,528" in 日志[-1] and 状态["页"] == "home_panned"
    # 点了确定但存量还在：不能说已收集
    上下文, 状态, 点击, 日志 = _场景(引擎, _城堡转移, {"收完": _图("treasury")}, 是否自动收宝库=True)
    assert 领.顺手做一遍(上下文, 现有, 峰) == 0 and "没有清空" in 日志[-1] and 状态["页"] == "home_panned"
    上下文, 状态, 点击, 日志 = _场景(引擎, _城堡转移, 是否自动收宝库=True)
    领.顺手做一遍(上下文, {**现有, "黑油": 499_000}, 峰)
    assert 状态["页"] == "home_panned" and not any(页 == "treasury" and y > 400 for 页, _, y in 点击)
    assert not 领.装得下({"黑油": 10}, {}, {"黑油": 500_000}) and not 领.装得下({"黑油": 0}, 现有, 峰)


def test_城堡已选中时不再点它(引擎):
    上下文, 状态, 点击, _ = _场景(引擎, _城堡转移)
    状态["页"] = "castle_bar"
    assert 领._打开部落城堡(上下文) and 点击 == []


def test_卡在确认窗口时点取消退回主页(引擎):
    上下文, 状态, 点击, _ = _场景(引擎, _城堡转移)
    状态["页"] = "treasury_confirm"
    assert 领.关到主页(上下文) and [页 for 页, *_ in 点击] == ["treasury_confirm", "treasury"]


def test_请求增援默认不发_打开才发(引擎):
    上下文, _, 点击, _ = _场景(引擎, _城堡转移, 是否自动请求增援=False)
    assert 领.顺手做一遍(上下文) == 0 and 点击 == []
    from 数据库.任务数据库 import 玩家设置
    assert 玩家设置().是否自动请求增援 is False
    上下文, 状态, 点击, 日志 = _场景(引擎, _城堡转移, 是否自动请求增援=True)
    assert 领.顺手做一遍(上下文) == 1 and 日志[-1] == "已向部落请求增援"
    assert [页 for 页, *_ in 点击] == ["home_panned", "castle_bar", "request_dialog"]


def test_出错或认不出都不影响进攻(引擎, monkeypatch):
    monkeypatch.setattr(领, "铸造活动进行中", lambda: True)
    全开 = dict.fromkeys(("是否自动铸造活动", "是否自动领商人免费货品", "是否自动收宝库", "是否自动请求增援"), True)
    上下文, _, 点击, _ = _场景(引擎, lambda *_: None, {"home_panned": np.zeros((600, 800, 3), np.uint8)}, **全开)
    assert 领.顺手做一遍(上下文) == 0 and 点击 == []
    assert 领.顺手做一遍(SimpleNamespace()) == 0
    monkeypatch.setattr(面板工具, "找入口", lambda *_: 1 / 0)
    上下文, _, 点击, 日志 = _场景(引擎, lambda *_: None, **全开)
    assert 领.顺手做一遍(上下文) == 0 and 点击 == [] and any("出错" in 文 for 文 in 日志)
