#!/usr/bin/env python3
"""FitMVP · 推荐结果校验、卡片体检、索引生成、意图评测（仅标准库）。

在线导购用的 check / candidates / match 只读各库 index.md 和 schema/ 词表，
不打开任何卡片正文，符合 CLAUDE.md 的检索铁律。
离线维护用的 lint / index（V4）会逐张读取卡片的 frontmatter，只在入库、体检、
重建索引时使用，永远不在导购检索中调用。intent（V4）只读 eval/gold/intent/*.json
和模型输出的意图块；gold 把 eval/gold/ 的 JSON 生成为 eval/*-gold.md 里的表格。

全局参数：--root DIR  指定项目根目录（默认是本脚本的上一级，测试时用）。

用法
----
1) 校验 skills/02 输出的结构化结果块（文件或 stdin）：
     python3 scripts/validate_ids.py check result.json
     python3 scripts/validate_ids.py check - <<'JSON' ... JSON

   JSON 格式：
     {
       "query": "用户原话（可选，仅记录）",
       "constraints": {"色系": ["驼卡其色系"], "品类": ["外套"], "温区": "16–25℃"},
       "look_ids": ["001", "013"],
       "item_ids": ["ITM-001"],
       "anchor_item_ids": ["ITM-048"]
     }
   constraints（硬约束）中任一键缺省或为 null / 空列表 = 该维度不设约束。
   兼容 V2：旧结果块里的 "gui" 键按 constraints 读取。
   constraints 只写用户明说的硬约束；推断条件写在 inferred 等其他键里，脚本不校验。
   anchor_item_ids（V3，可选）：用户单品在库里的对应款。只校验存在、且属于某个推荐 Look，
   不受 constraints 色系 / 品类约束（锚点和推荐单品通常颜色、品类都不同）。
   alt_item_ids（V6.1，可选）：库内缺口时给的近似替代。只在 constraints 有色系、且没有任何
   单品满足这个色系时使用；校验存在、品类与价格上限、属于某个推荐 Look，不校验色系，
   并且必须真的不是用户要的色系（满足色系的应写进 item_ids）。回答里要说明不是用户要的颜色。
   色系可写受控词表里的色系名，也可写同义词（如「驼色」），脚本按词表归一。

2) 按硬约束列出合法候选（重选时用，替代模型自己理解颜色文本）：
     python3 scripts/validate_ids.py candidates --color 驼色 --category 外套 --temp 12–18℃

3) 双库对比（V3）：把用户输入即时拆成的结构化查询，同时和两张索引比对：
     python3 scripts/validate_ids.py match - <<'JSON' ... JSON

   JSON 格式（字段名与两张索引的列名一致）：
     {
       "constraints": {"温区": "5℃"},
       "look_query": {"温区": "12–20℃"},
       "item_queries": [
         {"角色": "持有", "品类": "外套", "主色_色系": "黑色系", "适用温区层": "外层·防风不保暖"}
       ]
     }
   只计算能精确比对的字段：品类、主色_色系、适用温区层、温区。
   单品得分 = 色系相同 2 分 + 层位相同 1 分 + 保暖等级相同 1 分（品类不同直接排除）；
   Look 的「单品匹配分」= 每个单品查询在该 Look 里最高单品得分之和，用来找两个库都命中的 Look。
   风格、场景、版型、材质等自由文本不在这里打分，由模型在输出的候选行上判断。

   V4 扩展（可选键，不写则和 V3 行为一致）：
     "entity_ids":   ["HOM-001", "ARC-002"]          # 穿搭以外的推荐结果
     "origin":       {"concepts": ["AES-001"], "dims": {"质感": ["粗粝"]}}
                                                    # 出发点；给了就检查「关联可追溯」
     "copy":         "最终文案全文"                  # 给了就扫禁用词
     "copy_anchors": ["PER-001"]                    # 文案里引用的人物 / 作品
   额外检查：AES / IDEA / PER 不可被推荐；索引有 tier 列时，推荐和引用的条目必须是
   收录或精选；每条推荐至少和出发点共享一个审美概念或维度值；文案无禁用词；
   每个文案锚点存在、名称出现在文案里，并和至少一条推荐共享概念或维度值。

4) 卡片体检（V4 · 评测第一层的脚本项）：
     python3 scripts/validate_ids.py lint                 # 体检全部卡片
     python3 scripts/validate_ids.py lint home_db/HOM-001_xxx.md   # 只报告指定卡片
   每张卡片输出四项 true / false：字段完整、取值合法、关联有据、情绪有托底。
   字段与取值规则见 schema/cards.md、schema/dimensions.md。
   卡片写了「源ID」时，另按 DATA/data/*_snapshot.json（只读）核对：ID 存在、sha256 一致、
   状态为 approved / featured、概念种类一致、同一条素材没有入库两次；DATA 快照不存在时跳过。

5) 从 frontmatter 生成索引（V4）：
     python3 scripts/validate_ids.py index                # 只打印，不写文件
     python3 scripts/validate_ids.py index --db home --write
   --write 时保留 index.md 第一张表之前的说明文字，表格整体重写。
   没有 V4 卡片的库直接跳过，不改动现有索引。
   某个库里有卡片缺 frontmatter 时拒绝写入；lint 有错误、或现有索引里有行找不到对应
   卡片（如 V3 手写行）时也拒绝写入，确认无误可加 --force。

6) 意图识别评测（V4 · 评测第二层）：
     python3 scripts/validate_ids.py intent eval/cases/intent/R1/
   目录里每个 G{编号}.json 是模型对 eval/gold/intent/ 同编号金标准问题输出的意图块
   （格式见 docs/design-v4-aesthetic-graph.md 5.2，另加 "明说痛点"）。
   默认只统计状态为「已确认」的金标准；--all 连「待确认」一起跑。
   逐字段比对：输入领域、输出领域、清晰度、任务、锚点、硬约束、明说痛点。
   通过率 ≥ --threshold（默认 0.9）时退出码 0。

7) 金标准（一题一个 JSON，Markdown 表由脚本生成）：
     python3 scripts/validate_ids.py gold            # 检查 eval/*-gold.md 的表格是否和 JSON 一致
     python3 scripts/validate_ids.py gold --write    # 按 JSON 重新生成表格
   数据源是 eval/gold/intent/G{编号}.json、eval/gold/guide/RC{编号}.json，键为表格列名，
   值为单行文本；标注页和 skills/02 Step 4 都改 JSON，Markdown 只供阅读和看 diff。
   V6 起每题有「划分」（dev / test，见 docs/design-v6-eval.md），同时检查：
   guide 题「意图」指向的 G 必须存在且划分相同（同一句问题不能两边都有）；
   test 里待确认的题只提示（确认前不计入 test），不判失败。

8) 轮次报告（给 web/ 标注台）：
     python3 scripts/validate_ids.py report eval/cases/guide/R1/
   目录里 G*.json 按金标准逐字段比对，RC*.json 跑 check 并查回答里的禁用词；结果写到该目录的 _report.json。
   文件里的 "label"（人工标注）不影响脚本判定。每轮跑完模型、改完结果块后重跑一次。
   V6：RC*.json 有 "judge"（skills/04 写）时校验格式，并核对理由里「」引用的原文确实在回答里，
   不合格的维度作废；按划分（dev / test，test 待确认的不计入）统计 judge 与人工的一致数。

8b) judge 一致率（V6）：
     python3 scripts/validate_ids.py agreement
   扫 eval/cases/guide/ 下所有轮次，只算 dev 题，按 judge 版本分组；某一维双方都判过 ≥ 20 题、
   一致率 ≥ 85% 记为「可信」（docs/design-v6-eval.md 4.4）。

9) 数据边界（导购判断不回写 DATA）：
     python3 scripts/validate_ids.py boundary
   只读，三项检查：
   ①FitMVP 自己的文档（CLAUDE.md、README.md、skills/、schema/、docs/）里出现的 DATA 命令
     只能是白名单 BOUNDARY_ALLOWED_CMDS（领图、查图、体检、回写编号）；出现 curate、
     domain-curate、badcase、sync 或 src.pipeline 等写 DATA 素材的命令即不通过；
   ②DATA 快照（DATA/data/*snapshot.json）里的 downstream_refs 只能有 fitmvp / fitmvp_linked_at
     两个键，值只能是领图标记（supplied:日期）或 FitMVP 编号，不能写别的；
   ③DATA 快照的文本字段和 DATA/wiki/brands/*.md 里不能出现 FitMVP 编号（ITM-、HOM- 等）
     或导购判断词（痛点、避雷、适用场景、温区、梨形、显瘦……，见 BOUNDARY_JUDGMENT_RE）。
   DATA 不存在时跳过②③。

退出码：0 = 通过，1 = 不通过，2 = 输入 / 数据错误。
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fitcore import paths as P  # noqa: E402
from fitcore.api import run_check  # noqa: E402
from fitcore.paths import set_root  # noqa: E402
from fitcore.tables import (  # noqa: E402
    CATEGORIES,
    CURRENCIES,
    as_list,
    is_placeholder_url,
    load_colors,
    parse_price_limit,
    parse_ranges,
    read_all_tables,
)
from fitcore.cards import (  # noqa: E402
    COMMON_REQUIRED,
    DB_NAMES,
    DIMS_REQUIRED_TYPES,
    EMOTION_SUPPORT,
    HOME_CATEGORIES,
    LAYER_POSITIONS,
    LINK_KINDS,
    NEIGHBOR_KINDS,
    TIERS,
    TYPES,
    TYPE_REQUIRED,
    UNSURE,
    WARMTH_LEVELS,
    load_cards,
    load_dimensions,
)
from fitcore.hydrate import (  # noqa: E402
    DATA_READY,
    DATA_SNAPSHOTS,
    load_data_snapshot,
)
from fitcore.check import (  # noqa: E402
    check,
    dims_of,
    load_banned,
)
from fitcore.match import (  # noqa: E402
    candidates,
    match,
    split_layer,
)


# ---------- lint（V4 · 评测第一层脚本项） ----------

LINT_ITEMS = ("字段完整", "取值合法", "关联有据", "情绪有托底")


def _check_via(via, cdims, dims_def, where, add):
    via = as_list(via)
    if not via:
        add("关联有据", f"{where} 的 via 为空，至少写 1 个「维度.取值」")
    for x in via:
        dim, sep, val = str(x).partition(".")
        if not sep:
            add("关联有据", f"{where} 的 via「{x}」格式不对，应写成「维度.取值」")
        elif dim not in dims_def:
            add("关联有据", f"{where} 的 via「{x}」：维度「{dim}」不在 schema/dimensions.md")
        elif val not in cdims.get(dim, []):
            add("关联有据", f"{where} 的 via「{x}」不在本卡 dims 里（本卡 {dim} = {cdims.get(dim) or '未填'}）")


def lint_card(card, all_cards, dims_def, families):
    """返回 {检查项: [原因]}；原因为空列表即 true。"""
    fm, path = card["fm"], card["path"]
    res = {k: [] for k in LINT_ITEMS}

    def add(k, msg):
        res[k].append(msg)

    by_id = {str(c["fm"].get("id")): c["fm"] for c in all_cards}
    ctype = fm.get("type")
    cid = str(fm.get("id") or "")

    # 1) 字段完整
    for f in COMMON_REQUIRED + TYPE_REQUIRED.get(ctype, []):
        if fm.get(f) in (None, "", [], {}):
            add("字段完整", f"缺必填字段 `{f}`")
    if ctype not in TYPES:
        add("取值合法", f"type「{ctype}」不在 {sorted(TYPES)} 里")
        return res

    # 2) 取值合法：编号、位置、tier
    db, id_re, _ = TYPES[ctype]
    if cid and not re.match(id_re, cid):
        add("取值合法", f"id「{cid}」不符合 {ctype} 的编号格式")
    if cid and re.search(r"(^|-)0+$", cid):
        add("取值合法", f"id「{cid}」：000 号段保留给示例，真实卡片不能用")
    if not path.startswith(db + "/"):
        add("取值合法", f"{ctype} 卡片应放在 {db}/，现在在 {path}")
    name = path.rsplit("/", 1)[-1]
    if cid and not (name.startswith(cid + "_") or name == cid + ".md"):
        add("取值合法", f"文件名应以「{cid}_」开头（单品为「{cid}.md」）")
    if sum(1 for c in all_cards if str(c["fm"].get("id")) == cid) > 1:
        add("取值合法", f"id「{cid}」重复")
    if fm.get("tier") and fm.get("tier") not in TIERS:
        add("取值合法", f"tier「{fm.get('tier')}」不在 {sorted(TIERS)} 里")
    if fm.get("待确认") is not None and not isinstance(fm.get("待确认"), list):
        add("取值合法", "`待确认` 应是列表，没有就写 []")

    # 2) 取值合法：dims
    raw_dims = fm.get("dims")
    if ctype == "idea" and raw_dims:
        add("取值合法", "思想概念卡没有 dims")
    if raw_dims is not None and not isinstance(raw_dims, dict):
        add("取值合法", "dims 应是「维度: 取值」的映射")
        raw_dims = {}
    cdims = dims_of(fm) if isinstance(raw_dims, dict) else {}
    for dim, vals in cdims.items():
        d = dims_def.get(dim)
        if d is None:
            add("取值合法", f"维度「{dim}」不在 schema/dimensions.md 第一节总表里")
            continue
        raw = (raw_dims or {}).get(dim)
        if d["mode"] == "单选" and isinstance(raw, list) and len(raw) > 1:
            add("取值合法", f"{dim} 是单选，只能填 1 个值：{raw}")
        if len(vals) > d["limit"]:
            add("取值合法", f"{dim} 最多 {d['limit']} 个值，现在 {len(vals)} 个")
        for v in vals:
            if v == UNSURE:
                continue
            if d["mode"] == "自由":
                if v.startswith("AES-") and (by_id.get(v) or {}).get("type") != "aesthetic":
                    add("取值合法", f"{dim}「{v}」不是存在的审美概念")
                continue
            if v not in d["values"]:
                hint = d["synonyms"].get(v)
                add("取值合法", f"{dim}「{v}」不是合法取值" + (f"（是同义词，应写成「{hint}」）" if hint else f"（合法值：{'、'.join(d['values'])}）"))
    if ctype in DIMS_REQUIRED_TYPES:
        for dim, d in dims_def.items():
            if d["required"] and not cdims.get(dim):
                add("字段完整", f"缺必填维度「{dim}」（不确定就写 {UNSURE}）")

    # 2) 取值合法：各类型专有字段
    if ctype == "look":
        if fm.get("温区") and not parse_ranges(str(fm["温区"])):
            add("取值合法", f"温区「{fm['温区']}」无法解析（应形如 12–18℃ 或 单穿 12–20℃ / 叠穿 0–8℃）")
    if ctype == "item":
        if fm.get("品类") and fm["品类"] not in CATEGORIES:
            add("取值合法", f"品类「{fm['品类']}」不在 {sorted(CATEGORIES)} 里")
        if fm.get("主色_色系") and fm["主色_色系"] not in families:
            add("取值合法", f"主色_色系「{fm['主色_色系']}」不在 schema/colors.md 词表里（只能写色系名，不能写同义词）")
        if fm.get("温区层"):
            pos, warm = split_layer(str(fm["温区层"]))
            if pos not in LAYER_POSITIONS or (warm not in WARMTH_LEVELS and UNSURE not in warm):
                add("取值合法", f"温区层「{fm['温区层']}」应为「层位·保暖等级」，层位 {sorted(LAYER_POSITIONS)}，保暖等级 {sorted(WARMTH_LEVELS)}")
    if ctype == "home" and fm.get("类别") and fm["类别"] not in HOME_CATEGORIES:
        add("取值合法", f"类别「{fm['类别']}」不在 {sorted(HOME_CATEGORIES)} 里")

    # 3) 关联有据
    def expect(ids, want_types, where, recommendable=False):
        for x in as_list(ids):
            t = (by_id.get(str(x)) or {}).get("type")
            if t is None:
                add("关联有据", f"{where} 指向的「{x}」不存在")
            elif want_types and t not in want_types:
                add("关联有据", f"{where} 指向的「{x}」是 {t}，应为 {'/'.join(want_types)}")
            elif recommendable and not TYPES[t][2]:
                add("关联有据", f"{where} 指向的「{x}」是 {t}，不是可推荐的实体")

    concepts = fm.get("concepts")
    if ctype in ("aesthetic", "idea") and concepts:
        add("关联有据", f"{ctype} 卡不用 concepts（审美概念用 roots / 近邻，思想概念用 衍生出的审美）")
    for k, c in enumerate(as_list(concepts), 1):
        where = f"concepts[{k}]"
        if not isinstance(c, dict):
            add("关联有据", f"{where} 应写成 to / via / 依据 三个键")
            continue
        expect(c.get("to"), ["aesthetic"], where)
        _check_via(c.get("via"), cdims, dims_def, where, add)
        if not str(c.get("依据") or "").strip():
            add("关联有据", f"{where} 的依据为空")
    for k, l in enumerate(as_list(fm.get("links")), 1):
        where = f"links[{k}]"
        if not isinstance(l, dict):
            add("关联有据", f"{where} 应写成 to / kind / via / 依据 四个键")
            continue
        expect(l.get("to"), None, where, recommendable=True)
        if l.get("kind") not in LINK_KINDS:
            add("关联有据", f"{where} 的 kind「{l.get('kind')}」不在 {sorted(LINK_KINDS)} 里")
        _check_via(l.get("via"), cdims, dims_def, where, add)
        if not str(l.get("依据") or "").strip():
            add("关联有据", f"{where} 的依据为空")
    if ctype == "aesthetic":
        expect(fm.get("roots"), ["idea"], "roots")
        for k, nb in enumerate(as_list(fm.get("近邻")), 1):
            where = f"近邻[{k}]"
            if not isinstance(nb, dict):
                add("关联有据", f"{where} 应写成 to / 关系 / 依据 三个键")
                continue
            expect(nb.get("to"), ["aesthetic"], where)
            if nb.get("关系") not in NEIGHBOR_KINDS:
                add("关联有据", f"{where} 的关系「{nb.get('关系')}」应为 相近 / 对立")
            if not str(nb.get("依据") or "").strip():
                add("关联有据", f"{where} 的依据为空")
    if ctype == "idea":
        expect(fm.get("衍生出的审美"), ["aesthetic"], "衍生出的审美")
    if ctype == "person":
        expect(fm.get("代表作"), None, "代表作", recommendable=True)
    if ctype == "arch" and str(fm.get("建筑师") or "").startswith("PER-"):
        expect(fm.get("建筑师"), ["person"], "建筑师")
    if ctype == "look":
        expect(fm.get("items"), ["item"], "items")
        for iid in as_list(fm.get("items")):
            it = by_id.get(str(iid))
            if it and it.get("type") == "item" and cid not in [str(x) for x in as_list(it.get("looks"))]:
                add("关联有据", f"items 里的 {iid}，它的 looks 没有回指本 Look {cid}")
    if ctype == "item":
        expect(fm.get("looks"), ["look"], "looks")
        for lid in as_list(fm.get("looks")):
            lk = by_id.get(str(lid))
            if lk and lk.get("type") == "look" and cid not in [str(x) for x in as_list(lk.get("items"))]:
                add("关联有据", f"looks 里的 {lid}，它的 items 没有回指本单品 {cid}")

    # 3) 关联有据：DATA 上游凭据（写了 源ID 才核对）
    src_id = str(fm.get("源ID") or "").strip()
    if src_id:
        sha = str(fm.get("sha256") or "").strip().lower()
        if not sha:
            add("字段完整", "写了 `源ID` 就必须写 `sha256`（前 12 位）")
        elif not re.match(r"^[0-9a-f]{12,64}$", sha):
            add("取值合法", f"sha256「{sha}」应为至少 12 位十六进制")
        dups = [c["path"] for c in all_cards if c is not card and str(c["fm"].get("源ID") or "").strip() == src_id]
        if dups:
            add("关联有据", f"源ID「{src_id}」已被 {dups[0]} 使用，同一条 DATA 素材不能入库两次")
        snap = load_data_snapshot(ctype)
        if snap is not None:
            rec = snap.get(src_id)
            if rec is None:
                add("关联有据", f"源ID「{src_id}」在 DATA 快照里找不到（ID 漂移或已删除，先跑 DATA 的 lint / resolve）")
            else:
                if sha and not str(rec.get("sha256", "")).lower().startswith(sha):
                    add("关联有据", f"源ID「{src_id}」的 sha256 与 DATA 不一致（DATA：{str(rec.get('sha256'))[:12]}），素材可能被替换")
                if rec.get("curation_status") not in DATA_READY:
                    add("关联有据", f"源ID「{src_id}」在 DATA 的状态是「{rec.get('curation_status')}」，只有 approved / featured 能入库")
                kind = rec.get("concept_kind")
                if ctype in ("aesthetic", "idea") and kind and kind != ctype:
                    add("关联有据", f"源ID「{src_id}」在 DATA 是 {kind} 概念，卡片 type 却是 {ctype}")

    # 2) 取值合法：V5 检索描述 / 价格 / 购买链接
    desc = str(fm.get("检索描述") or "")
    hits = [w for w in load_banned() if w and w in desc]
    if hits:
        add("取值合法", f"检索描述含禁用词 {hits}，要换成具体的廓形、面料、比例或颜色依据")
    if ctype == "item":
        price, cur = fm.get("价格"), fm.get("币种")
        if price not in (None, ""):
            if not re.match(r"^\d+(\.\d+)?$", str(price).strip()):
                add("取值合法", f"价格「{price}」应为纯数字，如 \"1280\"")
            if cur in (None, ""):
                add("取值合法", "写了 `价格` 就必须写 `币种`")
        if cur not in (None, "") and cur not in CURRENCIES:
            add("取值合法", f"币种「{cur}」不在 {sorted(CURRENCIES)} 里")
        url = fm.get("购买链接")
        if url not in (None, "") and is_placeholder_url(url):
            add("取值合法", f"购买链接「{url}」不是真实的 http(s) 地址（占位地址不写）")

    # 4) 情绪有托底
    emo = [v for v in cdims.get("情绪", []) if v != UNSURE]
    if emo and not any(v != UNSURE for d in EMOTION_SUPPORT for v in cdims.get(d, [])):
        add("情绪有托底", f"填了情绪 {emo}，但质感、结构、体量、色温、明度、饱和度都没有确定的值来解释它")
    return res


def featured_overflow(cards):
    """每个审美概念最多 3 个精选（schema/cards.md 第五节）。"""
    count = {}
    for c in cards:
        if c["fm"].get("tier") == "精选":
            for x in as_list(c["fm"].get("concepts")):
                if isinstance(x, dict) and x.get("to"):
                    count.setdefault(str(x["to"]), []).append(str(c["fm"].get("id")))
    return {k: v for k, v in count.items() if len(v) > 3}


def lint(paths):
    dims_def = load_dimensions()
    families, _ = load_colors()
    cards, load_errors = load_cards()
    wanted = None
    if paths:
        wanted = set()
        for p in paths:
            q = Path(p).resolve()
            try:
                wanted.add(q.relative_to(P.ROOT).as_posix())
            except ValueError:
                raise ValueError(f"{p} 不在项目目录 {P.ROOT} 里")
        known = {c["path"] for c in cards} | {e[0] for e in load_errors}
        for w in sorted(wanted - known):
            raise ValueError(f"{w} 不是任何库里的卡片文件")
    report, ok_count, total = [], 0, 0
    for rel, msg in load_errors:
        if wanted is None or rel in wanted:
            total += 1
            report.append((rel, None, {"字段完整": [msg]}))
    for c in cards:
        if wanted is not None and c["path"] not in wanted:
            continue
        total += 1
        res = lint_card(c, cards, dims_def, families)
        if not any(res.values()):
            ok_count += 1
        report.append((c["path"], str(c["fm"].get("id")), res))
    overflow = featured_overflow(cards)
    return report, ok_count, total, overflow


# ---------- index（V4 · 从 frontmatter 生成索引） ----------

def _cell(v, sep="、"):
    if v is None or v == "" or v == []:
        return "—"
    if isinstance(v, list):
        v = sep.join(str(x) for x in v if x not in (None, ""))
    elif isinstance(v, dict):
        v = "、".join(f"{k}={x}" for k, x in v.items())
    return str(v).replace("|", "／").replace("\n", " ").strip() or "—"


def _concept_ids(fm):
    return [str(c.get("to")) for c in as_list(fm.get("concepts")) if isinstance(c, dict) and c.get("to")]


def _neighbors(fm):
    return [f"{n.get('to')}（{n.get('关系')}）" for n in as_list(fm.get("近邻")) if isinstance(n, dict)]


def _price_cell(fm):
    price, cur = fm.get("价格"), fm.get("币种")
    return _cell(f"{price} {cur}" if price not in (None, "") and cur not in (None, "") else "")


def index_columns(ctype, dim_names):
    """返回 [(列名, 取值函数)]。looks / items 前几列与 V3 列名一致，match / check 不受影响。"""
    D = [(d, (lambda d: lambda fm: _cell(dims_of(fm).get(d)))(d)) for d in dim_names]
    tail = [("挂接概念", lambda fm: _cell(_concept_ids(fm))), ("tier", lambda fm: _cell(fm.get("tier")))]
    f = lambda k, sep="、": (lambda fm: _cell(fm.get(k), sep))
    if ctype == "look":
        return [("ID", f("id")), ("风格", f("风格")), ("适用场景", f("场景")), ("温区", f("温区")),
                ("解决的核心痛点", f("痛点")), ("避雷人群", f("避雷")), ("检索描述", f("检索描述"))] + D + tail
    if ctype == "item":
        return [("Item ID", f("id")), ("品类", f("品类")), ("单品描述（版型+特征）", f("描述")),
                ("主色_色系", f("主色_色系")), ("主色_具体", f("主色_具体")), ("材质与厚度属性", f("材质与厚度")),
                ("适用温区层", f("温区层")), ("关联 Look IDs", f("looks", "/")), ("品牌", f("品牌")),
                ("场景", f("场景")), ("价格", _price_cell), ("购买链接", f("购买链接")),
                ("检索描述", f("检索描述"))] + D + tail
    if ctype == "aesthetic":
        return [("ID", f("id")), ("类型", lambda fm: "审美概念"), ("名称", f("title")), ("别名", f("别名"))] + D + \
               [("roots", f("roots")), ("近邻", lambda fm: _cell(_neighbors(fm))), ("tier", f("tier"))]
    if ctype == "idea":
        return [("ID", f("id")), ("类型", lambda fm: "思想概念"), ("名称", f("title")), ("一句话释义", f("一句话释义")),
                ("衍生出的审美", f("衍生出的审美")), ("tier", f("tier"))]
    if ctype == "person":
        return [("ID", f("id")), ("类型", lambda fm: "人物"), ("姓名", f("title")), ("别名", f("别名")),
                ("领域", f("领域"))] + D + tail[:1] + [("代表作", f("代表作")), ("tier", f("tier"))]
    if ctype == "home":
        return [("ID", f("id")), ("标题", f("title")), ("创作者", f("creator")), ("类别", f("类别")),
                ("材料", f("材料"))] + D + tail
    if ctype == "arch":
        return [("ID", f("id")), ("标题", f("title")), ("建筑师", f("建筑师")), ("地点", f("地点")),
                ("材料", f("材料"))] + D + tail
    return [("ID", f("id")), ("标题", f("title")), ("创作者", f("creator"))] + D + tail


DB_TABLES = {
    "looks_db": [("", "look")],
    "items_db": [("", "item")],
    "concepts_db": [("## 审美概念", "aesthetic"), ("## 思想概念", "idea"), ("## 人物", "person")],
}
DB_TITLES = {"looks_db": "Looks DB 总索引", "items_db": "Items DB 单品层总索引", "concepts_db": "概念库索引",
             "home_db": "家居库索引", "arch_db": "建筑库索引", "music_db": "音乐库索引",
             "art_db": "艺术库索引", "film_db": "电影库索引"}


def _sort_key(cid):
    m = re.search(r"(\d+)$", cid)
    return (cid.split("-")[0] if "-" in cid else "", int(m.group(1)) if m else 0, cid)


def build_index(db, cards, dim_names):
    """生成 db 的索引表格部分（不含说明文字）。"""
    tables = DB_TABLES.get(db) or [("", next(t for t, v in TYPES.items() if v[0] == db))]
    parts = []
    for heading, ctype in tables:
        cols = index_columns(ctype, dim_names) + [("文件路径", None)]
        rows = [c for c in cards if c["fm"].get("type") == ctype and c["path"].startswith(db + "/")]
        rows.sort(key=lambda c: _sort_key(str(c["fm"].get("id"))))
        lines = []
        if heading:
            lines += [heading, ""]
        lines.append("| " + " | ".join(n for n, _ in cols) + " |")
        lines.append("|" + "|".join("---" for _ in cols) + "|")
        for c in rows:
            lines.append("| " + " | ".join(fn(c["fm"]) if fn else c["path"] for _, fn in cols) + " |")
        parts.append("\n".join(lines))
    return "\n\n".join(parts) + "\n"


def index_preamble(path, db):
    """现有 index.md 第一张表（或第一个 ## 小节）之前的说明文字；没有文件时给默认说明。"""
    if path.exists():
        keep = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("|") or line.startswith("## "):
                break
            keep.append(line)
        while keep and not keep[-1].strip():
            keep.pop()
        if keep:
            return "\n".join(keep) + "\n\n"
    return (f"# {DB_TITLES.get(db, db)}\n\n"
            "> 由 `python3 scripts/validate_ids.py index --write` 从卡片 frontmatter 生成，请勿手改；改卡片后重新生成。\n"
            "> 字段定义见 `schema/cards.md`，维度取值见 `schema/dimensions.md`。\n\n")


