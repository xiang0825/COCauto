from unittest.mock import Mock

import pytest
from test_daily_capital_raid import 构造, 点
from 任务流程.日常 import 都城突袭 as 突袭, 日常公共
from 线程.自动化机器人 import 自动化机器人
from 应用 import 任务计划


def test_托管入口():
    设置 = 任务计划.玩家设置()
    assert 设置.托管参加已开启突袭 is True
    assert 设置.托管自动捐都城金币 is True
    assert 设置.是否自动查看部落战状态 is True
    字段们 = {项.字段 for 项 in 任务计划.主界面参数表["account_hosting"].字段}
    assert {"托管参加已开启突袭", "托管自动捐都城金币"} <= 字段们
    for 键 in ("capital_donate", "capital_raid"):
        assert "还不能用" not in 任务计划.任务计划定义映射[键].名称


@pytest.mark.parametrize(
    "场景",
    [
        "正常",
        "外层已启用",
        "关闭",
        "未校准",
        "未开启",
        "已用完",
        "冷却",
        "非周末",
        "无次数",
        "停机",
    ],
)
def test_托管出击只用本人免费次数(场景, monkeypatch, tmp_path):
    t, c, g = 构造(剩余=0 if 场景 == "无次数" else 2)
    c.设置.是否开启账号托管 = True
    c.设置.满仓自动顺手刷墙 = False
    c.设置.托管参加已开启突袭 = 场景 != "关闭"
    c.设置.托管自动捐都城金币 = False
    c._托管巡检根目录 = tmp_path
    c._启用任务键集合 = {
        "account_hosting",
        "event",
        "main_star_bonus",
        "ranked_battle",
        "main_resource",
        "night_star_bonus",
        "night_resource",
    }
    if 场景 == "外层已启用":
        c._启用任务键集合.add("capital_raid")
    if 场景 == "未校准":
        t.参数["calibrated"] = False
    if 场景 == "停机":
        c.停止事件.is_set = lambda: True
    if 场景 == "未开启":
        原 = t.OCR
        t.OCR = lambda 图, 区: (
            [("发起突袭", (700, 540))]
            if tuple(区) == tuple(t.参数["突袭入口区域"])
            else 原(图, 区)
        )
    if 场景 in ("冷却", "已用完"):
        日常公共.写入任务记录(
            c.数据库,
            "capital_raid",
            dict(
                周末=t._周末(),
                次数用完=场景 == "已用完",
                下次检查时间=10**10 if 场景 == "冷却" else 0,
            ),
        )
    monkeypatch.setattr(突袭, "是否突袭周末", lambda *a, **kw: 场景 != "非周末")
    monkeypatch.setattr(突袭, "读取参数", lambda: t.参数)
    monkeypatch.setattr(突袭, "都城突袭任务", lambda ctx: t)
    from 模块 import 停摆检查, 托管巡检日志

    monkeypatch.setattr(停摆检查, "查一遍", Mock())
    monkeypatch.setattr(托管巡检日志, "记录巡检事件", Mock())
    机 = 自动化机器人.__new__(自动化机器人)
    机.数据库, 机.停止事件 = c.数据库, c.停止事件
    机._执行托管前置内政 = Mock(return_value=True)
    机._日常任务前确认主世界 = Mock(return_value=True)
    assert 机._执行账号托管任务(c, None, 1)
    c.请求任务计划等待.assert_not_called()
    if 场景 == "正常":
        assert 点(c).count((680, 560)) == 2 and g.剩余 == 0
        assert g.页面 == "主页"
    elif 场景 == "未开启":
        assert (700, 540) not in 点(c) and g.页面 == "主页"
    elif 场景 == "无次数":
        assert (680, 560) not in 点(c) and g.页面 == "主页"
    else:
        assert not 点(c)


def test_只有地图标题剑标数字同时匹配才认五次():
    t, c, g = 构造()
    t.参数["新版突袭地图"] = True

    def 看(图, 区):
        return {
            (300, 0, 510, 82): [("突袭进攻中", (400, 42))],
            (695, 480, 800, 600): [("突袭信息", (740, 553))],
            (695, 426, 800, 600): [("S", (739, 462))],
        }.get(tuple(区), [])

    t.OCR = 看
    assert t._读剩余次数(g.图) is None
    g.图[448:477, 723:769] = 日常公共.读取图片("日常/都城模板/免费次数5.png")
    assert t._读剩余次数(g.图) == 5
    g.图[448:477, 723:747] = 0
    assert t._读剩余次数(g.图) is None
    assert not 点(c)


def test_新版地图选择与进攻复核():
    t, c, g = 构造()
    t.参数["新版突袭地图"] = True
    t.参数["战区列表"] = [{"名称": "戈仑石场", "区域": [100, 152, 648, 477]}]
    行 = [("66%", (170, 258)), ("戈仑石场", (194, 284)), ("未解锁", (500, 180))]
    t.OCR = lambda 图, 区: 行
    assert t._候选战区(g.图) == ("戈仑石场", 66, (194, 326))
    行[0] = ("100%", (170, 258))
    assert not t._候选战区(g.图)
    行[:] = [
        ("戈仑石场", (273, 550)),
        ("66%★★★", (237, 514)),
        ("侦察", (386, 532)),
        ("详细信息", (554, 531)),
        ("进攻", (470, 532)),
    ]
    g.图[490:575, 185:615] = 193
    for 序, x in enumerate((261, 282, 304)):
        g.图[510:521, x - 5 : x + 5] = 255 if 序 < 1 else 55
    assert t._选中战区相符(g.图, ("戈仑石场", 66, None))
    assert not t._选中战区相符(g.图, ("法师山谷", 66, None))
    行.append(("发起突袭", (320, 530)))
    assert not t._选中战区相符(g.图, ("戈仑石场", 66, None))
    assert not 点(c)
