"""rc400：夜世界阵容真的换（「编辑军队」窗），没换成的场次不拿去比阵容；以前的战绩记错了名字，从零算起。"""
from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

from 任务流程.夜世界 import 夜世界配兵 as 配, 补满兵营 as 营
from 数据库.任务数据库 import 任务数据库
from 模块.学习 import 配兵探索

图夹 = Path(__file__).parent / "fixtures"


def _图(名):
    return cv2.imdecode(np.frombuffer((图夹 / 名).read_bytes(), np.uint8), cv2.IMREAD_COLOR)


满图, 缺图 = _图("night_pick_army_full_rc399.jpg"), _图("night_pick_army_gap_rc399.jpg")
名在 = {点: 名 for 名, 点 in 配.兵在哪.items()}


class _窗:
    """假的选军队窗：点减号拿掉那一格，点兵卡放进第一个空格。五个首发、一个预备（16 本号那样）。"""

    槽 = [0, 1, 2, 3, 4, 6]

    def __init__(self, 点得动=True, 少点=0, 锁着=()):
        self.兵 = {i: "旧兵" for i in self.槽}
        self.点得动, self.少点, self.开着, self.点们, self.说, self.锁着 = 点得动, 少点, True, [], [], 锁着
        self.上下文 = NS(op=NS(获取屏幕图像cv=lambda *a, **k: self.画()), 置脚本状态=lambda 文, *a: self.说.append(文),
                      点击已确认安全按钮=self.点)

    def 画(self):
        if not self.开着:
            return np.zeros((600, 800, 3), np.uint8)
        图 = 满图.copy()
        if len(self.兵) < len(self.槽):
            for 名, (x, y) in 配.兵在哪.items():
                图[y - 28:y + 16, x - 24:x + 24] = (90, 90, 90) if 名 in self.锁着 else (200, 120, 40)
        for i, x in enumerate(配.减号x):
            if i not in self.兵:
                图[配.减号y - 10:配.减号y + 11, x - 12:x + 13] = (150, 180, 190)
        return 图

    def 点(self, x, y, 延时=0):
        self.点们.append((x, y))
        if (x, y) in [(号, 配.减号y) for 号 in 配.减号x]:
            self.兵.pop(配.减号x.index(x), None)
        elif (x, y) in 名在 and self.点得动 and 名在[(x, y)] not in self.锁着:
            if self.少点:
                self.少点 -= 1                                  # 动画还没完，这一下没点上
                return True
            空 = next((i for i in self.槽 if i not in self.兵), None)
            if 空 is not None:
                self.兵[空] = 名在[(x, y)]
        return True

    def 执行OCR识别(self, 区域):
        return []


def test_实机那张图数得出六个营位():
    assert [x for x, _ in 配.装着兵的营位(满图)] == [200, 266, 331, 396, 461, 621]
    assert [x for x, _ in 配.装着兵的营位(缺图)] == [200, 266, 331, 396, 621]
    assert 营.能点的兵(满图) == []
    # 这个号解锁了八种；加农炮战车是铁灰色、暗夜女巫偏暗，rc400 把它们当成没解锁
    assert {名在[点] for 点 in 营.能点的兵(缺图)} == {
        "狂暴野蛮人", "隐秘弓箭手", "巨人拳击手", "异变亡灵", "炸弹兵", "飞龙宝宝", "加农炮战车", "暗夜女巫"}


@pytest.mark.parametrize("阵容", ["暗夜女巫巨人", "纯飞龙宝宝", "加农炮战车巨人", "暗夜女巫推进"])
def test_清空再照阵容点满(阵容):
    窗 = _窗()
    assert 配.换成(窗, 阵容)
    assert list(窗.兵.values()) == 配.规划夜世界营地分配(阵容, 6)


def test_有一下没点上_也会补满():
    窗 = _窗(少点=2)
    assert 配.换成(窗, "暗夜女巫巨人") and list(窗.兵.values()) == ["巨人拳击手"] * 2 + ["暗夜女巫"] * 4      # 个数也不能错


