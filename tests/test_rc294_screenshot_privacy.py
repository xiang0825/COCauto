"""rc294：准备提交的截图里，放名字的位置还读得出字就拦下（用户 12/18：公开仓库不得有玩家名、部落名）。"""
import importlib.util
from pathlib import Path

import cv2
import numpy as np
import pytest

from 模块.检测.OCR识别器 import 安全OCR引擎

根 = Path(__file__).resolve().parents[1]
规格 = importlib.util.spec_from_file_location("检查截图隐私", 根 / "scripts" / "检查截图隐私.py")
查 = importlib.util.module_from_spec(规格)
规格.loader.exec_module(查)
引擎 = 安全OCR引擎()


def _主页():
    图 = cv2.imdecode(np.fromfile(str(根 / "tests/fixtures/rc289/主页_拖回以后.png"), np.uint8), 1)
    return cv2.resize(图, (800, 600))


@pytest.mark.parametrize("位置,点", [("主页左上", (74, 64)), ("敌方左上", (44, 26)), ("夜世界右上", (655, 50))])
def test_读得出名字就报(位置, 点):
    图 = _主页()
    cv2.rectangle(图, (点[0] - 4, 点[1] - 16), (点[0] + 96, 点[1] + 8), (40, 60, 40), -1)
    cv2.putText(图, "PlayerOne", 点, cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)
    assert 位置 in 查.可疑位置(图, 引擎)


def test_打过码和界面文字不报():
    assert 查.可疑位置(_主页(), 引擎) == []
    for 名 in ("rc290/排位军队页_两个王.png", "rc292/背包.png", "clan_games_panel_sc.png"):
        图 = cv2.imdecode(np.fromfile(str(根 / "tests/fixtures" / 名), np.uint8), 1)
        assert 查.可疑位置(图, 引擎) == [], 名


def test_小图不查():
    assert 查.可疑位置(np.zeros((100, 400, 3), np.uint8), 引擎) == []
