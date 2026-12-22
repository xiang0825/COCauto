"""村庄页最上面那张「这一本」：几分、每一本的上限做到几成、升大本营还差什么。"""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from 界面.组件 import 标签
from 模块 import 本级进度

绿, 橙, 灰 = "#22C55E", "#F59E0B", "#808896"


def 多久(秒: float) -> str:
    天 = 秒 / 86400
    return f"{天 / 365:.1f} 年" if 天 >= 365 else f"{天:,.0f} 天" if 天 >= 1 else "不到 1 天"


def 大数(值: int) -> str:
    return f"{值 / 1e8:.1f} 亿" if 值 >= 1e8 else f"{值 / 1e4:,.0f} 万" if 值 >= 1e4 else f"{值:,}"


class 每本柱(QWidget):
    """一本一根柱子，高低是那一本的上限做到几成；点一根，下面的表就换成跟那一本比。"""

    点了 = Signal(int)

    def __init__(self):
        super().__init__()
        self._各本: tuple = ()
        self._选中 = 0
        self.setFixedHeight(74)
        self.setMinimumWidth(300)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)

    def sizeHint(self):
        return QSize(420, 74)

    def 写(self, 各本, 选中: int):
        self._各本, self._选中 = tuple(各本), 选中
        self.update()

    def _格(self) -> list[QRectF]:
        数 = max(1, len(self._各本))
        宽 = self.width() / 数
        return [QRectF(序 * 宽, 0, 宽, self.height()) for 序 in range(数)]

    def _在哪本(self, 点) -> tuple[int, float] | None:
        return next((项 for 项, 格 in zip(self._各本, self._格()) if 格.contains(点)), None)

    def mousePressEvent(self, 事件):
        项 = self._在哪本(事件.position())
        if 项:
            self.点了.emit(项[0])

    def mouseMoveEvent(self, 事件):
        项 = self._在哪本(事件.position())
        self.setToolTip(f"{项[0]} 本的上限，现在做到 {项[1]:.0%}。点一下看还差什么" if 项 else "")

    def paintEvent(self, _事件):
        画 = QPainter(self)
        画.setRenderHint(QPainter.Antialiasing)
        字 = self.font()
        字.setPixelSize(11)
        画.setFont(字)
        底, 高 = self.height() - 17, self.height() - 22
        for (本, 占), 格 in zip(self._各本, self._格()):
            柱宽 = min(22.0, 格.width() - 6)
            左 = 格.center().x() - 柱宽 / 2
            画.setPen(Qt.NoPen)
            画.setBrush(QColor(128, 136, 150, 40))
            画.drawRoundedRect(QRectF(左, 底 - 高, 柱宽, 高), 4, 4)
            色 = QColor(绿 if 占 >= 本级进度.算满 else 橙)
            色.setAlpha(255 if 本 == self._选中 else 150)
            画.setBrush(色)
            长 = max(4.0, 高 * min(1.0, 占))
            画.drawRoundedRect(QRectF(左, 底 - 长, 柱宽, 长), 4, 4)
            画.setPen(self.palette().windowText().color() if 本 == self._选中 else QColor(灰))
            画.drawText(QRectF(格.left(), 底 + 2, 格.width(), 15), Qt.AlignCenter, str(本))


