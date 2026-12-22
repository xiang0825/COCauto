"""战斗回放：战绩页的一墙封面，和像视频一样放的窗口。"""
from __future__ import annotations

import time

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QImage, QImageReader, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QButtonGroup, QDialog, QFrame, QGridLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QSlider,
    QVBoxLayout, QWidget,
)

from 应用 import 战斗回放
from 界面.组件 import 标签, 横排, 省略标签

画幅 = 16 / 9            # 档案图压成 800×600，放的时候还原成游戏里的宽屏
每张毫秒 = {"慢": 800, "正常": 420, "快": 180}


def 星文字(星数: int) -> str:
    return "★" * 星数 + "☆" * (3 - 星数)


def 时刻(时间: int) -> str:
    当天 = time.strftime("%Y%m%d", time.localtime(时间)) == time.strftime("%Y%m%d")
    return time.strftime("%H:%M" if 当天 else "%m-%d %H:%M", time.localtime(时间))


def 读图(文件, 宽: int | None = None) -> QImage:
    读 = QImageReader(str(文件))
    if 宽:
        读.setScaledSize(QSize(宽, int(宽 / 画幅)))    # 解码时就缩小，比读整张再缩快得多
    return 读.read()


class 画面(QWidget):
    """按宽屏比例放图，换图时轻轻淡入。"""

    def __init__(self, 圆角: int = 10, 父=None):
        super().__init__(父)
        self._新, self._旧, self._混 = QImage(), QImage(), 1.0
        self._圆角 = 圆角
        self._动 = QVariantAnimation(self)
        self._动.setStartValue(0.0)
        self._动.setEndValue(1.0)
        self._动.valueChanged.connect(self._淡)

    def _淡(self, 值):
        self._混 = float(值)
        self.update()

    def 放(self, 图: QImage, 淡入毫秒: int = 0):
        self._动.stop()
        self._旧, self._新 = self._新, 图
        if 淡入毫秒 and not self._旧.isNull():
            self._混 = 0.0
            self._动.setDuration(淡入毫秒)
            self._动.start()
        else:
            self._混 = 1.0
        self.update()

    def 有图(self) -> bool:
        return not self._新.isNull()

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, 宽: int) -> int:
        return int(宽 / 画幅)

    def paintEvent(self, _事件):
        笔 = QPainter(self)
        笔.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        宽, 高 = self.width(), self.height()
        if 宽 / max(1, 高) > 画幅:
            区 = QRectF((宽 - 高 * 画幅) / 2, 0, 高 * 画幅, 高)
        else:
            区 = QRectF(0, (高 - 宽 / 画幅) / 2, 宽, 宽 / 画幅)
        路 = QPainterPath()
        路.addRoundedRect(区, self._圆角, self._圆角)
        笔.setClipPath(路)
        笔.fillRect(区, QColor(20, 23, 29))
        if self._混 < 1.0 and not self._旧.isNull():
            笔.drawImage(区, self._旧)
            笔.setOpacity(self._混)
        if not self._新.isNull():
            笔.drawImage(区, self._新)
        笔.end()


