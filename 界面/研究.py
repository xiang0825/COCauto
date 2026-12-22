"""战绩页「研究」：程序在比什么、谁领先、还差几场出结果。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from 应用 import 总览数据, 研究进展
from 界面.组件 import 标签
from 界面.页面_总览 import 细进度条


class _选手行(QWidget):
    def __init__(self):
        super().__init__()
        格 = QGridLayout(self)
        格.setContentsMargins(0, 0, 0, 0)
        格.setHorizontalSpacing(10)
        格.setVerticalSpacing(4)
        格.setColumnStretch(0, 1)
        self.名, self.值 = 标签(""), 标签("", "弱")
        self.条 = 细进度条(6)
        格.addWidget(self.名, 0, 0)
        格.addWidget(self.值, 0, 1, Qt.AlignRight)
        格.addWidget(self.条, 1, 0, 1, 2)

    def 写(self, 手: 研究进展.选手, 色):
        self.名.setText(("🏆 " if 手.领先 else "") + 手.名称)
        if 手.还差:
            总 = 手.场次 + 手.还差
            self.值.setText(f"打了 {手.场次} / {总} 场")
            self.条.上色(色.弱文字, 色.卡片描边)
            self.条.占比(手.场次 / 总)
        else:
            self.值.setText(f"平均摧毁 {手.平均:.0f}% · {手.场次} 场")
            self.条.上色(色.强调 if 手.领先 else 色.次要文字, 色.卡片描边)
            self.条.占比(手.平均 / 100)


class _实验卡(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("徽章卡")
        外 = QHBoxLayout(self)
        外.setContentsMargins(14, 12, 14, 12)
        外.setSpacing(12)
        self.图标 = QLabel()
        self.图标.setObjectName("徽章图标")
        self.图标.setFixedWidth(40)
        self.图标.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        外.addWidget(self.图标)
        self.竖 = QVBoxLayout()
        self.竖.setSpacing(8)
        self.题, self.问 = 标签("", "徽章名"), 标签("", "弱", 换行=True)
        self.结论 = 标签("", "次要", 换行=True)
        self.行们: list[_选手行] = []
        self.竖.addWidget(self.题)
        self.竖.addWidget(self.问)
        self.竖.addWidget(self.结论)
        外.addLayout(self.竖, 1)

    def 写(self, 项: 研究进展.实验, 色):
        self.图标.setText(项.图标)
        self.题.setText(项.标题)
        self.问.setText(项.问题)
        self.结论.setText(项.结论)
        while len(self.行们) < len(项.选手们):
            行 = _选手行()
            self.竖.insertWidget(self.竖.count() - 1, 行)
            self.行们.append(行)
        for 序, 行 in enumerate(self.行们):
            行.setVisible(序 < len(项.选手们))
            if 序 < len(项.选手们):
                行.写(项.选手们[序], 色)


class 研究墙(QWidget):
    def __init__(self, 上下文, 取=None):
        super().__init__()
        self.上下文 = 上下文
        self._取 = 取 or (lambda: 研究进展.全部实验(总览数据.读取战斗(), 上下文.控制器.数据库))
        self.布局 = QVBoxLayout(self)
        self.布局.setContentsMargins(0, 0, 8, 0)
        self.布局.setSpacing(10)
        self.说明 = 标签("不用你管：程序自己换着打法打，记下成绩，好的多用。排位不拿来做实验。", "次要", 换行=True)
        self.布局.addWidget(self.说明)
        self.布局.addStretch(1)
        self.卡们: list[_实验卡] = []

    def showEvent(self, 事件):
        super().showEvent(事件)
        self.刷新()

    def 刷新(self):
        实验们 = self._取()
        while len(self.卡们) < len(实验们):
            卡 = _实验卡()
            self.布局.insertWidget(self.布局.count() - 1, 卡)
            self.卡们.append(卡)
        for 序, 卡 in enumerate(self.卡们):
            卡.setVisible(序 < len(实验们))
            if 序 < len(实验们):
                卡.写(实验们[序], self.上下文.配色)


__all__ = ["研究墙"]
