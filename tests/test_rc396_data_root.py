"""rc396：设了 COCAUTO_DATA_ROOT，打包版也不碰用户真正的数据（以前数据库、模型缓存、问题包不看它）。"""

import runpy
import sys
from pathlib import Path

import pytest

from 工具包 import 运行路径
from 应用 import 问题包
from 数据库.任务数据库 import 任务数据库


@pytest.fixture
def 打包版(monkeypatch, tmp_path):
    家 = tmp_path / "家"
    家.mkdir()
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setenv("HOME", str(家))
    monkeypatch.delenv("COCAUTO_DB_PATH", raising=False)
    monkeypatch.delenv("COCAUTO_ACCOUNT_ID", raising=False)
    for 名 in ("SSL_CERT_FILE", "PYTHONUTF8", "PYTHONIOENCODING"):      # 启动钩子会写这几个，测完要还原
        monkeypatch.setenv(名, "utf-8" if 名 == "PYTHONIOENCODING" else "1")
    monkeypatch.chdir(tmp_path)
    return 家


def test_设了数据目录就全跟着走(打包版, monkeypatch, tmp_path):
    根 = tmp_path / "隔离"
    monkeypatch.setenv("COCAUTO_DATA_ROOT", str(根))
    runpy.run_path(str(Path(__file__).resolve().parents[1] / "打包运行时.py"))
    assert Path.cwd().resolve() == 根.resolve() and (根 / "数据库").is_dir()
    assert Path(任务数据库.默认数据库路径()) == 根 / "数据库" / "任务系统.db"
    assert 问题包.默认输出目录() == 根 / "问题包"
    assert 运行路径.可写数据根目录() == 运行路径.打包版数据根目录() == 根
    assert not (打包版 / "Library").exists()


def test_没设就跟以前一样(打包版, monkeypatch):
    monkeypatch.delenv("COCAUTO_DATA_ROOT", raising=False)
    真 = 打包版 / "Library" / "Application Support" / "COCauto"
    runpy.run_path(str(Path(__file__).resolve().parents[1] / "打包运行时.py"))
    assert Path.cwd().resolve() == 真.resolve()
    assert Path(任务数据库.默认数据库路径()) == 真 / "数据库" / "任务系统.db"
    assert 问题包.默认输出目录() == 真 / "问题包"
