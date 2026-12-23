"""总览页：打开程序第一眼看到的东西。

今天打得怎么样、仓库还有多满、正在升级什么、接下来几点会发生什么、哪套阵容最强。
数字全部来自程序已经读到的数据，这一页只看不改。
"""
from __future__ import annotations

import time

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QProgressBar, QPushButton, QScrollArea, QSizePolicy,
    QVBoxLayout, QWidget,
)

from 应用 import 总览数据
from 工具包.异常记录 import 记录当前异常
from 数据库.今日统计 import 大数, 格式化数量
from 界面.主题 import 是暗色
from 界面.组件 import 卡片, 标签, 横排, 省略标签

# 资源的颜色跟游戏里一致：金币黄、圣水粉紫、黑油深紫（暗色底上提亮，不然看不见）。
资源色 = {
    True: {"金币": "#FBBF24", "圣水": "#D58CFF", "黑油": "#8F86E8"},
    False: {"金币": "#C98A04", "圣水": "#A335C9", "黑油": "#4B3FA8"},
}
倒计时隔多久读秒 = 10  # 别的号的记录存在文件里；数字每次刷新都在跳，不用跟着读
重读间隔秒 = 2          # 工人、资源、在升什么：读一次约 10 毫秒
慢的隔多久秒 = 30       # 阵容榜要把几百场重算一遍，约 0.1 秒；打完一场会马上重算，平时半分钟一次
最多升级行 = 6


class 胜率环(QWidget):
    def __init__(self, 大小: int = 104, 父=None):
        super().__init__(父)
        self.setFixedSize(大小, 大小)
        self._值: float | None = None
        self._色 = ("#22C55E", "#252A36", "#F3F4F6", "#6B7280")

    def 设置(self, 胜率: float | None):
        if 胜率 != self._值:
            self._值 = 胜率
            self.setToolTip("今天的胜率" if 胜率 is not None else "今天还没打")
            self.update()

    def 应用配色(self, 色):
        self._色 = (色.成功, 色.卡片描边, 色.文字, 色.弱文字)
        self.update()

    def paintEvent(self, _事件):
        画笔 = QPainter(self)
        画笔.setRenderHint(QPainter.Antialiasing)
        粗 = 9
        区 = QRectF(粗 / 2 + 1, 粗 / 2 + 1, self.width() - 粗 - 2, self.height() - 粗 - 2)
        画笔.setPen(QPen(QColor(self._色[1]), 粗))
        画笔.drawEllipse(区)
        if self._值:
            笔 = QPen(QColor(self._色[0]), 粗)
            笔.setCapStyle(Qt.RoundCap)
            画笔.setPen(笔)
            画笔.drawArc(区, 90 * 16, -int(self._值 / 100 * 360 * 16))
        字 = QFont(self.font())
        字.setPixelSize(24)
        字.setBold(True)
        画笔.setFont(字)
        画笔.setPen(QColor(self._色[2]))
        画笔.drawText(self.rect().adjusted(0, -8, 0, -8), Qt.AlignCenter, "—" if self._值 is None else f"{self._值:.0f}%")
        字.setPixelSize(11)
        字.setBold(False)
        画笔.setFont(字)
        画笔.setPen(QColor(self._色[3]))
        画笔.drawText(self.rect().adjusted(0, 28, 0, 28), Qt.AlignCenter, "胜率")
        画笔.end()


class 细进度条(QProgressBar):
    def __init__(self, 高: int = 6, 父=None):
        super().__init__(父)
        self.setTextVisible(False)
        self.setRange(0, 1000)
        self.setFixedHeight(高)
        self._颜色 = ""
        self._底 = ""

    def 上色(self, 颜色: str, 底: str):
        if (颜色, 底) == (self._颜色, self._底):
            return
        self._颜色, self._底 = 颜色, 底
        圆 = self.height() // 2
        self.setStyleSheet(
            f"QProgressBar {{ background: {底}; border: none; border-radius: {圆}px; }}"
            f"QProgressBar::chunk {{ background: {颜色}; border-radius: {圆}px; }}"
        )

    def 占比(self, 值: float):
        # 太短的圆角块会画成方的，最少给两个圆角的宽度。
        值 = max(0.0, min(1.0, 值))
        self.setValue(int(值 * 1000) if 值 <= 0 else max(30, int(值 * 1000)))


