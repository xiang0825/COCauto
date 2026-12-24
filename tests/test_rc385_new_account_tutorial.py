"""rc385：全新的号自己走新手教程（12/24 在真的新号上录的画面）。"""
import threading
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from 任务流程 import 新手引导识别 as 识别, 新手教程

夹 = Path(__file__).parent / "fixtures" / "tutorial"


def 图(名):
    if 名 == "空":
        return np.full((600, 800, 3), 90, np.uint8)
    return cv2.imdecode(np.fromfile(夹 / f"{名}.jpg", np.uint8), 1)


@pytest.mark.parametrize("名, 向, 框", [
    ("arrow_right_build", "右", (706, 480, 790, 588)),       # 建造按钮
    ("arrow_up_card", "上", (592, 66, 796, 106)),            # 加农炮那张卡
    ("arrow_down_tick", "下", (334, 168, 376, 222)),         # 绿勾
    ("arrow_gem", "左下", (362, 418, 438, 520)),             # 立即完成
    ("arrow_hold", "下", (50, 365, 124, 460)),               # 箭头里有字「按住不放」
])
def test_箭头朝哪边都认得_点在它指的东西上(名, 向, 框):
    步 = 识别.看这一步(图(名))
    assert 步["做"] == "箭头" and 步["箭"]["向"] == 向
    assert 框[0] <= 步["点"][0] <= 框[2] and 框[1] <= 步["点"][1] <= 框[3]


def test_只有对话框就点对话框_有绿按钮点按钮():
    步 = 识别.看这一步(图("talk"))
    assert 步["做"] == "对话" and 140 <= 步["点"][0] <= 350 and 190 <= 步["点"][1] <= 300
    步 = 识别.看这一步(图("talk_button"))
    assert "按钮" in 步["因"] and 395 <= 步["点"][0] <= 510 and 458 <= 步["点"][1] <= 512


@pytest.mark.parametrize("名", ["deploy_hand", "first_win"])
def test_手和结算页不当成箭头(名):
    assert 识别.看这一步(图(名)) is None


def test_两句话位置一样也分得出():
    甲, 乙 = 识别.看这一步(图("talk")), 识别.看这一步(图("talk_other"))
    甲同 = 识别.看这一步(图("talk"))
    assert 新手教程._同一步(甲, 甲同)
    assert not 新手教程._同一步(甲, {**乙, "点": 甲["点"]})


class 假上下文:
    def __init__(self, 画面, 点了以后):
        self.画面, self.点了以后, self.点过, self.话, self.钟 = 画面, 点了以后, [], [], 0.0
        self.停止事件 = threading.Event()

    def 脚本延时(self, 毫秒):
        self.钟 += 毫秒 / 1000

    def 置脚本状态(self, 话, *_):
        self.话.append(话)

    def 点击已确认安全按钮(self, x, y, **_):
        self.点过.append((x, y))
        self.画面 = self.点了以后(self, len(self.点过))
        return True

    def 点击(self, x, y, **_):
        return self.点击已确认安全按钮(x, y)

    def _获取点击页面识别器(self):
        return SimpleNamespace(定位结算回营按钮=lambda 图: (400, 516) if self.画面 == "first_win" else None)

    def 清除战斗结算保护状态(self):
        self.话.append("解锁")


@pytest.fixture
def 走(monkeypatch):
    def 跑(画面, 点了以后, 文字=lambda 上: ""):
        上 = 假上下文(画面, 点了以后)
        monkeypatch.setattr(新手教程, "_截图", lambda 上: 图(上.画面))
        monkeypatch.setattr(新手教程, "_读文字", lambda 上, 图, 区: [(文字(上), (0, 0))])
        monkeypatch.setattr(新手教程.time, "monotonic", lambda: 上.钟)
        return 上, 新手教程.走教程(上)
    return 跑


空 = "空"


def test_一步步走完(走):
    顺 = ["arrow_right_build", "arrow_up_card", "arrow_down_tick", "talk_button", "first_win", 空]
    上, 因 = 走("talk", lambda 上, 次: 顺[次 - 1])
    assert 因 == "没有箭头也没有对话框了" and len(上.点过) == 6 and "解锁" in 上.话


