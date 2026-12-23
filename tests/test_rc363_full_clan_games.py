"""rc363：仓库满着，手上的竞赛任务也接着打完（12/23 副号停在 7/12，两个号空等）。"""
from __future__ import annotations

import time
from types import SimpleNamespace as NS

import pytest

from 任务流程.活动 import 部落竞赛 as 竞
from 线程 import 自动化机器人 as 机


def _记录(**改):
    return {"结果": "已有任务", "时间": time.time() - 60, "当前任务": "摧毁防御建筑（600分）", "当前任务类型": "未知",
            "当前任务时间": time.time() - 900, "当前任务进度": [7, 12], "进攻计数": 58, "看时进攻计数": 58,
            "进度基线": {"进度": 0, "进攻计数": 56}, **改}


@pytest.mark.parametrize("改, 打", [
    ({}, True), ({"结果": "已接任务", "当前任务进度": None}, True), ({"进度基线": None}, True),
    ({"当前任务类型": 竞.夜世界任务类型}, False), ({"当前任务进度": [12, 12]}, False),
    ({"结果": "已满分"}, False), ({"结果": "无可接任务"}, False), ({"结果": "可领奖"}, False),
    ({"时间": time.time() - 3 * 3600}, False),                                            # 很久没看，不知道还在不在
    ({"当前任务进度": [0, 5], "进攻计数": 59, "看时进攻计数": 59}, False),                      # 三场一点没动
    ({"当前任务进度": [0, 5]}, True), ({"进攻计数": 81, "看时进攻计数": 80}, False),             # 两场没动再等等；25 场还没完
])
def test_哪些要接着打(改, 打):
    assert 竞.满仓也要打(_记录(**改), time.time()) is 打


def test_没有记录不打():
    assert not 竞.满仓也要打(None, time.time()) and not 竞.满仓也要打({}, time.time())


def _人(记录, 设的="继续下一项"):
    人 = object.__new__(机.自动化机器人)
    人.数据库 = NS(获取最新完整状态=lambda: NS(状态数据={"部落竞赛检查记录": 记录}), 获取设置=lambda *_: NS(资源打满后动作=设的))
    return 人


def test_只为竞赛时_做完了就停下来(monkeypatch):
    记录 = _记录()
    人 = _人(记录)
    monkeypatch.setattr(机.自动化机器人, "设置", property(lambda 自: 自.数据库.获取设置()), raising=False)
    assert 人._满仓动作() == "继续下一项"
    人._满仓动作覆盖 = 机.只为竞赛
    assert 人._满仓动作() == "继续打鱼"
    记录.update(当前任务类型=竞.夜世界任务类型)          # 做完接了夜世界的：不再在主世界白打
    assert 人._满仓动作() == "继续下一项"


def test_看过面板会记下那时打了几场(monkeypatch):
    monkeypatch.setattr(竞.部落竞赛任务, "配置", {})
    任务 = object.__new__(竞.部落竞赛任务)
    任务._本轮个人积分, 任务._进度 = None, (7, 12)
    任务._当前任务类型 = 任务._当前任务文本 = 任务._当前任务卡文本 = ""
    任务._写状态 = 任务._日志 = lambda *_: None
    任务._现在 = lambda: __import__("datetime").datetime(2026, 12, 23)
    记录 = _记录(看时进攻计数=0)
    任务._记录结果(记录, "已有任务", 30)
    assert 记录["看时进攻计数"] == 58 and 记录["当前任务进度"] == [7, 12]


def test_换号参谋想换但竞赛没做完_日志说清楚先不换(monkeypatch):
    from 模块 import 换号参谋, 多账号隔离

    现在, 话 = time.time(), []
    人 = _人(_记录())
    monkeypatch.setattr(机.自动化机器人, "设置", property(lambda 自: NS(轮流托管多个账号=False)), raising=False)
    monkeypatch.setattr(机.自动化机器人, "_换号前手上的事", lambda *_: "")
    monkeypatch.setattr(换号参谋, "该想了", lambda *_: False)
    monkeypatch.setattr(多账号隔离, "称呼", lambda _: "19 本的号")
    建议 = {"从": "default", "时间": 现在, "换": True, "来源": "主号优先", "原因": "副号没有活可派了"}
    人._听换号参谋(NS(置脚本状态=话.append), {"当前槽键": "default", "换号建议": 建议}, 现在)
    assert 话 == ["换号参谋（主号优先）：换到19 本的号——副号没有活可派了（部落竞赛任务打到一半，先不换）"]
