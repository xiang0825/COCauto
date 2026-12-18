"""发布前检查：准备提交的游戏截图里，放名字的位置还读得出字就拦下（用户 2026-12-18：公开仓库不得有玩家名、部落名）。

    python scripts/检查截图隐私.py          # 只查还没提交的图（新增、改过）
    python scripts/检查截图隐私.py --全部   # 查仓库里所有图

只看固定放名字的几块；查不到的地方（部落页、聊天、圣水车名单）仍要自己先打码。只报文件和位置，不把名字打出来。
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

根 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(根))

# 800×600 坐标：主页名字和部落名、敌方名字和部落名、夜世界双方、部落竞赛底栏
名字位置 = {
    "主页左上": (68, 46, 175, 92), "敌方左上": (36, 8, 190, 52), "夜世界左上": (8, 26, 175, 66),
    "夜世界右上": (650, 26, 775, 66), "部落竞赛底栏": (265, 490, 420, 512),
}
界面用语 = re.compile(
    "利品|获得|掠|倒计时|防[守宇]|进攻|進攻|多人|装备|分件|元号|模式|軍隊|军队|军隧|軍隧|我的|令牌|令牌|购买|简介|部落|战宠|升[至级]|"
    "魔法|物品|离战斗|小[时時]|分[钟鐘]|天|秒|强化|收集|请求|铸造|已满|免费|资源|宝库|商店|活动|奖励|设置|战斗|联赛|冠军|大本营|训练|排位|精选|圣水|聖水"
)


def 要查的图(全部: bool) -> list[Path]:
    命令们 = [["git", "ls-files", "-z"]] if 全部 else [
        ["git", "diff", "--name-only", "-z", "--diff-filter=AM", "HEAD"], ["git", "ls-files", "-z", "-o", "--exclude-standard"]]
    名们: set[str] = set()
    for 命令 in 命令们:
        名们.update(subprocess.run(命令, cwd=根, capture_output=True, text=True, check=True).stdout.split("\0"))
    return [根 / 名 for 名 in sorted(名们) if 名.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
            and not 名.startswith(("img/", "docs/界面设计方案/", "docs/图片/", "docs/用户指南/"))]


def 可疑位置(图像, 引擎) -> list[str]:
    if 图像 is None or 图像.shape[0] < 400 or 图像.shape[1] < 600:
        return []
    图像 = cv2.resize(图像, (800, 600), interpolation=cv2.INTER_AREA)
    结果 = []
    返回 = 引擎(图像[20:120, 50:260])
    有竞赛旗 = "部落" in "".join(str(项[1]) for 项 in (返回[0] if isinstance(返回, tuple) else 返回) or [])
    for 名, (左, 上, 右, 下) in 名字位置.items():
        if 名 == "部落竞赛底栏" and not 有竞赛旗:
            continue
        返回 = 引擎(cv2.resize(图像[上:下, 左:右], None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC))
        for 项 in (返回[0] if isinstance(返回, tuple) else 返回) or []:
            文 = re.sub(r"[\W\d_]+", "", str(项[1]))
            if len(文) >= 2 and float(项[2]) >= 0.75 and not 界面用语.search(文):
                结果.append(名)
                break
    return 结果


def main() -> int:
    from 模块.检测.OCR识别器 import 安全OCR引擎

    图们 = 要查的图("--全部" in sys.argv)
    if not 图们:
        print("截图隐私检查：没有新图")
        return 0
    引擎, 坏 = 安全OCR引擎(), 0
    for 文件 in 图们:
        if not 文件.exists():
            continue
        位置 = 可疑位置(cv2.imdecode(np.fromfile(str(文件), np.uint8), cv2.IMREAD_COLOR), 引擎)
        if 位置:
            坏 += 1
            print(f"✘ {文件.relative_to(根)}：{'、'.join(位置)} 还读得出名字，先打码")
    print(f"截图隐私检查：看了 {len(图们)} 张，{坏} 张有问题")
    return 1 if 坏 else 0


if __name__ == "__main__":
    raise SystemExit(main())
