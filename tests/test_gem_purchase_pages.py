"""充值页和宝石不足提示的离线 OCR 保护。"""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from 工具包.商店安全词 import 识别宝石购买页面
from 任务流程.基础任务框架 import 任务上下文


@pytest.mark.parametrize("片段,类型", [
    (["寶石", "不足", "前往獲取"], "宝石不足"),
    (["宝石数量不够", "前往获取"], "宝石不足"),
    (["Not enough", "Gems", "Get more"], "宝石不足"),
    (["Insufficient gems"], "宝石不足"),
    (["购买", "宝石"], "宝石商店"),
    (["GEM SHOP"], "宝石商店"),
    (["Gems", "RM4.90", "RM19.90"], "宝石商店"),
])
def test_多行OCR识别购买提示(片段, 类型):
    assert 识别宝石购买页面(片段) == 类型


@pytest.mark.parametrize("片段", [
    ["宝石", "20", "商店"], ["资源不足", "金币"], ["宝石 400", "收集"],
    ["获得更多星星"], ["not enough gold"], ["gem mine", "collect"], ["4.99", "19.99"],
])
def test_普通资源和单独数量不误认为宝石购买页(片段):
    assert 识别宝石购买页面(片段) is None


def test_现有弹窗OCR护栏阻断宝石不足且不依赖单行关键词():
    ctx = 任务上下文.__new__(任务上下文)
    ctx._战斗中 = False
    ctx.获取OCR引擎 = Mock(return_value=Mock(return_value=([
        ([[220, 100], [400, 100], [400, 140], [220, 140]], "寶石", 0.99),
        ([[250, 150], [360, 150], [360, 180], [250, 180]], "不足", 0.99),
        ([[240, 220], [400, 220], [400, 250], [240, 250]], "前往獲取", 0.99),
    ], None)))
    命中, 原因 = ctx._检测无宝石商店危险页(np.zeros((600, 800, 3), dtype=np.uint8))
    assert 命中 and "宝石不足" in 原因
