import pytest
from 任务流程.基础任务框架 import 任务上下文


def 判断(名称):
    return 任务上下文._OCR确认英雄升级详情([
        (None, 字, .98) for 字 in (名称, "生命值", "所需空间", "升至13级", "升级时间", "确认")
    ])


@pytest.mark.parametrize("名", ["弓箭手", "巨人", "英雄猎手", "", "隐形法术"])
def test_研究属性不能单独证明英雄(名):
    assert not 判断(名)


@pytest.mark.parametrize("名", ["野蠻人之王", "野人之王", "写航女皇", "亡昊王子", "大守護者", "飛盾戰神", "飛龍公爵"])
def test_英雄名兼容(名):
    assert 任务上下文._OCR确认英雄升级详情([(None, 名), (None, "升至13级"), (None, "确认")])
