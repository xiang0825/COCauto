"""MAA 式日志视图：左侧时间、右侧消息，按级别着色（主页面与悬浮窗共用）。"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
import html

from typing import Callable

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QTextBrowser

from 应用.日志模型 import 渲染结果, 展示文本, 展示级别
from 界面.主题 import 是暗色, 等宽字体名, 配色, 级别颜色

# 胶囊类别：(关键词, 类别)，按顺序匹配；错误/警告级别一律归为“异常”。
_类别关键词 = (
    (("竞赛",), "竞赛"),
    (("搜敌", "搜索", "找鱼", "下一个", "跳过"), "搜敌"),
    (("进攻", "战斗", "部署", "下兵", "星", "摧毁", "回营"), "进攻"),
    (("护盾", "保护", "休眠", "待命", "等待"), "保护"),
)
# 胶囊配色（文字色, 深色底, 浅色底）；QTextBrowser 不支持圆角与半透明，用实色近似。
_胶囊色 = {
    "搜敌": ("#93C5FD", "#1B2433", "#E8F0FE"),
    "进攻": ("#FCD34D", "#2A2316", "#FEF3D7"),
    "竞赛": ("#C4B5FD", "#231F33", "#EFEAFE"),
    "保护": ("#86EFAC", "#17271E", "#E3F7EA"),
    "异常": ("#FCA5A5", "#2D1A1C", "#FDE7E7"),
    "系统": ("#D1D5DB", "#1F2228", "#EEF0F3"),
}
_浅色字 = {"搜敌": "#1D4ED8", "进攻": "#B45309", "竞赛": "#6D28D9", "保护": "#15803D", "异常": "#B91C1C", "系统": "#4B5563"}


def 日志类别(内容: str, 级别: str) -> str:
    if 级别 in ("错误", "警告"):
        return "异常"
    for 关键词, 类别 in _类别关键词:
        if any(词 in 内容 for 词 in 关键词):
            return 类别
    return "系统"

_空提示 = {
    "异常": "当前没有异常记录。",
    "重点": "开始任务后，运行过程会显示在这里。",
    "全部": "当前没有运行日志。",
}


class 日志视图(QTextBrowser):
    # 点击异常行的“现场图”链接：(时间戳, 日志文本)
    请求现场图 = Signal(float, str)

    def __init__(self, 色: 配色, 父=None):
        super().__init__(父)
        self.setObjectName("日志")
        self.setOpenLinks(False)
        self.setLineWrapMode(QTextBrowser.WidgetWidth)
        self._色 = 色
        self.跟随 = True
        # 自动跟随：滚动条在底部时跟随新日志，用户往上翻看时保持位置。
        self.自动跟随 = False
        self._上次签名 = None
        self._上次HTML = None
        self._待渲染 = None
        self._曾显示过 = False
        self.胶囊 = True
        # 返回现场截图条目或 None；为 None 时不显示“现场图”链接。
        self.现场图查找: Callable[[float], object] | None = None
        self.现场图版本 = 0
        self._链接 = {}
        self._行签名 = None
        self._结构键 = None
        self.anchorClicked.connect(self._点击链接)

    def _点击链接(self, 地址):
        键 = 地址.toString()
        if 键 in self._链接:
            self.请求现场图.emit(*self._链接[键])

    def 应用配色(self, 色: 配色):
        self._色 = 色
        self._上次签名 = None
        self._上次HTML = None
        self._行签名 = None
        self._结构键 = None

    def _窗口不可见跳过刷新(self) -> bool:
        try:
            顶层 = self.window()
            if 顶层 is not None and 顶层.isMinimized():
                return True
            if self.parent() is not None:
                return not self.isVisible() or self.isHidden()
            if self._曾显示过 and self.isHidden():
                return True
        except Exception:
            记录当前异常()
            return False
        return False

    def showEvent(self, event) -> None:
        self._曾显示过 = True
        super().showEvent(event)
        待渲染 = self._待渲染
        if 待渲染 is not None:
            self._待渲染 = None
            结果, 色 = 待渲染
            self.显示(结果, 色)

    @staticmethod
    def _条目签名(项) -> tuple:
        return (
            getattr(项, "时间戳", 0.0),
            getattr(项, "时间文本", ""),
            getattr(项, "内容", ""),
            getattr(项, "级别", ""),
            getattr(项, "重复次数", 1),
        )

    # rc180 P4：增量追加。新结果只是在末尾追加（或头部被裁掉、最后几行的“×N”变化）
    # 时，直接改 QTextTable 的行，不再整段 setHtml 重建 180～260 行表格。
    增量尾部最多替换行数 = 3

    def _生成行(self, 项, 色: 配色, 暗: bool) -> tuple[str, tuple[str, ...], tuple | None]:
        """返回 (整行 HTML, 各单元格内联 HTML, 现场图链接)。整表重建与增量追加共用。"""
        级别 = 展示级别(项.内容, 项.级别)
        颜色 = 级别颜色(色, 级别)
        文本 = 展示文本(项.内容)
        重复 = f'<span style="color:{色.弱文字}">　×{项.重复次数}</span>' if 项.重复次数 > 1 else ""
        类别 = 日志类别(文本, 级别)
        胶囊格 = ""
        胶囊片段 = None
        if self.胶囊:
            字, 深底, 浅底 = _胶囊色[类别]
            胶囊片段 = (f'<span style="color:{字 if 暗 else _浅色字[类别]}; background-color:{深底 if 暗 else 浅底};'
                    f' font-size:11px; font-weight:600;">&nbsp;{类别}&nbsp;</span>')
            胶囊格 = (f'<td width="46" style="padding:3px 8px 3px 0; white-space:nowrap; vertical-align:top;">'
                    f'{胶囊片段}</td>')
        链接 = ""
        链接项 = None
        if 类别 == "异常" and self.现场图查找 is not None:
            try:
                条目 = self.现场图查找(项.时间戳)
            except Exception:
                记录当前异常()
                条目 = None
            if 条目 is not None:
                # 链接键用日志时间戳而不是行号：增量删除头部行后键仍然有效。
                键 = f"scene:{float(项.时间戳):.6f}"
                链接项 = (键, (float(项.时间戳), 文本))
                链接 = f'　<a href="{键}" style="color:{色.强调}; text-decoration:none;">现场图 ›</a>'
        正文 = f"{html.escape(文本)}{重复}{链接}"
        行 = (
            "<tr>"
            f'<td width="66" style="color:{色.弱文字}; padding:3px 10px 3px 0; white-space:nowrap;'
            f' vertical-align:top; font-family:{等宽字体名}, monospace;">{项.时间文本}</td>'
            f"{胶囊格}"
            f'<td style="color:{颜色}; padding:3px 0;">{正文}</td>'
            "</tr>"
        )
        # 整表 HTML 里 td 的 color / font-family / vertical-align 会落到文字格式上，
        # 增量片段用 span 带上同样的属性，保证两条路径的文档格式逐项一致。
        单元格 = [f'<span style="color:{色.弱文字}; vertical-align:top; font-family:{等宽字体名}, monospace;">'
                f'{项.时间文本}</span>']
        if 胶囊片段 is not None:
            单元格.append(f'<span style="vertical-align:top;">{胶囊片段}</span>')
        单元格.append(f'<span style="color:{颜色};">{正文}</span>')
        return 行, tuple(单元格), 链接项

    def _日志表格(self):
        from PySide6.QtGui import QTextTable

        for 帧 in self.document().rootFrame().childFrames():
            if isinstance(帧, QTextTable):
                return 帧
        return None

    def _尝试增量(self, 新签名: list, 新行: list) -> bool:
        旧签名 = getattr(self, "_行签名", None)
        if not 旧签名 or not 新签名:
            return False
        表 = self._日志表格()
        if 表 is None or 表.rows() != len(旧签名):
            return False
        列数 = len(新行[0][1])
        if 表.columns() != 列数:
            return False
        try:
            头部删除 = 旧签名.index(新签名[0])
        except ValueError:
            return False
        公共 = 0
        剩余旧 = 旧签名[头部删除:]
        while 公共 < len(剩余旧) and 公共 < len(新签名) and 剩余旧[公共] == 新签名[公共]:
            公共 += 1
        尾部删除 = len(剩余旧) - 公共
        if 公共 == 0 or 尾部删除 > self.增量尾部最多替换行数:
            return False
        追加 = 新行[公共:]
        if 头部删除 + 尾部删除 + len(追加) > max(20, len(新签名) // 2):
            return False  # 变化太大，整表重建更快
        模板格式 = [表.cellAt(表.rows() - 1, 列).format() for 列 in range(列数)]
        模板块格式 = [表.cellAt(表.rows() - 1, 列).firstCursorPosition().blockFormat() for 列 in range(列数)]
        光标 = self.textCursor()
        光标.beginEditBlock()
        try:
            if 尾部删除:
                表.removeRows(表.rows() - 尾部删除, 尾部删除)
            if 头部删除:
                表.removeRows(0, 头部删除)
            起始行 = 表.rows()
            if 追加:
                表.appendRows(len(追加))
            for 偏移, (_, 单元格, _) in enumerate(追加):
                for 列, 片段 in enumerate(单元格):
                    格 = 表.cellAt(起始行 + 偏移, 列)
                    格.setFormat(模板格式[列])
                    格光标 = 格.firstCursorPosition()
                    格光标.setBlockFormat(模板块格式[列])
                    格光标.insertHtml(片段)
        finally:
            光标.endEditBlock()
        return True

    def 显示(self, 结果: 渲染结果, 色: 配色 | None = None) -> None:
        色 = 色 or self._色
        if self._窗口不可见跳过刷新():
            self._待渲染 = (结果, 色)
            return
        self._待渲染 = None
        条目列表 = 结果.条目 or ()
        首条 = self._条目签名(条目列表[0]) if 条目列表 else None
        末条 = self._条目签名(条目列表[-1]) if 条目列表 else None
        主题键 = (色.名称, 色.弱文字, 色.强调, self.胶囊)
        签名 = (首条, 末条, len(条目列表), 结果.模式, 主题键, self.现场图版本)
        if 签名 == self._上次签名:
            return
        上次结构键 = getattr(self, "_结构键", None)
        self._上次签名 = 签名
        if not 条目列表:
            空HTML = f'<span style="color:{色.弱文字}">{_空提示.get(结果.模式, "")}</span>'
            self._行签名 = None
            self._结构键 = None
            if 空HTML != self._上次HTML:
                self._上次HTML = 空HTML
                self.setHtml(空HTML)
            return
        暗 = 是暗色(色)
        新行 = [self._生成行(项, 色, 暗) for 项 in 条目列表]
        新签名 = [self._条目签名(项) for 项 in 条目列表]
        结构键 = (结果.模式, 主题键, self.现场图版本)
        滚动条 = self.verticalScrollBar()
        原位置 = 滚动条.value()
        在底部 = 原位置 >= 滚动条.maximum() - 4
        增量 = False
        if 上次结构键 == 结构键 and getattr(self, "_行签名", None):
            try:
                增量 = self._尝试增量(新签名, 新行)
            except Exception:
                记录当前异常()
                增量 = False
        if 增量:
            self._上次HTML = None  # 文档已增量修改，不再与某段整表 HTML 对应
        else:
            新HTML = '<table cellspacing="0" cellpadding="0" width="100%">' + "".join(行 for 行, _, _ in 新行) + "</table>"
            if 新HTML == self._上次HTML:
                self._行签名 = 新签名
                self._结构键 = 结构键
                return
            self._上次HTML = 新HTML
            self.setHtml(新HTML)
        # 现场图链接映射始终与当前可见行一致（只保留存在于本次结果里的键）。
        self._链接 = {链接项[0]: 链接项[1] for _, _, 链接项 in 新行 if 链接项 is not None}
        self._行签名 = 新签名
        self._结构键 = 结构键
        跟随 = 在底部 if self.自动跟随 else self.跟随
        滚动条.setValue(滚动条.maximum() if 跟随 else 原位置)
