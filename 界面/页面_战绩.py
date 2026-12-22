"""战绩页：今天打得怎么样、哪套阵容最强、程序在研究什么、战斗回放、拿到哪些徽章。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QStackedWidget,
    QVBoxLayout, QWidget,
)

from 应用 import 总览数据
from 界面.小工具 import 学习页
from 界面.回放 import 回放墙
from 界面.研究 import 研究墙
from 界面.方案A部件 import 战报面板
from 界面.组件 import 卡片, 标签, 横排, 竖滚动
from 界面.页面_总览 import 大数, 细进度条


class _徽章卡(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("徽章卡")
        横 = QHBoxLayout(self)
        横.setContentsMargins(14, 12, 14, 12)
        横.setSpacing(12)
        self.图标 = QLabel()
        self.图标.setObjectName("徽章图标")
        self.图标.setFixedWidth(40)
        self.图标.setAlignment(Qt.AlignCenter)
        横.addWidget(self.图标)
        竖 = QVBoxLayout()
        竖.setSpacing(4)
        self.名 = 标签("", "徽章名")
        self.值 = 标签("", "弱")
        self.说明 = 标签("", "弱", 换行=True)
        self.条 = 细进度条(5)
        竖.addLayout(横排(self.名, None, self.值))
        竖.addWidget(self.说明)
        竖.addWidget(self.条)
        横.addLayout(竖, 1)

    def 写(self, 章: 总览数据.徽章, 色):
        self.图标.setText(章.图标)
        self.名.setText(章.名称)
        self.说明.setText(章.说明)
        self.值.setText("拿到了" if 章.达成 else f"{大数(int(章.现在值))} / {大数(int(章.目标))}")
        self.条.上色(色.强调 if 章.达成 else 色.弱文字, 色.卡片描边)
        self.条.占比(章.进度)
        if self.property("done") != 章.达成:
            self.setProperty("done", 章.达成)   # 样式表按它换边框；Qt 的属性选择器不认中文名
            for 件 in (self, self.图标, self.名):
                件.style().unpolish(件)
                件.style().polish(件)


class 徽章墙页(QWidget):
    def __init__(self, 上下文):
        super().__init__()
        self.上下文 = 上下文
        外层 = QVBoxLayout(self)
        外层.setContentsMargins(0, 0, 0, 0)
        滚动 = QScrollArea()
        滚动.setWidgetResizable(True)
        滚动.setFrameShape(QFrame.NoFrame)
        滚动.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        内容 = QWidget()
        self._布局 = QVBoxLayout(内容)
        self._布局.setContentsMargins(0, 0, 8, 0)
        self._布局.setSpacing(10)
        滚动.setWidget(内容)
        外层.addWidget(滚动)
        self.标题, self._格, self.卡们 = {}, {}, {True: [], False: []}
        for 今日, 字 in ((True, "今天的"), (False, "一直攒着的")):
            self.标题[今日] = 标签(字, "次要")
            格 = QGridLayout()
            格.setSpacing(10)
            格.setColumnStretch(0, 1)
            格.setColumnStretch(1, 1)
            self._格[今日] = 格
            self._布局.addWidget(self.标题[今日])
            self._布局.addLayout(格)
        self._布局.addStretch(1)

    def showEvent(self, 事件):
        super().showEvent(事件)
        self.刷新()

    def 刷新(self):
        from 模块 import 账号档案

        墙 = 总览数据.徽章墙(总览数据.读取战斗(), self.上下文.控制器.今日概况().今日, 账号档案.读取最新())
        for 今日 in (True, False):
            章们 = [章 for 章 in 墙 if 章.今日 == 今日]
            卡们 = self.卡们[今日]
            while len(卡们) < len(章们):
                卡 = _徽章卡()
                self._格[今日].addWidget(卡, len(卡们) // 2, len(卡们) % 2)
                卡们.append(卡)
            for 序, 卡 in enumerate(卡们):
                卡.setVisible(序 < len(章们))
                if 序 < len(章们):
                    卡.写(章们[序], self.上下文.配色)
            得 = sum(章.达成 for 章 in 章们)
            self.标题[今日].setText(f"{'今天的' if 今日 else '一直攒着的'}　{得} / {len(章们)}")


class 战绩页(QWidget):
    def __init__(self, 上下文):
        super().__init__()
        self.上下文 = 上下文
        外层 = QVBoxLayout(self)
        外层.setContentsMargins(14, 14, 14, 14)
        卡 = 卡片(边距=18)
        外层.addWidget(卡)
        self.战报 = 战报面板(上下文.控制器.数据库, 上下文.配色)
        self.阵容 = 学习页(上下文.控制器)
        self.徽章 = 徽章墙页(上下文)
        self.研究 = 研究墙(上下文)
        self.回放 = 回放墙()
        self.栈 = QStackedWidget()
        self._组 = QButtonGroup(self)
        self.按钮: dict[str, QPushButton] = {}
        for 序, (名, 页) in enumerate((
                ("今天", self.战报), ("阵容", self.阵容), ("研究", self.研究), ("回放", self.回放), ("徽章", self.徽章))):
            钮 = QPushButton(名)
            钮.setObjectName("分段")
            钮.setCheckable(True)
            钮.setCursor(Qt.PointingHandCursor)
            钮.clicked.connect(lambda _=False, 序=序: self.切到(序))
            self._组.addButton(钮, 序)
            self.按钮[名] = 钮
            self.栈.addWidget(页 if 页 in (self.徽章, self.回放) else 竖滚动(页))
        卡.布局.addLayout(横排(标签("战绩", "页标题"), None, *self.按钮.values(), 间距=6))
        卡.布局.addWidget(self.栈, 1)
        self.按钮["今天"].setChecked(True)

    def 切到(self, 序: int):
        self.栈.setCurrentIndex(序)
        self._组.button(序).setChecked(True)
        if 序 == 0:
            self.战报.刷新()

    def showEvent(self, 事件):
        super().showEvent(事件)
        if self.栈.currentIndex() == 0:
            self.战报.刷新()

    def 应用配色(self, 色):
        self.战报._配色 = 色
        if self.isVisible():
            self.切到(self.栈.currentIndex())
