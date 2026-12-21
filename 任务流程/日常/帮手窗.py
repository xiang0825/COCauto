"""帮手窗（帮手小屋打开后的大窗口）：读标题和状态、切换帮手、找「指派」和二次确认。

2026-12-18 实机（16 本号、19 本号布局相同，800×600 坐标）：
- 顶部标题「1级实验助手」「2级炼金术士」「建筑工人学徒（未解锁）」，约 (400,43)。
- 右下角状态：「空闲中！」「需等待：22小时59分钟」「剩余时间：59分钟58秒」「未解锁」，约 (675,515)。
- 左下 4 个头像依次是 实验助手、建筑工人学徒、炼金术士、探矿者，约 y=500。
- 实验助手/学徒页「进行中的升级」每行右边一个绿色「指派」(675,250)；
  点了弹「加速X项目？…确定要指派助手到X项目吗？」，下面有「持续指派」勾选框（不勾）和「确认」(421,478)。
- 炼金术士页点「转换」(663,439) 后弹「转换资源？您想将暗黑重油转换为金币吗？」，「确认」也在 (421,478)。
- 中下方的绿色「升级 500/1500 宝石」(500,520) 永远不点；头像最右一个 x≈328，离它 50 像素以上。
"""
from __future__ import annotations

import re

from 模块.托管巡检日志 import 解析剩余时长秒

窗口区域 = (75, 15, 740, 590)
帮手名们 = ("实验助手", "建筑工人学徒", "炼金术士", "探矿者")
头像点们 = ((120, 500), (189, 500), (258, 500), (328, 500))
状态区 = (600, 480, 740, 560)
指派区 = (600, 210, 740, 470)
确认区 = (340, 450, 500, 505)
_确认窗词 = ("确定要指派", "转换资源？", "转换资源?", "您想将", "资源将被立即转换")
_禁点词 = ("升级", "升級", "宝石", "寶石", "gem", "购买", "購買", "buy", "立即", "解锁", "解鎖", "取消")


def _在(点, 区) -> bool:
    左, 上, 右, 下 = 区
    return 左 <= 点[0] <= 右 and 上 <= 点[1] <= 下


def 读帮手窗(文字们) -> dict | None:
    """返回 {名, 状态, 剩余秒, 确认窗}；不是帮手窗返回 None。状态：空闲/等待/工作中/未解锁/未知。"""
    if not 文字们:
        return None
    名 = None
    for 文, (x, y) in 文字们:
        if y <= 75 and 250 <= x <= 560:
            名 = next((候选 for 候选 in 帮手名们 if 候选 in str(文)), None)
            if 名:
                break
    if 名 is None:
        return None
    状态字 = [str(文) for 文, 点 in 文字们 if _在(点, 状态区)]
    合 = "".join(状态字)
    标题未解锁 = any("未解锁" in str(文) for 文, (x, y) in 文字们 if y <= 75)
    if 标题未解锁 or "未解锁" in 合:
        状态 = "未解锁"
    elif "空闲" in 合:
        状态 = "空闲"
    elif "需等待" in 合:
        状态 = "等待"
    elif "剩余" in 合:
        状态 = "工作中"
    else:
        状态 = "未知"
    剩余秒 = None
    if 状态 in ("等待", "工作中"):
        剩余秒 = 解析剩余时长秒([文 for 文 in 状态字 if re.search(r"\d", 文)])
    确认窗 = any(any(词 in str(文) for 词 in _确认窗词) for 文, _ in 文字们)
    return {"名": 名, "状态": 状态, "剩余秒": 剩余秒, "确认窗": 确认窗}


def _危险词(文) -> bool:
    低 = str(文 or "").lower()
    return any(词 in 低 for 词 in _禁点词)


def 找指派按钮(文字们) -> tuple[int, int] | None:
    """空闲的实验助手/学徒页上的「指派」；有好几行时挑剩余时间最长的那行（不浪费帮手的加速时长）。"""
    窗 = 读帮手窗(文字们)
    if not 窗 or 窗["确认窗"] or 窗["状态"] != "空闲" or 窗["名"] not in ("实验助手", "建筑工人学徒"):
        return None
    候选: list[tuple[int, tuple[int, int]]] = []
    for 文, (x, y) in 文字们:
        if str(文).strip() != "指派" or not _在((x, y), 指派区):
            continue
        if any(_危险词(o文) and abs(ox - x) <= 70 and abs(oy - y) <= 25 for o文, (ox, oy) in 文字们):
            continue
        同行时长 = [
            解析剩余时长秒(str(o文)) or 0
            for o文, (ox, oy) in 文字们
            if abs(oy - y) <= 14 and 480 <= ox < x - 20 and re.search(r"\d", str(o文))
        ]
        候选.append((max(同行时长, default=0), (int(x), int(y))))
    if not 候选:
        return None
    return max(候选, key=lambda 项: (项[0], -项[1][1]))[1]


