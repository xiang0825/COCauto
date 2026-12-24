"""工人全忙时自动用掉建筑之书、英雄之书（只给新手号；2026-12-22 用户同意自动用）。

两种书各最多存 1 本，存满了再拿到就浪费。一本书让一个升级当场完成，工人马上空出来。

实机（12/22 13:33，800×600）：建造菜单最上面是正在升级的，点一行：
- 建筑：镜头移过去，下面一排按钮里蓝底的「立即完成」是书，绿底的「立即完成」是花宝石，字一模一样，只能看颜色；
- 英雄：弹「正在将飞盾战神升至21级」，左下蓝底按钮写着「英雄之书」，旁边绿底的花宝石。
点了书再弹确认窗，按钮是蓝底的「1」＋书：建筑写「您想使用建筑之书立即完成铁匠铺的升级吗？」，
英雄只写「您想立即完成飞盾战神的升级吗？」。升级的东西和按钮颜色都对上才点，花宝石的是绿底。
"""
from __future__ import annotations

import re
import time
from typing import NamedTuple

from 工具包.商店安全词 import 匹配真钱价格
from 工具包.异常记录 import 记录当前异常
from 任务流程.日常 import 日常公共
from 任务流程.日常.建筑之锤 import _蓝, _蓝绿占比, 锤子按钮区域
from 任务流程.日常.面板工具 import 截图 as _截图, 读文字 as _读文字
from 任务流程.日常.魔法物品 import 全屏, 确认按钮区域, 确认按钮坐标, 确认窗关闭坐标
from 任务流程.兵种或法术升级.建造菜单研究 import 主世界建造菜单研究任务
from 模块.名称识别 import 同名, 名录, 标准名

