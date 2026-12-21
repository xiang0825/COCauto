"""按 ``参数页`` 自动生成的参数表单（主界面常用参数与高级设置共用）。

标签放在控件上方、逐行纵向排列：窄栏里也不会出现 QFormLayout 换行时
标签与控件重叠的问题；多选项（兵种、白名单）按可用宽度分列。
"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractButton, QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from 应用 import 任务计划 as 计划
from 界面.组件 import 标签


# 只在某个开关打开时才生效的参数：开关关着时把参数行变灰，免得以为改了有用。
# 已核对执行代码：高速下兵方式只在启用高速下兵时用；自动配兵玩法只在启用自动配兵时用。
字段依赖: dict[str, str] = {
    "高速下兵方式": "是否启用高速下兵",
    "自动配兵玩法": "是否自动配兵",
    "本地模型服务地址": "是否启用本地模型辅助",
    "本地模型名称": "是否启用本地模型辅助",
    "本地模型API密钥": "是否启用本地模型辅助",
    "本地模型超时秒": "是否启用本地模型辅助",
    "本地模型视觉救场": "是否启用本地模型辅助",
    "本地模型托管参谋": "是否启用本地模型辅助",
}


class 参数表单(QWidget):
    """显示一页参数；任何修改都调用 ``修改回调``。"""

    def __init__(self, 修改回调: Callable[[], None], 多选列数: int = 1, 显示提示: bool = True,
                 数值列数: int = 1, 显示修改标记: bool = False, 父=None):
        super().__init__(父)
        self._外部修改回调 = 修改回调
        self._多选列数 = max(1, 多选列数)
        self._数值列数 = max(1, 数值列数)
        self._显示修改标记 = 显示修改标记
        self._显示提示 = 显示提示
        self.编辑器: dict[str, QWidget] = {}
        self.页: 计划.参数页 | None = None
        # 字段名 → (行控件, 名称标签或 None, 恢复按钮, 默认值)
        self._行: dict[str, tuple] = {}
        self._组标题: list[tuple[QLabel, list[str]]] = []
        self.专家区: QWidget | None = None
        self.专家按钮: QPushButton | None = None
        self._布局 = QVBoxLayout(self)
        self._布局.setContentsMargins(0, 0, 0, 0)
        self._布局.setSpacing(10)

    # ------------------------------------------------------------ 构建
    def 清空(self):
        while self._布局.count():
            项 = self._布局.takeAt(0)
            控件 = 项.widget()
            if 控件 is not None:
                控件.hide()
                控件.deleteLater()
        self.编辑器.clear()
        self._行.clear()
        self._组标题.clear()
        self.专家区 = None
        self.专家按钮 = None
        self.页 = None

    def _修改回调(self):
        self.刷新修改标记()
        self._刷新字段依赖()
        self._外部修改回调()

    def _刷新字段依赖(self):
        for 字段名, 开关名 in 字段依赖.items():
            行 = self._行.get(字段名)
            开关 = self.编辑器.get(开关名)
            if 行 is None or not isinstance(开关, QAbstractButton):
                continue
            行[0].setEnabled(开关.isChecked())

    @staticmethod
    def _占整行(字段: 计划.参数字段) -> bool:
        return 字段.类型 in ("bool", "multi", "list") or len(字段.提示) > 24

    def 显示(self, 页: 计划.参数页, 设置):
        self.清空()
        self.页 = 页
        if not 页.字段:
            self._布局.addWidget(标签("该任务没有额外参数，勾选即可启用。", "弱", 换行=True))
        默认设置 = _默认设置()
        常用 = [字段 for 字段 in 页.字段 if 字段.字段 not in 计划.专家字段]
        专家 = [字段 for 字段 in 页.字段 if 字段.字段 in 计划.专家字段]
        self._放置字段组(self._布局, 常用, 设置, 默认设置)
        if 专家:
            self.专家按钮 = QPushButton(f"▸ 专家参数（{len(专家)} 项，一般不用改）")
            self.专家按钮.setObjectName("链接")
            self.专家按钮.setCheckable(True)
            self.专家按钮.toggled.connect(self._切换专家区)
            self._布局.addWidget(self.专家按钮, 0, Qt.AlignLeft)
            self.专家区 = QWidget()
            区布局 = QVBoxLayout(self.专家区)
            区布局.setContentsMargins(0, 0, 0, 0)
            区布局.setSpacing(10)
            self._放置字段组(区布局, 专家, 设置, 默认设置, 使用分组=False)
            self.专家区.setVisible(False)
            self._布局.addWidget(self.专家区)
            # 专家参数被改过时默认展开，免得用户找不到自己改的东西。
            if self._显示修改标记 and any(self._已修改(字段.字段) for 字段 in 专家):
                self.专家按钮.setChecked(True)
        if self._显示提示:
            for 文本 in 页.提示:
                self._布局.addWidget(标签(文本, "提示条", 换行=True))
        self._布局.addStretch(1)
        self._刷新字段依赖()

    def _切换专家区(self, 展开: bool):
        if self.专家区 is not None:
            self.专家区.setVisible(展开)
        if self.专家按钮 is not None:
            数量 = sum(1 for 名 in self._行 if 名 in 计划.专家字段)
            箭头 = "▾" if 展开 else "▸"
            self.专家按钮.setText(f"{箭头} 专家参数（{数量} 项，一般不用改）")

    def _放置字段组(self, 布局, 字段列表, 设置, 默认设置, 使用分组: bool = True):
        分组顺序: list[str] = []
        分组字段: dict[str, list] = {}
        for 字段 in 字段列表:
            组 = 计划.字段分组.get(字段.字段, "") if 使用分组 else ""
            if 组 not in 分组字段:
                分组顺序.append(组)
                分组字段[组] = []
            分组字段[组].append(字段)
        # 未分组字段排在最前（一般是最常用的几项）。
        分组顺序.sort(key=lambda 组: 组 != "")
        for 组 in 分组顺序:
            if 组 and len(分组顺序) > 1:
                标题 = QLabel(组)
                标题.setObjectName("分组标题")
                标题.setStyleSheet("font-weight: 600; margin-top: 6px;")
                布局.addWidget(标题)
                self._组标题.append((标题, [字段.字段 for 字段 in 分组字段[组]]))
            网格容器 = QWidget()
            网格 = QGridLayout(网格容器)
            网格.setContentsMargins(0, 0, 0, 0)
            网格.setHorizontalSpacing(18)
            网格.setVerticalSpacing(10)
            行号, 列号 = 0, 0
            for 字段 in 分组字段[组]:
                行 = self._创建行(字段, 设置, 默认设置)
                if self._数值列数 > 1 and not self._占整行(字段):
                    网格.addWidget(行, 行号, 列号, Qt.AlignTop)
                    列号 += 1
                    if 列号 >= self._数值列数:
                        行号, 列号 = 行号 + 1, 0
                else:
                    if 列号:
                        行号, 列号 = 行号 + 1, 0
                    网格.addWidget(行, 行号, 0, 1, self._数值列数)
                    行号 += 1
            for 列 in range(self._数值列数):
                网格.setColumnStretch(列, 1)
            布局.addWidget(网格容器)

    def _创建行(self, 字段: 计划.参数字段, 设置, 默认设置) -> QWidget:
        编辑器 = self._创建编辑器(字段, 设置)
        self.编辑器[字段.字段] = 编辑器
        行 = QWidget()
        行布局 = QVBoxLayout(行)
        行布局.setContentsMargins(0, 0, 0, 0)
        行布局.setSpacing(4)
        默认值 = 字段.当前值(默认设置) if 默认设置 is not None else None
        恢复 = QPushButton("恢复默认")
        恢复.setObjectName("链接")
        恢复.setCursor(Qt.PointingHandCursor)
        恢复.setToolTip(f"默认：{_显示值(默认值)}")
        恢复.clicked.connect(lambda _=False, 名=字段.字段: self.恢复单项(名))
        名 = None
        if 字段.类型 != "bool":
            名 = QLabel(字段.标签)
            名.setObjectName("次要")
            行布局.addLayout(_横排(名, 恢复))
            行布局.addWidget(编辑器)
        else:
            行布局.addLayout(_横排(编辑器, 恢复))
        if 字段.提示:
            行布局.addWidget(标签(字段.提示, "弱", 换行=True))
        self._行[字段.字段] = (行, 名, 恢复, 默认值, 字段)
        self._刷新修改标记(字段.字段)
        return 行

    # ------------------------------------------------------------ 修改标记
    def _已修改(self, 名称: str) -> bool:
        项 = self._行.get(名称)
        if 项 is None or 项[4].类型 == "secret":
            return False
        当前 = self.表单值().get(名称)
        return _规范(当前) != _规范(项[3])

    def _刷新修改标记(self, 名称: str):
        项 = self._行.get(名称)
        if 项 is None:
            return
        _行, 名, 恢复, 默认值, 字段 = 项
        已改 = self._显示修改标记 and self._已修改(名称)
        恢复.setVisible(已改)
        if 名 is not None:
            名.setText(f"{字段.标签}  ● 已改" if 已改 else 字段.标签)
            名.setToolTip(f"默认：{_显示值(默认值)}" if 已改 else "")

    def 刷新修改标记(self):
        for 名称 in list(self._行):
            self._刷新修改标记(名称)

    def 恢复单项(self, 名称: str):
        项 = self._行.get(名称)
        if 项 is None:
            return
        控件 = self.编辑器[名称]
        默认值 = 项[3]
        if hasattr(控件, "勾选框"):
            for 选项, 框 in 控件.勾选框.items():
                框.setChecked(选项 in set(默认值 or []))
        elif isinstance(控件, QAbstractButton):
            控件.setChecked(bool(默认值))
        elif isinstance(控件, QComboBox):
            控件.setCurrentText(str(默认值 or ""))
        elif isinstance(控件, QPlainTextEdit):
            控件.setPlainText(str(默认值 or ""))
        else:
            控件.setText("" if 默认值 is None else str(默认值))
        self._刷新修改标记(名称)
        self._修改回调()

    # ------------------------------------------------------------ 搜索
    def 过滤(self, 关键词: str) -> int:
        """只显示标签/提示含关键词的参数；返回匹配数。空关键词恢复全部。"""
        关键词 = (关键词 or "").strip().lower()
        匹配数 = 0
        专家有匹配 = False
        for 名称, (行, _名, _恢复, _默认, 字段) in self._行.items():
            命中 = not 关键词 or 关键词 in f"{字段.标签} {字段.提示} {名称}".lower()
            行.setVisible(命中)
            if 命中 and 关键词:
                匹配数 += 1
                专家有匹配 = 专家有匹配 or 名称 in 计划.专家字段
        for 标题, 字段名列表 in self._组标题:
            标题.setVisible(not 关键词 or any(
                关键词 in f"{self._行[名][4].标签} {self._行[名][4].提示} {名}".lower()
                for 名 in 字段名列表
            ))
        if self.专家按钮 is not None:
            if 关键词:
                self.专家按钮.setChecked(专家有匹配)
                self.专家按钮.setVisible(专家有匹配)
            else:
                self.专家按钮.setVisible(True)
        return 匹配数 if 关键词 else len(self._行)

    def _创建编辑器(self, 字段: 计划.参数字段, 设置) -> QWidget:
        值 = 字段.当前值(设置)
        if 字段.类型 == "bool":
            from 界面.高级主题 import 滑动开关

            控件 = 滑动开关(字段.标签, bool(值))
            控件.toggled.connect(lambda _=None: self._修改回调())
        elif 字段.类型 == "choice":
            控件 = QComboBox()
            控件.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            控件.setMinimumContentsLength(6)
            控件.addItems(list(字段.选项))
            if 值 and str(值) not in 字段.选项:
                控件.addItem(str(值))
            控件.setCurrentText(str(值 or ""))
            控件.currentTextChanged.connect(lambda _=None: self._修改回调())
        elif 字段.类型 == "multi":
            控件 = self._创建多选(字段, 值)
        elif 字段.类型 == "list":
            控件 = QPlainTextEdit(str(值 or ""))
            控件.setFixedHeight(64)
            控件.setPlaceholderText("例如：弓箭塔、加农炮")
            控件.textChanged.connect(lambda: self._修改回调())
        else:
            控件 = QLineEdit("" if 值 is None else str(值))
            if 字段.类型 == "secret":
                控件.setEchoMode(QLineEdit.Password)
                控件.setPlaceholderText("粘贴 Token")
            if 字段.类型 in ("int", "float"):
                控件.setMaximumWidth(220)
            控件.textEdited.connect(lambda _=None: self._修改回调())
        return 控件

    def _创建多选(self, 字段: 计划.参数字段, 值) -> QWidget:
        from 任务流程.军队配置 import 兵种资料

        控件 = QScrollArea()
        控件.setWidgetResizable(True)
        控件.setFrameShape(QFrame.NoFrame)
        控件.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        行数 = -(-len(字段.选项) // self._多选列数)
        控件.setFixedHeight((行数 if 行数 <= 12 else 7) * 28 - 2 if 行数 else 0)
        内容 = QWidget()
        内容.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        网格 = QGridLayout(内容)
        网格.setContentsMargins(0, 0, 8, 0)
        网格.setHorizontalSpacing(14)
        网格.setVerticalSpacing(2)
        控件.setWidget(内容)
        控件.勾选框 = {}
        已选 = set(值 or [])
        for 序号, 名称 in enumerate(字段.选项):
            框 = QCheckBox(兵种资料.显示名(名称))
            框.setObjectName("多选项")
            框.setMinimumHeight(26)
            框.setCursor(Qt.PointingHandCursor)
            职责 = 兵种资料.职责(名称)
            法术职责 = 兵种资料.法术职责(名称)
            if 职责:
                框.setToolTip(f"{职责}：{兵种资料.职责说明[职责]}")
            elif 法术职责:
                框.setToolTip(f"{法术职责}：{兵种资料.法术职责说明[法术职责]}")
            框.setChecked(名称 in 已选)
            框.toggled.connect(lambda _=None: self._修改回调())
            网格.addWidget(框, 序号 // self._多选列数, 序号 % self._多选列数)
            控件.勾选框[名称] = 框
        return 控件

    # ------------------------------------------------------------ 读取
    def 表单值(self) -> dict:
        值 = {}
        for 名称, 控件 in self.编辑器.items():
            if hasattr(控件, "勾选框"):
                值[名称] = [项 for 项, 框 in 控件.勾选框.items() if 框.isChecked()]
            elif isinstance(控件, QAbstractButton):
                值[名称] = 控件.isChecked()
            elif isinstance(控件, QComboBox):
                值[名称] = 控件.currentText()
            elif isinstance(控件, QPlainTextEdit):
                值[名称] = 控件.toPlainText()
            else:
                值[名称] = 控件.text()
        return 值


def _默认设置():
    try:
        from 数据库.任务数据库 import 玩家设置

        return 玩家设置()
    except Exception:
        记录当前异常()
        return None


def _规范(值):
    if isinstance(值, (list, tuple)):
        return tuple(str(项) for 项 in 值)
    if isinstance(值, bool):
        return 值
    if 值 is None:
        return ""
    文本 = str(值).strip().replace(",", "")
    try:
        return float(文本)
    except ValueError:
        return 文本


def _显示值(值) -> str:
    if isinstance(值, bool):
        return "开" if 值 else "关"
    if isinstance(值, (list, tuple)):
        return "、".join(map(str, 值)) or "（空）"
    return "（空）" if 值 in (None, "") else str(值)


def _横排(*控件) -> QHBoxLayout:
    布局 = QHBoxLayout()
    布局.setContentsMargins(0, 0, 0, 0)
    布局.setSpacing(8)
    for 项 in 控件:
        布局.addWidget(项)
    布局.addStretch(1)
    return 布局
