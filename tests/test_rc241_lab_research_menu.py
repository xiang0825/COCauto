"""rc241：主世界研究走新版建造菜单「军队升级」页。

2026-12-17 实机（16 本号）：旧流程点的是列表第一项（弓箭手），研究确认窗又被当成英雄详情，
研究从 12/15 起一次没提交成功，实验室空了 9 个多小时。
"""
from __future__ import annotations

import threading
from types import SimpleNamespace
from unittest.mock import Mock

from 任务流程.兵种或法术升级.建造菜单研究 import 主世界建造菜单研究任务
from 任务流程.日常.保持不闲 import 保持不闲任务
from 数据库.任务数据库 import 任务数据库
from 模块 import 账号模式


def _框(cx, cy, 字):
    return [[[cx - 30, cy - 8], [cx + 30, cy - 8], [cx + 30, cy + 8], [cx - 30, cy + 8]], 字, 0.95]


# 12/17 13:15 实拍「军队升级」页（800×600 坐标）：亡灵在研究中，下面是建议升级和其他升级。
菜单OCR = [
    _框(690, 18, "军队升级"),
    _框(650, 60, "亡灵"), _框(760, 66, "1天"),
    _框(690, 92, "建议升级"),
    _框(650, 118, "弓箭手"), _框(760, 124, "4000000"),
    _框(690, 150, "其他升级"),
    _框(660, 178, "伤害药水法术"), _框(660, 228, "野猪骑士"), _框(650, 276, "急速法术"),
    _框(650, 324, "地震法术"), _框(650, 372, "瓦基丽武神"), _框(650, 420, "隐形法术"),
    _框(650, 468, "镜像法术"),
]


def _任务(实验室状态=(1, 1), 提交=(True, "费用=3500000 绿占比=0.60")):
    上下文 = SimpleNamespace(置脚本状态=Mock(), 脚本延时=Mock(), 识别点击画面=Mock(), 停止事件=threading.Event())
    任务 = 主世界建造菜单研究任务.__new__(主世界建造菜单研究任务)
    任务.上下文 = 上下文
    任务._公共_打开建造菜单并切换标签 = Mock(return_value=(True, 菜单OCR))
    任务._查询实验室状态 = Mock(return_value=实验室状态)
    任务._公共_关闭建造菜单 = Mock()
    任务._公共_点击建造菜单安全点 = Mock(return_value=True)
    任务._公共_快速滑动建造菜单 = Mock()
    任务._公共_识别建造菜单 = Mock(return_value=菜单OCR)
    任务._公共_包含危险词 = Mock(return_value=False)
    任务._尝试提交目标升级 = Mock(return_value=提交)
    任务._收尾关闭残留面板 = Mock()
    return 任务


def test_按研究计划点目标_不点列表第一项():
    任务 = _任务()
    状态, 目标, _ = 任务.研究(["飞龙", "冰冻法术", "隐形法术", "镜像法术"])
    assert (状态, 目标) == ("已提交", "隐形法术")
    x, y = 任务._公共_点击建造菜单安全点.call_args.args[1:3]
    assert (x, y) == (650, 420)                     # 隐形法术那一行，不是弓箭手（118）
    打开参数 = 任务._公共_打开建造菜单并切换标签.call_args
    assert 打开参数.args[1] == "军队升级" and 打开参数.kwargs["夜世界"] is False


def test_正在研究的那项不会被当成目标():
    任务 = _任务()
    状态, 目标, _ = 任务.研究(["亡灵"], 允许兜底=False)
    assert 状态 == "无目标"
    任务._公共_点击建造菜单安全点.assert_not_called()


def test_实验室忙就关菜单_不点任何条目():
    任务 = _任务(实验室状态=(0, 1))
    状态, _, 说明 = 任务.研究(["隐形法术"])
    assert 状态 == "忙碌" and "0/1" in 说明
    任务._公共_点击建造菜单安全点.assert_not_called()
    任务._公共_关闭建造菜单.assert_called_once()


def test_菜单没打开就退回旧流程():
    任务 = _任务()
    任务._公共_打开建造菜单并切换标签 = Mock(return_value=(False, []))
    assert 任务.研究(["隐形法术"])[0] == "回退"


def test_确认窗不能安全提交就记资源不足():
    任务 = _任务(提交=(False, "隐形法术 资源不足或无绿色确认按钮"))
    assert 任务.研究(["隐形法术"])[:2] == ("资源不足", "隐形法术")


def _不闲上下文(tmp_path, 模式=账号模式.新手号):
    库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    设置 = 库.获取设置()
    设置.账号模式 = 模式
    设置.不闲研究优先级 = ["飞龙", "隐形法术"]
    return SimpleNamespace(
        数据库=库, 设置=设置, 账号模式=模式, 停止事件=threading.Event(), 页面恢复失败=False,
        置脚本状态=Mock(), 请求任务计划等待=Mock(), _托管巡检根目录=tmp_path,
    )


