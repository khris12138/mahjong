#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
OpenAI Vision API 驱动的麻将牌面识别。

完全独立于 mahjong_vision.py（不依赖 OpenCV 或模板匹配）。
使用 OpenAI 兼容的 Vision API（支持 GPT-4o / Codex 等模型）。

需要 openai Python SDK 和 API key。
"""

import base64
import json
import os
import re
from pathlib import Path
from typing import Optional


# ── 34 种合法牌代码 ────────────────────────────────────────────────────────────
VALID_TILE_CODES: set = set()
for _suit in ("m", "p", "s"):
    for _num in range(1, 10):
        VALID_TILE_CODES.add(f"{_num}{_suit}")
for _num in range(1, 5):
    VALID_TILE_CODES.add(f"a{_num}")
for _num in range(1, 4):
    VALID_TILE_CODES.add(f"b{_num}")

# 牌代码 → 中文名（与 mahjong_vision.py 保持一致）
_TILE_CODE_TO_NAME: dict = {}
for _suit, _prefix, _cn in [("m", 0, "万"), ("p", 9, "筒"), ("s", 18, "索")]:
    for _num in range(1, 10):
        _TILE_CODE_TO_NAME[f"{_num}{_suit}"] = f"{_num}{_cn}"
_HONOR_MAP = {"a1": "东", "a2": "南", "a3": "西", "a4": "北", "b1": "白", "b2": "发", "b3": "中"}
_TILE_CODE_TO_NAME.update(_HONOR_MAP)

MAX_IMAGE_BYTES = 20 * 1024 * 1024  # 20 MB

# 默认 API 配置（可通过环境变量覆盖）
_DEFAULT_API_KEY = "sk-5b08e61370b439bb14da2640e9356f7a87d9b8bdef98bb5318c3d8c636988885"
_DEFAULT_BASE_URL = "https://clauqe.ai/v1"
_DEFAULT_MODEL = "gpt-4o"


class AIVisionError(Exception):
    """AI 识别相关错误。"""


# ── 辅助函数 ────────────────────────────────────────────────────────────────────

def _detect_media_type(data: bytes) -> str:
    """根据文件头检测图片 MIME 类型。"""
    if data[:4] == b"\x89PNG":
        return "image/png"
    if data[:2] == b"\xff\xd8":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    # 默认回退到 png
    return "image/png"


def _build_user_prompt() -> str:
    """构建发送给 AI 的识别提示。"""
    return """你是一个日本麻将牌面识别助手。请仔细观察这张横向排列的手牌截图（牌条），
从左到右逐一识别每一张麻将牌。

这张图包含 13 或 14 张牌。如果有 14 张，最右边那张通常是刚摸到的牌（摸牌），
与前面 13 张手牌之间可能有稍大的间距。

请输出一个严格的 JSON 对象，格式如下：
{"hand": ["1m","2m",...], "drawn_tile": "5p"}

牌代码规则（必须严格遵守）：
- 万子: 1m 2m 3m 4m 5m 6m 7m 8m 9m
- 筒子: 1p 2p 3p 4p 5p 6p 7p 8p 9p
- 索子: 1s 2s 3s 4s 5s 6s 7s 8s 9s
- 风牌: a1=东 a2=南 a3=西 a4=北
- 三元: b1=白 b2=发 b3=中

