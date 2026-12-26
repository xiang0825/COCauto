"""rc400：仓库全满、纯练手时专门试还没结论的打法，早点学完早点歇；启动时开着设置窗不当提示点。"""
from __future__ import annotations

import random

import numpy as np
import pytest

from 模块.学习 import 战斗学习
from tests.test_rc380_battle_learning import 一批, 现在

选项 = {名: 战斗学习.顺序做法(名) for 名 in 战斗学习.顺序们}


@pytest.fixture
def 脑(monkeypatch):
    monkeypatch.setattr(战斗学习, "读心得", lambda: {"现在": {"龙先": {"结论": "在试"}, "王先": {"结论": "差不多"}}, "经过": []})
    return 战斗学习.学(一批(), 现在)


def _抽(脑, **多):
    机 = random.Random(5)
    们 = [战斗学习.挑(脑, 选项, 随机=机, **多)[0] for _ in range(300)]
    return sum(选项[名]["龙先"] for 名 in 们) / 300


def test_练手时多半去试没结论的_平常照旧(脑):
    assert 0.75 < _抽(脑, 练手=True) < 0.95 and _抽(脑) < 0.6
    名, 率, 说 = 战斗学习.挑(脑, 选项, 练手=True, 随机=random.Random(5))
    assert 选项[名]["龙先"] and 率 == 战斗学习.练手专门试比例 and "没结论" in 说


def test_不拿已经丢掉的陪着试_几种组合轮着来(脑, monkeypatch):
    机 = random.Random(5)
    们 = {战斗学习.挑(脑, 选项, 练手=True, 随机=机)[0] for _ in range(60)}
    assert {"龙先球后", "龙先王后"} <= 们                                        # 不会只挑一种，两样绑在一起分不清
    monkeypatch.setattr(战斗学习, "读心得", lambda: {"现在": {"龙先": {"结论": "在试"}, "王先": {"结论": "丢掉"}}, "经过": []})
    assert {战斗学习._专门去试(选项, 机) for _ in range(60)} == {"", "龙先王后"}


def test_正式场不拿来练_都有结论了就照平常(脑, monkeypatch):
    assert "正式场" in 战斗学习.挑(脑, 选项, 正式=True, 练手=True)[2]
    monkeypatch.setattr(战斗学习, "读心得", lambda: {"现在": {"龙先": {"结论": "差不多"}}, "经过": []})
    assert 战斗学习.没结论的() == frozenset() and _抽(脑, 练手=True) == _抽(脑)


def test_三处挑打法都知道是不是在练手():
    from pathlib import Path

    根 = Path(战斗学习.__file__).parents[2] / "任务流程" / "主世界打鱼"
    for 名, 几处 in (("进攻.py", 2), ("进攻_选目标.py", 1)):
        文 = (根 / 名).read_text(encoding="utf-8")
        assert 文.count("战斗学习.挑(") == 文.count('练手=getattr(上下文, "_仓库满了只练手", False) is True') == 几处


@pytest.mark.parametrize("字们, 认", [
    ([("隐私保护政策", 205, 422), ("宝箱奖励几率", 335, 476), ("更多设置", 402, 530)], False),        # 12/26 12:39 设置窗开着
    ([("宝箱奖励几率", 335, 476)], False),
    ([("恭喜！领取你的奖励", 400, 480)], True),
])
def test_设置窗不是教程提示(字们, 认):
    from types import SimpleNamespace as NS

    from 任务流程.基础任务框架 import 任务上下文

    上 = 任务上下文.__new__(任务上下文)
    上._获取点击页面识别器 = lambda: NS(识别=lambda 图, 战斗中=False: NS(页面="未知"))
    上._中央提示按钮OCR时间 = 1e12
    左, 顶 = int(800 * 0.12), int(600 * 0.24)
    上.获取OCR引擎 = lambda: lambda 图, **k: ([[[[x - 左 - 50, y - 顶 - 10], [x - 左 + 50, y - 顶 - 10], [x - 左 + 50, y - 顶 + 10],
                                             [x - 左 - 50, y - 顶 + 10]], 字, 0.95] for 字, x, y in 字们], None)
    图 = np.full((600, 800, 3), 200, np.uint8)
    for _, x, y in 字们[-1:] if 认 else 字们:
        图[y - 22:y + 23, x - 75:x + 76] = (70, 200, 110)                    # 字都写在绿色按钮上，跟真的一样
    assert (上._识别中央游戏提示(图) is not None) is 认
