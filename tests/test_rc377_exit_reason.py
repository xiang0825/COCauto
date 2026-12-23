"""rc377：游戏不在了，把安卓记下的退出原因写进日志。"""
import time

import pytest

from 模块.ADB设备操作类 import ADB设备操作类 as 设备类

包 = "com.supercell.clashofclans"


def _文(几秒前, 原因=10, 进程=包, 有网页=True):
    现在 = time.time()
    写 = lambda t: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))  # noqa: E731
    网页 = (f"        ApplicationExitInfo #0:\n          timestamp={写(现在 - 1)}.683 pid=3082\n"
          "          process=com.android.webview:sandboxed_process0:org.x.Y0:0 reason=13 (OTHER KILLS BY SYSTEM) subreason=17\n") if 有网页 else ""
    return (f"now={写(现在)}\n{网页}        ApplicationExitInfo #1:\n          timestamp={写(现在 - 几秒前)}.675 pid=2529\n"
            f"          process={进程} reason={原因} (X Y) subreason=21 (FORCE STOP) status=0\n").encode()


def _问(出):
    设备 = 设备类.__new__(设备类)
    设备._目标包名 = 包
    if isinstance(出, Exception):
        def 执行(*_a, **_k):
            raise 出
    else:
        def 执行(*_a, **_k):
            return 出
    设备.执行 = 执行
    return 设备.最近一次退出()


@pytest.mark.parametrize("原因, 说", [(3, "内存不够"), (4, "崩溃"), (5, "崩溃"), (6, "没有响应"), (10, "把它关了"), (99, "代号 99")])
def test_刚退出的写出原因(原因, 说):
    assert 说 in _问(_文(8, 原因))


@pytest.mark.parametrize("出", [_文(3600), _文(5, 进程="com.other.app"), b"", b"Can't find service: activity", None, RuntimeError("断了")])
def test_不是刚退出或查不到_不说(出):
    assert _问(出) == ""


def test_拉起时带上原因_查不到也照样拉起():
    for 出, 有 in ((_文(8, 3), True), (RuntimeError("断了"), False)):
        开 = []
        设备 = 设备类.__new__(设备类)
        设备._目标包名 = 包
        设备._验证目标 = lambda: None
        设备.获取当前前台包名 = lambda **_k: "com.uncube.launcher3"
        设备.打开应用 = 开.append

        def 执行(*_a, 出=出, **_k):
            if isinstance(出, Exception):
                raise 出
            return 出
        设备.执行 = 执行
        好, 说 = 设备.安全拉起游戏应用()
        assert 好 and 开 == [包]
        assert ("内存不够" in 说) is 有


# ------------------------------------------------------------ 恢复失败的原因要写对
@pytest.mark.parametrize("后一句, 应该", [
    ("[性能] 主页确认用时 5.8 秒（清残余 0.2）", "安全返回键已拒绝：未确认可关闭面板"),
    ("[警告] 任务未完成：24小时账号托管", "安全返回键已拒绝：未确认可关闭面板"),
    ("建筑面板关不掉，停止点击", "建筑面板关不掉，停止点击"),
])
def test_先写原因后立标志_不把性能统计当原因(后一句, 应该):
    from test_rc182_recovery_source import _上下文

    上下文 = _上下文([])
    上下文.置脚本状态("安全返回键已拒绝：未确认可关闭面板")
    上下文.页面恢复失败 = True
    上下文.置脚本状态(后一句)
    assert 上下文.获取页面恢复失败记录()["原因"] == 应该
