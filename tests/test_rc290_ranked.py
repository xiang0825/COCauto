"""rc290：排位军队页「2/4!」读成「2/40」打不了；排位前换上空闲英雄；账本过点没核对的英雄不算空闲。"""
import time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import pytest

from 任务流程.主世界打鱼 import 排位状态
from 任务流程.主世界打鱼.打开进攻页面 import 打开进攻页面任务
from 任务流程.日常 import 日常公共
from 任务流程.军队配置 import 出战英雄
from 数据库.任务数据库 import 任务数据库
from 模块 import 英雄保留
from 模块.检测.OCR识别器 import 安全OCR引擎
from 线程.自动化机器人 import 自动化机器人

夹具 = Path(__file__).parent / "fixtures"


@pytest.fixture
def 库(tmp_path):
    return 任务数据库(str(tmp_path / "t.db"))


@pytest.mark.parametrize("要求,剩天,通过", [(2, 2.7, True), (3, 2.7, False), (2, 6, False)])
def test_实机排位军队页_两个王_援军35比40(库, 要求, 剩天, 通过):
    引擎 = 安全OCR引擎()
    日常公共.写入任务记录(库, 排位状态.任务键, {
        "状态": "可进攻", "场次": 7, "总场次": 12, "最近星数": [1, 1], "截止": time.time() + 剩天 * 86400})
    ctx = NS(数据库=库, 设置=NS(排位部落战保留英雄数=要求), op=NS(最近截图耗时秒=0.15), 获取OCR引擎=lambda: 引擎)
    原因 = 打开进攻页面任务._排位就绪检查(ctx, cv2.imread(str(夹具 / "rc290" / "排位军队页_两个王.png")), time.monotonic())
    assert (原因 == "") is 通过, 原因
    assert "无法确认" not in 原因                 # 以前「2/4」读成「2/40」
    if 要求 == 3:
        assert "2/3" in 原因
    if 剩天 == 6:
        assert "援军" in 原因


def _账本(完工, 读菜单):
    return {"进行中项目": {
        "a": {"世界": "主世界", "类别": "建筑", "名称": "写箭女皇", "预计完成时间戳": 完工, "记录时间戳": 完工 - 80000},
        "b": {"世界": "主世界", "类别": "建筑", "名称": "战宠小屋", "预计完成时间戳": 完工 + 90000, "记录时间戳": 读菜单}}}


def test_账本过点但没再看过菜单_先不算空闲(库):
    现在 = time.time()
    档 = NS(时间=现在 - 30000, 某类=lambda 类: [NS(名称=名, 完成时间=0) for 名 in ("野蛮人之王", "弓箭女皇", "亡灵王子")])
    日常公共.写入任务记录(库, 排位状态.任务键, {"状态": "可进攻", "场次": 7, "总场次": 12, "截止": 现在 + 86400})
    过点 = 现在 - 600
    可以, 原因 = 英雄保留.可以再升英雄(库, 档, _账本(过点, 过点 - 5000), 2, 现在=现在)
    assert not 可以 and "弓箭女皇" in 原因
    assert 英雄保留.可以再升英雄(库, 档, _账本(过点, 过点 + 60), 2, 现在=现在)[0]       # 之后看过菜单，里面没有她
    assert 英雄保留.英雄出战情况(档, _账本(过点, 过点 - 5000), 现在=现在)[1] == set()   # 去军队页看一眼不受影响


def test_排位前先换上空闲英雄(monkeypatch):
    机 = 自动化机器人.__new__(自动化机器人)
    机.数据库 = None
    monkeypatch.setattr(自动化机器人, "设置", None, raising=False)
    机._进入并确认主世界 = Mock(return_value=True)
    顺序 = []
    monkeypatch.setattr(出战英雄, "需要补位", lambda c: (True, "能上场 3 个"))
    monkeypatch.setattr("线程.自动化机器人.编辑军队任务", lambda c: NS(补齐出战英雄=lambda: 顺序.append("补")))
    monkeypatch.setattr("线程.自动化机器人.主世界打鱼任务", lambda c: NS(执行=lambda: 顺序.append(c._仅排位赛任务) or True))
    ctx = NS(置脚本状态=Mock())
    assert 机._执行排位赛计划(ctx, None) is True
    assert 顺序 == ["补", True] and ctx._仅排位赛任务 is False


