"""rc371：夜世界两样一直做不成的——特斯拉电磁塔摆不出、钟楼药水用不掉（2026-12-23 18:17～18:20 副号实机查明）。"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

from 任务流程.夜世界 import 摆放新建筑, 钟楼加速 as 钟
from 任务流程.夜世界.夜世界发育 import 夜世界发育任务
from 任务流程.日常 import 日常公共
from 数据库.任务数据库 import 任务数据库

夹 = Path(__file__).parent / "fixtures"


def _图(名):
    return cv2.imdecode(np.fromfile(str(夹 / 名), np.uint8), cv2.IMREAD_COLOR)


# ------------------------------------------------------------ 红叉贴着红灯
def test_红叉跟塔顶红灯连成一片也认得出():
    图 = _图("rc371/摆放_特斯拉贴着红灯.png")
    叉, 勾 = 摆放新建筑.找摆放按钮(图)
    assert abs(叉[0] - 277) <= 2 and abs(勾[0] - 305) <= 2 and 叉[1] == 勾[1]


def test_绿勾灰了还是不认():
    图 = _图("rc371/摆放_特斯拉贴着红灯.png")
    块 = 图[250:278, 294:316]
    图[250:278, 294:316] = cv2.cvtColor(cv2.cvtColor(块, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
    assert 摆放新建筑.找摆放按钮(图) is None


def test_绿按钮左边是整片红的_不当成红叉():
    图 = np.full((600, 800, 3), (96, 104, 40), np.uint8)
    图[250:300, 200:290] = (20, 20, 220)                       # 一整片红横幅
    图[262:272, 268:276] = 255
    图[253:275, 297:314] = (40, 200, 90)
    图[260:268, 302:308] = 255
    assert 摆放新建筑.找摆放按钮(图) is None


# ------------------------------------------------------------ 钟楼按样子找
def test_没有气泡也找得到钟楼(tmp_path, monkeypatch):
    monkeypatch.setattr(钟, "_自己的样子", lambda: tmp_path / "没有.png")
    点 = 钟.找钟楼(_图("rc371/夜世界_钟楼冷却中.png"))
    assert abs(点[0] - 630) <= 4 and abs(点[1] - 388) <= 4
    assert 钟.找钟楼(_图("rc371/摆放_特斯拉贴着红灯.png")) is None      # 第二个营地没有钟楼
    assert 钟.找钟楼(np.zeros((60, 80, 3), np.uint8)) is None


@pytest.mark.parametrize("内容", [b"", b"\x00\x01"])
def test_存坏了的样子不影响(tmp_path, monkeypatch, 内容):
    (tmp_path / "坏.png").write_bytes(内容)
    monkeypatch.setattr(钟, "_自己的样子", lambda: tmp_path / "坏.png")
    assert 钟.找钟楼(_图("rc371/夜世界_钟楼冷却中.png")) is not None


def test_别的等级_点中过一次就学会(tmp_path, monkeypatch):
    文件 = tmp_path / "钟楼样子" / "default.png"
    monkeypatch.setattr(钟, "_自己的样子", lambda: 文件)
    图 = _图("rc371/夜世界_钟楼冷却中.png")
    图[363:413, 607:653] = 图[363:413, 607:653][::-1]            # 换成没见过的样子
    monkeypatch.setattr(钟, "_截图", lambda 上下文: 图)
    assert 钟.找钟楼(图) is None
    任务 = 夜世界发育任务.__new__(夜世界发育任务)
    任务.上下文, 任务._钟楼点 = NS(), (630, 388)
    任务._记样子()
    assert 文件.is_file() and 钟.找钟楼(图) == (630, 388)


def test_想用药水却找不到钟楼_要写日志(tmp_path):
    库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    话 = []
    任务 = 夜世界发育任务.__new__(夜世界发育任务)
    任务.数据库, 任务.上下文 = 库, NS(置脚本状态=lambda 文, *a, **k: 话.append(文))
    任务._选中时光钟楼 = lambda 记录, 气泡=None: False
    assert 任务._用钟楼药水({}, 1000.0) is False
    assert "没在画面上找到时光钟楼" in 话[0]
    assert 日常公共.读取任务记录(库, 钟.钟楼任务键)["药水下次"] == 1000.0 + 钟.失败间隔秒
