"""rc289：铸造活动左边两张订单从没交过；符石不够时用空档打仗攒；镜头偏在边上不再判「没拉远」。"""
import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import cv2
import pytest

from 任务流程.主世界打鱼 import 排位状态
from 任务流程.基础任务框架 import 任务上下文
from 任务流程.日常 import 日常公共, 面板工具
from 任务流程.日常 import 每日领取 as 日
from 任务流程.日常.战斗糕点 import _读文字
from 数据库.任务数据库 import 任务数据库
from 模块 import 战斗奖励选择 as 奖
from 线程.自动化机器人 import 自动化机器人

夹具 = Path(__file__).parent / "fixtures" / "rc289"
图 = {名: cv2.imread(str(夹具 / f"{名}.png")) for 名 in
     ("铸造订单_材料全满只缺符石", "主页_镜头偏在最上边", "主页_拖回以后", "主页_选中英雄殿堂")}


@pytest.fixture
def 库(tmp_path):
    return 任务数据库(str(tmp_path / "t.db"))


@pytest.fixture(scope="module")
def 订单字():
    ctx = 任务上下文.__new__(任务上下文)
    ctx.op = NS(_原始截图缓存=None)
    return _读文字(ctx, 图["铸造订单_材料全满只缺符石"], 日.全屏)


def test_实机订单页_左边两张也能交(订单字):
    画 = 图["铸造订单_材料全满只缺符石"]
    订单 = 日.可交订单(画, 订单字)
    assert len(订单) == 2 and all(x < 412 for x, _ in 订单)       # 旁边的积分 184、224 不再算进按钮
    assert 日.读符石(画, 订单字) == (47, 70)
    assert 日.铸造积分(订单字) == 5528


def test_刷新要宝石的格子不点():
    区 = 日.免费订单按钮区["右下"]
    assert 日.找铸造按钮([("刷新", (533, 435)), ("25", (597, 432))], 区) is None
    assert 日.找铸造按钮([("铸道", (533, 435))], 区) == (533, 435)       # OCR 常把「造」读成「道」


def test_符石够了_铸造活动马上再看(库):
    日.记符石(库, 47, 70)
    日常公共.写入任务记录(库, "craft_event", {"下次检查时间": time.time() + 7200})
    日.记符石(库, 60)
    assert 日常公共.读取任务记录(库, "craft_event")["下次检查时间"] > time.time()
    日.记符石(库, 107)
    记录 = 日常公共.读取任务记录(库, "craft_event")
    assert 记录["马上做"] and 记录["下次检查时间"] == 0
    assert 日常公共.读取任务记录(库, 日.符石键)["要"] == 70


def test_还缺符石_活动结束或攒够就停(库, monkeypatch):
    monkeypatch.setattr(日, "铸造活动进行中", lambda: True)
    assert not 日.还缺符石(库)                    # 没看过订单页，先不打
    日.记符石(库, 47, 70)
    assert 日.还缺符石(库)
    日.记符石(库, 日.符石目标, 0)
    assert not 日.还缺符石(库)
    日.记符石(库, 47, 70)
    monkeypatch.setattr(日, "铸造活动进行中", lambda: False)
    assert not 日.还缺符石(库)


def test_战斗里选到符石会记下来(库):
    ctx = 任务上下文.__new__(任务上下文)
    ctx.数据库 = 库
    ctx._记下拿到的符石(奖.奖励卡片(2, 561, "符石", 67, "材料", 0, 250))
    assert 日常公共.读取任务记录(库, 日.符石键)["有"] == 67
    ctx._记下拿到的符石(奖.奖励卡片(0, 242, "木材", 299, "材料", 850, 1000))
    assert 日常公共.读取任务记录(库, 日.符石键)["有"] == 67


# ---------------------------------------------------------------- 空档打仗
@pytest.fixture
def 机(库, monkeypatch):
    机 = 自动化机器人.__new__(自动化机器人)
    机.数据库 = 库
    monkeypatch.setattr(自动化机器人, "设置", NS(是否自动铸造活动=True), raising=False)
    monkeypatch.setattr(日, "铸造活动进行中", lambda: True)
    机._进入并确认主世界 = 机._断线时恢复游戏连接 = 机._清理残留英雄升级详情 = Mock(return_value=True)
    机.给 = 0
    ctx = NS(日志=[], _拿星模式=False)
    ctx.置脚本状态 = ctx.日志.append
    机.场 = []

    def 打(c):
        机.场.append(c._拿星模式)
        if 机.给:
            日.记符石(库, 日常公共.读取任务记录(库, 日.符石键)["有"] + 机.给)
        return NS(执行=lambda: True)

    monkeypatch.setattr("线程.自动化机器人.主世界打鱼任务", 打)
    机.ctx = ctx
    日.记符石(库, 47, 70)
    return 机


