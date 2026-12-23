"""「我的账号」：每个号一块，名字、UID、几本、工人、资源、在升什么；点一下就换到那个号。"""
from __future__ import annotations

import time

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QFrame, QGridLayout, QPushButton, QRadioButton, QVBoxLayout, QWidget)

from 应用 import 多账号概览, 总览数据
from 数据库.今日统计 import 大数
from 界面.参数表单 import 不随滚轮改的下拉
from 界面.组件 import 卡片, 标签, 横排, 省略标签, 确认
from 模块 import 换号参谋

权限说法 = {"新手号": "全部交给程序", "大号": "王、书、药水我自己来"}
最多列几项 = 4


def _状态话(卡: 多账号概览.账号卡, 排上了: bool, 运行中: bool, 现在: float) -> str:
    if 排上了:
        return "打完手上的就换过去" if 运行中 else "点“开始”后先换到它"
    if 卡.没进去过:
        return "登录过，还没进去看过"
    if 卡.当前:
        return "正在跑" if 运行中 else "现在是这个号"
    if 卡.让开到 > 现在:
        return f"在别的设备上玩，{总览数据.时刻文字(卡.让开到, 现在)} 前不去"
    return f"{总览数据.多久前(卡.上次看, 现在) or '还没'}看过"


class 账号块(QFrame):
    def __init__(self, 点了换):
        super().__init__()
        self.setObjectName("徽章卡")
        self.卡: 多账号概览.账号卡 | None = None
        布局 = QVBoxLayout(self)
        布局.setContentsMargins(13, 10, 13, 11)
        布局.setSpacing(5)
        self.名 = 省略标签("")
        self.名.setObjectName("徽章名")
        self.本 = 标签("", "满标签")
        self.标签 = 标签("", "弱")
        self.标签.setToolTip("UID，每个号只有一个；可以选中复制")
        self.状态 = 标签("", "弱")
        头 = 横排(self.本, 间距=8)
        头.addWidget(self.名, 1)
        头.addWidget(self.状态)
        布局.addLayout(头)
        self.换钮 = QPushButton("换到这个号")
        self.换钮.setObjectName("链接")
        self.换钮.setCursor(Qt.PointingHandCursor)
        self.换钮.clicked.connect(lambda: 点了换(self.卡))
        布局.addLayout(横排(self.标签, None, self.换钮, 间距=8))
        self.忙 = 省略标签("")
        self.忙.setObjectName("次要")
        self.升 = 省略标签("")
        self.升.setObjectName("弱")
        布局.addWidget(self.忙)
        布局.addWidget(self.升)

    def 写(self, 卡: 多账号概览.账号卡, 详细: bool, 排上了: bool, 运行中: bool, 现在: float, 分主副: bool = False):
        self.卡 = 卡
        self.setProperty("done", "true" if 卡.当前 and 详细 else "false")
        self.style().unpolish(self)
        self.style().polish(self)
        self.本.setText(f"{卡.大本营} 本" + ((" · 主号" if 卡.主号 else " · 副号") if 分主副 else ""))
        self.本.setVisible(卡.大本营 > 0)
        self.名.设置文本(卡.名称)
        self.标签.setText(卡.标签 or "UID 还没读到")
        self.状态.setText(_状态话(卡, 排上了, 运行中, 现在))
        self.换钮.setVisible(not 卡.当前)
        self.换钮.setText("不换了" if 排上了 else "换到这个号")
        段 = []
        if 卡.工人:
            段.append(f"工人 {卡.工人[1] - 卡.工人[0]}/{卡.工人[1]} 在忙")
        if 卡.实验室空闲 is not None:
            段.append("实验室空着" if 卡.实验室空闲 else "实验室在忙")
        段 += [f"{格.名称} {大数(格.现有)}" for 格 in 卡.资源 if 格.现有 is not None]
        self.忙.设置文本("　".join(段))
        self.忙.setVisible(详细 and bool(段))
        升 = [f"{'🌙' if 项.世界 == '夜世界' else ''}{项.名称} {总览数据.剩余文字(项.剩余秒(现在))}" for 项 in 卡.升级]
        self.升.设置文本("在升：" + "、".join(升[:最多列几项]) + (f" 等 {len(升)} 项" if len(升) > 最多列几项 else "") if 升 else "")
        self.升.setToolTip("\n".join(升))
        self.升.setVisible(详细 and bool(升))


