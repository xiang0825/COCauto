"""rc238 整改验收。只用临时库、仓库回放和模拟设备。"""
import json
import queue
import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 主入口 import 机器人监控中心, 自动重启策略, 应用覆盖项
from 任务流程.主世界打鱼.打开进攻页面 import 打开进攻页面任务
from 任务流程.基础任务框架 import 任务上下文
from 任务流程.升级城墙 import 城墙升级任务
from 应用.任务计划 import 应用参数, 设置任务开关
from 应用.预设服务 import 预设服务, 方案预设
from 数据库.任务数据库 import 任务数据库, 玩家设置, 任务计划是否启用
from 核心.异常 import 暂停后重新识别
from 模块.ADB设备操作类 import ADB设备操作类, ADB错误
from 线程.自动化机器人 import 自动化机器人


@pytest.fixture
def 库(tmp_path):
    db = 任务数据库(str(tmp_path / "p0.db"))
    try:
        yield db
    finally:
        db.关闭本线程连接()


def test_托管保存重开保留选择和原值(库):
    s = 玩家设置(开启刷墙=True, 是否自动打排位赛=False, 是否自动报名排位赛=False,
             已停用任务组=["hosting"], 资源打满后动作="退出")
    设置任务开关(s, "account_hosting", True)
    assert 任务计划是否启用(s, "account_hosting")
    assert s.是否自动打排位赛
    s.是否自动打排位赛 = False
    s.是否保持实验室工人不闲 = False
    s.单次顺手刷墙上限 = 17
    设置任务开关(s, "account_hosting", True)
    应用参数(s, "adv_hosting", {"账号模式": "新手号", "资源打满后动作": "待机"})
    库.保存设置(s)
    s = 库.获取设置()
    assert not s.是否保持实验室工人不闲 and not s.是否自动打排位赛
    assert s.资源打满后动作 == "待机"
    设置任务开关(s, "account_hosting", False)
    库.保存设置(s)
    s = 库.获取设置()
    assert s.账号模式 == "大号" and not 任务计划是否启用(s, "account_hosting")
    assert not s.是否自动报名排位赛 and not 任务计划是否启用(s, "ranked_battle")
    assert s.开启刷墙 and s.单次顺手刷墙上限 == 17 and s.资源打满后动作 == "待机"
    assert not s.托管原值


def test_旧托管无基线保守退出():
    s = 玩家设置(账号模式="新手号", 是否自动报名排位赛=True, 是否自动打排位赛=True, 开启刷墙=True)
    应用参数(s, "adv_hosting", {"账号模式": "大号"})
    s.__post_init__()
    assert not any((s.是否自动报名排位赛, s.是否自动打排位赛, s.开启刷墙, s.是否开启账号托管))


@pytest.mark.parametrize("键,值", [
    ("是否自动报名排位赛", None), ("是否自动打排位赛", "nope"), ("开启刷墙", 2),
    ("开启刷墙", []), ("最大搜索次数", True), ("排位赛每日最多场次", 31),
    ("欲进攻的最小资源", -1), ("刷墙起始金币", 1.5),
    ("欲进攻资源建筑靠近地图边缘最小比例", 4.0),
    ("资源易窃取最低评分", float("nan")), ("资源易窃取最低评分", float("inf")),
])
def test_预设拒绝错误类型且不写入(库, 键, 值):
    服务 = 预设服务(库)
    with pytest.raises(ValueError):
        服务.导入预设JSON(json.dumps({"名称": "错误", "参数": {"开启刷墙": True, 键: 值}}))
    assert not 服务.获取自定义预设列表()
    assert not 库.已有设置()


def test_旧键不覆盖新键及命令行布尔():
    s = 玩家设置(满仓自动顺手刷墙="false", 是否开启账号托管="0", ADB允许实体设备="false")
    assert not (s.满仓自动顺手刷墙 or s.是否开启账号托管 or s.ADB允许实体设备)
    设置任务开关(s, "account_hosting", "false")
    assert s.账号模式 == "大号"
    结果 = 任务数据库._规范化玩家设置JSON({"是否刷墙": True, "开启刷墙": "false", "满仓自动顺手刷墙": "0"})
    assert 结果 == {"开启刷墙": False, "满仓自动顺手刷墙": False}
    assert 应用覆盖项(玩家设置(开启刷墙=True), {"刷墙": "false"}).开启刷墙 is False
    with pytest.raises(ValueError):
        应用覆盖项(玩家设置(), {"边缘比例": "NaN"})


