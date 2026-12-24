"""rc339：工人全忙时自动用书；黑油快满时启用超级兵、进阵容比较；选中着建筑时先取消选中再拉远。

截图是 2026-12-22 13:33～13:41 实机。
"""
import time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 任务流程.日常 import 日常公共, 用书, 超级兵
from 数据库.任务数据库 import 任务数据库
from 模块 import 账号模式
from 模块.学习 import 配兵探索

夹具 = Path(__file__).parent / "fixtures" / "rc339"


@pytest.fixture(scope="module")
def 引擎():
    from 模块.检测.OCR识别器.rapidocr_onnxruntime import RapidOCR

    return RapidOCR()


@pytest.fixture(scope="module")
def 读(引擎):
    from 任务流程.日常.战斗糕点 import _读文字

    ctx = NS(获取OCR引擎=lambda: 引擎)

    def 看(名):
        图 = cv2.imdecode(np.fromfile(夹具 / f"{名}.jpg", np.uint8), 1)
        return 图, _读文字(ctx, 图, 用书.全屏)

    return 看


# ---------------------------------------------------------------- 书

def _框(文, x, y):
    return [[[x - 20, y - 6], [x + 20, y - 6], [x + 20, y + 6], [x - 20, y + 6]], 文, 0.9]


菜单 = [
    _框("建筑和英雄", 693, 22), _框("圣水收集器", 614, 61), _框("1小时4分", 766, 59), _框("大守护者", 610, 95),
    _框("8小时7分", 766, 92), _框("写新文皇", 610, 127), _框("11小时41分", 766, 126), _框("飞盾战神", 611, 159),
    _框("19小时32分", 766, 157), _框("铁匠铺", 607, 191), _框("2天2小时", 770, 189), _框("建议升级", 695, 216),
    _框("亡灵王子", 640, 240), _框("2天", 770, 240),
]


def test_读升级中_名字读花的按完工时间到档案里找():
    现在 = 1_000_000.0
    女皇 = NS(名称="弓箭女皇", 类别="英雄", 世界="主世界", 完成时间=现在 + 11 * 3600 + 40 * 60)
    行 = 用书.读升级中(菜单, NS(升级中=lambda _: [女皇]), 现在)
    assert [(项.名称, 项.类别) for 项 in 行] == [
        ("圣水收集器", "建筑"), ("大守护者", "英雄"), ("弓箭女皇", "英雄"), ("飞盾战神", "英雄"), ("铁匠铺", "建筑")]
    assert 行[-1].点 == (607, 191) and 行[-1].剩余秒 == 50 * 3600
    assert all(项.名称 != "写新文皇" for 项 in 用书.读升级中(菜单, None, 现在))      # 没档案就不猜


def test_书给剩得最久的_快好的先留着():
    行 = 用书.读升级中(菜单, None)
    assert [项.名称 for 项 in 用书.挑目标(行)] == ["铁匠铺", "飞盾战神"]
    assert 用书.挑目标([用书.在升("兵营", "建筑", 30 * 3600, (0, 0)), 用书.在升("大守护者", "英雄", 8 * 3600, (0, 0))]) == []


def test_建筑的书只认蓝底按钮_绿底花宝石的不点(读):
    图, 字 = 读("铁匠铺_蓝书绿宝石")
    点 = 用书.建筑书按钮(图, 字, "铁匠铺")
    assert 点 is not None and abs(点[0] - 206) <= 4 and 500 <= 点[1] <= 545
    assert 用书.建筑书按钮(图, 字, "兵营") is None
    没书 = 图.copy()
    没书[470:580, 170:240] = 90
    assert 用书.建筑书按钮(没书, 字, "铁匠铺") is None      # 剩下那个「立即完成」是花宝石的


def test_英雄窗认出英雄之书(读):
    图, 字 = 读("飞盾战神_英雄之书")
    assert 用书.英雄窗里(字, "飞盾战神") and 用书.英雄书在(图, 字, "飞盾战神")
    assert not 用书.英雄书在(图, 字, "大守护者")
    灰 = 图.copy()
    灰[487:560, 378:490] = 90
    assert not 用书.英雄书在(灰, 字, "飞盾战神")


