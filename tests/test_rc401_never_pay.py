"""rc401：12/26 19:14 弹出谷歌付款页。没人在用时自己关掉，不碰屏幕；摆新建筑进商店页，页面还在动就不点。"""
from types import SimpleNamespace as NS

import pytest

from 任务流程.夜世界 import 摆放新建筑 as 摆
from 模块.ADB设备操作类 import ADB设备操作类, ADB错误
from 线程 import 自动化机器人 as 库

付款 = "ACTIVITY MANAGER TOP-RESUMED\npackageName=com.android.vending\nmActivityComponent=com.android.vending/com.google.android.finsky.billing.acquire.SheetUiBuilderHostActivity"
逛店 = "ACTIVITY MANAGER TOP-RESUMED\npackageName=com.android.vending\nmActivityComponent=com.android.vending/com.android.vending.AssetBrowserActivity"
游戏 = "packageName=com.supercell.clashofclans\nmActivityComponent=com.supercell.clashofclans/com.supercell.titan.GameApp"


def _设备(monkeypatch, 前台):
    机, 令们, 现 = ADB设备操作类.__new__(ADB设备操作类), [], [前台]

    def 执行(令, timeout=8):
        ADB设备操作类._拒绝危险结束命令(令)
        令们.append(" ".join(令))
        if "force-stop" in 令:
            现[0] = 游戏
        return 现[0].encode()

    机.执行 = 执行
    monkeypatch.setattr("模块.ADB设备操作类.time.sleep", lambda 秒: None)
    return 机, 令们


def test_付款页关掉_只结束谷歌商店(monkeypatch):
    机, 令们 = _设备(monkeypatch, 付款)
    assert 机.谷歌付款页开着() and 机.关掉谷歌付款页()
    assert [令 for 令 in 令们 if "force-stop" in 令] == ["shell am force-stop com.android.vending"]
    assert not any("input" in 令 for 令 in 令们)


@pytest.mark.parametrize("前台", [逛店, 游戏])
def test_不是付款页就不动(monkeypatch, 前台):
    机, 令们 = _设备(monkeypatch, 前台)
    assert not 机.关掉谷歌付款页() and not any("force-stop" in 令 for 令 in 令们)


@pytest.mark.parametrize("令", [
    ["shell", "am", "force-stop", "com.supercell.clashofclans"], ["shell", "am", "force-stop", "com.android.vending", "com.supercell.clashofclans"],
    ["shell", "am", "kill", "com.android.vending"], ["shell", "pm", "clear", "com.android.vending"]])
def test_别的结束命令照样拦(令):
    with pytest.raises(ADB错误):
        ADB设备操作类._拒绝危险结束命令(令)


@pytest.mark.parametrize("没人碰秒, 关", [(300.0, True), (20.0, False), (None, False)])
def test_有人在用就不关(monkeypatch, 没人碰秒, 关):
    钟, 关过, 记 = [1000.0], [], []
    monkeypatch.setattr(库, "_安全待命单调时间", lambda: 钟[0])
    人 = 库.自动化机器人.__new__(库.自动化机器人)
    人.记录日志, 人._真人监听 = lambda 文, *a: 记.append(文), NS(多久没人碰=lambda: 没人碰秒)
    设备 = NS(_目标包名="游戏", 获取当前前台包名=lambda 强制刷新=False: "com.android.vending", 应用进程还在=lambda 包: True,
             关掉谷歌付款页=lambda: 关过.append(1) or True)
    上 = NS(设备=设备, 置脚本状态=lambda *a: None, 安全重启游戏应用=lambda: pytest.fail("不用重开"))
    assert 人._安全待命游戏不在就打开(上, {}) is False
    assert bool(关过) is 关 and any("没有付钱" in 话 for 话 in 记) is 关


def test_商店页还在动就不点(monkeypatch):
    位, 点 = [(505, 365), (420, 365)], []
    monkeypatch.setattr(摆, "找商店卡", lambda *a: 位.pop(0))
    任 = NS(上下文=NS(置脚本状态=lambda *a: None, 点击已确认安全按钮=lambda *a, **k: 点.append(a)), 执行OCR识别=lambda 区: [],
           _公共_点击建造菜单安全点=lambda *a, **k: True, _公共_取最新画面兼容=lambda 上: None)
    monkeypatch.setattr(摆, "找摆放按钮", lambda 图: None)
    monkeypatch.setattr(摆, "_留图", lambda *a: None)
    成, 话 = 摆.摆出来(任, {"名称": "箭塔", "坐标": (1, 1), "数量": 1})
    assert not 成 and "还在动" in 话 and 点 == []
