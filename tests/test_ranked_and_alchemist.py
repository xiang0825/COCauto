"""排位状态只读不点；炼金转换只点“转换”，绝不碰下面的宝石升级。"""
from pathlib import Path
from types import SimpleNamespace

import cv2
import pytest

from 任务流程.主世界打鱼 import 排位状态
from 任务流程.日常 import 炼金转换 as 炼金
from 模块.检测.OCR识别器 import 安全OCR引擎
from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 页面识别器

根 = Path(__file__).parents[1]
夹具 = 根 / "tests" / "fixtures" / "account"


def _图(名):
    return cv2.resize(cv2.imread(str(夹具 / f"{名}.jpg")), (800, 600), interpolation=cv2.INTER_AREA)


@pytest.fixture(scope="module")
def 引擎():
    return 安全OCR引擎(), 页面识别器(模板匹配引擎(图片库路径=str(根 / "img")))


def _上下文(引擎, 取图, 点击):
    库, 日志 = {}, []
    ocr, 识别器 = 引擎
    return SimpleNamespace(
        op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: 取图()), 获取OCR引擎=lambda: ocr,
        _获取点击页面识别器=lambda: 识别器, 点击已确认安全按钮=点击, 脚本延时=lambda _毫秒: None,
        置脚本状态=日志.append, 日志=日志, 库=库, 设置=SimpleNamespace(黑油储存上限=500_000),
        数据库=SimpleNamespace(
            获取最新完整状态=lambda: SimpleNamespace(状态数据=dict(库)),
            更新状态=lambda 键, 值: 库.update({键: 值}),
        ),
    )


def _不许点(*_a, **_k):
    raise AssertionError("只读流程不应点击")


# ---------------------------------------------------------------- 排位
def test_真实页面读出未开放且只提醒一次(引擎):
    上下文 = _上下文(引擎, lambda: _图("mode_ranked_closed"), _不许点)
    结果 = 排位状态.顺手读取(上下文)
    assert 结果["状态"] == "未开放" and 结果["剩余秒"] == 39 * 3600
    assert len(上下文.日志) == 1 and "还没开放" in 上下文.日志[0]
    assert 排位状态.顺手读取(上下文) is None      # 半小时内不重复读
    上下文._排位下次读取 = 0
    排位状态.顺手读取(上下文)
    assert len(上下文.日志) == 1


@pytest.mark.parametrize("文们,状态", [
    (["排位战", "立即报名！"], "可报名"), (["排位战", "进攻", "剩余3天2小时"], "可进攻"),
    (["排位战", "结算中"], "没见过"), (["排位战", "立即报名！", "离开始还有", "5小时"], "未开放"),
])
def test_状态判断(文们, 状态):
    assert 排位状态.解析([(文, (0, 0)) for 文 in 文们])["状态"] == 状态
    assert 排位状态.解析([("常规战", (0, 0))]) is None


def test_解析联赛和场次():
    结果 = 排位状态.解析([(文, (0, 0)) for 文 in ("排位战", "泰坦 26", "10/12", "进攻", "剩余5天3小时")])
    assert 结果["状态"] == "可进攻" and 结果["联赛"] == "泰坦26"
    assert (结果["场次"], 结果["总场次"]) == (10, 12)
    单 = 排位状态.解析([(文, (0, 0)) for 文 in ("排位战", "立即报名！", "剩余12场", "飞龙联赛")])
    assert 单["状态"] == "可报名" and 单["联赛"] == "飞龙联赛" and (单["场次"], 单["总场次"]) == (12, None)
    # 异常大数字不当成场次
    错 = 排位状态.解析([(文, (0, 0)) for 文 in ("排位战", "12/99", "进攻")])
    assert (错["场次"], 错["总场次"]) == (None, None)


def test_读取出错不影响进攻():
    assert 排位状态.顺手读取(SimpleNamespace()) is None


