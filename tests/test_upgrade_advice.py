"""升级建议与账号模式：大号权限不变，建议顺序合理，低本能一路升上去不会卡死。"""
import json
from pathlib import Path
from types import SimpleNamespace

from 模块 import 升级建议, 知识库, 账号档案, 账号模式

导出 = (Path(__file__).parent / "fixtures" / "account" / "village.json").read_text(encoding="utf-8")


def test_大号真实档案的建议():
    档 = 账号档案.解析(导出)
    全部 = 升级建议.生成(档, 档.时间)
    assert 全部["工人"][0].名称 in 升级建议.进攻建筑
    王 = [项.名称 for 项 in 全部["工人"] if "王越高" in 项.原因]
    assert 王 == ["野蛮人之王", "飞龙公爵", "飞盾战神"]  # 19 本飞盾战神能到 60 级（rc356 等级表补到 19 本）；其他王在升级
    assert {项.名称 for 项 in 全部["实验室"][:2]} == {"雷电飞龙", "飞龙"}
    行 = 升级建议.现在可以做(档, 现在=档.时间)
    assert 行[0].count("→") == 2 and 行[-1] == "以上只是建议，程序不会替你点。"      # 2 个空闲工人
    assert not any(文.startswith(("实验室", "战宠小屋")) for 文 in 行)      # 都在忙


def test_两种账号权限():
    大, 新 = 账号模式.大号, 账号模式.新手号
    for 设置 in (SimpleNamespace(), SimpleNamespace(账号模式="新手"), SimpleNamespace(账号模式=None)):
        assert 账号模式.当前模式(设置) == 大
    assert 账号模式.当前模式(SimpleNamespace(账号模式="新手号")) == 新
    assert not 账号模式.可以派工人(大) and not 账号模式.可以升王(大) and not 账号模式.可以花宝石(大, "买工人小屋")
    assert 账号模式.可以派工人(新) and 账号模式.可以花宝石(新, "买工人小屋") and not 账号模式.可以花宝石(新, "加速")
    assert not 账号模式.可以花真钱(大) and not 账号模式.可以花真钱(新)


def test_从3本一路照建议升_不会卡死():
    """假账号：每次照第一条建议升一级，应能一直升到知识库最高本。"""
    数据 = {"tag": "#A", "timestamp": 1000, "buildings": [
        {"data": 编号, "lvl": 1} for 编号 in (1000000, 1000002, 1000004, 1000006, 1000007, 1000009, 1000012, 1000014)
    ] + [{"data": 1000015, "lvl": 1, "cnt": 2}, {"data": 1000001, "lvl": 3}], "heroes": [{"data": 28000000, "lvl": 1}]}
    名到编号 = {值["名"]: 键 for 键, 值 in 账号档案.编号表().items() if 值["类"] in ("建筑", "英雄") and 值["村"] == "主世界"}
    本序列 = [3]
    for _ in range(1200):
        档 = 账号档案.解析(json.dumps(数据))
        建议们 = 升级建议.生成(档, 1000)["工人"]
        if not 建议们:
            break
        编号 = 名到编号[建议们[0].名称]
        项 = next(项 for 键 in ("buildings", "heroes") for 项 in 数据[键] if 项["data"] == 编号 and 项["lvl"] == 建议们[0].现等级)
        项["lvl"] += 1
        if 编号 == 1000001:
            本序列.append(项["lvl"])
    assert 本序列 == list(range(3, 知识库.最高大本营 + 1))


def test_提醒文字太旧不提醒():
    档 = 账号档案.解析(导出)
    assert "2/6 个工人空着" in 账号档案.提醒文字(档, 档.时间 + 60)
    assert 账号档案.提醒文字(档, 档.时间 + 25 * 3600) == "" and 账号档案.提醒文字(None) == ""


def test_官方名对得上静态数据():
    官方 = {值["名"] for 值 in 账号档案.编号表().values()}
    assert set(知识库.官方名.values()) <= 官方
    assert 知识库.程序名("雷电飞龙") == "雷龙" and 知识库.程序名("野蛮人") == "野蛮人"
    assert all(知识库._找(名) for 名 in 知识库.官方名)
    assert all(队.人口 <= 知识库.人口合计(队.成员) for 队 in 知识库.小队)      # 小队比单独带省人口
