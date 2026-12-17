import json

import cv2
import numpy as np

from 任务流程.日常 import 日常公共, 都城捐金币, 都城突袭
from 应用.任务计划 import 任务不可用原因


def test_外部校准资源变更即时生效(tmp_path, monkeypatch):
    monkeypatch.setattr(日常公共, "资源候选目录", lambda: [tmp_path])
    monkeypatch.setattr(日常公共, "_图片缓存", {})
    目录 = tmp_path / "资源" / "日常"
    目录.mkdir(parents=True)
    配置 = dict(
        calibrated=True,
        都城入口=[25, 260],
        捐献目标点=[380, 240],
        关闭捐献弹窗点=[125, 300],
        都城金币图标模板="日常/k9.png",
        兵种栏格子=[[123, 560]],
        下兵点=[[40, 300]],
        退出突袭页点=[750, 36],
    )
    for 名 in ("都城", "都城突袭"):
        (目录 / f"{名}.json").write_text(json.dumps(配置), encoding="utf8")
    assert not 任务不可用原因("capital_raid")
    assert not 都城突袭.资源缺项(都城突袭.读取参数())
    assert "模板" in 任务不可用原因("capital_donate")
    图 = 目录 / "k9.png"
    图.write_bytes(b"")
    assert "模板" in 任务不可用原因("capital_donate")
    assert cv2.imwrite(str(图), np.eye(16, dtype=np.uint8))
    assert not 任务不可用原因("capital_donate")
    assert not 都城捐金币.资源缺项(都城捐金币.读取参数())
    图.write_bytes(b"not a png")
    assert "模板" in 任务不可用原因("capital_donate")
    assert cv2.imwrite(str(图), np.eye(24, dtype=np.uint8))
    assert 日常公共.读取图片("日常/k9.png").shape == (24, 24, 3)
    图.unlink()
    assert "模板" in 任务不可用原因("capital_donate")
