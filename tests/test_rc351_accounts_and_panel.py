"""rc351：多账号按 UID 分开、轮流换号；面板跟着工人变；回放可以关。测试里的名字和 UID 都是编的。"""
import json
import os
import threading
import time
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from 应用 import 总览数据
from 数据库.任务数据库 import 任务数据库, 玩家设置
from 模块 import 多账号隔离 as 隔, 账号模式, 轮流换号

现在 = time.mktime((2026, 12, 22, 21, 0, 0, 0, 0, -1))
时 = 3600
甲标, 乙标 = "#2PP0LQ9YR", "#8UV2CJ0GQ"


@pytest.fixture
def 库(monkeypatch, tmp_path):
    monkeypatch.setenv("COCAUTO_DATA_ROOT", str(tmp_path))
    隔.重置内存状态()
    db = 任务数据库(str(tmp_path / "t.db"))
    yield db
    db.关闭本线程连接()
    隔.重置内存状态()


# ------------------------------------------------------------ 正在升级
def _档(时间, *项):
    return NS(时间=时间, 升级中=lambda _: [NS(名称=名, 世界="主世界", 类别=类, 完成时间=完) for 名, 类, 完 in 项])


def _账(同步=None, **项):
    return {"同步时间": 同步 or {}, "进行中项目": {键: {
        "名称": 名, "世界": "主世界", "类别": 类, "预计完成时间戳": 完, "记录时间戳": 记} for 键, (名, 类, 完, 记) in 项.items()}}


def test_提早结束的那个_看过菜单以后不再列():
    档 = _档(现在 - 5 * 时, ("箭塔", "建筑", 现在 + 9 * 时), ("弓箭女皇", "英雄", 现在 + 4 * 时))
    账 = _账({"主世界:建筑": 现在 - 60}, a=("弓箭女皇", "建筑", 现在 + 4 * 时, 现在 - 60))
    工人 = {"空闲工人": 4, "工人总数": 5, "更新时间": 现在 - 30}
    assert [(项.名称, 项.类别) for 项 in 总览数据.正在升级(账, 档, 现在, 工人)] == [("弓箭女皇", "英雄")]
    # 忙着的人比认得出的多：档案里那个照样补上，不能凭空少一个
    工人["空闲工人"] = 3
    assert len(总览数据.正在升级(账, 档, 现在, 工人)) == 2


def test_还没看菜单_列表比忙的人多就说有几个提早结束了():
    账 = _账({"主世界:建筑": 现在 - 时}, a=("箭塔", "建筑", 现在 + 时, 现在 - 时), b=("加农炮", "建筑", 现在 + 2 * 时, 现在 - 时))
    项们 = 总览数据.正在升级(账, None, 现在, {"空闲工人": 4, "工人总数": 5, "更新时间": 现在})
    assert len(项们) == 2 and 总览数据.提早结束几个(项们, (4, 5)) == 1
    assert 总览数据.提早结束几个(项们, None) == 0


def test_刚派出去的和同名两个都列出来():
    档 = _档(现在 - 2 * 时, ("加农炮", "建筑", 现在 + 3 * 时))
    账 = _账(None, a=("加农炮", "建筑", 现在 + 3 * 时, 现在 - 2 * 时), b=("加农炮", "建筑", 现在 + 30 * 时, 现在 - 60),
            c=("弓箭女皇", "建筑", 现在 + 50 * 时, 现在 - 50))
    项们 = 总览数据.正在升级(账, 档, 现在)
    assert [(项.名称, 项.类别) for 项 in 项们] == [("加农炮", "建筑"), ("加农炮", "建筑"), ("弓箭女皇", "英雄")]


def test_吃过研究药水_用更新的那个时间():
    档 = _档(现在 - 5 * 时, ("飞龙", "兵种", 现在 + 80 * 时))
    账 = _账(None, a=("飞龙", "实验室", 现在 + 48 * 时, 现在 - 60))
    项, = 总览数据.正在升级(账, 档, 现在)
    assert 项.完成时间 == 现在 + 48 * 时 and 项.类别 == "实验室"


def test_实验室空了_旧档案里的研究不再列():
    档 = _档(现在 - 5 * 时, ("飞龙", "兵种", 现在 + 80 * 时))
    账 = _账({"主世界:实验室": 现在 - 60})
    assert 总览数据.正在升级(账, 档, 现在, {"空闲工人": 5, "工人总数": 5, "实验室空闲": 1, "更新时间": 现在}) == []


