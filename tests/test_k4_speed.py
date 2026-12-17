from types import SimpleNamespace as NS
from unittest.mock import Mock
from 数据库.任务数据库 import 玩家设置
from 任务流程.升级城墙 import 城墙升级任务


def test_默认关闭且只记本批():
    ctx = NS(设置=玩家设置(), _主世界墙组滑动次数=8, _本次顺手刷墙成功块数=1)
    assert not ctx.设置.批量刷墙提速
    assert 城墙升级任务._读取墙组滑动记忆(ctx) == 0
    ctx.设置.批量刷墙提速 = True
    assert 城墙升级任务._读取墙组滑动记忆(ctx) == 7
    ctx._本次顺手刷墙成功块数 = 0
    assert 城墙升级任务._读取墙组滑动记忆(ctx) == 0


def test_四块整行回放():
    ctx = NS(设置=NS(批量刷墙提速=False), 置脚本状态=Mock(), 点击=Mock(return_value=True))
    task = 城墙升级任务.__new__(城墙升级任务)
    task._批内延迟复位视距 = True
    按钮 = [([[280,480],[360,480],[360,520],[280,520]], "选择整行", .99)]
    行 = [([[400,480],[460,520]], "1000000", .99)]
    task.执行OCR识别 = Mock(return_value=行)
    task.解析城墙状态 = Mock(return_value={"状态":"可升级","金币费用":1000000})
    def 试():
        return task._尝试选择整行升级(ctx, 按钮, {"金币费用":250000}, 1000000, 0)
    assert 试() is None
    ctx.点击.assert_not_called()
    ctx.设置.批量刷墙提速 = True
    assert 试() == 行
    # 12/17 13:58 至 14:35 的 11 个连续提交间隔。原周期全保留，另计一次操作和 OCR。
    周期 = [183.1, 195.1, 206.6, 171.1, 213.4, 190.6, 197.3, 199.6, 217.6, 222.7, 211.3]
    额外 = ctx.点击.call_args.kwargs["延时"]/1000 + 2
    块数 = task.解析城墙状态.return_value["金币费用"] // 250000
    assert max((秒 + 额外) / 块数 for 秒 in 周期) < 60
    task.解析城墙状态.return_value = {"状态":"资源不足","金币费用":1250000}
    assert 试() is None and ctx._本批禁用选择整行