def test_有还没解锁的兵_拆一个就停手():
    窗 = _窗(锁着=("暗夜女巫",))
    assert 配.换成(窗, "暗夜女巫巨人") is None and len(窗.兵) == 5 and "暗夜女巫点不动" in 窗.说[-1]
    assert 营.点满(窗) == 1 and len(窗.兵) == 6


def test_档案里早就解锁了却看成灰的_不记成配不出():
    档 = NS(某类=lambda 类, 村=None: [NS(名称="暗夜女巫", 等级=20)])
    窗 = _窗(锁着=("暗夜女巫",))
    assert 配.换成(窗, "暗夜女巫巨人", 档) is False and "早就解锁" in 窗.说[-1]      # False＝下次再试；None 才会歇三天


def test_以前看错记下的配不出_不算数(tmp_path):
    库, 名 = 任务数据库(str(tmp_path / "t.db")), "加农炮战车巨人"
    状态 = 配兵探索.读取探索状态(库)
    for _ in range(2):
        配兵探索.记录配不出(状态, "夜世界", 名)
        配兵探索.记录配不出(状态, "主世界", 名)
    assert 配兵探索.配不出的阵容(状态, "夜世界") == set() and 配兵探索.配不出的阵容(状态, "主世界") == {名}
    配兵探索.记夜世界配不出(库, 名)
    assert 配兵探索.配不出的阵容(配兵探索.读取探索状态(库), "夜世界") == {名}


def test_点不动或窗不见了_就算没换成():
    assert not 配.换成(_窗(点得动=False), "纯飞龙宝宝")
    关着 = _窗()
    关着.开着 = False
    assert not 配.换成(关着, "纯飞龙宝宝") and 关着.点们 == []


def test_等级大半对不上就是格子挪了_不照旧位置点(monkeypatch):
    级 = {"狂暴野蛮人": 10, "巨人拳击手": 9, "飞龙宝宝": 8, "暗夜女巫": 9}
    档 = NS(某类=lambda 类, 村=None: [NS(名称=名, 等级=几) for 名, 几 in 级.items()])

    def 看到(**改):
        monkeypatch.setattr(营, "卡片等级", lambda 任: {配.兵在哪[名]: 改.get(名, 几) for 名, 几 in 级.items()})
        窗 = _窗()
        return 配.换成(窗, "纯飞龙宝宝", 档), 窗

    assert 看到()[0] and 看到(飞龙宝宝=9)[0]                                    # 刚升一级，档案还没更新
    assert 看到(狂暴野蛮人=1)[0]                                                # 一个认错字不算
    成, 窗 = 看到(狂暴野蛮人=3, 巨人拳击手=2, 飞龙宝宝=20)
    assert not 成 and 窗.点们 == [] and "不乱点" in 窗.说[-1]


def test_兵卡等级照位置对上():
    """16 本号实机认到的字（12/26）：图标上的「i」、上面那排的等级都不算。"""
    字们 = [("10", 160, 434), ("i", 200, 385), ("10", 160, 519), ("10", 224, 519), ("9", 350, 519), ("35", 95, 432)]

    def 认(区域):
        return [[[[x - 区域[0] - 6, y - 区域[1] - 6], [x - 区域[0] + 6, y - 区域[1] - 6], [x - 区域[0] + 6, y - 区域[1] + 6],
                  [x - 区域[0] - 6, y - 区域[1] + 6]], 字, 0.9] for 字, x, y in 字们 if 区域[1] <= y <= 区域[3]]

    级 = 营.卡片等级(NS(执行OCR识别=认))
    assert {名: 级.get(点) for 名, 点 in 配.兵在哪.items() if 点 in 级} == {"狂暴野蛮人": 10, "隐秘弓箭手": 10, "异变亡灵": 10, "暗夜女巫": 9}