def test_账本同名第二个另记一条(tmp_path):
    from 模块 import 托管决策脑 as 脑

    for 秒, 新派 in ((3600, True), (7200, True)):
        脑.记录进行中项目(世界="主世界", 类别="建筑", 名称="加农炮", 剩余秒=秒, 新派=新派, 根目录=tmp_path)
    assert len(脑.读取档案(tmp_path)["进行中项目"]) == 2
    assert 脑.多记了几个(1, 根目录=tmp_path) == 1 and 脑.多记了几个(2, 根目录=tmp_path) == 0
    脑.批量同步建造菜单升级中项目("主世界", "建筑", [("加农炮", 7000)], 看全了=True, 根目录=tmp_path)
    assert len(脑.读取档案(tmp_path)["进行中项目"]) == 1 and 脑.同步时间("主世界", "建筑", 根目录=tmp_path) > 0
    脑.批量同步建造菜单升级中项目("主世界", "建筑", [], 看全了=True, 根目录=tmp_path)
    assert 脑.读取档案(tmp_path)["进行中项目"] == {}


def test_顺手看工人_变了就写_旧图和换号前的图不写(库):
    from 任务流程.建筑升级 import 顺手看工人 as 看

    说 = []
    上下文 = NS(数据库=库, 置脚本状态=lambda 文, *_: 说.append(文))
    起 = time.time()
    库.更新状态("工人状态", {"空闲工人": 0, "工人总数": 5, "更新时间": 起, "实验室空闲": 0, "实验室总数": 1})
    看._写(上下文, {"空闲工人": 1, "工人总数": 5}, 起 - 1)
    看._写(上下文, {"空闲工人": 1, "工人总数": 3}, 起 + 1)
    读 = lambda: 库.获取最新完整状态().状态数据["工人状态"]
    assert 读()["空闲工人"] == 0 and not 说
    看._写(上下文, {"空闲工人": 1, "工人总数": 5}, 起 + 2)
    assert 读()["空闲工人"] == 1 and 读()["实验室总数"] == 1 and "1/5" in 说[0]
    隔.按标签绑定(甲标, "AlphaKing", 数据库=库), 隔.按标签绑定(乙标, "BetaAlt", 数据库=库)
    看._写(上下文, {"空闲工人": 3, "工人总数": 5}, 起 + 0)
    assert not 读()


def test_工人比账本空得多才打开菜单对(库, monkeypatch, tmp_path):
    from 任务流程.建筑升级 import 对升级列表 as 对
    from 模块 import 托管决策脑 as 脑

    开 = []
    monkeypatch.setattr(对, "对升级列表任务", lambda 上: NS(对=lambda: 开.append(1) or True))
    上下文 = NS(数据库=库, 置脚本状态=lambda *_: None, _托管巡检根目录=tmp_path)
    脑.记录进行中项目(世界="主世界", 类别="建筑", 名称="箭塔", 剩余秒=9000, 根目录=tmp_path)
    此刻 = time.time()
    库.更新状态("工人状态", {"空闲工人": 4, "工人总数": 5, "更新时间": 此刻})
    assert not 对.有出入就对(上下文, 此刻) and not 开
    库.更新状态("工人状态", {"空闲工人": 5, "工人总数": 5, "更新时间": 此刻})
    assert 对.有出入就对(上下文, 此刻) and 开 == [1]
    assert not 对.有出入就对(上下文, 此刻 + 60) and 开 == [1]


# ------------------------------------------------------------ UID
def test_标签认错字按长得像的换回来_容一个字():
    assert 隔.规范标签(" #2ppolq9yr ") == 甲标
    assert 隔.标签相同(甲标, "#2PP0LQ9YV") and 隔.标签相同(甲标, "#2PP0LQ9Y")
    assert not 隔.标签相同(甲标, 乙标) and not 隔.标签相同("", "")
    assert 隔.规范标签("联赛奖励") == "" and 隔.规范标签("#12") == ""


def test_UID没变只是改名_不切也不清数据(库):
    隔.按标签绑定(甲标, "AlphaKing", 数据库=库)
    库.更新状态("战斗学习", {"场次": 88})
    r = 隔.按标签绑定(甲标, "全新名字", 数据库=库)
    assert not r["切换"] and r["改名"] and 隔.当前账号信息()["显示名"] == "全新名字"
    assert 库.获取最新完整状态().状态数据["战斗学习"] == {"场次": 88}


