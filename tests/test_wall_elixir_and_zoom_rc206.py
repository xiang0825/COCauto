"""2026-12-13 03:20 实机：圣水满仓却刷不了墙，镜头反复拉近又被误判成已拉远，后面 10 个对手都认不出建筑。"""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 任务流程.升级城墙 import 城墙升级任务
from 任务流程.基础任务框架 import 任务上下文
from 模块.检测.模板匹配器 import 模板匹配引擎

图目录 = Path(__file__).parent / "fixtures"


def _文字(x1, y1, x2, y2, 文):
    return [[[x1, y1], [x2, y1], [x2, y2], [x1, y2]], 文, 0.9]


面板文字 = [
    _文字(348, 387, 441, 419, "城墙（17级）"), _文字(454, 424, 516, 441, "6000000"), _文字(541, 422, 605, 442, "6000000"),
    _文字(376, 488, 424, 511, "升级更多"), _文字(473, 488, 504, 512, "升级"), _文字(562, 489, 589, 510, "开级"),
]


def _任务和上下文():
    任务 = 城墙升级任务.__new__(城墙升级任务)
    任务.模板识别 = 模板匹配引擎(图片库路径="img")
    图 = cv2.imread(str(图目录 / "wall_panel_elixir_rc206.jpg"))
    上下文 = SimpleNamespace(
        op=SimpleNamespace(获取屏幕图像cv=lambda x1, y1, x2, y2, **_k: 图[y1:y2, x1:x2].copy()), 置脚本状态=Mock())
    return 任务, 上下文


def test_圣水的升级读成开级也认得():
    任务, 上下文 = _任务和上下文()
    结果 = 任务.识别城墙升级资源按钮(上下文, 面板文字)
    assert 结果["金币"] and 结果["圣水"]
    assert 545 <= 结果["圣水点击点"][0] <= 605 and 470 <= 结果["圣水点击点"][1] <= 520
    assert 455 <= 结果["金币点击点"][0] <= 520


def test_没读到升级两个字_看费用旁的紫色图标():
    任务, 上下文 = _任务和上下文()
    没字 = [项 for 项 in 面板文字 if 项[1] not in ("升级", "开级")]
    结果 = 任务.识别城墙升级资源按钮(上下文, 没字)
    assert 结果["圣水"] and 545 <= 结果["圣水点击点"][0] <= 605
    # 同一位置当成金币去核对，不能因为有图标就放行。
    assert 任务._核验OCR回退资源按钮(上下文, "圣水", (485, 479), (454, 424, 516, 441), 没字)[0] is False


def test_费用首位读成G():
    assert 城墙升级任务.OCR文本数字("G000000") == 6_000_000 and 城墙升级任务.OCR文本数字("G12") is None


近景 = "外围地形占比 上=0.97 左=0.94 左下=0.37 右=0.49"
正常 = "外围地形占比 上=0.25 左=0.14 左下=0.15 右=0.28"


def test_满屏树林要再捏一次():
    assert 任务上下文.外围地形过多(近景) and not 任务上下文.外围地形过多(正常)
    assert not 任务上下文.外围地形过多("外围地形占比 上=0.52 左=0.46 左下=0.18 右=0.20")


@pytest.mark.parametrize("第二次, 成功, 捏了", [("无变化", True, 2), ("正常", True, 2)])
def test_拉远时第一眼满屏树林不算数(monkeypatch, 第二次, 成功, 捏了):
    """第一次捏完是满屏树林：再捏一次，画面不变（镜头在角落）或露出整个村庄才算拉到最远。"""
    上下文 = 任务上下文.__new__(任务上下文)
    状态 = {"捏": 0}
    图 = {0: np.zeros((600, 800, 3), np.uint8), 1: np.full((600, 800, 3), 90, np.uint8)}
    图[2] = 图[1] if 第二次 == "无变化" else np.full((600, 800, 3), 200, np.uint8)
    详情 = {0: "外围地形占比 上=0.00 左=0.01 左下=0.02 右=0.02", 1: 近景, 2: 近景 if 第二次 == "无变化" else 正常}

    def 捏(次数=0):
        状态["捏"] += 1
        return True

    上下文.设备 = SimpleNamespace(游戏内拉远视距=捏)
    上下文.op = SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: 图[状态["捏"]])
    上下文.置脚本状态, 上下文.脚本延时 = Mock(), Mock()
    monkeypatch.setattr(任务上下文, "_当前帧已达最远视距", lambda *_a: False)
    monkeypatch.setattr(任务上下文, "评估拉远视距视觉效果", staticmethod(lambda 前, 后: (False, "")))
    monkeypatch.setattr(任务上下文, "评估拉远前后画面无变化", staticmethod(lambda 前, 后: (前 is 后, 1.0)))
    monkeypatch.setattr(任务上下文, "评估最远视距外围地形", classmethod(
        lambda cls, 图像: (状态["捏"] > 0 and 图像 is not 图[0], 详情[next(键 for 键, 值 in 图.items() if 值 is 图像)])))
    assert 上下文.游戏内拉远视距(次数=3) is 成功 and 状态["捏"] == 捏了
