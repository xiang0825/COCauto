"""识别基准只读来源，快照与结果均留在工作区临时目录。"""
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from scripts.识别基准 import 快照图片, 运行识别, 比较记录


@pytest.fixture(autouse=True)
def _临时根指向本次测试目录(tmp_path, monkeypatch, request):
    """脚本只许写工作区 .tmp；测试里把它换成 pytest 给的临时目录（越界测试除外）。"""
    import scripts.识别基准 as 基准

    if "禁止在工作区临时目录之外" not in request.node.name and "越界符号链接" not in request.node.name:
        monkeypatch.setattr(基准, "临时根", tmp_path.resolve())


def _写图(路径, 图):
    成功, 编码 = cv2.imencode(".png", 图)
    assert 成功
    路径.write_bytes(编码.tobytes())


def test_快照固定内容并隐藏来源路径(tmp_path):
    来源 = tmp_path / "来源"
    来源.mkdir()
    原图 = 来源 / "玩家名字.png"
    _写图(原图, np.full((600, 800, 3), 80, np.uint8))
    _写图(来源 / "图标.png", np.zeros((40, 40, 3), np.uint8))
    结果 = 快照图片([来源], tmp_path / "快照")
    assert (结果["有效"], 结果["忽略"]) == (1, 1)
    内容 = 结果["清单"].read_text(encoding="utf-8")
    assert "玩家名字" not in 内容 and str(来源) not in 内容
    条目 = json.loads(内容)
    副本 = 结果["清单"].parent / 条目["副本"]
    保存内容 = 副本.read_bytes()
    原图.write_bytes(b"changed")
    assert 副本.read_bytes() == 保存内容


def test_禁止在工作区临时目录之外写基准(tmp_path):
    来源 = tmp_path / "来源"
    来源.mkdir()
    with pytest.raises(ValueError, match="临时目录"):
        快照图片([来源], Path("/tmp/cocauto-benchmark-disallowed"))


def test_输出目录内部的越界符号链接也被拒绝(tmp_path, monkeypatch):
    来源 = tmp_path / "来源"
    来源.mkdir()
    _写图(来源 / "画面.png", np.zeros((600, 800, 3), np.uint8))
    输出 = tmp_path / "快照"
    输出.mkdir()
    (输出 / "图片").symlink_to(Path("/tmp"), target_is_directory=True)
    原写入 = Path.write_bytes
    def 防越界(文件, 内容):
        if not 文件.resolve().is_relative_to(tmp_path):
            raise ValueError("临时目录外禁止写入")
        return 原写入(文件, 内容)
    monkeypatch.setattr(Path, "write_bytes", 防越界)
    with pytest.raises(ValueError, match="临时目录"):
        快照图片([来源], 输出)


def test_两种模式均运行真实页面识别并记录耗时(tmp_path):
    来源 = tmp_path / "来源"
    来源.mkdir()
    _写图(来源 / "空白.png", np.zeros((600, 800, 3), np.uint8))
    快照 = 快照图片([来源], tmp_path / "快照")
    结果 = 运行识别(快照["清单"], tmp_path / "识别结果.jsonl")
    行 = [json.loads(行) for 行 in (tmp_path / "识别结果.jsonl").read_text(encoding="utf-8").splitlines()]
    assert 结果["识别数"] == 2 and {项["战斗中"] for 项 in 行} == {False, True}
    assert all({"页面", "世界", "可信度", "依据", "耗时毫秒", "阶段毫秒"} <= set(项) for 项 in 行)
    assert all(项["耗时毫秒"] >= 0 for 项 in 行)
    汇总 = tmp_path / "识别结果.jsonl.summary.json"
    assert json.loads(汇总.read_text(encoding="utf-8"))["识别数"] == 2


def test_快照内容被改动后拒绝识别(tmp_path):
    来源 = tmp_path / "来源"
    来源.mkdir()
    _写图(来源 / "画面.png", np.full((600, 800, 3), 80, np.uint8))
    快照 = 快照图片([来源], tmp_path / "快照")
    项 = json.loads(快照["清单"].read_text(encoding="utf-8"))
    (快照["清单"].parent / 项["副本"]).write_bytes(b"changed")
    with pytest.raises(ValueError, match="内容发生变化"):
        运行识别(快照["清单"], tmp_path / "结果.jsonl")


def test_比较页面依据缺失以及可信度边界():
    原 = [{"路径ID": "a", "战斗中": False, "页面": "主页", "世界": "主世界", "可信度": 0.9, "依据": ["资源"]}]
    接近 = [{**原[0], "可信度": 0.9009}]
    assert not 比较记录(原, 接近)["差异"]
    assert 比较记录(原, [{**原[0], "可信度": 0.902}])["差异"]
    assert 比较记录(原, [{**原[0], "依据": ["其他"]}])["差异"]
    assert 比较记录(原, [{**原[0], "可信度": float("nan")}])["差异"]
    assert 比较记录(原, [])["差异"]


def test_重叠来源不会重复同一张图(tmp_path):
    来源 = tmp_path / "来源"
    子目录 = 来源 / "子目录"
    子目录.mkdir(parents=True)
    _写图(子目录 / "画面.png", np.full((600, 800, 3), 50, np.uint8))
    结果 = 快照图片([来源, 子目录], tmp_path / "快照")
    assert 结果["有效"] == 1


def test_默认来源包含用户数据根目录而非仅数据集():
    from scripts.识别基准 import 默认来源

    assert Path.home() / "Library/Application Support/COCauto" in 默认来源()
