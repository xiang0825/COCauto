"""跨平台可写数据目录辅助。

当且仅当运行在 macOS 打包版（``sys.platform == "darwin"`` 且 ``sys.frozen`` 为真）
时，把所有运行时可写目录路由到 ``~/Library/Application Support/COCauto``，
确保绝不向 ``.app`` 包内部写入任何文件。Windows 打包版与源码开发态保持原有行为。
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

MACOS_应用目录名 = "COCauto"
账号标识环境变量 = "COCAUTO_ACCOUNT_ID"
数据根目录环境变量 = "COCAUTO_DATA_ROOT"
_默认大号标识 = frozenset({"", "default", "main", "大号"})
_合法账号标识 = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$")


def 规范账号标识(账号标识: str | None = None) -> str:
    """规范化账号标识；大号/默认返回空字符串，非大号仅允许安全文件名字符。"""
    原始 = os.environ.get(账号标识环境变量, "") if 账号标识 is None else str(账号标识)
    值 = 原始.strip()
    if 值.lower() in _默认大号标识 or 值 in _默认大号标识:
        return ""
    if not _合法账号标识.match(值):
        raise ValueError(f"账号标识不合法（只允许字母/数字/下划线/连字符，最多32位）：{值!r}")
    return 值


def 当前账号标识() -> str:
    return 规范账号标识(None)


def 解析账号数据目录(
    基准目录: str | Path,
    账号标识: str | None = None,
    *,
    创建: bool = False,
) -> Path:
    """大号直接返回基准目录；其他账号隔离到 ``<基准目录>/账号/<账号标识>``。"""
    根 = Path(基准目录)
    标识 = 规范账号标识(账号标识)
    目录 = 根 / "账号" / 标识 if 标识 else 根
    if 创建:
        目录.mkdir(parents=True, exist_ok=True)
    return 目录


def 是macOS打包环境() -> bool:
    return sys.platform == "darwin" and bool(getattr(sys, "frozen", False))


def 获取macOS数据根目录(创建: bool = True, 账号标识: str | None = None) -> Path:
    # 设了 COCAUTO_DATA_ROOT 就全都跟着走：以前打包版的数据库、模型缓存不看它，试跑安装包会打开真的数据库（rc396）
    显式根 = os.environ.get(数据根目录环境变量, "").strip()
    基准 = Path(显式根) if 显式根 else Path.home() / "Library" / "Application Support" / MACOS_应用目录名
    return 解析账号数据目录(基准, 账号标识, 创建=创建)


def 可写数据根目录(创建: bool = True) -> Path | None:
    """支持显式数据根目录覆盖；macOS frozen ``.app`` 返回用户数据目录，其余返回 ``None``。"""
    显式根 = os.environ.get(数据根目录环境变量, "").strip()
    if 显式根:
        return 解析账号数据目录(显式根, 创建=创建)
    if 是macOS打包环境():
        return 获取macOS数据根目录(创建=创建)
    return None


def 打包版数据根目录(账号标识: str | None = None) -> Path | None:
    """正式版的可写目录：macOS 是用户数据目录，Windows 是 exe 所在目录；源码运行返回 None。

    只在“正式版才写、源码和测试不写”的地方用（战斗档案、留证截图）。
    """
    if 是macOS打包环境():
        return 获取macOS数据根目录(账号标识=账号标识)
    if getattr(sys, "frozen", False):
        return 解析账号数据目录(Path(sys.executable).resolve().parent, 账号标识, 创建=True)
    return None


def 解析数据子路径(
    *片段: str,
    默认基准: str | Path | None = None,
    创建父目录: bool = False,
) -> Path:
    """macOS frozen ``.app`` 或设置隔离账号/数据根目录时路由到隔离目录，其余保持原路径。"""
    根 = 可写数据根目录(创建=True)
    if 根 is not None:
        路径 = 根.joinpath(*片段)
    elif 当前账号标识():
        基准 = 默认基准 if 默认基准 is not None else Path(".")
        路径 = 解析账号数据目录(基准, 创建=False).joinpath(*片段)
    elif 默认基准 is not None:
        路径 = Path(默认基准).joinpath(*片段)
    else:
        路径 = Path(*片段)
    if 创建父目录:
        路径.parent.mkdir(parents=True, exist_ok=True)
    return 路径