def test_空档用拿星打法打_打完还原(机):
    机.给 = 60
    assert 机._空档打仗攒符石(机.ctx, None) is True
    assert 机.场 == [True] and 机.ctx._拿星模式 is False
    assert "47 → 107" in 机.ctx.日志[-1]


def test_攒够就不再打(机):
    日.记符石(机.数据库, 日.符石目标)
    assert 机._空档打仗攒符石(机.ctx, None) is False and 机.场 == []


def test_连着拿不到就歇两小时(机):
    for _ in range(机.空档没拿到上限 + 3):
        机._空档打仗攒符石(机.ctx, None)
    assert len(机.场) == 机.空档没拿到上限
    assert any("歇 2 小时" in 文 for 文 in 机.ctx.日志)


def test_关了铸造活动开关就不打(机, monkeypatch):
    monkeypatch.setattr(自动化机器人, "设置", NS(是否自动铸造活动=False), raising=False)
    assert 机._空档打仗攒符石(机.ctx, None) is False and 机.场 == []


# ---------------------------------------------------------------- 镜头偏在地图边上
class 镜头(任务上下文):
    def __init__(self, 画="主页_镜头偏在最上边", 拖得动=True, 页面="主世界主页"):
        self.画, self.拖得动, self.拖过, self.日志 = 画, 拖得动, [], []
        self.停止事件 = threading.Event()
        self.op = NS(获取屏幕图像cv=lambda *a, **k: 图[self.画], _原始截图缓存=None)
        self.鼠标 = NS(_设备=NS(滑动=self._滑))
        self.设备 = NS(游戏内拉远视距=lambda **k: True)
        self._页面 = 页面

    def _滑(self, 起, 终, 毫秒):
        self.拖过.append((起, 终))
        if self.拖得动:
            self.画 = "主页_拖回以后"

    def 置脚本状态(self, 文, *a, **k):
        self.日志.append(文)

    def 脚本延时(self, *a, **k):
        pass

    def 识别点击画面(self, 强制=False):
        return NS(页面=self._页面, 可信度=0.86)


def test_镜头偏在最上边_拖回来就认出已最远():
    ctx = 镜头()
    assert ctx.游戏内拉远视距(次数=5) is True
    (起, 终), = ctx.拖过
    assert 终[1] < 起[1] and 终[0] > 起[0]        # 上、右地形多：手指往上、往右拖
    assert "已拖回" in ctx.日志[-1]


def test_拖不动就是触控没反应_照旧算没生效():
    ctx = 镜头(拖得动=False)
    assert ctx.游戏内拉远视距(次数=5) is False
    assert len(ctx.拖过) == 1


def test_选中了建筑或不在主页_不拖():
    ctx = 镜头("主页_选中英雄殿堂")
    assert ctx.有选中建筑(图["主页_选中英雄殿堂"]) and not ctx.有选中建筑(图["主页_镜头偏在最上边"])
    assert ctx._拖回偏开的镜头(图["主页_选中英雄殿堂"], "上=0.44 左=0.06 左下=0.01 右=0.45") is None
    ctx = 镜头(页面="未知")
    assert ctx._拖回偏开的镜头(图["主页_镜头偏在最上边"], "上=0.44 左=0.06 左下=0.01 右=0.45") is None
    assert ctx.拖过 == []


