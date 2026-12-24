"""rc369：主世界一场打得更快——闪电同一座连着放、个数跟着账号记、战后少干等；该核对的一样不少。"""
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np
import pytest

from tests.test_rc200_air_defense_lightning import _场景
from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务
from 任务流程.基础任务框架 import 任务上下文
from 任务流程.更新主世界账号资源状态 import 更新家乡资源状态任务
from 数据库.任务数据库 import 任务数据库
from 线程.自动化机器人 import 自动化机器人


# ---------------------------------------------------------------- 闪电连放
def _放(数过=3, 每座=3, 数量=9, 漏=(), 拒=()):
    """返回 (上下文, 每次读数量之前点了几下, 吃, 日志)。``漏``：第几下点了游戏没收；``拒``：第几下护栏不让点。"""
    任务, 上下文, 落点, 吃, 日志 = _场景(每座要几发=每座)
    剩 = 任务.读取槽位显示兵量.__closure__[0].cell_contents
    剩[0] = 上下文.当前兵栏清单[0]["数量"] = 数量
    if 数过:
        上下文._每座防空要几个 = {"几个": 数过, "场": 0}
    原点击, 原读数 = 上下文.点击, 任务.读取槽位显示兵量
    次, 攒, 批 = [0], [0], []

    def 点击(x, y, **参数):
        if y >= 490:
            return True
        次[0] += 1
        if 次[0] in 拒:
            return False
        攒[0] += 1
        return True if 次[0] in 漏 else 原点击(x, y, **参数)

    def 读数(*参数, **关键字):
        if 攒[0]:
            批.append(攒[0])
        攒[0] = 0
        return 原读数(*参数, **关键字)

    上下文.点击, 任务.读取槽位显示兵量 = 点击, 读数
    任务.执行已识别闪电法术(上下文, 最长秒数=600)
    return 上下文, 批, 吃, 日志


def test_数过以后同一座连着放_第一发仍单独看():
    _, 批, 吃, 日志 = _放()
    assert 批 == [1, 2, 3, 3]                       # 以前读 9 次数量，现在 4 次
    assert sorted(吃.values()) == [0, 3, 3, 3]
    assert any("9/9个" in 文 for 文 in 日志)


def test_没数过时照旧一个一个看():
    _, 批, _, _ = _放(数过=None, 数量=3)
    assert 批 == [1, 1, 1]


def test_连放时有一发没出去_按真少的记并改回一个一个看():
    _, 批, 吃, _ = _放(漏={3})
    assert 批[:2] == [1, 2] and set(批[2:]) == {1}
    assert sum(吃.values()) == 9 and max(吃.values()) == 3      # 少的那发补上了，也没有多放


def test_连放途中护栏不让点就停手():
    _, 批, 吃, _ = _放(拒={5})
    assert 批[:3] == [1, 2, 1]
    assert sum(吃.values()) == 9


def _存库(tmp_path):
    return 任务数据库(str(tmp_path / "号.db"))


def test_重开程序后接着用这个号数过的个数(tmp_path):
    库 = _存库(tmp_path)
    任务, 上下文, _, _, _ = _场景(每座要几发=3)
    上下文.数据库 = 库
    任务.执行已识别闪电法术(上下文, 最长秒数=600)
    assert 上下文._每座防空要几个["几个"] == 3
    新任务, 新上下文, _, _, _ = _场景(每座要几发=3)
    新上下文.数据库 = 库
    新任务._准备防空目标(新上下文, "左上")
    assert 新上下文._每座防空要几个["几个"] == 3
    另一个号任务, 另一个号, _, _, _ = _场景(每座要几发=3)
    另一个号.数据库 = 任务数据库(str(tmp_path / "另一个.db"))
    另一个号任务._准备防空目标(另一个号, "左上")
    assert 另一个号._每座防空要几个 is None


@pytest.mark.parametrize("存的", [
    {"几个": 3, "时间": 0}, {"几个": 0, "时间": None}, {"几个": 99, "时间": None}, {"几个": "坏"}, [1], None,
])
def test_存的个数太旧或坏了就重新数(tmp_path, 存的):
    if isinstance(存的, dict) and "时间" in 存的 and 存的["时间"] is None:
        存的 = {**存的, "时间": time.time()}
    库 = _存库(tmp_path)
    库.更新状态("每座防空要几个", 存的)
    任务, 上下文, _, _, _ = _场景(每座要几发=3)
    上下文.数据库 = 库
    任务._准备防空目标(上下文, "左上")
    assert 上下文._每座防空要几个 is None


def test_没打掉时作废的个数重开后也不会捡回来(tmp_path):
    库 = _存库(tmp_path)
    任务, 上下文, _, _, _ = _场景(每座要几发=3)
    上下文.数据库 = 库
    任务._记一座要几个(上下文, 3)
    任务._记一座要几个(上下文, None)
    del 上下文._每座防空要几个
    任务._接上回数的(上下文)
    assert 上下文._每座防空要几个 is None


# ---------------------------------------------------------------- 没带的法术
def _法术场景(药水们, 图里有=()):
    任务, 上下文, _, _, _ = _场景(每座要几发=3)
    任务.模板识别 = SimpleNamespace(执行匹配=lambda _图, 模板, **_k: (模板 in 图里有, (0, 0), None))
    上下文.当前兵栏清单 = [{"名称": 名, "类别": "药水"} for 名 in 药水们]
    试过 = []
    任务.下法术 = lambda _上, 模板, *_a, **_k: 试过.append(模板) or False
    上下文._闪电已提前处理 = True
    任务.执行其他法术流程(上下文)
    return set(试过)


