"""内置 AI：自己下载、校验、开关（用户 2026-12-22：可不可以内置 ai，不用再开多一个 LM）。"""
import hashlib
import http.server
import io
import json
import os
import sys
import tarfile
import threading
import time
from types import SimpleNamespace

import pytest

from 模块 import 内置AI, 本地模型助手

假服务 = '''#!%s
import http.server, json, os, sys
口 = int(sys.argv[sys.argv.index("--port") + 1])
class 答(http.server.BaseHTTPRequestHandler):
    def _回(self, 码, 物):
        文 = json.dumps(物).encode(); self.send_response(码); self.send_header("Content-Length", str(len(文))); self.end_headers(); self.wfile.write(文)
    def do_GET(self):
        self._回(200, {"status": "ok"} if self.path == "/health" else {"data": [{"id": "x.gguf"}]})
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        对 = self.headers.get("Authorization") == "Bearer " + os.environ["LLAMA_API_KEY"]
        self._回(200 if 对 else 401, {"choices": [{"message": {"content": '{"index": 1}'}}]})
    def log_message(self, *_): pass
http.server.HTTPServer(("127.0.0.1", 口), 答).serve_forever()
''' % sys.executable


@pytest.fixture
def 家(monkeypatch, tmp_path):
    monkeypatch.setenv("COCAUTO_DATA_ROOT", str(tmp_path))
    本地模型助手.重置运行状态()
    yield 内置AI.目录()
    内置AI.停下()
    本地模型助手.重置运行状态()