def test_确认窗_东西对得上而且是蓝按钮才点(读):
    图, 字 = 读("建筑之书确认窗")
    assert 用书.确认窗对得上(图, 字, "建筑之书", "铁匠铺")
    assert not 用书.确认窗对得上(图, 字, "建筑之书", "兵营")
    assert not 用书.确认窗对得上(图, 字, "英雄之书", "铁匠铺")
    绿 = 图.copy()
    绿[335:420, 325:470] = (60, 200, 120)
    assert not 用书.确认窗对得上(绿, 字, "建筑之书", "铁匠铺")
    图, 字 = 读("英雄之书确认窗")
    assert 用书.确认窗对得上(图, 字, "英雄之书", "飞盾战神")


@pytest.fixture
def 环境(tmp_path, monkeypatch):
    from 任务流程.建筑升级.更新工人状态 import 更新工人状态任务

    库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    库.更新状态("工人状态", {"空闲工人": 0, "工人总数": 5, "更新时间": time.time()})
    monkeypatch.setattr(更新工人状态任务, "执行", lambda self: True)
    monkeypatch.setattr("任务流程.日常.面板工具.关到主页", Mock(return_value=True))
    ctx = NS(数据库=库, 账号模式=账号模式.新手号, 置脚本状态=Mock(), 设置=NS(黑油储存上限=0))
    return ctx, 库


def _记(库, 键):
    return 日常公共.读取任务记录(库, 键)


def test_用书_只在工人全忙时用_用完马上重导档案(环境, monkeypatch):
    ctx, 库 = 环境
    monkeypatch.setattr(用书.用书任务, "_开菜单", lambda self: 菜单)

    def 用(self, 项):
        忙 = int(库.获取最新完整状态().状态数据["工人状态"]["空闲工人"])
        库.更新状态("工人状态", {"空闲工人": 忙 + 1, "工人总数": 5, "更新时间": time.time()})
        return "用了"

    monkeypatch.setattr(用书.用书任务, "用一本", 用)
    monkeypatch.setattr("模块.托管决策脑.清除进行中项目", Mock())
    monkeypatch.setattr("模块.账号档案.读取最新", lambda: None)
    日常公共.写入任务记录(库, "keep_busy", {"上次账号刷新时间": 123.0, "别的": 1})
    assert 用书.自动用书(ctx)
    上次 = _记(库, 用书.任务键)["上次"]
    assert "建筑之书已使用，铁匠铺当场升完（省 50 小时）" in 上次 and "飞盾战神" in 上次
    assert _记(库, "keep_busy")["上次账号刷新时间"] == 0.0 and _记(库, "keep_busy")["别的"] == 1
    assert 用书.自动用书(ctx) and "还有空工人" in _记(库, 用书.任务键)["上次"]


def test_没书就隔久点再看_大号不动(环境, monkeypatch):
    ctx, 库 = 环境
    monkeypatch.setattr(用书.用书任务, "_开菜单", lambda self: 菜单)
    monkeypatch.setattr(用书.用书任务, "用一本", lambda self, 项: "没有书")
    monkeypatch.setattr("模块.账号档案.读取最新", lambda: None)
    assert 用书.自动用书(ctx)
    assert _记(库, 用书.任务键)["下次检查时间"] - time.time() > 11 * 3600
    ctx.账号模式 = 账号模式.大号
    开 = Mock()
    monkeypatch.setattr(用书.用书任务, "_开菜单", 开)
    assert 用书.自动用书(ctx) and not 开.called


def test_英雄之书的按钮点一下没反应就再点(monkeypatch):
    """12/22 实机：前两下没反应，第三下才弹确认窗。"""
    项 = 用书.在升("飞盾战神", "英雄", 70000, (610, 159))
    点过 = []
    任务 = 用书.用书任务.__new__(用书.用书任务)
    任务.上下文 = NS()
    任务._公共_点击建造菜单安全点 = lambda *a, **k: True
    任务._点 = lambda 点, 等: 点过.append(点) or True
    任务._读 = lambda: ("图", "确认窗" if len(点过) >= 3 else "英雄窗")
    monkeypatch.setattr(用书, "英雄窗里", lambda 字, 名: 字 == "英雄窗")
    monkeypatch.setattr(用书, "英雄书在", lambda 图, 字, 名: 字 == "英雄窗")
    monkeypatch.setattr(用书, "确认窗对得上", lambda 图, 字, 书, 名: 字 == "确认窗")
    assert 任务.用一本(项) == "用了"
    assert 点过 == [用书.英雄书按钮] * 3 + [用书.确认按钮坐标]


