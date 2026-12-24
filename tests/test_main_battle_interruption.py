from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from 核心.ADB屏幕 import ADB屏幕
from 模块.ADB设备操作类 import ADB错误
from 任务流程 import 主世界打鱼
from 任务流程.主世界打鱼 import 战斗进度
from 任务流程.主世界打鱼.进攻 import 进攻任务
from 任务流程.主世界打鱼.等待战斗结束并回营 import 等待战斗结束并回营任务


def _战斗链(monkeypatch, 截图序列, 页面序列):
    时钟 = [100.0]
    monkeypatch.setattr(战斗进度, "_恢复时钟", lambda: 时钟[0])
    停止 = Event()
    monkeypatch.setattr("任务流程.主世界打鱼.等电脑空.等一等", lambda _上下文: 0.0)      # 它也要截图，会吃掉这里排好的画面

    def 等待(timeout):
        时钟[0] += timeout
        return 停止.is_set()

    停止.wait = 等待
    设备 = SimpleNamespace(
        参考宽度=800, 参考高度=600, 获取屏幕图像cv=Mock(side_effect=截图序列),
    )
    识别器 = SimpleNamespace(
        模板识别=None, 识别=Mock(side_effect=[
            SimpleNamespace(页面=页, 可信度=0.98) for 页 in 页面序列
        ]),
        _红色放弃按钮分数=lambda _图: 0.96,
        _战斗倒计时分数=lambda _图: 0.98,
    )
    上下文 = SimpleNamespace(
        op=ADB屏幕(设备), 停止事件=停止, 置脚本状态=Mock(), 保活心跳=Mock(),
        _获取点击页面识别器=lambda: 识别器, 获取模板识别器=lambda: None,
        点击=Mock(), 页面恢复失败=False, 数据库=Mock(),
    )
    回营 = Mock(return_value=True)

    class 打开进攻页面任务:
        def __init__(self, _上下文):
            pass

        def 执行(self):
            上下文._本场主世界进度.已发起匹配 = True
            return True

    class 搜索目标敌人任务:
        def __init__(self, _上下文):
            pass

        def 执行(self):
            return True

    进攻 = 进攻任务.__new__(进攻任务)
    进攻.上下文 = 上下文
    进攻.检测器 = SimpleNamespace(检测=Mock(return_value=[]))
    进攻.检查当前配兵 = Mock(return_value=[{"类别": "兵种", "数量": 1, "槽位": 1}])
    进攻.筛选有效目标 = Mock(return_value=[])
    进攻.选择集中进攻目标 = Mock(return_value=[{}])
    进攻.等待战斗画面确认 = Mock(return_value="战斗中")
    进攻.执行已识别闪电法术 = Mock(return_value=False)
    进攻.执行下兵流程 = Mock(return_value=[])
    进攻.读取实时摧毁率 = Mock(return_value=None)
    进攻.战斗是否仍在进行 = Mock(return_value=False)
    进攻.异常处理 = Mock()

    monkeypatch.setattr(主世界打鱼, "打开进攻页面任务", 打开进攻页面任务)
    monkeypatch.setattr(主世界打鱼, "搜索目标敌人任务", 搜索目标敌人任务)
    monkeypatch.setattr(主世界打鱼, "进攻任务", lambda _: 进攻)
    monkeypatch.setattr(
        主世界打鱼, "等待战斗结束并回营任务",
        lambda _: SimpleNamespace(执行=回营, 等待主界面就绪=Mock(return_value=True)),
    )
    return 主世界打鱼.主世界打鱼任务(上下文), 上下文, 进攻, 回营


def test_截图中断90秒后确认两张实际采集帧再继续原场下兵(monkeypatch):
    图 = np.zeros((600, 800, 3), dtype=np.uint8)
    失败 = [ADB错误("截图超时")] * 46
    任务, 上下文, 进攻, 回营 = _战斗链(
        monkeypatch, [*失败, 图, 图, 图], ["战斗中", "战斗中"],
    )

    def 下兵(*_参数):
        assert 上下文.op.获取帧标识()[0] >= 2
        assert 战斗进度._恢复时钟() >= 190.0
        上下文.点击(200, 300)
        return []

    进攻.执行下兵流程.side_effect = 下兵
    assert 任务.执行()
    上下文.点击.assert_called_once()
    回营.assert_called_once()
    进攻.异常处理.assert_not_called()
    assert 上下文.保活心跳.call_count >= 2


