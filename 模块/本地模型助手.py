"""本地 AI 模型辅助大脑（兼容 LM Studio / Ollama / vLLM 等 OpenAI 协议）。

设计原则：
1. 默认关闭；服务未启动、超时或返回异常时 100% 无感退回纯本地规则，绝不阻塞或崩溃挂机。
2. 所有模型给出的点击/操作建议必须先过本地硬性安全护栏：
   - 严禁宝石、商店、真钱、购买、立即完成、放弃、退部落、发起突袭；
   - 视觉坐标必须落在安全画面区域，且周边 OCR 不能含任何危险词；
   - 宏观参谋/按钮匹配只能从本地白名单候选中选择，绝不信任自由发挥。
3. 自带请求节流与失败退避（服务离线时退避 5 分钟，不反复空撞端口）。
"""
from __future__ import annotations

import base64
import json
import re
import threading
import time
import urllib.error
import urllib.request
from typing import Any

import cv2
import numpy as np

from 工具包.异常记录 import 记录当前异常

默认本地地址 = "http://127.0.0.1:1234/v1"
Ollama默认地址 = "http://127.0.0.1:11434/v1"

# 永久红线危险词：无论模型说什么，命中一律一票否决
硬红线危险词 = (
    "宝石", "寶石", "gem", "gems",
    "商店", "购买", "購買", "buy", "shop", "store", "充值", "礼包", "禮包",
    "黄金令牌", "黃金令牌", "通行证", "通行證", "pass", "特惠", "特價",
    "立即完成", "立即", "跳过", "跳過", "解锁", "解鎖",
    "发起突袭", "發起突襲", "退出部落", "离开部落", "踢出",
    "¥", "￥", "$", "usd", "rmb", "元", "hk$", "nt$",
)

# 屏幕绝对禁点 HUD 区域（800x600 坐标）：右侧商店按钮、右上宝石+号、左下设置/聊天危险边
_禁点区域800 = (
    (695, 255, 800, 385),  # 右侧「商店」入口
    (630, 85, 800, 165),   # 右上角宝石栏与绿色「+」号
)

_锁 = threading.RLock()
_离线退避截止: dict[str, float] = {}
_模型缓存: dict[str, tuple[float, str]] = {}
_最近视觉救场时间: float = 0.0
_最近参谋时间: float = 0.0


def 规范服务地址(地址: str | None) -> str:
    文本 = str(地址 or "").strip().rstrip("/")
    if not 文本:
        return 默认本地地址
    if not re.match(r"^https?://", 文本, re.I):
        文本 = "http://" + 文本
    if not 文本.endswith("/v1"):
        文本 = 文本 + "/v1"
    return 文本


def 从设置读取配置(设置: Any) -> dict[str, Any]:
    """从 玩家设置 对象安全提取本地模型配置。"""
    if 设置 is None:
        return {"启用": False}
    启用 = bool(getattr(设置, "是否启用本地模型辅助", False))
    地址 = 规范服务地址(getattr(设置, "本地模型服务地址", 默认本地地址))
    模型 = str(getattr(设置, "本地模型名称", "") or "").strip()
    密钥 = str(getattr(设置, "本地模型API密钥", "") or "").strip()
    try:
        超时秒 = max(5, min(120, int(getattr(设置, "本地模型超时秒", 40) or 40)))
    except (TypeError, ValueError):
        超时秒 = 40
    return {
        "启用": 启用,
        "地址": 地址,
        "模型": 模型,
        "密钥": 密钥,
        "超时秒": 超时秒,
        "视觉救场": bool(getattr(设置, "本地模型视觉救场", True)),
        "托管参谋": bool(getattr(设置, "本地模型托管参谋", True)),
    }


def _含红线词(文本: Any, *, 忽略否定声明: bool = False) -> str | None:
    低 = str(文本 or "").replace(" ", "").lower()
    if not 低:
        return None
    if 忽略否定声明:
        # 模型常在安全理由里写「不涉及任何宝石或货币消耗」「不花宝石」，去掉这类明确否定声明再做校验；
        # 真正坐标与周边 OCR 校验仍严格走 忽略否定声明=False，绝不放松！
        低 = re.sub(r"(?:不涉及|未涉及|不含|没有|无|不消耗|不花费|不碰|绝不点|避开|远离|无关)[^，。；,.;]{0,16}", "", 低)
    for 词 in 硬红线危险词:
        if 词 in 低:
            return 词
    return None


