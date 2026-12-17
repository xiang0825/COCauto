"""升级后忽略旧回传配置，保留本地异常留证。"""
import json
import sqlite3

from 应用.任务计划 import 高级参数表
from 应用.预设服务 import 预设服务
from 数据库.任务数据库 import 任务数据库


旧字段 = {
    "是否开启远程上报": True,
    "是否自动发现局域网主机": True,
    "远程上报地址": "http://example.invalid",
    "远程上报密钥": "fixture-only",
    "远程上报设备名": "old-device",
    "远程上报附带截图": True,
    "是否开启主机接收服务": True,
    "主机接收端口": 18765,
}


def test_旧库正常读取且不再导出回传配置(tmp_path):
    路径 = tmp_path / "upgrade.db"
    库 = 任务数据库(文件路径=str(路径))
    try:
        旧设置 = dict(旧字段, 异常现场保留份数=7)
        库.保存设置(库.获取设置())
        with sqlite3.connect(路径) as 连接:
            连接.execute("UPDATE 机器人设置 SET 设置JSON=?", (json.dumps(旧设置),))
        设置 = 库.获取设置()
        assert 设置.异常现场保留份数 == 7
        assert 旧字段.keys().isdisjoint(vars(设置))
        服务 = 预设服务(库)
        方案 = 服务.导入预设JSON(json.dumps({"名称": "旧版", "参数": 旧设置}))
        assert json.loads(服务.导出预设JSON(方案))["参数"] == {"异常现场保留份数": 7}
        assert 旧字段.keys().isdisjoint(json.loads(服务.导出当前配置JSON())["参数"])
    finally:
        库.关闭本线程连接()


def test_高级设置保留本地留证选项():
    选项 = {项.字段 for 项 in 高级参数表["adv_evidence"].字段}
    assert {"未知页面待命通知秒数", "异常现场保留份数"} <= 选项
    assert 旧字段.keys().isdisjoint(选项)