def test_两个号的数据分开存_回来原样接上(库):
    隔.按标签绑定(甲标, "AlphaKing", 数据库=库)
    for 金 in (22_000_000, 21_000_000):
        库.更新状态("家乡资源", {"金币": 金, "圣水": 1, "黑油": 1, "识别成功": True})
    库.更新状态("工人状态", {"空闲工人": 0, "工人总数": 5})
    库.更新状态("以后才加的状态", {"a": 1})
    库.更新状态("过夜早报", {"共用": 1})
    设 = 库.获取设置()
    设.不闲建筑优先级 = ["箭塔"]
    库.保存设置(设)

    r = 隔.按标签绑定(乙标, "BetaAlt", 数据库=库)
    数 = 库.获取最新完整状态().状态数据
    assert r["切换"] and r["是新账号"] and not 数["工人状态"] and not 数["以后才加的状态"] and 数["过夜早报"] == {"共用": 1}
    assert 库.获取近期家乡资源峰值()["金币"] == 0          # 别拿第一个号的峰值当这个号的仓库大小
    assert 库.获取设置().不闲建筑优先级 == []
    库.更新状态("家乡资源", {"金币": 30_000_000, "圣水": 1, "黑油": 1, "识别成功": True})
    assert 隔.按标签绑定(甲标, "AlphaKing", 数据库=库)["已恢复快照"]
    数 = 库.获取最新完整状态().状态数据
    assert 数["工人状态"]["工人总数"] == 5 and 数["以后才加的状态"] == {"a": 1}
    assert 库.获取近期家乡资源峰值()["金币"] == 22_000_000 and 库.获取设置().不闲建筑优先级 == ["箭塔"]


def test_同名不同号_UID分得开(库):
    隔.按标签绑定(甲标, "SameName", 数据库=库)
    r = 隔.按标签绑定(乙标, "SameName", 数据库=库)
    assert r["切换"] and len(隔.列出全部账号槽()) == 2


def test_没见过的号先保守_单独改了才放开(库):
    设置 = 玩家设置(账号模式="新手号", 是否开启账号托管=True)
    隔.按标签绑定(甲标, "AlphaKing", 数据库=库)
    assert 账号模式.当前模式(设置) == 账号模式.新手号
    新 = 隔.按标签绑定(乙标, "BetaAlt", 数据库=库)["槽键"]
    assert 账号模式.当前模式(设置) == 账号模式.大号
    assert not 账号模式.可以升王(账号模式.当前模式(设置)) and 账号模式.允许托管派工人("大号", 设置)
    隔.设置账号选项(新, 角色="新手号")
    assert 账号模式.当前模式(设置) == 账号模式.新手号
    隔.设置账号选项(新, 角色="乱写的")
    assert 隔.当前角色() == "新手号"


def test_看名字像换了号_先看UID再定(库):
    隔.按标签绑定(甲标, "AlphaKing", 数据库=库)
    上下文 = NS(数据库=库, 设置=None)
    读 = []

    def 名片(_):
        读.append(1)
        return {"名": "BetaAlt", "标签": 乙标}

    # 动画盖住名字认成别的字：UID 一样，什么都不动，也不拿认错的字改名
    r = 隔._看过标签再定(上下文, "收果", lambda _: {"名": "", "标签": 甲标})
    assert not r["切换"] and 隔.当前账号信息()["显示名"] == "AlphaKing"
    assert 隔._看过标签再定(上下文, "BetaAlt", 名片)["切换"] and 读 == [1]
    # UID 读不出来：先不动，三次都读不出才退回只看名字
    空 = lambda _: None
    assert [隔._看过标签再定(上下文, "AlphaKing", 空).get("切换") for _ in range(3)] == [False, False, True]


def test_看够次数时只说要看标签_自己不切(库):
    起 = 1_000_000.0
    for i in range(6):
        隔.切换或绑定账号("AlphaKing", 数据库=库, 现在=起 + i * 100)
    结果 = [隔.切换或绑定账号("BetaAlt", 数据库=库, 现在=起 + 1000 + i * 60, 先看标签=True) for i in range(3)]
    assert 结果[-1].get("要看标签") and 隔.当前激活槽键() == "default"