# ---------------------------------------------------------------- 超级兵

def test_超级兵列表认出能启用的和已启用几种(读):
    图, 字 = 读("超级兵列表_0生效")
    assert 超级兵.是超级兵列表(字) and 超级兵.已启用几种(字) == (0, 2)
    x, y = 超级兵.找卡片(图, 字, "超级飞龙")
    assert abs(x - 622) <= 4 and 500 < y <= 540
    assert 超级兵.找卡片(图, 字, "超级野蛮人") is None          # 灰的，没解锁
    assert 超级兵.已启用几种(读("超级兵列表_1生效")[1]) == (1, 2)


@pytest.mark.parametrize("名,点", [("主页_强化炉", (260, 172)), ("主页_强化炉启用中", (171, 141))])
def test_靠红顶小屋找到强化炉_启用中也认得(名, 点):
    """炉子上的「强化」只有 14×8 像素，OCR 读不到，启用后还换成倒计时。"""
    图 = cv2.imdecode(np.fromfile(夹具 / f"{名}.jpg", np.uint8), 1)
    x, y = 超级兵.找炉子(图)
    assert abs(x - 点[0]) <= 3 and abs(y - 点[1]) <= 3


def test_看不到小屋或炉子被左边按钮挡住就不点():
    图 = cv2.imdecode(np.fromfile(夹具 / "捏合滑进树林_选中帮手小屋.jpg", np.uint8), 1)
    assert 超级兵.找炉子(图) is None
    图 = cv2.imdecode(np.fromfile(夹具 / "主页_强化炉.jpg", np.uint8), 1)
    左移 = cv2.warpAffine(图, np.float32([[1, 0, -180], [0, 1, 0]]), (800, 600))
    assert 超级兵.找炉子(左移) is None


def test_启用窗和确认窗_价格必须是两万五黑油(读):
    图, 字 = 读("超级飞龙启用窗")
    assert 超级兵.启用窗对得上(图, 字, "超级飞龙")
    assert not 超级兵.启用窗对得上(图, 字, "火箭气球兵")
    assert not 超级兵.启用窗对得上(图, [("250" if 文 == "25000" else 文, 点) for 文, 点 in 字], "超级飞龙")
    图, 字 = 读("超级飞龙确认窗")
    assert 超级兵.确认窗对得上(图, 字, "超级飞龙")
    assert not 超级兵.确认窗对得上(图, 字, "火箭气球兵")


def _战绩(库, 表):
    配兵探索.保存探索状态(库, {"主世界": {"阵容统计": 表, "当前阵容": "", "锁定最佳": ""}})


def _项(场, 星, 两星):
    return {"场次": 场, "总星": 场 * 星, "均星": 星, "两星数": 两星, "三星数": 0, "总摧毁": 场 * 60.0}


def test_黑油快满才试超级兵_试输了不续_最好就常用(环境):
    _, 库 = 环境
    _战绩(库, {"闪电雷龙空军": _项(60, 1.55, 30)})
    assert 超级兵.该启用哪个(库, 320_000, 320_000)[0] == "超级飞龙"
    assert 超级兵.该启用哪个(库, 200_000, 320_000)[0] == ""
    _战绩(库, {"闪电雷龙空军": _项(60, 1.55, 30), "超级飞龙气球": _项(15, 1.0, 3)})
    兵, 原因 = 超级兵.该启用哪个(库, 320_000, 320_000)
    assert not 兵 and "不如现在的阵容" in 原因
    _战绩(库, {"闪电雷龙空军": _项(60, 1.55, 30), "超级飞龙气球": _项(15, 2.2, 13)})
    assert 超级兵.该启用哪个(库, 150_000, 320_000)[0] == "超级飞龙"
    assert 超级兵.该启用哪个(库, 60_000, 320_000)[0] == ""
    日常公共.写入任务记录(库, 超级兵.任务键, {"到期": {"超级飞龙": time.time() + 86400}})
    assert "还在生效" in 超级兵.该启用哪个(库, 320_000, 320_000)[1]


