"""rc342：补援军用掉大半个等待窗口，点完「进攻」刚好到点 → 重新给足时间；真超时也先把确认弹窗关掉。"""
import threading
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import numpy as np
import pytest

from 任务流程.主世界打鱼.打开进攻页面 import 打开进攻页面任务

补援 = "任务流程.主世界打鱼.排位补援军.尝试排位奖章补援军"


def _跑(补援秒, 点击秒, 认得弹窗=True, 取消成功=True):
    任务 = 打开进攻页面任务.__new__(打开进攻页面任务)
    时钟, 态 = [1000.0], {"页": "军队"}

    def 走时():
        时钟[0] += 0.05
        return 时钟[0]

    def 花(秒, 结果):
        def 做(*_a, **_k):
            时钟[0] += 秒
            return 结果
        return 做

    def 点击(*_a, **_k):
        时钟[0] += 点击秒
        态["页"] = "弹窗"
        return True

    def 弹窗(上下文, _图):
        上下文._排位弹窗已取消 = False
        if 态["页"] == "弹窗" and 认得弹窗:
            态["页"] = "搜索"
            return True
        return False

    c = NS(停止事件=threading.Event(), 页面恢复失败=False, _本场为排位赛=True, _军队未满待机=False,
           op=NS(获取屏幕图像cv=lambda *a, **k: np.zeros((600, 800, 3), np.uint8)),
           识别点击画面=Mock(return_value=NS(页面="未知", 世界=None, 可信度=0.0)),
           点击=Mock(side_effect=点击), 点击已确认安全按钮=Mock(return_value=True),
           脚本延时=Mock(side_effect=lambda 毫秒: 花(毫秒 / 1000, None)()), 置脚本状态=Mock(), 保活心跳=Mock())
    任务.上下文 = c
    任务.模板识别 = Mock()
    任务._是否出现下一个 = Mock(side_effect=lambda *_a: 态["页"] == "搜索")
    任务._识别已存在的战斗页面 = Mock(return_value=None)
    任务._检测攻击按钮 = Mock(side_effect=lambda _图: (707, 535) if 态["页"] == "军队" else None)
    任务._检查军队容量 = Mock(return_value=True)
    任务._检测并确认排位进攻弹窗 = 弹窗
    任务._取消排位进攻弹窗 = Mock(return_value=取消成功)
    任务._关闭军队配置页回主页 = Mock(return_value=True)
    with patch("任务流程.主世界打鱼.打开进攻页面.time.monotonic", side_effect=走时), \
            patch(补援, side_effect=花(补援秒, {"已补援": True})):
        结果 = 任务._等待并点击攻击按钮(c, 主世界入口已点击=True, 模式页普通对战已点击=True)
    return 结果, c, 任务


@pytest.mark.parametrize("补援秒, 点击秒", [(1, 1), (40, 6), (8, 44)])
def test_补援和点击再慢_弹窗出来照样确认开打(补援秒, 点击秒):
    结果, c, 任务 = _跑(补援秒, 点击秒)
    assert 结果 and not c._军队未满待机
    c.点击.assert_called_once()
    任务._取消排位进攻弹窗.assert_not_called()


def test_真超时_先取消弹窗回主页_不当故障():
    结果, c, 任务 = _跑(1, 1, 认得弹窗=False)
    assert 结果 and c._军队未满待机 and not c.页面恢复失败
    任务._取消排位进攻弹窗.assert_called_once()
    任务._关闭军队配置页回主页.assert_called_once()


def test_超时但没有弹窗_照旧报失败():
    结果, c, 任务 = _跑(1, 1, 认得弹窗=False, 取消成功=False)
    assert 结果 is False and not c._军队未满待机
    任务._关闭军队配置页回主页.assert_not_called()
