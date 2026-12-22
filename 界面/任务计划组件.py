"""任务列表与常用参数（MAA 式：左侧几个大任务，右侧选中任务里用开关选择子项）。

左侧每一行是一个“任务组”（主世界 / 夜世界 / 升级与研究 / 部落都城），勾选＝
总开关，拖动＝调整执行顺序；右侧列出该组的子任务开关，打开的子任务下面直接
显示它的常用参数。调度器仍按子任务键执行，组只影响显示、顺序和总开关。

高级参数在「高级设置」窗口里编辑，但与这里共用同一个设置对象和保存入口，
两边不会互相覆盖。
"""
from __future__ import annotations

from copy import deepcopy
from PySide6.QtCore import Qt, QTimer, QSignalBlocker
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QListWidget, QListWidgetItem, QMenu, QPushButton,
    QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from 应用 import 任务计划 as 计划
from 数据库.任务数据库 import (
    任务组定义列表, 任务组定义映射, 任务组顺序, 子任务所属组, 子任务短名, 按组展开顺序,
)
from 界面.参数表单 import 参数表单
from 界面.组件 import 确认, 卡片, 标签, 横排

_键角色 = Qt.UserRole + 1
_名称角色 = Qt.UserRole + 2


def 子任务已勾选(设置, 键: str) -> bool:
    """子任务自身的开关（不看组总开关）。"""
    定义 = 计划.任务计划定义映射[键]
    值 = getattr(设置, 定义.开关字段, None)
    return bool(值 if 定义.类型 != "list" else (值 or []))