def run_index(db_names, write, force):
    dim_names = list(load_dimensions())
    cards, load_errors = load_cards()
    lint_report = None
    dbs = [DB_NAMES[n] for n in db_names] if db_names else sorted(set(v[0] for v in TYPES.values()))
    out, problems = [], []
    for db in dbs:
        d = P.ROOT / db
        db_cards = [c for c in cards if c["path"].startswith(db + "/")]
        if not d.is_dir() and not db_cards:
            continue
        bad = [e for e in load_errors if e[0].startswith(db + "/")]
        path = d / "index.md"
        text = index_preamble(path, db) + build_index(db, db_cards, dim_names)
        if write:
            if not db_cards and not bad:
                out.append(f"{db}：没有 V4 卡片，跳过（不改动现有索引）")
                continue
            if bad:
                problems.append(f"{db}：{len(bad)} 张卡片读不出 frontmatter，未写入（{bad[0][0]}：{bad[0][1]}）")
                continue
            if path.exists():
                old_ids = {r.get("ID") or r.get("Item ID") for r in read_all_tables(path, "ID") + read_all_tables(path, "Item ID")}
                new_ids = {str(c["fm"].get("id")) for c in db_cards}
                lost = sorted(x for x in old_ids - new_ids if x)
                if lost and not force:
                    problems.append(f"{db}：现有索引里的 {lost[:5]} 等 {len(lost)} 行没有对应的 V4 卡片，未写入（避免清掉 V3 手写行；确认要丢弃就加 --force）")
                    continue
            if not force:
                if lint_report is None:
                    lint_report = lint([])[0]
                errs = [r for r in lint_report if r[0].startswith(db + "/") and any(r[2].values())]
                if errs:
                    problems.append(f"{db}：{len(errs)} 张卡片 lint 不通过，未写入（先跑 lint 修好，或加 --force）")
                    continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            out.append(f"已写入 {path.relative_to(P.ROOT).as_posix()}（{len(db_cards)} 张卡片）")
        else:
            out.append(f"===== {db}/index.md（预览，未写入）=====\n{text}")
    return out, problems


