#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
日本麻将牌效率分析器 (Riichi Mahjong Efficiency Analyzer)

输入手牌，计算：
  - 向听数 (shanten)
  - 进张 / 听牌 (ukeire / winning tiles) 及其数量
  - 14 张时给出最佳 / 次优弃牌建议及理由

牌型记法:
  数牌:  1m..9m (万), 1p..9p (筒), 1s..9s (索)
  风牌:  a1=东  a2=南  a3=西  a4=北
  三元:  b1=白  b2=发  b3=中
  各牌之间用空格隔开, 例如:
      1m 2m 3m 4p 5p 6p 7s 8s 9s a1 a1 b2 b2
"""

# ---------------------------------------------------------------------------
# 牌的内部表示
# ---------------------------------------------------------------------------
# 34 种牌, 索引布局:
#   0..8   -> 1m..9m
#   9..17  -> 1p..9p
#   18..26 -> 1s..9s
#   27..30 -> 东 南 西 北   (a1 a2 a3 a4)
#   31..33 -> 白 发 中       (b1 b2 b3)

HONOR_CN = {27: "东", 28: "南", 29: "西", 30: "北", 31: "白", 32: "发", 33: "中"}
HONOR_CODE = {27: "a1", 28: "a2", 29: "a3", 30: "a4", 31: "b1", 32: "b2", 33: "b3"}
SUIT_CHAR = {0: "m", 1: "p", 2: "s"}
SUIT_CN = {0: "万", 1: "筒", 2: "索"}

# 幺九牌 (国士无双用): 各花色 1/9 + 全部字牌
TERMINALS_HONORS = [0, 8, 9, 17, 18, 26, 27, 28, 29, 30, 31, 32, 33]


def tile_to_code(idx):
    """内部索引 -> 输入记法字符串, 例如 0 -> '1m', 27 -> 'a1'."""
    if idx >= 27:
        return HONOR_CODE[idx]
    suit = idx // 9
    num = idx % 9 + 1
    return f"{num}{SUIT_CHAR[suit]}"


def tile_to_name(idx):
    """内部索引 -> 便于阅读的中文名, 例如 0 -> '1万', 27 -> '东'."""
    if idx >= 27:
        return HONOR_CN[idx]
    suit = idx // 9
    num = idx % 9 + 1
    return f"{num}{SUIT_CN[suit]}"


def is_suit(idx):
    return idx < 27


def suit_pos(idx):
    """数牌在其花色内的位置 (0..8); 字牌返回 None."""
    return idx % 9 if idx < 27 else None


# ---------------------------------------------------------------------------
# 输入解析与校验
# ---------------------------------------------------------------------------
class ParseError(Exception):
    pass


def parse_hand(text):
    """
    把一行文本解析成 34 元 counts 数组.
    成功返回 (counts, indices_in_order); 失败抛 ParseError.

    支持简写: 裸数字继承上一个出现过的花色后缀。
      例如 "1p 2 3 4 2m 4 5"  ->  1p 2p 3p 4p 2m 4m 5m
      字牌同理: "a1 2 3 4" -> 东南西北,  "b1 2 3" -> 白发中
      也支持紧凑写法: "234m" -> 2m 3m 4m
    """
    tokens = text.split()
    if not tokens:
        raise ParseError("没有读到任何牌。")

    ordered = []
    ctx = None          # ('suit', 'm'/'p'/'s') 或 ('honor', 'a'/'b'); 当前花色上下文
    for tok in tokens:
        ctx = parse_token_into(tok, ctx, ordered)

    counts = [0] * 34
    for idx in ordered:
        counts[idx] += 1
        if counts[idx] > 4:
            raise ParseError(f"牌 “{tile_to_name(idx)}” 出现超过 4 张，不合法。")

    total = sum(counts)
    if total not in (13, 14):
        raise ParseError(
            f"一共读到 {total} 张牌，但本程序只接受 13 张或 14 张。"
        )
    return counts, ordered


def _suit_index(suit, ch, tok):
    num = int(ch)
    if not (1 <= num <= 9):
        raise ParseError(f"无法识别 “{tok}”：数牌只能是 1-9。")
    return {"m": 0, "p": 1, "s": 2}[suit] * 9 + (num - 1)


def _honor_index(prefix, ch, tok):
    num = int(ch)
    if prefix == "a":
        if not (1 <= num <= 4):
            raise ParseError(f"无法识别 “{tok}”：a 后面只能是 1-4 (东南西北)。")
        return 27 + (num - 1)
    if not (1 <= num <= 3):
        raise ParseError(f"无法识别 “{tok}”：b 后面只能是 1-3 (白发中)。")
    return 31 + (num - 1)


def parse_token_into(tok, ctx, out):
    """
    解析单个 token, 把得到的牌索引追加进 out, 返回更新后的花色上下文 ctx。
    """
    t = tok.strip().lower()
    if not t:
        return ctx

    # 1) 字牌: a/b 开头, 后接若干数字 (a1, b2, 甚至 a12 = 东南)
    if t[0] in ("a", "b"):
        prefix, rest = t[0], t[1:]
        if not rest or not rest.isdigit():
            raise ParseError(
                f"无法识别 “{tok}”：字牌应为 a1-a4(东南西北) 或 b1-b3(白发中)。"
            )
        for ch in rest:
            out.append(_honor_index(prefix, ch, tok))
        return ("honor", prefix)

    # 2) 数牌完整写法: 若干数字 + m/p/s 结尾 (1p, 234m)
    if t[-1] in ("m", "p", "s"):
        suit, digits = t[-1], t[:-1]
        if not digits or not digits.isdigit():
            raise ParseError(
                f"无法识别 “{tok}”：数牌应为 1m-9m / 1p-9p / 1s-9s 形式。"
            )
        for ch in digits:
            out.append(_suit_index(suit, ch, tok))
        return ("suit", suit)

    # 3) 裸数字: 继承当前花色上下文
    if t.isdigit():
        if ctx is None:
            raise ParseError(
                f"“{tok}” 是裸数字, 但前面还没出现过花色。"
                f"请先写一张带后缀的牌, 例如 1p 或 a1。"
            )
        kind, key = ctx
        for ch in t:
            if kind == "suit":
                out.append(_suit_index(key, ch, tok))
            else:
                out.append(_honor_index(key, ch, tok))
        return ctx

    raise ParseError(
        f"无法识别 “{tok}”。合法形式: 1m-9m / 1p-9p / 1s-9s / a1-a4 / b1-b3, "
        f"或继承花色的裸数字 (如 1p 2 3)。"
    )


# ---------------------------------------------------------------------------
# 向听数计算
# ---------------------------------------------------------------------------
def shanten_standard(counts):
    """标准型 (4 面子 + 1 雀头) 的向听数。"""
    counts = counts[:]
    best = [8]

    def search(idx, melds, partials, has_pair):
        # 跳到下一张有牌的位置
        while idx < 34 and counts[idx] == 0:
            idx += 1
        if idx == 34:
            t = partials
            if melds + t > 4:          # 面子+搭子超过 4 组的部分无用
                t = 4 - melds
            sh = (4 - melds) * 2 - t - (1 if has_pair else 0)
            if sh < best[0]:
                best[0] = sh
            return

        sp = suit_pos(idx)

        # 1) 刻子
        if counts[idx] >= 3:
            counts[idx] -= 3
            search(idx, melds + 1, partials, has_pair)
            counts[idx] += 3
        # 2) 顺子
        if is_suit(idx) and sp <= 6 and counts[idx + 1] > 0 and counts[idx + 2] > 0:
            counts[idx] -= 1; counts[idx + 1] -= 1; counts[idx + 2] -= 1
            search(idx, melds + 1, partials, has_pair)
            counts[idx] += 1; counts[idx + 1] += 1; counts[idx + 2] += 1
        # 3) 雀头 (只能有一个)
        if counts[idx] >= 2 and not has_pair:
            counts[idx] -= 2
            search(idx, melds, partials, True)
            counts[idx] += 2
        # 4) 对子搭子 (朝刻子方向)
        if counts[idx] >= 2:
            counts[idx] -= 2
            search(idx, melds, partials + 1, has_pair)
            counts[idx] += 2
        # 5) 两面/边张搭子 (idx, idx+1)
        if is_suit(idx) and sp <= 7 and counts[idx + 1] > 0:
            counts[idx] -= 1; counts[idx + 1] -= 1
            search(idx, melds, partials + 1, has_pair)
            counts[idx] += 1; counts[idx + 1] += 1
        # 6) 嵌张搭子 (idx, idx+2)
        if is_suit(idx) and sp <= 6 and counts[idx + 2] > 0:
            counts[idx] -= 1; counts[idx + 2] -= 1
            search(idx, melds, partials + 1, has_pair)
            counts[idx] += 1; counts[idx + 2] += 1
        # 7) 让这张牌空着 (孤张)
        counts[idx] -= 1
        search(idx, melds, partials, has_pair)
        counts[idx] += 1

    search(0, 0, 0, False)
    return best[0]


def shanten_chiitoitsu(counts):
    """七对子向听数。"""
    pairs = sum(1 for c in counts if c >= 2)
    kinds = sum(1 for c in counts if c >= 1)
    sh = 6 - pairs
    if kinds < 7:               # 不足 7 种不同的牌, 还要补足种类
        sh += 7 - kinds
    return sh


def shanten_kokushi(counts):
    """国士无双向听数。"""
    kinds = sum(1 for i in TERMINALS_HONORS if counts[i] >= 1)
    has_pair = any(counts[i] >= 2 for i in TERMINALS_HONORS)
    return 13 - kinds - (1 if has_pair else 0)


def shanten(counts):
    """综合向听数 = 三种形态的最小值。-1 表示已和牌。"""
    return min(
        shanten_standard(counts),
        shanten_chiitoitsu(counts),
        shanten_kokushi(counts),
    )


# ---------------------------------------------------------------------------
# 进张 / 听牌 计算
# ---------------------------------------------------------------------------
def ukeire(counts):
    """
    针对 13 张手牌, 计算能让向听数下降的牌。
    返回 (tiles, total)
      tiles: [(idx, 张数), ...] 按花色顺序
      total: 有效进张总枚数 (每种 4 - 已有张数)
    """
    base = shanten(counts)
    result = []
    total = 0
    for i in range(34):
        if counts[i] >= 4:
            continue
        counts[i] += 1
        if shanten(counts) < base:
            avail = 4 - (counts[i] - 1)   # 摸这张之前手里已有的张数
            result.append((i, avail))
            total += avail
        counts[i] -= 1
    return result, total


# ---------------------------------------------------------------------------
# 弃牌分析 (14 张)
# ---------------------------------------------------------------------------
def analyze_discards(counts):
    """
    针对 14 张手牌, 评估每一种弃牌。
    返回按 (向听数升序, 进张数降序) 排序的列表:
      [(discard_idx, resulting_shanten, ukeire_total, ukeire_tiles), ...]
    """
    options = []
    for i in range(34):
        if counts[i] == 0:
            continue
        counts[i] -= 1
        sh = shanten(counts)
        tiles, total = ukeire(counts)
        counts[i] += 1
        options.append((i, sh, total, tiles))

    options.sort(key=lambda o: (o[1], -o[2], o[0]))
    return options


# ---------------------------------------------------------------------------
# 输出辅助
# ---------------------------------------------------------------------------
def format_tiles(counts):
    """把 counts 还原成排好序的牌名字符串, 方便回显确认。"""
    parts = []
    for i in range(34):
        for _ in range(counts[i]):
            parts.append(tile_to_name(i))
    return " ".join(parts)


def format_tile_list(tiles):
    """[(idx, n), ...] -> '3索×4  6索×4 ...' 形式 (用牌名)。"""
    return "  ".join(f"{tile_to_name(i)}×{n}" for i, n in tiles)


def shanten_label(sh):
    if sh < 0:
        return "已和牌 (-1)"
    if sh == 0:
        return "听牌 (0 向听)"
    return f"{sh} 向听"


# ---------------------------------------------------------------------------
# 报告
# ---------------------------------------------------------------------------
def report_13(counts):
    lines = []
    sh = shanten(counts)
    lines.append(f"向听数: {shanten_label(sh)}")

    if sh < 0:
        lines.append("这副牌已经和了。")
        return "\n".join(lines)

    tiles, total = ukeire(counts)
    if sh == 0:
        lines.append(f"听牌种类: {len(tiles)} 种, 共 {total} 张")
        lines.append(f"听: {format_tile_list(tiles)}")
    else:
        lines.append(f"有效进张: {len(tiles)} 种, 共 {total} 张")
        lines.append(f"进张: {format_tile_list(tiles)}")

    # 最该扔掉的牌: 逐张试拆, 看去掉哪张后剩 12 张的向听最低、进张最多
    # (即对手牌效率贡献最小的那张)
    lines.append("")
    options = analyze_discards(counts)
    best = options[0]
    second = options[1] if len(options) > 1 else None
    if sh == 0:
        lines.append(
            f"最该扔的牌: {tile_to_name(best[0])} "
            f"(注意: 现在已听牌, 摸到非进张时再扔它最不亏)"
        )
    else:
        lines.append(f"最该扔的牌: {tile_to_name(best[0])}")
    lines.append("   理由: " + disposable_reason(best, second))
    if second and second[1] == best[1]:
        lines.append(f"次选可扔: {tile_to_name(second[0])} (与上者相当)")
    return "\n".join(lines)


def disposable_reason(best, second):
    """解释为什么这张牌最该扔 (基于去掉它后剩余牌的潜力)。"""
    b_idx, b_sh, b_total, _ = best
    base = (
        f"它对手牌效率贡献最小——扔掉后剩余 12 张仍保持 {shanten_label(b_sh)}"
        f"、有效进张 {b_total} 张"
    )
    if second is None:
        return base + "。"
    s_idx, s_sh, s_total, _ = second
    if b_sh < s_sh:
        return base + f"，比扔其它牌(如{tile_to_name(s_idx)})向听更低。"
    if b_total > s_total:
        return base + f"，比扔 {tile_to_name(s_idx)} 多保留 {b_total - s_total} 张进张。"
    return base + "。"


def report_14(counts):
    lines = []
    options = analyze_discards(counts)
    best_sh = options[0][1]
    lines.append(f"摸牌后当前最优向听数: {shanten_label(best_sh)}")
    lines.append("")

    def describe(rank, opt):
        idx, sh, total, tiles = opt
        head = f"{rank}: 打 {tile_to_name(idx)}"
        info = f"   → 打出后 {shanten_label(sh)}; "
        if sh == 0:
            info += f"听 {len(tiles)} 种共 {total} 张"
        elif sh < 0:
            info += "直接和牌"
        else:
            info += f"进张 {len(tiles)} 种共 {total} 张"
        tile_line = f"   有效牌: {format_tile_list(tiles)}" if tiles else ""
        return head, info, tile_line

    # 最佳
    h, i, tl = describe("最佳弃牌", options[0])
    lines.append(h); lines.append(i)
    if tl:
        lines.append(tl)
    lines.append("")

    # 次优 (找一个与最佳不同的牌)
    second = options[1] if len(options) > 1 else None
    if second:
        h, i, tl = describe("次优弃牌", second)
        lines.append(h); lines.append(i)
        if tl:
            lines.append(tl)
        lines.append("")

    # 理由
    lines.append("理由:")
    lines.append(reasoning(options))
    return "\n".join(lines)


def reasoning(options):
    best = options[0]
    second = options[1] if len(options) > 1 else None
    b_idx, b_sh, b_total, _ = best
    msgs = []
    if second is None:
        return f"只有 {tile_to_name(b_idx)} 一种合理选择。"

    s_idx, s_sh, s_total, _ = second
    if b_sh < s_sh:
        msgs.append(
            f"打 {tile_to_name(b_idx)} 能保持更低的向听数 "
            f"({shanten_label(b_sh)} 优于 {shanten_label(s_sh)})，向和牌更近一步。"
        )
    elif b_total > s_total:
        msgs.append(
            f"两者向听数相同 ({shanten_label(b_sh)})，但打 {tile_to_name(b_idx)} "
            f"的有效进张更多 ({b_total} 张 vs {s_total} 张)，单纯效率更高。"
        )
    else:
        msgs.append(
            f"打 {tile_to_name(b_idx)} 与打 {tile_to_name(s_idx)} 在向听数和进张数上"
            f"基本相当 ({shanten_label(b_sh)}, {b_total} 张)，可任选；"
            f"实战中再结合役种、安全度等因素取舍。"
        )
    return "  " + "\n  ".join(msgs)


# ---------------------------------------------------------------------------
# 交互主循环
# ---------------------------------------------------------------------------
BANNER = """\
================ 日本麻将牌效率分析器 ================
记法: 1m-9m=万  1p-9p=筒  1s-9s=索
      a1=东 a2=南 a3=西 a4=北  b1=白 b2=发 b3=中
      牌之间用空格隔开, 13 张或 14 张。
