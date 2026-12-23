"""rc362：选中城墙后「（14级）」没读出来，别再直接放弃（12/23 08:02 副号：钱、工人都空着，一块没刷）。"""
from __future__ import annotations

import threading
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import numpy as np
import pytest

from 任务流程.升级城墙 import 城墙升级任务


def 框(字, x, y):
    return [[[x, y], [x + 60, y], [x + 60, y + 20], [x, y + 20]], 字, 0.95]


def 面板(标题):
    return [框(标题, 349, 387), 框("3000000", 454, 422), 框("3000000", 542, 423), 框("信息", 215, 489),
            框("选择整行", 291, 488), 框("升级更多", 375, 487), 框("升级", 474, 488), 框("升级", 560, 488)]


@pytest.fixture
def 台():
    上 = SimpleNamespace(停止事件=threading.Event(), 数据库=MagicMock(), ocr引擎=MagicMock(), 模板识别=MagicMock(),
                        op=SimpleNamespace(获取屏幕图像cv=lambda *a, **k: np.zeros((600, 800, 3), np.uint8)),
                        页面恢复失败=False, 日志=[], 脚本延时=lambda *a, **k: None, _本批禁用选择整行=True)
    上.置脚本状态 = lambda 话, *a, **k: 上.日志.append(str(话))
    任务 = 城墙升级任务(上)
    for 名, 值 in (("_等待底部操作条稳定", None), ("_候选点击后确认主世界", True), ("_自动更新最低刷墙门槛", None),
                 ("_安全关闭已确认面板", None), ("执行升级", True), ("记录城墙升级提交", None),
                 ("_尝试加选多块", None), ("_尝试选择整行升级", None)):
        setattr(任务, 名, Mock(return_value=值))
    return 上, 任务


def test_再读一次就有等级(台):
    上, 任务 = 台
    任务.执行OCR识别 = Mock(side_effect=[面板("城墙"), 面板("城墙（14级）")])
    assert 任务._升级已选中城墙(上, 12_000_000, 8_000_000) is True
    任务.执行升级.assert_called_once()
    assert "等级=14，状态=可升级" in 上.日志[-1]


def test_一直读不到等级_标题费用按钮都在就照升(台):
    上, 任务 = 台
    任务.执行OCR识别 = Mock(return_value=面板("城墙"))
    assert 任务._升级已选中城墙(上, 12_000_000, 8_000_000) is True
    assert 任务.执行OCR识别.call_count == 3 and any("没读到等级" in 话 for 话 in 上.日志)


@pytest.mark.parametrize("字", [
    [框("城墙×213", 620, 442), 框("3000000", 722, 434), 框("升级", 474, 488)],      # 只是建造菜单里的一行
    [框("城墙", 349, 387), 框("3000000", 454, 422)],                               # 没有升级按钮
    [框("城墙", 349, 120), 框("3000000", 454, 422), 框("升级", 474, 488)],           # 标题不在底部
])
def test_证据不够还是不升(台, 字):
    上, 任务 = 台
    任务.执行OCR识别 = Mock(return_value=字)
    assert 任务._升级已选中城墙(上, 12_000_000, 8_000_000) is False
    任务.执行升级.assert_not_called()


def test_钱不够照旧不升(台):
    上, 任务 = 台
    任务.执行OCR识别 = Mock(return_value=面板("城墙"))
    任务._标记资源不足并返回主世界 = Mock()
    assert 任务._升级已选中城墙(上, 1_000_000, 900_000) is False
    任务.执行升级.assert_not_called()
