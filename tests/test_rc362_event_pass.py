"""rc362：左下角盾牌的活动令牌，免费那排以前从来没领到过（12/23 07:55 主号实机）。"""
from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from 任务流程.日常 import 日常公共, 战令免费奖励 as 令
from 任务流程.日常.英雄征程 import 装不下的

夹具 = Path(__file__).parent / "fixtures" / "rc362"


def 图(名):
    return cv2.imdecode(np.fromfile(str(夹具 / 名), np.uint8), cv2.IMREAD_COLOR)


可领, 都领了, 仓满 = (图(f"令牌_{名}.png") for 名 in ("一份可领", "都领了", "仓库已满"))
顶 = [("ClasH圣诞节：冬日猎场", (150, 21)), ("令牌奖励", (382, 45)), ("特权0/6", (538, 43)), ("猪猪资源箱", (694, 45)),
     ("MYR20.90", (125, 400)), ("额外积分", (680, 503)), ("790", (102, 573))]
领字 = 顶 + [("2160", (470, 269)), ("40", (648, 270)), ("领取", (401, 371)), ("600000X至水", (400, 398))]
满字 = 顶 + [("仓库已满", (402, 105)), ("600000X圣水", (289, 222)), ("是否以5宝石的价格出售溢出部分？", (500, 358)),
           ("以5宝石的价格出售", (400, 456))]


def test_活动名天天换也认得_满仓窗不算令牌页():
    assert 令.在令牌页(领字) and 令.在令牌页(顶) and not 令.在令牌页(满字)
    assert 装不下的(满字) == ("圣水", 600_000)


def test_只点下排变绿的卡_读错字也认得():
    assert 令.查找战令安全免费领取按钮(可领, 领字) == [(400, 371)]
    assert 令.查找战令安全免费领取按钮(可领, 顶 + [("预取", (507, 371))]) == [(400, 371)]      # 12/23 07:59 实机读错
    assert 令.查找战令安全免费领取按钮(都领了, 领字) == [] and 令.查找战令安全免费领取按钮(仓满, 满字) == []


def test_送宝石的照领_卡上有价钱的不点():
    assert 令.查找战令安全免费领取按钮(可领, 顶 + [("50x宝石", (400, 398))]) == [(400, 371)]
    for 危险 in ("以5宝石的价格出售", "MYR4.90", "购买"):
        assert 令.查找战令安全免费领取按钮(可领, 顶 + [(危险, (400, 398))]) == []


def test_气泡是绿勾才点_奖杯不点():
    assert 令.找气泡(都领了) == (762, 251)
    assert 令.找气泡(可领) is None and 令.找气泡(仓满) is None


class 假游戏:
    """一条奖励分 6 屏（0~5）；打开时停在上次翻到的那屏；能领的在右边看不见时有绿勾气泡。"""

    def __init__(self, monkeypatch, 待领=(3,), 开在=3, 装得下=True, 打得开=True):
        self.态, self.位, self.待领 = "主页", 开在, set(待领)
        self.装得下, self.打得开 = 装得下, 打得开
        self.点过, self.话, self.记 = [], [], {}
        self.数据库, self.停止事件 = object(), None
        self.鼠标 = SimpleNamespace(_设备=SimpleNamespace(滑动=self.滑动))
        monkeypatch.setattr(令, "_截图", lambda 上: self.画())
        monkeypatch.setattr(令, "_是主世界主页", lambda 上, 图: self.态 == "主页")
        monkeypatch.setattr(令, "_读文字", lambda 上, 图, 区: self.字())
        monkeypatch.setattr(令, "关到主页", lambda 上, 最多=3: setattr(self, "态", "主页"))
        monkeypatch.setattr(日常公共, "写入任务记录", lambda 库, 键, 记: self.记.__setitem__(键, 记))
        monkeypatch.setattr(日常公共, "读取任务记录", lambda 库, 键: self.记.get(键, {}))

    def 画(self):
        画 = {"满": 仓满}.get(self.态, 可领 if self.位 in self.待领 else 都领了).copy()
        画[330:480, 700:780] = self.位 * 45                     # 每屏画面不同
        if self.态 == "令牌" and self.位 not in self.待领 and not any(屏 > self.位 for 屏 in self.待领):
            画[205:300, 700:800] = 90                          # 右边没有能领的：没有绿勾
        return 画

    def 字(self):
        return {"主页": [], "满": 满字}.get(self.态, 领字 if self.位 in self.待领 else 顶)

    def 滑动(self, 起, 止, 毫秒):
        assert self.态 == "令牌"
        self.位 = min(5, max(0, self.位 + (1 if 止[0] < 起[0] else -1)))

    def 点击已确认安全按钮(self, x, y, **_):
        self.点过.append((self.态, x, y))
        if self.态 == "主页":
            self.态 = "令牌" if self.打得开 else "主页"
        elif self.态 == "满":
            assert y < 130, "只许点红叉，不许卖宝石"
            self.态 = "令牌"
        elif (x, y) == (762, 251):
            self.位 = min(屏 for 屏 in self.待领 if 屏 > self.位)      # 没有能领的就不该点气泡
        elif self.装得下:
            self.待领.remove(self.位)
        else:
            self.态 = "满"

    def 脚本延时(self, 毫秒):
        pass

    def 置脚本状态(self, 话):
        self.话.append(话)