def 找确认按钮(文字们, 必含: tuple[str, ...] = ()) -> tuple[int, int] | None:
    """二次确认窗的「确认」；必须看到确认窗的问话（以及 必含 里的每个词）。"""
    if not any(any(词 in str(文) for 词 in _确认窗词) for 文, _ in 文字们):
        return None
    全文 = "".join(str(文) for 文, _ in 文字们)
    if any(词 not in 全文 for 词 in 必含):
        return None
    for 文, (x, y) in 文字们:
        if str(文).strip() in ("确认", "确定") and _在((x, y), 确认区):
            if any(_危险词(o文) and abs(ox - x) <= 70 and abs(oy - y) <= 25 for o文, (ox, oy) in 文字们):
                return None
            return int(x), int(y)
    return None


def 切到帮手(上下文, 帮手名: str, 读, 等待毫秒: int = 800) -> dict | None:
    """在帮手窗里点左下头像切到指定帮手；读(上下文) 返回 (图, 文字们)。切不到返回 None。"""
    图, 字 = 读(上下文)
    窗 = 读帮手窗(字)
    if 窗 is None:
        return None
    if 窗["名"] == 帮手名 and not 窗["确认窗"]:
        return {**窗, "文字们": 字, "图": 图}
    if 窗["确认窗"]:
        return None
    顺序 = list(range(len(头像点们)))
    if 帮手名 in 帮手名们:
        首选 = 帮手名们.index(帮手名)
        顺序.remove(首选)
        顺序.insert(0, 首选)
    for 序 in 顺序:
        上下文.点击已确认安全按钮(*头像点们[序])
        上下文.脚本延时(等待毫秒)
        图, 字 = 读(上下文)
        窗 = 读帮手窗(字)
        if 窗 is None or 窗["确认窗"]:
            return None
        if 窗["名"] == 帮手名:
            return {**窗, "文字们": 字, "图": 图}
    return None


# ---------------------------------------------------------------- 打开帮手窗（两条入口）

小屋底栏区域 = (160, 380, 660, 550)
选中栏第二排区域 = (120, 495, 620, 595)
_小屋打开词 = frozenset({"管理", "打开", "指派", "查看", "指派助手", "实验助手", "建筑工人学徒"})
_英雄名 = ("野蛮人之王", "弓箭女皇", "大守护者", "飞盾战神", "亡灵王子", "飞龙公爵", "女皇", "之王", "王子")
# 「建筑和英雄」抽屉「进行中」区只有工人在做的活（建筑和英雄）；只点名字对得上的建筑行。
_建筑名 = (
    "兵营", "实验室", "训练营", "暗黑训练营", "法术工厂", "暗黑法术工厂", "部落城堡", "英雄殿堂", "铁匠铺",
    "攻城机器工坊", "战宠小屋", "小队训练营", "防空火箭", "法师塔", "炸弹塔", "迫击炮", "天鹰火炮", "地狱之塔",
    "投石炮", "擎天巨柱", "法术塔", "金矿", "圣水收集器", "暗黑重油钻井", "储金罐", "圣水瓶", "暗黑重油罐",
    "加农炮", "箭塔", "空气清扫器", "隐形特斯拉", "X连弩", "建筑工人小屋", "大本营", "帮手小屋", "宝藏库",
    "多管火炮", "火箭炮", "精制台",
)
# 800×600 下进度条白字常读花（同 寻找建筑.建筑名称别名，只收不会撞名的）
_建筑别名 = {"战宠小": "战宠小屋", "英镇财堂": "英雄殿堂", "陆术工厂": "法术工厂", "暗黑法木工厂": "暗黑法术工厂",
         "举天巨柱": "擎天巨柱", "掌天巨柱": "擎天巨柱"}


