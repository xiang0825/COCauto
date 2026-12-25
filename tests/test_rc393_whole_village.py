"""rc393：选定对手后把整个村子认一遍：补上模板漏掉的投石炮、地狱之塔，模板认不出大本营时用它。"""
import threading
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

from 任务流程.主世界打鱼 import 认清这家
from 模块.检测 import 建筑模型, 防御识别
from 模块.检测.建筑模型 import 建筑
from 模块.检测.防御识别 import 防御, 整村款

仓 = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def 图():
    return cv2.imread(str(仓 / "tests/fixtures/rc393/enemy_th19_no_names.jpg"))      # 主号实机对手，名字都遮掉了


def test_真实对手_两座投石炮都在_模板一座都没认出(图):
    建们 = 建筑模型.找建筑(图)
    炮 = sorted((项.x, 项.y) for 项 in 建们 if 项.名称 == "投石炮")
    assert len(炮) == 2 and all(abs(x - 甲) < 8 and abs(y - 乙) < 8 for (x, y), (甲, 乙) in zip(炮, ((330, 392), (468, 391))))
    数 = Counter(项.名称 for 项 in 建们)
    assert 数["地狱之塔"] == 3 and 数["喷火器"] == 2 and 数["防空火箭"] >= 4 and len(建们) > 60, 数
    assert not [项 for 项 in 防御识别.查找防御(图, 仓 / "img/防御") if 项.名称 == "投石炮"]
    建筑模型.释放()


@pytest.mark.parametrize("坏图", [None, np.zeros((0, 0, 3), np.uint8), np.zeros((600, 800), np.uint8)])
def test_没图就是空的(坏图):
    assert 建筑模型.找建筑(坏图) == []


def test_模型装不起来_照旧用模板(monkeypatch, 图):
    建筑模型.释放()
    monkeypatch.setattr(建筑模型, "模型文件", 仓 / "没有这个文件.onnx")
    assert 建筑模型.找建筑(图) == [] and 建筑模型.找建筑(图) == []
    建筑模型.释放()


def test_译名都有_同一块地只留一座():
    假 = [(False, 0.95, "Inferno Tower", 100, 100, 140, 140), (False, 0.8, "Cannon", 104, 102, 142, 141),
         (True, 0.99, "X-Bow", 200, 100, 210, 140), (False, 0.8, "X-Bow", 190, 100, 230, 140)]
    assert [(项[2], 项[1]) for 项 in 建筑模型._去重(假)] == [("Inferno Tower", 0.95), ("X-Bow", 0.8)]
    assert len(建筑模型.译名) == 46


# ------------------------------------------------------------ 后台认
def test_后台认_没认完当没有_认完才有(monkeypatch):
    放, ctx = threading.Event(), NS()
    monkeypatch.setattr(建筑模型, "找建筑", lambda 图: 放.wait(5) and [建筑("大本营", 400, 300, 0.9, (0, 0, 0, 0))])
    起 = time.monotonic()
    认清这家.开始(ctx, None)
    assert time.monotonic() - 起 < 0.5 and 认清这家.建筑们(ctx) == [] and 认清这家.大本营(ctx, 0.05) is None
    放.set()
    assert 认清这家.大本营(ctx, 5) == (405, 300, 0.9)
    assert ctx._本场建筑活["秒"] is not None


def test_认的时候出错_不拖累打仗(monkeypatch):
    monkeypatch.setattr(建筑模型, "找建筑", lambda 图: 1 / 0)
    ctx = NS()
    认清这家.开始(ctx, None)
    assert 认清这家.建筑们(ctx, 5) == [] and 认清这家.建筑们(NS()) == []


# ------------------------------------------------------------ 补进冰冻目标
def test_补上_同一座不重复_冻过的不再加回来():
    表 = [防御("地狱之塔", 100, 100, 0.8, "地狱之塔_19")]
    见过 = [*表, 防御("喷火器", 300, 300, 0.8, "喷火器_19")]             # 这座已经冻过，从表里拿走了
    建们 = [建筑("地狱之塔", 101, 106, 0.95, ()), 建筑("地狱之塔", 200, 200, 0.95, ()), 建筑("喷火器", 299, 303, 0.9, ()),
          建筑("投石炮", 400, 304, 0.9, ()), 建筑("金矿", 10, 10, 0.99, ())]
    多 = 防御识别.补上(表, 建们, 见过)
    assert [(项.名称, 项.x, 项.y, 项.款) for 项 in 多] == [("地狱之塔", 200, 196, 整村款), ("投石炮", 400, 300, 整村款)] and len(表) == 3


def test_没模板的拿开战画面比_打掉了就不冻(图):
    项 = 防御("投石炮", 330, 388, 0.97, 整村款)
    assert 防御识别.还在(图, 项, 仓 / "img/防御", 图)
    晃 = np.roll(图, (1, 2), (0, 1))
    assert 防御识别.还在(晃, 项, 仓 / "img/防御", 图)
    没了 = 图.copy()
    没了[365:415, 305:358] = 图[430:480, 200:253]                       # 换成别的地面
    assert not 防御识别.还在(没了, 项, 仓 / "img/防御", 图)
    assert 防御识别.还在(没了, 项, 仓 / "img/防御", None)                 # 没得比就当还在