# ---------- intent（V4 · 评测第二层：意图识别对金标准） ----------

DOMAINS = {"穿搭", "家居", "建筑", "音乐", "艺术", "电影", "概念", "不限"}
CLARITIES = {"精准", "模糊", "混合"}
TASKS = {"推荐", "搭配", "平替", "解释", "探索", "入库"}
INTENT_FIELDS = ("输入领域", "输出领域", "清晰度", "任务", "锚点", "硬约束", "明说痛点")
EMPTY_MARKS = {"", "—", "-", "–", "无", "none", "null"}


def _norm_text(s):
    """比对锚点 / 痛点时忽略空格、大小写和常见书名号引号。"""
    return re.sub(r"[\s《》〈〉「」『』“”\"'‘’]", "", str(s or "")).lower()


def _as_set(v, sep=r"[、,，/]"):
    if v is None:
        return set()
    if isinstance(v, str):
        return {x for x in (y.strip() for y in re.split(sep, v)) if x.lower() not in EMPTY_MARKS}
    return {str(x).strip() for x in v if str(x).strip().lower() not in EMPTY_MARKS}


def _anchor_set(v):
    out = set()
    for x in (v if isinstance(v, list) else ([v] if v else [])):
        if isinstance(x, dict):
            x = x.get("原话") or x.get("text") or ""
        for y in (re.split(r"[、,，]", x) if isinstance(x, str) else [x]):
            if str(y).strip().lower() not in EMPTY_MARKS:
                out.add(_norm_text(y))
    return out


