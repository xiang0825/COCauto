"""rc399：新号 12/26 从 07:23 卡到中午（菜单只剩三样认不出、部落城堡没重建），副号夜世界有空营位出不了战。"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

from 任务流程.夜世界 import 补满兵营
from 任务流程.夜世界.夜世界打鱼 import 打开进攻页面任务 as 面板
from 任务流程.建筑升级 import 重建城堡
from 任务流程.建筑升级.升级普通建筑 import 升级普通建筑任务, 看起来像建筑
from 任务流程.建筑升级.寻找建筑 import 寻找建筑

图夹 = Path(__file__).parent / "fixtures"


def _图(名):
    return cv2.imdecode(np.frombuffer((图夹 / 名).read_bytes(), np.uint8), cv2.IMREAD_COLOR)


def _项(字, x, y, 宽=60, 高=20):
    return [[[x - 宽 / 2, y - 高 / 2], [x + 宽 / 2, y - 高 / 2], [x + 宽 / 2, y + 高 / 2], [x - 宽 / 2, y + 高 / 2]], 字, 0.9]


# ------------------------------------------------------------ 菜单只剩「建议升级」几样
@pytest.mark.parametrize("字们, 开着", [
    (["建纳和英雄", "X", "建议升级", "10000", "大本营", "25000", "建筑工人小屋", "2/2"], True),       # 12/26 3 本号实机读到的
    (["建筑和英雄", "大本营", "建议升级", "建筑工人小屋", "1/2"], True),
    (["建议升级", "兵营", "其他升级"], True),
    (["建议升级", "大本营"], False), (["升级中", "兵营"], False), (["建筑和英雄"], False), ([], False),
])
def test_菜单短到没有其他升级_也认得开着(字们, 开着):
    找 = 寻找建筑.__new__(寻找建筑)
    找.执行OCR识别 = lambda 区域: [_项(字, 700, 50 + 30 * 序) for 序, 字 in enumerate(字们)]
    assert 找._建筑升级面板已打开() is 开着


@pytest.mark.parametrize("字, 像", [("1/2", False), ("2/2", False), ("1／1", False), ("500", False), ("回新", False), ("大本营", True), ("建筑工人小屋", True)])
def test_底下的工人数不是建筑(字, 像):
    assert 看起来像建筑(字) is 像


# ------------------------------------------------------------ 重建部落城堡
重建字 = [("重建部落城堡", 400, 40, 100, 20), ("解锁部落", 258, 281, 70, 20), ("获取免费军队增援！", 215, 329, 120, 16),
        ("新", 452, 349, 12, 12), ("重建部落城堡可解锁每日胜利之星", 543, 400, 200, 16), ("10000", 540, 506, 78, 24)]


def _重建任务(图, 字们=重建字, 名="部落城堡"):
    务 = 升级普通建筑任务.__new__(升级普通建筑任务)
    务.要升级的建筑 = 名
    务.上下文 = NS(op=NS(获取屏幕图像cv=lambda *a, **k: 图.copy()))
    务.执行OCR识别 = lambda 区域: [_项(*项) for 项 in 字们]
    return 务


def test_重建窗认得_点圣水按钮():
    是, 点, 说 = _重建任务(_图("rebuild_clan_castle_rc399.jpg"))._识别直接升级确认弹窗()
    assert 是 and 点 == (540, 506) and "10000 圣水" in 说


def test_只在要建城堡时才认_别的建筑照旧():
    assert _重建任务(_图("rebuild_clan_castle_rc399.jpg"), 名="兵营")._识别直接升级确认弹窗() == (False, None, "")


def test_标成宝石或价钱发红_都不点():
    图 = _图("rebuild_clan_castle_rc399.jpg")
    绿 = 图.copy()
    绿[486:530, 578:620] = 图[540, 520]                              # 紫色圣水换成按钮的绿：可能是宝石
    是, 点, _ = _重建任务(绿)._识别直接升级确认弹窗()
    assert 是 and 点 is None
    红 = 图.copy()
    字块 = 红[494:518, 501:579]
    字块[字块.min(axis=2) > 200] = (100, 100, 255)
    assert _重建任务(红)._识别直接升级确认弹窗()[1] is None
    assert 重建城堡.重建按钮(图, [])[0] is False


@pytest.mark.parametrize("多, 点", [(("圣水不足，用宝石补足", 400, 300, 120, 20), None), (("RM 4.90", 600, 300, 60, 20), None), (("3时", 700, 90, 30, 14), (540, 506))])
def test_叠着要宝石要钱的窗就不点(多, 点):
    assert _重建任务(_图("rebuild_clan_castle_rc399.jpg"), [*重建字, 多])._识别直接升级确认弹窗()[1] == 点


def test_价钱写成有逗号也认得():
    字们 = [(字.replace("10000", "10,000"), *余) for 字, *余 in 重建字]
    assert _重建任务(_图("rebuild_clan_castle_rc399.jpg"), 字们)._识别直接升级确认弹窗()[1] == (540, 506)


@pytest.mark.parametrize("多, 拦", [([], False), ([("限时礼包免费", 400, 200, 90, 20)], True), ([("US$4.99", 400, 200, 90, 20)], True)])
def test_礼包护栏放过重建窗_别的照拦(多, 拦):
    from 任务流程.基础任务框架 import 任务上下文

    上 = 任务上下文.__new__(任务上下文)
    上.获取OCR引擎 = lambda: lambda 图, use_cls=False: ([_项(*项) for 项 in [*重建字, *多]], None)
    assert 上._检测无宝石商店危险页(np.zeros((600, 800, 3), np.uint8), 强制=True)[0] is 拦


# ------------------------------------------------------------ 夜世界空营位
class _夜:
    """最少的一台假模拟器：点「编辑军队」换成选军队窗，点一张兵卡就满，点叉回主页。"""

    def __init__(self, 点了会满=True, 开得了=True):
        self.页, self.点们, self.说, self.点了会满, self.开得了 = "面板", [], [], 点了会满, 开得了
        self.上下文 = NS(op=NS(获取屏幕图像cv=lambda *a, **k: self.画()), 置脚本状态=lambda 文, *a: self.说.append(文),
                      点击已确认安全按钮=self.点, 脚本延时=lambda 毫秒: None)

    def 画(self):
        return _图({"面板": "night_empty_camp_panel_rc399.jpg", "缺": "night_pick_army_gap_rc399.jpg",
                   "满": "night_pick_army_full_rc399.jpg"}[self.页])

    def 点(self, x, y, 延时=0):
        self.点们.append((x, y))
        if self.页 == "面板" and self.开得了:
            self.页 = "缺"
        elif (x, y) == 补满兵营.关闭X:
            self.关了 = True
        elif self.页 == "缺" and self.点了会满:
            self.页 = "满"
        return True

    def 执行OCR识别(self, 区域):
        全 = {"面板": [("训练部队后再发起进攻！", 297, 259), ("编辑军队", 278, 474)]}.get(
            self.页, [("选择军队", 400, 90), ("10", 161, 432), ("9", 224, 432), ("6", 288, 432), ("10", 161, 518)])
        return [_项(字, x - 区域[0], y - 区域[1], 12, 12) for 字, x, y in 全 if 区域[0] <= x <= 区域[2] and 区域[1] <= y <= 区域[3]]


def test_空营位点一个最高级的兵就补满():
    夜 = _夜()
    assert 补满兵营.缺兵(夜) and 补满兵营.补满(夜)
    assert 夜.点们 == [(278, 474), (178, 411), 补满兵营.关闭X] and "补了 1 个空位，都满了" in 夜.说[-1]


def test_点不满就收手_不会一直点():
    夜 = _夜(点了会满=False)
    assert not 补满兵营.补满(夜) and 夜.关了 and len(夜.点们) == 补满兵营.最多点几下 + 2
    没开 = _夜(开得了=False)
    assert not 补满兵营.补满(没开) and len(没开.点们) == 1


def test_兵都满的面板_不多认字():
    图 = _图("night_empty_camp_panel_rc399.jpg")
    左, 上, 右, 下 = 补满兵营.叹号区
    图[上:下, 左:右] = 图[300, 480]
    任 = NS(上下文=NS(op=NS(获取屏幕图像cv=lambda *a, **k: 图)), 执行OCR识别=lambda 区域: pytest.fail("不用认字"))
    assert 补满兵营.缺兵(任) is False


@pytest.mark.parametrize("缺, 补, 再开, 能打", [(False, None, None, True), (True, True, True, True), (True, True, False, False), (True, False, True, False), (True, "坏", True, False)])
def test_补好才去找对手_补不了就回主页(monkeypatch, 缺, 补, 再开, 能打):
    from 任务流程.日常 import 面板工具

    关 = []
    monkeypatch.setattr(补满兵营, "缺兵", lambda 任: 缺)
    monkeypatch.setattr(补满兵营, "补满", lambda 任: 补 if 补 != "坏" else 1 / 0)
    monkeypatch.setattr(面板工具, "关到主页", lambda 上, 最多=2, *, 允许夜世界=False: 关.append(允许夜世界) or True)
    任 = 面板.打开进攻页面.__new__(面板.打开进攻页面)
    任.上下文 = NS(点击=lambda *a: True)
    任.是否出现开始进攻 = lambda: 再开
    assert 任._兵营有空位就补() is 能打
    # 补不了：认得夜世界主页地关窗，再记成「这会儿打不了」，十分钟后再来，不进待命
    assert 关 == ([] if 能打 else [True]) and getattr(任.上下文, "_夜世界没匹配到", False) is (not 能打)


def test_补到一半窗不见了_不再乱点():
    夜 = _夜()
    画 = 夜.画
    夜.画 = lambda: 画() if 夜.页 == "面板" else np.full((600, 800, 3), (40, 200, 90), np.uint8)       # 断线、别的窗：满屏都是彩色
    assert not 补满兵营.补满(夜) and 夜.点们 == [(278, 474)]


def test_星星那条路补不了兵也不进待命(monkeypatch):
    from 任务流程.日常 import 夜世界星星
    from 线程 import 自动化机器人 as 机器

    等, 说 = [], []
    上 = NS(页面恢复失败=False, 置脚本状态=lambda 文, *a: 说.append(文), 请求任务计划等待=lambda 秒, 因: 等.append(秒))

    def 打一场():
        上._夜世界没匹配到 = True
        return "失败"

    monkeypatch.setattr(夜世界星星, "夜世界星星任务", lambda 上: NS(今日已完成=lambda: False, 打一场=打一场))
    monkeypatch.setattr("任务流程.世界跳转.到夜世界任务.到夜世界任务", lambda 上: NS(执行=lambda: True))
    monkeypatch.setattr(机器, "到夜世界任务", lambda 上: NS(执行=lambda: True), raising=False)
    人 = 机器.自动化机器人.__new__(机器.自动化机器人)
    import threading

    人.停止事件 = threading.Event()
    人._断线时恢复游戏连接 = lambda *a: True
    人._执行夜世界内政与发育 = lambda *a, **k: None
    人._连续确认夜世界主页 = lambda *a: True
    assert 人._执行夜世界星星计划(上, None) and 等 == [600] and not 上.页面恢复失败
