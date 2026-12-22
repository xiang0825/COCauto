"""rc360：都城金币捐光以后右上只剩图标、不写数字，当成 0，不再说「读不出来」。"""
from unittest.mock import patch

import pytest

from tests.test_daily_capital import 都城流程测试
from 任务流程.日常 import 日常公共


@pytest.mark.parametrize("字,图标,算空", [("", True, True), ("12,00o", True, False), ("", False, False)])
def test_只剩图标才算空(字, 图标, 算空):
    架 = 都城流程测试("_任务")
    架.setUp()
    try:
        架.参数.update(升级列表入口=[100, 100], 城区名称="")
        任务, ctx = 架._任务(余额=字)
        说 = []
        任务.日志 = 说.append
        with patch.object(日常公共, "匹配模板", lambda 图, 模, 区, *_, **__: (1, 1, 0.9) if 图标 and 区[0] == 680 else None):
            assert 任务.执行(), 说
        assert any("都城金币 0 未达到" in 句 for 句 in 说) is 算空
        assert any("读不出来" in 句 for 句 in 说) is not 算空
        assert (400, 300) not in 架._点(ctx)          # 没有就不进捐献
    finally:
        架.tearDown()
