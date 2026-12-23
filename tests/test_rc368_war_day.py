"""rc368：12/23 13:27 部落战开打后的真画面（盖掉了名字）：次数怎么写、小窗和军队页的「进攻！」。"""
from pathlib import Path

import cv2
import numpy as np
import pytest

from 任务流程.日常 import 部落战侦察 as 侦
from 任务流程.日常 import 部落战进攻 as 攻

夹具 = Path(__file__).parent / "fixtures"
配置 = 攻.读校准()


def _图(名):
    图 = cv2.imdecode(np.fromfile(str(夹具 / 名), np.uint8), cv2.IMREAD_COLOR)
    return cv2.resize(图, (800, 600), interpolation=cv2.INTER_AREA)


def _小窗钮(图):
    return 攻._认进攻(图, 配置, "进攻按钮_战斗日.png", 攻._区域(配置, "基地弹窗进攻按钮区域"))


def _军队钮(图):
    return 攻._认进攻(图, 配置, "军队页进攻.png", 攻._区域(配置, "军队页进攻按钮区域"))


def test_小窗里进攻和侦察不会认混():
    图 = _图("rc368/战斗日小窗.png")
    assert _小窗钮(图) == (452, 462) and 侦.侦察按钮(图) == (453, 530)
    assert _军队钮(图) is None


def test_军队页的进攻_灰的不算():
    assert _军队钮(_图("rc368/部落战军队页_还不能打.png")) is None
    assert _军队钮(_图("rc290/排位军队页_两个王.png")) == (722, 535)      # 同一页同一个按钮，亮着


@pytest.mark.parametrize("字们, 次", [
    (["剩余进攻次数", "2"], 2), (["剩余进玫次数2"], 2), (["剩余进攻次数", "0"], 0), (["剩余進攻次數", "1"], 1),
    (["剩余进攻次数"], None), (["剩余进攻次数", "20"], None), (["剩余进攻次数", "1", "2"], None),
    (["1/2"], 1), (["0/20"], None), (["2"], None), ([], None),
])
def test_还剩几次(字们, 次, monkeypatch):
    monkeypatch.setattr(攻, "_读文字", lambda *a: [(文, (0, 0)) for 文 in 字们])
    assert 攻.还剩几次(None, None, 配置) == 次


def test_还没采到三星的样子_两道锁都没开():
    assert 攻.还缺什么() == ["已经被队友打满三星的基地", "校准后的总开关"]


@pytest.mark.parametrize("名, 页", [("战斗日地图_按钮和倒计时", "部落战地图"), ("战斗日侦察_按钮", "部落战侦察")])
def test_打完回到战争地图_不当成还在战斗(名, 页):
    from 模块.检测.模板匹配器 import 模板匹配引擎
    from 模块.检测.页面识别器 import 页面识别器

    图 = _图(f"rc368/{名}.png")
    assert [页面识别器(模板匹配引擎()).识别(图, 战斗中=战).页面 for 战 in (False, True)] == [页, 页]