# ------------------------------------------------------------ 换号页
名单文字 = [("切换ID", (586, 74)), ("SomeSupercellName", (545, 159)), ("BetaAlt", (529, 192)), ("27", (746, 187)),
        ("19级大本营", (507, 222)), ("OtherIdName", (536, 302)), ("AlphaKing", (514, 333)), ("16级大本营", (506, 366)),
        ("其他账号", (580, 440)), ("登录Supercell ID", (558, 550))]


def test_认名单_登录按钮不算():
    from 任务流程.日常 import 切换账号

    名单 = 切换账号.解析名单(名单文字 + [("18级大本营", (506, 580))])
    assert [(卡["名"], 卡["大本营"]) for 卡 in 名单] == [("BetaAlt", 19), ("AlphaKing", 16)]
    assert all(卡["y"] < 400 for 卡 in 名单)
    assert 切换账号.挑卡片(名单, {"显示名": "AlphaKing"})["大本营"] == 16
    assert 切换账号.挑卡片(名单, {"显示名": "认不出的字", "大本营": 19})["名"] == "BetaAlt"
    assert 切换账号.挑卡片(名单, {"显示名": "没有的号", "大本营": 12}) is None
    同名 = [{"名": "Same", "大本营": 16, "y": 190}, {"名": "Same", "大本营": 16, "y": 330}]
    assert 切换账号.挑卡片(同名, {"显示名": "Same", "大本营": 16}) is None      # 分不清就不点


def test_认名片_只认标签那一行():
    from 任务流程.日常 import 切换账号

    assert 切换账号.解析名片([("AlphaKing", (388, 107)), (甲标, (399, 125))]) == {"名": "AlphaKing", "标签": 甲标, "在": (399, 125)}
    assert 切换账号.解析名片([("SUPERCELL", (388, 107)), ("打开", (399, 125))]) is None


def _假设备(monkeypatch, 库, 页面们):
    """页面们：依次出现的 (标签栏文字, 名片, 名单)；记录点了哪里。"""
    from 任务流程.日常 import 切换账号 as 换

    点 = []
    monkeypatch.setattr(换, "_截图", lambda _: np.zeros((600, 800, 3), np.uint8))
    monkeypatch.setattr(换, "_是主世界主页", lambda *_: True)
    monkeypatch.setattr(换, "_读文字", lambda *_: [("设置", (633, 48))])
    monkeypatch.setattr(换, "_关闭", lambda _: 点.append("关"))
    monkeypatch.setattr(换, "_原文", lambda _上, _图, 区, 倍=1.5: 页面们["名片" if 区 == 换.SCID条区域 else "名单"])
    return 换, 点, NS(数据库=库, 设置=None, 脚本延时=lambda *_: None, 点击已确认安全按钮=lambda x, y: 点.append((x, y)),
                    鼠标=NS(_设备=NS(滑动=lambda *_: 点.append("滑"))), 置脚本状态=lambda *_: None)


def test_点到_先认清现在是谁_再点对的那张卡(monkeypatch, 库):
    隔.按标签绑定(甲标, "AlphaKing", 数据库=库)
    换, 点, 上下文 = _假设备(monkeypatch, 库, {"名片": [("AlphaKing", (388, 107)), (甲标, (399, 125))], "名单": 名单文字})
    assert 换.点到(上下文, {"显示名": "BetaAlt", "标签": 乙标}) == "点了"
    assert 点[-1] == (577, 190) and "关" not in 点
    assert [号["名"] for 号 in 隔.没进去过的()] == ["BetaAlt"]
    assert 隔.当前账号信息()["大本营"] == 16 and 隔.称呼(隔.当前账号信息()) == "16 本的号（UID 尾号 Q9YR）"
    点.clear()
    assert 换.点到(上下文, {"显示名": "AlphaKing", "标签": 甲标}) == "已经是了" and 点[-1] == "关"
    点.clear()
    assert 换.点到(上下文, {"显示名": "不存在", "大本营": 3}) == "没找到"
    assert 换.名单关闭钮 in 点 and all(落点 == "关" or 落点 == "滑" or 落点[1] < 540 for 落点 in 点)


def test_没绑超级细胞账号_不点双箭头(monkeypatch, 库):
    换, 点, 上下文 = _假设备(monkeypatch, 库, {"名片": [], "名单": 名单文字})
    assert 换.点到(上下文, {"显示名": "BetaAlt"}) == "打不开" and 换.换号按钮 not in 点


