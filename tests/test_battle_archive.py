"""大本营识别 + 战斗长期档案：只记录，不影响进攻和回营。"""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from 任务流程.主世界打鱼 import 战斗档案
from 任务流程.主世界打鱼.进攻 import 进攻任务
from 模块.检测.大本营识别 import 查找大本营

根 = Path(__file__).parents[1]
顶点 = [(点.x, 点.y) for 点 in 进攻任务.地图边界顶点]


def _图(名):
    return cv2.imread(str(根 / "tests" / "fixtures" / "air_defense" / f"{名}.jpg"))


@pytest.mark.parametrize("名,位置", [
    ("134128", (420, 293)), ("135835", (556, 275)), ("140339", (404, 196)),
    ("143306", (397, 409)), ("163712", (394, 288)), ("171101", (411, 297)),
])
def test_认出大本营(名, 位置):
    结果 = 查找大本营(_图(名), 根 / "img" / "大本营", 顶点)
    assert 结果 and abs(结果[0] - 位置[0]) <= 3 and abs(结果[1] - 位置[1]) <= 3


def test_云层和空画面不误报():
    云 = cv2.GaussianBlur(np.random.default_rng(1).integers(225, 256, (600, 800, 3), np.uint8), (31, 31), 0)
    for 图 in (云, np.zeros((600, 800, 3), np.uint8), None):
        assert 查找大本营(图, 根 / "img" / "大本营", 顶点) is None


def _上下文(图):
    日志 = []
    return SimpleNamespace(_本场对手基地画面=图, 置脚本状态=日志.append, 日志=日志)


学习记录 = {"时间": 1797079202, "结果": "失败", "星数": 0, "摧毁率": 48, "方向": ["右下"], "实际投放方向": ["右下"]}


def test_每场写一行且不重复写(tmp_path, monkeypatch):
    monkeypatch.setenv("COC_BATTLE_ARCHIVE_DIR", str(tmp_path))
    上下文 = _上下文(_图("143306"))
    记录 = 战斗档案.保存(上下文, 学习记录)
    assert 记录["进攻侧到大本营"] < 130 and 记录["比最近侧远"] >= 0 and 记录["防空数"] == 4
    assert 战斗档案.保存(上下文, 学习记录) is None
    assert 战斗档案.读取(tmp_path) == [json.loads(json.dumps(记录))]
    assert len(list((tmp_path / "对手基地").glob("*.jpg"))) == 1


def test_截图只留最近的(tmp_path, monkeypatch):
    monkeypatch.setattr(战斗档案, "最多截图数", 3)
    for 时间 in range(1000, 1005):
        战斗档案._保存截图(tmp_path, 时间, np.zeros((20, 20, 3), np.uint8))
    assert sorted(p.stem for p in (tmp_path / "对手基地").iterdir()) == ["1002", "1003", "1004"]


def test_源码运行默认不写_出错不抛(tmp_path, monkeypatch):
    monkeypatch.delenv("COC_BATTLE_ARCHIVE_DIR", raising=False)
    assert 战斗档案.保存(_上下文(_图("143306")), 学习记录) is None
    monkeypatch.setenv("COC_BATTLE_ARCHIVE_DIR", str(tmp_path))
    monkeypatch.setattr(战斗档案, "分析布局", lambda *_: 1 / 0)
    上下文 = _上下文(_图("143306"))
    assert 战斗档案.保存(上下文, 学习记录) is None and "不影响回营" in 上下文.日志[0]


def test_统计给出区间并跳过坏行(tmp_path):
    规格 = importlib.util.spec_from_file_location("战斗档案统计", 根 / "scripts" / "战斗档案统计.py")
    统计 = importlib.util.module_from_spec(规格)
    规格.loader.exec_module(统计)
    (tmp_path / "战斗档案.jsonl").write_text(
        '{"星数": 1, "摧毁率": 60, "进攻方向": "左上"}\n{"星数": 0, "摧毁率": 40, "进攻方向": "左上"}\n{"半行', encoding="utf-8")
    文 = "\n".join(统计.统计(战斗档案.读取(tmp_path)))
    assert "共 2 场" in 文 and "左上：2 场，胜率 50%" in 文
    低, 高 = 统计.胜率区间(6, 6)
    assert 0.5 < 低 < 0.7 and 高 > 0.999
