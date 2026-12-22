"""rc360：右上红色的东西要真的是「×」字形才点；以前屋顶、墓碑也算。"""
from pathlib import Path

import cv2
import numpy as np
import pytest

from 任务流程.基础任务框架 import 任务上下文
from 模块.检测.关闭X import 关闭X分数, 像关闭X

夹具 = Path(__file__).resolve().parent / "fixtures"


def 读(名):
    图 = cv2.imdecode(np.fromfile(str(夹具 / 名), np.uint8), 1)
    return 图 if 图.shape[:2] == (600, 800) else cv2.resize(图, (800, 600))


@pytest.mark.parametrize("名,点", [
    ("rc246/大守护者升级确认窗.png", (707, 51)),
    ("rc241/每日奖励已领完.png", (673, 90)),
    ("rc284/铸币坊_可收集.png", (725, 85)),
    ("rc337/商店特惠页.png", (766, 47)),
    ("rc347/我的军队页.png", (770, 56)),
    ("rc292/背包.png", (757, 80)),
])
def test_各种窗的真X都认得(名, 点):
    图 = 读(名)
    assert 关闭X分数(图, *点) > 0.9
    认 = 任务上下文._检测主世界活动弹窗关闭点(图)
    assert 认 and abs(认[0] - 点[0]) <= 3 and abs(认[1] - 点[1]) <= 3
    宽图 = cv2.resize(图, (1280, 720))
    assert 像关闭X(宽图, 点[0] * 1.6, 点[1] * 1.2)


def test_红屋顶带白点不当X():
    图 = np.full((600, 800, 3), (55, 115, 60), np.uint8)
    cv2.rectangle(图, (80, 60), (720, 570), (140, 150, 145), -1)
    cv2.fillPoly(图, [np.array([(655, 100), (672, 66), (690, 100)])], (30, 40, 210))
    cv2.circle(图, (672, 88), 4, (240, 240, 240), -1)
    assert 任务上下文._检测主世界活动弹窗关闭点(图) is None
