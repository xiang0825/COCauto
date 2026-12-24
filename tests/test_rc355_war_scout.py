"""rc355：部落战先把对手看一遍，再说先打几号、用哪一格（12/23 实机画面，名字都去掉了）。"""
import time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 任务流程.军队配置 import 军队格
from 任务流程.日常 import 日常公共, 部落战 as 战, 部落战侦察 as 侦, 面板工具
from 应用 import 总览数据
from 数据库.任务数据库 import 任务数据库

图目录 = Path(__file__).resolve().parent / "fixtures" / "部落战侦察"
现在 = 1_797_960_000.0


def _图(名):
    return cv2.imdecode(np.fromfile(图目录 / f"{名}.jpg", np.uint8), 1)


@pytest.fixture(scope="module")
def ctx():
    from 模块.检测.OCR识别器 import 安全OCR引擎

    引擎 = 安全OCR引擎()
    return NS(获取OCR引擎=lambda: 引擎, op=NS(_原始截图缓存=None))


def _读(ctx, 图, 区):
    return 侦._读文字(ctx, 图, 区)


# ---------------------------------------------------------------- 认画面
def test_认得在哪一边和侦察按钮(ctx):
    我, 敌 = _图("我方地图"), _图("点开一座")
    assert 侦.在哪一边(_读(ctx, 我, 侦.敌我区域)) == "我方"
    assert 侦.在哪一边(_读(ctx, 敌, 侦.敌我区域)) == "敌方"
    assert 侦.在哪一边([]) == ""
    assert 侦.侦察按钮(敌) == (404, 482) and 侦.侦察按钮(我) is None
    assert 侦._是地图(我) and 侦._是地图(敌) and not 侦.在侦察画面(敌)


@pytest.mark.parametrize("名,数", [("第3个", (3, 10)), ("最后一个", (10, 10))])
def test_侦察画面读得出第几个(ctx, 名, 数):
    图 = _图(名)
    assert 侦.在侦察画面(图) and not 侦._是地图(图) and 侦.侦察按钮(图) is None
    assert 侦.第几个(_读(ctx, 图, 侦.计数区域)) == 数


def test_绿色按钮上不是侦察两个字就不点():
    图 = _图("点开一座")
    图[468:496, 385:423] = 图[468:496, 358:384].mean(axis=1, keepdims=True).astype(np.uint8)      # 只剩绿底
    assert 侦.侦察按钮(图) is None
    图 = _图("点开一座")
    图[468:496, 385:423] = 图[468:496, 385:423][:, ::-1]                                          # 换成别的字
    assert 侦.侦察按钮(图) is None


def test_基地标签和自己是几号():
    字 = [("1.雷雨", (258, 184)), ("0/55", (399, 191)), ("2. 王某", (400, 223)), ("l.smith", (300, 200)), ("战斗", (54, 300)),
         ("12. abc", (300, 500))]
    标签 = 侦.基地标签(字)
    assert [(号, 点) for 号, _, 点 in 标签] == [(1, (258, 232)), (2, (400, 271)), (1, (300, 248))]      # 太靠下的不点
    assert 侦.我是几号(标签, "雷雨") == 1 and 侦.我是几号(标签, "完全不像") is None and 侦.我是几号(标签, None) is None
    assert 侦.我是几号([(3, "阿明明明", (0, 0)), (5, "阿明明月", (0, 0))], "阿明明日") is None      # 两个一样像就不猜


# ---------------------------------------------------------------- 算
def _座(号, 本):
    return {"号": 号, "防空": 4 if 本 else 0, "防空本": 本}


实机十个 = [_座(号, 本) for 号, 本 in enumerate((18, 17, 16, 15, 16, 16, 14, 0, 14, 0), 1)]


def _项(场, 均, 近, 强):
    return {"场次": 场, "均星": 均, "近星": 近, "近强": 强}


统计 = {"地面": _项(6, 1.8, [2, 2, 2, 2, 1, 2], [0, 0, 0, 1, 1, 1]), "空军": _项(10, 1.5, [3, 3, 3, 3, 3, 0, 0, 0, 0, 0], [0] * 5 + [1] * 5),
      "没打过": _项(1, 3.0, [3], [0])}