# ------------------------------------------------------------ 什么时候换
def _槽(键, 当前=False, 看=0.0, 到=0.0, **其他):
    return {"槽键": 键, "显示名": 键, "标签": "", "大本营": 0, "当前": 当前, "更新时间": 看, "到达时间": 到, "角色": "",
            "轮流": True, "让开到": 0.0, **其他}


def _设(**改):
    return 玩家设置(**{"轮流托管多个账号": True, "留一个工人刷墙": False, "换号时机": "工人和实验室都忙", **改})


def _忙状态(空=0, 实验室=0, 金=0):
    return {"工人状态": {"空闲工人": 空, "工人总数": 5, "实验室空闲": 实验室, "更新时间": 现在 - 60},
            "家乡资源": {"金币": 金, "圣水": 金, "储罐参考上限": {"金币": 100, "圣水": 100}}}


def test_轮流换号的规则():
    换 = lambda 设, 态, 到=现在 - 2 * 时, **其他: 轮流换号.该换到([_槽("甲", True, 到=到), _槽("乙")], 设, 态, 现在=现在, **其他)
    assert 换(_设(), _忙状态())[0]["槽键"] == "乙"
    assert 换(_设(轮流托管多个账号=False), _忙状态()) is None
    assert 换(_设(), _忙状态(), 到=现在 - 30 * 60) is None            # 还没待够
    assert 换(_设(), _忙状态(空=1)) is None and 换(_设(), _忙状态(实验室=1)) is None
    assert 换(_设(留一个工人刷墙=True), _忙状态(空=1)) is not None        # 留着刷墙的那个不算闲
    assert 换(_设(换号时机="仓库也满了"), _忙状态(金=50)) is None
    assert 换(_设(换号时机="仓库也满了"), _忙状态(金=95)) is not None
    assert 换(_设(换号时机="到时间就换"), _忙状态(空=3)) is not None
    assert 换(_设(), _忙状态(空=3), 到=现在 - 5 * 时) is not None       # 待太久，照样换
    assert 换(_设(), _忙状态(), 有事="排位还没打完") is None
    assert 换(_设(), _忙状态(), 到=现在 - 4.5 * 时, 有事="排位还没打完") is None
    assert 换(_设(), _忙状态(), 到=现在 - 6 * 时, 有事="排位还没打完") is not None
    assert 换(_设(), _忙状态(), 歇到=现在 + 1) is None
    assert 换(_设(), {}, 到=现在 - 60, 别处在用=True) is not None       # 被别的设备挤：马上让开


def test_轮到谁_不去让开中的和不参加的():
    槽们 = [_槽("甲", True), _槽("乙", 看=5, 让开到=现在 + 60), _槽("丙", 看=9), _槽("丁", 看=1, 轮流=False), _槽("戊", 看=7)]
    assert 轮流换号.轮到谁(槽们, 现在)["槽键"] == "戊"
    assert 轮流换号.轮到谁(槽们[:2], 现在) is None


def test_界面点的换号_过期和已经是它就不算():
    槽们 = [_槽("甲", True), _槽("乙")]
    assert 轮流换号.点了要换的(槽们, {"槽键": "乙", "时间": 现在 - 60}, 现在)["槽键"] == "乙"
    assert 轮流换号.点了要换的(槽们, {"槽键": "甲", "时间": 现在}, 现在) is None
    assert 轮流换号.点了要换的(槽们, {"槽键": "乙", "时间": 现在 - 7 * 时}, 现在) is None
    assert 轮流换号.点了要换的(槽们, {"槽键": "", "名": "没进去过", "时间": 现在}, 现在)["名"] == "没进去过"


def test_连着断线两次才当成别处在用():
    隔.清断线()
    隔.记断线(现在)
    assert not 隔.像在别处用着(现在 + 1)
    隔.记断线(现在 + 60)
    assert 隔.像在别处用着(现在 + 61) and not 隔.像在别处用着(现在 + 3 * 时)
    隔.清断线()
    assert not 隔.像在别处用着(现在 + 61)


def _机器人(monkeypatch, 库):
    from 线程.自动化机器人 import 自动化机器人

    人 = object.__new__(自动化机器人)
    人.数据库, 人.停止事件, 人.继续事件 = 库, threading.Event(), threading.Event()
    人.继续事件.set()
    monkeypatch.setattr(自动化机器人, "_日常任务前确认主世界", lambda *_: True)
    monkeypatch.setattr(自动化机器人, "_换号前手上的事", lambda *_: "")
    return 人


