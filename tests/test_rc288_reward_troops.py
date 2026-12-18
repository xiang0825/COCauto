"""rc288：战斗三选一——拿星时要兵并当场放；材料先拿最缺的（12/18 实机画面，村庄和名字已涂黑）。"""
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 任务流程.基础任务框架 import 任务上下文
from 任务流程.主世界打鱼.进攻 import 进攻任务
from 模块 import 战斗奖励选择 as 奖

夹具 = Path(__file__).parent / "fixtures" / "rc288"


@pytest.fixture(scope="module")
def 读():
    引擎 = 任务上下文.__new__(任务上下文).获取OCR引擎()
    左, 上, 右, 下 = 奖.OCR区域

    def _读(名):
        图 = cv2.imread(str(夹具 / f"{名}.png"))[上:下, 左:右]
        返回 = 引擎(图)
        结果 = 返回[0] if isinstance(返回, tuple) else 返回
        assert 奖.标题确认(结果, (左, 上))
        卡 = 奖.解析奖励卡片(结果, (左, 上))
        奖.标记已满(卡, 图, (左, 上))
        return 卡, 奖.在战斗中弹出(结果, (左, 上))

    return _读


def test_重油已满_看得出红角标_要兵时选兵(读):
    卡, 战中 = 读("三选一_重油已满_寒冰亡灵21")
    assert 战中 and [c.类型 for c in 卡] == ["材料", "暗黑重油", "兵种"]
    assert [c.已满 for c in 卡] == [False, True, False]
    assert 奖.选择奖励卡片(卡, 要兵=True).名称 == "寒冰亡灵"
    assert 奖.选择奖励卡片(卡).类型 == "材料"                          # 平时木材 850/1000 还没满，照旧先拿


def test_石材已满_平时拿圣水_圣水满仓就拿兵(读):
    卡, 战中 = 读("三选一_石材已满_雪怪2")
    assert 战中 and 卡[0].已满 and 卡[0].材料已满       # 这张的 1000/1000 会读成 10/1000，只能看红角标
    assert 奖.选择奖励卡片(卡).类型 == "圣水"
    assert 奖.选择奖励卡片(卡, 满的=["圣水"]).名称 == "冰霜大雪怪"


def test_三星后_先拿最缺的符石(读):
    卡, 战中 = 读("三选一_三星后_符石")
    assert not 战中                                                     # 打完才弹：这时候选兵没用
    assert not any(c.已满 for c in 卡)
    assert [c.名称 for c in 卡][2] == "符石" and (卡[2].已有, 卡[2].上限) == (0, 250)
    assert 奖.选择奖励卡片(卡).名称 == "符石"


def test_圣诞奇袭是法术_不当兵抢():
    卡 = [奖.奖励卡片(0, 242, "金币", 1000, "金币"), 奖.奖励卡片(2, 561, "圣诞奇袭", None, "法术")]
    assert 奖.选择奖励卡片(卡, 要兵=True).类型 == "金币"


def test_材料副标题没读出来_不能当成兵():
    框 = lambda x, y, 文: [[[x - 15, y - 8], [x + 15, y - 8], [x + 15, y + 8], [x - 15, y + 8]], 文, 0.9]
    卡 = 奖.解析奖励卡片([框(240, 328, "x137"), 框(240, 378, "木材"), 框(561, 378, "寒冰亡灵")])
    assert [c.类型 for c in 卡] == ["材料", "兵种"]


# ---------------------------------------------------------------- 选完怎么放
def _框架上下文(页面="战斗中", **多):
    ctx = 任务上下文.__new__(任务上下文)
    ctx.局部OCR = Mock(return_value=[])
    ctx.置脚本状态 = Mock()
    ctx.脚本延时 = lambda *a, **k: None
    ctx.点击已确认安全按钮 = Mock(return_value=True)
    ctx.识别点击画面 = Mock(return_value=NS(页面=页面, 可信度=0.96))
    ctx._获取点击页面识别器 = lambda: NS()
    ctx._补放奖励兵回调 = Mock()
    for 名, 值 in 多.items():
        setattr(ctx, 名, 值)
    return ctx


@pytest.mark.parametrize("拿星,排位,战中,要放", [
    (True, False, True, True), (False, False, True, False), (True, True, True, False), (True, False, False, False)])
def test_只有拿星的普通战斗才选兵并补放(monkeypatch, 拿星, 排位, 战中, 要放):
    卡 = [奖.奖励卡片(0, 242, "木材", 100, "材料", 850, 1000), 奖.奖励卡片(2, 561, "冰霜大雪怪", None, "兵种")]
    monkeypatch.setattr(奖, "标题确认", lambda *a: True)
    monkeypatch.setattr(奖, "解析奖励卡片", lambda *a: 卡)
    monkeypatch.setattr(奖, "在战斗中弹出", lambda *a: 战中)
    ctx = _框架上下文(_拿星模式=拿星, _本场为排位赛=排位)
    assert ctx.尝试选择战斗奖励()
    assert ctx.点击已确认安全按钮.call_args[0][0] == (561 if 要放 else 242)
    assert ctx._补放奖励兵回调.called is 要放


