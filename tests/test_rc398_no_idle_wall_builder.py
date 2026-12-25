"""rc398：12/25 主号最后一个工人留着刷墙，菜单里又没有短活，从 14:06 一直空到 15:40。没有短活就去升大的。"""

import time
from types import SimpleNamespace as NS

import pytest

from 任务流程.升级城墙 import 城墙升级任务
from 任务流程.日常.保持不闲 import 保持不闲任务
from 模块 import 刷墙工人
from tests.test_rc303_wall_builder import 境, 说过  # noqa: F401


def _不闲(ctx, 长们, 短=(), 翻完=True):
    """``长们``：每次派长活升了什么。留一个刷墙时第一次派不出去（该留）。"""
    任务, 叫过 = 保持不闲任务(ctx), []

    def 建筑类(c, 只做短活=False, 不留刷墙=False, **料):
        def 执行():
            叫过.append("短" if 只做短活 else "大" if 不留刷墙 else "长")
            if 只做短活:
                c._短活翻完没有 = 翻完
            升 = list(短) if 只做短活 else list(长们) if 不留刷墙 else []
            c._最近建筑升级结果 = {"状态": "成功" if 升 else "跳过", "原因": "", "已升级": 升, "资源不足": [],
                          "工人状态": {"空闲": 0 if 升 else 1, "总数": 5}}
            return True
        return NS(执行=执行)

    任务.建筑任务类 = 建筑类
    任务._出门前先刷墙 = lambda 库: 叫过.append("刷")
    ctx.设置.不闲建筑优先级 = ["兵营"]
    刷墙工人.记一笔(ctx.数据库, "满仓")
    return 任务, 叫过


def test_没有短活_先刷墙再去升大的(境):                                      # noqa: F811
    任务, 叫过 = _不闲(境, ["暗黑重油钻井"])
    assert 任务.执行工人段() is True
    assert 叫过[0] == "长" and 叫过[-2:] == ["刷", "大"] and "短" in 叫过
    assert 境._最近建筑升级结果["已升级"] == ["暗黑重油钻井"] and 说过(境, "不让他干等")
    叫过.clear()
    assert 任务.执行工人段() is True and 叫过 == ["长", "刷", "大"]              # 三小时内不再翻短活


def test_有短活照旧接短活(境):                                              # noqa: F811
    任务, 叫过 = _不闲(境, ["暗黑重油钻井"], 短=["隐形炸弹"])
    assert 任务.执行工人段() is True and "大" not in 叫过
    assert 境._最近建筑升级结果["已升级"] == ["隐形炸弹"]


def test_没翻完整张菜单不算没有(境):                                         # noqa: F811
    任务, 叫过 = _不闲(境, ["暗黑重油钻井"], 翻完=False)
    assert 任务.执行工人段() is True and "大" not in 叫过


def test_大的也升不起_二十分钟内不再试(境):                                    # noqa: F811
    任务, 叫过 = _不闲(境, [])
    assert 任务.执行工人段() is True and 叫过[-1] == "大"
    叫过.clear()
    assert 任务.执行工人段() is True and "大" not in 叫过 and 说过(境, "先去攒钱")
    境._升大的没成 = time.time() - 1300
    任务.执行工人段()
    assert 叫过[-1] == "大"


@pytest.mark.parametrize("没短活, 留", ((False, 刷墙工人.短活时留底比例), (True, True)))
def test_没有短活时刷墙给大的留三成(境, 没短活, 留):                             # noqa: F811
    刷墙工人.记一笔(境.数据库, "满仓")
    if 没短活:
        刷墙工人.没短活(境.数据库)
    assert 城墙升级任务.__new__(城墙升级任务)._要给工人留底(境) == 留


def test_还没翻过短活时_出门前刷墙也留三成(monkeypatch):
    """agy 审出来的：先刷到剩一成，翻完才知道没有短活，大的就升不起了。"""
    from types import SimpleNamespace as NS

    from 任务流程 import 升级城墙
    from 任务流程.日常 import 日常公共
    from 模块 import 刷墙工人, 账号模式

    monkeypatch.setattr(账号模式, "允许托管派工人", lambda *_: True)
    monkeypatch.setattr(刷墙工人, "该留", lambda _: True)
    monkeypatch.setattr(刷墙工人, "刚翻过没短活", lambda _: False)
    monkeypatch.setattr(日常公共, "读取任务记录", lambda *_: {})
    类 = next(值 for 值 in vars(升级城墙).values() if isinstance(值, type) and hasattr(值, "_要给工人留底"))
    上 = NS(设置=NS(是否保持实验室工人不闲=True), 数据库=None)
    assert 类._要给工人留底(None, 上) == 刷墙工人.短活时留底比例
    上._先别刷光 = True
    assert 类._要给工人留底(None, 上) is True