def test_名单由强到弱_补上认不准的():
    强 = {项["号"]: 项["强"] for 项 in 侦.定强弱(实机十个[::-1])}
    assert all(强[号] == 1 for 号 in range(1, 7)) and all(强[号] == 0 for 号 in range(7, 11))
    assert 侦.定强弱([_座(1, 0), _座(2, 0)])[0]["强"] is None
    assert 侦.定强弱([_座(1, 0), _座(2, 16)])[0]["强"] == 1
    assert 侦.说对手(实机十个) == 侦.说对手(实机十个, 16) == "防空强的 1～6 号；防空不强的 7～10 号"
    assert 侦.说对手(实机十个, 19) == "防空强的 1 号；防空不强的 2～10 号"            # 19 本号眼里 17 本不算强


def test_防空强弱用不同的军队():
    打多了 = {"地面": _项(60, 1.5, [2] * 30 + [1] * 30, [0] * 30 + [1] * 30), "空军": _项(60, 1.5, [3] * 30 + [0] * 30, [0] * 30 + [1] * 30)}
    assert 侦.选军队(打多了, 0, {}, 1.0)[0] == "空军" and 侦.选军队(打多了, 1, {}, 1.0)[0] == "地面"
    assert 侦.选军队(统计, 1, {}, 1.0)[0] == 侦.选军队(统计, 0, {}, 1.0)[0] == "地面"      # 各打五场看不出专长，用总成绩好的
    assert 侦.选军队({"没打过": 统计["没打过"]}, 0, {}, 1.0) == ("", 0.0)
    近 = {"甲": _项(5, 2.0, [2] * 5, [0] * 5), "乙": _项(5, 1.95, [2] * 5, [0] * 5)}
    assert 侦.选军队(近, 0, {"乙": 4}, 1.0)[0] == "乙"            # 差不多好就用已经存好的


def test_先打好打的_难的从弱一点的打起():
    主意 = 侦.出主意(实机十个, 统计, {"空军": 3}, 我号=8)
    assert [项["号"] for 项 in 主意][:4] == [8, 9, 10, 7]          # 比自己排名还前的放后面
    assert [项["号"] for 项 in 主意][4:] == [6, 5, 4, 3, 2, 1]
    assert [项["号"] for 项 in 侦.出主意(实机十个, 统计, {}, None)][:2] == [7, 8]
    assert [项["号"] for 项 in 侦.出主意(实机十个, 统计, {}, 我号=1, 几本=19)][:2] == [2, 3]
    说 = 侦.说主意(主意)
    assert "先打 8 号" in 说 and "第 3 格【空军】" in 说 and "1～6 号比较难" in 说
    assert "机会别浪费" in 侦.说主意(侦.出主意([_座(1, 16)], 统计, {}))
    assert "先不给建议" in 侦.说主意(侦.出主意(实机十个, {}, {})) and "先不给建议" in 侦.说主意([])


# ---------------------------------------------------------------- 记录、什么时候去
@pytest.fixture
def 库(tmp_path):
    return 任务数据库(文件路径=str(tmp_path / "t.db"))


def test_一场看一遍_准备日没看成的开打后再看(库):
    准备, 开打 = {"状态": "准备日", "剩余秒": 40000, "观战": False}, {"状态": "战斗日", "剩余秒": 80000, "观战": False}
    assert 侦.该侦察(库, 准备, 现在) and not 侦.该侦察(库, {**准备, "观战": True}, 现在)
    assert not 侦.该侦察(库, {**开打, "剩余秒": 600}, 现在)
    截止 = 侦._战斗截止(准备, 现在)
    日常公共.写入任务记录(库, 侦.记录键, {"战斗截止": 截止, "阶段": "准备日", "对手": 实机十个, "试过": 1})
    assert not 侦.该侦察(库, 准备, 现在) and not 侦.该侦察(库, 开打, 截止 - 80000)
    日常公共.写入任务记录(库, 侦.记录键, {"战斗截止": 截止, "阶段": "准备日", "对手": [], "试过": 3})
    assert not 侦.该侦察(库, 准备, 现在) and 侦.该侦察(库, 开打, 截止 - 80000)
    日常公共.写入任务记录(库, 侦.记录键, {"战斗截止": 截止, "阶段": "战斗日", "对手": [], "试过": 3})
    assert not 侦.该侦察(库, 开打, 截止 - 80000) and 侦.该侦察(库, 准备, 截止 + 9 * 3600)
    assert 侦.读记录(库, 现在) == {}


