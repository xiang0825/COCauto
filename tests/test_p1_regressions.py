"""P1 事务、排位暂停和发布检查。测试不连接游戏。"""
import json
import os
from pathlib import Path
import subprocess
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from 主入口 import _会话补丁
from 应用.预设服务 import 预设服务, 方案预设
from 数据库.任务数据库 import 任务数据库
from 任务流程.主世界打鱼 import 排位状态
from 任务流程.日常 import 日常公共


@pytest.fixture
def 库(tmp_path):
    db = 任务数据库(str(tmp_path / "db.sqlite"))
    yield db
    db.关闭本线程连接()


def test_读后修改合并及冲突(库):
    a, b, c = [库.获取设置() for _ in range(3)]
    a.ADB设备序列号 = "first"
    库.保存设置(a)
    b.自动试打法 = True
    库.保存设置(b)
    c.任务计划顺序.reverse()
    库.保存设置(c)
    assert c.ADB设备序列号 == "first" and c.自动试打法
    a.ADB设备序列号 = "second"
    库.保存设置(a)
    b.ADB设备序列号 = "third"
    with pytest.raises(ValueError, match="ADB设备序列号"):
        库.保存设置(b)
    assert 库.获取设置().ADB设备序列号 == "second"
    assert 库.获取设置().任务计划顺序 == c.任务计划顺序


def test_临时策略仅在当前实例有效(库):
    s = 库.获取设置()
    s.开启刷墙 = False
    库.保存设置(s)
    库.设置临时覆盖(_会话补丁({"刷墙": True, "最小资源": "987654"}))
    临时 = 库.获取设置()
    assert 临时.开启刷墙 and 临时.欲进攻的最小资源 == 987654
    临时.ADB设备序列号 = "new"
    库.保存设置(临时)
    assert 库.获取设置().开启刷墙
    正式 = 任务数据库(库.文件路径).获取设置()
    assert 正式.ADB设备序列号 == "new"
    assert not 正式.开启刷墙 and 正式.欲进攻的最小资源 == s.欲进攻的最小资源


@pytest.mark.parametrize("撤销,失败位置", [
    (False, "保存设置"), (False, "_写入配置项"),
    (True, "保存设置"), (True, "_写入配置项"),
])
def test_事务失败保留原设置和快照(库, monkeypatch, 撤销, 失败位置):
    服务 = 预设服务(库)
    方案 = 方案预设("临时", "", {"开启刷墙": not 库.获取设置().开启刷墙})
    if 撤销:
        服务.应用预设(方案)
    原设置 = 库.获取设置()
    原快照 = 服务._读取快照列表()
    对象 = 库 if 失败位置 == "保存设置" else 服务
    原函数 = getattr(对象, 失败位置)
    def 故障(*args):
        原函数(*args)
        raise OSError("模拟写入失败")
    monkeypatch.setattr(对象, 失败位置, 故障)
    with pytest.raises(OSError):
        服务.回退预设() if 撤销 else 服务.应用预设(方案)
    assert 库.获取设置() == 原设置
    assert 服务._读取快照列表() == 原快照


def test_撤销仅影响本次修改字段(库):
    服务 = 预设服务(库)
    原 = 库.获取设置()
    服务.应用预设(方案预设("演示", "", {"开启刷墙": not 原.开启刷墙}))
    新 = 库.获取设置()
    新.最大搜索次数 = 234
    库.保存设置(新)
    assert 服务.回退预设().成功
    assert 库.获取设置().最大搜索次数 == 234
    assert 库.获取设置().开启刷墙 == 原.开启刷墙


def test_并发同名导入另存(库):
    服务 = 预设服务(库)
    服务.保存自定义预设("ABC", {"开启刷墙": False})
    内容 = json.dumps({"名称": " ａｂｃ ", "参数": {"开启刷墙": True}})
    with ThreadPoolExecutor(2) as 池:
        名称 = list(池.map(lambda _: 服务.导入预设JSON(内容).名称, range(2)))
    assert len(set(名称)) == 2
    assert 服务.获取预设("ABC").参数["开启刷墙"] is False
    assert len(服务.获取自定义预设列表()) == 3
    with pytest.raises(ValueError):
        服务.导入预设JSON("{bad")
    assert len(服务.获取自定义预设列表()) == 3


def test_排位暂停跨日保留且解除不清历史(库):
    ctx = SimpleNamespace(数据库=库)
    for 星 in (0, None, 0):
        记录 = 排位状态.记录排位战果(ctx, 星, 20)
    assert 排位状态.熔断信息(记录)
    记录["今日日期"] = "2000-01-01"
    日常公共.写入任务记录(库, 排位状态.任务键, 记录)
    assert 排位状态.人工解除熔断(库)
    新 = 日常公共.读取任务记录(库, 排位状态.任务键)
    assert not 排位状态.熔断信息(新)
    for 键 in ("最近星数", "今日已打", "战果记录"):
        assert 新[键] == 记录[键]
    assert not 排位状态.熔断信息(排位状态.记录排位战果(ctx, 0, 20))
    assert 排位状态.熔断信息(排位状态.记录排位战果(ctx, 0, 20))


