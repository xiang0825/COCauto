"""把 coc.py（MIT）的静态数据精简成 资源/账号/游戏编号.json，每一级要几本用 Goblins Farm 的公开数据补新。

用法：python -I scripts/生成游戏编号表.py static_data.json translations.json <clash-of-clans-data/data 目录>
前两个在 https://github.com/mathsman5133/coc.py 的 coc/static/；最后一个是
https://github.com/GoblinsFarm/clash-of-clans-data（CC BY 4.0）。游戏大更新后重新下载生成。
coc.py 更新慢：2026-12-23 只到 18 本，有 118 样少了等级（主号 19 本的进度一直算高）；Goblins Farm 已到 19 本，
最高等级跟 Clash-of-Clans-Datamine 2026-11-16 那份 19 本更新报告逐项对过，全部一样。
每项：编号 → {名, 类, 村, 资源, 级: [1 级需要几本, 2 级需要几本, …]}。
不收费用和时间：静态数据比游戏现价旧（2026-12-12 迫击炮 1300 万对 850 万）。
"""
import json
import sys
from pathlib import Path

类别 = {"buildings": "建筑", "traps": "陷阱", "troops": "兵种", "spells": "法术", "heroes": "英雄",
        "pets": "战宠", "equipment": "装备", "helpers": "帮手", "guardians": "守卫"}
资源名 = {"Gold": "金币", "Elixir": "圣水", "Dark Elixir": "黑油", "Gems": "宝石",
          "Builder Gold": "建筑大师金币", "Builder Elixir": "建筑大师圣水"}
# 静态数据还没收录的新内容；名称在游戏里亲眼看过（2026-12-12；两座新塔 12-23 按升级剩余时间对上编号）。
补充 = {1000105: ("守卫神殿", "建筑", ""), 1000106: ("小队训练营", "建筑", "圣水"), 1000107: ("尖刺塔", "建筑", "黑油"),
      1000108: ("烟花炮手塔", "建筑", "金币"), 28000007: ("飞龙公爵", "英雄", "")}


补编号 = {"dragon duke": 28000007, "guardian shrine": 1000105, "squad barracks": 1000106,
       "spiky tower": 1000107, "firecracker tower": 1000108}
不补 = {"town hall"}                  # 那边大本营只列武器等级


def 每级几本(数据目录: Path) -> dict[tuple[str, str], list[int]]:
    """{(类, 英文名小写): [1 级需要几本, …]}；中间缺一级的不要。"""
    结果 = {}
    for 类 in ("troops", "spells", "heroes", "pets", "buildings", "traps"):
        for 项 in json.loads((数据目录 / f"{类}.json").read_text(encoding="utf-8"))["entries"]:
            级 = {}
            for 表 in 项["tables"]:
                for 行 in 表.get("records", []):
                    if 行.get("level") and 行.get("town_hall") is not None:
                        级.setdefault(int(行["level"]), int(行["town_hall"]))
            名 = 项["name"].lower()
            if 级 and 名 not in 不补 and set(级) == set(range(1, max(级) + 1)):
                结果[类, 名] = [级[几] for 几 in range(1, max(级) + 1)]
    return 结果


def 补新等级(结果: dict, 静态: dict, 几本: dict) -> list[str]:
    """用新数据换掉旧的等级表，返回对不上编号的名字。"""
    编号们 = {
        (类, 项["name"].lower()): 项["_id"] for 类 in ("troops", "spells", "heroes", "pets", "buildings", "traps")
        for 项 in 静态[类] if 项.get("village") != "builderBase"
    }
    没对上 = []
    for (类, 名), 级 in 几本.items():
        项 = 结果.get(str(编号们.get((类, 名)) or 补编号.get(名)))
        if 项 is None:
            没对上.append(名)
        elif len(级) >= len(项["级"]):
            项["级"] = 级
    结果["1000001"]["级"] = [0, *range(1, max(max(级) for 级 in 几本.values()))]
    return 没对上


def 生成(静态: dict, 翻译: dict, 几本: dict | None = None) -> tuple[dict, list[str]]:
    结果 = {}
    for 键, 类 in 类别.items():
        for 项 in 静态[键]:
            文 = 翻译.get((项.get("TID") or {}).get("name"), {})
            级表 = [级.get("required_townhall") or 0 for 级 in 项.get("levels") or []]
            结果[str(项["_id"])] = {
                "名": 文.get("CN") or 项["name"], "类": 类,
                "村": "夜世界" if 项.get("village") == "builderBase" else "主世界",
                "资源": 资源名.get(项.get("upgrade_resource"), ""), "级": 级表,
            }
    for 编号, (名, 类, 资源) in 补充.items():
        结果.setdefault(str(编号), {"名": 名, "类": 类, "村": "主世界", "资源": 资源, "级": []})
    return 结果, 补新等级(结果, 静态, 几本) if 几本 else []


if __name__ == "__main__":
    静态, 翻译 = (json.loads(Path(p).read_text(encoding="utf-8")) for p in sys.argv[1:3])
    表, 没对上 = 生成(静态, 翻译, 每级几本(Path(sys.argv[3])))
    行 = ",\n".join(f"{json.dumps(键)}: {json.dumps(值, ensure_ascii=False, separators=(',', ':'))}" for 键, 值 in 表.items())
    目标 = Path(__file__).resolve().parents[1] / "资源" / "账号" / "游戏编号.json"
    目标.write_text("{\n" + 行 + "\n}\n", encoding="utf-8")
    print(f"已写入 {len(表)} 项：{目标}\n没对上编号：{'、'.join(没对上) or '无'}")
