"""rc285：重连时村庄正被进攻（实时观战）只等不点，不当成自己的战斗（12/18 实机，名字已打码）。"""
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

import cv2
import pytest

from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务
from 模块.检测.OCR识别器 import 安全OCR引擎

夹具 = Path(__file__).parent / "fixtures"


def _任务():
    引擎, 日志 = 安全OCR引擎(), []
    任务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
    任务.上下文 = NS(获取OCR引擎=lambda: 引擎, 脚本延时=lambda _ms: None, 置脚本状态=lambda 文, *_a: 日志.append(文))
    return 任务, 日志


def _图(名):
    return cv2.resize(cv2.imread(str(夹具 / 名)), (800, 600), interpolation=cv2.INTER_AREA)


@pytest.mark.parametrize("名", ["被进攻_实时观战", "被进攻_对方选奖励", "被进攻_打完还没回营按钮"])
def test_认出正在被进攻(名):
    assert _任务()[0]._村庄正被进攻(_图(f"rc285/{名}.jpg"))


@pytest.mark.parametrize("名", ["rc281/重连载入画面.jpg", "enemy_loot_search_rc170.png", "main_speed_1x_rc200.jpg",
                               "night_hero_charge_full_rc188.jpg", "rc277/主页_金矿有气泡.png"])
def test_自己的战斗和主页不算(名):
    assert not _任务()[0]._村庄正被进攻(_图(名))


def test_等到上限就不再等():
    任务, 日志 = _任务()
    with patch("任务流程.检测游戏登录状态.time.monotonic", side_effect=[0.0, 100.0, 299.0, 301.0]):
        assert [任务._等对方打完() for _ in range(4)] == [True, True, True, False]
    assert len(日志) == 1 and "等对方打完" in 日志[0]
