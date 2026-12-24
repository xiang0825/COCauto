"""rc385：主世界把「新」建筑摆出来（新号、刚升完大本营）。"""
import threading
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from 任务流程.建筑升级 import 摆主世界新建筑 as 摆


def 图(名):
    文件 = Path(__file__).parent / "fixtures" / f"{名}.jpg"
    return cv2.resize(cv2.imdecode(np.fromfile(str(文件), np.uint8), 1), (800, 600))


def 卡(名, 价=100, 资源="金币", 数量=1):
    return {"名称": 名, "价": 价, "资源": 资源, "数量": 数量, "坐标": (690, 94)}


@pytest.fixture
def 做(monkeypatch):
    库 = {}
    monkeypatch.setattr(摆.日常公共, "写入任务记录", lambda _, 键, 值: 库.__setitem__(键, 值))
    monkeypatch.setattr(摆.日常公共, "读取任务记录", lambda _, 键: 库.get(键, {}))
    monkeypatch.setattr(摆.多账号隔离, "当前账号信息", lambda: {"大本营": 库.get("本", 2)})
    monkeypatch.setattr(摆.time, "time", lambda: 库.get("钟", 1000.0))
    monkeypatch.setattr(摆, "主世界建造菜单研究任务", object)

    def 跑(页们, 红=(), 摆不成=None):
        """页们：每一页菜单上的新卡；摆成一张就从菜单上消失。"""
        剩 = [list(页) for 页 in 页们]
        摆过, 位 = [], [0]
        任务 = 摆.摆主世界新建筑任务.__new__(摆.摆主世界新建筑任务)
        任务.上下文 = SimpleNamespace(停止事件=threading.Event(), 数据库=None, 置脚本状态=lambda *_: None)
        任务._最近建造菜单帧ROI = None

        def 打开(*_, **__):
            位[0] = 0
            return True, [(None, f"页{位[0]}")]
        任务._公共_打开建造菜单并切换标签 = 打开
        任务._公共_识别建造菜单 = lambda *_, **__: [(None, f"页{位[0]}")]
        任务._公共_快速滑动建造菜单 = lambda *_, **__: 位.__setitem__(0, min(位[0] + 1, len(剩) - 1))
        任务._公共_包含危险词 = lambda *_: None
        任务._收尾关闭残留面板 = lambda *_: None
        monkeypatch.setattr(摆.摆放新建筑, "找新卡", lambda 字, 图: list(剩[位[0]]))
        monkeypatch.setattr(摆, "去掉买不起的行", lambda 字, 图, **_名: (字, {项["名称"]: 项["价"] for 项 in 剩[位[0]] if 项["名称"] in 红}))

        def 摆出来(_, 项):
            摆过.append(项["名称"])
            if 摆不成 and 项["名称"] in 摆不成:
                return False, 摆不成[项["名称"]]
            for 页 in 剩:
                if 项 in 页:
                    页.remove(项)
            return True, "已摆出"
        monkeypatch.setattr(摆.摆放新建筑, "摆出来", 摆出来)
        return 任务, 摆过
    return SimpleNamespace(跑=跑, 库=库)


def test_造兵的先摆_再资源_再防御_城墙最后(做):
    任务, 摆过 = 做.跑([[卡("城墙", 0, "免费"), 卡("箭塔"), 卡("圣水收集器"), 卡("军营", 250, "圣水")]])
    成了, 没成 = 任务.摆一轮()
    assert 摆过 == 成了 == ["军营", "圣水收集器", "箭塔", "城墙"] and not 没成


def test_买不起的不点_记着下次再来(做):
    任务, 摆过 = 做.跑([[卡("训练营", 1000, "圣水"), 卡("加农炮")]], 红=("训练营",))
    assert 任务.摆一轮() == (["加农炮"], ["训练营"]) and 摆过 == ["加农炮"]


def test_第一页没有就往下翻(做):
    任务, 摆过 = 做.跑([[], [], [卡("迫击炮")]])
    assert 任务.摆一轮()[0] == ["迫击炮"]


def test_一张摆不成就换下一张_不死磕(做):
    任务, 摆过 = 做.跑([[卡("军营"), 卡("箭塔")]], 摆不成={"军营": "军营 没等到能摆的绿勾"})
    assert 任务.摆一轮() == (["箭塔"], ["军营"]) and 摆过 == ["军营", "箭塔"]


def test_工人都在忙就停(做):
    任务, 摆过 = 做.跑([[卡("军营"), 卡("箭塔")]], 摆不成={"军营": "军营 点了绿勾却弹窗（大师都在忙或钱不够），没摆成"})
    任务.摆一轮()
    assert 摆过 == ["军营"]


