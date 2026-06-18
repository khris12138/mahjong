#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
雀魂截图识别与实战风险评估。

这是一个模板匹配式识别器: 你需要先准备 34 种牌面的模板图，并按
vision_config.example.yaml 配好截图区域。识别成功后，本模块会输出结构化牌局
状态，供 mahjong_efficiency.py 复用原有向听/进张分析。
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

try:
    import cv2
    import numpy as np
except ImportError:  # pragma: no cover - 依赖可能尚未安装
    cv2 = None
    np = None

try:
    import yaml
except ImportError:  # pragma: no cover - macOS 系统一般已装 PyYAML
    yaml = None


TileCode = str
Box = Tuple[int, int, int, int]


class VisionError(Exception):
    """截图识别相关错误。"""


@dataclass
class PlayerVisionState:
    seat: str
    discards: List[TileCode] = field(default_factory=list)
    melds: List[List[TileCode]] = field(default_factory=list)
    riichi: bool = False
    open_hand: bool = False
    risk_level: str = "低"
    danger_tiles: List[TileCode] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)


@dataclass
class GameVisionState:
    screenshot: str
    hand: List[TileCode]
    drawn_tile: Optional[TileCode] = None
    visible_counts: Dict[TileCode, int] = field(default_factory=dict)
    players: Dict[str, PlayerVisionState] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)


def ensure_vision_dependencies():
    missing = []
    if cv2 is None:
        missing.append("opencv-python")
    if np is None:
        missing.append("numpy")
    if yaml is None:
        missing.append("PyYAML")
    if missing:
        raise VisionError(
            "缺少截图识别依赖: "
            + ", ".join(missing)
            + "\n请先运行: python3 -m pip install -r requirements.txt"
        )


def load_config(config_path: str) -> dict:
    ensure_vision_dependencies()
    path = Path(config_path).expanduser()
    if not path.exists():
        raise VisionError(f"找不到识别配置文件: {path}")
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise VisionError(f"配置文件格式不正确: {path}")
    return data


def tile_code_to_idx(code: str) -> int:
    code = code.strip().lower()
    if len(code) == 2 and code[0].isdigit() and code[1] in ("m", "p", "s"):
        num = int(code[0])
        if not 1 <= num <= 9:
            raise VisionError(f"非法牌代码: {code}")
        return {"m": 0, "p": 9, "s": 18}[code[1]] + num - 1
    if len(code) == 2 and code[0] in ("a", "b") and code[1].isdigit():
        num = int(code[1])
        if code[0] == "a" and 1 <= num <= 4:
            return 26 + num
        if code[0] == "b" and 1 <= num <= 3:
            return 30 + num
    raise VisionError(f"非法牌代码: {code}")


def tile_idx_to_code(idx: int) -> str:
    if idx < 9:
        return f"{idx + 1}m"
    if idx < 18:
        return f"{idx - 8}p"
    if idx < 27:
        return f"{idx - 17}s"
    return {27: "a1", 28: "a2", 29: "a3", 30: "a4", 31: "b1", 32: "b2", 33: "b3"}[idx]


