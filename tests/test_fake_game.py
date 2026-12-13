"""只使用仓库素材、虚拟时间和假设备，不与模拟器通信。"""
import threading
import queue
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import pytest

from 假游戏.设备 import 假设备, 虚拟时钟, 假游戏卡住
from 假游戏.场景 import 标准场景 as _场景
from 核心.ADB屏幕 import ADB屏幕
from 核心.鼠标操作 import 鼠标控制器
from 核心.键盘操作 import 键盘控制器
from 数据库.任务数据库 import 任务数据库
from 模块.ADB设备操作类 import ADB错误
from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 页面识别器
from 任务流程.检测游戏登录状态 import 检测游戏登录状态任务
from 任务流程.基础任务框架 import 任务上下文
from 任务流程.主世界打鱼.打开进攻页面 import 打开进攻页面任务

def test_白名单切页和未声明位置拒绝():
    设备 = 假设备(_场景(), "主页")
    assert 设备.获取屏幕图像cv().shape == (600, 800, 3)
    with pytest.raises(ValueError, match="未声明"):
        设备.触控(750, 20)
    assert 设备.当前画面 == "主页"
    assert 设备.触控(50, 530)
    assert 设备.当前画面 == "模式"
    assert [项["动作"] for 项 in 设备.操作记录] == ["拒绝触控", "触控"]


def test_主页插入弹窗只允许该弹窗声明的恢复按钮():
    设备 = 假设备(_场景(), "主页")
    设备.插入主页弹窗("断线")
    with pytest.raises(ValueError):
        设备.触控(62, 546)
    assert 设备.触控(256, 365) and 设备.当前画面 == "主页"
    assert 设备.插屏记录[0]["页"] == "断线"


def test_计时插屏截图故障和停滞可复现():
    钟 = 虚拟时钟()
    设备 = 假设备(_场景(), "主页", 时钟=钟)
    设备.定时切换(10, "登录领奖")
    设备.注入截图故障(失败次数=2, 黑屏次数=1, 延迟秒=2)
    for _ in range(2):
        with pytest.raises(ADB错误):
            设备.获取屏幕图像cv()
    assert not np.any(设备.获取屏幕图像cv())
    assert 钟.现在() == 6
    钟.前进(4)
    assert np.any(设备.获取屏幕图像cv()) and 设备.当前画面 == "登录领奖"
    钟.前进(181)
    with pytest.raises(假游戏卡住):
        设备.获取屏幕图像cv()


def test_指定画面触发的故障只在指定时机生效():
    设备 = 假设备(_场景(), "主页")
    设备.安排截图故障("模式", 正常帧数=1, 失败次数=2, 黑屏次数=1, 延迟秒=2, 延迟帧数=1)
    assert np.any(设备.获取屏幕图像cv())
    设备.触控(50, 530)
    assert np.any(设备.获取屏幕图像cv())
    with pytest.raises(ADB错误):
        设备.获取屏幕图像cv()
    with pytest.raises(ADB错误):
        设备.获取屏幕图像cv()
    assert not np.any(设备.获取屏幕图像cv())
    assert np.any(设备.获取屏幕图像cv()) and 设备.时钟.现在() == 2
    assert len(设备.故障触发记录) == 1 and 设备.故障触发记录[0]["页"] == "模式"


def test_截图扰动计划由种子完整重现():
    from 假游戏.连续运行 import 生成截图扰动

    一 = 生成截图扰动(20261213, 100)
    assert 一 == 生成截图扰动(20261213, 100)
    assert 一 != 生成截图扰动(20261214, 100)
    assert {项["名称"] for 项 in 一} == {"无", "失败1次", "失败2次", "失败3次", "黑屏1帧", "延迟2秒"}


def test_混合扰动计划包含断线和登录领奖且可复现():
    from 假游戏.连续运行 import 生成混合扰动

    计划 = 生成混合扰动(42, 150)
    assert 计划 == 生成混合扰动(42, 150)
    assert {"断线", "登录领奖", "欢迎回来", "失败3次", "黑屏1帧", "延迟2秒"} <= {项["名称"] for 项 in 计划}


def test_结算素材计划覆盖不同星数与摧毁率():
    from 假游戏.连续运行 import 生成结算计划

    计划 = 生成结算计划(20261213, 100)
    assert 计划 == 生成结算计划(20261213, 100)
    assert set(计划) == {"一星56", "三星100", "一星72"}


def test_扰动与结算计划可按场次分段继续():
    from 假游戏.连续运行 import 生成混合扰动, 生成结算计划

    for 生成 in (生成混合扰动, 生成结算计划):
        assert 生成(20261213, 30)[10:20] == 生成(20261213, 10, 起始场次=11)


