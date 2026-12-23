"""rc377：点「进攻」时正好冒出宝箱页，敲完再点一次；宝箱敲开了就算今天拿满。"""
import importlib.util
import pathlib
import threading
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from 任务流程.主世界打鱼.打开进攻页面 import 打开进攻页面任务

规格 = importlib.util.spec_from_file_location("拿星旧测试", pathlib.Path(__file__).with_name("test_daily_main_star.py"))
旧 = importlib.util.module_from_spec(规格)
规格.loader.exec_module(旧)


@pytest.mark.parametrize("点击们, 开箱, 主页, 应该, 点几次", [
    ([False, True], True, True, True, 2),       # 12/23 16:41 那样：敲完箱回到主页，再点就进去了
    ([False, False], True, True, False, 2),     # 再点还不行就算了，不连点
    ([False, True], False, True, False, 1),     # 没有宝箱，点击是被别的护栏拦的：照旧不重试
    ([False, True], True, False, False, 1),     # 敲完没回到主页，不点
    ([True], False, True, True, 1),
])
def test_宝箱打断点击后再点一次(点击们, 开箱, 主页, 应该, 点几次):
    次 = []
    上下文 = NS(置脚本状态=Mock(), 脚本延时=Mock(), 停止事件=threading.Event(), 页面恢复失败=False, _主世界胜利之星宝箱次数=2)

    def 点击(*_a, **_k):
        次.append(1)
        if 开箱 and len(次) == 1:
            上下文._主世界胜利之星宝箱次数 += 1
        return 点击们[len(次) - 1]
    上下文.点击 = 点击
    任务 = 打开进攻页面任务.__new__(打开进攻页面任务)
    任务.上下文 = 上下文
    任务._识别已存在的战斗页面 = Mock(return_value=None)
    任务._处理敲宝箱页 = Mock(return_value=None)
    任务._确认主世界主页 = Mock(side_effect=lambda *_: True if not 次 else 主页)
    任务._等待并点击攻击按钮 = Mock(return_value=True)
    assert 任务.执行() is 应该
    assert len(次) == 点几次


@pytest.mark.parametrize("开箱, 恢复失败, 应该", [(1, False, "完成"), (0, False, "失败"), (1, True, "失败")])
def test_这场没打成但宝箱敲开了_算今天拿满(开箱, 恢复失败, 应该):
    任务, 上下文, _ = 旧.构造(每场开箱=(开箱,), 战斗成功=False)
    上下文.页面恢复失败 = 恢复失败
    assert 任务.打一场() == 应该
