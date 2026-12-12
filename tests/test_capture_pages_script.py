"""页面采集脚本：停稳的新页面才存，且脚本里没有任何点击命令。"""
import importlib.util
from pathlib import Path

import numpy as np

路径 = Path(__file__).parents[1] / "scripts" / "采集功能页面.py"
规格 = importlib.util.spec_from_file_location("采集功能页面", 路径)
采集 = importlib.util.module_from_spec(规格)
规格.loader.exec_module(采集)


def _页(亮度):
    return np.full((720, 1280, 3), 亮度, np.uint8)


def test_停稳的新页面只存一次():
    筛选 = 采集.页面筛选()
    结果 = [筛选.要保存(_页(值)) for 值 in (10, 10, 11, 90, 90, 10, 10)]
    assert 结果 == [False, True, False, False, True, False, False]


def test_脚本只截图不点击():
    文 = 路径.read_text(encoding="utf-8")
    assert all(词 not in 文 for 词 in ('"input"', "input tap", "swipe", '"am"', "keyevent"))


def test_程序在运行时拒绝采集(monkeypatch):
    monkeypatch.setattr(采集, "COCauto在运行", lambda: True)
    monkeypatch.setattr(采集, "截图", lambda: 1 / 0)
    assert 采集.主程序(1) == 1
