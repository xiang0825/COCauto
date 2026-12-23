"""rc376：游戏没了早点重开、误开的英雄升级窗有人关（12/23 04:24、05:20、17:07 三次停下来的原因）。"""
import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

import test_manual_recovery_wait as 待命工具
from 任务流程 import 上下文_弹窗清理 as 清理模
from 任务流程.主世界打鱼.进攻 import 进攻任务
from 任务流程.基础任务框架 import 任务上下文
from 任务流程.建筑升级 import 建筑升级任务
from 模块.检测.页面识别器 import 页面识别结果
from 模块.真人触摸 import 真人触摸监听
from 线程 import 自动化机器人 as 机模

夹 = Path(__file__).parent / "fixtures"


# ------------------------------------------------------------ 退到桌面多久重开
def _监听(最后真人, 在听=True):
    听 = 真人触摸监听(NS(), None, None, None, 时钟=lambda: 1000.0)
    听._进程, 听.最后真人 = (NS(poll=lambda: None) if 在听 else NS(poll=lambda: 1)), 最后真人
    return 听


@pytest.mark.parametrize("监听, 几秒", [
    (_监听(0.0), 20.0),                 # 一直没人碰
    (_监听(990.0), 120.0),              # 十秒前有人碰过：可能是用户自己退出去的
    (_监听(0.0, 在听=False), 120.0),    # 监听断了，不敢说没人
    (None, 120.0),                      # 没开监听
])
def test_退到桌面_确定没人在用就二十秒重开(monkeypatch, 监听, 几秒):
    钟, 重开, 话 = [0.0], [], []
    monkeypatch.setattr(机模, "_安全待命单调时间", lambda: 钟[0])
    机 = 机模.自动化机器人.__new__(机模.自动化机器人)
    机.记录日志, 机._真人监听 = (lambda *a, **k: None), 监听
    设备 = NS(_目标包名="com.supercell.clashofclans", 获取当前前台包名=lambda 强制刷新=False: "com.uncube.launcher3", 应用进程还在=lambda 包: True)
    上下文, 状态 = NS(设备=设备, 置脚本状态=话.append, 安全重启游戏应用=lambda: 重开.append(钟[0]) or True), {}
    while not 重开 and 钟[0] < 200:
        机._安全待命游戏不在就打开(上下文, 状态)
        钟[0] += 5
    assert 重开 == [几秒] and f"{几秒:.0f} 秒内" in 话[0]


def test_没碰过是无穷大_没在听是不知道():
    assert _监听(0.0).多久没人碰() == float("inf") and _监听(940.0).多久没人碰() == 60.0
    assert _监听(0.0, 在听=False).多久没人碰() is None


def test_待命把桌面认成结算页_先查游戏在不在_不去点回营():
    工具 = 待命工具.人工安全恢复等待测试("test_要求连续三帧跨至少五秒主世界确认且不处理中间未知页")
    try:
        机 = 工具._创建机器人()
        工具._启用虚拟待命时钟(机)
        次 = [0]

        def 查(_上下文, _状态):
            次[0] += 1
            return False if 次[0] < 4 else True if 次[0] == 4 else None

        机._安全待命游戏不在就打开, 机._安全待命结算回营 = 查, Mock()
        上下文 = NS(识别点击画面=lambda **_k: 工具._页面("战斗结算", None, 0.94) if 次[0] < 4 else 工具._页面("主世界主页", "主世界", 0.86),
                   置脚本状态=Mock(), 脚本延时=Mock())
        assert 机._等待人工恢复主世界(上下文, Mock()) is True
        assert 次[0] == 4 and not 机._安全待命结算回营.called
    finally:
        工具.doCleanups()


# ------------------------------------------------------------ 打到一半游戏没了
def _打着(前台):
    话, 看过 = [], []
    识别器 = NS(识别=lambda 图, 战斗中=False: 看过.append(1) or NS(页面="战斗过渡"))
    设备 = NS(_目标包名="com.supercell.clashofclans", 获取当前前台包名=lambda 强制刷新=False: 前台)
    上下文 = NS(停止事件=threading.Event(), op=NS(获取屏幕图像cv=lambda *a, **k: np.zeros((600, 800, 3), np.uint8), 设备=设备),
               _获取点击页面识别器=lambda: 识别器, 脚本延时=lambda 毫秒: None, 置脚本状态=话.append, 页面恢复失败=False)
    任务 = 进攻任务.__new__(进攻任务)
    任务.上下文, 任务._画面有强战斗证据, 任务._保活心跳 = 上下文, (lambda *_: False), (lambda *_: None)
    return 任务.战斗是否仍在进行(上下文), len(看过), 上下文, "".join(话)


def test_打到一半退回桌面_不看满三十七张():
    果, 几张, 上下文, 话 = _打着("com.uncube.launcher3")
    assert 果 is False and 几张 <= 7 and 上下文.停止事件.is_set() and 上下文.页面恢复失败 and "不在前台" in 话


@pytest.mark.parametrize("前台", ["com.supercell.clashofclans", ""])
def test_游戏还在或查不出来_照旧看满(前台):
    果, 几张, 上下文, 话 = _打着(前台)
    assert 几张 == 37 and "仍不明确" in 话


