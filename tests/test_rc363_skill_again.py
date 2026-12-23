"""rc363：王的蓝色双头斧一场能放三次，卡片又亮了就再点（12/23 实机画面，37 场里 33 场白剩两格）。"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from 任务流程.主世界打鱼 import 再放技能 as 再
from 任务流程.主世界打鱼.等待战斗结束并回营 import 等待战斗结束并回营任务
from 任务流程.主世界打鱼.进攻_英雄技能 import 英雄技能Mixin

英雄们 = ("野蛮人之王", "亡灵王子", "大守护者", "飞龙公爵")


def _图(名):
    栏 = cv2.imdecode(np.fromfile(str(Path(__file__).parent / "fixtures" / "rc363" / f"兵栏_{名}.jpg"), np.uint8), cv2.IMREAD_COLOR)
    图 = np.full((600, 800, 3), 90, np.uint8)
    图[425:600] = 栏
    return 图


刚放完, 又亮了 = _图("王刚放完"), _图("王又亮了")


@pytest.fixture
def 场(monkeypatch):
    钟 = SimpleNamespace(时=100.0)
    monkeypatch.setattr(再.time, "monotonic", lambda: 钟.时)
    点, 话 = [], []
    上下文 = SimpleNamespace(
        当前兵栏清单=[{"类别": "英雄", "名称": f"英雄_{名}", "槽位": 序 + 4, "区域": (252 + 61 * 序, 497, 308 + 61 * 序, 592)}
                for 序, 名 in enumerate(英雄们)] + [{"类别": "法术", "名称": "狂暴法术", "槽位": 9, "区域": (563, 497, 618, 592)}],
        _本场已部署槽位={4, 5, 6, 7}, _本场已释放英雄技能={4, 5, 6}, _本场再放技能={}, 置脚本状态=话.append,
        点击=lambda x, y, **_: 点.append((x, y)) or True)

    def 看(图, 过几秒=2.0, **开):
        钟.时 += 过几秒
        return 再.再放(上下文, 图, 英雄技能Mixin._英雄技能点击点列表, **开)

    return SimpleNamespace(上下文=上下文, 点=点, 话=话, 看=看, 钟=钟)


def test_亮和灰分得开():
    格 = [(252 + 61 * 序, 497, 308 + 61 * 序, 592) for 序 in range(4)]
    assert [再.卡亮着(刚放完, 区) for 区 in 格] == [False, False, False, True]      # 飞龙公爵那时还没放
    assert [再.卡亮着(又亮了, 区) for 区 in 格] == [True, False, False, False]
    assert not 再.卡亮着(又亮了, (770, 497, 820, 592))                          # 卡在画面外面一半


def test_王又亮了就再点_别的灰着不碰(场):
    场.看(刚放完)
    assert 场.看(又亮了, 4.0) == 1 and 场.点 == [(256, 507)]
    assert "野蛮人之王" in 场.话[-1] and "第 2 次" in 场.话[-1]


def test_三格都放得完_刚点完那几秒不重复点(场):
    场.看(刚放完)
    assert 场.看(又亮了, 4.0) == 1 and 场.看(又亮了, 1.0) == 0      # 刚点完画面还没变
    场.看(刚放完)
    assert 场.看(又亮了, 4.0) == 1 and len(场.点) == 2


def test_点了一直没变灰_试两次就停(场):
    场.看(刚放完)
    assert [场.看(又亮了, 4.0) for _ in range(5)] == [1, 1, 0, 0, 0]
    assert sum("没反应" in 话 for 话 in 场.话) == 1


def test_一场最多点五次(场):
    for _ in range(9):
        场.看(刚放完)
        场.看(又亮了, 4.0)
    assert len(场.点) == 5


def test_还没轮到放的不抢着放_等结算时才补(场):
    场.看(刚放完)
    assert 场.看(刚放完, 4.0) == 0                                  # 飞龙公爵亮着，可还没放过：时机由别处定
    assert 场.看(刚放完, 4.0, 没放过的也放=True) == 1
    assert 场.点 == [(439, 507)] and 7 in 场.上下文._本场已释放英雄技能 and "补放" in 场.话[-1]


def test_没上场的_没有清单的_不点(场):
    场.上下文._本场已部署槽位 = set()
    场.看(刚放完)
    assert 场.看(又亮了, 4.0, 没放过的也放=True) == 0
    场.上下文.当前兵栏清单 = None
    assert 场.看(又亮了, 4.0) == 0
    assert 再.再放(SimpleNamespace(), 又亮了, None) == 0 and 场.看(np.zeros((60, 80, 3), np.uint8)) == 0


def test_等结算时会去看_压暗的弹窗画面不点(场):
    场.看(刚放完)
    场.钟.时 += 4
    等待战斗结束并回营任务._英雄卡又亮就再放(场.上下文, (又亮了 * 0.5).astype(np.uint8))
    assert not 场.点
    等待战斗结束并回营任务._英雄卡又亮就再放(场.上下文, 又亮了)
    assert 场.点 == [(256, 507)]
