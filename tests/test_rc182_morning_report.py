"""rc182 第 12 项：过夜挂机早报汇总离线单测。"""
from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from 应用.过夜早报 import (
    生成过夜早报,
    落盘过夜早报,
    保存过夜早报文件,
    格式化早报摘要行,
    早报文件路径,
)
from 数据库.任务数据库 import 任务数据库
from 线程.自动化机器人 import 自动化机器人


def _时间戳(文本: str) -> float:
    return datetime.strptime(文本, "%Y-%m-%d %H:%M:%S").timestamp()


class 过夜早报测试(unittest.TestCase):
    def setUp(self):
        self._临时目录 = tempfile.TemporaryDirectory()
        self.根 = Path(self._临时目录.name)
        self.库 = 任务数据库(str(self.根 / "overnight.db"))
        self.机器人 = "robot_overnight"

    def tearDown(self):
        self._临时目录.cleanup()

    def _写入日志(self, 时间: float, 内容: str):
        with self.库._获取连接() as conn:
            conn.execute(
                "INSERT INTO 任务日志 (机器人标志, 日志内容, 记录时间, 下次超时) VALUES (?, ?, ?, ?)",
                (self.机器人, 内容, float(时间), float(时间) + 60.0),
            )
            conn.commit()

    def _写入状态时间(self, 状态类型: str, 数据: dict, 时间: float):
        import json

        with self.库._获取连接() as conn:
            conn.execute(
                "INSERT INTO 运行时状态 (机器人标志, 状态类型, 状态值, 记录时间) VALUES (?, ?, ?, ?)",
                (self.机器人, 状态类型, json.dumps(数据, ensure_ascii=False), float(时间)),
            )
            conn.commit()

    def test_模拟过夜库聚合主夜战绩收益刷墙与待命停机准确(self):
        现在 = _时间戳("2026-12-04 08:00:00")
        t1 = _时间戳("2026-12-04 01:10:00")
        t2 = _时间戳("2026-12-04 02:20:00")
        t3 = _时间戳("2026-12-04 03:30:00")

        # 主世界 2 场战斗 + 收益（跨 2 个活跃小时）
        self._写入日志(t1, "战斗结果：胜利；星数：2；摧毁率：78%；当前胜率：100.0%；英雄技能：无；正常")
        self._写入日志(t1 + 5, "本场资源净变化：金币 +800000，圣水 +600000，黑油 +4000")
        self._写入日志(t2, "战斗结果：失败；星数：0；摧毁率：42%；当前胜率：50.0%；英雄技能：无；低星")
        self._写入日志(t2 + 5, "本场资源净变化：金币 +200000，圣水 +200000，黑油 +1000")

        # 夜世界 2.0 战绩（3 场：1★ 55%、3★ 100%、6★ 200%）
        self._写入日志(t1 + 60, "夜世界战绩：本次 1★ 55%｜均星 1.0★｜均摧毁 55.0%｜≥3★ 占比 0.0%；英雄技能：无；夜世界")
        self._写入日志(t2 + 60, "夜世界战绩：本次 3★ 100%｜均星 2.0★｜均摧毁 77.5%｜≥3★ 占比 50.0%；英雄技能：无；夜世界")
        self._写入日志(t3, "夜世界战绩：本次 6★ 200%｜均星 3.3★｜均摧毁 118.3%｜≥3★ 占比 66.7%；英雄技能：无；夜世界")

        # 刷墙：主世界 3 块、夜世界 2 块
        for i in range(3):
            self._写入状态时间("城墙升级记录", {"状态": "已提交升级", "序号": i}, t1 + 100 + i)
        self._写入日志(t2 + 100, "夜世界满仓刷墙已成功升级第 1 块城墙，复核剩余资源")
        self._写入日志(t2 + 120, "夜世界满仓刷墙已成功升级第 2 块城墙，复核剩余资源")

        # 过夜运行看板 + 待命/停机/重启/告警
        self.库.更新状态(
            self.机器人,
            "过夜运行看板",
            {
                "待命次数": 2,
                "恢复已用": 1,
                "恢复上限": 5,
                "恢复剩余": 4,
                "OCR失败率": 1.5,
                "平均下兵耗时秒": 24.3,
            },
        )
        self._写入日志(t2 + 200, "安全待命断线重连第1/5次")
        self._写入日志(t3 + 10, "[待命告警] 未知页面待命超3分钟")
        self._写入日志(t3 + 60, "页面恢复失败，已停止后续任务")

        早报 = 生成过夜早报(self.库, self.机器人, 窗口小时=12, 现在=现在)
        self.assertEqual(早报.日期, "2026-12-04")
        self.assertEqual(早报.主世界["总场次"], 2)
        self.assertEqual(早报.主世界["胜率"], 50.0)
        self.assertEqual(早报.主世界["总掠夺金币"], 1_000_000)
        self.assertEqual(早报.主世界["每小时金币"], 500_000.0)
        self.assertEqual(早报.主世界["每小时圣水"], 400_000.0)
        self.assertEqual(早报.主世界["每小时黑油"], 2500.0)

        self.assertEqual(早报.夜世界["完成场次"], 3)
        self.assertEqual(早报.夜世界["统计口径"], "夜世界2.0星数摧毁率")
        self.assertEqual(早报.夜世界["三星期望达成率"], 66.7)
        self.assertAlmostEqual(早报.夜世界["平均星数"], 3.33, places=2)

        self.assertEqual(早报.刷墙, {"主世界": 3, "夜世界": 2, "合计": 5})
        self.assertEqual(早报.过夜看板["待命次数"], 2)
        self.assertEqual(早报.重启次数, 1)
        self.assertEqual(早报.停机次数, 1)
        self.assertTrue(any("待命告警" in 项 for 项 in 早报.关键告警))

        行数 = len(早报.文本.splitlines())
        self.assertTrue(6 <= 行数 <= 10, 早报.文本)
        摘要 = 格式化早报摘要行(早报.to_dict())
        self.assertIn("2026-12-04", 摘要)
        self.assertIn("刷墙 5 块", 摘要)

    def test_空库优雅降级不报错(self):
        现在 = _时间戳("2026-12-04 08:00:00")
        早报 = 生成过夜早报(self.库, self.机器人, 窗口小时=12, 现在=现在)
        self.assertEqual(早报.主世界["总场次"], 0)
        self.assertEqual(早报.夜世界["完成场次"], 0)
        self.assertEqual(早报.刷墙["合计"], 0)
        self.assertEqual(早报.停机次数, 0)
        self.assertEqual(格式化早报摘要行(None), "过夜早报：暂无记录")

    def test_落盘按日去重且绝不删除历史早报文件(self):
        早报目录 = self.根 / "早报"
        早报目录.mkdir(parents=True, exist_ok=True)
        历史文件 = 早报目录 / "morning_report_2026-12-01.md"
        历史内容 = "# 历史早报不可删除\n"
        历史文件.write_text(历史内容, encoding="utf-8")

        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.机器人标志 = self.机器人
        机器人.数据库 = self.库
        上下文 = SimpleNamespace(数据库=self.库, 机器人标志=self.机器人)

        # 07:00 未到 07:30，不自动生成
        早 = _时间戳("2026-12-04 07:00:00")
        self.assertFalse(机器人._检查晨间自动早报(上下文, 现在=早, 数据根目录=self.根))
        self.assertFalse(早报文件路径("2026-12-04", self.机器人, 数据根目录=self.根).exists())

        # 07:35 首次检查自动生成并落盘
        晨1 = _时间戳("2026-12-04 07:35:00")
        self.assertTrue(机器人._检查晨间自动早报(上下文, 现在=晨1, 数据根目录=self.根))
        当日文件 = 早报文件路径("2026-12-04", self.机器人, 数据根目录=self.根)
        self.assertTrue(当日文件.is_file())
        self.assertIn("COCauto 过夜挂机早报（2026-12-04）", 当日文件.read_text(encoding="utf-8"))

        # 同日 08:00 再次检查（甚至换新机器人实例）因按日去重不再重复自动落盘
        晨2 = _时间戳("2026-12-04 08:00:00")
        self.assertFalse(机器人._检查晨间自动早报(上下文, 现在=晨2, 数据根目录=self.根))
        新机器人 = 自动化机器人.__new__(自动化机器人)
        新机器人.机器人标志 = self.机器人
        新机器人.数据库 = self.库
        self.assertFalse(新机器人._检查晨间自动早报(上下文, 现在=晨2, 数据根目录=self.根))

        # 历史早报文件 100% 保留，绝不删除
        self.assertTrue(历史文件.is_file())
        self.assertEqual(历史文件.read_text(encoding="utf-8"), 历史内容)

    def test_不同机器人同日生成早报文件名隔离且互不覆盖(self):
        现在 = _时间戳("2026-12-04 08:00:00")
        _, 路径1 = 落盘过夜早报(
            self.库, "robot_alpha", 现在=现在, 触发原因="晨间定时汇总", 数据根目录=self.根
        )
        _, 路径2 = 落盘过夜早报(
            self.库, "robot/beta:2", 现在=现在, 触发原因="晨间定时汇总", 数据根目录=self.根
        )
        self.assertIsNotNone(路径1)
        self.assertIsNotNone(路径2)
        self.assertNotEqual(路径1, 路径2)
        self.assertEqual(路径1.parent, self.根 / "早报")
        self.assertEqual(路径2.parent, self.根 / "早报")
        self.assertIn("robot_alpha", 路径1.name)
        self.assertIn("robot_beta_2", 路径2.name)
        self.assertIn("robot_alpha", 路径1.read_text(encoding="utf-8"))
        self.assertIn("robot/beta:2", 路径2.read_text(encoding="utf-8"))

    def test_同机器人同日文件已存在时绝不覆盖原文件(self):
        现在 = _时间戳("2026-12-04 08:00:00")
        目标 = 早报文件路径("2026-12-04", self.机器人, 数据根目录=self.根)
        目标.parent.mkdir(parents=True, exist_ok=True)
        原内容 = "# 已有早报绝不可覆盖\n"
        目标.write_text(原内容, encoding="utf-8")

        早报 = 生成过夜早报(self.库, self.机器人, 现在=现在, 触发原因="手动触发")
        # 存在时跳过=True：返回原路径且原内容零修改
        跳过路径 = 保存过夜早报文件(早报, 数据根目录=self.根, 存在时跳过=True)
        self.assertEqual(跳过路径, 目标)
        self.assertEqual(目标.read_text(encoding="utf-8"), 原内容)

        # 存在时跳过=False：写入不冲突后缀新文件，原文件内容仍零修改
        新路径 = 保存过夜早报文件(早报, 数据根目录=self.根, 存在时跳过=False)
        self.assertNotEqual(新路径, 目标)
        self.assertTrue(新路径.name.endswith("_2.md"))
        self.assertTrue(新路径.is_file())
        self.assertEqual(目标.read_text(encoding="utf-8"), 原内容)

    def test_凌晨自动休息不占0730晨间早报去重名额(self):
        机器人 = 自动化机器人.__new__(自动化机器人)
        机器人.机器人标志 = self.机器人
        机器人.数据库 = self.库
        上下文 = SimpleNamespace(数据库=self.库, 机器人标志=self.机器人)

        # 02:30 自动休息触发生成早报
        凌晨 = _时间戳("2026-12-04 02:30:00")
        休息结果, 休息路径 = 机器人._生成并落盘过夜早报(
            上下文,
            "进入自动休息窗口",
            现在=凌晨,
            按日去重=True,
            数据根目录=self.根,
        )
        self.assertIsNotNone(休息结果)
        self.assertIsNotNone(休息路径)
        self.assertTrue(休息路径.is_file())
        休息内容 = 休息路径.read_text(encoding="utf-8")

        # 当天 07:35 晨间定时检查仍应正常生成并落盘（绝不跳过、绝不覆盖 02:30 文件）
        晨1 = _时间戳("2026-12-04 07:35:00")
        self.assertTrue(机器人._检查晨间自动早报(上下文, 现在=晨1, 数据根目录=self.根))
        早报文件们 = sorted((self.根 / "早报").glob("morning_report_2026-12-04_*.md"))
        self.assertEqual(len(早报文件们), 2)
        self.assertEqual(休息路径.read_text(encoding="utf-8"), 休息内容)

        # 当天 08:00 再次检查（含新机器人实例）晨间去重生效，不再重复生成
        晨2 = _时间戳("2026-12-04 08:00:00")
        self.assertFalse(机器人._检查晨间自动早报(上下文, 现在=晨2, 数据根目录=self.根))
        新机器人 = 自动化机器人.__new__(自动化机器人)
        新机器人.机器人标志 = self.机器人
        新机器人.数据库 = self.库
        self.assertFalse(新机器人._检查晨间自动早报(上下文, 现在=晨2, 数据根目录=self.根))
        self.assertEqual(
            len(list((self.根 / "早报").glob("morning_report_2026-12-04_*.md"))), 2
        )


if __name__ == "__main__":
    unittest.main()
