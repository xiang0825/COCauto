"""打包验收必须来自本次程序，且包含真实的窗口启停和临时库验证。"""
import pytest

from scripts.verify_offline_package import 必需项, 检查报告


def _报告():
    return "\n".join(["frozen=True exe=test",
                      *(f"[通过] {项}（0.1s）：rc238 · 78b2da95" for 项 in 必需项),
                      "自检结束：全部通过"])


def test_完整报告通过():
    检查报告(_报告(), "rc238 · 78b2da95")


@pytest.mark.parametrize("原,新", [
    ("frozen=True", "frozen=False"), ("rc238 · 78b2da95", "rc237"),
    ("78b2da95", "78b2da96"), ("主窗启停", "界面"), ("临时库升级", "旧版跳过"), ("[通过]", "[失败]"),
    ("自检结束：全部通过", ""),
])
def test_不接受旧版或不完整报告(原, 新):
    with pytest.raises(ValueError):
        检查报告(_报告().replace(原, 新), "rc238 · 78b2da95")
