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
# 手牌结构分解
# ---------------------------------------------------------------------------
def decompose_hand(counts):
    """
    把手牌分解成面子、搭子、雀头、孤张，用于教学展示。
    返回一个 dict:
      melds:     [{type: '刻子'|'顺子', tiles: [idx,idx,idx]}, ...]
      partials:  [{type: '两面'|'边张'|'嵌张'|'对子', tiles: [idx,idx]}, ...]
      pair:      [idx, idx] | None   (雀头)
      isolated:  [idx, ...]
      shanten:   int
    同时返回 standard/chiitoitsu/kokushi 三种形态的分解。
    """
    c = counts[:]
    best_std = {"shanten": 8, "groups": None}

    def search_std(idx, melds, partials, has_pair, isolated):
        nonlocal best_std
        while idx < 34 and c[idx] == 0:
            idx += 1
        if idx == 34:
            t = len(partials)
            if len(melds) + t > 4:
                t = 4 - len(melds)
            sh = (4 - len(melds)) * 2 - t - (1 if has_pair else 0)
            # 同向听时优先选面子多、搭子类型好的
            if sh < best_std["shanten"] or (
                sh == best_std["shanten"]
                and _decomp_score(melds, partials, has_pair, isolated)
                > _decomp_score(
                    best_std["groups"]["melds"] if best_std["groups"] else [],
                    best_std["groups"]["partials"] if best_std["groups"] else [],
                    best_std["groups"]["pair"] is not None if best_std["groups"] else False,
                    best_std["groups"]["isolated"] if best_std["groups"] else [],
                )
            ):
                best_std["shanten"] = sh
                best_std["groups"] = {
                    "melds": [dict(m) for m in melds],
                    "partials": [dict(p) for p in partials],
                    "pair": list(has_pair) if isinstance(has_pair, list) else None,
                    "isolated": list(isolated),
                }
            return

        sp = suit_pos(idx)

        # 1) 刻子
        if c[idx] >= 3:
            c[idx] -= 3
            search_std(
                idx,
                melds + [{"type": "刻子", "tiles": [idx, idx, idx]}],
                partials,
                has_pair,
                isolated,
            )
            c[idx] += 3

        # 2) 顺子
        if is_suit(idx) and sp <= 6 and c[idx + 1] > 0 and c[idx + 2] > 0:
            c[idx] -= 1; c[idx + 1] -= 1; c[idx + 2] -= 1
            search_std(
                idx,
                melds + [{"type": "顺子", "tiles": [idx, idx + 1, idx + 2]}],
                partials,
                has_pair,
                isolated,
            )
            c[idx] += 1; c[idx + 1] += 1; c[idx + 2] += 1

        # 3) 雀头
        if c[idx] >= 2 and not has_pair:
            c[idx] -= 2
            search_std(idx, melds, partials, [idx, idx], isolated)
            c[idx] += 2

        # 4) 对子搭子
        if c[idx] >= 2:
            c[idx] -= 2
            search_std(
                idx,
                melds,
                partials + [{"type": "对子", "tiles": [idx, idx]}],
                has_pair,
                isolated,
            )
            c[idx] += 2

        # 5) 两面 / 边张搭子
        if is_suit(idx) and sp <= 7 and c[idx + 1] > 0:
            is_penchan = sp == 0 or sp == 7
            c[idx] -= 1; c[idx + 1] -= 1
            search_std(
                idx,
                melds,
                partials
                + [
                    {
                        "type": "边张" if is_penchan else "两面",
                        "tiles": [idx, idx + 1],
                    }
                ],
                has_pair,
                isolated,
            )
            c[idx] += 1; c[idx + 1] += 1

        # 6) 嵌张搭子
        if is_suit(idx) and sp <= 6 and c[idx + 2] > 0:
            c[idx] -= 1; c[idx + 2] -= 1
            search_std(
                idx,
                melds,
                partials + [{"type": "嵌张", "tiles": [idx, idx + 2]}],
                has_pair,
                isolated,
            )
            c[idx] += 1; c[idx + 2] += 1

        # 7) 孤张
        c[idx] -= 1
        search_std(idx, melds, partials, has_pair, isolated + [idx])
        c[idx] += 1

    search_std(0, [], [], False, [])

    # 七对子分解
    pairs_7 = []
    for i in range(34):
        if c[i] >= 2:
            pairs_7.append(i)
    sh_7 = shanten_chiitoitsu(c)

    # 国士分解
    kokushi_tiles = [i for i in TERMINALS_HONORS if c[i] >= 1]
    kokushi_pair = [i for i in TERMINALS_HONORS if c[i] >= 2]
    sh_13 = shanten_kokushi(c)

    return {
        "standard": best_std["groups"],
        "shanten_std": best_std["shanten"],
        "chiitoitsu": {"pairs": pairs_7},
        "shanten_7": sh_7,
        "kokushi": {"have": kokushi_tiles, "pair": kokushi_pair},
        "shanten_13": sh_13,
        "shanten": min(best_std["shanten"], sh_7, sh_13),
    }