class _库:
    def __init__(self):
        self.态 = {}

    def 获取最新完整状态(self):
        return NS(状态数据=self.态)

    def 更新状态(self, 键, 值):
        self.态[键] = 值


@pytest.fixture
def 库(monkeypatch):
    monkeypatch.setattr(配兵探索, "当前账号标签", lambda 数据库=None: "甲")
    return _库()


def test_第一次真的换成_旧战绩从零算起但留着(库):
    态 = {}
    for _ in range(5):
        配兵探索.记录阵容战果(态, "夜世界", "纯飞龙宝宝", 星数=3, 摧毁率=100.0)
        配兵探索.记录阵容战果(态, "主世界", "纯飞龙闪电", 星数=2, 摧毁率=70.0)
    配兵探索.保存探索状态(库, 态)
    配兵探索.记夜世界游戏里是(库, "")                                                   # 没换成：不动战绩
    assert 配兵探索.读取探索状态(库)["夜世界"]["阵容统计"]["纯飞龙宝宝"]["场次"] == 5
    配兵探索.记夜世界游戏里是(库, "暗夜女巫巨人")
    新 = 配兵探索.读取探索状态(库)
    assert 新["夜世界"]["阵容统计"] == {} and 新["夜世界"]["没换成时记的"]["阵容统计"]["纯飞龙宝宝"]["场次"] == 5
    assert 新["主世界"]["阵容统计"]["纯飞龙闪电"]["场次"] == 5
    assert 配兵探索.夜世界游戏里是(库) == "暗夜女巫巨人"
    配兵探索.记录阵容战果(新, "夜世界", "暗夜女巫巨人", 星数=4, 摧毁率=150.0)
    配兵探索.保存探索状态(库, 新)
    配兵探索.记夜世界游戏里是(库, "纯飞龙宝宝")
    assert 配兵探索.读取探索状态(库)["夜世界"]["阵容统计"]["暗夜女巫巨人"]["场次"] == 1          # 只清那一次
    assert 配兵探索.夜世界游戏里是(库, 现在=time.time() + 25 * 3600) == ""                   # 隔一天重新核对


@pytest.mark.parametrize("标题, 开了", [("选择军队", True), ("選擇軍隊", True), ("强化军队", False), ("", False)])
def test_只认选择军队的窗_强化军队要药水不碰(标题, 开了):
    点 = []

    def 认(区域):
        字们 = [("强化军队", 270, 460), ("编辑军队", 278, 474)] if not 点 else [(标题, 400, 90)] if 标题 else []
        return [[[[x - 区域[0], y - 区域[1]]] * 4, 字, 0.9] for 字, x, y in 字们 if 区域[0] <= x <= 区域[2] and 区域[1] <= y <= 区域[3]]

    任 = NS(执行OCR识别=认, 上下文=NS(点击已确认安全按钮=lambda x, y, 延时=0: 点.append((x, y)) or True, 置脚本状态=lambda *a: None))
    assert 营.打开编辑军队(任) is 开了 and 点 == [(278, 474)]


def test_第一次换成以后_没名字的旧记录不会盖回来(库):
    别人的 = {}
    配兵探索.记录阵容战果(别人的, "主世界", "纯飞龙闪电", 星数=2, 摧毁率=70.0)
    配兵探索.记夜世界游戏里是(库, "纯飞龙宝宝")
    库.态["日常任务记录"][配兵探索.任务键]["账号"][配兵探索.未知账号] = 别人的
    assert 配兵探索.夜世界游戏里是(库) == "纯飞龙宝宝"


def test_没解锁的那套_马上换别的():
    from unittest.mock import patch

    库 = _库()
    with patch.object(配兵探索, "当前账号标签", lambda 数据库=None: "甲"):
        配兵探索.记夜世界配不出(库, "纯飞龙宝宝")
        assert 配兵探索.选择当前阵容(配兵探索.读取探索状态(库), "夜世界", ["纯飞龙宝宝", "狂暴野蛮人速推"])["阵容名"] == "狂暴野蛮人速推"