def test_超级兵打满8场才算试输(环境):
    """rc348：选阵容那边改成打满 8 场才淘汰，这边还按 3 场就不续，试到一半会断。"""
    _, 库 = 环境
    for 场, 该 in ((5, "超级飞龙"), (8, "")):
        _战绩(库, {"闪电雷龙空军": _项(60, 1.55, 30), "超级飞龙气球": _项(场, 0.4, 0)})
        assert 超级兵.该启用哪个(库, 320_000, 320_000)[0] == 该


def test_超级兵只在生效期内进候选(环境):
    _, 库 = 环境
    档 = NS(某类=lambda 类, 世界: [NS(名称="飞龙", 等级=10, 上限=11)] if 类 == "兵种" else [])
    assert "超级飞龙气球" not in 配兵探索.候选主世界阵容(档, 超级兵.生效中(库))
    日常公共.写入任务记录(库, 超级兵.任务键, {"到期": {"超级飞龙": time.time() + 3600}})
    assert "超级飞龙气球" in 配兵探索.候选主世界阵容(档, 超级兵.生效中(库))
    日常公共.写入任务记录(库, 超级兵.任务键, {"到期": {"超级飞龙": time.time() + 300}})
    assert "超级飞龙气球" not in 配兵探索.候选主世界阵容(档, 超级兵.生效中(库))


def test_已启用的窗读出剩余时间_不当成能启用(读):
    图, 字 = 读("超级飞龙窗_已启用")
    assert 超级兵.已启用剩余秒(字, "超级飞龙") == 2 * 86400 + 23 * 3600 + 26 * 60
    assert 超级兵.已启用剩余秒(字, "火箭气球兵") is None
    assert not 超级兵.启用窗对得上(图, 字, "超级飞龙")           # 那个位置现在是「取消」，绝不能点
    assert 超级兵.已启用剩余秒(读("超级飞龙启用窗")[1], "超级飞龙") is None


def test_第一次先看有没有自己启用过的_有就不花黑油(环境, monkeypatch):
    ctx, 库 = 环境
    库.更新状态("家乡资源", {"黑油": 320_000})
    monkeypatch.setattr("模块.运行节流与复盘.主世界黑油上限", lambda *a: 320_000)
    monkeypatch.setattr(超级兵, "_关掉", lambda ctx: True)
    monkeypatch.setattr(超级兵, "看已启用", lambda ctx: {"超级飞龙": time.time() + 2 * 86400})
    启用 = Mock()
    monkeypatch.setattr(超级兵, "启用", 启用)
    assert 超级兵.自动启用超级兵(ctx) and not 启用.called
    assert 超级兵.生效中(库) == {"超级飞龙"}


def test_列表没打开就过几小时再看_不会当成没启用去花黑油(环境, monkeypatch):
    ctx, 库 = 环境
    库.更新状态("家乡资源", {"黑油": 320_000})
    monkeypatch.setattr(超级兵, "_关掉", lambda ctx: True)
    monkeypatch.setattr(超级兵, "看已启用", lambda ctx: None)
    启用 = Mock()
    monkeypatch.setattr(超级兵, "启用", 启用)
    assert not 超级兵.自动启用超级兵(ctx) and not 启用.called
    assert "到期" not in _记(库, 超级兵.任务键)      # 下次还会先看


def test_启用成功记下到期时间(环境, monkeypatch):
    ctx, 库 = 环境
    库.更新状态("家乡资源", {"黑油": 320_000})
    monkeypatch.setattr("模块.运行节流与复盘.主世界黑油上限", lambda *a: 320_000)
    monkeypatch.setattr(超级兵, "_关掉", lambda ctx: True)
    monkeypatch.setattr(超级兵, "看已启用", lambda ctx: {})
    monkeypatch.setattr(超级兵, "启用", lambda ctx, 兵: ("启用了", 超级兵.有效秒))
    assert 超级兵.自动启用超级兵(ctx)
    assert 超级兵.生效中(库) == {"超级飞龙"}
    assert 超级兵.自动启用超级兵(ctx) and 超级兵.生效中(库) == {"超级飞龙"}      # 再看一次不会把到期时间丢掉