def _decomp_score(melds, partials, has_pair, isolated):
    """对一种分解方式打分 (越高越好)，用于在同向听数下选择最佳分解。"""
    score = 0
    score += len(melds) * 100  # 面子越多越好
    # 搭子类型: 两面 > 嵌张 > 边张 > 对子
    type_rank = {"两面": 4, "嵌张": 3, "边张": 2, "对子": 1}
    for p in partials:
        score += type_rank.get(p["type"], 0) * 10
    if has_pair:
        score += 50  # 有雀头加分
    score -= len(isolated) * 5  # 孤张扣分
    return score


def describe_decomposition(decomp):
    """
    返回手牌结构的中文描述。
    decomp 是 decompose_hand() 的返回值。
    """
    lines = []
    g = decomp["standard"]
    if g is None:
        return "（无法分解）"

    if g["melds"]:
        meld_strs = []
        for m in g["melds"]:
            names = " ".join(tile_to_name(t) for t in m["tiles"])
            meld_strs.append(f"  [{names}] {m['type']}")
        lines.append("✅ 面子:")
        lines.extend(meld_strs)

    if g["pair"]:
        names = " ".join(tile_to_name(t) for t in g["pair"])
        lines.append(f"👥 雀头: [{names}]")

    if g["partials"]:
        part_strs = []
        for p in g["partials"]:
            names = " ".join(tile_to_name(t) for t in p["tiles"])
            part_strs.append(f"  [{names}] {p['type']}")
        lines.append("🔧 搭子:")
        lines.extend(part_strs)

    if g["isolated"]:
        names = " ".join(tile_to_name(t) for t in g["isolated"])
        lines.append(f"🗑️ 孤张: [{names}]")

    # 统计
    n_melds = len(g["melds"])
    n_partials = len(g["partials"])
    n_isolated = len(g["isolated"])
    has_pair = g["pair"] is not None

    summary_parts = []
    if n_melds > 0:
        summary_parts.append(f"{n_melds} 组面子")
    if has_pair:
        summary_parts.append("1 组雀头")
    else:
        summary_parts.append("雀头未定")
    if n_partials > 0:
        summary_parts.append(f"{n_partials} 个搭子")
    if n_isolated > 0:
        summary_parts.append(f"{n_isolated} 张孤张")

    lines.append(f"📊 手牌构成: {'、'.join(summary_parts)}，{shanten_label(decomp['shanten'])}")

    return "\n".join(lines)


