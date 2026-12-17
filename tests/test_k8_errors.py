import logging
from concurrent.futures import ThreadPoolExecutor

from 工具包 import 异常记录


def test_并发同错只记一次且不带原文(monkeypatch,caplog):
    时刻 = [1000]
    monkeypatch.setattr(异常记录,"_时钟",lambda:时刻[0])
    monkeypatch.setattr(异常记录,"_上次",{})
    def 读取设置(_):
        try:
            raise ValueError("玩家姓名和私密路径")
        except Exception:
            异常记录.记录当前异常()
            return False
    with ThreadPoolExecutor(max_workers=8) as 池:
        assert not any(池.map(读取设置,range(300)))
    时刻[0]+=599
    读取设置(1)
    assert len(caplog.records)==1
    时刻[0]+=1
    读取设置(1)
    assert len(caplog.records)==2
    assert "读取设置" in caplog.text and "ValueError" in caplog.text and "私密" not in caplog.text


def test_日志失败不覆盖原错误(monkeypatch):
    def 坏日志(*args,**kwargs):
        raise RuntimeError("写日志失败")
    monkeypatch.setattr(logging.Logger,"warning",坏日志)
    try:
        raise OSError("模拟保存失败")
    except OSError as e:
        异常记录.记录当前异常()
        assert str(e)=="模拟保存失败"


def test_已有流程回退不变(caplog):
    from 任务流程.上下文_升级弹窗 import 升级弹窗Mixin
    assert 升级弹窗Mixin()._当前画面是英雄升级详情(None) is False
    assert "_当前画面是英雄升级详情" in caplog.text and "AttributeError" in caplog.text
