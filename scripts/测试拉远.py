"""供离线停机后的人工实机复核使用；绝不作为自动化任务运行。"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime
import json
from pathlib import Path
import re
import subprocess
import sys

根目录 = Path(__file__).resolve().parents[1]
if str(根目录) not in sys.path:
    sys.path.insert(0, str(根目录))

import 任务流程  # noqa: E402,F401  # 登记任务端口，比较手势要用
from 模块.连续捏合 import 捏合参数, 比较手势


@contextmanager
def 取得独占锁(锁文件):
    """只读打开既有锁并持有独占锁；无法确认就拒绝，绝不创建用户文件。"""
    import fcntl

    try:
        句柄 = Path(锁文件).open("rb")
        fcntl.flock(句柄.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as 异常:
        if "句柄" in locals():
            句柄.close()
        raise RuntimeError("无法确认 COCauto 已退出或其单实例锁正在使用，拒绝测试") from 异常
    try:
        yield
    finally:
        fcntl.flock(句柄.fileno(), fcntl.LOCK_UN)
        句柄.close()


def COCauto正在运行():
    """检查常见源码和打包入口；进程枚举失败也按正在运行处理。"""
    try:
        结果 = subprocess.run(["ps", "-axo", "command"], capture_output=True,
                            text=True, check=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return True
    return any(re.search(r"(?:^|[/\\\s])(?:UI入口|主入口)\.py(?:\s|$)|COCauto\.app/Contents/MacOS/COCauto(?:\s|$)", 行)
               for 行 in 结果.stdout.splitlines())


def 运行参数组合(设备, 确认主页, 正在运行, 目录, 参数们, *, 输入=input, 等待=None):
    """可注入假设备；每次由操作员把镜头还原到同一起点。"""
    目录 = Path(目录)
    目录.mkdir(parents=True, exist_ok=True)

    def 准备(编号, 次):
        if 输入(f"第 {编号} 组第 {次} 次：请手动恢复到相同缩放起点，按回车继续；输入任意文字中止：").strip():
            raise RuntimeError("操作员中止测试")

    kwargs = {"准备": 准备}
    if 等待 is not None:
        kwargs["等待"] = 等待
    结果 = 比较手势(设备, lambda: 设备.获取屏幕图像cv(0, 0, 800, 600),
                确认主页, 正在运行, 目录, 参数们, **kwargs)
    (目录 / "结果.json").write_text(json.dumps(结果, ensure_ascii=False, indent=2), encoding="utf-8")
    print("组  次  缩放比  用时(秒)  视觉确认")
    for 项 in 结果:
        print(f"{项['组']:2}  {项['次']:2}  {str(项['缩放比']):>6}  {项['秒']:8.3f}  {项['确认缩小']}")
    print(f"截图及数据保存在 {目录}；截图遮盖了左上角，请勿直接上传。")
    return 结果


def main(argv=None):
    解析 = argparse.ArgumentParser(description=__doc__)
    解析.add_argument("--adb", required=True, help="BlueStacks Air 的 hd-adb 路径")
    解析.add_argument("--serial", required=True, help="已经确认的目标设备序列号")
    解析.add_argument("--位数", required=True, choices=(32, 64), type=int,
                    help="设备 input_event 的 ABI 位数，必须事先核实")
    参数 = 解析.parse_args(argv)
    if sys.platform != "darwin":
        raise RuntimeError("此测试目前只支持 macOS 上的 BlueStacks Air")
    锁路径 = Path.home() / "Library/Application Support/COCauto/cocauto.lock"
    with 取得独占锁(锁路径):
        if COCauto正在运行():
            raise RuntimeError("COCauto 正在运行，拒绝测试")
        from 模块.ADB设备操作类 import ADB设备操作类
        from 模块.检测.模板匹配器 import 模板匹配引擎
        from 模块.检测.页面识别器 import 页面识别器, 主页HUD被遮罩变暗

        设备 = ADB设备操作类(参数.adb, 参数.serial, 自动检测路径=False)
        设备.设置目标包名("com.supercell.clashofclans")
        识别器 = 页面识别器(模板匹配引擎())

        def 确认主页(图):
            结果 = 识别器.识别(图)
            return (结果.页面 == "主世界主页" and 结果.世界 == "主世界"
                    and 结果.可信度 >= 0.70 and not 主页HUD被遮罩变暗(图)
                    and not any("遮罩" in str(项) for 项 in 结果.依据))

        保存 = 根目录 / ".tmp" / "拉远测试" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        参数们 = [捏合参数(0.22, 0.06, 12, 20, 参数.位数),
               捏合参数(0.20, 0.07, 8, 30, 参数.位数),
               捏合参数(0.18, 0.05, 16, 15, 参数.位数)]
        运行参数组合(设备, 确认主页, COCauto正在运行, 保存, 参数们)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError) as 异常:
        print(f"测试未完成：{异常}", file=sys.stderr)
        raise SystemExit(1)
