"""今日活动：读游戏活动页、合并日历、算时间。玩家数据：按了才读，读完就停，绝不引发自动重启。"""
import queue
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import pytest

from 主入口 import 自动重启策略
from 应用.控制器 import 应用控制器
from 任务流程.活动.活动日历 import 加载活动日历
from 任务流程.日常 import 读取活动
from 模块 import 今日活动
from 模块.检测.OCR识别器 import 安全OCR引擎
from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 页面识别器
from 线程 import 自动化机器人 as 机器人模块
from 线程.自动化机器人 import 自动化机器人

根 = Path(__file__).parents[1]
夹具 = 根 / "tests" / "fixtures" / "account"
天 = 86400


def _时刻(*参数):
    return datetime(*参数, tzinfo=timezone.utc).timestamp()


# ---------------------------------------------------------------- 今日活动
def test_合并三个来源_游戏里读到的优先():
    现在 = _时刻(2026, 12, 12, 13)      # 周六
    游戏 = 今日活动.游戏记录([("铸造活动", 9 * 天), ("黯林女皇", 19 * 天), ("全新军队配置", 天), ("突袭周末", 2 * 天)], 现在)
    进行中, 快开始 = 今日活动.汇总(现在, 日历=加载活动日历(), 游戏=游戏,
                           排位={"状态": "未开放", "截止": 现在 + 1.6 * 天, "时间": 现在})
    assert [项.名称 for 项 in 进行中] == ["突袭周末", "铸造活动", "全新军队配置", "黯林女皇"]      # 要玩的排前面
    assert [项.主要 for 项 in 进行中] == [True, True, False, False]
    assert [项.名称 for 项 in 快开始] == ["排位战报名", "部落竞赛", "可操控狩猎挑战"]
    句 = 今日活动.一句话(进行中, 快开始, 现在)
    assert "点左右 开始" in 句      # 游戏只给到小时，不写假的分钟
    assert "铸造活动 剩 9 天 0 小时" in 句 and "排位战报名" in 句 and "黯林女皇" not in 句 and "部落竞赛" not in 句


def test_没读过游戏也有日历和突袭周末():
    进行中, _ = 今日活动.汇总(_时刻(2026, 12, 12, 13), 日历=加载活动日历())
    assert {项.名称 for 项 in 进行中} == {"铸造活动", "突袭周末"}
    旧 = 今日活动.游戏记录([("早就过期的活动", 99 * 天)], _时刻(2026, 12, 1))
    assert all(项.名称 != "早就过期的活动" for 项 in 今日活动.汇总(_时刻(2026, 12, 12), 游戏=旧)[0])
    assert 今日活动.汇总(_时刻(2026, 12, 16))[0] == []      # 周三，什么都没有
    assert 今日活动.一句话([], [], 0) == "今天：没有活动"


@pytest.mark.parametrize("日,时,进行,开始日", [
    (11, 6, False, 11), (11, 7, True, 11), (13, 23, True, 11), (14, 6, True, 11), (14, 7, False, 18), (16, 0, False, 18),
])
def test_突袭周末窗口(日, 时, 进行, 开始日):
    现在 = _时刻(2026, 12, 日, 时)
    项 = 今日活动.突袭周末(现在)
    assert 项.开始 == _时刻(2026, 12, 开始日, 7) and 项.结束 - 项.开始 == 3 * 天
    assert (项.开始 <= 现在 < 项.结束) is 进行


def test_排位状态():
    现在 = 1_797_000_000
    开 = lambda 态, 时=0, 截=0: 今日活动.汇总(现在, 排位={"状态": 态, "时间": 现在 - 时, "截止": 截})
    assert "排位战报名" in {项.名称 for 项 in 开("可报名")[0]}
    assert not any("排位" in 项.名称 for 项 in 开("可报名", 时=2 * 天)[0])      # 太久以前看到的不算
    assert not any("排位" in 项.名称 for 组 in 开("未开放", 截=现在 - 5) for 项 in 组)


def test_固定刷新时间():
    现在 = _时刻(2026, 12, 12, 13)
    行 = 今日活动.固定刷新(现在, 铸造中=True)
    assert "铸造活动新订单" in 行[0] and "还有 19 小时" in 行[0]      # 每天 08:00 UTC
    assert "商人每周免费货品" in 行[1] and "还有 2 天 19 小时" in 行[1]      # 游戏里 20:52 显示 2天19小时7分
    assert len(今日活动.固定刷新(现在)) == 1


# ---------------------------------------------------------------- 读游戏活动页
@pytest.fixture(scope="module")
def 引擎():
    return 安全OCR引擎(), 页面识别器(模板匹配引擎(图片库路径=str(根 / "img")))


def _图(名):
    return cv2.resize(cv2.imread(str(夹具 / f"{名}.jpg")), (800, 600), interpolation=cv2.INTER_AREA)


