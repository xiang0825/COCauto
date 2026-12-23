"""rc364：点英雄技能会取消闪电的选中，要重新选中再放（全部日志里白白落空 579 次，每次等 4~6 秒）。"""
from types import SimpleNamespace

from tests.test_rc200_air_defense_lightning import _场景
from 任务流程.主世界打鱼 import 再放技能


def _打(第几发前点英雄, 点到=True):
    任务, 上下文, 落点, 吃, 日志 = _场景(每座要几发=3)
    选着 = [False]
    次, 落空 = [0], []
    原点击 = 上下文.点击

    def 点击(x, y, **参数):
        if y >= 490:
            选着[0] = 442 <= x < 498
            return True
        if not 选着[0]:
            落空.append((x, y))
            return True
        return 原点击(x, y, **参数)

    def 处理(ctx):
        次[0] += 1
        if 次[0] in 第几发前点英雄 and 点到:
            ctx._本场已释放英雄技能.add(次[0])
            选着[0] = False                         # 游戏里点了英雄卡，手上选着的法术就没了

    上下文.点击, 任务.处理待放英雄技能 = 点击, 处理
    上下文._待放英雄技能, 上下文._本场已释放英雄技能 = {4: {}}, set()
    任务.执行已识别闪电法术(上下文)
    return 落点, 落空, 日志


def test_放闪电途中点了英雄技能_一发都不落空():
    落点, 落空, 日志 = _打({1, 4, 5, 9})
    assert len(落点) == 11 and 落空 == []
    assert not any("没有放出" in 文 for 文 in 日志)


def test_没点英雄就不多点一次闪电卡():
    落点, 落空, _ = _打({1, 4}, 点到=False)
    assert len(落点) == 11 and 落空 == []


def test_点过几下_第一次和再放都算():
    上下文 = SimpleNamespace(_本场已释放英雄技能={4, 5}, _本场再放技能={4: {"次": 2}, 5: {"次": 0}})
    assert 再放技能.点过几下(上下文) == 4
    assert 再放技能.点过几下(SimpleNamespace()) == 0
