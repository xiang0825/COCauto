"""rc361：英雄殿堂「征程」页的免费奖励（12/23 实机两个号的画面，名字已盖掉）。

绝不点「英雄」页的「立即完成」「升级」，也不点「以 4 宝石的价格出售」。
"""
import time
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

from 任务流程.日常 import 日常公共, 英雄征程 as 征, 每日领取
from 模块 import 停摆检查, 托管决策脑
from 模块.检测.OCR识别器 import 安全OCR引擎


def 图(名):
    return cv2.imdecode(np.fromfile(f"tests/fixtures/rc361/{名}", np.uint8), cv2.IMREAD_COLOR)


两份, 都领了, 仓满, 英雄页 = (图(f"{名}.png") for 名 in ("英雄征程_两份可领", "英雄征程_都领了", "英雄征程_仓库已满", "英雄殿堂_英雄页"))
橙, 灰 = 图("主页_英雄殿堂橙叹号.jpg"), 图("主页_英雄殿堂灰叹号.jpg")
引擎 = 安全OCR引擎()


def 字(画):
    return 每日领取._读文字(NS(获取OCR引擎=lambda: 引擎), 画, 征.窗口区)


def test_橙色叹号才算有东西领_灰的不算():
    x, y = 征.找叹号(橙)
    assert abs(x - 337) <= 4 and abs(y - 100) <= 4
    assert 征.找叹号(灰) is None and 征.找叹号(英雄页) is None and 征.找叹号(None) is None


def test_只在征程页认领取_英雄页的绿按钮一个都不要():
    assert 征.在征程页(字(两份)) and 征.在征程页(字(都领了)) and not 征.在征程页(字(英雄页)) and not 征.在征程页(字(仓满))
    点们 = 征.领取按钮们(两份, 字(两份))
    assert len(点们) == 2 and abs(点们[0][0] - 251) <= 6 and abs(点们[1][0] - 400) <= 6
    assert 征.领取按钮们(都领了, 字(都领了)) == [] and 征.领取按钮们(英雄页, 字(英雄页)) == []


def test_仓库已满窗读得出要多少空位():
    assert 征.装不下的(字(仓满)) == ("圣水", 20_000_000)
    assert 征.装不下的([("空间不足，无法存放", (1, 1)), ("500,000x暗黑重油", (1, 1))]) == ("黑油", 500_000)
    assert 征.装不下的(字(两份)) is None


class 假游戏:
    """主页 →（点叹号）选中殿堂 →（点按钮）英雄页 →（点标签）征程页 → 一份份领。"""

    def __init__(self, monkeypatch, 装得下=True, 按钮名="英雄服堂", 宝箱=1):
        self.态, self.剩, self.点过, self.话, self.记, self.拖 = "主页", 2, [], [], {}, []
        self.装得下, self.宝箱 = 装得下, 宝箱
        self.停止事件 = None
        self.数据库 = object()
        self.鼠标 = NS(_设备=NS(滑动=lambda *a: self.拖.append(a)))
        self.置脚本状态 = self.话.append
        self.脚本延时 = lambda *a: None
        monkeypatch.setattr(征, "_截图", lambda 上: 橙 if self.态 in ("主页", "选中") else {"英雄": 英雄页, "仓满": 仓满}.get(
            self.态, 两份 if self.剩 else 都领了))
        monkeypatch.setattr(征, "_读文字", self.读)
        monkeypatch.setattr(征, "_点", lambda 上, 点, 等=0: self.点(点))
        monkeypatch.setattr(征, "_收下活动宝箱", self.收箱)
        monkeypatch.setattr(征, "拉到最远", lambda *a: False)
        monkeypatch.setattr(日常公共, "写入任务记录", lambda 库, 键, 记: self.记.__setitem__(键, 记))
        monkeypatch.setattr(日常公共, "读取任务记录", lambda 库, 键: self.记.get(键, {}))
        self.按钮名 = 按钮名

    def 读(self, 上, 画, 区):
        if self.态 == "选中":
            return [("信息", (271, 499)), ("强化英雄", (360, 499)), (self.按钮名, (531, 496))]
        if self.态 == "英雄":
            return [("征程", (515, 90)), ("立即完成", (251, 417)), ("领取", (678, 435))]
        if self.态 == "仓满":
            return [("仓库已满", (401, 104)), ("20000000x圣水", (288, 222)), ("以4宝石的价格出售", (400, 456))]
        头 = [("征程", (515, 89)), ("1345/40000", (258, 511)), ("792/4000", (402, 510)), ("328/800", (547, 511))]
        return 头 + [("领职", (251, 236)), ("领取", (400, 205))][:0 if self.态 != "征程" else None][2 - self.剩:]

    def 点(self, 点):
        self.点过.append((self.态, tuple(点)))
        if self.态 == "主页":
            self.态 = "选中"
        elif self.态 == "选中":
            self.态 = "英雄"
        elif self.态 == "英雄":
            assert 点[1] <= 115, "英雄页只许点上面的标签"
            self.态 = "征程"
        elif self.态 == "仓满":
            assert 点[1] < 130, "只许点红叉，不许卖宝石"
            self.态 = "征程"
        elif self.装得下 or self.剩 == 2:
            self.剩 -= 1
        else:
            self.态 = "仓满"

    def 收箱(self, 上, 最多空读=6):
        self.宝箱 -= 1
        return self.宝箱 >= 0