class 资源卡(QFrame):
    """一种资源：现在有多少、多满、今天多了多少。"""

    def __init__(self, 名称: str, 父=None):
        super().__init__(父)
        self.名称 = 名称
        self.setObjectName("卡片")
        布局 = QVBoxLayout(self)
        布局.setContentsMargins(14, 11, 14, 12)
        布局.setSpacing(3)
        self.图标 = QLabel()
        self.名 = 标签(名称, "次要")
        self.满 = QLabel("满了")
        self.满.setObjectName("满标签")
        self.满.setFixedHeight(20)
        self.满.setVisible(False)
        布局.addLayout(横排(self.图标, self.名, None, self.满, 间距=6))
        self.现有 = QLabel("—")
        self.现有.setObjectName("资源数")
        布局.addWidget(self.现有)
        self.条 = 细进度条(6)
        布局.addWidget(self.条)
        self.值 = QLabel("—")          # 今天净增；主窗口的今日统计直接写这里
        self.值.setObjectName("资源增")
        布局.addSpacing(2)
        布局.addLayout(横排(标签("今天", "弱"), self.值, None, 间距=5))
        布局.addStretch(1)

    def 设置(self, 格: 总览数据.资源格):
        self.现有.setText(大数(格.现有))
        self.现有.setToolTip(f"{格.现有:,} / {格.上限:,}" if 格.现有 is not None and 格.上限 else "还没读到")
        self.条.占比(格.占比)
        self.满.setVisible(格.满了)

    def 应用配色(self, 色):
        from 界面.高级主题 import 创建矢量图标

        颜色 = 资源色[是暗色(色)][self.名称]
        self.图标.setPixmap(创建矢量图标(self.名称, 颜色, 16).pixmap(QSize(16, 16)))
        self.条.上色(颜色, 色.卡片描边)
        self.值.setStyleSheet(f"color: {颜色};")


class _行(QWidget):
    """左边一行字，右边一小段字，下面一条细进度条（可不要）。"""

    def __init__(self, 有条: bool = True, 父=None):
        super().__init__(父)
        布局 = QVBoxLayout(self)
        布局.setContentsMargins(0, 0, 0, 0)
        布局.setSpacing(4)
        self.左 = 省略标签("")
        self.小 = 标签("", "弱")
        self.右 = 标签("", "次要")
        头 = QHBoxLayout()
        头.setSpacing(6)
        头.addWidget(self.左, 1)
        头.addWidget(self.小)
        头.addWidget(self.右)
        布局.addLayout(头)
        self.条 = 细进度条(4) if 有条 else None
        if self.条 is not None:
            布局.addWidget(self.条)


class 行列表(QWidget):
    """行数会变的列表：多出来的行藏起来，不删（有辅助功能软件在读窗口时删控件容易出事）。"""

    def __init__(self, 空话: str, 有条: bool = True, 间距: int = 10):
        super().__init__()
        self.布局 = QVBoxLayout(self)
        self.布局.setContentsMargins(0, 0, 0, 0)
        self.布局.setSpacing(间距)
        self.空 = 标签(空话, "弱", 换行=True)
        self.布局.addWidget(self.空)
        self._有条 = 有条
        self.行们: list[_行] = []

    def 显示(self, 项们: list, 填):
        while len(self.行们) < len(项们):
            行 = _行(self._有条)
            self.行们.append(行)
            self.布局.addWidget(行)
        for 序, 行 in enumerate(self.行们):
            行.setVisible(序 < len(项们))
            if 序 < len(项们):
                填(行, 项们[序], 序)
        self.空.setVisible(not 项们)


