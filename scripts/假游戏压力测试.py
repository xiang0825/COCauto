"""仅用仓库截图与合成战场运行连续普通战斗，不连接设备。"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

根目录 = Path(__file__).resolve().parents[1]
临时根 = 根目录 / ".tmp"
临时根.mkdir(exist_ok=True)
os.environ.update({"TMPDIR": str(临时根), "XDG_CACHE_HOME": str(临时根 / "cache"),
                   "COCAUTO_YOLO_EP": "cpu", "COCAUTO_ADB_SOCKET": "0",
                   "PYTHONDONTWRITEBYTECODE": "1"})
sys.dont_write_bytecode = True
sys.path[:0] = [str(根目录), str(根目录 / "tests")]
from 假游戏.连续运行 import 连续回放


def main():
    解析 = argparse.ArgumentParser(description=__doc__)
    解析.add_argument("--场数", type=int, default=20)
    解析.add_argument("--起始场次", type=int, default=1, help="分段继续时从该全局场次开始")
    解析.add_argument("--种子", type=int, default=20261213)
    扰动 = 解析.add_mutually_exclusive_group()
    扰动.add_argument("--扰动截图", action="store_true", help="按种子插入截图失败、黑屏或 2 秒延迟")
    扰动.add_argument("--混合扰动", action="store_true", help="截图故障及主页断线、登录领奖、欢迎回来；不含战斗中弹窗")
    解析.add_argument("--多种战果", action="store_true", help="按种子轮换三张已标注的结算画面")
    解析.add_argument("--缓存相同画面", action="store_true", help="复用完全相同像素的真实单帧识别及目标检测")
    参数 = 解析.parse_args()
    if not 1 <= 参数.场数 <= 100000 or not 1 <= 参数.起始场次 <= 100000:
        解析.error("场数和起始场次须在 1～100000 之间")
    目录 = Path(tempfile.mkdtemp(prefix="假游戏压力-", dir=临时根))
    print(f"种子={参数.种子}，起始场次={参数.起始场次}，场数={参数.场数}，输出={目录}", flush=True)

    def 报告(项):
        with (目录 / "进度.jsonl").open("a", encoding="utf-8") as 文件:
            文件.write(json.dumps(项, ensure_ascii=False) + "\n")
        print(f"第{项['场次']}场：{项['扰动']}，部署{项['部署']}，输入{项['操作']}，"
              f"{项['星数']}星{项['摧毁率']}%，{项['秒']}秒", flush=True)

    try:
        结果 = 连续回放(目录, 参数.场数, 参数.种子, 进度=报告,
                    截图扰动=参数.扰动截图, 混合扰动=参数.混合扰动,
                    多种战果=参数.多种战果, 起始场次=参数.起始场次, 缓存相同画面=参数.缓存相同画面)
    except Exception as 异常:
        (目录 / "失败.json").write_text(json.dumps({"种子": 参数.种子, "错误": str(异常)},
                                             ensure_ascii=False, indent=2), encoding="utf-8")
        raise
    (目录 / "结果.json").write_text(json.dumps(结果, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"完成 {结果['场数']} 场，用时 {结果['真实秒']} 秒。", flush=True)


if __name__ == "__main__":
    main()
