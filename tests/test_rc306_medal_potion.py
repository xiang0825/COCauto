"""rc306：突袭奖章换研究药水；战后顺便看实验室空没空。截图是 12/19 05:55 实机。"""
import time
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from 任务流程.建筑升级.更新工人状态 import 更新工人状态任务
from 任务流程.日常 import 奖章换药水 as 换, 日常公共, 每日领取, 面板工具
from 数据库.任务数据库 import 任务数据库
from 模块 import 账号模式

夹具 = Path(__file__).parent / "fixtures" / "rc306"


@pytest.fixture(scope="module")
def 引擎():
    from 模块.检测.OCR识别器.rapidocr_onnxruntime import RapidOCR

    return RapidOCR()


@pytest.fixture(scope="module")
def 读(引擎):
    from 任务流程.日常.战斗糕点 import _读文字

    ctx = NS(获取OCR引擎=lambda: 引擎, op=NS(_原始截图缓存=None))

    @lru_cache(maxsize=None)      # 同一张图只识别一次，翻页的测试才跑得快
    def 看(名):
        图 = cv2.imdecode(np.fromfile(夹具 / f"{名}.jpg", np.uint8), 1)
        return 图, _读文字(ctx, 图, (0, 0, 800, 600))

    return 看


def test_认得奖章栏_宝石栏绝不算(读):
    assert 换.是奖章栏(读("奖章栏_第一页")[1]) and 换.是奖章栏(读("奖章栏_研究药水")[1])
    assert not 换.是奖章栏(读("宝石栏")[1])


def test_读余额_刷新时间_还能换几瓶(读):
    _, 字 = 读("奖章栏_研究药水")
    assert 换.余额(字) == 628 and 换.距刷新秒(字) == 3 * 86400 + 10 * 3600 + 8 * 60
    点, 还能换 = 换.找货(字, "研究药水")
    assert 还能换 == 3 and abs(点[0] - 462) <= 4 and abs(点[1] - 491) <= 4
    assert 换.找货(读("奖章栏_第一页")[1], "研究药水") is None


def test_购买窗名字价格图标都对才给价(读):
    图, 字 = 读("购买窗_研究药水")
    assert 换.确认窗价格(图, 字, "研究药水") == 200
    assert 换.确认窗价格(图, 字, "战宠药水") is None
    宝石 = 图.copy()
    宝石[355:405, 408:452] = (40, 200, 120)          # 图标换成绿色宝石
    assert 换.确认窗价格(宝石, 字, "研究药水") is None
    assert 换.确认窗价格(图, [*字, ("US$4.99", (400, 300))], "研究药水") is None
    图2, 字2 = 读("奖章栏_研究药水")
    assert 换.确认窗价格(图2, 字2, "研究药水") is None


class 假店:
    """只模拟：栏、翻页、点货、确认、关窗。"""

    def __init__(self, 读, 奖章=628, 剩=3, 扣=200):
        self.读, self.奖章, self.剩, self.扣, self.页, self.窗, self.点过 = 读, 奖章, 剩, 扣, "宝石栏", False, []

    def 看(self, _ctx=None):
        图, 字 = self.读("购买窗_研究药水" if self.窗 else self.页)
        字 = [(str(self.奖章) if 文 == "628" else f"{self.剩}/3" if 文 == "3/3" else 文, 点) for 文, 点 in 字]
        return 图, 字

    def 点击已确认安全按钮(self, x, y, **_k):
        self.点过.append((x, y))
        if self.窗:
            if (x, y) == 换.确认按钮坐标:
                self.奖章, self.剩 = self.奖章 - self.扣, self.剩 - 1
            self.窗 = False
        elif x < 220:
            self.页 = "奖章栏_第一页"
        elif abs(x - 462) <= 5 and abs(y - 491) <= 5:
            self.窗 = True
        return True

    def 滑动(self, *_a):
        self.页 = "奖章栏_研究药水"


def _跑(店, tmp_path, monkeypatch, 模式=账号模式.新手号):
    库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    ctx = NS(数据库=库, 账号模式=模式, 置脚本状态=Mock(), 脚本延时=lambda *_: None,
             点击已确认安全按钮=店.点击已确认安全按钮, 鼠标=NS(_设备=店))
    monkeypatch.setattr(面板工具, "打开入口", lambda *a: True)
    monkeypatch.setattr(面板工具, "读页面", 店.看)
    monkeypatch.setattr(面板工具, "关到主页", lambda *a, **k: None)
    return 换.换药水(ctx), 日常公共.读取任务记录(库, 换.任务键), 日常公共.读取任务记录(库, "magic_potions"), ctx


def test_六百多奖章换满三瓶_换完马上去用(读, tmp_path, monkeypatch):
    店 = 假店(读)
    成, 记录, 药水, _ = _跑(店, tmp_path, monkeypatch)
    assert 成 and 店.奖章 == 28 and 店.剩 == 0
    assert 记录["上次"].startswith("换了 3 瓶研究药水") and 药水["下次检查时间"] == 0
    assert 记录["下次检查时间"] - time.time() <= 24 * 3600 + 5


