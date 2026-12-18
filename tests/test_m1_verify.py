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
    字 = [[("将治疗胡须升至11级？", (398, 44)), ("确认", (625, 504)), ("2000", (625, 532))]]
    monkeypatch.setattr(任务, "_读文字", lambda *a: 字.pop() if 字 else [])
    assert not 任务.升级英雄装备(c) and c._装备待复核 is True
    字.append([("将治疗胡须升至11级？", (398, 44)), ("确认", (625, 504)), ("2000", (625, 532))])
    assert not 任务.升级英雄装备(c)          # 10 分钟内不再点同一件
    c.点击已确认安全按钮.assert_called_once()


def test_新版装备标题和费用栏():
    from 任务流程.日常.装备升级 import 查找安全装备升级按钮
    import numpy as np

    图 = np.zeros((600, 800, 3), np.uint8)
    字 = [
        ("将治疗胡须升至11级？", (398, 44)),
        ("确认", (625, 504)),
        ("2000", (625, 532)),
    ]
    assert 查找安全装备升级按钮(图, 字, "治疗胡须", 10)[0] == (625, 504)
    assert not 查找安全装备升级按钮(图, 字, "治疗胡须", 9)[0]
    assert not 查找安全装备升级按钮(图, 字, "治疗书卷", 10)[0]
    assert not 查找安全装备升级按钮(
        图, 字 + [("需要7级铁匠铺", (360, 400))], "治疗胡须", 10
    )[0]
    图[530:536, 608:616] = (0, 0, 255)
    assert not 查找安全装备升级按钮(图, 字, "治疗胡须", 10)[0]


def test_纯动画或其他标题不算当前装备():
    from 模块.升级验收 import 装备已升级

    assert not 装备已升级(
        "暗黑魔球", 2, [("暗黑魔球已升至3级！", (395, 420)), ("7级地震金靴", (399, 43))]
    )
