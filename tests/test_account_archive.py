"""账号档案：官方导出解析 + 自动采集路线（真实截图），绝不碰删号、退部落、令牌。"""
import json
import time
from pathlib import Path
from types import SimpleNamespace

import cv2
import pytest

from 任务流程.日常 import 更新账号档案 as 采集
from 模块 import 账号档案
from 模块.检测.OCR识别器 import 安全OCR引擎
from 模块.检测.模板匹配器 import 模板匹配引擎
from 模块.检测.页面识别器 import 页面识别器

根 = Path(__file__).parents[1]
夹具 = 根 / "tests" / "fixtures" / "account"
导出 = (夹具 / "village.json").read_text(encoding="utf-8")


@pytest.fixture
def 档():
    return 账号档案.解析(导出)


def test_和游戏画面一致(档):
    t = 档.时间
    assert (档.大本营, 档.夜世界大本营) == (19, 10)
    assert 档.工人(t) == (2, 6)            # 当时主页显示 2/6
    assert not 档.实验室空闲(t) and not 档.战宠小屋空闲(t)
    assert [项.名称 for 项 in 档.可用英雄(t)] == ["野蛮人之王", "飞盾战神", "飞龙公爵"]
    assert {项.名称: 项.等级 for 项 in 档.某类("英雄")}["弓箭女皇"] == 104
    assert 账号档案.空闲提醒(档, t) == ["有 2/6 个工人空着", "炼金术士今天还能用"]
    assert 4000196 in 档.未收录 and 1000107 not in 档.未收录 and any("未收录" in 项.名称 for 项 in 档.条目)


def test_升级完成后自动算空闲(档):
    十天后 = 档.时间 + 10 * 86400
    assert 档.升级中(十天后) == [] and 档.工人(十天后) == (6, 6)
    assert "实验室空着" in 账号档案.空闲提醒(档, 十天后)


def test_进度在零到一之间且上限不低于现有等级(档):
    for 项 in 档.条目:
        assert 项.上限 is None or 项.上限 >= 项.等级
    for 类 in 账号档案.类别顺序:
        值 = 档.进度(类)
        assert 值 is None or 0 < 值 <= 1


