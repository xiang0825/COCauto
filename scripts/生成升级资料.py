"""把 Goblins Farm 的公开数据精简成 资源/账号/研究英雄资料.json：兵种、法术、攻城器械、英雄、战宠每一级要多久、多少钱。

用法：python -I scripts/生成升级资料.py <clash-of-clans-data/data 目录> <coc.py 的 static_data.json>
- https://github.com/GoblinsFarm/clash-of-clans-data（CC BY 4.0），取 troops、spells、heroes、pets 四个文件；
- https://github.com/mathsman5133/coc.py 的 coc/static/static_data.json（MIT），只用来把英文名对到编号。
游戏大更新后重新下载生成。对不上名字的会打印出来。
"""
import json
import sys
from pathlib import Path

根 = Path(__file__).resolve().parents[1]
资源名 = {"Gold": "金币", "Elixir": "圣水", "Dark Elixir": "黑油"}
文件们 = {"troops": "troops", "spells": "spells", "heroes": "heroes", "pets": "pets"}
补名 = {"dragon duke": "飞龙公爵"}      # coc.py 还没收录的


def 生成(数据目录: Path, 静态: dict, 编号表: dict) -> tuple[dict, list[str]]:
    结果, 没对上, 版本 = {}, [], ""
    for 文件, 键 in 文件们.items():
        中文 = {
            项["name"].lower(): 编号表[str(项["_id"])]["名"]
            for 项 in 静态[键] if 项.get("village") != "builderBase" and str(项["_id"]) in 编号表
        }
        内容 = json.loads((数据目录 / f"{文件}.json").read_text(encoding="utf-8"))
        版本 = 内容["game_build"]
        for 项 in 内容["entries"]:
            名 = 中文.get(项["name"].lower()) or 补名.get(项["name"].lower())
            if not 名:
                没对上.append(项["name"])
                continue
            级表 = {}
            for 表 in 项["tables"]:
                for 行 in 表.get("records", []):
                    秒 = 行.get("research_time_seconds") or 行.get("upgrade_time_seconds")
                    价 = 行.get("research_cost") or 行.get("upgrade_cost") or {}
                    if 行.get("level") and 秒 and str(行["level"]) not in 级表:
                        级表[str(行["level"])] = [int(秒), int(价.get("amount") or 0), 资源名.get(价.get("resource"), "")]
            if 级表:
                结果[名] = 级表
    return {
        "来源": "Goblins Farm, Clash of Clans data，摘取并翻译研究、英雄、战宠的升级费用和时间",
        "来源链接": "https://github.com/GoblinsFarm/clash-of-clans-data",
        "许可": "CC BY 4.0",
        "游戏版本": 版本,
        "说明": "每一级：[秒数, 费用, 资源]",
        "资料": 结果,
    }, 没对上


if __name__ == "__main__":
    编号表 = json.loads((根 / "资源" / "账号" / "游戏编号.json").read_text(encoding="utf-8"))
    静态 = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    内容, 没对上 = 生成(Path(sys.argv[1]), 静态, 编号表)
    头 = {键: 值 for 键, 值 in 内容.items() if 键 != "资料"}
    行 = ",\n".join(f"  {json.dumps(名, ensure_ascii=False)}: {json.dumps(级, ensure_ascii=False, separators=(',', ':'))}"
                   for 名, 级 in 内容["资料"].items())
    目标 = 根 / "资源" / "账号" / "研究英雄资料.json"
    目标.write_text(json.dumps(头, ensure_ascii=False, indent=1)[:-2] + ',\n "资料": {\n' + 行 + "\n }\n}\n", encoding="utf-8")
    print(f"已写入 {len(内容['资料'])} 项：{目标}\n没对上名字：{'、'.join(没对上) or '无'}")
