# 上游 DATA ↔ 下游 FitMVP 对接契约（Interface Contract）

> DATA 作为上游**素材资产与质检层**，FitMVP 作为下游**穿搭知识与导购路由层**。两仓库通过本地文件系统、SQLite 视图、Wiki 清单与本地 HTTP API 低耦合协作。

## 一、职责边界

| 维度 | DATA（上游） | FitMVP（下游） |
|---|---|---|
| 原图与缩略图存储 | 唯一持有者（`data/images/`、`data/thumbs/`） | 只读引用 `DATA/data/images/...`，绝不复制原图 |
| 素材准入质检 | 逐图筛选 `approved`/`featured`/`rejected`，拦截非穿搭废图 | 只消费已通过质检的池子，不再把精力浪费在废图上 |
| ID 与 `sha256` 稳定性 | 默认增量采集/导入，保证既有 ID 零漂移；`curation_ledger.json` 按 `sha256` 持久化 | 登记 `sha256` 前 12 位作唯一凭据，`lint` 可反查校准 |
| 细粒度穿搭拆解 | 不做主观穿搭导购判断（不越界） | 负责 `looks_db/`、`items_db/`、受控色系词表与导购路由 |

## 二、FitMVP 推荐取数方式（3 种等价通道）

### 通道 A：直接读取 DATA LLM Wiki 清单（最适合 Agent 路由调用）
- 入口文件：`DATA/wiki/catalog/approved.md`（仅含 `approved` + `featured`，已按优先级排序并带好 `DATA/data/images/...` 相对路径）
- 品牌分表：`DATA/wiki/brands/{brand_slug}.md`

### 通道 B：调用 DATA 供数 CLI（推荐，自带品牌均衡与自动去重）
```bash
# 从 DATA 可用池按品牌均衡抽取 15 张，自动跳过 FitMVP/looks_db/sources.md 已登记的 sha256
.venv/bin/python -m src.wiki.manager export-fitmvp \
  --limit 15 \
  --fitmvp-sources ../looks_db/sources.md \
  --format sources-md \
  --mark-exported
```
支持输出格式：`sources-md`（直接贴入 `FitMVP/looks_db/sources.md`）、`json`、`table`。

### 通道 C：SQLite 视图与 HTTP API
- **SQLite 视图（推荐替代原 `FROM looks`）**：
  ```sql
  -- 仅从已质检可用池选图（彻底避免抽到未审或已废弃图片）
  SELECT id, brand, season, gender, shot_type, quality_score, image_path, sha256, source_page_url, curation_notes
  FROM fitmvp_ready_looks
  WHERE brand_slug IN ('auralee', 'our_legacy')
  ORDER BY CASE curation_status WHEN 'featured' THEN 0 ELSE 1 END, random()
  LIMIT 10;
  ```
- **HTTP API（本地服务 `127.0.0.1:8000`）**：
  - 筛选可用素材：`GET /api/v1/looks?ready_only=true&brand=Auralee`
  - 随机抽可用素材：`GET /api/v1/looks/random?ready_only=true&count=10`
  - 按 `sha256` 反查（用于 FitMVP `lint` 修 ID 漂移）：`GET /api/v1/looks/by-sha256/{sha12}`

## 三、向后兼容性保证

DATA 严格保持以下字段与路径永不破坏性变更：
1. `looks` 表原有 25 个字段名与语义完全保留（FitMVP 既有 SQL 语句无需修改即可运行）。
2. `fitmvp_ready_looks` 视图字段结构与 `looks` 表完全一致。
   - **Curation Schema v2（2026-12-09，纯新增列）**：`source_context` / `view_angle` / `visible_categories_json` / `color_reliable`（0/1/NULL）/ `color_cast`，定义见 `wiki/schema/curation.md` 第六节。原有字段不变；视图为 `SELECT *`，自动带出新列。
   - FitMVP 用法：`visible_categories` 对应 `items_db` 品类（outerwear=外套、top=内搭、bottom=下装、footwear=鞋履、bag_accessory=包袋配饰）；`color_reliable = false` 的图，拆图时 `主色_色系` 一律填 `待人工确认`。
   - `export-fitmvp` 新增筛选：`--source-contexts`、`--view-angles`、`--require-visible`、`--color-reliable-only`；`sources-md` 备注会附上非正面视角、可见品类与“颜色不可信”提示。
3. 原图路径固定为 `data/images/{brand_slug}/{season}/{id}.jpg`（相对 FitMVP 根目录为 `DATA/data/images/...`）。
4. 跨项目体检命令：
   ```bash
   .venv/bin/python -m src.wiki.manager lint --fitmvp-sources ../looks_db/sources.md
   ```
   可一次性核对 FitMVP 已登记的每一张图是否存在 ID 漂移、文件缺失或被上游后期废弃。

---

## 四、V4 多域扩展对接契约（家居 / 建筑 / 概念 / 独立人物锚点）

为对齐 FitMVP V4 审美探索图谱，`DATA/` 在完全保留 `looks` 契约的前提下，新增 4 个独立上游资产池（所有质检均按 `sha256` 持久化到 `data/domain_curation_ledger.json`，同步生成 JSON 快照与 Wiki 目录）：

