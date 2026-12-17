"""双端完整包应用内自动更新器（参考 UmamusumeAss 架构）。

流程：
1. 断点续传下载当前平台的完整压缩包（``*.zip.part``）并按 30 秒超时自动重试；
2. 强制校验 SHA-256（与 GitHub Release 摘要一致，不一致立即删除）；
3. 安全解压至暂存目录（防御路径遍历、符号链接、超文件数与超大包）；
4. 强校验包内 ``版本号.txt`` 与目标 Release 标签一致，生成 ``local-inventory.json``；
5. 由独立后台替换助手在主程序退出后完成原子替换、失败自动回滚并重新启动新版，
   严格保留用户数据目录（数据库、设置、数据集、托管巡检日志）。
"""
from __future__ import annotations

from 工具包.异常记录 import 记录当前异常
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from typing import Callable
import urllib.error
import urllib.request
import zipfile

from 工具包 import 运行路径
from 工具包.更新检查器 import 版本发布, 构建TLS上下文, 构造候选下载地址, _版本序号

最大文件数 = 10_000
单文件最大字节 = 1024 * 1024 * 1024  # 1 GB
总解压最大字节 = 2 * 1024 * 1024 * 1024  # 2 GB
下载块字节 = 256 * 1024
下载超时秒 = 30.0
最大重试次数 = 3
_Windows脚本远端地址 = "https://raw.githubusercontent.com/xiang0825/COCauto/main/COCauto-Windows.cmd"


class 更新错误(RuntimeError):
    """应用内下载、校验、解压或安装失败。"""


def 更新暂存根目录(根目录: str | Path | None = None, *, 创建: bool = True) -> Path:
    if 根目录 is not None:
        基准 = Path(根目录)
    elif os.environ.get("PYTEST_CURRENT_TEST") and not os.environ.get("COCAUTO_DATA_ROOT"):
        基准 = Path(tempfile.gettempdir()) / "cocauto-pytest-updates"
    else:
        默认根 = 运行路径.可写数据根目录(创建=创建)
        基准 = Path(默认根) if 默认根 is not None else Path(tempfile.gettempdir()) / "cocauto-updates"
    目录 = 基准 / "updates"
    if 创建:
        目录.mkdir(parents=True, exist_ok=True)
    return 目录


def _定位当前mac应用包(可执行路径: str | Path | None = None) -> Path | None:
    路径 = Path(可执行路径 or sys.executable).resolve()
    for 父级 in (路径, *路径.parents):
        if 父级.suffix == ".app" and (父级 / "Contents" / "MacOS").is_dir():
            return 父级
    return None


def 可应用内自更新(
    发布: 版本发布 | None,
    *,
    平台: str | None = None,
    是否打包版: bool | None = None,
) -> tuple[bool, str]:
    """判断当前环境是否满足一键应用内下载并重启更新的条件。"""
    if 发布 is None:
        return False, "未获取到新版本信息"
    目标平台 = (平台 or sys.platform).lower()
    if 目标平台 not in ("win32", "darwin"):
        return False, f"当前平台（{目标平台}）仅支持手动下载更新"
    已打包 = hasattr(sys, "_MEIPASS") if 是否打包版 is None else bool(是否打包版)
    if not 已打包:
        return False, "当前为源码运行环境，请通过发版脚本更新本机应用"
    if not 发布.完整包地址:
        return False, f"新版本 {发布.版本} 的本机完整安装包尚未上传完成，可先前往发布页查看"
    if not 发布.sha256摘要 or len(发布.sha256摘要) != 64:
        return False, f"新版本 {发布.版本} 缺少有效 SHA-256 校验摘要，请前往发布页手动下载"
    return True, ""


def 计算文件SHA256(路径: Path) -> str:
    摘要 = hashlib.sha256()
    with 路径.open("rb") as 句柄:
        for 块 in iter(lambda: 句柄.read(1024 * 1024), b""):
            摘要.update(块)
    return 摘要.hexdigest().lower()


def 可Windows脚本自更新(
    发布: 版本发布 | None,
    *,
    平台: str | None = None,
) -> tuple[bool, str]:
    """当 Windows 尚未上传预编译完整 ZIP 时，允许应用内一键调用官方自动更新脚本，无需打开浏览器。"""
    if 发布 is None:
        return False, "未获取到新版本信息"
    目标平台 = (平台 or sys.platform).lower()
    if 目标平台 != "win32":
        return False, "仅 Windows 平台支持脚本自更新回退"
    return True, "当前版本暂未上传 Windows 预编译包，将自动在后台拉起一键更新脚本完成升级"


