"""托管自动升战宠（rc301）：走建造菜单「英雄战宠」页签，和研究页是同一套窗口。

战宠小屋有自己的队列，不占工人，只花暗黑重油。12/19 查账号档案：小屋连着三天空着、战宠 1~3 级，
黑油却整晚顶在 26 万满仓，打来的全溢出。

实机（12/19 02:50，800×600）：每行左边头像、名字 (652,y)、右上时长 (775,y-3)、右下价格 (765,y+12)；
带着上场的在「已指派」下面，其余在「未指派」下面；没解锁的写「将战宠小屋升级至N级」。
右下角页签「1/1」＝小屋空着。点一行直接弹「将莱希升至4级？」，绿色按钮花黑油。
"""
from __future__ import annotations

import re
import time

from 工具包.异常记录 import 记录当前异常
from 任务流程.日常 import 日常公共
from 任务流程.世界跳转.新版界面坐标 import 锚定, 建造菜单战宠计数区域
from 任务流程.兵种或法术升级.建造菜单研究 import 主世界建造菜单研究任务
from 任务流程.建筑升级.更新工人状态 import 更新工人状态任务
from 模块.名称识别 import 名录, 标准名

记录键 = "pet_upgrade"
给王留的黑油 = 50_000          # 升一次王要 4~5 万，别让战宠把它花光
最久复查秒 = 6 * 3600


def 解析战宠行(识别结果) -> list[dict]:
    """[{名, 点, 价, 秒, 上场}]，只含能升的；没解锁、读不出价格的不要。"""
    字 = []
    for 项 in 识别结果 or []:
        try:
            框 = 项[0]
            x = sum(float(点[0]) for 点 in 框) / len(框)
            y = sum(float(点[1]) for 点 in 框) / len(框)
        except (TypeError, ValueError, IndexError, ZeroDivisionError):
            continue
        字.append((str(项[1] or "").replace(" ", ""), x, y))
    未指派y = next((y for 文, _, y in 字 if "未指派" in 文), None)
    from 任务流程.主世界打鱼.排位状态 import 解析时长秒

    行们 = []
    for 文, x, y in 字:
        名 = 标准名(文)
        if not 600 <= x <= 715 or not 60 <= y <= 520 or not any(类 == "战宠" for _, _, 类 in 名录().get(名, ())):
            continue
        下 = [(甲, a) for 甲, a, b in 字 if 4 <= b - y <= 22]
        if any(re.search("升[级級]至", 甲) for 甲, _ in 下):
            continue
        价 = next((int(re.sub(r"\D", "", 甲)) for 甲, a in 下 if a >= 730 and re.fullmatch(r"[\d.,]{4,8}", 甲)), None)
        if not 价:
            continue
        时 = next((甲 for 甲, a, b in 字 if a >= 730 and -12 <= b - y <= 4 and ("天" in 甲 or "小时" in 甲 or "分" in 甲)), "")
        行们.append({"名": 名, "点": (round(x), round(y)), "价": 价, "秒": 解析时长秒(时) or 0,
                  "上场": 未指派y is not None and y < 未指派y})
    return 行们


def 挑战宠(行们: list[dict], 黑油: int) -> dict | None:
    """先升带着上场的，同类里先升便宜的；要给升王留一笔。"""
    买得起 = [行 for 行 in 行们 if 行["价"] + 给王留的黑油 <= 黑油]
    return min(买得起, key=lambda 行: (not 行["上场"], 行["价"]), default=None)