示例: 1m 2m 3m 4p 5p 6p 7s 8s 9s a1 a1 b2 b2

操作: 输入牌后按 Enter 分析; 结果出来后按 Enter 可重新输入新牌; 输入 q 退出。
      输入 img 截图路径 可从雀魂截图识别手牌/弃牌/立直状态。
=====================================================
"""


def report_image(screenshot_path, config_path="vision_config.yaml"):
    """
    从截图识别牌局状态，并复用现有效率分析。
    需要先安装 requirements.txt 并准备 vision_config.yaml + 牌面模板。
    """
    try:
        from mahjong_vision import (
            VisionError,
            codes_to_counts,
            format_state,
            ordered_codes,
            recognize_screenshot,
            tile_code_to_name,
        )
    except ImportError as e:
        return (
            "[截图识别不可用]\n"
            f"无法载入 mahjong_vision.py: {e}\n"
            "请确认文件在同一目录，并安装依赖: python3 -m pip install -r requirements.txt"
        )

    try:
        state = recognize_screenshot(screenshot_path, config_path)
        hand_codes = ordered_codes(state.hand + ([state.drawn_tile] if state.drawn_tile else []))
        counts = codes_to_counts(hand_codes)
    except VisionError as e:
        return f"[截图识别失败]\n{e}"

    lines = [format_state(state), "-" * 53]
    n = sum(counts)
    lines.append(f"识别到自家 {n} 张: " + " ".join(tile_code_to_name(c) for c in hand_codes))
    if n == 13:
        lines.append(report_13(counts))
    elif n == 14:
        lines.append(report_14(counts))
        lines.append("")
        lines.append(defense_summary(state))
    else:
        lines.append(f"暂不能分析 {n} 张手牌；请检查 hand/drawn_tile 坐标。")
    return "\n".join(lines)


def report_hand_strip(screenshot_path, config_path="vision_config.yaml"):
    """
    从横向窄条截图识别手牌并给出效率分析。
    无需配置坐标，自动定位牌位 + 多尺度模板匹配。
    """
    try:
        from mahjong_vision import (
            VisionError,
            codes_to_counts,
            format_state,
            is_hand_strip,
            ordered_codes,
            recognize_hand_strip,
            tile_code_to_name,
        )
    except ImportError as e:
        return (
            "[截图识别不可用]\n"
            f"无法载入 mahjong_vision.py: {e}\n"
            "请确认文件在同一目录。"
        )

    try:
        if not is_hand_strip(screenshot_path):
            # 不是横向窄条，退回普通识别
            return report_image(screenshot_path, config_path)
        state = recognize_hand_strip(screenshot_path, config_path)
        hand_codes = ordered_codes(
            state.hand + ([state.drawn_tile] if state.drawn_tile else [])
        )
        counts = codes_to_counts(hand_codes)
    except VisionError as e:
        return f"[截图识别失败]\n{e}"

    lines = [format_state(state), "-" * 53]
    n = sum(counts)
    lines.append(
        f"识别到自家 {n} 张: "
        + " ".join(tile_code_to_name(c) for c in hand_codes)
    )
    if n == 13:
        lines.append(report_13(counts))
    elif n == 14:
        lines.append(report_14(counts))
        lines.append("")
        lines.append(defense_summary(state))
    else:
        lines.append(f"暂不能分析 {n} 张手牌。")
    return "\n".join(lines)


def defense_summary(state):
    """基于截图状态给出简洁防守提示。"""
    try:
        from mahjong_vision import tile_code_to_name
    except ImportError:
        return ""

    high_risk = [p for p in state.players.values() if p.risk_level == "高"]
    mid_risk = [p for p in state.players.values() if p.risk_level == "中"]
    lines = ["防守/读牌提示:"]
    if not high_risk and not mid_risk:
        lines.append("  当前未识别到立直或明显高压副露；上面的建议主要按牌效率排序。")
        return "\n".join(lines)

    for player in high_risk + mid_risk:
        safe = "、".join(tile_code_to_name(c) for c in player.discards[-6:]) or "暂无"
        danger = "、".join(tile_code_to_name(c) for c in player.danger_tiles[:8]) or "暂无"
        lines.append(f"  {player.seat}: 风险{player.risk_level}；近巡现物 {safe}；危险候选 {danger}。")
    lines.append("  注: 当前危险度是启发式估计，尚未做完整筋/壁/牌型概率模型。")
    return "\n".join(lines)


def run_interactive():
    print(BANNER)
    pending = None          # 用户在“重新输入”提示处直接粘的新牌, 留到下一轮处理
    while True:
        # 取本轮要分析的输入
        if pending is not None:
            text, pending = pending, None
        else:
            try:
                text = input("请输入手牌, 按 Enter 分析 > ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\n再见。")
                return

        if text.lower() in ("q", "quit", "exit"):
            print("再见。")
            return
        if not text:
            continue

        if text.lower().startswith("img "):
            screenshot_path = text[4:].strip().strip('"').strip("'")
            print()
            print(report_image(screenshot_path))
            print("=" * 53)
            try:
                again = input(
                    "\n[重新输入] 按 Enter 输入新牌/截图  |  直接粘新内容也行  |  q 退出 > "
                ).strip()
            except (EOFError, KeyboardInterrupt):
                print("\n再见。")
                return
            if again.lower() in ("q", "quit", "exit"):
                print("再见。")
                return
            if again:
                pending = again
            print()
            continue

        try:
            counts, _ = parse_hand(text)
        except ParseError as e:
            print(f"\n[输入有误] {e}\n请重新输入。\n")
            continue

        # 输出分析结果
        n = sum(counts)
        print(f"\n已确认 {n} 张: {format_tiles(counts)}")
        print("-" * 53)
        if n == 13:
            print(report_13(counts))
        else:
            print(report_14(counts))
        print("=" * 53)

        # “重新输入”按钮: 按 Enter 重来; 直接粘新牌也行; q 退出
        try:
            again = input(
                "\n[重新输入] 按 Enter 输入新牌  |  直接粘一副新牌也行  |  q 退出 > "
            ).strip()
        except (EOFError, KeyboardInterrupt):
            print("\n再见。")
            return
        if again.lower() in ("q", "quit", "exit"):
            print("再见。")
            return
        if again:
            pending = again     # 用户直接给了新牌, 下一轮直接分析
        print()


# ---------------------------------------------------------------------------
# 自检 (python mahjong_efficiency.py --test)
# ---------------------------------------------------------------------------
def _c(text):
    return parse_hand(text)[0]


def run_tests():
    cases = []

    def add(desc, text, fn, expected):
        cases.append((desc, text, fn, expected))

    # 标准型向听
    add("完成型 (和牌, -1)", "1m 2m 3m 4m 5m 6m 7m 8m 9m 1p 1p 2s 3s 4s", shanten, -1)
    add("单骑听牌 (0)", "1m 2m 3m 4m 5m 6m 7m 8m 9m 2s 3s 4s 5s", shanten, 0)
    add("两面听牌 (0)", "1m 2m 3m 4m 5m 6m 7m 8m 9m 1p 1p 2s 3s", shanten, 0)
    add("一向听", "1m 2m 3m 4m 5m 6m 7m 8m 9m 1p 1p 2s 5s", shanten, 1)
    # 七对子
    add("七对子和牌 (-1)", "1m 1m 3m 3m 5p 5p 7p 7p 9s 9s a1 a1 b2 b2", shanten, -1)
    add("七对子单听 (0)", "1m 1m 3m 3m 5p 5p 7p 7p 9s 9s a1 a1 b2", shanten, 0)
    add("七对子一向听", "1m 1m 3m 3m 5p 5p 7p 7p 9s 9s a1 b2 b3", shanten, 1)
    # 国士无双
    add("国士十三面 (0)", "1m 9m 1p 9p 1s 9s a1 a2 a3 a4 b1 b2 b3", shanten, 0)
    add("国士单听 (0)", "1m 9m 1p 9p 1s 9s a1 a2 a3 a4 b1 b2 b2", shanten, 0)
    add("国士一向听", "1m 9m 1p 9p 1s 9s a1 a2 a3 a4 b1 b2 5s", shanten, 1)

    passed = 0
    for desc, text, fn, expected in cases:
        got = fn(_c(text))
        ok = got == expected
        passed += ok
        flag = "OK " if ok else "FAIL"
        print(f"[{flag}] {desc}: 期望 {expected}, 实得 {got}")

    # 进张计数检查: 单骑听 5s, 应只听 5s, 4 - 1(已有0) = 4... 这里 5s 在手 1 张? 不在.
    # 用经典两面: 1m2m3m4m5m6m7m8m9m 1p1p 2s3s -> 听 1s/4s, 各 4 张 = 8 张
    counts = _c("1m 2m 3m 4m 5m 6m 7m 8m 9m 1p 1p 2s 3s")
    tiles, total = ukeire(counts)
    want = 8
    ok = total == want
    passed += ok
    print(f"[{'OK ' if ok else 'FAIL'}] 两面听张数: 期望 {want}, 实得 {total} ({format_tile_list(tiles)})")

    print(f"\n通过 {passed}/{len(cases) + 1} 项。")


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "--test":
        run_tests()
    elif len(sys.argv) > 2 and sys.argv[1] in ("--image", "--img"):
        config = "vision_config.yaml"
        if "--vision-config" in sys.argv:
            pos = sys.argv.index("--vision-config")
            if pos + 1 < len(sys.argv):
                config = sys.argv[pos + 1]
        print(report_image(sys.argv[2], config))
    else:
        run_interactive()
