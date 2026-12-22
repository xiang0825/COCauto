"""rc342 战斗回放：按场次整理截图、封面墙、播放窗，最漂亮的几场不随旧图删。"""
import json
import os
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from 任务流程.主世界打鱼 import 战斗档案
from 应用 import 战斗回放


def _存一场(根, 时间, 秒们=(0, 5, 10, 15)):
    目 = 根 / 战斗档案.过程目录名 / str(时间)
    目.mkdir(parents=True)
    for 秒 in 秒们:
        cv2.imencode(".jpg", np.full((60, 80, 3), 秒 * 10, np.uint8))[1].tofile(str(目 / f"{秒:03d}.jpg"))


def _行(时间, 星=3, 毁=100, 金=1_000_000):
    return {"时间": 时间, "星数": 星, "摧毁率": 毁, "战利品": {"金币": 金, "圣水": 0}, "阵容": "气球兵x24+雷龙x6",
            "丢星": "" if 星 == 3 else "大本营没掉",
            "投放": {"法术_闪电": [2.9, 9.0], "英雄_野蛮人之王": [4.0, 4.0], "兵种_气球兵": [12.1, 14.0],
                   "未匹配攻城器械模板": [13.0, 13.0], "坏的": None}}


@pytest.fixture
def 根(tmp_path):
    for 时间 in (100, 200, 300):
        _存一场(tmp_path, 时间)
    _存一场(tmp_path, 400, 秒们=(0, 5))      # 图太少，不算
    return tmp_path


def test_列出只要还有图的_新的在前_旁白按时间(根):
    场们 = 战斗回放.列出([_行(50), _行(100), _行(200, 0, 45), _行(400)], 根 / 战斗档案.过程目录名)
    assert [场.时间 for 场 in 场们] == [200, 100]
    场 = 场们[1]
    assert (场.抢到, 场.总秒, 场.封面.stem) == (1_000_000, 15, "005")
    assert [场.抢到文字 for 场 in 场们] == ["可抢 100 万", "抢到 100 万"]     # 没打满只能说可抢
    assert [场.旁白(序) for 序 in range(4)] == ["", "放下 闪电法术、野蛮人之王", "", "放下 气球兵、攻城器械"]
    assert 战斗回放.找一场(_行(50), 根 / 战斗档案.过程目录名) is None and 战斗回放.找一场(None) is None


def test_最漂亮的几场不随旧图删(tmp_path, monkeypatch):
    monkeypatch.setattr(战斗档案, "最多过程数", 2)
    monkeypatch.setattr(战斗档案, "最佳另留几场", 1)
    行们 = [_行(1, 3, 100, 9), _行(2, 3, 100, 99), _行(3, 0, 20, 999), _行(4), _行(5)]
    (tmp_path / 战斗档案.文件名).write_text("\n".join(json.dumps(行, ensure_ascii=False) for 行 in 行们), encoding="utf-8")
    for 时间 in (1, 2, 3, 4):
        _存一场(tmp_path, 时间)
    战斗档案._存过程(tmp_path, 5, NS(图=[(0, b"x")]))
    assert sorted(项.name for 项 in (tmp_path / 战斗档案.过程目录名).iterdir()) == ["2", "4", "5"]


@pytest.fixture
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_封面墙_筛选和点开(app, 根):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from 界面.回放 import 回放墙

    墙 = 回放墙(lambda: 战斗回放.列出([_行(100), _行(200, 0, 45), _行(300, 2, 80)], 根 / 战斗档案.过程目录名))
    墙.resize(720, 400)
    墙.show()
    for _ in range(100):      # 封面是一张张补的，电脑忙时会慢；最多等 5 秒
        QTest.qWait(50)
        if len(墙.卡们) == 3 and all(卡.画.有图() for 卡 in 墙.卡们):
            break
    看得见 = lambda: [卡.场.时间 for 卡 in 墙.卡们 if 卡.isVisible()]
    assert 看得见() == [300, 200, 100] and all(卡.画.有图() for 卡 in 墙.卡们)
    墙.筛钮[1].click()
    assert 看得见() == [100]
    QTest.mouseClick(墙.卡们[0], Qt.LeftButton)
    assert 墙.窗 is not None and 墙.窗.场.时间 == 100 and 墙.窗.正在播
    墙.窗.close()
    墙.close()


def test_播放窗_放到头停下_空格暂停_左右翻(app, 根):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from 界面.回放 import 回放窗

    窗 = 回放窗(战斗回放.列出([_行(100)], 根 / 战斗档案.过程目录名)[0])
    窗.show()
    for _ in range(3):
        窗._下一张()
    assert 窗.条.value() == 3 and 窗.正在播 and 窗.钟.text() == "15 / 15 秒"
    窗._下一张()
    assert not 窗.正在播 and 窗.播放钮.text() == "再看一遍"
    窗.播放钮.click()
    assert 窗.条.value() == 0 and 窗.正在播
    QTest.keyClick(窗, Qt.Key_Space)
    assert not 窗.正在播 and 窗.播放钮.text() == "播放"
    QTest.keyClick(窗, Qt.Key_Right)
    assert 窗.条.value() == 1 and "闪电法术" in 窗.旁白.text()
    窗.close()


def test_总览的看回放_只在还有图时出现(app, 根, monkeypatch):
    from 界面.页面_总览 import 总览页

    monkeypatch.setattr(战斗回放, "过程目录", lambda: 根 / 战斗档案.过程目录名)
    页 = 总览页.__new__(总览页)
    页.高光 = NS(全文=lambda: "🏅 3 星 100%")
    显 = []
    页.回放钮 = NS(setVisible=显.append)
    for 项 in (_行(50), None, _行(100)):
        总览页._接回放(页, 项)
    assert 显 == [False, False, True] and 页._回放场.时间 == 100


def test_换页时旧的链接不留在画面上(app):
    from PySide6.QtWidgets import QPushButton
    from 应用 import 任务计划 as 计划
    from 数据库.任务数据库 import 玩家设置
    from 界面.参数表单 import 参数表单

    表单 = 参数表单(lambda *_: None)
    表单.resize(600, 500)
    表单.show()
    页们 = [页 for 页 in 计划.主界面参数表.values() if 页.字段]
    for 页 in 页们:
        表单.显示(页, 玩家设置())
        app.processEvents()
        app.sendPostedEvents(None, 0)
        说明们 = [钮 for 钮 in 表单.findChildren(QPushButton) if 钮.text().endswith("说明") and 钮.isVisible()]
        assert len(说明们) <= 1, 页
    数字 = [件 for 名, 件 in 表单.编辑器.items() if 表单._行[名][4].类型 in ("int", "float")]
    assert all(件.maximumWidth() == 92 for 件 in 数字)
    表单.close()


def test_总览的最强阵容不列打不过停用的():
    from 应用 import 总览数据

    行们 = [{"世界": "主世界", "场次": 61, "评分": 5, "状态": "★ 当前最佳", "名": "甲"},
          {"世界": "主世界", "场次": 3, "评分": 2, "状态": "已早退", "名": "乙"}]
    assert [行["名"] for 行 in 总览数据.阵容榜(行们, "主世界", 连停用的=False)] == ["甲"]
    assert len(总览数据.阵容榜(行们, "主世界")) == 2      # 战绩页照样列出来，写明停用
