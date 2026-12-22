"""rc361：做完的竞赛任务还被说成「已有进行中的任务」，要过半小时才去接新的。

没读到进度时：单独放大读第一张卡；等一下再看；整板都灰（连第一张也灰）就是做完了、等解锁。
夹具是 12/23 07:07 副号实机的卡片区，别处都涂成灰色。
"""
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

from 任务流程.活动.部落竞赛 import 文字项, 部落竞赛任务
from 模块.检测.OCR识别器 import 安全OCR引擎
from tests.test_clan_games import 构造任务, 模拟游戏
from tests.test_clan_games_schedule import 标准卡片

实图 = cv2.imdecode(np.fromfile("tests/fixtures/rc361/竞赛_进行中的卡.png", np.uint8), cv2.IMREAD_COLOR)
整板灰 = cv2.cvtColor(cv2.cvtColor(实图, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
彩色 = np.full((600, 800, 3), (40, 160, 230), np.uint8)


@pytest.fixture
def 任务(monkeypatch):
    任务, _, 日志, _, _ = 构造任务(模拟游戏(卡片=标准卡片()))
    任务.日志行, 任务.等过, 任务.图们, 任务.留图 = 日志, [], [], []
    monkeypatch.setattr(任务, "_延时", lambda 毫秒: 任务.等过.append(毫秒))
    monkeypatch.setattr(任务, "_截图", lambda: 任务.图们.pop(0))
    monkeypatch.setattr(任务, "_OCR", lambda *a: [])
    monkeypatch.setattr(任务, "_扫描任务卡", lambda: [])
    monkeypatch.setattr(任务.上下文, "保存待命现场截图", lambda 因, 图: 任务.留图.append(因), raising=False)
    monkeypatch.setattr(部落竞赛任务, "_留过图", frozenset())
    return 任务


def test_整屏漏读的小进度_单独放大读得到(任务, monkeypatch):
    引擎 = 安全OCR引擎()
    monkeypatch.setattr(任务.上下文, "获取OCR引擎", lambda: 引擎, raising=False)
    monkeypatch.setattr(任务, "_OCR", 部落竞赛任务._OCR.__get__(任务))
    monkeypatch.setattr(任务, "_读取当前任务卡文本", lambda 项: "拆毁建筑")
    assert 任务._处理面板({"图像": 实图, "文字": []}) == "已有任务"
    assert 任务._进度 == (33, 300) and not 任务.等过 and not 任务.留图


def test_整板都灰就是做完了等解锁_不再当成还在做(任务):
    任务.图们 = [整板灰, 整板灰]
    assert 任务._处理面板({"图像": 整板灰, "文字": []}) == "无可接任务"
    assert len(任务.等过) == 2 and any("等卡片解锁" in 行 for 行 in 任务.日志行) and 任务.留图 == ["部落竞赛整板锁着"]
    任务.图们 = [整板灰, 整板灰]
    任务._处理面板({"图像": 整板灰, "文字": []})
    assert len(任务.留图) == 1                      # 同一种只留一张


def test_等一下就解锁了_马上挑新的(任务):
    任务.图们 = [彩色]
    扫 = []
    任务._扫描任务卡 = lambda: 扫.append(1) or []
    任务._处理面板({"图像": 整板灰, "文字": []})
    assert 扫 and 任务._整板锁着 is False and not 任务.留图


def test_第一张还亮着但读不到数字_照旧算在做(任务):
    任务.图们 = [实图, 实图]
    assert 任务._处理面板({"图像": 实图, "文字": []}) == "已有任务"
    assert 任务.留图 == ["部落竞赛没读到进度"]


def test_开着详情看得到放弃_不算整板锁着(任务):
    任务.图们 = [整板灰, 整板灰]
    放弃 = 文字项("放弃", (440, 300, 480, 320))
    任务._OCR = lambda *a: [放弃]
    assert 任务._处理面板({"图像": 整板灰, "文字": [放弃]}) == "已有任务"


def test_保存截图不可用也不报错(任务):
    任务.上下文 = NS(**{k: v for k, v in vars(任务.上下文).items() if k != "保存待命现场截图"})
    任务.图们 = [整板灰, 整板灰]
    assert 任务._没读到进度再看({"图像": 整板灰, "文字": []})[1] == []