def test_预设和撤销均隔离本机字段(库):
    服务 = 预设服务(库)
    库.保存设置(玩家设置(官方API令牌="local", ADB设备序列号="first", 开启刷墙=False))
    方案 = 方案预设("演示", "", {"ADB允许实体设备": True, "官方API令牌": "other",
                         "ADB设备序列号": "other", "账号模式": "新手号",
                         "是否开启账号托管": True, "开启刷墙": True})
    assert json.loads(服务.导出预设JSON(方案))["参数"] == {"开启刷墙": True}
    assert [项.字段 for 项 in 服务.预览差异(方案).变更项] == ["开启刷墙"]
    服务.应用预设(方案)
    s = 库.获取设置()
    assert s.官方API令牌 == "local" and s.ADB设备序列号 == "first"
    assert s.开启刷墙 and not s.ADB允许实体设备 and s.账号模式 == "大号"
    s.官方API令牌, s.ADB设备序列号, s.ADB允许实体设备 = "second", "new", True
    库.保存设置(s)
    assert 服务.回退预设().成功
    s = 库.获取设置()
    assert not s.开启刷墙 and s.ADB允许实体设备 and s.官方API令牌 == "second" and s.ADB设备序列号 == "new"


def test_暂停前后不发送旧坐标():
    人 = 自动化机器人(queue.Queue(), Mock(), queue.Queue())
    人.停止事件.clear()
    人.继续事件.set()
    人.记录日志 = Mock()
    人.暂停()
    c = NS(鼠标=Mock(), 停止事件=人.停止事件, 继续事件=人.继续事件, 脚本延时=Mock())
    assert not 任务上下文.点击已确认安全按钮(c, 10, 20)
    c.鼠标.点击已确认坐标.assert_not_called()
    人.继续()
    with pytest.raises(暂停后重新识别):
        人._检查会话输入()


def test_批次中暂停及直接设备输入():
    设备 = ADB设备操作类.__new__(ADB设备操作类)
    设备.继续事件 = threading.Event()
    设备.停止事件 = threading.Event()
    设备.继续事件.set()
    设备._验证目标 = Mock()
    设备._输入显示参数 = Mock(return_value=[])
    设备.参考坐标转设备坐标 = lambda x, y: (x, y)
    设备.执行 = Mock(side_effect=lambda *a, **kw: 设备.继续事件.clear())
    with pytest.raises(ADB错误):
        设备.连续触控([(1, 1), (2, 2)])
    for 方法, 参数 in [(设备.触控, (1, 1)), (设备.滑动, ((0, 0), (2, 2))), (设备.按键, (4,)), (设备.长按触控, (1, 2))]:
        with pytest.raises(ADB错误):
            方法(*参数)
    设备.继续事件.set()
    设备.停止事件.set()
    with pytest.raises(ADB错误):
        设备.触控(1, 2)
    设备.执行.assert_called_once()


@pytest.mark.parametrize("操作", ["停止", "关闭自动重启", "新会话"])
def test_复核结束前取消重启(操作):
    人 = 自动化机器人(queue.Queue(), Mock(), queue.Queue())
    人.继续事件.set()
    人.停止原因 = "无心跳"
    人.主线程 = threading.Thread()
    人.启动 = Mock()
    人.记录日志 = Mock()
    中心 = 机器人监控中心.__new__(机器人监控中心)
    配置 = NS(非人工停止后自动重启=True)
    中心.运行标志 = True
    中心.数据库 = NS(获取设置=lambda: 配置)
    中心.自动重启 = 自动重启策略()
    def 核验():
        if 操作 == "停止":
            人.停止("界面停止按钮")
        elif 操作 == "关闭自动重启":
            配置.非人工停止后自动重启 = False
        else:
            人.主线程 = threading.Thread()
        return True, "主页"
    人.只读确认主世界主页 = 核验
    中心._复核并自动重启(人, 人.停止原因, 人.主线程)
    人.启动.assert_not_called()


@pytest.mark.parametrize("兵,王,援,耗时,年龄,允许", [
    ("352/352", "4/4", "55/55", 0.2, 0, True),
    ("350/352", "4/4", "55/55", 0.2, 0, False),
    ("352/352", "3/4", "55/55", 0.2, 0, False),
    ("352/352", "4/4", "0/55", 0.2, 0, False),
    ("352/352", "4/4", "55/55", 0.9, 0, False),
    ("352/352", "4/4", "55/55", None, 0, False),
    ("352/352", "4/4", "55/55", 0.1, 60, False),
    ("", "4/4", "55/55", 0.1, 0, False),
    ("11/11", "4/4", "55/55", 0.1, 0, False),
])
def test_排位不复用普通战满编(兵, 王, 援, 耗时, 年龄, 允许):
    图 = cv2.imread(str(Path(__file__).parent / "fixtures/coc_army_config_live_ui.png"))
    任务 = 打开进攻页面任务.__new__(打开进攻页面任务)
    任务._最近军队容量状态 = (352, 352)
    任务._军队容量上次检查时间 = time.monotonic()
    读数 = iter((兵, 王, 援))
    c = NS(_排位要求满兵=True, op=NS(最近截图耗时秒=耗时), 置脚本状态=Mock(),
           获取OCR引擎=lambda: lambda img: [(None, next(读数), 0.99)])
    assert 任务._检查军队容量(c, 图, 采样=time.monotonic()-年龄) is 允许
    assert bool(c._排位核验) == 允许
    assert not 任务._检查军队容量(c, 图, 采样=time.monotonic())
    assert c._排位核验 is None


