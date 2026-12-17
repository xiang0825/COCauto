"""在临时数据目录验收本机打包产物，输出不含本机目录、设备信息和凭据的 JSON。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import tempfile

必需项 = ("版本号", "数据库", "OpenCV/Numpy", "OCR 模型", "YOLO 模型", "模板/页面识别",
        "任务模块导入", "界面", "临时库升级", "主窗启停", "随包资源")


def 检查报告(文本, 版本):
    行 = 文本.splitlines()
    if not any(x.startswith("frozen=True ") for x in 行):
        raise ValueError("未运行打包程序")
    if not 行 or 行[-1] != "自检结束：全部通过" or "[失败]" in 文本:
        raise ValueError("自检失败或报告不完整")
    for 项 in 必需项:
        匹配 = [x for x in 行 if x.startswith(f"[通过] {项}（")]
        if len(匹配) != 1:
            raise ValueError(f"自检缺失或重复项目：{项}")
        if 项 == "版本号" and 匹配[0].split("：", 1)[-1] != 版本:
            raise ValueError("程序版本与当前源码不一致")


def 验收(程序: Path):
    from PyInstaller.archive.readers import pkg_archive_contents

    程序 = 程序.resolve(strict=True)
    版本 = (Path(__file__).resolve().parents[1] / "版本号.txt").read_text(encoding="utf-8").strip()
    if any("远程上报" in 文件名 for 文件名 in pkg_archive_contents(str(程序))):
        raise ValueError("归档中残留回传模块")
    with 程序.open("rb") as f:
        摘要 = hashlib.file_digest(f, "sha256").hexdigest()
    with tempfile.TemporaryDirectory(prefix="COCauto 验收 ") as 工作区:
        根 = Path(工作区)
        环境 = dict(os.environ, COC_SELFTEST_NO_DEVICE="1", QT_QPA_PLATFORM="offscreen",
                  COCAUTO_DATA_ROOT=工作区, COCAUTO_DB_PATH=str(根 / "test.db"), COCAUTO_ACCOUNT_ID="")
        报告 = 根 / "selftest.txt"
        进程 = subprocess.run([str(程序), "--自检", str(报告)], env=环境, cwd=根,
                            capture_output=True, timeout=180)
        if 进程.returncode or not 报告.is_file():
            raise RuntimeError(f"自检进程失败或缺失报告，退出码 {进程.returncode}")
        检查报告(报告.read_text(encoding="utf-8"), f"{版本} · {摘要[:8]}")
        if not (根 / "test.db").is_file():
            raise ValueError("未使用隔离数据库")
    return {"版本": 版本, "平台": platform.system(), "架构": platform.machine(),
            "程序SHA256": 摘要, "通过": list(必需项), "含回传模块": False}


if __name__ == "__main__":
    参数 = argparse.ArgumentParser(description=__doc__)
    参数.add_argument("程序", type=Path)
    参数.add_argument("--report", type=Path)
    选项 = 参数.parse_args()
    结果 = json.dumps(验收(选项.程序), ensure_ascii=False, indent=2)
    if 选项.report:
        选项.report.write_text(结果 + "\n", encoding="utf-8")
    print(结果)
