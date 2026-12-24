"""rc373：新活动的介绍窗只有一颗「继续」、没有红叉，关到主页时要点得掉；不玩那个活动。"""
from pathlib import Path
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

from 任务流程.日常 import 每日领取 as 领, 面板工具
from 模块.检测.OCR识别器 import 安全OCR引擎

图 = cv2.imdecode(np.fromfile(str(Path(__file__).parent / "fixtures/rc373/活动介绍窗_只有继续.jpg"), np.uint8), 1)
字 = [("掌控英雄：冬日猎场", (400, 128)), ("通过点击来控制英雄。", (250, 360)), ("继续", (400, 455))]


def test_真图上认得出继续():
    文字们 = 领._读文字(NS(获取OCR引擎=安全OCR引擎), 图, (100, 80, 700, 580))
    点 = 领.介绍窗的继续(图, 文字们)
    assert 点 is not None and abs(点[0] - 400) <= 8 and abs(点[1] - 455) <= 8


@pytest.mark.parametrize("多出来的", ["继续需要50宝石", "MYR 4.90", "请重新登录", "连接中断", "购买通行证"])
def test_窗里提到钱账号断线_不点(多出来的):
    assert 领.介绍窗的继续(图, 字) == (400, 455)
    assert 领.介绍窗的继续(图, 字 + [(多出来的, (400, 300))]) is None


def test_不是绿按钮_按钮上有数字_有两颗_都不点():
    assert 领.介绍窗的继续(np.zeros_like(图), 字) is None
    assert 领.介绍窗的继续(图, 字 + [("50", (430, 455))]) is None
    assert 领.介绍窗的继续(图, 字 + [("继续", (300, 455))]) is None


def test_关到主页会点掉它(monkeypatch):
    步 = []
    画 = ["介绍", "窗", "主页"]
    monkeypatch.setattr(面板工具, "截图", lambda 上下文: 图)
    monkeypatch.setattr(面板工具, "是主世界主页", lambda 上下文, 图像: 画[0] == "主页")
    monkeypatch.setattr(面板工具, "读文字", lambda 上下文, 图像, 区: 字 if 画[0] == "介绍" and 区[0] == 100 else [])
    monkeypatch.setattr(面板工具, "找红叉", lambda 图像: (701, 64) if 画[0] == "窗" else None)
    monkeypatch.setattr(面板工具, "_找部落聊天收起按钮", lambda 图像: None)
    monkeypatch.setattr(面板工具, "点击并等待", lambda 上下文, 点, 等=0: (步.append(点), 画.pop(0)))
    assert 领.关到主页(NS()) and 步 == [(400, 455), (701, 64)]
