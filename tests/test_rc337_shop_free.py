"""rc337：商店里写「免费」的才领（12/22 12:45 实机特惠页、宝石页；主页角标用 12/18 的旧截图）。"""
import time
from pathlib import Path
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

from 任务流程.基础任务框架 import 任务上下文
from 任务流程.日常 import 商店免费 as 店
from 任务流程.日常 import 日常公共, 每日领取
from 任务流程.日常.战斗糕点 import _读文字
from 数据库.任务数据库 import 任务数据库

夹具 = Path(__file__).parent / "fixtures"


def _读(路径, 区=店.全屏):
    图 = cv2.imdecode(np.fromfile(str(夹具 / 路径), np.uint8), cv2.IMREAD_COLOR)
    return _读文字(任务上下文.__new__(任务上下文), 图, 区)


@pytest.fixture(scope="module")
def 特惠():
    return _读("rc337/商店特惠页.png")


def test_主页图标写着免费才进商店():
    assert 店.图标写着免费(_读("rc289/主页_拖回以后.png", 店.角标区域))
    assert not 店.图标写着免费(_读("night_home_clear_rc170.png", 店.角标区域))
    assert not 店.图标写着免费([("免费！", (300, 306))])


def test_全是真钱礼包就一张都不点(特惠):
    assert 店.在特惠页(特惠) and 店.免费的卡(特惠) is None
    宝石页 = _读("rc337/商店宝石页.png")
    assert not 店.在特惠页(宝石页) and 店.免费的卡(宝石页 + [("免费", (104, 481))]) is None


def _换价(字, 旧点, 新):
    return [(新 if 点 == 旧点 else 文, 点) for 文, 点 in 字]


def test_只点价格栏正好写免费的那张(特惠):
    价 = next(点 for 文, 点 in 特惠 if 文 == "myr12.90")
    assert 店.免费的卡(_换价(特惠, 价, "免费")) == 价
    assert 店.免费的卡(_换价(特惠, 价, "免费！")) == 价
    for 坏 in ("免费试用", "首次免费", "myr0.00"):
        assert 店.免费的卡(_换价(特惠, 价, 坏)) is None
    混 = _换价(特惠, 价, "免费") + [("myr1.90", (价[0] + 60, 价[1]))]
    assert 店.免费的卡(混) is None                                   # 同一张卡价格栏还有真钱
    assert 店.免费的卡(特惠 + [("免费", (价[0], 300))]) is None       # 不在价格栏


class 假机:
    def __init__(self, 库, 页们, 角标="免费！"):
        self.数据库, self.页们, self.角标 = 库, 页们, 角标
        self.页, self.点过, self.日志 = "主页", [], []
        self.鼠标 = NS(_设备=NS(滑动=lambda *a: self.点过.append("滑")))

    def 置脚本状态(self, 文, *a, **k):
        self.日志.append(文)

    def 脚本延时(self, *a, **k):
        pass

    def 点击已确认安全按钮(self, x, y, **k):
        self.点过.append((x, y))
        self.页 = self.页们.pop(0) if self.页们 else self.页
        return True


@pytest.fixture
def 库(tmp_path, monkeypatch):
    monkeypatch.setattr(店, "_截图", lambda c: c)
    monkeypatch.setattr(店, "_读文字", lambda c, 图, 区: (
        [(c.角标, (757, 325))] if 区 == 店.角标区域 else c.页 if isinstance(c.页, list) else []))
    return 任务数据库(str(tmp_path / "t.db"))


def _歇(库):
    return 日常公共.读取任务记录(库, 店.任务键)["下次检查时间"] - time.time()


def test_图标没写免费就不进商店(库):
    机 = 假机(库, [], 角标="商店")
    assert 店.领商店免费(机) is True and 机.点过 == [] and _歇(库) > 2.9 * 3600


def test_领一张_领完就停(库, 特惠):
    价 = next(点 for 文, 点 in 特惠 if 文 == "myr12.90")
    机 = 假机(库, [_换价(特惠, 价, "免费"), 特惠])
    assert 店.领商店免费(机) is True
    assert [点 for 点 in 机.点过 if 点 != "滑"] == [店.商店坐标, 价] and "领了 1 份" in 机.日志[-1]


@pytest.mark.parametrize("之后", ["没变", "陌生窗"])
def test_点完认不出就不再点(库, 特惠, 之后):
    价 = next(点 for 文, 点 in 特惠 if 文 == "myr12.90")
    有 = _换价(特惠, 价, "免费")
    机 = 假机(库, [有, 有 if 之后 == "没变" else [("google play", (400, 300)), ("购买", (400, 500))]])
    assert 店.领商店免费(机) is False
    assert 机.点过 == [店.商店坐标, 价] and _歇(库) > 23 * 3600


def test_一直全是真钱_只翻页不点(库, 特惠):
    机 = 假机(库, [特惠])
    assert 店.领商店免费(机) is True
    assert [点 for 点 in 机.点过 if 点 != "滑"] == [店.商店坐标] and _歇(库) > 23 * 3600


def test_商店页的红叉认得出来():
    for 名 in ("商店特惠页", "商店宝石页"):
        图 = cv2.imdecode(np.fromfile(str(夹具 / f"rc337/{名}.png"), np.uint8), cv2.IMREAD_COLOR)
        叉 = 每日领取.找红叉(图)
        assert 叉 and abs(叉[0] - 768) <= 10 and abs(叉[1] - 45) <= 10


def test_接进每日领取(库, monkeypatch):
    叫 = []
    monkeypatch.setattr(店, "领商店免费", lambda c: 叫.append(1) or True)
    assert 每日领取._领商店免费(NS()) is True and 叫 == [1]