class 我的账号(卡片):
    """只有一个号时是窄窄一条；再登录一个号，就并排变成两块。"""

    def __init__(self, 打开设置):
        super().__init__(边距=16)
        self.布局.setContentsMargins(16, 13, 16, 14)
        self.副 = 标签("", "弱")
        self.设置钮 = QPushButton("轮流托管 ›")
        self.设置钮.setObjectName("链接")
        self.设置钮.setCursor(Qt.PointingHandCursor)
        self.设置钮.clicked.connect(lambda: 打开设置())
        self.布局.addLayout(横排(标签("我的账号", "卡片标题"), self.副, None, self.设置钮))
        self.格 = QGridLayout()
        self.格.setSpacing(10)
        self.布局.addLayout(self.格)
        self.建议行 = 省略标签("")
        self.建议行.setObjectName("次要")
        self.布局.addWidget(self.建议行)
        self.块们: list[账号块] = []
        self._列数 = 0
        self._几个 = 0
        self._运行中 = self._分主副 = False

    def 写(self, 卡们: list[多账号概览.账号卡], *, 轮流: bool, 想换到: dict | None, 运行中: bool,
          建议: dict | None = None, 现在: float | None = None):
        现在 = time.time() if 现在 is None else 现在
        self._运行中 = 运行中
        while len(self.块们) < len(卡们):
            self.块们.append(账号块(self._点换))
        多个 = len(卡们) > 1
        self._分主副 = any(卡.主号 for 卡 in 卡们)
        for 序, 块 in enumerate(self.块们):
            块.setVisible(序 < len(卡们))
            if 序 < len(卡们):
                块.写(卡们[序], 多个, _是这个(想换到, 卡们[序]), 运行中, 现在, self._分主副)
        self.副.setText(
            ("轮流托管已开" if 轮流 else "轮流托管没开，只跑现在这个") if 多个
            else "" if 卡们 else "开始挂机后，会认出现在是哪个号")
        self.setToolTip("" if 多个 else "在游戏的「设置 → 切换账号」里再登录一个号，这里就会多一块")
        话 = 建议话(建议, 卡们, 现在) if 多个 else ""
        self.建议行.设置文本(话)
        self.建议行.setVisible(bool(话))
        self._几个 = len(卡们)
        self._排()

    def _排(self):
        列 = 2 if self._几个 > 1 and self.width() >= 700 else 1
        if (列, self._几个) == self._列数:
            return
        self._列数 = (列, self._几个)
        for 序, 块 in enumerate(self.块们[:self._几个]):
            self.格.addWidget(块, 序 // 列, 序 % 列)
        for 序 in range(2):
            self.格.setColumnStretch(序, 1 if 序 < 列 else 0)

    def resizeEvent(self, 事件):
        super().resizeEvent(事件)
        self._排()

    def _点换(self, 卡: 多账号概览.账号卡 | None):
        from 模块 import 多账号隔离

        if 卡 is None:
            return
        if _是这个(多账号隔离.想换到(), 卡):
            多账号隔离.想换到(取消=True)
        elif 确认(self, "换账号", f"换到{f' {卡.大本营} 本的' if 卡.大本营 else ''}「{卡.名称}」{卡.标签}？\n\n"
                 "这个号要是正在手机或别的电脑上开着，会被挤下线。\n"
                 + ("程序打完手上这一场就换。" if self._运行中 else "点“开始”以后先换过去。")):
            多账号隔离.想换到({"槽键": 卡.槽键, "名": 卡.名称, "标签": 卡.标签, "大本营": 卡.大本营})
        想 = 多账号隔离.想换到()
        for 块 in self.块们[:self._几个]:
            if 块.卡 is not None:
                块.写(块.卡, self._几个 > 1, _是这个(想, 块.卡), self._运行中, time.time(), self._分主副)


def 建议话(建议: dict | None, 卡们: list[多账号概览.账号卡], 现在: float) -> str:
    """参谋最近一次怎么说：换不换、接着先忙哪样、为什么。换了号或超过两小时的不再显示。"""
    当前 = next((卡 for 卡 in 卡们 if 卡.当前), None)
    if not 建议 or 当前 is None or 建议.get("从") != 当前.槽键 or not 0 <= 现在 - float(建议.get("时间") or 0) < 7200:
        return ""
    去 = f"换到 {建议.get('大本营') or ''} 本的「{建议.get('名')}」" if 建议.get("换") else "先留在这个号"
    先 = f"，{换号参谋.先做话(建议['先做'])}" if 建议.get("先做") else ""
    if 建议.get("安排"):                      # 大脑排的这一轮（rc368）
        先 = f"，先做：{建议['安排']}"
    谁 = "🤖 AI 安排" if 建议.get("安排") else "🤖 AI 建议" if 建议.get("来源") == "AI" else "💡 建议"
    return f"{谁}：{去}{先} — {建议.get('原因') or ''}（{总览数据.多久前(float(建议['时间']), 现在)}）"


def _是这个(想换到: dict | None, 卡: 多账号概览.账号卡) -> bool:
    if not 想换到 or 卡.当前:
        return False
    return 想换到.get("槽键") == 卡.槽键 if 卡.槽键 else (not 想换到.get("槽键") and 想换到.get("名") == 卡.名称)


class 看号下拉(不随滚轮改的下拉):
    """战绩、村庄页选看哪个号；只有一个号时藏起来。换号了选项自己跟着变。"""

    def __init__(self, 看, 变了):
        super().__init__()
        self._看, self._变了, self._上次 = 看, 变了, None
        self.setToolTip("每个号的数据分开存。选另一个号，看的是它离开时存下的那一份")
        self.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.currentIndexChanged.connect(self._选)
        self.更新()

    def 更新(self) -> bool:
        """返回看的号有没有变（正在跑的号换了也算）。"""
        项们, 键 = self._看.选项(), self._看.键
        签 = (tuple(项们), self._看.选了)
        变 = self._上次 is not None and self._上次[0] != 键
        if self._上次 is None or self._上次[1] != 签:
            with QSignalBlocker(self):
                self.clear()
                for 槽键, 字 in 项们:
                    self.addItem(字, 槽键)
                self.setCurrentIndex(max(0, self.findData(self._看.选了)))
            self.setVisible(bool(项们))
        self._上次 = (键, 签)
        return 变

    def _选(self, _序: int):
        self._看.选了 = str(self.currentData() or "")
        self.更新()
        self._变了()


class 账号权限表(QWidget):
    """设置页：哪个是主号、每个号交给程序多少权限、要不要参加轮流。"""

    def __init__(self):
        super().__init__()
        self.格 = QGridLayout(self)
        self.格.setContentsMargins(0, 8, 0, 4)
        self.格.setHorizontalSpacing(14)
        self.格.setVerticalSpacing(8)
        self.格.setColumnStretch(0, 1)
        self.空 = 标签("还没认出账号。开始挂机后，这里会列出每个号。", "弱")
        self.格.addWidget(self.空, 0, 0, 1, 4)
        self.主组 = QButtonGroup(self)          # 主号只有一个
        self.行们: list[tuple] = []
        self._槽们: list[dict] = []
        self._默认权限 = "大号"

    def showEvent(self, 事件):
        super().showEvent(事件)
        self.载入()

    def 载入(self, 默认权限: str | None = None):
        from 模块 import 多账号隔离

        self._默认权限 = 默认权限 or self._默认权限
        self._槽们 = 多账号隔离.列出全部账号槽()
        self.空.setVisible(not self._槽们)
        while len(self.行们) < len(self._槽们):
            序 = len(self.行们)
            名, 拉, 勾 = 省略标签(""), 不随滚轮改的下拉(), QCheckBox("参加轮流")
            拉.addItems(list(权限说法.values()))
            拉.setToolTip("“王、书、药水我自己来”：只派工人升建筑、做研究、打仗、领免费的；升王、用书、开超级兵都不碰。\n"
                        "宝石和真钱，两种都不会花你的。正在跑的号，下次开始才生效。")
            拉.currentIndexChanged.connect(lambda _=0, 序=序: self._改(序))
            勾.toggled.connect(lambda _=False, 序=序: self._改(序))
            主 = QRadioButton("主号")
            主.setToolTip("最优先照看的号：它有工人或实验室空着，就先回它；它没活可派了才去别的号。\n没选过时，本数最高的就是主号。")
            主.clicked.connect(lambda _=False, 序=序: self._选主(序))
            self.主组.addButton(主)
            for 列, 件 in enumerate((名, 主, 拉, 勾)):
                self.格.addWidget(件, 序 + 1, 列)
            self.行们.append((名, 主, 拉, 勾))
        for 序, (名, 主, 拉, 勾) in enumerate(self.行们):
            有 = 序 < len(self._槽们)
            for 件 in (名, 主, 拉, 勾):
                件.setVisible(有)
            主.setVisible(有 and len(self._槽们) > 1)
            if 有:
                槽 = self._槽们[序]
                名.设置文本(" ".join(段 for 段 in (槽["显示名"], 槽["标签"], f"{槽['大本营']} 本" if 槽["大本营"] else "") if 段))
                主.setChecked(槽.get("主号") is True)
                with QSignalBlocker(拉), QSignalBlocker(勾):
                    拉.setCurrentText(权限说法.get(槽["角色"] or self._默认权限, 权限说法["大号"]))
                    勾.setChecked(槽["轮流"])

    def _改(self, 序: int):
        from 模块 import 多账号隔离

        if 序 >= len(self._槽们):
            return
        _, _, 拉, 勾 = self.行们[序]
        角色 = next(键 for 键, 说 in 权限说法.items() if 说 == 拉.currentText())
        多账号隔离.设置账号选项(self._槽们[序]["槽键"], 角色=角色, 轮流=勾.isChecked())

    def _选主(self, 序: int):
        from 模块 import 多账号隔离

        if 序 < len(self._槽们):
            多账号隔离.设为主号(self._槽们[序]["槽键"])
            self.载入()


__all__ = ["我的账号", "账号块", "账号权限表", "权限说法"]
