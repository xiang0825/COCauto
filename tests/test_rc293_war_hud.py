"""rc293：看主页左侧图标就知道是不是部落战期间，期间照样留够英雄（只看不点）。"""
import time
from pathlib import Path
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

from 任务流程.日常 import 日常公共
from 数据库.任务数据库 import 任务数据库
from 模块 import 英雄保留, 部落战倒计时 as 战
from 模块.检测.OCR识别器 import 安全OCR引擎

根 = Path(__file__).parent
引擎 = 安全OCR引擎()


def _图(路径):
    图 = cv2.imdecode(np.fromfile(str(根 / 路径), np.uint8), 1)
    return cv2.resize(图, (800, 600), interpolation=cv2.INTER_AREA)


@pytest.mark.parametrize("路径,类,剩余,还能打", [
    ("fixtures/rc293/主页_部落战准备日.png", "部落战", 5 * 3600 + 25 * 60, False),
    ("fixtures/home_boat_visible_rc182.png", "部落联赛", 3 * 3600 + 9 * 60, True),
    ("fixtures/home_max_zoom_rc182.png", "部落联赛", 13 * 60 + 42, True),
    ("fixtures/wall_selected_panel.png", "部落联赛", 0, False),
    ("回放样本/部落竞赛/01_home.jpg", "部落联赛", 0, False),
])
def test_实机主页(路径, 类, 剩余, 还能打):
    assert 战.读主页(_图(路径), 引擎) == {"类": 类, "剩余秒": 剩余, "还能打": 还能打}


def test_战斗日有红色数字():
    读到 = 战.读主页(_图("fixtures/tutorial_arrow_hud_visible_rc170.png"), 引擎)
    assert 读到["类"] == "部落战" and 读到["还能打"] and 读到["剩余秒"] > 3600


@pytest.mark.parametrize("路径", ["fixtures/rc289/主页_拖回以后.png", "fixtures/rc284/主页_图标条展开.png",
                                 "fixtures/rc281/城墙选中_镜头在悬崖树林.png"])
def test_没有图标(路径):
    assert 战.读主页(_图(路径), 引擎) is None


@pytest.fixture
def 上下文(tmp_path):
    日志 = []
    return NS(数据库=任务数据库(str(tmp_path / "t.db")), 获取OCR引擎=lambda: 引擎, 日志=日志, 置脚本状态=日志.append)


def test_部落战期间也留两个王(上下文):
    现在 = time.time()
    日常公共.写入任务记录(上下文.数据库, "ranked_state", {"状态": "已打完", "场次": 12, "总场次": 12, "截止": 现在 + 99999})
    档 = NS(时间=现在, 某类=lambda 类: [NS(名称=名, 完成时间=现在 + 999 if 名 == "弓箭女皇" else 0)
                                   for 名 in ("野蛮人之王", "弓箭女皇", "亡灵王子")])
    assert 英雄保留.可以再升英雄(上下文.数据库, 档, {}, 2)[0]             # 排位打完，以前就放开了
    新 = 战.更新(上下文, _图("fixtures/rc293/主页_部落战准备日.png"))
    assert 新["状态"] == "准备日" and "不会自动打部落战" in 上下文.日志[-1]
    可以, 原因 = 英雄保留.可以再升英雄(上下文.数据库, 档, {}, 2)
    assert not 可以 and "部落战准备日" in 原因


def test_五分钟看一次_结束了就放开(上下文):
    战.更新(上下文, _图("fixtures/rc293/主页_部落战准备日.png"))
    空 = _图("fixtures/rc289/主页_拖回以后.png")
    assert 战.更新(上下文, 空) is None                                    # 刚看过
    上下文._部落战下次看 = 0
    assert 战.更新(上下文, 空)["状态"] == "无"
    assert not 英雄保留.排位或部落战期间(上下文.数据库)[0]


def test_不覆盖部落战任务自己写的(上下文):
    日常公共.写入任务记录(上下文.数据库, 战.状态键, {"状态": "战斗日", "截止": time.time() + 9999, "时间": time.time(), "剩余进攻": 2})
    assert 战.更新(上下文, _图("fixtures/rc289/主页_拖回以后.png")) is None
    assert 日常公共.读取任务记录(上下文.数据库, 战.状态键)["剩余进攻"] == 2


def test_地图状态已过期可刷新但不推测具体次数(上下文, monkeypatch):
    现在 = time.time()
    日常公共.写入任务记录(上下文.数据库, 战.状态键, {"状态":"准备日", "来源":"部落战地图", "时间":现在-3000, "截止":现在-2})
    monkeypatch.setattr(战, "读主页", lambda *_: {"类":"部落战", "还能打":True, "剩余秒":7200})
    新 = 战.更新(上下文, np.zeros((600,800,3),np.uint8), 现在)
    assert 新["状态"] == "战斗日" and 新["有进攻提示"] and 新["剩余进攻"] is None
