"""村庄、活动、阵容比较、AI 对话这几页的内容；由主窗口放进对应栏目。"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import time

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QPushButton, QScrollArea, QFrame, QSizePolicy, QStackedWidget, QTableWidget,
    QTableWidgetItem, QTabWidget, QToolButton, QVBoxLayout, QWidget,
)

from 应用.看账号 import 看哪个号
from 界面.组件 import 数据表, 标签, 横排, 竖滚动
from 界面.账号卡片 import 看号下拉
from 界面.本级卡 import 本级卡
from 界面.页面_总览 import 细进度条, 行列表
from 模块 import 今日活动, 升级建议, 本级进度, 知识库, 账号档案

def _时长(秒: float) -> str:
    分 = max(0, int(秒 // 60))
    天, 时 = 分 // 1440, 分 % 1440 // 60
    return f"{天} 天 {时} 小时" if 天 else f"{时} 小时 {分 % 60} 分" if 时 else f"{分} 分钟"


class _类别卡(QToolButton):
    """一类东西升到几成了；点一下，下面的表就换成这一类。"""

    def __init__(self, 名: str):
        super().__init__()
        self.setObjectName("类别卡")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(52)
        布局 = QVBoxLayout(self)
        布局.setContentsMargins(12, 8, 12, 9)
        布局.setSpacing(5)
        self.名 = QLabel(名)
        self.值 = 标签("", "次要")
        self.条 = 细进度条(5)
        for 件 in (self.名, self.值, self.条):
            件.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        布局.addLayout(横排(self.名, None, self.值))
        布局.addWidget(self.条)

    def 写(self, 进度: float | None):
        self.值.setText("—" if 进度 is None else f"{进度:.0%}")
        self.条.上色("#22C55E" if (进度 or 0) >= 0.8 else "#F59E0B", "rgba(128,136,150,0.22)")
        self.条.占比(进度 or 0)


class 玩家数据页(QWidget):
    """像 MAA 的“干员识别”：按“开始识别”才读，平时显示上一次的结果。

    数据来自游戏自带的“导出村庄数据”：大本营、建筑、兵种等级和升级剩余时间。
    """

    列 = ("名称", "等级", "数量", "最高", "状态")

    def __init__(self, 取资源=None, 目录=None, 控制器=None):
        super().__init__()
        self._取资源, self._目录, self._档, self._控制器 = 取资源, 目录, None, 控制器
        self._识别前时间 = None
        self._看 = 看哪个号(控制器) if 控制器 is not None and 目录 is None else None
        self.选号 = 看号下拉(self._看, self.刷新) if self._看 is not None else None
        self._盯换号 = QTimer(self)            # 程序换了号，这一页也跟着换
        self._盯换号.setInterval(3000)
        self._盯换号.timeout.connect(lambda: self.刷新() if self.选号.更新() else None)
        内容 = QWidget()
        底层 = QVBoxLayout(self)
        底层.setContentsMargins(0, 0, 0, 0)
        底层.addWidget(竖滚动(内容))
        外层 = QVBoxLayout(内容)
        外层.setContentsMargins(16, 14, 16, 16)
        外层.setSpacing(10)
        self.导入按钮 = QPushButton("从剪贴板导入")
        self.导入按钮.setToolTip("不想让程序操作时用：游戏里点 头像 → 设置 → 更多设置 → 数据导出 → 复制，再点这里")
        self.导入按钮.clicked.connect(self._导入)
        self.识别按钮 = QPushButton("开始识别")
        self.识别按钮.setObjectName("主按钮")
        self.识别按钮.setToolTip("读一次大本营、建筑、兵种、王、装备的等级。停着时约 1 分钟；正在打就等这场打完再读")
        self.识别按钮.clicked.connect(self._开始识别)
        self.识别按钮.setVisible(控制器 is not None)
        self.大标题 = 标签("我的村庄", "页标题")
        self.读取时间 = 标签("", "弱")
        外层.addLayout(横排(self.大标题, *([self.选号] if self.选号 else []), self.读取时间, None, self.导入按钮, self.识别按钮))
        self._识别计时 = QTimer(self)
        self._识别计时.setInterval(1000)
        self._识别计时.timeout.connect(self._看进度)
        self._评, self._看本 = None, 0
        self.本级卡 = 本级卡()
        self.本级卡.看哪本.connect(self._看哪本)
        self.本级卡.setVisible(False)
        外层.addWidget(self.本级卡)
        self.类别卡们: dict[str, _类别卡] = {}
        self._类别格 = QGridLayout()
        self._类别格.setSpacing(8)
        外层.addLayout(self._类别格)
        self.概况 = 标签("", 换行=True)
        self._概况框 = QScrollArea()
        self._概况框.setWidgetResizable(True)
        self._概况框.setFrameShape(QFrame.NoFrame)
        self._概况框.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._概况框.setWidget(self.概况)
        self.概况.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self._概况框.setVisible(False)
        self.细看按钮 = QPushButton("▸ 建议和详情")
        self.细看按钮.setObjectName("链接")
        self.细看按钮.setCheckable(True)
        self.细看按钮.setCursor(Qt.PointingHandCursor)
        self.细看按钮.toggled.connect(self._看详情)
        self.世界, self.类别 = QComboBox(), QComboBox()
        self.世界.addItems(["主世界", "夜世界"])
        self.进度 = 标签("", "次要")
        外层.addLayout(横排(self.世界, self.类别, self.进度, None, self.细看按钮))
        外层.addWidget(self._概况框, 1)
        self.表 = 数据表(self.列, 伸展=0, 贴合=(4,))
        for 件 in (self.表, self._概况框):        # 窗口小的时候整页往下滚，不把表压成一行
            件.setMinimumHeight(210)
        外层.addWidget(self.表, 1)
        self.提示 = 标签("", "弱", 换行=True)
        外层.addWidget(self.提示)
        self.世界.currentIndexChanged.connect(self._换世界)
        self.类别.currentIndexChanged.connect(self._填表)

    def showEvent(self, 事件):
        super().showEvent(事件)
        if self.选号 is not None:
            self.选号.更新()
            self._盯换号.start()
        self.刷新()
        if self._控制器 is not None and self._控制器.识别中:
            self._识别计时.start()
        self._看进度()

    def hideEvent(self, 事件):
        self._盯换号.stop()
        super().hideEvent(事件)

    @property
    def _看别的号(self) -> bool:
        return self._看 is not None and not self._看.是当前

    def _多个号(self) -> bool:
        return self.选号 is not None and self.选号.count() > 1

    def _档案目录(self):
        return self._看.档案目录() if self._看别的号 else self._目录

    def 刷新(self):
        for 钮 in (self.导入按钮, self.识别按钮):      # 读档案要在那个号里读，看别的号时不能点
            钮.setVisible(not self._看别的号 and (钮 is self.导入按钮 or self._控制器 is not None))
        self._档 = 账号档案.读取最新(self._档案目录())
        try:
            self._评 = 本级进度.评价(self._档) if self._档 else None
        except Exception:                       # 资料读不全时只是不显示评分，下面的表照看
            记录当前异常()
            self._评 = None
        if self._档 is None or self._看本 > self._档.大本营:
            self._看本 = 0
        self._写概况()
        self._换世界()

    def _看详情(self, 开: bool):
        """详情很长，跟表格轮流占同一块地方。"""
        self.细看按钮.setText(("▾ 回到表格" if 开 else "▸ 建议和详情"))
        self._概况框.setVisible(开)
        self.表.setVisible(not 开)

    def _看哪本(self, 本: int):
        self._看本 = 0 if self._档 is None or 本 == self._档.大本营 else 本
        self.细看按钮.setChecked(False)
        self._填表()

    def _在比(self) -> int:
        """表格现在跟几本的上限比；0 = 不比（夜世界、没有评分）。"""
        if self._评 is None or self.世界.currentText() != "主世界":
            return 0
        return self._看本 or self._评.大本营

    def _差几样(self, 本: int) -> int:
        return sum(行.等级 < 行.最高 for 类 in 本级进度.权重 for 行 in 本级进度.对照(self._档, 类, 本))

    def _写类别卡(self):
        世界, 比 = self.世界.currentText(), self._在比()
        self.本级卡.setVisible(bool(比))
        各类 = {}
        if 比:
            self.本级卡.写(self._评, self._档.工人(time.time())[1], 本级进度.不认识的(self._档), 比,
                       self._差几样(比) if self._看本 else 0)
            各类 = ({项.类别: 项.占比 for 项 in self._评.类别们} if 比 == self._评.大本营
                    else 本级进度.各类按那一本(self._档, 比))
        有 = [类 for 类 in 账号档案.类别顺序 if self._档 and self._档.某类(类, 世界) and self._档.进度(类, 世界) is not None]
        for 序, 类 in enumerate(有):
            卡 = self.类别卡们.get(类)
            if 卡 is None:
                卡 = self.类别卡们[类] = _类别卡(类)
                卡.clicked.connect(lambda _=False, 类=类: self._选类别(类))
            self._类别格.addWidget(卡, 序 // 5, 序 % 5)
            卡.写(各类[类] if 类 in 各类 else None if self._看本 and 比 else self._档.进度(类, 世界))
        for 类, 卡 in self.类别卡们.items():
            卡.setVisible(类 in 有)
            卡.setChecked(类 == self.类别.currentText())

    def _选类别(self, 类: str):
        self.类别.setCurrentText(类)
        self.细看按钮.setChecked(False)
        self._写类别卡()

    def _开始识别(self):
        self._识别前时间 = self._档.时间 if self._档 else 0
        self.提示.setText(self._控制器.识别玩家数据())
        self._看进度()
        if self._控制器.识别中:
            self._识别计时.start()

    def _看进度(self):
        在识别 = self._控制器 is not None and self._控制器.识别中
        self.识别按钮.setEnabled(not 在识别)
        self.识别按钮.setText("识别中…" if 在识别 else "开始识别")
        if 在识别 or not self._识别计时.isActive():
            return
        self._识别计时.stop()
        self.刷新()
        新 = self._档 is not None and self._档.时间 > (self._识别前时间 or 0)
        if not 新:
            self.提示.setText("这次没读到，下面还是上一次的结果。原因看主界面的日志；也可以在游戏里复制后点“从剪贴板导入”。")

    def _导入(self):
        try:
            账号档案.保存(QGuiApplication.clipboard().text(), self._目录)
        except 账号档案.导出格式错误:
            self.提示.setText("剪贴板里不是村庄数据。请在游戏里点：头像 → 设置 → 更多设置 → 数据导出 → 复制。")
            return
        except OSError as 异常:
            self.提示.setText(f"保存失败：{异常}")
            return
        self.刷新()

    def _写概况(self):
        档 = self._档
        if 档 is None:
            self.大标题.setText("村庄" if self._多个号() else "我的村庄")
            话 = ("还没有数据，换到这个号以后程序会自己读" if self._看别的号
                 else "还没有数据，托管时程序会自己读，也可以点右边“开始识别”")
            self.读取时间.setText(话)
            self.概况.setText(话)
            self.提示.setText("")
            return
        现在 = time.time()
        空闲, 总数 = 档.工人(现在)
        self.大标题.setText("村庄" if self._多个号() else f"{档.大本营} 本")      # 选号框里已经写了几本
        self.读取时间.setText(f"夜世界 {档.夜世界大本营} 本 · 工人 {总数 - 空闲}/{总数} 在忙 · "
                          + time.strftime("%m-%d %H:%M 读的", time.localtime(档.时间)))
        行 = [f"{档.大本营} 本（夜世界 {档.夜世界大本营} 本）　工人空闲 {空闲}/{总数}　识别于 "
              + time.strftime("%m-%d %H:%M", time.localtime(档.时间))]
        资源 = self._取资源() if callable(self._取资源) and not self._看别的号 else None
        if 资源:
            储罐 = 资源.get("储罐容量档案") if isinstance(资源.get("储罐容量档案"), dict) else {}
            主罐 = 储罐.get("主世界") if isinstance(储罐.get("主世界"), dict) else {}
            主段 = []
            for 名 in ("金币", "圣水", "黑油"):
                if 资源.get(名) is not None:
                    限 = int((主罐.get(名) or {}).get("上限", 0) or 0)
                    主段.append(f"{名} {int(资源[名]):,}/{限:,}" if 限 > 0 else f"{名} {int(资源[名]):,}")
            if 主段:
                行.append("主世界：" + "　".join(主段))
            夜资 = 资源.get("夜世界资源") if isinstance(资源.get("夜世界资源"), dict) else {}
            夜罐 = 储罐.get("夜世界") if isinstance(储罐.get("夜世界"), dict) else {}
            夜段 = []
            for 名 in ("金币", "圣水"):
                if 夜资.get(名) is not None:
                    限 = int((夜罐.get(名) or {}).get("上限", 0) or 0)
                    夜段.append(f"{名} {int(夜资[名]):,}/{限:,}" if 限 > 0 else f"{名} {int(夜资[名]):,}")
            if 夜段:
                行.append("夜世界：" + "　".join(夜段))
        行.append("可用的王：" + ("、".join(f"{项.名称} {项.等级} 级" for 项 in 档.可用英雄(现在)) or "都在升级"))
        战宠概 = 知识库.英雄战宠战力摘要(档, 现在)
        if 战宠概.get("可用战宠") or 战宠概.get("升级中战宠"):
            宠段 = [f"可用战宠：{'、'.join(战宠概['可用战宠']) or '无'}"]
            if 战宠概.get("升级中战宠"):
                宠段.append(f"升级中：{'、'.join(战宠概['升级中战宠'])}")
            if 战宠概.get("推荐配宠"):
                宠段.append("推荐配宠：" + "、".join(f"{英}+{宠}" for 英, 宠 in 战宠概["推荐配宠"].items()))
            行.append("；".join(宠段))
        from 模块.装备建议 import 建议文字
        建议 = 建议文字(档, (资源 or {}).get("装备矿石"), 现在)
        if 建议:
            行.append(建议)
        升级中 = 档.升级中(现在)
        if 升级中:
            行.append("最快完成：" + "；".join(
                f"{项.名称}（还要 {_时长(项.完成时间 - 现在)}）" for 项 in 升级中[:3]))
        提醒 = 账号档案.空闲提醒(档, 现在)
        if 提醒:
            行.append("现在空着：" + "、".join(提醒))
        行 += [f"建议　{文}" for 文 in 升级建议.现在可以做(档, 现在=现在)]
        旧 = 账号档案.读取上一天(档, self._档案目录())
        变化 = 账号档案.变化(旧, 档) if 旧 else []
        if 变化:
            行.append(f"比 {time.strftime('%m-%d', time.localtime(旧.时间))} 多了：" + "、".join(变化[:8]))
        self.概况.setText("\n".join(行))
        self.提示.setText("“最高”按已收录的资料计算，游戏更新后可能偏低。"
                        + (f"有 {len(档.未收录)} 种新内容还没有中文名。" if 档.未收录 else ""))

    def _换世界(self, *_):
        世界, 原类 = self.世界.currentText(), self.类别.currentText()
        self.类别.blockSignals(True)
        self.类别.clear()
        if self._档:
            self.类别.addItems([类 for 类 in 账号档案.类别顺序 if self._档.某类(类, 世界)])
            self.类别.setCurrentIndex(max(0, self.类别.findText(原类)))
        self.类别.blockSignals(False)
        self._填表()

    def _填表(self, *_):
        档, 世界, 类, 比 = self._档, self.世界.currentText(), self.类别.currentText(), self._在比()
        self._写类别卡()
        现在 = time.time()
        if 比 and 类 in 本级进度.权重:
            行们 = 本级进度.对照(档, 类, 比)
            进度 = 本级进度.各类按那一本(档, 比).get(类) if self._看本 else next(
                (项.占比 for 项 in self._评.类别们 if 项.类别 == 类), None)
            self.进度.setText(f"{比} 本的上限做到 {进度:.0%}" if 进度 is not None else f"{比} 本还没有{类}")
        else:
            项们 = sorted(档.某类(类, 世界), key=lambda 项: (-项.还差, 项.名称)) if 档 and 类 else []
            行们 = [本级进度.对照行(项.名称, 项.等级, 项.数量, 项.上限 or 0, 项) for 项 in 项们]
            进度 = 档.进度(类, 世界) if 项们 else None
            self.进度.setText(f"完成 {进度:.0%}" if 进度 is not None else "")
        self.表.setRowCount(len(行们))
        for 序, 行 in enumerate(行们):
            完成 = (行.项.完成时间 or 0) if 行.项 is not None else 0
            状态 = ("还没有" if 行.项 is None else f"升级中，还要 {_时长(完成 - 现在)}" if 完成 > 现在
                    else "资料未收录" if not 行.最高 else "到上限了" if 行.等级 >= 行.最高 else f"还差 {行.最高 - 行.等级} 级")
            for 列, 值 in enumerate((行.名称, 行.等级 or "—", 行.数量, 行.最高 or "—", 状态)):
                self.表.setItem(序, 列, QTableWidgetItem(str(值)))


class 今日活动页(QWidget):
    """现在有什么活动、还剩多久、什么快开始，以及程序管不管。"""

    列 = ("活动", "时间", "程序会做吗")

    def __init__(self, 取活动=None, 控制器=None):
        super().__init__()
        self._取活动, self._控制器 = 取活动, 控制器
        外层 = QVBoxLayout(self)
        外层.setContentsMargins(16, 14, 16, 16)
        外层.setSpacing(10)
        外层.addWidget(标签("活动", "页标题"))
        self.表 = 数据表(self.列, 伸展=2, 贴合=(0, 1))
        外层.addWidget(self.表, 1)
        self.固定 = 标签("", "次要", 换行=True)
        外层.addWidget(self.固定)
        self.提示 = 标签("", "弱", 换行=True)
        外层.addWidget(self.提示)

    def showEvent(self, 事件):
        super().showEvent(事件)
        self.刷新()

    def 刷新(self, 现在: float | None = None):
        现在 = time.time() if 现在 is None else 现在
        进行中, 快开始 = self._取活动() if callable(self._取活动) else ([], [])
        try:
            设置 = self._控制器.数据库.获取设置()
        except Exception:
            记录当前异常()
            设置 = None
        行们 = []
        for 项 in 进行中:
            if 项.主要:
                行们.append((项.名称, f"进行中，剩 {今日活动.时长(项.结束 - 现在)}" if 项.结束 else "进行中",
                           今日活动.程序会做(项.名称, 设置)))
        for 项 in 快开始:
            行们.append((项.名称, f"{项.开始文字(现在)} 开始", 今日活动.程序会做(项.名称, 设置)))
        for 项 in 进行中:
            if not 项.主要:
                行们.append((项.名称, f"剩 {今日活动.时长(项.结束 - 现在)}", "皮肤或公告，不用管"))
        self.表.setRowCount(len(行们))
        for 行, 值们 in enumerate(行们):
            for 列, 值 in enumerate(值们):
                self.表.setItem(行, 列, QTableWidgetItem(值))
        铸造中 = any("铸造" in 项.名称 for 项 in 进行中)
        self.固定.setText("固定刷新\n" + "\n".join("· " + 文 for 文 in 今日活动.固定刷新(现在, 铸造中)))
        self.提示.setText(
            "活动名称和剩余时间来自游戏里的“活动”页，程序每天看一次。"
            if any(项.来源 == "游戏" and 项.结束 for 项 in 进行中)
            else "还没读过游戏里的“活动”页，先用随程序带的日历，可能不全。打完第一场后会自动读一次，或到“玩家数据”点“开始识别”。"
        )


class 学习页(QWidget):
    """看程序从自己的战斗里学到什么（试打阵容、实战出战、英雄战宠、技能与选边打法）；也从这里开始“记录我手动打”。"""

    列 = ("打法", "场数", "2 星以上", "3 星", "平均杯", "最近 20 场")
    阵容列 = ("世界", "阵容名称", "配兵构成", "状态", "场数", "均星", "2 星以上", "3 星", "均摧毁", "评分")
    实打列 = ("实际出战阵容（含兵种与英雄）", "是哪一套", "场数", "均星", "2 星以上", "3 星", "均摧毁", "战宠状态", "最近一次")

    def __init__(self, 控制器=None, 目录=None, 数据库=None, 看=None):
        super().__init__()
        self._控制器, self._目录, self._看 = 控制器, 目录, 看
        self._数据库 = 数据库
        外层 = QVBoxLayout(self)
        外层.setContentsMargins(0, 0, 0, 0)
        外层.setSpacing(8)
        self.示范按钮 = QPushButton("记录我手动打")
        self.示范按钮.setToolTip("你自己在模拟器里打，程序只截图，不点任何东西。用来学你怎么选边、什么时候下王")
        self.示范按钮.clicked.connect(self._切换示范)
        self.示范按钮.setVisible(控制器 is not None)
        self.试打法 = QCheckBox("轮流试几种进攻方向，好的多用，差的停用")
        self.试打法.setToolTip("只影响空军主力从哪一侧进攻，不改军队、不花宝石。关掉就一直用现在的打法")
        self.试打法.toggled.connect(self._切换试打法)
        self.试打法.setVisible(控制器 is not None)
        外层.addLayout(横排(self.试打法, None, self.示范按钮))
        self.排行 = {世: 行列表("还没有成绩。", 间距=9) for 世 in ("主世界", "夜世界")}
        排行格 = QHBoxLayout()
        排行格.setSpacing(24)
        for 世, 列 in self.排行.items():
            竖 = QVBoxLayout()
            竖.setSpacing(8)
            竖.addWidget(标签(世 + ("（满分 3 星）" if 世 == "主世界" else "（满分 6 星）"), "次要"))
            竖.addWidget(列)
            竖.addStretch(1)
            排行格.addLayout(竖, 1)
        self.排行区 = QWidget()
        self.排行区.setLayout(排行格)
        排行格.setContentsMargins(0, 4, 0, 4)
        外层.addWidget(self.排行区)
        self.细看按钮 = QPushButton("▸ 全部数据")
        self.细看按钮.setObjectName("链接")
        self.细看按钮.setCheckable(True)
        self.细看按钮.setCursor(Qt.PointingHandCursor)
        self.细看按钮.toggled.connect(self._看全部)
        外层.addWidget(self.细看按钮, 0, Qt.AlignLeft)
        self.概况 = 标签("", 换行=True)
        外层.addWidget(self.概况)
        self.战宠概况 = 标签("", "次要", 换行=True)
        外层.addWidget(self.战宠概况)
        self.技能概况 = 标签("", "次要", 换行=True)
        外层.addWidget(self.技能概况)

        self.标签页 = QTabWidget()
        self.标签页.setVisible(False)
        # 1) 试打阵容记录（主世界 + 夜世界，写明阵容名称与具体配兵）
        阵容容器 = QWidget()
        阵容布 = QVBoxLayout(阵容容器)
        阵容布.setContentsMargins(0, 6, 0, 0)
        self.阵容表 = 数据表(self.阵容列, 伸展=2)
        阵容布.addWidget(self.阵容表, 1)
        self.标签页.addTab(阵容容器, "试过的阵容")

        # 2) 实战出战明细（按每场真实兵栏阵容统计，便于分辨带几个英雄/战宠对胜率的影响）
        实打容器 = QWidget()
        实打布 = QVBoxLayout(实打容器)
        实打布.setContentsMargins(0, 6, 0, 0)
        self.实打表 = 数据表(self.实打列, 伸展=0)
        实打布.addWidget(self.实打表, 1)
        self.标签页.addTab(实打容器, "实际上场")

        # 3) 选边打法对比（保留原有 self.表 / self.进度）
        打法容器 = QWidget()
        打法布 = QVBoxLayout(打法容器)
        打法布.setContentsMargins(0, 6, 0, 0)
        self.进度 = 标签("", "次要", 换行=True)
        打法布.addWidget(self.进度)
        self.表 = 数据表(self.列, 伸展=0)
        打法布.addWidget(self.表, 1)
        self.标签页.addTab(打法容器, "进攻方向")

        外层.addWidget(self.标签页, 1)
        self.提示 = 标签("", "弱", 换行=True)
        外层.addWidget(self.提示)
        self._撑 = QWidget()
        外层.addWidget(self._撑, 1)
        self._计时 = QTimer(self)
        self._计时.setInterval(5000)
        self._计时.timeout.connect(self.刷新)

    def showEvent(self, 事件):
        super().showEvent(事件)
        self.刷新()
        self._计时.start()

    def hideEvent(self, 事件):
        self._计时.stop()
        super().hideEvent(事件)

    def _看全部(self, 开: bool):
        self.细看按钮.setText("▾ 回到排行" if 开 else "▸ 全部数据")
        self.标签页.setVisible(开)
        for 件 in (self.排行区, self._撑, self.概况):
            件.setVisible(not 开)
        self.战宠概况.setVisible(not 开 and bool(self.战宠概况.text()))
        self.技能概况.setVisible(not 开 and bool(self.技能概况.text()))

    def _写排行(self, 探索行: list[dict]):
        from 应用.总览数据 import 阵容榜

        for 世, 列 in self.排行.items():
            满 = 3 if 世 == "主世界" else 6

            def 填(行, 项, 序, 满=满):
                最佳 = 项["状态"] == "★ 当前最佳"
                行.左.设置文本(("🥇 " if 序 == 0 else "") + 项["阵容名"])
                行.左.setToolTip(项["构成"])
                行.小.setText("在用" if 最佳 else 项["状态"].replace("已早退", "打不过，停用"))
                行.右.setText(f"{项['均星']:.2f} 星 · {项['场次']} 场")
                行.右.setToolTip(f"2 星以上 {项['两星率']:.0%}，三星 {项['三星']} 场，平均摧毁 {项['均摧毁']}%")
                行.条.上色("#22C55E" if 最佳 else "#6B7280", "rgba(128,136,150,0.22)")
                行.条.占比(项["均星"] / 满)

            列.显示(阵容榜(探索行, 世, 最多=6, 最少场次=1), 填)

    def _切换示范(self):
        if self._控制器.示范中:
            self._控制器.停止("界面停止按钮")
            self.提示.setText("正在停止记录，请稍等几秒。")
        else:
            self.提示.setText(self._控制器.记录示范())
        self._刷新按钮()

    def _切换试打法(self, 开: bool):
        self._控制器.设自动试打法(开)
        self.刷新()

    def _刷新按钮(self):
        在记 = self._控制器 is not None and self._控制器.示范中
        self.示范按钮.setText("停止记录" if 在记 else "记录我手动打")

    def 刷新(self):
        from 任务流程.主世界打鱼 import 战斗档案
        from 模块.学习 import 打法库, 示范, 配兵探索, 选择器, 评估

        self._刷新按钮()
        开 = self._控制器 is not None and self._控制器.自动试打法 is True
        self.试打法.blockSignals(True)
        self.试打法.setChecked(开)
        self.试打法.blockSignals(False)
        目录 = self._目录 or 战斗档案.档案目录()
        打的 = self._看.战斗() if self._看 is not None else 战斗档案.读取(目录) if 目录 else []
        手动 = 示范.读取全部(目录 / 示范.目录名) if 目录 else []
        总 = 评估.汇总(打的)
        if not 总["场次"]:
            self.概况.setText("还没有战斗记录。让程序打几场主世界，这里就有数字。")
        else:
            低, 高 = 总["两星区间"]
            丢 = 总["丢星"]
            self.概况.setText("\n".join((
                f"一共 {总['场次']} 场：2 星以上 {总['两星率']:.0%}（大约在 {低:.0%}～{高:.0%} 之间），3 星 {总['三星']} 场",
                f"按排位算，平均一场 {总['平均杯']:.1f} 杯，12 场大约 {总['平均杯'] * 12:.0f} 杯",
                f"丢星：过了一半但大本营没掉 {丢.get('大本营没掉', 0)} 场；"
                f"0 星 {丢.get('大本营没掉，也不到一半', 0)} 场；大本营掉了但不到一半 {丢.get('不到一半', 0)} 场",
            )))
        数据库 = self._数据库 if self._数据库 is not None else getattr(self._控制器, "数据库", None)
        档 = None
        if self._看 is not None and not self._看.是当前:
            数据库, 档 = self._看.库(), self._看.档案()
        界面数据 = 配兵探索.生成学习界面数据(数据库=数据库, 档=档, 战斗记录们=打的)
        战宠说明 = str((界面数据.get("英雄战宠") or {}).get("说明") or "")
        看排行 = not self.细看按钮.isChecked()
        self.战宠概况.setVisible(看排行 and bool(战宠说明))
        self.战宠概况.setText(f"英雄与战宠强度：{战宠说明}" if 战宠说明 else "")
        技能说明 = str(界面数据.get("技能摘要") or "")
        self.技能概况.setVisible(看排行 and bool(技能说明))
        self.技能概况.setText(技能说明)

        探索行 = 界面数据.get("探索行") or []
        self._写排行(探索行)
        self.阵容表.setRowCount(len(探索行))
        for 行, 项 in enumerate(探索行):
            值们 = (
                项["世界"], 项["阵容名"], 项["构成"], 项["状态"],
                项["场次"], f"{项['均星']:.2f}" if 项["场次"] else "—",
                f"{项['两星率']:.0%}" if 项["场次"] else "—",
                项["三星"] if 项["场次"] else "—",
                f"{项['均摧毁']:.1f}%" if 项["场次"] else "—",
                f"{项['评分']:.1f}" if 项["场次"] else "—",
            )
            for 列, 值 in enumerate(值们):
                self.阵容表.setItem(行, 列, QTableWidgetItem(str(值)))

        实打行 = 界面数据.get("实打行") or []
        self.实打表.setRowCount(len(实打行))
        for 行, 项 in enumerate(实打行):
            值们 = (
                项["阵容"], 项["归属预设"], 项["场次"],
                f"{项['均星']:.2f}", f"{项['两星率']:.0%}", 项["三星"],
                f"{项['均摧毁']:.1f}%", 项["战宠"],
                time.strftime("%m-%d %H:%M", time.localtime(项["最近"])) if 项.get("最近") else "—",
            )
            for 列, 值 in enumerate(值们):
                self.实打表.setItem(行, 列, QTableWidgetItem(str(值)))

        最近阵容 = next((项["阵容"] for 项 in reversed(打的) if 项.get("阵容")), "")
        self.进度.setVisible(开)
        self.进度.setText(选择器.进度说明(打法库.读取(), 打的, 最近阵容))
        行们 = [(名, 成绩, [项 for 项 in 打的 if 评估.打法名(项) == 名]) for 名, 成绩 in 评估.按打法汇总(打的)]
        if 手动:
            行们.append(("你手动打的", 评估.汇总(手动), 手动))
        self.表.setRowCount(len(行们))
        for 行, (名, 成绩, 项们) in enumerate(行们):
            近 = 评估.汇总(项们[-20:])
            值们 = (名, 成绩["场次"], f"{成绩['两星率']:.0%}", 成绩["三星"], f"{成绩['平均杯']:.1f}", f"{近['平均杯']:.1f} 杯")
            for 列, 值 in enumerate(值们):
                self.表.setItem(行, 列, QTableWidgetItem(str(值)))
        if not self.提示.text():
            self.提示.setText(
                "程序打资源时会自己换阵容比较，哪套星星多就多用哪套。没带满兵的场次不算。"
            )


class _AI管家线程(QThread):
    """听懂一句话要问一下内置 AI（半秒到几秒），放到后台，窗口不会卡。"""
    收到回复 = Signal(object)

    def __init__(self, 话: str, 控制器, 父=None):
        super().__init__(父)
        self._话, self._控制器 = 话, 控制器

    def run(self):
        from 应用 import AI管家
        from 模块 import 本地模型助手

        try:
            库 = self._控制器.数据库
            配置 = 本地模型助手.从设置读取配置(库.获取设置())
            果 = AI管家.回(self._话, 库, self._控制器, 配置=配置 if 配置.get("启用") else None)
        except Exception as 异常:
            记录当前异常()
            果 = AI管家.回复(f"这句出错了，没办成：{异常}", 成=False)
        self.收到回复.emit(果)


class AI决策页(QWidget):
    """与高级暗黑/浅色主题融为一体的原生气泡对话面板 + 决策记录与经验库视图。"""

    def __init__(self, 控制器=None, *, 紧凑: bool = False):
        super().__init__()
        self._控制器 = 控制器
        self._紧凑 = bool(紧凑)
        self._对话线程: _AI管家线程 | None = None
        self._思考气泡: QWidget | None = None

        外层 = QVBoxLayout(self)
        外层.setContentsMargins(0, 4, 0, 0) if self._紧凑 else 外层.setContentsMargins(20, 14, 20, 14)
        外层.setSpacing(8 if self._紧凑 else 10)

        # ---- 顶部精简状态栏 + 胶囊视图切换（无笨重嵌套 Tab 边框） ----
        顶行 = QHBoxLayout()
        顶行.setContentsMargins(0, 0, 0, 0)
        顶行.setSpacing(8)

        self._状态点 = QLabel("●")
        self._状态点.setStyleSheet("color: #6B7280; font-size: 10px; background: transparent;")
        顶行.addWidget(self._状态点)

        self.概况 = QLabel("正在读取本地 AI…")
        self.概况.setStyleSheet("color: #9CA3AF; font-size: 12px; background: transparent;")
        self.概况.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.概况.setWordWrap(not self._紧凑)
        顶行.addWidget(self.概况, 1)

        self._模式切换组 = QButtonGroup(self)
        self._模式切换组.setExclusive(True)
        self._切对话按钮 = QPushButton("对话")
        self._切记录按钮 = QPushButton("记录")
        for idx, 钮 in enumerate((self._切对话按钮, self._切记录按钮)):
            钮.setCheckable(True)
            钮.setCursor(Qt.PointingHandCursor)
            钮.setStyleSheet(
                "QPushButton { background: rgba(255,255,255,0.04); color: #9CA3AF; "
                "border: 1px solid rgba(255,255,255,0.08); border-radius: 11px; "
                "padding: 3px 11px; font-size: 12px; }"
                "QPushButton:hover { color: #F3F4F6; border-color: rgba(255,255,255,0.16); }"
                "QPushButton:checked { background: rgba(245,158,11,0.16); color: #FDE68A; "
                "border-color: rgba(245,158,11,0.45); font-weight: 600; }"
            )
            self._模式切换组.addButton(钮, idx)
            顶行.addWidget(钮)
        self._切对话按钮.setChecked(True)

        self.清空对话按钮 = QPushButton("清空")
        self.清空对话按钮.setCursor(Qt.PointingHandCursor)
        self.清空对话按钮.setToolTip("只清空聊天气泡；吩咐过的、学到的都还在")
        self.清空对话按钮.setStyleSheet(
            "QPushButton { background: transparent; color: #6B7280; border: none; "
            "padding: 3px 6px; font-size: 12px; }"
            "QPushButton:hover { color: #F3F4F6; }"
        )
        self.清空对话按钮.clicked.connect(self._清空对话)
        顶行.addWidget(self.清空对话按钮)
        外层.addLayout(顶行)

        # ---- 内容切换栈：0 = 气泡对话页，1 = 决策记录与经验库 ----
        self.子页签 = QStackedWidget()
        外层.addWidget(self.子页签, 1)

        # ==== 子页 0：原生暗黑圆角气泡聊天页 ====
        聊页 = QWidget()
        聊布局 = QVBoxLayout(聊页)
        聊布局.setContentsMargins(0, 0, 0, 0)
        聊布局.setSpacing(8)

        self.聊天滚动 = QScrollArea()
        self.聊天滚动.setWidgetResizable(True)
        self.聊天滚动.setFrameShape(QFrame.NoFrame)
        self.聊天滚动.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.聊天滚动.setStyleSheet(
            "QScrollArea { background: #0F1115; border: 1px solid rgba(255,255,255,0.07); border-radius: 12px; }"
        )
        self._消息容器 = QWidget()
        self._消息容器.setStyleSheet("background: #0F1115;")
        self._消息布局 = QVBoxLayout(self._消息容器)
        self._消息布局.setContentsMargins(12, 12, 12, 12)
        self._消息布局.setSpacing(10)
        self._消息布局.addStretch(1)
        self.聊天滚动.setWidget(self._消息容器)
        聊布局.addWidget(self.聊天滚动, 1)

        # 轻盈胶囊快捷提问条
        快捷行 = QHBoxLayout()
        快捷行.setContentsMargins(0, 0, 0, 0)
        快捷行.setSpacing(6)
        快捷项 = (
            ("在做什么", "你现在在做什么"),
            ("工人几点空", "工人什么时候有空"),
            ("先升什么好", "下一步先升什么比较好"),
            ("刚才那场", "刚才那场打得怎样，下次怎么改"),
            ("学到了什么", "你学到了什么"),
            ("部落战", "部落战什么时候打"),
        )
        for 短标, 完整问 in 快捷项:
            胶囊 = QPushButton(短标)
            胶囊.setCursor(Qt.PointingHandCursor)
            胶囊.setToolTip(完整问)
            胶囊.setStyleSheet(
                "QPushButton { background: rgba(255,255,255,0.035); color: #CBD5E1; "
                "border: 1px solid rgba(255,255,255,0.08); border-radius: 12px; "
                "padding: 4px 10px; font-size: 11.5px; }"
                "QPushButton:hover { background: rgba(245,158,11,0.14); color: #FDE68A; "
                "border-color: rgba(245,158,11,0.42); }"
            )
            胶囊.clicked.connect(lambda _=False, q=完整问: self._快捷提问(q))
            快捷行.addWidget(胶囊)
        快捷行.addStretch(1)
        聊布局.addLayout(快捷行)

        # 一体化现代输入条（ChatGPT / Orca 风格统一圆角胶囊框）
        输入壳 = QFrame()
        输入壳.setObjectName("AI输入壳")
        输入壳.setStyleSheet(
            "QFrame#AI输入壳 { background: #12151B; border: 1px solid rgba(255,255,255,0.12); "
            "border-radius: 12px; }"
            "QFrame#AI输入壳:focus-within { border-color: rgba(245,158,11,0.55); }"
        )
        输入行 = QHBoxLayout(输入壳)
        输入行.setContentsMargins(10, 5, 6, 5)
        输入行.setSpacing(6)

        self.输入框 = QLineEdit()
        self.输入框.setPlaceholderText("问我，或者直接叫我做：先升女皇、去看副号、今晚别打夜世界…")
        self.输入框.setStyleSheet(
            "QLineEdit { background: transparent; border: none; color: #F3F4F6; "
            "font-size: 13px; padding: 5px 2px; }"
        )
        self.输入框.returnPressed.connect(self._发送对话)
        输入行.addWidget(self.输入框, 1)

        self.记住按钮 = QPushButton("+ 记规则")
        self.记住按钮.setCursor(Qt.PointingHandCursor)
        self.记住按钮.setToolTip("把输入框里的话记成规矩（不说哪个号就两个号都算），排先做什么、挑下一个升谁时先看它")
        self.记住按钮.setStyleSheet(
            "QPushButton { background: rgba(255,255,255,0.05); color: #CBD5E1; "
            "border: 1px solid rgba(255,255,255,0.10); border-radius: 8px; "
            "padding: 5px 10px; font-size: 12px; }"
            "QPushButton:hover { background: rgba(255,255,255,0.10); color: #F3F4F6; }"
        )
        self.记住按钮.clicked.connect(self._记住为本号规则)
        输入行.addWidget(self.记住按钮)

        self.发送按钮 = QPushButton("发送")
        self.发送按钮.setCursor(Qt.PointingHandCursor)
        self.发送按钮.setStyleSheet(
            "QPushButton { background: #F59E0B; color: #0F1115; border: none; "
            "border-radius: 8px; padding: 6px 14px; font-size: 12.5px; font-weight: 600; }"
            "QPushButton:hover { background: #FBBF24; }"
            "QPushButton:pressed { background: #D97706; }"
            "QPushButton:disabled { background: rgba(245,158,11,0.35); color: rgba(15,17,21,0.65); }"
        )
        self.发送按钮.clicked.connect(self._发送对话)
        输入行.addWidget(self.发送按钮)
        聊布局.addWidget(输入壳)
        self.子页签.addWidget(聊页)

        # ==== 子页 1：决策记录与经验记忆库 ====
        库页 = QWidget()
        库布局 = QVBoxLayout(库页)
        库布局.setContentsMargins(0, 0, 0, 0)
        库布局.setSpacing(8)

        工具栏 = QHBoxLayout()
        工具栏.setContentsMargins(0, 0, 0, 0)
        工具栏.setSpacing(6)
        self.刷新按钮 = QPushButton("刷新")
        self.刷新按钮.clicked.connect(self.刷新)
        self.灌注按钮 = QPushButton("刷新基础认知")
        self.灌注按钮.setToolTip("同步内置 CoC 2025~2026 核心机制与 15 条黄金种子（不覆盖实战记录）")
        self.灌注按钮.clicked.connect(self._灌注基础经验)
        self.导出按钮 = QPushButton("导出 LoRA 训练集")
        self.导出按钮.setObjectName("主按钮")
        self.导出按钮.setToolTip("导出标准 OpenAI ChatML JSONL，可直接用于 MLX-LM / Unsloth 微调")
        self.导出按钮.clicked.connect(self._导出微调集)
        for 钮 in (self.刷新按钮, self.灌注按钮, self.导出按钮):
            钮.setCursor(Qt.PointingHandCursor)
        工具栏.addWidget(self.刷新按钮)
        工具栏.addWidget(self.灌注按钮)
        工具栏.addStretch(1)
        工具栏.addWidget(self.导出按钮)
        库布局.addLayout(工具栏)

        self.学到标签 = QLabel("")
        self.学到标签.setWordWrap(True)
        self.学到标签.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.学到标签.setStyleSheet(
            "QLabel { background: #141820; color: #E5E7EB; border: 1px solid rgba(245,158,11,0.28); "
            "border-radius: 10px; padding: 10px 12px; font-size: 12.5px; }")
        库布局.addWidget(self.学到标签)

        self.表 = QTableWidget(0, 5)
        self.表.setHorizontalHeaderLabels(["时间", "场景", "决策内容", "理由", "反馈"])
        self.表.verticalHeader().setVisible(False)
        self.表.verticalHeader().setDefaultSectionSize(30)
        self.表.setShowGrid(False)
        self.表.setAlternatingRowColors(True)
        self.表.setEditTriggers(QTableWidget.NoEditTriggers)
        self.表.setSelectionMode(QTableWidget.NoSelection)
        self.表.setStyleSheet(
            "QTableWidget { background: #0F1115; alternate-background-color: #141820; "
            "border: 1px solid rgba(255,255,255,0.07); border-radius: 10px; color: #E5E7EB; font-size: 12px; }"
            "QTableWidget::item { padding: 4px 8px; border-bottom: 1px solid rgba(255,255,255,0.04); }"
            "QHeaderView::section { background: #161920; color: #9CA3AF; border: none; "
            "border-bottom: 1px solid rgba(255,255,255,0.08); padding: 6px 8px; font-size: 12px; font-weight: 600; }"
        )
        头 = self.表.horizontalHeader()
        头.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        头.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        头.setSectionResizeMode(2, QHeaderView.Stretch)
        头.setSectionResizeMode(3, QHeaderView.Stretch)
        头.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        库布局.addWidget(self.表, 1)

        self.提示 = 标签(
            "上面是打出来的经验，每打完一场就重新算；下面是 AI 做过的决定。AI 模型本身不会变，变的是这些经验。",
            "弱", 换行=True,
        )
        库布局.addWidget(self.提示)
        self.子页签.addWidget(库页)

        def _切子页(索引: int):
            self.子页签.setCurrentIndex(索引)
            self.清空对话按钮.setVisible(索引 == 0)
            if 索引 == 1:
                self.刷新()

        self._切对话按钮.clicked.connect(lambda: _切子页(0))
        self._切记录按钮.clicked.connect(lambda: _切子页(1))

        self._追加气泡(
            "system",
            "问我：在做什么、工人几点空、先升谁好、刚才那场怎么输的。\n"
            "叫我做：先升女皇、去看副号、今晚别打夜世界、专抢黑油、停一下。真的会去做，做完在这里告诉你。",
        )
        self._报信 = QTimer(self)
        self._报信.setInterval(4000)
        self._报信.timeout.connect(self._看新消息)

    def showEvent(self, 事件):
        super().showEvent(事件)
        self.刷新()
        self._看新消息()
        self._报信.start()

    def hideEvent(self, 事件):
        super().hideEvent(事件)
        self._报信.stop()                      # 没人看就先不取，留到下次打开再说

    def _看新消息(self):
        """吩咐过的事做成了，自己冒出来说一声。"""
        from 应用 import AI管家

        库 = getattr(self._控制器, "数据库", None)
        for 话 in AI管家.有什么新消息(库) if 库 is not None else []:
            self._追加气泡("assistant", f"📣 {话}")

    def _滚到最底(self):
        条 = self.聊天滚动.verticalScrollBar()
        for 毫秒 in (20, 150):                 # 带按钮的气泡要多等一下才排好高度
            QTimer.singleShot(毫秒, self, lambda: 条.setValue(条.maximum()))

    def _构造气泡行(self, 角色: str, 文本: str, 副标题: str = "") -> QWidget:
        行框 = QWidget()
        行框.setStyleSheet("background: transparent;")
        行 = QHBoxLayout(行框)
        行.setContentsMargins(0, 0, 0, 0)
        行.setSpacing(0)

        if 角色 == "system":
            卡 = QFrame()
            卡.setStyleSheet(
                "QFrame { background: rgba(255,255,255,0.035); "
                "border: 1px solid rgba(255,255,255,0.06); border-radius: 10px; }"
            )
            内 = QVBoxLayout(卡)
            内.setContentsMargins(12, 8, 12, 8)
            文 = QLabel(str(文本 or ""))
            文.setWordWrap(True)
            文.setTextInteractionFlags(Qt.TextSelectableByMouse)
            文.setStyleSheet("color: #9CA3AF; font-size: 12px; background: transparent; border: none;")
            内.addWidget(文)
            行.addWidget(卡, 1)
            return 行框

        卡 = QFrame()
        内 = QVBoxLayout(卡)
        内.setContentsMargins(12, 9, 12, 9)
        内.setSpacing(4)

        时间文 = 副标题 or time.strftime("%H:%M")
        头 = QLabel(f"你 · {时间文}" if 角色 == "user" else f"✦ AI 管家 · {时间文}")
        头.setStyleSheet(
            "color: #FCD34D; font-size: 11px; font-weight: 600; background: transparent; border: none;"
            if 角色 == "user"
            else "color: #F59E0B; font-size: 11px; font-weight: 600; background: transparent; border: none;"
        )
        文 = QLabel(str(文本 or ""))
        文.setWordWrap(True)
        文.setTextInteractionFlags(Qt.TextSelectableByMouse)
        文.setStyleSheet(
            "color: #FEF3C7; font-size: 13px; background: transparent; border: none;"
            if 角色 == "user"
            else "color: #F3F4F6; font-size: 13px; background: transparent; border: none;"
        )
        内.addWidget(头)
        内.addWidget(文)
        行框._正文标签 = 文
        行框._卡内 = 内

        if 角色 == "user":
            卡.setStyleSheet(
                "QFrame { background: rgba(245,158,11,0.14); "
                "border: 1px solid rgba(245,158,11,0.32); "
                "border-top-left-radius: 14px; border-top-right-radius: 14px; "
                "border-bottom-left-radius: 14px; border-bottom-right-radius: 4px; }"
            )
            行.addStretch(1)
            行.addWidget(卡, 4)
        else:
            卡.setStyleSheet(
                "QFrame { background: #181C25; "
                "border: 1px solid rgba(255,255,255,0.09); "
                "border-top-left-radius: 14px; border-top-right-radius: 14px; "
                "border-bottom-right-radius: 14px; border-bottom-left-radius: 4px; }"
            )
            行.addWidget(卡, 5)
            行.addStretch(1)
        return 行框

    def _按钮排(self, 按钮们) -> QWidget:
        """回答下面能直接点的：先升这个、现在就打、撤回。一行三个。"""
        排 = QWidget()
        排.setStyleSheet("background: transparent; border: none;")
        格 = QGridLayout(排)
        格.setContentsMargins(0, 4, 0, 0)
        格.setSpacing(6)
        for 序, (字, 话) in enumerate(按钮们):
            钮 = QPushButton(字)
            钮.setCursor(Qt.PointingHandCursor)
            钮.setStyleSheet(
                "QPushButton { background: rgba(245,158,11,0.12); color: #FDE68A; border: 1px solid rgba(245,158,11,0.40); "
                "border-radius: 10px; padding: 4px 10px; font-size: 12px; }"
                "QPushButton:hover { background: rgba(245,158,11,0.24); }")
            钮.clicked.connect(lambda _=False, 字=字, 话=话: self._点了(字, 话, 排))
            格.addWidget(钮, 序 // 3, 序 % 3)
        格.setColumnStretch(3, 1)
        return 排

    def _追加气泡(self, 角色: str, 文本: str, 副标题: str = "", 按钮们=()) -> QWidget:
        行框 = self._构造气泡行(角色, 文本, 副标题)
        if 按钮们:
            行框._卡内.addWidget(self._按钮排(按钮们))
        # 插在尾部 stretch 之前
        位置 = max(0, self._消息布局.count() - 1)
        self._消息布局.insertWidget(位置, 行框)
        self._滚到最底()
        return 行框

    def _快捷提问(self, 问题: str):
        self.输入框.setText(问题)
        self._发送对话()

    def _发送对话(self):
        问题 = self.输入框.text().strip()
        if 问题 and self._说(问题, 问题):
            self.输入框.clear()

    def _说(self, 显示: str, 话: str) -> bool:
        """``话``：真正交给管家的那句；点按钮时跟显示的不一样（「撤回」→「/撤 3」）。"""
        if self._控制器 is None or (self._对话线程 is not None and self._对话线程.isRunning()):
            return False
        self._追加气泡("user", 显示)
        self._思考气泡 = self._追加气泡("assistant", "…", "在看")
        self.发送按钮.setEnabled(False)
        线程 = self._对话线程 = _AI管家线程(话, self._控制器, self)
        线程.收到回复.connect(self._收到回复)
        线程.finished.connect(self._说完了)
        线程.start()
        return True

    def _说完了(self):
        线程, self._对话线程 = self._对话线程, None
        if 线程 is not None:
            线程.deleteLater()
        self.发送按钮.setEnabled(True)

    def _收到回复(self, 果):
        if self._思考气泡 is not None:
            self._消息布局.removeWidget(self._思考气泡)
            self._思考气泡.deleteLater()
            self._思考气泡 = None
        self._追加气泡("assistant", 果.文, 按钮们=果.按钮)

    def _点了(self, 字: str, 话: str, 排: QWidget):
        if self._说(字, 话):
            排.setVisible(False)               # 点过就收起来，免得又点一次

    def _记住为本号规则(self):
        话 = self.输入框.text().strip()
        if not 话:
            self._追加气泡("system", "先在输入框写一句想让我以后都照做的，例如「圣水先留给王」。")
        elif self._说(话, f"/是 记住 {话}"):
            self.输入框.clear()

    def _清空对话(self):
        while self._消息布局.count() > 1:
            项 = self._消息布局.takeAt(0)
            if 项 and 项.widget():
                项.widget().deleteLater()
        self._思考气泡 = None
        self._追加气泡("system", "聊天清空了。你吩咐过的、我学到的都还在。")

    def 刷新(self):
        from 模块 import AI经验库, 内置AI, 多账号隔离

        设置 = getattr(getattr(self._控制器, "数据库", None), "获取设置", lambda: None)()
        启用 = bool(getattr(设置, "是否启用本地模型辅助", False)) if 设置 is not None else False
        模型 = ("未配置" if 设置 is None else 内置AI.模型叫法 if getattr(设置, "本地模型来源", "") == "内置"
              else str(getattr(设置, "本地模型名称", "") or "自动探测"))
        账号信息 = 多账号隔离.当前账号信息()
        统计 = AI经验库.统计摘要()
        self._状态点.setStyleSheet(
            f"color: {'#22C55E' if 启用 else '#6B7280'}; font-size: 10px; background: transparent;"
        )
        短模型 = 模型.split("/")[-1]
        self._切记录按钮.setText(f"记录 ({统计['总经验条数']})")
        if self._紧凑:
            self.概况.setText(
                f"{短模型} · 账号「{账号信息['显示名']}」· 实战 {统计.get('实战新增经验数', 0)} / 预训 {统计.get('内置种子数', 0)}"
            )
            self.概况.setToolTip(
                f"状态：{'已开启' if 启用 else '未开启'}｜模型：{模型}｜账号槽：{账号信息['显示名']}（共 {账号信息['槽位总数']} 档）\n"
                f"基础认知手册：{统计.get('基础手册场景数', 0)} 场景 / {统计.get('内置种子数', 0)} 种子｜"
                f"可导出 LoRA：{统计['可训练样本数']} 条｜语义规则：{统计['沉淀语义规则数']} 条"
            )
        else:
            self.概况.setText(
                f"{'已开启' if 启用 else '未开启'} · {模型} · 账号「{账号信息['显示名']}」({账号信息['槽位总数']}档) · "
                f"实战 {统计.get('实战新增经验数', 0)} 条 · 预训 {统计.get('内置种子数', 0)} 条 · "
                f"LoRA 样本 {统计['可训练样本数']} 条 · 语义规则 {统计['沉淀语义规则数']} 条"
            )
        from 应用 import AI管家

        try:
            self.学到标签.setText("\n".join(AI管家.学到的几行(AI管家.学到的话(), time.time(), getattr(self._控制器, "数据库", None))))
        except Exception:
            记录当前异常()
        行们 = 统计.get("近期记录") or []
        self.表.setRowCount(len(行们))
        for 行, 项 in enumerate(行们):
            时间列 = "基础预训" if 项.get("来源") == "内置种子" else str(项.get("时间") or "")[5:19]
            值们 = (
                时间列,
                str(项.get("场景") or ""),
                str(项.get("决策") or ""),
                str(项.get("理由") or ""),
                str(项.get("反馈") or ""),
            )
            for 列, 值 in enumerate(值们):
                self.表.setItem(行, 列, QTableWidgetItem(值))

    def _灌注基础经验(self):
        from 模块 import AI经验库

        结果 = AI经验库.确保已预灌注基础经验(强制=True)
        self.刷新()
        self.提示.setText(
            f"基础认知经验库已刷新：灌注 {结果.get('新增经验', 0)} 条黄金种子经验、"
            f"同步 {结果.get('新增规则', 0)} 条默认语义规则（全部实战经验已保留）。"
        )

    def _导出微调集(self):
        from 模块 import AI经验库
        from 界面.组件 import 提示信息

        路径, 条数 = AI经验库.导出微调数据集()
        self.提示.setText(f"已导出 {条数} 条标准 ChatML 训练样本至：{路径}")
        提示信息(
            self, "微调训练集已导出",
            f"已导出 {条数} 条有效样本至：\n{路径}\n\n可直接用于 MLX-LM / Unsloth / LLaMA-Factory 的 LoRA 微调。",
        )
