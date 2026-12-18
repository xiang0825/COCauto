"""rc276：帮手小屋不在画面里时，经建造菜单「进行中」建筑 →「建筑工人学徒」按钮进帮手窗。"""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import pytest

from 任务流程.日常 import 帮手窗
from 任务流程.日常.战斗糕点 import _读文字
from 模块.检测.OCR识别器 import 安全OCR引擎

夹具 = Path(__file__).parent / "fixtures" / "rc274"


def _框(x, y, 文):
    return ([[x - 30, y - 8], [x + 30, y - 8], [x + 30, y + 8], [x - 30, y + 8]], 文, 0.95)


# 12/18 实机抽屉（800×600）：进行中 5 行，英雄 3 个、建筑 2 个
抽屉 = [
    _框(693, 22, "建筑和英雄"),
    _框(611, 93, "飞盾战神"), _框(760, 93, "3小时9分钟"),
    _框(611, 126, "写箭女皇"), _框(760, 126, "9小时56分钟"),
    _框(611, 158, "大守护者"), _框(760, 158, "11小时59分钟"),
    _框(610, 192, "战宠小面"), _框(760, 192, "16小时50分钟"),
    _框(695, 216, "建议升级"),
    _框(637, 242, "亡灵王子"), _框(641, 338, "圣水收集器"),
]


def test_进行中建筑行跳过英雄_认读花的战宠小屋():
    assert 帮手窗.进行中建筑行(抽屉) == ("战宠小屋", (610, 192))


def test_没有建议升级分界或全是英雄就不点():
    assert 帮手窗.进行中建筑行([项 for 项 in 抽屉 if 项[1] != "建议升级"]) is None
    只有英雄 = [项 for 项 in 抽屉 if 项[1] not in ("战宠小面",)]
    assert 帮手窗.进行中建筑行(只有英雄) is None


@pytest.fixture(scope="module")
def 选中栏字():
    图 = cv2.resize(cv2.imread(str(夹具 / "选中栏_战宠小屋升级中_有建筑工人学徒.png")), (800, 600))
    上下文 = SimpleNamespace(获取OCR引擎=lambda: 安全OCR引擎())
    return 图, _读文字(上下文, 图, 帮手窗.选中栏第二排区域)


def test_学徒按钮只认建筑工人学开头(选中栏字):
    _, 字 = 选中栏字
    点 = 帮手窗.找学徒按钮(字)
    assert 点 is not None and abs(点[0] - 370) <= 12 and abs(点[1] - 551) <= 12
    # 「加速建筑工人」「取消」「立即完成」都不是
    assert 帮手窗.找学徒按钮([("加速建筑工人", (215, 554)), ("取消", (255, 447))]) is None
    assert 帮手窗.找学徒按钮([("建筑工人学徒", (370, 447))]) is None      # 不在第二排


def test_经建造菜单打开_点建筑行再点学徒按钮(选中栏字):
    选中图, _ = 选中栏字
    窗图 = cv2.resize(cv2.imread(str(夹具 / "帮手窗_建筑工人学徒未解锁.png")), (800, 600))
    状态 = {"图": None}
    点击 = []
    助手 = SimpleNamespace(
        _公共_打开建造菜单并切换标签=Mock(return_value=(True, 抽屉)),
        _公共_点击建造菜单安全点=Mock(side_effect=lambda _c, x, y, 延时=0: (点击.append(("行", x, y)), 状态.update(图=选中图))[-1] is None),
        _公共_关闭建造菜单=Mock(),
    )
    上下文 = SimpleNamespace(
        获取OCR引擎=lambda: 安全OCR引擎(), 脚本延时=lambda _ms: None, 置脚本状态=Mock(),
        点击已确认安全按钮=lambda x, y, *_a, **_k: (点击.append(("按钮", x, y)), 状态.update(图=窗图)),
    )
    截图 = lambda _c: 状态["图"]
    assert 帮手窗.经建造菜单打开(上下文, 截图, _读文字, 助手=助手) is True
    assert 点击[0] == ("行", 610, 192)
    assert 点击[1][0] == "按钮" and abs(点击[1][1] - 370) <= 12
    助手._公共_关闭建造菜单.assert_not_called()
