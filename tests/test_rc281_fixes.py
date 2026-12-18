"""rc281：刷墙后取消选中、英雄提交记录、载入画面、清障避船、城墙价格吞字。"""
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import cv2
import numpy as np
import pytest

from 任务流程.基础任务框架 import 任务上下文
from 任务流程.升级城墙 import 城墙升级任务
from 任务流程.日常 import 清理障碍物
from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务
from 模块 import 英雄保留
from 模块.检测.OCR识别器 import 安全OCR引擎

夹具 = Path(__file__).parent / "fixtures"
现在 = 1_797_575_000.0


def test_镜头在悬崖树林时找得到空白点():
    图 = cv2.imread(str(夹具 / "rc281" / "城墙选中_镜头在悬崖树林.png"))
    点 = 任务上下文.查找外围地形空白点(图)
    assert 点 is not None and 130 <= 点[0] <= 670 and 90 <= 点[1] <= 360


@pytest.mark.parametrize("名", ["home_zoomed_in_rc182.png", "home_wall_selected_build_menu_open_rc183.png",
                               "night_wall_selected_base_rc182.png", "rc277/主页_金矿有气泡.png",
                               "rc179_zoom/home_zoomed_sea_edge.jpg"])
def test_没有大片树林时不乱点(名):
    图 = cv2.imread(str(夹具 / 名))
    assert 图 is not None and 任务上下文.查找大片树林空白点(图) is None


def test_载入画面认得出_主页不算():
    任务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
    任务.上下文 = NS(获取OCR引擎=lambda: 安全OCR引擎())
    读 = lambda 名: cv2.resize(cv2.imread(str(夹具 / 名)), (800, 600))
    assert 任务._是载入画面(读("rc281/重连载入画面.jpg"))
    assert not 任务._是载入画面(读("rc277/主页_金矿有气泡.png"))
    assert not 任务._是载入画面(读("enemy_loot_search_rc170.png"))


def _档(时间=0.0):
    项们 = [NS(名称=名, 完成时间=0) for 名 in ("野蛮人之王", "弓箭女皇", "大守护者", "飞盾战神", "亡灵王子")]
    return NS(时间=时间, 某类=lambda 类: 项们 if 类 == "英雄" else [])


def test_刚提交的英雄按提交算_账本更新后听账本():
    旧 = {"进行中项目": {"a": {"世界": "主世界", "名称": "飞盾战神", "预计完成时间戳": 现在 - 600, "记录时间戳": 现在 - 9000}}}
    提交 = {"飞盾战神": 现在 - 300}
    assert 英雄保留.英雄出战情况(_档(), 旧, 现在=现在)[1] == set()                       # 修复前的误判
    assert 英雄保留.英雄出战情况(_档(), 旧, 提交记录=提交, 现在=现在)[1] == {"飞盾战神"}
    # 提交之后又读过一次建造菜单、已完工 → 听账本
    新 = {"进行中项目": {"a": {**旧["进行中项目"]["a"], "记录时间戳": 现在 - 100, "预计完成时间戳": 现在 - 10}}}
    assert 英雄保留.英雄出战情况(_档(), 新, 提交记录=提交, 现在=现在)[1] == set()
    # 账号档案更新得更晚、显示没在升级 → 听档案
    assert 英雄保留.英雄出战情况(_档(现在 - 50), 旧, 提交记录=提交, 现在=现在)[1] == set()


def test_记录英雄提交写进任务记录():
    库 = {}
    数据库 = NS(获取最新完整状态=lambda: NS(状态数据=dict(库)), 更新状态=lambda 键, 值: 库.update({键: 值}))
    英雄保留.记录英雄提交(数据库, "飞盾战神", 现在)
    assert 英雄保留._读记录(数据库, 英雄保留.提交记录键) == {"飞盾战神": {"时间": 现在}}


def test_城墙两种价格吞字按大的算():
    任务 = 城墙升级任务.__new__(城墙升级任务)
    框 = lambda x, 文: ([[x - 40, 420], [x + 40, 420], [x + 40, 440], [x - 40, 440]], 文, 0.95)
    assert 任务.解析城墙升级费用([框(487, "1250000"), 框(575, "11250000")]) == (11250000, 11250000)
    assert 任务.解析城墙升级费用([框(487, "250000"), 框(575, "250000")]) == (250000, 250000)


def test_船压在HUD里也要避开():
    class 假入口:
        def __init__(self, _c): pass
        def 查找世界入口(self, _图):
            self._HUD内入口候选 = (104, 442)
            return False, (0, 0), 0.0

    with patch("任务流程.世界跳转.到夜世界任务.到夜世界任务", 假入口):
        assert 清理障碍物._世界入口位置(NS(), np.zeros((600, 800, 3), np.uint8), False) == (104, 442)


def test_误入夜世界自己返回():
    执行 = Mock(return_value=True)
    with patch("任务流程.世界跳转.到主世界任务.到主世界任务", lambda _c: NS(执行=执行)):
        夜 = NS(识别点击画面=lambda 强制=True: NS(页面="夜世界主页"), 置脚本状态=Mock())
        assert 清理障碍物._误入夜世界后返回(夜, 1, 2)
        主 = NS(识别点击画面=lambda 强制=True: NS(页面="未知"), 置脚本状态=Mock())
        assert not 清理障碍物._误入夜世界后返回(主, 1, 2)
    执行.assert_called_once()


@pytest.mark.parametrize("名, 法术", [("rc279/军队页_英雄1of4_三个在升级.png", (10, 11)), ("coc_army_config_live_ui.png", (11, 11))])
def test_法术容量旁边有感叹号也读得对(名, 法术):
    from 任务流程.军队配置.编辑军队 import 编辑军队任务

    图 = cv2.resize(cv2.imread(str(夹具 / 名)), (800, 600), interpolation=cv2.INTER_AREA)
    引擎 = 安全OCR引擎()
    任务 = 编辑军队任务.__new__(编辑军队任务)
    任务.上下文 = NS(op=NS(获取屏幕图像cv=lambda *_a, **_k: 图), 获取OCR引擎=lambda: 引擎, 脚本延时=lambda _ms: None)
    assert 任务._读取人口("法术") == 法术
