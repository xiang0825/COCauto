"""rc182 第 11 项：截图存储瘦身（JPG）与目录总容量上限停写（严禁删旧图）离线单测。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np

from 应用 import 异常留证
from 应用.现场图服务 import 现场图服务
from 任务流程.基础任务框架 import 任务上下文
from 任务流程.夜世界.夜世界打鱼.现场截图 import 保存夜世界现场截图


def _生成纹理图(高: int = 600, 宽: int = 800) -> np.ndarray:
    rng = np.random.default_rng(182)
    渐变 = np.linspace(0, 255, 宽, dtype=np.uint8)
    基底 = np.tile(渐变, (高, 1))
    噪点 = rng.integers(0, 40, size=(高, 宽, 3), dtype=np.uint8)
    图 = np.stack([基底, np.flipud(基底), np.roll(基底, 120, axis=1)], axis=-1)
    return cv2.add(图, 噪点)


class 截图存储瘦身与满额停写测试(unittest.TestCase):
    def setUp(self):
        异常留证._上次留证.clear()
        异常留证._已提示容量上限目录.clear()
        异常留证.失效目录字节缓存()

    def _构造上下文(self):
        上下文 = 任务上下文.__new__(任务上下文)
        上下文.机器人标志 = "robot_storage"
        上下文.置脚本状态 = Mock()
        上下文.记录警告 = Mock()
        上下文.消息队列 = None
        上下文._内存保护已触发 = False
        上下文._待命现场截图序号 = 0
        return 上下文

    def test_待命与夜世界与异常现场新截图为JPG且体积远小于PNG并可读回(self):
        图 = _生成纹理图(600, 800)
        ok_png, png_buf = cv2.imencode(".png", 图)
        self.assertTrue(ok_png)
        png大小 = len(png_buf.tobytes())

        with tempfile.TemporaryDirectory() as 临时目录:
            根 = Path(临时目录)
            待命目录 = 根 / "待命现场"
            上下文 = self._构造上下文()

            待命路径 = 上下文.保存待命现场截图("待命测试", 屏幕图像=图, 截图目录=待命目录)
            self.assertIsNotNone(待命路径)
            self.assertEqual(待命路径.suffix.lower(), ".jpg")
            self.assertLess(待命路径.stat().st_size, png大小 * 0.5)
            读回1 = cv2.imdecode(np.fromfile(str(待命路径), dtype=np.uint8), cv2.IMREAD_COLOR)
            self.assertIsNotNone(读回1)
            self.assertEqual(读回1.shape, 图.shape)

            夜路径 = 保存夜世界现场截图(上下文, "下兵", 图, 截图目录=待命目录)
            self.assertIsNotNone(夜路径)
            self.assertEqual(夜路径.suffix.lower(), ".jpg")
            self.assertLess(夜路径.stat().st_size, png大小 * 0.5)
            读回2 = cv2.imdecode(np.fromfile(str(夜路径), dtype=np.uint8), cv2.IMREAD_COLOR)
            self.assertIsNotNone(读回2)
            self.assertEqual(读回2.shape, 图.shape)

            留证目录 = 异常留证.写入异常现场(
                "20261204_080000_001_未知页面",
                "未知页面",
                "测试取证",
                机器人标志="r1",
                当前图像=图,
                根目录=根,
            )
            self.assertIsNotNone(留证目录)
            当前图 = 留证目录 / "当前.jpg"
            self.assertTrue(当前图.is_file())
            self.assertFalse((留证目录 / "当前.png").exists())
            self.assertLess(当前图.stat().st_size, png大小 * 0.5)
            读回3 = cv2.imdecode(np.fromfile(str(当前图), dtype=np.uint8), cv2.IMREAD_COLOR)
            self.assertIsNotNone(读回3)
            self.assertEqual(读回3.shape, 图.shape)

    def test_待命现场达到总容量上限停写且零删除旧图并去重日志(self):
        图 = _生成纹理图(120, 160)
        with tempfile.TemporaryDirectory() as 临时目录:
            目录 = Path(临时目录)
            旧1 = 目录 / "standby_old_001.png"
            旧2 = 目录 / "night_old_001.jpg"
            旧1.write_bytes(b"A" * 600_000)
            旧2.write_bytes(b"B" * 600_000)
            原清单 = {p.name: p.read_bytes() for p in 目录.iterdir()}

            上下文 = self._构造上下文()
            # 总字节 1.2 MB >= 上限 1.0 MB，必须停写且零删除
            r1 = 上下文.保存待命现场截图("超限1", 屏幕图像=图, 截图目录=目录, 容量上限MB=1.0)
            r2 = 上下文.保存待命现场截图("超限2", 屏幕图像=图, 截图目录=目录, 容量上限MB=1.0)
            r3 = 保存夜世界现场截图(上下文, "超限3", 图, 截图目录=目录, 容量上限MB=1.0)

            self.assertIsNone(r1)
            self.assertIsNone(r2)
            self.assertIsNone(r3)
            现清单 = {p.name: p.read_bytes() for p in 目录.iterdir()}
            self.assertEqual(现清单, 原清单)

            # 容量超限提醒只写一次（去重）
            超限日志 = [
                str(c.args[0])
                for c in 上下文.置脚本状态.call_args_list
                if "总容量已达上限" in str(c.args[0])
            ]
            self.assertEqual(len(超限日志), 1)
            self.assertIn("未删除任何旧图", 超限日志[0])

    def test_异常现场达到总容量上限停写且绝不删除已有目录(self):
        图 = _生成纹理图(120, 160)
        with tempfile.TemporaryDirectory() as 临时目录:
            根 = Path(临时目录)
            旧子目录 = 根 / "异常现场" / "20261203_010101_001_旧异常"
            旧子目录.mkdir(parents=True)
            旧文件 = 旧子目录 / "当前.png"
            旧内容 = b"X" * 1_200_000
            旧文件.write_bytes(旧内容)

            日志记录: list[str] = []
            r1 = 异常留证.写入异常现场(
                "20261204_080000_001_新异常",
                "新异常",
                "容量超限测试",
                当前图像=图,
                根目录=根,
                容量上限MB=1.0,
                日志回调=日志记录.append,
            )
            r2 = 异常留证.写入异常现场(
                "20261204_080100_001_新异常2",
                "新异常",
                "容量超限测试2",
                当前图像=图,
                根目录=根,
                容量上限MB=1.0,
                日志回调=日志记录.append,
            )
            self.assertIsNone(r1)
            self.assertIsNone(r2)
            # 原有留证目录与文件内容 100% 保持不变（零删除）
            self.assertTrue(旧文件.is_file())
            self.assertEqual(旧文件.read_bytes(), 旧内容)
            self.assertEqual(len(异常留证.列出留证目录(根)), 1)
            self.assertEqual(len(日志记录), 1)
            self.assertIn("未删除任何旧图", 日志记录[0])

    def test_现场图服务兼容列出JPG与历史PNG(self):
        with tempfile.TemporaryDirectory() as 临时目录:
            数据根 = Path(临时目录)
            待命 = 数据根 / "待命现场"
            待命.mkdir(parents=True)
            (待命 / "standby_20261203_230000_001_0001.png").write_bytes(b"oldpng")
            (待命 / "standby_20261204_080000_001_0002.jpg").write_bytes(b"newjpg")
            (待命 / "night_下兵_20261204_080500_001.jpg").write_bytes(b"nightjpg")

            条目 = 现场图服务(数据根).扫描全部()
            文件名列表 = [项.文件名 for 项 in 条目]
            self.assertEqual(len(条目), 3)
            self.assertIn("standby_20261203_230000_001_0001.png", 文件名列表)
            self.assertIn("standby_20261204_080000_001_0002.jpg", 文件名列表)
            self.assertIn("night_下兵_20261204_080500_001.jpg", 文件名列表)

    def test_异常现场超容量且超份数时先轮转再判容量不永久锁死(self):
        图 = _生成纹理图(120, 160)
        with tempfile.TemporaryDirectory() as 临时目录:
            根 = Path(临时目录)
            # 预置 3 份旧 PNG（每份 450KB，共 1.35MB > 1.0MB 上限），保留份数为 2
            for 序号 in (1, 2, 3):
                旧目录 = 根 / "异常现场" / f"20261203_01010{序号}_001_旧异常"
                旧目录.mkdir(parents=True)
                (旧目录 / "当前.png").write_bytes(b"P" * 450_000)

            日志记录: list[str] = []
            新目录 = 异常留证.写入异常现场(
                "20261204_080000_001_新异常",
                "新异常",
                "先轮转再判容量",
                当前图像=图,
                根目录=根,
                保留份数=2,
                容量上限MB=1.0,
                日志回调=日志记录.append,
            )
            self.assertIsNotNone(新目录)
            self.assertTrue((新目录 / "当前.jpg").is_file())
            剩余 = 异常留证.列出留证目录(根)
            self.assertEqual(len(剩余), 2)
            self.assertIn(新目录, 剩余)
            self.assertEqual(日志记录, [])

    def test_机器人留证入口传日志回调满额停写必有日志提示(self):
        from unittest.mock import patch
        from 数据库.任务数据库 import 任务数据库
        from 线程.自动化机器人 import 自动化机器人

        图 = _生成纹理图(120, 160)
        with tempfile.TemporaryDirectory() as 临时目录:
            根 = Path(临时目录)
            旧子目录 = 根 / "异常现场" / "20261203_010101_001_旧异常"
            旧子目录.mkdir(parents=True)
            (旧子目录 / "当前.png").write_bytes(b"X" * 1_200_000)

            机器人 = 自动化机器人.__new__(自动化机器人)
            机器人.机器人标志 = "robot_cb"
            机器人.数据库 = SimpleNamespace(
                文件路径=任务数据库.默认数据库路径(),
                获取机器人设置=lambda _标志: SimpleNamespace(异常现场保留份数=30),
                查询日志历史=lambda _标志, 最大条数=40: [],
            )
            机器人.记录日志 = Mock()

            原写入 = 异常留证.写入异常现场

            def 代理写入(*args, **kwargs):
                kwargs["根目录"] = 根
                kwargs["容量上限MB"] = 1.0
                return 原写入(*args, **kwargs)

            with patch.object(异常留证, "写入异常现场", side_effect=代理写入):
                已入队 = 机器人.保存异常现场("未知页面", "容量超限日志回调验证", 当前图像=图)
                self.assertTrue(已入队)
                self.assertTrue(异常留证.等待后台空闲(5.0))

            停写日志 = [
                str(c.args[0])
                for c in 机器人.记录日志.call_args_list
                if "总容量已达上限" in str(c.args[0])
            ]
            self.assertEqual(len(停写日志), 1)
            self.assertIn("未删除任何旧图", 停写日志[0])

    def test_异常现场连续写入仅首次全扫目录后续走缓存增量更新(self):
        from unittest.mock import patch

        图 = _生成纹理图(120, 160)
        with tempfile.TemporaryDirectory() as 临时目录:
            根 = Path(临时目录)
            原扫描 = 异常留证.计算目录总字节数
            with patch.object(异常留证, "计算目录总字节数", wraps=原扫描) as 扫描监听:
                for i in range(4):
                    目录 = 异常留证.写入异常现场(
                        f"20261204_08000{i}_001_缓存测试",
                        "缓存测试",
                        f"第{i + 1}次",
                        当前图像=图,
                        根目录=根,
                        保留份数=30,
                        容量上限MB=150.0,
                    )
                    self.assertIsNotNone(目录)
                # 连续 4 次写入（无轮转删除），仅首次查询触发 1 次全目录扫描
                self.assertEqual(扫描监听.call_count, 1)

            异常根 = 异常留证.异常现场根目录(根)
            缓存值 = 异常留证.获取目录总字节数(异常根)
            实际值 = 原扫描(异常根)
            self.assertEqual(缓存值, 实际值)

    def test_异常现场满额停写后手动清理目录自动重扫恢复并复位去重提示(self):
        import shutil
        from unittest.mock import patch

        图 = _生成纹理图(120, 160)
        with tempfile.TemporaryDirectory() as 临时目录:
            根 = Path(临时目录)
            异常根 = 异常留证.异常现场根目录(根)
            原扫描 = 异常留证.计算目录总字节数
            日志记录: list[str] = []

            with patch.object(异常留证, "计算目录总字节数", wraps=原扫描) as 扫描监听:
                # 正常未满额连续写入两次：仅首次建缓存扫盘，第二次走缓存不重扫
                d1 = 异常留证.写入异常现场(
                    "20261204_090001_001_恢复测试",
                    "恢复测试",
                    "第1次",
                    当前图像=图,
                    根目录=根,
                    容量上限MB=0.5,
                    日志回调=日志记录.append,
                )
                d2 = 异常留证.写入异常现场(
                    "20261204_090002_001_恢复测试",
                    "恢复测试",
                    "第2次",
                    当前图像=图,
                    根目录=根,
                    容量上限MB=0.5,
                    日志回调=日志记录.append,
                )
                self.assertIsNotNone(d1)
                self.assertIsNotNone(d2)
                self.assertEqual(扫描监听.call_count, 1)

                # 写满至超限：构造占满目录的旧留证后写入触发停写与第 1 次去重提示
                满额目录 = 异常根 / "20261204_090003_001_占满"
                满额目录.mkdir(parents=True)
                (满额目录 / "当前.jpg").write_bytes(b"F" * 600_000)
                异常留证.累加目录字节缓存(异常根, 600_000)

                r_full1 = 异常留证.写入异常现场(
                    "20261204_090004_001_超限1",
                    "恢复测试",
                    "超限1",
                    当前图像=图,
                    根目录=根,
                    容量上限MB=0.5,
                    日志回调=日志记录.append,
                )
                r_full2 = 异常留证.写入异常现场(
                    "20261204_090005_001_超限2",
                    "恢复测试",
                    "超限2",
                    当前图像=图,
                    根目录=根,
                    容量上限MB=0.5,
                    日志回调=日志记录.append,
                )
                self.assertIsNone(r_full1)
                self.assertIsNone(r_full2)
                self.assertEqual(len(日志记录), 1)
                重扫前次数 = 扫描监听.call_count

                # 模拟主人手动删除目录里的旧文件释放空间
                for 子目录 in list(异常根.iterdir()):
                    shutil.rmtree(子目录)

                # 下一次写入自动强制重扫目录、恢复正常写入成功并复位去重标志
                d_ok = 异常留证.写入异常现场(
                    "20261204_090006_001_恢复成功",
                    "恢复测试",
                    "清理后恢复",
                    当前图像=图,
                    根目录=根,
                    容量上限MB=0.5,
                    日志回调=日志记录.append,
                )
                self.assertIsNotNone(d_ok)
                self.assertTrue((d_ok / "当前.jpg").is_file())
                self.assertGreater(扫描监听.call_count, 重扫前次数)

                # 恢复后再正常写入一次，未满额应继续走缓存不重扫
                恢复后扫描次数 = 扫描监听.call_count
                d_ok2 = 异常留证.写入异常现场(
                    "20261204_090007_001_缓存继续",
                    "恢复测试",
                    "恢复后缓存写入",
                    当前图像=图,
                    根目录=根,
                    容量上限MB=0.5,
                    日志回调=日志记录.append,
                )
                self.assertIsNotNone(d_ok2)
                self.assertEqual(扫描监听.call_count, 恢复后扫描次数)

                # 再次写满后，停写去重提示应能重新触发（累计第 2 条）
                满额目录2 = 异常根 / "20261204_090008_001_再占满"
                满额目录2.mkdir(parents=True)
                (满额目录2 / "当前.jpg").write_bytes(b"G" * 600_000)
                异常留证.累加目录字节缓存(异常根, 600_000)

                r_full3 = 异常留证.写入异常现场(
                    "20261204_090009_001_再次超限",
                    "恢复测试",
                    "再次超限",
                    当前图像=图,
                    根目录=根,
                    容量上限MB=0.5,
                    日志回调=日志记录.append,
                )
                self.assertIsNone(r_full3)
                self.assertEqual(len(日志记录), 2)

    def test_待命与夜世界现场满额停写后手动清理目录自动重扫恢复并复位去重提示(self):
        from unittest.mock import patch

        图 = _生成纹理图(120, 160)
        with tempfile.TemporaryDirectory() as 临时目录:
            目录 = Path(临时目录)
            上下文 = self._构造上下文()
            原扫描 = 异常留证.计算目录总字节数

            def 统计超限日志数() -> int:
                return sum(
                    1
                    for c in 上下文.置脚本状态.call_args_list
                    if "总容量已达上限" in str(c.args[0])
                )

            with patch.object(异常留证, "计算目录总字节数", wraps=原扫描) as 扫描监听:
                # 正常未满额连续写入（待命 + 夜世界）：仅首次建缓存扫盘
                p1 = 上下文.保存待命现场截图("正常1", 屏幕图像=图, 截图目录=目录, 容量上限MB=0.5)
                p2 = 保存夜世界现场截图(上下文, "正常2", 图, 截图目录=目录, 容量上限MB=0.5)
                self.assertIsNotNone(p1)
                self.assertIsNotNone(p2)
                self.assertEqual(扫描监听.call_count, 1)

                # 写满至超限：触发停写与第 1 次去重提示
                大文件 = 目录 / "standby_big_001.jpg"
                大文件.write_bytes(b"Z" * 600_000)
                异常留证.累加目录字节缓存(目录, 600_000)

                self.assertIsNone(
                    上下文.保存待命现场截图("满额1", 屏幕图像=图, 截图目录=目录, 容量上限MB=0.5)
                )
                self.assertIsNone(
                    保存夜世界现场截图(上下文, "满额2", 图, 截图目录=目录, 容量上限MB=0.5)
                )
                self.assertEqual(统计超限日志数(), 1)
                重扫前次数 = 扫描监听.call_count

                # 模拟主人手动删掉目录里的文件释放空间
                for 文件 in list(目录.iterdir()):
                    文件.unlink()

                # 下一次写入自动强制重扫、恢复正常写入成功并复位去重标志
                p3 = 保存夜世界现场截图(上下文, "清理后恢复", 图, 截图目录=目录, 容量上限MB=0.5)
                self.assertIsNotNone(p3)
                self.assertTrue(p3.is_file())
                self.assertGreater(扫描监听.call_count, 重扫前次数)

                # 未满额继续写入走缓存不重扫
                恢复后扫描次数 = 扫描监听.call_count
                p4 = 上下文.保存待命现场截图("恢复后缓存写入", 屏幕图像=图, 截图目录=目录, 容量上限MB=0.5)
                self.assertIsNotNone(p4)
                self.assertEqual(扫描监听.call_count, 恢复后扫描次数)

                # 再次写满后去重提示应能重新触发（累计第 2 条）
                大文件2 = 目录 / "night_big_002.jpg"
                大文件2.write_bytes(b"Y" * 600_000)
                异常留证.累加目录字节缓存(目录, 600_000)

                self.assertIsNone(
                    上下文.保存待命现场截图("再次满额", 屏幕图像=图, 截图目录=目录, 容量上限MB=0.5)
                )
                self.assertEqual(统计超限日志数(), 2)


if __name__ == "__main__":
    unittest.main()
