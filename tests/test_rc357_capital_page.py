"""rc357：都城画面要认得出来，停在都城时会自己回家；捐献窗口不让通用护栏拦。

12/23 实机：都城被认成夜世界主页、战斗结算；捐献窗被认成活动弹窗，「贡献」和关闭都点不下去。
"""
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

from 任务流程.日常 import 都城捐金币, 日常公共
from 任务流程.世界跳转.世界识别器 import 世界识别器
from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 页面识别器
from 模块.检测.都城识别 import 在都城

样本 = "tests/回放样本/16比9/"


def _图(名):
    return cv2.resize(cv2.imdecode(np.fromfile(样本 + 名, np.uint8), cv2.IMREAD_COLOR), (800, 600), interpolation=cv2.INTER_AREA)


@pytest.mark.parametrize("名", ["capital_home_20261211.jpg", "capital_peak_district_20261211.jpg"])
def test_都城地图和城区都认得_不是夜世界(名):
    图 = _图(名)
    assert 在都城(图) and 世界识别器(模板匹配引擎()).识别(图).当前世界 != "夜世界"
    assert 页面识别器(模板匹配引擎()).识别(图).页面 == "部落都城"


def test_主页和搜索画面不是都城():
    for 名 in ("loot_cart_home_20261211.jpg", "main_search_clouds_20261126_184242.jpg"):
        assert not 在都城(_图(名))


def _上下文(monkeypatch, 画面们, 字们, 最后="主世界主页"):
    点了 = []
    monkeypatch.setattr(都城捐金币, "在都城", lambda 图: 图 == "都城")
    导 = 都城捐金币.都城导航
    画面, 字 = list(画面们), list(字们)
    monkeypatch.setattr(导, "截图", lambda 自: 画面.pop(0) if 画面 else "家")
    monkeypatch.setattr(导, "OCR或空", lambda 自, 图, 区: [(字.pop(0), (53, 562))])
    monkeypatch.setattr(导, "点击前护栏", lambda *a: True)
    monkeypatch.setattr(导, "点击", lambda 自, x, y, 说, **k: 点了.append((x, y)) or True)
    return NS(识别点击画面=lambda 强制=False: NS(页面=最后)), 点了


def test_停在城区_先点地图再点回营(monkeypatch):
    上, 点了 = _上下文(monkeypatch, ["都城", "都城", "家"], ["地图", "回营"])
    assert 都城捐金币.都城回家(上) and len(点了) == 2


def test_左下角不是回家的按钮_不乱点(monkeypatch):
    上, 点了 = _上下文(monkeypatch, ["都城"], ["商店"])
    assert not 都城捐金币.都城回家(上) and not 点了


def test_已确认的窗口走安全按钮通道():
    走 = []
    务 = 日常公共.日常面板任务基类.__new__(日常公共.日常面板任务基类)
    务.参数 = {"点击后等待毫秒": 0}
    务.上下文 = NS(点击=lambda *a, **k: 走.append("通用") or True, 点击已确认安全按钮=lambda *a: 走.append("已确认") or True,
                置脚本状态=lambda *a: None)
    assert 务.点击(1, 2, "贡献", 已确认=True) and 务.点击(1, 2, "别的")
    assert 走 == ["已确认", "通用"]


@pytest.mark.parametrize("做成,没进去,要", [(True, "", "成功"), (True, "拖动后也没看到都城飞艇", "未命中或失败"), (False, "", "失败")])
def test_都城两项如实进巡检账本(monkeypatch, 做成, 没进去, 要):
    from 模块 import 托管巡检日志
    from 线程.自动化机器人 import 自动化机器人

    记 = []
    monkeypatch.setattr(托管巡检日志, "记录巡检事件", lambda 上, **k: 记.append(k))
    自动化机器人._记都城巡检(NS(), "capital_donate", NS(没进去=没进去), 做成)
    assert 记[0]["状态"] == 要 and 记[0]["任务名"] == "都城捐金币" and 记[0]["原因"] == 没进去
