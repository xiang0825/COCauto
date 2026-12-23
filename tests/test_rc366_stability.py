"""rc366 稳定性：半张截图、刚进村的视距、到期的升级、盖着主页的窗口。"""
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import cv2
import numpy as np
import pytest

from 任务流程.世界跳转.进入世界基类 import 进入世界任务基类
from 模块 import 托管决策脑 as 脑
from 模块.ADB设备操作类 import ADB设备操作类
from 模块.截图后端 import BACKEND_ADB_PNG, BACKEND_ADB_RAW, BACKEND_ADB_RAW_GZIP
from tests.test_fast_screencap import ADB, 按命令路由Runner, 构造测试画面BGR, 模拟Clock, 编码PNG, 编码原始像素
from tests.test_rc276_zoom_disconnect import _任务

空图 = np.zeros((600, 800, 3), np.uint8)


# ---- 截图传到一半断了 ----
@pytest.fixture
def 截图台():
    钟, 画面 = 模拟Clock(), 构造测试画面BGR(128, 72)
    跑 = 按命令路由Runner(时钟=钟, MuMu模式=False)
    跑.后端延迟ms = {BACKEND_ADB_RAW: 10.0, BACKEND_ADB_RAW_GZIP: 35.0, BACKEND_ADB_PNG: 70.0}
    整, 半 = 编码原始像素(画面), 编码原始像素(画面)[:20_000]
    跑.后端默认输出 = {BACKEND_ADB_RAW: 整, BACKEND_ADB_RAW_GZIP: b"", BACKEND_ADB_PNG: 编码PNG(画面)}
    机 = ADB设备操作类(ADB, "emulator-5554", runner=跑, 启用截图测速=True)
    内存 = {"内存负载": 45, "可用物理内存": 8 << 30, "可用提交额度": 8 << 30}
    with patch.object(ADB设备操作类, "_获取主机内存状态", return_value=内存), \
         patch("模块.ADB设备操作类.time.perf_counter", side_effect=钟.perf_counter), \
         patch("模块.ADB设备操作类.time.monotonic", side_effect=钟.monotonic):
        机.获取屏幕图像cv(0, 0, 2000, 2000)
        assert 机._已选截图后端 == BACKEND_ADB_RAW

        def 截():
            钟.推进秒(60)      # 过了冷却再截
            assert np.array_equal(机.获取屏幕图像cv(0, 0, 2000, 2000), 画面), "坏的那半张不能交出去"
        yield 机, 跑, 整, 半, 截


def test_半张图只换一次通道_最快的通道过后照用(截图台):
    机, 跑, 整, 半, 截 = 截图台
    跑.设后端响应(BACKEND_ADB_RAW, 半)
    截()
    assert BACKEND_ADB_RAW not in 机._永久禁用截图后端 and not 机._截图使用PNG
    截()
    assert 机._已选截图后端 == BACKEND_ADB_RAW


def test_隔几次才半张一次_永远不停用(截图台):
    机, 跑, 整, 半, 截 = 截图台
    for _ in range(5):
        跑.设后端响应(BACKEND_ADB_RAW, 半, 整)
        截(), 截()
    assert BACKEND_ADB_RAW not in 机._永久禁用截图后端


def test_连着三次都是半张_才停用(截图台):
    机, 跑, 整, 半, 截 = 截图台
    跑.后端默认输出[BACKEND_ADB_RAW] = 半
    for _ in range(3):
        截()
    assert BACKEND_ADB_RAW in 机._永久禁用截图后端 and 机._截图使用PNG


# ---- 刚进村先拉一次视距 ----
@pytest.mark.parametrize("模板说够远", [True, False])
@pytest.mark.parametrize("拉的结果", [True, False, RuntimeError("捏合出错")])
def test_刚进村看着够远也先拉一次_拉没拉动都照常继续(模板说够远, 拉的结果):
    任务, 引擎, 说 = _任务([])
    任务._两帧确认已在最远视距 = Mock(return_value=(True, "外围地形占比 上=0.26 左=0.13 左下=0.14 右=0.27"))
    引擎.执行匹配 = Mock(return_value=(模板说够远, (0, 0), None))
    任务._记录视距确认 = Mock()
    拉 = 任务.上下文.游戏内拉远视距 = Mock(side_effect=[拉的结果])
    任务._刚进村 = True
    assert 任务._执行主页视距步骤(空图, 引擎) is True
    拉.assert_called_once_with(次数=5)
    任务.上下文.尝试触控重置后复核主页拉远.assert_not_called()
    assert not any("无需拉远" in 文 for 文 in 说)


