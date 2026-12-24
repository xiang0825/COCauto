"""配色令牌、字体和勾选/下拉小图标。主题、高级主题、组件都从这里取，自己不依赖别的界面文件。"""
from __future__ import annotations

import hashlib
import os
import sys
import tempfile
from dataclasses import dataclass

# Mac 没有微软雅黑，放第一位会让 Qt 每次启动都做一次字体回退（约 80ms 并打警告）。
if sys.platform == "darwin":
    界面字体族 = '"PingFang SC"'
    等宽字体族 = '"Menlo", "PingFang SC"'
    主字体名 = "PingFang SC"
    等宽字体名 = "Menlo"
else:
    界面字体族 = '"Microsoft YaHei UI", "PingFang SC", "Segoe UI", sans-serif'
    等宽字体族 = '"Cascadia Mono", "Consolas", "Microsoft YaHei UI", monospace'
    主字体名 = "Microsoft YaHei UI"
    等宽字体名 = "Consolas"


@dataclass(frozen=True)
class 配色:
    名称: str
    背景: str          # 窗口底色
    侧栏: str
    卡片: str
    卡片描边: str
    分隔: str
    文字: str
    次要文字: str
    弱文字: str
    强调: str          # 品牌橙
    强调悬停: str
    强调浅: str        # 选中/提示底色
    强调文字: str      # 在强调浅底上的文字
    输入底: str
    成功: str
    警告: str
    错误: str
    日志底: str


浅色 = 配色(
    名称="浅色",
    背景="#f5f6f8", 侧栏="#ffffff", 卡片="#ffffff", 卡片描边="#e3e7ec",
    分隔="#e8ebef", 文字="#1f2733", 次要文字="#5c6878", 弱文字="#8b96a5",
    强调="#c2602d", 强调悬停="#a9521f", 强调浅="#fdeee3", 强调文字="#8f4321",
    输入底="#ffffff", 成功="#1f9d63", 警告="#b7791f", 错误="#c53030",
    日志底="#fbfcfd",
)

深色 = 配色(
    名称="深色",
    背景="#14181e", 侧栏="#1a1f27", 卡片="#1e242d", 卡片描边="#2b3340",
    分隔="#262d38", 文字="#e7ebf0", 次要文字="#a3adbb", 弱文字="#728093",
    强调="#e07a43", 强调悬停="#f08c55", 强调浅="#3a2a21", 强调文字="#ffc9a8",
    输入底="#171c23", 成功="#4cc98d", 警告="#f0b452", 错误="#ff7b72",
    日志底="#161b22",
)

全部配色 = {浅色.名称: 浅色, 深色.名称: 深色}


def 状态颜色(色: 配色, 状态: str) -> str:
    return {
        "运行中": 色.成功,
        "暂停中": 色.警告,
        "已停止": 色.弱文字,
        "停止中": 色.警告,
    }.get(状态, 色.弱文字)


def 级别颜色(色: 配色, 级别: str) -> str:
    return {
        "警告": 色.警告, "错误": 色.错误, "成功": 色.成功, "次要": 色.弱文字,
    }.get(级别, 色.文字)


def _图标文件(名称: str, 颜色: str, 绘制) -> str:
    """样式表只能引用文件路径；用 QPainter 画 PNG 写到临时目录。

    不依赖 SVG 图像插件（打包后插件缺失时图标会消失）。
    """
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QPainter, QPen, QPixmap

    目录 = os.path.join(tempfile.gettempdir(), "cocauto-ui")
    os.makedirs(目录, exist_ok=True)
    键 = hashlib.md5(f"{名称}-{颜色}-v1".encode()).hexdigest()[:12]
    路径 = os.path.join(目录, f"{名称}-{键}.png")
    if not os.path.isfile(路径):
        图 = QPixmap(32, 32)
        图.fill(Qt.transparent)
        画笔 = QPainter(图)
        画笔.setRenderHint(QPainter.Antialiasing)
        笔 = QPen(QColor(颜色), 4.2)
        笔.setCapStyle(Qt.RoundCap)
        笔.setJoinStyle(Qt.RoundJoin)
        画笔.setPen(笔)
        绘制(画笔)
        画笔.end()
        图.save(路径, "PNG")
    return 路径.replace("\\", "/")


def _勾选图标() -> str:
    from PySide6.QtCore import QPointF

    return _图标文件("勾选", "#ffffff", lambda 笔: 笔.drawPolyline(
        [QPointF(7.5, 16.5), QPointF(13.5, 22.5), QPointF(25, 10)]
    ))


def _下拉图标(颜色: str) -> str:
    from PySide6.QtCore import QPointF

    return _图标文件("下拉", 颜色, lambda 笔: 笔.drawPolyline(
        [QPointF(8, 12.5), QPointF(16, 20.5), QPointF(24, 12.5)]
    ))
