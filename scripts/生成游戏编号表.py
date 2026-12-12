"""把 coc.py（MIT）的静态数据精简成 资源/账号/游戏编号.json。

用法：python scripts/生成游戏编号表.py static_data.json translations.json
两个文件在 https://github.com/mathsman5133/coc.py 的 coc/static/。游戏大更新后重新下载生成。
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
# 静态数据还没收录的新内容；名称在游戏里亲眼看过（2026-12-12）。
# 19 本新增等级：静态数据只到 18 本，这几个是 2026-12-12 在“请求增援”窗口里看到的满级。
补充满级 = {4000059: 10, 4000005: 14, 26000000: 14, 26000005: 8}
补充 = {1000105: ("守卫神殿", "建筑"), 28000007: ("飞龙公爵", "英雄")}


def 生成(静态: dict, 翻译: dict) -> dict:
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
    for 编号, 满级 in 补充满级.items():
        级表 = 结果[str(编号)]["级"]
        级表 += [19] * (满级 - len(级表))
    for 编号, (名, 类) in 补充.items():
        结果.setdefault(str(编号), {"名": 名, "类": 类, "村": "主世界", "资源": "", "级": []})
    return 结果


if __name__ == "__main__":
    静态, 翻译 = (json.loads(Path(p).read_text(encoding="utf-8")) for p in sys.argv[1:3])
    表 = 生成(静态, 翻译)
    行 = ",\n".join(f"{json.dumps(键)}: {json.dumps(值, ensure_ascii=False, separators=(',', ':'))}" for 键, 值 in 表.items())
    目标 = Path(__file__).resolve().parents[1] / "资源" / "账号" / "游戏编号.json"
    目标.write_text("{\n" + 行 + "\n}\n", encoding="utf-8")
    print(f"已写入 {len(表)} 项：{目标}")