@pytest.mark.skipif(os.name == "nt", reason="macOS 发布入口")
def test_无ruff发布失败开发可跳过(tmp_path):
    (tmp_path / "dirname").symlink_to("/usr/bin/dirname")
    for 参数, 成功 in [([], True), (["--发布"], False)]:
        结果 = subprocess.run(["/bin/bash", "scripts/静态检查.sh", *参数],
                            env={"PATH": str(tmp_path)}, capture_output=True)
        assert (结果.returncode == 0) == 成功

@pytest.mark.parametrize("结果", ["启动失败", "中途异常", "正常退出"])
def test_命令行自动绑定仅持久化连接(库, monkeypatch, 结果):
    import queue
    from unittest.mock import Mock
    from 线程.自动化机器人 import 自动化机器人, ADB设备操作类

    原 = 库.获取设置()
    原.开启刷墙 = False
    原.ADB自动检测路径 = True
    原.ADB设备序列号 = ""
    库.保存设置(原)
    库.设置临时覆盖(_会话补丁({"刷墙": True, "刷主世界": True}))
    人 = 自动化机器人(queue.Queue(), 库, queue.Queue())
    monkeypatch.setattr("模块.模拟器探测.检测并选择",
                        lambda *a, **kw: ("fake", SimpleNamespace(序列号="fake-1")))
    解析 = Mock(return_value="fake")
    if 结果 == "启动失败":
        解析.side_effect = RuntimeError("模拟启动失败")
    monkeypatch.setattr(ADB设备操作类, "解析ADB路径", 解析)
    读取 = []
    def 模拟会话():
        读取.append(人.设置.开启刷墙)
        人.停止原因 = 结果
        人.停止事件.set()
    monkeypatch.setattr(人, "_任务流程", 模拟会话)
    if 结果 == "启动失败":
        with pytest.raises(RuntimeError, match="模拟启动失败"):
            人.启动()
    else:
        人.启动()
        人.主线程.join(3)
        assert 读取 == [True]
    重开 = 任务数据库(库.文件路径).获取设置()
    assert 重开.ADB设备序列号 == "fake-1" and not 重开.开启刷墙


def test_内置同名及取消导入不覆盖原方案(库):
    服务 = 预设服务(库)
    原 = 服务.获取内置预设列表()[0]
    文本 = 服务.导出预设JSON(原)
    服务.导入预设JSON(文本, 保存为自定义=False)
    assert not 服务.获取自定义预设列表()
    另存 = 服务.导入预设JSON(文本)
    assert 另存.名称 != 原.名称 and 服务.获取预设(原.名称) == 原
    with pytest.raises(ValueError):
        服务.导入预设JSON('{"名称":"  ","参数":{"开启刷墙":true}}')

def test_旧启动接口不持久化初始设置(库):
    import queue
    from 主入口 import 机器人监控中心, 应用覆盖项
    中心 = 机器人监控中心.__new__(机器人监控中心)
    中心.数据库 = 库
    中心.机器人 = None
    中心.全局消息队列 = 中心.日志队列 = queue.Queue()
    s = 库.获取设置()
    s.开启刷墙 = False
    库.保存设置(s)
    临时 = 应用覆盖项(s, {"刷墙": True})
    另一份 = 库.获取设置()
    另一份.最大搜索次数 = 200
    库.保存设置(另一份)
    人 = 中心.创建机器人(临时)
    assert 人.设置.开启刷墙 and 人.设置.最大搜索次数 == 200
    assert not 任务数据库(库.文件路径).获取设置().开启刷墙


def test_排位历史读取失败拒绝出击(库, monkeypatch):
    from unittest.mock import Mock
    s = 库.获取设置()
    s.是否自动打排位赛 = True
    monkeypatch.setattr(库, "获取最新完整状态", Mock(side_effect=OSError("read failed")))
    assert not 排位状态.托管有待打排位(库, s)[0]
    ctx = SimpleNamespace(数据库=库, 设置=s)
    assert 排位状态.检查是否可打排位(ctx, 文字们=[
        ("排位战", (347, 387)), ("搜索对手", (349, 437)), ("0/12", (350, 463))
    ])["动作"] == "无"
    with pytest.raises(OSError):
        日常公共.写入任务记录(库, "其他任务", {})


def test_损坏的快照不被覆盖(库):
    服务 = 预设服务(库)
    服务._写入配置项(服务._快照键(), [{"损坏": True}])
    原 = 库.获取设置()
    with pytest.raises(ValueError, match="撤销历史"):
        服务.应用预设(方案预设("测试", "", {"开启刷墙": True}))
    assert 库.获取设置() == 原
    assert 服务._读取配置项(服务._快照键()) == [{"损坏": True}]


def test_并发不同字段保存(库):
    from threading import Barrier
    同步 = Barrier(2)
    def 保存(键, 值):
        db = 任务数据库(库.文件路径)
        try:
            s = db.获取设置()
            setattr(s, 键, 值)
            同步.wait(timeout=5)
            db.保存设置(s)
        finally:
            db.关闭本线程连接()
    with ThreadPoolExecutor(2) as 池:
        a = 池.submit(保存, "最大搜索次数", 234)
        b = 池.submit(保存, "ADB设备序列号", "new-device")
        a.result()
        b.result()
    s = 库.获取设置()
    assert s.最大搜索次数 == 234 and s.ADB设备序列号 == "new-device"