# ------------------------------------------------------------ 误开的英雄升级窗
@pytest.mark.parametrize("页面", ["升级详情弹窗", "多按钮弹窗", "未知"])
def test_回主页前_英雄升级窗认成别的页面也会关(页面):
    上下文 = NS(识别点击画面=Mock(return_value=页面识别结果(页面, None, 0.96, ())), 关闭误开的窗口=Mock(return_value=True), 置脚本状态=Mock())
    assert 机模.自动化机器人._清理已知残余面板回主页(上下文) is True
    assert 上下文.关闭误开的窗口.call_args.kwargs["允许关英雄详情"] is True


def test_建筑没升成_顺手收掉留着的升级窗():
    任务 = 建筑升级任务.__new__(建筑升级任务)
    任务.上下文 = NS(关闭误开的窗口=Mock(side_effect=RuntimeError("截图没了")))
    任务._关掉误开的升级窗()                              # 出错也不能带倒挂机
    assert 任务.上下文.关闭误开的窗口.call_args.kwargs == {"允许关英雄详情": True}


def test_电脑慢_一张图认五秒_也要看过三张才算没关成(monkeypatch):
    """12/23 17:09：关掉升级窗、收起建造菜单以后，下一张图要四五秒，时间一到就判「没关成」。"""
    钟, 菜单开着, 窗开着 = [0.0], [True], [True]
    monkeypatch.setattr(清理模, "time", NS(monotonic=lambda: 钟[0], sleep=time.sleep, time=time.time))

    def 认(图, 战斗中=False):
        钟[0] += 5.0
        return NS(页面="建造菜单展开" if 菜单开着[0] else "主世界主页", 世界="主世界", 可信度=0.96, 摘要=lambda: "")

    c = 任务上下文.__new__(任务上下文)
    c._战斗中 = c.页面恢复失败 = False
    c.停止事件, c.脚本延时, c.置脚本状态 = threading.Event(), Mock(), Mock()
    c.op = NS(获取屏幕图像cv=lambda *a, **k: np.zeros((600, 800, 3), np.uint8))
    c._检测升级详情弹窗关闭点 = lambda 图: (706, 47) if 窗开着[0] else None
    c._当前画面是英雄升级详情 = lambda 图: True
    c.获取OCR引擎 = lambda: (lambda 图: ([[None, "将大守护者升至61级？", 0.99], [None, "确认", 0.99]], 0))
    c._OCR确认升级详情页 = lambda 结果: True
    c._获取点击页面识别器 = lambda: NS(识别=认)
    c.点击已确认安全按钮 = Mock(side_effect=lambda *a, **k: 窗开着.__setitem__(0, False) or True)
    monkeypatch.setattr("任务流程.建造菜单公共.建造菜单助手", lambda _c: NS(
        _公共_关闭建造菜单=lambda *a, **k: (菜单开着.__setitem__(0, False), 钟.__setitem__(0, 钟[0] + 6.0))))
    assert c.关闭升级详情弹窗(允许关英雄详情=True) is True and c.页面恢复失败 is False
    c.点击已确认安全按钮.assert_called_once()


# ------------------------------------------------------------ 停下来要有图可看
def test_待命截图只数近几天的_旧图一张不删(tmp_path):
    from test_batch1_stability import 任务上下文 as 上下文类

    旧 = time.time() - 9 * 86400
    for 号 in range(50):
        路 = tmp_path / f"standby_old_{号:03d}.jpg"
        路.write_bytes(b"x")
        __import__("os").utime(路, (旧, 旧))
    c = 上下文类.__new__(上下文类)
    c.消息队列, c.置脚本状态, c.记录警告 = Mock(), Mock(), Mock()
    新 = c.保存待命现场截图("停住", 屏幕图像=np.full((60, 80, 3), 120, np.uint8), 截图目录=tmp_path, 最大留图数=50)
    assert 新 is not None and 新.is_file() and len(list(tmp_path.iterdir())) == 51


def test_一进待命就留一张_每天有上限_没图不报错(tmp_path, monkeypatch):
    from 应用 import 异常留证

    图 = np.full((60, 80, 3), 120, np.uint8)
    (tmp_path / "20251201_010101_旧.jpg").write_bytes(b"x")
    monkeypatch.setattr(异常留证, "待命开头每天最多", 1)
    assert 异常留证.留待命开头(图, "战斗/过渡", tmp_path).name.endswith("战斗过渡.jpg")
    assert 异常留证.留待命开头(图, "未知", tmp_path) is None and 异常留证.留待命开头(None, "未知", tmp_path) is None
    assert len(list(tmp_path.iterdir())) == 2


