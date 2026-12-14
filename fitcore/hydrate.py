"""fitcore.hydrate — check --hydrate：只读回查 DATA 快照，拼出确定性的图文与购买信息。"""

import json
import re

from . import paths as P
from .tables import as_list, is_placeholder_url, load_items, load_looks, parse_price_cell, read_table
from .frontmatter import FrontmatterError, parse_frontmatter
from .cards import load_entity_index, type_of_id


# DATA 上游快照（只读 JSON，不调用 DATA 代码）：卡片写了「源ID」时按 sha256 核对，check --hydrate 回表出图
DATA_SNAPSHOTS = {
    "look": "snapshot.json", "item": "items_snapshot.json",
    "home": "home_snapshot.json", "arch": "arch_snapshot.json",
    "aesthetic": "concepts_snapshot.json", "idea": "concepts_snapshot.json", "person": "persons_snapshot.json",
}
DATA_READY = {"approved", "featured"}
_DATA_CACHE = {}
P.on_reset(_DATA_CACHE.clear)


def load_data_snapshot(ctype):
    """返回 {DATA id: 记录}；DATA 快照不存在时返回 None（新 clone 或没有 DATA 时跳过核对）。"""
    name = DATA_SNAPSHOTS.get(ctype)
    if not name:
        return None
    path = P.ROOT / "DATA" / "data" / name
    if path not in _DATA_CACHE:
        if not path.exists():
            _DATA_CACHE[path] = None
        else:
            raw = json.loads(path.read_text(encoding="utf-8"))
            recs = raw if isinstance(raw, list) else next((v for v in raw.values() if isinstance(v, list)), [])
            _DATA_CACHE[path] = {str(r.get("id")): r for r in recs if isinstance(r, dict)}
    return _DATA_CACHE[path]


def _lookup_data_record(ctype, src_id, sha12=""):
    """优先按 源ID 查 DATA 快照；若 ID 漂移则按 sha256 前缀反查。返回 (record, drifted)。"""
    snap = load_data_snapshot(ctype)
    if snap is None:
        return None, False
    if src_id and src_id in snap:
        return snap[src_id], False
    sha = (sha12 or "").strip().lower()
    if sha:
        for rec in snap.values():
            if str(rec.get("sha256", "")).lower().startswith(sha):
                return rec, bool(src_id and str(rec.get("id")) != src_id)
    return None, False


def _to_fitmvp_data_path(rel):
    rel = (rel or "").strip()
    if not rel:
        return ""
    if rel.startswith("DATA/data/"):
        return rel
    return f"DATA/data/{rel.lstrip('/')}"


V3_ORIGIN_RE = re.compile(r"原图[：:]\s*`([^`]+)`")
V3_SRC_ID_RE = re.compile(r"源\s*ID[：:]\s*([A-Za-z0-9_.\-]+)")
V3_SHA_RE = re.compile(r"sha256\s+([0-9a-fA-F]{12,64})")


def _load_sources_by_card():
    """按派生卡片号索引 looks_db/sources.md（兜底反查用）。"""
    p = P.ROOT / "looks_db" / "sources.md"
    if not p.exists():
        return {}
    out = {}
    try:
        for r in read_table(p, "源 ID"):
            cid = (r.get("派生卡片") or "").strip()
            if cid and cid != "-":
                out[cid] = r
    except ValueError:
        return {}
    return out


def _extract_card_provenance(card_path, look_id=None, sources_map=None):
    """只读单张已通过校验的卡片，提取 (源ID, sha256, 原图, 许可, source)。"""
    prov = {"source_id": "", "sha256": "", "image_path": "", "license_note": "", "source_page_url": ""}
    p = P.ROOT / card_path if card_path else None
    if p and p.is_file():
        text = p.read_text(encoding="utf-8")
        try:
            fm, _ = parse_frontmatter(text)
        except FrontmatterError:
            fm = None
        if fm:
            prov["source_id"] = str(fm.get("源ID") or "").strip()
            prov["sha256"] = str(fm.get("sha256") or "").strip().lower()
            prov["image_path"] = str(fm.get("原图") or "").strip()
            prov["license_note"] = str(fm.get("许可") or "").strip()
            prov["source_page_url"] = str(fm.get("source") or "").strip()
        else:
            head = "\n".join(text.splitlines()[:12])
            m = V3_ORIGIN_RE.search(head)
            if m:
                prov["image_path"] = m.group(1).strip()
            m = V3_SRC_ID_RE.search(head)
            if m:
                prov["source_id"] = m.group(1).strip()
            m = V3_SHA_RE.search(head)
            if m:
                prov["sha256"] = m.group(1).strip().lower()
    if look_id and sources_map and look_id in sources_map:
        row = sources_map[look_id]
        if not prov["source_id"]:
            prov["source_id"] = (row.get("源 ID") or "").strip()
        if not prov["sha256"]:
            prov["sha256"] = (row.get("sha256") or "").strip().lower()
        if not prov["image_path"]:
            prov["image_path"] = (row.get("原图路径") or "").strip()
        if not prov["source_page_url"]:
            prov["source_page_url"] = (row.get("来源页") or "").strip()
    return prov


