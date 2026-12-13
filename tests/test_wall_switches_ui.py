"""主界面和高级设置的刷墙开关使用同一份配置。"""
import os
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from 数据库.任务数据库 import 任务数据库
from 界面.任务计划组件 import 任务计划组件
from 界面.高级设置 import 高级设置窗口


@pytest.fixture
def 页面(tmp_path):
    应用 = QApplication.instance() or QApplication([])
    数据库 = 任务数据库(str(tmp_path / "settings.db"))
    设置 = 数据库.获取设置()
    设置.是否刷主世界 = True
    设置.是否刷夜世界 = True
    数据库.保存设置(设置)
    控制器 = SimpleNamespace(
        数据库=数据库,
        获取设置=数据库.获取设置,
        保存任务设置=数据库.保存设置,
        设置已变更=lambda: None,
    )
    上下文 = SimpleNamespace(控制器=控制器, 记录操作=lambda *_: None)
    计划 = 任务计划组件(上下文)
    计划.载入()
    高级 = 高级设置窗口(上下文, 计划, "测试", lambda: None, lambda: None)
    高级.载入()
    yield 应用, 数据库, 计划, 高级
    计划.保存计时.stop()
    高级.deleteLater()
    计划.任务卡.deleteLater()
    计划.设置卡.deleteLater()
    应用.processEvents()


@pytest.mark.parametrize(
    "任务,字段",
    [("main_resource", "满仓自动顺手刷墙"), ("night_resource", "夜世界满仓自动刷墙")],
)
def test_两处开关实时同步并保存到数据库(页面, 任务, 字段):
    应用, 数据库, 计划, 高级 = 页面
    计划.选择任务(任务)
    主开关 = 计划.子表单[任务].编辑器[字段]
    高级页 = 高级.页面["adv_search"]
    高级开关 = 高级页.表单.编辑器[字段]

    assert 主开关.text() == ("满仓时顺手刷墙" if 任务 == "main_resource" else "夜世界满仓自动刷墙")
    assert not 主开关.isChecked()
    主开关.setChecked(True)
    assert 计划.保存()
    assert 高级开关.isChecked()
    assert getattr(数据库.获取设置(), 字段)

    高级开关.setChecked(False)
    assert 高级页.保存()
    assert not 计划.子表单[任务].编辑器[字段].isChecked()
    计划.载入()
    assert not 计划.子表单[任务].编辑器[字段].isChecked()
    assert not getattr(数据库.获取设置(), 字段)
    应用.processEvents()


def test_主界面保存时保留高级设置正在编辑的其他参数(页面):
    _, 数据库, 计划, 高级 = 页面
    计划.选择任务("main_resource")
    高级页 = 高级.页面["adv_search"]
    高级页.表单.编辑器["最大搜索次数"].setText("321")
    高级页._安排保存()
    计划.子表单["main_resource"].编辑器["满仓自动顺手刷墙"].setChecked(True)
    assert 计划.保存()
    assert 高级页.表单.编辑器["最大搜索次数"].text() == "321"
    assert 高级页.保存()
    设置 = 数据库.获取设置()
    assert 设置.满仓自动顺手刷墙
    assert 设置.最大搜索次数 == 321
