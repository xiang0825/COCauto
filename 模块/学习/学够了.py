"""没活的时候还要不要接着练：阵容、下兵、技能都试出结果了，就算学够了（用户 12/25：「程序学够之后就可以了」）。

只看各个学习模块自己下的结论，读不到、说不准的一律当「还在学」。
"""
from __future__ import annotations

from typing import Any

from 工具包.异常记录 import 记录当前异常


def 还在学(数据库: Any) -> str:
    """还有什么没试出来，写一句；空的＝学够了。"""
    from 模块.学习 import 战斗学习, 技能学习, 配兵探索

    try:
        学 = 配兵探索.检查待学习探索(数据库)
        if 学.get("需要学习"):
            return str(学.get("摘要") or "还有阵容没试完")
        心得 = [条 for 条 in 战斗学习.读心得()["现在"].values() if isinstance(条, dict)]
        if not 心得:
            return "怎么下兵还没有结论"
        在试 = [str(条.get("话") or "") for 条 in 心得 if 条.get("结论") == "在试"]
        if 在试:
            return f"「{在试[0]}」还说不准"
        for 世界 in ("主世界", "夜世界"):
            if not 技能学习.试够了(数据库, 世界):
                return f"{世界}的技能什么时候放还在比"
        return ""
    except Exception:
        记录当前异常()
        return "没读出来学到哪了"


__all__ = ["还在学"]
