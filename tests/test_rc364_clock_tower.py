"""rc364：夜世界时光钟楼的免费加速、钟楼药水、宝石矿（12/23 09:25 副号实机图，走通过一遍）。"""
from __future__ import annotations

import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

from 任务流程.夜世界 import 钟楼加速 as 钟
from 任务流程.夜世界.夜世界发育 import 夜世界发育任务
from 任务流程.日常 import 日常公共
from 任务流程.日常.战斗糕点 import _读文字
from 数据库.任务数据库 import 任务数据库
from 模块 import 托管决策脑 as 脑
from 模块.检测.OCR识别器 import 安全OCR引擎

时 = 3600.0
夹 = Path(__file__).parent / "fixtures" / "rc364"


def _图(名):
    return cv2.imdecode(np.fromfile(str(夹 / f"{名}.png"), np.uint8), cv2.IMREAD_COLOR)


@pytest.fixture(scope="module")
def 读():
    引擎 = 安全OCR引擎()
    return lambda 图, 区: _读文字(NS(获取OCR引擎=lambda: 引擎), 图, 区)


# ------------------------------------------------------------ 认画面
def test_两种气泡都找得到_没有气泡的不认():
    图 = _图("夜世界主页_气泡")
    assert 钟.找气泡(图, "宝石") == (389, 70) and 钟.找气泡(图, "时钟") == (580, 261)
    for 名 in ("钟楼面板", "免费确认窗"):
        assert 钟.找气泡(_图(名), "时钟") is None
    assert 钟.找气泡(np.zeros((60, 80, 3), np.uint8), "时钟") is None


def test_面板_免费提速和药水各是各的(读):
    图 = _图("钟楼面板")
    字 = 读(图, 钟.面板区)
    免, 药 = 钟.查找时光钟楼免费加速按钮(图, 字), 钟.药水按钮(图, 字)
    assert abs(免[0] - 443) <= 4 and abs(免[1] - 499) <= 4 and abs(药[0] - 532) <= 4 and 460 <= 药[1] <= 490
    assert 钟.还剩秒(字) is None


def test_加速中_读得到还剩多久_不再当成免费的(读):
    图 = _图("钟楼加速中")
    字 = 读(图, 钟.面板区)
    assert 钟.还剩秒(字) == 23 * 60 + 59 and 钟.查找时光钟楼免费加速按钮(图, 字) is None


def test_两个确认窗不会认混(读):
    免图, 药图 = _图("免费确认窗"), _图("药水确认窗")
    免, 药 = 读(免图, 钟.确认窗区), 读(药图, 钟.确认窗区)
    assert abs(钟.免费确认(免图, 免)[0] - 403) <= 4 and 钟.药水确认(药图, 药) == (397, 378)
    assert 钟.免费确认(药图, 药) is None and 钟.药水确认(免图, 免) is None


@pytest.mark.parametrize("多", [("25宝石", (415, 480)), ("120", (440, 470)), ("RM4.90", (440, 470))])
def test_按钮边上有价格就不点(读, 多):
    图 = _图("钟楼面板")
    assert 钟.查找时光钟楼免费加速按钮(图, [*读(图, 钟.面板区), 多]) is None
    窗 = _图("免费确认窗")
    assert 钟.免费确认(窗, [*读(窗, 钟.确认窗区), (多[0], (400, 390))]) is None


# ------------------------------------------------------------ 整个流程（用实机图当画面）
def _账(库根, **剩):
    脑.保存档案({**脑._空档案(), "进行中项目": {名: {"世界": "主世界" if 名 == "箭塔" else "夜世界", "类别": "建筑", "名称": 名,
                                          "预计完成时间戳": time.time() + 几时 * 时} for 名, 几时 in 剩.items()}}, 库根)


