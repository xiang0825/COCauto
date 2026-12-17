"""rc239：2026-12-16/17 挂机的两个死循环。

1. 12/16 23:00–12/17 09:30 刷墙转了 325 轮一块没刷：本批早已停用「选择整行」后，
   每块墙选中都被当成「刚整行失败」关掉重来。
2. 12/17 09:37 起右侧建造菜单关不掉 3 个多小时：关菜单时总是先拍第一帧（还没两帧确认），
   红叉被点击护栏拦下约 900 次；误开的英雄升级详情也没人关。
"""
from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

import cv2
import numpy as np

from 任务流程.基础任务框架 import 任务上下文
from 任务流程.升级城墙 import 城墙升级任务
from 线程.自动化机器人 import 自动化机器人
from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 页面识别器, 页面识别结果

FIXTURES = Path(__file__).with_name("fixtures")


def _菜单图():
    图 = cv2.imdecode(
        np.fromfile(str(FIXTURES / "home_wall_selected_build_menu_open_rc183.png"), np.uint8),
        cv2.IMREAD_COLOR,
    )
    return cv2.resize(图, (800, 600), interpolation=cv2.INTER_AREA)


# ---------------------------------------------------------------- 关建造菜单
def _护栏上下文(图, 识别器, 结果):
    ctx = 任务上下文.__new__(任务上下文)
    ctx.停止事件 = threading.Event()
    ctx._内存保护已触发 = False
    ctx._正在开启奖励宝箱 = False
    ctx._战斗中 = False
    ctx._点击识别截图 = 图
    ctx._最近点击页面结果 = 结果
    ctx.检查宝石商店危险页面 = lambda *a, **kw: False
    ctx._获取点击页面识别器 = lambda: 识别器
    ctx.置脚本状态 = lambda *a, **kw: None
    return ctx


