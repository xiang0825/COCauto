"""Windows 一键启动文件：格式对、命名和发布一致；有 PowerShell 时真的跑安装、更新、失败恢复。"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

根 = Path(__file__).parents[1]
文件 = 根 / "COCauto-Windows.cmd"
原文 = 文件.read_bytes()
壳 = "powershell" if sys.platform == "win32" else os.environ.get("COC_PWSH") or shutil.which("pwsh")


def test_批处理格式():
    """换行必须全是 CRLF；cmd 会读到的开头部分只能有英文，否则在英文系统上会乱。"""
    assert 原文.count(b"\n") == 原文.count(b"\r\n") and not 原文.startswith(b"\xef\xbb\xbf")
    头, _, 身 = 原文.decode("utf-8").rpartition("#==PS==")
    assert 头.isascii() and 头.rstrip().endswith("exit /b %errorlevel%")
    assert "-ExecutionPolicy Bypass" in 头 and "function Main" in 身
    assert 文件.name.isascii()      # 英文系统的快捷方式认不了中文路径


def test_不用PowerShell7才有的写法():
    身 = 原文.decode("utf-8").rpartition("#==PS==")[2]
    代码 = "\n".join(行 for 行 in 身.splitlines() if not 行.strip().startswith("#"))
    for 新语法 in (" ?? ", " && ", " || ", "?."):
        assert 新语法 not in 代码, 新语法


def test_名字和地址与发布流程一致():
    文 = 原文.decode("utf-8")
    工作流 = (根 / "scripts" / "github-actions-windows.yml").read_text(encoding="utf-8")
    规格 = (根 / "自动脚本.spec").read_text(encoding="utf-8")
    assert "COCauto-Windows-$date-$ver.zip" in 工作流 and '"COCauto-Windows-$($Matches[1])-$($Matches[2])-$($Matches[3])-$($Matches[4]).zip"' in 文
    assert 'TAG="v${DAY//-/.}-${VER}"' in (根 / "发布Mac.sh").read_text(encoding="utf-8")
    assert "$ExeName = '部落冲突.exe'" in 文 and 'name="部落冲突"' in 规格
    assert "xiang0825/COCauto" in 文 and "'自动脚本.spec'" in 文


@pytest.mark.skipif(not 壳, reason="没有 PowerShell（Mac 上可用 COC_PWSH 指定）")
def test_安装更新和失败恢复(tmp_path):
    果 = subprocess.run(
        [壳, "-NoLogo", "-NoProfile", *(["-ExecutionPolicy", "Bypass"] if sys.platform == "win32" else []),
         "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
         "$t=[IO.File]::ReadAllText($env:T,[Text.Encoding]::UTF8); "
         "& ([ScriptBlock]::Create($t)) -Launcher $env:L -Work $env:W"],
        capture_output=True, timeout=180,
        env={**os.environ, "T": str(根 / "tests" / "windows_launcher_test.ps1"), "L": str(文件), "W": str(tmp_path / "工作 夹")},
    )
    出 = 果.stdout.decode("utf-8", "replace")
    assert 果.returncode == 0 and "全部通过" in 出, 出[-1500:] + 果.stderr.decode("utf-8", "replace")[-1500:]
