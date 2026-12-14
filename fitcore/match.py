"""fitcore.match — candidates 与双库对比 match。"""


from .tables import CATEGORIES, get_constraints, load_colors, load_items, load_looks, normalize_constraints, overlaps, parse_price_limit, parse_ranges, price_mark


# ---------- candidates ----------

def candidates(color, category, temp, limit):
    looks, items = load_looks(), load_items()
    families, synonyms = load_colors()
    errors, notes = [], []
    cons = {"色系": color, "品类": category, "温区": temp}
    colors, cats, temp, temp_ranges = normalize_constraints(cons, families, synonyms, errors, notes)
    if errors:
        return 2, errors, notes, [], []
    ok_items = [
        it for it in items.values()
        if (not colors or it["主色_色系"] in colors) and (not cats or it["品类"] in cats)
    ]
    ok_looks = [
        lk for lk in looks.values()
        if not temp_ranges or overlaps(parse_ranges(lk["温区"]), temp_ranges)
    ]
    if colors or cats:
        linked = set()
        for it in ok_items:
            linked |= set(it["关联 Look IDs"].split("/"))
        ok_looks = [lk for lk in ok_looks if lk["ID"] in linked]
        ok_look_ids = {lk["ID"] for lk in ok_looks}
        if temp_ranges:
            ok_items = [it for it in ok_items if set(it["关联 Look IDs"].split("/")) & ok_look_ids]
    return 0, [], notes, ok_items[:limit], ok_looks[:limit]


# ---------- match（V3 双库对比） ----------

LAYER_ORDER = {"✔": 0, "△": 1, "–": 2, "▽": 3}


def covers(look_ranges, q_ranges):
    return all(any(lo <= qlo and hi >= qhi for lo, hi in look_ranges) for qlo, qhi in q_ranges)


def split_layer(text):
    parts = [p.strip() for p in (text or "").split("·", 1)]
    return (parts + ["", ""])[:2]


def match(payload, top_items, top_looks):
    looks, items = load_looks(), load_items()
    families, synonyms = load_colors()
    errors, notes = [], []
    _, _, gtemp, gtemp_ranges = normalize_constraints(get_constraints(payload), families, synonyms, errors, notes)
    lq = payload.get("look_query") or {}
    qtemp = lq.get("温区") or ""
    q_ranges = parse_ranges(qtemp) if qtemp else []
    if qtemp and not q_ranges:
        errors.append(f"look_query 温区「{qtemp}」无法解析")

    price_limit = parse_price_limit(get_constraints(payload), errors)
    item_results, look_hits = [], {}
    price_excluded = 0
    for k, q in enumerate(payload.get("item_queries") or [], 1):
        cat = q.get("品类") or ""
        if cat and cat not in CATEGORIES:
            errors.append(f"item_queries[{k}] 品类「{cat}」不在枚举 {sorted(CATEGORIES)} 里")
        color = q.get("主色_色系") or ""
        if color and color != "待人工确认":
            if color in synonyms:
                color = synonyms[color]
            else:
                errors.append(f"item_queries[{k}] 颜色「{color}」不在 schema/colors.md 词表或同义词里")
        elif color == "待人工确认":
            color = ""
        q_pos, q_warm = split_layer(q.get("适用温区层"))
        rows = []
        for it in items.values():
            if cat and it["品类"] != cat:
                continue
            m_price = price_mark(it, price_limit)
            if m_price == "超限":
                price_excluded += 1
                continue
            i_pos, i_warm = split_layer(it["适用温区层"])
            m_color = "–" if not color else ("✔" if it["主色_色系"] == color else "✘")
            m_pos = "–" if not q_pos else ("✔" if i_pos == q_pos else "✘")
            m_warm = "–" if not q_warm or "待人工确认" in q_warm else ("✔" if i_warm == q_warm else "✘")
            score = 2 * (m_color == "✔") + (m_pos == "✔") + (m_warm == "✔")
            rows.append((score, it, m_color, m_pos, m_warm, m_price))
        rows.sort(key=lambda r: (-r[0], r[1]["Item ID"]))
        rows = rows[:top_items]
        for score, it, *_ in rows:
            if score <= 0:
                continue
            for lid in it["关联 Look IDs"].split("/"):
                best = look_hits.setdefault(lid, {})
                best[k] = max(best.get(k, 0), score)
        item_results.append((k, q, color, rows))
    if errors:
        return 2, errors, notes, [], [], 0
    if price_limit:
        notes.append(f"价格上限 {price_limit[0]:g} {price_limit[1]}：按价格淘汰单品 {price_excluded} 次；"
                     "「价格待补」「币种不同未比较」的单品保留，推荐时要如实说明")

    look_rows, excluded = [], 0
    for lid, lk in looks.items():
        lr = parse_ranges(lk["温区"])
        if gtemp_ranges and not overlaps(lr, gtemp_ranges):
            excluded += 1
            continue
        if not q_ranges:
            mark = "–"
        elif covers(lr, q_ranges):
            mark = "✔"
        elif overlaps(lr, q_ranges):
            mark = "△"
        else:
            mark = "▽"
        look_rows.append((sum(look_hits.get(lid, {}).values()), mark, lk))
    look_rows.sort(key=lambda r: (-r[0], LAYER_ORDER[r[1]], r[2]["ID"]))
    if item_results:
        look_rows = look_rows[:top_looks]
    return 0, [], notes, item_results, look_rows, excluded