def test_点了换号_抛出重来_没换成就歇着(monkeypatch, 库):
    from 任务流程.日常 import 切换账号
    from 核心.异常 import 换号后重新开始

    人 = _机器人(monkeypatch, 库)
    隔.按标签绑定(甲标, "AlphaKing", 数据库=库)
    隔.记切换名单([{"名": "AlphaKing", "大本营": 16}, {"名": "BetaAlt", "大本营": 19}])
    说 = []
    上下文 = NS(置脚本状态=lambda 文, *_: 说.append(文), 数据库=库)
    人._看看要不要换号(上下文, None)
    assert not 说
    隔.想换到({"槽键": "", "名": "BetaAlt", "大本营": 19})
    assert 人._有人点了换号()
    monkeypatch.setattr(切换账号, "点到", lambda *_: "没找到")
    人._看看要不要换号(上下文, None)
    assert "没有这个号" in 说[-1] and 隔.想换到() is None and 隔.读取索引()["换号歇到"] > time.time()
    隔.想换到({"槽键": "", "名": "BetaAlt", "大本营": 19})
    monkeypatch.setattr(切换账号, "点到", lambda *_: "点了")
    with pytest.raises(换号后重新开始) as 抛:
        人._看看要不要换号(上下文, None)
    assert 抛.value.目标["名"] == "BetaAlt" and 抛.value.原来的["槽键"] == "default"


def test_换过去以后核对_进来就被挤就换回去(monkeypatch, 库):
    from 任务流程.日常 import 切换账号
    from 核心.异常 import 换号后重新开始

    人 = _机器人(monkeypatch, 库)
    隔.按标签绑定(甲标, "AlphaKing", 数据库=库)
    片 = {"名": "BetaAlt", "标签": 乙标}
    monkeypatch.setattr(切换账号, "读名片", lambda _: 片)
    monkeypatch.setattr(切换账号, "点到", lambda *_: "点了")
    说 = []
    上下文 = NS(置脚本状态=lambda 文, *_: 说.append(文), 数据库=库, 设置=None,
             _换号=换号后重新开始({"名": "BetaAlt"}, 隔.当前账号信息()))
    人._换号后核对(上下文)
    assert 隔.当前账号信息()["标签"] == 乙标 and "它自己的账本" in 说[-1] and 上下文._换号 is None
    # 平时开始挂机也会核对一眼
    片.update({"名": "AlphaKing", "标签": 甲标})
    人._换号后核对(上下文)
    assert 隔.当前激活槽键() == "default"
    # 换过去就连着断两次：让开，换回来
    片.update({"名": "BetaAlt", "标签": 乙标})
    隔.记断线(), 隔.记断线()
    上下文._换号 = 换号后重新开始({"标签": 乙标}, 隔.当前账号信息())
    with pytest.raises(换号后重新开始) as 抛:
        人._换号后核对(上下文)
    assert 抛.value.目标["槽键"] == "default"
    assert next(项 for 项 in 隔.列出全部账号槽() if 项["标签"] == 乙标)["让开到"] > time.time() + 7000


def test_换号后用干净的上下文重新进村(monkeypatch, 库):
    from 核心 import 任务生命周期
    from 核心.异常 import 换号后重新开始

    人 = _机器人(monkeypatch, 库)
    旧, 新, 进 = NS(op=NS(), _共享OCR引擎="引擎", _外层任务下次检查时间={"a": 1}), NS(op=NS()), []
    monkeypatch.setattr(type(人), "_初始化任务上下文", lambda self: (None, 旧))
    monkeypatch.setattr(type(人), "_建任务上下文", lambda self, 设, 说模式=True: 新)
    monkeypatch.setattr(任务生命周期, "绑定会话", lambda *_: 人.继续事件)
    monkeypatch.setattr(任务生命周期, "结束会话", lambda _人, 上: 进.append(("收尾", 上)))

    def 会话(self, 上):
        进.append(("会话", 上))
        if 上 is 旧:
            raise 换号后重新开始({"名": "BetaAlt"}, {})
        人.停止事件.set()

    monkeypatch.setattr(type(人), "_执行会话", 会话)
    人._任务流程()
    assert 进 == [("会话", 旧), ("会话", 新), ("收尾", 新)]
    assert 新._启动检查完成 and 新._共享OCR引擎 == "引擎" and not hasattr(新, "_外层任务下次检查时间")


