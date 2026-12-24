"""rc381：12/24 12:57 主号部落战最后半小时，5 号只被打了 1 星，程序却说「对面都被打满三星了」。

三个错连在一起：名字带符号读不出来、当没有这家；被队友打过的基地，小窗里「进攻！」往右移了，找不到；
点了以后先问「您的部落已经从该战争基地赢得1星…」，没见过就停了。
"""
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 任务流程.日常 import 部落战侦察 as 侦
from 任务流程.日常 import 部落战进攻 as 攻

配置 = 攻.读校准()
窗里的字 = [("确认进攻", (401, 185)), ("您的部落已经从该战争基地赢得1星。您要尝试获", (400, 256)), ("得更好的成绩吗？", (400, 287)),
        ("取消", (312, 388)), ("确定", (486, 390))]


def _确认窗(绿=(60, 200, 120)):
    图 = np.full((600, 800, 3), 230, np.uint8)
    cv2.rectangle(图, (236, 342), (388, 430), (40, 120, 240), -1)
    cv2.rectangle(图, (412, 342), (562, 430), 绿, -1)
    return 图


def test_还没看清的基地_不能说都打满了(monkeypatch):
    屏 = [[("1. 某", (300, 200)), ("2. 某", (300, 300)), ("4. 某", (300, 480))]]
    monkeypatch.setattr(攻, "_截图", lambda c: np.zeros((600, 800, 3), np.uint8))
    monkeypatch.setattr(攻, "_拖地图", lambda *a: None)
    monkeypatch.setattr(攻, "几颗星", lambda 图, 点, 配置: 1 if 点[1] == 448 else 3)
    monkeypatch.setattr(攻, "_读文字", lambda c, 图, 区: 屏[0] if 区 == 侦.标签区域 else [])
    assert 攻._扫一遍(None, 配置, 4) == {1: 3, 2: 3, 3: None, 4: 3}            # 放大也没读到：写成没看清
    左, 上 = 侦.标签区域[:2]
    monkeypatch.setattr(攻, "_读文字", lambda c, 图, 区: 屏[0] if 区 == 侦.标签区域 else [("3.XX某", ((300 - 左) * 2, (400 - 上) * 2))])
    assert 攻._扫一遍(None, 配置, 4) == {1: 3, 2: 3, 3: 1, 4: 3}               # 放大读到了，才 1 星
    assert 攻._扫一遍(None, 配置, 0) == {1: 3, 2: 3, 4: 3}                     # 不知道对面几家就照旧


@pytest.mark.parametrize("标题", ["确认进攻", "确认进政"])                         # 实机真的把「攻」读成「政」
def test_已经赢得几星的确认窗_认得(标题):
    字们 = [(标题, (401, 185)), *窗里的字[1:]]
    assert 攻.已得星确认(字们, _确认窗()) == (486, 390)
    assert 攻.已得星确认(字们[:-1], _确认窗()) == 攻.确定钮                        # 「确定」两个字没读到，位置和颜色对也行


def test_别的窗不点():
    assert 攻.已得星确认([("确认进攻", (401, 185)), ("确定", (486, 390))], _确认窗()) is None
    assert 攻.已得星确认([*窗里的字, ("花费宝石", (400, 320))], _确认窗()) is None
    assert 攻.已得星确认(窗里的字, _确认窗(绿=(150, 150, 150))) is None            # 灰的
    assert 攻.已得星确认([("您确定要退出部落吗？", (400, 256)), ("确定", (486, 390))], _确认窗()) is None


def test_确认窗只点一次_到了军队页才算(monkeypatch):
    画 = {"在": "窗"}
    点 = Mock(side_effect=lambda x, y: 画.update(在="军队页"))
    机 = NS(点击已确认安全按钮=点, 脚本延时=lambda *_: None)
    monkeypatch.setattr(攻, "_截图", lambda c: _确认窗())
    monkeypatch.setattr(攻, "_留图", lambda *a: None)
    monkeypatch.setattr(攻, "不能打的原因", lambda *a, **k: "")
    monkeypatch.setattr(攻, "_认进攻", lambda *a: (700, 530) if 画["在"] == "军队页" else None)
    monkeypatch.setattr(攻, "_读文字", lambda *a: 窗里的字)
    assert 攻._过确认窗到军队页(机, 配置, {}) and 点.call_args_list == [((486, 390),)]
    画["在"] = "窗"
    点.side_effect = lambda x, y: True                                      # 点了没反应：不连点
    点.reset_mock()
    assert not 攻._过确认窗到军队页(机, 配置, {}) and 点.call_count == 1
    点.reset_mock()
    monkeypatch.setattr(攻, "不能打的原因", lambda *a, **k: "快结束了")
    assert not 攻._过确认窗到军队页(机, 配置, {}) and not 点.called