def test_没带的法术不再一种一种找():
    assert _法术场景(["法术_闪电法术", "法术_冰冻法术"]) == set()


def test_带了的和图里看得到的照旧放():
    assert _法术场景(["法术_闪电法术", "法术_地震法术"]) == {"法术_地震法术.bmp"}
    assert _法术场景(["法术_闪电法术"], 图里有={"法术_骷髅法术.bmp"}) == {"法术_骷髅法术.bmp"}


def test_有药水没认清时一种都不跳过():
    assert len(_法术场景(["法术_闪电法术", "未知"])) == 7


# ---------------------------------------------------------------- 换对手、开打前
def test_找到对手后算上已经用掉的时间():
    任务 = 搜索目标敌人任务.__new__(搜索目标敌人任务)
    with patch("任务流程.主世界打鱼.搜索敌人.time.monotonic", return_value=100.0):
        for 确认时刻, 该等 in ((None, 500), (98.5, 0), (99.25, 250), (99.9, 500)):
            任务._搜索页确认时间 = 确认时刻
            assert 任务._开打前还要等毫秒() == 该等


def test_换对手第一张用刚截的_第二张仍重新截():
    画面 = np.zeros((600, 800, 3), dtype=np.uint8)
    cv2.rectangle(画面, (665, 390), (792, 464), (0, 180, 245), -1)
    取图 = Mock(return_value=画面)
    页面 = iter(("战斗结算", "断线弹窗"))
    上下文 = SimpleNamespace(
        op=SimpleNamespace(获取屏幕图像cv=取图),
        _获取点击页面识别器=lambda: SimpleNamespace(识别=lambda *_a, **_k: SimpleNamespace(页面=next(页面))),
        获取模板识别器=lambda: None, 点击已确认安全按钮=Mock(return_value=True),
        脚本延时=Mock(), 置脚本状态=Mock(),
    )
    assert not 任务上下文.点击已确认搜索按钮(上下文, 728, 427)      # 第二张看到弹窗就不点
    assert [次.kwargs["强制刷新"] for 次 in 取图.call_args_list] == [False, True]
    上下文.脚本延时.assert_called_once_with(350)
    上下文.点击已确认安全按钮.assert_not_called()


# ---------------------------------------------------------------- 战后
def _歇(过了, 设置秒=3):
    机器人 = 自动化机器人.__new__(自动化机器人)
    上下文 = SimpleNamespace(设置=SimpleNamespace(战后稳定暂停秒=设置秒))
    if 过了 is not None:
        上下文._回营确认时刻 = 1000.0 - 过了
    with patch("线程.自动化机器人.time.monotonic", return_value=1000.0):
        歇 = 机器人._战后还要歇几秒(上下文)
    assert 上下文._回营确认时刻 is None              # 只算一次，不会带到下一场
    return 歇


def test_战后歇多久从确认回营算起():
    assert _歇(0.5) == 2.5
    assert _歇(2.05) == 1.0 and _歇(8) == 1.0       # 至少静置 1 秒
    assert _歇(None) == 3.0 and _歇(31) == 3.0      # 没有这次的时刻就照设置
    assert _歇(4, 设置秒=10) == 6.0
    assert _歇(1, 设置秒="0") == 0.0                # 用户设成不歇就不歇


def _资源条(数字):
    图 = np.zeros((140, 180, 3), dtype=np.uint8)
    for 行, 值 in enumerate(数字):
        cv2.putText(图, str(值), (10, 36 + 42 * 行), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
    return 图


def _等数字(画面们, 刚回营=True):
    等, 说, 队 = [], [], iter(画面们)
    上下文 = SimpleNamespace(
        op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: next(队)),
        脚本延时=等.append, 置脚本状态=说.append, _刚回营读资源=刚回营,
    )
    更新家乡资源状态任务._等资源数字停住(上下文)
    assert 上下文._刚回营读资源 is False
    return 等, 说


def test_资源数字停住才读():
    停 = _资源条((7800300, 16398472, 260000))
    assert _等数字([停, 停]) == ([300], [])
    跳 = [_资源条((7800000 + 111 * i, 16398472, 260000)) for i in range(3)]
    等, 说 = _等数字([*跳, 停, 停])
    assert 等 == [300] * 4 and not 说
    等, 说 = _等数字([_资源条((7800000 + 111 * i, 16398472, 260000)) for i in range(6)])
    assert len(等) == 6 and "一直在变" in 说[0]


def test_不是刚打完回来照旧等():
    等, _ = _等数字([], 刚回营=False)
    assert len(等) == 1 and 500 <= 等[0] <= 1000
    等, _ = _等数字([None])                         # 截不到图也照旧等
    assert len(等) == 1 and 500 <= 等[0] <= 1000


def test_回营确认时才记时刻():
    from 任务流程.主世界打鱼.等待战斗结束并回营 import 等待战斗结束并回营任务

    任务 = 等待战斗结束并回营任务.__new__(等待战斗结束并回营任务)
    页面们 = iter(["战斗结算", "主世界主页", "主世界主页"])
    上下文 = SimpleNamespace(
        op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: np.zeros((600, 800, 3), np.uint8)),
        _获取点击页面识别器=lambda: SimpleNamespace(
            识别=lambda *_a, **_k: SimpleNamespace(页面=next(页面们), 可信度=0.96, 世界="主世界", 依据=("新版战斗入口0.98", "主世界资源栏0.94"))),
        脚本延时=Mock(), 置脚本状态=Mock(), 停止事件=threading.Event(),
    )
    前 = time.monotonic()
    assert 任务.等待主界面就绪(上下文)
    assert 前 <= 上下文._回营确认时刻 <= time.monotonic()
