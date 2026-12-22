"""设置页「本地 AI」最上面那张卡：内置 AI 下载、启用、删除。"""
from __future__ import annotations

import threading

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFrame, QPushButton, QVBoxLayout

from 界面.组件 import 后台执行, 标签, 横排, 确认
from 界面.页面_总览 import 细进度条
from 模块 import 内置AI


class 内置AI卡(QFrame):
    改用内置 = Signal(bool)          # True = 改用内置并打开；False = 不用内置了
    _进度 = Signal(object, object)   # 字节数超过 int 上限，用 object 传

    def __init__(self):
        super().__init__()
        self.setObjectName("卡片")
        self._停: threading.Event | None = None
        self._在用 = False
        self.说明 = 标签("", "次要", 换行=True)
        self.条 = 细进度条(6)
        self.条.上色("#22C55E", "rgba(128,136,150,0.22)")
        self.主钮 = QPushButton()
        self.主钮.setObjectName("主按钮")
        self.主钮.clicked.connect(self._点主钮)
        self.删钮 = QPushButton("删掉模型")
        self.删钮.setToolTip("腾出约 3.1 GB；以后想用再下载")
        self.删钮.clicked.connect(self._删)
        外 = QVBoxLayout(self)
        外.setContentsMargins(16, 12, 16, 13)
        外.setSpacing(8)
        外.addLayout(横排(标签("内置 AI", "卡片标题"), None, self.删钮, self.主钮))
        外.addWidget(self.说明)
        外.addWidget(self.条)
        self._进度.connect(self._写进度)
        self.写(False)

    def 写(self, 在用: bool):
        """在用 = 设置里正开着本地 AI、来源选的是内置。"""
        self._在用 = 在用
        if self._停 is not None:
            return
        装好 = 内置AI.装好了()
        self.条.setVisible(False)
        self.删钮.setVisible(装好)
        self.主钮.setEnabled(内置AI.支持())
        名 = "" if 装好 and 在用 else "主按钮"       # 「停用」不该是最显眼的那个
        if self.主钮.objectName() != 名:
            self.主钮.setObjectName(名)
            self.主钮.style().unpolish(self.主钮)
            self.主钮.style().polish(self.主钮)
        吉 = 内置AI.总大小() / 1e9
        if not 内置AI.支持():
            self.主钮.setText("这台电脑用不了")
            self.说明.setText("内置 AI 只支持苹果芯片的 Mac 和 64 位 Windows。可以改用下面的 LM Studio 或 Ollama。")
        elif not 装好:
            剩 = sum(件.大小 for 件 in 内置AI.还要下()) / 1e9
            self.主钮.setText(f"下载并启用（{剩:.1f} GB）")
            self.说明.setText(f"不用另外开 LM Studio。模型第一次要下载约 {吉:.1f} GB，断了可以接着下；要用时才占内存（约 3.5 GB），闲 10 分钟自己让出来。")
        elif 在用:
            self.主钮.setText("停用")
            self.说明.setText("正在用内置 AI（Qwen3.5-4B，能看图）。要用时才占内存，闲 10 分钟自己让出来；LM Studio 可以关掉了。")
        else:
            self.主钮.setText("改用内置 AI")
            self.说明.setText("模型已经下载好，点一下就能用。")

    def _点主钮(self):
        if self._停 is not None:
            self._停.set()
            self.主钮.setEnabled(False)
            self.主钮.setText("正在停…")
        elif 内置AI.装好了():
            self.改用内置.emit(not self._在用)
        else:
            self._开始下载()

    def _开始下载(self):
        self._停 = 停 = threading.Event()
        self.主钮.setText("先停下")
        self.条.setVisible(True)
        self.条.占比(0)
        self.说明.setText("正在连接…")
        后台执行(lambda: 内置AI.下载(lambda 已下, 总共: self._进度.emit(已下, 总共), 停), self._下好, self._没下成)

    def _写进度(self, 已下, 总共):
        if self._停 is None or self._停.is_set():
            return
        self.条.占比(已下 / 总共 if 总共 else 0)
        self.说明.setText(f"正在下载 {已下 / 1e9:.2f} / {总共 / 1e9:.2f} GB。可以去做别的，下好了自动启用。"
                        if 已下 < 总共 else "下好了，正在核对…")

    def _下好(self, _结果):
        self._停 = None
        self.写(self._在用)
        self.改用内置.emit(True)

    def _没下成(self, 错: str):
        停了 = self._停 is not None and self._停.is_set()
        self._停 = None
        self.写(self._在用)
        self.说明.setText("先停在这里，下次接着下。" if 停了 else 错)

    def _删(self):
        if 确认(self, "删掉内置 AI", "删掉下载的模型和推理程序（约 3.1 GB）？以后想用要重新下载。"):
            self.改用内置.emit(False)
            内置AI.删掉()
            self.写(False)

    def 先停下(self):
        """关程序时别留着下载线程。"""
        if self._停 is not None:
            self._停.set()
