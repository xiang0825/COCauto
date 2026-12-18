from types import SimpleNamespace as NS
from unittest.mock import Mock
import numpy as np


def test_复用特征仍重新判页():
    from 模块.检测.页面识别器 import 页面识别器

    t = 页面识别器.__new__(页面识别器)
    算 = Mock(return_value=0.5)
    t._识别单帧主体 = Mock(
        side_effect=lambda 图, 战斗中: t._取帧缓存(图, "_红色放弃", 算)
    )
    图 = np.zeros((600, 800, 3), np.uint8)
    for i in (图, 图.copy()):
        t._识别单帧(i)
    assert 算.call_count == 1 and t._识别单帧主体.call_count == 2
    图[0, 0] = 1
    t._识别单帧(图)
    t._识别单帧(图, True)
    assert 算.call_count == 3


def test_战后高分连续两帧():
    from 线程.自动化机器人 import 自动化机器人

    r = 自动化机器人.__new__(自动化机器人)
    ctx = NS(
        识别点击画面=Mock(
            return_value=NS(页面="主世界主页", 世界="主世界", 可信度=0.97)
        ),
        置脚本状态=Mock(),
        脚本延时=Mock(),
    )
    assert r._战后连续确认主世界主页(ctx)
    assert ctx.识别点击画面.call_count == 2
    assert ctx.脚本延时.call_args.args[0] < 500


def test_等待只读并遵循停止():
    from 模块.任务时序 import 等待证据

    c = NS(脚本延时=Mock())
    assert 等待证据(c, Mock(side_effect=[False, True]), (250, 500, 800))
    assert c.脚本延时.call_count == 2
    c.停止事件 = NS(is_set=lambda: True)
    assert not 等待证据(c, lambda: True, (500,))
    assert c.脚本延时.call_count == 2


def test_只延后确认忙碌的项目():
    from 模块.任务时序 import 下次检查

    项 = dict(世界="主世界", 类别="实验室", 预计完成时间戳=9000)
    档 = {"进行中项目": {"甲": 项}}
    assert 下次检查(档, {}, 1000) == {"研究": 8700}
    档["进行中项目"]["乙"] = dict(项, 类别="建筑", 预计完成时间戳=2500)
    工人 = dict(空闲工人=0, 工人总数=5, 更新时间=999)
    assert 下次检查(档, 工人, 1000) == {"研究": 8700, "工人": 2200}
    assert "工人" not in 下次检查(档, dict(工人, 空闲工人=1), 1000)
    assert "工人" not in 下次检查(档, 工人, 1101 + 100)
    assert not 下次检查(档, 工人, 8800)