def compare_discards_decomp(orig_counts, my_discard, best_discard):
    """
    对比玩家弃牌与最优弃牌的结构差异。
    返回用于展示的对比数据。
    """
    # 复制 counts 并分别去掉两张牌
    c_my = orig_counts[:]
    c_my[my_discard] -= 1
    c_best = orig_counts[:]
    c_best[best_discard] -= 1

    dec_orig = decompose_hand(orig_counts)
    dec_my = decompose_hand(c_my)
    dec_best = decompose_hand(c_best)

    # 找出弃牌在原手牌结构中属于哪个组
    def find_group(dec, tile_idx):
        """在分解中找到 tile_idx 所属的组，返回 (group_type, group) 或 None"""
        g = dec.get("standard")
        if g is None:
            return None
        for m in g["melds"]:
            if tile_idx in m["tiles"]:
                return ("面子", m)
        if g["pair"] and tile_idx in g["pair"]:
            return ("雀头", {"type": "雀头", "tiles": g["pair"]})
        for p in g["partials"]:
            if tile_idx in p["tiles"]:
                return ("搭子", p)
        if tile_idx in g["isolated"]:
            return ("孤张", {"type": "孤张", "tiles": [tile_idx]})
        return None

    my_group = find_group(dec_orig, my_discard)
    best_group = find_group(dec_orig, best_discard)

    return {
        "orig": dec_orig,
        "my": {
            "discard": my_discard,
            "dec": dec_my,
            "broken_group": my_group,
        },
        "best": {
            "discard": best_discard,
            "dec": dec_best,
            "broken_group": best_group,
        },
    }


def explain_why(comparison, my_score, best_score):
    """
    基于对比数据生成自然语言解释。
    返回中文解释字符串。
    """
    parts = []

    my = comparison["my"]
    best = comparison["best"]
    orig = comparison["orig"]

    my_broken = my["broken_group"]
    best_broken = best["broken_group"]

    my_sh = my["dec"]["shanten"]
    best_sh = best["dec"]["shanten"]

    my_name = tile_to_name(my["discard"])
    best_name = tile_to_name(best["discard"])

    # 如果两者向听数不同
    if my_sh > best_sh:
        parts.append(
            f"打「{my_name}」会让向听数倒退到 {my_sh} 向听，"
            f"而打「{best_name}」维持在 {best_sh} 向听。"
        )

        if my_broken and my_broken[0] == "雀头":
            parts.append(
                f"核心问题：「{my_name}」是手牌中唯一的雀头。"
                f"拆掉雀头后手牌需要额外一步重新凑出一对，导致向听倒退。"
            )
        elif my_broken and my_broken[0] == "面子":
            parts.append(
                f"「{my_name}」属于一组完整面子，拆掉会直接破坏已经成型的面子。"
            )

        if best_broken and best_broken[0] == "搭子":
            bt = best_broken[1]
            bt_names = " ".join(tile_to_name(t) for t in bt["tiles"])
            weak_desc = {
                "边张": "只能等一张牌（4枚），是手牌中最弱的搭子",
                "嵌张": "也只能等一张牌（4枚），进张面较窄",
                "对子": "等自己凑刻子，进张面有限",
                "两面": "可以等两张牌（8枚），是较好的搭子",
            }
            desc = weak_desc.get(bt["type"], "搭子")
            parts.append(
                f"相比之下，「{best_name}」所在的 [{bt_names}] 是{bt['type']}{desc}，"
                f"放弃它对整体结构影响最小。"
            )
    elif my_sh == best_sh:
        # 同向听但进张数不同
        if my_score < best_score:
            parts.append(
                f"打「{my_name}」和打「{best_name}」都维持在 {my_sh} 向听，"
                f"但打「{best_name}」的有效进张更多。"
            )
            if my_broken and my_broken[0] == "搭子":
                mt = my_broken[1]
                mt_names = " ".join(tile_to_name(t) for t in mt["tiles"])
                parts.append(
                    f"打「{my_name}」丢掉了 [{mt_names}] {mt['type']}搭子，"
                    f"这个搭子的进张面比打「{best_name}」所放弃的更宽。"
                )
        else:
            parts.append(
                f"两者在向听数和进张数上基本相当，实战中再结合役种、安全度等因素取舍。"
            )

    # 添加手牌整体评价
    g = orig["standard"]
    if g:
        n_melds = len(g["melds"])
        n_partials = len(g["partials"])
        has_pair = g["pair"] is not None
        parts.append(
            f"\n💡 整体来看，这副手牌有 {n_melds} 组面子、"
            + (f"{n_partials} 个搭子、1 组雀头。" if has_pair else f"{n_partials} 个搭子，雀头未定。")
            + "选择弃牌时，应优先保留结构更完整的组合。"
        )

    return "\n".join(parts)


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
=====================================================
"""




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
    else:
        run_interactive()