class 任务计划组件:
    """创建两张卡片：``任务卡``（任务组勾选/排序）和 ``设置卡``（选中组的子任务与参数）。"""

    def __init__(self, 上下文, 打开高级设置=None):
        self.上下文 = 上下文
        self._打开高级设置 = 打开高级设置
        self._设置 = None
        self._未保存 = False
        self._当前页键 = "main"
        self._载入中 = False
        self._运行任务键 = None
        self.设置保存回调 = None
        self.子开关: dict[str, QWidget] = {}
        self.子表单: dict[str, 参数表单] = {}
        self._子标题: dict[str, QWidget] = {}
        self.保存计时 = QTimer()
        self.保存计时.setSingleShot(True)
        self.保存计时.setInterval(600)
        self.保存计时.timeout.connect(self.保存)
        self.任务卡 = self._构建任务卡()
        self.设置卡 = self._构建设置卡()

    @property
    def 控制器(self):
        return self.上下文.控制器

    @property
    def 设置(self):
        return self._设置

    @property
    def _编辑器(self):
        合并 = {}
        for 表单 in self.子表单.values():
            合并.update(表单.编辑器)
        return 合并

    # ------------------------------------------------------------ 构建
    def _构建任务卡(self) -> 卡片:
        卡 = 卡片("任务", 边距=12)
        卡.布局.setContentsMargins(12, 10, 12, 10)
        卡.布局.setSpacing(6)
        卡.setFixedWidth(208)
        self.任务列表 = QListWidget()
        self.任务列表.setObjectName("任务列表")
        self.任务列表.setDragDropMode(QAbstractItemView.InternalMove)
        self.任务列表.setDefaultDropAction(Qt.MoveAction)
        self.任务列表.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.任务列表.setContextMenuPolicy(Qt.CustomContextMenu)
        self.任务列表.customContextMenuRequested.connect(self._右键菜单)
        self.任务列表.itemChanged.connect(self._任务勾选变化)
        self.任务列表.currentItemChanged.connect(self._选中任务)
        self.任务列表.model().rowsMoved.connect(lambda *_: self._安排保存("顺序已调整"))
        卡.布局.addWidget(self.任务列表, 1)
        self.自动事按钮 = QPushButton("自动做的事")
        self.自动事按钮.setObjectName("任务旁钮")
        self.自动事按钮.setCheckable(True)
        self.自动事按钮.setCursor(Qt.PointingHandCursor)
        self.自动事按钮.setToolTip("每天免费领的、升级养成、部落和活动：逐项开关")
        self.自动事按钮.setVisible(self._打开高级设置 is not None)
        self.自动事按钮.clicked.connect(lambda: self._打开高级设置("adv_daily"))
        卡.布局.addWidget(self.自动事按钮)
        卡.布局.addWidget(标签("打勾就会做；拖动可以换先后", "弱", 换行=True))
        return 卡

    def _构建设置卡(self) -> 卡片:
        卡 = 卡片(边距=14)
        卡.setMinimumWidth(250)
        self.参数标题 = 标签("任务设置", "卡片标题")
        self.参数说明 = 标签("", "弱", 换行=True)
        卡.布局.addWidget(self.参数标题)
        卡.布局.addWidget(self.参数说明)
        self._子任务区 = QWidget()
        # 不让长文本把面板撑出横向滚动：宽度跟随视口。
        self._子任务区.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._子任务布局 = QVBoxLayout(self._子任务区)
        self._子任务布局.setContentsMargins(0, 0, 8, 0)
        self._子任务布局.setSpacing(8)
        self._参数滚动区 = QScrollArea()
        self._参数滚动区.setWidgetResizable(True)
        self._参数滚动区.setFrameShape(QFrame.NoFrame)
        self._参数滚动区.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._参数滚动区.setWidget(self._子任务区)
        卡.布局.addWidget(self._参数滚动区, 1)
        self.状态 = 标签("修改会自动保存", "弱", 换行=True)
        self.更多按钮 = QPushButton("高级参数 ›")
        self.更多按钮.setObjectName("链接")
        self.更多按钮.setToolTip("找对手、满仓刷墙这些细节，平时不用动")
        self.更多按钮.clicked.connect(self._更多参数)
        卡.布局.addLayout(横排(self.状态, None, self.更多按钮))
        return 卡

    # ------------------------------------------------------------ 载入
    def 载入(self):
        self._载入中 = True
        try:
            self._设置 = deepcopy(self.控制器.获取设置())
            if 计划.清掉手动排兵(self._设置):
                self.控制器.保存任务设置(self._设置)
                self.上下文.记录操作("旧的手动排兵设定已取消，以后由程序自动配兵")
            self._未保存 = False
            self.保存计时.stop()
            self._重建任务列表()
            self._显示参数页(self._当前页键)
            self.状态.setText("修改会自动保存")
        finally:
            self._载入中 = False

    def _组显示名(self, 组键: str) -> str:
        组 = 任务组定义映射[组键]
        if self._设置 is None:
            return 组.名称
        已选 = sum(1 for 子 in 组.子任务 if 子任务已勾选(self._设置, 子))
        if 组键 == "hosting":
            return 组.名称 + ("  ·  开着" if 已选 else "")
        # 开着托管时，没打勾的组也由托管去做；不说明的话看着像没在跑。
        if 已选 and self._设置.是否开启账号托管 and 组键 in (getattr(self._设置, "已停用任务组", None) or ()):
            return f"{组.名称}  ·  托管在管"
        # 组勾着但一个子项都没选时不会执行任何东西：文字变灰并在提示里说明（800 宽放不下更长的字）。
        return f"{组.名称}  ·  {已选}/{len(组.子任务)}" if 已选 else f"{组.名称}  ·  没选"

    def _组没选子项(self, 组键: str) -> bool:
        组 = 任务组定义映射.get(组键)
        if 组 is None or self._设置 is None:
            return False
        return not any(子任务已勾选(self._设置, 子) for 子 in 组.子任务)

    def _重建任务列表(self):
        """原地更新，不清空重建：有辅助功能软件在读窗口时，Qt 删列表项会让整个程序崩溃
        （2026-12-13 00:28、03:48 两次，都在 QListWidget.clear）。组的数量是固定的。"""
        当前键 = self._当前页键
        停用 = set(getattr(self._设置, "已停用任务组", None) or ())
        组键们 = 任务组顺序(getattr(self._设置, "任务计划顺序", None) or ())
        self.任务列表.blockSignals(True)
        while self.任务列表.count() < len(组键们):
            self.任务列表.addItem(QListWidgetItem())
        for 行, 组键 in enumerate(组键们):
            self._填任务项(行, 组键, 组键 not in 停用 and (组键 != "hosting" or self._设置.是否开启账号托管))
            if 组键 == 当前键:
                self.任务列表.setCurrentRow(行)
        self.任务列表.blockSignals(False)
        self._刷新运行标记()

    def _填任务项(self, 行: int, 组键: str, 勾选: bool):
        组, 名称 = 任务组定义映射[组键], self._组显示名(组键)
        项 = self.任务列表.item(行)
        项.setText(名称)
        项.setData(_键角色, 组键)
        项.setData(_名称角色, 名称)
        项.setFlags(项.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsDragEnabled)
        项.setCheckState(Qt.Checked if 勾选 else Qt.Unchecked)
        项.setToolTip(f"{组.名称}：{组.说明}\n子任务：" + "、".join(子任务短名[子] for 子 in 组.子任务))

    def _刷新组名称(self):
        self.任务列表.blockSignals(True)
        try:
            for 行 in range(self.任务列表.count()):
                项 = self.任务列表.item(行)
                项.setData(_名称角色, self._组显示名(项.data(_键角色)))
        finally:
            self.任务列表.blockSignals(False)
        self._刷新运行标记()

    # ------------------------------------------------------------ 运行标记
    @property
    def 运行任务键(self) -> str | None:
        return self._运行任务键

    def 标记运行任务(self, 键: str | None):
        """高亮正在执行的任务组（加粗 + “执行中”），子任务键或组键均可，None 清除。"""
        if 键 == self._运行任务键:
            return
        self._运行任务键 = 键
        self._刷新运行标记()

    def _刷新运行标记(self):
        配色 = getattr(self.上下文, "配色", None)
        强调 = getattr(配色, "强调", "#F59E0B")
        弱文字 = getattr(配色, "次要文字", "#6B7280")
        运行组 = 子任务所属组.get(self._运行任务键, self._运行任务键)
        self.任务列表.blockSignals(True)
        try:
            for 行 in range(self.任务列表.count()):
                项 = self.任务列表.item(行)
                键 = 项.data(_键角色)
                名称 = 项.data(_名称角色) or 项.text()
                运行 = 键 == 运行组
                字体 = 项.font()
                字体.setBold(运行)
                项.setFont(字体)
                项.setText(名称 + ("  · 执行中" if 运行 else ""))
                if 运行:
                    项.setForeground(QBrush(QColor(强调)))
                elif self._组没选子项(键):
                    项.setForeground(QBrush(QColor(弱文字)))
                else:
                    项.setForeground(QBrush())
                组 = 任务组定义映射.get(键)
                if 组 is not None:
                    提示 = f"{组.名称}：{组.说明}\n子任务：" + "、".join(子任务短名[子] for 子 in 组.子任务)
                    if self._组没选子项(键):
                        提示 = "没选子项，这组不会执行。点开后在右侧打开要跑的子项。\n" + 提示
                    项.setToolTip(提示)
        finally:
            self.任务列表.blockSignals(False)
        for 子, 开关 in self.子开关.items():
            文本 = 子任务短名.get(子, 子)
            开关.setText(文本 + ("  · 执行中" if 子 == self._运行任务键 else ""))

    @property
    def 有未保存修改(self) -> bool:
        return self._未保存 or self.保存计时.isActive()

    # ------------------------------------------------------------ 交互
    def 选择任务(self, 键: str) -> bool:
        """选中任务组；传子任务键时选中它所在的组。"""
        组键 = 子任务所属组.get(键, 键)
        for 行 in range(self.任务列表.count()):
            if self.任务列表.item(行).data(_键角色) == 组键:
                self.任务列表.setCurrentRow(行)
                return True
        return False

    def _选中任务(self, 当前, _之前):
        if 当前 is None:
            return
        键 = 当前.data(_键角色)
        if 键 == self._当前页键 and self.子开关:
            return
        if self.有未保存修改 and not self.保存():
            with QSignalBlocker(self.任务列表):
                self.选择任务(self._当前页键)
            return
        self._显示参数页(键)

    def _任务勾选变化(self, 项: QListWidgetItem):
        if self._载入中:
            return
        组键 = 项.data(_键角色)
        勾选 = 项.checkState() == Qt.Checked
        if 组键 == "hosting" and self._设置 is not None:
            with QSignalBlocker(self.任务列表):
                项.setCheckState(Qt.Checked if self._设置.是否开启账号托管 else Qt.Unchecked)
            self.切换托管(勾选)
            return
        self._安排保存("任务开关已修改")

    def _右键菜单(self, 位置):
        菜单 = QMenu(self.任务列表)
        菜单.addAction("全部勾选", lambda: self._全部勾选(True))
        菜单.addAction("全部取消", lambda: self._全部勾选(False))
        菜单.addSeparator()
        菜单.addAction("上移", lambda: self._移动(-1))
        菜单.addAction("下移", lambda: self._移动(1))
        菜单.exec(self.任务列表.viewport().mapToGlobal(位置))

    def _全部勾选(self, 勾选: bool):
        if not 勾选 and self._设置.是否开启账号托管 and self.切换托管(False):
            return
        self._载入中 = True
        for 行 in range(self.任务列表.count()):
            项 = self.任务列表.item(行)
            if 项.data(_键角色) != "hosting":
                项.setCheckState(Qt.Checked if 勾选 else Qt.Unchecked)
        self._载入中 = False
        self._安排保存("已全选" if 勾选 else "已清空")

    def _移动(self, 方向: int):
        行 = self.任务列表.currentRow()
        新行 = 行 + 方向
        if 行 < 0 or not 0 <= 新行 < self.任务列表.count():
            return
        self.任务列表.blockSignals(True)
        # 交换两行的内容，不拿掉再插回去（原因见 _重建任务列表）。
        甲, 乙 = ((self.任务列表.item(序).data(_键角色), self.任务列表.item(序).checkState() == Qt.Checked)
                for 序 in (行, 新行))
        self._填任务项(行, *乙)
        self._填任务项(新行, *甲)
        self.任务列表.setCurrentRow(新行)
        self.任务列表.blockSignals(False)
        self._刷新运行标记()
        self._安排保存("顺序已调整")

    def _更多参数(self):
        if self._打开高级设置 is not None:
            self._打开高级设置("adv_more")

    # ------------------------------------------------------------ 子任务页
    def _清空子任务区(self):
        while self._子任务布局.count():
            项 = self._子任务布局.takeAt(0)
            控件 = 项.widget()
            if 控件 is not None:
                控件.hide()
                控件.deleteLater()
        self.子开关.clear()
        self.子表单.clear()
        self._子标题.clear()

    def _显示参数页(self, 键):
        组键 = 子任务所属组.get(键, 键)
        if 组键 not in 任务组定义映射:
            组键 = 任务组定义列表[0].键
        self._当前页键 = 组键
        self._清空子任务区()
        if self._设置 is None:
            return
        组 = 任务组定义映射[组键]
        self.参数标题.setText(组.名称)
        self.参数说明.setText(组.说明)
        self.更多按钮.setVisible(self._打开高级设置 is not None and 组键 in ("main", "night"))
        from 界面.高级主题 import 滑动开关

        for 子 in 组.子任务:
            定义 = 计划.任务计划定义映射[子]
            块 = QFrame()
            块.setObjectName("子任务块")
            块布局 = QVBoxLayout(块)
            块布局.setContentsMargins(14, 11, 14, 12)
            块布局.setSpacing(6)
            开关 = 滑动开关(子任务短名.get(子, 定义.名称), 子任务已勾选(self._设置, 子))
            字体 = 开关.font()
            字体.setBold(True)
            开关.setFont(字体)
            开关.setToolTip(定义.说明)
            块布局.addWidget(开关)
            原因 = 计划.任务不可用原因(子)
            if 原因:
                开关.setEnabled(False)
                开关.setToolTip(原因)
                开关.setText(f"{子任务短名.get(子, 定义.名称)}（不可用）")
            说明 = 标签(f"{原因}，暂不执行。" if 原因 else 定义.说明, "弱", 换行=True)
            块布局.addWidget(说明)
            页 = 计划.主界面参数表.get(子)
            表单 = 参数表单(self._安排保存, 多选列数=3, 数值列数=2)
            if 页 is not None and 页.字段:
                表单.显示(页, self._设置)
            表单.setVisible(开关.isChecked() and bool(页 and 页.字段))
            块布局.addWidget(表单)
            开关.toggled.connect(lambda 开, 键=子: self._子任务切换(键, 开))
            self.子开关[子] = 开关
            self.子表单[子] = 表单
            self._子任务布局.addWidget(块)
        self._子任务布局.addStretch(1)
        self._刷新运行标记()

    def _子任务切换(self, 键: str, 开: bool):
        if 键 == "account_hosting" and self._设置 is not None:
            with QSignalBlocker(self.子开关[键]):
                self.子开关[键].setChecked(self._设置.是否开启账号托管)
            self.切换托管(开)
            return
        表单 = self.子表单.get(键)
        if 表单 is not None:
            表单.setVisible(开 and 表单.页 is not None and bool(表单.页.字段))
        定义 = 计划.任务计划定义映射[键]
        if 开 and 定义.类型 in ("list", "string") and not 子任务已勾选(self._设置, 键):
            self.状态.setText(f"请填写“{子任务短名.get(键, 定义.名称)}”的目标，填写后即启用")
            return
        self._安排保存("子任务已修改")

    # ------------------------------------------------------------ 保存
    def _安排保存(self, 说明: str = ""):
        if self._载入中 or self._设置 is None:
            return
        self.状态.setText((说明 + "，" if 说明 else "") + "正在保存…")
        self._未保存 = True
        self.保存计时.start()

    def _写入任务列表(self, 设置):
        组顺序 = []
        停用 = []
        for 行 in range(self.任务列表.count()):
            项 = self.任务列表.item(行)
            组键 = 项.data(_键角色)
            组顺序.append(组键)
            if 项.checkState() != Qt.Checked:
                停用.append(组键)
        if 组顺序:
            设置.任务计划顺序 = 按组展开顺序(组顺序)
        设置.已停用任务组 = 停用

    def 切换托管(self, 开):
        if self.设置.是否开启账号托管 == 开:
            return None
        def 修改(设置):
            计划.设置任务开关(设置, "account_hosting", 开)
        错误 = self.保存外部修改(修改)
        self.状态.setText(错误 or "模式已保存，运行中的任务请停止后重新开始")
        return 错误

    def _确认模式(self, 新):
        if 新.是否开启账号托管 == self._设置.是否开启账号托管:
            return True
        差异 = "、".join(f"{名}→{值}" for 名, 值 in vars(新).items()
                     if 名 not in ("托管原值", "已停用任务组") and getattr(self._设置, 名, None) != 值)
        说明 = "将切为新手号，允许工人升级、自动报名和排位出击。大号请取消。" if 新.是否开启账号托管 else (
            "将恢复托管前的选择。" if self._设置.托管原值 else
            "旧版配置没有托管前记录，将关闭下列托管开关，请核对后重新选择。")
        return 确认(self.任务列表, "确认切换账号模式", 说明 + "运行中须停止后重新开始。\n" + 差异)

    def 保存(self) -> bool:
        self.保存计时.stop()
        if self._设置 is None:
            return False
        self._未保存 = True
        设置 = deepcopy(self._设置)
        try:
            for 子, 表单 in self.子表单.items():
                if 表单.页 is not None and 表单.页.字段:
                    计划.应用参数(设置, 子, 表单.表单值())
            for 子, 开关 in self.子开关.items():
                定义 = 计划.任务计划定义映射[子]
                # list/string 子任务的“开”由目标决定；关掉时清空目标。
                if 子.startswith("capital_") and 计划.任务不可用原因(子):
                    continue
                if 定义.类型 == "bool" or not 开关.isChecked():
                    计划.设置任务开关(设置, 子, 开关.isChecked())
            self._写入任务列表(设置)
            self.控制器.保存任务设置(设置)
        except ValueError as 异常:
            self.状态.setText(f"未保存：{异常}")
            return False
        except Exception as 异常:
            self.状态.setText(f"保存失败：{异常}")
            self.上下文.记录操作(f"任务设置保存失败：{异常}")
            return False
        self._设置 = 设置
        self._未保存 = False
        self.状态.setText("✓ 已自动保存")
        self.上下文.记录操作("任务设置已保存")
        self._同步启用状态()
        if callable(self.设置保存回调):
            self.设置保存回调()
        return True

    def 保存外部修改(self, 修改) -> str | None:
        """在副本上提交高级设置，失败或取消时不替换已保存对象。"""
        if self._设置 is None:
            return "设置尚未载入"
        if self.有未保存修改 and not self.保存():
            return self.状态.text()
        try:
            新 = deepcopy(self._设置)
            修改(新)
            if 新.是否开启账号托管 and not self._设置.是否开启账号托管:
                计划.补充托管优先级(新)
            if not self._确认模式(新):
                return "已取消模式切换"
            self.控制器.保存任务设置(新)
            self._设置 = 新
        except ValueError as 异常:
            return str(异常)
        except Exception as 异常:
            self.上下文.记录操作(f"高级设置保存失败：{异常}")
            return f"保存失败：{异常}"
        self._重建任务列表()
        self.上下文.记录操作("高级设置已保存")
        # 主界面表单可能显示同一字段（如资源打满后动作），重新渲染保持一致。
        self._载入中 = True
        try:
            self._显示参数页(self._当前页键)
        finally:
            self._载入中 = False
        return None

    def _同步启用状态(self):
        """list/string 子任务没填目标时开关弹回关闭，并刷新左栏“已选几项”。"""
        缺目标 = []
        self._载入中 = True
        try:
            for 子, 开关 in self.子开关.items():
                启用 = 子任务已勾选(self._设置, 子)
                if 开关.isChecked() and not 启用:
                    缺目标.append(子任务短名.get(子, 子))
                    开关.blockSignals(True)
                    开关.setChecked(False)
                    开关.blockSignals(False)
                    表单 = self.子表单.get(子)
                    if 表单 is not None:
                        表单.setVisible(True)  # 保持可见，方便填写目标
        finally:
            self._载入中 = False
        self._刷新组名称()
        if 缺目标:
            self.状态.setText(f"已保存；“{'、'.join(缺目标)}”需要先填写目标才会启用")
