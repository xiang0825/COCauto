"""内置 AI：推理程序和模型都由程序自己下载、自己开关，不用另外开 LM Studio。

- 推理程序是 llama.cpp 的 llama-server，模型是 Qwen3.5-4B（能看图）。版本和 SHA256 都写死在这里，对不上就不用。
- 第一次要下载约 3.1 GB，断了可以接着下；放在用户数据目录的「内置AI」里，更新程序不会丢。
- 只在这台电脑上听一个随机端口，要密钥才能用，别的机器连不进来。
- 要用的时候才开；闲 1 分钟模型自己从内存卸掉（占 3 GB 多；大脑一刻钟才想一次，一次问完不到半分钟），下次用再装回去。
- 退出程序时一起关；上次崩了、被强杀剩下的，下次打开程序时按记下的 PID 清掉（只认我们自己这个程序文件）。
"""
from __future__ import annotations

import atexit
import hashlib
import json
import os
import platform
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from 工具包 import 运行路径
from 工具包.异常记录 import 记录当前异常
from 工具包.更新检查器 import 构建TLS上下文

推理版本 = "b13598"
模型叫法 = "内置 Qwen3.5-4B"
闲多久卸掉秒 = 60


@dataclass(frozen=True)
class 要下的:
    名: str
    大小: int
    校验: str
    网址们: tuple[str, ...]


def _推理包(名: str, 大小: int, 校验: str) -> 要下的:
    return 要下的(名, 大小, 校验, (f"https://github.com/ggml-org/llama.cpp/releases/download/{推理版本}/{名}",))


def _模型(名: str, 仓库: str, 提交: str, 原名: str, 大小: int, 校验: str) -> 要下的:
    return 要下的(名, 大小, 校验, (
        f"https://huggingface.co/{仓库}/resolve/{提交}/{原名}",
        f"https://hf-mirror.com/{仓库}/resolve/{提交}/{原名}",
        f"https://modelscope.cn/models/{仓库}/resolve/master/{原名}",
    ))


推理包们 = {
    ("darwin", "arm64"): _推理包(f"llama-{推理版本}-bin-macos-arm64.tar.gz", 17_900_000,
                              "f01bef18b55019669e17deb988bbc14b56b5efb300d2a01c4774ded8579d39c6"),
    # 有显卡用显卡（Vulkan），没有就自动用处理器
    ("win32", "amd64"): _推理包(f"llama-{推理版本}-bin-win-vulkan-x64.zip", 31_100_000,
                             "affdf5a87f6bf6cc6ace883b0c848b80b85fc5303aa399fe3834906fee840fa6"),
}
模型文件 = _模型("qwen3.5-4b-q4_k_m.gguf", "unsloth/Qwen3.5-4B-GGUF", "e87f176479d0855a907a41277aca2f8ee7a09523",
             "Qwen3.5-4B-Q4_K_M.gguf", 2_740_937_888, "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4")
看图文件 = _模型("mmproj-qwen3.5-4b-q8_0.gguf", "ggml-org/Qwen3.5-4B-GGUF", "8d43d974efc48399cb58957ad49c8b26bf5a109c",
             "mmproj-Qwen3.5-4B-Q8_0.gguf", 366_894_560, "5a5ba634d46f9888599963bfc52194eadf099e1efdbee46d71957d911cf62654")


class 下载失败(Exception):
    pass


class 已停下(Exception):
    pass


# ---------------------------------------------------------------- 装了没有
def 目录() -> Path:
    根 = 运行路径.可写数据根目录() or 运行路径.打包版数据根目录() or Path.cwd()
    return Path(根) / "内置AI"


def 推理包() -> 要下的 | None:
    return 推理包们.get((sys.platform, platform.machine().lower().replace("x86_64", "amd64")))


def 推理程序() -> Path | None:
    名 = "llama-server.exe" if sys.platform == "win32" else "llama-server"
    return next(iter(sorted((目录() / 推理版本).rglob(名))), None) if (目录() / 推理版本).is_dir() else None


def 支持() -> bool:
    return 推理包() is not None


def 装好了() -> bool:
    return bool(推理程序()) and all((目录() / 件.名).is_file() for 件 in (模型文件, 看图文件))


def 还要下() -> list[要下的]:
    包 = [] if 推理程序() or 推理包() is None else [推理包()]
    return 包 + [件 for 件 in (模型文件, 看图文件) if not (目录() / 件.名).is_file()]


def 总大小() -> int:
    return sum(件.大小 for 件 in (推理包(), 模型文件, 看图文件) if 件)


# ---------------------------------------------------------------- 下载
_下载锁 = threading.Lock()


