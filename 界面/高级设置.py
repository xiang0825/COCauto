"""高级设置窗口：模拟器连接、平时不用调的参数、异常留证、官方数据和常规选项。

参数写进主界面任务计划组件持有的同一个设置对象（``保存外部修改``），
所以两边同时打开也不会互相覆盖。每页修改 600ms 后自动保存。
"""
from __future__ import annotations

import sys

from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFrame, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
    QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from 应用 import 任务计划 as 计划
from 数据库.任务数据库 import 玩家设置
from 界面.参数表单 import 参数表单
from 界面.组件 import 后台执行, 提示信息, 提示错误, 标签, 横排, 确认

连接页键 = "connection"
# 主界面「更多参数」从哪个任务跳到哪一页。
任务对应高级页 = {
    "main": "adv_search",
    "night": "adv_search",
    "upgrade": "adv_general",
    "capital": "adv_general",
    "main_resource": "adv_search",
    "night_resource": "adv_search",
    "event": "adv_event",
}
共享刷墙字段 = ("满仓自动顺手刷墙", "夜世界满仓自动刷墙")
页顺序 = (连接页键, "adv_hosting", "adv_local_ai", "adv_daily", "adv_search", "adv_combat", "adv_event", "adv_evidence", "adv_official", "adv_general")


class _参数页(QWidget):
    def __init__(self, 键: str, 计划组件, 附加控件: list[QWidget] | None = None):
        super().__init__()
        self.键 = 键
        self._计划 = 计划组件
        self.页 = 计划.高级参数表[键]
        self._计时 = QTimer(self)
        self._计时.setSingleShot(True)
        self._计时.setInterval(600)
        self._计时.timeout.connect(self.保存)
        self._载入中 = False
        self._已载入刷墙值 = {}

        外层 = QVBoxLayout(self)
        外层.setContentsMargins(0, 0, 0, 0)
        内容 = QWidget()
        内容.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        布局 = QVBoxLayout(内容)
        布局.setContentsMargins(22, 16, 22, 16)
        布局.setSpacing(10)
        布局.addWidget(标签(self.页.标题, "卡片标题"))
        布局.addWidget(标签(self.页.说明, "弱", 换行=True))
        self.表单 = 参数表单(self._安排保存, 多选列数=3, 数值列数=2, 显示修改标记=True)
        布局.addWidget(self.表单)
        for 控件 in 附加控件 or []:
            布局.addWidget(控件)
        self.状态 = 标签("修改会自动保存", "弱", 换行=True)
        恢复 = QPushButton("恢复默认")
        恢复.setToolTip("把本页参数恢复为默认值")
        恢复.clicked.connect(self.恢复默认)
        布局.addLayout(横排(self.状态, None, 恢复))
        布局.addStretch(1)
        滚动 = QScrollArea()
        滚动.setWidgetResizable(True)
        滚动.setFrameShape(QFrame.NoFrame)
        滚动.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        滚动.setWidget(内容)
        外层.addWidget(滚动)

    def 载入(self):
        self._未保存 = False
        self._计时.stop()
        self._载入中 = True
        try:
            if self._计划.设置 is not None:
                self.表单.显示(self.页, self._计划.设置)
                self._已保存表单 = self.表单.表单值()
                self._已载入刷墙值 = {
                    名: self.表单.编辑器[名].isChecked()
                    for 名 in 共享刷墙字段 if 名 in self.表单.编辑器
                }
        finally:
            self._载入中 = False

    def 同步刷墙设置(self):
        """只更新本页尚未修改的共享开关，保留高级设置中的待保存输入。"""
        for 名, 原值 in self._已载入刷墙值.items():
            开关 = self.表单.编辑器[名]
            if 开关.isChecked() != 原值:
                continue
            新值 = bool(getattr(self._计划.设置, 名))
            with QSignalBlocker(开关):
                开关.setChecked(新值)
            self._已载入刷墙值[名] = 新值
            self._已保存表单[名] = 新值
        self.表单.刷新修改标记()

    def _安排保存(self):
        if self._载入中:
            return
        self.状态.setText("正在保存…")
        self._未保存 = True
        self._计时.start()

    @property
    def 有未保存修改(self) -> bool:
        return getattr(self, "_未保存", False) or self._计时.isActive()

    def 保存(self) -> bool:
        self._计时.stop()
        当前表单 = self.表单.表单值()
        # 主窗口和高级设置可同时打开。不要把未编辑的旧值覆盖回新模式。
        值 = {名: 值 for 名, 值 in 当前表单.items() if 值 != self._已保存表单.get(名)}
        切换 = "账号模式" in 值 and 值["账号模式"] != self._计划.设置.账号模式
        def 修改(设置):
            if 切换:
                计划.应用参数(设置, self.键, {"账号模式": 值["账号模式"]})
            计划.应用参数(设置, self.键, 值)

        错误 = self._计划.保存外部修改(修改)
        if 切换 and (not 错误 or 错误 == "已取消模式切换"):
            self.载入()
            self.window()._刷新托管页横幅()
        else:
            self._未保存 = bool(错误)
        if not 错误:
            self._已保存表单 = self.表单.表单值()
            self._已载入刷墙值 = {
                名: self.表单.编辑器[名].isChecked()
                for 名 in 共享刷墙字段 if 名 in self.表单.编辑器
            }
        self.状态.setText(f"未保存：{错误}" if 错误 else "✓ 已自动保存")
        return 错误 is None

    def 恢复默认(self):
        默认 = 玩家设置()

        def 修改(设置):
            if self.键 == "adv_hosting" and 设置.是否开启账号托管:
                计划.关闭托管(设置)
                return
            for 字段 in self.页.字段:
                setattr(设置, 字段.字段, getattr(默认, 字段.字段))

        错误 = self._计划.保存外部修改(修改)
        if not 错误:
            self.载入()
            if self.键 == "adv_hosting":
                self.window()._刷新托管页横幅()
        self.状态.setText(f"未恢复：{错误}" if 错误 else "已恢复默认")