@pytest.mark.parametrize("坏", ["", "你好", "[]", "{}", '{"tag":"#A"}', '{"tag":1,"buildings":[]}'])
def test_不是导出数据就拒绝(坏, tmp_path):
    with pytest.raises(账号档案.导出格式错误):
        账号档案.保存(坏, tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_保存读取和变化(tmp_path):
    新 = json.loads(导出)
    旧 = json.loads(导出)
    旧["timestamp"] -= 86400
    next(项 for 项 in 旧["heroes"] if 项["data"] == 28000000)["lvl"] = 93
    账号档案.保存(json.dumps(旧), tmp_path)
    现 = 账号档案.保存(json.dumps(新), tmp_path)
    assert 账号档案.读取最新(tmp_path).时间 == 现.时间
    assert 账号档案.变化(账号档案.读取上一天(现, tmp_path), 现) == ["野蛮人之王 +1 级"]


# ---------------------------------------------------------------- 自动采集
@pytest.fixture(scope="module")
def 引擎():
    return 安全OCR引擎(), 页面识别器(模板匹配引擎(图片库路径=str(根 / "img")))


def _图(名):
    return cv2.resize(cv2.imread(str(夹具 / f"{名}.jpg")), (800, 600), interpolation=cv2.INTER_AREA)


def _场景(引擎, monkeypatch, tmp_path, *, 有导出=True, 剪贴板给数据=True):
    状态, 点击, 日志, 库 = {"页": "home"}, [], [], {}
    板 = {"文": "用户原来复制的东西"}
    ocr, 识别器 = 引擎

    def 点(x, y, **_k):
        页 = 状态["页"]
        点击.append((页, x, y))
        if abs(x - 699) < 8 and abs(y - 48) < 8 and 页 != "home":
            状态["页"] = "home"
        elif 页 == "home" and (x, y) == 采集.头像:
            状态["页"] = "clan_tab"
        elif 页 == "clan_tab" and 600 < x < 670 and y < 80:
            状态["页"] = "settings"
        elif 页 == "settings" and 345 < x < 460 and 510 < y < 550:
            状态["页"] = "more_top"
        elif 页 == "more_bottom" and 522 < x < 642 and 362 < y < 402:
            if 剪贴板给数据:
                新 = json.loads(导出)
                新["timestamp"] = int(time.time())
                板["文"] = json.dumps(新)
        else:
            raise AssertionError(f"点到了不该点的地方：{页} {x},{y}")
        return True

    def 滑(起, 终, _毫秒):
        assert 起[0] < 480 and 终[0] < 480      # 按钮都在右边，只在左侧空白滑
        if 有导出:
            状态["页"] = "more_bottom"
        return True

    monkeypatch.setattr(采集, "等剪贴板秒", 0.5)
    monkeypatch.setattr(采集.剪贴板, "可用", lambda: True)
    monkeypatch.setattr(采集.剪贴板, "读文字", lambda: 板["文"])
    monkeypatch.setattr(采集.剪贴板, "写文字", lambda 文: 板.update(文=文))
    monkeypatch.setattr(账号档案, "档案目录", lambda: tmp_path)
    数据库 = SimpleNamespace(
        获取最新完整状态=lambda: SimpleNamespace(状态数据=dict(库)), 更新状态=lambda 键, 值: 库.update({键: 值}),
    )
    上下文 = SimpleNamespace(
        op=SimpleNamespace(获取屏幕图像cv=lambda *_a, **_k: _图(状态["页"])),
        鼠标=SimpleNamespace(_设备=SimpleNamespace(滑动=滑)), 数据库=数据库,
        获取OCR引擎=lambda: ocr, _获取点击页面识别器=lambda: 识别器,
        点击已确认安全按钮=点, 脚本延时=lambda _毫秒: None, 置脚本状态=日志.append,
    )
    return 上下文, 状态, 点击, 日志, 板


def test_完整采集并还原剪贴板(引擎, monkeypatch, tmp_path):
    上下文, 状态, 点击, 日志, 板 = _场景(引擎, monkeypatch, tmp_path)
    assert 采集.尝试更新账号档案(上下文), 日志
    assert 状态["页"] == "home" and 板["文"] == "用户原来复制的东西"
    assert 账号档案.读取最新(tmp_path).大本营 == 19
    assert len(点击) == 5      # 头像、设置、更多设置、复制、关闭


def test_找不到导出或剪贴板没数据_关掉页面不误点(引擎, monkeypatch, tmp_path):
    for 参数 in ({"有导出": False}, {"剪贴板给数据": False}):
        上下文, 状态, _, 日志, 板 = _场景(引擎, monkeypatch, tmp_path, **参数)
        assert not 采集.尝试更新账号档案(上下文)
        assert 状态["页"] == "home" and 板["文"] == "用户原来复制的东西", 日志
    assert 账号档案.读取最新(tmp_path) is None


def test_复制按钮必须和导出同一行():
    行 = ("以json格式导出村庄数据", (230, 381))
    assert 采集.找复制按钮([行, ("复制", (582, 381))]) == (582, 381)
    for 别的 in ([行, ("显示", (582, 381))], [行, ("复制", (582, 260))], [("复制", (582, 381))],
                [行, ("复制", (582, 381)), ("删除账号", (590, 385))]):
        assert 采集.找复制按钮(别的) is None


def test_界面导入和显示(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication

    from 界面.小工具 import 玩家数据页

    应用 = QApplication.instance() or QApplication([])
    assert 应用
    文 = {"v": "随便一段文字"}
    monkeypatch.setattr(QGuiApplication, "clipboard", staticmethod(lambda: SimpleNamespace(text=lambda: 文["v"])))
    页 = 玩家数据页(lambda: {"金币": 14760478, "圣水": 29816519, "黑油": 500000}, tmp_path)
    页.刷新()
    assert "还没有数据" in 页.概况.text() and 页.表.rowCount() == 0
    页._导入()
    assert "不是村庄数据" in 页.提示.text()
    文["v"] = 导出
    页._导入()
    assert "19 本" in 页.概况.text() and "金币 14,760,478" in 页.概况.text()
    assert 页.类别.currentText() == "英雄" and 页.表.rowCount() == 6
    页.世界.setCurrentText("夜世界")
    assert 页.表.rowCount() > 0
