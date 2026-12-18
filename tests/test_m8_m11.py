from types import SimpleNamespace as NS
from unittest.mock import Mock


def test_分区复用必须全量一致():
    from 任务流程.军队配置.编辑军队 import 可复用配置

    assert 可复用配置(
        {"单位": {"飞龙": 10}, "容量": [200, 200]}, {"飞龙": 10}, (200, 200)
    )
    assert not 可复用配置(
        {"单位": {"飞龙": 10}, "容量": [200, 200]}, {"飞龙": 9}, (200, 200)
    )
    assert not 可复用配置(
        {"单位": {"飞龙": 10}, "容量": [200, 200]}, {"飞龙": 10}, (180, 200)
    )


def test_圣水车冷却内不输入():
    from 任务流程.夜世界.收集圣水车 import 收集圣水车任务
    import time

    t = 收集圣水车任务.__new__(收集圣水车任务)
    t.上下文 = NS(_空车复查时间=time.monotonic() + 500, 置脚本状态=Mock())
    t._实体手机非16比9画面 = Mock(side_effect=AssertionError)
    assert t.执行() and t._本轮圣水车为空


def test_英雄回归不耽误重置():
    from 模块.任务时序 import 等待英雄秒
    from 模块.账号档案 import 档案, 条目

    档 = 档案(
        "",
        10,
        16,
        8,
        [
            条目(i, str(i), "英雄", "主世界", 9, 完成时间=t)
            for i, t in enumerate([None, None, 500, 800])
        ],
    )
    assert 等待英雄秒(档, 100, 4000) == 400
    assert not 等待英雄秒(档, 100, 600)
    assert not 等待英雄秒(档, 550, 4000)


def test_按指纹回放不保存文字():
    from 模块.识别修复 import 修复器
    import numpy as np

    r = 修复器()
    图 = np.random.default_rng(5).integers(0, 255, (18, 22, 3), dtype=np.uint8)
    r.失败("装备", "低分", 图, 5)
    r.失败("装备", "低分", 图, 6)
    新 = 修复器(r.存档())
    assert len(新.回放(7)) == 1 and 新.回放(7)[0]["次数"] == 2