def _请求JSON(
    完整URL: str,
    *,
    payload: dict | None = None,
    密钥: str = "",
    超时秒: float = 15.0,
) -> dict[str, Any]:
    头 = {"Content-Type": "application/json", "Accept": "application/json"}
    if 密钥:
        头["Authorization"] = f"Bearer {密钥}"
    数据 = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(完整URL, data=数据, headers=头, method=("POST" if payload is not None else "GET"))
    with urllib.request.urlopen(req, timeout=float(超时秒)) as resp:
        原始 = resp.read().decode("utf-8", errors="replace")
    return json.loads(原始)


def 提取JSON对象(文本: str | None) -> dict[str, Any] | None:
    """兼容思维链 <think>...</think> 和 ```json``` 代码块，提取首个合法 JSON 对象。"""
    if not 文本:
        return None
    清理 = re.sub(r"<think>.*?</think>", "", str(文本), flags=re.S | re.I).strip()
    块 = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", 清理, flags=re.S | re.I)
    候选们 = [块.group(1)] if 块 else []
    起 = 清理.find("{")
    止 = 清理.rfind("}")
    if 起 != -1 and 止 > 起:
        候选们.append(清理[起:止 + 1])
    for 串 in 候选们:
        try:
            对象 = json.loads(串)
            if isinstance(对象, dict):
                return 对象
        except Exception:
            continue
    return None


def 探测本地模型服务(
    服务地址: str | None = None,
    *,
    api密钥: str = "",
    超时秒: float = 6.0,
) -> dict[str, Any]:
    """探测本地 OpenAI 兼容服务（LM Studio / Ollama 等）并列出可用模型。"""
    地址 = 规范服务地址(服务地址)
    t0 = time.monotonic()
    try:
        响应 = _请求JSON(f"{地址}/models", 密钥=api密钥, 超时秒=超时秒)
        原始表 = 响应.get("data") if isinstance(响应, dict) else None
        模型列表 = [
            str(项.get("id") or "").strip()
            for 项 in (原始表 or [])
            if isinstance(项, dict) and str(项.get("id") or "").strip()
        ]
        # 过滤纯 embedding 模型，优先排聊天/视觉模型
        非向量 = [m for m in 模型列表 if "embed" not in m.lower()]
        推荐 = 非向量[0] if 非向量 else (模型列表[0] if 模型列表 else "")
        耗时 = round(time.monotonic() - t0, 2)
        with _锁:
            _离线退避截止.pop(地址, None)
            if 推荐:
                _模型缓存[地址] = (time.monotonic(), 推荐)
        if 模型列表:
            return {
                "可用": True,
                "地址": 地址,
                "模型列表": 模型列表,
                "推荐模型": 推荐,
                "耗时秒": 耗时,
                "说明": f"连接成功（{耗时:.2f}s），发现 {len(模型列表)} 个模型；推荐：{推荐}",
            }
        return {
            "可用": True,
            "地址": 地址,
            "模型列表": [],
            "推荐模型": "",
            "耗时秒": 耗时,
            "说明": f"服务在线（{耗时:.2f}s），但尚未加载任何模型，请先在 LM Studio / Ollama 中加载模型",
        }
    except Exception as 异常:
        耗时 = round(time.monotonic() - t0, 2)
        return {
            "可用": False,
            "地址": 地址,
            "模型列表": [],
            "推荐模型": "",
            "耗时秒": 耗时,
            "说明": f"连接失败（{地址}）：{异常}",
        }


def _解析可用模型名(地址: str, 指定模型: str, 密钥: str, 超时秒: float) -> str | None:
    if 指定模型:
        return 指定模型
    现在 = time.monotonic()
    with _锁:
        缓存 = _模型缓存.get(地址)
        if 缓存 and (现在 - 缓存[0]) <= 300.0 and 缓存[1]:
            return 缓存[1]
    探测 = 探测本地模型服务(地址, api密钥=密钥, 超时秒=min(5.0, 超时秒))
    return str(探测.get("推荐模型") or "") or None


