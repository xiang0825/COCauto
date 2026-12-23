"""rc373：刚进夜世界镜头近，认不出时光钟楼；先拉远再找，别直接放弃 3 小时（12/23 19:26）。"""
from pathlib import Path
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

from 任务流程.夜世界 import 钟楼加速 as 钟
from 任务流程.夜世界.夜世界发育 import 夜世界发育任务

远 = cv2.imdecode(np.fromfile(str(Path(__file__).parent / "fixtures/rc371/夜世界_钟楼冷却中.png"), np.uint8), 1)
近 = cv2.resize(远[120:570, 200:800], (800, 600))


@pytest.fixture
def 任务(tmp_path, monkeypatch):
    monkeypatch.setattr(钟, "_自己的样子", lambda: tmp_path / "没有.png")
    任 = 夜世界发育任务.__new__(夜世界发育任务)
    任.画面, 任.点过, 任.拉过 = 近, [], []
    任.上下文 = NS(游戏内拉远视距=lambda 次数=5: 任.拉过.append(次数) or setattr(任, "画面", 远))
    monkeypatch.setattr(钟, "_截图", lambda 上下文: 任.画面)
    任._点一下 = lambda 点, 等=0: 任.点过.append(点) or True
    任._读面板 = lambda 区=None: (任.画面, [("时光钟楼（6级）", (400, 420))])
    任._记钟楼 = lambda **改: None
    return 任


def test_镜头近认不出_拉远再找(任务):
    assert 钟.找钟楼(近) is None
    assert 任务._选中时光钟楼({}) and 任务.拉过 == [5]
    x, y = 任务.点过[0]
    assert abs(x - 630) <= 4 and abs(y - 388) <= 4


@pytest.mark.parametrize("画面, 气泡", [(远, None), (近, (300, 200))])
def test_已经看得到就不再拉(任务, 画面, 气泡):
    任务.画面 = 画面
    assert 任务._选中时光钟楼({}, 气泡) and 任务.拉过 == []


# rc379：镜头停在第二块地（奥仔前哨），钟楼不在画面里：先切回第一块地
@pytest.mark.parametrize("结果, 找到", [("成功", True), ("中止", False), ("", False)])
def test_停在第二块地_先切回来再找(任务, monkeypatch, 结果, 找到):
    from 任务流程.世界跳转.到主世界任务 import 到主世界任务 as 导航

    山洞 = np.full((600, 800, 3), (120, 90, 70), np.uint8)
    任务.画面, 任务.上下文.游戏内拉远视距 = 山洞, lambda 次数=5: None
    monkeypatch.setattr(导航, "__init__", lambda 自, 上下文: None)
    monkeypatch.setattr(导航, "_是否处于夜世界二阶段", lambda 自, 图: 图 is 山洞 and 结果 != "")
    monkeypatch.setattr(导航, "_尝试从夜世界二阶段切回一阶段",
                        lambda 自, 上下文, 图: (结果 == "成功" and setattr(任务, "画面", 远)) or 结果)
    开菜单 = []
    任务._公共_打开建造菜单并切换标签 = lambda *a, **k: 开菜单.append(1) or (False, [])
    assert 任务._选中时光钟楼({}) is 找到
    assert len(开菜单) == (1 if 结果 == "" else 0)