def test_假设备接真实截图管线与页面识别():
    设备 = 假设备(_场景(), "主页")
    屏幕 = ADB屏幕(设备)
    识别 = 页面识别器(模板匹配引擎())
    assert 识别.识别(屏幕.获取屏幕图像cv(强制刷新=True)).页面 == "主世界主页"
    设备.触控(50, 530)
    assert 识别.识别(屏幕.获取屏幕图像cv(强制刷新=True)).页面 == "主世界战斗模式选择"


def _运行进攻入口(设备, 钟):
    屏幕 = ADB屏幕(设备)
    模板 = 模板匹配引擎()
    识别 = 页面识别器(模板)
    上下文 = SimpleNamespace(op=屏幕, 停止事件=threading.Event(), 页面恢复失败=False,
                       设置=SimpleNamespace(快速衔接=False), 置脚本状态=Mock(),
                       脚本延时=lambda 毫秒: 钟.前进(毫秒 / 1000))

    def 识别当前(*, 强制=False):
        图 = 屏幕.获取屏幕图像cv(0, 0, 800, 600, 强制刷新=强制)
        结果 = 识别.识别(图)
        上下文._点击识别截图, 上下文._最近点击页面结果 = 图, 结果
        return 结果

    def 点击(x, y, 延时=0, **_):
        成功 = 设备.触控(x, y)
        钟.前进(延时 / 1000)
        return 成功

    上下文.识别点击画面 = 识别当前
    上下文._获取点击页面识别器 = lambda: 识别
    上下文.点击 = 上下文.点击已确认安全按钮 = 点击
    任务 = 打开进攻页面任务.__new__(打开进攻页面任务)
    任务.上下文, 任务.模板识别 = 上下文, 模板
    with patch("任务流程.主世界打鱼.打开进攻页面.time.monotonic", side_effect=钟.现在):
        结果 = 任务.执行()
    return 结果, 上下文


def test_真实进攻入口从主页走到搜索页():
    钟 = 虚拟时钟(100)
    设备 = 假设备(_场景(), "主页", 时钟=钟)
    结果, 上下文 = _运行进攻入口(设备, 钟)
    assert 结果
    assert 设备.当前画面 == "搜索" and not 上下文.停止事件.is_set()
    assert [项["按钮"] for 项 in 设备.操作记录] == ["战斗", "普通对战", "攻击"]


@pytest.mark.parametrize("失败次数,黑屏次数,延迟秒", [(1, 0, 0), (2, 0, 0), (3, 0, 0), (0, 1, 0), (0, 0, 2)])
def test_进攻入口遇到截图故障仍可继续(失败次数, 黑屏次数, 延迟秒):
    钟 = 虚拟时钟(100)
    设备 = 假设备(_场景(), "主页", 时钟=钟)
    原触控 = 设备.触控
    已注入 = False

    def 触控(x, y):
        nonlocal 已注入
        结果 = 原触控(x, y)
        if not 已注入 and 设备.当前画面 == "模式":
            设备.注入截图故障(失败次数=失败次数, 黑屏次数=黑屏次数, 延迟秒=延迟秒)
            已注入 = True
        return 结果

    设备.触控 = 触控
    结果, 上下文 = _运行进攻入口(设备, 钟)
    assert 已注入 and 结果 and not 上下文.停止事件.is_set()
    assert 设备.当前画面 == "搜索"
    assert not any(项["动作"] == "拒绝触控" for 项 in 设备.操作记录)


def test_真实上下文和点击护栏驱动进攻入口(tmp_path, monkeypatch):
    monkeypatch.setenv("COCAUTO_YOLO_EP", "cpu")
    钟 = 虚拟时钟(100)
    设备 = 假设备(_场景(), "主页", 时钟=钟)
    屏幕 = ADB屏幕(设备)
    数据库 = 任务数据库(str(tmp_path / "任务.db"))
    继续, 停止 = threading.Event(), threading.Event()
    继续.set()
    鼠标 = 鼠标控制器(设备)
    鼠标._停止事件 = 停止
    上下文 = 任务上下文(数据库, queue.Queue(), 继续, 停止, 屏幕, 设备,
                    键盘控制器(设备), 鼠标, Mock())
    上下文.脚本延时 = lambda 毫秒: 钟.前进(毫秒 / 1000)
    # 测试入口本身，不让顺手读取排位写入与场景无关的记录。
    上下文._排位下次读取 = 1000000
    任务 = 打开进攻页面任务(上下文)
    with patch("任务流程.主世界打鱼.打开进攻页面.time.monotonic", side_effect=钟.现在):
        assert 任务.执行()
    assert 设备.当前画面 == "搜索" and not 停止.is_set()
    assert [项["按钮"] for 项 in 设备.操作记录 if 项["动作"] == "触控"] == ["战斗", "普通对战", "攻击"]
    assert not any(项["动作"] == "拒绝触控" for 项 in 设备.操作记录)


