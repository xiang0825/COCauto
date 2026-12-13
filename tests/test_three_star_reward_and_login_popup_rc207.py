"""rc207：打出三星后的奖励页、重登后弹出的胜利之星奖励，都不该让程序停机。

截图来自 2026-12-13 实机（玩家名已涂黑）：
- 08:57 三星后的「选择一项奖励」：横幅和标题都比战斗中弹出的低，原来认不出，
  同样的画面在 09:16 让程序停了 10 分钟。
- 09:26 重新登入 10 秒后弹出的「已收到胜利之星奖励！」，程序又停了 20 分钟。
"""
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np
import pytest

from 任务流程.基础任务框架 import 任务上下文
from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务
from 模块 import 战斗奖励选择 as 奖励
from 模块.检测.页面识别器 import 页面识别器, 页面识别结果
from 模块.检测.模板匹配器 import 模板匹配引擎

样本 = Path(__file__).parent / "fixtures" / "rc207"


def _图(名):
    图 = cv2.imdecode(np.fromfile(str(样本 / f"{名}.jpg"), np.uint8), cv2.IMREAD_COLOR)
    assert 图.shape == (600, 800, 3)
    return 图


def _框(x1, y1, x2, y2, 字):
    return [[[x1, y1], [x2, y1], [x2, y2], [x1, y2]], 字, 0.99]


# 上面那张三星截图的真实 OCR 结果（整屏坐标）。
三星OCR = [
    _框(362, 158, 438, 180, "选择一项奖励！"),
    _框(213, 340, 254, 360, "X274"), _框(380, 340, 421, 360, "X220"), _框(552, 340, 581, 360, "X61"),
    _框(220, 392, 246, 411, "石材"), _框(388, 392, 414, 411, "黏士"), _框(554, 392, 580, 411, "符石"),
    _框(217, 416, 250, 429, "活动货币"), _框(384, 416, 418, 429, "活动货市"), _框(551, 416, 584, 429, "活动货币"),
    _框(195, 480, 273, 494, "您有：1000/1000"), _框(363, 480, 440, 494, "您有1000/1000"),
    _框(533, 480, 603, 494, "您有：250/250"),
]


def test_三星后的奖励页认得出横幅():
    识别器 = 页面识别器(模板匹配引擎())
    图 = _图("三星后选奖励")
    assert 识别器._奖励选择横幅分数(图) >= 识别器.奖励选择页阈值
    with patch("模块.检测.页面识别器._奖励候选单调时间", side_effect=[10.0, 13.4]):
        assert 识别器.识别(图, 战斗中=True).页面 == "战斗过渡"
        # 截图慢，两张新帧隔了 3.4 秒：奖励页一直都在，要算确认，不能算超时。
        assert 识别器.识别(图.copy(), 战斗中=True).页面 == "战斗奖励选择"


def test_三星后的标题和三张卡都读得到():
    assert 奖励.标题确认(三星OCR)
    卡 = 奖励.解析奖励卡片(三星OCR)
    assert [(项.名称, 项.数量, 项.材料已满) for 项 in 卡] == [
        ("石材", 274, True), ("黏士", 220, True), ("符石", 61, True)]
    x, y = 奖励.选择奖励卡片(卡).点击坐标
    assert 168 <= x <= 300 and 200 <= y <= 465


def _上下文():
    上下文 = 任务上下文.__new__(任务上下文)
    上下文._战斗中 = True
    上下文.停止事件 = threading.Event()
    上下文.页面恢复失败 = False
    上下文.置脚本状态 = Mock()
    return 上下文


@pytest.mark.parametrize("选到", [True, False])
def test_超时停机前再用文字确认一次(选到):
    上下文 = _上下文()
    上下文.尝试选择战斗奖励 = Mock(return_value=选到)
    候选 = 页面识别结果("战斗过渡", None, 0.96, ("奖励选择候选需间隔至少0.5秒的新帧复核",))
    with patch("任务流程.基础任务框架.time.monotonic", side_effect=[100.0, 104.0, 104.1]):
        assert 上下文._奖励候选挂起护栏(候选)
        assert 上下文._奖励候选挂起护栏(页面识别结果("未知", None, 0.0, ()))
    上下文.尝试选择战斗奖励.assert_called_once()
    assert 上下文.停止事件.is_set() is (not 选到)
    assert 上下文.页面恢复失败 is (not 选到)


