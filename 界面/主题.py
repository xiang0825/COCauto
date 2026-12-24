"""配色令牌与 Qt 样式表。浅色/深色两套，界面只引用令牌名。"""
from __future__ import annotations

from 界面.配色 import (  # noqa: F401  # 原来就定义在这里，别处还从这里导入
    _下拉图标,
    _勾选图标,
    _图标文件,
    主字体名,
    全部配色,
    浅色,
    深色,
    状态颜色,
    界面字体族,
    等宽字体名,
    等宽字体族,
    级别颜色,
    配色,
)

默认主题名 = "高级暗黑"


def 按名称取配色(名称: str | None) -> 配色:
    """高级暗黑是默认主题；旧版保存的“深色”也映射到高级暗黑。"""
    from 界面.高级主题 import 高级深色

    if 名称 == 浅色.名称:
        return 浅色
    return 高级深色


def 下一个配色(色: 配色) -> 配色:
    return 按名称取配色(默认主题名 if 色.名称 == 浅色.名称 else 浅色.名称)


def 生成样式表(色: 配色) -> str:
    from 界面.高级主题 import 设置开关配色

    设置开关配色(色)
    if 色.名称 == 默认主题名:
        from 界面.高级主题 import 生成高级暗黑样式表

        return 生成高级暗黑样式表() + 方案A样式(色)
    勾选 = _勾选图标()
    下拉 = _下拉图标(色.次要文字)
    return f"""
* {{
    font-family: {界面字体族};
    font-size: 13px;
    color: {色.文字};
}}
QMainWindow, QWidget#根 {{ background: {色.背景}; }}
QWidget#侧栏 {{ background: {色.侧栏}; border-right: 1px solid {色.分隔}; }}
QWidget#顶栏 {{ background: {色.侧栏}; border-bottom: 1px solid {色.分隔}; }}
QLabel#品牌 {{ font-size: 18px; font-weight: 700; }}
QLabel#品牌副标题, QLabel#弱 {{ color: {色.弱文字}; font-size: 12px; }}
QLabel#次要 {{ color: {色.次要文字}; }}
QLabel#页标题 {{ font-size: 22px; font-weight: 700; }}
QLabel#卡片标题 {{ font-size: 15px; font-weight: 600; }}
QLabel#大数字 {{ font-size: 26px; font-weight: 700; }}
QLabel#提示条 {{
    background: {色.强调浅}; color: {色.强调文字};
    border-radius: 8px; padding: 10px 14px;
}}
QLabel#错误提示 {{ color: {色.错误}; }}
QLabel#成功提示 {{ color: {色.成功}; }}

QPushButton#导航 {{
    text-align: left; padding: 9px 14px; border: none; border-radius: 8px;
    color: {色.次要文字}; background: transparent; font-size: 14px;
}}
QPushButton#导航:hover {{ background: {色.背景}; color: {色.文字}; }}
QPushButton#导航:checked {{
    background: {色.强调浅}; color: {色.强调文字}; font-weight: 600;
    border-left: 3px solid {色.强调}; padding-left: 11px;
}}

QFrame#卡片 {{
    background: {色.卡片}; border: 1px solid {色.卡片描边}; border-radius: 12px;
}}
QFrame#分隔线 {{ background: {色.分隔}; max-height: 1px; min-height: 1px; border: none; }}

QPushButton {{
    background: {色.卡片}; border: 1px solid {色.卡片描边}; border-radius: 8px;
    padding: 7px 14px; min-height: 18px;
}}
QPushButton:hover {{ border-color: {色.强调}; color: {色.强调文字}; }}
QPushButton:pressed {{ background: {色.强调浅}; }}
QPushButton:disabled {{ color: {色.弱文字}; border-color: {色.分隔}; background: {色.背景}; }}
QPushButton#主按钮 {{
    background: {色.强调}; color: #ffffff; border: 1px solid {色.强调}; font-weight: 600;
}}
QPushButton#主按钮:hover {{ background: {色.强调悬停}; border-color: {色.强调悬停}; color: #ffffff; }}
QPushButton#主按钮:disabled {{ background: {色.分隔}; border-color: {色.分隔}; color: {色.弱文字}; }}
QPushButton#危险按钮:hover {{ border-color: {色.错误}; color: {色.错误}; }}
QPushButton#链接 {{
    border: none; background: transparent; color: {色.强调}; padding: 2px 4px;
}}
QPushButton#链接:hover {{ text-decoration: underline; }}
QToolButton {{
    border: 1px solid {色.卡片描边}; border-radius: 6px; padding: 3px 6px; background: {色.卡片};
}}
QToolButton:hover {{ border-color: {色.强调}; }}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTimeEdit, QPlainTextEdit {{
    background: {色.输入底}; border: 1px solid {色.卡片描边}; border-radius: 7px;
    padding: 6px 9px; selection-background-color: {色.强调};
    selection-color: #ffffff;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QTimeEdit:focus, QPlainTextEdit:focus {{ border-color: {色.强调}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox:disabled, QLineEdit:disabled {{ color: {色.弱文字}; }}
QComboBox::down-arrow {{ image: url({下拉}); width: 12px; height: 12px; }}
QToolButton::menu-indicator {{ image: none; width: 0; }}
QComboBox QAbstractItemView {{
    background: {色.卡片}; border: 1px solid {色.卡片描边};
    selection-background-color: {色.强调浅}; selection-color: {色.强调文字};
}}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{
    width: 16px; height: 16px; border-radius: 4px;
    border: 1px solid {色.卡片描边}; background: {色.输入底};
}}
QCheckBox::indicator:checked, QListWidget::indicator:checked {{
    background: {色.强调}; border-color: {色.强调}; image: url({勾选});
}}
QListWidget::indicator {{
    width: 16px; height: 16px; border-radius: 4px;
    border: 1px solid {色.弱文字}; background: {色.输入底};
}}
QCheckBox::indicator:hover, QListWidget::indicator:hover {{ border-color: {色.强调}; }}

QListWidget {{
    background: transparent; border: none; outline: none;
}}
QListWidget::item {{
    border-radius: 8px; padding: 8px 6px; margin: 1px 0;
}}
QListWidget::item:hover {{ background: {色.背景}; }}
QListWidget::item:selected {{ background: {色.强调浅}; color: {色.强调文字}; }}

QTextBrowser#日志 {{
    background: {色.日志底}; border: 1px solid {色.卡片描边}; border-radius: 10px;
    padding: 8px 10px; font-size: 13px;
}}
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {色.卡片描边}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {色.弱文字}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {色.卡片描边}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QToolTip {{
    background: {色.卡片}; color: {色.文字}; border: 1px solid {色.卡片描边}; padding: 5px;
}}
QMessageBox {{ background: {色.卡片}; }}
""" + 方案A样式(色)


