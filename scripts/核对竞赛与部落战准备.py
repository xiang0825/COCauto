"""离线核对部落竞赛、部落战及其他待校准骨架资源的准备状态（只读，不碰模拟器）。

用法：
    python scripts/核对竞赛与部落战准备.py
    python scripts/核对竞赛与部落战准备.py --strict   # 存在任何待补项时返回非 0

检查范围：
1. 资源/活动/活动日历.json 中近期活动（北京时间）与当前状态；
2. 资源/活动/部落竞赛.json 的校准状态、模板齐全度、简体变体缺口及已有样本匹配分；
3. 资源/日常/部落战.json 的校准与安全字段、部落战模板和 rc293/rc300 夹具齐全度；
4. 资源/日常/*.json 其他骨架文件的 calibrated 状态一览。
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2
import numpy as np

根 = Path(__file__).resolve().parents[1]
北京时间 = timezone(timedelta(hours=8))

# 800x600 匹配样本：(说明, 相对路径, 检查的模板名)
竞赛样本 = (
    # 繁体主页样本里活动托盘是展开的，没有折叠按钮，只核对活动按钮。
    ("繁体主页", "tests/回放样本/部落竞赛/01_home.jpg", ("活动按钮",)),
    ("简体主页(rc293)", "tests/fixtures/rc293/主页_部落战准备日.png", ("活动按钮", "活动托盘折叠按钮")),
    ("繁体活动列表", "tests/回放样本/部落竞赛/02_activity_list.jpg", ("活动列表关闭", "开启按钮")),
    ("繁体任务详情", "tests/回放样本/部落竞赛/05_black_oil_task.jpg", ("面板标题", "开始按钮", "关闭按钮")),
    ("简体竞赛面板(rc167)", "tests/fixtures/clan_games_panel_sc.png", ("面板标题", "关闭按钮")),
)
建议简体模板 = (
    ("开启按钮", "部落竞赛/开启按钮_简体.png"),
    ("开始按钮", "部落竞赛/开始按钮_简体.png"),
    ("活动列表关闭", "部落竞赛/活动列表关闭_简体.png"),
)


def _读JSON(相对路径: str) -> tuple[dict | None, str | None]:
    路径 = 根 / 相对路径
    if not 路径.is_file():
        return None, f"文件缺失：{相对路径}"
    try:
        数据 = json.loads(路径.read_text(encoding="utf-8"))
    except (OSError, ValueError) as 异常:
        return None, f"JSON 读取失败：{相对路径}（{异常}）"
    if not isinstance(数据, dict):
        return None, f"JSON 顶层不是对象：{相对路径}"
    return 数据, None


def _读图(路径: Path, 缩放到800: bool = False):
    图 = cv2.imdecode(np.fromfile(str(路径), np.uint8), cv2.IMREAD_COLOR)
    if 图 is None:
        return None
    if 缩放到800 and 图.shape[:2] != (600, 800):
        图 = cv2.resize(图, (800, 600), interpolation=cv2.INTER_AREA)
    return 图


def _转北京时间(iso文本: str | None) -> str:
    if not iso文本:
        return "未知"
    文本 = iso文本.replace("Z", "+00:00") if iso文本.endswith("Z") else iso文本
    try:
        return datetime.fromisoformat(文本).astimezone(北京时间).strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return iso文本


def 检查活动日历() -> tuple[list[str], int]:
    行 = ["== 1. 活动日历（北京时间）=="]
    数据, 错误 = _读JSON("资源/活动/活动日历.json")
    if 错误:
        return 行 + [f"  ✘ {错误}"], 1
    现在 = datetime.now(timezone.utc)
    for 项 in 数据.get("活动") or []:
        开始 = 项.get("开始")
        结束 = 项.get("结束")
        领奖截止 = 项.get("领奖截止")
        标 = "仅日期估算" if 项.get("只有日期") else "已定时间"
        try:
            始 = datetime.fromisoformat(str(开始).replace("Z", "+00:00"))
            终 = datetime.fromisoformat(str(结束).replace("Z", "+00:00"))
            状态 = "进行中" if 始 <= 现在 < 终 else ("未开始" if 现在 < 始 else "已结束")
        except ValueError:
            状态 = "时间异常"
        附 = f"；领奖截止 {_转北京时间(领奖截止)}" if 领奖截止 else ""
        行.append(f"  - [{状态}] {项.get('名称')}（{项.get('类型')}，{标}）：{_转北京时间(开始)} ～ {_转北京时间(结束)}{附}")
    return 行, 0


def 检查部落竞赛() -> tuple[list[str], int, int]:
    行 = ["", "== 2. 部落竞赛资源与模板 =="]
    硬错误 = 0
    待补 = 0
    配置, 错误 = _读JSON("资源/活动/部落竞赛.json")
    if 错误:
        return 行 + [f"  ✘ {错误}"], 1, 0
    行.append(f"  - 已校准：{bool(配置.get('已校准'))}（{配置.get('校准记录', '')}）")
    if not 配置.get("已校准"):
        待补 += 1

    模板表 = 配置.get("模板") or {}
    已加载: dict[str, list[tuple[str, np.ndarray]]] = {}
    for 名, 规则 in 模板表.items():
        图们 = []
        for 相对 in 规则.get("路径") or []:
            文件 = 根 / "资源/活动" / 相对
            图 = _读图(文件) if 文件.is_file() else None
            if 图 is None:
                行.append(f"  ✘ 模板缺失或损坏：{名} -> 资源/活动/{相对}")
                硬错误 += 1
            else:
                图们.append((Path(相对).name, 图))
        已加载[名] = 图们
        尺寸文字 = "、".join(f"{名_}({t.shape[1]}x{t.shape[0]})" for 名_, t in 图们)
        行.append(f"  - 模板 {名}（阈值 {规则.get('阈值')}）：{尺寸文字 or '无'}")

    for 必 in 配置.get("必需模板") or []:
        if not 已加载.get(必):
            行.append(f"  ✘ 缺少必需模板：{必}")
            硬错误 += 1

    # 简体客户端缺口提示
    for 名, 相对 in 建议简体模板:
        文件路径 = 根 / "资源/活动" / 相对
        已登记 = 相对 in ((模板表.get(名) or {}).get("路径") or [])
        if not 文件路径.is_file():
            行.append(f"  ⚠ 待补简体模板：资源/活动/{相对}（12/22 开赛后实机截 {名} 并登记到 部落竞赛.json）")
            待补 += 1
        elif not 已登记:
            行.append(f"  ⚠ 模板文件已存在但未登记：资源/活动/{相对}")
            待补 += 1

    # 样本匹配实测
    行.append("  -- 现有样本匹配分（800x600）--")
    for 说明, 相对, 要查 in 竞赛样本:
        路径 = 根 / 相对
        if not 路径.is_file():
            行.append(f"  ⚠ 缺少样本：{说明} ({相对})")
            待补 += 1
            continue
        图 = _读图(路径, 缩放到800=True)
        for 名 in 要查:
            规则 = 模板表.get(名) or {}
            x1, y1, x2, y2 = (int(v) for v in (规则.get("ROI") or (0, 0, 800, 600)))
            阈值 = float(规则.get("阈值", 0.8))
            子图 = 图[y1:y2, x1:x2]
            分们 = []
            for 文件名, 模板 in 已加载.get(名) or []:
                if 子图.shape[0] < 模板.shape[0] or 子图.shape[1] < 模板.shape[1]:
                    continue
                最高 = float(cv2.matchTemplate(子图, 模板, cv2.TM_CCOEFF_NORMED).max())
                分们.append((最高, 文件名))
            if not 分们:
                行.append(f"  ✘ {说明} / {名}：无可用模板")
                硬错误 += 1
                continue
            最高, 文件名 = max(分们)
            状态 = "PASS" if 最高 >= 阈值 else "FAIL"
            行.append(f"    {状态} {说明} / {名}：{最高:.3f}（阈值 {阈值:.2f}，命中 {文件名}）")
            if 状态 == "FAIL":
                硬错误 += 1
    return 行, 硬错误, 待补


def 检查部落战() -> tuple[list[str], int, int]:
    行 = ["", "== 3. 部落战 / 联赛资源与夹具 =="]
    硬错误 = 0
    待补 = 0
    配置, 错误 = _读JSON("资源/日常/部落战.json")
    if 错误:
        return 行 + [f"  ✘ {错误}"], 1, 0
    安全 = 配置.get("安全规则") or {}
    行.append(f"  - calibrated={bool(配置.get('calibrated'))}，启用自动进攻={bool(配置.get('启用自动进攻'))}，启用联赛自动进攻={bool(配置.get('启用联赛自动进攻'))}")
    if not 配置.get("calibrated"):
        待补 += 1
    for 禁 in ("允许修改参战状态", "允许报名或退出联赛", "允许部落聊天发言", "允许请求部落战援军", "允许花宝石或真钱"):
        if 安全.get(禁) is not False:
            行.append(f"  ✘ 安全红线异常：安全规则.{禁} 必须为 false")
            硬错误 += 1

    for 相对 in ("img/部落战/部落战.png", "img/部落战/部落联赛.png", "img/部落战地图/对战详细信息.png"):
        路径 = 根 / 相对
        图 = _读图(路径) if 路径.is_file() else None
        if 图 is None:
            行.append(f"  ✘ 部落战模板缺失：{相对}")
            硬错误 += 1
        else:
            行.append(f"  - 模板 {相对}：{图.shape[1]}x{图.shape[0]}")

    for 相对 in (
        "tests/fixtures/rc293/主页_部落战准备日.png",
        "tests/fixtures/rc300/我方地图_准备日_观战.jpg",
        "tests/fixtures/rc300/敌方地图_准备日_观战.jpg",
        "tests/fixtures/rc300/对战详细信息窗.jpg",
    ):
        if (根 / 相对).is_file():
            行.append(f"  - 夹具 OK：{相对}")
        else:
            行.append(f"  ✘ 夹具缺失：{相对}")
            硬错误 += 1

    未校 = 配置.get("W3_W4_未校准参数") or {}
    行.append(f"  ⚠ 待补模板 {len(未校.get('待补模板') or [])} 项、待实机截图 {len(未校.get('待实机截图') or [])} 类（详见 资源/日常/部落战.json）")
    return 行, 硬错误, 待补


def 检查其他骨架() -> tuple[list[str], int, int]:
    行 = ["", "== 4. 其他日常骨架状态 =="]
    硬错误 = 0
    待补 = 0
    for 相对 in ("资源/日常/夜世界星星.json", "资源/日常/已保存军队.json", "资源/日常/都城.json", "资源/日常/都城突袭.json"):
        数据, 错误 = _读JSON(相对)
        if 错误:
            行.append(f"  ✘ {错误}")
            硬错误 += 1
            continue
        已校 = bool(数据.get("calibrated"))
        标 = "已校准" if 已校 else "待校准"
        if not 已校:
            待补 += 1
        行.append(f"  - [{标}] {相对}")
    return 行, 硬错误, 待补


def main() -> int:
    严格 = "--strict" in sys.argv
    全部行: list[str] = []
    硬错误 = 0
    待补 = 0

    段, 错 = 检查活动日历()
    全部行.extend(段)
    硬错误 += 错

    for 检查 in (检查部落竞赛, 检查部落战, 检查其他骨架):
        段, 错, 补 = 检查()
        全部行.extend(段)
        硬错误 += 错
        待补 += 补

    全部行.append("")
    全部行.append(f"汇总：硬错误 {硬错误} 项，待实机补齐/校准 {待补} 项。")
    print("\n".join(全部行))
    if 硬错误:
        return 1
    if 严格 and 待补:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
