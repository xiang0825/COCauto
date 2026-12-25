"""升级提早结束了就打开建造菜单，照最上面那几行把「正在升级」重记一遍。

右下角只写几个工人空着，不写是哪一个空出来。用户自己用书、药水或宝石结束掉一个，账本里那一条
还在倒数，界面就一直把它当成没升完。空闲数对不上时才打开看，约 4 秒，只读不升级。
"""
from __future__ import annotations

import time

from 任务流程.兵种或法术升级.建造菜单研究 import 主世界建造菜单研究任务
from 任务流程.建筑升级.寻找建筑 import 寻找建筑

最少隔秒 = 600.0


class 对升级列表任务(主世界建造菜单研究任务):
    复用研究页文字 = False

    def 对(self) -> bool:
        from 模块 import 托管决策脑, 英雄保留

        打开, 字 = self._公共_打开建造菜单并切换标签(
            self.上下文, "建筑和英雄", 夜世界=False, 识别函数=lambda: self._公共_识别建造菜单(self.上下文))
        if not 打开:
            return False
        看全了 = 寻找建筑._进行中分界y(字) is not None
        在升 = 托管决策脑.解析建造菜单顶部升级中项目(字)
        self._收尾关闭残留面板("看完正在升级的")
        if not 看全了:
            return False
        对好的 = 托管决策脑.批量同步建造菜单升级中项目(
            "主世界", "建筑", 在升, 看全了=True, 根目录=getattr(self.上下文, "_托管巡检根目录", None))
        英雄保留.记录菜单里的英雄(getattr(self.上下文, "数据库", None),
                        [(项["名称"], 项["预计完成时间戳"] - time.time()) for 项 in 对好的 or ()] or 在升)
        self.上下文.置脚本状态("正在升级的重新对过了：" + ("、".join(名 for 名, _ in 在升) or "没有"))
        return True


def 有出入就对(上下文, 现在: float | None = None) -> bool:
    """账本里在升的比忙着的工人多才看；十分钟内看过的不再看。返回这次有没有看。"""
    from 模块 import 托管决策脑

    现在 = time.time() if 现在 is None else 现在
    if 现在 - float(getattr(上下文, "_上次对升级列表", 0.0) or 0.0) < 最少隔秒:
        return False
    工人 = (getattr(上下文.数据库.获取最新完整状态(), "状态数据", None) or {}).get("工人状态") or {}
    if not 0 <= 现在 - float(工人.get("更新时间") or 0.0) <= 180:
        return False
    忙 = int(工人["工人总数"]) - int(工人["空闲工人"])
    多 = 托管决策脑.多记了几个(忙, 根目录=getattr(上下文, "_托管巡检根目录", None), 现在=现在)
    if 多 <= 0:
        return False
    上下文._上次对升级列表 = 现在
    上下文.置脚本状态(f"有 {多} 个升级提早结束了，打开菜单看看是哪个")
    return 对升级列表任务(上下文).对()