def test_奖章不够就不点确认(读, tmp_path, monkeypatch):
    店 = 假店(读, 奖章=150)
    成, 记录, _, _ = _跑(店, tmp_path, monkeypatch)
    assert 成 and 店.奖章 == 150 and 换.确认按钮坐标 not in 店.点过 and "不够" in 记录["上次"]


def test_本周换完就等(读, tmp_path, monkeypatch):
    店 = 假店(读, 剩=0)
    成, 记录, _, _ = _跑(店, tmp_path, monkeypatch)
    assert 成 and 换.确认按钮坐标 not in 店.点过 and "换满" in 记录["上次"]


def test_扣的奖章对不上就停(读, tmp_path, monkeypatch):
    店 = 假店(读, 扣=0)
    成, 记录, _, ctx = _跑(店, tmp_path, monkeypatch)
    assert 成 is False and not 记录 and 店.点过.count(换.确认按钮坐标) == 1


def test_大号不动(读, tmp_path, monkeypatch):
    店 = 假店(读)
    assert _跑(店, tmp_path, monkeypatch, 账号模式.大号)[0] is True and not 店.点过


class 两种药水的店(假店):
    """研究药水旁边就是战宠药水：各有各的剩余次数，购买窗写的是点的那一种。"""

    def __init__(self, 读, 奖章, 研究剩, 战宠剩):
        super().__init__(读, 奖章, 研究剩)
        self.战宠剩, self.买 = 战宠剩, "研究药水"

    def 看(self, _ctx=None):
        图, 字 = self.读("购买窗_研究药水" if self.窗 else self.页)
        出 = []
        for 文, (x, y) in 字:
            if 文 == "628":
                文 = str(self.奖章)
            elif 文 == "3/3" and abs(x - 462) <= 30:
                文 = f"{self.剩}/3"
            elif 文 == "3/3" and abs(x - 620) <= 30:
                文 = f"{self.战宠剩}/3"
            elif self.窗:
                文 = 文.replace("研究药水", self.买)
            出.append((文, (x, y)))
        return 图, 出

    def 点击已确认安全按钮(self, x, y, **_k):
        if not self.窗 and x >= 220 and abs(y - 491) <= 8:
            self.买 = "战宠药水" if abs(x - 620) <= 8 else "研究药水"
            self.点过.append((x, y))
            self.窗 = True
            return True
        if self.窗 and (x, y) == 换.确认按钮坐标 and self.买 == "战宠药水":
            self.点过.append((x, y))
            self.奖章, self.战宠剩, self.窗 = self.奖章 - 200, self.战宠剩 - 1, False
            return True
        return super().点击已确认安全按钮(x, y)


@pytest.mark.parametrize("奖章, 研究剩, 还要升, 期望", [
    (1433, 0, True, (1033, 1)),       # 12/22 实机：研究换满了，扣掉援军 400 和下周 600，还能换 2 瓶
    (1433, 0, False, (1433, 3)),      # 战宠都满级了就不换
    (1150, 0, True, (1150, 3)),       # 换了就不够下周 3 瓶研究药水
    (1700, 3, True, (1100, 3)),       # 先换研究；剩 1100，再换就动到预留
])
def test_研究换满还有多才换战宠药水(读, tmp_path, monkeypatch, 奖章, 研究剩, 还要升, 期望):
    店 = 两种药水的店(读, 奖章, 研究剩, 3)
    monkeypatch.setattr(换, "_战宠还要升", lambda: 还要升)
    库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    ctx = NS(数据库=库, 账号模式=账号模式.新手号, 置脚本状态=Mock(), 脚本延时=lambda *_: None, 设置=NS(突袭奖章援军预留=400),
             点击已确认安全按钮=店.点击已确认安全按钮, 鼠标=NS(_设备=店))
    monkeypatch.setattr(面板工具, "打开入口", lambda *a: True)
    monkeypatch.setattr(面板工具, "读页面", 店.看)
    monkeypatch.setattr(面板工具, "关到主页", lambda *a, **k: None)
    assert 换.换药水(ctx)
    assert (店.奖章, 店.战宠剩) == 期望


# ---------- 实验室提前空 ----------

def _项(文, x=56):
    return [[x - 40, 10], [x + 40, 10], [x + 40, 30], [x - 40, 30]], 文, 0.9


@pytest.mark.parametrize("项们, 期望", [
    ([_项("0/50/1")], (0, 1)), ([_项("1/51/1")], (1, 1)), ([_项("1/1", 90), _项("0/5", 20)], (1, 1)),
    ([_项("0/5")], None), ([_项("0/50/7")], None), ([_项("西"), _项("0/50/1")], None), ([], None),
])
def test_右下角第二个数是实验室(项们, 期望):
    assert 更新工人状态任务.解析实验室计数(项们) == 期望


def test_实机主页读得出实验室在忙(引擎):
    from 任务流程.世界跳转.新版界面坐标 import 新版工人计数OCR区域 as 区

    图 = cv2.imdecode(np.fromfile(夹具 / "主页_工人和实验室.jpg", np.uint8), 1)
    果, _ = 引擎(图[区[1]:区[3], 区[0]:区[2]])
    assert 更新工人状态任务.解析工人计数(果, 区[0], None, 取最左=True) == (0, 5)
    assert 更新工人状态任务.解析实验室计数(果) == (0, 1)


