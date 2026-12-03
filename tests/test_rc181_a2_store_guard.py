"""rc181 A2 单元测试：商店防误点与统一危险名单补全。"""
from __future__ import annotations

import json
import threading
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from 任务流程.主世界打鱼 import 奖励宝箱
from 任务流程.基础任务框架 import 任务上下文
from 任务流程.建筑升级.升级安全识别 import (
    匹配商店付费危险词,
    定位安全升级按钮,
    商店付费危险词_规范,
)
from 任务流程.建造菜单公共 import 建造菜单公共Mixin
from 任务流程.日常 import 日常公共

仓库根 = Path(__file__).resolve().parents[1]


def _造框(x1: int, y1: int, x2: int, y2: int):
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


class _假鼠标:
    def __init__(self):
        self.移动记录 = []
        self.点击次数 = 0

    def 移动到(self, x, y):
        self.移动记录.append((x, y))

    def 左键点击(self):
        self.点击次数 += 1
        return True


def _造轻量上下文(页面名: str = "主世界主页", 可信度: float = 0.95):
    ctx = object.__new__(任务上下文)
    ctx.停止事件 = threading.Event()
    ctx.鼠标 = _假鼠标()
    ctx.键盘 = SimpleNamespace(按字符按压=lambda *_a, **_k: True)
    ctx.日志 = []
    ctx.置脚本状态 = lambda 文本: ctx.日志.append(str(文本))
    ctx.脚本延时 = lambda *_a, **_k: None
    ctx._战斗中 = False
    ctx._最近点击页面结果 = SimpleNamespace(页面=页面名, 可信度=可信度, 世界="主世界")
    ctx._点击识别截图 = np.zeros((600, 800, 3), dtype=np.uint8)
    ctx.op = SimpleNamespace(
        获取屏幕图像cv=lambda *_a, **_k: np.zeros((600, 800, 3), dtype=np.uint8)
    )
    return ctx


def test_unified_danger_keywords_block_free_craftpass_medal_trader():
    危险样本 = (
        "FREE",
        "免费领取",
        "免費禮包",
        "Craft Pass",
        "制作通行证",
        "製作通行證",
        "排位声望商店",
        "超级奖牌",
        "超級獎牌",
        "商人兑换",
        "Shiny Ore",
        "Gold Pass",
    )

    for 样本 in 危险样本:
        assert 匹配商店付费危险词(样本) is not None, f"统一商店危险词应命中：{样本}"
        assert 日常公共.含危险词(样本), f"日常公共.含危险词应拦截：{样本}"

        # 1) 定位安全升级按钮：费用区或按钮区混入危险词必须返回 None
        ocr升级 = [
            (_造框(360, 460, 440, 500), "升级"),
            (_造框(350, 420, 450, 450), "金币 500000"),
            (_造框(350, 390, 450, 415), 样本),
        ]
        assert (
            定位安全升级按钮(
                ocr升级,
                按钮区域=(300, 440, 500, 520),
                费用区域=(300, 380, 500, 460),
                按钮标签={"升级"},
            )
            is None
        ), f"定位安全升级按钮应拦截：{样本}"

        # 2) 宝箱领奖页 OCR 校验
        图 = np.zeros((600, 800, 3), dtype=np.uint8)
        ocr宝箱 = [
            (_造框(360, 495, 440, 535), "继续"),
            (_造框(300, 200, 500, 240), 样本),
        ]
        通过, _原因 = 任务上下文._校验宝箱领奖页OCR(图, ocr宝箱, (400, 515))
        assert not 通过, f"宝箱领奖页OCR校验应拦截：{样本}"

        # 3) 奖励宝箱.定位继续按钮
        assert 奖励宝箱.定位继续按钮(ocr宝箱) is None, f"奖励宝箱应拦截：{样本}"

        # 4) 建造菜单危险词检查
        assert (
            建造菜单公共Mixin._公共_包含危险词([(_造框(610, 200, 700, 230), 样本)])
            is not None
        ), f"建造菜单应拦截：{样本}"

    # 确认普通英文词（more/before/compass）和正常升级卡片不被误杀
    for 安全样本 in ("more info", "before battle", "compass", "金币 500000"):
        assert 匹配商店付费危险词(安全样本) is None
        assert not 日常公共.含危险词(安全样本)

    正常升级 = 定位安全升级按钮(
        [
            (_造框(360, 460, 440, 500), "升级"),
            (_造框(350, 420, 450, 450), "金币 500000"),
        ],
        按钮区域=(300, 440, 500, 520),
        费用区域=(300, 380, 500, 460),
        按钮标签={"升级"},
    )
    assert 正常升级 == (400, 480)

    # 5) 确认星级奖励危险词与统一词表合并，部落竞赛.json 禁点关键词已补齐
    assert set(商店付费危险词_规范).issubset(set(任务上下文.星级奖励危险词))
    assert set(商店付费危险词_规范).issubset(set(任务上下文.宝箱领奖危险词))
    竞赛配置 = json.loads(
        (仓库根 / "资源" / "活动" / "部落竞赛.json").read_text(encoding="utf-8")
    )
    禁点词 = set(竞赛配置["OCR"]["禁点关键词"])
    for 必含 in ("免费", "free", "通行证", "礼包", "特惠", "兑换", "充值"):
        assert 必含 in 禁点词


