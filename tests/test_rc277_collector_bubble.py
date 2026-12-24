"""rc277：点采集器正上方的气泡（一次收全部同类、不弹操作栏），不再点建筑中心。

夹具是 12/18 实机 16 本号主页（玩家名已打码）；YOLO 框取自同一张图的实际检测结果。
"""
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import cv2

from 任务流程.收集资源 import 找采集器气泡, 收集资源任务

夹具 = Path(__file__).parent / "fixtures" / "rc277"


def _图(名):
    return cv2.resize(cv2.imread(str(夹具 / 名)), (800, 600), interpolation=cv2.INTER_AREA)


def _中心(框):
    return (框[0] + 框[2]) // 2, (框[1] + 框[3]) // 2


def test_金矿有气泡_找到正上方的气泡():
    图 = _图("主页_金矿有气泡.png")
    for 框 in ([386, 451, 413, 474], [427, 409, 454, 432], [450, 390, 476, 412]):
        cx, cy = _中心(框)
        点 = 找采集器气泡(图, cx, cy, "金矿")
        assert 点 is not None and abs(点[0] - cx) <= 6 and 14 <= cy - 点[1] <= 32, (框, 点)


def test_收完的金矿没有气泡():
    图 = _图("主页_金矿已收_圣水有气泡.png")
    for 框 in ([448, 387, 475, 412], [386, 450, 412, 474], [427, 408, 453, 432]):
        assert 找采集器气泡(图, *_中心(框), "金矿") is None, 框


def test_圣水气泡():
    图 = _图("主页_金矿已收_圣水有气泡.png")
    assert 找采集器气泡(图, *_中心([447, 339, 474, 368]), "圣水采集器") is not None


def _任务(图, 检测结果):
    点击 = []
    上下文 = SimpleNamespace(
        游戏内拉远视距=Mock(), 脚本延时=Mock(), 置脚本状态=Mock(), 页面恢复失败=False,
        停止事件=threading.Event(),
        op=SimpleNamespace(获取屏幕图像cv=Mock(return_value=图)),
        点击=Mock(side_effect=lambda x, y, *_a, **_k: 点击.append((x, y)) or True),
        _资源收集轮次=0,
    )
    任务 = 收集资源任务.__new__(收集资源任务)
    任务.上下文 = 上下文
    任务.检测器 = SimpleNamespace(检测=Mock(return_value=检测结果))
    return 任务, 点击


def test_低分金矿也点气泡_不点建筑中心():
    # 12/18 10:48 实机：金矿置信度 0.54~0.66（以前门槛 0.7 全被滤掉）
    检测 = [
        {"类别名称": "金矿", "置信度": 0.66, "裁剪坐标": [386, 451, 413, 474]},
        {"类别名称": "金矿", "置信度": 0.55, "裁剪坐标": [427, 409, 454, 432]},
    ]
    任务, 点击 = _任务(_图("主页_金矿有气泡.png"), 检测)
    assert 任务.执行()
    assert len(点击) == 1
    x, y = 点击[0]
    assert abs(x - 399) <= 6 and 430 <= y <= 450      # 气泡，不是建筑中心 (399,462)


def test_找不到气泡时照旧点建筑中心():
    检测 = [{"类别名称": "金矿", "置信度": 0.87, "裁剪坐标": [448, 387, 475, 412]}]
    任务, 点击 = _任务(_图("主页_金矿已收_圣水有气泡.png"), 检测)
    assert 任务.执行()
    assert 点击[0] == (461, 399)
    # rc385：同一张图上的圣水气泡没人认出来（YOLO 只报了金矿），现在直接找气泡也收得到
    assert len(点击) == 2 and abs(点击[1][0] - 461) <= 3 and abs(点击[1][1] - 324) <= 3