def tile_code_to_name(code: str) -> str:
    idx = tile_code_to_idx(code)
    if idx >= 27:
        return {27: "东", 28: "南", 29: "西", 30: "北", 31: "白", 32: "发", 33: "中"}[idx]
    suit = "万筒索"[idx // 9]
    return f"{idx % 9 + 1}{suit}"


def tile_code_sort_key(code: str) -> int:
    return tile_code_to_idx(code)


def ordered_codes(codes: Iterable[str]) -> List[str]:
    return sorted(codes, key=tile_code_sort_key)


def codes_to_counts(codes: Sequence[str]) -> List[int]:
    counts = [0] * 34
    for code in codes:
        idx = tile_code_to_idx(code)
        counts[idx] += 1
        if counts[idx] > 4:
            raise VisionError(f"识别结果中 {tile_code_to_name(code)} 超过 4 张。")
    return counts


class TemplateRecognizer:
    def __init__(self, config: dict, config_path: str):
        ensure_vision_dependencies()
        self.config = config
        self.config_dir = Path(config_path).expanduser().resolve().parent
        self.threshold = float(config.get("matching", {}).get("threshold", 0.82))
        self.require_all_templates = bool(config.get("matching", {}).get("require_all_templates", True))
        self.templates = self._load_templates()

    def _load_templates(self) -> Dict[str, object]:
        template_dir = Path(self.config.get("templates_dir", "templates")).expanduser()
        if not template_dir.is_absolute():
            template_dir = self.config_dir / template_dir
        if not template_dir.exists():
            raise VisionError(
                f"找不到模板目录: {template_dir}\n"
                "请先用同一分辨率截图裁出 34 种牌面模板，文件名如 1m.png、a1.png。"
            )

        templates = {}
        for code in [tile_idx_to_code(i) for i in range(34)]:
            path = template_dir / f"{code}.png"
            if not path.exists():
                if not self.require_all_templates:
                    continue
                raise VisionError(f"缺少牌面模板: {path}")
            img = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
            if img is None:
                raise VisionError(f"无法读取牌面模板: {path}")
            templates[code] = img
        if not templates:
            raise VisionError(f"模板目录中没有可用牌面模板: {template_dir}")
        return templates

    def recognize(self, screenshot_path: str) -> GameVisionState:
        path = Path(screenshot_path).expanduser()
        if not path.exists():
            raise VisionError(f"找不到截图: {path}")
        image = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if image is None:
            raise VisionError(f"无法读取截图: {path}")

        hand = self._recognize_slots(image, self._slots("hand"))
        drawn_tile = None
        drawn_slots = self._slots("drawn_tile", required=False)
        if drawn_slots:
            drawn = self._recognize_slots(image, drawn_slots, allow_blank=True)
            drawn_tile = drawn[0] if drawn else None

        players = {}
        for seat, pdata in self.config.get("players", {}).items():
            discards = self._recognize_slots(image, pdata.get("discard_slots", []), allow_blank=True)
            melds = [
                self._recognize_slots(image, slots, allow_blank=True)
                for slots in pdata.get("meld_slots", [])
            ]
            melds = [m for m in melds if m]
            riichi = self._marker_present(image, pdata.get("riichi_marker"))
            open_hand = bool(melds)
            players[seat] = PlayerVisionState(
                seat=seat,
                discards=discards,
                melds=melds,
                riichi=riichi,
                open_hand=open_hand,
            )

        all_visible = list(hand)
        if drawn_tile:
            all_visible.append(drawn_tile)
        for player in players.values():
            all_visible.extend(player.discards)
            for meld in player.melds:
                all_visible.extend(meld)
        visible_counts = {tile_idx_to_code(i): c for i, c in enumerate(codes_to_counts(all_visible)) if c}
        state = GameVisionState(
            screenshot=str(path),
            hand=hand,
            drawn_tile=drawn_tile,
            visible_counts=visible_counts,
            players=players,
        )
        assess_table_risk(state)
        self._validate_state(state)
        return state

    def _slots(self, name: str, required: bool = True) -> List[Box]:
        raw = self.config.get("regions", {}).get(name)
        if raw is None:
            if required:
                raise VisionError(f"配置缺少 regions.{name}")
            return []
        return [_as_box(item) for item in raw]

    def _recognize_slots(self, image, slots: Sequence[Box], allow_blank: bool = False) -> List[TileCode]:
        result = []
        blank_threshold = float(self.config.get("matching", {}).get("blank_threshold", 8.0))
        for box in slots:
            crop = _crop(image, box)
            if allow_blank and _crop_stddev(crop) < blank_threshold:
                continue
            code, score = self._best_match(crop)
            if score < self.threshold:
                if allow_blank:
                    continue
                raise VisionError(
                    f"牌面识别置信度过低: {box}, 最像 {tile_code_to_name(code)} ({score:.3f})"
                )
            result.append(code)
        return result

    def _best_match(self, crop) -> Tuple[TileCode, float]:
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        best_code = ""
        best_score = -1.0
        for code, template in self.templates.items():
            resized = cv2.resize(gray, (template.shape[1], template.shape[0]))
            score = float(cv2.matchTemplate(resized, template, cv2.TM_CCOEFF_NORMED)[0][0])
            if score > best_score:
                best_code, best_score = code, score
        return best_code, best_score

    def _best_match_multi_scale(
        self, crop, scales=None, return_position=False
    ):
        """
        多尺度模板匹配。
        返回 (牌代码, 最高分, 最佳缩放比例) 或
             (牌代码, 最高分, 最佳缩放比例, best_x) 当 return_position=True。
        """
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        ch, cw = gray.shape
        if scales is None:
            scales = [0.65, 0.75, 0.85, 0.92, 1.0, 1.08, 1.18, 1.3]

        best_code = "?"
        best_score = -1.0
        best_scale = 0.0
        best_x = 0

        for code, template in self.templates.items():
            th_orig, tw_orig = template.shape

            # 方法 A：缩放模板去匹配原始crop
            for scale in scales:
                th_s = int(th_orig * scale)
                tw_s = int(tw_orig * scale)
                if th_s > ch or tw_s > cw or th_s < 8 or tw_s < 8:
                    continue
                scaled_tmpl = cv2.resize(template, (tw_s, th_s))
                result = cv2.matchTemplate(gray, scaled_tmpl, cv2.TM_CCOEFF_NORMED)
                if result.size == 0:
                    continue
                _, max_val, _, max_loc = cv2.minMaxLoc(result)
                if max_val > best_score:
                    best_code, best_score, best_scale = code, max_val, scale
                    best_x = max_loc[0]

            # 方法 B：缩放crop到模板尺寸
            try:
                resized_crop = cv2.resize(gray, (tw_orig, th_orig))
                result = cv2.matchTemplate(
                    resized_crop, template, cv2.TM_CCOEFF_NORMED
                )
                if result.size > 0:
                    score = float(result[0][0])
                    if score > best_score:
                        best_code, best_score, best_scale = code, score, 0.0
                        best_x = 0
            except Exception:
                pass

        if return_position:
            return best_code, best_score, best_scale, best_x
        return best_code, best_score, best_scale

    def _detect_tiles_strip(self, image):
        """
        在横向窄条图中检测所有牌位。
        使用均匀分段 + 多尺度模板匹配。
        返回 (hand_codes, drawn_code_or_none, all_detections)。
        """
        h, w = image.shape[:2]

        best_config = None
        best_avg = 0.0

        # 尝试 13 和 14 张牌两种配置，选平均匹配置信度更高的
        for num_tiles in (14, 13):
            seg_w = w / num_tiles
            detections = []
            for i in range(num_tiles):
                cx = int(i * seg_w + seg_w / 2)
                half = max(int(seg_w * 0.47), 30)
                x1 = max(0, cx - half)
                x2 = min(w, cx + half)
                crop = image[:, x1:x2]
                code, score, scale, match_x = self._best_match_multi_scale(
                    crop, return_position=True
                )
                # match_x 是在 crop 内的最佳匹配 x 位置
                actual_x = x1 + match_x  # 转换到全图坐标
                detections.append((code, score, scale, x1, x2 - x1, i, actual_x))

            avg_score = sum(d[1] for d in detections) / len(detections)

            # 如果14张配置下最右边的牌分数远低于平均，惩罚
            if num_tiles == 14 and len(detections) >= 14:
                rightmost_score = detections[13][1]
                avg_others = sum(d[1] for d in detections[:13]) / 13
                if rightmost_score < avg_others * 0.7:
                    avg_score -= 0.05  # 轻微惩罚

            if avg_score > best_avg:
                best_avg = avg_score
                best_config = (num_tiles, detections)

        num_tiles, detections = best_config
        hand_codes = [d[0] for d in detections]
        drawn_code = None

        # 摸牌识别：用实际匹配位置计算牌间真实间隙
        if num_tiles >= 2:
            # detections: (code, score, scale, x1, w, i, actual_x)
            # 假设每张牌在 crop 内的匹配位置大致指示牌左边缘
            # 更准确的方法：用 actual_x + 模板宽度 估算牌右边缘
            gaps = []
            for i in range(num_tiles - 1):
                # 当前牌的右边缘 ≈ det[i].actual_x + 模板宽度
                # 下一牌的左边缘 ≈ det[i+1].actual_x
                right_edge = detections[i][6]  # actual_x 是牌左边缘近似
                left_edge_next = detections[i + 1][6]
                # 粗略估算：假设模板宽度约等于牌宽
                gaps.append(max(0, left_edge_next - right_edge))

            if gaps:
                mean_gap = np.mean(gaps[:-1]) if len(gaps) > 1 else np.mean(gaps)
                last_gap = gaps[-1]
                # 如果最后间隙显著大于前面的平均间隙
                if last_gap > mean_gap * 1.5 and last_gap > 10:
                    drawn_code = hand_codes.pop()

        return hand_codes, drawn_code, detections

    def _marker_present(self, image, marker_cfg: Optional[dict]) -> bool:
        if not marker_cfg:
            return False
        box = _as_box(marker_cfg.get("box"))
        crop = _crop(image, box)
        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        red_low_1 = np.array([0, 70, 50])
        red_high_1 = np.array([12, 255, 255])
        red_low_2 = np.array([168, 70, 50])
        red_high_2 = np.array([180, 255, 255])
        mask = cv2.inRange(hsv, red_low_1, red_high_1) + cv2.inRange(hsv, red_low_2, red_high_2)
        ratio = float(np.count_nonzero(mask)) / float(mask.size)
        return ratio >= float(marker_cfg.get("red_ratio", 0.08))

    def _validate_state(self, state: GameVisionState):
        hand_total = len(state.hand) + (1 if state.drawn_tile else 0)
        if hand_total not in (13, 14):
            state.warnings.append(f"识别到自家手牌 {hand_total} 张，通常应为 13 或 14 张。")
        over = [tile_code_to_name(code) for code, count in state.visible_counts.items() if count > 4]
        if over:
            state.warnings.append("可见牌数超过 4 张: " + "、".join(over))


def _as_box(raw) -> Box:
    if isinstance(raw, dict):
        return int(raw["x"]), int(raw["y"]), int(raw["w"]), int(raw["h"])
    if isinstance(raw, (list, tuple)) and len(raw) == 4:
        return tuple(int(x) for x in raw)  # type: ignore[return-value]
    raise VisionError(f"非法坐标框: {raw}")


def _crop(image, box: Box):
    x, y, w, h = box
    return image[y : y + h, x : x + w]


def _crop_stddev(crop) -> float:
    return float(np.std(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)))