def test_只认到一帧的建造菜单也能点红叉关掉_其他位置照旧拦():
    图 = _菜单图()
    识别器 = 页面识别器(模板匹配引擎())
    首帧 = 识别器.识别(图)
    # 真实识别器第一帧只给“候选”，这正是当时点红叉时缓存里的结果。
    assert 首帧.页面 == "未知" and any("建造菜单展开候选" in 项 for 项 in 首帧.依据)
    x1, y1, x2, y2 = 页面识别器.定位建造菜单关闭按钮(图)
    ctx = _护栏上下文(图, 识别器, 首帧)

    ctx.鼠标 = SimpleNamespace(_x=(x1 + x2) // 2, _y=(y1 + y2) // 2)
    assert ctx.输入前安全检查() is False          # 红叉放行
    for 点 in ((650, 380), (336, 556), (400, 300)):
        ctx.鼠标 = SimpleNamespace(_x=点[0], _y=点[1])
        assert ctx.输入前安全检查() is True       # 菜单条目、底部按钮、地图都拦


def test_只认到一帧时菜单流程自己的切页点击照常放行():
    """rc239~rc241 漏了：切「军队升级」「英雄装备」页签 (666,565)(720,565) 被拦，研究和装备升级做不了。"""
    图 = _菜单图()
    识别器 = 页面识别器(模板匹配引擎())
    首帧 = 识别器.识别(图)
    ctx = _护栏上下文(图, 识别器, 首帧)
    ctx.鼠标 = SimpleNamespace(_x=666, _y=565)
    assert ctx.输入前安全检查() is True           # 没有授权：照旧拦
    ctx._建造菜单内安全点击中 = True
    assert ctx.输入前安全检查() is False          # 菜单流程已核验的点击：放行


def test_普通未知页面不会因此放行任何点击():
    图 = np.zeros((600, 800, 3), np.uint8)
    识别器 = 页面识别器(模板匹配引擎())
    ctx = _护栏上下文(图, 识别器, 页面识别结果("未知", None, 0.0, ("无可靠页面特征",)))
    ctx._建造菜单展开放行当前点击 = Mock(return_value=True)
    ctx.鼠标 = SimpleNamespace(_x=786, _y=19)
    ctx.输入前安全检查()
    ctx._建造菜单展开放行当前点击.assert_not_called()


def test_待命收尾关菜单后仍在菜单就不算关掉():
    仍开着 = 页面识别结果("未知", None, 0.0, ("右侧建筑和英雄抽屉标题与列表特征", "建造菜单展开候选需两帧一致确认"))
    上下文 = SimpleNamespace(识别点击画面=Mock(side_effect=[仍开着, 仍开着]), 置脚本状态=Mock())
    with patch("任务流程.建造菜单公共.建造菜单助手") as 助手:
        assert 自动化机器人._清理已知残余面板回主页(上下文) is False
    助手.return_value._公共_关闭建造菜单.assert_called_once()

    上下文.识别点击画面 = Mock(side_effect=[仍开着, 页面识别结果("主世界主页", "主世界", 0.86, ())])
    with patch("任务流程.建造菜单公共.建造菜单助手"):
        assert 自动化机器人._清理已知残余面板回主页(上下文) is True


def test_待命收尾会关掉误开的英雄详情():
    上下文 = SimpleNamespace(
        识别点击画面=Mock(return_value=页面识别结果("升级详情弹窗", None, 0.96, ())),
        关闭误开的窗口=Mock(return_value=True),
        置脚本状态=Mock(),
    )
    assert 自动化机器人._清理已知残余面板回主页(上下文) is True
    assert 上下文.关闭误开的窗口.call_args.kwargs["允许关英雄详情"] is True


def test_英雄详情默认仍留给英雄任务_明确允许时才关():
    ctx = 任务上下文.__new__(任务上下文)
    ctx._战斗中 = False
    ctx.置脚本状态 = Mock()
    ctx._检测升级详情弹窗关闭点 = Mock(return_value=(700, 60))
    ctx._当前画面是英雄升级详情 = Mock(return_value=True)
    ctx.获取OCR引擎 = Mock(return_value=Mock(return_value=([], None)))
    ctx._OCR确认升级详情页 = Mock(return_value=True)
    ctx.点击已确认安全按钮 = Mock(return_value=True)
    ctx.op = SimpleNamespace(获取屏幕图像cv=Mock(return_value=np.zeros((600, 800, 3), np.uint8)))
    图 = np.zeros((600, 800, 3), np.uint8)

    assert ctx.关闭升级详情弹窗(图) is False
    ctx.点击已确认安全按钮.assert_not_called()

    ctx.关闭升级详情弹窗(图, 允许关英雄详情=True)
    ctx.点击已确认安全按钮.assert_called()
    assert ctx.点击已确认安全按钮.call_args.args[:2] == (700, 60)


# ---------------------------------------------------------------- 刷墙空转
def _墙任务():
    ctx = SimpleNamespace(
        停止事件=threading.Event(),
        数据库=MagicMock(),
        op=SimpleNamespace(获取屏幕图像cv=lambda *a, **k: np.zeros((600, 800, 3), np.uint8)),
        ocr引擎=MagicMock(),
        模板识别=MagicMock(),
        页面恢复失败=False,
        状态日志=[],
        脚本延时=lambda *a, **k: None,
    )
    ctx.置脚本状态 = lambda msg, *a, **k: ctx.状态日志.append(str(msg))
    任务 = 城墙升级任务(ctx)
    return ctx, 任务


def _选中墙OCR():
    return [[[[300, 380], [420, 380], [420, 400], [300, 400]], "城墙（10级）", 0.99]]


def test_本批早已停用整行时选中的墙直接升级不再关掉():
    ctx, 任务 = _墙任务()
    ctx._本批禁用选择整行 = True
    任务._等待底部操作条稳定 = Mock()
    任务._候选点击后确认主世界 = Mock(return_value=True)
    任务.执行OCR识别 = Mock(return_value=_选中墙OCR())
    任务.解析城墙状态 = Mock(return_value={"等级": 10, "状态": "可升级", "金币费用": 250000, "圣水费用": 250000})
    任务._自动更新最低刷墙门槛 = Mock()
    任务._安全关闭已确认面板 = Mock()
    任务.执行升级 = Mock(return_value=True)
    任务.记录城墙升级提交 = Mock()
    任务._批内延迟复位视距 = True

    assert 任务._升级已选中城墙(ctx, 9_000_000, 3_800_000) is True
    任务.执行升级.assert_called_once()
    任务._安全关闭已确认面板.assert_not_called()
    assert not getattr(ctx, "_本批刚刚禁用选择整行", False)


def test_这一次刚发现整行太贵才关掉重选():
    ctx, 任务 = _墙任务()
    ctx._本批禁用选择整行 = False
    任务._等待底部操作条稳定 = Mock()
    任务._候选点击后确认主世界 = Mock(return_value=True)
    任务.执行OCR识别 = Mock(return_value=_选中墙OCR())
    任务.解析城墙状态 = Mock(return_value={"等级": 10, "状态": "可升级", "金币费用": 250000, "圣水费用": 250000})
    任务._自动更新最低刷墙门槛 = Mock()
    任务._安全关闭已确认面板 = Mock()
    任务.执行升级 = Mock(return_value=True)

    def 整行太贵(上下文, *a, **k):
        上下文._本批禁用选择整行 = True
        return None

    任务._尝试选择整行升级 = Mock(side_effect=整行太贵)
    assert 任务._升级已选中城墙(ctx, 9_000_000, 3_800_000) is False
    任务._安全关闭已确认面板.assert_called_once()
    任务.执行升级.assert_not_called()
    assert ctx._本批刚刚禁用选择整行 is True


def test_批量刷墙连续三轮没刷成就停():
    ctx, 任务 = _墙任务()

    def 空转():
        ctx._本批刚刚禁用选择整行 = True
        return False

    任务.刷一次墙 = Mock(side_effect=空转)
    任务._批量刷墙(ctx, None)
    assert 任务.刷一次墙.call_count == 城墙升级任务.批量刷墙最多连续空转
    assert any("连续 3 轮没有刷成一块" in m for m in ctx.状态日志), ctx.状态日志


def test_批量刷墙中间刷成过就重新计数():
    ctx, 任务 = _墙任务()
    结果 = iter([False, False, True, False, False, True, False, False, False])

    def 交替():
        值 = next(结果)
        if not 值:
            ctx._本批刚刚禁用选择整行 = True
        return 值

    任务.刷一次墙 = Mock(side_effect=交替)
    任务._批量刷墙(ctx, None)
    assert 任务.刷一次墙.call_count == 9