def _hydrate_look(lid, looks, sources_map):
    row = looks.get(lid) or {}
    card_path = row.get("文件路径", "")
    prov = _extract_card_provenance(card_path, look_id=lid, sources_map=sources_map)
    rec, drifted = _lookup_data_record("look", prov["source_id"], prov["sha256"])
    warnings = []
    data_ready = True
    if rec is not None:
        if drifted:
            warnings.append(f"Look {lid} 源ID「{prov['source_id']}」已漂移，按 sha256 校准为「{rec.get('id')}」")
        src_id = str(rec.get("id") or prov["source_id"])
        sha12 = str(rec.get("sha256") or prov["sha256"])[:12]
        img = _to_fitmvp_data_path(rec.get("image_path") or prov["image_path"])
        thumb = _to_fitmvp_data_path(rec.get("thumb_path") or "")
        status = str(rec.get("curation_status") or "")
        if status and status not in DATA_READY:
            data_ready = False
            warnings.append(f"Look {lid}（{src_id}）在 DATA 状态为「{status}」，禁止对外展示")
        brand = str(rec.get("brand") or "")
        season = str(rec.get("season") or "")
        url = str(rec.get("source_page_url") or prov["source_page_url"])
        color_reliable = rec.get("color_reliable")
        lic = str(rec.get("license_note") or prov["license_note"])
    else:
        src_id, sha12 = prov["source_id"], prov["sha256"][:12]
        img, thumb, status, brand, season = prov["image_path"], "", "", "", ""
        url, color_reliable, lic = prov["source_page_url"], None, prov["license_note"]
        if load_data_snapshot("look") is not None and (src_id or sha12):
            data_ready = False
            warnings.append(f"Look {lid}（{src_id or sha12}）在 DATA/data/snapshot.json 中未找到")
    img_exists = bool(img) and (P.ROOT / img).is_file()
    if not img:
        warnings.append(f"Look {lid} 缺少原图路径")
    elif not img_exists:
        warnings.append(f"Look {lid} 原图文件不存在：{img}")
    return {
        "id": lid,
        "card_path": card_path,
        "style": row.get("风格", ""),
        "scene": row.get("适用场景", ""),
        "temp": row.get("温区", ""),
        "source_id": src_id,
        "sha256": sha12,
        "brand": brand,
        "season": season,
        "image_path": img,
        "thumb_path": thumb,
        "source_page_url": url,
        "curation_status": status,
        "color_reliable": color_reliable,
        "license_note": lic,
        "image_exists": img_exists,
        "data_ready": data_ready,
        "warnings": warnings,
    }


