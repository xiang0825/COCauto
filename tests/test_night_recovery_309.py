"""夜世界出击前的残余面板、升级详情回原世界、待命心跳与启动奖励页复核回归测试。"""
import threading
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 线程.自动化机器人 import 自动化机器人
from 任务流程.建造菜单公共 import _复位前确认主页
from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务
from 任务流程.夜世界.夜世界打鱼.打开进攻页面任务 import 打开进攻页面


@pytest.mark.parametrize("期限", [30, 120, 200])
def test_性能记录沿用触发日志的心跳期限(monkeypatch, 期限):
    from 模块 import 性能计数器

    机 = 自动化机器人.__new__(自动化机器人)
    机.主线程 = threading.current_thread()
    机.日志队列 = None
    机.数据库 = Mock()
    机.停止事件 = threading.Event()
    monkeypatch.setattr(性能计数器.全局计数器, "到期需要输出", lambda *_: True)
    monkeypatch.setattr("线程.自动化机器人.time.time", lambda: 1000)
    机.记录日志("安全待命仍在运行", 期限)
    调用 = 机.数据库.记录日志.call_args_list
    assert len(调用) == 2 and 调用[1].args[0].startswith("[性能统计]")
    assert 调用[1].args[1] == 调用[0].args[1] == 1000 + 期限
    机.数据库.读取最后日志.return_value = NS(
        记录时间=1000, 下次超时=调用[1].args[1], 日志内容=调用[1].args[0]
    )
    for 间隔 in (66, 期限 + 6):
        monkeypatch.setattr("线程.自动化机器人.time.time", lambda: 1000 + 间隔)
        assert 机.检查超时()[0] == (间隔 > 期限 + 5)


@pytest.mark.parametrize(
    "标志", ["页面恢复失败", "_宝石保护已触发", "_内存保护已触发", "刷墙安全中止"]
)
def test_前一步安全中止后不得打开夜世界进攻面板(标志):
    ctx = NS(点击=Mock(return_value=True), 置脚本状态=Mock(), **{标志: True})
    任务 = 打开进攻页面.__new__(打开进攻页面)
    任务.上下文 = ctx
    任务._读取当前页面名称 = lambda: "夜世界主页"
    任务.是否出现开始进攻 = lambda: True
    任务._查找立即寻找按钮中心 = lambda: (592, 397)
    assert 任务.执行() is False
    ctx.点击.assert_not_called()


def 面板():
    图 = np.full((600, 800, 3), 20, np.uint8)
    图[80:528, 100:700] = 205
    图[356:432, 515:673] = (55, 210, 140)
    cv2.rectangle(图, (664, 90), (696, 132), (0, 0, 210), -1)
    for y, y2 in [(100, 122), (122, 100)]:
        cv2.line(图, (672, y), (688, y2), (255, 255, 255), 3)
    return 图


def 环境():
    文们 = ["开始进攻", "立即寻找！"] * 2
    ocr = Mock(side_effect=[([([], 文, 0.98)], None) for 文 in 文们])
    return NS(
        op=NS(获取屏幕图像cv=Mock(side_effect=[面板(), 面板()])),
        获取OCR引擎=lambda: ocr,
        脚本延时=Mock(),
        停止事件=threading.Event(),
        点击已确认安全按钮=Mock(return_value=True),
        置脚本状态=Mock(),
    )


def test_只点关闭一次不触发立即寻找():
    from 任务流程.夜世界.进攻面板恢复 import 关闭残留进攻面板

    ctx = 环境()
    assert 关闭残留进攻面板(ctx, 面板())
    assert not 关闭残留进攻面板(ctx, 面板())
    ctx.点击已确认安全按钮.assert_called_once_with(680, 111, 延时=500)
    assert ctx.op.获取屏幕图像cv.call_count == 2
    assert all(c.kwargs["强制刷新"] for c in ctx.op.获取屏幕图像cv.call_args_list)


@pytest.mark.parametrize(
    "情况",
    [
        "宝石",
        "内存",
        "战斗中",
        "暂停",
        "停止",
        "帧消失",
        "红叉消失",
        "按钮变色",
        "文字变化",
        "识别失败",
        "分数低",
    ],
)
def test_任何一帧不符或保护时零点击(情况):
    from 任务流程.夜世界.进攻面板恢复 import 关闭残留进攻面板

    ctx = 环境()
    if 情况 in ("宝石", "内存", "战斗中"):
        setattr(ctx, "_" + 情况 + ("保护已触发" if 情况 != "战斗中" else ""), True)
    if 情况 == "暂停":
        ctx.继续事件 = threading.Event()
    if 情况 == "停止":
        ctx.脚本延时.side_effect = lambda *_: ctx.停止事件.set()
    if 情况 in ("帧消失", "红叉消失", "按钮变色"):
        帧 = 面板()
        if 情况 == "红叉消失":
            帧[85:136, 650:700] = 230
        if 情况 == "按钮变色":
            帧[356:432, 515:673] = 150
        ctx.op.获取屏幕图像cv.side_effect = [面板(), None if 情况 == "帧消失" else 帧]
    if 情况 in ("文字变化", "识别失败", "分数低"):
        返回 = list(ctx.获取OCR引擎().side_effect)
        返回[-1] = {
            "文字变化": [([], "立即完成", 0.99)],
            "识别失败": None,
            "分数低": [([], "立即寻找", 0.4)],
        }[情况]
        ctx.获取OCR引擎().side_effect = 返回
    assert not 关闭残留进攻面板(ctx, 面板())
    ctx.点击已确认安全按钮.assert_not_called()


