"""rc292：新手号自动用背包里的研究药水、建筑工人药水（12/18 21:45 实机画面）。"""
import time
from pathlib import Path
from types import SimpleNamespace as NS

import cv2
import pytest

from 任务流程.基础任务框架 import 任务上下文
from 任务流程.日常 import 日常公共, 面板工具
from 任务流程.日常 import 魔法物品 as 药
from 任务流程.日常.战斗糕点 import _读文字
from 数据库.任务数据库 import 任务数据库
from 模块 import 托管决策脑, 账号模式

夹具 = Path(__file__).parent / "fixtures" / "rc292"
图 = {名: cv2.imread(str(夹具 / f"{名}.png")) for 名 in
     ("背包", "研究药水窗", "加速研究确认窗", "背包_研究药水生效中", "工人药水窗", "加速工人确认窗")}


@pytest.fixture(scope="module")
def 字():
    ctx = 任务上下文.__new__(任务上下文)
    return {名: _读文字(ctx, 画, 药.全屏) for 名, 画 in 图.items()}


def test_认得出两种药水_别的瓶子和空瓶不算():
    assert abs(药.找药水(图["背包"], "研究药水")[0] - 601) <= 4
    assert abs(药.找药水(图["背包"], "建筑工人药水")[0] - 301) <= 4
    空 = 图["背包"].copy()
    空[180:260, 560:640] = cv2.cvtColor(cv2.cvtColor(空[180:260, 560:640], cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
    assert 药.找药水(空, "研究药水") is None
    assert 药.找药水(图["研究药水窗"], "研究药水") is None


def test_只给使用按钮_绝不是出售(字):
    for 窗, 名, 别 in (("研究药水窗", "研究药水", "建筑工人药水"), ("工人药水窗", "建筑工人药水", "研究药水")):
        x, y = 药.使用按钮(字[窗], 名)
        assert x > 480 and 470 <= y <= 515                # 「出售」在 x≈260
        assert 药.使用按钮(字[窗], 别) is None
    坏 = [(("出售" if 文 == "使用" else 文), 点) for 文, 点 in 字["研究药水窗"]]
    assert 药.使用按钮(坏, "研究药水") is None
    assert 药.使用按钮(字["研究药水窗"] + [("宝石", (540, 480))], "研究药水") is None
    assert 药.使用按钮(字["背包"], "研究药水") is None


def test_确认窗_标题倍数颜色都对才点(字):
    assert 药.确认窗可点(图["加速研究确认窗"], 字["加速研究确认窗"], "研究药水")
    assert 药.确认窗可点(图["加速工人确认窗"], 字["加速工人确认窗"], "建筑工人药水")
    assert not 药.确认窗可点(图["加速研究确认窗"], 字["加速研究确认窗"], "建筑工人药水")
    左, 上, 右, 下 = 药.确认按钮区域
    绿 = 图["加速研究确认窗"].copy()
    绿[上:下, 左:右] = (60, 200, 90)                      # 绿按钮 = 花宝石
    assert not 药.确认窗可点(绿, 字["加速研究确认窗"], "研究药水")


def test_生效中看倒计时(字):
    assert 药.生效中(字["背包_研究药水生效中"], (601, 213))
    assert not 药.生效中(字["背包_研究药水生效中"], (301, 213))
    assert not 药.生效中(字["背包"], (601, 213))


def _账本(剩时):
    return {"进行中项目": {"a": {"世界": "主世界", "类别": "实验室", "名称": "飞龙",
                             "预计完成时间戳": time.time() + 剩时 * 3600}}}


def _工人(空闲=0, 总=5, 前=60):
    return {"空闲工人": 空闲, "工人总数": 总, "更新时间": time.time() - 前}


def test_什么时候用():
    assert 药.该用的药水(_工人(), _账本(74)) == ["研究药水", "建筑工人药水"]
    assert 药.该用的药水(_工人(空闲=1), _账本(5)) == []        # 有空工人先派活；研究快好了不浪费
    assert 药.该用的药水(_工人(前=3600), {}) == []             # 工人数是一小时前读的，不算数
    assert 药.该用的药水(None, None) == []


class 假机(任务上下文):
    def __init__(self, 库, 模式=账号模式.新手号, 坏=""):
        self.数据库, self._模式, self.坏 = 库, 模式, 坏
        self.页, self.点过, self.日志 = "主页", [], []
        self.op = NS(获取屏幕图像cv=lambda *a, **k: 图.get(self.页, 图["背包"]), _原始截图缓存=None)

    def 置脚本状态(self, 文, *a, **k):
        self.日志.append(文)

    def 脚本延时(self, *a, **k):
        pass

    def 点击已确认安全按钮(self, x, y, **k):
        self.点过.append((self.页, x, y))
        assert not (self.页 in ("研究药水窗", "工人药水窗") and x < 430), "点到出售那边了"
        if self.页 == "主页" and (x, y) == 药.背包坐标:
            self.页 = "背包"
        elif self.页 == "背包" and abs(x - 601) < 20:
            self.页 = self.坏 or "研究药水窗"
        elif self.页 == "研究药水窗":
            self.页 = "加速研究确认窗"
        elif self.页 == "加速研究确认窗":
            self.页 = "背包_研究药水生效中"
        elif self.页.startswith("背包") and abs(x - 301) < 20:
            self.页 = "别的"
        return True


假机.账号模式 = property(lambda self: self._模式)      # 类体里写会盖掉上面导入的模块名


@pytest.fixture
def 库(tmp_path, monkeypatch):
    monkeypatch.setattr(药, "_是主世界主页", lambda c, i: c.页 == "主页")
    monkeypatch.setattr(面板工具, "关到主页", lambda c, **k: setattr(c, "页", "主页") or True)
    monkeypatch.setattr(托管决策脑, "读取档案", lambda 根=None: _账本(74))
    return 任务数据库(str(tmp_path / "t.db"))


def _等多久(库):
    return 日常公共.读取任务记录(库, 药.任务键)["下次检查时间"] - time.time()


def test_实机流程_用掉一瓶研究药水(库, monkeypatch):
    库.更新状态("工人状态", _工人(空闲=1))
    机 = 假机(库)
    assert 药.用加速药水(机) is True
    assert [页 for 页, *_ in 机.点过] == ["主页", "背包", "研究药水窗", "加速研究确认窗"]
    assert "研究药水用了" in 机.日志[-1] and 机.页 == "主页"
    assert 3600 < _等多久(库) <= 3900


def test_已经在生效就不再用(库):
    库.更新状态("工人状态", _工人(空闲=1))
    机 = 假机(库)
    机.op.获取屏幕图像cv = lambda *a, **k: 图["背包_研究药水生效中"]
    assert 药.用加速药水(机) is True
    assert len(机.点过) == 1 and "生效中" in 机.日志[-1]


def test_开错窗口马上停下(库):
    库.更新状态("工人状态", _工人(空闲=1))
    机 = 假机(库, 坏="工人药水窗")
    assert 药.用加速药水(机) is False
    assert [页 for 页, *_ in 机.点过] == ["主页", "背包"] and "没认清" in 机.日志[-1]


def test_大号不自动用(库):
    机 = 假机(库, 模式=账号模式.大号)
    assert 药.用加速药水(机) is True
    assert 机.点过 == [] and _等多久(库) > 23 * 3600
