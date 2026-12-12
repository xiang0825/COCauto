"""旧库（按机器人标志存多份配置）一次性迁移成单账号。"""
import json
import os
import sqlite3
import tempfile
import unittest

from 数据库.任务数据库 import 任务数据库, 旧版兼容标志


def _建旧库(路径, 设置表: dict, 日志: list, 状态: list):
    """按 rc196 及以前的表结构建库：三张表都有不带默认值的 机器人标志 列。"""
    conn = sqlite3.connect(路径)
    conn.executescript("""
        CREATE TABLE 运行时状态 (记录ID INTEGER PRIMARY KEY AUTOINCREMENT, 机器人标志 TEXT NOT NULL,
            记录时间 REAL NOT NULL, 状态类型 TEXT NOT NULL, 状态值 TEXT NOT NULL);
        CREATE TABLE 任务日志 (记录ID INTEGER PRIMARY KEY AUTOINCREMENT, 机器人标志 TEXT NOT NULL,
            日志内容 TEXT, 记录时间 REAL NOT NULL, 下次超时 REAL NOT NULL);
        CREATE TABLE 机器人设置 (机器人标志 TEXT PRIMARY KEY, 设置JSON TEXT);
    """)
    for 标志, 设置 in 设置表.items():
        conn.execute("INSERT INTO 机器人设置 VALUES (?, ?)", (标志, json.dumps(设置)))
    for 标志, 内容, 时间 in 日志:
        conn.execute("INSERT INTO 任务日志 (机器人标志, 日志内容, 记录时间, 下次超时) VALUES (?,?,?,?)",
                     (标志, 内容, 时间, 时间 + 60))
    for 标志, 类型, 值 in 状态:
        conn.execute("INSERT INTO 运行时状态 (机器人标志, 记录时间, 状态类型, 状态值) VALUES (?,?,?,?)",
                     (标志, 1.0, 类型, json.dumps(值)))
    conn.commit()
    conn.close()


class 单账号迁移测试(unittest.TestCase):
    def setUp(self):
        self.目录 = tempfile.mkdtemp()
        self.路径 = os.path.join(self.目录, "任务系统.db")

    def test_只有一份配置时数据原样保留且有备份(self):
        _建旧库(self.路径, {"robot_1": {"欲进攻的最小资源": 123456}},
                [("robot_1", "旧日志", 100.0)], [("robot_1", "家乡资源", {"金币": 5})])
        库 = 任务数据库(self.路径)
        self.assertEqual(库.获取设置().欲进攻的最小资源, 123456)
        self.assertEqual(库.读取最后日志().日志内容, "旧日志")
        self.assertEqual(库.获取最新完整状态().状态数据["家乡资源"], {"金币": 5})
        self.assertTrue(os.path.isfile(self.路径 + ".bak_单账号迁移"))

    def test_多份配置时保留最近有日志的那份(self):
        _建旧库(
            self.路径,
            {"robot_1": {"欲进攻的最小资源": 1}, "主号": {"欲进攻的最小资源": 2}},
            [("robot_1", "旧", 100.0), ("主号", "新", 200.0)],
            [("robot_1", "家乡资源", {"金币": 1}), ("主号", "家乡资源", {"金币": 2})],
        )
        库 = 任务数据库(self.路径)
        self.assertEqual(库.获取设置().欲进攻的最小资源, 2)
        self.assertEqual([项.日志内容 for 项 in 库.查询日志历史(起始时间=0, 截止时间=1e12)], ["新"])
        self.assertEqual(库.获取最新完整状态().状态数据["家乡资源"], {"金币": 2})

    def test_没有日志时优先旧版兼容标志(self):
        _建旧库(self.路径, {"b": {"欲进攻的最小资源": 1}, 旧版兼容标志: {"欲进攻的最小资源": 3}}, [], [])
        self.assertEqual(任务数据库(self.路径).获取设置().欲进攻的最小资源, 3)

    def test_迁移后旧版本的查询写法仍然可用(self):
        _建旧库(self.路径, {"robot_1": {}}, [], [])
        库 = 任务数据库(self.路径)
        库.记录日志("新版写的", 0)
        库.更新状态("测试", {"a": 1})
        conn = sqlite3.connect(self.路径)
        self.assertEqual(conn.execute(
            "SELECT 日志内容 FROM 任务日志 WHERE 机器人标志 = ?", (旧版兼容标志,)).fetchone()[0], "新版写的")
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) FROM 运行时状态 WHERE 机器人标志 = ?", (旧版兼容标志,)).fetchone()[0], 1)
        conn.close()

    def test_再次打开不会重复迁移(self):
        _建旧库(self.路径, {"robot_1": {"欲进攻的最小资源": 7}}, [("robot_1", "x", 1.0)], [])
        任务数据库(self.路径)
        os.remove(self.路径 + ".bak_单账号迁移")
        库 = 任务数据库(self.路径)
        self.assertFalse(os.path.exists(self.路径 + ".bak_单账号迁移"))
        self.assertEqual(库.获取设置().欲进攻的最小资源, 7)

    def test_保存设置只留一份(self):
        库 = 任务数据库(self.路径)
        设置 = 库.获取设置()
        设置.欲进攻的最小资源 = 11
        库.保存设置(设置)
        设置.欲进攻的最小资源 = 22
        库.保存设置(设置)
        conn = sqlite3.connect(self.路径)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM 机器人设置").fetchone()[0], 1)
        conn.close()
        self.assertEqual(库.获取设置().欲进攻的最小资源, 22)


if __name__ == "__main__":
    unittest.main()