def _框中心(框) -> tuple[int, int] | None:
    try:
        return (
            round((min(p[0] for p in 框) + max(p[0] for p in 框)) / 2),
            round((min(p[1] for p in 框) + max(p[1] for p in 框)) / 2),
        )
    except (TypeError, ValueError, IndexError):
        return None


def 进行中建筑行列表(ocr结果) -> list[tuple[str, tuple[int, int]]]:
    """抽屉「建议升级/其他升级」标题上方、名字对得上建筑名单（不是英雄）的全部行（按从上到下）。"""
    行们: list[tuple[str, tuple[int, int]]] = []
    分界y = None
    for 项 in ocr结果 or []:
        if not isinstance(项, (list, tuple)) or len(项) < 2:
            continue
        文 = str(项[1] or "").replace(" ", "")
        点 = _框中心(项[0])
        if 点 is None:
            continue
        if any(词 in 文 for 词 in ("建议升级", "建議升級", "其他升级", "其他升級")):
            分界y = 点[1] if 分界y is None else min(分界y, 点[1])
            continue
        行们.append((文, 点))
    if 分界y is None:
        return []
    结果: list[tuple[str, tuple[int, int]]] = []
    for 文, (x, y) in sorted(行们, key=lambda 项: 项[1][1]):
        if y >= 分界y or not (590 <= x <= 785) or y < 60:
            continue
        if any(名 in 文 for 名 in _英雄名) or re.search(r"\d", 文) or _危险词(文):
            continue
        名 = next((名 for 名 in sorted(_建筑名, key=len, reverse=True) if 名 in 文), None)
        if 名 is None:
            名 = next((真名 for 别名, 真名 in _建筑别名.items() if 别名 in 文), None)
        if 名:
            结果.append((名, (x, y)))
    return 结果


def 进行中建筑行(ocr结果) -> tuple[str, tuple[int, int]] | None:
    """抽屉「建议升级/其他升级」标题上方、名字对得上建筑名单（不是英雄）的第一行。"""
    列表 = 进行中建筑行列表(ocr结果)
    return 列表[0] if 列表 else None


def 找学徒按钮(文字们) -> tuple[int, int] | None:
    """选中正在升级的建筑后，底栏第二排的「建筑工人学徒」/「指派学徒」或学徒冷却时长按钮。

    2026-12-21 17:20 实机：当建筑工人学徒已指派进入冷却时，底栏按钮文字变为剩余冷却时长（如「20小时42分钟」），
    点击该按钮依然能打开帮手窗去免费指派空闲的「实验助手」；严格排除含危险词（立即完成/宝石/取消等）的按钮。
    """
    冷却兜底 = None
    for 文, (x, y) in 文字们 or []:
        文本 = str(文 or "").replace(" ", "")
        if not _在((x, y), 选中栏第二排区域) or "加速" in 文本 or _危险词(文本):
            continue
        if 文本.startswith(("建筑工人学", "指派学徒", "指派學徒")) and not re.search(r"\d", 文本):
            return int(x), int(y)
        if 冷却兜底 is None and re.fullmatch(r"\d+(?:小时|小時)\d*(?:分钟|分鐘)?|\d+(?:分钟|分鐘)\d*秒?", 文本):
            # 确保该冷却时长按钮附近没有「立即完成/宝石」危险按钮重叠
            if not any(_危险词(o文) and abs(ox - x) <= 55 and abs(oy - y) <= 22 for o文, (ox, oy) in (文字们 or [])):
                冷却兜底 = (int(x), int(y))
    return 冷却兜底


def 经小屋打开(上下文, 截图, 读文字, 找入口, 优先词: tuple[str, ...] = ()) -> bool:
    """主页「帮手小屋」→ 底栏按钮 → 帮手窗。镜头偏开时小屋可能不在画面里。"""
    小屋 = 找入口(截图(上下文), "帮手小屋")
    if 小屋 is None:
        return False
    上下文.点击已确认安全按钮(*小屋)
    上下文.脚本延时(1200)
    底部字 = 读文字(上下文, 截图(上下文), 小屋底栏区域)
    if not any("帮手小屋" in 文 for 文, _ in 底部字):
        return False
    打开点 = next((点 for 文, 点 in 底部字 if 文 in 优先词), None)
    if 打开点 is None:
        打开点 = next((点 for 文, 点 in 底部字 if 文 in _小屋打开词 or "指派助手" in 文 or "建筑工人学徒" in 文), None)
    if 打开点 is None:
        # 19 本号底栏的帮手按钮只有头像没有字；「转换资源」也打开同一个帮手窗，进去再点头像切换。
        打开点 = next((点 for 文, 点 in 底部字 if 文 == "转换资源"), None)
    if 打开点 is None:
        return False
    上下文.点击已确认安全按钮(int(打开点[0]), int(打开点[1]))
    上下文.脚本延时(1400)
    图 = 截图(上下文)
    return 读帮手窗(读文字(上下文, 图, 窗口区域)) is not None