def test_部落战要用的先存进格子(库, monkeypatch):
    from 任务流程.军队配置 import 阵容预设

    甲, 乙, 丙 = list(阵容预设.预设映射)[:3]
    日常公共.写入任务记录(库, 侦.记录键, {"战斗截止": 现在 + 9e4, "对手": 实机十个, "主意": [
        {"阵容": 乙}, {"阵容": 乙}, {"阵容": 丙}, {"阵容": ""}]})
    军队格._记一格(库, 4, {"签名": "x", "阵容": 丙, "计划": {}})
    assert 侦.要先存的(库, 现在) == [乙]
    assert 侦.要先存的(库, 现在 + 1e5) == []                                   # 打完就不算了
    monkeypatch.setattr(军队格, "_阵容统计", lambda 库: {})
    assert 军队格.该存哪套(库, [甲, 乙], [乙]) == (乙, "部落战要用")
    assert 军队格.该存哪套(库, [甲, 乙])[0] == 甲


def test_总览接下来写得出部落战():
    记 = {"战斗截止": 现在 + 30 * 3600, "阶段": "准备日", "对手": 实机十个, "主意": 侦.出主意(实机十个, 统计, {"空军": 3})}
    升级 = [NS(名称=f"箭塔{i}", 世界="主世界", 类别="建筑", 完成时间=现在 + 60 * (i + 1)) for i in range(6)]
    项们 = 总览数据.接下来(升级, 现在=现在, 部落战=侦.预告们(记, 现在))
    assert len(项们) == 5 and 项们[-1].图标 == "部落战" and 项们[-1].时间 == 现在 + 6 * 3600
    assert 项们[-1].文字.startswith("部落战开打：先打 7 号，用第 3 格【空军】")
    assert 侦.预告们({}) == [] and 侦.预告们(记, 现在 + 7 * 3600)[0][0] == 记["战斗截止"]


# ---------------------------------------------------------------- 走一遍（假画面）
class 假游戏:
    """按点了哪里换画面；画面用 (哪一页, 第几个) 表示。"""

    def __init__(self, 几个=4, 开头="我方", 有钮=True, 卡在=0, 漏点=0):
        self.卡在, self.漏点 = 卡在, 漏点          # 到第几号就加载不出来；头几下右箭头点不上
        self.页, self.号, self.几个, self.有钮, self.点过 = 开头, 0, 几个, 有钮, []

    def 点(self, x, y):
        self.点过.append((x, y))
        if (x, y) == 侦.切换点 and self.页 == "我方":
            self.页 = "敌方"
        elif self.页 == "敌方" and (x, y) == (300, 248):
            self.页 = "小窗"
        elif self.页 == "小窗" and (x, y) == (404, 482):
            self.页, self.号 = "侦察", 1
        elif self.页 == "侦察" and (x, y) == 侦.右箭头:
            if self.漏点:
                self.漏点 -= 1
            elif self.号 != self.卡在:
                self.号 = self.号 % self.几个 + 1
        elif self.页 == "侦察" and (x, y) == 侦.战争地图点:
            self.页 = "敌方"
        elif self.页 in ("敌方", "小窗") and (x, y) == 战.回营坐标:
            self.页 = "主页"
        elif (x, y) == 战.图标坐标:
            self.页 = "我方"
        return True


@pytest.fixture
def 走(monkeypatch, 库):
    def 造(**参):
        戏 = 假游戏(**参)
        字 = {侦.敌我区域: lambda: {"我方": [("敌军", (740, 277))], "敌方": [("我军", (740, 277))], "小窗": [("我军", (740, 277))]}.get(戏.页, []),
             侦.标签区域: lambda: [("1. 某某", (300, 200))], 侦.计数区域: lambda: [(f"{戏.号}/{戏.几个}", (400, 488))]}
        monkeypatch.setattr(侦, "_截图", lambda c: 戏.页)
        monkeypatch.setattr(侦, "_读文字", lambda c, 图, 区: 字[区]())
        monkeypatch.setattr(侦, "侦察按钮", lambda 图: (404, 482) if 图 == "小窗" and 戏.有钮 else None)
        monkeypatch.setattr(侦, "在侦察画面", lambda 图: 图 == "侦察")
        monkeypatch.setattr(侦, "_是地图", lambda 图: 图 in ("我方", "敌方", "小窗"))
        monkeypatch.setattr(侦, "看一座", lambda 图, 几本=None: {"防空": 4, "防空本": 16 if 戏.号 <= 2 else 14})
        上 = NS(数据库=库, 点击已确认安全按钮=戏.点, 脚本延时=Mock(), 置脚本状态=Mock(),
               设备=NS(游戏内拉远视距=Mock(return_value=True)))
        return 戏, 上
    return 造


