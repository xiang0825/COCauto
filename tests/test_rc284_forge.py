"""rc284：铸币坊每天免费领都城金币（12/18 实机截图，玩家名已打码）。"""
import time
from pathlib import Path
from types import SimpleNamespace as NS

import cv2
import pytest

from 任务流程.日常 import 日常公共, 铸币坊
from 任务流程.日常.每日领取 import 找入口
from 模块.检测.OCR识别器 import 安全OCR引擎

夹具 = Path(__file__).parent / "fixtures"
展开, 收起 = "rc284/主页_图标条展开.png", "rc284/主页_图标条收起.png"
可收, 已收 = "rc284/铸币坊_可收集.png", "rc284/铸币坊_已收集.png"


def _图(名):
    return cv2.resize(cv2.imread(str(夹具 / 名)), (800, 600), interpolation=cv2.INTER_AREA)


def _场景(起始, 转移):
    引擎, 状态, 点击, 库 = 安全OCR引擎(), {"页": 起始}, [], {}

    def 点(x, y, **_k):
        点击.append((x, y))
        for (页, 区), 去 in 转移.items():
            if 页 == 状态["页"] and 区[0] <= x <= 区[2] and 区[1] <= y <= 区[3]:
                状态["页"] = 去
                return True
        raise AssertionError(f"不该点：{状态['页']} {x},{y}")

    日志 = []
    上下文 = NS(点击已确认安全按钮=点, 脚本延时=lambda _ms: None, 置脚本状态=日志.append, 获取OCR引擎=lambda: 引擎,
             op=NS(获取屏幕图像cv=lambda *_a, **_k: _图(状态["页"])),
             数据库=NS(获取最新完整状态=lambda: NS(状态数据=dict(库)), 更新状态=lambda 键, 值: 库.update({键: 值})))
    return 上下文, 点击, 日志


收起区, 小屋区, 收集区 = (325, 545, 355, 570), (290, 565, 322, 600), (85, 325, 205, 385)


def test_认入口_图标条():
    assert 找入口(_图(展开), "铸币坊") is None and 铸币坊.图标条展开(_图(展开))
    点 = 找入口(_图(收起), "铸币坊")
    assert 点 is not None and abs(点[0] - 306) <= 4 and not 铸币坊.图标条展开(_图(收起))


@pytest.mark.parametrize("名", ["account/home.jpg", "home_max_zoom_rc182.png", "rc277/主页_金矿有气泡.png",
                               "rc274/帮手窗_实验助手空闲.png", "night_home_clear_rc170.png"])
def test_别的画面不误认(名):
    assert 找入口(_图(名), "铸币坊") is None


def test_整条流程_收起图标条_开窗_只点收集():
    上下文, 点击, 日志 = _场景(展开, {(展开, 收起区): 收起, (收起, 小屋区): 可收, (可收, 收集区): 已收})
    assert 铸币坊.领免费都城金币(上下文) and len(点击) == 3
    assert "已领今天免费" in 日志[-1]
    下次 = 日常公共.读取任务记录(上下文.数据库, 铸币坊.任务键)["下次检查时间"] - time.time()
    assert 22 * 3600 < 下次 < 23.2 * 3600


def test_已领过就按倒计时回来_不点别的():
    上下文, 点击, 日志 = _场景(收起, {(收起, 小屋区): 已收})
    assert 铸币坊.领免费都城金币(上下文) and len(点击) == 1 and "已经领过" in 日志[-1]


def test_看不到小岛_如实记没做成_不乱点():
    # rc357：现在会拖地图去找，还找不到就是没做成；以前当成功，好几天没领到也没人发现。
    上下文, 点击, _ = _场景("rc277/主页_金矿有气泡.png", {("rc277/主页_金矿有气泡.png", 收起区): "rc277/主页_金矿有气泡.png"})
    assert not 铸币坊.领免费都城金币(上下文) and len(点击) <= 1
