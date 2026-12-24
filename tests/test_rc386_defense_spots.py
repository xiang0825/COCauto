"""rc386：新防御拖到大本营旁边再放（用户 12/24：「去试看 怎么摆防御」）。用一个假村子试拖动。"""
from __future__ import annotations

import math
import threading
from pathlib import Path
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

from 任务流程.夜世界 import 摆放新建筑
from 任务流程.建筑升级 import 挑防御位置 as 挑

夹具 = Path(__file__).parent / "fixtures"


def _图(名):
    return cv2.imdecode(np.fromfile(str(夹具 / 名), np.uint8), cv2.IMREAD_COLOR)


class 假村:
    """建筑跟着手指走；放不下的地方绿勾变灰（找不到按钮）。"""

    def __init__(self, monkeypatch, 放不下=lambda 点: False, 偏=0):
        self.建筑, self.拖过, self.存 = (391, 345), [], {}
        self.放不下, self.偏 = 放不下, 偏
        self.上下文 = NS(停止事件=threading.Event(), 脚本延时=lambda *_: None, 数据库=object(), 置脚本状态=lambda *a, **k: None,
                     鼠标=NS(_设备=NS(滑动=self.滑)))
        monkeypatch.setattr(摆放新建筑, "找摆放按钮", self.按钮)
        monkeypatch.setattr(挑, "大本营底座", lambda 图: (408, 281))
        monkeypatch.setattr(挑, "空草地", lambda 图: np.ones((600, 800), bool))
        monkeypatch.setattr(挑, "建筑在哪", lambda 图, 间距, 该在=None: self.建筑)
        monkeypatch.setattr(挑.日常公共, "读取任务记录", lambda 库, 键: self.存.get(键) or {})
        monkeypatch.setattr(挑.日常公共, "写入任务记录", lambda 库, 键, 值: self.存.__setitem__(键, 值))

    def _公共_取最新画面兼容(self, _上下文):
        return None

    def 滑(self, 起, 止, 毫秒):
        assert math.dist(起, self.建筑) <= 14, "手指没按在建筑上，会变成拖地图"
        self.拖过.append(止)
        self.建筑, self.偏 = (止[0] + self.偏, 止[1]), 0

    def 按钮(self, _图):
        x, y = self.建筑
        return None if self.放不下(self.建筑) else ((x - 11, y - 35), (x + 11, y - 35))


def test_real_screen_gives_town_hall_and_building_base():
    图 = _图("home_place_tick_far.jpg")
    本 = 挑.大本营底座(图)
    assert abs(本[0] - 408) <= 4 and abs(本[1] - 281) <= 4
    x, y = 挑.底座在哪(摆放新建筑.找摆放按钮(图))
    assert abs(x - 391) <= 5 and abs(y - 343) <= 7


def test_new_defense_goes_next_to_the_town_hall(monkeypatch):
    村 = 假村(monkeypatch)
    对, 格 = 挑.挪(村, "加农炮", 村.按钮(None))
    assert 对 is not None and max(map(abs, 格)) == 挑.最近
    assert math.dist(村.建筑, 挑.到屏幕((408, 281), 格)) <= 挑.挪到就算


def test_second_one_keeps_away_from_the_first(monkeypatch):
    村 = 假村(monkeypatch)
    挑.记摆过(None, "加农炮", (4, 4))
    _, 格 = 挑.挪(村, "加农炮", 村.按钮(None))
    assert math.dist(格, (4, 4)) >= 7
    空 = np.ones((600, 800), bool)
    assert all(math.dist(项, (4, 4)) >= 4.5 for 项 in 挑.排位置("箭塔", 挑.读摆过(None), (408, 281), 空))


def test_short_drag_is_corrected_once(monkeypatch):
    村 = 假村(monkeypatch, 偏=20)
    _, 格 = 挑.挪(村, "箭塔", 村.按钮(None))
    assert 格 is not None and len(村.拖过) == 2


