from types import SimpleNamespace as NS
from unittest.mock import Mock
import threading


from 应用.任务计划 import 任务不可用原因
from 任务流程.日常 import 都城捐金币, 都城突袭
from 核心.任务生命周期 import 结束会话, 报告失败
from 数据库.任务数据库 import 任务数据库


def test_都城按有效资源判断(monkeypatch):
    参数 = {"calibrated": False}
    for 模块 in (都城捐金币, 都城突袭):
        monkeypatch.setattr(模块, "读取参数", lambda: 参数)
    for 键 in ("capital_donate", "capital_raid"):
        assert "校准" in 任务不可用原因(键)
    参数["calibrated"] = True
    assert "模板" in 任务不可用原因("capital_donate")
    assert "格子" in 任务不可用原因("capital_raid")
    参数.update(兵种栏格子=[[100, 560]], 下兵点=[[800, 600]], 都城金币图标模板="x")
    assert "下兵点" in 任务不可用原因("capital_raid")
    参数["下兵点"] = [[22, 40]]
    monkeypatch.setattr(都城捐金币.日常公共, "读取图片", lambda path: object())
    for 键 in ("capital_donate", "capital_raid"):
        assert "都城入口" in 任务不可用原因(键)
    参数.update(都城入口=[70, 350], 捐献目标点=[420, 250], 关闭捐献弹窗点=[40, 270], 退出突袭页点=[730, 40])
    assert not 任务不可用原因("capital_donate")
    assert not 任务不可用原因("capital_raid")


def test_清理失败不影响后续释放且日志限频():
    人 = NS(停止事件=threading.Event(), 停止原因="人工停止", 记录日志=Mock(),
           _获取防休眠控制器=Mock(), _异常退出留证=Mock())
    c = NS(op=Mock(), 释放识别模型=Mock(side_effect=ValueError("private-name")))
    结束会话(人, c)
    报告失败(人, "释放识别模型", ValueError("private-name"))
    c.op.安全清理.assert_called_once()
    人.记录日志.assert_called_once()
    assert 人.停止事件.is_set() and 人._当前上下文 is None
    assert "private-name" not in str(人.记录日志.call_args)


def test_完整状态只查一次且按最新记录(tmp_path):
    库 = 任务数据库(str(tmp_path / "test.db"))
    try:
        for i in range(10):
            for j in range(3):
                库.更新状态(str(i), {"j": j})
        sql = []
        with 库._获取连接() as conn:
            conn.set_trace_callback(sql.append)
        状态 = 库.获取最新完整状态().状态数据
        assert all(状态[str(i)] == {"j": 2} for i in range(10))
        assert sum(q.strip().upper().startswith("SELECT") for q in sql) == 1
    finally:
        库.关闭本线程连接()