def 经建造菜单打开(上下文, 截图, 读文字, 助手=None) -> bool:
    """rc276：小屋不在画面里时，建造菜单「进行中」点一个正在升级的建筑 → 底栏「建筑工人学徒」→ 帮手窗。

    选中栏里同时有「取消」（取消升级）和「立即完成」（宝石），只点以「建筑工人学」开头的按钮。
    """
    if 助手 is None:
        from 任务流程.建造菜单公共 import 建造菜单助手

        助手 = 建造菜单助手(上下文)
    已打开, 结果 = 助手._公共_打开建造菜单并切换标签(上下文, "建筑和英雄", 夜世界=False)
    if not 已打开:
        return False
    成功 = False
    try:
        行列表 = 进行中建筑行列表(结果)
        if not 行列表:
            上下文.置脚本状态("帮手窗：建造菜单「进行中」没有正在升级的建筑，不能经学徒按钮进入")
            return False
        for 轮, (名, (x, y)) in enumerate(行列表[:2]):
            if 轮 > 0:
                已重开, 新结果 = 助手._公共_打开建造菜单并切换标签(上下文, "建筑和英雄", 夜世界=False)
                if not 已重开:
                    break
                重查 = 进行中建筑行列表(新结果)
                if 轮 >= len(重查):
                    break
                名, (x, y) = 重查[轮]
            if not 助手._公共_点击建造菜单安全点(上下文, x, y, 延时=1200):
                continue
            字 = 读文字(上下文, 截图(上下文), 选中栏第二排区域)
            按钮 = 找学徒按钮(字)
            if 按钮 is None:
                try:
                    from 模块 import 本地模型助手

                    语义命中 = 本地模型助手.语义匹配安全按钮(
                        getattr(上下文, "设置", None),
                        "选中升级中建筑后打开建筑工人学徒/帮手指派界面的免费按钮（不是立即完成/取消）",
                        字,
                        目标键="帮手学徒入口",
                    )
                    if 语义命中 is not None:
                        按钮 = 语义命中[1]
                        上下文.置脚本状态(f"帮手窗：通过本地AI语义识别到新版按钮「{语义命中[0]}」{按钮}")
                except Exception:
                    pass
            if 按钮 is None:
                上下文.置脚本状态(f"帮手窗：选中{名}后底栏没看到「建筑工人学徒/指派学徒」：" + "、".join(文 for 文, _ in 字)[:60])
                continue
            上下文.点击已确认安全按钮(*按钮)
            上下文.脚本延时(1400)
            成功 = 读帮手窗(读文字(上下文, 截图(上下文), 窗口区域)) is not None
            if 成功:
                上下文.置脚本状态(f"帮手窗：经建造菜单（{名}）的「建筑工人学徒/指派学徒」按钮打开")
                return True
        return False
    finally:
        if not 成功:
            try:
                助手._公共_关闭建造菜单(上下文, ESC说明="关闭建造菜单(帮手窗入口收尾)")
            except Exception:
                from 工具包.异常记录 import 记录当前异常

                记录当前异常()


def 打开帮手窗(上下文, 截图, 读文字, 找入口, 关到主页, 优先词: tuple[str, ...] = ()) -> str | None:
    """先找主页小屋，找不到再走建造菜单；返回用了哪条入口，打不开返回 None。"""
    if 经小屋打开(上下文, 截图, 读文字, 找入口, 优先词):
        return "帮手小屋"
    # 小屋那条路可能已经选中了小屋（底栏开着）：先收回主页再走建造菜单
    if not 关到主页(上下文, 最多=3):
        return None
    return "建造菜单" if 经建造菜单打开(上下文, 截图, 读文字) else None
