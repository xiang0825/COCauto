"""列表刷新保留原有 QListWidgetItem，避免辅助功能读取时触发删除。"""
import os
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from 界面.页面_设备连接 import 设备连接页


@pytest.fixture
def 应用():
    return QApplication.instance() or QApplication([])


def _可见项(列表):
    return [列表.item(行) for 行 in range(列表.count()) if not 列表.item(行).isHidden()]


def test_设备检测刷新隐藏旧结果且没有删除行(应用):
    上下文 = SimpleNamespace(控制器=SimpleNamespace(数据库=Mock()), 记录操作=Mock())
    页 = 设备连接页(上下文)
    页._保存检测 = Mock()
    页._后台 = Mock()
    删行 = []
    页.结果列表.model().rowsRemoved.connect(lambda *_: 删行.append(True))

    def 条目(名称, 推荐=False):
        return SimpleNamespace(
            显示文本=名称, 说明="模拟设备", 推荐=推荐,
            设备=SimpleNamespace(显示文本=名称),
        )

    甲, 乙 = 条目("甲", True), 条目("乙")
    页._检测完成(SimpleNamespace(adb路径="", 日志=[], 条目=[甲, 乙], 推荐=甲))
    assert 页.结果列表.currentItem().data(Qt.UserRole + 1) is 甲
    assert 页.使用按钮.isEnabled()
    页.一键检测()
    assert not _可见项(页.结果列表)
    assert 页.结果列表.currentItem() is None
    assert not 页.使用按钮.isEnabled()
    丙 = 条目("丙", True)
    页._检测完成(SimpleNamespace(adb路径="", 日志=[], 条目=[丙], 推荐=丙))
    assert [项.text() for 项 in _可见项(页.结果列表)] == ["丙"]
    assert 页.结果列表.currentItem().data(Qt.UserRole + 1) is 丙
    assert not 删行
    页.deleteLater()
