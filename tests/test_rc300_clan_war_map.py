"""rc300：部落战地图只看状态（12/19 02:19 实机，名字已打码）。"""
import time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 任务流程.日常 import 部落战 as 战, 日常公共, 面板工具
from 数据库.任务数据库 import 任务数据库
from 模块 import 英雄保留
from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 页面识别器

根 = Path(__file__).resolve().parents[1]


def _图(名):
    return cv2.imdecode(np.fromfile(根 / "tests" / "fixtures" / "rc300" / f"{名}.jpg", np.uint8), 1)


@pytest.fixture(scope="module")
def 读():
    from 任务流程.日常.战斗糕点 import _读文字
    from 模块.检测.OCR识别器.rapidocr_onnxruntime import RapidOCR

    引擎 = RapidOCR()
    ctx = NS(获取OCR引擎=lambda: 引擎, op=NS(_原始截图缓存=None))
    return lambda 图: 战.读地图(图, _读文字(ctx, 图, 战.横幅区域))


@pytest.mark.parametrize("名", ["我方地图_准备日_观战", "敌方地图_准备日_观战"])
def test_实机地图读得出阶段和观战(读, 名):
    果 = 读(_图(名))
    assert 果["状态"] == "准备日" and 果["观战"] is True and 2300 <= 果["剩余秒"] <= 2400


@pytest.mark.parametrize("名", ["我方地图_准备日_观战", "敌方地图_准备日_观战"])
def test_地图不再认成战斗结算(名):
    识别器 = 页面识别器(模板匹配引擎())
    assert 识别器.识别(_图(名)).页面 == "部落战地图"


def test_别的画面不会认成部落战地图(读):
    for 文件 in ("cloud_search_with_home_button_rc182.jpg", "home_max_zoom_rc182.png"):
        图 = cv2.resize(cv2.imread(str(根 / "tests" / "fixtures" / 文件)), (800, 600))
        assert 页面识别器._部落战地图分数(图) < 0.6
    assert 读(np.zeros((600, 800, 3), np.uint8)) is None


def _字(*文):
    return [(x, (400, 80)) for x in 文]


def test_战斗日和打完():
    图 = _图("敌方地图_准备日_观战")
    assert 战.读地图(图, _字("12小时30分钟")) == {"状态": "战斗日", "剩余秒": 45000, "观战": False}
    assert 战.读地图(图, _字("战争结束"))["状态"] == "无"
    assert 战.读地图(np.zeros((600, 800, 3), np.uint8), _字("12小时30分钟")) is None


@pytest.fixture
def 环境(tmp_path, monkeypatch):
    库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    日常公共.写入任务记录(库, 战.状态键, {"状态": "准备日", "截止": time.time() + 4000, "时间": time.time(), "来源": "主页倒计时"})
    ctx = NS(数据库=库, 设置=NS(是否每天读活动列表=True), 点击已确认安全按钮=Mock(return_value=True),
             脚本延时=Mock(), 置脚本状态=Mock())
    monkeypatch.setattr(战, "_截图", lambda c: None)
    monkeypatch.setattr(面板工具, "截图", lambda c: None)
    monkeypatch.setattr(战, "_读文字", lambda *a: [])
    monkeypatch.setattr(战, "_是主世界主页", lambda *a: True)
    monkeypatch.setattr(面板工具, "是主世界主页", lambda *a: True)
    monkeypatch.setattr("任务流程.日常.面板工具.关到主页", Mock(return_value=True))
    return ctx, 库


