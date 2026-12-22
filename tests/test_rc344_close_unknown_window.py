"""没见过的窗口：程序自己找红叉或「取消」关掉，不等模型猜坐标（2026-12-22 19 次真实卡住里 14 次是这种）。"""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

import test_manual_recovery_wait as _待命
from 模块 import 找关窗钮, 本地模型助手

图目录 = Path(__file__).parent / "fixtures"


def _图(名):
    return cv2.resize(cv2.imdecode(np.fromfile(str(图目录 / 名), np.uint8), 1), (800, 600), interpolation=cv2.INTER_AREA)


@pytest.mark.parametrize("名,点", [
    ("rc274/帮手窗_实验助手空闲.png", (707, 45)), ("rc246/装备升级窗_治疗胡须.png", (707, 45)),
    ("rc246/宝库窗口_满.png", (625, 95)), ("rc246/大守护者升级确认窗.png", (707, 45)),
    ("rc305/夜研究窗_异变亡灵.jpg", (658, 42)), ("rc292/工人药水窗.png", (618, 70)),
    ("night_wall_gem_fill_dialog_rc176.png", (600, 158)), ("rc288/铸造活动_奖励页.png", (762, 62)),
    ("rc336/战宠药水窗.png", (618, 70)), ("rc298/锤子确认窗.jpg", (562, 182)), ("trader_window_rc203.jpg", (693, 64)),
])
def test_红叉_只认最前面那层(名, 点):
    得 = 找关窗钮.找红叉(_图(名))
    assert 得 is not None and abs(得[0] - 点[0]) <= 4 and abs(得[1] - 点[1]) <= 4


@pytest.mark.parametrize("名", [
    "home_max_zoom_rc182.png", "home_zoomed_in_rc182.png", "home_tray_before_deploy_rc197.png", "main_hero_hp_low_rc199.png",
    "main_speed_1x_rc200.jpg", "night_battle_prep_countdown_rc182.jpg", "night_deploy_hp_bar_rc170.png",
    "cloud_search_with_home_button_rc182.jpg", "account/request_dialog.jpg", "rc341/排位确认进攻弹窗.png",
])
def test_主页_战斗里没有红叉(名):
    assert 找关窗钮.找红叉(_图(名)) is None


def test_取消_要成对又是橙色():
    图 = _图("account/request_dialog.jpg")
    assert 找关窗钮.找取消(图, [("取消", (311, 417)), ("发送", (488, 417))]) == (311, 417)
    assert 找关窗钮.找取消(图, [("取消", (311, 417))]) is None, "单独一个「取消」可能是取消升级"
    红 = 图.copy()
    红[390:445, 250:375] = (40, 40, 220)
    assert 找关窗钮.找取消(红, [("取消", (311, 417)), ("发送", (488, 417))]) is None, "红底的不碰"


def _待命机器人(测试):
    工具 = _待命.人工安全恢复等待测试("test_要求连续三帧跨至少五秒主世界确认且不处理中间未知页")
    测试.addfinalizer(工具.doCleanups)
    机器人 = 工具._创建机器人()
    工具._启用虚拟待命时钟(机器人)
    return 工具, 机器人


def test_待命时关掉窗口_自动恢复(request):
    工具, 机器人 = _待命机器人(request)
    窗, 主页 = _图("rc288/铸造活动_奖励页.png"), _图("home_max_zoom_rc182.png")
    开着, 话 = [True], []

    def 点击(x, y, 延时=0):
        assert abs(x - 762) <= 4 and abs(y - 62) <= 4
        开着[0] = False
        return True

    上下文 = SimpleNamespace(
        识别点击画面=Mock(side_effect=lambda **_k: 工具._页面("未知", None, 0.0) if 开着[0] else 工具._页面("主世界主页", "主世界", 0.86)),
        op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: 窗 if 开着[0] else 主页),
        获取OCR引擎=lambda: (lambda _图: ([], 0)), 点击已确认安全按钮=Mock(side_effect=点击), 置脚本状态=话.append, 脚本延时=Mock())
    assert 机器人._等待人工恢复主世界(上下文, Mock())
    上下文.点击已确认安全按钮.assert_called_once()
    assert any("没见过的窗口" in 文 for 文 in 话)


def test_两张画面对不上就不点(request):
    _工具, 机器人 = _待命机器人(request)
    帧 = iter([_图("rc288/铸造活动_奖励页.png"), _图("rc246/宝库窗口_满.png")])
    上下文 = SimpleNamespace(op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: next(帧)),
                          获取OCR引擎=lambda: (lambda _图: ([], 0)), 点击已确认安全按钮=Mock(), 置脚本状态=Mock())
    assert not 机器人._安全待命关没见过的窗(上下文)
    上下文.点击已确认安全按钮.assert_not_called()


def test_看图救场_让模型挑编号_挑不到就等(monkeypatch):
    本地模型助手.重置运行状态()
    设 = SimpleNamespace(是否启用本地模型辅助=True, 本地模型视觉救场=True)
    字 = [("更新提醒", (400, 150)), ("立即更新 ¥6", (520, 420)), ("稍后", (280, 420)), ("确定", (400, 480))]
    问 = {}

    def 假(_配置, 消息, **_):
        问["文"] = 消息[1]["content"][1]["text"]
        return {"模型": "m", "JSON": 问["答"]}

    monkeypatch.setattr(本地模型助手, "调用聊天补全", 假)
    问["答"] = {"scene": "更新提醒", "action": "tap", "index": 1, "reason": "稍后再说"}
    议 = 本地模型助手.分析未知画面安全建议(设, np.zeros((600, 800, 3), np.uint8), 字, 最小间隔秒=0)
    assert 议["允许执行"] and 议["坐标"] == (280, 420)
    assert "「稍后」" in 问["文"] and "「确定」" not in 问["文"] and "：「立即更新" not in 问["文"]
    for 号 in (None, 9, True, "x"):
        本地模型助手.重置运行状态()
        问["答"] = {"scene": "更新提醒", "action": "tap", "index": 号, "reason": ""}
        assert not 本地模型助手.分析未知画面安全建议(设, np.zeros((600, 800, 3), np.uint8), 字, 最小间隔秒=0)["允许执行"]
    本地模型助手.重置运行状态()