def _场景(引擎, 打开成功=True):
    状态, 点击, 库, 日志 = {"页": "home"}, [], {}, []

    def 点(x, y, **_k):
        点击.append((状态["页"], x, y))
        if 状态["页"] == "home" and (x, y) == 读取活动.日历图标:
            状态["页"] = "events_top" if 打开成功 else "settings"
        elif abs(x - 659) < 9 and abs(y - 45) < 9 or 状态["页"] == "settings" and x > 680:
            状态["页"] = "home"
        else:
            raise AssertionError(f"点到了不该点的地方：{状态['页']} {x},{y}")
        return True

    def 滑(起, 止, _毫秒):
        assert 起[0] < 330 and 止[1] < 起[1]      # 在左边图片上往上滑，避开“去看看！”
        状态["页"] = "events_bottom"

    上下文 = SimpleNamespace(
        op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: _图(状态["页"])), 获取OCR引擎=lambda: 引擎[0],
        _获取点击页面识别器=lambda: 引擎[1], 点击已确认安全按钮=点, 脚本延时=lambda _毫秒: None, 置脚本状态=日志.append,
        鼠标=SimpleNamespace(_设备=SimpleNamespace(滑动=滑)),
        数据库=SimpleNamespace(
            获取最新完整状态=lambda: SimpleNamespace(状态数据=dict(库)), 更新状态=lambda 键, 值: 库.update({键: 值})),
    )
    return 上下文, 状态, 点击, 库, 日志


def test_真实活动页读出名称和剩余时间(引擎):
    上下文, 状态, 点击, 库, 日志 = _场景(引擎)
    assert 读取活动.读取(上下文), 日志
    记录 = 库["日常任务记录"][今日活动.记录键]
    小时 = {项["名称"]: round((项["截止"] - 记录["时间"]) / 3600) for 项 in 记录["活动"]}
    assert 小时 == {"铸造活动": 9 * 24 + 19, "黯林女皇": 19 * 24 + 19, "突袭周末": 42, "全新军队配置": 20, "狂野战神": 19 * 24 + 19}
    assert 状态["页"] == "home" and len(点击) == 2 and "铸造活动" in 日志[-1]
    assert 库["日常任务记录"]["events_page"]["下次检查时间"] > 记录["时间"] + 19 * 3600      # 当天不再重复读


def test_没打开活动页就关掉不记录(引擎):
    上下文, 状态, _, 库, _ = _场景(引擎, 打开成功=False)
    assert not 读取活动.读取(上下文) and 库 == {} and 状态["页"] == "home"


# ---------------------------------------------------------------- 玩家数据识别
@pytest.fixture
def 机器人():
    库 = mock.Mock()
    库.获取设置.return_value = SimpleNamespace(
        ADB自动检测路径=False, ADB路径="adb", ADB已确认模拟器=True, ADB设备序列号="x", 是否刷主世界=False)
    人 = 自动化机器人(queue.Queue(), 库, queue.Queue())
    人.记录日志 = lambda *_a, **_k: None
    return 人


def _控制器(人):
    return 应用控制器(SimpleNamespace(机器人=人, 数据库=mock.Mock()))


def test_停着时单独读一次_没勾任务也能读_读完就停且不会自动重启(机器人, monkeypatch):
    做了 = []
    成 = lambda 名, 果=True: (lambda *_a, **_k: SimpleNamespace(执行=lambda: 做了.append(名) or 果))
    monkeypatch.setattr(机器人模块, "启动模拟器任务", 成("启动"))
    monkeypatch.setattr(机器人模块, "检查图像任务", 成("截图"))
    monkeypatch.setattr(机器人模块, "检测游戏登录状态任务", 成("登录"))
    monkeypatch.setattr(机器人模块.ADB设备操作类, "解析ADB路径", lambda *_a, **_k: "adb")
    上下文 = SimpleNamespace(置脚本状态=lambda *_a: None, 释放识别模型=lambda: None, op=SimpleNamespace(安全清理=lambda: None))
    monkeypatch.setattr(机器人, "_初始化任务上下文", lambda: (None, 上下文))
    monkeypatch.setattr(机器人, "_进入并确认主世界", lambda *_a, **_k: True)
    monkeypatch.setattr(机器人, "_识别玩家数据", lambda _c: 做了.append("识别"))
    monkeypatch.setattr(机器人, "_执行任务计划项", lambda *_: pytest.fail("不该跑任务计划"))
    with pytest.raises(RuntimeError, match="没有启用任何任务"):
        机器人.启动()
    制 = _控制器(机器人)
    制._上次状态 = "运行中"
    assert "正在识别" in 制.识别玩家数据()
    机器人.主线程.join(5)
    assert 做了 == ["启动", "截图", "登录", "识别"]
    assert 机器人.当前状态 == "已停止" and not 机器人.识别中
    assert not 自动重启策略.原因可自动重启(机器人.停止原因)
    assert 制.检测到停止() is False      # 不清日志、不顶掉上次打鱼的备份