| 资产域 | SQLite 就绪视图 | Wiki 入口 | 下游目标 | 是否可推荐实体 |
|---|---|---|---|---|
| 单品 `items` | `fitmvp_ready_items` | `wiki/catalog/items_approved.md` | `items_db/` (`ITM-`) | ✅ 是 |
| 家居 `home` | `fitmvp_ready_home` | `wiki/catalog/home_approved.md` | `home_db/` (`HOM-`) | ✅ 是 |
| 建筑 `arch` | `fitmvp_ready_arch` | `wiki/catalog/arch_approved.md` | `arch_db/` (`ARC-`) | ✅ 是 |
| 审美概念 `concepts (aesthetic)` | `fitmvp_ready_aesthetic_concepts` | `wiki/catalog/concepts_approved.md` | `concepts_db/` (`AES-`) | ❌ 否（枢纽） |
| 思想概念 `concepts (idea)` | `fitmvp_ready_idea_concepts` | `wiki/catalog/concepts_approved.md` | `concepts_db/` (`IDEA-`) | ❌ 否（只作解释） |
| 人物锚点 `persons` | `fitmvp_ready_persons_anchor_only` | `wiki/catalog/persons_anchor_approved.md` | `concepts_db/` (`PER-`) | ❌ 否（独立意象锚点，严禁独立推荐） |

常用供数与质检命令：
```bash
# 按域导出可用素材给 FitMVP（json 格式对 home/arch 自动附带 concept_candidates）
.venv/bin/python -m src.wiki.manager domain-export --domain items --format json
.venv/bin/python -m src.wiki.manager domain-export --domain home --format json
.venv/bin/python -m src.wiki.manager domain-export --domain arch --format json
.venv/bin/python -m src.wiki.manager domain-export --domain concepts --concept-kind idea --format json
.venv/bin/python -m src.wiki.manager domain-export --domain persons --format json

# 按域批量质检（默认过严苛门禁：书目出处 / fact_verified / 视觉一致性 / 禁用词 / 非推荐锁死）
.venv/bin/python -m src.wiki.manager domain-curate --domain arch --batch-json /path/to/batch.json --by llm_triage

# 双向核对与回写 DATA id ↔ FitMVP 编号（HOM-/ARC-/AES-/IDEA-/PER-）：
# 方式 A：显式写回单条或批量 FitMVP 编号到 downstream_refs
.venv/bin/python -m src.wiki.manager link-fitmvp --domain home --id home-artek-001 --fitmvp-id HOM-001
# 方式 B：只读扫描 FitMVP 卡片 frontmatter（源ID / sha256）反向核对或自动回写
.venv/bin/python -m src.wiki.manager lint --fitmvp-root ..
.venv/bin/python -m src.wiki.manager link-fitmvp --from-fitmvp-root ..
```

### 概念标签统一规则（PR #8 对齐）
- `home_assets` / `arch_assets` 的美学标签统一使用 `concept_assets` 的标准概念 slug（去掉 `aes-`/`idea-` 前缀，如 `bauhaus_functionalism`、`organic_architecture`、`phenomenology_of_space`）。
- 同时每条 `concept_assets` 维护 `tag_aliases` 对照表（如 `aes-bauhaus_functionalism` 含 `["bauhaus_functionalism", "bauhaus", "functionalism"]`）。
- `domain-export --domain home|arch --format json` 自动输出 `concept_candidates`（匹配到的 `aes-*`/`idea-*` ID 列表），供 FitMVP 入库时直接作为概念候选；`lint` 会自动拦截未命中任何审美概念候选的可用家居/建筑素材。

本地 HTTP API 只读接口：
- `GET /api/v1/domains/stats`
- `GET /api/v1/items?ready_only=true`
- `GET /api/v1/home?ready_only=true`
- `GET /api/v1/arch?ready_only=true`
- `GET /api/v1/concepts?ready_only=true&concept_kind=aesthetic|idea`
- `GET /api/v1/persons?ready_only=true`（响应显式返回 `recommendable: false, role_in_graph: "imagery_anchor"`）

---

## 五、在线导购回表出图契约（Hydration）

FitMVP 检索与校验只传递稳定编号（`look_ids` / `item_ids` / `entity_ids`），最终给用户展示图片与客观出处时，由 `scripts/validate_ids.py check --hydrate` 只读回查 `DATA/data/` 快照（`snapshot.json`、`items_snapshot.json`、`home_snapshot.json`、`arch_snapshot.json`）：
1. **定位顺序**：优先按卡片记录的 `源ID` 精确匹配；若发生 ID 漂移，自动按 `sha256` 前 12 位反查校准。
2. **状态门禁**：核对上游 `curation_status ∈ {approved, featured}` 且本地图片文件存在；若上游已 `archived` / `rejected`，标记 `data_ready: false` 并返回告警，禁止对外展示。
3. **单品图优雅降级**：单品卡已挂接 `items_snapshot.json` 时返回单品白底/平铺/裁剪图（`image_source: "item_asset"`）及客观商品事实（`materials_raw`、`product_url`、`price_amount`）；暂未挂接独立单品图时，自动回退到其关联 Look 的原图（`image_source: "look_fallback"`），供文案层或前端（含后续 Dify RAG 工作流）确定性渲染。
