"""主窗口左边的一排图标：总览、任务、战绩、村庄、活动、日志、设置。"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QButtonGroup, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from 界面.组件 import 品牌标志

栏目 = (
    ("总览", "现在在做什么、资源、正在升级什么"),
    ("任务", "让程序做哪些事"),
    ("战绩", "今天打得怎么样、哪套阵容最强、徽章"),
    ("村庄", "建筑、英雄、兵种升到哪了"),
    ("活动", "现在有什么活动、还剩多久"),
    ("日志", "程序做过的每一步，也可以问本地 AI"),
    ("设置", "账号、模拟器、本地 AI、常规"),
)


class 导航栏(QWidget):
    切换 = Signal(str)

    def __init__(self, 父=None):
        super().__init__(父)
        self.setObjectName("导航栏")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedWidth(78)
        布局 = QVBoxLayout(self)
        布局.setContentsMargins(8, 12, 8, 10)
        布局.setSpacing(4)
        布局.addWidget(品牌标志(34), 0, Qt.AlignHCenter)
        布局.addSpacing(8)
        self._组 = QButtonGroup(self)
        self._组.setExclusive(True)
        self.按钮: dict[str, QToolButton] = {}
        self._色 = ("#9CA3AF", "#F59E0B")
        for 名, 说明 in 栏目:
            钮 = QToolButton()
            钮.setObjectName("导航钮")
            钮.setText(名)
            钮.setToolTip(说明)
            钮.setCheckable(True)
            钮.setCursor(Qt.PointingHandCursor)
            钮.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            钮.setIconSize(QSize(20, 20))
            钮.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            钮.clicked.connect(lambda _=False, 名=名: self.切换.emit(名))
            钮.toggled.connect(lambda _开, 名=名: self._上色(名))
            self._组.addButton(钮)
            self.按钮[名] = 钮
            if 名 == "设置":
                布局.addStretch(1)
            布局.addWidget(钮)

    def 选中(self, 名: str):
        self.按钮[名].setChecked(True)

    @property
    def 当前(self) -> str:
        return next((名 for 名, 钮 in self.按钮.items() if 钮.isChecked()), "")

    def _上色(self, 名: str):
        from 界面.高级主题 import 创建矢量图标

        钮 = self.按钮[名]
        钮.setIcon(创建矢量图标(名, self._色[1 if 钮.isChecked() else 0], 20))

    def 应用配色(self, 色):
        self._色 = (色.次要文字, 色.强调)
        for 名 in self.按钮:
            self._上色(名)
