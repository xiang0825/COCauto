import pytest
from types import SimpleNamespace as NS
from unittest.mock import Mock
import numpy as np
from 任务流程.夜世界.夜世界发育 import 夜世界发育任务


def 框(文, x=400, y=50):
    return (
        [[x - 40, y - 10], [x + 40, y - 10], [x + 40, y + 10], [x - 40, y + 10]],
        文,
        0.98,
    )


@pytest.mark.parametrize(
    "名,标题,正确",
    [
        ("飞龙", "将雷电飞龙升至11级？", False),
        ("飞龙", "將飛龍升至11級？", True),
        ("飞龙", "升至11级？", False),
        ("法术工厂", "将暗黑法术工厂升至9级？", False),
    ],
)
def test_标题只认目标(名, 标题, 正确):
    from 模块.名称识别 import 标题相符

    assert 标题相符(名, [框(标题), 框(名, y=285)]) is 正确


def test_错名绿按钮不点击(monkeypatch):
    图 = np.zeros((600, 800, 3), np.uint8)
    图[478:555, 490:630] = (40, 215, 65)
    ctx = NS(置脚本状态=Mock(), 点击已确认安全按钮=Mock())
    task = 夜世界发育任务.__new__(夜世界发育任务)
    task.上下文 = ctx
    task._收尾关闭残留面板 = Mock()
    monkeypatch.setattr("任务流程.夜世界.夜世界发育._截图", lambda _: 图)
    task.执行OCR识别 = Mock(
        return_value=[
            框("将雷电飞龙升至11级？"),
            框("确认", 560, 504),
            框("1500000", 560, 534),
        ]
    )
    assert not task._尝试提交目标升级("飞龙", 前缀="实验室研究")[0]
    ctx.点击已确认安全按钮.assert_not_called()


def test_拆框不能丢前缀():
    from 模块.名称识别 import 标题相符

    结果 = [框("将雷电", 290), 框("飞龙升至11级？", 395)]
    assert not 标题相符("飞龙", 结果)
    assert 标题相符("雷电飞龙", 结果)


def test_低分确认标题拒绝():
    from 模块.名称识别 import 标题相符

    框点, 文, _ = 框("将飞龙升至10级？")
    assert not 标题相符("飞龙", [(框点, 文, 0.3)])