注意：
- 红五（赤牌/红宝牌）视为普通的 5m/5p/5s，不需要特殊标记
- hand 数组必须恰好 13 个元素，从左到右排列
- 如果图片只有 13 张牌，drawn_tile 设为 null
- 只输出 JSON，不要任何解释文字"""


def _parse_ai_response(text: str) -> dict:
    """从 AI 的响应中提取并验证 JSON。"""
    # 去除首尾空白
    text = text.strip()

    # 尝试 1: 直接解析整个文本为 JSON
    try:
        data = json.loads(text)
        return _validate_ai_json(data, text)
    except json.JSONDecodeError:
        pass

    # 尝试 2: 提取 ```json ... ``` 代码块
    m = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", text, re.DOTALL)
    if m:
        try:
            data = json.loads(m.group(1).strip())
            return _validate_ai_json(data, text)
        except json.JSONDecodeError:
            pass

    # 尝试 3: 查找第一个 { 到最后一个 }
    m2 = re.search(r"\{.*\}", text, re.DOTALL)
    if m2:
        try:
            data = json.loads(m2.group(0))
            return _validate_ai_json(data, text)
        except json.JSONDecodeError:
            pass

    raise AIVisionError(
        f"AI 返回了无法解析的结果。原始响应:\n{text[:500]}"
    )


def _validate_ai_json(data: dict, raw_text: str) -> dict:
    """验证 AI 返回的 JSON 结构。"""
    hand = data.get("hand")
    drawn = data.get("drawn_tile")

    if not isinstance(hand, list):
        raise AIVisionError(
            f"AI 返回的 hand 不是数组。原始响应:\n{raw_text[:300]}"
        )

    # 验证每张牌的代码
    warnings = []
    validated_hand = []
    for i, code in enumerate(hand):
        code = str(code).strip().lower()
        if code in VALID_TILE_CODES:
            validated_hand.append(code)
        else:
            warnings.append(f"第{i + 1}张牌代码无效: {code}，已忽略")
            # 尝试模糊修复：去掉空格、统一大小写
            cleaned = re.sub(r"[^a-z0-9]", "", code)
            if cleaned in VALID_TILE_CODES:
                validated_hand.append(cleaned)
                warnings[-1] += f" → 自动修正为 {cleaned}"

    # 验证摸牌
    validated_drawn = None
    if drawn is not None and str(drawn).lower() != "null":
        code = str(drawn).strip().lower()
        if code in VALID_TILE_CODES:
            validated_drawn = code
        else:
            warnings.append(f"摸牌代码无效: {code}，已忽略")

    # 检查手牌数量
    if len(validated_hand) != 13:
        warnings.append(
            f"识别到 {len(validated_hand)} 张手牌（应为 13 张），"
            f"结果可能不准确，请检查截图"
        )

    return {
        "hand": validated_hand,
        "drawn_tile": validated_drawn,
        "warnings": warnings,
    }


def _get_api_config() -> dict:
    """获取 API 配置：环境变量 > 模块默认值。"""
    return {
        "api_key": os.environ.get("OPENAI_API_KEY") or _DEFAULT_API_KEY,
        "base_url": os.environ.get("OPENAI_BASE_URL") or _DEFAULT_BASE_URL,
        "model": os.environ.get("OPENAI_MODEL") or _DEFAULT_MODEL,
    }


# ── 主识别函数 ──────────────────────────────────────────────────────────────────

def recognize_hand_strip_ai(
    image_path: str,
    model: str = None,  # type: ignore[assignment]
) -> dict:
    """
    使用 OpenAI Vision API 识别横向手牌窄条中的麻将牌。

    Args:
        image_path: 截图文件路径
        model: 模型 ID，默认从环境变量或模块默认值读取

    Returns:
        dict:
            hand:        牌代码列表 (13 个字符串)
            drawn_tile:  摸牌代码 或 None
            model:       使用的模型名
            warnings:    警告信息列表
            raw_response: AI 的原始文本响应（调试用）

    Raises:
        AIVisionError: SDK 未安装、API key 缺失、API 错误、响应无法解析
    """
    # 1. 验证图片
    path = Path(image_path).expanduser()
    if not path.exists():
        raise AIVisionError(f"找不到图片: {path}")
    if path.stat().st_size > MAX_IMAGE_BYTES:
        raise AIVisionError(
            f"图片文件过大 ({path.stat().st_size / 1024 / 1024:.1f} MB)，"
            f"请使用更小的截图"
        )

    image_data = path.read_bytes()
    media_type = _detect_media_type(image_data)
    image_b64 = base64.b64encode(image_data).decode("ascii")
    data_url = f"data:{media_type};base64,{image_b64}"

    # 2. 获取 API 配置
    config = _get_api_config()
    if model is None:
        model = config["model"]

    # 3. 导入 openai（延迟导入，不影响其它模块）
    try:
        from openai import OpenAI
    except ImportError:
        raise AIVisionError(
            "缺少 openai Python SDK。请运行:\n"
            "  python3 -m pip install openai"
        )

    # 4. 创建客户端并调用 API
    client = OpenAI(api_key=config["api_key"], base_url=config["base_url"])

    try:
        response = client.chat.completions.create(
            model=model,
            max_tokens=1024,
            temperature=0,
            messages=[
                {
                    "role": "system",
                    "content": "你是一个精确的麻将牌面识别器。只输出 JSON，绝不输出其他文字。",
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {"url": data_url},
                        },
                        {
                            "type": "text",
                            "text": _build_user_prompt(),
                        },
                    ],
                },
            ],
        )
    except Exception as e:
        error_name = type(e).__name__
        error_msg = str(e)
        raise AIVisionError(f"API 调用失败 ({error_name}): {error_msg}")

    # 5. 解析响应
    raw_text = response.choices[0].message.content or ""
    if not raw_text.strip():
        raise AIVisionError("AI 返回了空响应，请重试。")

    parsed = _parse_ai_response(raw_text)

    return {
        "hand": parsed["hand"],
        "drawn_tile": parsed["drawn_tile"],
        "model": model,
        "warnings": parsed.get("warnings", []),
        "raw_response": raw_text,
    }


def tile_code_to_name_ai(code: str) -> str:
    """牌代码 → 中文名（不依赖 mahjong_vision）。"""
    return _TILE_CODE_TO_NAME.get(code, code)


def ordered_codes_ai(codes: list) -> list:
    """排序牌代码列表（不依赖 mahjong_vision）。"""

    def _sort_key(code: str) -> int:
        if code[0].isdigit():
            suit_order = {"m": 0, "p": 1, "s": 2}
            return suit_order.get(code[-1], 9) * 9 + int(code[0]) - 1
        if code[0] == "a":
            return 27 + int(code[1]) - 1
        if code[0] == "b":
            return 31 + int(code[1]) - 1
        return 99

    return sorted(codes, key=_sort_key)