# ---------------------------------------------------------------- 入口在画面外
def test_推车在画面外_拖出来再点_办完拖回去(monkeypatch):
    ctx = 镜头()
    monkeypatch.setattr(ctx, "有选中建筑", lambda 画: False)
    monkeypatch.setattr(面板工具, "拉到最远", lambda c, 画: True)
    位 = iter([None, None, (180, 80), (180, 86), (180, 86)])      # 第二次是拉到最远以后再找
    点 = Mock()
    monkeypatch.setattr(面板工具, "找入口", lambda 画, 名: next(位))
    monkeypatch.setattr(面板工具, "是主世界主页", lambda c, i: True)
    monkeypatch.setattr(面板工具, "点击并等待", 点)
    assert 日._打开(ctx, "铸造推车") is True
    assert 点.call_args[0][1] == (180, 86)        # 等地图停稳才点
    assert ctx.拖过 == [日.拖图找入口[0]]
    日._拖回原位(ctx)
    (起, 终) = ctx.拖过[1]        # 按两张图量到的距离拖回去：刚才地图往右上挪了，就往左下拖
    assert 终[1] > 起[1] + 60 and 终[0] < 起[0] - 30 and ctx._入口拖过 == []


def test_选中着建筑时不拖地图(monkeypatch):
    ctx = 镜头("主页_选中英雄殿堂")
    monkeypatch.setattr(面板工具, "是主世界主页", lambda c, i: True)
    monkeypatch.setattr(面板工具, "找入口", lambda 画, 名: None)
    monkeypatch.setattr(ctx, "游戏内拉远视距", lambda **_: False, raising=False)      # 它自己会先取消选中，这里只看找入口拖不拖
    assert 日._打开(ctx, "铸造推车") is False and ctx.拖过 == []


# ---------------------------------------------------------------- 排位：快过期照打
def _排位(剩天, 场次=7, **多):
    return {"最近星数": [1, 1, 0, 0], "状态": "可进攻", "场次": 场次, "总场次": 12,
            "截止": time.time() + 剩天 * 86400, **多}


def test_排位连输两场先停_离截止不到四天照打(库):
    设置 = NS(是否自动报名排位赛=True, 是否自动打排位赛=True, 排位赛每日最多场次=12)
    assert 排位状态.熔断信息(_排位(5.5))                       # 刚开始：先停，等王回来
    assert 排位状态.熔断信息(_排位(2.8)) == ""                  # 12/18 当时的情况：还剩 5 场
    assert 排位状态.熔断信息(_排位(2.8, 熔断时间=time.time())) == ""
    日常公共.写入任务记录(库, 排位状态.任务键, _排位(2.8))
    assert 排位状态.托管有待打排位(库, 设置)[0]
    日常公共.写入任务记录(库, 排位状态.任务键, _排位(2.8, 场次=12))
    assert not 排位状态.托管有待打排位(库, 设置)[0]


def test_排位快过期时再输也不重新停下(库):
    日常公共.写入任务记录(库, 排位状态.任务键, _排位(2.8))
    ctx = NS(数据库=库, 日志=[])
    ctx.置脚本状态 = ctx.日志.append
    记录 = 排位状态.记录排位战果(ctx, 0, 40)
    assert not 记录.get("熔断时间") and not any("熔断" in 文 for 文 in ctx.日志)
    assert 排位状态.托管有待打排位(库, NS(是否自动报名排位赛=True, 是否自动打排位赛=True, 排位赛每日最多场次=12))[0]


def test_排位出战要求_按保留英雄数_快过期不等援军(库):
    from 任务流程.主世界打鱼.打开进攻页面 import 打开进攻页面任务
    from 模块.检测.OCR识别器 import 安全OCR引擎

    ctx = NS(数据库=库, 设置=NS(排位部落战保留英雄数=2), op=NS(最近截图耗时秒=0.15))
    日常公共.写入任务记录(库, 排位状态.任务键, _排位(5.5))
    assert 排位状态.出战要求(ctx) == (2, False)
    日常公共.写入任务记录(库, 排位状态.任务键, _排位(2.8))
    assert 排位状态.出战要求(ctx) == (2, True)
    assert 排位状态.出战要求(NS(数据库=None, 设置=NS())) == (4, False)      # 读不到就按最严的来

    引擎 = 安全OCR引擎()
    ctx.获取OCR引擎 = lambda: 引擎
    画 = cv2.imread(str(夹具.parent / "coc_army_config_live_ui.png"))       # 这张援军没到齐
    assert "援军" not in 打开进攻页面任务._排位就绪检查(ctx, 画, time.monotonic())
    日常公共.写入任务记录(库, 排位状态.任务键, _排位(5.5))
    assert "援军" in 打开进攻页面任务._排位就绪检查(ctx, 画, time.monotonic())