@pytest.fixture
def 场(monkeypatch, tmp_path, 读):
    """画面跟着点击走：点对了才换到下一张。"""
    库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    态 = NS(画=_图("夜世界主页_气泡"), 点=[], 话=[], 大师=(0, 2), 库=库, 根=tmp_path)
    去 = {"主页": [((580, 301), "钟楼面板")], "钟楼面板": [((443, 499), "免费确认窗"), ((532, 474), "药水确认窗")],
         "免费确认窗": [((403, 408), "钟楼加速中")], "药水确认窗": [((397, 378), "钟楼加速中")], "钟楼加速中": []}
    态.在 = "主页"

    def 点(x, y, *_a, **_k):
        态.点.append((x, y))
        for (tx, ty), 下 in 去[态.在]:
            if abs(tx - x) <= 6 and abs(ty - y) <= 6:
                态.在, 态.画 = 下, _图(下)
        return True

    ctx = NS(数据库=库, 停止事件=threading.Event(), 置脚本状态=态.话.append, 脚本延时=lambda *_: None, 点击已确认安全按钮=点,
             _托管巡检根目录=tmp_path, 账号模式="新手号", 设置=NS(是否自动使用其他零食=True, 是否开启账号托管=True))
    人 = 夜世界发育任务.__new__(夜世界发育任务)
    人.上下文 = ctx
    monkeypatch.setattr(钟, "_截图", lambda _: 态.画)
    monkeypatch.setattr(钟, "_读文字", lambda _c, 图, 区: 读(图, 区))
    monkeypatch.setattr(夜世界发育任务, "数据库", property(lambda _: 库), raising=False)
    monkeypatch.setattr(夜世界发育任务, "_查询建筑大师状态", lambda _: 态.大师)
    monkeypatch.setattr(夜世界发育任务, "_公共_打开建造菜单并切换标签", lambda *_a, **_k: (False, []))

    def 收尾(_自, _话):
        态.在, 态.画 = "主页", _图("夜世界主页_气泡")

    monkeypatch.setattr(夜世界发育任务, "_收尾关闭残留面板", 收尾)
    态.跑, 态.ctx = 人.尝试免费钟楼加速, ctx
    态.记 = lambda: 日常公共.读取任务记录(库, 钟.钟楼任务键)
    return 态


def _没时钟气泡(态):
    画 = _图("夜世界主页_气泡")
    画[240:280, 560:600] = 90
    画[50:90, 370:410] = 90
    态.画 = 画


def test_免费加速从头走到尾_账本跟着提前(场):
    _账(场.根, 熔岩火炮=5.0, 飞龙宝宝=1.0, 箭塔=5.0)
    assert 场.跑() is True
    assert 场.点[0] == (389, 70) and 场.在 == "主页"                         # 先收宝石矿
    记 = 场.记()
    assert abs(记["下次检查时间"] - time.time() - 22 * 时) < 30 and abs(记["加速到"] - time.time() - 24 * 60) < 30
    剩 = {名: (项["预计完成时间戳"] - time.time()) / 时 for 名, 项 in 脑.读取档案(场.根)["进行中项目"].items()}
    assert abs(剩["熔岩火炮"] - 1.4) < 0.05 and abs(剩["飞龙宝宝"] - 0.1) < 0.05 and abs(剩["箭塔"] - 5.0) < 0.05


def test_冷却没到但气泡冒出来了_照样去点(场):
    日常公共.写入任务记录(场.库, 钟.钟楼任务键, {"下次检查时间": time.time() + 5 * 时})
    _账(场.根, 熔岩火炮=5.0)
    assert 场.跑() is True and "免费加速" in 场.话[-1]


def test_什么都没在升_先派活再加速(场):
    场.大师 = (2, 2)
    assert 场.跑() is False and 场.点 == [(389, 70)]
    assert 0 < 场.记()["下次检查时间"] - time.time() <= 20 * 60


def _等药水(场, **剩):
    日常公共.写入任务记录(场.库, 钟.钟楼任务键, {"下次检查时间": time.time() + 9 * 时, "上次坐标": [580, 301]})
    _账(场.根, **剩)
    _没时钟气泡(场)


def test_两样都要很久_用一瓶药水(场):
    _等药水(场, 熔岩火炮=30.0, 飞龙宝宝=30.0)
    assert 场.跑() is True and (397, 378) in 场.点 and "钟楼药水" in 场.话[-1]
    assert 场.记()["下次检查时间"] - time.time() > 8 * 时                    # 不碰免费那次的时间
    _没时钟气泡(场)
    场.点.clear()
    assert 场.跑() is False and not 场.点                                  # 正加速着，不叠着用


@pytest.mark.parametrize("改", ["大号", "没开", "大师有空", "快升完"])
def test_不划算或不让用就不用药水(场, 改):
    _等药水(场, 熔岩火炮=1.0 if 改 == "快升完" else 30.0, 飞龙宝宝=1.0 if 改 == "快升完" else 30.0)
    if 改 == "大号":
        场.ctx.账号模式 = "大号"
    if 改 == "没开":
        场.ctx.设置.是否自动使用其他零食 = False
    if 改 == "大师有空":
        场.大师 = (1, 2)
    assert 场.跑() is False and not 场.点


def test_只有一样在升_等满一天才用(场):
    _等药水(场, 飞龙宝宝=100.0)
    assert 场.跑() is False and not 场.点 and 场.记()["药水想用"] > 0
    日常公共.写入任务记录(场.库, 钟.钟楼任务键, {**场.记(), "药水想用": time.time() - 25 * 时})
    assert 场.跑() is True


def test_没看到倒计时不算成(场, monkeypatch):
    _账(场.根, 熔岩火炮=5.0)
    monkeypatch.setattr(钟, "还剩秒", lambda _: None)
    assert 场.跑() is False and "没看到倒计时" in 场.话[-1]
    assert abs(场.记()["下次检查时间"] - time.time() - 3 * 时) < 30