# ------------------------------------------------------------ 战绩和回放
def test_战绩按账号分开_旧记录算第一个号(库, tmp_path):
    from 任务流程.主世界打鱼 import 战斗档案

    (tmp_path / 战斗档案.文件名).write_text("\n".join(json.dumps(项) for 项 in (
        {"时间": 1}, {"时间": 2, "账号": "default"}, {"时间": 3, "账号": "acc_x"})), encoding="utf-8")
    assert [项["时间"] for 项 in 战斗档案.读取(tmp_path)] == [1, 2]
    assert len(战斗档案.读取(tmp_path, 全部账号=True)) == 3


def test_回放关了不收图_时间和投放照记():
    from 模块.学习 import 战斗时间线

    import numpy as np

    图 = np.zeros((720, 1280, 3), np.uint8)
    for 留, 张 in ((True, 1), (False, 0)):
        线 = 战斗时间线.开始(NS(设置=NS(保存战斗回放=留)))
        线.收图(图)
        线.记投放("雷龙")
        assert len(线.图) == 张 and "雷龙" in 线.投放
    assert 玩家设置().保存战斗回放


def test_回放占用和清空_只删自己的文件夹(tmp_path):
    from 应用 import 战斗回放

    for 名 in ("100", "200", "别的东西"):
        (tmp_path / 名).mkdir()
        (tmp_path / 名 / "001.jpg").write_bytes(b"x" * 10)
    assert 战斗回放.占用(tmp_path) == (3, 30)
    assert 战斗回放.清空(tmp_path) == 2 and [项.name for 项 in tmp_path.iterdir()] == ["别的东西"]
    assert 战斗回放.占用(tmp_path / "没有") == (0, 0)


# ------------------------------------------------------------ 界面
def test_概览_别的号读离开时存的_到点的工人算空出来(库):
    from 应用 import 多账号概览
    from 模块 import 托管决策脑

    此刻 = time.time()
    隔.按标签绑定(甲标, "AlphaKing", 数据库=库)
    库.更新状态("工人状态", {"空闲工人": 0, "工人总数": 2, "实验室空闲": 0, "更新时间": 此刻})
    for 名, 秒 in (("箭塔", 600), ("加农炮", 90000)):
        托管决策脑.记录进行中项目(世界="主世界", 类别="建筑", 名称=名, 剩余秒=秒)
    隔.按标签绑定(乙标, "BetaAlt", 数据库=库)
    隔.记切换名单([{"名": "AlphaKing", "大本营": 16}, {"名": "BetaAlt", "大本营": 19}, {"名": "ThirdOne", "大本营": 9}])
    态 = 库.获取最新完整状态().状态数据
    卡们 = 多账号概览.全部账号(态, "新手号", 此刻)
    assert [(卡.名称, 卡.当前, 卡.角色, 卡.没进去过) for 卡 in 卡们] == [
        ("BetaAlt", True, "大号", False), ("AlphaKing", False, "新手号", False), ("ThirdOne", False, "大号", True)]
    assert 卡们[1].工人 == (0, 2) and len(卡们[1].升级) == 2
    后 = 多账号概览.全部账号(态, "新手号", 此刻 + 1200)[1]
    assert 后.工人 == (1, 2) and [项.名称 for 项 in 后.升级] == ["加农炮"]


