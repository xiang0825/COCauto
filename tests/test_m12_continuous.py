from unittest.mock import Mock
import numpy as np


def test_只缓存同图同范围且退出还原(monkeypatch):
    from 假游戏.识别缓存 import 缓存基地识别
    from 模块.检测 import 防空识别

    原始 = Mock(side_effect=lambda *args: [1])
    monkeypatch.setattr(防空识别, "查找防空火箭", 原始)
    图 = np.zeros((40, 40, 3), np.uint8)
    with 缓存基地识别() as 统计:
        防空识别.查找防空火箭(图, "A", [(1, 2)]).clear()
        assert 防空识别.查找防空火箭(图.copy(), "A", [(1, 2)]) == [1]
        防空识别.查找防空火箭(图, "A", [(1, 3)])
        图[1, 1] = 1
        防空识别.查找防空火箭(图, "A", [(1, 3)])
        assert 统计 == {"命中": 1, "计算": 3}
    assert 防空识别.查找防空火箭 is 原始
