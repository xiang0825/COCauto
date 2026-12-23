"""rc377：对手村庄顶上的白色装饰被当成战斗倒计时，在结算页停了 5 分钟（12/23 22:15 副号）。"""
import pathlib
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import cv2
import numpy as np
import pytest

from 任务流程.主世界打鱼.等待战斗结束并回营 import 等待战斗结束并回营任务
from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 页面识别器

根 = pathlib.Path(__file__).resolve().parent


@pytest.fixture(scope="module")
def 识别器():
    return 页面识别器(模板匹配引擎(图片库路径=str(根.parent / "img")))


def _读(名):
    图 = cv2.imdecode(np.fromfile(根 / "fixtures" / 名, np.uint8), 1)
    return cv2.resize(图, (800, 600), interpolation=cv2.INTER_AREA)


def test_真结算页_顶上的白色不算倒计时(识别器):
    图 = _读("rc377/结算_顶上有白色装饰.jpg")
    assert 识别器._计算战斗倒计时分数(图) >= 0.90          # 单看顶上仍像倒计时
    assert 识别器._战斗倒计时分数(图) == 0.0
    x, y = 识别器.定位结算回营按钮(图)
    assert abs(x - 401) <= 6 and abs(y - 518) <= 6


@pytest.mark.parametrize("名", ["rc372/部落战战场.png"])
def test_真在打的画面_倒计时照样认得(识别器, 名):
    图 = _读(名)
    assert 识别器._战斗倒计时分数(图) >= 0.90 and not 识别器._有绿色回营按钮(图)


def _等(monkeypatch, 放弃, 有按钮, 几圈=12):
    """倒计时一直说还在打；每圈 2 秒。返回（结果, 点了几下, 日志）。"""
    from 任务流程.主世界打鱼 import 等待战斗结束并回营 as 模

    钟, 圈, 说 = [1000.0], [0], []
    识 = NS(_红色放弃按钮分数=lambda _图: 放弃, _战斗倒计时分数=lambda _图: 0.96,
           定位结算回营按钮=lambda _图, 允许单帧战斗信号=False: (400, 518) if 有按钮 and 允许单帧战斗信号 else None,
           识别=lambda *_a, **_k: NS(页面="战斗结算", 可信度=0.94, 依据=()))

    def 延时(毫秒):
        钟[0] += 毫秒 / 1000
        圈[0] += 1
        if 圈[0] >= 几圈:
            停.is_set.return_value = True
    停 = NS(is_set=Mock(return_value=False))
    点 = Mock(return_value=True)
    上下文 = NS(op=NS(获取屏幕图像cv=lambda *_a, **_k: np.zeros((600, 800, 3), np.uint8)), 停止事件=停, 脚本延时=延时, 页面恢复失败=False,
               置脚本状态=lambda 文, *_a, **_k: 说.append(文), _获取点击页面识别器=lambda: 识, 点击已确认安全按钮=点, 点击=点, 清除战斗结算保护状态=Mock())
    任务 = 等待战斗结束并回营任务.__new__(等待战斗结束并回营任务)
    任务.模板识别 = NS(执行匹配=lambda *_a, **_k: (True, (400, 518), 0.86))
    任务.等待主界面就绪 = Mock(return_value=True)
    任务.记录战斗结果 = Mock(return_value=True)
    for 名 in ("_检查并选择战斗奖励", "_等待中更新实时摧毁率", "_英雄卡又亮就再放", "_尝试切换四倍速"):
        monkeypatch.setattr(任务, 名, Mock(return_value=False))
    with patch.object(模, "检测游戏登录状态任务") as 登, patch.object(模.time, "monotonic", lambda: 钟[0]), patch.object(模.time, "time", lambda: 钟[0]):
        登._检测断线弹窗.return_value = (False, (0, 0))
        果 = 任务.等待回营地按钮出现(上下文)
    return 果, 点.call_count, 说, 钟[0] - 1000.0


def test_认不出的新样子_结算页连着八秒都在就点回营(monkeypatch):
    果, 点, 说, 用 = _等(monkeypatch, 放弃=0.0, 有按钮=True)
    assert 果 is True and 点 == 1 and 8.0 <= 用 < 16.0
    assert any("不是倒计时" in 文 for 文 in 说)


@pytest.mark.parametrize("放弃, 有按钮", [(0.95, True), (0.0, False), (0.7, True)])
def test_还有放弃按钮或没有回营按钮_继续等(monkeypatch, 放弃, 有按钮):
    果, 点, 说, _ = _等(monkeypatch, 放弃=放弃, 有按钮=有按钮)
    assert 果 is False and 点 == 0 and not any("不是倒计时" in 文 for 文 in 说)