def 下载(说: Callable[[int, int], None] = lambda 已下, 总共: None, 停: threading.Event | None = None) -> None:
    """把缺的都下好、校验好。说(已下字节, 总共字节)。停了抛 已停下，下不动抛 下载失败；下过的部分留着，下次接着下。"""
    if not 支持():
        raise 下载失败("这台电脑的系统还不支持内置 AI，可以继续用 LM Studio 或 Ollama。")
    if not _下载锁.acquire(blocking=False):
        raise 下载失败("已经在下载了。")
    try:
        家 = 目录()
        家.mkdir(parents=True, exist_ok=True)
        件们 = 还要下()
        已有 = sum((家 / (件.名 + ".part")).stat().st_size for 件 in 件们 if (家 / (件.名 + ".part")).is_file())
        还缺 = sum(件.大小 for 件 in 件们) - 已有
        if shutil.disk_usage(家).free < 还缺 + 1_500_000_000:
            raise 下载失败(f"硬盘空间不够：还要 {还缺 / 1e9:.1f} GB，另外要留 1.5 GB。")
        总共 = 总大小()
        前面 = 总共 - sum(件.大小 for 件 in 件们)
        for 件 in 件们:
            _下一个(件, 家, lambda 本件, 前=前面: 说(min(总共, 前 + 本件), 总共), 停)
            前面 += 件.大小
            if 件 is 推理包():
                _解开(家 / 件.名, 家 / 推理版本)
                (家 / 件.名).unlink(missing_ok=True)
        说(总共, 总共)
    finally:
        _下载锁.release()


def _下一个(件: 要下的, 家: Path, 说, 停) -> None:
    半 = 家 / (件.名 + ".part")
    错 = ""
    for 轮 in range(3):
        for 网址 in 件.网址们:
            try:
                _接着下(网址, 半, 说, 停)
            except 已停下:
                raise
            except (OSError, urllib.error.URLError, ValueError) as 异常:      # 断网、超时：换个地方接着下
                错 = f"{type(异常).__name__}: {异常}"
                continue
            if _校验(半, 停) == 件.校验:
                os.replace(半, 家 / 件.名)
                return
            错 = "下载到的文件跟官方的校验值对不上"
            半.unlink(missing_ok=True)
        if 停 is not None and 停.wait(3 * (轮 + 1)):
            raise 已停下()
    raise 下载失败(f"{件.名} 下载不下来（{错}）。检查网络后再点一次，会接着下。")


def _接着下(网址: str, 半: Path, 说, 停) -> None:
    有 = 半.stat().st_size if 半.is_file() else 0
    头 = {"User-Agent": "Mozilla/5.0"}
    if 有:
        头["Range"] = f"bytes={有}-"
    try:
        应 = urllib.request.urlopen(urllib.request.Request(网址, headers=头), timeout=30, context=构建TLS上下文())
    except urllib.error.HTTPError as 异常:
        if 异常.code == 416:          # 已经下完，只差校验
            return
        raise
    with 应:
        接上 = 应.status == 206
        if not 接上:
            有 = 0
        该有 = 有 + int(应.headers.get("Content-Length") or 0)
        with open(半, "ab" if 接上 else "wb") as 写:
            while 块 := 应.read(1 << 20):
                if 停 is not None and 停.is_set():
                    raise 已停下()
                写.write(块)
                有 += len(块)
                说(有)
    if 有 < 该有:      # 断线时 read 只会悄悄变短，不报错；不查的话会拿半个文件去校验，再整个删掉重来
        raise OSError(f"传到一半断了（{有}/{该有}）")


def _校验(路: Path, 停=None) -> str:
    算 = hashlib.sha256()
    with open(路, "rb") as 读:
        while 块 := 读.read(1 << 22):
            if 停 is not None and 停.is_set():
                raise 已停下()
            算.update(块)
    return 算.hexdigest()


def _解开(包: Path, 到: Path) -> None:
    临 = 到.with_name(到.name + ".解开中")
    shutil.rmtree(临, ignore_errors=True)
    临.mkdir(parents=True)
    if 包.name.endswith(".zip"):
        with zipfile.ZipFile(包) as 压:
            for 名 in 压.namelist():
                if not (临 / 名).resolve().is_relative_to(临.resolve()):
                    raise 下载失败("推理程序的压缩包不对劲，没有解开。")
            压.extractall(临)
    else:
        with tarfile.open(包) as 压:
            压.extractall(临, filter="data")
    shutil.rmtree(到, ignore_errors=True)
    os.replace(临, 到)
    程 = 推理程序()
    if 程 is None:
        raise 下载失败("推理程序的压缩包里没有 llama-server。")
    程.chmod(程.stat().st_mode | stat.S_IXUSR)


