"""多设备远程日志与异常现场自动回传（主机轻量接收服务 + 客户端自动上报）。

设计参考 MAA 远程控制/内网日志收集器：
- 主机端（如 Mac 开发机）在设置里开启「主机接收服务」（默认端口 18765，可配配对密钥）；
- 远程设备（如另一台 Windows 挂机电脑）填入主机地址（同 Wi-Fi 用局域网 IP，异地用 Tailscale IP）与密钥；
- 一旦发生异常退出、心跳超时、未知页面待命、Google Play 强更新或手动点击「立即回传」，
  客户端自动把脱敏后的巡检摘要、托管档案账本、异常日志摘要与现场截图 POST 到主机，
  落盘于主机 `<数据目录>/远程上报/<设备名>/<时间>_<类别>/`，排查无需再手动传文件。
"""
from __future__ import annotations

import base64
import hmac
import json
import platform
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

from 工具包.运行路径 import 打包版数据根目录

默认接收端口 = 18765
最大请求字节 = 15 * 1024 * 1024
默认上报节流秒 = 60.0

_服务锁 = threading.Lock()
_当前服务: dict[str, Any] = {
    "server": None,
    "thread": None,
    "port": 0,
    "token": "",
    "root": None,
}
_上报节流锁 = threading.Lock()
_最近上报记录: dict[str, float] = {}


def 获取本机局域网IP() -> str:
    """探测本机可用于局域网/Tailscale 访问的 IPv4 地址（不发外网包）。"""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except Exception:
        pass
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass
    return "127.0.0.1"


def 远程上报根目录(根目录: str | Path | None = None, *, 创建: bool = True) -> Path:
    if 根目录 is not None:
        根 = Path(根目录)
    else:
        根 = 打包版数据根目录() or Path(__file__).resolve().parents[1]
    目录 = 根 / "远程上报"
    if 创建:
        目录.mkdir(parents=True, exist_ok=True)
    return 目录


def _安全目录名(名称: str, 默认: str = "device") -> str:
    清理 = re.sub(r"[^0-9A-Za-z_\-\u4e00-\u9fff]+", "_", str(名称 or "").strip()).strip("_")
    return (清理 or 默认)[:48]


def _规范地址(地址: str) -> str:
    文本 = str(地址 or "").strip().rstrip("/")
    if not 文本:
        return ""
    if not 文本.startswith(("http://", "https://")):
        文本 = "http://" + 文本
    return 文本


def _脱敏文本(文本: str) -> str:
    if not 文本:
        return ""
    try:
        from 应用.问题包 import _规则脱敏

        结果 = str(文本)
        for 模式, 替换 in _规则脱敏:
            结果 = 模式.sub(替换, 结果)
        return 结果
    except Exception:
        return str(文本)


def _校验密钥(预期密钥: str, 收到密钥: str) -> bool:
    预期 = str(预期密钥 or "").strip()
    if not 预期:
        return True
    return hmac.compare_digest(预期.encode("utf-8"), str(收到密钥 or "").strip().encode("utf-8"))