@pytest.mark.parametrize("换得成", [True, False, None, "坏"])
def test_换成才照它记战绩(monkeypatch, 库, 换得成):
    from 任务流程.夜世界.夜世界打鱼 import 打开进攻页面任务 as 面
    from 任务流程.日常 import 面板工具

    monkeypatch.setattr(面.打开进攻页面, "_读取当前页面名称", lambda self: "夜世界主页")
    monkeypatch.setattr(面.打开进攻页面, "是否出现开始进攻", lambda self: True)
    monkeypatch.setattr(营, "打开编辑军队", lambda 任: True)
    补 = []
    monkeypatch.setattr(营, "点满", lambda 任: 补.append(1) or 0)                      # 本来就满：补了 0 个
    monkeypatch.setattr(配, "换成", lambda 任, 名, 档: 换得成 if 换得成 != "坏" else 1 / 0)
    monkeypatch.setattr(面板工具, "关到主页", lambda 上, 最多=3, *, 允许夜世界=False: 允许夜世界)
    配兵探索.记夜世界游戏里是(库, "以前的")
    上 = NS(数据库=库, 点击=lambda *a: True, 置脚本状态=lambda *a: None, _夜世界当前配兵阵容="以前的", 停止事件=None)
    assert 配.换夜世界阵容(上, "纯飞龙宝宝") is (换得成 is True)
    # 拆到一半没换成、出错：都要补满一次；游戏里是哪套也不能还记着以前的
    assert 上._夜世界当前配兵阵容 == ("纯飞龙宝宝" if 换得成 is True else "") and len(补) == (1 if 换得成 is True else 2)
    assert 配兵探索.夜世界游戏里是(库) == ("纯飞龙宝宝" if 换得成 is True else "")
    assert 配兵探索.配不出的阵容(配兵探索.读取探索状态(库), "夜世界") == ({"纯飞龙宝宝"} if 换得成 is None else set())
    if 换得成 is True:                                                                # 已经是这套：不再开窗
        monkeypatch.setattr(营, "打开编辑军队", lambda 任: pytest.fail("不用再开"))
        上._夜世界当前配兵阵容 = ""
        assert 配.换夜世界阵容(上, "纯飞龙宝宝") and 上._夜世界当前配兵阵容 == "纯飞龙宝宝"


def test_关窗时出错_不当成回了主页(monkeypatch, 库):
    from 任务流程.夜世界.夜世界打鱼 import 打开进攻页面任务 as 面
    from 任务流程.日常 import 面板工具

    monkeypatch.setattr(面.打开进攻页面, "_读取当前页面名称", lambda self: "夜世界主页")
    monkeypatch.setattr(面.打开进攻页面, "是否出现开始进攻", lambda self: False)
    monkeypatch.setattr(面板工具, "关到主页", lambda *a, **k: 1 / 0)
    上 = NS(数据库=库, 点击=lambda *a: True, 置脚本状态=lambda *a: None, 页面恢复失败=False, 停止事件=None)
    assert 配.换夜世界阵容(上, "纯飞龙宝宝") is False and 上.页面恢复失败


def test_收不回主页就别往下打(monkeypatch, 库):
    from 线程 import 自动化机器人 as 机器

    人 = 机器.自动化机器人.__new__(机器.自动化机器人)
    monkeypatch.setattr(机器.自动化机器人, "设置", NS(是否自适应调整配兵=True))
    上 = NS(数据库=库, 置脚本状态=lambda *a: None, 页面恢复失败=False)
    monkeypatch.setattr(配, "换夜世界阵容", lambda 上下文, 名, 档=None: setattr(上下文, "页面恢复失败", True))
    assert 人._夜世界照学习换兵(上) is False
    monkeypatch.setattr(机器.自动化机器人, "设置", NS(是否自适应调整配兵=False))
    assert 人._夜世界照学习换兵(上) is True
