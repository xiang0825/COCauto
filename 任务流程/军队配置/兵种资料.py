"""旧导入路径，内容已搬到 模块/公共/兵种资料.py。两个路径是同一个模块对象，别在这里加代码。"""
import sys

from 模块.公共 import 兵种资料 as _实现

sys.modules[__name__] = _实现