@pytest.mark.parametrize("底色", [0, 255, 38, 170])
def test_无效地图不点击(底色):
    图 = np.full((600, 800, 3), 底色, np.uint8)
    cv2.putText(图, "Loading", (260, 315), cv2.FONT_HERSHEY_SIMPLEX, 1, (220,220,220), 2)
    任务 = 城墙升级任务.__new__(城墙升级任务)
    c = NS(op=NS(获取屏幕图像cv=lambda *args: 图), 置脚本状态=Mock(), 点击=Mock())
    assert not 任务._安全地图点击关闭面板(c, c.点击, 200)
    c.点击.assert_not_called()


def test_暂停再继续重新识别且不复用旧帧():
    人 = 自动化机器人(queue.Queue(), Mock(), queue.Queue())
    人.停止事件.clear()
    人.继续事件.set()
    人.记录日志 = Mock()
    人._异常退出留证 = Mock()
    人._获取防休眠控制器 = Mock(return_value=Mock())
    c = NS(op=Mock(), 释放识别模型=Mock(), 置脚本状态=Mock())
    人._初始化任务上下文 = Mock(return_value=(玩家设置(), c))
    次数 = []
    def 会话(ctx):
        次数.append(1)
        if len(次数) == 1:
            ctx._最近点击页面结果 = "旧画面"
            ctx._排位核验 = time.monotonic()
            人.暂停()
            人.继续()
            ctx.检查会话输入()
            pytest.fail("不应继续派发旧坐标")
        ctx.检查会话输入()
        assert ctx._最近点击页面结果 is None and ctx._排位核验 is None
        assert ctx.op._原始截图缓存时间 == 0
        人.停止原因 = "任务自然完成"
    人._执行会话 = 会话
    人._任务流程()
    assert len(次数) == 2 and 人.停止原因 == "任务自然完成"


def test_重启倒计时取消后不再调度():
    人 = 自动化机器人(queue.Queue(), Mock(), queue.Queue())
    人.主线程 = threading.Thread()
    人.继续事件.set()
    人.停止原因 = "无心跳"
    人.只读确认主世界主页 = Mock()
    时钟 = [100.0]
    中心 = 机器人监控中心.__new__(机器人监控中心)
    中心.运行标志 = True
    中心.数据库 = NS(获取设置=lambda: 玩家设置())
    中心.自动重启 = 自动重启策略(时钟=lambda: 时钟[0])
    中心._检查自动重启(人)
    assert 中心.自动重启.待重启提示(人.主线程) == "60 秒后复核"
    人.停止("界面停止按钮")
    时钟[0] += 610
    中心._检查自动重启(人)
    assert not 中心.自动重启.待重启提示(人.主线程)
    人.只读确认主世界主页.assert_not_called()


def test_纯绿帧不作为地图证据():
    assert 城墙升级任务.查找空白草地(np.full((600, 800, 3), (55, 180, 55), np.uint8)) is None


def test_雪地图保留空地但遮罩下拒绝():
    图 = np.full((600, 800, 3), 208, np.uint8)
    for x in range(165, 665, 75):
        for y in range(125, 380, 70):
            cv2.circle(图, (x, y), 20, (55, 45, 85), -1)
    assert 城墙升级任务.查找空白草地(图) is not None
    assert 城墙升级任务.查找空白草地(图 // 4) is None


def test_排位回放缺援军不得放行():
    from 模块.检测.OCR识别器 import 安全OCR引擎
    图 = cv2.imread(str(Path(__file__).parent / "fixtures/coc_army_config_live_ui.png"))
    引擎 = 安全OCR引擎()
    c = NS(op=NS(最近截图耗时秒=.15), 获取OCR引擎=lambda: 引擎)
    原因 = 打开进攻页面任务._排位就绪检查(c, 图, time.monotonic())
    assert "援军" in 原因 and c._排位核验 is None
