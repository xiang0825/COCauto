"""rc341：排位「确认进攻」弹窗弹慢了，核对结果过期 → 退回军队页重新核对；留在屏幕上的也关得掉。"""
import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import cv2
import numpy as np
import pytest

from 任务流程.主世界打鱼.打开进攻页面 import 打开进攻页面任务
from 线程.自动化机器人 import 自动化机器人

图路 = Path(__file__).parent / "fixtures/rc341/排位确认进攻弹窗.png"


@pytest.fixture(scope="module")
def 图():
    return cv2.imdecode(np.fromfile(str(图路), np.uint8), 1)


@pytest.fixture(scope="module")
def 引擎():
    from 模块.检测.OCR识别器 import 安全OCR引擎

    return 安全OCR引擎()


def _上下文(引擎, 图, **多):
    return NS(获取OCR引擎=lambda: 引擎, 点击已确认安全按钮=Mock(return_value=True), 置脚本状态=Mock(),
              op=NS(获取屏幕图像cv=lambda *a, **k: 图), **多)


def test_真机弹窗两个按钮都认得(图, 引擎):
    点 = 打开进攻页面任务._读排位进攻弹窗(_上下文(引擎, 图), 图)
    assert abs(点["取消"][0] - 321) < 12 and abs(点["取消"][1] - 400) < 12
    assert abs(点["进攻"][0] - 475) < 12 and abs(点["进攻"][1] - 401) < 12
    assert 打开进攻页面任务._读排位进攻弹窗(_上下文(引擎, 图), np.zeros((600, 800, 3), np.uint8)) is None


@pytest.mark.parametrize("几秒前核对的, 点哪个", [(9, "进攻"), (25, "取消"), (None, "取消")])
def test_弹得慢一点照打_真过期就取消重来(图, 引擎, 几秒前核对的, 点哪个):
    c = _上下文(引擎, 图, _排位核验=None if 几秒前核对的 is None else time.monotonic() - 几秒前核对的)
    开打 = 打开进攻页面任务._检测并确认排位进攻弹窗(c, 图)
    assert 开打 is (点哪个 == "进攻") and c._排位弹窗已取消 is (点哪个 == "取消")
    c.点击已确认安全按钮.assert_called_once()
    assert (c.点击已确认安全按钮.call_args.args[0] < 400) is (点哪个 == "取消")
    assert c._排位核验 is None


def test_残留弹窗点取消再关军队页(图, 引擎):
    c = _上下文(引擎, 图, 识别点击画面=lambda **k: NS(页面="多按钮弹窗", 依据=()))
    with patch.object(打开进攻页面任务, "_关闭军队配置页回主页", return_value=True) as 关:
        assert 自动化机器人._清理已知残余面板回主页(c)
    关.assert_called_once()
    assert c.点击已确认安全按钮.call_args.args[0] < 400


def _跑循环(几次过期):
    """军队页 → 点进攻 → 弹窗；前几次过期被取消，之后正常开打。"""
    任务 = 打开进攻页面任务.__new__(打开进攻页面任务)
    时钟 = [1000.0]
    态 = {"页": "军队", "过期": 0}

    def 走时():
        时钟[0] += 0.05
        return 时钟[0]

    def 点击(*_a, **_k):
        态["页"] = "弹窗"
        return True

    def 弹窗(上下文, _图):
        上下文._排位弹窗已取消 = False
        if 态["页"] != "弹窗":
            return False
        if 态["过期"] < 几次过期:
            态["过期"] += 1
            态["页"] = "军队"
            上下文._排位弹窗已取消 = True
            return False
        态["页"] = "搜索"
        return True

    c = NS(停止事件=threading.Event(), 页面恢复失败=False, _本场为排位赛=True, _军队未满待机=False,
           op=NS(获取屏幕图像cv=lambda *a, **k: np.zeros((600, 800, 3), np.uint8)),
           识别点击画面=Mock(return_value=NS(页面="未知", 世界=None, 可信度=0.0)),
           点击=Mock(side_effect=点击), 点击已确认安全按钮=Mock(return_value=True),
           脚本延时=Mock(), 置脚本状态=Mock(), 保活心跳=Mock())
    任务.上下文 = c
    任务.模板识别 = Mock()
    任务._是否出现下一个 = Mock(side_effect=lambda *_a: 态["页"] == "搜索")
    任务._识别已存在的战斗页面 = Mock(return_value=None)
    任务._检测攻击按钮 = Mock(side_effect=lambda _图: (707, 535) if 态["页"] == "军队" else None)
    任务._检查军队容量 = Mock(return_value=True)
    任务._检测并确认排位进攻弹窗 = 弹窗
    关 = 任务._关闭军队配置页回主页 = Mock(return_value=True)
    with patch("任务流程.主世界打鱼.打开进攻页面.time.monotonic", side_effect=走时), \
            patch("任务流程.主世界打鱼.排位补援军.尝试排位奖章补援军", return_value={}):
        结果 = 任务._等待并点击攻击按钮(c, 主世界入口已点击=True, 模式页普通对战已点击=True)
    return 结果, c, 任务, 关


def test_过期一次_重新核对军队再点进攻():
    结果, c, 任务, 关 = _跑循环(1)
    assert 结果 and c.点击.call_count == 2 and 任务._检查军队容量.call_count == 2
    关.assert_not_called()
    assert not c._军队未满待机


def test_一直过期_回主页改打普通战_不算故障():
    结果, c, _任务, 关 = _跑循环(99)
    assert 结果 and c.点击.call_count == 3 and c._军队未满待机 and not c.页面恢复失败
    关.assert_called_once()
    assert c._排位没就绪到 > 1000
