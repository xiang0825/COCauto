"""上架流程：该有的文件都齐了才公开；缺一个就一直是草稿。启用自动打包后还要等 Windows 压缩包。"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

根 = Path(__file__).parents[1]
pytestmark = pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="发布脚本只在 Mac 上用")
标签 = "v2026.12.20-rc999"
基本文件 = ["COCauto-macOS-2026-12-20-rc999.zip", "COCauto-macOS-2026-12-20-rc999.zip.sha256", "COCauto-Windows.cmd"]
全部文件 = [*基本文件, "COCauto-Windows-2026-12-20-rc999.zip", "COCauto-Windows-2026-12-20-rc999.zip.sha256"]


def _跑(tmp_path, 开始有, 打包后有=None, 打包成功=True, 能公开=True, 自动打包=True):
    """假的 gh / git：只记录调用，绝不联网。"""
    文件, 记录 = tmp_path / "assets", tmp_path / "calls"
    文件.write_text("\n".join(开始有) + "\n")
    后 = tmp_path / "after"
    后.write_text("\n".join(打包后有 if 打包后有 is not None else 开始有) + "\n")
    箱 = tmp_path / "bin"
    箱.mkdir()
    (箱 / "git").write_text(f'#!/bin/bash\n[[ "$1" == tag ]] && echo {标签}\nexit 0\n')
    (箱 / "gh").write_text(f'''#!/bin/bash
echo "$*" >> "{记录}"
case "$1 $2" in
  "release view") [[ "$*" == *assets* ]] && cat "{文件}" || echo https://example/{标签} ;;
  "release edit") exit {0 if 能公开 else 1} ;;
  "run list") echo 123 ;;
  "run view") echo https://example/run ;;
  "run watch") cp "{后}" "{文件}"; exit {0 if 打包成功 else 1} ;;
esac
''')
    for 名 in ("git", "gh"):
        (箱 / 名).chmod(0o755)
    仓库 = tmp_path / "仓库"
    仓库.mkdir()
    shutil.copy(根 / "发布Mac.sh", 仓库)
    if 自动打包:
        (仓库 / ".github" / "workflows").mkdir(parents=True)
        (仓库 / ".github" / "workflows" / "windows.yml").write_text("x")
    果 = subprocess.run(
        ["bash", str(仓库 / "发布Mac.sh"), "--完成上架", "rc999"], capture_output=True, text=True, timeout=30,
        env={**os.environ, "PATH": f"{箱}{os.pathsep}{os.environ['PATH']}"},
    )
    return 果, 记录.read_text()


def test_文件齐了就公开(tmp_path):
    果, 调用 = _跑(tmp_path, 全部文件)
    assert 果.returncode == 0 and "已公开" in 果.stdout
    assert f"release edit {标签} --draft=false --latest" in 调用 and "run watch" not in 调用


def test_没启用自动打包时_有Mac包和一键启动文件就公开(tmp_path):
    果, 调用 = _跑(tmp_path, 基本文件, 自动打包=False)
    assert 果.returncode == 0 and "已公开" in 果.stdout and "run watch" not in 调用


def test_启用后缺Windows压缩包就等它打完再公开(tmp_path):
    果, 调用 = _跑(tmp_path, 基本文件, 全部文件)
    assert 果.returncode == 0 and "已公开" in 果.stdout
    assert 调用.index("run watch") < 调用.index("release edit")


@pytest.mark.parametrize("参数", [
    {"开始有": 基本文件, "打包成功": False},
    {"开始有": 基本文件, "打包后有": 基本文件},
    {"开始有": 基本文件, "打包后有": 全部文件[:4]},
    {"开始有": 全部文件[2:], "打包后有": 全部文件[2:]},
    {"开始有": 基本文件[:2], "自动打包": False},
    {"开始有": 基本文件[1:], "自动打包": False},
    {"开始有": []},
])
def test_缺任何一个文件都不公开(tmp_path, 参数):
    果, 调用 = _跑(tmp_path, **参数)
    assert 果.returncode != 0 and "release edit" not in 调用 and "已公开" not in 果.stdout


def test_公开那一步失败要报错(tmp_path):
    果, _ = _跑(tmp_path, 全部文件, 能公开=False)
    assert 果.returncode != 0 and "已公开" not in 果.stdout


def test_自动打包配置和脚本对得上():
    import yaml

    文 = (根 / "scripts" / "github-actions-windows.yml").read_text(encoding="utf-8")
    配置 = yaml.safe_load(文)
    assert "COCauto-Windows-$date-$ver.zip" in 文 and "COC_SELFTEST_NO_DEVICE" in 文
    assert 配置["permissions"] == {"contents": "read"}
    assert 配置["jobs"]["release"]["if"] == "github.ref_type == 'tag'"
    assert "--workflow windows.yml" in (根 / "发布Mac.sh").read_text(encoding="utf-8")