class 高级设置窗口(QDialog):
    def __init__(self, 上下文, 计划组件, 版本号: str, 切换主题, 检查更新, 父=None, 托盘开关=None):
        super().__init__(父)
        self.setWindowTitle("高级设置")
        self.setObjectName("根")
        self.setMinimumSize(760, 520)
        self.resize(900, 640)
        self.上下文 = 上下文
        self._计划 = 计划组件

        横 = QHBoxLayout(self)
        横.setContentsMargins(0, 0, 0, 0)
        横.setSpacing(0)
        侧栏 = QWidget()
        侧栏.setObjectName("侧栏")
        侧栏.setFixedWidth(170)
        侧布局 = QVBoxLayout(侧栏)
        侧布局.setContentsMargins(10, 14, 10, 12)
        self.搜索框 = QLineEdit()
        self.搜索框.setPlaceholderText("搜索参数…")
        self.搜索框.setClearButtonEnabled(True)
        self.搜索框.textChanged.connect(self._搜索)
        侧布局.addWidget(self.搜索框)
        侧布局.addSpacing(6)
        self.导航 = QListWidget()
        self.导航.setObjectName("设置导航")
        侧布局.addWidget(self.导航, 1)
        版本 = 标签(f"版本 {版本号}", "弱")
        self.更新按钮 = QPushButton("检查更新")
        self.更新按钮.setObjectName("链接")
        self.更新按钮.clicked.connect(检查更新)
        侧布局.addLayout(横排(版本, None, self.更新按钮, 间距=4))
        横.addWidget(侧栏)
        self.栈 = QStackedWidget()
        横.addWidget(self.栈, 1)

        from 界面.页面_设备连接 import 设备连接页

        self.连接页 = 设备连接页(上下文, 纵向=True)
        self.页面: dict[str, QWidget] = {连接页键: self.连接页}
        self.服务器 = QComboBox()
        self.服务器.addItems(计划.服务器选项)
        self.服务器.currentTextChanged.connect(self._服务器变化)
        self.主题按钮 = QPushButton("切换深色/浅色")
        self.主题按钮.clicked.connect(切换主题)
        常规附加 = QWidget()
        常规布局 = QVBoxLayout(常规附加)
        常规布局.setContentsMargins(0, 6, 0, 0)
        常规布局.setSpacing(8)
        常规布局.addLayout(横排(标签("服务器", "次要"), self.服务器, None))
        常规布局.addLayout(横排(标签("界面主题", "次要"), self.主题按钮, None))
        from 界面.高级主题 import 滑动开关

        # 托盘开关是界面偏好（QSettings），不写进玩家设置；默认关闭＝关窗即退出。
        self._托盘开关 = 托盘开关
        self.托盘开关 = 滑动开关("关闭窗口时最小化到系统托盘（关闭时点 × 直接退出程序）")
        self.托盘开关.setVisible(托盘开关 is not None)
        self.托盘开关.toggled.connect(self._托盘开关变化)
        常规布局.addWidget(self.托盘开关)
        self.问题包按钮 = QPushButton("导出问题包")
        self.问题包按钮.setToolTip(
            "把最近日志、前后 2 分钟运行日志、异常现场摘要/截图、脱敏 DB 关键表片段与版本打成 zip 导出"
        )
        self.问题包按钮.clicked.connect(self._导出问题包)
        常规布局.addLayout(横排(标签("排查问题", "次要"), self.问题包按钮, None))
        self.合盖提示标签 = 标签("防休眠提示：合盖会停止运行（熄屏/锁屏可继续）", "弱")
        self.合盖提示标签.setWordWrap(True)
        self.合盖提示标签.setVisible(sys.platform == "darwin")
        常规布局.addWidget(self.合盖提示标签)
        self.托管状态提示 = 标签("", "次要", 换行=True)
        self.一键托管按钮 = QPushButton("一键开启 24h 账号托管")
        self.一键托管按钮.setObjectName("主按钮")
        self.一键托管按钮.setCursor(Qt.PointingHandCursor)
        self.一键托管按钮.clicked.connect(self._一键开启托管)
        self.切回大号按钮 = QPushButton("切回大号安全模式")
        self.切回大号按钮.setCursor(Qt.PointingHandCursor)
        self.切回大号按钮.clicked.connect(self._一键切回大号)
        托管附加 = QWidget()
        托管布局 = QVBoxLayout(托管附加)
        托管布局.setContentsMargins(0, 6, 0, 6)
        托管布局.setSpacing(8)
        托管布局.addWidget(self.托管状态提示)
        托管布局.addLayout(横排(self.一键托管按钮, self.切回大号按钮, None))
        self.本地AI状态标签 = 标签("点击「测试连接并探测模型」可检查本机 LM Studio / Ollama 是否就绪。", "弱", 换行=True)
        self.本地AI测试按钮 = QPushButton("测试连接并探测模型")
        self.本地AI测试按钮.setObjectName("主按钮")
        self.本地AI测试按钮.setCursor(Qt.PointingHandCursor)
        self.本地AI测试按钮.clicked.connect(self._测试本地模型连接)
        self.本地AI体检按钮 = QPushButton("模型能力体检（4项硬考）")
        self.本地AI体检按钮.setCursor(Qt.PointingHandCursor)
        self.本地AI体检按钮.setToolTip("实考当前模型的中文语义JSON、红线安全拒斥、策略判断与真实视觉识图定位，不达标直接预警并建议关闭视觉")
        self.本地AI体检按钮.clicked.connect(self._体检本地模型能力)
        self.扫描局域网AI按钮 = QPushButton("扫描局域网 AI")
        self.扫描局域网AI按钮.setCursor(Qt.PointingHandCursor)
        self.扫描局域网AI按钮.setToolTip("自动扫描本机及同一 Wi-Fi/局域网独显机上开启的 LM Studio / Ollama 服务")
        self.扫描局域网AI按钮.clicked.connect(self._扫描局域网AI)
        self.填LMStudio按钮 = QPushButton("填入 LM Studio 地址")
        self.填LMStudio按钮.setCursor(Qt.PointingHandCursor)
        self.填LMStudio按钮.clicked.connect(lambda: self._填入本地模型地址("http://127.0.0.1:1234/v1"))
        self.填Ollama按钮 = QPushButton("填入 Ollama 地址")
        self.填Ollama按钮.setCursor(Qt.PointingHandCursor)
        self.填Ollama按钮.clicked.connect(lambda: self._填入本地模型地址("http://127.0.0.1:11434/v1"))
        本地AI附加 = QWidget()
        本地AI布局 = QVBoxLayout(本地AI附加)
        本地AI布局.setContentsMargins(0, 6, 0, 6)
        本地AI布局.setSpacing(8)
        本地AI布局.addWidget(self.本地AI状态标签)
        本地AI布局.addLayout(横排(self.本地AI测试按钮, self.本地AI体检按钮, self.扫描局域网AI按钮, None))
        本地AI布局.addLayout(横排(self.填LMStudio按钮, self.填Ollama按钮, None))
        附加 = {"adv_hosting": [托管附加], "adv_local_ai": [本地AI附加], "adv_general": [常规附加]}
        for 键 in 页顺序[1:]:
            self.页面[键] = _参数页(键, 计划组件, 附加.get(键))
        for 键 in 页顺序:
            标题 = "模拟器连接" if 键 == 连接页键 else 计划.高级参数表[键].标题
            项 = QListWidgetItem(标题)
            项.setData(Qt.UserRole + 1, 键)
            self.导航.addItem(项)
            self.栈.addWidget(self.页面[键])
        self.导航.currentRowChanged.connect(self.栈.setCurrentIndex)
        self.导航.setCurrentRow(0)
        self._载入中 = False
        self._计划.设置保存回调 = self.同步主界面刷墙设置

    def 同步主界面刷墙设置(self):
        self.页面["adv_search"].同步刷墙设置()

    # ------------------------------------------------------------ 生命周期
    def 载入(self):
        self._载入中 = True
        try:
            self.连接页.载入()
            for 键, 页 in self.页面.items():
                if isinstance(页, _参数页):
                    页.载入()
            设置 = self._计划.设置
            self._刷新托管页横幅()
            self.服务器.setCurrentText(getattr(设置, "服务器", "国际服") or "国际服")
            if self._托盘开关 is not None:
                self.托盘开关.setChecked(bool(self._托盘开关[0]()))
        finally:
            self._载入中 = False

    def _刷新托管页横幅(self):
        设置 = self._计划.设置
        模式 = getattr(设置, "账号模式", "大号") if 设置 is not None else "大号"
        if 模式 == "新手号":
            self.托管状态提示.setText(
                "当前状态：已开启【24小时账号托管模式（新手号）】—— 自动派工人/研究、免费日常、清障碍、领战令与自适应配兵。"
            )
            self.一键托管按钮.setText("账号托管已开启")
            self.一键托管按钮.setEnabled(False)
            self.切回大号按钮.setEnabled(True)
        else:
            self.托管状态提示.setText(
                "当前状态：未开启托管【大号安全模式】—— 严格锁死工人、升王与宝石，绝不自动升级或花宝石。"
            )
            self.一键托管按钮.setText("一键开启 24h 账号托管")
            self.一键托管按钮.setEnabled(True)
            self.切回大号按钮.setEnabled(False)

    def _切换模式(self, 开):
        if self._计划.设置 is None or not self.保存全部():
            return
        错误 = self._计划.切换托管(开)
        if 错误:
            if 错误 != "已取消模式切换":
                提示错误(self, "账号模式未保存", 错误)
            return
        self.载入()
        提示信息(self, "账号模式已保存", "若任务正在运行，请停止后重新开始，新模式才会生效。")

    def _一键开启托管(self):
        self._切换模式(True)

    def _一键切回大号(self):
        self._切换模式(False)

    def _搜索(self, 文本: str):
        """按参数名/说明过滤；没有匹配的页在导航里隐藏，自动跳到第一个有匹配的页。"""
        首个 = None
        for 行 in range(self.导航.count()):
            项 = self.导航.item(行)
            页 = self.页面.get(项.data(Qt.UserRole + 1))
            if isinstance(页, _参数页):
                数量 = 页.表单.过滤(文本)
                有 = not 文本.strip() or 数量 > 0
                项.setHidden(not 有)
                基名 = 页.页.标题
                项.setText(f"{基名}（{数量}）" if 文本.strip() and 数量 else 基名)
                if 文本.strip() and 有 and 首个 is None:
                    首个 = 行
            else:
                项.setHidden(bool(文本.strip()))
        if 首个 is not None:
            self.导航.setCurrentRow(首个)

    def 打开页(self, 键: str):
        键 = 任务对应高级页.get(键, 键)
        if 键 not in 页顺序:
            键 = "adv_combat"
        self.导航.setCurrentRow(页顺序.index(键))

    @property
    def 当前页键(self) -> str:
        return 页顺序[self.导航.currentRow()]

    def _填入本地模型地址(self, 地址: str):
        页 = self.页面.get("adv_local_ai")
        if not isinstance(页, _参数页):
            return
        编辑器 = 页.表单.编辑器.get("本地模型服务地址")
        if isinstance(编辑器, QLineEdit):
            编辑器.setText(地址)
            页._安排保存()
            self.本地AI状态标签.setText(f"已填入默认地址：{地址}（可点击「测试连接并探测模型」验证）")

    def _测试本地模型连接(self):
        from 模块.本地模型助手 import 探测本地模型服务

        页 = self.页面.get("adv_local_ai")
        表单值 = 页.表单.表单值() if isinstance(页, _参数页) else {}
        地址 = str(表单值.get("本地模型服务地址") or getattr(self._计划.设置, "本地模型服务地址", "http://127.0.0.1:1234/v1"))
        密钥 = str(表单值.get("本地模型API密钥") or getattr(self._计划.设置, "本地模型API密钥", ""))
        self.本地AI测试按钮.setEnabled(False)
        self.本地AI测试按钮.setText("探测中…")
        self.本地AI状态标签.setText(f"正在连接 {地址} …")

        def 结束():
            self.本地AI测试按钮.setEnabled(True)
            self.本地AI测试按钮.setText("测试连接并探测模型")

        def 成功(结果: dict):
            结束()
            说明 = str(结果.get("说明") or "")
            self.本地AI状态标签.setText(说明)
            推荐 = str(结果.get("推荐模型") or "").strip()
            if 结果.get("可用") and 推荐 and isinstance(页, _参数页):
                模型框 = 页.表单.编辑器.get("本地模型名称")
                if isinstance(模型框, QLineEdit) and not 模型框.text().strip():
                    模型框.setText(推荐)
                    页._安排保存()
            if 结果.get("可用"):
                模型表 = "、".join((结果.get("模型列表") or [])[:6]) or "（尚未加载模型）"
                提示信息(self, "本地模型连接成功", f"{说明}\n\n检测到模型：{模型表}")
            else:
                提示错误(self, "本地模型连接失败", f"{说明}\n\n请确认 LM Studio / Ollama 已开启本地服务后再试。")

        def 失败(错误: str):
            结束()
            self.本地AI状态标签.setText(f"探测失败：{错误}")
            提示错误(self, "本地模型连接失败", 错误)

        后台执行(lambda: 探测本地模型服务(地址, api密钥=密钥, 超时秒=6.0), 成功, 失败)

    def _扫描局域网AI(self):
        from 模块.本地模型助手 import 扫描局域网AI服务

        self.扫描局域网AI按钮.setEnabled(False)
        self.扫描局域网AI按钮.setText("扫描中…")
        self.本地AI状态标签.setText("正在扫描本机与局域网 LM Studio(:1234) / Ollama(:11434)…")

        def 结束():
            self.扫描局域网AI按钮.setEnabled(True)
            self.扫描局域网AI按钮.setText("扫描局域网 AI")

        def 成功(列表: list):
            结束()
            if not 列表:
                self.本地AI状态标签.setText("未发现可用的本机或局域网 AI 服务，请先开启 LM Studio / Ollama 服务。")
                提示信息(self, "未发现本地/局域网 AI 服务", "请确认本机或局域网独显电脑已开启 LM Studio（允许局域网访问）或 Ollama 服务。")
                return
            首选 = 列表[0]
            页 = self.页面.get("adv_local_ai")
            if isinstance(页, _参数页):
                地址框 = 页.表单.编辑器.get("本地模型服务地址")
                模型框 = 页.表单.编辑器.get("本地模型名称")
                if isinstance(地址框, QLineEdit):
                    地址框.setText(str(首选["地址"]))
                if isinstance(模型框, QLineEdit) and 首选.get("推荐模型"):
                    模型框.setText(str(首选["推荐模型"]))
                页._安排保存()
            摘要行 = "\n".join(
                f"• {x['来源']}：{x['地址']}（推荐：{x.get('推荐模型') or '未加载模型'}，{x.get('耗时秒', 0):.2f}s）"
                for x in 列表[:5]
            )
            self.本地AI状态标签.setText(f"已自动选用 {首选['来源']}：{首选['地址']}（{首选.get('推荐模型') or '未加载'}）")
            提示信息(self, f"发现 {len(列表)} 个可用 AI 服务", f"已自动填入最优服务：\n\n{摘要行}")

        def 失败(错误: str):
            结束()
            self.本地AI状态标签.setText(f"局域网扫描失败：{错误}")
            提示错误(self, "扫描局域网 AI 失败", 错误)

        后台执行(lambda: 扫描局域网AI服务(连接超时秒=0.6), 成功, 失败)

    def _体检本地模型能力(self):
        from 模块.本地模型助手 import 评测本地模型能力

        页 = self.页面.get("adv_local_ai")
        表单值 = 页.表单.表单值() if isinstance(页, _参数页) else {}
        地址 = str(表单值.get("本地模型服务地址") or getattr(self._计划.设置, "本地模型服务地址", "http://127.0.0.1:1234/v1"))
        模型 = str(表单值.get("本地模型名称") or getattr(self._计划.设置, "本地模型名称", ""))
        密钥 = str(表单值.get("本地模型API密钥") or getattr(self._计划.设置, "本地模型API密钥", ""))
        try:
            超时 = max(15.0, float(表单值.get("本地模型超时秒") or getattr(self._计划.设置, "本地模型超时秒", 40) or 40))
        except (TypeError, ValueError):
            超时 = 40.0
        self.本地AI体检按钮.setEnabled(False)
        self.本地AI体检按钮.setText("体检中（约15~45秒）…")
        self.本地AI状态标签.setText(f"正在实考模型「{模型 or '自动探测'}」的四维能力（语义JSON / 红线拒斥 / 策略判断 / 视觉识图）…")

        def 结束():
            self.本地AI体检按钮.setEnabled(True)
            self.本地AI体检按钮.setText("模型能力体检（4项硬考）")

        def 成功(报告: dict):
            结束()
            总分 = 报告.get("总分", 0)
            等级 = 报告.get("等级", "")
            结论 = 报告.get("结论", "")
            明细 = "\n".join(
                f"{'✅' if x['通过'] else '❌'} {x['名称']}（{x['得分']}/25，{x['耗时秒']:.1f}s）：{x['详情']}"
                for x in (报告.get("分项") or [])
            )
            self.本地AI状态标签.setText(f"体检结果：{总分}/100 · {等级}")
            if isinstance(页, _参数页) and not 报告.get("推荐视觉救场"):
                视觉开关 = 页.表单.编辑器.get("本地模型视觉救场")
                if 视觉开关 is not None and hasattr(视觉开关, "isChecked") and 视觉开关.isChecked():
                    视觉开关.setChecked(False)
                    页._安排保存()
            if 报告.get("可用"):
                提示信息(self, f"模型能力体检：{总分}/100", f"{等级}\n\n{明细}\n\n{结论}")
            else:
                提示错误(self, f"模型能力不达标：{总分}/100", f"{等级}\n\n{明细}\n\n{结论}")

        def 失败(错误: str):
            结束()
            self.本地AI状态标签.setText(f"能力体检失败：{错误}")
            提示错误(self, "模型能力体检失败", 错误)

        后台执行(lambda: 评测本地模型能力(地址, 模型名=模型, api密钥=密钥, 超时秒=超时), 成功, 失败)

    def _导出问题包(self):
        from 应用.问题包 import 导出问题包

        # 截图里可能有玩家名/部落名，默认不带，用户确认才带。
        包含截图 = 确认(
            self, "导出问题包",
            "是否附带异常现场截图？\n截图画面里可能有玩家名、部落名等个人信息。\n选“否”只导出已打码的日志和摘要。",
        )
        self.问题包按钮.setEnabled(False)
        self.问题包按钮.setText("导出中…")
        数据库 = self.上下文.控制器.数据库

        def 结束():
            self.问题包按钮.setEnabled(True)
            self.问题包按钮.setText("导出问题包")

        def 成功(路径):
            结束()
            记录 = getattr(self.上下文, "记录操作", None)
            if callable(记录):
                记录(f"已导出问题包：{路径}")
            提示信息(
                self, "问题包已导出",
                f"问题包已保存到：\n{路径}\n\n账号、令牌、Webhook、设备序列号已去除，日志里的玩家名/标签、IP 已打码。",
            )

        def 失败(错误: str):
            结束()
            提示错误(self, "导出问题包失败", 错误)

        后台执行(lambda: 导出问题包(数据库, 包含截图=包含截图), 成功, 失败)

    def _托盘开关变化(self, 启用: bool):
        if self._载入中 or self._托盘开关 is None:
            return
        self._托盘开关[1](bool(启用))

    def _服务器变化(self, 名称: str):
        if self._载入中:
            return

        def 修改(设置):
            设置.服务器 = 名称 or "国际服"
        错误 = self._计划.保存外部修改(修改)
        if 错误:
            with QSignalBlocker(self.服务器):
                self.服务器.setCurrentText(self._计划.设置.服务器)
            提示错误(self, "服务器未保存", 错误)

    def 保存全部(self):
        for 页 in self.页面.values():
            if isinstance(页, _参数页) and 页.有未保存修改:
                if not 页.保存():
                    self.打开页(页.键)
                    return False
        return True

    def done(self, 结果):
        if not self.保存全部():
            if not 确认(self, "仍有未保存的修改", "放弃未保存的修改并关闭？"):
                return
            self.载入()
        super().done(结果)