def _hydrate_item(iid, items, looks, look_cache, preferred_look_ids, sources_map):
    row = items.get(iid) or {}
    card_path = row.get("文件路径") or f"items_db/{iid}.md"
    has_card = (P.ROOT / card_path).is_file()
    prov = _extract_card_provenance(card_path) if has_card else {
        "source_id": "", "sha256": "", "image_path": "", "license_note": "", "source_page_url": ""
    }
    rec, drifted = _lookup_data_record("item", prov["source_id"], prov["sha256"]) if (prov["source_id"] or prov["sha256"]) else (None, False)
    base = {
        "id": iid,
        "category": row.get("品类", ""),
        "description": row.get("单品描述（版型+特征）", ""),
        "color_family": row.get("主色_色系", ""),
        "color_detail": row.get("主色_具体", ""),
        "material": row.get("材质与厚度属性", ""),
        "temp_layer": row.get("适用温区层", ""),
        "linked_looks": [x.strip() for x in (row.get("关联 Look IDs") or "").split("/") if x.strip()],
    }
    warnings = []
    # V5 购买信息：先取卡片（索引行），DATA 有值时覆盖
    card_price = parse_price_cell(row.get("价格"))
    card_url = row.get("购买链接", "")
    purchase = {
        "brand": "" if row.get("品牌", "—") == "—" else row.get("品牌", ""),
        "price_amount": card_price[0] if card_price else None,
        "price_currency": card_price[1] if card_price else "",
        "product_url": "" if card_url == "—" else card_url,
    }
    if rec is not None or prov["image_path"]:
        data_ready = True
        if rec is not None:
            if drifted:
                warnings.append(f"单品 {iid} 源ID「{prov['source_id']}」已漂移，按 sha256 校准为「{rec.get('id')}」")
            src_id = str(rec.get("id") or prov["source_id"])
            sha12 = str(rec.get("sha256") or prov["sha256"])[:12]
            img = _to_fitmvp_data_path(rec.get("image_path") or prov["image_path"])
            thumb = _to_fitmvp_data_path(rec.get("thumb_path") or "")
            status = str(rec.get("curation_status") or "")
            if status and status not in DATA_READY:
                data_ready = False
                warnings.append(f"单品 {iid}（{src_id}）在 DATA 状态为「{status}」，禁止对外展示")
            shot_type = str(rec.get("item_shot_type") or "")
            product_name = str(rec.get("product_name") or "")
            product_url = str(rec.get("product_url") or purchase["product_url"] or "")
            link_kind = "product" if product_url else "source_page"
            product_url = product_url or str(rec.get("source_page_url") or prov["source_page_url"])
            materials_raw = str(rec.get("materials_raw") or "")
            color_name_raw = str(rec.get("color_name_raw") or "")
            price_amount = rec.get("price_amount")
            price_currency = str(rec.get("price_currency") or "")
            if price_amount in (None, ""):
                price_amount, price_currency = purchase["price_amount"], purchase["price_currency"]
            if rec.get("brand") and not purchase["brand"]:
                purchase["brand"] = str(rec.get("brand"))
            lic = str(rec.get("license_note") or prov["license_note"])
        else:
            src_id, sha12 = prov["source_id"], prov["sha256"][:12]
            img, thumb, status, shot_type = prov["image_path"], "", "", ""
            product_name, product_url, materials_raw, color_name_raw = "", purchase["product_url"] or prov["source_page_url"], "", ""
            link_kind = "product" if purchase["product_url"] else "source_page"
            price_amount, price_currency, lic = purchase["price_amount"], purchase["price_currency"], prov["license_note"]
        img_exists = bool(img) and (P.ROOT / img).is_file()
        if not img_exists:
            warnings.append(f"单品 {iid} 原图文件不存在：{img}")
        link_ready = not is_placeholder_url(product_url)
        if not link_ready:
            if product_url:
                warnings.append(f"单品 {iid} 的链接「{product_url}」是占位地址，按「链接待补」处理")
            product_url = ""
            link_kind = ""
        return {
            **base,
            "image_source": "item_asset",
            "item_shot_type": shot_type,
            "source_id": src_id,
            "sha256": sha12,
            "product_name": product_name,
            "product_url": product_url,
            "materials_raw": materials_raw,
            "color_name_raw": color_name_raw,
            "price_amount": price_amount,
            "price_currency": price_currency,
            "brand": purchase["brand"],
            "link_ready": link_ready,
            "link_kind": link_kind,
            "image_path": img,
            "thumb_path": thumb,
            "source_page_url": product_url,
            "curation_status": status,
            "license_note": lic,
            "image_exists": img_exists,
            "data_ready": data_ready,
            "display_hint": f"独立单品图：{base['category']}（{base['color_detail'] or base['color_family']}）",
            "warnings": warnings,
        }

    # 无独立单品图时，优雅回退到关联 Look 的原图
    fallback_lid = next((lid for lid in preferred_look_ids if lid in base["linked_looks"]), None)
    if not fallback_lid and base["linked_looks"]:
        fallback_lid = base["linked_looks"][0]
    if fallback_lid and fallback_lid in looks:
        if fallback_lid not in look_cache:
            look_cache[fallback_lid] = _hydrate_look(fallback_lid, looks, sources_map)
        lk = look_cache[fallback_lid]
        # 卡片有真实购买链接用卡片的；否则回退到出处 Look 的来源页（品牌页，不是商品页）
        fb_warn = list(lk["warnings"])
        if purchase["product_url"] and not is_placeholder_url(purchase["product_url"]):
            link_url, link_kind = purchase["product_url"], "product"
        else:
            if purchase["product_url"]:
                fb_warn.append(f"单品 {iid} 的链接「{purchase['product_url']}」是占位地址，按「链接待补」处理")
            link_url, link_kind = lk["source_page_url"], "look_page"
        link_ready = not is_placeholder_url(link_url)
        if not link_ready:
            link_url, link_kind = "", ""
        return {
            **base,
            "brand": purchase["brand"],
            "price_amount": purchase["price_amount"],
            "price_currency": purchase["price_currency"],
            "product_url": link_url,
            "link_ready": link_ready,
            "link_kind": link_kind,
            "image_source": "look_fallback",
            "fallback_look_id": fallback_lid,
            "source_id": lk["source_id"],
            "sha256": lk["sha256"],
            "image_path": lk["image_path"],
            "thumb_path": lk["thumb_path"],
            "source_page_url": lk["source_page_url"],
            "curation_status": lk["curation_status"],
            "license_note": lk["license_note"],
            "image_exists": lk["image_exists"],
            "data_ready": lk["data_ready"],
            "display_hint": f"参考 Look #{fallback_lid} 图中的「{base['category']}：{base['description']}」",
            "warnings": fb_warn,
        }
    warnings.append(f"单品 {iid} 既无独立单品图，也无可用关联 Look")
    return {
        **base,
        "brand": purchase["brand"],
        "price_amount": purchase["price_amount"],
        "price_currency": purchase["price_currency"],
        "product_url": "",
        "link_ready": False,
        "link_kind": "",
        "image_source": "missing",
        "source_id": "",
        "sha256": "",
        "image_path": "",
        "thumb_path": "",
        "source_page_url": "",
        "curation_status": "",
        "license_note": "",
        "image_exists": False,
        "data_ready": False,
        "display_hint": "暂无可用图片",
        "warnings": warnings,
    }