def test_排位没准备好_看三次就走_十五分钟内改打普通战(库, monkeypatch):
    任务 = 打开进攻页面任务.__new__(打开进攻页面任务)
    任务.模板识别 = Mock()
    画 = cv2.imread(str(夹具 / "rc290" / "排位军队页_两个王.png"))
    ctx = NS(op=NS(获取屏幕图像cv=lambda *a, **k: 画), 点击=Mock(return_value=True), 脚本延时=Mock(), 日志=[],
            识别点击画面=lambda **_: NS(页面="军队配置页", 世界=None, 可信度=0.9), _本场为排位赛=True,
            停止事件=NS(is_set=lambda: False))
    ctx.置脚本状态 = lambda 文, *a, **k: ctx.日志.append(文)

    def 不行(c, 图, **k):
        c._军队未满待机 = True
        return False

    看 = Mock(side_effect=不行)
    monkeypatch.setattr(任务, "_检测攻击按钮", lambda 图: (707, 535))
    monkeypatch.setattr(任务, "_检查军队容量", 看)
    monkeypatch.setattr(任务, "_超时后接管已进入战斗", lambda *a, **k: False)
    关, 清 = Mock(), Mock()
    monkeypatch.setattr(任务, "_关闭军队配置页回主页", 关)
    monkeypatch.setattr(任务, "_清除陈旧自动配兵签名", 清)
    assert 任务._等待并点击攻击按钮(ctx) is True
    assert 看.call_count == 3 and not ctx.点击.called           # 以前每次白等 42 秒
    关.assert_called_once()
    清.assert_not_called()                                      # 缺王、缺援军不用重新配兵
    assert 800 < ctx._排位没就绪到 - time.monotonic() <= 900

    日常公共.写入任务记录(库, 排位状态.任务键, {"状态": "可进攻", "场次": 7, "总场次": 12, "截止": time.time() + 86400})
    ctx.数据库, ctx.设置 = 库, NS(是否自动打排位赛=True, 是否自动报名排位赛=False, 排位赛每日最多场次=12)
    字 = [("排位战", (347, 387)), ("搜索对手", (349, 437)), ("7/12", (350, 463))]
    assert 排位状态.检查是否可打排位(ctx, 文字们=字)["动作"] == "无"
    ctx._排位没就绪到 = time.monotonic() - 1
    assert 排位状态.检查是否可打排位(ctx, 文字们=字)["动作"] == "进攻"


def test_空档打仗_当天星级领过也保持拿星打法(monkeypatch):
    from 任务流程.日常 import 主世界星级奖励

    monkeypatch.setattr(排位状态, "顺手读取", lambda c: None)
    monkeypatch.setattr(主世界星级奖励, "记录模式页读数", lambda c, r: 8 * 3600.0)
    ctx = NS(_拿星模式=True, _空档拿星=True, 局部OCR=lambda 区: [])
    打开进攻页面任务._读取胜利之星状态(ctx)
    assert ctx._拿星模式 is True
    ctx._空档拿星 = False                      # 每日拿星任务：领过了就按普通打
    打开进攻页面任务._读取胜利之星状态(ctx)
    assert ctx._拿星模式 is False


def test_空档打到排位_不算没拿到符石(库, monkeypatch):
    from 任务流程.日常 import 每日领取

    机 = 自动化机器人.__new__(自动化机器人)
    机.数据库 = 库
    monkeypatch.setattr(自动化机器人, "设置", NS(是否自动铸造活动=True), raising=False)
    monkeypatch.setattr(每日领取, "铸造活动进行中", lambda: True)
    机._进入并确认主世界 = 机._断线时恢复游戏连接 = 机._清理残留英雄升级详情 = Mock(return_value=True)
    每日领取.记符石(库, 47, 70)
    monkeypatch.setattr("线程.自动化机器人.主世界打鱼任务", lambda c: NS(执行=lambda: True))
    ctx = NS(置脚本状态=Mock(), _本场为排位赛=True)
    机._空档打仗攒符石(ctx, None)
    assert 机._空档没拿到 == 0
    ctx._本场为排位赛 = False
    机._空档打仗攒符石(ctx, None)
    assert 机._空档没拿到 == 1