def test_要紧防御_认完了补一次(monkeypatch):
    from 任务流程.主世界打鱼.进攻_法术 import 法术Mixin

    说 = []
    原 = 防御("地狱之塔", 100, 100, 0.8, "地狱之塔_19")
    monkeypatch.setattr(防御识别, "查找防御", lambda *a: [原])
    完 = threading.Event()
    ctx = NS(_战斗开始兵栏画面=None, 置脚本状态=lambda 文: 说.append(文),
             _本场建筑活={"完": 完, "建": [建筑("投石炮", 400, 304, 0.9, ()), 建筑("地狱之塔", 100, 104, 0.9, ())], "秒": 1.0})
    人 = NS(_防空模板目录=lambda: "img", 地图边界顶点=[])
    表, _ = 法术Mixin._要紧防御(人, ctx)
    assert [项.名称 for 项 in 表] == ["地狱之塔"] and not 说                # 还没认完：先用模板的
    表.remove(原)                                                         # 冻过了
    完.set()
    表, _ = 法术Mixin._要紧防御(人, ctx)
    assert [项.名称 for 项 in 表] == ["投石炮"] and "投石炮" in 说[0]        # 冻过的地狱之塔没有加回来
    表.clear()
    assert 法术Mixin._要紧防御(人, ctx)[0] == [] and len(说) == 1


# ------------------------------------------------------------ 写进档案、打进安装包
def test_档案记下整村_没认完不记():
    from 模块.学习 import 战斗档案

    完, 记 = threading.Event(), {"大本营": None}
    活 = {"完": 完, "建": [建筑("大本营", 400, 300, 0.9, ()), 建筑("投石炮", 1, 2, 0.9, ()), 建筑("投石炮", 3, 4, 0.9, ()), 建筑("金矿", 5, 6, 0.9, ())], "秒": 3.2}
    战斗档案._记整村(记, 活)
    战斗档案._记整村(记, None)
    assert 记 == {"大本营": None}
    完.set()
    战斗档案._记整村(记, 活)
    assert 记 == {"大本营": [400, 300], "整村": {"大本营": [[400, 300]], "投石炮": [[1, 2], [3, 4]]}, "整村秒": 3.2}


def test_安装包要带上_来源写清楚():
    assert "模块/检测/建筑模型/home.onnx" in (仓 / "打包Mac应用.sh").read_text(encoding="utf-8")
    来源 = (仓 / "模块/检测/建筑模型/来源.md").read_text(encoding="utf-8")
    assert "Apache" in 来源 and "castellan" in 来源 and (仓 / "模块/检测/建筑模型/home.onnx").stat().st_size == 30_285_682


# ------------------------------------------------------------ 开机时还没看过 UID
@pytest.mark.parametrize("几个号, 出错", [(3, False), (3, True), (1, False)])
def test_开机看过UID以前_不记工人数(monkeypatch, 几个号, 出错):
    from 任务流程.日常 import 切换账号
    from 模块 import 多账号隔离
    from 线程.自动化机器人 import 自动化机器人

    那时 = []
    monkeypatch.setattr(多账号隔离, "列出全部账号槽", lambda *a: [{}] * 几个号)
    monkeypatch.setattr(多账号隔离, "补到达时间", lambda *a, **k: None)
    monkeypatch.setattr(切换账号, "核对", lambda *a: {})

    def 读名片(上):
        那时.append(上._还没核对是哪个号)
        if 出错:
            raise RuntimeError("断线")
        return {"标签": "x"}

    monkeypatch.setattr(切换账号, "读名片", 读名片)
    机, ctx = 自动化机器人.__new__(自动化机器人), NS(_换号=None, 置脚本状态=lambda *a: None)
    机._开机先不认号(ctx)
    assert ctx._还没核对是哪个号 is (几个号 > 1)
    机._换号后核对(ctx)
    assert ctx._还没核对是哪个号 is False and 那时 == ([True] if 几个号 > 1 else [])


# ------------------------------------------------------------ 标志塔：有它的对手明显难打
def test_标志塔_有就加一笔_几座一样_低本号不看(图):
    from 任务流程.主世界打鱼 import 对手难度
    from 任务流程.主世界打鱼.进攻 import 进攻任务

    顶点 = [(点.x, 点.y) for 点 in 进攻任务.地图边界顶点]
    高, 低 = (对手难度.看对手(图, 仓 / "img", 顶点, 本) for 本 in (19, 10))
    assert set(高.标志) == {"尖刺塔", "超级法师塔"} and 低.标志 == ()
    assert 高.难度 == pytest.approx(对手难度.算难度(高.高级防空, 高.防御) + 1.3) and "尖刺塔" in 高.说法
    认 = Counter(项.名称 for 项 in 防御识别.查找防御(图, 仓 / "img/防御_标志", 顶点))
    assert 认["尖刺塔"] == 2                                          # 有两座也只算一次


def test_算难度_没有标志塔跟以前一样():
    from 任务流程.主世界打鱼.对手难度 import 算难度

    assert 算难度(1, {"地狱之塔": 2}) == 算难度(1, {"地狱之塔": 2}, ()) == 0.78
    assert 算难度(1, {"地狱之塔": 2}, ("尖刺塔",)) == 1.48 and 算难度(3, None, ("超级法师塔",)) == 2.55
    assert 算难度(0, {}, ("没见过的塔",)) == 0.0


def test_标志塔不拿去冰冻():
    表 = []
    防御识别.补上(表, [建筑("尖刺塔", 1, 1, 0.9, ()), 建筑("超级法师塔", 90, 90, 0.9, ()), 建筑("地狱之塔", 200, 200, 0.9, ())])
    assert [项.名称 for 项 in 表] == ["地狱之塔"]
