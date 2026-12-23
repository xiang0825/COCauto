"""部落战自动进攻（W3）第一次上场前，由人盯着跑。先停掉挂机，手机停在主世界主页。

    python scripts/部落战第一场.py                  # 试走：换军队、找基地、开小窗，看见「进攻」就停，不点它
    python scripts/部落战第一场.py --真打 用户已点头   # 真的打一场，会用掉一次进攻机会；要用户说过可以

数据库和战斗档案用副本，不影响挂机的记录。每一步的画面留在「现场」目录（有玩家名，别外传）。
"""
import os
import shutil
import sys
import time
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def 主():
    参 = sys.argv[1:]
    if 参 not in ([], ["--真打", "用户已点头"]):
        sys.exit(__doc__)
    真打 = bool(参)
    from 实机冒烟 import 准备, 真

    根, ctx = 准备()
    档案 = 根 / "数据集/战斗档案"
    档案.mkdir(parents=True, exist_ok=True)
    if (真 / "数据集/战斗档案/战斗档案.jsonl").exists():
        shutil.copy2(真 / "数据集/战斗档案/战斗档案.jsonl", 档案)      # 选军队、选打法要看以前的战绩
    from 任务流程.世界跳转.到主世界任务 import 到主世界任务
    from 任务流程.日常 import 日常公共, 部落战, 部落战进攻

    if 缺 := 部落战进攻.还缺什么(试走=not 真打):
        sys.exit("画面还没校准，差：" + "、".join(缺))
    库 = ctx.数据库
    库.保存设置(replace(库.获取设置(), 是否每天读活动列表=True, 是否自动打部落战=真打))      # 只改副本
    日常公共.写入任务记录(库, 部落战.记录键, {**(日常公共.读取任务记录(库, 部落战.记录键) or {}), "下次检查时间": 0})
    日常公共.写入任务记录(库, 部落战.状态键, {"状态": "战斗日", "截止": time.time() + 86400, "时间": time.time(), "来源": 部落战.来源名})
    ctx._部落战试走 = not 真打
    if not 到主世界任务(ctx).执行():
        sys.exit("回不到主世界")
    读到 = 部落战.看地图(ctx)
    打过 = (日常公共.读取任务记录(库, 部落战进攻.记录键) or {}).get("打过") or []
    print(f"=== 地图：{读到}")
    print(f"=== 程序打过的：{打过}")
    print(f"=== 现场图：{档案 / '部落战现场'}")
    if 真打:
        print("=== 这场只记在上面的副本里；要算进战绩，把副本战斗档案.jsonl 最后一行补到真的那份")
    sys.stdout.flush()
    os._exit(0 if 读到 else 1)


if __name__ == "__main__":
    主()
