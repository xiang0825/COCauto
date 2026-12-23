"""rc366：认得空气炮（八个朝向）和四款天弩，只写进战斗档案，不影响挑对手和难度。"""
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from 任务流程.主世界打鱼 import 战斗档案
from 任务流程.主世界打鱼.对手难度 import 每座难, 看对手
from 任务流程.主世界打鱼.进攻 import 进攻任务
from 模块.检测 import 空气炮识别, 防御识别
from 模块.检测.空气炮识别 import 朝向们, 查找空气炮, 正对, 空气炮

目录 = Path(__file__).resolve().parents[1]
图库 = 目录 / "img"
顶点 = [(点.x, 点.y) for 点 in 进攻任务.地图边界顶点]


def _条(名):
    图 = cv2.imread(str(目录 / "tests" / "fixtures" / "air_defense" / f"{名}.png"))
    return [图[:, 左:左 + 46] for 左 in range(0, 图.shape[1], 46)]


def _贴(块们, 位置们):
    图 = np.full((600, 800, 3), 128, np.uint8)
    for 块, (左, 上) in zip(块们, 位置们):
        图[上:上 + 50, 左:左 + 46] = 块
    return 图


def test_八个朝向都认得_位置在圆台前角():
    块们 = _条("空气炮八向")
    assert len(块们) == 8 == len(朝向们)
    for 序, 向 in enumerate(朝向们):
        炮 = 查找空气炮(_贴([块们[序]], [(380, 260)]), 图库 / "空气炮", 顶点)
        assert [项.朝向 for 项 in 炮] == [向]
        assert abs(炮[0].x - 402) <= 2 and abs(炮[0].y - 291) <= 2


def test_最多两座_基地外不算_怪图不出错():
    块们 = _条("空气炮八向")
    assert len(查找空气炮(_贴(块们[:3], [(300, 200), (420, 200), (360, 330)]), 图库 / "空气炮", 顶点)) == 2
    assert 查找空气炮(_贴(块们[:1], [(70, 60)]), 图库 / "空气炮", 顶点) == []
    assert 查找空气炮(None, 图库 / "空气炮") == [] == 查找空气炮(np.zeros((9, 9, 3), np.uint8), 图库 / "空气炮")
    assert 查找空气炮(np.zeros((600, 800, 3), np.uint8), 图库 / "空气炮", 顶点) == []
    assert 查找空气炮(_贴(块们[:1], [(380, 260)]), "没有这个目录") == []


@pytest.mark.parametrize("名", ["低本外观", "三管迫击炮"])
def test_别的防御不当成空气炮和天弩(名):
    图 = cv2.imread(str(目录 / "tests" / "fixtures" / "air_defense" / f"{名}.png"))
    if 图 is None:
        pytest.skip("夹具在另一批改动里")
    assert 查找空气炮(图, 图库 / "空气炮") == [] == 防御识别.查找防御(图, 图库 / "防御_只记")


def test_四款天弩都认得():
    图 = _贴(_条("天弩四款"), [(260, 200), (480, 200), (260, 340), (480, 340)])
    果 = 防御识别.查找防御(图, 图库 / "防御_只记", 顶点)
    assert {(项.名称, 项.款) for 项 in 果} == {("天弩", f"天弩_{本}") for 本 in (12, 14, 15, 16)}


@pytest.mark.parametrize("向,点,对", [
    ("右上", (570, 157), True), ("左下", (570, 157), False), ("上", (394, 20), True), ("下", (394, 20), False),
    ("左", (68, 278), True), ("", (394, 20), None)])
def test_喇叭有没有对着一个点(向, 点, 对):
    assert 正对(空气炮(394, 300, 0.9, 向), 点) is 对


def test_写进档案_不影响难度(tmp_path):
    弩图 = _贴(_条("天弩四款") + _条("空气炮八向")[1:2], [(260, 200), (480, 200), (260, 340), (480, 340), (370, 270)])
    果 = 战斗档案.分析布局(弩图, 图库, "右上", 进攻任务.地图边界边, 进攻任务.地图边界顶点)
    assert len(果["天弩"]) == 4 and [项[2] for 项 in 果["空气炮"]] == ["右上"] and 果["正对进攻侧的空气炮"] == 1
    import json
    assert json.loads(json.dumps(果, ensure_ascii=False))["天弩"] == [list(项) for 项 in 果["天弩"]]
    assert "天弩" not in 每座难 and 看对手(弩图, 图库, 顶点, 16).防御 == {}


def test_认的时候出错_档案照样写(monkeypatch):
    monkeypatch.setattr(空气炮识别, "查找空气炮", lambda *a: 1 / 0)
    果 = 战斗档案.分析布局(np.zeros((600, 800, 3), np.uint8), 图库, "", 进攻任务.地图边界边, 进攻任务.地图边界顶点)
    assert "空气炮" not in 果 and 果["防空数"] == 0


def test_没有单侧方向就不记正对():
    果 = 战斗档案._只记的防御(_贴(_条("空气炮八向")[:1], [(380, 260)]), 图库, None, 顶点)
    assert len(果["空气炮"]) == 1 and "正对进攻侧的空气炮" not in 果
    assert SimpleNamespace(**果).天弩 == []
