"""rc386：哥布林「给我宝石我帮您研究」（12/24 21:08 副号：不花宝石是对的，可整个停机，来回三次停了二十多分钟）。"""
from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 任务流程.基础任务框架 import 任务上下文
from 任务流程.建筑升级.更新工人状态 import 更新工人状态任务
from 模块.检测.页面识别器 import 页面识别器

夹具 = Path(__file__).parent / "fixtures"


def _图(名):
    return cv2.imdecode(np.fromfile(str(夹具 / 名), np.uint8), cv2.IMREAD_COLOR)


class 假机(任务上下文):
    def __init__(self, 关得掉=True):
        self.画面, self.关得掉, self.点过, self.话 = _图("goblin_wants_gems.jpg"), 关得掉, [], []
        self.停止事件 = threading.Event()
        self.op = NS(获取屏幕图像cv=lambda *a, **k: self.画面)

    def 置脚本状态(self, 文, *a, **k):
        self.话.append(文)

    def 点击已确认安全按钮(self, x, y, 延时=0, **k):
        self.点过.append((x, y))
        if self.关得掉:
            self.画面 = np.zeros((600, 800, 3), np.uint8)
        return True


def test_real_popup_is_closed_with_the_cross_and_never_the_gem_button():
    机 = 假机()
    assert 机._关掉哥布林宝石提示() is True
    (x, y), = 机.点过
    assert abs(x - 716) <= 4 and abs(y - 128) <= 4          # 右上红叉；绿色宝石按钮在 (551, 361)
    assert "不花" in 机.话[-1] and not 机.停止事件.is_set() and 机._正在关哥布林提示 is False


def test_popup_that_stays_open_still_stops_everything():
    机 = 假机(关得掉=False)
    assert 机._关掉哥布林宝石提示() is False
    assert len(机.点过) == 2 and all(y < 160 for _, y in 机.点过)


def test_guard_blocks_this_tap_but_keeps_the_task_running(monkeypatch):
    机 = 假机()
    机._获取点击页面识别器 = Mock()
    机._获取点击页面识别器.return_value.识别.return_value = NS(
        页面="哥布林宝石提示", 世界=None, 可信度=0.98, 依据=("白色对话框",), 摘要=lambda: "哥布林宝石提示")
    assert 机.检查宝石商店危险页面(强制=True) is True
    assert not 机.停止事件.is_set() and not getattr(机, "页面恢复失败", False)


@pytest.mark.parametrize("字, 应该", [("0/5 1/2", (0, 2)), ("0/50/1", (0, 1)), ("2/61/1", (1, 1)), ("0/52/2", (2, 2))])
def test_free_slot_next_to_a_busy_lab_is_the_goblin(字, 应该):
    框 = [[0, 0], [60, 0], [60, 20], [0, 20]]
    assert 更新工人状态任务.解析实验室计数([[框, 字, 0.9]]) == 应该


@pytest.mark.parametrize("状态, 顶上, 忙", [((1, 2), [], True), ((1, 2), [("冰冻法术", 30000)], True), ((2, 2), [], False), ((1, 1), [], False)])
def test_research_does_not_ask_the_goblin(monkeypatch, 状态, 顶上, 忙):
    """12/24 21:08 顶上「冰冻法术 8 小时」读花了，没看出在忙。"""
    from 任务流程.兵种或法术升级 import 建造菜单研究 as 研
    from 模块 import 托管决策脑

    monkeypatch.setattr(托管决策脑, "解析建造菜单顶部升级中项目", lambda _: 顶上)
    monkeypatch.setattr(托管决策脑, "批量同步建造菜单升级中项目", lambda *a, **k: None)
    任务 = 研.主世界建造菜单研究任务.__new__(研.主世界建造菜单研究任务)
    任务.上下文 = Mock()
    任务._公共_打开建造菜单并切换标签 = lambda *a, **k: (True, [])
    任务._公共_关闭建造菜单 = lambda *a, **k: None
    任务._查询实验室状态 = lambda: 状态

    class 往下走了(Exception):
        pass

    monkeypatch.setattr(研.外观记忆, "加载", Mock(side_effect=往下走了))
    if 忙:
        assert 任务.研究(["隐形法术"])[0] == "忙碌"
    else:
        with pytest.raises(往下走了):
            任务.研究(["隐形法术"])


def test_idle_disconnect_over_the_goblin_is_recognised():
    """窗跟背后变暗的哥布林连成一片，量不出边，一直说「画面未知，还不能重启」。"""
    assert 页面识别器._断线弹窗双向分数(_图("idle_disconnect_over_goblin.jpg")) == (0.0, 0.98)
    assert 页面识别器._断线弹窗双向分数(_图("goblin_wants_gems.jpg")) == (0.0, 0.0)