class 本级卡(QFrame):
    看哪本 = Signal(int)

    def __init__(self):
        super().__init__()
        self.setObjectName("卡片")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        self.分 = QLabel("—")
        self.分.setStyleSheet("font-size: 40px; font-weight: 700;")
        self.满分 = 标签("分", "次要")
        self.评语 = 标签("", 换行=True)
        self.柱 = 每本柱()
        self.柱.点了.connect(self.看哪本)
        self.柱说明 = 标签("每一本的上限做到几成（点一根看还差什么）", "弱")
        self.还差 = 标签("", "次要", 换行=True)

        左 = QVBoxLayout()
        左.setSpacing(2)
        分行 = QHBoxLayout()
        分行.setSpacing(5)
        分行.addWidget(self.分)
        self.满分.setContentsMargins(0, 0, 0, 7)
        分行.addWidget(self.满分, 0, Qt.AlignBottom)
        分行.addStretch(1)
        左.addLayout(分行)
        左.addWidget(self.评语)
        左.addStretch(1)
        右 = QVBoxLayout()
        右.setSpacing(4)
        右.addWidget(self.柱)
        右.addWidget(self.柱说明)
        上 = QHBoxLayout()
        上.setSpacing(22)
        上.addLayout(左, 2)
        上.addLayout(右, 5)
        外 = QVBoxLayout(self)
        外.setContentsMargins(16, 10, 16, 11)
        外.setSpacing(7)
        外.addLayout(上)
        外.addWidget(self.还差)

    def 写(self, 评: 本级进度.本级评价, 工人数: int, 不认识: list[str], 选中: int = 0, 差几样: int = 0):
        """选中 = 正在跟哪一本比；差几样 = 跟那一本比还差几样（比的不是现在这一本时才用）。"""
        色 = 绿 if 评.分数 >= 80 or not 评.还差 else 橙
        self.分.setText(str(评.分数))
        self.分.setStyleSheet(f"font-size: 40px; font-weight: 700; color: {色};")
        self.满分.setText(f"分 · {评.大本营} 本满分 100")
        self.评语.setText(评.评语)
        self.柱.写(评.各本, 选中 or 评.大本营)
        self.还差.setText(还差文字(评, 工人数) + (f"　有 {len(不认识)} 种新东西资料里还没有，没算进去。" if 不认识 else ""))
        if 选中 and 选中 != 评.大本营:
            占 = dict(评.各本).get(选中, 0.0)
            self.还差.setText(f"正在跟 {选中} 本的上限比：做到 {占:.0%}，" + (f"还差 {差几样} 样。" if 差几样 else "全部到了。")
                            + f"点最右边的 {评.大本营} 回到这一本。")
        self.还差.setToolTip("\n".join(评.还差[:40]) + ("\n…" if len(评.还差) > 40 else ""))


def 还差文字(评: 本级进度.本级评价, 工人数: int) -> str:
    if not 评.还差:
        if 评.评语 == "全部满级了":
            return "已经是最高的大本营，全部到上限了。游戏出新等级后资料会跟着更新。"
        return "建筑、城墙、陷阱、英雄和打仗用得到的都到上限了，程序会开始升大本营。" + (
            f"还有 {len(评.先跳过)} 样打仗用不到，升本后接着补。" if 评.先跳过 else "")
    文 = (f"要紧的全部升满才升大本营，现在还差 {len(评.还差)} 样；另外 {len(评.先跳过)} 样打仗用不到，不挡升本，以后再补。"
         if 评.先跳过 else f"全部升满才升大本营，现在还差 {len(评.还差)} 样。")
    各 = {名: 秒 / (max(1, 工人数) if 名 == "工人" else 1) for 名, 秒 in 评.工期.items() if 秒}
    if 各:
        叫 = {"工人": f"{max(1, 工人数)} 个工人（建筑、陷阱、英雄）", "研究所": "研究所（一次只能研究一样）"}
        先慢 = sorted(各, key=各.get, reverse=True)
        文 += ("一直不停的话，" + ("最慢的是" if len(先慢) > 1 else "")
              + "；".join(f"{叫.get(名, 名)}，还要约 {多久(各[名])}" for 名 in 先慢) + "。")
        if 工人数 == 5 and 评.工期["工人"] > 60 * 86400:
            文 += f"拿到第 6 个工人能少约 {多久(评.工期['工人'] / 5 - 评.工期['工人'] / 6)}。"
        钱 = "、".join(f"{名} {大数(值)}" for 名, 值 in 评.费用.items() if 值)
        文 += f"还要 {钱}。" if 钱 else ""
    return 文