def _检查离线退避(地址: str) -> bool:
    with _锁:
        截止 = _离线退避截止.get(地址, 0.0)
    return time.monotonic() < 截止


def _标记离线退避(地址: str, 秒: float = 300.0) -> None:
    with _锁:
        _离线退避截止[地址] = time.monotonic() + max(10.0, float(秒))


def 重置运行状态() -> None:
    """仅供测试重置节流与离线缓存。"""
    global _最近视觉救场时间, _最近参谋时间
    with _锁:
        _离线退避截止.clear()
        _模型缓存.clear()
        _最近视觉救场时间 = 0.0
        _最近参谋时间 = 0.0


def 调用聊天补全(
    配置: dict[str, Any],
    消息列表: list[dict[str, Any]],
    *,
    最大token: int = 320,
) -> dict[str, Any] | None:
    """调用本地 OpenAI 兼容 /chat/completions；失败返回 None 且写入离线退避。"""
    if not 配置 or not 配置.get("启用"):
        return None
    地址 = 规范服务地址(配置.get("地址"))
    if _检查离线退避(地址):
        return None
    超时秒 = float(配置.get("超时秒", 25) or 25)
    密钥 = str(配置.get("密钥") or "")
    模型名 = _解析可用模型名(地址, str(配置.get("模型") or "").strip(), 密钥, 超时秒)
    if not 模型名:
        _标记离线退避(地址, 180.0)
        return None
    payload = {
        "model": 模型名,
        "messages": 消息列表,
        "temperature": 0.1,
        "max_tokens": int(最大token),
        # 2026-12-21 M1 实测：LM Studio 加载 qwen3.5-9b 等推理模型时，默认不关思考会耗时 26s+ 且
        # 耗尽 max_tokens 输出空 content；传 reasoning_effort="none" 后直降到 3.3s 且直出纯 JSON。
        # 若旧版 Ollama/兼容端不认该字段返回 HTTP 400，则自动去掉该字段回退重试一次。
        "reasoning_effort": "none",
    }
    try:
        try:
            响应 = _请求JSON(f"{地址}/chat/completions", payload=payload, 密钥=密钥, 超时秒=超时秒)
        except urllib.error.HTTPError as 异常:
            if 异常.code == 400 and "reasoning_effort" in payload:
                精简载荷 = {k: v for k, v in payload.items() if k != "reasoning_effort"}
                响应 = _请求JSON(f"{地址}/chat/completions", payload=精简载荷, 密钥=密钥, 超时秒=超时秒)
            else:
                raise
        选 = (响应.get("choices") or [{}])[0]
        消息 = 选.get("message") or {}
        内容 = str(消息.get("content") or "").strip()
        if not 内容 and 消息.get("reasoning_content"):
            # 某些推理模型不支持关思考且 max_tokens 偏紧时只写了 reasoning_content
            内容 = str(消息.get("reasoning_content") or "").strip()
        return {"模型": 模型名, "内容": 内容, "JSON": 提取JSON对象(内容)}
    except (urllib.error.URLError, TimeoutError, OSError):
        _标记离线退避(地址, 300.0)
        return None
    except Exception:
        记录当前异常()
        return None


def 校验模型点击安全(
    x: int,
    y: int,
    ocr项列表: list[tuple[str, tuple[int, int]]] | None = None,
) -> tuple[bool, str]:
    """硬红线护栏：校验模型建议的 800x600 点击坐标是否绝对安全。"""
    try:
        ix, iy = int(round(float(x))), int(round(float(y)))
    except (TypeError, ValueError):
        return False, "坐标非数字"
    if not (25 <= ix <= 792 and 12 <= iy <= 585):
        return False, f"坐标({ix},{iy})超出安全画面范围"
    for 左, 上, 右, 下 in _禁点区域800:
        if 左 <= ix <= 右 and 上 <= iy <= 下:
            return False, f"坐标({ix},{iy})落入商店/宝石禁点区"
    for 项 in ocr项列表 or []:
        try:
            文, 点 = 项[0], 项[1]
            ox, oy = float(点[0]), float(点[1])
        except (TypeError, ValueError, IndexError):
            continue
        if abs(ox - ix) <= 75 and abs(oy - iy) <= 35:
            命中 = _含红线词(文)
            if 命中:
                return False, f"坐标({ix},{iy})附近文字「{文}」命中红线词「{命中}」"
    return True, "通过红线校验"