def test_识别出超时页时选到奖励就重新看画面():
    上下文 = _上下文()
    上下文._获取点击识别截图 = Mock(return_value=np.zeros((600, 800, 3), np.uint8))
    上下文._识别战后奖励按钮 = Mock(return_value=None)
    识别器 = SimpleNamespace(识别=Mock(side_effect=[
        页面识别结果("战斗奖励候选超时", None, 0.96, ()),
        页面识别结果("战斗中", None, 0.96, ("红色放弃按钮0.93",)),
    ]))
    上下文._获取点击页面识别器 = Mock(return_value=识别器)
    上下文.尝试选择战斗奖励 = Mock(return_value=True)
    assert 上下文.识别点击画面().页面 == "战斗中"
    assert 上下文._最近点击页面结果.页面 == "战斗中"
    assert not 上下文.停止事件.is_set()


登录OCR = [
    _框(306, 112, 494, 142, "已收到胜利之星奖励！"), _框(690, 24, 760, 42, "31000000"),
    _框(311, 285, 484, 301, "胜利之星奖励会运送到您的宝库中。"), _框(742, 315, 776, 332, "免费！"),
    _框(404, 464, 426, 484, "领取"),
]


def test_重登后的胜利之星奖励两帧确认后领取并开箱():
    图 = _图("重登后胜利之星奖励")
    识别 = 页面识别器(模板匹配引擎())
    结果 = 识别.识别(图)
    assert 结果.页面 == "未知" and any("被遮罩压暗" in 项 for 项 in 结果.依据)
    任务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
    上下文 = SimpleNamespace(
        获取OCR引擎=Mock(return_value=Mock(return_value=(登录OCR, None))),
        op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=图.copy())),
        脚本延时=Mock(), 置脚本状态=Mock(), 点击已确认安全按钮=Mock(return_value=True),
    )
    任务.上下文 = 上下文
    with patch("任务流程.主世界打鱼.奖励宝箱.开启奖励宝箱") as 开箱:
        assert 任务._处理登录胜利之星奖励(上下文, 识别, 图) == "已处理"
    开箱.assert_called_once_with(上下文)
    (x, y), _ = 上下文.点击已确认安全按钮.call_args
    assert 340 <= x <= 460 and 445 <= y <= 500


def _稳定检查任务(*页面们):
    图 = np.zeros((600, 800, 3), np.uint8)
    上下文 = SimpleNamespace(
        op=SimpleNamespace(设备=SimpleNamespace(获取当前前台包名=Mock(return_value="包")),
                           获取屏幕图像cv=Mock(return_value=图)),
        设置=SimpleNamespace(部落冲突包名="包"), 停止事件=threading.Event(),
        页面恢复失败=False, 置脚本状态=Mock(), 脚本延时=Mock(),
    )
    任务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
    任务.上下文 = 上下文
    return 任务, 上下文, SimpleNamespace(识别=Mock(side_effect=list(页面们)))


盖住 = 页面识别结果("未知", None, 0.0, ("主世界资源栏可见但主页按钮被遮罩压暗（有弹窗覆盖）",))


def test_稳定检查时弹窗盖住主页会回到登录检测():
    任务, 上下文, 识别 = _稳定检查任务(*[盖住] * 4)
    for 次 in range(3):
        任务._稳定检查重来 = False
        assert not 任务._确认首次启动稳定(识别)
        assert 任务._稳定检查重来 and not 上下文.停止事件.is_set()
    任务._稳定检查重来 = False
    assert not 任务._确认首次启动稳定(识别)      # 第四次还盖着：照旧安全停下
    assert not 任务._稳定检查重来 and 上下文.停止事件.is_set() and 上下文.页面恢复失败


def test_稳定检查时真正的未知页面照旧停下():
    任务, 上下文, 识别 = _稳定检查任务(页面识别结果("未知", None, 0.0, ()))
    任务._稳定检查重来 = False
    assert not 任务._确认首次启动稳定(识别)
    assert not 任务._稳定检查重来 and 上下文.停止事件.is_set()
