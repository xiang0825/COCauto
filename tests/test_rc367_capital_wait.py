"""rc367：12/23 13:12 点进城区后过场没走完就核对标题，判失败，整个挂机停了手。"""
from types import SimpleNamespace as NS

import numpy as np
import pytest

from 任务流程.日常 import 都城捐金币 as 都


def _任务(**项):
    务, 说 = 都.都城捐金币任务.__new__(都.都城捐金币任务), []
    务.上下文 = NS(脚本延时=lambda *a: None, 页面恢复失败=False, 置脚本状态=lambda 文, *a: 说.append(文))
    务.数据库, 务.参数, 务.已进入都城, 务.已捐献 = None, {}, False, False
    务.已停止 = lambda: False
    务.可以运行 = lambda: True
    for 键, 值 in 项.items():
        setattr(务, 键, 值)
    return 务, 说


def test_过场多等几秒_等到了返回那张图():
    看 = []
    务, _ = _任务(截图=lambda: 看.append(1) or np.full((2, 2, 3), len(看), np.uint8))
    assert int(务._等到(lambda 图: 图[0, 0, 0] == 4)[0, 0, 0]) == 4 and len(看) == 4
    assert 务._等到(lambda 图: False) is None and len(看) == 10


@pytest.mark.parametrize("回得来", [True, False])
def test_没捐成_回得到主页就过一小时再试(回得来, monkeypatch):
    记, 等 = [], []
    monkeypatch.setattr(都, "都城回家", lambda 上: 回得来)
    monkeypatch.setattr(都.日常公共, "今日记录", lambda 库, 键: {})
    monkeypatch.setattr(都.日常公共, "写入任务记录", lambda 库, 键, 值: 记.append(值))
    务, _ = _任务(_流程=lambda: False, _等待=lambda 秒, 因: 等.append(秒), 已进入都城=True)
    assert 务.执行() is 回得来 and 务.上下文.页面恢复失败 is not 回得来
    assert 等 == [3600] and len(记) == 1        # rc383：回不回得到都歇一小时
