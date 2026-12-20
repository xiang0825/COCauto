from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from 任务流程.日常 import 每日领取 as 商人, 战令免费奖励 as 战令
from 工具包.商店安全词 import 匹配真钱价格


图 = np.full((600, 800, 3), 90, dtype=np.uint8)
标题 = ("每周精选", (400, 60))
免费 = ("免费", (300, 310))


@pytest.mark.parametrize("价格", ["ＲＭ４．９０", "ＭＹＲ １９．９０", "４．９９", "￥１２", "4，99"])
def test_全角价格(价格):
    assert 匹配真钱价格(价格, 严格=True)


@pytest.mark.parametrize("危险", ["RM", "19.90", "宝石", "$", "50", "购买", "特惠礼包"])
def test_同一价格行有冲突不领(危险):
    assert 商人.免费货品([标题, 免费, (危险, (343, 310))]) is None
    assert 商人.免费货品([标题, 免费, (危险, (455, 310))]) == 免费[1]


@pytest.mark.parametrize("危险", ["4.99", "１９．９０", "RM", "$", "礼包", "購買"])
def test_白银轨附近疑似付费(危险):
    字 = [("赛季挑战", (370, 56)), ("领取", (310, 406)), (危险, (340, 400)), ("领取", (526, 410))]
    assert 战令.查找战令安全免费领取按钮(图, 字) == [(526, 410)]


def 跑商人(monkeypatch, 窗, 结束=None):
    ctx = SimpleNamespace(置脚本状态=Mock(), 点击已确认安全按钮=Mock(return_value=True), 脚本延时=Mock())
    monkeypatch.setattr(商人, "_打开", lambda *_: True)
    monkeypatch.setattr(商人, "_记", Mock())
    monkeypatch.setattr(商人, "_读", Mock(side_effect=[
        (图, [标题, 免费]), (图, 窗), (图, 结束 or [标题, ("售罄", (300, 265))])
    ]))
    成 = 商人.商人免费货品(ctx)
    return 成, [c.args for c in ctx.点击已确认安全按钮.call_args_list]


@pytest.mark.parametrize("窗", [
    [("确定", (400, 400))], [("购买商品", (400, 180)), ("领取", (400, 400))],
    [("领取", (400, 400)), ("50", (425, 400))],
    [("免费", (400, 400)), ("宝石", (405, 300))],
    [("领取", (400, 400)), ("领取", (480, 400))],
    [标题, ("免费", (400, 400))],
])
def test_不明确的二次弹窗只点一次(monkeypatch, 窗):
    assert 跑商人(monkeypatch, 窗) == (False, [免费[1]])


def test_领取后须回到货架且免费项消失(monkeypatch):
    窗 = [("免费", (400, 400))]
    assert 跑商人(monkeypatch, 窗) == (True, [免费[1], (400, 400)])
    assert 跑商人(monkeypatch, 窗, 窗)[0] is False
