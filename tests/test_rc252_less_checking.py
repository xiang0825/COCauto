"""rc252：已知在忙就少查。

12/18 晚上托管每 15 分钟打开一次菜单查实验室（约 17 秒）：
- 研究剩余时间没记下来，到点前也一直查；
- 大守护者正在升级被记成「资源不足」，资源一涨就提前唤醒，可工人全忙根本升不了。
"""

from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import cv2

from 任务流程.建筑升级.升级英雄 import 升级英雄任务
from 任务流程.日常.保持不闲 import 保持不闲任务
from tests.test_rc247_hero_new_confirm import _任务 as _英雄任务
from tests.test_rc248_red_price import _现价染红, 夹具 as 英雄夹具


def test_英雄正在升级不记成资源不足():
    任务 = 升级英雄任务.__new__(升级英雄任务)
    任务.要升级的英雄 = "大守护者"
    任务.安全跳过 = False
    任务.上下文 = NS(op=NS(获取屏幕图像cv=Mock(return_value=None)), 置脚本状态=Mock())
    任务.执行OCR识别 = Mock(return_value=[])
    任务.关闭英雄升级页面 = Mock(return_value=True)
    assert 任务.执行() is False
    assert "资源不足" not in 任务.跳过原因


def test_确认窗红字价格记成资源不足():
    任务 = _英雄任务(允许升王=True)
    任务.上下文.op.获取屏幕图像cv = Mock(return_value=_现价染红(cv2.imread(英雄夹具)))
    assert 任务.执行() is False
    assert 任务.跳过原因 == "资源不足"


def _菜单(*项):
    def 框(cx, cy, w=60):
        return [[cx - w / 2, cy - 8], [cx + w / 2, cy - 8], [cx + w / 2, cy + 8], [cx - w / 2, cy + 8]]
    return [(框(cx, cy), 文, 0.99) for cx, cy, 文 in 项]


def test_实验室忙时记下最快完成的剩余时间():
    from 任务流程.兵种或法术升级.建造菜单研究 import 主世界建造菜单研究任务

    任务 = 主世界建造菜单研究任务.__new__(主世界建造菜单研究任务)
    任务.上下文 = NS(置脚本状态=Mock(), _托管巡检根目录=None)
    ocr = _菜单((690, 14, "军队升级"), (650, 75, "瓦基丽武神"), (740, 75, "11小时3分钟"), (690, 140, "建议升级"))
    任务._公共_打开建造菜单并切换标签 = Mock(return_value=(True, ocr))
    任务._查询实验室状态 = Mock(return_value=(0, 1))
    任务._公共_关闭建造菜单 = Mock()
    with patch("模块.托管决策脑.批量同步建造菜单升级中项目"):
        状态, _, _ = 任务.研究(["飞龙"])
    assert 状态 == "忙碌"
    assert 任务.最近研究剩余秒 == 11 * 3600 + 3 * 60


def _不闲(工人空闲, 账本):
    任务 = 保持不闲任务.__new__(保持不闲任务)
    任务.上下文 = NS()
    任务.数据库 = NS(获取最新完整状态=lambda: NS(状态数据={"工人状态": {"空闲工人": 工人空闲, "工人总数": 5}}))
    with patch("模块.托管巡检日志.读取账本", return_value=账本):
        return 任务._资源不足项现在能动(None)


def test_工人全忙时建筑资源不足不唤醒():
    账本 = {"资源不足记录": {"建筑:大守护者": {"类别": "建筑", "目标": "大守护者"}}}
    assert _不闲(0, 账本) is False
    assert _不闲(1, 账本) is True


def test_实验室空着时研究资源不足照样唤醒():
    import time

    账本 = {"资源不足记录": {"研究:飞龙": {"类别": "研究", "目标": "飞龙"}},
          "实验室追踪": {"状态": "研究中", "预计完成时间戳": time.time() + 3600}}
    assert _不闲(0, 账本) is False
    账本["实验室追踪"]["预计完成时间戳"] = 0
    assert _不闲(0, 账本) is True


def test_清障连续没东西间隔翻倍最多六小时():
    from 任务流程.日常 import 清理障碍物 as 清

    今日 = {}
    间隔 = [清.无目标冷却秒(今日) // 60 for _ in range(7)]
    assert 间隔 == [20, 40, 80, 160, 320, 360, 360]
    assert 今日["连续无目标"] == 7


import threading

import pytest


@pytest.mark.parametrize("页面,世界,置信,开,应过,应拉远", [
    ("夜世界主页", "夜世界", 0.74, True, True, False),
    ("夜世界主页", "夜世界", 0.74, False, True, True),
    ("主世界主页", "主世界", 0.95, True, False, False),   # 期望夜世界却回到主世界：回退完整检测
    ("断线弹窗", "未知", 0.99, True, False, False),
    ("夜世界主页", "夜世界", 0.60, True, False, False),
])
def test_夜世界连打轻量复核(页面, 世界, 置信, 开, 应过, 应拉远):
    from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务

    任务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
    任务.上下文 = NS(
        op=NS(获取屏幕图像cv=Mock(return_value=object())),
        设置=NS(快速衔接=开), 置脚本状态=Mock(), 停止事件=threading.Event(),
    )
    任务.第一次检测游戏登录 = False
    任务.执行 = Mock(return_value="完整检测")
    任务._执行主页视距步骤 = Mock(return_value=True)
    with patch("任务流程.检测游戏登录状态.页面识别器") as 识别:
        识别.return_value.识别.return_value = NS(页面=页面, 世界=世界, 可信度=置信)
        结果 = 任务.战后轻量复核(世界="夜世界")
    assert 任务.执行.called is (not 应过)
    if 应过:
        assert 结果 is True
        assert 任务._执行主页视距步骤.called is 应拉远
        assert getattr(任务.上下文, "_夜世界战后跳过拉远", False) is (not 应拉远)