def 删掉() -> None:
    """把下载的程序和模型都删掉（约 3.1 GB）。"""
    停下()
    shutil.rmtree(目录(), ignore_errors=True)


# ---------------------------------------------------------------- 开关
_锁 = threading.RLock()
_要停 = threading.Event()        # 正在等它开起来的时候关程序，别让人干等一分钟
_进程: subprocess.Popen | None = None
_地址 = ""
_密钥 = ""


def 在跑() -> bool:
    return _进程 is not None and _进程.poll() is None


def _记录() -> Path:
    return 目录() / "正在跑.json"


def _空端口() -> int:
    with socket.socket() as 口:
        口.bind(("127.0.0.1", 0))
        return 口.getsockname()[1]


def _是我们的(号: int) -> bool:
    """这个 PID 现在跑的是不是我们目录里的 llama-server（PID 会被系统重复使用）。"""
    try:
        if sys.platform == "win32":
            出 = subprocess.run(
                ["powershell", "-NoProfile", "-Command", f"(Get-Process -Id {int(号)}).Path"],
                capture_output=True, text=True, timeout=15, creationflags=0x08000000).stdout
        else:
            出 = subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(int(号))], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return str(目录() / 推理版本).lower() in 出.lower()


def _清上次剩下的() -> None:
    try:
        号 = int(json.loads(_记录().read_text(encoding="utf-8"))["PID"])
    except (OSError, ValueError, KeyError, TypeError):
        return
    if (_进程 is None or _进程.pid != 号) and _是我们的(号):
        try:
            os.kill(号, 15)
        except OSError:
            pass
    _记录().unlink(missing_ok=True)


def 清掉崩溃剩下的() -> None:
    """程序一打开就清：上次崩了、被强关，模型还开着白占内存（以前要等下次用 AI 才清）。"""
    with _锁:
        _清上次剩下的()


def _通了(地址: str, 秒: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(地址[:-3] + "/health", timeout=秒) as 应:
            return 应.status == 200
    except (OSError, urllib.error.URLError, ValueError):
        return False


def 确保启动(最多等: float = 60.0) -> tuple[str, str] | None:
    """返回 (地址, 密钥)；没装好、开不起来就是 None。已经在跑的马上返回。"""
    global _进程, _地址, _密钥
    with _锁:
        if 在跑() and _地址:
            return _地址, _密钥
        if not 装好了():
            return None
        _清上次剩下的()
        端口, _密钥 = _空端口(), secrets.token_urlsafe(24)
        命令 = [
            str(推理程序()), "-m", 模型文件.名, "--mmproj", 看图文件.名,       # 在目录里跑，路径里的中文不经过它
            "--host", "127.0.0.1", "--port", str(端口), "-c", "8192", "-np", "1", "-ngl", "99",
            "--jinja", "--reasoning", "off", "--no-webui", "--sleep-idle-seconds", str(闲多久卸掉秒),
            "--cache-ram", "0", "--ctx-checkpoints", "1",      # 默认会留 8 GB 旧对话缓存，考了二十几题就从 3.3 涨到 5.5 GB
        ]
        try:
            with open(目录() / "运行.log", "wb") as 日志:
                _进程 = subprocess.Popen(
                    命令, stdin=subprocess.DEVNULL, stdout=日志, stderr=subprocess.STDOUT, cwd=目录(),
                    env={**os.environ, "LLAMA_API_KEY": _密钥}, creationflags=0x08000000 if sys.platform == "win32" else 0)
        except OSError:
            记录当前异常()
            _进程 = None
            return None
        try:
            _记录().write_text(json.dumps({"PID": _进程.pid}), encoding="utf-8")
        except OSError:      # 磁盘满了记不下来：进程已经开了，不能丢下它不管（白占 3 GB 没人关）
            记录当前异常()
        _地址 = f"http://127.0.0.1:{端口}/v1"
        止 = time.monotonic() + 最多等
        while time.monotonic() < 止 and 在跑() and not _要停.is_set():
            if _通了(_地址):
                return _地址, _密钥
            time.sleep(0.4)
        停下()
        return None


def 停下() -> None:
    global _进程, _地址
    _要停.set()
    with _锁:
        _要停.clear()
        程, _进程, _地址 = _进程, None, ""
        if 程 is not None and 程.poll() is None:
            程.terminate()
            try:
                程.wait(8)
            except subprocess.TimeoutExpired:
                程.kill()
        if 程 is not None:
            _记录().unlink(missing_ok=True)


atexit.register(停下)
