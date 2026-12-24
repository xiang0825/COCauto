"""rc356：认出要紧防御，合成「难度」拿来挑对手（12/23 用 293 场核对）。"""
import numpy as np
import pytest

from 任务流程.主世界打鱼 import 对手难度
from 任务流程.主世界打鱼.对手难度 import 对手情况, 看对手, 算难度, 款几本
from 模块.检测 import 防御识别, 防空识别


def test_难度跟核对出来的战果顺序一致():
    软 = 算难度(0, {"天鹰火炮": 1})
    中 = 算难度(0, {"地狱之塔": 2, "天鹰火炮": 1, "擎天巨柱": 1})
    硬 = 算难度(4, {"地狱之塔": 3, "天鹰火炮": 1, "擎天巨柱": 1})
    assert 软 < 对手难度.难打线 < 中 < 对手难度.很难线 < 硬 < 2.6


def test_没认过或明显没认全时_按防空估():
    assert 算难度(4, None) == 算难度(3, {}) == 1.95 and 算难度(0, None) == 0.66
    assert 算难度(0, {}) == 0 and 算难度(1, {}) == 0.18      # 低本对手本来就没有这些
    assert 算难度(9, None) == 1.95 and 算难度(None, {}) == 0


@pytest.mark.parametrize("款,本", [("地狱之塔_16", 16), ("擎天巨柱_16b", 16), ("天鹰火炮_1", 99), ("擎天巨柱_1", 99), ("怪", 99)])
def test_款几本(款, 本):
    assert 款几本(款) == 本


def _放(monkeypatch, 项们, 高级=0):
    monkeypatch.setattr(防空识别, "高级防空数", lambda *a: 高级)
    monkeypatch.setattr(防御识别, "查找防御", lambda *a: [防御识别.防御(*项) for 项 in 项们])


def test_十九本号不把低本的地狱之塔当难打(monkeypatch):
    _放(monkeypatch, [("地狱之塔", 1, 1, .9, "地狱之塔_13"), ("地狱之塔", 2, 2, .9, "地狱之塔_17"), ("天鹰火炮", 3, 3, .9, "天鹰火炮_1")])
    assert 看对手(None, "img", None, 16).防御 == {"地狱之塔": 2, "天鹰火炮": 1}
    情况 = 看对手(None, "img", None, 19)
    assert 情况.防御 == {"地狱之塔": 1, "天鹰火炮": 1} and len(情况.位置) == 3
    assert 情况.说法 == "1 座地狱之塔、1 座天鹰火炮"


def test_认防御出错只看防空(monkeypatch):
    _放(monkeypatch, [], 高级=3)
    monkeypatch.setattr(防御识别, "查找防御", lambda *a: 1 / 0)
    assert 看对手(None, "img") == 对手情况(3, {}, 1.95, ())


# ---------------------------------------------------------------- 识别本身
def _贴(款们):
    """把模板贴到草地上，做一张假基地。"""
    import cv2

    图 = np.random.default_rng(1).integers(-6, 7, (600, 800, 3)) + np.array([60, 150, 110])
    图 = 图.clip(0, 255).astype(np.uint8)
    for 款, 左, 上 in 款们:
        模 = cv2.imdecode(np.fromfile(f"img/防御/{款}.png", np.uint8), cv2.IMREAD_UNCHANGED)
        高, 宽 = 模.shape[:2]
        块, 有 = 图[上:上 + 高, 左:左 + 宽], 模[:, :, 3] > 127
        块[有] = 模[:, :, :3][有]
    return 图


def test_认得出每一款_位置在底座():
    from pathlib import Path

    款们 = sorted(文件.stem for 文件 in Path("img/防御").glob("*.png"))
    assert len(款们) >= 25
    组 = {}
    for 款 in 款们:
        组.setdefault(款.rsplit("_", 1)[0], []).append(款)
    for 轮 in range(max(map(len, 组.values()))):      # 每张图每种放一座
        放 = [(款们[轮], 150 + 90 * 序, 300) for 序, 款们 in enumerate(组.values()) if 轮 < len(款们)]
        认 = {项.名称: 项 for 项 in 防御识别.查找防御(_贴(放), "img/防御")}
        for 款, 左, _ in 放:
            项 = 认[款.rsplit("_", 1)[0]]
            assert 项.分 > 0.9 and abs(项.x - 左 - 20) < 20 and 300 < 项.y < 370, 款


