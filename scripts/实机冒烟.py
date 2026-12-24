"""T15 升级窗冒烟检查：主、夜世界各开一遍升级、研究、战宠窗，看程序认不认得。只看不点确认。

起因：rc298 合并「升级前核对标题」后没在夜世界试过，夜世界升级和研究全被拦下，一天后才发现。
动过升级、研究、名称识别、建造菜单的代码，发布前停掉挂机跑一次：

    python scripts/实机冒烟.py            # 主世界＋夜世界
    python scripts/实机冒烟.py 主          # 只看主世界
    python scripts/实机冒烟.py 号          # 读 UID、看「切换ID」名单认不认得；只看，不换号

数据库和账本用副本，不影响挂机的记录。全部认得返回 0，有不认得的返回 1。
"""
import os
import queue
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

仓 = Path(__file__).resolve().parents[1]
真 = Path(os.path.expanduser("~/Library/Application Support/COCauto"))


def 准备():
    if subprocess.run(["pgrep", "-x", "COCauto"], capture_output=True).stdout:
        sys.exit("挂机还开着，先停掉再跑")
    根 = Path(tempfile.mkdtemp(prefix="coc_smoke_"))
    for 名 in ("数据库", "托管巡检", "账号分档"):
        if (真 / 名).exists():
            shutil.copytree(真 / 名, 根 / 名, ignore=shutil.ignore_patterns("备份", "日志归档", "*.png", "*.jpg"))
    if (真 / "数据集/账号档案").exists():
        shutil.copytree(真 / "数据集/账号档案", 根 / "数据集/账号档案")
    os.environ["COCAUTO_DATA_ROOT"] = str(根)
    os.environ["COC_BATTLE_ARCHIVE_DIR"] = str(根 / "数据集/战斗档案")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, str(仓))
    os.chdir(仓)
    from 数据库.任务数据库 import 任务数据库
    from 线程.自动化机器人 import 自动化机器人

    机 = 自动化机器人(queue.Queue(), 任务数据库(str(根 / "数据库/任务系统.db")), queue.Queue())
    机.停止事件.clear()
    机.继续事件.set()
    机.停止原因 = None
    _, ctx = 机._初始化任务上下文()
    return 根, ctx


def 看一个窗(ctx, 说明, 任务, 标签, 夜世界, 挑, 认):
    """打开标签 → 点一行 → 问识别函数认不认得 → 关掉。返回 (结果, 说明)。"""
    开, 页 = 任务._公共_打开建造菜单并切换标签(ctx, 标签, 夜世界=夜世界)
    if not 开:
        return "没打开", 标签
    try:
        命中 = 挑(页)
        if 命中 is None:
            return "没东西可看", 标签
        名, 点 = 命中
        任务._命中菜单页 = 页
        if not 任务._公共_点击建造菜单安全点(ctx, int(点[0]), int(点[1]), 延时=1300):
            return "没点开", 名
        是窗, _, 话 = 认(名)
        if not 是窗 or "不符" in 话 or "无法确认" in 话:
            return "不认得", f"{名}（{话 or '没认出确认窗'}）"
        return "认得", f"{名}（{话}）"
    finally:
        任务._收尾关闭残留面板(f"冒烟检查{说明}收尾")


def 看账号(ctx):
    """名片上的 UID 等于记着的，名单里每个号都有名字和几本，挑得出「另一个号」。不印名字和 UID。"""
    from 任务流程.日常 import 切换账号
    from 模块 import 多账号隔离

    片 = 切换账号.读名片(ctx)
    if not 片:
        return "不认得", "UID 没读出来"
    记着 = 多账号隔离.当前账号信息()
    if 记着.get("标签") and not 多账号隔离.标签相同(记着["标签"], 片["标签"]):
        return "不认得", f"读到的 UID 尾号 {片['标签'][-4:]}，和记着的不一样"
    名单 = 切换账号.看名单(ctx)
    if not 名单:
        return "不认得", "「切换ID」名单没打开或没读到号"
    挑到 = [切换账号.挑卡片(名单, {"显示名": 卡["名"], "大本营": 卡["大本营"]}) for 卡 in 名单]
    if 挑到 != 名单:
        return "不认得", "名单里有号分不出来"
    return "认得", f"UID 尾号 {片['标签'][-4:]}；名单 {len(名单)} 个号：" + "、".join(f"{卡['大本营']} 本" for 卡 in 名单)


def 主():
    要 = set(sys.argv[1:]) or {"主", "夜", "号"}
    根, ctx = 准备()
    from 任务流程.世界跳转.到主世界任务 import 到主世界任务
    from 任务流程.世界跳转.到夜世界任务 import 到夜世界任务
    from 任务流程.建筑升级.升级普通建筑 import 升级普通建筑任务
    from 任务流程.夜世界.夜世界发育 import 夜世界发育任务, 解析建造菜单优先目标
    from 任务流程.战宠升级.建造菜单战宠 import 建造菜单战宠任务, 解析战宠行
    from 模块.名称识别 import 标准名
    from 模块.本级进度 import 不用升的

    果 = []
    # 精制台这类程序本来就不升的，窗口长得不一样，不拿来考（12/25 亡灵王子去升级以后，它排到了第一行）
    首个 = lambda 页: 解析建造菜单优先目标([项 for 项 in 页 if 标准名(str(项[1])) not in 不用升的], [], 允许兜底=True)  # noqa: E731

    def 记(说明, *参):
        结果, 话 = 看一个窗(ctx, 说明, *参)
        果.append((说明, 结果, 话))
        print(f"=== {说明}：{结果}　{话}", flush=True)

    try:
        if "号" in 要:
            if not 到主世界任务(ctx).执行():
                sys.exit("回不到主世界")
            果.append(("认账号", *看账号(ctx)))
            print("=== {}：{}　{}".format(*果[-1]), flush=True)
        if "主" in 要:
            if not 到主世界任务(ctx).执行():
                sys.exit("回不到主世界")
            发育, 战宠 = 夜世界发育任务(ctx), 建造菜单战宠任务(ctx)
            记("主世界建筑", 发育, "建筑和英雄", False, 首个,
              lambda 名: 升级普通建筑任务(ctx, 名)._识别直接升级确认弹窗())
            记("主世界研究", 发育, "军队升级", False, 首个, 发育._识别直接升级确认弹窗)
            记("主世界战宠", 战宠, "英雄战宠", False,
              lambda 页: next(((行["名"], 行["点"]) for 行 in 解析战宠行(页)), None), 战宠._识别直接升级确认弹窗)
        if "夜" in 要:
            if not 到夜世界任务(ctx).执行():
                果.append(("去夜世界", "不认得", "没找到船"))
            else:
                发育 = 夜世界发育任务(ctx)
                记("夜世界建筑", 发育, "建筑和英雄", True, 首个, 发育._识别直接升级确认弹窗)
                记("夜世界研究", 发育, "军队升级", True, 首个, 发育._识别直接升级确认弹窗)
                到主世界任务(ctx).执行()
    finally:
        shutil.rmtree(根, ignore_errors=True)
    坏 = [行 for 行 in 果 if 行[1] in ("不认得", "没打开", "没点开")]
    print("=== 结果：" + ("全部认得" if not 坏 else "有问题：" + "、".join(行[0] for 行 in 坏)), flush=True)
    os._exit(1 if 坏 else 0)


if __name__ == "__main__":
    主()
