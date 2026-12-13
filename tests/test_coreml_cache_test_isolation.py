"""测试运行中模型缓存不得落入用户数据目录。"""
from pathlib import Path
from unittest.mock import patch

from 模块.检测.YOLO检测器 import 线程安全YOLO检测器


def test_CoreML缓存只写pytest临时目录(tmp_path_factory):
    with patch("工具包.运行路径.获取macOS数据根目录", side_effect=AssertionError("不可读取用户目录")):
        目录 = 线程安全YOLO检测器._CoreML缓存目录("cache-test")
    assert 目录 is not None
    assert Path(目录).resolve().is_relative_to(tmp_path_factory.getbasetemp().resolve())
