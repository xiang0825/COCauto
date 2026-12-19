from 模块 import 任务时序
from 模块.账号档案 import 档案,条目


def test_托管只在主世界双满且工人全忙才延长():
    资源=dict(金币=1000,圣水=1000,识别成功=True,储罐参考上限=dict(金币=1000,圣水=1000))
    工人=dict(空闲工人=0,工人总数=5,更新时间=900)
    def 批(钱=资源,人=工人):
        return 任务时序.夜世界批次上限(钱,人,现在=1000,常规=4,硬上限=15)
    assert 批()==8
    assert 批(dict(资源,圣水=100))==4
    assert 批(dict(资源,识别成功=False))==4
    assert 批(dict(资源,金币进度条占比=.35))==4
    assert 批(人=dict(工人,空闲工人=1))==4
    assert 批(人=dict(工人,更新时间=0))==4
    assert 批(钱=None)==4


def test_两小时内能多一位英雄就等但不能耽误重置():
    a=档案("",1000,16,8,[条目(i,str(i),"英雄","主世界",9,完成时间=t) for i,t in enumerate([None,None,8200,9700])])
    assert 任务时序.等待英雄秒(a,1000,18000)==7200
    assert not 任务时序.等待英雄秒(a,1000,8100)
    assert not 任务时序.等待英雄秒(a,10000,18000)
