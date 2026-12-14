"""参考 UmamusumeAss 架构的无速率限制更新检查 + 完整包应用内更新器测试。"""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import urllib.error
from unittest.mock import patch
import zipfile

import pytest

from 工具包 import 更新检查器
from 应用 import 应用内更新


def _构造ZIP(路径: Path, 文件表: dict[str, bytes]) -> str:
    with zipfile.ZipFile(路径, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for 名, 内容 in 文件表.items():
            zf.writestr(名, 内容)
    return hashlib.sha256(路径.read_bytes()).hexdigest()


def test_解析最新发布按平台匹配完整包与SHA256摘要():
    sha = "a" * 64
    发布列表 = [{
        "tag_name": "v2026.12.14-rc209",
        "name": "COCauto v2026.12.14-rc209",
        "body": "notes",
        "html_url": "https://github.com/xiang0825/COCauto/releases/tag/v2026.12.14-rc209",
        "published_at": "2026-12-14T07:00:00Z",
        "draft": False,
        "assets": [
            {
                "name": "COCauto-Windows-2026-12-14-rc209.zip",
                "browser_download_url": "https://example.com/win.zip",
                "digest": f"sha256:{sha}",
                "size": 180_000_000,
            },
            {
                "name": "COCauto-macOS-2026-12-14-rc209.zip",
                "browser_download_url": "https://example.com/mac.zip",
                "size": 210_000_000,
            },
        ],
    }]
    win发布 = 更新检查器.解析最新发布(发布列表, 平台="win32")
    assert win发布 is not None
    assert win发布.完整包名 == "COCauto-Windows-2026-12-14-rc209.zip"
    assert win发布.完整包地址 == "https://example.com/win.zip"
    assert win发布.sha256摘要 == sha
    assert win发布.包大小字节 == 180_000_000

    mac发布 = 更新检查器.解析最新发布(发布列表, 平台="darwin")
    assert mac发布 is not None
    assert mac发布.完整包名 == "COCauto-macOS-2026-12-14-rc209.zip"
    assert mac发布.校验文件地址 == "https://example.com/mac.zip.sha256"


def test_API遇403限流时自动回退网页302跳转发现新版():
    错403 = urllib.error.HTTPError(
        更新检查器._发布列表地址, 403, "rate limit exceeded", hdrs={}, fp=io.BytesIO(b"")
    )
    假发布 = 更新检查器.版本发布(
        版本="rc209",
        标签="v2026.12.14-rc209",
        名称="COCauto v2026.12.14-rc209",
        说明="",
        页面地址="https://github.com/xiang0825/COCauto/releases/tag/v2026.12.14-rc209",
        发布时间="",
        完整包名="COCauto-Windows-2026-12-14-rc209.zip",
        完整包地址="https://github.com/xiang0825/COCauto/releases/download/v2026.12.14-rc209/COCauto-Windows-2026-12-14-rc209.zip",
        校验文件地址="https://github.com/xiang0825/COCauto/releases/download/v2026.12.14-rc209/COCauto-Windows-2026-12-14-rc209.zip.sha256",
        sha256摘要="b" * 64,
    )
    with patch("工具包.更新检查器._读取缓存", return_value=("", None)), \
         patch("工具包.更新检查器.urllib.request.urlopen", side_effect=错403), \
         patch("工具包.更新检查器.通过网页跳转获取最新发布", return_value=假发布):
        结果 = 更新检查器.获取最新发布(timeout=4, 平台="win32")
    assert 结果 is not None
    assert 结果.版本 == "rc209"
    assert 更新检查器.有可用更新("rc208", 结果) is True


def test_安全解压拒绝路径遍历与符号链接(tmp_path):
    恶意包 = tmp_path / "evil.zip"
    with zipfile.ZipFile(恶意包, "w") as zf:
        zf.writestr("../escape.txt", b"bad")
    with pytest.raises(应用内更新.更新错误, match="路径遍历"):
        应用内更新.安全解压ZIP(恶意包, tmp_path / "out1")

    链接包 = tmp_path / "symlink.zip"
    with zipfile.ZipFile(链接包, "w") as zf:
        info = zipfile.ZipInfo("link.txt")
        info.external_attr = (0o120777 << 16)
        zf.writestr(info, b"/etc/passwd")
    with pytest.raises(应用内更新.更新错误, match="符号链接"):
        应用内更新.安全解压ZIP(链接包, tmp_path / "out2")


def test_完整包下载校验解压与版本校验_双平台及错误拦截(tmp_path):
    win包 = tmp_path / "src_win.zip"
    win摘要 = _构造ZIP(win包, {
        "部落冲突/部落冲突.exe": b"MZ-fake-exe",
        "部落冲突/_internal/版本号.txt": b"rc209",
    })
    发布 = 更新检查器.版本发布(
        版本="rc209",
        标签="v2026.12.14-rc209",
        名称="COCauto v2026.12.14-rc209",
        说明="",
        页面地址="https://github.com/xiang0825/COCauto/releases/tag/v2026.12.14-rc209",
        发布时间="",
        完整包名="COCauto-Windows-2026-12-14-rc209.zip",
        完整包地址="https://example.com/win.zip",
        校验文件地址="https://example.com/win.zip.sha256",
        sha256摘要=win摘要,
    )

    def 假下载(_url, 目标路径: Path, **_kw):
        目标路径.write_bytes(win包.read_bytes())
        return 目标路径

    with patch("应用.应用内更新.断点下载文件", side_effect=假下载):
        载荷 = 应用内更新.下载并准备更新(发布, 根目录=tmp_path, 平台="win32")
    assert (载荷 / "部落冲突.exe").is_file()
    assert not (tmp_path / "updates" / "v2026.12.14-rc209" / 发布.完整包名).exists()
    清单 = json.loads((tmp_path / "updates" / "v2026.12.14-rc209" / "local-inventory.json").read_text(encoding="utf-8"))
    assert 清单["version"] == "rc209"

    # SHA-256 不一致时必须删除损坏包并报错
    坏发布 = 更新检查器.版本发布(
        **{**发布.__dict__, "标签": "v2026.12.14-rc210", "版本": "rc210", "sha256摘要": "f" * 64}
    )
    with patch("应用.应用内更新.断点下载文件", side_effect=假下载):
        with pytest.raises(应用内更新.更新错误, match="SHA-256"):
            应用内更新.下载并准备更新(坏发布, 根目录=tmp_path, 平台="win32")
    assert not (tmp_path / "updates" / "v2026.12.14-rc210" / 发布.完整包名).exists()

    # 清理过期更新缓存：当前已是 rc209 时清掉 rc209 旧暂存目录，保留 release-cache
    (tmp_path / "updates" / "release-cache").mkdir(parents=True, exist_ok=True)
    已删 = 应用内更新.清理过期更新缓存("rc209", 根目录=tmp_path)
    assert 已删 == 1
    assert (tmp_path / "updates" / "release-cache").is_dir()


def test_生成双平台替换脚本保护用户数据目录(tmp_path):
    win脚本 = 应用内更新.生成Windows替换脚本(
        tmp_path / "install", tmp_path / "stage", 12345, tmp_path / "win.ps1"
    )
    win内容 = win脚本.read_text(encoding="utf-8-sig")
    assert "部落冲突.exe" in win内容 and "_internal" in win内容 and "数据库" not in win内容

    mac脚本 = 应用内更新.生成Mac替换脚本(
        Path("/Applications/COCauto.app"), tmp_path / "COCauto.app", 12345, tmp_path / "rb", tmp_path / "mac.sh"
    )
    mac内容 = mac脚本.read_text(encoding="utf-8")
    assert "ditto" in mac内容 and "open -n" in mac内容