def test_多久看一次_升了大本营马上看(做, monkeypatch):
    上 = SimpleNamespace(停止事件=threading.Event(), 数据库=None, 置脚本状态=lambda *_: None)
    monkeypatch.setattr(摆, "摆主世界新建筑任务", lambda _: SimpleNamespace(摆一轮=lambda: ([], [])))
    assert 摆.该去(上)
    assert 摆.摆新建筑(上) is False and not 摆.该去(上)
    做.库["本"] = 3
    assert 摆.该去(上)
    做.库["本"], 做.库["钟"] = 2, 1000 + 13 * 3600
    assert 摆.该去(上)


@pytest.mark.parametrize("图名, 勾", [
    ("home_place_tick_on_grass", (401, 310)), ("home_place_wall_on_grass", (429, 284)),
    ("home_place_tick_far", (400, 310)),      # 18:15 镜头拉到最远，红叉只有 13 格宽
])
def test_草地跟绿勾一个颜色也认得(图名, 勾):
    """12/24 17:20 新号摆箭塔、加农炮、城墙，绿勾好好的，四次都说没等到。"""
    红叉, 绿勾 = 摆.摆放新建筑.找摆放按钮(图(图名))
    assert abs(绿勾[0] - 勾[0]) <= 3 and abs(绿勾[1] - 勾[1]) <= 3 and 19 <= 绿勾[0] - 红叉[0] <= 26


def test_没在摆放的画面不会认出绿勾():
    assert 摆.摆放新建筑.找摆放按钮(图("home_menu_new_cards")) is None
    assert 摆.摆放新建筑.找摆放按钮(图("home_th2_gem_row")) is None


def test_还没摆的新卡不当成升级项_角标不当成名字():
    """12/24 17:30：「回新」被当成建筑点开了，箭塔、加农炮在升级流程里也各白点一次。"""
    from 任务流程.建筑升级.升级普通建筑 import 看起来像建筑
    from 任务流程.建筑升级.寻找建筑 import 寻找建筑

    菜单 = 图("home_menu_new_cards")
    活 = 寻找建筑.__new__(寻找建筑)
    活.上下文 = SimpleNamespace(op=SimpleNamespace(获取屏幕图像cv=lambda 左, 上, 右, 下: 菜单[上:下, 左:右]))
    活.解析坐标 = lambda 框: (620, 框 - 7, 700, 框 + 7)
    assert [活._这一行是新卡(y) for y in (127, 174, 240, 287)] == [True] * 4
    assert [活._这一行是新卡(y) for y in (80, 336, 383, 430, 478)] == [False] * 5
    assert not any(看起来像建筑(文) for 文 in ("回新", "①新", "U新", "新", "香·"))
    assert all(看起来像建筑(文) for 文 in ("箭塔", "金矿", "X连弩", "加农炮", "城墙×25"))


def test_待放置的物品点卡再点绿勾_没有卡就不动(monkeypatch):
    点, 有 = [], [2]
    任务 = 摆.摆主世界新建筑任务.__new__(摆.摆主世界新建筑任务)

    def 按(x, y, 延时=0):
        点.append((x, y))
        if (x, y) == (401, 310):
            有[0] -= 1
    任务.上下文 = SimpleNamespace(停止事件=threading.Event(), 置脚本状态=lambda *_: None, 点击已确认安全按钮=按)
    任务.执行OCR识别 = lambda 区: [(None, "待放置的物品", 0.9)] if 有[0] else []
    任务._公共_取最新画面兼容 = lambda 上下文: None
    monkeypatch.setattr(摆.摆放新建筑, "_等稳", lambda 任务, 秒: ((378, 310), (401, 310)))
    monkeypatch.setattr(摆.摆放新建筑, "找摆放按钮", lambda 图: None)
    assert 任务.摆待放的() == 2 and 点 == [(400, 467), (401, 310)] * 2
    assert 任务.摆待放的() == 0 and len(点) == 4


def test_刚好在停就不记_下次开机马上看(monkeypatch):
    """12/24 17:46：停的那一刻记成「没有新建筑要摆」，歇了 12 小时。"""
    记, 停 = {}, threading.Event()
    停.set()
    monkeypatch.setattr(摆.日常公共, "写入任务记录", lambda _, 键, 值: 记.__setitem__(键, 值))
    monkeypatch.setattr(摆, "摆主世界新建筑任务", lambda 上下文: SimpleNamespace(摆一轮=lambda: ([], [])))
    monkeypatch.setattr(摆.多账号隔离, "当前账号信息", lambda: {"大本营": 2})
    上 = SimpleNamespace(停止事件=停, 数据库=None, 置脚本状态=lambda *_: None)
    assert 摆.摆新建筑(上) is False and not 记
    停.clear()
    assert 摆.摆新建筑(上) is False and 记
