"""剪贴板、正式版目录：两个系统都能用；源码运行不写正式版才写的东西。"""
import sys
from pathlib import Path

import pytest

from 工具包 import 剪贴板, 运行路径


@pytest.mark.skipif(sys.platform != "win32", reason="Mac 上会动到用户正在用的剪贴板，由真机流程验证")
def test_Windows剪贴板读写():
    原 = 剪贴板.读文字()
    try:
        for 文 in ('{"tag":"#TEST","中文":"村庄数据😀"}', "第二次\n换行", "x" * 20000):
            剪贴板.写文字(文)
            assert 剪贴板.读文字() == 文
    finally:
        剪贴板.写文字(原)


def test_其他系统当作没有剪贴板(monkeypatch):
    monkeypatch.setattr(剪贴板.sys, "platform", "linux")
    assert not 剪贴板.可用() and 剪贴板.读文字() == ""
    剪贴板.写文字("什么都不做")


def test_正式版数据目录(monkeypatch, tmp_path):
    from 任务流程.主世界打鱼 import 战斗档案

    monkeypatch.delenv("COC_BATTLE_ARCHIVE_DIR", raising=False)
    monkeypatch.delattr(运行路径.sys, "frozen", raising=False)
    assert 运行路径.打包版数据根目录() is None and 战斗档案.档案目录() is None
    monkeypatch.setattr(运行路径.sys, "frozen", True, raising=False)
    monkeypatch.setattr(运行路径.sys, "platform", "win32")
    monkeypatch.setattr(运行路径.sys, "executable", str(tmp_path / "部落冲突.exe"))
    assert 战斗档案.档案目录() == Path(tmp_path).resolve() / "数据集" / "战斗档案"
