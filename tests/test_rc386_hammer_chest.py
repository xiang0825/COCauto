"""rc386：战令送的白锤子宝箱（12/24 19:41 不认得，主号干等十分钟，靠断线重连才出来）。"""
from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

from 任务流程.主世界打鱼 import 奖励宝箱 as 箱

夹具 = Path(__file__).parent / "fixtures"


def _图():
    return cv2.imdecode(np.fromfile(str(夹具 / "chest_white_hammers.jpg"), np.uint8), cv2.IMREAD_COLOR)


def test_white_hammers_are_a_chest_to_knock():
    assert 箱.识别宝箱页(_图()) == 4
    剩两把 = _图()
    剩两把[478:530, 318:400] = (18, 24, 33)          # 左边两把暗下去
    assert 箱.识别宝箱页(剩两把) == 2


def test_white_text_without_handles_is_not_a_chest():
    图 = _图()
    图[502:522, 318:478] = (18, 24, 33)
    assert 箱.识别宝箱页(图) is None


def test_season_pass_chest_is_knocked_open_and_ends_on_the_pass_page(monkeypatch):
    """敲四下 → 演几秒 → 奖励页点「继续」→ 回到令牌页（不是主页）。不算胜利之星，也不留下「页面恢复失败」。"""
    空白 = np.zeros((600, 800, 3), np.uint8)
    领奖, 状 = np.full((600, 800, 3), 40, np.uint8), {"敲": 0, "演": 0, "收": False}
    话, 点过 = [], []

    def 画(*_a, **_k):
        if 状["敲"] < 4:
            return _图()
        if 状["演"] < 5:
            状["演"] += 1
            return 空白
        return 空白 if 状["收"] else 领奖

    def 点(x, y, 延时=0, **_k):
        点过.append((x, y))
        if 状["敲"] < 4:
            状["敲"] += 1
        else:
            状["收"] = True
        return True

    下 = NS(停止事件=threading.Event(), op=NS(获取屏幕图像cv=画), 脚本延时=lambda *_: None, 页面恢复失败=False,
           置脚本状态=lambda 文, *a, **k: 话.append(文), 点击已确认安全按钮=点,
           清理宝箱领奖页=lambda *_: pytest.fail("那条路一定要回到主页，回不到就把后面的事全停了"))
    monkeypatch.setattr(箱, "_确认是奖励领奖页", lambda _下, 图: (图 is 领奖, None, ""))
    monkeypatch.setattr(箱, "_规范逻辑画布", lambda 图: 图)
    monkeypatch.setattr(箱, "_OCR", lambda *_: [])
    monkeypatch.setattr(箱, "定位继续按钮", lambda *_: (400, 520))
    assert 箱.收下活动宝箱(下, 最多空读=3) is True
    assert 点过 == [箱.宝箱点击点] * 4 + [(400, 520)]
    assert 下._正在开启奖励宝箱 is False and 下.页面恢复失败 is False and getattr(下, "_主世界胜利之星宝箱次数", 0) == 0


def test_white_hammers_never_count_as_star_bonus_from_any_door():
    """从点击护栏、进攻入口那两条兜底的路进来，用的是默认参数，也不能算今天的胜利之星。"""
    assert 箱._看宝箱(_图()) == (4, True)
    黄 = cv2.imdecode(np.fromfile(str(夹具 / "奖励宝箱" / "宝箱页_4根.png"), np.uint8), cv2.IMREAD_COLOR)
    assert 箱._看宝箱(黄) == (4, False)
    源 = Path(箱.__file__).read_text(encoding="utf-8")
    开 = 源[源.index("def 开启奖励宝箱("):源.index("def _宝箱石台模板(")]
    assert 开.index("胜利之星 = False") < 开.index("_记一次开箱(上下文)")


@pytest.mark.parametrize("图名, 收", [("chest_white_hammers.jpg", True), ("奖励宝箱/宝箱页_4根.png", False)])
def test_standby_opens_hammer_chest_but_leaves_star_bonus_alone(monkeypatch, 图名, 收):
    """领奖时没等到、掉进待命：白锤子的照样收；黄色擀面杖的要记账，留给它自己的流程。"""
    from 任务流程.日常 import 战斗糕点, 每日领取
    from 线程.自动化机器人 import 自动化机器人

    图 = cv2.resize(cv2.imdecode(np.fromfile(str(夹具 / 图名), np.uint8), cv2.IMREAD_COLOR), (800, 600))
    叫过 = []
    monkeypatch.setattr(战斗糕点, "_截图", lambda _: 图)
    monkeypatch.setattr(每日领取, "_收下活动宝箱", lambda _: 叫过.append("收") or True)
    monkeypatch.setattr(每日领取, "关到主页", lambda _: 叫过.append("关"))
    assert 自动化机器人._安全待命收活动宝箱(NS()) is 收
    assert 叫过 == (["收", "关"] if 收 else [])
