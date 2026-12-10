"""HONOR HEY-W09 平板（2000×1200，比 16:9 窄）夜世界主页：登录确认线 0.50 以上。"""
from pathlib import Path

import cv2
import numpy as np
import pytest

from 模块 import 画面几何
from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 页面识别器

样本 = Path(__file__).parent / "fixtures" / "real_phone_5x3" / "home_night_hey_2000x1200.jpg"
图片库 = Path(__file__).resolve().parents[1] / "img"


@pytest.fixture(autouse=True)
def _清理尺寸():
    yield
    画面几何.清除设备尺寸()


def test_平板夜世界主页默认映射下达到登录确认线():
    原图 = cv2.imdecode(np.fromfile(str(样本), dtype=np.uint8), cv2.IMREAD_COLOR)
    映射 = 画面几何.计算原生画面映射(原图.shape[1], 原图.shape[0])
    虚拟 = 映射.合成虚拟画面(原图)
    画面几何.记录设备尺寸(虚拟.shape[1], 虚拟.shape[0])
    画布 = cv2.resize(虚拟, (800, 600), interpolation=cv2.INTER_AREA)
    结果 = 页面识别器(模板匹配引擎(图片库路径=str(图片库))).识别(画布)
    assert 结果.页面 == "夜世界主页"
    assert 结果.世界 == "夜世界"
    assert 结果.可信度 >= 0.60
    assert "夜世界战斗入口双锚点" in 结果.依据


def test_平板断线弹窗默认映射下可识别():
    from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务

    原图 = cv2.imdecode(
        np.fromfile(str(样本.with_name("idle_disconnect_hey_2000x1200.jpg")), dtype=np.uint8),
        cv2.IMREAD_COLOR,
    )
    映射 = 画面几何.计算原生画面映射(原图.shape[1], 原图.shape[0])
    虚拟 = 映射.合成虚拟画面(原图)
    画面几何.记录设备尺寸(虚拟.shape[1], 虚拟.shape[0])
    画布 = cv2.resize(虚拟, (800, 600), interpolation=cv2.INTER_AREA)
    命中, _ = 检测游戏登录状态任务._检测断线弹窗(画布)
    assert 命中
    assert 页面识别器(模板匹配引擎(图片库路径=str(图片库))).识别(画布).页面 == "断线弹窗"
