"""rc342：第三种下兵顺序「龙先球后」——龙先进场，气球跟在后面；跟老的穿插着打，靠摧毁率决定用谁。"""
import random

import pytest

from 模块.学习 import 下兵顺序 as 序


def _档(名, *摧毁):
    return [{"下兵顺序": 名, "摧毁率": 值} for 值 in 摧毁]


老的 = _档(序.王先下, *[60, 65, 70] * 8) + _档(序.王殿后, *[55, 60, 65] * 8)


def _抽(记录, **多):
    选中 = [序.选(记录, 随机=random.Random(i), 有气球=True, **多)[0] for i in range(300)]
    return {名: 选中.count(名) / 300 for 名 in (序.王先下, 序.王殿后, 序.龙先球后)}


def test_新加的跟老的一半一半穿插着打():
    占 = _抽(老的)
    assert 0.4 < 占[序.龙先球后] < 0.6 and 占[序.王先下] > 占[序.王殿后]
    assert "龙先球后 0 场" in 序.选(老的, 有气球=True)[1]


def test_没带气球就不比这一种():
    assert {序.选(老的, 随机=random.Random(i))[0] for i in range(200)} <= {序.王先下, 序.王殿后}


def test_打够了好的多用_差的只留一点():
    好 = _抽(老的 + _档(序.龙先球后, *[80, 85, 90] * 5))
    差 = _抽(老的 + _档(序.龙先球后, *[30, 35, 40] * 5))
    assert 好[序.龙先球后] > 0.9 and 0 < 差[序.龙先球后] < 0.1


@pytest.mark.parametrize("龙先, 期望", [
    ([80, 85, 90] * 4, 序.龙先球后),
    ([80, 85, 90] * 3, 序.王先下),       # 没打够 12 场
    ([64, 66, 65] * 4, 序.王先下),       # 差不多，照原来的
])
def test_排位不做实验_够把握才换(龙先, 期望):
    for i in range(30):
        assert 序.选(老的 + _档(序.龙先球后, *龙先), 排位=True, 随机=random.Random(i), 有气球=True)[0] == 期望


@pytest.mark.parametrize("选中, 期望", [
    (序.龙先球后, [5, 4, 2, 1, 3, 6]),     # 蛮王 → 攻城 → 龙 → 气球 → 其他兵 → 脆皮英雄
    (序.王先下, [5, 4, 1, 2, 3, 6]),
])
def test_进攻真的按选中的顺序下(monkeypatch, 选中, 期望):
    import test_rc199_hero_order_and_recovery as 旧
    from 任务流程.主世界打鱼 import 战斗档案
    from 任务流程.主世界打鱼.进攻 import 进攻任务

    收到 = {}
    monkeypatch.setattr(战斗档案, "读取", lambda: [])
    monkeypatch.setattr(序, "选", lambda *a, **k: (收到.update(k), (选中, ""))[1])
    原 = 进攻任务._这场王殿后

    def 换成气球(self, 上下文, 清单):
        上下文.设置.自动试打法 = True
        return 原(self, 上下文, 清单)

    monkeypatch.setattr(进攻任务, "_这场王殿后", 换成气球)
    原流程 = 进攻任务.执行下兵流程

    def 改兵栏(self, 上下文, 目标):
        上下文.当前兵栏清单[0]["名称"] = "兵种_气球兵"
        return 原流程(self, 上下文, 目标)

    monkeypatch.setattr(进攻任务, "执行下兵流程", 改兵栏)
    顺序, _, 上下文 = 旧._下兵("稳健三星/集中主力右上", 英雄=("英雄_野蛮人之王", "英雄_飞龙公爵"))
    assert 顺序 == 期望 and 上下文.本场下兵顺序 == 选中 and 收到["有气球"]