def test_账本说在研究_右下角空了就去接下一项(tmp_path):
    from 任务流程.日常.保持不闲 import 保持不闲任务
    from 模块 import 托管巡检日志

    库 = 任务数据库(文件路径=str(tmp_path / "t.db"))
    ctx = NS(数据库=库, 设置=库.获取设置(), _托管巡检根目录=tmp_path, 置脚本状态=Mock())
    任务 = 保持不闲任务(ctx)

    def 工人(实验室):
        库.更新状态("工人状态", {"空闲工人": 0, "工人总数": 5, "实验室空闲": 实验室, "实验室总数": 1, "更新时间": time.time()})

    工人(1)
    assert 任务._实验室提前空了() is False             # 账本没说在研究
    托管巡检日志.记录实验室研究中(剩余秒=72000, 根目录=tmp_path)
    assert 任务._实验室提前空了() is True
    工人(0)
    assert 任务._实验室提前空了() is False
    工人(1)
    ctx._上次查研究段 = time.time() - 60               # 刚看过、还说在忙：半小时内不再叫
    assert 任务._实验室提前空了() is False


def test_那一行停在靠下的位置也认得(读):
    _, 字 = 读("奖章栏_研究药水")
    下移 = [(文, (x, y + 44)) for 文, (x, y) in 字]
    点, 还能换 = 换.找货(下移, "研究药水")
    assert 还能换 == 3 and 点[1] <= 545


def test_一次翻不到一整行(读):
    (_, 起), (_, 终), _ = 换.翻页
    assert 起 - 终 <= 200                       # 一行 256；手指拖 308 实机走 243~257，忙的时候更远


def test_滑不动了就停_两小时后再看(读, tmp_path, monkeypatch):
    店 = 假店(读)
    店.滑动 = lambda *a: None                    # 一直停在第一页
    成, 记录, _, _ = _跑(店, tmp_path, monkeypatch)
    assert 成 and "没翻到" in 记录["上次"] and 7000 < 记录["下次检查时间"] - time.time() <= 7200


def test_价格读成两百带个点也认(引擎):
    from 任务流程.日常.战斗糕点 import _读文字

    图 = cv2.imdecode(np.fromfile(夹具.parent / "rc307" / "购买窗_价格带点.jpg", np.uint8), 1)
    字 = _读文字(NS(获取OCR引擎=lambda: 引擎, op=NS(_原始截图缓存=None)), 图, (0, 0, 800, 600))
    assert 换.确认窗价格(图, 字, "研究药水") == 200
    带点 = [("200." if 文.startswith("200") and 360 <= y <= 396 and x < 420 else 文, (x, y)) for 文, (x, y) in 字]
    assert 换.确认窗价格(图, 带点, "研究药水") == 200


class 购买后错位的店(假店):
    def __init__(self, 读):
        super().__init__(读)
        self.回顶次数 = 0

    def 点击已确认安全按钮(self, x, y, **kw):
        购买前 = self.剩
        super().点击已确认安全按钮(x, y, **kw)
        if self.剩 < 购买前:
            self.页 = "下方"
        return True

    def 看(self, _ctx=None):
        if self.页 == "下方":
            return None, [("每周精选", (400, 60)), ("战宠药水", (400, 220)), (str(self.奖章), (130, 540))]
        return super().看(_ctx)

    def 滑动(self, 起, 终, 时长):
        if 起[1] < 终[1]:
            self.回顶次数 += 1
            self.页 = "奖章栏_第一页"
        elif self.页 != "下方":
            self.页 = "奖章栏_研究药水"


def test_买完列表跳到下方仍能换第三瓶(读, tmp_path, monkeypatch):
    店 = 购买后错位的店(读)
    成, _, 药水, _ = _跑(店, tmp_path, monkeypatch)
    assert 成 and 店.奖章 == 28 and 店.剩 == 0 and 店.回顶次数 >= 2
    assert 店.点过.count(换.确认按钮坐标) == 3 and 药水["下次检查时间"] == 0


def test_只买到一瓶也唤醒用药(读, tmp_path, monkeypatch):
    店 = 购买后错位的店(读)
    原滑动 = 店.滑动
    店.滑动 = lambda *a: 原滑动(*a) if 店.剩 == 3 else None
    成, 记录, 药水, _ = _跑(店, tmp_path, monkeypatch)
    assert 成 and 店.剩 == 2 and 药水["下次检查时间"] == 0
    assert "换了 1 瓶" in 记录["上次"]


@pytest.mark.parametrize("页面", ["宝石栏", "奖章栏_第一页", "奖章栏_研究药水", "购买窗_研究药水"])
def test_T11_商人实拍不能当白银轨或免费确认页(读, 页面):
    from 任务流程.日常.战令免费奖励 import 查找战令安全免费领取按钮

    图, 字 = 读(页面)
    assert 字
    assert not 查找战令安全免费领取按钮(图, 字)
    assert 每日领取.免费货品(字) is None