@pytest.fixture
def 网站():
    """假的下载站：支持断点续传；坏 = 前几次传一半就断。"""
    站 = SimpleNamespace(内容={}, 断几次=0, 请求=[])

    class 发(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            站.请求.append((self.path, self.headers.get("Range")))
            体 = 站.内容.get(self.path)
            if 体 is None:
                self.send_error(404)
                return
            起 = int((self.headers.get("Range") or "bytes=0-")[6:-1])
            if 起 >= len(体):
                self.send_error(416)
                return
            self.send_response(206 if 起 else 200)
            self.send_header("Content-Length", str(len(体) - 起))
            self.end_headers()
            if 站.断几次:
                站.断几次 -= 1
                self.wfile.write(体[起:起 + (len(体) - 起) // 2])
                self.close_connection = True
                return
            self.wfile.write(体[起:])

        def log_message(self, *_):
            pass

    服 = http.server.ThreadingHTTPServer(("127.0.0.1", 0), 发)
    threading.Thread(target=服.serve_forever, daemon=True).start()
    站.址 = f"http://127.0.0.1:{服.server_port}"
    yield 站
    服.shutdown()
    服.server_close()


def _件(站, 名, 体, 校验=None, 前面=()):
    站.内容["/" + 名] = 体
    return 内置AI.要下的(名, len(体), 校验 or hashlib.sha256(体).hexdigest(), (*前面, f"{站.址}/{名}"))


def _压缩包(名="b/llama-server", 体=None):
    缓 = io.BytesIO()
    with tarfile.open(fileobj=缓, mode="w:gz") as 压:
        信 = tarfile.TarInfo(名)
        文 = (体 or 假服务).encode()
        信.size = len(文)
        压.addfile(信, io.BytesIO(文))
    return 缓.getvalue()


@pytest.fixture
def 能装(monkeypatch, 网站, 家):
    包 = _件(网站, "llama.tar.gz", _压缩包())
    monkeypatch.setattr(内置AI, "推理包", lambda: 包)
    monkeypatch.setattr(内置AI, "模型文件", _件(网站, "m.gguf", os.urandom(300_000)))
    monkeypatch.setattr(内置AI, "看图文件", _件(网站, "v.gguf", os.urandom(50_000)))
    return 网站


不是视窗 = pytest.mark.skipif(sys.platform == "win32", reason="假的推理程序是脚本，Windows 上不能直接跑")


@不是视窗
def test_下载到能用_一条龙(能装, 家):
    进 = []
    内置AI.下载(lambda 已下, 总共: 进.append((已下, 总共)))
    assert 内置AI.装好了() and 进[-1][0] == 进[-1][1] == 内置AI.总大小()
    assert [a for a, _ in 进] == sorted(a for a, _ in 进)
    assert not list(家.glob("*.part")) and not (家 / "llama.tar.gz").exists()
    设 = SimpleNamespace(是否启用本地模型辅助=True, 本地模型来源="内置", 本地模型服务地址="http://127.0.0.1:1/v1")
    答 = 本地模型助手.调用聊天补全(本地模型助手.从设置读取配置(设), [{"role": "user", "content": "?"}])
    assert 答["JSON"] == {"index": 1} and 答["模型"] == 内置AI.模型叫法
    地址 = 内置AI.确保启动()
    assert 内置AI.确保启动() == 地址, "已经开着就用同一个"
    内置AI.停下()
    assert not 内置AI.在跑() and not (家 / "正在跑.json").exists()


def test_断了接着下_不从头来(能装, 家):
    能装.断几次 = 1
    内置AI._下一个(内置AI.模型文件, 家_(家), lambda _: None, None)
    assert [头 for 路, 头 in 能装.请求 if 路 == "/m.gguf"][1].startswith("bytes=1")


def 家_(家):
    家.mkdir(parents=True, exist_ok=True)
    return 家


def test_第一个网址坏了换下一个(网站, 家):
    件 = _件(网站, "x.gguf", b"abc" * 1000, 前面=(网站.址 + "/没有这个",))
    内置AI._下一个(件, 家_(家), lambda _: None, None)
    assert (家 / "x.gguf").read_bytes() == b"abc" * 1000


def test_校验值不对就不用(monkeypatch, 网站, 家):
    件 = _件(网站, "x.gguf", b"abc" * 1000, 校验="0" * 64)
    monkeypatch.setattr(内置AI.threading.Event, "wait", lambda *_: False)
    with pytest.raises(内置AI.下载失败, match="校验"):
        内置AI._下一个(件, 家_(家), lambda _: None, threading.Event())
    assert not (家 / "x.gguf").exists() and not (家 / "x.gguf.part").exists()


def test_中途停下_留着下次接着(能装, 家):
    停 = threading.Event()
    (家_(家) / "m.gguf.part").write_bytes(能装.内容["/m.gguf"][:1000])
    停.set()
    with pytest.raises(内置AI.已停下):
        内置AI.下载(停=停)
    assert (家 / "m.gguf.part").exists() and not 内置AI.装好了()
    assert 内置AI._下载锁.acquire(blocking=False), "停下以后还能再点下载"
    内置AI._下载锁.release()


def test_硬盘不够先说(monkeypatch, 能装):
    monkeypatch.setattr(内置AI.shutil, "disk_usage", lambda _: SimpleNamespace(free=1000))
    with pytest.raises(内置AI.下载失败, match="硬盘空间不够"):
        内置AI.下载()
    assert not 能装.请求


def test_压缩包想写到外面去_不解(家, tmp_path):
    包 = 家_(家) / "坏.tar.gz"
    包.write_bytes(_压缩包("../../外面"))
    with pytest.raises(Exception):
        内置AI._解开(包, 家 / 内置AI.推理版本)
    assert not (tmp_path / "外面").exists() and 内置AI.推理程序() is None


def test_没下载_当作连不上_不报错(家):
    设 = SimpleNamespace(是否启用本地模型辅助=True, 本地模型来源="内置")
    配置 = 本地模型助手.从设置读取配置(设)
    assert 配置["地址"] == 本地模型助手.内置地址 == 本地模型助手.规范服务地址("内置")
    assert 本地模型助手.调用聊天补全(配置, [{"role": "user", "content": "?"}]) is None
    assert not 本地模型助手.探测本地模型服务("内置")["可用"]


@不是视窗
def test_上次强杀剩下的_只清自己那个(monkeypatch, 能装, 家):
    内置AI.下载()
    内置AI.确保启动()
    旧 = 内置AI._进程
    内置AI._进程 = None                 # 像程序被强杀：子进程还在，记录还在
    内置AI.确保启动()
    旧.wait(10)
    assert 内置AI._进程.pid != 旧.pid and 内置AI.在跑()
    # 记录里的 PID 已经是别的程序：不碰它
    内置AI.停下()
    (家 / "正在跑.json").write_text(json.dumps({"PID": os.getpid()}), encoding="utf-8")
    杀 = []
    monkeypatch.setattr(内置AI.os, "kill", lambda *参: 杀.append(参))
    内置AI._清上次剩下的()
    assert not 杀


@不是视窗
def test_开不起来就算了_不拖住挂机(能装, 家):
    内置AI.下载()
    内置AI.推理程序().write_text("#!/bin/sh\nexit 3\n")
    起 = time.monotonic()
    assert 内置AI.确保启动(最多等=20) is None
    assert time.monotonic() - 起 < 5


@不是视窗
def test_正在开的时候关程序_不用等满(能装, 家):
    内置AI.下载()
    内置AI.推理程序().write_text("#!/bin/sh\nexec sleep 60\n")      # 开着，但一直不通
    得 = []
    线 = threading.Thread(target=lambda: 得.append(内置AI.确保启动(最多等=40)))
    线.start()
    time.sleep(1)
    起 = time.monotonic()
    内置AI.停下()
    线.join(10)
    assert 得 == [None] and time.monotonic() - 起 < 8 and not 内置AI.在跑()


def test_固定的版本和校验值写全了():
    for 件 in (*内置AI.推理包们.values(), 内置AI.模型文件, 内置AI.看图文件):
        assert len(件.校验) == 64 and 件.大小 > 10_000_000 and all(址.startswith("https://") for 址 in 件.网址们)
    assert 内置AI.推理版本 in 内置AI.推理包们[("darwin", "arm64")].网址们[0]


def test_设置页_下好自动启用_停用不动别的(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("COCAUTO_DATA_ROOT", str(tmp_path))
    from PySide6.QtWidgets import QApplication

    from 界面 import 内置AI卡 as 卡模块

    应用 = QApplication.instance() or QApplication([])
    assert 应用
    monkeypatch.setattr(卡模块.内置AI, "支持", lambda: True)
    monkeypatch.setattr(卡模块, "后台执行", lambda 函数, 成功, 失败: 成功(None))
    卡 = 卡模块.内置AI卡()
    发 = []
    卡.改用内置.connect(发.append)
    assert "下载并启用" in 卡.主钮.text() and 卡.删钮.isHidden()
    卡.主钮.click()
    assert 发 == [True]
    monkeypatch.setattr(卡模块.内置AI, "装好了", lambda: True)
    卡.写(True)
    assert 卡.主钮.text() == "停用" and not 卡.删钮.isHidden()
    卡.主钮.click()
    assert 发 == [True, False]


def test_选内置就把地址那几行收起来(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from 应用 import 任务计划 as 计划
    from 数据库.任务数据库 import 玩家设置
    from 界面.参数表单 import 参数表单

    应用 = QApplication.instance() or QApplication([])
    assert 应用
    表单 = 参数表单(lambda: None)
    表单.显示(计划.高级参数表["adv_local_ai"], 玩家设置())
    行 = 表单._行["本地模型服务地址"][0]
    assert not 行.isHidden()
    表单.编辑器["本地模型来源"].setCurrentText("内置")
    assert 行.isHidden() and not 表单._行["本地模型视觉救场"][0].isHidden()
    表单.过滤("地址")
    表单.过滤("")
    assert 行.isHidden(), "搜完清空也不能又冒出来"