def test_real_village_picks_only_free_grass():
    """12/24 20:33 真机：贴着大本营的四处全被占了，绿勾变灰；挑出来的要真的空着。"""
    图 = _图("home_place_cannon_crowded.jpg")
    本, 空 = 挑.大本营底座(图), 挑.空草地(图)
    for 点 in ((377, 241), (416, 281), (417, 321), (429, 308), (390, 241), (431, 241)):
        assert 挑.空着几成(空, 点) < 0.6
    选 = 挑.排位置("加农炮", [], 本, 空)
    assert len(选) == 挑.最多试几处 and all(max(map(abs, 格)) <= 挑.最远 for 格 in 选)


def test_grey_tick_still_tells_where_the_building_is():
    点 = 挑.建筑在哪(_图("home_place_cannon_blocked.jpg"), 22)
    assert 点 is not None and abs(点[0] - 377) <= 6 and abs(点[1] - 241) <= 7
    assert 挑.建筑在哪(_图("home_th2_bubbles.jpg"), 22) is None


def test_blocked_spots_fall_back_to_where_the_game_put_it(monkeypatch):
    原 = (391, 345)
    村 = 假村(monkeypatch, 放不下=lambda 点: math.dist(点, 原) > 3)
    对, 格 = 挑.挪(村, "加农炮", 村.按钮(None))
    assert 格 is None and 对 is not None and 村.建筑 == 原 and len(村.拖过) == 挑.最多试几处 + 1


@pytest.mark.parametrize("名, 有本", [("储金罐", True), ("加农炮", False)])
def test_other_buildings_and_unknown_town_hall_stay_put(monkeypatch, 名, 有本):
    村 = 假村(monkeypatch)
    if not 有本:
        monkeypatch.setattr(挑, "大本营底座", lambda 图: None)
    原 = 村.按钮(None)
    assert 挑.挪(村, 名, 原) == (原, None) and not 村.拖过


@pytest.mark.parametrize("小, 名, 挪", [(True, "加农炮", True), (True, "金矿", False), (False, "加农炮", False)])
def test_only_small_villages_move_defenses(monkeypatch, 小, 名, 挪):
    from 任务流程.建筑升级 import 摆主世界新建筑 as 摆

    记, 拿到 = [], []
    monkeypatch.setattr(摆.账号档案, "是小村子", lambda: 小)
    monkeypatch.setattr(摆.挑防御位置, "挪", lambda 任务, 名, 对: (对, (4, 0)))
    monkeypatch.setattr(摆.挑防御位置, "记摆过", lambda 库, 名, 格: 记.append((名, 格)))
    monkeypatch.setattr(摆.摆放新建筑, "摆出来", lambda 任务, 卡, 挪=None: (拿到.append(挪 and 挪("对")), (True, "成了"))[1])
    任务 = 摆.摆主世界新建筑任务.__new__(摆.摆主世界新建筑任务)
    任务.上下文 = NS(数据库=None)
    assert 任务._摆出来({"名称": 名}) == (True, "成了")
    assert 拿到 == ["对" if 挪 else None] and 记 == ([(名, (4, 0))] if 挪 else [])


def test_a_frame_without_the_tick_is_not_a_failure(monkeypatch):
    """兵走过按钮后面，中间有几张认不出来。"""
    对 = ((417, 293), (439, 293))
    序 = iter([None, 对, None, None, None, 对])
    monkeypatch.setattr(摆放新建筑, "找摆放按钮", lambda 图: next(序, None))
    任务 = NS(上下文=NS(脚本延时=lambda *_: None), _公共_取最新画面兼容=lambda _: None)
    assert 摆放新建筑._等稳(任务, 1.0) == 对
    monkeypatch.setattr(摆放新建筑, "找摆放按钮", lambda 图: None)
    assert 摆放新建筑._等稳(任务, 0.0) is None


def test_a_stale_tick_is_never_clicked(monkeypatch):
    """看到过绿勾，后来摆放结束、弹了「工人都很忙，8 宝石」：不能拿旧位置去点。"""
    序 = iter([((417, 293), (439, 293))])
    monkeypatch.setattr(摆放新建筑, "找摆放按钮", lambda 图: next(序, None))
    钟 = iter(range(0, 1000))
    monkeypatch.setattr(摆放新建筑.time, "monotonic", lambda: next(钟))
    任务 = NS(上下文=NS(脚本延时=lambda *_: None), _公共_取最新画面兼容=lambda _: None)
    assert 摆放新建筑._等稳(任务, 1.0) is None


