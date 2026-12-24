"""rc390：点空草地时点到超级兵的锅，「选超级兵」窗要自己关（12/25 01:44 主号停在这个窗上，直到断线才恢复）。"""
from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import pytest

import test_manual_recovery_wait as _待命
from test_misopened_window_rc203 import _上下文
from 线程.自动化机器人 import 自动化机器人

图目录 = Path(__file__).parent / "fixtures"


def _窗():
    return cv2.imread(str(图目录 / "account" / "super_troop_window.jpg"))


def _主页():
    return cv2.resize(cv2.imread(str(图目录 / "home_max_zoom_rc182.png")), (800, 600))


def test_real_window_only_the_cross_is_clicked():
    c = _上下文([_窗(), _主页()])
    assert c.清理选择卡片弹窗() is True and not c.页面恢复失败
    c.点击已确认安全按钮.assert_called_once()
    x, y = c.点击已确认安全按钮.call_args.args
    assert abs(x - 685) <= 6 and abs(y - 61) <= 6


@pytest.mark.parametrize("关得掉", [True, False])
def test_leftover_window_is_closed_before_changing_worlds(关得掉):
    上 = NS(识别点击画面=Mock(return_value=NS(页面="选择卡片弹窗", 世界="", 可信度=0.97, 依据=())), 清理选择卡片弹窗=Mock(return_value=关得掉),
           置脚本状态=Mock())
    assert 自动化机器人._清理已知残余面板回主页(上) is 关得掉
    上.清理选择卡片弹窗.assert_called_once_with()


class 待命关窗测试(unittest.TestCase):
    def test_standby_closes_it_and_goes_on(self):
        工具 = _待命.人工安全恢复等待测试("test_要求连续三帧跨至少五秒主世界确认且不处理中间未知页")
        self.addCleanup(工具.doCleanups)
        机器人 = 工具._创建机器人()
        工具._启用虚拟待命时钟(机器人)
        开着 = [True]

        def 关闭():
            开着[0] = False
            return True

        主页 = NS(页面="主世界主页", 世界="主世界", 可信度=0.93)
        窗 = NS(页面="选择卡片弹窗", 世界="", 可信度=0.97)
        上下文 = NS(识别点击画面=Mock(side_effect=lambda **_k: 窗 if 开着[0] else 主页), 清理选择卡片弹窗=Mock(side_effect=关闭),
                  关闭误开的窗口=Mock(), 置脚本状态=Mock(), 脚本延时=Mock(), 页面恢复失败=True)
        self.assertTrue(机器人._等待人工恢复主世界(上下文, Mock()))
        上下文.清理选择卡片弹窗.assert_called_once_with()
        上下文.关闭误开的窗口.assert_not_called()