def test_识别出错也不会触发自动重启(机器人, monkeypatch):
    monkeypatch.setattr(机器人模块.ADB设备操作类, "解析ADB路径", lambda *_a, **_k: "adb")
    for 坏 in (RuntimeError("连不上"), 机器人模块.图像获取失败("截图失败")):
        上下文 = SimpleNamespace(置脚本状态=lambda *_a: None, 发送死亡通知=lambda *_a: None,
                               释放识别模型=lambda: None, op=SimpleNamespace(安全清理=lambda: None))
        monkeypatch.setattr(机器人, "_初始化任务上下文", lambda: (None, 上下文))
        monkeypatch.setattr(机器人模块, "启动模拟器任务", lambda _c, 坏=坏: SimpleNamespace(执行=mock.Mock(side_effect=坏)))
        monkeypatch.setattr(机器人模块, "检测游戏登录状态任务", lambda _c: None)
        机器人.开始识别玩家数据()
        机器人.主线程.join(5)
        assert 机器人.停止原因 == 自动化机器人.识别结束原因
        assert not 自动重启策略.原因可自动重启(机器人.停止原因)


def test_初始化失败也不会触发自动重启(机器人, monkeypatch):
    monkeypatch.setattr(机器人模块.ADB设备操作类, "解析ADB路径", lambda *_a, **_k: "adb")
    monkeypatch.setattr(机器人, "_初始化任务上下文", mock.Mock(side_effect=RuntimeError("没有设备")))
    机器人.开始识别玩家数据()
    机器人.主线程.join(5)
    assert not 自动重启策略.原因可自动重启(机器人.停止原因)


def test_正在打就排队_别的情况说清楚(机器人):
    制 = _控制器(机器人)
    机器人.停止事件.clear()
    机器人.继续事件.set()
    assert "请先按“停止”" in 制.识别玩家数据()      # 夜世界等
    机器人._主世界刷资源中 = True
    assert "这场打完" in 制.识别玩家数据() and 制.识别中 and 机器人._待识别
    assert "已经在识别" in 制.识别玩家数据()
    机器人._待识别 = False
    机器人.暂停()
    assert "暂停状态" in 制.识别玩家数据()
    机器人.停止("界面停止按钮", 等待=False)
    assert not 机器人._待识别


def test_暂停仍是马上停_开机和打仗都不自动读():
    import inspect

    assert "识别" not in inspect.getsource(自动化机器人.暂停)
    源 = inspect.getsource(自动化机器人._主世界刷资源循环)
    assert "更新账号档案" not in 源 and 源.count("_识别玩家数据") == 1
    assert 源.index('"_本次已打过一场", False') < 源.index("每日领取.顺手做一遍") < 源.index("主世界打鱼任务(上下文).执行()")


def test_识别顺序_活动页出错不影响玩家数据(机器人, monkeypatch):
    from 任务流程.日常 import 更新账号档案
    monkeypatch.setattr(更新账号档案, "尝试更新账号档案", lambda _c: True)
    monkeypatch.setattr(读取活动, "读取", mock.Mock(side_effect=RuntimeError("坏了")))
    日志 = []
    assert 机器人._识别玩家数据(SimpleNamespace(置脚本状态=日志.append)) and 日志[-1] == "玩家数据识别完成"

@pytest.mark.parametrize("页面", ["主世界主页", "战斗倒计时", "战斗中", "战斗结算", "未知"])
def test_单独识别仅在主页读取(页面, 机器人, monkeypatch):
    c = SimpleNamespace(
        置脚本状态=mock.Mock(), 数据库=机器人.数据库, 获取模板识别器=mock.Mock(),
        识别点击画面=mock.Mock(return_value=SimpleNamespace(页面=页面, 可信度=.95, 世界="主世界")),
        _启动时已有战斗=页面.startswith("战斗"), _启动时战斗需要部署=True,
        点击=mock.Mock(), 点击已确认安全按钮=mock.Mock(),
    )
    for 名 in ("启动模拟器任务", "检查图像任务"):
        monkeypatch.setattr(机器人模块, 名, lambda ctx: SimpleNamespace(执行=lambda: True))
    机器人.停止事件.clear()
    机器人._只识别 = True
    机器人._进入并确认主世界 = mock.Mock(return_value=True)
    机器人._识别玩家数据 = mock.Mock()
    with mock.patch("任务流程.主世界打鱼.进攻.进攻任务") as 进攻, mock.patch(
        "任务流程.主世界打鱼.等待战斗结束并回营.等待战斗结束并回营任务"
    ) as 回营:
        机器人._执行会话(c)
        进攻.assert_not_called()
        回营.assert_not_called()
    assert 机器人._识别玩家数据.call_count == int(页面 == "主世界主页")
    c.点击.assert_not_called()
    c.点击已确认安全按钮.assert_not_called()