def _parse_gold_constraints(text):
    out = {}
    for part in re.split(r"[；;]", text or ""):
        part = part.strip()
        if not part or part in EMPTY_MARKS:
            continue
        k, sep, v = part.partition("=")
        if not sep:
            raise ValueError(f"金标准硬约束「{part}」应写成 键=值")
        out.setdefault(k.strip(), []).append(v.strip())
    return out


def normalize_intent_constraints(cons, families_syn, dims_def):
    """{键: 值或列表} → {键: frozenset(归一后的值)}；无法归一的值原样保留，比对时自然不相等。"""
    out = {}
    for k, v in (cons or {}).items():
        vals = as_list(v)
        normed = set()
        for x in vals:
            x = str(x).strip()
            if not x or x in EMPTY_MARKS:
                continue
            if k == "色系":
                x = families_syn.get(x, x)
            elif k == "温区":
                r = parse_ranges(x)
                x = str(sorted(r)) if r else x
            elif k in dims_def:
                x = dims_def[k]["synonyms"].get(x, x)
            normed.add(x)
        if normed:
            out[k] = frozenset(normed)
    return out


def _join(xs, empty="—"):
    """报告里的取值用「、」连起来，不输出 Python 列表。"""
    return "、".join(sorted(xs)) or empty


def compare_intent(gold, out, families_syn, dims_def):
    """返回 {字段: (是否一致, 说明)}。"""
    res = {}

    def enum_check(field, allowed, value):
        bad = [x for x in value if x not in allowed]
        return f"；非法取值 {bad}" if bad else ""

    for field in ("输入领域", "输出领域"):
        g, o = _as_set(gold[field]), _as_set(out.get(field))
        res[field] = (g == o, f"期望 {_join(g)}，输出 {_join(o)}" + enum_check(field, DOMAINS, o))
    for field, allowed in (("清晰度", CLARITIES), ("任务", TASKS)):
        g, o = gold[field].strip(), str(out.get(field) or "").strip()
        res[field] = (g == o, f"期望 {g}，输出 {o or '—'}" + enum_check(field, allowed, [o] if o else []))
    g, o = _anchor_set(gold["锚点"]), _anchor_set(out.get("锚点"))
    res["锚点"] = (g == o, f"期望 {_join(g)}，输出 {_join(o)}")
    g = normalize_intent_constraints(_parse_gold_constraints(gold["硬约束"]), families_syn, dims_def)
    o = normalize_intent_constraints(out.get("constraints") or out.get("硬约束") or {}, families_syn, dims_def)
    diff = []
    for k in sorted(set(g) | set(o)):
        if g.get(k) != o.get(k):
            diff.append(f"{k}：期望 {_join(g.get(k, []), '无')}，输出 {_join(o.get(k, []), '无')}")
    res["硬约束"] = (not diff, "；".join(diff) or "一致")
    g = "" if gold["明说痛点"].strip() in EMPTY_MARKS else _norm_text(gold["明说痛点"])
    raw = out.get("明说痛点")
    o = "" if raw is None or str(raw).strip().lower() in EMPTY_MARKS else _norm_text(raw)
    res["明说痛点"] = (g == o, f"期望 {gold['明说痛点']}，输出 {raw if raw not in (None, '') else '—'}")
    return res