def 定位或下载Windows更新脚本(
    *,
    当前可执行路径: str | Path | None = None,
    暂存目录: str | Path | None = None,
    超时秒: float = 15.0,
) -> Path:
    """优先复用本机同级/父级的 COCauto-Windows.cmd，不存在时从官方仓库（含镜像兜底）下载到暂存目录。"""
    可执行 = Path(当前可执行路径 or sys.executable).resolve()
    候选局部路径 = [
        可执行.parent / "COCauto-Windows.cmd",
        可执行.parent.parent / "COCauto-Windows.cmd",
        Path.cwd() / "COCauto-Windows.cmd",
    ]
    for 候选 in 候选局部路径:
        if 候选.is_file() and 候选.stat().st_size > 100:
            return 候选

    目标 = Path(暂存目录 or 更新暂存根目录(创建=True)) / "COCauto-Windows.cmd"
    目标.parent.mkdir(parents=True, exist_ok=True)
    tls = 构建TLS上下文()
    最后错误: Exception | None = None
    for 候选地址 in 构造候选下载地址(_Windows脚本远端地址):
        请求 = urllib.request.Request(
            候选地址,
            headers={"User-Agent": "COCauto-desktop-updater"},
        )
        try:
            try:
                响应对象 = urllib.request.urlopen(请求, timeout=超时秒, context=tls)
            except TypeError:
                响应对象 = urllib.request.urlopen(请求, timeout=超时秒)
            with 响应对象 as 响应:
                内容 = 响应.read(256 * 1024)
            文本 = 内容.decode("utf-8", errors="ignore")
            if "COCauto" not in 文本 or "xiang0825/COCauto" not in 文本:
                raise 更新错误("下载到的 Windows 更新脚本校验不通过")
            目标.write_bytes(内容)
            return 目标
        except Exception as 错:
            记录当前异常()
            最后错误 = 错
            continue
    raise 更新错误(f"无法获取 Windows 一键更新脚本：{最后错误}")


def 启动Windows脚本自更新(
    发布: 版本发布 | None = None,  # noqa: ARG001  # 兼容按版本传入的更新回调
    *,
    当前进程PID: int | None = None,
    当前可执行路径: str | Path | None = None,
    平台: str | None = None,
) -> Path:
    """在主程序退出后弹出可见更新窗口运行官方 COCauto-Windows.cmd，彻底杜绝隐形闪退。"""
    目标平台 = (平台 or sys.platform).lower()
    if 目标平台 != "win32":
        raise 更新错误(f"当前平台不支持 Windows 脚本自更新：{目标平台}")
    脚本 = 定位或下载Windows更新脚本(当前可执行路径=当前可执行路径)
    pid = int(当前进程PID or os.getpid())
    可执行 = Path(当前可执行路径 or sys.executable).resolve()
    安装目录 = 可执行.parent if 可执行.name.lower() == "部落冲突.exe" else None
    引导批处理 = 更新暂存根目录(创建=True) / f"cocauto-win-update-{pid}.cmd"
    安装目录行 = f'set "COC_INSTALL_DIR={str(安装目录)}"\r\n' if 安装目录 is not None else ""
    引导内容 = (
        "@echo off\r\n"
        "chcp 65001 >nul\r\n"
        "title COCauto 自动更新\r\n"
        "echo [COCauto] 正在等待主程序退出...\r\n"
        f'powershell.exe -NoLogo -NoProfile -Command "for($i=0;$i -lt 120;$i++){{if(-not(Get-Process -Id {pid} -ErrorAction SilentlyContinue)){{break}};Start-Sleep -Milliseconds 500}}"\r\n'
        "timeout /t 1 /nobreak >nul\r\n"
        f"{安装目录行}"
        'set "COC_AUTO_UPDATE=1"\r\n'
        f'echo [COCauto] 正在启动官方更新脚本：{str(脚本)}\r\n'
        f'call "{str(脚本)}"\r\n'
        "if errorlevel 1 (\r\n"
        "    echo.\r\n"
        "    echo [COCauto] 自动更新未完成，请截图上述错误信息。\r\n"
        "    pause\r\n"
        ")\r\n"
    )
    引导批处理.write_text(引导内容, encoding="utf-8")
    # 绝不混用 CREATE_NO_WINDOW | DETACHED_PROCESS（Win32 明确互斥导致隐形失败）；
    # 使用 CREATE_NEW_CONSOLE 弹出独立可见更新窗口，用户能实时看到下载/打包/重启进度。
    创建标志 = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    subprocess.Popen(
        ["cmd.exe", "/c", str(引导批处理)],
        cwd=str(脚本.parent),
        creationflags=创建标志,
        close_fds=True,
    )
    return 引导批处理


