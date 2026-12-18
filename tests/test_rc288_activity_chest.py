"""rc288：活动奖励（铸造活动、战令）开出的免费宝箱自己收下，不再停着等人（12/18 17:36~17:43）。"""
import os
import threading
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import pytest

from 任务流程.主世界打鱼 import 奖励宝箱 as 箱
from 任务流程.基础任务框架 import 任务上下文
from 任务流程.日常 import 每日领取 as 日

目录 = os.path.join(os.path.dirname(__file__), "fixtures", "rc288")
图 = {名: cv2.imread(os.path.join(目录, f"{名}.png")) for 名 in
     ("活动宝箱_点击", "活动宝箱_没有跳过", "活动宝箱_打开中", "活动宝箱_璀璨矿石", "铸造活动_奖励页")}


class 假机(任务上下文):
    """点宝箱 → 打开动画 → 奖励 → 点继续 → 回到活动页。"""

    def __init__(self, 画面="活动宝箱_点击"):
        self.画面, self.点过, self.日志 = 画面, [], []
        self.停止事件 = threading.Event()
        self.op = NS(获取屏幕图像cv=lambda *a, **k: 图[self.画面], _原始截图缓存=None)

    def 置脚本状态(self, 文, *a, **k):
        self.日志.append(文)

    def 脚本延时(self, *a, **k):
        if self.画面 == "活动宝箱_打开中":
            self.画面 = "活动宝箱_璀璨矿石"

    def 点击已确认安全按钮(self, x, y, 延时=0, **k):
        self.点过.append((self.画面, x, y))
        if self.画面 in {"活动宝箱_点击", "活动宝箱_没有跳过"} and 280 <= x <= 512 and 175 <= y <= 400:
            self.画面 = "活动宝箱_打开中"
        elif self.画面 == "活动宝箱_璀璨矿石" and 345 <= x <= 465 and 500 <= y <= 555:
            self.画面 = "铸造活动_奖励页"
        return True


def test_只认那一页():
    assert {名 for 名, 画 in 图.items() if 箱.是点击宝箱页(画)} == {"活动宝箱_点击", "活动宝箱_没有跳过"}
    for 文件 in (Path(__file__).parent / "fixtures" / "奖励宝箱").glob("*.png"):
        assert not 箱.是点击宝箱页(cv2.imread(str(文件))), 文件.name      # 敲擀面杖的那种宝箱另有流程
    assert not 箱.是点击宝箱页(None)


@pytest.mark.parametrize("画面", ["活动宝箱_点击", "活动宝箱_没有跳过"])      # 「跳过」要过一会儿才出现
def test_实机画面_点开收下回到活动页(画面):
    ctx = 假机(画面)
    assert 箱.收下活动宝箱(ctx) is True
    assert [名 for 名, *_ in ctx.点过] == [画面, "活动宝箱_璀璨矿石"]
    assert ctx.画面 == "铸造活动_奖励页" and ctx._正在开启奖励宝箱 is False
    assert "收下了 1 样" in ctx.日志[-1]


def test_不是宝箱_一下都不点():
    ctx = 假机("铸造活动_奖励页")
    assert 箱.收下活动宝箱(ctx) is False
    assert ctx.点过 == []


def test_奖励页有危险字样_不点继续(monkeypatch):
    ctx = 假机("活动宝箱_璀璨矿石")
    monkeypatch.setattr(箱, "_OCR", lambda c, i: [
        [[[340, 515], [466, 515], [466, 540], [340, 540]], "继续", 0.9],
        [[[300, 100], [500, 100], [500, 130], [300, 130]], "购买礼包", 0.9]])
    assert 箱.收下活动宝箱(ctx) is False and ctx.点过 == []


def test_领铸造奖励_遇到宝箱算领到(monkeypatch):
    ctx = 假机("铸造活动_奖励页")
    monkeypatch.setattr(日, "_左边还有绿按钮", lambda i: False)
    页字 = [("订单", (296, 71)), ("奖励", (500, 71))]
    状态 = {"领": True, "宝箱": False}

    def 读(c):
        if 状态["宝箱"]:
            return None, [("点击！", (394, 146)), ("跳过", (746, 543))]
        return None, 页字 + ([("领取", (365, 460))] if 状态["领"] else [])

    def 点(c, 位, 等=0):
        if 位 == (365, 460):
            状态.update(领=False, 宝箱=True)

    def 收(c, **k):
        状态["宝箱"] = False
        return True

    收 = Mock(side_effect=收)
    monkeypatch.setattr(日, "_读", 读)
    monkeypatch.setattr(日, "_点", 点)
    monkeypatch.setattr(日, "_收下活动宝箱", 收)
    assert 日._领铸造奖励(ctx) == 1
    收.assert_called_once()


def test_安全待命_只在真宝箱页动手(monkeypatch):
    from 线程.自动化机器人 import 自动化机器人

    回 = Mock(return_value=True)
    monkeypatch.setattr(日, "关到主页", 回)
    ctx = 假机("铸造活动_奖励页")
    assert 自动化机器人._安全待命收活动宝箱(ctx) is False
    assert ctx.点过 == [] and not 回.called

    ctx = 假机()
    assert 自动化机器人._安全待命收活动宝箱(ctx) is True
    回.assert_called_once()