def test_观战的这场不用留王_参战的要留(环境, monkeypatch):
    ctx, 库 = 环境
    monkeypatch.setattr(战, "读地图", lambda *a: {"状态": "准备日", "剩余秒": 2400, "观战": True})
    assert 英雄保留.排位或部落战期间(库)[0] is True
    assert 战.看地图(ctx)["观战"] is True
    assert [调.args for 调 in ctx.点击已确认安全按钮.call_args_list] == [战.图标坐标, 战.回营坐标]
    assert 英雄保留.排位或部落战期间(库)[0] is False
    assert 战.看地图(ctx) is None                       # 冷却里不重复进
    日常公共.写入任务记录(库, 战.记录键, {"下次检查时间": 0})
    monkeypatch.setattr(战, "读地图", lambda *a: {"状态": "战斗日", "剩余秒": 80000, "观战": False})
    战.看地图(ctx)
    assert 英雄保留.排位或部落战期间(库) == (True, "部落战战斗日")
    assert "未确认个人进攻次数" in ctx.置脚本状态.call_args.args[0]
    assert "在名单里" not in ctx.置脚本状态.call_args.args[0]
    assert 日常公共.读取任务记录(库, 战.状态键)["剩余进攻"] is None


def test_没认出地图就回主页_不改状态(环境, monkeypatch):
    ctx, 库 = 环境
    monkeypatch.setattr(战, "读地图", lambda *a: None)
    assert 战.看地图(ctx) is None
    assert ctx.点击已确认安全按钮.call_args_list[0].args == 战.图标坐标 and ctx.点击已确认安全按钮.call_count == 1
    assert 日常公共.读取任务记录(库, 战.状态键)["来源"] == "主页倒计时"


def test_没有部落战或开关没开不进去(环境):
    ctx, 库 = 环境
    ctx.设置.是否每天读活动列表 = False
    assert 战.看地图(ctx) is None
    ctx.设置.是否每天读活动列表 = True
    日常公共.写入任务记录(库, 战.状态键, {"状态": "无", "截止": 0})
    assert 战.看地图(ctx) is None
    ctx.点击已确认安全按钮.assert_not_called()


@pytest.mark.parametrize("文", [(), ("观战模式",), ("准备日",), ("战斗日", "准备日", "20分钟"), ("已结束", "20分钟")])
def test_横幅缺失或冲突不清空状态(文):
    assert 战.读地图(_图("敌方地图_准备日_观战"), _字(*文)) is None


@pytest.mark.parametrize("文,余", [
    (("我的剩余进攻次数：2/2",), 2), (("個人剩餘進攻次數：1",), 1), (("本人剩余进攻0次",), 0),
    (("全团剩余进攻次数：1",), None), (("剩余进攻次数：1",), None), (("本人剩余进攻2/1",), None),
    (("我的剩余进攻：1", "我的剩余进攻：0"), None), (("本人剩余进攻", "2"), None),
])
def test_个人次数只采明确记录(文, 余):
    assert 战.个人进攻次数(_字(*文)) == 余


@pytest.mark.parametrize("余", [0, 1, 2])
def test_次数明确只提醒不攻击(环境, monkeypatch, 余):
    ctx, 库 = 环境
    monkeypatch.setattr(战, "_截图", lambda *_: _图("敌方地图_准备日_观战"))
    monkeypatch.setattr(面板工具, "截图", lambda *_: _图("敌方地图_准备日_观战"))
    monkeypatch.setattr(战, "_读文字", lambda *_: _字("战斗日", "12小時", "5分钟", f"本人剩余进攻次数：{余}"))
    assert 战.看地图(ctx)["剩余秒"] == 43500
    assert 日常公共.读取任务记录(库, 战.状态键)["剩余进攻"] == 余
    assert ("请手动进攻" in ctx.置脚本状态.call_args.args[0]) == bool(余)
    assert [调.args for 调 in ctx.点击已确认安全按钮.call_args_list] == [战.图标坐标, 战.回营坐标]


def test_横幅空白仍能从确认地图回营且保留旧状态(环境, monkeypatch):
    ctx, 库 = 环境
    旧 = 日常公共.读取任务记录(库, 战.状态键)
    monkeypatch.setattr(战, "_截图", lambda *_: _图("敌方地图_准备日_观战"))
    monkeypatch.setattr(面板工具, "截图", lambda *_: _图("敌方地图_准备日_观战"))
    assert 战.看地图(ctx) is None
    assert 日常公共.读取任务记录(库, 战.状态键) == 旧
    assert [调.args for 调 in ctx.点击已确认安全按钮.call_args_list] == [战.图标坐标, 战.回营坐标]
