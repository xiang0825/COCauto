import time

import pytest

from 应用.过夜早报 import 夜世界投放复盘, 生成过夜早报
from 数据库.任务数据库 import 任务数据库
from 数据库.日志统计归档 import 归档待清空日志


def 日志(星, 卡="4/4", 英雄=1, 方向=0):
    return f"夜世界战绩：本次 {星}★ 55%｜均星 1.5★；用完兵卡{卡}，英雄{英雄}，首卡方向{方向}；"


@pytest.mark.parametrize("文", [
    日志("待识别"), 日志(7), 日志(1, "5/4"), 日志(1, "0/0"),
    日志(1, 方向=5), "战斗结果：胜利", "夜世界战绩：本次 3★ 100%",
])
def test_无效和旧记录不推断部署(文):
    assert not 夜世界投放复盘([(0, 文)])


def test_分组不混入漏兵场次():
    结果 = 夜世界投放复盘(enumerate([
        日志(0, "1/4"), 日志(1, 英雄=0), 日志(1), 日志(6),
        日志(2, 方向=3), 日志(0, 方向="未知"),
    ]))
    assert 结果["部署样本"] == 6
    assert 结果["兵卡未用完"] == 结果["英雄未下场"] == 1
    assert 结果["投完仍低星"] == 2 and 结果["投完方向未知"] == 1
    assert 结果["首卡方向"] == {"左": {"场次": 2, "均星": 3.5}, "左下": {"场次": 1, "均星": 2}}


@pytest.mark.parametrize("清空", [True, False])
def test_跨次挂机归档与当前日志只计一次(tmp_path, 清空):
    位置 = tmp_path / "t.db"
    库 = 任务数据库(str(位置))
    现在 = time.time()
    sql = "INSERT INTO 任务日志 (机器人标志, 日志内容, 记录时间, 下次超时) VALUES ('test', ?, ?, 0)"
    with 库._获取连接() as conn:
        conn.execute(sql, (日志(1), 现在 - 400))
        归档待清空日志(conn, 999, 现在)
        if 清空:
            conn.execute("DELETE FROM 任务日志")
        conn.execute(sql, (日志(5), 现在 - 10))
        conn.commit()
    报 = 生成过夜早报(位置, 现在=现在)
    assert 报.夜世界["完成场次"] == 报.夜世界["部署样本"] == 2
    assert 报.夜世界["平均星数"] == 3
    assert "左 2 场均 3.0 星" in 报.生成Markdown()
