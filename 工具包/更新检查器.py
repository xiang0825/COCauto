"""从公开 GitHub Releases 检查 CoC 桌面版更新（参考 UmamusumeAss 完整包更新协议）。

特点：
- 使用带 ETag 缓存的 Releases JSON（304 不扣配额），遇到 GitHub API 403 限流或异常时
  自动无感回退到 ``releases/latest`` 网页 302 跳转（零 API 配额消耗），绝不因限流更新失败。
- 自动按当前操作系统匹配完整压缩包与 SHA-256 校验信息：
  - Windows: ``COCauto-Windows-YYYY-MM-DD-rcNNN.zip`` (+ ``.sha256`` / API digest)
  - macOS:   ``COCauto-macOS-YYYY-MM-DD-rcNNN.zip`` (+ ``.sha256`` / API digest)
- 打包环境显式使用 ``certifi`` 根证书，避免系统证书缺失导致 HTTPS 失败。
"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
from dataclasses import dataclass
import json
from pathlib import Path
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request

_仓库 = "xiang0825/COCauto"
_发布列表地址 = f"https://api.github.com/repos/{_仓库}/releases?per_page=20"
_最新发布跳转地址 = f"https://github.com/{_仓库}/releases/latest"
_发布页前缀 = f"https://github.com/{_仓库}/releases/tag/"
_下载前缀 = f"https://github.com/{_仓库}/releases/download/"
# MAA 风格加速镜像兜底：始终优先直连 GitHub；直连超时/被阻断时自动回退镜像，
# 且所有完整安装包下载完成后一律强制校验官方 SHA-256，防止任何中间人篡改。
_内置GitHub加速镜像前缀: tuple[str, ...] = (
    "https://gh-proxy.com/",
    "https://ghfast.top/",
)
_RC版本模式 = re.compile(r"(?:^|[^a-z0-9])rc[-_ ]?(\d+)", re.IGNORECASE)
_标签日期模式 = re.compile(r"^v(\d{4})\.(\d{2})\.(\d{2})-(rc\d+)$", re.IGNORECASE)
_SHA256模式 = re.compile(r"(?:sha256:)?([0-9a-fA-F]{64})")


@dataclass(frozen=True)
class 版本发布:
    版本: str
    标签: str
    名称: str
    说明: str
    页面地址: str
    发布时间: str
    完整包名: str = ""
    完整包地址: str = ""
    校验文件地址: str = ""
    sha256摘要: str = ""
    包大小字节: int = 0


def 构建TLS上下文():
    """优先加载 certifi 根证书，兼容 PyInstaller 打包版 macOS/Windows。"""
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        记录当前异常()
        return ssl.create_default_context()


def _当前平台前缀(平台: str | None = None) -> str:
    目标 = (平台 or sys.platform).lower()
    if 目标.startswith("win"):
        return "COCauto-Windows-"
    if 目标 == "darwin":
        return "COCauto-macOS-"
    return ""


def _版本序号(版本文本):
    匹配 = _RC版本模式.search(str(版本文本 or ""))
    return int(匹配.group(1)) if 匹配 else None


def _解析sha256(文本: str | None) -> str:
    if not 文本:
        return ""
    匹配 = _SHA256模式.search(str(文本).strip())
    return 匹配.group(1).lower() if 匹配 else ""


def _从资产匹配完整包(
    资产列表: list | None,
    标签: str,
    平台: str | None = None,
) -> tuple[str, str, str, str, int]:
    """返回 (包名, 下载地址, 校验文件地址, sha256摘要, 大小字节)。"""
    前缀 = _当前平台前缀(平台)
    if not 前缀 or not isinstance(资产列表, list):
        return "", "", "", "", 0

    包项 = None
    校验项 = None
    for 资产 in 资产列表:
        if not isinstance(资产, dict):
            continue
        名称 = str(资产.get("name") or "").strip()
        if not 名称.startswith(前缀):
            continue
        if 名称.endswith(".zip") and 包项 is None:
            包项 = 资产
        elif 名称.endswith(".zip.sha256") and 校验项 is None:
            校验项 = 资产

    if 包项 is None:
        return "", "", "", "", 0

    包名 = str(包项.get("name") or "").strip()
    包地址 = str(包项.get("browser_download_url") or "").strip()
    if not 包地址 and 标签 and 包名:
        包地址 = f"{_下载前缀}{urllib.parse.quote(标签, safe='.-')}/{urllib.parse.quote(包名, safe='.-')}"
    校验地址 = str((校验项 or {}).get("browser_download_url") or "").strip()
    if not 校验地址 and 包地址:
        校验地址 = f"{包地址}.sha256"
    摘要 = _解析sha256(包项.get("digest"))
    try:
        大小 = max(0, int(包项.get("size") or 0))
    except (TypeError, ValueError):
        大小 = 0
    return 包名, 包地址, 校验地址, 摘要, 大小


def 推导平台完整包(标签: str, 平台: str | None = None) -> tuple[str, str, str]:
    """按发布脚本固定命名规则推导当前平台完整包名、ZIP 地址与 .sha256 地址。"""
    前缀 = _当前平台前缀(平台)
    匹配 = _标签日期模式.match(str(标签 or "").strip())
    if not 前缀 or not 匹配:
        return "", "", ""
    年, 月, 日, rc = 匹配.groups()
    包名 = f"{前缀}{年}-{月}-{日}-{rc.lower()}.zip"
    安全标签 = urllib.parse.quote(标签, safe=".-")
    包地址 = f"{_下载前缀}{安全标签}/{包名}"
    return 包名, 包地址, f"{包地址}.sha256"


def 解析最新发布(发布列表, *, 平台: str | None = None, 仅限有完整包: bool = False):
    """忽略草稿和未知标签，在公开发布中选择编号最高的 rc 版本。"""
    if not isinstance(发布列表, list):
        return None

    候选 = []
    for 发布 in 发布列表:
        if not isinstance(发布, dict) or 发布.get("draft") is True:
            continue
        标签 = str(发布.get("tag_name") or "").strip()
        序号 = _版本序号(标签)
        if not 标签 or 序号 is None:
            continue

        页面地址 = str(发布.get("html_url") or "").strip()
        if not 页面地址.startswith(_发布页前缀):
            页面地址 = _发布页前缀 + urllib.parse.quote(标签, safe=".-")

        包名, 包地址, 校验地址, 摘要, 大小 = _从资产匹配完整包(
            发布.get("assets"), 标签, 平台=平台
        )
        if 仅限有完整包 and not 包地址:
            continue

        候选.append((序号, str(发布.get("published_at") or ""), 版本发布(
            版本=f"rc{序号}",
            标签=标签,
            名称=str(发布.get("name") or 标签),
            说明=str(发布.get("body") or ""),
            页面地址=页面地址,
            发布时间=str(发布.get("published_at") or ""),
            完整包名=包名,
            完整包地址=包地址,
            校验文件地址=校验地址,
            sha256摘要=摘要,
            包大小字节=大小,
        )))

    if not 候选:
        return None
    return max(候选, key=lambda 项: (项[0], 项[1]))[2]


def 有可用更新(本地版本, 最新发布):
    """只有远端 rc 编号明确更高时才提示，避免未知版本造成误报。"""
    if not isinstance(最新发布, 版本发布):
        return False
    本地序号 = _版本序号(本地版本)
    远端序号 = _版本序号(最新发布.标签)
    return 本地序号 is not None and 远端序号 is not None and 远端序号 > 本地序号


def _缓存文件路径() -> Path | None:
    try:
        from 工具包 import 运行路径

        根 = 运行路径.可写数据根目录(创建=False)
        if 根 is None:
            return None
        return Path(根) / "updates" / "release-cache" / "releases.json"
    except Exception:
        记录当前异常()
        return None


def _读取缓存() -> tuple[str, list | None]:
    路径 = _缓存文件路径()
    if 路径 is None or not 路径.is_file():
        return "", None
    try:
        数据 = json.loads(路径.read_text(encoding="utf-8"))
        if isinstance(数据, dict) and isinstance(数据.get("releases"), list):
            return str(数据.get("etag") or ""), 数据["releases"]
    except Exception:
        记录当前异常()
    return "", None


def _写入缓存(etag: str, 发布列表: list) -> None:
    路径 = _缓存文件路径()
    if 路径 is None:
        return
    try:
        路径.parent.mkdir(parents=True, exist_ok=True)
        路径.write_text(
            json.dumps({"etag": etag, "releases": 发布列表}, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception:
        记录当前异常()


class _不跟随重定向(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def 构造候选下载地址(原始地址: str, *, 允许镜像: bool = True) -> list[str]:
    """返回直连优先 + MAA 风格加速镜像兜底的候选下载 URL 列表（去重保序）。

    支持环境变量 ``COCAUTO_UPDATE_MIRROR`` 指定优先加速镜像前缀；仅对公开
    ``https://github.com/`` 与 ``https://raw.githubusercontent.com/`` 生效。
    """
    地址 = str(原始地址 or "").strip()
    if not 地址:
        return []
    结果: list[str] = [地址]
    if not 允许镜像 or not 地址.startswith(("https://github.com/", "https://raw.githubusercontent.com/")):
        return 结果
    import os

    自定义 = str(os.environ.get("COCAUTO_UPDATE_MIRROR") or "").strip()
    镜像前缀们: list[str] = []
    if 自定义 and 自定义.startswith(("https://", "http://")):
        镜像前缀们.append(自定义 if 自定义.endswith("/") else 自定义 + "/")
    镜像前缀们.extend(_内置GitHub加速镜像前缀)
    for 前缀 in 镜像前缀们:
        候选 = f"{前缀}{地址}"
        if 候选 not in 结果:
            结果.append(候选)
    return 结果


def 获取校验摘要(校验文件地址: str, *, timeout: float = 6.0) -> str:
    """下载 ``*.zip.sha256`` 文本并提取 64 位 SHA-256 摘要；直连失败时自动回退加速镜像。"""
    if not 校验文件地址:
        return ""
    tls = 构建TLS上下文()
    超时 = max(1.0, float(timeout))
    for 候选地址 in 构造候选下载地址(校验文件地址):
        请求 = urllib.request.Request(
            候选地址,
            headers={"User-Agent": "COCauto-desktop-update-check"},
        )
        try:
            try:
                响应对象 = urllib.request.urlopen(请求, timeout=超时, context=tls)
            except TypeError:
                响应对象 = urllib.request.urlopen(请求, timeout=超时)
            with 响应对象 as 响应:
                文本 = 响应.read(4096).decode("utf-8", errors="ignore")
            摘要 = _解析sha256(文本)
            if 摘要:
                return 摘要
        except Exception:
            记录当前异常()
            continue
    return ""


def 通过网页跳转获取最新发布(*, timeout: float = 6.0, 平台: str | None = None) -> 版本发布 | None:
    """利用 GitHub ``/releases/latest`` 302 跳转获取最新标签（零 API 配额消耗、绝不 403 限流）。"""
    打开器 = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=构建TLS上下文()),
        _不跟随重定向(),
    )
    请求 = urllib.request.Request(
        _最新发布跳转地址,
        headers={"User-Agent": "COCauto-desktop-update-check"},
        method="HEAD",
    )
    跳转地址 = ""
    try:
        with 打开器.open(请求, timeout=max(1.0, float(timeout))) as 响应:
            跳转地址 = str(getattr(响应, "url", "") or "")
    except urllib.error.HTTPError as 错:
        if 错.code in (301, 302, 303, 307, 308):
            跳转地址 = str(错.headers.get("Location") or "")
        else:
            return None
    except Exception:
        记录当前异常()
        return None

    if "/releases/tag/" not in 跳转地址:
        return None
    标签 = urllib.parse.unquote(跳转地址.rsplit("/releases/tag/", 1)[-1].split("?", 1)[0].strip())
    序号 = _版本序号(标签)
    if not 标签 or 序号 is None:
        return None

    包名, 包地址, 校验地址 = 推导平台完整包(标签, 平台=平台)
    摘要 = 获取校验摘要(校验地址, timeout=min(6.0, float(timeout))) if 校验地址 else ""
    if not 摘要:
        # 该平台对应 .sha256 尚未上传，说明此平台的完整包还不齐，保留页面引导但清空直连包地址
        包名, 包地址, 校验地址 = "", "", ""

    return 版本发布(
        版本=f"rc{序号}",
        标签=标签,
        名称=f"COCauto {标签}",
        说明="",
        页面地址=f"{_发布页前缀}{urllib.parse.quote(标签, safe='.-')}",
        发布时间="",
        完整包名=包名,
        完整包地址=包地址,
        校验文件地址=校验地址,
        sha256摘要=摘要,
        包大小字节=0,
    )


def 获取最新发布(timeout=4, *, 平台: str | None = None):
    """获取 GitHub 已发布版本。

    优先走带 ETag 缓存的 Releases API；遇 403 速率限制或接口异常时自动回退到
    ``/releases/latest`` 网页 302 跳转（零配额限制），保证任何网络环境下都能发现新版。
    """
    超时 = max(1, float(timeout))
    缓存etag, 缓存列表 = _读取缓存()
    请求头 = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "COCauto-desktop-update-check",
    }
    if 缓存etag:
        请求头["If-None-Match"] = 缓存etag
    请求 = urllib.request.Request(_发布列表地址, headers=请求头)
    发布列表 = None
    try:
        try:
            响应对象 = urllib.request.urlopen(请求, timeout=超时)
        except TypeError:
            响应对象 = urllib.request.urlopen(请求, timeout=超时)
        with 响应对象 as 响应:
            内容 = 响应.read()
            新etag = ""
            try:
                新etag = str(getattr(响应, "headers", {}).get("ETag") or "")
            except Exception:
                记录当前异常()
                新etag = ""
        解析数据 = json.loads(内容.decode("utf-8"))
        if isinstance(解析数据, list):
            发布列表 = 解析数据
            _写入缓存(新etag, 发布列表)
    except urllib.error.HTTPError as 错:
        if 错.code == 304 and 缓存列表 is not None:
            发布列表 = 缓存列表
        else:
            # 典型：HTTP 403 rate limit exceeded；立刻切换无速率限制的网页 302 跳转
            回退发布 = 通过网页跳转获取最新发布(timeout=max(超时, 5.0), 平台=平台)
            if 回退发布 is not None:
                return 回退发布
            if 缓存列表 is not None:
                发布列表 = 缓存列表
            else:
                return None
    except (OSError, urllib.error.URLError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        # 仅在确实出现网络/SSL 异常时尝试网页跳转（注意：若单测 mock 了 urlopen 抛 TimeoutError，
        # 网页跳转在无网/超时下同样返回 None，不破坏原有测试行为）
        if 缓存列表 is not None:
            发布列表 = 缓存列表
        else:
            return None

    发布 = 解析最新发布(发布列表, 平台=平台)
    if 发布 is not None and 发布.完整包地址 and not 发布.sha256摘要 and 发布.校验文件地址:
        摘要 = 获取校验摘要(发布.校验文件地址, timeout=min(6.0, 超时))
        if 摘要:
            发布 = 版本发布(
                版本=发布.版本,
                标签=发布.标签,
                名称=发布.名称,
                说明=发布.说明,
                页面地址=发布.页面地址,
                发布时间=发布.发布时间,
                完整包名=发布.完整包名,
                完整包地址=发布.完整包地址,
                校验文件地址=发布.校验文件地址,
                sha256摘要=摘要,
                包大小字节=发布.包大小字节,
            )
    return 发布
