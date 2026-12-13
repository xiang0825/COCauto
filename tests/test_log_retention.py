"""在临时库验证会话日志的保留、读取和失败恢复。"""
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest

from 应用.问题包 import _提取前后日志窗口
from 数据库 import 日志轮转
from 数据库.任务数据库 import 任务数据库


def _导出多次(tmp_path, 数量=5):
    路径 = tmp_path / "任务系统.db"
    库 = 任务数据库(str(路径))
    for 序号 in range(数量):
        库.记录日志(f"会话{序号}", 0)
        assert 日志轮转.导出并清空任务日志(路径) == 1
    return 路径, 库


def test_多次重启保留旧名称并能读取所有会话(tmp_path):
    路径, _ = _导出多次(tmp_path)
    assert (tmp_path / "上次日志.bak.jsonl").is_file()
    assert (tmp_path / "上次日志.bak2.jsonl").is_file()
    assert (tmp_path / "上次日志.bak3.jsonl").is_file()
    assert len(list((tmp_path / "日志归档").glob("*.jsonl"))) == 2
    assert [内容 for _, 内容 in 日志轮转.读取最近日志(路径, 20)] == [
        f"会话{序号}" for 序号 in range(5)
    ]
    assert [内容 for _, 内容 in 日志轮转.读取最近日志(路径, 2)] == ["会话3", "会话4"]


def test_过期文件和总大小按规则清理(tmp_path, monkeypatch):
    路径, _ = _导出多次(tmp_path, 4)
    文件们 = 日志轮转.列出备份日志(tmp_path / 日志轮转.备份文件名)
    旧文件 = 文件们[-1]
    过期 = time.time() - 15 * 86400
    os.utime(旧文件, (过期, 过期))
    最新大小 = 文件们[0].stat().st_size
    monkeypatch.setattr(日志轮转, "备份总大小上限", 最新大小 * 2)
    日志轮转.整理备份日志(tmp_path / 日志轮转.备份文件名)
    剩余 = 日志轮转.列出备份日志(tmp_path / 日志轮转.备份文件名)
    assert not 旧文件.exists()
    assert sum(文件.stat().st_size for 文件 in 剩余) <= 最新大小 * 2
    assert 日志轮转.读取最近日志(路径, 1)[0][1] == "会话3"


def test_单份过大仍保留完整的最新日志行(tmp_path, monkeypatch):
    路径 = tmp_path / "任务系统.db"
    库 = 任务数据库(str(路径))
    for 序号 in range(10):
        库.记录日志(f"{序号}-" + "甲" * 30, 0)
    monkeypatch.setattr(日志轮转, "备份总大小上限", 420)
    assert 日志轮转.导出并清空任务日志(路径) == 10
    文件们 = 日志轮转.列出备份日志(tmp_path / 日志轮转.备份文件名)
    assert sum(文件.stat().st_size for 文件 in 文件们) <= 420
    结果 = 日志轮转.读取最近日志(路径, 20)
    assert 结果 and 结果[-1][1].startswith("9-")
    for 文件 in 文件们:
        for 行 in 文件.read_text(encoding="utf-8").splitlines():
            json.loads(行)


def test_裁剪位置刚好是行首时保留该行(tmp_path):
    路径 = tmp_path / "上次日志.bak.jsonl"
    路径.write_bytes(b"old\nnew\nlast\n")
    日志轮转._保留完整尾部(路径, len(b"new\nlast\n"))
    assert 路径.read_bytes() == b"new\nlast\n"


def test_归档失败后重试读取不会重复(tmp_path):
    路径, 库 = _导出多次(tmp_path, 3)
    库.记录日志("重试的行", 0)
    with patch("数据库.日志统计归档.归档待清空日志", side_effect=RuntimeError("归档失败")):
        with pytest.raises(RuntimeError):
            日志轮转.导出并清空任务日志(路径)
    assert 日志轮转.导出并清空任务日志(路径) == 1
    记录 = [内容 for _, 内容 in 日志轮转.读取最近日志(路径, 20)]
    assert 记录.count("重试的行") == 1
    assert 记录[:3] == ["会话0", "会话1", "会话2"]


def test_并发轮转不会覆盖备份或重复删除(tmp_path):
    路径, 库 = _导出多次(tmp_path, 4)
    库.记录日志("本次", 0)
    同时开始 = threading.Barrier(2)

    def 轮转():
        同时开始.wait()
        return 日志轮转.导出并清空任务日志(路径)

    with ThreadPoolExecutor(max_workers=2) as 池:
        结果 = list(池.map(lambda _: 轮转(), range(2)))
    assert sorted(结果) == [0, 1]
    assert [内容 for _, 内容 in 日志轮转.读取最近日志(路径, 20)] == [
        "会话0", "会话1", "会话2", "会话3", "本次",
    ]


def test_问题包窗口可以读取旧备份和归档且去重(tmp_path):
    路径, 库 = _导出多次(tmp_path, 5)
    窗口 = _提取前后日志窗口(库, tmp_path, time.time(), 窗口秒=120)
    assert len(窗口) == 5
    for 序号 in range(5):
        assert sum(f"会话{序号}" in 行 for 行 in 窗口) == 1
