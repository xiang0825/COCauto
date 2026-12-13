"""在工作区临时目录对比 rc206 和 rc207 的两种已知停机场景。"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

根目录 = Path(__file__).resolve().parents[1]
探针 = 根目录 / "tests/假游戏/版本探针.py"


def 对照():
    临时根 = 根目录 / ".tmp"
    临时根.mkdir(exist_ok=True)
    环境 = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "COCAUTO_ADB_SOCKET": "0"}
    结果 = {}
    with tempfile.TemporaryDirectory(prefix="假游戏版本对照-", dir=临时根) as 临时名:
        临时 = Path(临时名)
        for 名称, 提交 in (("rc206", "4791ba3"), ("rc207", "260e1a7")):
            压缩包 = 临时 / f"{名称}.tar"
            目录 = 临时 / 名称
            目录.mkdir()
            subprocess.run(["git", "archive", "--format=tar", "--output", str(压缩包), 提交],
                           cwd=根目录, env=环境, check=True)
            with tarfile.open(压缩包) as 包:
                包.extractall(目录, filter="data")
            压缩包.unlink()
            进程 = subprocess.run([sys.executable, str(探针), str(目录)], cwd=根目录, env=环境,
                               text=True, capture_output=True, check=True)
            结果[名称] = json.loads(进程.stdout)
    旧, 新 = 结果["rc206"], 结果["rc207"]
    if not (旧["奖励"]["停止"] and 旧["登录"]["停止"]
            and not 新["奖励"]["停止"] and not 新["登录"]["停止"]
            and 新["奖励"]["第二页"] == "战斗奖励选择"
            and 新["登录"]["回到登录检查"]):
        raise RuntimeError(f"版本对照结果不符合预期：{结果}")
    return 结果


if __name__ == "__main__":
    print(json.dumps(对照(), ensure_ascii=False, indent=2))