任务键 = "magic_books"
书表 = {"建筑": "建筑之书", "英雄": "英雄之书"}
# 剩得太短用掉可惜：建筑动不动升两三天，英雄多数一天上下。
最少还剩秒 = {"建筑": 36 * 3600, "英雄": 12 * 3600}
英雄书按钮 = ((锤子按钮区域[0] + 锤子按钮区域[2]) // 2, 520)
最多点几下 = 5
没书间隔秒 = 12 * 3600
平时间隔秒 = 2 * 3600


class 在升(NamedTuple):
    名称: str
    类别: str
    剩余秒: int
    点: tuple[int, int]


def _中心(框) -> tuple[int, int]:
    return round(sum(float(点[0]) for 点 in 框) / len(框)), round(sum(float(点[1]) for 点 in 框) / len(框))


def 读升级中(菜单结果, 档=None, 现在: float | None = None) -> list[在升]:
    """建造菜单最上面几行：名字、类别、还剩多久、点哪里。

    菜单里字小，名字常读花（弓箭女皇读成「写新文皇」）；字典认不出时，按剩余时间到账号档案里找那一个。
    """
    from 模块 import 托管决策脑

    现在 = time.time() if 现在 is None else 现在
    结果 = []
    for 原名, 秒 in 托管决策脑.解析建造菜单顶部升级中项目(菜单结果):
        点 = next((_中心(项[0]) for 项 in 菜单结果 if str(项[1] or "").replace(" ", "").strip() == 原名), None)
        if 点 is None:
            continue
        名 = 标准名(原名)
        类 = next((类 for _, 世界, 类 in 名录().get(名, ()) if 世界 == "主世界" and 类 in 书表), None)
        if 类 is None and 档 is not None:
            像 = [项 for 项 in 档.升级中(现在) if 项.类别 in 书表 and 项.世界 == "主世界"
                 and abs(项.完成时间 - 现在 - 秒) <= max(1800, 秒 * 0.03)]
            if len(像) == 1:
                名, 类 = 像[0].名称, 像[0].类别
        if 类 is not None:
            结果.append(在升(名, 类, 秒, 点))
    return 结果


def 挑目标(在升们: list[在升]) -> list[在升]:
    """每种书给剩得最久的那一个；都剩不久就先留着。"""
    选 = []
    for 类 in 书表:
        够久 = [项 for 项 in 在升们 if 项.类别 == 类 and 项.剩余秒 >= 最少还剩秒[类]]
        if 够久:
            选.append(max(够久, key=lambda 项: 项.剩余秒))
    return 选


def _有真钱(文字们) -> bool:
    return any(匹配真钱价格(文, 严格=True) for 文, _ in 文字们)


def 建筑书按钮(图像, 文字们, 建筑: str) -> tuple[int, int] | None:
    """选中的就是 ``建筑``，而且有一张蓝底的「立即完成」。绿底的那张花宝石，绝不返回。"""
    if _有真钱(文字们) or not any(
        (中 := re.match(r"(.+?)[（(]\d+", 文)) and 同名(建筑, 中[1]) and x < 585 and 280 <= y <= 480
        for 文, (x, y) in 文字们
    ):
        return None
    蓝的 = []
    for 文, (x, y) in 文字们:
        if 文 != "立即完成" or not 40 <= x <= 550 or not 420 <= y <= 585:
            continue
        蓝, 绿 = _蓝绿占比(图像, (x - 32, y - 66, x + 32, y + 12))
        if 蓝 >= 0.35 and 绿 <= 0.05:
            蓝的.append((x, y - 30))
    return 蓝的[0] if len(蓝的) == 1 else None


def 英雄窗里(文字们, 英雄: str) -> bool:
    """开的就是这个英雄「正在升级」的窗。"""
    return any(
        (中 := re.search(r"正在[将將](.+?)升至\d+", 文)) and 同名(英雄, 中[1]) and y <= 80 for 文, (_, y) in 文字们)


def 英雄书在(图像, 文字们, 英雄: str) -> bool:
    左, 上, 右, 下 = 锤子按钮区域
    有字 = any("英雄之书" in 文 and 左 <= x <= 右 and 上 <= y <= 下 for 文, (x, y) in 文字们)
    return 有字 and not _有真钱(文字们) and 英雄窗里(文字们, 英雄) and _蓝(图像, 锤子按钮区域)


def 确认窗对得上(图像, 文字们, 书: str, 名称: str) -> bool:
    """写着要完成的就是它、没写别的书、按钮是蓝的。写着宝石、按钮不是蓝的都不点。"""
    全文 = "".join(文 for 文, (x, y) in 文字们 if 205 <= x <= 590 and 220 <= y <= 335)
    if _有真钱(文字们) or "宝石" in 全文:
        return False
    中 = re.search(r"想(?:使用(.+?))?立即完成(.+?)的升[级級]", 全文)
    return bool(中) and 中[1] in (None, 书) and 同名(名称, 中[2]) and _蓝(图像, 确认按钮区域)


class 用书任务(主世界建造菜单研究任务):
    复用研究页文字 = False

    def _读(self):
        图 = _截图(self.上下文)
        return 图, _读文字(self.上下文, 图, 全屏)

    def _开菜单(self) -> list:
        打开, 字 = self._公共_打开建造菜单并切换标签(
            self.上下文, "建筑和英雄", 夜世界=False, 识别函数=lambda: self._公共_识别建造菜单(self.上下文))
        return 字 if 打开 else []

    def _点(self, 点, 等: int) -> bool:
        if self.上下文.点击已确认安全按钮(int(点[0]), int(点[1])) is False:
            return False
        self.上下文.脚本延时(等)
        return True

    def 用一本(self, 项: 在升) -> str:
        """建造菜单已经开着。返回「用了」「没有书」或没成的原因。"""
        书 = 书表[项.类别]
        if not self._公共_点击建造菜单安全点(self.上下文, *项.点, 延时=1800):
            return "点升级中的那一行被拦下"
        图, 字 = self._读()
        if 项.类别 == "建筑":
            按钮 = 建筑书按钮(图, 字, 项.名称)
            if 按钮 is None:
                return "没有书"
        else:
            if not 英雄窗里(字, 项.名称):
                return "没认清英雄升级窗"
            if not 英雄书在(图, 字, 项.名称):
                return "没有书"
            按钮 = 英雄书按钮
        # 12/22 实机：英雄窗里的书按钮前两下没反应，第三下才弹确认窗。窗没变就再点。
        for _ in range(最多点几下):
            if not self._点(按钮, 1000):
                return "点书被拦下"
            图, 字 = self._读()
            if 项.类别 == "建筑" or not 英雄书在(图, 字, 项.名称):
                break
        if not 确认窗对得上(图, 字, 书, 项.名称):
            self._点(确认窗关闭坐标, 900)
            return "没认清确认窗"
        if not self._点(确认按钮坐标, 2500):
            return "点确认被拦下"
        return "用了"


def _工人(上下文) -> tuple[int, int] | None:
    """重新读右下角工人数（空闲, 总数）。"""
    from 任务流程.建筑升级.更新工人状态 import 更新工人状态任务

    if not 更新工人状态任务(上下文).执行():
        return None
    try:
        态 = 上下文.数据库.获取最新完整状态().状态数据["工人状态"]
        return int(态["空闲工人"]), int(态["工人总数"])
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def 自动用书(上下文) -> bool:
    from 任务流程.日常.面板工具 import 关到主页
    from 模块 import 托管决策脑, 账号档案, 账号模式

    库 = 上下文.数据库

    def 记(秒: float, 说明: str, 成功: bool = True) -> bool:
        日常公共.写入任务记录(库, 任务键, {"下次检查时间": time.time() + 秒, "上次": 说明})
        上下文.置脚本状态(f"用书：{说明}")
        setattr(上下文, "_最近日常说明", f"用书：{说明}")
        return 成功

    if not 账号模式.可以升王(getattr(上下文, "账号模式", None)):
        return 记(24 * 3600, "只给新手号自动用，大号的书留给你自己")
    工人 = _工人(上下文)
    if 工人 is None:
        return 记(1800, "没读到工人数", 成功=False)
    if 工人[0] > 0:
        return 记(1800, "还有空工人，先派活再用书")
    任务 = 用书任务(上下文)
    try:
        档 = 账号档案.读取最新()
    except Exception:
        记录当前异常()
        档 = None
    菜单 = 任务._开菜单()
    if not 菜单:
        return 记(1800, "建造菜单没打开", 成功=False)
    目标们 = 挑目标(读升级中(菜单, 档))
    if not 目标们:
        关到主页(上下文, 最多=3)
        return 记(平时间隔秒, "在升的都快好了，书先留着")
    结果 = []
    try:
        for 序, 项 in enumerate(目标们):
            if 序:
                菜单 = 任务._开菜单()
                项 = next((新 for 新 in 读升级中(菜单, 档) if 新.名称 == 项.名称), None)
                if 项 is None:
                    continue
            果 = 任务.用一本(项)
            关到主页(上下文, 最多=3)
            if 果 == "用了":
                新 = _工人(上下文)
                果 = "用了" if 新 and 新[0] > 工人[0] else "点了确认但工人没空出来"
                工人 = 新 or 工人
                if 果 == "用了":
                    for 类 in ("建筑", "英雄"):
                        托管决策脑.清除进行中项目("主世界", 类, 项.名称, 根目录=getattr(上下文, "_托管巡检根目录", None))
            结果.append((书表[项.类别], 项, 果))
    finally:
        关到主页(上下文, 最多=3)
    说明 = "；".join(
        f"{书}已使用，{项.名称}当场升完（省 {项.剩余秒 // 3600} 小时）" if 果 == "用了" else f"{书}：{项.名称}{果}"
        for 书, 项, 果 in 结果) or "升级中的那一行不见了"
    果们 = {果 for _, _, 果 in 结果}
    if "用了" in 果们:
        # 账号档案里还写着「升级中」：下一轮先重新导出，免得派工和留王按旧的算。
        日常公共.写入任务记录(库, "keep_busy", {**日常公共.读取任务记录(库, "keep_busy"), "上次账号刷新时间": 0.0})
        return 记(600, 说明)
    if 果们 == {"没有书"}:
        return 记(没书间隔秒 if len(结果) == len(书表) else 平时间隔秒 * 3, 说明)
    return 记(6 * 3600, 说明, 成功=False)
