"""rc275：目标英雄都在「进行中」区（正在升级）时不再往下翻英雄列表（12/18 10:31 白翻 7 屏约 40 秒）。"""
from types import SimpleNamespace
from unittest.mock import Mock

from 任务流程.建筑升级.寻找建筑 import 寻找建筑


def _框(y, 文):
    return ([[10, y], [90, y], [90, y + 18], [10, y + 18]], 文, 0.99)


def _任务(ocr):
    任务 = 寻找建筑.__new__(寻找建筑)
    任务.上下文 = SimpleNamespace(点击=Mock(return_value=True), 脚本延时=Mock(), 置脚本状态=Mock())
    任务.执行OCR识别 = Mock(return_value=ocr)
    任务._英雄殿堂已打开 = Mock(return_value=True)
    任务._滑动英雄殿堂 = Mock(return_value=True)
    任务.关闭建筑页面 = Mock(return_value=True)
    任务.检查升级条件 = Mock(return_value=False)
    任务.选中建筑 = Mock(return_value=True)
    return 任务


进行中页 = [
    _框(20, "建筑和英雄"),
    _框(60, "飞盾战神"), _框(60, "3小时9分钟"),
    _框(100, "写箭女皇"), _框(100, "9小时56分钟"),
    _框(180, "建议升级"),
    _框(220, "亡灵王子"),
]


def test_目标英雄都在升级中_不往下翻():
    任务 = _任务(进行中页)
    assert 任务._寻找指定英雄(["飞盾战神", "弓箭女皇"]) is False
    任务._滑动英雄殿堂.assert_not_called()
    任务.选中建筑.assert_not_called()
    日志 = " ".join(str(c.args[0]) for c in 任务.上下文.置脚本状态.call_args_list)
    assert "不再往下翻" in 日志


def test_还有目标没在进行中区看到_照旧往下翻():
    任务 = _任务(进行中页)
    任务._寻找指定英雄(["飞盾战神", "大守护者"])
    assert 任务._滑动英雄殿堂.call_count >= 1


def test_目标在建议区但资源不够_照旧往下翻():
    页 = [_框(20, "建议升级"), _框(60, "飞盾战神"), _框(100, "弓箭女皇")]
    任务 = _任务(页)
    任务._寻找指定英雄(["飞盾战神", "弓箭女皇"])
    assert 任务._滑动英雄殿堂.call_count >= 1


def test_没看到建议升级标题_不判升级中():
    任务 = _任务([_框(60, "飞盾战神"), _框(100, "弓箭女皇")])
    assert 任务._升级中的目标英雄(任务.执行OCR识别(), ["飞盾战神", "弓箭女皇"]) == set()
