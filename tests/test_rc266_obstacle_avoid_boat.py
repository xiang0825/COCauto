"""rc266：清障探测避开世界切换船。12/18 06:17 探测点点中船，直接开去了夜世界。"""

from types import SimpleNamespace as NS
from unittest.mock import patch

import numpy as np

from 任务流程.日常 import 清理障碍物 as 清


def test_找到船就返回位置():
    with patch("任务流程.世界跳转.到夜世界任务.到夜世界任务.__init__", lambda self, 上下文: None), \
         patch("任务流程.世界跳转.到夜世界任务.到夜世界任务.查找世界入口", lambda self, 图: (True, (480, 199), 0.9)):
        assert 清._世界入口位置(NS(), np.zeros((600, 800, 3), np.uint8), False) == (480, 199)


def test_没找到或出错就不拦():
    with patch("任务流程.世界跳转.到夜世界任务.到夜世界任务.__init__", lambda self, 上下文: None), \
         patch("任务流程.世界跳转.到夜世界任务.到夜世界任务.查找世界入口", lambda self, 图: (False, (0, 0), 0.1)):
        assert 清._世界入口位置(NS(), None, False) is None
    with patch("任务流程.世界跳转.到夜世界任务.到夜世界任务.__init__", side_effect=RuntimeError("坏")):
        assert 清._世界入口位置(NS(), None, False) is None


def test_夜世界找回主世界的飞艇():
    with patch("任务流程.世界跳转.到主世界任务.到主世界任务.__init__", lambda self, 上下文: None), \
         patch("任务流程.世界跳转.到主世界任务.到主世界任务.查找世界入口", lambda self, 图: (True, (600, 90), 0.95)):
        assert 清._世界入口位置(NS(), None, True) == (600, 90)