@pytest.mark.parametrize(
    "世界,复核,成功",
    [
        ("夜世界", ["夜世界主页", "夜世界主页"], True),
        ("夜世界", ["夜世界主页", "未知"], False),
        ("主世界", ["夜世界主页", "夜世界主页"], False),
        ("夜世界", ["主世界主页", "主世界主页"], False),
    ],
)
def test_升级详情必须回原世界(世界, 复核, 成功, monkeypatch):
    from 任务流程.基础任务框架 import 任务上下文

    ctx = 任务上下文.__new__(任务上下文)
    ctx._待命恢复世界 = 世界
    ctx.置脚本状态 = Mock()
    ctx._检测升级详情弹窗关闭点 = Mock(side_effect=[(670, 40), None, None])
    ctx._当前画面是英雄升级详情 = Mock(return_value=False)
    ctx.获取OCR引擎 = Mock(return_value=Mock(return_value=([], None)))
    ctx._OCR确认升级详情页 = Mock(return_value=True)
    ctx.点击已确认安全按钮 = Mock(return_value=True)
    ctx.op = NS(获取屏幕图像cv=Mock(side_effect=[面板(), 面板()]))
    识别 = Mock(
        side_effect=[NS(页面=页, 世界=页[:3], 可信度=0.74, 摘要=lambda: "") for 页 in 复核]
    )
    ctx._获取点击页面识别器 = lambda: NS(识别=识别)
    时钟 = [0.0]
    monkeypatch.setattr("time.monotonic", lambda: 时钟[0])
    ctx.脚本延时 = lambda *_: 时钟.__setitem__(0, 时钟[0] + 1.4)
    assert ctx.关闭升级详情弹窗(面板()) is 成功
    assert ctx.页面恢复失败 is not 成功
    ctx.点击已确认安全按钮.assert_called_once()


def test_复位前确认主页遇到夜世界升级详情关闭后成功不锁输入():
    关闭 = Mock(return_value=True)
    ctx = NS(
        识别点击画面=Mock(return_value=NS(页面="升级详情弹窗", 可信度=0.96)),
        关闭升级详情弹窗=关闭,
        页面恢复失败=False,
    )
    日志 = Mock()
    assert _复位前确认主页(ctx, "夜世界二阶段切回一阶段", 日志) is True
    关闭.assert_called_once_with(允许目标世界="夜世界")
    assert ctx.页面恢复失败 is False


def test_启动时战斗奖励选择复核已回到战斗中解除锁定不停机():
    图 = np.zeros((600, 800, 3), dtype=np.uint8)
    战斗结果 = NS(页面="战斗中", 世界=None, 可信度=0.96)
    页面识别 = NS(
        识别=Mock(
            side_effect=[
                NS(页面="战斗奖励选择", 世界=None, 可信度=0.96),
                战斗结果,
            ]
        )
    )
    ctx = NS(
        尝试选择战斗奖励=Mock(return_value=False),
        op=NS(获取屏幕图像cv=Mock(return_value=图)),
        置脚本状态=Mock(),
        页面恢复失败=False,
        停止事件=threading.Event(),
        _最近点击页面结果=NS(页面="战斗奖励选择"),
        _结算输入已锁定日志=True,
    )
    任务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
    任务.上下文 = ctx

    assert 任务._启动阶段处理结算页(图, Mock(), 页面识别) is True
    assert ctx.页面恢复失败 is False
    assert not ctx.停止事件.is_set()
    assert ctx._最近点击页面结果 is 战斗结果
    assert ctx._结算输入已锁定日志 is False


def test_启动时战斗奖励选择复核仍为奖励页保持安全停机():
    图 = np.zeros((600, 800, 3), dtype=np.uint8)
    奖励结果 = NS(页面="战斗奖励选择", 世界=None, 可信度=0.96)
    页面识别 = NS(识别=Mock(side_effect=[奖励结果, 奖励结果]))
    ctx = NS(
        尝试选择战斗奖励=Mock(return_value=False),
        op=NS(获取屏幕图像cv=Mock(return_value=图)),
        置脚本状态=Mock(),
        页面恢复失败=False,
        停止事件=threading.Event(),
    )
    任务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
    任务.上下文 = ctx

    assert 任务._启动阶段处理结算页(图, Mock(), 页面识别) is True
    assert ctx.页面恢复失败 is True
    assert ctx.停止事件.is_set()
