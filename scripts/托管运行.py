"""24 小时无人值守账号托管启动器与离线自检（隔离数据目录，绝不触碰大号）。

用法示例：
  1) 用已导出的账号档案初始化隔离托管环境 + 离线自检（不碰模拟器）：
     python scripts/托管运行.py --账号 alt16 --初始化 --档案 /path/to/最新.json --adb端口 5037 --设备 emulator-5554 --自检

  2) 查看过去 24 小时托管日报（G1）：
     python scripts/托管运行.py --账号 alt16 --日报

  3) 启动 24 小时无人值守运行（含自动重启等待与安全信号退出）：
     python scripts/托管运行.py --账号 alt16 --adb端口 5037 --运行
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import time
from pathlib import Path

项目根 = Path(__file__).resolve().parent.parent
if str(项目根) not in sys.path:
    sys.path.insert(0, str(项目根))

from 工具包 import 运行路径
from 任务流程.日常 import 日常公共
from 任务流程.日常.保持不闲 import 任务键 as 不闲任务键
from 数据库.任务数据库 import 任务数据库
from 模块 import 托管守护, 账号接管, 账号档案, 账号模式


def 默认数据基准目录() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / 运行路径.MACOS_应用目录名
    return 项目根 / "托管数据"


def 构建隔离路径(账号标识: str, 基准目录: str | Path | None = None) -> dict[str, Path]:
    """解析并校验隔离账号目录；拒绝大号/默认/非法标识，确保绝不触碰大号数据库。"""
    规范标识 = 运行路径.规范账号标识(账号标识)
    if not 规范标识:
        raise ValueError("托管脚本禁止使用大号或默认标识，请显式传入独立账号标识（如 alt16）")
    基准 = Path(基准目录).expanduser().resolve() if 基准目录 is not None else 默认数据基准目录().resolve()
    账号目录 = 运行路径.解析账号数据目录(基准, 规范标识, 创建=False).resolve()
    大号默认库 = (Path.home() / "Library" / "Application Support" / 运行路径.MACOS_应用目录名 / "数据库" / "任务系统.db").resolve()
    数据库路径 = (账号目录 / "数据库" / "任务系统.db").resolve()
    if 数据库路径 == 大号默认库:
        raise ValueError(f"隔离校验失败：目标数据库路径与大号相同（{数据库路径}）")
    return {
        "账号标识": Path(规范标识),
        "基准目录": 基准,
        "账号目录": 账号目录,
        "数据库路径": 数据库路径,
        "战斗档案目录": (账号目录 / "数据集" / "战斗档案").resolve(),
        "账号档案目录": (账号目录 / "数据集" / "账号档案").resolve(),
    }


def 应用隔离环境(路径表: dict[str, Path], *, adb端口: int | None = None) -> dict[str, str]:
    """将当前进程环境变量切换到目标账号的隔离目录。"""
    变更 = {
        运行路径.账号标识环境变量: str(路径表["账号标识"]),
        运行路径.数据根目录环境变量: str(路径表["基准目录"]),
        "COCAUTO_DB_PATH": str(路径表["数据库路径"]),
        "COC_BATTLE_ARCHIVE_DIR": str(路径表["战斗档案目录"]),
    }
    if adb端口 is not None:
        变更["ANDROID_ADB_SERVER_PORT"] = str(int(adb端口))
    for 键, 值 in 变更.items():
        os.environ[键] = 值
    return 变更


def _解析资源参数(文本: str | None) -> dict[str, int] | None:
    if not 文本:
        return None
    段们 = [项.strip() for 项 in str(文本).split(",") if 项.strip()]
    if not 段们:
        return None
    键序 = ("金币", "圣水", "暗黑重油")
    结果: dict[str, int] = {}
    for 键, 段 in zip(键序, 段们):
        结果[键] = int(float(段))
    return 结果


def 初始化托管账号(
    路径表: dict[str, Path],
    *,
    档案路径: str | Path | None = None,
    adb路径: str | None = None,
    设备序列号: str | None = None,
    宝石数: int | None = None,
) -> dict:
    """创建隔离数据库、写入新手号/托管模式与方案队列，绝不触碰大号。"""
    路径表["数据库路径"].parent.mkdir(parents=True, exist_ok=True)
    路径表["账号档案目录"].mkdir(parents=True, exist_ok=True)
    路径表["战斗档案目录"].mkdir(parents=True, exist_ok=True)

    数据库 = 任务数据库(文件路径=str(路径表["数据库路径"]))
    设置 = 数据库.获取设置()
    设置.账号模式 = 账号模式.新手号
    设置.是否保持实验室工人不闲 = True
    设置.夜世界满仓防空跑 = True
    设置.启用自动休息 = True
    设置.非人工停止后自动重启 = True
    设置.资源打满后动作 = "继续下一项"
    if adb路径:
        设置.ADB路径 = str(adb路径)
        设置.ADB自动检测路径 = False
    if 设备序列号:
        设置.ADB设备序列号 = str(设备序列号)
        设置.ADB已确认模拟器 = True

    档 = None
    计划 = None
    已应用: dict = {}
    if 档案路径 is not None:
        原始文本 = Path(档案路径).read_text(encoding="utf-8")
        档 = 账号档案.保存(原始文本, 目录=路径表["账号档案目录"])
    else:
        档 = 账号档案.读取最新(目录=路径表["账号档案目录"])

    if 档 is not None:
        计划 = 账号接管.生成接管计划(档, 模式=账号模式.新手号, 当前宝石=宝石数)
        已应用 = 账号接管.应用方案到设置(设置, 计划)

    数据库.保存设置(设置)
    # 重新读取校验落盘
    复读设置 = 数据库.获取设置()
    return {
        "数据库路径": str(路径表["数据库路径"]),
        "账号模式": 复读设置.账号模式,
        "设备序列号": 复读设置.ADB设备序列号,
        "档案大本营": 档.大本营 if 档 is not None else None,
        "已应用键数": len(已应用),
        "计划": 计划,
        "设置": 复读设置,
    }


def 执行离线自检(
    路径表: dict[str, Path],
    *,
    档案路径: str | Path | None = None,
    当前资源: dict[str, int] | None = None,
    宝石数: int | None = None,
) -> dict:
    """离线校验 24 小时无人值守托管的全部安全与守护条件（零模拟器点击）。"""
    检查项: list[dict] = []

    def _记(名称: str, 通过: bool, 说明: str) -> None:
        检查项.append({"名称": 名称, "通过": bool(通过), "说明": 说明})

    # 1. 数据目录与大号严格隔离
    大号默认库 = (Path.home() / "Library" / "Application Support" / 运行路径.MACOS_应用目录名 / "数据库" / "任务系统.db").resolve()
    隔离通过 = 路径表["数据库路径"].resolve() != 大号默认库 and str(路径表["账号标识"]) in str(路径表["账号目录"])
    _记("账号数据隔离", 隔离通过, f"隔离库={路径表['数据库路径']}")

    # 2. 隔离库账号模式与 24h 关键开关
    if 路径表["数据库路径"].is_file():
        数据库 = 任务数据库(文件路径=str(路径表["数据库路径"]))
        设置 = 数据库.获取设置()
        模式通过 = 设置.账号模式 == 账号模式.新手号
        开关通过 = bool(
            getattr(设置, "是否保持实验室工人不闲", False)
            and getattr(设置, "夜世界满仓防空跑", False)
            and getattr(设置, "启用自动休息", False)
            and getattr(设置, "非人工停止后自动重启", False)
            and getattr(设置, "资源打满后动作", "退出") == "继续下一项"
        )
        _记("账号模式持久化", 模式通过, f"账号模式={设置.账号模式}")
        _记("24h 关键开关", 开关通过, (
            f"不闲={设置.是否保持实验室工人不闲}, 满仓防空跑={设置.夜世界满仓防空跑}, "
            f"自动休息={设置.启用自动休息}, 自动重启={设置.非人工停止后自动重启}, "
            f"满仓动作={设置.资源打满后动作}"
        ))
    else:
        _记("账号模式持久化", False, "隔离数据库尚未初始化（请先传 --初始化）")
        _记("24h 关键开关", False, "隔离数据库尚未初始化")

    # 3. 宝石 / 氪金护栏检查
    护栏通过 = (
        账号模式.可以派工人(账号模式.新手号)
        and 账号模式.可以花宝石(账号模式.新手号, "买工人小屋")
        and not 账号模式.可以花宝石(账号模式.新手号, "秒建筑")
        and not 账号模式.可以派工人(账号模式.大号)
        and not 账号模式.可以花宝石(账号模式.大号, "买工人小屋")
    )
    _记("宝石与模式护栏", 护栏通过, "大号永不派工/花宝石；托管模式仅白名单允许买工人小屋")

    # 4. G2 卡住自救状态机演练
    演练状态: dict = {}
    托管守护.记录目标失败(演练状态, "测试兵种", 原因="未找到", 现在=1000.0)
    次2 = 托管守护.记录目标失败(演练状态, "测试兵种", 原因="未找到", 现在=1010.0)
    可试, 跳过 = 托管守护.过滤冷却目标(["测试兵种", "备选兵种"], 演练状态, 现在=1020.0)
    恢复可试, _ = 托管守护.过滤冷却目标(["测试兵种", "备选兵种"], 演练状态, 现在=1020.0 + 托管守护.默认目标冷却秒 + 1)
    for 步 in range(3):
        托管守护.记录任务失败(演练状态, "keep_busy", 原因="演练", 现在=2000.0 + 步)
    退避秒 = 托管守护.任务冷却剩余秒(演练状态, "keep_busy", 现在=2010.0)
    自救通过 = bool(次2["已冷却"] and 可试 == ["备选兵种"] and 跳过 == ["测试兵种"] and "测试兵种" in 恢复可试 and 退避秒 > 0)
    _记("G2 卡住自救演练", 自救通过, f"连续失败跳过→2h后自动恢复；任务连续异常退避 {int(退避秒 // 60)} 分钟")

    # 5. G3 节律与账号方案演练
    档 = None
    if 档案路径 is not None:
        档 = 账号档案.解析(Path(档案路径).read_text(encoding="utf-8"))
    else:
        档 = 账号档案.读取最新(目录=路径表["账号档案目录"])

    计划 = None
    节律 = None
    报告文本 = ""
    if 档 is not None:
        容量 = 账号接管.估算仓库容量(档)
        计划 = 账号接管.生成接管计划(
            档,
            模式=账号模式.新手号,
            当前宝石=宝石数,
            当前资源=当前资源,
            仓库容量=容量,
        )
        节律 = 托管守护.下次托管节律(
            计划=计划,
            档=档,
            当前资源=当前资源,
            仓库容量=容量,
            上次识别时间=档.时间,
        )
        报告文本 = 账号接管.格式化接管报告(计划)
        _记(
            "G3 账号方案与节律",
            bool(计划["玩法方案"]["工人综合队列"] or 计划["玩法方案"]["研究优先队列"]),
            f"{档.大本营}本（{计划['诊断']['号型']}），当前节律={节律['动作']}（{节律['原因']}）",
        )
    else:
        _记("G3 账号方案与节律", False, "未找到账号档案（可用 --档案 <json> 指定，或先识别账号）")

    全部通过 = all(项["通过"] for 项 in 检查项)
    return {
        "全部通过": 全部通过,
        "检查项": 检查项,
        "计划": 计划,
        "节律": 节律,
        "方案报告": 报告文本,
    }


def _读取近期战斗档案(战斗档案目录: Path, *, 回溯小时: float = 24.0, 现在: float | None = None) -> list[dict]:
    现在 = time.time() if 现在 is None else float(现在)
    截止 = 现在 - max(1.0, float(回溯小时)) * 3600.0
    文件 = 战斗档案目录 / "战斗档案.jsonl"
    if not 文件.is_file():
        return []
    记录们: list[dict] = []
    for 行 in 文件.read_text(encoding="utf-8", errors="ignore").splitlines():
        行 = 行.strip()
        if not 行:
            continue
        try:
            项 = json.loads(行)
        except ValueError:
            continue
        if isinstance(项, dict) and float(项.get("时间") or 项.get("timestamp") or 0) >= 截止:
            记录们.append(项)
    return 记录们


def 生成账号日报(
    路径表: dict[str, Path],
    *,
    回溯小时: float = 24.0,
    当前宝石: int | None = None,
    现在: float | None = None,
) -> tuple[dict, str]:
    """汇总目标隔离账号过去 24h 的升级进展、打鱼战绩与自救跳过（G1）。"""
    现在 = time.time() if 现在 is None else float(现在)
    新档案 = 账号档案.读取最新(目录=路径表["账号档案目录"])
    旧档案 = 账号档案.读取上一天(新档案, 目录=路径表["账号档案目录"]) if 新档案 is not None else None
    战斗记录们 = _读取近期战斗档案(路径表["战斗档案目录"], 回溯小时=回溯小时, 现在=现在)

    卡住跳过: list[str] = []
    if 路径表["数据库路径"].is_file():
        数据库 = 任务数据库(文件路径=str(路径表["数据库路径"]))
        记录 = 日常公共.读取任务记录(数据库, 不闲任务键)
        自救 = 记录.get("托管自救") if isinstance(记录.get("托管自救"), dict) else {}
        目标表 = 自救.get("目标失败") if isinstance(自救.get("目标失败"), dict) else {}
        for 名, 项 in 目标表.items():
            if isinstance(项, dict) and float(项.get("冷却至", 0.0) or 0.0) > 现在:
                卡住跳过.append(str(名))

    日报 = 托管守护.生成托管日报(
        旧档案,
        新档案,
        战斗记录们,
        卡住跳过=卡住跳过,
        当前宝石=当前宝石,
        现在=现在,
    )
    return 日报, 托管守护.格式化托管日报(日报)


def 监控中心应继续等待(监控系统) -> bool:
    """无界面 24h 托管循环判活：主线程活着，或监控中心正在冷却/复核准备自动重启。"""
    if not getattr(监控系统, "运行标志", False):
        return False
    机器人 = getattr(监控系统, "机器人", None)
    主线程 = getattr(机器人, "主线程", None)
    if 主线程 is not None and 主线程.is_alive():
        return True
    try:
        允许重启 = bool(getattr(监控系统.数据库.获取设置(), "非人工停止后自动重启", True))
    except Exception:
        允许重启 = False
    if not 允许重启:
        return False
    原因 = str(getattr(机器人, "停止原因", "") or "")
    自动重启 = getattr(监控系统, "自动重启", None)
    if 自动重启 is None or not 自动重启.原因可自动重启(原因):
        return False
    状态 = getattr(自动重启, "_状态", None) or {}
    return not bool(状态.get("已放弃", False))


def 启动无人值守运行(路径表: dict[str, Path], *, adb端口: int | None = None) -> int:
    """在隔离环境下启动 24 小时无人值守托管，支持自动重启与安全信号退出。"""
    应用隔离环境(路径表, adb端口=adb端口)
    from 主入口 import 机器人监控中心, 停止机器人

    监控系统 = 机器人监控中心()
    设置 = 监控系统.数据库.获取设置()
    if 设置.账号模式 != 账号模式.新手号:
        raise RuntimeError(f"隔离库账号模式不是托管模式（当前={设置.账号模式!r}），请先运行 --初始化")

    退出信号 = {"收到": False}

    def _收信号(_signum, _frame):
        退出信号["收到"] = True

    signal.signal(signal.SIGINT, _收信号)
    signal.signal(signal.SIGTERM, _收信号)

    监控系统.创建并启动机器人(设置)
    print(f"[24h托管] 已启动隔离账号 {路径表['账号标识']}（库={路径表['数据库路径']}）", flush=True)
    连续不可继续 = 0
    while not 退出信号["收到"]:
        if 监控中心应继续等待(监控系统):
            连续不可继续 = 0
        else:
            连续不可继续 += 1
            if 连续不可继续 >= 10:
                print("[24h托管] 机器人已停止且不再自动重启，退出托管进程", flush=True)
                break
        time.sleep(1.0)

    if 退出信号["收到"]:
        print("[24h托管] 收到停止信号，正在安全停止机器人...", flush=True)
        停止机器人(监控系统, 超时秒=15.0)
    return 0


def main(argv: list[str] | None = None) -> int:
    解析器 = argparse.ArgumentParser(description="24 小时无人值守账号托管（隔离数据目录，不碰大号）")
    解析器.add_argument("--账号", required=True, help="独立账号标识（禁止大号/main/default），例如 alt16")
    解析器.add_argument("--数据目录", default=None, help="隔离数据根目录（默认 macOS 用户目录/托管数据）")
    解析器.add_argument("--档案", default=None, help="可选：官方导出村庄 JSON 文件路径")
    解析器.add_argument("--adb端口", type=int, default=None, help="可选：ANDROID_ADB_SERVER_PORT（如 5037）")
    解析器.add_argument("--adb路径", default=None, help="可选：模拟器自带 adb 路径")
    解析器.add_argument("--设备", default=None, help="可选：ADB 设备序列号（如 emulator-5554）")
    解析器.add_argument("--宝石", type=int, default=None, help="可选：当前宝石数（用于离线自检/日报）")
    解析器.add_argument("--资源", default=None, help="可选：离线自检当前资源 金,水,黑（如 21200000,18700000,231000）")
    解析器.add_argument("--初始化", action="store_true", help="初始化隔离数据库并写入账号识别方案")
    解析器.add_argument("--自检", action="store_true", help="执行 24h 离线自检（不触碰模拟器）")
    解析器.add_argument("--日报", action="store_true", help="输出过去 24h 托管日报（G1）")
    解析器.add_argument("--运行", action="store_true", help="启动无界面 24h 无人值守运行")
    解析器.add_argument("--界面", action="store_true", help="打开桌面程序界面并自动开始隔离托管")
    参数 = 解析器.parse_args(argv)

    路径表 = 构建隔离路径(参数.账号, 参数.数据目录)
    应用隔离环境(路径表, adb端口=参数.adb端口)

    if not any((参数.初始化, 参数.自检, 参数.日报, 参数.运行, 参数.界面)):
        参数.自检 = True

    退出码 = 0
    if 参数.初始化:
        结果 = 初始化托管账号(
            路径表,
            档案路径=参数.档案,
            adb路径=参数.adb路径,
            设备序列号=参数.设备,
            宝石数=参数.宝石,
        )
        print(
            f"[初始化完成] 账号={参数.账号} 模式={结果['账号模式']} "
            f"大本营={结果['档案大本营']} 已同步={结果['已应用键数']}项 库={结果['数据库路径']}"
        )

    if 参数.自检:
        自检结果 = 执行离线自检(
            路径表,
            档案路径=参数.档案,
            当前资源=_解析资源参数(参数.资源),
            宝石数=参数.宝石,
        )
        print("==== 24h 托管离线自检 ====")
        for 项 in 自检结果["检查项"]:
            标记 = "PASS" if 项["通过"] else "FAIL"
            print(f"[{标记}] {项['名称']}：{项['说明']}")
        if 自检结果["方案报告"]:
            print("\n" + 自检结果["方案报告"])
        if not 自检结果["全部通过"]:
            退出码 = 1

    if 参数.日报:
        _, 文本 = 生成账号日报(路径表, 当前宝石=参数.宝石)
        print("\n" + 文本)

    if 参数.界面:
        if 退出码 != 0:
            print("[24h托管] 自检未通过，拒绝启动界面", flush=True)
            return 退出码
        import UI入口

        sys.argv = [str(项目根 / "UI入口.py"), "--自动开始"]
        return UI入口.main()

    if 参数.运行:
        if 退出码 != 0:
            print("[24h托管] 自检未通过，拒绝启动运行", flush=True)
            return 退出码
        return 启动无人值守运行(路径表, adb端口=参数.adb端口)

    return 退出码


if __name__ == "__main__":
    raise SystemExit(main())