def test_一个个看完回到地图(走, 库, monkeypatch):
    戏, 上 = 走()
    monkeypatch.setattr("模块.账号档案.自己几本", lambda *a: None)
    monkeypatch.setattr("模块.学习.配兵探索.读取探索状态", lambda 库: {"主世界": {"阵容统计": 统计}})
    果 = 侦.侦察并记下(上, {"状态": "准备日", "剩余秒": 40000, "观战": False}, lambda: "某某", 现在)
    assert [项["号"] for 项 in 果["对手"]] == [1, 2, 3, 4] and 戏.页 == "敌方" and 果["我号"] == 1
    assert 戏.点过.count(侦.右箭头) == 3
    说 = [调.args[0] for 调 in 上.置脚本状态.call_args_list]
    assert "看了 4/4 个对手，对 16 本来说防空强的 1～2 号" in 说[0]
    assert "对号 1 号" in 说[1] and "最后半小时" in 说[1]                 # 自己排第一：先看对号，没把握就留着（rc372）
    assert not any("某某" in 句 for 句 in 说) and "某某" not in str(日常公共.读取任务记录(库, 侦.记录键))
    assert 侦.侦察并记下(上, {"状态": "准备日", "剩余秒": 39000, "观战": False}, None, 现在 + 1000) is None


def test_认不出侦察按钮就不点_记着试过几次(走, 库):
    戏, 上 = 走(有钮=False)
    读到 = {"状态": "战斗日", "剩余秒": 80000, "观战": False}
    for 次 in range(5):
        戏.页 = "我方"
        assert 侦.侦察并记下(上, 读到, None, 现在 + 次) is None
    assert set(戏.点过) == {侦.切换点, (300, 248)}
    assert 日常公共.读取任务记录(库, 侦.记录键)["试过"] == 3 and 戏.点过.count(侦.切换点) == 3


def test_看地图时顺便侦察_最后回到主页(走, 库, monkeypatch):
    戏, 上 = 走(开头="主页")
    上.设置 = NS(是否自动查看部落战状态=True)
    日常公共.写入任务记录(库, 战.状态键, {"状态": "准备日", "截止": time.time() + 4e4, "时间": time.time(), "来源": "主页倒计时"})
    monkeypatch.setattr(战, "_截图", lambda c: 戏.页)
    monkeypatch.setattr(面板工具, "截图", lambda c: 戏.页)
    monkeypatch.setattr(战, "_读文字", lambda *a: [])
    monkeypatch.setattr(战, "_是主世界主页", lambda c, 图: 图 == "主页")
    monkeypatch.setattr(面板工具, "是主世界主页", lambda c, 图: 图 == "主页")
    monkeypatch.setattr(战, "_玩家名", lambda *a: None)
    monkeypatch.setattr(战.页面识别器, "_部落战地图分数", staticmethod(lambda 图: 0.9 if 图 in ("我方", "敌方", "小窗") else 0.1))
    monkeypatch.setattr(战, "读地图", lambda *a: {"状态": "准备日", "剩余秒": 40000, "观战": False})
    assert 战.看地图(上)["状态"] == "准备日"
    assert 戏.页 == "主页" and len(日常公共.读取任务记录(库, 侦.记录键)["对手"]) == 4


def test_先拉远_没认出防空再拉远看一次(走, monkeypatch):
    戏, 上 = 走(几个=3)
    戏.页, 戏.号, 看过 = "侦察", 1, []

    def 看(图, 几本=None):
        看过.append(戏.号)
        return {"防空": 4, "防空本": 16} if 看过.count(戏.号) > (戏.号 == 2) else {"防空": 0, "防空本": 0}

    monkeypatch.setattr(侦, "看一座", 看)
    assert [项["防空"] for 项 in 侦._逐个看(上)[0]] == [4, 4, 4] and 看过 == [1, 2, 2, 3]
    assert 上.设备.游戏内拉远视距.call_count == 2
    上.设备.游戏内拉远视距.side_effect = RuntimeError
    戏.号 = 1
    assert len(侦._逐个看(上)[0]) == 3                      # 拉不动也照看