def test_截图恢复看到结算时直接交给回营(monkeypatch):
    图 = np.zeros((600, 800, 3), dtype=np.uint8)
    任务, 上下文, 进攻, 回营 = _战斗链(
        monkeypatch, [ADB错误("截图超时"), 图, 图], ["战斗结算", "战斗结算"],
    )
    assert 任务.执行()
    回营.assert_called_once()
    进攻.执行下兵流程.assert_not_called()
    上下文.点击.assert_not_called()


def test_同一采集帧的副本不会放行恢复下兵(monkeypatch):
    图 = np.zeros((600, 800, 3), dtype=np.uint8)
    任务, 上下文, 进攻, 回营 = _战斗链(
        monkeypatch, [ADB错误("截图超时"), 图, 图.copy(), 图],
        ["战斗中", "主世界主页"],
    )
    取帧号 = Mock(side_effect=[(0, 0), (1, 1), (1, 1), (2, 2)])
    monkeypatch.setattr(上下文.op, "获取帧标识", 取帧号)
    assert not 任务.执行()
    上下文.点击.assert_not_called()
    进攻.执行下兵流程.assert_not_called()
    回营.assert_not_called()


def test_侦察阶段有下一个按钮时继续等待且不下兵(monkeypatch):
    图 = np.zeros((600, 800, 3), dtype=np.uint8)
    任务, 上下文, 进攻, 回营 = _战斗链(
        monkeypatch, [ADB错误("截图超时"), 图, 图, 图],
        ["战斗中", "战斗中", "主世界主页"],
    )
    查找按键 = Mock(return_value=(True, (728, 428), "橙黄色按钮", 0.92))
    monkeypatch.setattr(
        "任务流程.主世界打鱼.搜索页面识别.搜索页面识别器.查找下一个按钮", 查找按键,
    )
    assert not 任务.执行()
    assert 查找按键.call_count == 2
    进攻.执行下兵流程.assert_not_called()
    回营.assert_not_called()


@pytest.mark.parametrize("原因", ["已下兵", "已尝试下兵", "用户已停止", "宝石保护", "内存保护"])
def test_截图中断并不解除输入护栏(原因):
    停止 = Event()
    if 原因 == "用户已停止":
        停止.set()
    上下文 = SimpleNamespace(
        停止事件=停止, op=SimpleNamespace(截图中断=True),
        _本场已确认投放数量=int(原因 == "已下兵"),
        _宝石保护已触发=原因 == "宝石保护", _内存保护已触发=原因 == "内存保护",
    )
    进度 = 战斗进度.主世界战斗进度(
        已发起匹配=True, 已尝试下兵=原因 == "已尝试下兵",
    )
    assert not 进度.可复核截图中断(上下文)


def test_未下兵的结算允许回营但不写统计():
    任务 = 等待战斗结束并回营任务.__new__(等待战斗结束并回营任务)
    任务._画面仍在战斗 = Mock(return_value=False)
    任务.识别结算帧 = Mock(return_value=([], "失败", "失败", 0))
    任务.识别星数 = Mock(return_value=0)
    任务.保存战斗结果截图 = Mock()
    任务.更新战斗学习 = Mock()
    上下文 = SimpleNamespace(
        数据库=Mock(), 置脚本状态=Mock(), _本场已确认投放数量=0,
        _本场主世界进度=战斗进度.主世界战斗进度(已发起匹配=True),
    )

    assert 任务.记录战斗结果(上下文, np.zeros((600, 800, 3), dtype=np.uint8), 结算页已复核=True)
    上下文.数据库.更新状态.assert_not_called()
    上下文.数据库.更新版本战斗统计.assert_not_called()
    任务.更新战斗学习.assert_not_called()
    assert 上下文._本场主世界进度.排除统计


def test_上一场投兵和英雄技能不会进入本场提前结算(monkeypatch):
    任务, 上下文, 进攻, 回营 = _战斗链(monkeypatch, [], [])
    上下文._本场已确认投放数量 = 9
    上下文.英雄技能状态 = {"英雄": "已释放"}
    上下文.本场最高实时摧毁率 = 76
    上下文._本场对手基地画面 = object()

    怎么搜 = 主世界打鱼.搜索目标敌人任务

    def 搜到结算(_):
        def 执行():
            上下文._入口已进入结算 = True
            return True

        return type(怎么搜.__name__, (), {"执行": staticmethod(执行)})()

    monkeypatch.setattr(主世界打鱼, "搜索目标敌人任务", 搜到结算)
    assert 任务.执行()
    assert 上下文._本场已确认投放数量 == 0
    assert 上下文.英雄技能状态 == {}
    assert 上下文.本场最高实时摧毁率 is None
    assert 上下文._本场对手基地画面 is None
    进攻.执行下兵流程.assert_not_called()
    回营.assert_called_once()