def test_home_click_blocks_store_free_badge_zone():
    ctx = _造轻量上下文(页面名="主世界主页", 可信度=0.95)
    ctx.检查宝石商店危险页面 = lambda *a, **k: False

    结果 = ctx.点击(760, 300, 延时=0, 是否精确点击=True)
    assert 结果 is False
    assert ctx.鼠标.点击次数 == 0
    assert any("[安全拦截]" in 条 for 条 in ctx.日志)


def test_store_page_without_gem_icon_still_intercepted():
    ctx = _造轻量上下文(页面名="未知", 可信度=0.20)
    ctx._获取点击识别截图 = lambda 强制=False: np.zeros((600, 800, 3), dtype=np.uint8)
    ctx.识别点击画面 = lambda 强制=False: SimpleNamespace(
        页面="未知", 可信度=0.20, 世界=""
    )
    # 宝石模板全部未命中
    ctx.获取模板识别器 = lambda: SimpleNamespace(_安全加载模板=lambda _名: None)
    # 页面 OCR 命中无宝石图标的商店/礼包/Craft Pass/声望商店特征
    ctx.获取OCR引擎 = lambda: (
        lambda _图, **_k: (
            [
                (_造框(260, 120, 480, 160), "Craft Pass $9.99"),
                (_造框(280, 220, 440, 260), "FREE 排位声望商店"),
            ],
            None,
        )
    )
    esc次数 = []

    def _假ESC():
        esc次数.append(1)
        return True

    ctx._宝石保护发送ESC并确认主页面 = _假ESC

    结果 = ctx.点击(400, 300, 延时=0, 是否精确点击=True)
    assert 结果 is False
    assert ctx.鼠标.点击次数 == 0
    assert len(esc次数) == 1
    assert any("[安全拦截]" in 条 and "无宝石图标商店/礼包危险页面" in 条 for 条 in ctx.日志)


def test_normal_build_menu_and_home_clicks_not_regressed():
    ctx = _造轻量上下文(页面名="主世界主页", 可信度=0.95)
    ctx.检查宝石商店危险页面 = lambda *a, **k: False

    # 正常主世界点击：采集器、战斗入口、建造菜单入口均放行
    assert ctx.点击(400, 300, 延时=0, 是否精确点击=True) is True
    assert ctx.点击(62, 546, 延时=0, 是否精确点击=True) is True
    assert ctx.点击(746, 538, 延时=0, 是否精确点击=True) is True
    # 明确授权的菜单内点击放行
    assert ctx.点击(750, 300, 延时=0, 是否精确点击=True, 允许菜单内点击=True) is True
    assert ctx.鼠标.点击次数 == 4

    # 建造菜单右侧常驻“商店”HUD 仍被正确排除，不误杀正常建造菜单
    ocr建造 = [
        (_造框(610, 120, 700, 150), "建筑和英雄"),
        (_造框(610, 180, 700, 210), "城墙 x12"),
        (_造框(735, 305, 785, 335), "商店"),
    ]
    assert 建造菜单公共Mixin._公共_包含危险词(ocr建造, 排除右侧商店HUD=True) is None