def 语义匹配安全按钮(
    设置: Any,
    目标说明: str,
    ocr项列表: list[tuple[str, tuple[int, int]]],
) -> tuple[str, tuple[int, int]] | None:
    """当按钮文案改名时，从预先过滤掉红线词的 OCR 候选中请本地模型挑出对应按钮。"""
    配置 = 从设置读取配置(设置)
    if not 配置.get("启用") or not 配置.get("托管参谋"):
        return None
    安全候选: list[tuple[int, str, tuple[int, int]]] = []
    for 项 in ocr项列表 or []:
        try:
            文 = str(项[0] or "").strip()
            px, py = int(round(float(项[1][0]))), int(round(float(项[1][1])))
        except (TypeError, ValueError, IndexError):
            continue
        if not 文 or _含红线词(文):
            continue
        安全, _ = 校验模型点击安全(px, py, ocr项列表)
        if 安全:
            安全候选.append((len(安全候选), 文, (px, py)))
    if not 安全候选:
        return None
    列表文 = "\n".join(f"{idx}: 「{文}」@({pt[0]},{pt[1]})" for idx, 文, pt in 安全候选[:16])
    结果 = 调用聊天补全(
        配置,
        [
            {"role": "system", "content": "你是部落冲突UI文案助手。严格只输出JSON：{\"index\":整数或null,\"reason\":\"简短理由\"}。禁止猜测不存在的编号。"},
            {"role": "user", "content": f"目标按钮：{目标说明}\n当前可见安全候选列表：\n{列表文}\n请选出最匹配目标的编号，没有匹配则返回 null。"},
        ],
        最大token=180,
    )
    if not 结果 or not isinstance(结果.get("JSON"), dict):
        return None
    idx = 结果["JSON"].get("index")
    if isinstance(idx, int) and 0 <= idx < len(安全候选):
        _, 文, 点 = 安全候选[idx]
        return 文, 点
    return None