def test_从中间开始看_绕一圈看完一号(走, 库):
    戏, 上 = 走(几个=5)
    戏.页, 戏.号 = "侦察", 3
    assert [项["号"] for 项 in 侦._逐个看(上)[0]] == [3, 4, 5, 1, 2]


def test_侦察画面不再认成战斗结算_不锁输入():
    from 模块.检测.模板匹配器 import 模板匹配引擎
    from 模块.检测.页面识别器 import 页面识别器

    器 = 页面识别器(模板匹配引擎())
    assert 器.识别(_图("第3个")).页面 == "部落战侦察" and 器.识别(_图("点开一座")).页面 == "部落战地图"
    assert 页面识别器._部落战侦察分数(np.zeros((600, 800, 3), np.uint8)) < 0.5


@pytest.mark.parametrize("几本,有,没有", [(16, "red_purple", "gold_purple"), (None, "blue", "gold_purple"), (19, "blue", "green"),
                                       (20, "blue", "green"), (13, "ball", "gold_red")])
def test_高级防空跟自己的本数比(几本, 有, 没有):
    from 模块.检测.防空识别 import 高级外观

    assert 有 in 高级外观(几本) and 没有 not in 高级外观(几本)


def test_实机对手_十九本眼里不算高级():
    from 模块.检测 import 防空识别

    根 = Path(__file__).resolve().parents[1]
    图 = cv2.imread(str(根 / "tests" / "fixtures" / "air_defense" / "143306.jpg"))
    本们 = 防空识别.防空几本(图, 根 / "img" / "防空火箭")
    assert len(本们) == 4 and set(本们) <= {15, 16, 17}
    assert 防空识别.高级防空数(图, 根 / "img" / "防空火箭", 几本=16) == 4
    assert 防空识别.高级防空数(图, 根 / "img" / "防空火箭", 几本=19) == 0


def test_自己几本_档案换了才重读(tmp_path, monkeypatch):
    import os

    from 模块 import 账号档案

    assert 账号档案.自己几本(tmp_path) is None
    (tmp_path / "最新.json").write_text("{}", encoding="utf-8")
    读 = Mock(return_value=NS(大本营=19))
    monkeypatch.setattr(账号档案, "读取最新", 读)
    assert 账号档案.自己几本(tmp_path) == 账号档案.自己几本(tmp_path) == 19 and 读.call_count == 1
    os.utime(tmp_path / "最新.json", (1, 1))
    读.return_value = NS(大本营=16)
    assert 账号档案.自己几本(tmp_path) == 16


def test_箭头没点上再点一次_没看全下次接着看(走, 库, monkeypatch):
    monkeypatch.setattr("模块.账号档案.自己几本", lambda *a: None)
    戏, 上 = 走(漏点=1, 卡在=3)
    读到 = {"状态": "准备日", "剩余秒": 40000, "观战": False}
    果 = 侦.侦察并记下(上, 读到, None, 现在)
    assert [项["号"] for 项 in 果["对手"]] == [1, 2, 3] and 果["共"] == 4 and 上._看部落战中 is False
    戏.页, 戏.卡在 = "敌方", 0
    果 = 侦.侦察并记下(上, 读到, None, 现在 + 60)
    assert len(果["对手"]) == 4 and 果["试过"] == 2
    assert not 侦.该侦察(库, 读到, 现在 + 120)


def test_看部落战时过场像结算_不锁输入():
    from 任务流程.基础任务框架 import 任务上下文
    from 模块.检测.页面识别器 import 页面识别结果

    结 = 页面识别结果(页面="战斗结算", 世界=None, 可信度=0.94, 依据=("结果横幅+回营视觉0.94",))
    for 看着, 该是 in ((True, "未知"), (False, "战斗结算")):
        上 = 任务上下文.__new__(任务上下文)
        上.__dict__.update(_看部落战中=看着, _战斗中=False, 置脚本状态=Mock(), _本场结算视觉时间=0.0)
        上._获取点击识别截图 = lambda 强制=False: np.zeros((600, 800, 3), np.uint8)
        上._获取点击页面识别器 = lambda: NS(识别=lambda *a, **k: 结)
        上._识别战后奖励按钮 = lambda *a: None
        assert 上.识别点击画面().页面 == 该是
        assert bool(上._本场结算视觉时间) is not 看着
