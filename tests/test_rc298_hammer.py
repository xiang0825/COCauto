"""rc298：有空闲工人时自动用建筑之锤。截图是 12/19 01:36 实机。"""
import time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 任务流程.日常 import 建筑之锤 as 锤, 日常公共
from 数据库.任务数据库 import 任务数据库
from 模块 import 账号模式

夹具 = Path(__file__).parent / "fixtures" / "rc298"


@pytest.fixture(scope="module")
def 读():
    from 任务流程.日常.战斗糕点 import _读文字
    from 模块.检测.OCR识别器.rapidocr_onnxruntime import RapidOCR

    引擎 = RapidOCR()
    ctx = NS(获取OCR引擎=lambda: 引擎, op=NS(_原始截图缓存=None))

    def 看(名):
        图 = cv2.imdecode(np.fromfile(夹具 / f"{名}.jpg", np.uint8), 1)
        return 图, _读文字(ctx, 图, 锤.全屏)

    return 看


def test_升级窗里认出锤子按钮和工期(读):
    图, 字 = 读("升级窗_英雄殿堂有锤子")
    assert 锤.锤子按钮(图, 字, "英雄殿堂") == (433, 520)
    assert 锤.锤子按钮(图, 字, "兵营") is None
    assert 锤.工期秒(字) == 3 * 86400 + 12 * 3600
    灰 = 图.copy()
    灰[487:560, 378:490] = 90                    # 没有锤子时这里不是蓝色按钮
    assert 锤.锤子按钮(灰, 字, "英雄殿堂") is None


def test_确认窗只认锤子_要宝石的绝不点(读):
    图, 字 = 读("锤子确认窗")
    assert 锤.确认窗对得上(图, 字, "英雄殿堂")
    assert not 锤.确认窗对得上(图, 字, "兵营")
    图, 字 = 读("工人全忙要宝石")
    assert not 锤.确认窗对得上(图, 字, "英雄殿堂")


@pytest.fixture
def 环境(tmp_path, monkeypatch):
    from 任务流程.建筑升级.更新工人状态 import 更新工人状态任务

    库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    库.更新状态("工人状态", {"空闲工人": 1, "工人总数": 5, "更新时间": time.time()})
    monkeypatch.setattr(更新工人状态任务, "执行", lambda self: True)
    monkeypatch.setattr("任务流程.日常.每日领取.关到主页", Mock(return_value=True))
    ctx = NS(数据库=库, 账号模式=账号模式.新手号, 置脚本状态=Mock())
    return ctx, 库


def test_先英雄殿堂_没有再看方案里工期长的(环境, monkeypatch):
    ctx, 库 = 环境
    试过 = []
    monkeypatch.setattr(锤, "_对一座用", lambda c, 目标, 长: 试过.append((目标, 长)) or (
        "没找到能升的" if 目标 == ["英雄殿堂"] else "用在兵营"))
    assert 锤.有空就用(ctx, ["兵营", "英雄殿堂", "训练营"]) == "用在兵营"
    assert 试过 == [(["英雄殿堂"], False), (["兵营", "训练营"], True)]
    assert 锤.有空就用(ctx, ["兵营"]) == ""           # 冷却里不再试


@pytest.mark.parametrize("空闲,模式", [(0, 账号模式.新手号), (1, 账号模式.大号)])
def test_没空闲工人或大号都不碰(环境, monkeypatch, 空闲, 模式):
    ctx, 库 = 环境
    库.更新状态("工人状态", {"空闲工人": 空闲, "工人总数": 5, "更新时间": time.time()})
    ctx.账号模式 = 模式
    monkeypatch.setattr(锤, "_对一座用", Mock(side_effect=AssertionError("不该动")))
    assert 锤.有空就用(ctx, ["兵营"]) == ""


def test_没有锤子一天后再看(环境, monkeypatch):
    ctx, 库 = 环境
    monkeypatch.setattr(锤, "_对一座用", lambda *a: "没有锤子")
    锤.有空就用(ctx, [])
    assert 日常公共.冷却剩余秒(日常公共.读取任务记录(库, 锤.任务键)) > 23 * 3600


def test_点完弹出要宝石的窗_只点红叉(monkeypatch):
    页 = iter([
        (np.zeros((600, 800, 3), np.uint8), []),
        (np.zeros((600, 800, 3), np.uint8), []),
        (np.zeros((600, 800, 3), np.uint8), [("所有建筑工人都很忙！", (396, 190)), ("16", (390, 378))]),
    ])
    monkeypatch.setattr(锤, "_读", lambda c: next(页))
    monkeypatch.setattr(锤, "锤子按钮", lambda *a: (433, 520))
    monkeypatch.setattr(锤, "确认窗对得上", lambda *a: True)
    import importlib

    monkeypatch.setattr(importlib.import_module("任务流程.建筑升级.寻找建筑"), "寻找建筑",
                        lambda *a, **k: NS(执行=lambda: True, 当前建筑="英雄殿堂"))
    ctx = NS(点击已确认安全按钮=Mock(return_value=True), 脚本延时=Mock())
    assert 锤._对一座用(ctx, ["英雄殿堂"], False) == "工人全忙"
    assert [调.args for 调 in ctx.点击已确认安全按钮.call_args_list] == [(433, 520), 锤.确认按钮坐标, 锤.确认窗关闭坐标]