def test_每次待命只留一张(monkeypatch):
    from 应用 import 异常留证

    留 = Mock()
    monkeypatch.setattr(异常留证, "留待命开头", 留)
    工具 = 待命工具.人工安全恢复等待测试("test_要求连续三帧跨至少五秒主世界确认且不处理中间未知页")
    try:
        机 = 工具._创建机器人()
        工具._启用虚拟待命时钟(机)
        页们 = iter([工具._页面("未知")] * 3)
        上下文 = NS(识别点击画面=lambda **_k: next(页们, 工具._页面("主世界主页", "主世界", 0.86)), 置脚本状态=Mock(), 脚本延时=Mock())
        assert 机._等待人工恢复主世界(上下文, Mock()) is True
        留.assert_called_once()
        assert 留.call_args.args[1] == "未知"
    finally:
        工具.doCleanups()


# ------------------------------------------------------------ 找圣水车时点到船
@pytest.mark.parametrize("点完在哪, 应该", [("主世界主页", True), ("未知", False)])
def test_找圣水车点到船回了主世界_不算整轮失败(点完在哪, 应该):
    from unittest.mock import patch

    机 = 机模.自动化机器人.__new__(机模.自动化机器人)
    机.停止事件 = threading.Event()
    页 = ["夜世界主页"]
    状态 = NS(状态数据={"夜世界资源": {"金币": 123456, "圣水": 234567, "识别成功": True}})
    上下文 = NS(页面恢复失败=False, _夜世界大本营等级=7, 数据库=NS(获取最新完整状态=Mock(return_value=状态), 获取近期家乡资源峰值=Mock(return_value={})),
               识别点击画面=lambda **_k: NS(页面=页[0], 可信度=0.86), 置脚本状态=Mock(), 脚本延时=Mock())
    前 = "线程.自动化机器人."
    with patch(前 + "到夜世界任务") as 回, patch(前 + "收集资源任务"), patch(前 + "更新夜世界资源状态任务") as 更, patch(前 + "收集圣水车任务") as 车, \
            patch(前 + "夜世界打鱼任务") as 打鱼, patch(前 + "是否夜世界资源打满", return_value=False):
        回.return_value.执行.return_value = 更.return_value.执行.return_value = True
        车.return_value.执行.side_effect = lambda: 页.__setitem__(0, 点完在哪) or False
        assert 机._执行夜世界刷资源计划(上下文, Mock()) is 应该
    assert 上下文.页面恢复失败 is (not 应该)
    打鱼.return_value.执行.assert_not_called()


# ------------------------------------------------------------ 竞赛满分了就别排
@pytest.mark.parametrize("记录, 有", [
    ({"结果": "已满分", "时间": 1000 - 60}, False),
    ({"结果": "非主世界", "时间": 1000 - 60, "个人积分": [10000, 10000]}, False),
    ({"结果": "已有任务", "时间": 1000 - 60, "个人积分": [9100, 10000], "下次检查时间": 9999}, True),      # 手上有单，照样能打
    ({"结果": "无可接任务", "时间": 1000 - 60, "下次检查时间": 9999}, False),
    ({"结果": "无可接任务", "时间": 1000 - 60, "下次检查时间": 900}, True),
    ({"结果": "已满分", "时间": 1000 - 25 * 86400}, True),                                              # 上个月的
    (None, True),
])
def test_竞赛满分或还没到再看的时候_不交给大脑排(记录, 有, monkeypatch):
    from 任务流程.活动 import 活动日历
    from 模块 import 收尾排班

    assert 收尾排班.竞赛现在有得做(记录, 1000) is 有
    if 记录:
        记录 = {**记录, "时间": 记录["时间"] - 1000 + time.time(), "下次检查时间": 记录.get("下次检查时间", 0) - 1000 + time.time()}
    monkeypatch.setattr(活动日历, "当前活动状态", lambda *_: NS(状态="进行中"))
    assert 机模.自动化机器人._现在有得做(NS(数据库=None), "event", {"部落竞赛检查记录": 记录}, NS()) is 有


# ------------------------------------------------------------ 刚点完回营，云还没散
@pytest.mark.parametrize("几秒前回营, 云几次, 应该, 看了几次", [(1, 6, True, 7), (None, 6, False, 3), (60, 6, False, 3), (1, 99, False, 15)])
def test_刚点过回营时云里认不出_先等不放弃(几秒前回营, 云几次, 应该, 看了几次):
    from 任务流程.世界跳转.进入世界基类 import 进入世界任务基类

    次 = []

    def 认():
        次.append(1)
        return NS(当前世界="未知" if len(次) <= 云几次 else "主世界")

    上下文 = NS(op=NS(获取屏幕图像cv=Mock(return_value=object())), 键盘=Mock(), 点击=Mock(), 脚本延时=Mock(), 置脚本状态=Mock())
    if 几秒前回营 is not None:
        上下文._点过回营时间 = time.monotonic() - 几秒前回营
    任务 = object.__new__(进入世界任务基类)
    任务.上下文, 任务.状态文本, 任务.滑动屏幕 = 上下文, "主世界", Mock()
    任务.是否在目标世界 = Mock(return_value=False)
    任务.识别当前世界 = 认
    assert bool(任务.执行()) is 应该
    assert len(次) == 看了几次
    上下文.点击.assert_not_called()
    任务.滑动屏幕.assert_not_called()
    上下文.键盘.按字符按压.assert_not_called()
