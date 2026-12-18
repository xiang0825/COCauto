"""rc278：敌方资源位数校验只拦「OCR 位数偏少」（吞掉相邻相同数字），估位数少算时不再误跳对手。"""
from pathlib import Path

import cv2

from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务 as 任务

夹具 = Path(__file__).parent / "fixtures" / "rc277" / "敌方资源_黑油11203.png"


def test_黑油11203不再判不一致():
    图 = cv2.imread(str(夹具))
    校验 = 任务.校验敌方资源位数(图, (735004, 862020, 11203))
    assert 校验[2] is not False


def test_OCR位数偏少照样拦():
    图 = cv2.imread(str(夹具))
    校验 = 任务.校验敌方资源位数(图, (735004, 862020, 123))      # 3 位 < 估计 4 位
    assert 校验[2] is False


def test_多出的位数解释不了就照样拦():
    图 = cv2.imread(str(夹具))
    assert 任务.校验敌方资源位数(图, (735004, 862020, 12345))[2] is False   # 5 位、没有相邻相同数字