def test_保持不闲先走新版研究_提交后不再走旧流程(tmp_path):
    上下文 = _不闲上下文(tmp_path)
    任务 = 保持不闲任务(上下文)
    假研究 = Mock()
    假研究.return_value.研究.return_value = ("已提交", "隐形法术", "费用=3500000")
    任务.建造菜单研究类 = 假研究
    任务._类 = Mock(side_effect=AssertionError("不该走旧流程"))
    assert 任务.执行研究段() is True
    assert 任务.本轮已提交研究 == "隐形法术"
    assert 假研究.return_value.研究.call_args.args[0] == ["飞龙", "隐形法术"]


def test_保持不闲新版回退时照旧走旧流程(tmp_path):
    上下文 = _不闲上下文(tmp_path)
    任务 = 保持不闲任务(上下文)
    假研究 = Mock()
    假研究.return_value.研究.return_value = ("回退", "", "建造菜单没打开")
    任务.建造菜单研究类 = 假研究
    面板 = Mock()
    面板.return_value.执行.return_value = False
    任务._类 = Mock(return_value=(面板, Mock(), Mock()))
    assert 任务.执行研究段() is True
    面板.return_value.执行.assert_called()


def test_真实截图_页名读花也认得出_计数和目标都对():
    """12/17 15:00 实拍：页名被读成「军队开级」，和小标题「建议升级」打平认不出当前页。"""
    from pathlib import Path

    import cv2
    import numpy as np

    from 任务流程.世界跳转.新版界面坐标 import 建造菜单军队升级计数区域, 锚定
    from 任务流程.建筑升级.更新工人状态 import 更新工人状态任务
    from 任务流程.夜世界.夜世界发育 import 解析建造菜单优先目标
    from 任务流程.建造菜单公共 import 建造菜单公共Mixin
    from 模块.检测.OCR识别器 import 安全OCR引擎

    路径 = Path(__file__).parent / "fixtures" / "rc241" / "军队升级页_实验室空闲.png"
    图 = cv2.imdecode(np.fromfile(str(路径), np.uint8), cv2.IMREAD_COLOR)
    引擎 = 安全OCR引擎()
    全 = 引擎(图)[0]
    assert 建造菜单公共Mixin._识别建造菜单当前标签(全) == "军队升级"
    x1, y1, x2, y2 = 锚定(建造菜单军队升级计数区域)
    计数 = [[[[p[0] + x1, p[1] + y1] for p in 项[0]], 项[1], 项[2]] for 项 in 引擎(图[y1:y2, x1:x2])[0]]
    assert 更新工人状态任务.解析工人计数(计数, x1, None, 取最左=True) == (1, 1)
    目标, (x, y) = 解析建造菜单优先目标(全, ["飞龙", "冰冻法术", "隐形法术", "镜像法术"], 允许兜底=True)
    assert 目标 == "隐形法术" and 600 <= x <= 700 and 415 <= y <= 445


def test_每日奖励面板领完后能认出并点红叉关掉():
    """12/17 17:29 实拍：7 天奖励领完后面板没关，被当成活动面板，200 秒后登录超时停机。"""
    from pathlib import Path

    import cv2
    import numpy as np

    from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务
    from 模块.检测.OCR识别器 import 安全OCR引擎

    路径 = Path(__file__).parent / "fixtures" / "rc241" / "每日奖励已领完.png"
    图 = cv2.imdecode(np.fromfile(str(路径), np.uint8), cv2.IMREAD_COLOR)
    引擎 = 安全OCR引擎()
    assert 检测游戏登录状态任务.识别每日登录奖励弹窗(引擎(图)[0]) == (True, None)

    任务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
    上下文 = SimpleNamespace(获取OCR引擎=lambda: 引擎, 置脚本状态=Mock(), 点击已确认安全按钮=Mock(return_value=True))
    assert 任务._处理每日登录奖励弹窗(上下文, 图) == "已处理"
    x, y = 上下文.点击已确认安全按钮.call_args.args[:2]
    assert 650 <= x <= 700 and 65 <= y <= 110      # 右上角红叉，不点任何「已领取」或面板内按钮


def test_免费日常每读一页都续心跳():
    """12/17 17:48：铸造活动 74 秒没续心跳，被当成卡死停机。"""
    from unittest.mock import patch

    from 任务流程.日常 import 每日领取, 面板工具

    上下文 = SimpleNamespace(保活心跳=Mock())
    with patch.object(面板工具, "截图", return_value=None), patch.object(面板工具, "读文字", return_value=[]):
        每日领取._读(上下文)
        每日领取._读(上下文)
    assert 上下文.保活心跳.call_count == 2