def test_lost_building_stops_the_dragging(monkeypatch):
    """拖完红叉绿勾都看不到：不知道建筑在哪就别再拖，会拖走地图或别的建筑。"""
    村 = 假村(monkeypatch, 放不下=lambda 点: True)
    monkeypatch.setattr(挑, "建筑在哪", lambda 图, 间距, 该在=None: None)
    assert 挑.挪(村, "加农炮", ((380, 310), (402, 310))) == (None, None)
    assert len(村.拖过) == 1


def test_no_free_spot_leaves_it_where_it_is(monkeypatch):
    村 = 假村(monkeypatch)
    monkeypatch.setattr(挑, "排位置", lambda *_: [])
    原 = 村.按钮(None)
    assert 挑.挪(村, "加农炮", 原) == (原, None) and not 村.拖过


def test_grey_tick_is_cancelled_with_the_red_cross(monkeypatch):
    """绿勾一直是灰的：点红叉退出来，不然游戏卡在摆放状态。"""
    图, 点过 = _图("home_place_cannon_blocked.jpg"), []
    assert 摆放新建筑.找摆放按钮(图) is None
    x, y = 摆放新建筑.找摆放红叉(图, 22)
    assert 摆放新建筑.找摆放红叉(图, 40) is None and 摆放新建筑.找摆放红叉(图, 22, (600, 450)) is None
    任务 = NS(_公共_取最新画面兼容=lambda _: 图, _公共_点击建造菜单安全点=lambda *a, **k: True, 执行OCR识别=lambda *_: [],
            上下文=NS(脚本延时=lambda *_: None, 点击已确认安全按钮=lambda *点, **k: 点过.append(点) or True))
    monkeypatch.setattr(摆放新建筑, "_等稳", lambda *_: ((380, 310), (402, 310)))
    monkeypatch.setattr(摆放新建筑, "_留图", lambda *_: None)
    成, _ = 摆放新建筑.摆出来(任务, {"名称": "加农炮", "坐标": (690, 200), "数量": 1, "价": 250, "资源": "金币"}, lambda 对: None)
    assert 成 is False and 点过 == [(x, y)]
    monkeypatch.setattr(摆放新建筑, "_等稳", lambda *_: None)      # 从没看到过按钮：别乱点画面上的红东西
    点过.clear()
    摆放新建筑.摆出来(任务, {"名称": "加农炮", "坐标": (690, 200), "数量": 1, "价": 250, "资源": "金币"})
    assert not 点过


def test_walls_that_ran_out_do_not_leave_a_stray_tap(monkeypatch):
    """城墙写着 ×5，其实摆两段就没了：已经回到村子，不能再到画面上找红叉去点。"""
    对 = ((417, 293), (439, 293))
    稳, 点过, 找过 = iter([对, 对]), [], []
    村 = np.zeros((600, 800, 3), np.uint8)
    任务 = NS(_公共_取最新画面兼容=lambda _: 村, _公共_点击建造菜单安全点=lambda *a, **k: True, 执行OCR识别=lambda *_: [],
            上下文=NS(脚本延时=lambda *_: None, 点击已确认安全按钮=lambda *点, **k: 点过.append(点) or True))
    monkeypatch.setattr(摆放新建筑, "_等稳", lambda *_: next(稳, None))
    monkeypatch.setattr(摆放新建筑, "找摆放按钮", lambda 图: None)
    monkeypatch.setattr(摆放新建筑, "找摆放红叉", lambda 图, 间距, 靠近=None, 多远=90.0: 找过.append(靠近))
    成, 话 = 摆放新建筑.摆出来(任务, {"名称": "城墙", "坐标": (690, 200), "数量": 5, "价": 0, "资源": "免费"})
    assert 成 and "×2" in 话 and 点过 == [对[1]] * 2
    assert 找过 == [对[0]] * 2                       # 只在刚点过的地方看有没有变灰，收尾不再满屏找
