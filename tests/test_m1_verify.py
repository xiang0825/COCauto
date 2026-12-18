from types import SimpleNamespace as NS
from unittest.mock import Mock
from 模块.账号档案 import 档案, 条目


def 档(级, 时间, 完成=None):
    return 档案(
        "测试", 时间, 16, 8, [条目(1, "飞龙", "兵种", "主世界", 级, 完成时间=完成)]
    )


def test_提交不同于完成():
    from 模块.升级验收 import 登记, 复核, 待核

    c = NS(_本次名称档案=档(5, 10), 置脚本状态=Mock())
    登记(c, "研究", "飞龙", 20)
    assert 待核(c, "研究", "飞龙")
    assert 复核(c, 档(6, 15)) == []
    assert 复核(c, 档(5, 25)) == []
    assert 复核(c, 档(5, 30, 60)) == [("飞龙", "进行中")]
    assert 复核(c, 档(6, 80)) == [("飞龙", "已完成")]
    assert not 待核(c, "研究", "飞龙")


def test_装备只按目标和新等级认定():
    from 模块.升级验收 import 装备已升级

    for 文 in (
        "",
        "将治疗胡须升至11级？",
        "10级治疗胡须",
        "11级治疗书卷",
        "治疗胡须已升至12级",
    ):
        assert not 装备已升级("治疗胡须", 10, [(文, (400, 52))])
    assert 装备已升级("治疗胡须", 10, [("11级治疗胡须", (400, 52))])
    assert 装备已升级("治疗胡须", 10, [("治疗胡须已升至11级！", (400, 230))])


def test_升级后窗口消失不算成功(monkeypatch):
    import numpy as np
    from 任务流程.日常 import 装备升级 as 任务

    c = NS(
        置脚本状态=Mock(), 脚本延时=Mock(), 点击已确认安全按钮=Mock(return_value=True)
    )
    a = 档案("测试", 1, 16, 8, [条目(1, "治疗胡须", "装备", "主世界", 10, 上限=18)])
    monkeypatch.setattr(任务.账号档案, "读取最新", lambda: a)
    for 名 in ("_是主世界主页", "_通过建造菜单进入铁匠铺", "关到主页"):
        monkeypatch.setattr(任务, 名, Mock(return_value=True))
    monkeypatch.setattr(任务, "_截图", lambda c: np.zeros((600, 800, 3), np.uint8))
    字 = [[("治疗胡须", (380, 60)), ("升级", (450, 470))]]
    monkeypatch.setattr(任务, "_读文字", lambda *a: 字.pop() if 字 else [])
    assert not 任务.升级英雄装备(c)
    assert not 任务.升级英雄装备(c)
    c.点击已确认安全按钮.assert_called_once()