def 断点下载文件(
    地址: str,
    目标路径: Path,
    *,
    进度回调: Callable[[int, int, str], None] | None = None,
    取消事件=None,
    超时秒: float = 下载超时秒,
    最大重试: int = 最大重试次数,
    允许镜像回退: bool = True,
) -> Path:
    """支持 HTTP Range 断点续传、断线自动重试与 MAA 风格镜像兜底的流式下载。"""
    目标路径.parent.mkdir(parents=True, exist_ok=True)
    暂存路径 = 目标路径.with_name(目标路径.name + ".part")
    tls = 构建TLS上下文()
    候选地址列表 = 构造候选下载地址(地址, 允许镜像=允许镜像回退)

    最后错误: Exception | None = None
    for 通道序号, 候选地址 in enumerate(候选地址列表):
        是镜像 = 通道序号 > 0
        单通道重试 = max(1, int(最大重试)) if not 是镜像 else min(2, max(1, int(最大重试)))
        if 是镜像 and callable(进度回调):
            进度回调(0, 0, f"直连较慢或失败，切换加速镜像通道 {通道序号} 继续下载…")
        for 尝试 in range(1, 单通道重试 + 1):
            if 取消事件 is not None and 取消事件.is_set():
                raise 更新错误("用户已取消下载（已保留断点，下次可续传）")
            已有字节 = 暂存路径.stat().st_size if 暂存路径.is_file() else 0
            请求头 = {"User-Agent": "COCauto-desktop-updater"}
            if 已有字节 > 0:
                请求头["Range"] = f"bytes={已有字节}-"
            请求 = urllib.request.Request(候选地址, headers=请求头)
            提示文 = "正在通过加速镜像下载更新包…" if 是镜像 else "正在下载更新包…"
            try:
                try:
                    响应对象 = urllib.request.urlopen(请求, timeout=超时秒, context=tls)
                except TypeError:
                    响应对象 = urllib.request.urlopen(请求, timeout=超时秒)
                with 响应对象 as 响应:
                    状态码 = getattr(响应, "status", 200)
                    if 已有字节 > 0 and 状态码 != 206:
                        # 服务器未接受 Range，从头覆盖写
                        已有字节 = 0
                    内容长度头 = 响应.headers.get("Content-Length")
                    本次长度 = int(内容长度头) if (内容长度头 and 内容长度头.isdigit()) else 0
                    总字节 = (已有字节 + 本次长度) if 本次长度 > 0 else 0
                    模式 = "ab" if 已有字节 > 0 else "wb"
                    已下 = 已有字节
                    if callable(进度回调):
                        进度回调(已下, 总字节, 提示文)
                    with 暂存路径.open(模式) as 写入:
                        while True:
                            if 取消事件 is not None and 取消事件.is_set():
                                raise 更新错误("用户已取消下载（已保留断点，下次可续传）")
                            块 = 响应.read(下载块字节)
                            if not 块:
                                break
                            写入.write(块)
                            已下 += len(块)
                            if callable(进度回调):
                                进度回调(已下, 总字节, 提示文)
                    if 总字节 > 0 and 已下 < 总字节:
                        raise 更新错误(f"下载中断（仅完成 {已下}/{总字节} 字节）")
                    暂存路径.replace(目标路径)
                    return 目标路径
            except urllib.error.HTTPError as 错:
                if 错.code == 416 and 暂存路径.is_file():
                    # 已下满或偏移越界：清掉旧 .part 重下
                    暂存路径.unlink(missing_ok=True)
                最后错误 = 错
            except 更新错误:
                raise
            except Exception as 错:
                记录当前异常()
                最后错误 = 错
            if 尝试 < 单通道重试:
                time.sleep(min(3.0, 1.0 * 尝试))
    raise 更新错误(f"下载更新包失败（已尝试 {len(候选地址列表)} 条通道）：{最后错误}")