def test_关窗只点红叉_一层层关(读, monkeypatch):
    页 = [读("超级飞龙窗_已启用"), 读("超级兵列表_1生效"), (None, [])]
    点过 = []
    monkeypatch.setattr(超级兵, "_读", lambda ctx: 页[len(点过)])
    monkeypatch.setattr(超级兵, "_点", lambda ctx, 点, 等: 点过.append(点) or True)
    monkeypatch.setattr("任务流程.日常.面板工具.关到主页", lambda *a, **k: True)
    assert 超级兵._关掉(NS())
    assert 点过 == [超级兵.兵种窗关闭坐标, 超级兵.列表关闭坐标]


def test_超级飞龙有卡片模板_配得出来():
    from 任务流程.军队配置 import 编辑军队, 阵容预设

    图 = cv2.imdecode(np.fromfile(夹具 / "配兵页_超级飞龙.jpg", np.uint8), 1)
    点, 分 = 编辑军队.查找兵种卡片(图, "超级飞龙")
    assert abs(点[0] - 437) <= 3 and 分 >= 0.9
    assert 阵容预设.预设映射["超级飞龙气球"].关键兵种 == ("超级飞龙",)
    assert 配兵探索.按实际兵种认阵容("超级飞龙x6 + 气球兵x12") == "超级飞龙气球"


def test_战斗兵栏认得出超级飞龙_不和别的卡混():
    """12/22 14:06 实机：旧模板只有 0.70，刚过线。"""
    from 任务流程.主世界打鱼.进攻 import 进攻任务
    from 模块.检测.模板匹配器 import 模板匹配引擎

    条 = cv2.imdecode(np.fromfile(夹具 / "兵栏_超级飞龙气球.png", np.uint8), 1)      # 画面 y=484 起
    任务 = 进攻任务.__new__(进攻任务)
    任务.模板识别 = 模板匹配引擎()
    认 = lambda 左: 任务._槽位最佳模板(条[9:110, 左:左 + 56], 进攻任务.兵种模板列表)
    名, 分 = 认(124)
    assert 名 == "兵种_超级飞龙" and 分 > 0.9
    assert 认(58)[0] == "兵种_气球兵"
    assert all(认(左)[0] != "兵种_超级飞龙" for 左 in (58, 190, 254, 314, 375, 442, 503))


# ---------------------------------------------------------------- 拉远

def test_选中帮手小屋认得出来(引擎):
    from 任务流程.基础任务框架 import 任务上下文

    图 = cv2.imdecode(np.fromfile(夹具 / "捏合滑进树林_选中帮手小屋.jpg", np.uint8), 1)
    c = NS(获取OCR引擎=lambda: 引擎, _操作条按钮名=任务上下文._操作条按钮名)
    assert 任务上下文.有选中建筑(c, 图)
    assert 任务上下文.外围地形过多(任务上下文.评估最远视距外围地形(图)[1])


def test_还选中着时画面没变不算已经最远(monkeypatch):
    """12/22 13:39：双指压在按钮上，画面没变，却当成「已在最远视距」。"""
    from 任务流程.基础任务框架 import 任务上下文

    图 = cv2.imdecode(np.fromfile(夹具 / "捏合滑进树林_选中帮手小屋.jpg", np.uint8), 1)
    设备 = NS(游戏内拉远视距=lambda 次数: True)
    ctx = 任务上下文.__new__(任务上下文)
    ctx.设备, ctx.op, ctx.停止事件 = 设备, NS(获取屏幕图像cv=lambda *a, **k: 图), None
    ctx.脚本延时, ctx.保活心跳 = lambda *_: None, None
    日志 = []
    ctx.置脚本状态 = 日志.append
    ctx.有选中建筑 = lambda _图: True
    ctx._拉远前取消选中 = lambda _图: False
    ctx._满屏树林找村庄 = lambda _图: None
    assert not ctx.游戏内拉远视距(次数=3)
    assert any("还选中着建筑" in str(文) for 文 in 日志)
