"""rc337 会进「特惠」页领免费的；rc401 起只提醒，不进去（12/26 19:14 点到 MYR 18.90 的礼包，弹出谷歌付款页，没付钱）。"""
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


def _读(路径, 区):
    图 = cv2.imdecode(np.fromfile(str(夹具 / 路径), np.uint8), cv2.IMREAD_COLOR)
    return _读文字(任务上下文.__new__(任务上下文), 图, 区)


def test_主页图标写着免费认得出来():
    assert 店.图标写着免费(_读("rc289/主页_拖回以后.png", 店.角标区域))
    assert not 店.图标写着免费(_读("night_home_clear_rc170.png", 店.角标区域))
    assert not 店.图标写着免费([("免费！", (300, 306))])


@pytest.mark.parametrize("角标, 歇, 说几句", [("免费！", 23.9, 1), ("商店", 2.9, 0)])
def test_只提醒_一下都不点(tmp_path, monkeypatch, 角标, 歇, 说几句):
    monkeypatch.setattr(店, "_截图", lambda c: None)
    monkeypatch.setattr(店, "_读文字", lambda c, 图, 区: [(角标, (757, 325))])
    库, 说 = 任务数据库(str(tmp_path / "t.db")), []
    不许 = lambda *a, **k: pytest.fail("商店里不许点、不许滑")      # noqa: E731
    机 = NS(数据库=库, 置脚本状态=lambda 文, *a: 说.append(文), 点击已确认安全按钮=不许, 鼠标=NS(_设备=NS(滑动=不许)))
    assert 店.领商店免费(机) is True and len(说) == 说几句
    assert 日常公共.读取任务记录(库, 店.任务键)["下次检查时间"] - time.time() > 歇 * 3600


def test_商店页的红叉认得出来():
    for 名 in ("商店特惠页", "商店宝石页"):
        图 = cv2.imdecode(np.fromfile(str(夹具 / f"rc337/{名}.png"), np.uint8), cv2.IMREAD_COLOR)
        叉 = 每日领取.找红叉(图)
        assert 叉 and abs(叉[0] - 768) <= 10 and abs(叉[1] - 45) <= 10


def test_接进每日领取(monkeypatch):
    叫 = []
    monkeypatch.setattr(店, "领商店免费", lambda c: 叫.append(1) or True)
    assert 每日领取._领商店免费(NS()) is True and 叫 == [1]