def _hydrate_entity(eid, erow):
    ctype = type_of_id(eid)
    card_path = erow.get("文件路径", "")
    prov = _extract_card_provenance(card_path)
    rec, drifted = _lookup_data_record(ctype, prov["source_id"], prov["sha256"]) if ctype else (None, False)
    warnings = []
    data_ready = True
    if rec is not None:
        if drifted:
            warnings.append(f"实体 {eid} 源ID「{prov['source_id']}」已漂移，按 sha256 校准为「{rec.get('id')}」")
        src_id = str(rec.get("id") or prov["source_id"])
        sha12 = str(rec.get("sha256") or prov["sha256"])[:12]
        img = _to_fitmvp_data_path(rec.get("image_path") or prov["image_path"])
        thumb = _to_fitmvp_data_path(rec.get("thumb_path") or "")
        status = str(rec.get("curation_status") or "")
        if status and status not in DATA_READY:
            data_ready = False
            warnings.append(f"实体 {eid}（{src_id}）在 DATA 状态为「{status}」，禁止对外展示")
        url = str(rec.get("source_page_url") or prov["source_page_url"])
        lic = str(rec.get("license_note") or prov["license_note"])
    else:
        src_id, sha12 = prov["source_id"], prov["sha256"][:12]
        img, thumb, status = prov["image_path"], "", ""
        url, lic = prov["source_page_url"], prov["license_note"]
    img_exists = bool(img) and (P.ROOT / img).is_file()
    if img and not img_exists:
        warnings.append(f"实体 {eid} 原图文件不存在：{img}")
    return {
        "id": eid,
        "type": ctype or "",
        "title": erow.get("标题", ""),
        "card_path": card_path,
        "source_id": src_id,
        "sha256": sha12,
        "image_path": img,
        "thumb_path": thumb,
        "source_page_url": url,
        "curation_status": status,
        "license_note": lic,
        "image_exists": img_exists,
        "data_ready": data_ready,
        "warnings": warnings,
    }


def hydrate_result(payload):
    """校验通过后，按 源ID / sha256 只读回查 DATA 快照，拼出确定性的图文渲染 JSON。"""
    looks, items = load_looks(), load_items()
    sources_map = _load_sources_by_card()
    look_ids = [str(x) for x in as_list(payload.get("look_ids"))]
    item_ids = [str(x) for x in as_list(payload.get("item_ids"))]
    anchor_ids = [str(x) for x in as_list(payload.get("anchor_item_ids"))]
    entity_ids = [str(x) for x in as_list(payload.get("entity_ids"))]

    look_cache = {}
    h_looks = []
    for lid in look_ids:
        if lid not in look_cache:
            look_cache[lid] = _hydrate_look(lid, looks, sources_map)
        h_looks.append(look_cache[lid])

    h_items = [_hydrate_item(iid, items, looks, look_cache, look_ids, sources_map) for iid in item_ids]
    h_anchors = [_hydrate_item(iid, items, looks, look_cache, look_ids, sources_map) for iid in anchor_ids]
    alt_ids = [str(x) for x in as_list(payload.get("alt_item_ids"))]
    h_alts = [_hydrate_item(iid, items, looks, look_cache, look_ids, sources_map) for iid in alt_ids]

    ent_idx = load_entity_index(entity_ids) if entity_ids else {}
    h_entities = [_hydrate_entity(eid, ent_idx.get(eid) or {}) for eid in entity_ids]

    all_entries = h_looks + h_items + h_anchors + h_alts + h_entities
    all_warnings = []
    for e in all_entries:
        for w in e.get("warnings", []):
            if w not in all_warnings:
                all_warnings.append(w)
    media_ready = all(e.get("data_ready", True) and e.get("image_exists", False) for e in all_entries)
    return {
        "media_ready": media_ready,
        "warnings": all_warnings,
        "looks": h_looks,
        "items": h_items,
        "anchors": h_anchors,
        "alts": h_alts,
        "entities": h_entities,
    }