def test_三星后慢截图使用真识别两帧确认():
    钟 = 虚拟时钟(10)
    设备 = 假设备(_场景(), "奖励", 时钟=钟)
    屏幕 = ADB屏幕(设备)
    识别 = 页面识别器(模板匹配引擎())
    with patch("模块.检测.页面识别器._奖励候选单调时间", side_effect=钟.现在):
        assert 识别.识别(屏幕.获取屏幕图像cv(强制刷新=True), 战斗中=True).页面 == "战斗过渡"
        钟.前进(3.4)
        assert 识别.识别(屏幕.获取屏幕图像cv(强制刷新=True), 战斗中=True).页面 == "战斗奖励选择"


def test_假游戏单帧缓存不改变真实识别或跨帧确认():
    from 假游戏.识别缓存 import 缓存单帧识别

    设备 = 假设备(_场景(), "主页")
    主页 = 设备.获取屏幕图像cv()
    奖励 = 假设备(_场景(), "战中奖励").获取屏幕图像cv()
    序列 = [(0, 主页), (0.3, 主页.copy()), (1, 奖励), (4.4, 奖励.copy()),
          (5, 主页.copy()), (5.3, 主页.copy())]

    def 执行(识别):
        时间 = [0.0]
        with patch("模块.检测.页面识别器._奖励候选单调时间", side_effect=lambda: 时间[0]):
            结果 = []
            for 秒, 图 in 序列:
                时间[0] = 秒
                结果.append(识别.识别(图, 战斗中=True))
            return 结果

    预期 = 执行(页面识别器(模板匹配引擎()))
    with 缓存单帧识别() as 统计:
        实际 = 执行(页面识别器(模板匹配引擎()))
    assert 实际 == 预期
    assert 实际[2].页面 == "战斗过渡" and 实际[3].页面 == "战斗奖励选择"
    assert 统计["命中"] >= 2


def test_假游戏YOLO缓存只复用真实结果并防止结果被修改(monkeypatch):
    from 假游戏.识别缓存 import 缓存目标检测
    from 模块.检测.YOLO检测器 import 线程安全YOLO检测器

    monkeypatch.setenv("COCAUTO_YOLO_EP", "cpu")
    图 = 假设备(_场景(), "搜索").获取屏幕图像cv()
    检测器 = 线程安全YOLO检测器()
    with 缓存目标检测(检测器) as 统计:
        一 = 检测器.检测(图)
        二 = 检测器.检测(图.copy())
        assert 一 == 二 and 一
        一[0]["类别名称"] = "测试时修改"
        assert 检测器.检测(图.copy())[0]["类别名称"] != "测试时修改"
    assert 统计 == {"命中": 2, "计算": 1}


def test_三星导致奖励页位置变化且截图延迟时不触发停机():
    钟 = 虚拟时钟(10)
    设备 = 假设备(_场景(), "战中奖励", 时钟=钟)
    设备.定时切换(13.4, "奖励")
    屏幕 = ADB屏幕(设备)
    识别 = 页面识别器(模板匹配引擎())
    上下文 = 任务上下文.__new__(任务上下文)
    上下文._战斗中 = True
    上下文.停止事件 = threading.Event()
    上下文.页面恢复失败 = False
    上下文.置脚本状态 = Mock()
    with patch("模块.检测.页面识别器._奖励候选单调时间", side_effect=钟.现在), \
            patch("任务流程.基础任务框架.time.monotonic", side_effect=钟.现在):
        候选 = 识别.识别(屏幕.获取屏幕图像cv(强制刷新=True), 战斗中=True)
        assert 上下文._奖励候选挂起护栏(候选)
        钟.前进(3.4)
        确认 = 识别.识别(屏幕.获取屏幕图像cv(强制刷新=True), 战斗中=True)
        assert 确认.页面 == "战斗奖励选择"
        assert not 上下文._奖励候选挂起护栏(确认)
    assert not 上下文.停止事件.is_set() and not 上下文.页面恢复失败


