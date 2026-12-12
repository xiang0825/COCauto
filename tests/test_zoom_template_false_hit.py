"""旧“不用拉远”模板误命中时，主世界以外围地形为准，照常拉远。"""
from pathlib import Path
from types import SimpleNamespace

import cv2
import pytest

from 任务流程.基础任务框架 import 任务上下文
from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务
from tests.test_rc179_zoom_wall_builder import _夹具


def _跑(图名, 是主世界=True):
    图 = cv2.imread(str(Path(_夹具) / 图名))
    拉远, 日志 = [], []
    任务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
    任务.上下文 = SimpleNamespace(
        评估最远视距外围地形=任务上下文.评估最远视距外围地形, _视距自检确认主世界主页=lambda: 是主世界,
        op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: 图), 脚本延时=lambda _毫秒: None,
        置脚本状态=lambda 文, *_a: 日志.append(文), 游戏内拉远视距=lambda 次数: 拉远.append(次数) or True,
    )
    总命中 = SimpleNamespace(执行匹配=lambda *_a, **_k: (True, (458, 165), "x"))
    assert 任务._执行主页视距步骤(图, 总命中)
    return 拉远, 日志


@pytest.mark.parametrize("图名", ["home_zoomed_in.jpg", "home_zoomed_wall.jpg"])
def test_画面是近的_模板误命中也要拉远(图名):
    拉远, 日志 = _跑(图名)
    assert 拉远 == [5] and "照常拉远" in 日志[0]


def test_确实最远或不是主世界_沿用模板结论():
    assert _跑("home_max_0107_a.jpg")[0] == []
    assert _跑("home_zoomed_in.jpg", 是主世界=False)[0] == []