def 安全解压ZIP(压缩包路径: Path, 输出目录: Path) -> Path:
    """安全解压 ZIP：防御路径遍历、绝对路径、符号链接及超限压缩包。"""
    if 输出目录.exists():
        shutil.rmtree(输出目录, ignore_errors=True)
    输出目录.mkdir(parents=True, exist_ok=True)
    规范根 = 输出目录.resolve()

    总字节 = 0
    已见路径: set[str] = set()
    with zipfile.ZipFile(压缩包路径, "r") as 归档:
        成员们 = 归档.infolist()
        if len(成员们) > 最大文件数:
            raise 更新错误(f"更新包文件数超限（{len(成员们)} > {最大文件数}）")
        for 成员 in 成员们:
            原始名 = 成员.filename
            if not 原始名:
                continue
            # 跳过 macOS 元数据目录 __MACOSX
            if 原始名.startswith("__MACOSX/") or "/__MACOSX/" in 原始名:
                continue
            # 拒绝绝对路径、Windows 盘符路径、上级目录遍历
            规范名 = 原始名.replace("\\", "/")
            if 规范名.startswith("/") or re.match(r"^[A-Za-z]:", 规范名):
                raise 更新错误(f"更新包包含非法绝对路径：{原始名}")
            路径段 = [段 for 段 in 规范名.split("/") if 段 not in ("", ".")]
            if any(段 == ".." for 段 in 路径段):
                raise 更新错误(f"更新包包含路径遍历风险：{原始名}")
            if not 路径段:
                continue

            # 拒绝符号链接（Unix mode 0o120000）
            unix权限 = (成员.external_attr >> 16) & 0o170000
            if stat.S_ISLNK(unix权限):
                raise 更新错误(f"更新包包含未授权符号链接：{原始名}")

            目标 = (输出目录 / Path(*路径段)).resolve()
            if 规范根 != 目标 and 规范根 not in 目标.parents:
                raise 更新错误(f"更新包解压路径越界：{原始名}")

            规范键 = "/".join(路径段).lower()
            if not 成员.is_dir():
                if 规范键 in 已见路径:
                    raise 更新错误(f"更新包存在重复文件路径：{原始名}")
                已见路径.add(规范键)
                if 成员.file_size > 单文件最大字节:
                    raise 更新错误(f"更新包单文件过大：{原始名}")
                总字节 += 成员.file_size
                if 总字节 > 总解压最大字节:
                    raise 更新错误("更新包解压总大小超过 2GB 安全上限")
                目标.parent.mkdir(parents=True, exist_ok=True)
                with 归档.open(成员, "r") as 源, 目标.open("wb") as 写:
                    shutil.copyfileobj(源, 写, length=下载块字节)
                # 恢复可执行位（macOS 主程序需要 +x）
                权限位 = (成员.external_attr >> 16) & 0o777
                if 权限位 and sys.platform != "win32":
                    try:
                        os.chmod(目标, 权限位)
                    except OSError:
                        pass
            else:
                目标.mkdir(parents=True, exist_ok=True)
    return 输出目录


