"""主窗口（方案 A 单屏）：状态栏 + 今日数据条 + 提醒条 + 任务/参数/日志三栏。

只控制一个游戏。连接、高级参数、主题和更新收进「高级设置」窗口。
"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import time
import webbrowser

from PySide6.QtCore import QEvent, QObject, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QMainWindow, QProgressBar, QPushButton,
    QVBoxLayout, QWidget,
)

from 应用.控制器 import 应用控制器, 状态已停止, 状态暂停中, 状态运行中
from 应用.快捷键 import 全局快捷键
from 应用.日志模型 import 展示文本, 日志聚合器
from 数据库.今日统计 import 格式化数量
from 界面.主题 import 按名称取配色, 是暗色, 下一个配色, 默认主题名, 生成样式表
from 界面.页面基类 import 界面上下文
from 界面.组件 import 后台执行, 应用图标, 提示错误, 提示信息, 标签, 状态胶囊, 省略标签, 确认

# 竞赛积分超过这么久没更新，多半是上一期的数据，不再显示。
竞赛积分有效秒 = 10 * 24 * 3600


def 竞赛已接任务文本(竞赛: dict) -> str:
    """部落竞赛已接任务（与“正在执行”的任务分开显示）；没有已接任务返回空串。"""
    名称 = str((竞赛 or {}).get("当前任务") or "").strip()
    if not 名称:
        return ""
    文本 = f"竞赛已接：{名称}"
    进度 = (竞赛 or {}).get("当前任务进度")
    if isinstance(进度, (list, tuple)) and len(进度) == 2:
        try:
            文本 += f" · 进度 {int(进度[0])}/{int(进度[1])}"
        except (TypeError, ValueError):
            pass
    return 文本


def 停止清理后应清空界面(结果) -> bool:
    """只有数据库日志确实已导出并清空，界面日志才跟着清；失败/跳过/线程未退出都保留。"""
    return 结果 is not None and bool(getattr(结果, "成功", False))


def 运行状态文本(任务名称: str | None, 阶段: str | None) -> str:
    """顶栏：正在执行的任务名 + 最近关键状态；两者都没有时给等待提示。"""
    if 任务名称 and 阶段:
        return f"正在执行：{任务名称} · {阶段}"
    if 任务名称:
        return f"正在执行：{任务名称}"
    if 阶段:
        return 阶段
    return "正在运行，等待下一条关键状态…"


# 提醒条只显示最近这段时间内的异常。
提醒有效秒 = 30 * 60


托盘设置键 = "最小化到托盘"


def 退出应用():
    """结束事件循环；UI入口 随后回收监控中心并退出进程（测试里替换掉）。"""
    应用 = QApplication.instance()
    应用.setQuitOnLastWindowClosed(True)
    应用.quit()


def 界面设置() -> QSettings:
    """窗口尺寸、主题等界面偏好；测试里替换成临时文件，避免清掉真实设置。"""
    from 工具包.运行路径 import 获取macOS数据根目录, 是macOS打包环境

    if 是macOS打包环境():
        return QSettings(str(获取macOS数据根目录(创建=True) / "settings.ini"), QSettings.IniFormat)
    return QSettings("COCauto", "城控")


class _热键信号(QObject):
    按下 = Signal(str)
    注册失败 = Signal(str)


def 时长文本(秒: float) -> str:
    秒 = int(max(0, 秒))
    时, 余 = divmod(秒, 3600)
    return f"{时}:{余 // 60:02d}" if 时 else f"{余 // 60} 分钟"


class _数据项(QWidget):
    def __init__(self, 名称: str, 色名: str | None = None):
        super().__init__()
        布局 = QVBoxLayout(self)
        布局.setContentsMargins(12, 0, 12, 0)
        布局.setSpacing(0)
        self.名 = 标签(名称, "数据名")
        self.值 = QLabel("—")
        self.值.setObjectName(色名 or "数据值")
        布局.addWidget(self.名)
        布局.addWidget(self.值)


class 主窗口(QMainWindow):
    窗口标题 = "城控 · 部落冲突控制台"

    def __init__(self, 控制器: 应用控制器, 日志队列, 版本号: str, *, 自检设置=None):
        super().__init__()
        self.控制器 = 控制器
        self.版本号 = 版本号
        self._离线自检 = 自检设置 is not None
        self._设置 = 自检设置 if self._离线自检 else 界面设置()
        self._配色 = 按名称取配色(str(self._设置.value("主题v2", 默认主题名)))
        self._悬浮窗 = None
        self._高级设置 = None
        self._最新发布 = None
        self._关闭中 = False
        self._提醒已读至 = time.time() - 提醒有效秒
        self._当前提醒 = None
        self._空闲文字, self._空闲已读, self._空闲下次计算 = "", "", 0.0
        self._战报窗 = None
        self._方案窗 = None
        self._工具窗 = None
        self._图标状态 = None

        数据库 = 控制器.数据库
        self.聚合器 = 日志聚合器(
            日志队列,
            读取历史=lambda 起始: 数据库.查询日志历史(起始时间=起始),
        )
        self.上下文 = 界面上下文(
            控制器=控制器, 聚合器=self.聚合器, 配色=self._配色,
            记录操作=self._记录操作, 打开页面=self.打开页面,
        )

        self.setWindowTitle(self.窗口标题)
        self.setMinimumSize(800, 540)
        self._构建界面()
        self._应用主题(self._配色)
        self._恢复窗口尺寸()

        self._刷新计时 = QTimer(self)
        self._刷新计时.timeout.connect(self._每秒刷新)
        self._刷新计时.start(1000)
        self._日志计时 = QTimer(self)
        self._日志计时.timeout.connect(self._消费日志)
        self._日志计时.start(500)
        self._历史计时 = QTimer(self)
        self._历史计时.timeout.connect(self._同步历史)
        self._历史计时.start(3000)

        self._热键信号 = _热键信号()
        self._热键信号.按下.connect(self._处理热键)
        self._热键信号.注册失败.connect(self._启用窗口内热键)
        self._热键 = 全局快捷键(self._热键信号.按下.emit, self._热键信号.注册失败.emit)
        if not self._离线自检:
            self._热键.启动()

        # 系统托盘默认关闭：关窗即退出。勾选「最小化到托盘」后才创建托盘图标。
        self.托盘 = None
        self._同步托盘()

    # ================================================================ 构建
    def _构建界面(self):
        from 界面.页面_运行 import 运行页

        根 = QWidget()
        根.setObjectName("根")
        纵 = QVBoxLayout(根)
        纵.setContentsMargins(0, 0, 0, 0)
        纵.setSpacing(0)
        纵.addWidget(self._构建顶栏())
        from 界面.方案A部件 import 运行光条

        self.光条 = 运行光条()
        纵.addWidget(self.光条)
        纵.addWidget(self._构建数据条())
        纵.addWidget(self._构建今日条())
        纵.addWidget(self._构建更新提示条())
        纵.addWidget(self._构建提醒条())
        self.运行页 = 运行页(self.上下文, self.切换悬浮窗, self.打开高级设置)
        纵.addWidget(self.运行页, 1)
        self.setCentralWidget(根)
        # 旧接口：部分调用方按名称取页面。
        self._页面 = {"一键运行": self.运行页}

    def _构建顶栏(self) -> QWidget:
        顶栏 = QWidget()
        顶栏.setObjectName("顶栏")
        布局 = QHBoxLayout(顶栏)
        布局.setContentsMargins(12, 10, 12, 10)
        布局.setSpacing(7)
        from 界面.高级主题 import 呼吸状态指示灯

        self.指示灯 = 呼吸状态指示灯("待机", 12)
        布局.addWidget(self.指示灯, 0, Qt.AlignVCenter)
        self.状态 = 状态胶囊(self._配色)
        self.状态.显示圆点 = False
        布局.addWidget(self.状态, 0, Qt.AlignVCenter)
        self.当前动作 = 省略标签("")
        self.当前动作.setObjectName("当前动作")
        布局.addWidget(self.当前动作, 1)
        self.设备按钮 = QPushButton("")
        self.设备按钮.setObjectName("设备芯片")
        self.设备按钮.setToolTip("模拟器连接（点击打开连接设置）")
        self.设备按钮.clicked.connect(lambda: self.打开高级设置("connection"))
        布局.addWidget(self.设备按钮, 0, Qt.AlignVCenter)
        self.托管按钮 = QPushButton("未托管(大号)")
        self.托管按钮.setObjectName("托管芯片")
        self.托管按钮.setCursor(Qt.PointingHandCursor)
        self.托管按钮.setToolTip("查看或切换 24 小时账号托管任务")
        self.托管按钮.clicked.connect(self._定位账号托管任务)
        布局.addWidget(self.托管按钮, 0, Qt.AlignVCenter)
        self._上次托管徽章状态 = None
        self.主按钮 = QPushButton("开始")
        self.主按钮.setObjectName("主按钮")
        self.主按钮.setMinimumWidth(92)
        self.主按钮.clicked.connect(self._主按钮点击)
        self.停止按钮 = QPushButton("停止")
        self.停止按钮.setObjectName("危险按钮")
        self.停止按钮.clicked.connect(self._停止)
        self.战报按钮 = QPushButton("战报")
        self.战报按钮.setToolTip("今日战报：今日 vs 昨日 + 每小时效率")
        self.战报按钮.clicked.connect(self.打开战报)
        self.方案按钮 = QPushButton("方案")
        self.方案按钮.setToolTip("配置方案：一键切换、差异预览、撤销、导入导出")
        self.方案按钮.clicked.connect(self.打开方案)
        self.工具按钮 = QPushButton("工具")
        self.工具按钮.setObjectName("链接")  # 次要功能：不画边框，800 宽时也不挤掉“F1 开始”
        self.工具按钮.setToolTip("小工具：玩家数据识别、今日活动、兵种搭配资料、新手号（和主功能分开）")
        self.工具按钮.clicked.connect(self.打开小工具)
        self.设置按钮 = QPushButton("高级设置")
        self.设置按钮.clicked.connect(lambda: self.打开高级设置())
        for 按钮 in (self.主按钮, self.停止按钮, self.战报按钮, self.方案按钮, self.工具按钮, self.设置按钮):
            按钮.setCursor(Qt.PointingHandCursor)
            布局.addWidget(按钮, 0, Qt.AlignVCenter)
        return 顶栏

    def _构建数据条(self) -> QWidget:
        条 = QWidget()
        条.setObjectName("数据条")
        布局 = QHBoxLayout(条)
        布局.setContentsMargins(2, 8, 14, 8)
        布局.setSpacing(0)
        self.数据项 = {
            "场次": _数据项("今日场次"),
            "胜率": _数据项("胜率"),
            "金币": _数据项("金币", "数据值金"),
            "圣水": _数据项("圣水", "数据值水"),
            "黑油": _数据项("黑油"),
        }
        self.数据项["金币"].setToolTip("今日战前→战后资源净变化累计（已扣除训练消耗、含战后收集；读数可疑的场次不计入）")
        for 名, 项 in self.数据项.items():
            if 名 != "场次":
                分隔 = QFrame()
                分隔.setObjectName("竖分隔")
                布局.addWidget(分隔)
            布局.addWidget(项, 1)
        分隔 = QFrame()
        分隔.setObjectName("竖分隔")
        布局.addWidget(分隔)
        竞赛 = QWidget()
        竞赛布局 = QVBoxLayout(竞赛)
        竞赛布局.setContentsMargins(12, 0, 0, 0)
        竞赛布局.setSpacing(4)
        self.竞赛文字 = 标签("部落竞赛", "数据名")
        self.竞赛进度 = QProgressBar()
        self.竞赛进度.setObjectName("竞赛进度")
        self.竞赛进度.setTextVisible(False)
        self.竞赛进度.setFixedHeight(6)
        self.竞赛进度.setRange(0, 1)
        self.竞赛进度.setValue(0)
        self.竞赛任务文字 = 标签("", "数据名")
        self.竞赛任务文字.setVisible(False)
        竞赛布局.addWidget(self.竞赛文字)
        竞赛布局.addWidget(self.竞赛进度)
        竞赛布局.addWidget(self.竞赛任务文字)
        布局.addWidget(竞赛, 2)
        return 条

    def _构建今日条(self) -> QWidget:
        """今天有什么活动、还剩多久（像 MAA 首页的今日提示）。"""
        外 = QWidget()
        布局 = QHBoxLayout(外)
        布局.setContentsMargins(16, 7, 16, 0)
        布局.setSpacing(8)
        self.排位暂停按钮 = QPushButton("排位已暂停")
        self.排位暂停按钮.hide()
        self.排位暂停按钮.clicked.connect(self._解除排位暂停)
        布局.addWidget(self.排位暂停按钮)
        self.今日文字 = 省略标签("")
        self.今日文字.setObjectName("数据名")
        布局.addWidget(self.今日文字, 1)
        全部 = QPushButton("全部活动")
        全部.setObjectName("链接")
        全部.setCursor(Qt.PointingHandCursor)
        全部.clicked.connect(lambda: self.打开小工具("今日活动"))
        布局.addWidget(全部)
        self._今日下次计算 = 0.0
        return 外

    def 今日活动(self):
        """（进行中，快开始）；主界面一行和“今日活动”页共用。"""
        from 任务流程.日常 import 日常公共
        from 任务流程.活动.活动日历 import 加载活动日历
        from 模块 import 今日活动

        库 = self.控制器.数据库
        return 今日活动.汇总(
            日历=加载活动日历(), 游戏=日常公共.读取任务记录(库, 今日活动.记录键),
            排位=日常公共.读取任务记录(库, "ranked_state"),
        )

    def _刷新今日条(self):
        if time.monotonic() < self._今日下次计算:
            return
        self._今日下次计算 = time.monotonic() + 30
        from 模块 import 今日活动

        self.今日文字.设置文本("📅 " + 今日活动.一句话(*self.今日活动()))
        from 任务流程.主世界打鱼 import 排位状态
        from 任务流程.日常 import 日常公共
        记录 = 日常公共.读取任务记录(self.控制器.数据库, 排位状态.任务键)
        原因 = 排位状态.熔断信息(记录)
        self.排位暂停按钮.setVisible(bool(原因))
        self.排位暂停按钮.setToolTip(原因 + "。停止任务后点击解除，保留当日场次和历史。")
        if 原因 and getattr(self, "_排位暂停原因", "") != 原因:
            self._记录操作(原因)
        self._排位暂停原因 = 原因

    def _解除排位暂停(self):
        from 任务流程.主世界打鱼 import 排位状态
        if self.控制器.状态 != 状态已停止:
            提示信息(self, "排位暂停", "请先停止正在运行的任务。")
            return
        if not 确认(self, "确认解除排位暂停", self._排位暂停原因 + "。解除后仍受每日上限与军队检查限制，是否继续？"):
            return
        if self.控制器.状态 != 状态已停止:
            return
        try:
            if 排位状态.人工解除熔断(self.控制器.数据库):
                self._记录操作("已人工解除排位暂停，历史和今日场次已保留")
            self._今日下次计算 = 0
            self._刷新今日条()
        except Exception as 错误:
            记录当前异常()
            提示错误(self, "解除失败", str(错误))

    def _构建更新提示条(self) -> QWidget:
        """MAA 风格主窗口顶部更新提示条：发现新版本即展示一键自动更新，无需翻设置或开网页。"""
        外 = QWidget()
        外布局 = QHBoxLayout(外)
        外布局.setContentsMargins(14, 8, 14, 0)
        self.更新条 = QFrame()
        self.更新条.setObjectName("提醒条")
        布局 = QHBoxLayout(self.更新条)
        布局.setContentsMargins(10, 4, 6, 4)
        布局.setSpacing(8)
        self.更新提示文字 = 省略标签("")
        self.更新提示文字.setObjectName("提醒文字")
        布局.addWidget(self.更新提示文字, 1)
        self.一键更新按钮 = QPushButton("一键自动更新")
        self.一键更新按钮.setObjectName("主按钮")
        self.一键更新按钮.setCursor(Qt.PointingHandCursor)
        self.一键更新按钮.clicked.connect(self._一键自动更新)
        详情 = QPushButton("更新详情")
        详情.setObjectName("链接")
        详情.setCursor(Qt.PointingHandCursor)
        详情.clicked.connect(self._弹出更新对话框)
        关闭 = QPushButton("稍后")
        关闭.setObjectName("链接")
        关闭.setCursor(Qt.PointingHandCursor)
        关闭.clicked.connect(lambda: self._更新提示外框.setVisible(False))
        布局.addWidget(self.一键更新按钮)
        布局.addWidget(详情)
        布局.addWidget(关闭)
        外布局.addWidget(self.更新条)
        self._更新提示外框 = 外
        外.setVisible(False)
        return 外

    def _构建提醒条(self) -> QWidget:
        外 = QWidget()
        外布局 = QHBoxLayout(外)
        外布局.setContentsMargins(14, 8, 14, 0)
        self.提醒条 = QFrame()
        self.提醒条.setObjectName("提醒条")
        布局 = QHBoxLayout(self.提醒条)
        布局.setContentsMargins(10, 4, 6, 4)
        布局.setSpacing(8)
        self.提醒文字 = 省略标签("")
        self.提醒文字.setObjectName("提醒文字")
        布局.addWidget(self.提醒文字, 1)
        查看 = QPushButton("查看")
        查看.setObjectName("链接")
        查看.clicked.connect(self._查看提醒)
        关闭 = QPushButton("知道了")
        关闭.setObjectName("链接")
        关闭.clicked.connect(self._关闭提醒)
        布局.addWidget(查看)
        布局.addWidget(关闭)
        外布局.addWidget(self.提醒条)
        self._提醒外框 = 外
        外.setVisible(False)
        return 外

    # ================================================================ 启动后
    def 载入(self):
        """控制器准备完成后调用：读取设置，刷新状态。"""
        try:
            self.控制器.准备()
        except Exception as 异常:
            记录当前异常()
            if self._离线自检:
                raise
            提示错误(self, "配置加载错误", str(异常))
        self.运行页.载入()
        self._同步历史()
        self._每秒刷新()
        if self._离线自检:
            return
        QTimer.singleShot(1500, self, lambda: self._检查更新(手动=False))
        QTimer.singleShot(4000, self._清理过期更新缓存)

    def _清理过期更新缓存(self):
        try:
            from 应用.应用内更新 import 清理过期更新缓存

            清理过期更新缓存(self.版本号)
        except Exception:
            pass

    def 打开页面(self, 名称: str):
        """兼容旧调用：只有一个主页面；其余名称打开高级设置。"""
        if 名称 in ("一键运行", "", None):
            self.运行页.页面显示()
            return
        self.打开高级设置("connection" if 名称 == "模拟器连接" else 名称)

    def _定位账号托管任务(self):
        """点击顶栏托管徽章直接选中主界面任务列表中的「账号托管」项。"""
        计划控件 = getattr(getattr(self, "运行页", None), "计划", None)
        if 计划控件 is not None and 计划控件.选择任务("hosting"):
            return
        self.打开高级设置("adv_hosting")

    def 打开高级设置(self, 页键: str | None = None):
        from 界面.高级设置 import 高级设置窗口

        if self._高级设置 is None:
            self._高级设置 = 高级设置窗口(
                self.上下文, self.运行页.计划, self.版本号,
                self._切换主题, lambda: self._检查更新(手动=True), self,
                托盘开关=(lambda: self.最小化到托盘, self.设置最小化到托盘),
            )
            self._高级设置.finished.connect(self._高级设置关闭)
        if self._高级设置.isVisible():
            if not self._高级设置.保存全部():
                return
        self._高级设置.载入()
        if 页键:
            self._高级设置.打开页(页键)
        self._高级设置.show()
        self._高级设置.raise_()
        self._高级设置.activateWindow()

    def 打开小工具(self, 页名: str | None = None):
        from 界面.小工具 import 小工具窗口

        if self._工具窗 is None:
            self._工具窗 = 小工具窗口(self, self._最近资源, self.控制器, self.今日活动)
        if isinstance(页名, str):      # 按钮的 clicked 会传 bool
            self._工具窗.切到(页名)
        self._工具窗.show()
        self._工具窗.raise_()
        self._工具窗.activateWindow()

    def _最近资源(self) -> dict:
        """程序最近一次读到的主世界与夜世界资源（严格分世界返回，绝不混用）。"""
        try:
            数据 = self.控制器.数据库.获取最新完整状态().状态数据 or {}
            主 = dict(数据.get("家乡资源") or {})
            夜 = dict(数据.get("夜世界资源") or {})
            档案 = dict(数据.get("储罐容量档案") or {}) if isinstance(数据.get("储罐容量档案"), dict) else {}
            if 数据.get("装备矿石"):
                主["装备矿石"] = 数据["装备矿石"]
            if 夜:
                主["夜世界资源"] = 夜
            if 档案:
                主["储罐容量档案"] = 档案
            return 主
        except Exception:
            记录当前异常()
            return {}

    def 打开战报(self):
        from 界面.方案A部件 import 战报窗口

        if self._战报窗 is None:
            self._战报窗 = 战报窗口(self.控制器.数据库, self._配色, self)
        self._战报窗._配色 = self._配色
        self._战报窗.刷新()
        self._战报窗.show()
        self._战报窗.raise_()
        self._战报窗.activateWindow()
        return self._战报窗

    def 打开方案(self):
        from 界面.方案A部件 import 预设窗口

        if not self._保存未提交设置():
            return
        if self._方案窗 is None:
            self._方案窗 = 预设窗口(
                self.控制器.数据库,
                self._保存未提交设置, self._方案已应用, self,
            )
        else:
            self._方案窗.开始会话()
        self._方案窗.show()
        self._方案窗.raise_()
        self._方案窗.activateWindow()
        return self._方案窗

    def _方案已应用(self, 说明: str):
        self._记录操作(说明)
        self.控制器.设置已变更()
        self.运行页.计划.载入()
        if self._高级设置 is not None and self._高级设置.isVisible():
            self._高级设置.载入()

    def _高级设置关闭(self, _结果=None):
        self.控制器.设置已变更()
        if not self.运行页.计划.有未保存修改:
            self.运行页.计划.载入()

    # ================================================================ 运行控制
    def _刷新运行控制(self):
        状态 = self.控制器.状态
        self.状态.设置(状态)
        self.主按钮.setText({状态运行中: "暂停", 状态暂停中: "继续"}.get(状态, "开始"))
        self.主按钮.setToolTip("F2：暂停（游戏倒计时不会暂停）" if 状态 == 状态运行中 else "F1：开始或继续")
        复核 = self.控制器.待重启提示() if 状态 == 状态已停止 else ""
        self.停止按钮.setText("取消重启" if 复核 else "停止")
        self.停止按钮.setToolTip(复核 or "停止任务")
        self.停止按钮.setEnabled(bool(复核) or 状态 in (状态运行中, 状态暂停中))
        self.指示灯.设置状态({状态运行中: "运行中", 状态暂停中: "暂停中"}.get(状态, "待机"))
        self.光条.设置状态(状态)
        self._刷新图标(状态)

    def _刷新图标(self, 状态: str, 强制: bool = False):
        键 = (状态, self._配色.名称)
        if 键 == self._图标状态 and not 强制:
            return
        self._图标状态 = 键
        from PySide6.QtCore import QSize
        from 界面.高级主题 import 创建矢量图标

        普通 = self._配色.次要文字
        self.主按钮.setIcon(创建矢量图标("暂停" if 状态 == 状态运行中 else "运行", "#111318", 16))
        self.停止按钮.setIcon(创建矢量图标("停止", self._配色.错误, 16))
        self.战报按钮.setIcon(创建矢量图标("战报", 普通, 16))
        self.方案按钮.setIcon(创建矢量图标("刷新", 普通, 16))
        self.设置按钮.setIcon(创建矢量图标("设置", 普通, 16))
        for 按钮 in (self.主按钮, self.停止按钮, self.战报按钮, self.方案按钮, self.工具按钮, self.设置按钮):
            按钮.setIconSize(QSize(16, 16))

    def _保存未提交设置(self):
        计划 = self.运行页.计划
        if 计划.有未保存修改 and not 计划.保存():
            return False
        return self._高级设置 is None or self._高级设置.保存全部()

    def _主按钮点击(self):
        try:
            状态 = self.控制器.状态
            if 状态 == 状态运行中:
                if self.控制器.仅暂停():
                    self._记录操作("暂停")
            elif 状态 == 状态暂停中:
                if not self._保存未提交设置():
                    return
                self.控制器.继续()
                self._记录操作("继续")
            else:
                if not self._保存未提交设置():
                    return
                self.控制器.启动()
                self._记录操作("开始")
        except Exception as 异常:
            记录当前异常()
            提示错误(self, "无法开始", str(异常))
        self._刷新运行控制()

    def _暂停(self):
        if self.控制器.仅暂停():
            self._记录操作("暂停")
        self._刷新运行控制()

    def _停止(self):
        self.控制器.停止("界面停止按钮")
        self._记录操作("停止")
        self._刷新运行控制()

    def _处理热键(self, 按键: str):
        try:
            if 按键 == "F1":
                if not self._保存未提交设置():
                    return
                if self.控制器.开始或继续():
                    self._记录操作("F1：开始／继续")
            elif 按键 == "F2" and self.控制器.仅暂停():
                self._记录操作("F2：暂停，等待继续")
        except Exception as 异常:
            self._记录操作(f"{按键} 操作失败：{异常}")
        self._刷新运行控制()

    def _启用窗口内热键(self, 按键: str):
        快捷键 = QShortcut(QKeySequence(按键), self)
        快捷键.setContext(Qt.ApplicationShortcut)
        快捷键.activated.connect(lambda 名称=按键: self._处理热键(名称))

    # ================================================================ 状态与数据
    def _刷新状态栏(self):
        快照 = self.控制器.快照()
        # 芯片里只放序列号，完整说明在提示里：800 宽时要给左边的运行提示留位置。
        self.设备按钮.setText(f"{快照.设备序列号} ✓" if 快照.设备已确认 and 快照.设备序列号
                           else (f"{快照.设备序列号}（未确认）" if 快照.设备序列号 else "模拟器未连接"))
        self._刷新托管徽章(快照.状态)
        if 快照.状态 == 状态已停止:
            原因 = self.控制器.待重启提示() or 快照.停止原因
            # 窄窗口（800 宽）只剩约 150px，提示要短到放得下。
            文本 = ("F1 开始" if 原因 in ("", "未启动")
                  else f"已停止：{原因}")
        elif 快照.状态 == 状态暂停中:
            文本 = "已暂停，按 F1 或“继续”恢复；游戏倒计时不会暂停"
        else:
            阶段 = self.聚合器.当前阶段()
            文本 = 运行状态文本(
                self.聚合器.当前任务名称(),
                展示文本(阶段) if 阶段 else None,
            )
            if 快照.已运行秒 is not None:
                文本 += f" · 已运行 {时长文本(快照.已运行秒)}"
        self.当前动作.设置文本(文本)

    def _刷新托管徽章(self, 运行状态: str):
        设置 = getattr(self.运行页.计划, "设置", None)
        if 设置 is None:
            try:
                设置 = self.控制器.数据库.获取设置()
            except Exception:
                记录当前异常()
                设置 = None
        模式 = getattr(设置, "账号模式", "大号") if 设置 is not None else "大号"
        from 数据库.任务数据库 import 任务计划是否启用

        托管开 = (模式 == "新手号") or (设置 is not None and 任务计划是否启用(设置, "account_hosting"))
        运行中 = 运行状态 == 状态运行中
        键 = (托管开, 运行中)
        if 键 == self._上次托管徽章状态:
            return
        self._上次托管徽章状态 = 键
        if 托管开 and 运行中:
            self.托管按钮.setText("24h托管中 ✓")
            self.托管按钮.setStyleSheet(
                "QPushButton { background:#1f7a4c; color:#ffffff; border:none; border-radius:10px; padding:4px 10px; font-weight:600; }"
                "QPushButton:hover { background:#258f5a; }"
            )
            self.托管按钮.setToolTip("当前正在【24小时账号托管中】（自动派工/研究/日常/配兵）。点击打开「账号托管」设置或切换模式")
        elif 托管开:
            self.托管按钮.setText("托管已开(未启动)")
            self.托管按钮.setStyleSheet(
                "QPushButton { background:#0f766e; color:#ffffff; border:none; border-radius:10px; padding:4px 10px; font-weight:600; }"
                "QPushButton:hover { background:#115e59; }"
            )
            self.托管按钮.setToolTip("已开启【24小时账号托管模式】，点「开始」即进入托管运行。点击打开「账号托管」设置")
        else:
            self.托管按钮.setText("未托管(大号)")
            self.托管按钮.setStyleSheet(
                "QPushButton { background:#334155; color:#e2e8f0; border:none; border-radius:10px; padding:4px 10px; }"
                "QPushButton:hover { background:#475569; }"
            )
            self.托管按钮.setToolTip("当前未开启托管（大号安全模式：不派工人、不升王、不花宝石）。点击打开「账号托管」设置")

    def _刷新数据条(self):
        try:
            概况 = self.控制器.今日概况()
        except Exception:
            记录当前异常()
            return
        今日 = 概况.今日
        self.数据项["场次"].值.setText(str(今日.场次))
        self.数据项["胜率"].值.setText(f"{今日.胜率}%" if 今日.胜率 is not None else "—")
        self.数据项["胜率"].setToolTip(
            f"胜 {今日.胜} · 负 {今日.负}" + (f" · 平均 {今日.平均星数}★" if 今日.平均星数 is not None else "")
        )
        for 资源 in ("金币", "圣水", "黑油"):
            值 = getattr(今日, 资源)
            self.数据项[资源].值.setText(格式化数量(值) if 今日.收益场次 else "—")
            if 资源 != "金币":
                self.数据项[资源].setToolTip("" if 今日.收益场次 else "今天还没有收益记录")
        积分 = 概况.竞赛积分
        积分时间 = float(概况.竞赛.get("个人积分时间", 0) or 0)
        if 积分 and time.time() - 积分时间 < 竞赛积分有效秒 and 积分[1] > 0:
            self.竞赛文字.setText(f"部落竞赛 · {积分[0]} / {积分[1]}")
            self.竞赛进度.setRange(0, 积分[1])
            self.竞赛进度.setValue(min(积分[0], 积分[1]))
        else:
            self.竞赛文字.setText("部落竞赛 · 暂无积分")
            self.竞赛进度.setRange(0, 1)
            self.竞赛进度.setValue(0)
        提示 = []
        已接 = 竞赛已接任务文本(概况.竞赛)
        self.竞赛任务文字.setText(已接)
        self.竞赛任务文字.setVisible(bool(已接))
        if 已接:
            提示.append(已接)
        下次 = float(概况.竞赛.get("下次检查时间", 0) or 0)
        if 下次 > time.time():
            提示.append("下次检查 " + time.strftime("%H:%M", time.localtime(下次)))
        if 概况.竞赛.get("结果"):
            提示.append(f"上次结果：{概况.竞赛['结果']}")
        self.竞赛文字.setToolTip("\n".join(提示))
        self.竞赛进度.setToolTip("\n".join(提示))

    def _刷新提醒(self):
        项 = self.聚合器.最近异常(max(self._提醒已读至, time.time() - 提醒有效秒))
        self._当前提醒 = 项
        if 项 is None:
            # 没有异常时，提醒大号有没有工人、实验室、帮手空着。
            文字 = self._空闲提醒文字()
            self._提醒外框.setVisible(bool(文字))
            if 文字:
                self.提醒文字.设置文本("💡 " + 文字)
            return
        文本 = f"⚠ {time.strftime('%H:%M', time.localtime(项.时间戳))}  {展示文本(项.内容)}"
        self.提醒文字.设置文本(文本)
        self._提醒外框.setVisible(True)

    def _刷新运行任务(self):
        键 = None
        if self.控制器.状态 in (状态运行中, 状态暂停中):
            键 = self.聚合器.当前任务键()
        self.运行页.计划.标记运行任务(键)

    def 今日摘要(self) -> str:
        try:
            今日 = self.控制器.今日概况().今日
        except Exception:
            记录当前异常()
            return ""
        if not 今日.场次:
            return "今日暂无战绩"
        文本 = f"今日 {今日.场次} 场"
        if 今日.胜率 is not None:
            文本 += f" · 胜率 {今日.胜率}%"
        if 今日.收益场次:
            文本 += f" · 金币 {格式化数量(今日.金币)}"
        return 文本

    # ================================================================ 托盘
    @property
    def 最小化到托盘(self) -> bool:
        值 = self._设置.value(托盘设置键, False)
        return 值 in (True, "true", "True", "1", 1)

    def 设置最小化到托盘(self, 启用: bool):
        self._设置.setValue(托盘设置键, bool(启用))
        self._设置.sync()
        self._同步托盘()
        self._记录操作("关闭窗口时最小化到系统托盘：" + ("开" if 启用 else "关（关窗即退出）"))

    @property
    def 托盘生效(self) -> bool:
        return self.托盘 is not None and self.托盘.是否可用

    def _同步托盘(self):
        if self.最小化到托盘:
            if self.托盘 is None:
                from 界面.系统托盘 import 系统托盘控制器

                self.托盘 = 系统托盘控制器(
                    self, 应用图标(), 显示隐藏回调=self._托盘显隐,
                    开始暂停回调=self._主按钮点击, 退出回调=self.退出程序, 名称=self.窗口标题,
                )
                self.托盘.显示()
            # 主窗藏进托盘后关掉战报等小窗不能让程序退出。
            QApplication.instance().setQuitOnLastWindowClosed(not self.托盘生效)
        else:
            if self.托盘 is not None:
                self.托盘.关闭()
                self.托盘 = None
            QApplication.instance().setQuitOnLastWindowClosed(True)

    def _刷新托盘(self):
        if self.托盘生效:
            self.托盘.更新运行状态(self.控制器.状态, self.今日摘要())

    def _空闲提醒文字(self) -> str:
        """每 30 秒重算一次；点过“知道了”就不再显示同一句。"""
        if time.monotonic() >= self._空闲下次计算:
            from 模块 import 账号档案

            self._空闲下次计算 = time.monotonic() + 30
            try:
                self._空闲文字 = 账号档案.提醒文字(账号档案.读取最新())
            except Exception:
                记录当前异常()
                self._空闲文字 = ""
        return "" if self._空闲文字 == self._空闲已读 else self._空闲文字

    def _查看提醒(self):
        if self._当前提醒 is None:
            self.打开小工具("玩家数据")
            return
        self.运行页.切换模式("异常")

    def _关闭提醒(self):
        if self._当前提醒 is not None:
            self._提醒已读至 = self._当前提醒.时间戳
        else:
            self._空闲已读 = self._空闲文字
        self._刷新提醒()

    # ================================================================ 定时
    def _每秒刷新(self):
        from 模块 import 性能计数器 as _性能

        with _性能.计时("界面刷新"):
            self._每秒刷新内容()

    def _每秒刷新内容(self):
        try:
            self._刷新运行控制()
            self._刷新状态栏()
            self._刷新数据条()
            self._刷新今日条()
            self._刷新提醒()
            self._刷新运行任务()
            self._刷新托盘()
            self._停止后清空日志()
            self.运行页.定时刷新()
            if self._悬浮窗 is not None:
                self._悬浮窗.刷新()
        except Exception as 异常:  # 刷新异常不能让定时器停摆
            print(f"界面刷新异常：{异常}")

    def _停止后清空日志(self):
        """脚本停止（按钮/计划结束/异常）后在后台导出备份并清空日志，界面不卡。"""
        if not self.控制器.检测到停止():
            return

        def 完成(结果):
            if not 停止清理后应清空界面(结果):
                # 失败/跳过/线程未退出：数据库日志没清，界面日志也不清。
                if 结果 is not None and 结果.状态 == "失败":
                    self._记录操作(f"停止后导出日志失败，日志保留未清空：{结果.原因}")
                return
            self.聚合器.清空会话(结果.截止)
            self.运行页.刷新日志(强制=True)
            if 结果.条数:
                self._记录操作(f"脚本已停止：{结果.条数} 条日志已导出到 上次日志.bak.jsonl 并清空")

        后台执行(self.控制器.停止后清空日志, 完成, lambda 信息: print(f"停止后清空日志失败：{信息}"))

    def _消费日志(self):
        self.聚合器.消费实时队列()

    def _同步历史(self):
        self.聚合器.同步历史()

    def _记录操作(self, 内容: str):
        self.聚合器.记录操作(内容)

    # ================================================================ 悬浮窗
    def 切换悬浮窗(self):
        if self._悬浮窗 is not None:
            self._悬浮窗.close()
            return
        from 界面.悬浮日志 import 悬浮日志窗

        self._悬浮窗 = 悬浮日志窗(self.上下文, self._隐藏到悬浮窗, self._悬浮窗已关闭)
        self._同步历史()
        self._悬浮窗.刷新()
        self._悬浮窗.show()

    def _隐藏到悬浮窗(self):
        self.hide()

    def _悬浮窗已关闭(self):
        self._悬浮窗 = None
        if not self.isVisible():
            self.showNormal()
            self.activateWindow()

    # ================================================================ 主题
    def _切换主题(self):
        self._应用主题(下一个配色(self._配色))

    def _应用主题(self, 色):
        self._配色 = 色
        self.上下文.配色 = 色
        self._设置.setValue("主题v2", 色.名称)
        QApplication.instance().setStyleSheet(生成样式表(色))
        self.状态.应用配色(色)
        self.运行页.应用配色(色)
        from PySide6.QtGui import QColor

        self.光条.设置配色(色.强调, QColor(255, 255, 255, 14) if 是暗色(色) else QColor(0, 0, 0, 14))
        self._刷新图标(self.控制器.状态, 强制=True)

    # ================================================================ 更新
    def _检查更新(self, 手动: bool):
        from 工具包.更新检查器 import 获取最新发布, 有可用更新

        按钮 = getattr(self._高级设置, "更新按钮", None)
        if 按钮 is not None:
            按钮.setEnabled(False)
            按钮.setText("检查中…")

        def 完成(发布):
            if 按钮 is not None:
                按钮.setEnabled(True)
                按钮.setText("检查更新")
            self._最新发布 = 发布 if 有可用更新(self.版本号, 发布) else None
            if self._最新发布 is not None:
                self.设置按钮.setText(f"高级设置 · 新版本 {self._最新发布.版本}")
                self.设置按钮.setToolTip("发现新版本，可直接点击主界面上方“一键自动更新”自动完成升级")
                提示框 = getattr(self, "_更新提示外框", None)
                提示文 = getattr(self, "更新提示文字", None)
                if 提示文 is not None:
                    大小说明 = (
                        f"（约 {self._最新发布.包大小字节 / (1024 * 1024):.1f} MB）"
                        if self._最新发布.包大小字节 > 0
                        else ""
                    )
                    提示文.设置文本(
                        f"发现新版本 {self._最新发布.版本}{大小说明}（当前 {self.版本号}）· 应用内自动下载校验并重启替换"
                    )
                if 提示框 is not None:
                    提示框.setVisible(True)
                if 手动:
                    self._弹出更新对话框()
            else:
                提示框 = getattr(self, "_更新提示外框", None)
                if 提示框 is not None:
                    提示框.setVisible(False)
                if 手动:
                    提示信息(self, "检查更新", "当前已是最新版本。" if 发布 is not None else "暂时无法连接发布页，请稍后再试。")

        后台执行(lambda: 获取最新发布(timeout=6), 完成, lambda _信息: 完成(None))

    def _一键自动更新(self):
        """MAA 风格一键应用内自动更新入口：优先完整包直更，Windows 无包时直接拉起脚本，绝不逼用户开网页。"""
        发布 = getattr(self, "_最新发布", None)
        if 发布 is None:
            self._检查更新(手动=True)
            return
        from 应用.应用内更新 import 可应用内自更新, 可Windows脚本自更新

        可自更新, _ = 可应用内自更新(发布)
        if 可自更新:
            self._开始应用内下载更新(发布)
            return
        可脚本更新, _ = 可Windows脚本自更新(发布)
        if 可脚本更新:
            self._开始Windows脚本自更新(发布)
            return
        self._弹出更新对话框()

    def _开始Windows脚本自更新(self, 发布):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication, QProgressDialog
        from 应用.应用内更新 import 启动Windows脚本自更新

        if not 确认(
            self,
            "自动更新",
            f"新版本 {发布.版本} 的 Windows 预编译包尚未上传，将弹出更新进度窗口自动完成下载/更新并重启（无需打开浏览器，设置与数据完整保留）。\n\n是否立即开始？",
        ):
            return
        try:
            if getattr(self.控制器, "状态", "") in ("运行中", "暂停中"):
                self.控制器.停止()
        except Exception:
            记录当前异常()

        进度框 = QProgressDialog("正在准备 Windows 自动更新窗口…", "", 0, 0, self)
        进度框.setWindowTitle(f"更新至 {发布.版本}")
        进度框.setWindowModality(Qt.WindowModal)
        进度框.setCancelButton(None)
        进度框.setMinimumDuration(0)
        进度框.show()

        def 准备完成(_脚本路径):
            进度框.close()
            app = QApplication.instance()
            if app is not None:
                app.quit()

        def 准备失败(错误信息: str):
            进度框.close()
            提示错误(self, "启动更新失败", f"无法启动 Windows 自动更新窗口：{错误信息}\n\n可前往发布页手动下载。")

        后台执行(lambda: 启动Windows脚本自更新(发布), 准备完成, 准备失败)

    def _弹出更新对话框(self):
        发布 = self._最新发布
        if 发布 is None:
            return
        from PySide6.QtWidgets import QMessageBox
        from 应用.应用内更新 import 可应用内自更新, 可Windows脚本自更新

        可自更新, 原因 = 可应用内自更新(发布)
        可脚本更新, 脚本原因 = (False, "") if 可自更新 else 可Windows脚本自更新(发布)
        说明文本 = (发布.说明 or "").strip()
        if len(说明文本) > 500:
            说明文本 = 说明文本[:500] + "…"
        正文 = f"发现新版本：{发布.版本}（当前：{self.版本号}）"
        if 发布.包大小字节 > 0:
            正文 += f"\n完整包大小：约 {发布.包大小字节 / (1024 * 1024):.1f} MB"
        if 说明文本:
            正文 += f"\n\n更新内容：\n{说明文本}"
        if not 可自更新 and 可脚本更新 and 脚本原因:
            正文 += f"\n\n提示：{脚本原因}"
        elif not 可自更新 and 原因:
            正文 += f"\n\n提示：{原因}"

        框 = QMessageBox(self)
        框.setWindowTitle("发现新版本")
        框.setText(正文)
        下载按钮 = 框.addButton("立即自动更新（不跳转网页）", QMessageBox.AcceptRole) if 可自更新 else None
        脚本按钮 = 框.addButton("一键自动更新（无需打开网页）", QMessageBox.AcceptRole) if 可脚本更新 else None
        网页按钮 = 框.addButton("打开发布页", QMessageBox.ActionRole)
        框.addButton("暂不更新", QMessageBox.RejectRole)
        框.exec()
        点击按钮 = 框.clickedButton()
        if 下载按钮 is not None and 点击按钮 == 下载按钮:
            self._开始应用内下载更新(发布)
        elif 脚本按钮 is not None and 点击按钮 == 脚本按钮:
            self._开始Windows脚本自更新(发布)
        elif 点击按钮 == 网页按钮:
            self._打开更新页()

    def _开始应用内下载更新(self, 发布):
        import threading
        from PySide6.QtCore import Qt, QTimer
        from PySide6.QtWidgets import QApplication, QProgressDialog
        from 应用.应用内更新 import 下载并准备更新, 启动后台替换并重启

        取消事件 = threading.Event()
        进度锁 = threading.Lock()
        最新进度 = {"已下": 0, "总计": 0, "文本": "正在连接下载服务器…"}

        进度框 = QProgressDialog("正在准备下载更新包…", "取消", 0, 100, self)
        进度框.setWindowTitle(f"更新至 {发布.版本}")
        进度框.setWindowModality(Qt.WindowModal)
        进度框.setMinimumDuration(0)
        进度框.setAutoClose(False)
        进度框.setAutoReset(False)
        进度框.canceled.connect(取消事件.set)
        进度框.show()

        def 记录进度(已下: int, 总计: int, 文本: str):
            with 进度锁:
                最新进度["已下"] = 已下
                最新进度["总计"] = 总计
                最新进度["文本"] = 文本

        def 刷新进度框():
            with 进度锁:
                已下 = 最新进度["已下"]
                总计 = 最新进度["总计"]
                文本 = 最新进度["文本"]
            if 总计 > 1024:
                百分比 = max(0, min(99, int(已下 * 100 / 总计)))
                进度框.setRange(0, 100)
                进度框.setValue(百分比)
                进度框.setLabelText(
                    f"{文本}\n{已下 / (1024 * 1024):.1f} MB / {总计 / (1024 * 1024):.1f} MB（{百分比}%）"
                )
            else:
                进度框.setRange(0, 0)
                进度框.setLabelText(文本)

        定时器 = QTimer(self)
        定时器.setInterval(200)
        定时器.timeout.connect(刷新进度框)
        定时器.start()

        def 结束清理():
            定时器.stop()
            进度框.close()

        def 下载完成(载荷路径):
            结束清理()
            if not 确认(
                self,
                "准备就绪",
                f"新版本 {发布.版本} 已下载并完成 SHA-256 与版本校验。\n"
                "现在立即重启并自动替换程序（您的设置、数据库和日志会完整保留）？",
            ):
                return
            try:
                if getattr(self.控制器, "状态", "") in ("运行中", "暂停中"):
                    self.控制器.停止()
            except Exception:
                记录当前异常()
            try:
                启动后台替换并重启(载荷路径)
            except Exception as 异常:
                记录当前异常()
                提示错误(self, "启动更新失败", f"无法启动后台更新助手：{异常}\n\n可前往发布页手动下载。")
                return
            app = QApplication.instance()
            if app is not None:
                app.quit()

        def 下载失败(错误信息: str):
            结束清理()
            if 取消事件.is_set():
                提示信息(self, "已取消下载", "已保留已下载片段，下次更新将自动断点续传。")
            else:
                提示错误(self, "更新失败", f"{错误信息}\n\n您也可以点击“打开发布页”手动下载。")

        后台执行(
            lambda: 下载并准备更新(发布, 进度回调=记录进度, 取消事件=取消事件),
            下载完成,
            下载失败,
        )

    def _打开更新页(self):
        if self._最新发布 is not None:
            webbrowser.open(self._最新发布.页面地址, new=2)

    # ================================================================ 窗口
    def _恢复窗口尺寸(self):
        几何 = self._设置.value("窗口几何")
        if 几何 is None or not self.restoreGeometry(几何):
            屏幕 = QApplication.primaryScreen().availableGeometry()
            宽 = min(1040, max(800, 屏幕.width() - 100))
            高 = min(680, max(540, 屏幕.height() - 120))
            self.resize(宽, 高)
            self.move(屏幕.center().x() - 宽 // 2, 屏幕.center().y() - 高 // 2)

    def _托盘显隐(self):
        if self.isVisible() and not self.isMinimized():
            self._隐藏到托盘()
        else:
            self.唤醒()

    def _隐藏到托盘(self):
        self._设置.setValue("窗口几何", self.saveGeometry())
        if self._保存未提交设置():
            self.hide()

    def 退出程序(self):
        """托盘“退出程序”：走正常关闭流程（运行中会确认）。"""
        self._真退出 = True
        if not self.isVisible():
            self.唤醒()
        if not self.close():
            self._真退出 = False

    def 唤醒(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self._同步后台节流状态()

    def _同步后台节流状态(self):
        """窗口隐藏或最小化时暂停无限动画并放慢定时器，降低后台功耗。"""
        后台 = (not self.isVisible()) or self.isMinimized()
        if hasattr(self, "_刷新计时"):
            self._刷新计时.setInterval(3000 if 后台 else 1000)
        if hasattr(self, "_日志计时"):
            self._日志计时.setInterval(2000 if 后台 else 500)
        if hasattr(self, "_历史计时"):
            self._历史计时.setInterval(6000 if 后台 else 3000)
        for 部件 in (getattr(self, "光条", None), getattr(self, "指示灯", None)):
            同步 = getattr(部件, "同步动画可见状态", None)
            if callable(同步):
                同步(强制不可见=后台)

    def hideEvent(self, 事件):
        super().hideEvent(事件)
        self._同步后台节流状态()

    def showEvent(self, 事件):
        super().showEvent(事件)
        self._同步后台节流状态()

    def changeEvent(self, 事件):
        super().changeEvent(事件)
        if 事件.type() == QEvent.WindowStateChange:
            self._同步后台节流状态()

    def closeEvent(self, 事件):
        if self._关闭中:
            事件.accept()
            return
        if self.托盘生效 and not getattr(self, "_真退出", False):
            # 关窗即常驻托盘；真正退出走托盘菜单“退出程序”。
            事件.ignore()
            self._隐藏到托盘()
            return
        if self.控制器.状态 in (状态运行中, 状态暂停中) and not 确认(
            self, "退出控制台", "任务仍在运行。退出会停止任务，确定退出？",
        ):
            事件.ignore()
            return
        if not self._保存未提交设置():
            if not 确认(self, "仍有未保存的修改", "放弃未保存的修改并退出？"):
                事件.ignore()
                return
            self.运行页.计划.保存计时.stop()
            if self._高级设置 is not None:
                self._高级设置.载入()
        self._关闭中 = True
        self._设置.setValue("窗口几何", self.saveGeometry())
        for 计时 in (self._刷新计时, self._日志计时, self._历史计时):
            计时.stop()
        self._热键.关闭()
        if self._悬浮窗 is not None:
            self._悬浮窗.close()
        if self._高级设置 is not None:
            self._高级设置.close()
        if self.托盘 is not None:
            self.托盘.关闭()
            self.托盘 = None
        for 窗 in (self._战报窗, self._方案窗, self._工具窗):
            if 窗 is not None:
                窗.close()
        self.控制器.关闭()
        事件.accept()
        退出应用()