class 建造菜单战宠任务(主世界建造菜单研究任务):
    """只升战宠。"""

    复用研究页文字 = False

    def _小屋空着(self) -> bool | None:
        try:
            区域 = 锚定(建造菜单战宠计数区域)
            空闲, 总数 = 更新工人状态任务.解析工人计数(self.执行OCR识别(区域), 区域[0], None, 取最左=True)
            return 空闲 > 0 if 0 <= 空闲 <= 总数 <= 2 and 总数 > 0 else None
        except Exception:
            return None

    def 升一只(self, 黑油: int) -> tuple[str, dict]:
        """返回 (已提交 / 忙碌 / 黑油不够 / 没得升 / 没打开 / 没升成, 那一行)。"""
        打开, 字 = self._公共_打开建造菜单并切换标签(
            self.上下文, "英雄战宠", 夜世界=False, 识别函数=lambda: self._公共_识别建造菜单(self.上下文))
        if not 打开:
            return "没打开", {}
        空着 = self._小屋空着()
        if 空着 is not True:
            self._收尾关闭残留面板("关闭建造菜单(战宠小屋忙)")
            return ("忙碌" if 空着 is False else "没打开"), {}
        行们 = 解析战宠行(字)
        买得起 = [h for h in 行们 if h["价"] + 给王留的黑油 <= 黑油]
        行 = None
        if len(买得起) >= 2 and getattr(getattr(self.上下文, "设置", None), "是否启用本地模型辅助", False):
            try:
                from 模块 import 本地模型助手

                排优 = 本地模型助手.协同排优战宠与装备(
                    getattr(self.上下文, "设置", None),
                    "战宠",
                    [h["名"] for h in 买得起],
                    主力阵容=str(getattr(self.上下文, "_主世界当前配兵阵容", "") or getattr(getattr(self.上下文, "设置", None), "阵容预设", "") or ""),
                    当前资源={"黑油": 黑油},
                )
                if 排优 is not None:
                    新序, 理由 = 排优
                    行 = next((h for h in 买得起 if h["名"] == 新序[0]), None)
                    if 行 is not None:
                        self.上下文.置脚本状态(f"战宠升级（本地AI协同选宠）：优先【{行['名']}】（{理由}）")
            except Exception:
                记录当前异常()
        if 行 is None:
            行 = 挑战宠(行们, 黑油)
        if 行 is None:
            self._收尾关闭残留面板("关闭建造菜单(没有能升的战宠)")
            return ("黑油不够" if 行们 else "没得升"), {}
        self.上下文.置脚本状态(f"战宠升级：选中【{行['名']}】（黑油 {行['价']:,}）")
        if not self._公共_点击建造菜单安全点(self.上下文, *行["点"], 延时=1000):
            self._收尾关闭残留面板("战宠入口被拒")
            return "没升成", 行
        成功, 说明 = self._尝试提交目标升级(
            行["名"], 前缀="战宠升级", 入口标签=self.升级按钮标签, 确认标签=self.确认按钮标签)
        if not 成功:
            self.上下文.置脚本状态(f"战宠升级：{行['名']} 没升成（{说明}）")
            return "没升成", 行
        self.上下文._最近存在合法消耗 = True
        return "已提交", 行


def 自动升战宠(上下文) -> bool:
    from 模块 import 账号模式

    库 = 上下文.数据库

    def 记(秒: float, 说明: str, 成功: bool = True, 完成: float = 0.0) -> bool:
        日常公共.写入任务记录(库, 记录键, {
            "下次检查时间": time.time() + 秒, "上次": 说明,
            "完成时间戳": 完成 or 日常公共.读取任务记录(库, 记录键).get("完成时间戳") or 0.0})
        上下文.置脚本状态(f"战宠升级：{说明}")
        setattr(上下文, "_最近日常说明", f"战宠升级：{说明}")
        return 成功

    if not 账号模式.可以升王(getattr(上下文, "账号模式", None)):
        return 记(24 * 3600, "只给新手号自动升，大号的黑油留给你自己升王")
    try:
        黑油 = int(库.获取最新完整状态().状态数据["家乡资源"]["黑油"] or 0)
    except Exception:
        记录当前异常()
        return False
    if 黑油 < 给王留的黑油 + 10_000:
        return 记(3600, f"黑油只有 {黑油:,}，先攒着")
    状态, 行 = 建造菜单战宠任务(上下文).升一只(黑油)
    if 状态 == "已提交":
        秒 = int(行.get("秒") or 0)
        if 秒 >= 23 * 3600:      # 刚送去、还剩一天：背包里有战宠药水就马上用
            日常公共.写入任务记录(库, "magic_potions", {"下次检查时间": 0, "马上做": True})
        return 记(max(1800, min(秒 + 60, 3 * 86400)) if 秒 else 最久复查秒,
                 f"已送 {行['名']} 去升级，花 {行['价']:,} 黑油" + (f"，{秒 // 3600} 小时后再派下一只" if 秒 else ""),
                 完成=time.time() + 秒 if 秒 else 0.0)
    if 状态 == "忙碌":
        return 记(2 * 3600, "战宠小屋正在升级别的")
    if 状态 in ("黑油不够", "没得升"):
        return 记(3 * 3600 if 状态 == "黑油不够" else 24 * 3600, 状态)
    return 记(1800, "页签没打开" if 状态 == "没打开" else 状态, 成功=False)