def test_不是刚进村就不多拉():
    任务, 引擎, 说 = _任务([])
    任务._两帧确认已在最远视距 = Mock(return_value=(True, "外围地形占比 上=0.26 左=0.13 左下=0.14 右=0.27"))
    assert 任务._执行主页视距步骤(空图, 引擎) is True
    任务.上下文.游戏内拉远视距.assert_not_called()
    assert any("无需拉远" in 文 for 文 in 说)


# ---- 到期的升级别一直喊 ----
def _账(世界="主世界", 类别="建筑"):
    return {"进行中项目": {"x": {"世界": 世界, "类别": 类别, "名称": "箭塔", "预计完成时间戳": 1000.0}}}


def _喊(账, **状态):
    return bool(脑.扫描到期项目(账, 现在=1000.0 + 900, **状态)["已到期"])


@pytest.mark.parametrize("工人, 要喊", [
    ({"空闲工人": 0, "更新时间": 1000 + 600}, False),      # 到期后看过，全忙：早就换成别的了
    ({"空闲工人": 1, "更新时间": 1000 + 600}, True),
    ({"空闲工人": 0, "更新时间": 1000 - 600}, True),       # 还是到期前看的，要去看一眼
    ({"空闲工人": 0, "更新时间": 1000 + 30}, True),        # 刚到点，游戏可能还没结算
    ({}, True), (None, True), ({"空闲工人": "x", "更新时间": None}, True),
])
def test_到期后看过工人全忙_不再每轮喊验收(工人, 要喊):
    assert _喊(_账(), 工人状态=工人) is 要喊


def test_研究和另一个世界不看这边的工人():
    忙 = {"空闲工人": 0, "更新时间": 1600}
    assert _喊(_账(类别="实验室"), 工人状态=忙) and _喊(_账("夜世界"), 工人状态=忙)
    assert not _喊(_账("夜世界"), 夜世界工人状态=忙)
    assert _喊(_账())      # 没给工人状态照旧


def test_没到期的不受影响():
    结果 = 脑.扫描到期项目(_账(), 现在=0.0, 工人状态={"空闲工人": 0, "更新时间": 99999})
    assert [项["名称"] for 项 in 结果["进行中"]] == ["箭塔"]


# ---- 设置窗开着，四周照样像主世界 ----
def _回主世界(页面, 关得掉=True, 状态文本="主世界"):
    关了 = []
    上 = NS(页面恢复失败=False, 置脚本状态=Mock(), 识别点击画面=lambda **k: NS(页面=页面))

    def 关(说明):
        关了.append(说明)
        上.页面恢复失败 = not 关得掉
        return 关得掉
    上.关闭误开的窗口 = 关
    务 = 进入世界任务基类.__new__(进入世界任务基类)
    务.状态文本 = 状态文本
    return 务._关掉盖着主页的窗口(上), 关了


def test_盖着窗口先关掉才算到了():
    assert _回主世界("升级详情弹窗") == (True, ["回主世界"])
    assert _回主世界("升级详情弹窗", 关得掉=False)[0] is False
    assert _回主世界("主世界主页") == (True, [])
    assert _回主世界("升级详情弹窗", 状态文本="夜世界") == (True, [])


def test_真的设置窗截图_页面认得出是盖着窗():
    from 模块.检测.页面识别器 import 页面识别器
    from 模块.检测.模板匹配器 import 模板匹配引擎

    图 = cv2.imread(str(Path(__file__).parent / "fixtures/account/settings.jpg"))
    图 = cv2.resize(图, (800, 600), interpolation=cv2.INTER_AREA) if 图.shape[:2] != (600, 800) else 图
    assert 页面识别器(模板匹配引擎()).识别(图).页面 == "升级详情弹窗"
