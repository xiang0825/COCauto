"""rc375：夜世界匹配悄悄断了连接，重新连上就好，不进待命等人工（12/23 20:33；12/20 连着四次各白等 16 分钟）。"""
import glob
import importlib
from pathlib import Path
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

from 模块.检测 import 进度条倒计时 as 条倒
from 模块.检测.断连云层 import 是断连云层
from 线程 import 自动化机器人 as 机模
from 线程.自动化机器人 import 自动化机器人

等模 = importlib.import_module("任务流程.夜世界.夜世界打鱼.等待进入战斗")
夹 = Path(__file__).parent / "fixtures"


def _图(路):
    return cv2.imdecode(np.fromfile(str(路), np.uint8), 1)


def test_断连的暗云认得出_别的画面不误认():
    assert all(是断连云层(_图(夹 / f"rc375/断连云层_{名}.jpg")) for 名 in ("亮", "暗"))
    别的 = [图 for 路 in sorted(glob.glob(str(夹 / "*.*")))[:60] if 路.endswith(("png", "jpg")) and (图 := _图(路)) is not None and 图.shape[0] > 400]
    assert len(别的) > 20 and not any(map(是断连云层, 别的))
    assert not 是断连云层(np.zeros((600, 800, 3), np.uint8)) and not 是断连云层(None)


@pytest.fixture
def 等(monkeypatch):
    """时间只在 脚本延时 时走；``剧本(秒)`` 说那一刻是什么页面。"""
    钟 = NS(此=0.0)
    monkeypatch.setattr(等模, "time", NS(time=lambda: 钟.此))
    任务 = 等模.等待进入战斗.__new__(等模.等待进入战斗)
    话, 切 = [], []
    任务.上下文 = NS(脚本延时=lambda 毫秒: setattr(钟, "此", 钟.此 + 毫秒 / 1000), 置脚本状态=lambda 文, *a: 话.append(文), 页面恢复失败=False,
                   切出去再切回来=lambda: 切.append(钟.此) or True, 点击=lambda *a, **k: True, _战斗中=False)
    任务.剧本, 任务.话, 任务.切, 任务.钟 = lambda 秒: "搜索对手中", 话, 切, 钟
    monkeypatch.setattr(任务, "_读取页面状态", lambda: (NS(页面=任务.剧本(钟.此)), True))
    monkeypatch.setattr(任务, "_页面已确认夜世界战斗", lambda: False)
    monkeypatch.setattr(任务, "_停在断连云层", lambda: 任务.剧本(钟.此) == "")
    monkeypatch.setattr(任务, "异常处理", lambda 错: 话.append(f"异常 {错}"))
    return 任务


def test_匹配太久_切出去重连_回到主页不算失败(等):
    等.剧本 = lambda 秒: "夜世界主页" if 等.切 and 秒 > 等.切[0] + 8 else "搜索对手中"
    assert 等.执行() is False
    assert 130 <= 等.切[0] <= 132 and len(等.切) == 1
    assert 等.上下文._夜世界没匹配到 is True and not 等.上下文.页面恢复失败 and not any("异常" in 句 for 句 in 等.话)


def test_正常匹配一百秒_不切(等):
    等.剧本 = lambda 秒: "搜索对手中" if 秒 < 106 else "战斗中"
    assert 等.执行() is True and 等.切 == []


def test_重连以后接着匹配到了_照常打(等):
    等.剧本 = lambda 秒: "战斗中" if 秒 > 150 else "搜索对手中"
    assert 等.执行() is True and len(等.切) == 1


def test_一直连不上_只切一次_照旧报超时(等):
    assert 等.执行() is False
    assert len(等.切) == 1 and "异常" in 等.话[-1] and 等.钟.此 < 240


def test_超时会真的点取消(等):
    """以前把（页面, 有没有识别）这一对当成页面，「取消」一次都没点过。"""
    点过 = []
    等.上下文.切出去再切回来 = None
    等.剧本 = lambda 秒: "夜世界主页" if 点过 else "搜索对手中"
    等.上下文.op = NS(获取屏幕图像cv=lambda *a, **k: np.zeros((600, 800, 3), np.uint8))
    等.上下文.获取OCR引擎 = lambda: lambda 图: ([[[[100, 50], [140, 50], [140, 70], [100, 70]], "取消", 0.99]], 0)
    等.上下文.点击已确认安全按钮 = lambda x, y, 延时=0: 点过.append((x, y)) or True
    assert 等.执行() is False
    assert 点过 == [(400, 520)] and 等.上下文._夜世界没匹配到 is True and not any("异常" in 句 for 句 in 等.话)


def test_待命时停在云层_两分多钟就重连_一小时有上限(monkeypatch):
    钟 = NS(此=1000.0)
    monkeypatch.setattr(机模, "_安全待命单调时间", lambda: 钟.此)
    机, 切 = 自动化机器人.__new__(自动化机器人), []
    上 = NS(切出去再切回来=lambda: 切.append(钟.此), 置脚本状态=lambda *a: None)
    暗 = _图(夹 / "rc375/断连云层_暗.jpg")

    def 过(秒, 页面, 图=None):
        for _ in range(int(秒 // 5)):
            机._待命云层重连(上, 页面, 图)
            钟.此 += 5
    过(120, "未知", 暗)
    过(5, "夜世界主页")
    过(120, "搜索对手中")
    assert 切 == []                                  # 中间回过主页，重新数
    过(20, "未知", 暗)
    assert len(切) == 1
    过(3000, "搜索对手中")
    assert len(切) == 自动化机器人.一小时最多打开几次
    过(600, "未知", np.zeros((600, 800, 3), np.uint8))   # 别的认不出的画面不碰
    assert len(切) == 自动化机器人.一小时最多打开几次


def test_重读的倒计时_菜单缓存存得下():
    """rc372 起点是元组，缓存逐个 copy() 就报错：研究页读完等于没读。"""
    项 = [[[[604, 55], [620, 55], [620, 65], [604, 65]], "飞龙", 0.9], [[[762, 56], [778, 56], [778, 66], [762, 66]], "26分", 0.9]]
    新 = 条倒.换掉读花的(项, [(60.0, 61980)])
    assert [文 for _, 文, _ in 新] == ["飞龙", "17小时13分钟"]
    assert [[点.copy() for 点 in 框] for 框, _, _ in 新]