class 回放窗(QDialog):
    def __init__(self, 场: 战斗回放.一场回放, 父=None):
        super().__init__(父)
        self.setObjectName("根")
        self.setWindowTitle(f"回放 · {时刻(场.时间)}")
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.resize(900, 640)
        self.setMinimumSize(560, 430)
        self.场, self._序, self._缓 = 场, -1, {}
        外 = QVBoxLayout(self)
        外.setContentsMargins(16, 14, 16, 14)
        外.setSpacing(10)
        星 = 标签(星文字(场.星数), "回放星")
        段 = [f"摧毁 {场.摧毁率}%"] + ([场.抢到文字] if 场.抢到 else [])
        self.头 = 标签(" · ".join(段), "卡片标题")
        外.addLayout(横排(星, self.头, None, 标签(时刻(场.时间), "弱"), 间距=10))
        阵 = 省略标签(场.阵容)
        阵.setObjectName("次要")
        外.addWidget(阵)
        self.画 = 画面()
        self.画.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        外.addWidget(self.画, 1)
        self.旁白 = 标签("", "高光")
        self.钟 = 标签("", "弱")
        外.addLayout(横排(self.旁白, None, self.钟))
        self.条 = QSlider(Qt.Horizontal)
        self.条.setRange(0, len(场.帧们) - 1)
        self.条.valueChanged.connect(self._到)
        self.条.sliderPressed.connect(lambda: self.播(False))
        外.addWidget(self.条)
        self.播放钮 = QPushButton("暂停")
        self.播放钮.setObjectName("主按钮")
        self.播放钮.clicked.connect(self._切换)
        self._速组 = QButtonGroup(self)
        速钮 = []
        for 名 in 每张毫秒:
            钮 = QPushButton(名)
            钮.setObjectName("分段")
            钮.setCheckable(True)
            钮.setChecked(名 == "正常")
            钮.clicked.connect(lambda _=False, 名=名: self._换速(名))
            self._速组.addButton(钮)
            速钮.append(钮)
        说 = 标签(f"丢星：{场.丢星}" if 场.丢星 and 场.星数 < 3 else "", "弱")
        外.addLayout(横排(self.播放钮, *速钮, None, 说, 间距=6))
        self._速 = "正常"
        self._钟表 = QTimer(self)
        self._钟表.timeout.connect(self._下一张)
        self._到(0)
        self.播(True)

    def _图(self, 序: int) -> QImage:
        if 序 not in self._缓:
            self._缓[序] = 读图(self.场.帧们[序].文件)
        return self._缓[序]

    def _到(self, 序: int):
        if 序 == self._序:
            return
        self._序 = 序
        self.画.放(self._图(序), min(160, 每张毫秒[self._速] // 2) if self.正在播 else 0)
        self.旁白.setText(self.场.旁白(序))
        self.钟.setText(f"{self.场.帧们[序].秒} / {self.场.总秒} 秒")
        self.条.blockSignals(True)
        self.条.setValue(序)
        self.条.blockSignals(False)

    @property
    def 正在播(self) -> bool:
        return self._钟表.isActive()

    def 播(self, 开: bool):
        if 开 and self._序 >= len(self.场.帧们) - 1:
            self._到(0)
        self._钟表.start(每张毫秒[self._速]) if 开 else self._钟表.stop()
        self.播放钮.setText("暂停" if 开 else ("再看一遍" if self._序 >= len(self.场.帧们) - 1 else "播放"))

    def _切换(self):
        self.播(not self.正在播)

    def _换速(self, 名: str):
        self._速 = 名
        if self.正在播:
            self._钟表.start(每张毫秒[名])

    def _下一张(self):
        if self._序 >= len(self.场.帧们) - 1:
            self.播(False)
            return
        self._到(self._序 + 1)

    def keyPressEvent(self, 事件):
        键 = 事件.key()
        if 键 == Qt.Key_Space:
            self._切换()
        elif 键 in (Qt.Key_Left, Qt.Key_Right):
            self.播(False)
            self._到(max(0, min(len(self.场.帧们) - 1, self._序 + (1 if 键 == Qt.Key_Right else -1))))
            self.播(False)
        else:
            super().keyPressEvent(事件)


def 打开回放(场: 战斗回放.一场回放 | None, 父=None) -> 回放窗 | None:
    if 场 is None:
        return None
    窗 = 回放窗(场, 父)
    窗.show()
    窗.raise_()
    return 窗


class _封面卡(QFrame):
    def __init__(self, 点开):
        super().__init__()
        self.setObjectName("回放卡")
        self.setCursor(Qt.PointingHandCursor)
        self._点开, self.场 = 点开, None
        竖 = QVBoxLayout(self)
        竖.setContentsMargins(6, 6, 6, 8)
        竖.setSpacing(5)
        self.画 = 画面(8)
        self.画.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        竖.addWidget(self.画)
        self.星 = QLabel()
        self.星.setObjectName("回放星小")
        self.率 = 标签("", "次要")
        self.时 = 标签("", "弱")
        self.抢 = 标签("", "弱")
        行一, 行二 = 横排(self.星, self.率, None, self.时, 间距=6), 横排(self.抢, None)
        行一.setContentsMargins(4, 0, 4, 0)
        行二.setContentsMargins(4, 0, 4, 0)
        竖.addLayout(行一)
        竖.addLayout(行二)
        for 件 in (self.星, self.率, self.时, self.抢):
            件.setTextInteractionFlags(Qt.NoTextInteraction)
            件.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def 写(self, 场):
        self.场 = 场
        self.画.放(QImage())
        self.星.setText(星文字(场.星数))
        self.率.setText(f"{场.摧毁率}%")
        self.时.setText(时刻(场.时间))
        self.抢.setText(场.抢到文字)
        self.setToolTip(场.阵容)

    def 定宽(self, 宽: int):
        self.setFixedWidth(宽)
        self.画.setFixedHeight(int((宽 - 12) / 画幅))

    def mouseReleaseEvent(self, 事件):
        if 事件.button() == Qt.LeftButton and self.rect().contains(事件.position().toPoint()) and self.场:
            self._点开(self.场)
        super().mouseReleaseEvent(事件)


class 回放墙(QWidget):
    筛选 = (("全部", lambda 场: True), ("三星", lambda 场: 场.星数 >= 3), ("没赢的", lambda 场: 场.星数 == 0))
    卡最窄 = 210

    def __init__(self, 列出=None):
        super().__init__()
        self._列出 = 列出 or 战斗回放.列出
        self._场们, self._签名, self._选, self.窗 = [], None, 0, None
        外 = QVBoxLayout(self)
        外.setContentsMargins(0, 0, 0, 0)
        外.setSpacing(10)
        self.说明 = 标签("", "次要")
        self._组 = QButtonGroup(self)
        self.筛钮 = []
        for 序, (名, _) in enumerate(self.筛选):
            钮 = QPushButton(名)
            钮.setObjectName("分段")
            钮.setCheckable(True)
            钮.setChecked(序 == 0)
            钮.clicked.connect(lambda _=False, 序=序: self._换筛(序))
            self._组.addButton(钮)
            self.筛钮.append(钮)
        外.addLayout(横排(self.说明, None, *self.筛钮, 间距=6))
        self.滚 = QScrollArea()
        self.滚.setWidgetResizable(True)
        self.滚.setFrameShape(QFrame.NoFrame)
        self.滚.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        内 = QWidget()
        self.格 = QGridLayout(内)
        self.格.setContentsMargins(0, 0, 8, 0)
        self.格.setSpacing(10)
        self.格.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.滚.setWidget(内)
        外.addWidget(self.滚, 1)
        self.卡们: list[_封面卡] = []
        self._补图 = QTimer(self)
        self._补图.setInterval(15)
        self._补图.timeout.connect(self._补几张)

    def showEvent(self, 事件):
        super().showEvent(事件)
        self.刷新()

    def resizeEvent(self, 事件):
        super().resizeEvent(事件)
        self._排()

    def _换筛(self, 序: int):
        self._选, self._签名 = 序, None
        self.刷新()

    def 刷新(self):
        全 = self._列出()
        self._场们 = [场 for 场 in 全 if self.筛选[self._选][1](场)]
        self.说明.setText(
            f"最近 {len(全)} 场，点一下就放" if 全 else "还没有回放。主世界打完一场，这里就会多一场。")
        签名 = tuple(场.时间 for 场 in self._场们)
        if 签名 == self._签名:
            return
        self._签名 = 签名
        while len(self.卡们) < len(self._场们):
            self.卡们.append(_封面卡(self._点开))
        for 序, 卡 in enumerate(self.卡们):
            卡.setVisible(序 < len(self._场们))
            if 序 < len(self._场们):
                卡.写(self._场们[序])
        self._排()
        self._补图.start()

    def _点开(self, 场):
        self.窗 = 打开回放(场, self.window())

    def _排(self):
        宽 = self.滚.viewport().width() - 10
        列 = max(2, (宽 + 10) // (self.卡最窄 + 10))
        卡宽 = max(120, (宽 - 10 * (列 - 1)) // 列)
        for 序, 卡 in enumerate(self.卡们[:len(self._场们)]):
            卡.定宽(卡宽)
            self.格.addWidget(卡, 序 // 列, 序 % 列)

    def _补几张(self):
        """一次读四张，几十张封面也不卡界面。"""
        等 = [卡 for 卡 in self.卡们[:len(self._场们)] if 卡.场 and not 卡.画.有图()][:4]
        if not 等:
            self._补图.stop()
            return
        for 卡 in 等:
            图 = 读图(卡.场.封面, 420)
            if 图.isNull():
                图 = QImage(16, 9, QImage.Format_RGB32)     # 图坏了也算读过，别一直重试
                图.fill(QColor(40, 44, 52))
            卡.画.放(图)


__all__ = ["回放墙", "回放窗", "打开回放", "画面"]
