"""任务页：左边选大任务，右边是它的开关；“自动做的事”是免费小事的总开关表。"""
from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QStackedWidget, QWidget

from 界面.组件 import 卡片
from 界面.高级设置 import 参数设置页, 每日页键


class 任务页(QWidget):
    def __init__(self, 计划组件):
        super().__init__()
        self.计划 = 计划组件
        横 = QHBoxLayout(self)
        横.setContentsMargins(14, 14, 14, 14)
        横.setSpacing(12)
        横.addWidget(计划组件.任务卡)
        self.栈 = QStackedWidget()
        self.栈.addWidget(计划组件.设置卡)
        self.每日页 = 参数设置页(每日页键, 计划组件)
        每日卡 = 卡片(边距=0)
        每日卡.布局.setContentsMargins(0, 0, 0, 0)
        每日卡.布局.addWidget(self.每日页)
        self.栈.addWidget(每日卡)
        横.addWidget(self.栈, 1)
        # 点左边任何一个任务就回到它的开关；重复点当前那个也要能回来。
        计划组件.任务列表.itemClicked.connect(lambda _项: self.显示任务())
        计划组件.任务列表.currentItemChanged.connect(lambda *_: self.显示任务())

    def 显示任务(self):
        if self.栈.currentIndex() == 0:
            return
        if self.每日页.有未保存修改 and not self.每日页.保存():
            self.计划.自动事按钮.setChecked(True)
            return
        self.栈.setCurrentIndex(0)
        self.计划.自动事按钮.setChecked(False)

    def 显示每日(self):
        if self.计划.有未保存修改 and not self.计划.保存():
            self.计划.自动事按钮.setChecked(False)
            return
        self.每日页.载入()
        self.栈.setCurrentIndex(1)
        self.计划.自动事按钮.setChecked(True)

    def 选择任务(self, 键: str) -> bool:
        self.显示任务()
        return self.计划.选择任务(键)