def _落盘远程载荷(载荷: dict[str, Any], 保存根目录: Path, 来源IP: str = "") -> Path:
    设备名 = _安全目录名(载荷.get("设备名") or 来源IP or "remote", "remote")
    类别 = _安全目录名(载荷.get("类别") or "上报", "report")
    时间戳 = time.strftime("%Y%m%d_%H%M%S", time.localtime())
    目标目录 = 保存根目录 / 设备名 / f"{时间戳}_{类别}"
    目标目录.mkdir(parents=True, exist_ok=True)

    元信息 = {
        "接收时间": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
        "来源IP": 来源IP,
        "设备名": str(载荷.get("设备名") or 设备名),
        "系统": str(载荷.get("系统") or ""),
        "版本": str(载荷.get("版本") or ""),
        "类别": str(载荷.get("类别") or ""),
        "原因": str(载荷.get("原因") or ""),
        "客户端时间": str(载荷.get("客户端时间") or ""),
    }
    (目标目录 / "元信息.json").write_text(
        json.dumps(元信息, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if 载荷.get("摘要文本"):
        (目标目录 / "异常摘要.txt").write_text(str(载荷["摘要文本"]), encoding="utf-8")
    if 载荷.get("巡检摘要"):
        (目标目录 / "巡检摘要.log").write_text(str(载荷["巡检摘要"]), encoding="utf-8")
    if 载荷.get("托管账本"):
        账本文本 = (
            json.dumps(载荷["托管账本"], ensure_ascii=False, indent=2)
            if isinstance(载荷["托管账本"], (dict, list))
            else str(载荷["托管账本"])
        )
        (目标目录 / "托管档案账本.json").write_text(账本文本, encoding="utf-8")
    if 载荷.get("截图_b64"):
        try:
            数据 = base64.b64decode(str(载荷["截图_b64"]), validate=True)
            if 数据:
                (目标目录 / "当前.jpg").write_bytes(数据)
        except Exception:
            pass
    if 载荷.get("问题包_b64"):
        try:
            数据 = base64.b64decode(str(载荷["问题包_b64"]), validate=True)
            if 数据:
                (目标目录 / "问题包.zip").write_bytes(数据)
        except Exception:
            pass

    总览行 = (
        f"[{元信息['接收时间']}][{元信息['设备名']}][{元信息['版本']}] "
        f"{元信息['类别']} | {元信息['原因'][:120]} -> {目标目录}\n"
    )
    with (保存根目录 / "远程上报总览.log").open("a", encoding="utf-8") as f:
        f.write(总览行)
    return 目标目录


def 启动主机接收服务(
    端口: int = 默认接收端口,
    密钥: str = "",
    保存根目录: str | Path | None = None,
) -> tuple[bool, str]:
    """在主机后台启动轻量 HTTP 接收器（幂等；端口/密钥变化时自动重启）。"""
    端口 = max(1024, min(65535, int(端口 or 默认接收端口)))
    密钥 = str(密钥 or "").strip()
    目标根 = 远程上报根目录(保存根目录, 创建=True)

    with _服务锁:
        现有 = _当前服务["server"]
        if (
            现有 is not None
            and _当前服务["port"] == 端口
            and _当前服务["token"] == 密钥
            and _当前服务["root"] == 目标根
        ):
            本机IP = 获取本机局域网IP()
            return True, f"主机接收服务已在运行：http://{本机IP}:{端口}"
        if 现有 is not None:
            try:
                现有.shutdown()
                现有.server_close()
            except Exception:
                pass
            _当前服务.update({"server": None, "thread": None, "port": 0, "token": "", "root": None})

        class _处理器(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _回复JSON(self, 状态码: int, 数据: dict[str, Any]) -> None:
                正文 = json.dumps(数据, ensure_ascii=False).encode("utf-8")
                self.send_response(状态码)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(正文)))
                self.end_headers()
                self.wfile.write(正文)

            def do_GET(self) -> None:  # noqa: N802
                if self.path.rstrip("/") != "/api/cocauto/ping":
                    self._回复JSON(404, {"ok": False, "error": "not found"})
                    return
                if not _校验密钥(密钥, self.headers.get("X-COC-Token", "")):
                    self._回复JSON(401, {"ok": False, "error": "unauthorized"})
                    return
                self._回复JSON(200, {
                    "ok": True,
                    "service": "cocauto-remote-receiver",
                    "host": socket.gethostname(),
                    "time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
                })

            def do_POST(self) -> None:  # noqa: N802
                if self.path.rstrip("/") != "/api/cocauto/report":
                    self._回复JSON(404, {"ok": False, "error": "not found"})
                    return
                if not _校验密钥(密钥, self.headers.get("X-COC-Token", "")):
                    self._回复JSON(401, {"ok": False, "error": "unauthorized"})
                    return
                try:
                    长度 = int(self.headers.get("Content-Length", "0") or "0")
                except ValueError:
                    self._回复JSON(400, {"ok": False, "error": "invalid content-length"})
                    return
                if 长度 <= 0 or 长度 > 最大请求字节:
                    self._回复JSON(413, {"ok": False, "error": "payload too large or empty"})
                    return
                try:
                    原始 = self.rfile.read(长度)
                    载荷 = json.loads(原始.decode("utf-8"))
                    if not isinstance(载荷, dict):
                        raise ValueError("payload must be json object")
                except Exception as 异常:
                    self._回复JSON(400, {"ok": False, "error": f"bad json: {异常}"})
                    return
                try:
                    来源IP = self.client_address[0] if self.client_address else ""
                    目录 = _落盘远程载荷(载荷, 目标根, 来源IP=来源IP)
                    self._回复JSON(200, {"ok": True, "saved_dir": str(目录)})
                except Exception as 异常:
                    self._回复JSON(500, {"ok": False, "error": str(异常)})

        try:
            服务 = ThreadingHTTPServer(("0.0.0.0", 端口), _处理器)
            服务.daemon_threads = True
            线程 = threading.Thread(target=服务.serve_forever, name="cocauto-remote-receiver", daemon=True)
            线程.start()
        except Exception as 异常:
            return False, f"启动主机接收服务失败（端口 {端口}）：{异常}"

        _当前服务.update({"server": 服务, "thread": 线程, "port": 端口, "token": 密钥, "root": 目标根})
        本机IP = 获取本机局域网IP()
        return True, f"主机接收服务已启动：http://{本机IP}:{端口}（保存至 {目标根}）"


def 停止主机接收服务() -> None:
    with _服务锁:
        现有 = _当前服务["server"]
        if 现有 is not None:
            try:
                现有.shutdown()
                现有.server_close()
            except Exception:
                pass
        _当前服务.update({"server": None, "thread": None, "port": 0, "token": "", "root": None})


def 主机接收服务状态() -> dict[str, Any]:
    with _服务锁:
        运行中 = _当前服务["server"] is not None
        端口 = int(_当前服务["port"] or 0)
        return {
            "运行中": 运行中,
            "端口": 端口,
            "局域网地址": f"http://{获取本机局域网IP()}:{端口}" if 运行中 and 端口 else "",
            "保存目录": str(_当前服务["root"]) if _当前服务["root"] else "",
        }


def 构造上报载荷(
    类别: str,
    原因: str,
    *,
    设备名: str = "",
    附带截图: bool = True,
    当前图像=None,
    摘要文本: str = "",
    根目录: str | Path | None = None,
) -> dict[str, Any]:
    """组装脱敏远程上报数据包（含巡检摘要、托管账本与可选现场截图）。"""
    根 = Path(根目录) if 根目录 is not None else (打包版数据根目录() or Path(__file__).resolve().parents[1])
    try:
        from 工具包.版本管理 import 获取本地版本号
        版本号 = str(获取本地版本号() or "").strip()
    except Exception:
        版本号 = ""

    巡检摘要 = ""
    巡检文件 = 根 / "托管巡检" / "巡检摘要.log"
    if 巡检文件.is_file():
        try:
            行们 = 巡检文件.read_text(encoding="utf-8", errors="ignore").splitlines()
            巡检摘要 = _脱敏文本("\n".join(行们[-120:]))
        except Exception:
            巡检摘要 = ""

    托管账本 = None
    账本文件 = 根 / "托管巡检" / "托管档案账本.json"
    if 账本文件.is_file():
        try:
            原文本 = 账本文件.read_text(encoding="utf-8", errors="ignore")
            托管账本 = json.loads(_脱敏文本(原文本))
        except Exception:
            托管账本 = None

    截图_b64 = ""
    if 附带截图 and 当前图像 is not None:
        try:
            import cv2
            import numpy as np

            if isinstance(当前图像, np.ndarray) and 当前图像.ndim == 3:
                h, w = 当前图像.shape[:2]
                图 = 当前图像
                if w > 1280:
                    图 = cv2.resize(当前图像, (1280, max(1, int(round(h * 1280 / w)))), interpolation=cv2.INTER_AREA)
                ok, buf = cv2.imencode(".jpg", 图, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
                if ok and len(buf) <= 900 * 1024:
                    截图_b64 = base64.b64encode(buf.tobytes()).decode("ascii")
        except Exception:
            截图_b64 = ""

    return {
        "设备名": str(设备名 or socket.gethostname()).strip(),
        "系统": f"{platform.system()} {platform.release()}",
        "版本": 版本号,
        "类别": str(类别 or "手动上报"),
        "原因": _脱敏文本(str(原因 or "")),
        "客户端时间": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
        "摘要文本": _脱敏文本(str(摘要文本 or "")),
        "巡检摘要": 巡检摘要,
        "托管账本": 托管账本,
        "截图_b64": 截图_b64,
    }


def 测试主机连接(地址: str, 密钥: str = "", 超时秒: float = 5.0) -> tuple[bool, str]:
    基础 = _规范地址(地址)
    if not 基础:
        return False, "请先填写主机接收地址（如 http://192.168.1.10:18765）"
    请求 = urllib.request.Request(f"{基础}/api/cocauto/ping", method="GET")
    if 密钥:
        请求.add_header("X-COC-Token", str(密钥).strip())
    try:
        with urllib.request.urlopen(请求, timeout=超时秒) as 响应:
            数据 = json.loads(响应.read().decode("utf-8", errors="ignore") or "{}")
            if 数据.get("ok"):
                return True, f"连接成功！主机：{数据.get('host', '?')}（{数据.get('time', '')}）"
            return False, f"主机返回异常：{数据}"
    except urllib.error.HTTPError as 异常:
        if 异常.code == 401:
            return False, "配对密钥不匹配（401），请核对两端密钥"
        return False, f"HTTP 错误 {异常.code}"
    except Exception as 异常:
        return False, f"无法连接主机：{异常}"


def 上报至主机(
    地址: str,
    载荷: dict[str, Any],
    *,
    密钥: str = "",
    超时秒: float = 15.0,
) -> tuple[bool, str]:
    基础 = _规范地址(地址)
    if not 基础:
        return False, "未配置主机接收地址"
    正文 = json.dumps(载荷, ensure_ascii=False).encode("utf-8")
    请求 = urllib.request.Request(
        f"{基础}/api/cocauto/report",
        data=正文,
        method="POST",
        headers={"Content-Type": "application/json; charset=utf-8"},
    )
    if 密钥:
        请求.add_header("X-COC-Token", str(密钥).strip())
    try:
        with urllib.request.urlopen(请求, timeout=超时秒) as 响应:
            数据 = json.loads(响应.read().decode("utf-8", errors="ignore") or "{}")
            if 数据.get("ok"):
                return True, f"已回传主机：{数据.get('saved_dir', '')}"
            return False, f"主机拒绝：{数据}"
    except urllib.error.HTTPError as 异常:
        if 异常.code == 401:
            return False, "回传被拒：配对密钥不匹配（401）"
        return False, f"回传 HTTP 错误 {异常.code}"
    except Exception as 异常:
        return False, f"回传失败：{异常}"


def 异步上报至主机(
    设置: Any,
    类别: str,
    原因: str,
    *,
    当前图像=None,
    摘要文本: str = "",
    根目录: str | Path | None = None,
    日志回调: Callable[[str], None] | None = None,
    节流秒: float = 默认上报节流秒,
) -> bool:
    """后台非阻塞自动回传到主机；未开启或未填地址时安静跳过，绝不阻塞脚本。"""
    if 设置 is None or not bool(getattr(设置, "是否开启远程上报", False)):
        return False
    地址 = _规范地址(str(getattr(设置, "远程上报地址", "") or ""))
    if not 地址:
        return False
    现在 = time.monotonic()
    节流键 = f"{地址}|{类别}"
    with _上报节流锁:
        上次 = _最近上报记录.get(节流键, 0.0)
        if 节流秒 > 0 and (现在 - 上次) < 节流秒:
            return False
        _最近上报记录[节流键] = 现在

    密钥 = str(getattr(设置, "远程上报密钥", "") or "").strip()
    设备名 = str(getattr(设置, "远程上报设备名", "") or "").strip()
    附带截图 = bool(getattr(设置, "远程上报附带截图", True))
    图副本 = 当前图像.copy() if hasattr(当前图像, "copy") else None

    def _执行():
        try:
            载荷 = 构造上报载荷(
                类别,
                原因,
                设备名=设备名,
                附带截图=附带截图,
                当前图像=图副本,
                摘要文本=摘要文本,
                根目录=根目录,
            )
            ok, 说明 = 上报至主机(地址, 载荷, 密钥=密钥)
            if callable(日志回调):
                日志回调(f"[远程上报] {说明}" if ok else f"[远程上报警告] {说明}")
        except Exception as 异常:
            if callable(日志回调):
                日志回调(f"[远程上报警告] {异常}")

    threading.Thread(target=_执行, name="cocauto-remote-upload", daemon=True).start()
    return True
