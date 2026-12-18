"""rc276：任务入口的残留英雄殿堂检查只读 1 帧；主页确认慢时记分段耗时。"""
from types import SimpleNamespace
from unittest.mock import Mock

from 任务流程.建筑升级.升级英雄 import 升级英雄任务
from 线程 import 自动化机器人 as 机器人模块


def _英雄任务(ocr结果):
    任务 = 升级英雄任务.__new__(升级英雄任务)
    任务.上下文 = SimpleNamespace(脚本延时=Mock())
    任务.执行OCR识别 = Mock(return_value=ocr结果)
    return 任务


def test_入口检查只读一帧():
    任务 = _英雄任务([([[0, 0], [1, 0], [1, 1], [0, 1]], "12376227", 0.99)])
    assert 任务._英雄殿堂文本仍在(最多尝试=1) is False
    assert 任务.执行OCR识别.call_count == 1
    任务.上下文.脚本延时.assert_not_called()


def test_关详情后仍读三帧():
    任务 = _英雄任务([])
    assert 任务._英雄殿堂文本仍在() is False
    assert 任务.执行OCR识别.call_count == 3


def test_看到列表就算还在():
    任务 = _英雄任务([
        ([[0, 0], [1, 0], [1, 1], [0, 1]], "建筑和英雄", 0.99),
        ([[0, 2], [1, 2], [1, 3], [0, 3]], "建议升级", 0.99),
    ])
    assert 任务._英雄殿堂文本仍在(最多尝试=1) is True


def test_分段计时说明():
    计时 = 机器人模块._分段计时()
    计时.记("世界识别")
    说明 = 计时.说明()
    assert 说明.endswith("）") and "秒（" in 说明