def recognize_screenshot(screenshot_path: str, config_path: str = "vision_config.yaml") -> GameVisionState:
    config = load_config(config_path)
    return TemplateRecognizer(config, config_path).recognize(screenshot_path)


def recognize_hand_strip(
    screenshot_path: str, config_path: str = "vision_config.yaml"
) -> GameVisionState:
    """
    识别横向窄条截图中的手牌（不检测别家弃牌）。
    自动判断 13 或 14 张牌，使用多尺度模板匹配。

    适用条件：截图宽高比 > 2.5（即已被裁剪为只含手牌的横向窄条）。
    """
    path = Path(screenshot_path).expanduser()
    if not path.exists():
        raise VisionError(f"找不到截图: {path}")

    config = load_config(config_path)
    recognizer = TemplateRecognizer(config, config_path)

    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        raise VisionError(f"无法读取截图: {path}")

    h, w = image.shape[:2]
    if w / h < 2.0:
        raise VisionError(
            f"图片宽高比 {w / h:.1f}，不像横向窄条（需 >2.0）。"
            " 如果是完整截图请用 recognize_screenshot()。"
        )

    hand_codes, drawn_code, detections = recognizer._detect_tiles_strip(image)

    # 构建 GameVisionState
    all_visible = list(hand_codes)
    if drawn_code:
        all_visible.append(drawn_code)
    visible_counts = {
        tile_idx_to_code(i): c
        for i, c in enumerate(codes_to_counts(all_visible))
        if c
    }

    state = GameVisionState(
        screenshot=str(path),
        hand=hand_codes,
        drawn_tile=drawn_code,
        visible_counts=visible_counts,
        players={},
    )

    # 添加检测详情到警告中
    state.warnings = []
    low_conf = [(d[0], d[1], d[5]) for d in detections if d[1] < 0.5]
    if low_conf:
        names = ", ".join(
            f"#{i}({tile_code_to_name(c)}={s:.2f})" for c, s, i in low_conf
        )
        state.warnings.append(f"低置信度牌: {names}")

    hand_total = len(hand_codes) + (1 if drawn_code else 0)
    if hand_total not in (13, 14):
        state.warnings.append(
            f"识别到 {hand_total} 张牌，通常应为 13 或 14 张。"
        )

    over = [
        tile_code_to_name(code)
        for code, count in state.visible_counts.items()
        if count > 4
    ]
    if over:
        state.warnings.append("可见牌数超过 4 张: " + "、".join(over))

    return state