def test_补放出错不影响选奖励(monkeypatch):
    monkeypatch.setattr(奖, "标题确认", lambda *a: True)
    monkeypatch.setattr(奖, "解析奖励卡片", lambda *a: [奖.奖励卡片(2, 561, "冰霜大雪怪", None, "兵种")])
    monkeypatch.setattr(奖, "在战斗中弹出", lambda *a: True)
    ctx = _框架上下文(_拿星模式=True, _补放奖励兵回调=Mock(side_effect=RuntimeError("x")))
    assert ctx.尝试选择战斗奖励() is True


class 假战场:
    """一张 x21 的奖励兵卡；点卡选中，点场地放一只，连点放一批。"""

    def __init__(self, 数=21, 页面们=("战斗中",)):
        self.数, self.页面们, self.点卡 = 数, list(页面们), 0
        self._最近结算视觉时间 = 123.0
        self._战斗中, self.停止事件 = False, NS(is_set=lambda: False)
        self.当前兵栏清单 = [{"槽位": 1, "类别": "兵种", "名称": "兵种_飞龙", "区域": (100, 496, 156, 594)}]
        self.日志 = []
        self.置脚本状态 = lambda 文, *a, **k: self.日志.append(文)
        self.脚本延时 = lambda *a, **k: None

    def 识别点击画面(self, 强制=False):
        return NS(页面=self.页面们.pop(0) if len(self.页面们) > 1 else self.页面们[0], 可信度=0.96)

    def 点击(self, x, y, **k):
        assert self._战斗中 and not self._最近结算视觉时间       # 保护没解除时真机会拦下
        self.点卡 += 1
        return True


def _任务(monkeypatch, ctx):
    任务 = 进攻任务.__new__(进攻任务)
    卡 = {"槽位": 109, "类别": "兵种", "名称": "奖励兵", "数量": ctx.数, "区域": (58, 496, 114, 594)}
    画面 = np.zeros((600, 800, 3), np.uint8)
    monkeypatch.setattr(任务, "_获取屏幕图像", lambda *a, **k: 画面)
    monkeypatch.setattr(任务, "同步兵栏位置", lambda c, 图=None: c.当前兵栏清单.insert(0, 卡))
    monkeypatch.setattr(任务, "读取槽位显示兵量", lambda c, 区, *a: ctx.数)
    monkeypatch.setattr(任务, "战斗是否仍在进行", lambda c: True)
    monkeypatch.setattr(任务, "兵栏卡片明确未选中", lambda *a: False)
    for 名 in ("准备可下兵区域", "刷新选中兵种后的下兵边界", "_记录实际下兵反馈"):
        monkeypatch.setattr(任务, 名, Mock())
    for 名 in ("生成可下兵候选点", "生成外扩下兵候选点"):
        monkeypatch.setattr(任务, 名, Mock(return_value=[(264, 459)]))

    def 下一只(*a, **k):
        ctx.数 -= 1
        return True, (264, 459)

    def 一批(c, 点, 数, 模式, *a, **k):
        ctx.数 -= min(数, 12)
        return 数

    monkeypatch.setattr(任务, "尝试下兵至可用位置", Mock(side_effect=下一只))
    monkeypatch.setattr(任务, "执行高速下兵批次", Mock(side_effect=一批))
    return 任务


def test_二十一只几下就放完(monkeypatch):
    ctx = 假战场(21, ("未知", "未知", "战斗中"))
    任务 = _任务(monkeypatch, ctx)
    assert 任务.补放奖励兵(ctx, [{"中心坐标": (300, 300)}]) is True
    assert ctx.数 == 0 and ctx.点卡 == 1
    assert 任务.尝试下兵至可用位置.call_count == 2          # 一只一只放要 40 秒
    assert ctx._战斗中 is False and ctx._正在补放奖励兵 is False


def test_没确认还在战斗_一下都不点(monkeypatch):
    时 = iter(range(0, 100))
    monkeypatch.setattr("任务流程.主世界打鱼.进攻.time.monotonic", lambda: next(时))
    ctx = 假战场(3, ("战斗结算",))
    任务 = _任务(monkeypatch, ctx)
    assert 任务.补放奖励兵(ctx, [{"中心坐标": (300, 300)}]) is False
    assert ctx.点卡 == 0 and ctx.数 == 3
