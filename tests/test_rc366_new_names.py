"""官网新出的兵、机器、法术：在升级菜单里看到时要知道是研究项，不能当成建筑去点。"""
import pytest

from 任务流程.建筑升级.寻找建筑 import 寻找建筑
from 模块 import 知识库


@pytest.mark.parametrize("名", ["空中战车", "空中戰車", "废墟女巫", "愤怒法术", "英勇法术", "英勇法術"])
def test_新出的研究项不当建筑(名):
    assert 寻找建筑._明确非普通建筑(名)


@pytest.mark.parametrize("名", ["空气炮", "箭塔", "空中炸弹发射器", "建筑工人小屋"])
def test_真建筑不受影响(名):
    assert not 寻找建筑._明确非普通建筑(名)


def test_已核对的中文名不再挂在待核实里():
    清单 = "\n".join(知识库.待核实清单())
    assert "废墟女巫" not in 清单 and "愤怒法术" not in 清单
    assert "英勇法术" in 清单 and "贪婪渡鸦" in 清单       # 前者只有繁体页，后者能力没查到
