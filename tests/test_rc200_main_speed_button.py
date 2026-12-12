"""主世界剩约 1 分钟时把游戏自带倍速按钮切到 4x。"""
from pathlib import Path
from types import SimpleNamespace

import cv2
import pytest

from 任务流程.主世界打鱼.等待战斗结束并回营 import 等待战斗结束并回营任务 as 等待任务
from 模块.检测.OCR识别器 import 安全OCR引擎

样本 = Path(__file__).parent / "fixtures"


def _图(名):
    return cv2.imread(str(样本 / f"{名}.jpg"))


def _任务(档位):
    任务 = 等待任务.__new__(等待任务)
    点击 = []
    任务.上下文 = SimpleNamespace(
        点击已确认安全按钮=lambda x, y: 点击.append((x, y)) or True, 置脚本状态=lambda *_a: None,
    )
    任务.倍速点击最小间隔秒 = 0.0
    序列 = iter(档位)
    任务._读取倍速档位 = lambda: next(序列)
    return 任务, 点击


def test_按钮识别():
    assert 等待任务.倍速按钮可见(_图("main_speed_1x_rc200"))
    assert not 等待任务.倍速按钮可见(_图("main_speed_none_rc200"))


def test_真实按钮能读出1x():
    x0, y0, x1, y1 = 等待任务.倍速按钮区域
    任务 = 等待任务.__new__(等待任务)
    任务.执行OCR识别 = lambda _区域: 安全OCR引擎()(_图("main_speed_1x_rc200")[y0:y1, x0:x1])[0]
    assert 任务._读取倍速档位() == 1


def test_从1x点到4x后不再点():
    任务, 点击 = _任务([1, 2, 4])
    帧 = _图("main_speed_1x_rc200")
    for _ in range(5):
        任务._尝试切换四倍速(帧)
    assert 点击 == [(767, 294)] * 2


@pytest.mark.parametrize("名,档位", [("main_speed_none_rc200", [1]), ("main_speed_1x_rc200", [None])])
def test_没有按钮或读不出倍速就不点(名, 档位):
    任务, 点击 = _任务(档位)
    任务._尝试切换四倍速(_图(名))
    assert 点击 == []