def 校验解压载荷(载荷根目录: Path, 期望版本: str, *, 平台: str | None = None) -> Path:
    """校验解压后的平台完整包结构与版本号，返回待替换载荷路径。"""
    目标平台 = (平台 or sys.platform).lower()
    期望序号 = _版本序号(期望版本)
    if 期望序号 is None:
        raise 更新错误(f"目标版本号非法：{期望版本}")

    if 目标平台 == "win32":
        候选根 = [载荷根目录 / "部落冲突", 载荷根目录]
        程序目录 = next(
            (目录 for 目录 in 候选根 if (目录 / "部落冲突.exe").is_file() and (目录 / "_internal").is_dir()),
            None,
        )
        if 程序目录 is None:
            raise 更新错误("Windows 更新包结构不完整（缺少 部落冲突.exe 或 _internal）")
        版本文件 = 程序目录 / "_internal" / "版本号.txt"
        if not 版本文件.is_file():
            raise 更新错误("Windows 更新包缺少 _internal/版本号.txt")
        实际版本 = 版本文件.read_text(encoding="utf-8").strip()
        if _版本序号(实际版本) != 期望序号:
            raise 更新错误(f"更新包内版本（{实际版本}）与目标版本（{期望版本}）不一致")
        return 程序目录

    if 目标平台 == "darwin":
        应用包 = next(
            (路径 for 路径 in (载荷根目录 / "COCauto.app", *载荷根目录.glob("*.app")) if 路径.is_dir()),
            None,
        )
        if 应用包 is None or not (应用包 / "Contents" / "MacOS" / "COCauto").is_file():
            raise 更新错误("macOS 更新包结构不完整（缺少 COCauto.app 主程序）")
        版本文件 = 应用包 / "Contents" / "Resources" / "版本号.txt"
        if not 版本文件.is_file():
            版本文件 = 应用包 / "Contents" / "Frameworks" / "版本号.txt"
        if not 版本文件.is_file():
            raise 更新错误("macOS 更新包缺少 版本号.txt")
        实际版本 = 版本文件.read_text(encoding="utf-8").strip()
        if _版本序号(实际版本) != 期望序号:
            raise 更新错误(f"更新包内版本（{实际版本}）与目标版本（{期望版本}）不一致")
        return 应用包

    raise 更新错误(f"不支持的更新平台：{目标平台}")