class 倒计时块(QFrame):
    """一件快结束的事：左边是什么、右边跳秒，下面一行小字写还剩什么机会、几点回来看。"""

    def __init__(self, 父=None):
        super().__init__(父)
        self.setObjectName("倒计时")
        布局 = QVBoxLayout(self)
        布局.setContentsMargins(12, 8, 12, 8)
        布局.setSpacing(2)
        self.名 = 标签("", "倒计时名")
        self.剩 = QLabel("")
        self.剩.setObjectName("倒计时数")
        self.说 = 标签("", "弱", 换行=True)
        布局.addLayout(横排(self.名, None, self.剩, 间距=6))
        布局.addWidget(self.说)


def 带链接的卡片(标题: str, 链接文字: str, 点击) -> tuple[卡片, QLabel]:
    卡 = 卡片(边距=16)
    卡.布局.setContentsMargins(16, 13, 16, 14)
    副 = 标签("", "弱")
    件 = [标签(标题, "卡片标题"), 副, None]
    if 链接文字:
        钮 = QPushButton(链接文字)
        钮.setObjectName("链接")
        钮.setCursor(Qt.PointingHandCursor)
        钮.clicked.connect(lambda: 点击())
        件.append(钮)
    卡.布局.addLayout(横排(*件))
    return 卡, 副