@pytest.mark.parametrize("颜色", [None, (60, 200, 90), (40, 160, 245), (200, 60, 180), (220, 130, 40)])
def test_排位按钮换颜色也认得出普通对战(颜色):
    图 = _图("mode_ranked_closed")
    if 颜色:
        图[408:482, 260:437] = 颜色
    点 = 页面识别器.定位主世界战斗模式普通按钮(图)
    assert 点 and 60 < 点[0] < 190 and 420 < 点[1] < 475


def test_主页和其他页不误认成模式页():
    for 名 in ("home", "alchemist", "settings", "more_top", "clan_tab"):
        assert 页面识别器.定位主世界战斗模式普通按钮(_图(名)) is None, 名


# ---------------------------------------------------------------- 炼金
满 = {"黑油": 500_000, "金币": 14_000_000}
峰 = {"金币": 31_000_000}


def test_只在黑油快满且金币装得下时换():
    assert 炼金.现在该换(满, 峰, 500_000)
    assert not 炼金.现在该换({**满, "黑油": 55_492}, 峰, 500_000)
    assert not 炼金.现在该换({**满, "金币": 25_000_000}, 峰, 500_000)
    assert not 炼金.现在该换({}, {}, 500_000) and not 炼金.现在该换(满, 峰, 0)


def test_主页找得到帮手小屋_别的页面找不到():
    点 = 炼金.找入口(_图("home"), "帮手小屋")
    assert abs(点[0] - 342) < 6 and abs(点[1] - 372) < 8
    assert 炼金.找入口(_图("settings"), "帮手小屋") is None


def _炼金场景(引擎, 页图=None):
    状态, 点击 = {"页": "home"}, []

    def 取图():
        return 页图[状态["页"]] if 页图 and 状态["页"] in 页图 else _图(状态["页"])

    def 点(x, y, **_k):
        页 = 状态["页"]
        点击.append((页, x, y))
        if 页 == "home" and abs(x - 342) < 8:
            状态["页"] = "helper_bar"
        elif 页 == "helper_bar" and 450 < x < 525 and 415 < y < 520:
            状态["页"] = "alchemist"
        elif 页 == "alchemist" and 618 < x < 710 and 418 < y < 458:
            状态["页"] = "done"
        elif 页 in ("alchemist", "done") and 690 < x < 726 and 25 < y < 70:
            状态["页"] = "home"
        else:
            raise AssertionError(f"点到了不该点的地方：{页} {x},{y}")
        return True

    return _上下文(引擎, 取图, 点), 状态, 点击


def test_完整转换并回主页(引擎):
    完成 = _图("alchemist")
    完成[500:560, 630:725] = (60, 60, 60)      # “空闲中！”消失
    上下文, 状态, 点击 = _炼金场景(引擎, {"done": 完成})
    assert 炼金.尝试转换(上下文, 满, 峰), 上下文.日志
    assert 状态["页"] == "home"
    次数 = len(点击)
    assert not 炼金.尝试转换(上下文, 满, 峰) and len(点击) == 次数


def test_目标不是金币或来源不是黑油就不换(引擎):
    for 位置, 颜色 in ((炼金.目标图标, (200, 40, 200)), (炼金.来源图标, (200, 40, 200))):
        图 = _图("alchemist")
        图[位置[1] - 25:位置[1] + 25, 位置[0] - 25:位置[0] + 25] = 颜色
        上下文, 状态, 点击 = _炼金场景(引擎, {"alchemist": 图})
        assert not 炼金.尝试转换(上下文, 满, 峰)
        assert 状态["页"] == "home" and not any(页 == "alchemist" and x < 690 for 页, x, _ in 点击)


def test_出错不抛出(引擎, monkeypatch):
    上下文, _, 点击 = _炼金场景(引擎)
    monkeypatch.setattr(炼金, "找入口", lambda *_: 1 / 0)
    assert not 炼金.尝试转换(上下文, 满, 峰) and 点击 == []