def run_intent(out_dir, include_all, threshold):
    gold_rows = load_gold("intent")
    need = ("编号",) + INTENT_FIELDS + ("状态",)
    if gold_rows and any(k not in gold_rows[0] for k in need):
        raise ValueError(f"eval/gold/intent/ 缺字段，需要 {need}")
    families, families_syn = load_colors()
    dims_def = load_dimensions()
    out_dir = Path(out_dir)
    if not out_dir.is_dir():
        raise ValueError(f"{out_dir} 不是目录")
    rows = [r for r in gold_rows if include_all or r["状态"] == "已确认"]
    results = []
    for r in rows:
        f = out_dir / f"{r['编号']}.json"
        if not f.exists():
            results.append((r, None, "缺输出文件"))
            continue
        try:
            out = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            results.append((r, None, f"JSON 解析失败：{e}"))
            continue
        results.append((r, compare_intent(r, out, families_syn, dims_def), ""))
    passed = sum(1 for _, res, _ in results if res and all(ok for ok, _ in res.values()))
    rate = passed / len(results) if results else 0.0
    return results, passed, rate, len(gold_rows), threshold


# ---------- CLI ----------

# ---------- V6 LLM-judge：格式与引文校验、与人工的一致率 ----------

# 导购 4 维（eval/eval-log.md 第一节；docs/design-v6-eval.md 第三节）。视觉解析准度只判图片入口的题。
GUIDE_DIMS = ("视觉解析准度", "意图与痛点匹配", "审美与搭配逻辑", "去 AI 味")
JUDGE_VERSION_RE = re.compile(r"^judge-v\d+$")
JUDGE_QUOTE_RE = re.compile(r"「([^」]+)」")
JUDGE_ABSENT = "【未提及】"
JUDGE_TRUST_MIN = 20      # dev 上双方都判过的题数下限
JUDGE_TRUST_RATE = 0.85   # 一致率下限


def guide_dims_for(gold_row):
    """这道导购题要判哪几维：入口以「图片」开头才判视觉解析准度。"""
    if gold_row and str(gold_row.get("入口", "")).startswith("图片"):
        return GUIDE_DIMS
    return GUIDE_DIMS[1:]


def _squash(text):
    """比对引文用：去空白和 Markdown 记号（** ` #）。"""
    return re.sub(r"[\s*`#]+", "", str(text or ""))


def validate_judge(judge, answer, dims):
    """校验运行结果里的 judge 块。返回 (有效判定 {维度: bool}, 问题列表)。
    每一维的理由必须有「」引用且逐字出现在回答里（可用 … 截断），或写【未提及】；
    不合格的维度作废，不计入一致率。版本号不合格时整块作废。"""
    if not isinstance(judge, dict):
        return {}, ["judge 必须是对象"]
    problems = []
    ver = judge.get("版本")
    if not isinstance(ver, str) or not JUDGE_VERSION_RE.match(ver):
        return {}, [f"版本「{ver}」不合格，要写成 judge-v1 这样"]
    verdicts, reasons = judge.get("判定"), judge.get("理由", {})
    if not isinstance(verdicts, dict) or not isinstance(reasons, dict):
        return {}, ["判定、理由必须是对象"]
    ans = _squash(answer)
    valid = {}
    for d, v in verdicts.items():
        if d not in GUIDE_DIMS:
            problems.append(f"未知维度「{d}」")
            continue
        if d not in dims:
            problems.append(f"「{d}」不适用于这道题（文字入口不判视觉解析准度）")
            continue
        if not isinstance(v, bool):
            problems.append(f"「{d}」只能判 true 或 false")
            continue
        why = str(reasons.get(d) or "")
        quotes = JUDGE_QUOTE_RE.findall(why)
        if not quotes and JUDGE_ABSENT not in why:
            problems.append(f"「{d}」的理由没有用「」引用回答原文，也没写{JUDGE_ABSENT}")
            continue
        bad = [q for q in quotes
               if not all(_squash(part) in ans for part in re.split(r"…+|\.\.\.", q) if _squash(part))]
        if bad:
            problems.append(f"「{d}」引用的原文不在回答里：{'、'.join('「' + q + '」' for q in bad)}")
            continue
        valid[d] = v
    return valid, problems


def guide_split(gold_row):
    """一致率按哪一组统计：dev / test；test 里待确认的题不计入（docs/design-v6-eval.md 2.2）。"""
    if not gold_row:
        return "未计入"
    if gold_row.get("划分") == "test" and gold_row.get("状态") != "已确认":
        return "未计入"
    return gold_row.get("划分") or "未计入"


def _human_verdicts(payload, dims):
    v = (payload.get("label") or {}).get("判定") or {}
    return {d: v[d] for d in dims if isinstance(v.get(d), bool)}


def _agree_add(stats, dims, human, judge):
    for d in dims:
        c = stats.setdefault(d, {"人工": 0, "judge": 0, "都判过": 0, "一致": 0})
        c["人工"] += d in human
        c["judge"] += d in judge
        if d in human and d in judge:
            c["都判过"] += 1
            c["一致"] += human[d] == judge[d]


def run_agreement(cases_dir=None):
    """扫 eval/cases/guide/*/RC*.json，只算 dev 题，按 judge 版本分组统计各维一致率。
    返回 {版本: {维度: {人工, judge, 都判过, 一致, 一致率, 可信}}}。"""
    base = Path(cases_dir) if cases_dir else P.ROOT / "eval" / "cases" / "guide"
    gold = {r["编号"]: r for r in load_gold("guide")}
    out = {}
    for f in sorted(base.glob("*/RC*.json")):
        try:
            payload = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        g = gold.get(f.stem)
        if guide_split(g) != "dev" or not isinstance(payload, dict) or "judge" not in payload:
            continue
        dims = guide_dims_for(g)
        judge, _ = validate_judge(payload["judge"], payload.get("answer"), dims)
        if not judge:
            continue
        _agree_add(out.setdefault(payload["judge"]["版本"], {}), dims, _human_verdicts(payload, dims), judge)
    for stats in out.values():
        for c in stats.values():
            c["一致率"] = round(c["一致"] / c["都判过"], 3) if c["都判过"] else None
            c["可信"] = c["都判过"] >= JUDGE_TRUST_MIN and (c["一致率"] or 0) >= JUDGE_TRUST_RATE
    return out


# ---------- 轮次报告：给 web/ 标注台读的脚本判定 ----------

