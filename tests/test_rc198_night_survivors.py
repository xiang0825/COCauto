"""夜世界第二场：第一场存活的兵（蓝底小血条卡）必须重新放，且计入用完率。"""
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from 任务流程.夜世界.夜世界打鱼.下兵 import 下兵

样本目录 = Path(__file__).parent / "fixtures"


def _画面(名称):
    图 = np.zeros((600, 800, 3), np.uint8)
    图[470:] = cv2.imread(str(样本目录 / f"{名称}.png"))
    return 图


@pytest.mark.parametrize("名称,应可放", [
    ("night_stage2_start_rc198", {152, 214, 341, 468}),  # 皮卡×2、女巫×2 存活（援军正在弹出）
    ("night_stage2_survivors_rc198", {152, 214}),        # 女巫已下场，皮卡仍没放
    ("night_stage1_deployed_rc198", set()),              # 第一场全部已下场，空槽不误报
])
def test_存活待重下的兵卡识别为可放(名称, 应可放):
    识别 = {x for x, _ in 下兵.识别彩色兵卡(_画面(名称))}
    assert 识别 - {531, 592} == 应可放


def test_放出后不再算可用():
    任务 = 下兵.__new__(下兵)
    图 = _画面("night_stage2_survivors_rc198")
    assert [任务._兵卡仍可用(图, x) for x in (152, 214, 278, 341, 404, 468, 531, 592)] == [
        True, True, False, False, False, False, False, False,
    ]


def _打完第一场():
    任务 = 下兵.__new__(下兵)
    任务.上下文 = SimpleNamespace()
    任务.第二场 = False
    任务._重置夜世界本场投放记录()
    槽 = [(x, 520) for x in (152, 214, 278, 341, 404, 468)]
    任务._记录夜世界兵栏(槽)
    for x, _ in 槽:
        任务._累计夜世界投放(6, 已用完=True, 槽位x=x)
    任务.第二场 = True
    return 任务


def test_存活兵没重新放出就不能算百分百():
    任务 = _打完第一场()
    任务._记录夜世界兵栏([(152, 520), (214, 520), (531, 520), (592, 520)])
    for x in (531, 592):
        任务._累计夜世界投放(6, 已用完=True, 槽位x=x)
    记录 = 任务._夜世界本场兵栏()
    assert (记录["已用完兵卡数"], 记录["兵卡数"]) == (8, 10)
    for x in (152, 214):
        任务._累计夜世界投放(6, 已用完=True, 槽位x=x)
    assert (记录["已用完兵卡数"], 记录["兵卡数"]) == (10, 10)