class 总览页(QWidget):
    def __init__(self, 上下文, 打开页面, 取活动, 解除排位暂停):
        super().__init__()
        self.上下文 = 上下文
        self._取活动 = 取活动
        self._下次重读 = self._下次慢读 = 0.0
        self._上次战斗: list | None = None
        self._升级: list[总览数据.升级项] = []
        外层 = QVBoxLayout(self)
        外层.setContentsMargins(0, 0, 0, 0)
        滚动 = QScrollArea()
        滚动.setWidgetResizable(True)
        滚动.setFrameShape(QFrame.NoFrame)
        滚动.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        内容 = QWidget()
        内容.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        布局 = QVBoxLayout(内容)
        布局.setContentsMargins(16, 14, 16, 16)
        布局.setSpacing(12)
        滚动.setWidget(内容)
        外层.addWidget(滚动)

        # ---- 第一排：今天战况 + 三种资源
        战况 = QFrame()
        战况.setObjectName("战况卡")
        战况布局 = QHBoxLayout(战况)
        战况布局.setContentsMargins(16, 12, 16, 12)
        战况布局.setSpacing(16)
        self.环 = 胜率环()
        战况布局.addWidget(self.环)
        右 = QVBoxLayout()
        右.setSpacing(2)
        self.场次 = QLabel("0")
        self.场次.setObjectName("战况数")
        self.胜率 = QLabel("—")          # 环里画的就是它；留着给提示和测试用
        self.胜率.setVisible(False)
        场行 = 横排(标签("今天打了", "次要"), self.场次, 标签("场", "次要"), None, 间距=6)
        右.addStretch(1)
        右.addLayout(场行)
        self.星行 = 省略标签("")
        self.星行.setObjectName("次要")
        self.回放钮 = QPushButton("看回放 ›")     # 看今天最漂亮的那一场
        self.回放钮.setObjectName("链接")
        self.回放钮.setCursor(Qt.PointingHandCursor)
        self.回放钮.clicked.connect(self._放回放)
        self.回放钮.setVisible(False)
        self._回放场 = self.回放窗 = None
        星横 = QHBoxLayout()
        星横.addWidget(self.星行, 1)
        星横.addWidget(self.回放钮)
        右.addLayout(星横)
        self.高光 = 省略标签("")
        self.高光.setObjectName("高光")
        右.addWidget(self.高光)
        右.addWidget(self.胜率)
        右.addStretch(1)
        战况布局.addLayout(右, 1)

        self.资源卡 = {名: 资源卡(名) for 名 in 总览数据.资源名}
        # 主窗口按名字写今日统计。
        self.数据项 = {
            "场次": _值持有(self.场次, 战况), "胜率": _值持有(self.胜率, self.环),
            **{名: _值持有(卡.值, 卡) for 名, 卡 in self.资源卡.items()},
        }
        self.顶格 = QGridLayout()
        self.顶格.setSpacing(12)
        布局.addLayout(self.顶格)
        self._战况 = 战况
        self._宽模式: bool | None = None

        from 界面.账号卡片 import 我的账号

        self.账号 = 我的账号(lambda: 打开页面("设置", "adv_accounts"))
        布局.addWidget(self.账号)

        # ---- 下面两列：左 正在升级、刚刚；右 接下来、最强阵容
        self.升级卡, self.升级副 = 带链接的卡片("正在升级", "看村庄 ›", lambda: 打开页面("村庄"))
        self.升级列表 = 行列表("还没读到升级中的东西。托管开着时，进一次建造菜单就会出现在这里。")
        self.升级卡.布局.addWidget(self.升级列表)
        self.还有几项 = 标签("", "弱")
        self.还有几项.setVisible(False)
        self.升级卡.布局.addWidget(self.还有几项)
        self.升级卡.布局.addStretch(1)
        self.阵容卡, self.阵容副 = 带链接的卡片("最强阵容", "看战绩 ›", lambda: 打开页面("战绩"))
        self.阵容列表 = 行列表("还没有阵容成绩。多打几场，程序会自己比出来。")
        self.阵容卡.布局.addWidget(self.阵容列表)
        self.阵容卡.布局.addStretch(1)

        self.接下来卡, self.接下来副 = 带链接的卡片("接下来", "全部活动 ›", lambda: 打开页面("活动"))
        self.排位暂停按钮 = QPushButton("排位已暂停，点这里解除")
        self.排位暂停按钮.hide()
        self.排位暂停按钮.clicked.connect(解除排位暂停)
        self.接下来卡.布局.addWidget(self.排位暂停按钮)
        self.倒计时们: list[倒计时块] = []
        self._倒计时: list = []
        self._倒计时下次读 = 0.0
        self.倒计时区 = QVBoxLayout()
        self.倒计时区.setSpacing(8)
        self.接下来卡.布局.addLayout(self.倒计时区)
        self.接下来列表 = 行列表("暂时没有排好时间的事。", 有条=False, 间距=9)
        self.接下来卡.布局.addWidget(self.接下来列表)
        self.竞赛文字 = 标签("部落竞赛", "次要")
        self.竞赛进度 = QProgressBar()
        self.竞赛进度.setObjectName("竞赛进度")
        self.竞赛进度.setTextVisible(False)
        self.竞赛进度.setFixedHeight(6)
        self.竞赛进度.setRange(0, 1)
        self.竞赛任务文字 = 标签("", "弱", 换行=True)
        self.竞赛任务文字.setVisible(False)
        self.竞赛区 = QWidget()
        竞赛布局 = QVBoxLayout(self.竞赛区)
        竞赛布局.setContentsMargins(0, 4, 0, 0)
        竞赛布局.setSpacing(5)
        for 件 in (self.竞赛文字, self.竞赛进度, self.竞赛任务文字):
            竞赛布局.addWidget(件)
        self.接下来卡.布局.addWidget(self.竞赛区)
        self.接下来卡.布局.addStretch(1)
        self.今日文字 = 省略标签("")
        self.今日文字.setObjectName("弱")
        self.接下来卡.布局.addWidget(self.今日文字)

        self.刚刚卡, self.刚刚副 = 带链接的卡片("刚刚", "全部日志 ›", lambda: 打开页面("日志"))
        self.刚刚列表 = 行列表("还没有动静。点上面的“开始”就会动起来。", 有条=False, 间距=8)
        self.刚刚卡.布局.addWidget(self.刚刚列表)
        self.刚刚卡.布局.addStretch(1)

        # 两列各排各的：一边内容多不会把另一边撑出一大块空白。
        下排 = QHBoxLayout()
        下排.setSpacing(12)
        for 列 in ((self.升级卡, self.刚刚卡), (self.接下来卡, self.阵容卡)):
            竖 = QVBoxLayout()
            竖.setSpacing(12)
            竖.addWidget(列[0])
            竖.addWidget(列[1], 1)
            下排.addLayout(竖, 1)
        布局.addLayout(下排, 1)
        self._排顶格(True)

    # ------------------------------------------------------------ 布局
    def _排顶格(self, 宽: bool):
        """够宽时四张卡一排；窄窗口里战况独占一排，免得字挤成一团。"""
        if 宽 == self._宽模式:
            return
        self._宽模式 = 宽
        while self.顶格.count():
            self.顶格.takeAt(0)
        for 列 in range(6):
            self.顶格.setColumnStretch(列, 0)
        if 宽:
            self.顶格.addWidget(self._战况, 0, 0)
            self.顶格.setColumnStretch(0, 5)
            for 序, 卡 in enumerate(self.资源卡.values(), 1):
                self.顶格.addWidget(卡, 0, 序)
                self.顶格.setColumnStretch(序, 3)
        else:
            self.顶格.addWidget(self._战况, 0, 0, 1, 3)
            for 序, 卡 in enumerate(self.资源卡.values()):
                self.顶格.addWidget(卡, 1, 序)
                self.顶格.setColumnStretch(序, 1)

    def resizeEvent(self, 事件):
        super().resizeEvent(事件)
        self._排顶格(self.width() >= 880)

    def showEvent(self, 事件):
        super().showEvent(事件)
        self.定时刷新(强制=True)

    # ------------------------------------------------------------ 刷新
    def 应用配色(self, 色):
        self.环.应用配色(色)
        for 卡 in self.资源卡.values():
            卡.应用配色(色)
        self.定时刷新(强制=True)

    def 定时刷新(self, 强制: bool = False):
        if not self.isVisible() and not 强制:
            return
        现在 = time.time()
        if 强制 or time.monotonic() >= self._下次重读:
            self._下次重读 = time.monotonic() + 重读间隔秒
            if 强制:
                self._下次慢读 = 0.0
            try:
                self._重读(现在)
            except Exception:
                记录当前异常()
        self._写升级(现在)
        self._写倒计时(现在)
        self._写刚刚()

    def _重读(self, 现在: float):
        from 任务流程.日常 import 部落战侦察
        from 模块 import 托管决策脑, 账号档案, 预告
        from 模块.学习 import 配兵探索

        库 = self.上下文.控制器.数据库
        状态 = getattr(库.获取最新完整状态(), "状态数据", None) or {}
        for 格 in 总览数据.资源列表(状态):
            if 格.世界 == "主世界":
                self.资源卡[格.名称].设置(格)
        档 = 账号档案.读取最新()
        工人读 = 状态.get("工人状态")
        self._升级 = 总览数据.正在升级(托管决策脑.读取档案(), 档, 现在, 工人读)
        工人 = 总览数据.工人数(状态, 档, 现在)
        self._早完 = 总览数据.提早结束几个(self._升级, 工人)
        self._没认出 = 0 if 工人 is None else max(
            0, 工人[1] - 工人[0] - sum(总览数据.占着工人(项) for 项 in self._升级))
        看的 = 总览数据.多久前(总览数据._数((工人读 or {}).get("更新时间")), 现在)
        self.升级副.setText(" · ".join(文 for 文 in (
            f"{档.大本营} 本" if 档 is not None else "",
            "" if 工人 is None else f"工人 {工人[1] - 工人[0]}/{工人[1]} 在忙",
            f"{看的}看的" if 工人 is not None and 看的 else "",
        ) if 文))
        self._写账号(状态, 现在)
        战斗 = 总览数据.读取战斗()
        今日 = self.上下文.控制器.今日概况().今日
        self._写战况(总览数据.整理战况(战斗, 今日, 现在))
        进行中, 快开始 = self._取活动()
        if time.monotonic() >= self._倒计时下次读:
            from 应用 import 倒计时

            self._倒计时下次读 = time.monotonic() + 倒计时隔多久读秒
            self._倒计时 = 倒计时.列(状态, 库.获取设置(), 现在)
        有了 = {项.名 for 项 in self._倒计时}                 # 上面已经在倒数的，下面不再写一遍
        进行中 = [项 for 项 in 进行中 if 项.名称 not in 有了]
        战 = [] if any(名.startswith("部落战") for 名 in 有了) else 部落战侦察.预告们(部落战侦察.读记录(库, 现在), 现在)
        接着 = 预告.接着做什么(库.获取设置(), 状态, 现在=现在, 数据库=库)
        self._写接下来(总览数据.接下来(self._升级, 进行中, 快开始, 现在, 部落战=战, 接着=接着), 现在)
        if 战斗 is self._上次战斗 and time.monotonic() < self._下次慢读:
            return
        self._上次战斗, self._下次慢读 = 战斗, time.monotonic() + 慢的隔多久秒
        self._接回放(总览数据.最漂亮一场(总览数据.今天的(战斗, 现在)))
        数据 = 配兵探索.生成学习界面数据(数据库=库, 档=档, 战斗记录们=战斗)
        self._写阵容(数据.get("探索行") or [])

    def _写账号(self, 状态: dict, 现在: float):
        from 应用 import 多账号概览
        from 模块 import 多账号隔离

        设置 = self.上下文.控制器.数据库.获取设置()
        索引 = 多账号隔离.读取索引()
        self.账号.写(
            多账号概览.全部账号(状态, getattr(设置, "账号模式", "大号"), 现在),
            轮流=getattr(设置, "轮流托管多个账号", False) is True, 想换到=索引.get("想换到"), 建议=索引.get("换号建议"),
            运行中=getattr(self.上下文.控制器, "状态", "") == "运行中", 现在=现在)

    def _写战况(self, 况: 总览数据.今日战况):
        self.环.设置(况.胜率)
        段 = [f"平均 {况.平均星数} 星"] if 况.平均星数 is not None else []
        if 况.连胜 >= 2:
            段.append(f"正在连赢 {况.连胜} 场")
        self.星行.设置文本(" · ".join(段) or "今天还没开打")
        self.高光.设置文本(f"🏅 {况.最漂亮}" if 况.最漂亮 else "")

    def _接回放(self, 项: dict | None):
        """最漂亮那场还留着截图才有「看回放」。"""
        from 应用 import 战斗回放

        self._回放场 = 战斗回放.找一场(项) if self.高光.全文() else None
        self.回放钮.setVisible(self._回放场 is not None)

    def _放回放(self):
        from 界面.回放 import 打开回放

        self.回放窗 = 打开回放(self._回放场, self.window())

    def _写升级(self, 现在: float):
        色 = self.上下文.配色
        种类色 = {"实验室": "#60A5FA", "战宠": "#34D399", "英雄": "#F472B6"}

        def 填(行, 项, _序):
            行.左.设置文本(("🌙 " if 项.世界 == "夜世界" else "") + 项.名称)
            行.小.setText(项.类别)
            行.右.setText(总览数据.剩余文字(项.剩余秒(现在)))
            行.右.setToolTip("完成时间 " + 总览数据.时刻文字(项.完成时间, 现在))
            行.条.上色(种类色.get(项.类别, 色.强调), 色.卡片描边)
            行.条.占比(项.进度(现在))

        self._升级 = [项 for 项 in self._升级 if 项.完成时间 > 现在]
        self.升级列表.显示(self._升级[:最多升级行], 填)
        多 = len(self._升级) - 最多升级行
        早 = getattr(self, "_早完", 0)
        话 = "，".join(段 for 段 in (
            f"还有 {多} 项" if 多 > 0 else "",
            f"有 {早} 个提早结束了，程序回到主页就去看是哪个" if 早 > 0 else "",
            f"还有 {self._没认出} 个工人在忙，没看到在升什么" if getattr(self, "_没认出", 0) > 0 else "") if 段)
        self.还有几项.setText(话)
        self.还有几项.setVisible(bool(话))

    def _写阵容(self, 探索行: list[dict]):
        色 = self.上下文.配色
        榜 = [*总览数据.阵容榜(探索行, "主世界", 连停用的=False), *总览数据.阵容榜(探索行, "夜世界", 最多=1)]
        奖牌 = ("🥇", "🥈", "🥉")

        def 填(行, 项, 序):
            夜 = 项["世界"] == "夜世界"
            行.左.设置文本(f"{'🌙' if 夜 else 奖牌[min(序, 2)]} {项['阵容名']}")
            行.左.setToolTip(项["构成"])
            行.小.setText(f"{项['场次']} 场")
            行.右.setText(f"{项['均星']:.2f} 星")
            行.右.setToolTip(f"2 星以上 {项['两星率']:.0%}，平均摧毁 {项['均摧毁']}%")
            行.条.上色(色.成功 if 序 == 0 or 夜 else 色.弱文字, 色.卡片描边)
            行.条.占比(项["均星"] / (6 if 夜 else 3))

        self.阵容列表.显示(榜, 填)
        self.阵容副.setText("程序自己试出来的" if 榜 else "")

    def _写接下来(self, 项们: list[总览数据.预告], 现在: float):
        图标 = {"升级": "🔨", "活动": "📅", "部落战": "⚔️"}

        def 填(行, 项, _序):
            行.左.设置文本(f"{图标.get(项.图标, '•')} {项.文字}")
            行.小.setText("")
            行.右.setText(总览数据.时刻文字(项.时间, 现在))

        self.接下来列表.显示(项们, 填)

    def _写倒计时(self, 现在: float):
        from 应用.倒计时 import 图标

        项们 = [项 for 项 in self._倒计时 if 项.截止 > 现在]
        while len(self.倒计时们) < len(项们):
            块 = 倒计时块()
            self.倒计时们.append(块)
            self.倒计时区.addWidget(块)
        for 序, 块 in enumerate(self.倒计时们):
            块.setVisible(序 < len(项们))
            if 序 >= len(项们):
                continue
            项 = 项们[序]
            块.名.setText(f"{图标.get(项.名, '⏳')} {项.名}")
            块.剩.setText(项.剩余(现在))
            块.说.setText(项.说)
            急 = 项.急(现在)
            if 块.property("urgent") != 急:
                for 件 in (块, 块.剩):
                    件.setProperty("urgent", 急)   # 样式表只认英文属性名
                    件.style().unpolish(件)
                    件.style().polish(件)

    def _写刚刚(self):
        条目 = self.上下文.聚合器.渲染("重点").条目[-7:][::-1]
        from 应用.日志模型 import 展示文本
        from 界面.主题 import 级别颜色

        def 填(行, 项, _序):
            行.左.设置文本(展示文本(项.内容))
            行.左.setStyleSheet(f"color: {级别颜色(self.上下文.配色, 项.级别)};")
            行.小.setText("")
            行.右.setText(time.strftime("%H:%M", time.localtime(项.时间戳)))

        self.刚刚列表.显示(条目, 填)

    # ------------------------------------------------------------ 部落竞赛
    def 写竞赛(self, 积分, 有效: bool, 已接: str, 提示: str):
        if 有效:
            self.竞赛文字.setText(f"部落竞赛 · {积分[0]} / {积分[1]}")
            self.竞赛进度.setRange(0, 积分[1])
            self.竞赛进度.setValue(min(积分[0], 积分[1]))
        else:
            self.竞赛文字.setText("部落竞赛 · 暂无积分")
            self.竞赛进度.setRange(0, 1)
            self.竞赛进度.setValue(0)
        self.竞赛任务文字.setText(已接)
        self.竞赛任务文字.setVisible(bool(已接))
        self.竞赛区.setVisible(有效 or bool(已接))
        self.竞赛文字.setToolTip(提示)
        self.竞赛进度.setToolTip(提示)


class _值持有:
    """今日统计里的一格：``值`` 是数字标签，提示写在整张卡上。"""

    def __init__(self, 值: QLabel, 外框: QWidget):
        self.值 = 值
        self._外框 = 外框

    def setToolTip(self, 文字: str):
        self._外框.setToolTip(文字)


__all__ = ["总览页", "胜率环", "细进度条", "资源卡", "大数", "格式化数量"]
