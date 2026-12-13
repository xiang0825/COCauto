"""列表刷新保留原有 QListWidgetItem，避免辅助功能读取时触发删除。"""
import os
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from 界面.小工具 import 兵种搭配页
from 界面.方案A部件 import 预设窗口
from 界面.页面_设备连接 import 设备连接页


@pytest.fixture
def 应用():
    return QApplication.instance() or QApplication([])


def _可见项(列表):
    return [列表.item(行) for 行 in range(列表.count()) if not 列表.item(行).isHidden()]


def test_兵种列表高低等级切换不会删除行(应用):
    页 = 兵种搭配页()
    删行 = []
    页.列表.model().rowsRemoved.connect(lambda *_: 删行.append(True))
    高本数量 = len(_可见项(页.列表))
    页.等级.setCurrentIndex(0)
    低本 = _可见项(页.列表)
    assert 0 < len(低本) < 高本数量
    assert 页.列表.currentItem() is 低本[0]
    assert 页.说明.text()
    页.列表.setCurrentRow(高本数量 - 1)
    assert not 页.说明.text()
    页.等级.setCurrentIndex(页.等级.count() - 1)
    assert len(_可见项(页.列表)) == 高本数量
    assert 页.说明.text()
    assert not 删行
    页.deleteLater()


def test_方案列表刷新选中和空列表不会删除行(应用):
    with patch.object(预设窗口, "载入"), patch.object(预设窗口, "_预览") as 预览:
        窗 = 预设窗口(None, lambda: None, lambda _: None)
        删行 = []
        窗.列表.model().rowsRemoved.connect(lambda *_: 删行.append(True))
        方案 = lambda 名: SimpleNamespace(名称=名, 内置=False, 说明=名)
        窗._填充列表([方案("甲"), 方案("乙"), 方案("丙")], "乙")
        assert 窗.当前方案名 == "乙"
        窗._填充列表([方案("丙")], "乙")
        assert 窗.当前方案名 == "丙"
        assert [项.text() for 项 in _可见项(窗.列表)] == ["丙"]
        窗._填充列表([], None)
        assert 窗.当前方案名 is None
        assert not _可见项(窗.列表)
        窗._填充列表([方案("甲"), 方案("乙")], "乙")
        assert 窗.当前方案名 == "乙"
        assert 预览.call_count == 4
        assert not 删行
        窗.deleteLater()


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