def test_基地外面的不算_空图和怪图不出错():
    图 = _贴([("地狱之塔_16", 20, 60), ("地狱之塔_16", 380, 300)])
    菱 = [(68, 278), (394, 20), (745, 293), (405, 549)]
    assert [项.名称 for 项 in 防御识别.查找防御(图, "img/防御", 菱)] == ["地狱之塔"]
    assert len(防御识别.查找防御(图, "img/防御")) == 2
    assert 防御识别.查找防御(np.zeros((600, 800, 3), np.uint8), "img/防御", 菱) == []
    assert 防御识别.查找防御(np.zeros((10, 10, 3), np.uint8), "img/防御") == [] == 防御识别.查找防御(None, "img/防御")
    assert 防御识别.查找防御(图, "没有这个目录") == []


def test_一种最多认几座():
    图 = _贴([("地狱之塔_16", 200 + 60 * i, 260) for i in range(5)])
    assert len(防御识别.查找防御(图, "img/防御")) == 3


# ---------------------------------------------------------------- 冰冻冻在哪
@pytest.fixture
def 打(monkeypatch):
    from types import SimpleNamespace as NS

    from 任务流程.主世界打鱼.进攻 import 进攻任务

    任务 = 进攻任务.__new__(进攻任务)
    任务.模板识别 = NS(图片库路径="img")
    开战 = _贴([("地狱之塔_16", 380, 300), ("地狱之塔_16", 250, 230), ("擎天巨柱_16b", 480, 230)])
    任务.现在 = 开战.copy()
    任务._获取屏幕图像 = lambda *a, **k: 任务.现在
    任务.ctx = NS(_战斗开始兵栏画面=开战, 日志=[], 置脚本状态=lambda 文, *a: 任务.ctx.日志.append(文))
    return 任务


def _废(图, 左, 上):
    图[上 - 5:上 + 60, 左 - 5:左 + 50] = (40, 60, 70)


def test_冰冻先冻离入口近的_打掉的不冻_一座不冻两次(打):
    入口 = (180, 200)
    一 = 打._冰冻落点(打.ctx, 入口)
    assert abs(一[0] - 265) < 15 and "地狱之塔" in 打.ctx.日志[-1]
    _废(打.现在, 380, 300)      # 中间那座已经打掉
    二 = 打._冰冻落点(打.ctx, 入口)
    assert abs(二[0] - 495) < 20 and "擎天巨柱" in 打.ctx.日志[-1]
    assert 打._冰冻落点(打.ctx, 入口) is None and 打.ctx._本场冰冻 == ["地狱之塔", "擎天巨柱"]


def test_认不出或出错_冰冻用原来的落点(打, monkeypatch):
    打.ctx._战斗开始兵栏画面 = None
    assert 打._冰冻落点(打.ctx, (1, 1)) is None
    monkeypatch.setattr(防御识别, "查找防御", lambda *a: 1 / 0)
    打.ctx._本场要紧防御 = None
    assert 打._冰冻落点(打.ctx, (1, 1)) is None and "原来的落点" in 打.ctx.日志[-1]


def test_照固定位置放时_只有冰冻换落点(打, monkeypatch):
    from types import SimpleNamespace as NS

    点了 = []
    打.ctx.当前兵栏清单 = [
        {"类别": "药水", "名称": "法术_狂暴法术", "数量": 2, "区域": (0, 550, 10, 560)},
        {"类别": "药水", "名称": "法术_冰冻法术", "数量": 1, "区域": (20, 550, 30, 560)}]
    打.ctx.脚本延时 = lambda *a: None
    打.ctx.点击 = lambda x, y, **k: 点了.append((x, y))
    打._已停止, 打._保活心跳, 打.战斗是否仍在进行 = lambda *a: False, lambda *a: None, lambda *a: True
    打.读取兵栏槽位图像, 打._槽位数量文字有变化 = lambda *a: None, lambda *a: True
    打.是否为灰色图片 = lambda *a: False
    原 = [点 for _, 点, _ in 打.跟随控制法术计划(打.ctx.当前兵栏清单, [(180, 200)])]
    assert 打._照固定位置放法术(打.ctx, 打.跟随控制法术计划(打.ctx.当前兵栏清单, [(180, 200)]), (180, 200)) == 3
    落 = [点 for 点 in 点了 if 点[1] < 540]
    assert len(落) == 3 and sum(点 in 原 for 点 in 落) == 2 and any(abs(点[0] - 265) < 15 for 点 in 落)


def test_水晶防空要够像才算():
    from 模块.检测.防空识别 import _加载模板

    折 = _加载模板("img/防空火箭", 只要=frozenset({"crystal"}))[0][1][0][1]
    原 = (_加载模板("img/防空火箭", 只要=frozenset({"crystal"}))[0][1][0][0] ** 2).sum()
    assert 折 == pytest.approx(原 / 0.81, rel=1e-3)