def test_战斗奖励用真实OCR选卡并返回战斗(tmp_path, monkeypatch):
    monkeypatch.setenv("COCAUTO_YOLO_EP", "cpu")
    钟 = 虚拟时钟(100)
    设备 = 假设备(_场景(), "战中奖励", 时钟=钟)
    屏幕 = ADB屏幕(设备)
    继续, 停止 = threading.Event(), threading.Event()
    继续.set()
    鼠标 = 鼠标控制器(设备)
    鼠标._停止事件 = 停止
    上下文 = 任务上下文(任务数据库(str(tmp_path / "任务.db")), queue.Queue(), 继续, 停止,
                    屏幕, 设备, 键盘控制器(设备), 鼠标, Mock())
    上下文._战斗中 = True
    上下文.脚本延时 = lambda 毫秒: 钟.前进(毫秒 / 1000)
    with patch("time.monotonic", side_effect=钟.现在):
        assert 上下文.尝试选择战斗奖励()
    assert 设备.当前画面 == "战斗" and not 停止.is_set()
    assert [项["按钮"] for 项 in 设备.操作记录] == ["奖励左卡"]


def test_登录十秒后弹领奖真实流程回到登录检查():
    钟 = 虚拟时钟(100)
    设备 = 假设备(_场景(), "主页", 时钟=钟)
    设备.定时切换(110, "登录领奖")
    屏幕 = ADB屏幕(设备)
    上下文 = SimpleNamespace(op=屏幕, 设置=SimpleNamespace(部落冲突包名="com.supercell.clashofclans"),
                       停止事件=threading.Event(), 页面恢复失败=False, 置脚本状态=Mock(),
                       脚本延时=lambda 毫秒: 钟.前进(毫秒 / 1000))
    任务 = 检测游戏登录状态任务.__new__(检测游戏登录状态任务)
    任务.上下文 = 上下文
    with patch("任务流程.检测游戏登录状态.time.monotonic", side_effect=钟.现在):
        assert not 任务._确认首次启动稳定(页面识别器(模板匹配引擎()))
    assert 任务._稳定检查重来 and not 上下文.停止事件.is_set() and not 上下文.页面恢复失败


def test_登录领奖截图经过真实OCR并返回主页(tmp_path, monkeypatch):
    monkeypatch.setenv("COCAUTO_YOLO_EP", "cpu")
    钟 = 虚拟时钟(100)
    设备 = 假设备(_场景(), "登录领奖", 时钟=钟)
    屏幕 = ADB屏幕(设备)
    继续, 停止 = threading.Event(), threading.Event()
    继续.set()
    鼠标 = 鼠标控制器(设备)
    鼠标._停止事件 = 停止
    上下文 = 任务上下文(任务数据库(str(tmp_path / "任务.db")), queue.Queue(), 继续, 停止,
                    屏幕, 设备, 键盘控制器(设备), 鼠标, Mock())
    上下文.脚本延时 = lambda 毫秒: 钟.前进(毫秒 / 1000)
    任务 = 检测游戏登录状态任务(上下文)
    with patch("time.monotonic", side_effect=钟.现在):
        图 = 屏幕.获取屏幕图像cv(强制刷新=True)
        assert 任务._处理登录胜利之星奖励(上下文, 上下文._获取点击页面识别器(), 图) == "已处理"
    assert 设备.当前画面 == "主页" and not 停止.is_set()
    assert [项["按钮"] for 项 in 设备.操作记录] == ["领取"]


@pytest.mark.parametrize("起始,按钮名", [("登录领奖", "领取"), ("断线", "重载"), ("欢迎回来", "确定")])
def test_真实重连任务处理弹窗并确认主页(tmp_path, monkeypatch, 起始, 按钮名):
    monkeypatch.setenv("COCAUTO_YOLO_EP", "cpu")
    钟 = 虚拟时钟(100)
    设备 = 假设备(_场景(), 起始, 时钟=钟)
    屏幕 = ADB屏幕(设备)
    继续, 停止 = threading.Event(), threading.Event()
    继续.set()
    鼠标 = 鼠标控制器(设备)
    鼠标._停止事件 = 停止
    上下文 = 任务上下文(任务数据库(str(tmp_path / "任务.db")), queue.Queue(), 继续, 停止,
                    屏幕, 设备, 键盘控制器(设备), 鼠标, Mock())
    上下文.脚本延时 = lambda 毫秒: 钟.前进(毫秒 / 1000)
    任务 = 检测游戏登录状态任务(上下文)
    with patch("time.monotonic", side_effect=钟.现在):
        assert 任务.执行(首次登录=False, 仅恢复连接=True)
    assert 设备.当前画面 == "主页" and not 停止.is_set()
    assert [项["按钮"] for 项 in 设备.操作记录] == [按钮名]