def run_report(round_dir):
    """对一个轮次目录里的每个 G*.json / RC*.json 跑脚本判定，写 {目录}/_report.json。
    G*：和 eval/gold/intent/ 同编号金标准逐字段比对；RC*：跑 check（结果块校验）。
    返回 (报告 dict, 写入路径)。"""
    d = Path(round_dir)
    if not d.is_dir():
        raise ValueError(f"{d} 不是目录")
    files = sorted((f for f in d.glob("*.json") if not f.name.startswith("_")), key=lambda p: _gold_sort_key(p.stem))
    gold = {r["编号"]: r for r in load_gold("intent")} if any(f.stem.startswith("G") for f in files) else {}
    guide_gold = {r["编号"]: r for r in load_gold("guide")} if any(f.stem.startswith("RC") for f in files) else {}
    families, families_syn = load_colors()
    dims_def = load_dimensions() if gold else None
    banned = load_banned()
    agreement = {}
    results = {}
    for f in files:
        try:
            payload = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            results[f.stem] = {"error": f"JSON 解析失败：{e}"}
            continue
        if f.stem.startswith("G"):
            g = gold.get(f.stem)
            if not g:
                results[f.stem] = {"error": "金标准里没有这个编号"}
                continue
            res = compare_intent(g, payload, families_syn, dims_def)
            results[f.stem] = {"pass": all(ok for ok, _ in res.values()),
                               "fields": {k: {"ok": ok, "msg": msg} for k, (ok, msg) in res.items()}}
        elif f.stem.startswith("RC"):
            try:
                code, reasons, notes = check(payload)
            except (ValueError, OSError) as e:
                code, reasons, notes = 2, [str(e)], []
            g = guide_gold.get(f.stem)
            hits = [w for w in banned if w in str(payload.get("answer") or "")]
            if hits:
                reasons = reasons + [f"回答里有禁用词：{'、'.join(hits)}"]
            ok = code == 0 and not hits
            entry = {"pass": ok, "code": code,
                     "label": {0: "通过" if ok else "不通过", 1: "不通过", 2: "输入错误"}[code],
                     "reasons": reasons, "notes": notes, "banned": hits,
                     "划分": guide_split(g), "dims": list(guide_dims_for(g))}
            if "judge" in payload:
                dims = guide_dims_for(g)
                valid, problems = validate_judge(payload["judge"], payload.get("answer"), dims)
                entry["judge"] = {"valid": valid, "problems": problems,
                                  "版本": payload["judge"].get("版本") if isinstance(payload["judge"], dict) else None}
                _agree_add(agreement.setdefault(entry["划分"], {}), dims, _human_verdicts(payload, dims), valid)
            results[f.stem] = entry
    from datetime import datetime, timezone
    report = {"round": d.name, "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "results": results}
    if agreement:
        report["agreement"] = agreement
    out = d / "_report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report, out


# ---------- 金标准：一题一个 JSON，Markdown 表由脚本生成 ----------

# 每套金标准：JSON 目录、生成的 Markdown 文件、列顺序。JSON 是唯一数据源（标注页直接读写），
# Markdown 里 <!-- gold:begin X --> 和 <!-- gold:end --> 之间的表格由 `gold --write` 生成，不要手改。
GOLD_SETS = {
    "intent": ("intent-gold.md", ("编号", "问题", "输入领域", "输出领域", "清晰度", "任务", "锚点",
                                  "硬约束", "明说痛点", "期望概念 / 备注", "来源", "划分", "状态")),
    "guide": ("guide-gold.md", ("编号", "意图", "入口", "问题", "硬约束", "明说痛点", "期望行为",
                                "库内覆盖要求", "来源", "划分", "状态")),
}
GOLD_STATUS = {"已确认", "待确认"}
# V6（docs/design-v6-eval.md）：dev 用来改 Skill、调 judge；test 封存，只在发版时跑。
GOLD_SPLITS = {"dev", "test"}
GOLD_SOURCE_RE = re.compile(r"^(合成|真实·\d{4}-\d{2}-\d{2})$")
GOLD_ID_RE = {"intent": re.compile(r"^G\d{2,}$"), "guide": re.compile(r"^RC\d{2,}$")}


def _gold_sort_key(gid):
    m = re.search(r"\d+", gid)
    return (int(m.group(0)) if m else 0, gid)


def load_gold(name, problems=None):
    """读 eval/gold/{name}/*.json，按编号排序返回 [ {列名: 值} ]。
    problems 给了列表时把格式问题收进去，否则遇到问题直接抛 ValueError。"""
    _, cols = GOLD_SETS[name]
    d = P.GOLD_DIR / name
    if not d.is_dir():
        raise ValueError(f"找不到 {d.relative_to(P.ROOT)}")
    rows, errs = [], []
    for f in sorted(d.glob("*.json"), key=lambda p: _gold_sort_key(p.stem)):
        where = f.relative_to(P.ROOT)
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            errs.append(f"{where} JSON 解析失败：{e}")
            continue
        if not isinstance(r, dict):
            errs.append(f"{where} 不是对象")
            continue
        missing = [c for c in cols if c not in r]
        extra = [k for k in r if k not in cols and not k.startswith("_")]
        if missing or extra:
            errs.append(f"{where} 字段不对：缺 {missing}，多 {extra}")
            continue
        bad = [c for c in cols if not isinstance(r[c], str) or "|" in r[c] or "\n" in r[c]]
        if bad:
            errs.append(f"{where} 这些字段必须是单行文本、不含 |：{bad}")
            continue
        if r["编号"] != f.stem or not GOLD_ID_RE[name].match(r["编号"]):
            errs.append(f"{where} 编号「{r['编号']}」和文件名不一致或格式不对")
        if r["状态"] not in GOLD_STATUS:
            errs.append(f"{where} 状态只能是 {'、'.join(sorted(GOLD_STATUS))}")
        if not GOLD_SOURCE_RE.match(r["来源"]):
            errs.append(f"{where} 来源只能是「合成」或「真实·YYYY-MM-DD」")
        if r["划分"] not in GOLD_SPLITS:
            errs.append(f"{where} 划分只能是 dev 或 test")
        rows.append({c: r[c] for c in cols})
    if errs and problems is None:
        raise ValueError("；".join(errs))
    if problems is not None:
        problems.extend(errs)
    return rows


def render_gold_block(name, rows):
    _, cols = GOLD_SETS[name]
    n = len(rows)
    ok = sum(r["状态"] == "已确认" for r in rows)
    real = sum(r["来源"].startswith("真实") for r in rows)
    test = [r for r in rows if r["划分"] == "test"]
    test_ok = sum(r["状态"] == "已确认" for r in test)
    lines = [f"<!-- gold:begin {name} -->",
             f"> 由 `python3 scripts/validate_ids.py gold --write` 从 `eval/gold/{name}/*.json` 生成，请勿手改；"
             f"改题请改 JSON（或用标注页）后重新生成。",
             f"> 共 {n} 条：已确认 {ok} / 待确认 {n - ok}；合成 {n - real} / 真实 {real}；"
             f"dev {n - len(test)} / test {len(test)}（test 已确认 {test_ok}）。",
             "",
             "| " + " | ".join(cols) + " |",
             "|" + "---|" * len(cols)]
    lines += ["| " + " | ".join(r[c] for c in cols) + " |" for r in rows]
    lines.append("<!-- gold:end -->")
    return "\n".join(lines)


def check_gold_splits(sets):
    """V6 划分纪律。sets = {名: [行]}。返回 (problems, notes)。
    同一句问题不能一边在 dev、一边在 test：guide 题「意图」指向的 G 必须存在且划分相同。
    test 只收已确认的题：待确认的 test 题不算 test 成立，只提示，不判失败（确认是人工步骤）。"""
    problems, notes = [], []
    intent = {r["编号"]: r for r in sets.get("intent", [])}
    for r in sets.get("guide", []):
        gid = r["意图"].strip()
        if gid in ("", "—"):
            continue
        g = intent.get(gid)
        if g is None:
            problems.append(f"eval/gold/guide/{r['编号']}.json 意图「{gid}」在 eval/gold/intent/ 里不存在")
        elif g["划分"] != r["划分"]:
            problems.append(f"{r['编号']}（{r['划分']}）和它的意图题 {gid}（{g['划分']}）划分不同：同一句问题必须在同一边")
    for name, rows in sets.items():
        pending = [r["编号"] for r in rows if r["划分"] == "test" and r["状态"] != "已确认"]
        if pending:
            notes.append(f"{name} 的 test 还有 {len(pending)} 题待确认，确认前不计入 test：{'、'.join(pending)}")
    return problems, notes


def run_gold(write):
    """返回 (problems, notes)。不加 write 只检查 Markdown 是否和 JSON 一致。"""
    problems, notes = [], []
    sets = {}
    for name, (md_name, _) in GOLD_SETS.items():
        rows = load_gold(name, problems)
        sets[name] = rows
        md = P.ROOT / "eval" / md_name
        text = md.read_text(encoding="utf-8")
        pat = re.compile(rf"<!-- gold:begin {name} -->.*?<!-- gold:end -->", re.S)
        if not pat.search(text):
            problems.append(f"eval/{md_name} 里找不到 <!-- gold:begin {name} --> … <!-- gold:end --> 标记")
            continue
        block = render_gold_block(name, rows)
        new = pat.sub(lambda _: block, text, count=1)
        if new == text:
            notes.append(f"eval/{md_name}：{len(rows)} 条，和 JSON 一致")
        elif write:
            md.write_text(new, encoding="utf-8")
            notes.append(f"eval/{md_name}：{len(rows)} 条，已重新生成")
        else:
            problems.append(f"eval/{md_name} 和 eval/gold/{name}/ 不一致，运行 gold --write 重新生成")
    sp, sn = check_gold_splits(sets)
    return problems + sp, notes + sn


# ---------- 数据边界：导购判断不回写 DATA ----------

# FitMVP 允许调用的 DATA 命令：领图、查图、体检、回写编号。其余（curate、domain-curate、
# badcase、sync、eval-check、eval-suite、src.pipeline.*）都会改 DATA 的素材或质检结论，归 DATA 自己管。
BOUNDARY_ALLOWED_CMDS = {"export-fitmvp", "domain-export", "resolve", "lint", "link-fitmvp"}
BOUNDARY_DOCS = ["CLAUDE.md", "README.md", "skills", "schema", "docs"]
BOUNDARY_CMD_RE = re.compile(r"src\.wiki\.manager\s+([a-z][a-z-]*)|(src\.pipeline\.[a-z_]+)")
BOUNDARY_REF_KEYS = {"fitmvp", "fitmvp_linked_at"}
BOUNDARY_REF_VALUE_RE = re.compile(
    r"^(supplied:\d{4}-\d{2}-\d{2}|\d{3}|ITM-\d{3,}|(HOM|ARC|AES|IDEA|PER)-\d{3,})$")
BOUNDARY_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")
# FitMVP 编号（大写；DATA 自己的概念 ID 是小写 aes-/idea-，不会误判）
BOUNDARY_ID_RE = re.compile(r"\b(ITM|HOM|ARC|AES|IDEA|PER)-\d{3,}\b")
# 导购判断词：只在 FitMVP 卡片和推荐里出现，DATA 只写客观视觉事实
BOUNDARY_JUDGMENT_RE = re.compile(
    # 「沙漏形」会描述物件、「宽腿短裤」含「腿短」，所以身材词收得比较紧
    r"痛点|避雷|适用场景|适用温区|温区|梨形身材|梨形|苹果形|(?<![宽阔长直])腿短|肩窄|小肚子|胯宽|显瘦|显高|显腿长|遮胯|遮肚|藏肉")
BOUNDARY_SKIP_KEYS = {"id", "sha256", "dhash", "downstream_refs", "snapshot_at", "curated_at"}


def _boundary_doc_files():
    for name in BOUNDARY_DOCS:
        p = P.ROOT / name
        if p.is_file():
            yield p
        elif p.is_dir():
            yield from sorted(p.rglob("*.md"))


def _text_leaves(value, key=""):
    """递归取出记录里的文本值；跳过 ID、哈希、路径和链接。"""
    if key in BOUNDARY_SKIP_KEYS or key.endswith(("_path", "_url", "_urls")):
        return
    if isinstance(value, str):
        yield key, value
    elif isinstance(value, list):
        for v in value:
            yield from _text_leaves(v, key)
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from _text_leaves(v, k)


def _judgment_hits(text):
    return sorted({m.group(0) for m in BOUNDARY_ID_RE.finditer(text)}
                  | {m.group(0) for m in BOUNDARY_JUDGMENT_RE.finditer(text)})


def boundary():
    """返回 (problems, notes)。problems 为空即通过。"""
    problems, notes = [], []

    # ① FitMVP 文档里的 DATA 命令白名单
    n_cmds = 0
    for path in _boundary_doc_files():
        for ln, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for m in BOUNDARY_CMD_RE.finditer(line):
                n_cmds += 1
                cmd = m.group(1) or m.group(2)
                if cmd not in BOUNDARY_ALLOWED_CMDS:
                    problems.append(f"[命令] {path.relative_to(P.ROOT)}:{ln} 调用了 DATA 写入命令 `{cmd}`；"
                                    f"FitMVP 只能用 {'、'.join(sorted(BOUNDARY_ALLOWED_CMDS))}")
    notes.append(f"FitMVP 文档里的 DATA 命令 {n_cmds} 处已核对")

    data_dir = P.ROOT / "DATA" / "data"
    if not data_dir.exists():
        notes.append("没有 DATA/data/，跳过快照与品牌档案检查")
        return problems, notes

    # ② downstream_refs 只能写编号；③ 文本字段不能有 FitMVP 编号和导购判断词
    n_recs = 0
    for name in sorted(set(DATA_SNAPSHOTS.values())):
        path = data_dir / name
        if not path.exists():
            notes.append(f"没有 {name}，跳过")
            continue
        raw = json.loads(path.read_text(encoding="utf-8"))
        recs = raw if isinstance(raw, list) else next((v for v in raw.values() if isinstance(v, list)), [])
        for r in recs:
            if not isinstance(r, dict):
                continue
            n_recs += 1
            rid = r.get("id", "?")
            refs = r.get("downstream_refs") or {}
            if not isinstance(refs, dict):
                problems.append(f"[回写] {name} {rid}：downstream_refs 不是对象：{refs!r}")
                refs = {}
            for k, v in refs.items():
                if k not in BOUNDARY_REF_KEYS:
                    problems.append(f"[回写] {name} {rid}：downstream_refs 多了键 `{k}`，只允许 {'、'.join(sorted(BOUNDARY_REF_KEYS))}")
                elif k == "fitmvp" and not BOUNDARY_REF_VALUE_RE.match(str(v)):
                    problems.append(f"[回写] {name} {rid}：downstream_refs.fitmvp = {v!r}，只能是 supplied:日期 或 FitMVP 编号")
                elif k == "fitmvp_linked_at" and not BOUNDARY_DATE_RE.match(str(v)):
                    problems.append(f"[回写] {name} {rid}：downstream_refs.fitmvp_linked_at = {v!r}，只能是日期")
            for key, text in _text_leaves(r):
                hits = _judgment_hits(text)
                if hits:
                    problems.append(f"[判断] {name} {rid}.{key} 出现 {'、'.join(hits)}：「{text[:60]}」")
    notes.append(f"DATA 快照记录 {n_recs} 条已核对")

    brands = sorted((P.ROOT / "DATA" / "wiki" / "brands").glob("*.md"))
    for path in brands:
        for ln, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            hits = _judgment_hits(line)
            if hits:
                problems.append(f"[判断] {path.relative_to(P.ROOT)}:{ln} 出现 {'、'.join(hits)}：「{line.strip()[:60]}」")
    notes.append(f"DATA 品牌档案 {len(brands)} 页已核对")
    return problems, notes


def main(argv=None):
    ap = argparse.ArgumentParser(description="FitMVP 推荐结果校验 / 卡片体检 / 索引生成 / 意图评测")
    ap.add_argument("--root", help="项目根目录（默认是本脚本的上一级，测试时用）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="校验结构化结果块 JSON")
    c.add_argument("file", help="JSON 文件路径，- 表示从 stdin 读")
    c.add_argument("--hydrate", action="store_true", help="校验通过后只读回查 DATA 快照，拼出确定性的图文渲染元数据")
    c.add_argument("--json", action="store_true", dest="as_json", help="以纯 JSON 输出校验结果（配合 --hydrate 可直接给 Dify / 前端消费）")
    c.add_argument("--strict-media", action="store_true", help="配合 --hydrate：若有图片缺失或上游状态非 approved/featured，返回退出码 1")
    d = sub.add_parser("candidates", help="按硬约束列出合法候选")
    d.add_argument("--color", action="append", help="色系或同义词，可多次")
    d.add_argument("--category", action="append", help="品类，可多次")
    d.add_argument("--temp", help="温区，如 16–25℃")
    d.add_argument("--limit", type=int, default=30)
    m = sub.add_parser("match", help="V3 双库对比：结构化查询同时比对 Look 索引与单品索引")
    m.add_argument("file", help="JSON 文件路径，- 表示从 stdin 读")
    m.add_argument("--top-items", type=int, default=8, help="每个单品查询保留的候选数")
    m.add_argument("--top-looks", type=int, default=10, help="有单品查询时保留的 Look 候选数；没有单品查询时列出全部")
    li = sub.add_parser("lint", help="V4 卡片体检（评测第一层脚本项）")
    li.add_argument("paths", nargs="*", help="只报告这些卡片；不给则体检全部")
    ix = sub.add_parser("index", help="V4 从卡片 frontmatter 生成各库 index.md")
    ix.add_argument("--db", action="append", choices=sorted(DB_NAMES), help="只处理这些库，可多次")
    ix.add_argument("--write", action="store_true", help="写入文件；不加只打印预览")
    ix.add_argument("--force", action="store_true", help="lint 有错误时也写入")
    it = sub.add_parser("intent", help="V4 意图识别对金标准（评测第二层）")
    it.add_argument("dir", help="模型输出目录，内含 G01.json …")
    it.add_argument("--all", action="store_true", help="连「待确认」的金标准一起跑")
    it.add_argument("--threshold", type=float, default=0.9, help="通过率合格线，默认 0.9")
    sub.add_parser("boundary", help="数据边界：导购判断不回写 DATA（只读）")
    rp = sub.add_parser("report", help="给一个轮次目录生成 _report.json（web/ 标注台读）")
    rp.add_argument("dir", help="如 eval/cases/guide/R1/ 或 eval/cases/intent/R1/")
    ag = sub.add_parser("agreement", help="V6 judge 与人工的一致率（只算 dev，按 judge 版本分组）")
    ag.add_argument("dir", nargs="?", help="默认 eval/cases/guide/")
    g = sub.add_parser("gold", help="金标准：检查 / 生成 eval/*-gold.md 里由 JSON 生成的表格")
    g.add_argument("--write", action="store_true", help="重新生成表格；不加只检查是否一致")
    a = ap.parse_args(argv)
    if a.root:
        set_root(a.root)

    try:
        if a.cmd == "report":
            report, out = run_report(a.dir)
            res = report["results"]
            ok = sum(1 for r in res.values() if r.get("pass"))
            print(f"轮次报告：{report['round']} 共 {len(res)} 题，脚本项通过 {ok} 题，已写入 {out}")
            for k, r in res.items():
                if not r.get("pass"):
                    why = r.get("error") or "；".join(r.get("reasons") or []) or "；".join(f"{f}：{v['msg']}" for f, v in r.get("fields", {}).items() if not v["ok"])
                    print(f"  ✘ {k} {why}")
            for k, r in res.items():
                for p in (r.get("judge") or {}).get("problems", []):
                    print(f"  ⚠ {k} judge：{p}")
            for split, stats in report.get("agreement", {}).items():
                line = "；".join(f"{dim} {c['一致']}/{c['都判过']}" for dim, c in stats.items() if c["都判过"])
                print(f"  judge 与人工一致（{split}）：{line or '还没有双方都判过的题'}")
            return 0
        if a.cmd == "agreement":
            res = run_agreement(a.dir)
            if not res:
                print("judge 一致率：dev 上还没有 judge 结果")
                return 0
            print(f"judge 一致率（只算 dev；可信 = 双方都判过 ≥ {JUDGE_TRUST_MIN} 题且一致率 ≥ {JUDGE_TRUST_RATE:.0%}）")
            for ver, stats in sorted(res.items()):
                print(f"{ver}：")
                for dim in GUIDE_DIMS:
                    c = stats.get(dim)
                    if not c:
                        continue
                    rate = f"{c['一致率']:.0%}" if c["一致率"] is not None else "—"
                    print(f"  {'✔ 可信' if c['可信'] else '· 未可信'}  {dim}：一致 {c['一致']}/{c['都判过']}（{rate}），"
                          f"人工判过 {c['人工']}，judge 判过 {c['judge']}")
            return 0
        if a.cmd == "gold":
            problems, notes = run_gold(a.write)
            print(f"金标准：{'通过' if not problems else f'不通过（{len(problems)} 处）'}")
            for n in notes:
                print(f"  · {n}")
            for p in problems:
                print(f"  ✘ {p}")
            return 1 if problems else 0
        if a.cmd == "boundary":
            problems, notes = boundary()
            print(f"数据边界检查：{'通过' if not problems else f'不通过（{len(problems)} 处）'}")
            for n in notes:
                print(f"  · {n}")
            for p in problems:
                print(f"  ✘ {p}")
            return 1 if problems else 0
        if a.cmd == "lint":
            report, ok_count, total, overflow = lint(a.paths)
            print(f"卡片体检：{ok_count}/{total} 张四项全部为 true")
            for path, cid, res in report:
                flags = " | ".join(f"{k} {'false' if res.get(k) else 'true'}" for k in LINT_ITEMS)
                print(f"{'✔' if not any(res.values()) else '✘'} {cid or '?'}  {path}\n    {flags}")
                for k in LINT_ITEMS:
                    for msg in res.get(k, []):
                        print(f"    ✘ [{k}] {msg}")
            for aes, ids in overflow.items():
                print(f"✘ 审美概念 {aes} 的精选超过 3 个：{ids}")
            return 0 if ok_count == total and not overflow else 1
        if a.cmd == "index":
            out, problems = run_index(a.db, a.write, a.force)
            for line in out:
                print(line)
            for p in problems:
                print(f"✘ {p}")
            return 1 if problems else 0
        if a.cmd == "intent":
            results, passed, rate, n_gold, thr = run_intent(a.dir, a.all, a.threshold)
            scope = "全部" if a.all else "已确认"
            print(f"意图识别评测：{scope}金标准 {len(results)} 条（金标准共 {n_gold} 条），逐字段全部一致 {passed} 条，通过率 {rate:.0%}（合格线 {thr:.0%}）")
            by_src = {}
            for r, res, err in results:
                src = "真实" if r.get("来源", "合成").startswith("真实") else "合成"
                ok = bool(res) and not err and all(o for o, _ in res.values())
                tot, hit = by_src.get(src, (0, 0))
                by_src[src] = (tot + 1, hit + ok)
            if by_src:
                print("  按来源：" + "；".join(f"{s} {h}/{t}" for s, (t, h) in sorted(by_src.items(), key=lambda x: x[0] != "真实"))
                      + ("" if "真实" in by_src else "（还没有真实题，通过率只反映合成种子题）"))
            if not results:
                print("  没有可评测的条目" + ("" if a.all else "：金标准还没有「已确认」的行，可先用 --all 试跑"))
                return 1
            for r, res, err in results:
                if err:
                    print(f"✘ {r['编号']} {r['问题']}\n    {err}")
                    continue
                bad = [(k, msg) for k, (ok, msg) in res.items() if not ok]
                print(f"{'✔' if not bad else '✘'} {r['编号']} {r['问题']}")
                for k, msg in bad:
                    print(f"    ✘ {k}：{msg}")
            return 0 if rate >= thr else 1
        if a.cmd == "check":
            raw = sys.stdin.read() if a.file == "-" else Path(a.file).read_text(encoding="utf-8")
            payload = json.loads(raw)
            out_obj = run_check(payload, hydrate=a.hydrate, strict_media=a.strict_media)
            if a.as_json:
                print(json.dumps(out_obj, ensure_ascii=False, indent=2))
                return out_obj["code"]
            code, reasons, notes, hydrated = out_obj["code"], out_obj["reasons"], out_obj["notes"], out_obj.get("hydrated")
            label = {0: "通过", 1: "不通过", 2: "输入错误"}[code]
            print(f"校验结果：{label}")
            for n in notes:
                print(f"  · 说明：{n}")
            for r in reasons:
                print(f"  ✘ {r}")
            if code == 0:
                extra = f" entities={payload.get('entity_ids')}" if payload.get("entity_ids") else ""
                print(f"  ✔ looks={payload.get('look_ids') or []} items={payload.get('item_ids') or []} anchors={payload.get('anchor_item_ids') or []}{extra}"
                      + (f" alts={payload.get('alt_item_ids')}" if payload.get("alt_item_ids") else "") + " 全部存在且满足硬约束")
            if hydrated is not None:
                print(f"【回表媒体信息】media_ready={hydrated['media_ready']}")
                for lk in hydrated["looks"]:
                    flag = "✔" if (lk["data_ready"] and lk["image_exists"]) else "⚠"
                    print(f"  {flag} Look {lk['id']} | {lk['image_path'] or '无原图'} | {lk['source_page_url'] or '无来源页'}")
                for it in hydrated["items"]:
                    flag = "✔" if (it["data_ready"] and it["image_exists"]) else "⚠"
                    print(f"  {flag} Item {it['id']} [{it['image_source']}] | {it['image_path'] or '无原图'} | {it['display_hint']}")
                for it in hydrated.get("alts", []):
                    flag = "✔" if (it["data_ready"] and it["image_exists"]) else "⚠"
                    print(f"  {flag} 近似替代 {it['id']} [{it['image_source']}] | {it['image_path'] or '无原图'} | {it['display_hint']}")
                for ent in hydrated["entities"]:
                    flag = "✔" if (ent["data_ready"] and ent["image_exists"]) else "⚠"
                    print(f"  {flag} Entity {ent['id']} | {ent['image_path'] or '无原图'} | {ent['source_page_url'] or '无来源页'}")
                for w in hydrated["warnings"]:
                    print(f"  ⚠ {w}")
                print("--- HYDRATED JSON ---")
                print(json.dumps(hydrated, ensure_ascii=False, indent=2))
            return code
        if a.cmd == "match":
            raw = sys.stdin.read() if a.file == "-" else Path(a.file).read_text(encoding="utf-8")
            code, reasons, notes, item_results, look_rows, excluded = match(json.loads(raw), a.top_items, a.top_looks)
            for n in notes:
                print(f"说明：{n}")
            if code:
                print("对比结果：输入错误")
                for r in reasons:
                    print(f"  ✘ {r}")
                return code
            for k, q, color, rows in item_results:
                label = "、".join(f"{x}={q[x]}" for x in ("角色", "品类", "主色_色系", "适用温区层") if q.get(x))
                print(f"【单品库 · 查询 {k}】{label or '（无可比字段）'}")
                if not rows:
                    print("  库里没有同品类单品")
                for score, it, mc, mp, mw, mpr in rows:
                    price = it.get("价格") or "—"
                    desc = it.get("检索描述") or "—"
                    print(f"  {it['Item ID']} | {it['品类']} | 色系{mc} 层位{mp} 保暖{mw} 价格：{mpr} | {it['主色_色系']}（{it['主色_具体']}）| {it['单品描述（版型+特征）']} | {it['材质与厚度属性']} | {it['适用温区层']} | {price} | 检索描述：{desc} | Look {it['关联 Look IDs']}")
            print(f"【Look 库】温区标记：✔ 覆盖 / △ 部分重叠 / ▽ 无交集 / – 未给温区" + (f"；按硬约束温区淘汰 {excluded} 套" if excluded else ""))
            for hits, mark, lk in look_rows:
                print(f"  {lk['ID']} | 单品匹配分 {hits} | 温区{mark} {lk['温区']} | {lk['风格']} | {lk['适用场景']} | 痛点：{lk['解决的核心痛点']} | 避雷：{lk['避雷人群']} | 检索描述：{lk.get('检索描述') or '—'} | {lk['文件路径']}")
            if not look_rows and not any(r for *_, r in item_results):
                print("库里没有符合条件的候选")
                return 1
            return 0
        code, reasons, notes, its, lks = candidates(a.color, a.category, a.temp, a.limit)
        for n in notes:
            print(f"说明：{n}")
        if code:
            for r in reasons:
                print(f"✘ {r}")
            return code
        print(f"合法单品候选 {len(its)} 条：")
        for it in its:
            print(f"  {it['Item ID']} | {it['品类']} | {it['主色_色系']}（{it['主色_具体']}）| {it['单品描述（版型+特征）']} | Look {it['关联 Look IDs']}")
        print(f"合法 Look 候选 {len(lks)} 条：")
        for lk in lks:
            print(f"  {lk['ID']} | {lk['风格']} | {lk['适用场景']} | {lk['温区']} | {lk['文件路径']}")
        if not its and not lks:
            print("库里没有符合条件的候选")
            return 1
        return 0
    except (ValueError, json.JSONDecodeError, OSError) as e:
        print(f"校验结果：输入错误\n  ✘ {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