def is_hand_strip(image_path: str) -> bool:
    """判断图片是否为横向窄条（手牌截图）。"""
    try:
        img = cv2.imread(str(Path(image_path).expanduser()), cv2.IMREAD_COLOR)
        if img is None:
            return False
        h, w = img.shape[:2]
        return w / h > 2.5
    except Exception:
        return False


def assess_table_risk(state: GameVisionState):
    for player in state.players.values():
        risk = 0
        notes = []
        if player.riichi:
            risk += 4
            notes.append("已立直，按听牌处理。")
        if player.open_hand:
            risk += 1
            notes.append("已有副露，可能速度较快。")
        if len(player.discards) >= 12:
            risk += 1
            notes.append("牌河较长，进入中后巡。")
        if _has_suspicious_honor_meld(player.melds):
            risk += 1
            notes.append("有字牌/役牌副露，可能已确定役。")

        player.danger_tiles = infer_danger_tiles(player)
        if player.danger_tiles:
            names = "、".join(tile_code_to_name(c) for c in player.danger_tiles[:8])
            notes.append(f"启发式危险牌: {names}")

        if risk >= 4:
            player.risk_level = "高"
        elif risk >= 2:
            player.risk_level = "中"
        else:
            player.risk_level = "低"
        player.notes = notes


