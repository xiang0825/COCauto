"""rc341：战报剔掉读错的收益、跟昨天同一时刻比；小窗不把字压扁。"""
import os
import time
from types import SimpleNamespace as NS

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from 应用.战报服务 import 战报服务
from 数据库.任务数据库 import 任务数据库

零点 = time.mktime((2026, 12, 22, 0, 0, 0, 0, 0, -1))
时 = 3600


@pytest.fixture
def 库(tmp_path):
    库 = 任务数据库(str(tmp_path / "库.db"))

    def 写(时刻, 文):
        with 库._获取连接() as 连:
            连.execute("INSERT INTO 任务日志(机器人标志, 日志内容, 记录时间, 下次超时) VALUES(?,?,?,?)", ("r", 文, 时刻, 0))
            连.commit()

    库.写 = 写
    return 库


def _一场(库, 时刻, 金, 圣=100_000, 黑=0):
    库.写(时刻, "战斗结果：胜利；星数：2；摧毁率：72%")
    库.写(时刻 + 10, f"本场资源净变化：金币 {金:+d}，圣水 {圣:+d}，黑油 {黑:+d}")


def test_一场多出上千万是读错_战报也不算(库):
    _一场(库, 零点 + 4 * 时, 500_000)
    _一场(库, 零点 + 5 * 时, 10_996_614)      # 12/22 04:37 真实读错的一场
    _一场(库, 零点 + 6 * 时, 364_118, 4_791_139, -53_601)   # 夹着花黑油的一场，总览也不算
    今 = 战报服务(库).生成战报(当前时间=零点 + 8 * 时).今日
    assert (今.总场次, 今.总掠夺金币) == (3, 500_000)


def test_跟昨天同一时刻比_不拿半天比一整天(库):
    _一场(库, 零点 - 20 * 时, 300_000)     # 昨天 04 点
    _一场(库, 零点 - 2 * 时, 900_000)      # 昨天 22 点
    _一场(库, 零点 + 3 * 时, 400_000)
    结 = 战报服务(库).生成战报(当前时间=零点 + 8 * 时)
    assert (结.昨日.总掠夺金币, 结.昨日此时.总掠夺金币) == (1_200_000, 300_000)
    from PySide6.QtWidgets import QApplication
    from 界面.主题 import 按名称取配色
    from 界面.方案A部件 import 战报面板

    QApplication.instance() or QApplication([])
    板 = 战报面板(库, 按名称取配色("浅色"))
    板.显示(结)
    assert 板.单元["总掠夺金币"][1].text().startswith("昨天这时") and "↑" in 板.单元["总掠夺金币"][1].text()
    assert [项.小时 for 项 in 板.曲线._项][-1] == 8     # 还没到的钟点不画线


def test_托管那一行只留要紧的():
    from 界面.页面_运行 import 格式化托管账本摘要

    现在 = time.time()
    档 = {"进行中项目": {"a": {"世界": "主世界", "类别": "英雄", "名称": "大守护者", "预计完成时间戳": 现在 + 3900}},
         "最近决策": {"时刻": "15:22", "摘要": "进行中1项(最早完工:主世界大守护者(剩1小时5分钟))｜未到点不重复(8项)：主世界清障碍：距上次(10:43)｜本轮到点执行：主世界研究所"}}
    行, 详 = 格式化托管账本摘要(档)
    assert 行.startswith("在升 1 项 · 最早完工：大守护者，剩") and 行.endswith("这一轮：主世界研究所")
    assert "未到点" not in 行 and "未到点不重复" in 详


def test_小窗里战绩页能往下滚(monkeypatch):
    from PySide6.QtWidgets import QApplication, QScrollArea, QWidget
    from 界面 import 页面_战绩
    from 界面.主题 import 按名称取配色

    app = QApplication.instance() or QApplication([])
    def 高页(*_, **__):
        件 = QWidget()
        件.setMinimumHeight(700)
        件.刷新 = lambda: None
        return 件
    for 名 in ("战报面板", "学习页"):
        monkeypatch.setattr(页面_战绩, 名, 高页)
    monkeypatch.setattr(页面_战绩, "徽章墙页", lambda *_: QWidget())   # 它自己带滚动
    页 = 页面_战绩.战绩页(NS(控制器=NS(数据库=None), 配色=按名称取配色("浅色")))
    页.resize(700, 400)
    页.show()
    app.processEvents()
    for 序 in (0, 1):
        页.切到(序)
        app.processEvents()
        框 = 页.栈.widget(序)
        assert isinstance(框, QScrollArea) and 框.widget().height() >= 700
        assert 框.viewport().height() < 700, "窗口没缩小，测不出来"
    页.close()
