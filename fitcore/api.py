"""fitcore.api — 给后端用的 JSON 友好入口（输入输出都是可直接 json.dumps 的 dict）。

- run_check：校验结构化结果块，可选回表。和 `validate_ids.py check --json [--hydrate]` 的输出完全一致。
- run_match：双库对比。内容和 `validate_ids.py match` 的文本输出一致，只是改成结构化字段。
"""

from .check import check
from .hydrate import hydrate_result
from .match import match


def run_check(payload, hydrate=False, strict_media=False):
    """返回 {"ok", "code", "notes", "reasons"[, "hydrated"]}。

    code：0 通过 / 1 不通过 / 2 输入错误。hydrate=True 且校验通过时附 hydrated（价格、链接、图片）。
    strict_media=True 时，回表后有图片缺失或上游状态不可用也算不通过（code=1）。
    """
    code, reasons, notes = check(payload)
    hydrated = hydrate_result(payload) if (code == 0 and hydrate) else None
    if code == 0 and hydrated and strict_media and not hydrated["media_ready"]:
        code = 1
        reasons = reasons + hydrated["warnings"]
    out = {"ok": code == 0, "code": code, "notes": notes, "reasons": reasons}
    if hydrated is not None:
        out["hydrated"] = hydrated
    return out


def run_match(payload, top_items=8, top_looks=10):
    """返回 {"ok", "code", "notes", "reasons", "items", "looks", "excluded", "empty"}。

    items：每个单品查询一组 {"key", "query", "color", "candidates"}，
      candidates 的每项是 {"score", "item"（索引行）, "color_mark", "layer_mark", "warmth_mark", "price_mark"}。
    looks：{"hits"（单品匹配分）, "temp_mark"（✔ 覆盖 / △ 部分重叠 / ▽ 无交集 / – 未给温区）, "look"（索引行）}。
    excluded：按硬约束温区淘汰的 Look 数。empty：两库都没有候选。
    """
    code, reasons, notes, item_results, look_rows, excluded = match(payload, top_items, top_looks)
    items = [
        {
            "key": k,
            "query": q,
            "color": color,
            "candidates": [
                {"score": score, "item": it, "color_mark": mc, "layer_mark": mp, "warmth_mark": mw, "price_mark": mpr}
                for score, it, mc, mp, mw, mpr in rows
            ],
        }
        for k, q, color, rows in item_results
    ]
    looks = [{"hits": hits, "temp_mark": mark, "look": lk} for hits, mark, lk in look_rows]
    empty = code == 0 and not looks and not any(g["candidates"] for g in items)
    return {"ok": code == 0, "code": code, "notes": notes, "reasons": reasons,
            "items": items, "looks": looks, "excluded": excluded, "empty": empty}