@pytest.mark.parametrize("待领, 开在", [((3,), 3), ((3,), 0), ((3, 4), 1), ((2, 3, 4), 3), ((1,), 3), ((5,), 0)])
def test_停在哪一屏打开都能领到(monkeypatch, 待领, 开在):
    游 = 假游戏(monkeypatch, 待领, 开在)
    assert 令.领取战令免费奖励(游) is True
    assert not 游.待领 and f"已领 {len(待领)} 份" in 游.话[-1] and 游.态 == "主页"
    assert 游.记[令.任务键]["下次检查时间"] > time.time() + 11 * 3600


def test_没有能领的_翻几下就关(monkeypatch):
    游 = 假游戏(monkeypatch, ())
    assert 令.领取战令免费奖励(游) is True and len(游.点过) == 1 and "没有能领的" in 游.话[-1]


def test_仓库满了不卖_空出来再领(monkeypatch):
    游 = 假游戏(monkeypatch, 装得下=False)
    满 = {"圣水": 31_000_000}
    assert 令.领取战令免费奖励(游, {"圣水": 31_000_000}, 满) is True
    assert 1 <= [态 for 态, *_ in 游.点过].count("满") <= 令.最多满 and "不换宝石" in 游.话[-1]
    assert 游.记[令.任务键]["等空位"] == {"圣水": 600_000}
    游.点过.clear()
    assert 令.领取战令免费奖励(游, {"圣水": 30_900_000}, 满) is True and not 游.点过 and "还装不下" in 游.话[-1]
    # 半天没打开过了：照样看一眼，别的奖励可能到了
    游.记[令.任务键]["上次检查"] = time.time() - 13 * 3600
    assert 令.领取战令免费奖励(游, {"圣水": 30_900_000}, 满) is True and 游.点过
    游.点过, 游.装得下 = [], True
    assert 令.领取战令免费奖励(游, {"圣水": 5_000_000}, 满) is True and not 游.待领 and "等空位" not in 游.记[令.任务键]


def test_没打开令牌页就只点那一下(monkeypatch):
    游 = 假游戏(monkeypatch, 打得开=False)
    assert 令.领取战令免费奖励(游) is False and len(游.点过) == 1 and "没认出令牌页" in 游.话[-1]


def test_开着令牌页不算回到主页():
    """左上角那块蓝盾牌以前被当成主世界的等级徽章，页面没关就以为到家了（12/23 08:01 副号实机）。"""
    from 任务流程.上下文_公共 import 是安全主页结果
    from 模块.检测.模板匹配器 import 模板匹配引擎
    from 模块.检测.页面识别器 import 页面识别器

    认 = 页面识别器(模板匹配引擎(图片库路径=str(Path(令.图片库))))
    for 画 in (可领, 都领了, 仓满):
        assert 是安全主页结果(认.识别(画, 战斗中=False)) == ""
    家 = cv2.imdecode(np.fromfile(str(夹具.parent / "home_max_zoom_rc182.png"), np.uint8), cv2.IMREAD_COLOR)
    assert 是安全主页结果(认.识别(家, 战斗中=False)) == "主世界"


def test_尺寸不对的图找红叉不报错():
    from 模块.检测.红叉 import 找红叉

    assert 找红叉(np.zeros((40, 60, 3), np.uint8)) is None and 找红叉(None) is None
    assert 找红叉(可领) is not None
