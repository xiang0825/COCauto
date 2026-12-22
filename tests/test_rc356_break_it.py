"""rc356 破坏性测试：数据库坏掉、被锁住、写不进去时，程序不能停，也不能丢设置。"""
import os
import sqlite3
import threading
import time

import pytest

from 数据库 import 自动备份
from 数据库.任务数据库 import 任务数据库


@pytest.fixture
def 库(tmp_path):
    任务数据库._待补日志.clear(), 任务数据库._待补状态.clear(), 任务数据库._歇到.clear()
    库 = 任务数据库(str(tmp_path / "数据库" / "任务系统.db")) if (tmp_path / "数据库").mkdir() is None else None
    设 = 库.获取设置()
    设.是否刷夜世界 = not 设.是否刷夜世界
    库.保存设置(设)
    yield 库
    库.关闭本线程连接()
    任务数据库._待补日志.clear(), 任务数据库._待补状态.clear(), 任务数据库._歇到.clear()


def _坏(路径, 怎么坏):
    数据 = bytearray(路径.read_bytes())
    if 怎么坏 == "清空开头":
        数据[:4096] = b"\0" * 4096
    elif 怎么坏 == "截掉一半":
        数据 = 数据[: len(数据) // 2 + 100]
    elif 怎么坏 == "中间写花":
        for 页 in range(1, len(数据) // 4096):
            数据[页 * 4096: 页 * 4096 + 200] = os.urandom(200)
    elif 怎么坏 == "变成空文件":
        数据 = b"\1\2\3"
    路径.write_bytes(bytes(数据))


@pytest.mark.parametrize("怎么坏", ["清空开头", "截掉一半", "中间写花", "变成空文件"])
def test_库坏了启动时换回最近的好备份(库, 怎么坏):
    from pathlib import Path

    路径 = Path(库.文件路径)
    要的 = 库.获取设置().是否刷夜世界
    assert 自动备份.备份一次(路径).is_file()
    库.关闭本线程连接()
    with sqlite3.connect(路径) as c:
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    c.close()
    for 尾 in ("-wal", "-shm"):
        Path(f"{路径}{尾}").unlink(missing_ok=True)
    _坏(路径, 怎么坏)
    说 = []
    assert 自动备份.打开前体检(路径, 说.append) == "换回备份"
    assert 任务数据库(str(路径)).获取设置().是否刷夜世界 == 要的
    assert list(路径.parent.glob("任务系统.db.坏_*")), "坏的那份要留着"
    assert "备份" in 说[0]


def test_没有备份时抄出设置_全坏就重新开始(库):
    from pathlib import Path

    路径 = Path(库.文件路径)
    要的 = 库.获取设置().是否刷夜世界
    库.保存系统配置("试", "1")
    with 库._获取连接() as c:
        c.execute("DELETE FROM 机器人设置")
        c.execute("INSERT INTO 机器人设置 (设置JSON) VALUES ('{坏的')")
        c.commit()
    库.关闭本线程连接()
    # 只有设置那行坏：没备份就换新库，别的表抄过来，程序照样能开。
    assert 自动备份.打开前体检(路径, lambda *_: None) == "抄出设置"
    新 = 任务数据库(str(路径))
    assert 新.读取系统配置("试") == "1" and isinstance(要的, bool) and 新.获取设置() is not None


def test_好的库和锁着的库都不动(库):
    from pathlib import Path

    路径 = Path(库.文件路径)
    assert 自动备份.打开前体检(路径) == ""
    锁 = sqlite3.connect(路径, isolation_level=None)
    锁.execute("BEGIN EXCLUSIVE")
    try:
        assert 自动备份.打开前体检(路径) == ""
    finally:
        锁.execute("ROLLBACK"), 锁.close()
    assert not list(路径.parent.glob("*坏_*"))


def test_一天一份只留三份也不碰别的备份(库):
    from pathlib import Path

    路径 = Path(库.文件路径)
    现在 = time.time()
    (路径.parent / "备份").mkdir()
    手动 = 路径.parent / "备份" / "任务系统_手动.db"
    手动.write_bytes(b"x")
    for 天 in range(5):
        刻 = 现在 + 天 * 86400
        件 = 自动备份.备份一次(路径, 刻)
        assert 件 is not None
        os.utime(件, (刻, 刻))
        assert 自动备份.备份一次(路径, 刻 + 3600) is None
    assert len(自动备份.备份们(路径)) == 3 and 手动.exists()
    assert not list((路径.parent / "备份").glob("*.tmp*"))


def test_写不进数据库时日志和状态先记内存_恢复后补上(库, monkeypatch):
    真连接 = 任务数据库._获取连接
    坏着 = [True]

    def 连接(self):
        if 坏着[0]:
            raise sqlite3.OperationalError("database or disk is full")
        return 真连接(self)

    monkeypatch.setattr(任务数据库, "_获取连接", 连接)
    monkeypatch.setattr(任务数据库, "写不进后歇秒", 0.0)
    for i in range(3):
        库.记录日志(f"战斗中{i}", time.time() + 60)
    库.更新状态("资源", {"金币": 5})
    assert 库.读取最后日志().日志内容 == "战斗中2"      # 心跳照样算
    assert 库.获取设置() is not None                    # 用上次读到的设置接着跑
    坏着[0] = False
    assert 库.获取最新完整状态().状态数据["资源"] == {"金币": 5}
    库.记录日志("恢复了", time.time() + 60)
    库.更新状态("别的", {"a": 1})
    monkeypatch.setattr(任务数据库, "_获取连接", 真连接)
    assert {项.日志内容 for 项 in 库.查询日志历史()} >= {"战斗中0", "战斗中1", "战斗中2", "恢复了"}
    assert 库.获取最新完整状态().状态数据["资源"] == {"金币": 5}


def test_库被别的程序锁住时不会每条日志都等很久(库, monkeypatch):
    锁 = sqlite3.connect(库.文件路径, isolation_level=None)
    锁.execute("BEGIN IMMEDIATE")
    with 库._获取连接() as c:
        c.execute("PRAGMA busy_timeout=200")
    开始 = time.monotonic()
    for i in range(20):
        库.记录日志(f"第{i}条", time.time() + 60)
    用时 = time.monotonic() - 开始
    锁.execute("ROLLBACK"), 锁.close()
    assert 用时 < 5
    任务数据库._歇到.clear()
    库.记录日志("好了", time.time() + 60)
    文们 = [项.日志内容 for 项 in 库.查询日志历史(最大条数=100)]
    assert len(文们) == len(set(文们)) == 21


def test_监控线程检查出错也不会死():
    import queue

    from 主入口 import 机器人监控中心

    中心 = 机器人监控中心.__new__(机器人监控中心)
    中心.运行标志, 中心.全局消息队列, 中心.日志队列 = True, queue.Queue(), queue.Queue()
    次 = []

    class 坏机器人:
        def 检查超时(self):
            次.append(1)
            raise sqlite3.DatabaseError("database disk image is malformed")

    中心.机器人, 中心.数据库 = 坏机器人(), object()
    线 = threading.Thread(target=中心._监控循环, daemon=True)
    线.start()
    time.sleep(1.4)
    assert 线.is_alive() and len(次) >= 2
    中心.运行标志 = False
    线.join(3)


@pytest.mark.parametrize("坏成", ["", "{半截", "[]", "null"])
def test_账号索引坏了用副本_不把两个号混在一起(tmp_path, 坏成):
    from 模块 import 多账号隔离 as 隔

    隔.保存索引({"版本": 1, "当前槽键": "acc_大", "槽位表": {"acc_大": {"标签": "#A"}, "default": {}}}, tmp_path)
    隔.索引文件路径(tmp_path, 创建=False).write_text(坏成, encoding="utf-8")
    读 = 隔.读取索引(tmp_path)
    assert 读["当前槽键"] == "acc_大" and set(读["槽位表"]) == {"acc_大", "default"}


def test_肥对手数字粘成一块时不再跳过():
    """金币 7 位圣水 6 位：数位数少一位，但原读和一种截法一样 → 相信读数；两种都不一样才跳。"""
    from types import SimpleNamespace as NS

    import numpy as np

    import 任务流程.主世界打鱼.搜索敌人 as 模
    from 任务流程.主世界打鱼.搜索敌人 import 搜索目标敌人任务 as 任务类

    图 = np.zeros((123, 137, 3), np.uint8)
    上下文 = NS(置脚本状态=lambda *a, **k: None)
    旧 = 模.估计资源数字位数
    try:
        模.估计资源数字位数 = lambda 行: 5
        for 整, 裁, 应 in ((810194, 81094, True), (81094, 810194, True), (81094, 80194, False)):
            任务 = 任务类.__new__(任务类)
            任务._整行放大读, 任务._裁到字高读 = (lambda 行, 值=整: 值), (lambda 行, 值=裁: 值)
            数, 校 = 任务._位数不符换截法重读(上下文, 图, (810194, 1709527, 10567), (False, True, True))
            assert 数 == (810194, 1709527, 10567) and 校[0] is 应
        # 数出来比读的多（多半是开头的 1 被吞掉）：原读不可信，不能靠凑数通过。
        模.估计资源数字位数 = lambda 行: 7
        任务 = 任务类.__new__(任务类)
        任务._整行放大读, 任务._裁到字高读 = (lambda 行: 377616), (lambda 行: 1377616)
        assert 任务._位数不符换截法重读(上下文, 图, (377616, 1, 1), (False, True, True))[1][0] is False
    finally:
        模.估计资源数字位数 = 旧


def test_点下一个之后的云层不当成战斗结算():
    from types import SimpleNamespace as NS
    from unittest.mock import Mock

    import numpy as np

    from 任务流程.基础任务框架 import 任务上下文
    from 模块.检测.页面识别器 import 页面识别结果

    结 = 页面识别结果(页面="战斗结算", 世界=None, 可信度=0.94, 依据=("结果横幅+回营视觉0.94",))
    for 刚换, 该是 in ((5.0, "未知"), (-1.0, "战斗结算")):
        上 = 任务上下文.__new__(任务上下文)
        上.__dict__.update(_刚换对手到=time.monotonic() + 刚换, _战斗中=False, 置脚本状态=Mock(), _本场结算视觉时间=0.0)
        上._获取点击识别截图 = lambda 强制=False: np.zeros((600, 800, 3), np.uint8)
        上._获取点击页面识别器 = lambda: NS(识别=lambda *a, **k: 结)
        上._识别战后奖励按钮 = lambda *a: None
        assert 上.识别点击画面().页面 == 该是


def _待命(monkeypatch, 前台们, 进程在):
    """跑一遍安全待命循环：前台包名按时间给，返回 (打开过几次的时刻, 说过的话, 有没有恢复)。"""
    import threading
    from types import SimpleNamespace as NS
    from unittest.mock import Mock

    import 线程.自动化机器人 as 模

    钟 = [1000.0]
    monkeypatch.setattr(模, "_安全待命单调时间", lambda: 钟[0])
    monkeypatch.setattr(模, "_安全待命恢复窗口时钟", lambda: 钟[0])
    机 = 模.自动化机器人.__new__(模.自动化机器人)
    机.停止事件, 机.继续事件 = threading.Event(), threading.Event()
    机.继续事件.set()

    def 等(timeout=None):
        钟[0] += float(timeout or 0)
        return False

    机.停止事件.wait = 等
    机.停止原因, 机.记录日志 = "", Mock()
    打开, 话 = [], []
    问AI = Mock(side_effect=AssertionError("游戏不在前台时不该问模型"))

    def 现前台():
        if 打开 and 钟[0] - 打开[-1] > 20 and 进程在 != "一直闪退":
            return "游戏"
        return next(名 for 到, 名 in 前台们 if 钟[0] - 1000 < 到)

    设备 = NS(_目标包名="游戏", 获取当前前台包名=lambda 强制刷新=False: 现前台(),
            应用进程还在=lambda 包: 进程在 is True)

    def 认(**_):
        if 钟[0] > 1000 + 14 * 60:
            机.停止事件.set()
        return NS(页面="主世界主页", 世界="主世界", 可信度=.8) if 现前台() == "游戏" else NS(页面="未知", 世界=None, 可信度=0)

    上 = NS(识别点击画面=认, 置脚本状态=话.append, 脚本延时=Mock(), 设备=设备, op=None, _战斗中=True,
           安全重启游戏应用=lambda: 打开.append(钟[0]) or True, 推进剧情引导=问AI)
    return 打开, 话, 机._等待人工恢复主世界(上, Mock())


def test_游戏闪退后马上重新打开_不等十五分钟(monkeypatch):
    打开, 话, 好 = _待命(monkeypatch, [(9e9, "com.uncube.launcher3")], False)
    assert 好 and len(打开) == 1 and 打开[0] - 1000 < 30
    assert any("闪退" in 句 for 句 in 话)


def test_退到桌面等两分钟_别的应用不抢(monkeypatch):
    打开, _, 好 = _待命(monkeypatch, [(9e9, "com.uncube.launcher3")], True)
    assert 好 and 110 < 打开[0] - 1000 < 140
    打开, 话, 好 = _待命(monkeypatch, [(9e9, "com.android.chrome")], True)
    assert not 好 and not 打开 and any("别的应用" in 句 for 句 in 话)
    打开, _, 好 = _待命(monkeypatch, [(60, "com.uncube.launcher3"), (9e9, "游戏")], True)
    assert 好 and not 打开


def test_一开就闪退时越等越久_一小时最多六次(monkeypatch):
    打开, _, 好 = _待命(monkeypatch, [(9e9, "com.uncube.launcher3")], "一直闪退")
    assert not 好 and 3 <= len(打开) <= 6
    隔 = [后 - 前 for 前, 后 in zip(打开, 打开[1:])]
    assert 隔 == sorted(隔) and 隔[-1] >= 90


@pytest.mark.parametrize("输出,应", [("1419\nend\n", True), ("end\n", False), ("", None), ("pidof: not found\nend", None)])
def test_查游戏进程_查不出来不当成闪退(输出, 应):
    from 模块.ADB设备操作类 import ADB设备操作类 as 类

    设 = 类.__new__(类)
    设._目标包名 = "游戏"
    设.执行 = lambda *a, **k: 输出
    assert 设.应用进程还在() is 应


def test_切世界前先关掉残留的进攻窗(monkeypatch):
    """停在夜世界「开始进攻」窗时船被盖住，12/23 实机一直回不了主世界。"""
    from types import SimpleNamespace as NS

    import 任务流程.夜世界.进攻面板恢复 as 恢复
    from 任务流程.世界跳转.进入世界基类 import 进入世界任务基类

    class 到这里了(BaseException):
        pass

    def 关(上下文, 图):
        assert 图 == "现在的画面"
        raise 到这里了

    monkeypatch.setattr(恢复, "关闭残留进攻面板", 关)
    任务 = 进入世界任务基类.__new__(进入世界任务基类)
    任务.状态文本 = "主世界"
    任务.上下文 = NS(op=NS(获取屏幕图像cv=lambda *a, **k: "现在的画面"), 置脚本状态=lambda *a: None, 脚本延时=lambda *a: None)
    with pytest.raises(到这里了):
        任务.执行()


def test_画面没变就不一直问模型():
    import numpy as np

    from 线程.自动化机器人 import 自动化机器人

    机, 记 = 自动化机器人.__new__(自动化机器人), {}
    图 = np.full((600, 800, 3), 90, np.uint8)
    assert [机._值得再问模型(记, 图 + i % 2) for i in range(6)] == [True] * 3 + [False] * 3
    新 = 图.copy()
    新[100:400, 200:600] = 220
    assert 机._值得再问模型(记, 新) and not 机._值得再问模型({}, None)


def test_安卓弹没有响应_点等待不点关闭():
    from 模块.找关窗钮 import 找等待

    窗 = [("部落冲突没有响应", (400, 250)), ("关闭应用", (380, 300)), ("等待", (365, 340))]
    assert 找等待(窗) == (365, 340)
    assert 找等待(窗[1:]) is None                       # 没说没响应，单独一个「等待」不碰
    assert 找等待(窗 + [("等待", (1, 1))]) is None       # 分不清是哪个
    assert 找等待([("Clash of Clans isn't responding", (1, 1)), ("Close app", (2, 2)), ("Wait", (3, 4))]) == (3, 4)


@pytest.mark.parametrize("坏行", [b"null", b"5", b"[1, 2]", b"\xff\xfe\x00\x01", b'"abc"', b'{"a": [1', b""])
def test_战绩文件混进坏行_其余照读(tmp_path, 坏行):
    from 任务流程.主世界打鱼 import 战斗档案, 挑对手

    好 = '{"时间": 5, "星数": 1}'.encode()
    for 名, 读 in ((战斗档案.文件名, 战斗档案.读取), (挑对手.文件名, 挑对手.读收益)):
        (tmp_path / 名).write_bytes(好 + b"\n" + 坏行 + b"\n" + 好 + b"\n")
        assert [项["时间"] for 项 in 读(tmp_path)] == [5, 5]
