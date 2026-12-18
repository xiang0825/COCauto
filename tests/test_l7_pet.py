from unittest.mock import Mock
from 任务流程.战宠升级.打开要升级的宠物 import 打开要升级的宠物任务 as 任务


def test_战宠名称优先于图片():
    t = 任务.__new__(任务)
    t.欲打开的宠物 = "莱希"
    t.宠物模板列表 = {}
    t.执行OCR识别 = Mock(
        return_value=[([[84, 55], [110, 55], [110, 75], [84, 75]], "莱希", 0.97)]
    )
    t.是否出现图片 = Mock()
    assert t._目标位置() == (123, 377)
    t.是否出现图片.assert_not_called()


def test_未知或付费列表拒绝定位():
    t = 任务.__new__(任务)
    t.欲打开的宠物 = "闪枭"
    t.宠物模板列表 = {}
    t.执行OCR识别 = Mock(
        return_value=[([[84, 55], [110, 55], [110, 75], [84, 75]], "购买闪枭", 0.99)]
    )
    assert t._目标位置() is None
