"""rc365：低本的防空火箭也认得（9、10、12、13 本），改装过的三管迫击炮不当成防空。"""
from pathlib import Path

import cv2
import pytest

from 模块.检测 import 防空识别

目录 = Path(__file__).resolve().parents[1]
模板 = 目录 / "img" / "防空火箭"


def _图(名):
    return cv2.imread(str(目录 / "tests" / "fixtures" / "air_defense" / f"{名}.png"))


def test_四种低本外观都认得_几本也对():
    图 = _图("低本外观")
    assert {(x, y) for x, y, _ in 防空识别.查找防空火箭(图, 模板)} == {(260, 200), (520, 200), (260, 360), (520, 360)}
    assert sorted(防空识别.防空几本(图, 模板)) == [9, 10, 12, 13]
    assert all(防空识别.防空仍在(图, 模板, 点) for 点 in [(260, 200), (520, 200), (260, 360), (520, 360)])


@pytest.mark.parametrize("几本,几座", [(16, 0), (14, 1), (13, 2), (10, 4)])
def test_低本防空对高本号不算高级(几本, 几座):
    assert 防空识别.高级防空数(_图("低本外观"), 模板, 几本=几本) == 几座


def test_三管迫击炮不当成防空():
    assert 防空识别.查找防空火箭(_图("三管迫击炮"), 模板) == []


def test_每张模板都写了几本_一本一种():
    assert {文件.stem for 文件 in 模板.glob("*.png")} == set(防空识别.外观本)
    assert sorted(防空识别.外观本.values()) == list(range(9, 20))
