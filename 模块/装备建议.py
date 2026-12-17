"""普通、史诗装备矿石预算。每件独立试算，不作为点击授权。

费用表 https://www.clashhaven.com/clash-of-clans/equipment-calculator
交叉核对 https://gibiarena.com/en/clash-of-clans/tools/equipment-levels
"""
import re

from 模块 import 知识库, 账号接管

_资料 = {项.名称: 项 for 项 in 知识库.装备列表}
_蓝 = (0, 0, 120, 240, 400, 600, 840, 1120, 1440, 1800)
_金 = {9: 10, 12: 20, 15: 30, 18: 50, 21: 100, 24: 120, 27: 150}


def 费用(级, 史诗):
    蓝 = _蓝[级] if 级 < 10 else 900 + 100 * 级
    紫 = {3: 20, 6: 100, 9: 200, 12: 400}.get(级, 600 if 级 % 3 == 0 else 0)
    return 蓝, 紫, _金.get(级, 0) if 史诗 else 0


def 读取矿石(文字):
    """仅接收英雄装备页底部三栏各一组完整的当前值/上限。"""
    栏 = [[], [], []]
    for 文, (x, y) in 文字:
        if 250 <= x < 550 and 505 <= y <= 552:
            m = re.fullmatch(r"(\d+)/(\d+)", 文.replace(",", "").replace(" ", ""))
            if m and 0 <= int(m[1]) <= int(m[2]) and int(m[2]) > 0:
                栏[int((x-250)//100)].append(int(m[1]))
    if all(len(项) == 1 for 项 in 栏):
        return tuple(项[0] for 项 in 栏)


def 主力装备(档, 现在):
    return {知识库.程序名(名.split("(")[0]) for 王 in 账号接管._推荐出战编组(档, 现在)
            for 名 in 王["装备"]}


def 计算建议(档, 矿石, 现在):
    主力 = 主力装备(档, 现在)
    结果 = []
    for 项 in 档.某类("装备"):
        名 = 知识库.程序名(项.名称)
        资料 = _资料.get(名)
        if not 资料 or not 项.等级:
            continue
        上限 = min(项.上限 or 27, 27 if 资料.史诗 else 18)
        if 项.等级 >= 上限:
            continue
        下级 = 费用(项.等级+1, 资料.史诗)
        能升 = None
        if isinstance(矿石, (list, tuple)) and len(矿石) == 3 and all(type(x) is int and x >= 0 for x in 矿石):
            余额 = 矿石
            能升 = 0
            for 级 in range(项.等级+1, 上限+1):
                余额 = [a-b for a,b in zip(余额, 费用(级, 资料.史诗))]
                if min(余额) < 0:
                    break
                能升 += 1
        结果.append(dict(名称=项.名称, 英雄=资料.英雄, 主力=名 in 主力, 能升=能升,
                       等级=项.等级, 下级费用=下级, 加成=(项.等级+1)%3 == 0))
    return sorted(结果, key=lambda a: (a["能升"] == 0, not a["主力"], not a["加成"],
                                  a["下级费用"][2], a["等级"]))


def 建议文字(档, 矿石, 现在):
    列表 = 计算建议(档, 矿石, 现在)
    if not 列表:
        return ""
    项 = 列表[0]
    原因 = "推荐出战" if 项["主力"] else "备选"
    说明 = "矿石余额待识别" if 项["能升"] is None else f"按上次余额可升 {项['能升']} 级"
    蓝, 紫, 金 = 项["下级费用"]
    return (f"装备建议　{原因}的{项['英雄']} · {项['名称']} {项['等级']}级，"
            f"下级需蓝{蓝}、紫{紫}、金{金}，{说明}" + ("，下级为加成节点" if 项["加成"] else ""))