def test_要花宝石就等它自己造好(走):
    次数 = []

    def 文字(上):
        if 上.画面 != "arrow_gem":
            return ""
        次数.append(1)
        if len(次数) == 6:                # 一步读两回字（箭头里、箭头指的地方），第三步读完才换画面
            上.画面 = "talk_button"       # 造好了，教程自己往下走
        return "立即完成"
    上, _ = 走("arrow_gem", lambda 上, 次: 空, 文字)
    assert len(上.点过) == 1 and 上.点过[0][1] > 455          # 只点了「来吧！」，没点宝石


def test_箭头里写着按住不放就长按(走, monkeypatch):
    按 = []

    def 长按触控(x, y, 时长毫秒):
        按.append((x, y, 时长毫秒))
        if len(按) == 3:
            盒[0].画面 = "空"
    盒 = []

    def 文字(上):
        if not 盒:
            盒.append(上)
            上.鼠标 = SimpleNamespace(_设备=SimpleNamespace(长按触控=长按触控))
        return "按住不放" if 上.画面 == "arrow_hold" else ""
    上, _ = 走("arrow_hold", lambda 上, 次: "空", 文字)
    assert not 上.点过 and len(按) == 3 and 按[0][2] >= 1000
    assert 50 <= 按[0][0] <= 124 and 365 <= 按[0][1] <= 460       # 野蛮人那张卡


def test_一直等着花宝石就停_不花(走):
    上, 因 = 走("arrow_gem", lambda 上, 次: 空, lambda 上: "立即完成")
    assert "宝石" in 因 and not 上.点过


def test_点了没反应就沿箭头往前_几次不行就停(走):
    上, 因 = 走("arrow_down_tick", lambda 上, 次: "arrow_down_tick")
    ys = [y for _, y in 上.点过]
    assert ys == sorted(ys) and ys[-1] > ys[0] + 40 and "没反应" in 因 and len(ys) == 5


@pytest.mark.parametrize("名, 提示", [("deploy_hand", "在空地多次点击屏幕可以派出部队"), ("deploy_no_hint", "")])
def test_放兵按住不放一口气放完_提示没了也接着放(走, 名, 提示):
    按 = []

    def 文字(上):
        def 长按触控(x, y, 时长毫秒):
            按.append((x, y, 时长毫秒))
            if len(按) == 6:
                上.画面 = "空"
        上.鼠标 = SimpleNamespace(_设备=SimpleNamespace(长按触控=长按触控))
        return (提示 or "摧毁率0%") if 上.画面 == 名 else ""
    上, 因 = 走(名, lambda 上, 次: "空", 文字)
    assert not 上.点过 and len(按) == 6 and len({项[:2] for 项 in 按}) == 1      # 同一块空地按到底，兵才在一起
    assert 按[0][2] >= 1000 and 按[0][1] < 480 and "没有箭头" in 因


def test_兵牌亮着才算还有兵():
    assert 识别.第一格有兵(图("deploy_hand")) and 识别.第一格有兵(图("deploy_no_hint"))
    assert not 识别.第一格有兵(图("first_win")) and not 识别.第一格有兵(图("talk"))


def test_叫起名字就起一个中性的(走):
    打 = []

    def 文字(上):
        上.鼠标 = SimpleNamespace(_设备=SimpleNamespace(执行=lambda 令, timeout: 打.append(令[-1]), _输入显示参数=lambda: ()))
        return "我的村庄叫做" if 上.画面 == "name" else ""
    上, _ = 走("name", lambda 上, 次: "name" if 次 == 1 else "空", 文字)
    assert 上.点过 == [(400, 243), (400, 309)] and len(打) == 1
    assert 打[0].isascii() and 打[0].isalnum() and len(打[0]) <= 15


@pytest.mark.parametrize("模式, 本, 有箭头, 接", [
    ("新手号", None, True, True), ("新手号", None, False, False),
    ("新手号", 2, True, False), ("新手号", 3, True, False), ("新手号", 19, True, False), ("大号", None, True, False),
])
def test_只有刚建的号才自己接手走教程(monkeypatch, 模式, 本, 有箭头, 接):
    from types import SimpleNamespace

    from 任务流程 import 新手教程
    from 模块 import 账号档案

    monkeypatch.setattr(账号档案, "自己几本", lambda 目录=None: 本)
    monkeypatch.setattr(新手教程, "_截图", lambda 上下文: None)
    monkeypatch.setattr(新手教程.识别, "看这一步", lambda 图: {"做": "箭头"} if 有箭头 else None)
    上下文 = SimpleNamespace(账号模式=模式)
    assert 新手教程.该接手(上下文) is 接
    assert 新手教程.该接手(上下文) is False, "一分钟内不重复接手"