def 下载并准备更新(
    发布: 版本发布,
    *,
    进度回调: Callable[[int, int, str], None] | None = None,
    取消事件=None,
    根目录: str | Path | None = None,
    平台: str | None = None,
) -> Path:
    """完整执行：断点下载 → SHA-256 校验 → 安全解压 → 版本校验 → 写本地清单。"""
    if not 发布.完整包地址 or not 发布.sha256摘要:
        raise 更新错误("当前版本缺少完整包下载地址或 SHA-256 摘要")

    目标目录 = 更新暂存根目录(根目录, 创建=True) / 发布.标签
    目标目录.mkdir(parents=True, exist_ok=True)
    包文件 = 目标目录 / (发布.完整包名 or f"{发布.标签}.zip")
    载荷根目录 = 目标目录 / "payload"
    清单文件 = 目标目录 / "local-inventory.json"

    # 若之前已完整解压校验过，直接复用
    if 清单文件.is_file() and 载荷根目录.is_dir():
        try:
            清单 = json.loads(清单文件.read_text(encoding="utf-8"))
            if (
                清单.get("tag") == 发布.标签
                and 清单.get("sha256") == 发布.sha256摘要.lower()
            ):
                载荷 = 校验解压载荷(载荷根目录, 发布.版本, 平台=平台)
                if callable(进度回调):
                    进度回调(100, 100, "已就绪，等待重启安装")
                return 载荷
        except Exception:
            记录当前异常()

    if not 包文件.is_file():
        断点下载文件(
            发布.完整包地址,
            包文件,
            进度回调=进度回调,
            取消事件=取消事件,
        )

    if callable(进度回调):
        进度回调(1, 1, "正在校验 SHA-256 完整性…")
    实际摘要 = 计算文件SHA256(包文件)
    if 实际摘要 != 发布.sha256摘要.lower():
        包文件.unlink(missing_ok=True)
        raise 更新错误(
            f"更新包 SHA-256 校验失败（已删除损坏文件）：期望 {发布.sha256摘要[:12]}，实际 {实际摘要[:12]}"
        )

    if callable(进度回调):
        进度回调(1, 1, "正在安全解压更新包…")
    安全解压ZIP(包文件, 载荷根目录)
    载荷 = 校验解压载荷(载荷根目录, 发布.版本, 平台=平台)

    # 解压并校验通过后删掉 ZIP 省空间，写出 local-inventory.json
    包文件.unlink(missing_ok=True)
    清单文件.write_text(
        json.dumps(
            {
                "tag": 发布.标签,
                "version": 发布.版本,
                "sha256": 发布.sha256摘要.lower(),
                "payload": str(载荷),
                "prepared_at": datetime.now().isoformat(timespec="seconds"),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    if callable(进度回调):
        进度回调(100, 100, "更新包准备完成，可重启安装")
    return 载荷


def 生成Windows替换脚本(
    安装目录: Path,
    载荷目录: Path,
    主程序PID: int,
    脚本路径: Path,
) -> Path:
    """生成退出后自动替换 Windows 程序（保留数据库/数据集/托管巡检、记录完整日志）并重启的 PowerShell 脚本。"""
    内容 = f"""$ErrorActionPreference = 'Stop'
$TargetPid = {int(主程序PID)}
$InstallDir = '{str(安装目录).replace("'", "''")}'
$StageDir = '{str(载荷目录).replace("'", "''")}'
$ExeName = '部落冲突.exe'
$BackupDir = Join-Path $InstallDir '旧版'
$LogDir = Join-Path $InstallDir 'updates'
if (-not (Test-Path -LiteralPath $LogDir)) {{ New-Item -ItemType Directory -Path $LogDir -Force | Out-Null }}
$LogFile = Join-Path $LogDir 'last-update.log'
function Log([string]$Msg) {{ Add-Content -LiteralPath $LogFile -Value ("[" + (Get-Date -Format 'HH:mm:ss') + "] " + $Msg) -Encoding UTF8 }}

Log "Start Windows atomic update (PID=$TargetPid)"
for ($i = 0; $i -lt 120; $i++) {{
    if (-not (Get-Process -Id $TargetPid -ErrorAction SilentlyContinue)) {{ break }}
    Start-Sleep -Milliseconds 500
}}
Start-Sleep -Milliseconds 800

if (Test-Path -LiteralPath $BackupDir) {{ Remove-Item -LiteralPath $BackupDir -Recurse -Force }}
New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null

$Moved = @()
try {{
    foreach ($Name in @($ExeName, '_internal')) {{
        $Cur = Join-Path $InstallDir $Name
        if (Test-Path -LiteralPath $Cur) {{
            Move-Item -LiteralPath $Cur -Destination (Join-Path $BackupDir $Name) -Force
            $Moved += $Name
        }}
    }}
    foreach ($Name in @($ExeName, '_internal')) {{
        Move-Item -LiteralPath (Join-Path $StageDir $Name) -Destination (Join-Path $InstallDir $Name) -Force
    }}
    Log "Replace succeeded, launching new exe"
}} catch {{
    Log ("Replace failed, rolling back: " + $_)
    foreach ($Name in $Moved) {{
        $Cur = Join-Path $InstallDir $Name
        if (Test-Path -LiteralPath $Cur) {{ Remove-Item -LiteralPath $Cur -Recurse -Force -ErrorAction SilentlyContinue }}
        Move-Item -LiteralPath (Join-Path $BackupDir $Name) -Destination $Cur -Force -ErrorAction SilentlyContinue
    }}
    exit 1
}}

Start-Process -FilePath (Join-Path $InstallDir $ExeName) -WorkingDirectory $InstallDir
"""
    脚本路径.write_text(内容, encoding="utf-8-sig")
    return 脚本路径


def 生成Mac替换脚本(
    应用包路径: Path,
    载荷应用路径: Path,
    主程序PID: int,
    备份根目录: Path,
    脚本路径: Path,
    日志文件: Path | None = None,
) -> Path:
    """生成退出后备份旧版 .app、用 ditto 原子替换、去隔离/重签并重新启动的 Shell 脚本。"""
    import shlex

    日志路径 = 日志文件 or (更新暂存根目录(创建=False) / "last-update.log")
    内容 = f"""#!/bin/sh
set -e
TARGET_PID={int(主程序PID)}
APP={shlex.quote(str(应用包路径))}
STAGE={shlex.quote(str(载荷应用路径))}
ROLLBACK_DIR={shlex.quote(str(备份根目录))}
LOG_FILE={shlex.quote(str(日志路径))}

mkdir -p "$(dirname "$LOG_FILE")"
exec >>"$LOG_FILE" 2>&1
echo "[$(date '+%Y-%m-%d %H:%M:%S')] Start macOS update: PID=$TARGET_PID APP=$APP STAGE=$STAGE"

i=0
while [ "$i" -lt 120 ]; do
    if ! kill -0 "$TARGET_PID" 2>/dev/null; then
        break
    fi
    sleep 0.5
    i=$((i + 1))
done
sleep 0.5

mkdir -p "$ROLLBACK_DIR"
OLD_VER=$(cat "$APP/Contents/Resources/版本号.txt" 2>/dev/null || echo "prev")
BACKUP="$ROLLBACK_DIR/COCauto_${{OLD_VER}}.app"
rm -rf "$BACKUP"
if [ -d "$APP" ]; then
    ditto "$APP" "$BACKUP"
    echo "[$(date '+%H:%M:%S')] Backed up $OLD_VER -> $BACKUP"
fi

if ! (rm -rf "$APP" && ditto "$STAGE" "$APP"); then
    echo "[$(date '+%H:%M:%S')] Replace failed, rolling back"
    rm -rf "$APP"
    if [ -d "$BACKUP" ]; then
        ditto "$BACKUP" "$APP"
    fi
    exit 1
fi

xattr -dr com.apple.quarantine "$APP" 2>/dev/null || true
codesign --force --deep --sign - "$APP" 2>/dev/null || true
echo "[$(date '+%H:%M:%S')] Replace complete, launching $APP"

if ! TMPDIR=/tmp open -n "$APP"; then
    echo "[$(date '+%H:%M:%S')] open -n failed, falling back to direct executable launch"
    TMPDIR=/tmp nohup "$APP/Contents/MacOS/COCauto" >/dev/null 2>&1 &
fi
"""
    脚本路径.write_text(内容, encoding="utf-8")
    try:
        os.chmod(脚本路径, 0o700)
    except OSError:
        pass
    return 脚本路径


def 启动后台替换并重启(
    载荷路径: Path,
    *,
    当前进程PID: int | None = None,
    当前可执行路径: str | Path | None = None,
    平台: str | None = None,
) -> Path:
    """拉起独立后台更新助手，随后由调用方退出当前主程序。"""
    目标平台 = (平台 or sys.platform).lower()
    pid = int(当前进程PID or os.getpid())
    可执行 = Path(当前可执行路径 or sys.executable).resolve()

    if 目标平台 == "win32":
        安装目录 = 可执行.parent
        脚本路径 = 更新暂存根目录(创建=True) / f"cocauto-update-{pid}.ps1"
        生成Windows替换脚本(安装目录, 载荷路径, pid, 脚本路径)
        # 绝不混用 CREATE_NO_WINDOW | DETACHED_PROCESS（Win32 互斥标志会导致静默失败）
        创建标志 = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen(
            [
                "powershell.exe",
                "-NoLogo",
                "-NoProfile",
                "-ExecutionPolicy", "Bypass",
                "-WindowStyle", "Hidden",
                "-File", str(脚本路径),
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=创建标志,
            close_fds=True,
        )
        return 脚本路径

    if 目标平台 == "darwin":
        应用包 = _定位当前mac应用包(可执行)
        if 应用包 is None:
            raise 更新错误("未定位到当前 .app 应用包路径，无法执行自动替换")
        if not os.access(应用包.parent, os.W_OK):
            raise 更新错误(f"当前用户对应用目录无写入权限：{应用包.parent}")
        备份目录 = Path.home() / "Library" / "Application Support" / "COCauto" / "回滚"
        日志文件 = 更新暂存根目录(创建=True) / "last-update.log"
        脚本路径 = 更新暂存根目录(创建=True) / f"cocauto-update-{pid}.sh"
        生成Mac替换脚本(应用包, 载荷路径, pid, 备份目录, 脚本路径, 日志文件=日志文件)
        subprocess.Popen(
            ["/bin/sh", str(脚本路径)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
        )
        return 脚本路径

    raise 更新错误(f"当前平台不支持自动替换：{目标平台}")


def 清理过期更新缓存(当前版本: str = "", *, 根目录: str | Path | None = None) -> int:
    """启动时清理已安装或过期的 updates/v* 暂存目录，保留 release-cache。"""
    当前序号 = _版本序号(当前版本)
    目录 = 更新暂存根目录(根目录, 创建=False)
    if not 目录.is_dir():
        return 0
    已删 = 0
    for 子项 in list(目录.iterdir()):
        if 子项.name == "release-cache" or not 子项.is_dir():
            continue
        子序号 = _版本序号(子项.name)
        if 当前序号 is not None and 子序号 is not None and 子序号 <= 当前序号:
            try:
                shutil.rmtree(子项, ignore_errors=True)
                已删 += 1
            except Exception:
                pass
    return 已删
