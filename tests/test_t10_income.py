import json
import sqlite3
import sys

import pytest
from scripts.版本进账对比 import 对比, main


def 场次(i=0, 版本="rc297", 金币=500000):
    时 = i * 120 + 100
    return ({"时间": 时, "版本": 版本, "星数": 2, "战利品": {"金币": 4000000}},
            [(时 + 1, "战斗结果：胜利；星数：2；摧毁率：72%"),
             (时 + 5, f"本场资源净变化：金币 {金币:+d}，圣水 +400000，黑油 +4500")])


def test_按版本计算且排除报价():
    数据 = [场次(i, "rc297" if i < 40 else "rc302", 500000 if i < 40 else 700000) for i in range(80)]
    行 = 对比([x for x, _ in 数据], [文 for _, 日志 in 数据 for 文 in 日志])
    assert "40/40" in 行[0] and "+900000" in 行[0] and "+1100000" in 行[1]
    assert "+200000" in 行[2]


@pytest.mark.parametrize("类型", ["缺收益", "重复收益", "重复档案", "跨场", "星数不符", "超时", "读数离谱", "多个结算"])
def test_不可靠不计(类型):
    场, 日志 = 场次()
    档案 = [场]
    if 类型 == "缺收益":
        日志.pop()
    elif 类型 == "重复收益":
        日志.append((108, 日志[1][1]))
    elif 类型 == "重复档案":
        档案.append(场)
    elif 类型 == "跨场":
        日志[1] = (117, 日志[1][1])
        日志.append((115, 日志[0][1]))
    elif 类型 == "星数不符":
        场["星数"] = 3
    elif 类型 == "超时":
        日志[1] = (195, 日志[1][1])
    elif 类型 == "读数离谱":
        日志 = 场次(金币=9900000)[1]
    elif 类型 == "多个结算":
        日志.append((103, 日志[0][1]))
    行 = 对比(档案, 日志)
    assert "匹配 0/" in 行[0] and "样本不足" in 行[2]


def test_只读命令及归档重叠去重(tmp_path, monkeypatch, capsys):
    场, 日志 = 场次()
    (tmp_path / "战斗档案.jsonl").write_text(json.dumps(场), encoding="utf8")
    路径 = tmp_path / "test.db"
    conn = sqlite3.connect(路径)
    with conn:
        conn.execute("CREATE TABLE 任务日志(记录ID INTEGER PRIMARY KEY,记录时间 REAL,日志内容 TEXT)")
        conn.executemany("INSERT INTO 任务日志(记录时间,日志内容) VALUES (?,?)", 日志 * 2)
    conn.close()
    原 = 路径.read_bytes()
    monkeypatch.setattr(sys, "argv", ["统计", str(tmp_path), str(路径)])
    main()
    assert "匹配 1/1" in capsys.readouterr().out
    assert 路径.read_bytes() == 原
