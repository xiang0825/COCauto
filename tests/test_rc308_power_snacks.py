"""T52：战力煎饼、能量点心（下 3 场强化到满级）留给拿星用。截图是 12/19 06:54 实机。"""
import time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 任务流程.日常 import 战斗糕点 as 糕点, 日常公共
from 数据库.任务数据库 import 任务数据库

夹具 = Path(__file__).parent / "fixtures" / "rc308"


@pytest.fixture(scope="module")
def 读():
    from 模块.检测.OCR识别器.rapidocr_onnxruntime import RapidOCR

    引擎 = RapidOCR()

    def 看(名):
        return cv2.imdecode(np.fromfile(夹具 / f"{名}.jpg", np.uint8), 1)

    看.引擎 = 引擎
    return 看


@pytest.mark.parametrize("名, 剩", [("零食窗_能量点心", 15 * 3600 + 49 * 60), ("零食窗_战力煎饼", 12 * 3600 + 30 * 60)])
def test_实机窗口读得出名字和剩余时间(读, 名, 剩):
    字 = 糕点._读文字(NS(获取OCR引擎=lambda: 读.引擎), 读(名), 糕点.窗口区域)
    标题 = "".join(文 for 文, 点 in 字 if 点[1] < 95)
    assert 名[4:] in 标题 and abs(糕点.剩余秒(字) - 剩) <= 60
    assert 糕点.应该使用零食(标题, 允许其他零食=True, 强化可用=True)[0] is True
    可, 因 = 糕点.应该使用零食(标题, 允许其他零食=True)
    assert 可 is False and "留到拿星" in 因


def test_只用强化时不碰别的零食():
    assert 糕点.应该使用零食("2倍战斗糕点", 允许其他零食=True, 只用强化=True, 强化可用=True)[0] is False
    assert 糕点.应该使用零食("矿车棒棒糖", 允许其他零食=True, 只用强化=True, 强化可用=True)[0] is False


class 假手机:
    """零食盒：两张卡，点卡开窗，点使用就用掉。"""

    def __init__(self, 读):
        self.读, self.剩, self.窗, self.盒, self.点 = 读, ["零食窗_战力煎饼", "零食窗_能量点心"], None, False, []
        self.用了 = []

    def 图(self, *_a, **_k):
        return self.读(self.窗 or "零食盒_两样")

    def 点击(self, x, y, **_k):
        self.点.append((x, y))
        if self.窗:
            if 462 <= x <= 618 and 446 <= y <= 528:
                self.用了.append(self.窗)
                self.剩.remove(self.窗)
            self.窗 = None
        elif (x, y) == 糕点.零食盒按钮:
            self.盒 = not self.盒
        elif self.剩:
            self.窗 = self.剩[0] if x < 540 or len(self.剩) == 1 else self.剩[-1]
        return True


def _上下文(读, tmp_path, monkeypatch, 下次拿星):
    库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    日常公共.写入任务记录(库, "main_star_bonus", {"冷却截止": 下次拿星})
    机 = 假手机(读)
    ctx = NS(数据库=库, 设置=NS(是否自动使用其他零食=True), 置脚本状态=Mock(), 脚本延时=lambda *_: None,
             点击已确认安全按钮=机.点击, 获取OCR引擎=lambda: 读.引擎, op=NS(获取屏幕图像cv=机.图))
    monkeypatch.setattr(糕点, "_是主世界主页", lambda *_: 机.窗 is None)
    monkeypatch.setattr(糕点, "有未使用零食", lambda *_: bool(机.剩))
    return ctx, 机


def test_拿星前两样一起用(读, tmp_path, monkeypatch):
    ctx, 机 = _上下文(读, tmp_path, monkeypatch, 0)
    assert 糕点.用强化零食(ctx, "拿星") == 2
    assert 机.用了 == ["零食窗_战力煎饼", "零食窗_能量点心"]
    点数 = len(机.点)
    assert 糕点.用强化零食(ctx, "拿星") == 0 and len(机.点) == 点数      # 十分钟内不再点开


def test_空档打仗留给今晚的星级奖励(读, tmp_path, monkeypatch):
    ctx, 机 = _上下文(读, tmp_path, monkeypatch, time.time() + 9.5 * 3600)      # 12 小时半后才过期
    assert 糕点.用强化零食(ctx, "空档") == 0 and not 机.用了


def test_等不到下次拿星就在空档用掉(读, tmp_path, monkeypatch):
    ctx, 机 = _上下文(读, tmp_path, monkeypatch, time.time() + 20 * 3600)
    assert 糕点.用强化零食(ctx, "空档") == 2


def test_开关关着不用(读, tmp_path, monkeypatch):
    ctx, 机 = _上下文(读, tmp_path, monkeypatch, 0)
    ctx.设置.是否自动使用其他零食 = False
    assert 糕点.用强化零食(ctx, "拿星") == 0 and not 机.点