def infer_danger_tiles(player: PlayerVisionState) -> List[TileCode]:
    """基于牌河的粗略危险牌推断，不等同于完整读牌。"""
    safe = set(player.discards)
    candidates = []

    # 立直/副露者的现物安全；非现物的 4-6、役牌、筋外中张优先标危险。
    for idx in range(34):
        code = tile_idx_to_code(idx)
        if code in safe:
            continue
        if idx >= 27:
            candidates.append((3, code))
            continue
        num = idx % 9 + 1
        score = 0
        if 4 <= num <= 6:
            score += 3
        elif num in (3, 7):
            score += 2
        elif num in (2, 8):
            score += 1
        if not _suji_safe(code, safe):
            score += 1
        candidates.append((score, code))

    candidates.sort(key=lambda item: (-item[0], tile_code_sort_key(item[1])))
    return [code for score, code in candidates if score >= 3]


def _suji_safe(code: str, safe: set) -> bool:
    idx = tile_code_to_idx(code)
    if idx >= 27:
        return False
    suit = code[1]
    num = int(code[0])
    related = []
    if 1 <= num - 3 <= 9:
        related.append(f"{num - 3}{suit}")
    if 1 <= num + 3 <= 9:
        related.append(f"{num + 3}{suit}")
    return any(tile in safe for tile in related)


def _has_suspicious_honor_meld(melds: Sequence[Sequence[str]]) -> bool:
    return any(any(tile_code_to_idx(code) >= 27 for code in meld) for meld in melds)


def format_state(state: GameVisionState) -> str:
    lines = []
    lines.append(f"截图: {state.screenshot}")
    hand_names = " ".join(tile_code_to_name(c) for c in ordered_codes(state.hand))
    if state.drawn_tile:
        hand_names += f"  摸牌:{tile_code_to_name(state.drawn_tile)}"
    lines.append(f"自家手牌: {hand_names}")
    for seat, player in state.players.items():
        discards = " ".join(tile_code_to_name(c) for c in player.discards) or "无"
        melds = " / ".join("".join(tile_code_to_name(c) for c in m) for m in player.melds) or "无"
        tags = []
        if player.riichi:
            tags.append("立直")
        if player.open_hand:
            tags.append("副露")
        tag_text = f" ({'、'.join(tags)})" if tags else ""
        lines.append(f"{seat}: 风险{player.risk_level}{tag_text}; 弃牌: {discards}; 副露: {melds}")
        for note in player.notes:
            lines.append(f"  - {note}")
    if state.warnings:
        lines.append("识别警告:")
        for warning in state.warnings:
            lines.append(f"  - {warning}")
    return "\n".join(lines)