def test_一份份领完_读错一个字也认得(monkeypatch):
    游 = 假游戏(monkeypatch)
    assert 征.领英雄征程(游) is True
    assert 游.剩 == 0 and "已领 2 份" in 游.话[-1] and [态 for 态, _ in 游.点过] == ["主页", "选中", "英雄", "征程", "征程"]
    assert "等空位" not in 游.记[征.任务键] and 游.记[征.任务键]["下次检查时间"] > time.time() + 3600


def test_仓库装不下_关掉不卖_等空位再领(monkeypatch):
    游 = 假游戏(monkeypatch, 装得下=False)
    assert 征.领英雄征程(游) is True
    assert [态 for 态, _ in 游.点过].count("仓满") == 1 and "已领 1 份" in 游.话[-1] and "不换宝石" in 游.话[-1]
    assert 游.记[征.任务键]["等空位"] == {"圣水": 20_000_000}
    游.点过.clear()
    满 = {"圣水": 29_280_000}
    assert 征.领英雄征程(游, {"圣水": 29_280_000}, 满) is True and not 游.点过 and "还装不下" in 游.话[-1]
    assert 游.记[征.任务键]["等空位"] == {"圣水": 20_000_000}
    游.态, 游.装得下 = "主页", True             # 花掉以后空出来了：去领
    assert 征.领英雄征程(游, {"圣水": 5_000_000}, 满) is True and 游.剩 == 0 and "等空位" not in 游.记[征.任务键]


def test_叹号下面不是殿堂就不再点(monkeypatch):
    游 = 假游戏(monkeypatch, 按钮名="训练营")
    assert 征.领英雄征程(游) is False and len(游.点过) == 1 and "不是英雄殿堂" in 游.话[-1]


def test_没有叹号就不打开(monkeypatch):
    游 = 假游戏(monkeypatch)
    monkeypatch.setattr(征, "找叹号", lambda 图: None)
    assert 征.领英雄征程(游) is True and not 游.点过 and "没有能领的" in 游.话[-1]


def test_各处都登记了():
    assert 征.任务键 in 停摆检查.监视表 and 征.任务键 in 托管决策脑.默认事项间隔秒表 and 征.任务键 in 日常公共.默认重开刷新冷却键


@pytest.mark.parametrize("文", ["以4宝石的价格出售", "立即完成", "升级", "领"])
def test_别的字都不是领取(文):
    assert 征.领取按钮们(两份, [(文, (251, 236))]) == []
