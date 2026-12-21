"""一键运行（MAA 式单屏）：任务 · 常用参数 · 日志 三栏。

运行状态、今日数据和提醒在主窗口顶部；这里只放三栏内容。
"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QPushButton, QSplitter, QStackedWidget, QVBoxLayout, QWidget

from 应用.日志模型 import 筛选模式列表
from 界面.任务计划组件 import 任务计划组件
from 界面.日志视图 import 日志视图
from 界面.页面基类 import 页面基类
from 界面.组件 import 卡片, 标签, 横排


def 格式化夜世界刷墙防空跑状态(状态数据: dict | None, 设置=None) -> str:
    """格式化夜世界满仓自动刷墙与防空跑开关、当前状态及最近一次结果。"""
    信息 = 状态数据 if isinstance(状态数据, dict) else {}
    if "夜世界满仓自动刷墙" in 信息:
        刷墙开 = bool(信息.get("夜世界满仓自动刷墙"))
    else:
        刷墙开 = bool(getattr(设置, "夜世界满仓自动刷墙", False))
    if "夜世界满仓防空跑" in 信息:
        防空跑开 = bool(信息.get("夜世界满仓防空跑"))
    else:
        防空跑开 = bool(getattr(设置, "夜世界满仓防空跑", True))
    当前状态 = str(信息.get("当前状态") or "待命")
    最近结果 = str(信息.get("最近结果") or "暂无记录")
    return (
        f"夜世界满仓刷墙：{'开' if 刷墙开 else '关'} · "
        f"防空跑：{'开' if 防空跑开 else '关'}（{当前状态}） · "
        f"最近：{最近结果}"
    )


def 格式化过夜运行看板(看板数据: dict | None) -> str:
    """格式化过夜运行看板：待命次数、恢复已用/剩余额度、OCR 失败率、平均下兵耗时。"""
    信息 = 看板数据 if isinstance(看板数据, dict) else {}
    待命次数 = int(信息.get("待命次数", 0) or 0)
    恢复已用 = int(信息.get("恢复已用", 0) or 0)
    恢复上限 = int(信息.get("恢复上限", 5) or 5)
    恢复剩余 = int(信息.get("恢复剩余", max(0, 恢复上限 - 恢复已用)) or 0)
    ocr失败率 = float(信息.get("OCR失败率", 0.0) or 0.0)
    平均下兵秒 = float(信息.get("平均下兵耗时秒", 0.0) or 0.0)
    文本 = (
        f"过夜看板：待命 {待命次数} 次 · "
        f"恢复额度 {恢复已用}/{恢复上限}（剩 {恢复剩余}） · "
        f"OCR 失败率 {ocr失败率:.1f}% · "
        f"平均下兵 {平均下兵秒:.1f}s"
    )
    性能摘要 = str(信息.get("性能摘要") or "").strip()
    if 性能摘要:
        # rc180 P0：最近一次 [性能统计]（平均/p95 毫秒×次数）。
        文本 += f"\n性能（{信息.get('性能更新时间') or '-'}）：{性能摘要}"
    return 文本


def 格式化过夜早报摘要(早报数据: dict | None) -> str:
    """格式化过夜早报轻量摘要行（无数据时优雅降级）。"""
    try:
        from 应用.过夜早报 import 格式化早报摘要行

        return 格式化早报摘要行(早报数据)
    except Exception:
        记录当前异常()
        return "过夜早报：暂无记录"


def 格式化托管账本摘要(档案: dict | None = None) -> tuple[str, str]:
    """返回 (单行托管账本摘要, 多行悬浮详情) 供运行页实时展示。"""
    try:
        from 模块 import 托管决策脑

        数据 = 档案 if isinstance(档案, dict) else 托管决策脑.读取档案()
        到期 = 托管决策脑.扫描到期项目(数据)
        决策 = 数据.get("最近决策") if isinstance(数据.get("最近决策"), dict) else {}
        事项表 = 数据.get("事项账本") if isinstance(数据.get("事项账本"), dict) else {}
        if not 决策 and not 事项表 and not 到期["进行中"] and not 到期["已到期"]:
            return "托管账本：待启动（开启 24h 托管后自动记录进度与升级倒计时）", ""

        段: list[str] = []
        if 到期["已到期"]:
            段.append(f"已到期 {len(到期['已到期'])} 项（待验收）")
        elif 到期["进行中"]:
            段.append(f"升级/研究中 {len(到期['进行中'])} 项｜最早：{到期['最早完工摘要']}")
        最近摘要 = str(决策.get("摘要") or "").strip()
        if 最近摘要:
            段.append(最近摘要[:85] + ("…" if len(最近摘要) > 85 else ""))
        elif 事项表:
            段.append(f"已记 {len(事项表)} 项执行记录")
        单行 = "托管账本：" + ("｜".join(段) if 段 else "运行中")

        详情行: list[str] = []
        if 决策.get("时刻"):
            详情行.append(f"最近决策（{决策['时刻']}）：{决策.get('摘要', '')}")
        if 到期["已到期"]:
            详情行.append("【已到期验收】" + "、".join(f"{x['世界']}{x['名称']}({x['状态说明']})" for x in 到期["已到期"]))
        if 到期["进行中"]:
            详情行.append("【进行中倒计时】")
            for x in 到期["进行中"][:8]:
                详情行.append(f"  · {x['世界']}{x['名称']}：{x['状态说明']}（预计 {x['预计完成时刻']}）")
        if 事项表:
            最近项 = sorted(
                (v for v in 事项表.values() if isinstance(v, dict) and v.get("上次执行时间戳")),
                key=lambda v: float(v.get("上次执行时间戳", 0)),
                reverse=True,
            )[:8]
            if 最近项:
                详情行.append("【最近执行记录】")
                for v in 最近项:
                    详情行.append(
                        f"  · {v.get('名称', v.get('任务键', ''))}：{v.get('上次执行时刻', '')[-8:]} [{v.get('上次结果', '')}] {v.get('上次摘要', '')[:40]}"
                    )
        return 单行, "\n".join(详情行)
    except Exception:
        记录当前异常()
        return "托管账本：暂无记录", ""


class 运行页(页面基类):
    标题 = "一键运行"
    说明 = "勾选任务并排好顺序，点击“开始”。只运行你勾选的任务。"

    def __init__(self, 上下文, 打开悬浮窗, 打开高级设置=None):
        super().__init__(上下文, 可滚动=False)
        self.布局.setContentsMargins(14, 10, 14, 12)
        self.计划 = 任务计划组件(上下文, 打开高级设置)
        self._模式 = "重点"

        主体 = QHBoxLayout()
        主体.setSpacing(10)
        主体.addWidget(self.计划.任务卡, 0)
        # 参数栏与日志栏之间可拖动：想多看日志就把分隔条往左拖。
        self.分栏 = QSplitter(Qt.Horizontal)
        self.分栏.setObjectName("运行分栏")
        self.分栏.setChildrenCollapsible(False)
        self.分栏.setHandleWidth(10)
        self.分栏.addWidget(self.计划.设置卡)

        日志卡 = 卡片(边距=14)
        日志卡.setMinimumWidth(260)
        self._模式组 = QButtonGroup(self)
        self._模式组.setExclusive(True)
        self.模式按钮: dict[str, QPushButton] = {}
        for 模式 in 筛选模式列表:
            按钮 = QPushButton(模式)
            按钮.setObjectName("分段")
            按钮.setCursor(Qt.PointingHandCursor)
            按钮.setCheckable(True)
            按钮.setChecked(模式 == self._模式)
            按钮.clicked.connect(lambda _=False, 名=模式: self.切换模式(名))
            self._模式组.addButton(按钮)
            self.模式按钮[模式] = 按钮
        悬浮 = QPushButton("悬浮")
        悬浮.setObjectName("分段")
        悬浮.setToolTip("置顶半透明日志窗，边看游戏边看日志")
        悬浮.clicked.connect(打开悬浮窗)
        self.看板按钮 = QPushButton("看板")
        self.看板按钮.setObjectName("分段")
        self.看板按钮.setCheckable(True)
        self.看板按钮.setToolTip("显示/隐藏夜世界刷墙、过夜看板和早报")
        self.账本按钮 = QPushButton("账本")
        self.账本按钮.setObjectName("分段")
        self.账本按钮.setToolTip("打开 24 小时托管账本与巡检截图目录")
        self.账本按钮.clicked.connect(self.打开托管巡检目录)

        self._右栏组 = QButtonGroup(self)
        self._右栏组.setExclusive(True)
        self.日志页按钮 = QPushButton("日志")
        self.日志页按钮.setObjectName("分段")
        self.日志页按钮.setCheckable(True)
        self.日志页按钮.setChecked(True)
        self.AI对话按钮 = QPushButton("AI 对话")
        self.AI对话按钮.setObjectName("分段")
        self.AI对话按钮.setCheckable(True)
        self.AI对话按钮.setToolTip("直接在主页与本地 AI 对话、查看近期决策记录与记住本号规则")
        self._右栏组.addButton(self.日志页按钮, 0)
        self._右栏组.addButton(self.AI对话按钮, 1)
        日志卡.布局.addLayout(横排(
            self.日志页按钮, self.AI对话按钮, None, self.看板按钮, self.账本按钮, 悬浮, 间距=4,
        ))
        self.视图 = 日志视图(上下文.配色)
        self.视图.自动跟随 = True
        for 工具 in (self.日志页按钮, self.AI对话按钮, self.看板按钮, self.账本按钮, 悬浮):
            工具.setCursor(Qt.PointingHandCursor)
        最新 = QPushButton("↓")
        最新.setObjectName("回到底部")
        最新.setAccessibleName("回到最新日志")
        最新.setToolTip("回到最新日志并恢复自动跟随")
        最新.setCursor(Qt.PointingHandCursor)
        最新.setFixedSize(28, 28)
        滚动条 = self.视图.verticalScrollBar()

        def 更新跟随按钮(*_):
            最新.setEnabled(滚动条.value() < 滚动条.maximum() - 4)

        滚动条.valueChanged.connect(更新跟随按钮)
        滚动条.rangeChanged.connect(更新跟随按钮)
        最新.clicked.connect(lambda: 滚动条.setValue(滚动条.maximum()))
        更新跟随按钮()

        日志子页 = QWidget()
        日志子布局 = QVBoxLayout(日志子页)
        日志子布局.setContentsMargins(0, 0, 0, 0)
        日志子布局.setSpacing(6)
        日志子布局.addLayout(横排(*self.模式按钮.values(), None, 最新, 间距=4))
        self.视图.setContextMenuPolicy(Qt.CustomContextMenu)
        self.视图.customContextMenuRequested.connect(self._右键菜单)
        # 异常行“现场图”链接：按日志时间就近匹配 数据集/待命现场、低星复盘 的截图。
        self.现场图 = None
        try:
            from 界面.方案A部件 import 现场图索引

            self.现场图 = 现场图索引()
            self.视图.现场图查找 = self.现场图.查找
        except Exception:
            记录当前异常()
            self.现场图 = None
        self.视图.请求现场图.connect(self.打开现场图)
        self._现场图数量 = 0
        self.夜世界状态标签 = 标签(格式化夜世界刷墙防空跑状态(None), "次要")
        self.夜世界状态标签.setWordWrap(True)
        self.过夜看板标签 = 标签(格式化过夜运行看板(None), "次要")
        self.过夜看板标签.setWordWrap(True)
        self.过夜早报标签 = 标签(格式化过夜早报摘要(None), "次要")
        self.过夜早报标签.setWordWrap(True)
        self.合盖提示标签 = 标签("提示：合盖会停止运行（熄屏/锁屏可继续）", "弱")
        self.合盖提示标签.setWordWrap(True)
        self.合盖提示标签.setVisible(sys.platform == "darwin")
        # 看板默认折叠：这三行是过夜统计，平时不需要占日志区。
        self.看板区 = QWidget()
        看板布局 = QVBoxLayout(self.看板区)
        看板布局.setContentsMargins(0, 0, 0, 4)
        看板布局.setSpacing(4)
        看板布局.addWidget(self.夜世界状态标签)
        看板布局.addWidget(self.过夜看板标签)
        看板布局.addWidget(self.过夜早报标签)
        看板布局.addWidget(self.合盖提示标签)
        self.看板区.setVisible(False)
        self.看板按钮.toggled.connect(self.看板区.setVisible)
        self.托管账本标签 = 标签("托管账本：待启动", "次要")
        self.托管账本标签.setWordWrap(True)
        self.托管账本标签.setVisible(False)
        日志子布局.addWidget(self.托管账本标签)
        日志子布局.addWidget(self.看板区)
        日志子布局.addWidget(self.视图, 1)

        from 界面.小工具 import AI决策页

        self.主页AI面板 = AI决策页(getattr(上下文, "控制器", None), 紧凑=True)
        self.右栏栈 = QStackedWidget()
        self.右栏栈.addWidget(日志子页)
        self.右栏栈.addWidget(self.主页AI面板)

        def _切右栏(索引: int):
            self.右栏栈.setCurrentIndex(索引)
            if 索引 == 1:
                self.主页AI面板.刷新()

        self.日志页按钮.clicked.connect(lambda: _切右栏(0))
        self.AI对话按钮.clicked.connect(lambda: _切右栏(1))
        日志卡.布局.addWidget(self.右栏栈, 1)
        self.分栏.addWidget(日志卡)
        self.分栏.setStretchFactor(0, 4)
        self.分栏.setStretchFactor(1, 6)
        主体.addWidget(self.分栏, 1)
        self.布局.addLayout(主体, 1)

    # ------------------------------------------------------------ 生命周期
    def 载入(self):
        self.计划.载入()
        self.刷新运行看板()
        self.刷新日志(强制=True)

    def 页面显示(self):
        if not self.计划.有未保存修改:
            self.计划.载入()
        self.刷新运行看板()
        self.刷新日志(强制=True)

    def 应用配色(self, 色):
        self.视图.应用配色(色)
        self.计划._刷新运行标记()
        self.刷新日志(强制=True)

    def 刷新运行看板(self):
        """从数据库运行时状态刷新夜世界刷墙/防空跑状态与过夜运行看板。"""
        try:
            控制器 = self.上下文.控制器
            数据库 = 控制器.数据库
            设置 = 数据库.获取设置()
            状态 = 数据库.获取最新完整状态()
            数据 = getattr(状态, "状态数据", None)
            数据 = 数据 if isinstance(数据, dict) else {}
            夜世界信息 = 数据.get("夜世界刷墙防空跑状态")
            看板信息 = 数据.get("过夜运行看板")
            早报信息 = 数据.get("过夜早报")
            self.夜世界状态标签.setText(格式化夜世界刷墙防空跑状态(夜世界信息, 设置))
            self.过夜看板标签.setText(格式化过夜运行看板(看板信息))
            self.过夜早报标签.setText(格式化过夜早报摘要(早报信息))
            if isinstance(早报信息, dict) and 早报信息.get("文本"):
                self.过夜早报标签.setToolTip(str(早报信息.get("文本")))
            else:
                self.过夜早报标签.setToolTip("")
            托管开启 = bool(getattr(设置, "是否开启账号托管", False))
            self.托管账本标签.setVisible(托管开启)
            if 托管开启:
                账本文, 账本提示 = 格式化托管账本摘要()
                self.托管账本标签.setText(账本文)
                self.托管账本标签.setToolTip(账本提示)
        except Exception:
            记录当前异常()

    def 打开托管巡检目录(self):
        """在系统文件管理器中打开 24 小时托管账本与巡检截图目录。"""
        try:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            from 模块 import 托管巡检日志

            目录 = 托管巡检日志.巡检目录(创建=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(目录)))
        except Exception:
            记录当前异常()

    def 定时刷新(self):
        if self.现场图 is not None:
            self.现场图.刷新()
            数量 = len(self.现场图._条目)
            if 数量 != self._现场图数量:
                self._现场图数量 = 数量
                self.视图.现场图版本 += 1
        self.刷新运行看板()
        self.刷新日志()

    def 打开现场图(self, 时间戳: float, 日志文本: str):
        if self.现场图 is None:
            return None
        条目 = self.现场图.查找(时间戳)
        if 条目 is None:
            return None
        from 界面.方案A部件 import 打开现场图

        return 打开现场图(条目, 日志文本, self)

    # ------------------------------------------------------------ 日志
    @property
    def 模式(self) -> str:
        return self._模式

    def 切换模式(self, 模式: str):
        self._模式 = 模式
        self.模式按钮[模式].setChecked(True)
        self.刷新日志(强制=True)

    def _右键菜单(self, 位置):
        菜单 = self.视图.createStandardContextMenu()
        菜单.addSeparator()
        菜单.addAction("清空显示（不删除历史）", self._清空)
        菜单.exec(self.视图.viewport().mapToGlobal(位置))

    def _清空(self):
        self.上下文.聚合器.清空显示()
        self.刷新日志(强制=True)

    def 刷新日志(self, 强制: bool = False):
        结果 = self.上下文.聚合器.渲染(self._模式)
        if 强制:
            self.视图.应用配色(self.上下文.配色)
        self.视图.显示(结果, self.上下文.配色)
