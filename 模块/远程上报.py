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
默认发现端口 = 18766
默认内置配对密钥 = "cocauto-lan-v1"
发现请求载荷 = b"COCAUTO_DISCOVER_V1"
最大请求字节 = 15 * 1024 * 1024
默认上报节流秒 = 60.0
默认定期巡检间隔秒 = 1800.0

_服务锁 = threading.Lock()
_当前服务: dict[str, Any] = {
    "server": None,
    "thread": None,
    "port": 0,
    "token": "",
    "root": None,
    "udp_sock": None,
    "udp_thread": None,
    "udp_stop": None,
    "discover_port": 0,
}
_上报节流锁 = threading.Lock()
_最近上报记录: dict[str, float] = {}
_已发现主机缓存: dict[str, Any] = {"url": "", "ts": 0.0, "host": ""}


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


class _可复用HTTP服务(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def server_bind(self) -> None:
        # 跳过 HTTPServer 默认的 socket.getfqdn() 反向 DNS 查询，避免 macOS 打包版主线程卡顿 15~20 秒
        import socketserver

        socketserver.TCPServer.server_bind(self)
        self.server_name = "0.0.0.0"
        self.server_port = self.server_address[1]


def _停止发现应答内部() -> None:
    停止事件 = _当前服务.get("udp_stop")
    if 停止事件 is not None:
        try:
            停止事件.set()
        except Exception:
            pass
    套接字 = _当前服务.get("udp_sock")
    if 套接字 is not None:
        try:
            套接字.close()
        except Exception:
            pass
    _当前服务.update({"udp_sock": None, "udp_thread": None, "udp_stop": None, "discover_port": 0})


def _启动发现应答内部(http端口: int, 发现端口: int = 默认发现端口) -> None:
    """后台 UDP 广播应答（参考手机局域网自动配对）：让同网段挂机电脑零配置找到本机主机。"""
    _停止发现应答内部()
    if 发现端口 <= 0:
        return
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            except OSError:
                pass
        sock.bind(("0.0.0.0", int(发现端口)))
        sock.settimeout(0.8)
    except Exception:
        return

    停止事件 = threading.Event()

    def _循环():
        while not 停止事件.is_set():
            try:
                数据, 来源 = sock.recvfrom(512)
            except socket.timeout:
                continue
            except OSError:
                break
            if not 数据 or not 数据.startswith(发现请求载荷):
                continue
            try:
                回复 = json.dumps(
                    {
                        "service": "cocauto-remote-receiver",
                        "v": 1,
                        "host": socket.gethostname(),
                        "ip": 获取本机局域网IP(),
                        "port": int(http端口),
                    },
                    ensure_ascii=False,
                ).encode("utf-8")
                sock.sendto(回复, 来源)
            except Exception:
                continue

    线程 = threading.Thread(target=_循环, name="cocauto-udp-discovery", daemon=True)
    线程.start()
    _当前服务.update({
        "udp_sock": sock,
        "udp_thread": 线程,
        "udp_stop": 停止事件,
        "discover_port": int(发现端口),
    })


def 启动主机接收服务(
    端口: int = 默认接收端口,
    密钥: str = "",
    保存根目录: str | Path | None = None,
    *,
    启用局域网发现: bool = True,
    发现端口: int = 默认发现端口,
) -> tuple[bool, str]:
    """在主机后台启动轻量 HTTP 接收器 + UDP 自动发现应答（幂等；端口/密钥变化时自动重启）。"""
    端口 = max(1024, min(65535, int(端口 or 默认接收端口)))
    密钥 = str(密钥 or "").strip() or 默认内置配对密钥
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
            _停止发现应答内部()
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
            服务 = _可复用HTTP服务(("0.0.0.0", 端口), _处理器)
            线程 = threading.Thread(target=服务.serve_forever, name="cocauto-remote-receiver", daemon=True)
            线程.start()
        except Exception as 异常:
            return False, f"启动主机接收服务失败（端口 {端口}）：{异常}"

        _当前服务.update({"server": 服务, "thread": 线程, "port": 端口, "token": 密钥, "root": 目标根})
        if 启用局域网发现:
            _启动发现应答内部(端口, 发现端口=发现端口)
        本机IP = 获取本机局域网IP()
        return True, f"主机接收服务已启动：http://{本机IP}:{端口}（已开启局域网免配置发现，保存至 {目标根}）"


def 停止主机接收服务() -> None:
    with _服务锁:
        _停止发现应答内部()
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


def 自动发现局域网主机(
    超时秒: float = 1.5,
    *,
    发现端口: int = 默认发现端口,
    广播地址列表: tuple[str, ...] | None = None,
) -> dict[str, Any] | None:
    """通过局域网 UDP 广播自动寻找运行中的 COCauto 主机（零配置，参考手机端配对）。"""
    目标们: list[str] = []
    if 广播地址列表 is not None:
        目标们.extend(str(a) for a in 广播地址列表 if a)
    else:
        目标们.append("255.255.255.255")
        本机IP = 获取本机局域网IP()
        段 = 本机IP.split(".")
        if len(段) == 4 and 段[0] != "127":
            子网广播 = f"{段[0]}.{段[1]}.{段[2]}.255"
            if 子网广播 not in 目标们:
                目标们.append(子网广播)

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.settimeout(max(0.2, float(超时秒)))
            for 地址 in 目标们:
                try:
                    sock.sendto(发现请求载荷, (地址, int(发现端口)))
                except OSError:
                    continue
            截止 = time.monotonic() + max(0.2, float(超时秒))
            while time.monotonic() < 截止:
                剩余 = max(0.05, 截止 - time.monotonic())
                sock.settimeout(剩余)
                try:
                    数据, 来源 = sock.recvfrom(1024)
                except socket.timeout:
                    break
                except OSError:
                    break
                try:
                    信息 = json.loads(数据.decode("utf-8", errors="ignore"))
                except Exception:
                    continue
                if not isinstance(信息, dict) or 信息.get("service") != "cocauto-remote-receiver":
                    continue
                端口 = int(信息.get("port") or 默认接收端口)
                ip = str(信息.get("ip") or "").strip()
                if not ip or ip.startswith("127."):
                    ip = str(来源[0])
                url = f"http://{ip}:{端口}"
                _已发现主机缓存.update({"url": url, "ts": time.monotonic(), "host": str(信息.get("host") or "")})
                return {"url": url, "ip": ip, "port": 端口, "host": str(信息.get("host") or "")}
    except Exception:
        return None
    return None


def _解析有效上报目标(设置: Any) -> tuple[str, str]:
    """返回 (目标URL, 密钥)；优先手动地址，未填时启用局域网零配置自动发现。"""
    手动地址 = _规范地址(str(getattr(设置, "远程上报地址", "") or ""))
    密钥 = str(getattr(设置, "远程上报密钥", "") or "").strip() or 默认内置配对密钥
    if 手动地址:
        return 手动地址, 密钥

    # 本机正在充当主机接收器且未配置外部地址时，绝不自己回传给自己
    if 主机接收服务状态().get("运行中"):
        return "", 密钥

    if not bool(getattr(设置, "是否自动发现局域网主机", True)):
        return "", 密钥

    缓存URL = str(_已发现主机缓存.get("url") or "")
    缓存时间 = float(_已发现主机缓存.get("ts") or 0.0)
    if 缓存URL and (time.monotonic() - 缓存时间) < 600.0:
        return 缓存URL, 密钥

    发现 = 自动发现局域网主机(超时秒=1.2)
    if 发现 and 发现.get("url"):
        return str(发现["url"]), 密钥
    return "", 密钥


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
    附带截图覆盖: bool | None = None,
) -> bool:
    """后台非阻塞自动回传到主机（支持局域网免配置自动发现，绝不阻塞脚本）。"""
    if 设置 is None:
        return False
    显式开启 = bool(getattr(设置, "是否开启远程上报", False))
    自动发现开启 = bool(getattr(设置, "是否自动发现局域网主机", True))
    if not 显式开启 and not 自动发现开启:
        return False
    # 本机是主机且未手动指定外部地址时，不自传
    手动地址 = _规范地址(str(getattr(设置, "远程上报地址", "") or ""))
    if not 手动地址 and 主机接收服务状态().get("运行中"):
        return False

    现在 = time.monotonic()
    节流键 = f"{手动地址 or 'auto'}|{类别}"
    with _上报节流锁:
        上次 = _最近上报记录.get(节流键, 0.0)
        if 节流秒 > 0 and (现在 - 上次) < 节流秒:
            return False
        _最近上报记录[节流键] = 现在

    设备名 = str(getattr(设置, "远程上报设备名", "") or "").strip()
    附带截图 = bool(getattr(设置, "远程上报附带截图", True)) if 附带截图覆盖 is None else bool(附带截图覆盖)
    图副本 = 当前图像.copy() if (附带截图 and hasattr(当前图像, "copy")) else None

    def _执行():
        try:
            地址, 密钥 = _解析有效上报目标(设置)
            if not 地址:
                return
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
            if not ok and not 手动地址:
                # 缓存的主机 IP 可能变了，重扫一次局域网重试
                _已发现主机缓存["ts"] = 0.0
                新发现 = 自动发现局域网主机(超时秒=1.2)
                if 新发现 and 新发现.get("url") and 新发现["url"] != 地址:
                    ok, 说明 = 上报至主机(str(新发现["url"]), 载荷, 密钥=密钥)
            if callable(日志回调):
                日志回调(f"[远程上报] {说明}" if ok else f"[远程上报警告] {说明}")
        except Exception as 异常:
            if callable(日志回调):
                日志回调(f"[远程上报警告] {异常}")

    threading.Thread(target=_执行, name="cocauto-remote-upload", daemon=True).start()
    return True


def 定期同步巡检至主机(
    设置: Any,
    *,
    原因: str = "定期巡检状态同步",
    根目录: str | Path | None = None,
    日志回调: Callable[[str], None] | None = None,
    间隔秒: float = 默认定期巡检间隔秒,
) -> bool:
    """每 30 分钟静默同步一次纯文本巡检摘要与托管账本到主机（无截图，~5KB），免去手动查日志。"""
    return 异步上报至主机(
        设置,
        "定期巡检",
        原因,
        当前图像=None,
        摘要文本="",
        根目录=根目录,
        日志回调=日志回调,
        节流秒=间隔秒,
        附带截图覆盖=False,
    )