def 是暗色(色: 配色) -> bool:
    return 色.名称 != "浅色"


def 方案A样式(色: 配色) -> str:
    """主窗口各页（导航、状态栏、总览卡片、分段按钮、折叠组、徽章）专用样式，浅色与暗色共用。"""
    暗 = 是暗色(色)
    浮 = "rgba(255, 255, 255, 0.04)" if 暗 else "#f3f5f8"
    return f"""
QDialog#根 {{ background: {色.背景}; }}
QLabel#当前动作 {{ font-size: 14px; font-weight: 600; }}
QPushButton#设备芯片 {{
    padding: 3px 10px; font-size: 12px; color: {色.次要文字}; border-radius: 6px;
}}
QLabel#数据名 {{ color: {色.弱文字}; font-size: 11px; }}
QLabel#数据值, QLabel#数据值金, QLabel#数据值水 {{
    font-size: 18px; font-weight: 700;
}}
QLabel#数据值金 {{ color: {色.警告}; }}
QLabel#数据值水 {{ color: {"#C4B5FD" if 暗 else "#9b3fb0"}; }}
QFrame#竖分隔 {{ background: {色.分隔}; min-width: 1px; max-width: 1px; border: none; }}
QProgressBar#竞赛进度 {{ border: none; background: {色.分隔}; border-radius: 3px; }}
QProgressBar#竞赛进度::chunk {{ background: {色.强调}; border-radius: 3px; }}
QFrame#提醒条 {{
    background: {"rgba(245, 158, 11, 0.10)" if 暗 else "#fff6e5"};
    border: 1px solid {"rgba(245, 158, 11, 0.28)" if 暗 else "#f3dfb5"}; border-radius: 8px;
}}
QLabel#提醒文字 {{ color: {色.警告}; }}
QCheckBox#多选项 {{ padding: 0 4px; border-radius: 5px; }}
QCheckBox#多选项:hover {{ background: {色.强调浅}; color: {色.强调文字}; }}
QSplitter#运行分栏::handle:horizontal {{
    background: {色.卡片描边}; margin: 32px 4px; border-radius: 1px;
}}
QSplitter#运行分栏::handle:horizontal:hover {{ background: {色.强调}; }}
QPushButton#回到底部 {{
    padding: 0; min-height: 0; min-width: 0; border-radius: 14px;
    background: {色.强调浅}; color: {色.强调文字}; border: 1px solid {色.强调}; font-size: 17px;
}}
QPushButton#回到底部:hover {{ background: {色.强调}; color: {色.卡片}; }}
QPushButton#回到底部:disabled {{ background: transparent; color: {色.弱文字}; border-color: {色.分隔}; }}
QPushButton#分段 {{ padding: 3px 9px; border-radius: 6px; font-size: 12px; min-height: 14px; }}
QPushButton#分段:checked {{
    background: {色.强调浅}; color: {色.强调文字}; border-color: {色.强调}; font-weight: 600;
}}
QListWidget#任务列表::item {{ padding: 9px 6px; margin: 2px 0; }}
QListWidget#设置导航::item {{ padding: 7px 10px; }}
QTableWidget {{
    background: {色.卡片}; color: {色.文字}; gridline-color: {色.分隔};
    border: 1px solid {色.卡片描边}; border-radius: 8px;
}}
QTableWidget::item {{ padding: 4px 8px; border-bottom: 1px solid {色.分隔}; }}
QHeaderView::section {{
    background: {色.输入底}; color: {色.次要文字}; border: none;
    border-bottom: 1px solid {色.分隔}; padding: 6px 8px; font-weight: 600;
}}
QTableCornerButton::section {{ background: {色.输入底}; border: none; }}
QWidget#导航栏 {{ background: {色.侧栏}; border-right: 1px solid {色.分隔}; }}
QToolButton#导航钮 {{
    border: none; border-radius: 10px; background: transparent;
    color: {色.次要文字}; font-size: 12px; padding: 7px 0 5px 0;
}}
QToolButton#导航钮:hover {{ background: {浮}; color: {色.文字}; }}
QToolButton#导航钮:checked {{ background: {色.强调浅}; color: {色.强调文字}; font-weight: 600; }}
QFrame#战况卡 {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {色.强调浅}, stop:1 {色.卡片});
    border: 1px solid {色.卡片描边}; border-radius: 12px;
}}
QLabel#战况数, QLabel#资源数 {{ font-size: 20px; font-weight: 700; }}
QLabel#战况数 {{ font-size: 24px; }}
QLabel#资源增 {{ color: {色.成功}; font-size: 12px; }}
QLabel#满标签 {{
    background: {色.强调}; color: #ffffff; border-radius: 6px;
    padding: 1px 6px; font-size: 11px; font-weight: 600;
}}
QFrame#倒计时 {{ background: {色.强调浅}; border: 1px solid {色.卡片描边}; border-radius: 9px; }}
QFrame#倒计时[urgent="true"] {{ border: 1px solid {色.错误}; }}
QLabel#倒计时名 {{ font-weight: 600; }}
QLabel#倒计时数 {{ color: {色.强调文字}; font-size: 17px; font-weight: 700; }}
QLabel#倒计时数[urgent="true"] {{ color: {色.错误}; }}
QLabel#高光 {{ color: {色.强调文字}; font-weight: 600; }}
QLabel#分组标题 {{ color: {色.次要文字}; font-size: 12px; font-weight: 600; }}
QPushButton#折叠组 {{
    border: none; background: transparent; color: {色.次要文字};
    padding: 6px 2px; text-align: left; font-size: 13px;
}}
QPushButton#折叠组:hover {{ color: {色.强调文字}; }}
QPushButton#任务旁钮 {{
    text-align: left; border: none; border-radius: 8px; padding: 9px 10px;
    background: {浮}; color: {色.文字};
}}
QPushButton#任务旁钮:hover {{ background: {色.强调浅}; color: {色.强调文字}; }}
QPushButton#任务旁钮:checked {{ background: {色.强调浅}; color: {色.强调文字}; font-weight: 600; }}
QFrame#子任务块, QFrame#类别卡, QFrame#徽章卡 {{
    background: {浮}; border: 1px solid {色.分隔}; border-radius: 10px;
}}
QFrame#徽章卡[done="true"] {{ background: {色.强调浅}; border-color: {色.强调}; }}
QLabel#徽章图标 {{ font-size: 26px; }}
QFrame#回放卡 {{ background: {色.卡片}; border: 1px solid {色.卡片描边}; border-radius: 10px; }}
QFrame#回放卡:hover {{ border-color: {色.强调}; background: {色.强调浅}; }}
QLabel#回放星 {{ color: #F5A800; font-size: 20px; }}
QLabel#回放星小 {{ color: #F5A800; font-size: 13px; }}
QSlider::groove:horizontal {{ height: 5px; border-radius: 2px; background: {色.分隔}; }}
QSlider::sub-page:horizontal {{ background: {色.强调}; border-radius: 2px; }}
QSlider::handle:horizontal {{
    width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; background: {色.强调};
}}
QLabel#徽章名 {{ font-size: 13px; font-weight: 600; }}
QTabWidget::pane {{ border: none; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{
    background: transparent; color: {色.次要文字}; border: none;
    border-bottom: 2px solid transparent; padding: 6px 12px; margin-right: 4px;
}}
QTabBar::tab:hover {{ color: {色.文字}; }}
QTabBar::tab:selected {{ color: {色.强调文字}; border-bottom-color: {色.强调}; font-weight: 600; }}
"""