def test_被打过的基地_进攻按钮往右移了也找得到():
    左, 上, 右, 下 = 攻._区域(配置, "基地弹窗进攻按钮区域")
    板 = cv2.imdecode(np.fromfile(str(攻._模板目录(配置) / "进攻按钮_战斗日.png"), np.uint8), 1)
    高, 宽 = 板.shape[:2]
    for x, y in ((452, 462), (508, 456)):                                   # 没人打过的、队友打过的（12/24 实机）
        图 = np.full((600, 800, 3), 60, np.uint8)
        cv2.rectangle(图, (x - 44, y - 22), (x + 44, y + 22), (30, 110, 240), -1)
        图[y - 高 // 2:y - 高 // 2 + 高, x - 宽 // 2:x - 宽 // 2 + 宽] = 板
        assert 攻._认进攻(图, 配置, "进攻按钮_战斗日.png", (左, 上, 右, 下)) == (x, y)


# ------------------------------------------------------------ 2. 小窗停在哪一家要弄清楚（agy 审代码时找到的）
def _小窗(monkeypatch, 标题们):
    """标题们：每次读到的几号；按一次箭头换下一个。"""
    停 = [0]
    按 = Mock(side_effect=lambda x, y: 停.__setitem__(0, min(停[0] + 1, len(标题们) - 1)))
    monkeypatch.setattr(攻, "_小窗几号", lambda c, 图: 标题们[停[0]])
    monkeypatch.setattr(攻.侦察, "_等", lambda c, 认, 次=3: (None, 认(None)))
    return NS(点击已确认安全按钮=按, 脚本延时=lambda *_: None), 按


def test_按过箭头以后读不出编号_不打(monkeypatch):
    机, 按 = _小窗(monkeypatch, [4, None])
    assert not 攻._小窗调到(机, 5, 5) and 按.call_count == 1                       # 以前当成就是 5 号，直接开打
    机, 按 = _小窗(monkeypatch, [None])
    assert 攻._小窗调到(机, 5, 5) and not 按.called                               # 点的就是它、没按过箭头，可以
    机, 按 = _小窗(monkeypatch, [None])
    assert not 攻._小窗调到(机, 5, 4)


def test_小窗标题读不出就放大再读(monkeypatch):
    图 = np.zeros((600, 800, 3), np.uint8)
    左, 上, 右, 下 = 攻.小窗标题区
    monkeypatch.setattr(攻, "_读文字", lambda c, 图, 区: [] if 区 == 攻.小窗标题区 else [("5.XX某", (300, 30))])
    assert 攻._小窗几号(None, 图) == 5
    monkeypatch.setattr(攻, "_读文字", lambda c, 图, 区: [])
    assert 攻._小窗几号(None, 图) is None


def test_刚被队友打满的不打():
    def 窗(几颗):
        图 = np.full((600, 800, 3), (28, 32, 34), np.uint8)
        for 序, (x, y) in enumerate(攻.小窗星位):
            cv2.circle(图, (x, y), 11, (205, 204, 203) if 序 < 几颗 else (33, 30, 30), -1)
        return 图
    assert [攻.小窗已三星(窗(几)) for 几 in range(4)] == [False, False, False, True]
    assert 攻.已得星确认([("您的部落已经从该战争基地赢得3星。您要尝试获", (400, 256)), *窗里的字[2:]], _确认窗()) is None


def test_上一家没打成小窗还开着_直接按箭头换_不去点窗里的字():
    import inspect

    源 = inspect.getsource(攻.打一次)
    assert 源.index("侦察.侦察按钮(_截图(上下文))") < 源.index("_找基地(上下文, 号)") < 源.index("_小窗调到(上下文, 号, 点的是)")
