from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from 任务流程.日常 import 都城捐金币, 都城突袭
from 任务流程.主世界打鱼 import 排位状态
from 应用.任务计划 import 任务不可用原因
from 数据库.任务数据库 import 任务数据库, 玩家设置
from 核心 import 任务生命周期 as 生命周期


@pytest.fixture
def 库(tmp_path):
    库 = 任务数据库(str(tmp_path / "db.sqlite"))
    yield 库
    库.关闭本线程连接()


@pytest.mark.parametrize(
    "模块,任务,键,字段",
    [
        (都城捐金币, 都城捐金币.都城捐金币任务, "capital_donate", "捐献目标点"),
        (都城突袭, 都城突袭.都城突袭任务, "capital_raid", "退出突袭页点"),
    ],
)
def test_都城配置不全无输入(monkeypatch, 模块, 任务, 键, 字段):
    参数 = dict(
        模块.默认参数,
        calibrated=True,
        都城金币图标模板="金.png",
        都城入口=[75, 440],
        捐献目标点=[340, 300],
        关闭捐献弹窗点=[120, 350],
        退出突袭页点=[722, 32],
        兵种栏格子=[[130, 570]],
        下兵点=[[700, 310]],
    )
    monkeypatch.setattr(模块, "读取参数", lambda: 参数)
    monkeypatch.setattr(模块.日常公共, "读取图片", lambda _: object())
    assert not 任务不可用原因(键)
    for 坏点 in (None, [0, 0], [800, 2], [True, 1], [0, 600]):
        参数[字段] = 坏点
        assert 字段 in 任务不可用原因(键)
        ctx = Mock()
        assert 任务(ctx, 参数).执行()
        ctx.点击.assert_not_called()
        ctx.op.获取屏幕图像cv.assert_not_called()


def test_排位跨轮跨日(库, monkeypatch):
    日期 = ["2026-12-17"]
    monkeypatch.setattr(
        排位状态, "time", NS(time=lambda: 120, strftime=lambda _: 日期[0])
    )
    for 次 in (1, 2, 1):
        assert 排位状态.记录排位战果(NS(数据库=库), 2, 75)["今日已打"] == 次
        if 次 == 2:
            日期[0] = "2026-12-18"


def test_星星提示包含两种状态():
    文 = 玩家设置.__dataclass_fields__["是否夜世界星星奖励"].metadata["描述"]
    assert "开始进攻" in 文 and "未校准" in 文


def test_保留统计兼容值(库):
    库.保存设置(玩家设置(是否试战统计胜率=False))
    assert 库.获取设置().是否试战统计胜率 is False


def test_暂停启动不唤醒():
    人 = Mock()
    人.继续事件.is_set.return_value = False
    生命 = 人._获取防休眠控制器.return_value
    生命周期.绑定会话(人, NS())
    生命.绑定线程.assert_called_once()
    生命.保持唤醒.assert_not_called()


def test_冷却不缩短已有等待():
    ctx = NS(任务计划等待秒=2100)
    生命周期.安排满仓等待(ctx, 0, 5)
    assert ctx.任务计划等待秒 == 2100
    ctx.任务计划等待秒 = 1
    生命周期.安排满仓等待(ctx, 1, 300)
    assert ctx.任务计划等待秒 == 1
    生命周期.安排满仓等待(ctx, 0, 5000)
    assert ctx.任务计划等待秒 == 1800


def test_恢复窗口边界():
    assert 生命周期.窗口内记录([1, None, "2", 4], 4, 3) == [2, 4]


def test_同值不写入且刷新外部字段(库):
    库.保存设置(玩家设置())
    甲, 乙 = 库.获取设置(), 库.获取设置()
    甲.开启刷墙 = True
    库.保存设置(甲)
    with 库._获取连接() as conn:
        前 = conn.total_changes
    库.保存设置(乙)
    assert 乙.开启刷墙 and conn.total_changes == 前


@pytest.mark.parametrize("切换", ["换设备", "换序列号", "页面新帧", "暂停"])
def test_点击缓存不跨帧(切换):
    import numpy as np
    from 核心.ADB屏幕 import ADB屏幕
    from 任务流程.基础任务框架 import 任务上下文

    取图 = Mock(side_effect=[np.full((600, 800, 3), i, np.uint8) for i in (1, 2)])

    def 设备():
        return NS(参考宽度=800, 参考高度=600, 设备序列号="甲", 获取屏幕图像cv=取图)

    ctx = 任务上下文.__new__(任务上下文)
    ctx.op = ADB屏幕(设备())
    assert ctx._获取点击识别截图()[0, 0, 0] == 1
    if 切换 == "换设备":
        ctx.op.设备 = 设备()
    elif 切换 == "换序列号":
        ctx.op.设备.设备序列号 = "乙"
    elif 切换 == "页面新帧":
        ctx.op.获取屏幕图像cv(强制刷新=True)
    else:
        生命周期.丢弃旧帧(ctx)
    assert ctx._获取点击识别截图()[0, 0, 0] == 2
    assert 取图.call_count == 2


def test_状态按类型取实际最后一行(库):
    with 库._获取连接() as conn:
        conn.execute("DELETE FROM 运行时状态")
        conn.commit()
    assert 库.获取最新完整状态().状态数据 == {}
    for 键 in ("", "a", "a1", "甲", "乙"):
        库.更新状态(键, 0)
        库.更新状态(键, 键)
    assert 库.获取最新完整状态().状态数据 == {k: k for k in ("", "a", "a1", "甲", "乙")}


def test_公共图像判断保留入口():
    import cv2
    from pathlib import Path
    from 任务流程.主世界打鱼.进攻 import 进攻任务
    from 任务流程.升级城墙 import 城墙升级任务
    from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务
    from 模块.检测.公共图像判断 import 检测断线弹窗

    assert 城墙升级任务.是否包含指定颜色_HSV is 进攻任务.是否包含指定颜色_HSV
    for 名 in ("home_max_zoom_rc182.png", "coc_idle_disconnect_18_647_5.png"):
        图 = cv2.imread(str(Path(__file__).parent / "fixtures" / 名))
        assert 图 is not None
        for 宽, 亮度 in [(800, 1), (640, 0.65), (1000, 0.4)]:
            帧 = cv2.convertScaleAbs(cv2.resize(图, (宽, 宽 * 3 // 4)), alpha=亮度)
            for 任务, 登录 in ((城墙升级任务, False), (检测游戏登录状态任务, True)):
                结果 = 任务._检测断线弹窗(帧)
                assert 结果 == 检测断线弹窗(帧, 登录=登录)
                if 名.startswith("home"):
                    assert not 结果[0]
