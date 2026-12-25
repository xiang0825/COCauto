"""rc395：2 本的号点完升级，菜单只有两三行认不出来、屋顶被当成引导箭头，停了两次待命；翻菜单找墙空滑 18 次。"""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 任务流程.剧情引导识别 import 识别引导箭头
from 任务流程.建造菜单公共 import 菜单文字
from 任务流程.建筑升级.寻找建筑 import 寻找建筑, 建筑查找模式
from 模块 import 托管决策脑
from 模块.检测.页面识别器 import 页面识别器

夹具 = Path(__file__).parent / "fixtures"


def _读(名):
    return cv2.imdecode(np.fromfile(str(夹具 / 名), np.uint8), cv2.IMREAD_COLOR)


def test_只有两三行的建造菜单也认得():
    框 = 页面识别器.定位建造菜单关闭按钮(_读("rc395/th2_short_build_menu.jpg"))
    assert 框 is not None and 框[0] >= 770 and 框[3] <= 36


def test_没有菜单的画面不会被当成菜单():
    assert 页面识别器.定位建造菜单关闭按钮(_读("rc395/th1_real_guide_arrow.jpg")) is None


@pytest.mark.parametrize("允许", (True, False))
def test_大本营屋顶不是箭头(允许):
    assert 识别引导箭头(_读("rc395/th2_short_build_menu.jpg"), 允许HUD可见=允许) is None


def test_旁边有屋顶时真箭头照样认得():
    x, y, 宽, 高 = 识别引导箭头(_读("rc395/th1_real_guide_arrow.jpg"))["区域"]
    assert abs(x - 316) <= 3 and abs(y - 89) <= 3 and 70 <= 宽 <= 84 and 84 <= 高 <= 98


def _屏(*字们):
    return [([[0, 0]] * 4, 字, 0.9) for 字 in 字们]


def test_倒计时在跳也看得出翻到底():
    前, 后 = _屏("大本营", "29分56秒", "建筑工人小屋", "500"), _屏("大本营", "29分 54秒", "建筑工人小屋", "500")
    assert 菜单文字(前) == 菜单文字(后) == ("大本营", "建筑工人小屋", "500")
    assert 菜单文字(_屏("飞龙", "2天3小时")) == ("飞龙",)
    assert 菜单文字(_屏("城墙x20", "1000")) != 菜单文字(_屏("城墙x19", "1000"))
    assert 菜单文字(None) == () == 菜单文字([(1,), None])


def test_照建议升级找建筑时也记下正在升的倒计时(monkeypatch):
    """小号没有固定名单、只走这条路，以前账本里没有大本营几点升完，离开后就不知道该几点回来。"""
    记 = []
    monkeypatch.setattr(托管决策脑, "批量同步建造菜单升级中项目", lambda 世界, 类, 项们, **_: 记.append((世界, 类, list(项们))) or [])

    def 行(x, y, 字):
        return ([[x, y], [x + 80, y], [x + 80, y + 18], [x, y + 18]], 字, 0.95)

    任务 = 寻找建筑.__new__(寻找建筑)
    任务.查找模式, 任务.建筑列表, 任务.安全跳过, 任务.排除建筑名称 = 建筑查找模式.建议升级中的第一个可用建筑, [], False, set()
    任务.上下文 = SimpleNamespace(页面恢复失败=False, 置脚本状态=Mock(), 脚本延时=Mock())
    任务.关闭建筑页面 = 任务.打开建筑页面 = Mock(return_value=True)
    任务.执行OCR识别 = Mock(return_value=[
        行(595, 52, "大本营"), 行(700, 52, "29分56秒"), 行(660, 78, "建议升级"), 行(620, 104, "建筑工人小屋"), 行(745, 118, "500")])
    任务.尝试选中指定建筑 = Mock(return_value=False)
    assert not 任务.执行() and 任务.安全跳过
    assert [(世界, 类, [(名, 秒) for 名, 秒 in 项们]) for 世界, 类, 项们 in 记] == [("主世界", "建筑", [("大本营", 1740)])]