def 分析未知画面安全建议(
    设置: Any,
    图像: np.ndarray | None,
    ocr项列表: list[tuple[str, tuple[int, int]]] | None = None,
    *,
    当前说明: str = "",
    最小间隔秒: float = 45.0,
) -> dict[str, Any] | None:
    """安全待命/未知弹窗视觉救场：返回经本地红线复核的安全动作建议（或 None）。"""
    global _最近视觉救场时间
    配置 = 从设置读取配置(设置)
    if not 配置.get("启用") or not 配置.get("视觉救场") or 图像 is None:
        return None
    现在 = time.monotonic()
    with _锁:
        if 现在 - _最近视觉救场时间 < max(5.0, float(最小间隔秒)):
            return None
        _最近视觉救场时间 = 现在
    try:
        缩放图 = cv2.resize(图像, (640, 480), interpolation=cv2.INTER_AREA)
        成功, 编码 = cv2.imencode(".jpg", 缩放图, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
        if not 成功:
            return None
        b64 = base64.b64encode(编码.tobytes()).decode("ascii")
    except Exception:
        记录当前异常()
        return None

    ocr预览 = "、".join(f"{文}({int(pt[0])},{int(pt[1])})" for 文, pt in (ocr项列表 or [])[:18])
    提示 = (
        f"当前状态：{当前说明 or '未知画面待命'}\n"
        f"画面OCR文字(800x600坐标)：{ocr预览 or '无'}\n"
        "请判断这是什么界面，并给出最安全的恢复主页动作。\n"
        "严格禁止点击任何宝石、商店、充值、购买、礼包、通行证、立即完成、放弃按钮！\n"
        "若无法确认安全，请输出 action=\"wait\"。\n"
        "只输出严格JSON：{\"scene\":\"简述\",\"action\":\"close|tap|wait\",\"x\":0,\"y\":0,\"involves_gem_or_money\":false,\"reason\":\"原因\"}"
    )
    结果 = 调用聊天补全(
        配置,
        [
            {"role": "system", "content": "你是部落冲突800x600游戏安全恢复助手。只输出严格JSON。坐标按800x600返回。"},
            {"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                {"type": "text", "text": 提示},
            ]},
        ],
        最大token=320,
    )
    数据 = 结果.get("JSON") if isinstance(结果, dict) else None
    if not isinstance(数据, dict):
        return None
    动作 = str(数据.get("action") or "wait").strip().lower()
    涉及付费 = bool(数据.get("involves_gem_or_money", False))
    原因 = str(数据.get("reason") or "")
    场景 = str(数据.get("scene") or "未知界面")
    if 涉及付费 or _含红线词(原因, 忽略否定声明=True) or _含红线词(场景, 忽略否定声明=True):
        return {"允许执行": False, "动作": "wait", "场景": 场景, "原因": f"红线拦截：{原因}"}
    if 动作 not in ("close", "tap"):
        return {"允许执行": False, "动作": "wait", "场景": 场景, "原因": 原因 or "模型建议保守等待"}
    x, y = 数据.get("x"), 数据.get("y")
    安全, 校验说明 = 校验模型点击安全(x, y, ocr项列表)
    if not 安全:
        return {"允许执行": False, "动作": "wait", "场景": 场景, "原因": f"本地红线否决：{校验说明}"}
    return {
        "允许执行": True,
        "动作": 动作,
        "坐标": (int(round(float(x))), int(round(float(y)))),
        "场景": 场景,
        "原因": 原因,
        "模型": 结果.get("模型", ""),
    }


def 宏观托管参谋(
    设置: Any,
    局势摘要: dict[str, Any],
    候选动作: list[str],
    *,
    最小间隔秒: float = 1800.0,
) -> dict[str, Any] | None:
    """每 30 分钟最多调用一次纯文本模型，给出宏观优先级微调建议（只从候选动作白名单选择）。"""
    global _最近参谋时间
    配置 = 从设置读取配置(设置)
    if not 配置.get("启用") or not 配置.get("托管参谋") or not 候选动作:
        return None
    现在 = time.monotonic()
    with _锁:
        if 现在 - _最近参谋时间 < max(60.0, float(最小间隔秒)):
            return None
        _最近参谋时间 = 现在
    候选表 = [str(x) for x in 候选动作 if str(x)]
    提示 = (
        f"当前账号实时状态：{json.dumps(局势摘要, ensure_ascii=False)}\n"
        f"可选动作白名单：{json.dumps(候选表, ensure_ascii=False)}\n"
        "请结合资源缺口、工人空闲与完工时间，从白名单中选出最值得最先执行的一项，并说明优先攒哪种资源(金币/圣水/黑油/均衡)。\n"
        "只输出严格JSON：{\"prefer_action\":\"白名单中一项\",\"loot_focus\":\"金币|圣水|黑油|均衡\",\"reason\":\"20字内理由\"}"
    )
    结果 = 调用聊天补全(
        配置,
        [
            {"role": "system", "content": "你是部落冲突24小时托管策略参谋，严禁建议花宝石。只输出严格JSON。"},
            {"role": "user", "content": 提示},
        ],
        最大token=220,
    )
    数据 = 结果.get("JSON") if isinstance(结果, dict) else None
    if not isinstance(数据, dict):
        return None
    偏好 = str(数据.get("prefer_action") or "").strip()
    if 偏好 not in 候选表:
        return None
    焦点 = str(数据.get("loot_focus") or "均衡").strip()
    if 焦点 not in ("金币", "圣水", "黑油", "均衡"):
        焦点 = "均衡"
    return {
        "优先动作": 偏好,
        "资源焦点": 焦点,
        "理由": str(数据.get("reason") or "")[:80],
        "模型": 结果.get("模型", ""),
    }