@pytest.mark.parametrize("宽", [560, 1000])
def test_账号卡片_一个号窄条_两个号并排_不撑宽(宽, 库, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from 应用.多账号概览 import 账号卡
    from 界面 import 账号卡片

    app = QApplication.instance() or QApplication([])
    此刻 = time.time()
    项 = 总览数据.升级项("名字特别特别长的一个建筑", "主世界", "建筑", 此刻 + 9 * 时, 此刻)
    甲 = 账号卡("default", "AlphaKing", 甲标, 16, True, "新手号", True, 此刻, 0.0, (1, 5), 0,
              [总览数据.资源格("主世界", "金币", 5_000_000, 9_000_000)], [项] * 6)
    乙 = 账号卡("acc_b", "BetaAlt", 乙标, 19, False, "大号", True, 此刻 - 2 * 时, 0.0, (2, 6), 1, [], [项])
    控件 = 账号卡片.我的账号(lambda: None)
    try:
        控件.resize(宽, 200)
        控件.show()
        控件.写([甲], 轮流=False, 想换到=None, 运行中=True, 现在=此刻)
        assert not 控件.块们[0].忙.isVisible() and 控件.块们[0].标签.text() == 甲标
        控件.写([甲, 乙], 轮流=False, 想换到=None, 运行中=True, 现在=此刻)
        app.processEvents()
        assert 控件.minimumSizeHint().width() <= 宽
        assert 控件.格.itemAtPosition(0, 1) is not None if 宽 >= 700 else 控件.格.itemAtPosition(1, 0) is not None
        assert "4/5 在忙" in 控件.块们[0].忙.全文() and "2 小时前看过" == 控件.块们[1].状态.text()
        问 = []
        monkeypatch.setattr(账号卡片, "确认", lambda _父, _题, 文: 问.append(文) or True)
        控件.块们[1].换钮.click()
        assert "19 本" in 问[0] and 乙标 in 问[0]         # 换之前写清楚是哪个号
        assert 隔.想换到()["槽键"] == "acc_b" and "就换过去" in 控件.块们[1].状态.text()
        控件.块们[1].换钮.click()
        assert 隔.想换到() is None and 控件.块们[1].换钮.text() == "换到这个号"
    finally:
        控件.deleteLater()


def test_设置页可以给每个号单独定权限(库):
    from PySide6.QtWidgets import QApplication

    from 界面 import 账号卡片

    _app = QApplication.instance() or QApplication([])
    隔.按标签绑定(甲标, "AlphaKing", 数据库=库), 隔.按标签绑定(乙标, "BetaAlt", 数据库=库)
    表 = 账号卡片.账号权限表()
    try:
        表.载入("新手号")
        assert [行[1].currentText() for 行 in 表.行们] == ["王、书、药水我自己来", "全部交给程序"]
        表.行们[0][1].setCurrentText("全部交给程序")
        表.行们[1][2].setChecked(False)
        槽 = {项["标签"]: 项 for 项 in 隔.列出全部账号槽()}
        assert 槽[乙标]["角色"] == "新手号" and 槽[甲标]["轮流"] is False
    finally:
        表.deleteLater()


def _画UID(标签):
    """照实机字体画一条 UID：0 是圆角竖条，Q 是同样的竖条加右下角的尾巴；别的字画成方块。"""
    大 = np.full((600 * 4, 800 * 4, 3), (150, 85, 25), np.uint8)
    左, 上, 色 = 399 * 4 - 13 * len(标签), 120 * 4, (255, 190, 64)
    for 序, 字 in enumerate(标签):
        x = 左 + 序 * 26
        if 字 in "0Q":
            cv2.ellipse(大, (x + 13, 上 + 10), (9, 9), 0, 180, 360, 色, 6)
            cv2.ellipse(大, (x + 13, 上 + 28), (9, 9), 0, 0, 180, 色, 6)
            cv2.line(大, (x + 4, 上 + 10), (x + 4, 上 + 28), 色, 6)
            cv2.line(大, (x + 22, 上 + 10), (x + 22, 上 + 28), 色, 6)
            if 字 == "Q":
                cv2.line(大, (x + 14, 上 + 32), (x + 19, 上 + 45), 色, 6)
        else:
            cv2.rectangle(大, (x + 3, 上 + 2), (x + 22, 上 + 38), 色, 5)
    return cv2.resize(大, (800, 600), interpolation=cv2.INTER_AREA)


@pytest.mark.parametrize("真", ["#LLQY2VVV", "#YY00PL8QQ", "#Q0Q0LLYY", "#LYLYLYLY"])
def test_UID里的0和Q按尾巴分清(真):
    """2026-12-22 实机：识字引擎三种倍率都把 Q 读成 0，新号第一次记 UID 会写错一位。"""
    from 任务流程.日常 import 切换账号

    图 = _画UID(真)
    for 读成 in (真.replace("Q", "0"), 真.replace("0", "Q"), 真):
        assert 切换账号.分清0和Q(图, 读成, (399, 125)) == 真
    # 画面糊成一片、量不出来时不乱改
    assert 切换账号.分清0和Q(np.zeros((600, 800, 3), np.uint8), 真, (399, 125)) == 真
