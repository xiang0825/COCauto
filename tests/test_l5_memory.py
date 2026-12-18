from types import SimpleNamespace as NS
import numpy as np


def test_只提示两次确认过的外观且过期清理():
    from 模块.外观记忆 import 外观库

    库 = 外观库()
    图 = np.random.default_rng(3).integers(0, 255, (28, 28, 3), dtype=np.uint8)
    库.学习("飞龙", 图, 1)
    assert 库.提示(图, 2) is None
    库.学习("飞龙", 图, 3)
    assert 库.提示(图, 4) == "飞龙"
    assert 库.提示(图, 40 * 86400) is None


def test_冲突和空白拒绝():
    from 模块.外观记忆 import 外观库

    库 = 外观库()
    图 = np.random.default_rng(1).integers(0, 255, (28, 28, 3), dtype=np.uint8)
    for i, 名 in enumerate(["飞龙", "飞龙", "亡灵"]):
        库.学习(名, 图, i)
    assert 库.提示(图, 10) is None
    assert 库.提示(图 * 0, 10) is None


def test_同账号新档排除未解锁满级升级中():
    from 模块.名称识别 import 研究禁用
    from 模块.账号档案 import 档案, 条目

    a = 档案(
        "",
        100,
        16,
        8,
        [
            条目(1, "飞龙", "兵种", "主世界", 9, 上限=9),
            条目(2, "雷电飞龙", "兵种", "主世界", 2, 上限=5, 完成时间=300),
        ],
    )
    assert {"飞龙", "雷电飞龙", "隐形法术"} <= 研究禁用(a, 101)
    assert not 研究禁用(a, 100000)


def test_指标不记录原始文字():
    from 模块.名称识别 import 统计

    ctx = NS()
    统计(ctx, "研究", "未识别", "私密名字")
    assert "私密名字" not in repr(vars(ctx))


def test_存档重载与容量():
    from 模块.外观记忆 import 外观库, 最多条目
    import json

    库 = 外观库()
    rng = np.random.default_rng(77)
    for i in range(最多条目 + 5):
        图 = rng.integers(0, 255, (26, 26, 3), dtype=np.uint8)
        库.学习("飞龙", 图, i)
    库.学习("飞龙", 图, 500)
    新 = 外观库(json.loads(json.dumps(库.样本)))
    assert len(新.样本) == 最多条目 and 新.提示(图, 501) == "飞龙"
