# 多域素材采集与质检标准（Multi-Domain Curation Schema · V4 扩展）

> 本标准用于 `DATA/` 上游多域资产层（**家居 `home`、建筑 `arch`、概念与哲学 `concepts`、人物锚点 `persons`**）的采集准入与本地质检，与穿搭质检标准 [curation.md](curation.md) 及下游 [FitMVP V4 设计稿](../../../docs/design-v4-aesthetic-graph.md) 保持一致。
> 双重定位：既支持「第二大脑」随手/批量录入（默认 `unreviewed`），也通过严格门禁保证「未来产品」上游可用池（`approved` / `featured`）的事实准确性与审美标准。

---

## 一、四类资产在图谱中的定位边界（硬规则）

| 资产域 | SQLite 表 | 下游对应 | 能否作为独立推荐实体 | 采集形态 |
|---|---|---|---|---|
| 家居 `home` | `home_assets` | `home_db/` (`HOM-`) | ✅ 是（`recommendable=1`） | 公开采集原图落盘 + 缩略图 + 本地视觉/事实质检 |
| 建筑 `arch` | `arch_assets` | `arch_db/` (`ARC-`) | ✅ 是（`recommendable=1`） | 公开采集原图落盘 + 缩略图 + 本地视觉/事实质检 |
| 概念 `concepts` | `concept_assets` | `concepts_db/` (`AES-` / `IDEA-`) | ❌ 否（`recommendable=0`；`aesthetic` 作枢纽，`idea` 仅作解释） | **按权威书籍/原典整理** + 书目核查 |
| 人物 `persons` | `person_assets` | `concepts_db/` (`PER-`) | ❌ 否（`recommendable=0`；独立建库，**仅作意象锚点**） | 专著/访谈录/官方档案整理 + 事实核查 |

---

## 二、家居（`home`）质检词表

- **`home_category`**（一一对应 FitMVP `schema/cards.md`）：
  - `furniture`（家具）/ `object`（器物）/ `lighting`（灯具）/ `textile`（织物）/ `space`（空间）
- **`shot_type`**（家居构图）：
  - `full_product`（完整单件器物/家具）/ `in_situ_space`（空间实景，能看清与环境比例）/ `detail_closeup`（局部材料纹理）/ `editorial_mood`（氛围空镜）/ `collage`（拼图，禁止入可用池）/ `unknown`
- **准入硬门禁（`approved` / `featured`）**：
  1. 必须实际看图核对：`shot_type` 不得为 `unknown` 或 `collage`；`color_cast` 与 `color_reliable` 必填且无冲突。
  2. 事实核查：`fact_verified = true`（设计师/品牌、主要材料、出处链接可查证，不确定的年份留空不瞎猜）。
  3. 版权溯源：保留 `original_image_url`、`source_page_url` 与 `license_note`（区分 CC/公版 与 官网仅个人学习）。
  4. `curation_notes` 只写一句话客观视觉/材料事实，禁止命中禁用空词。

---

## 三、建筑（`arch`）质检词表

- **`building_type`**：
  - `residence`（住宅）/ `museum`（美术馆）/ `religious`（宗教建筑）/ `public`（公共建筑）/ `commercial`（商业）/ `pavilion`（展亭）/ `cultural`（文化设施）/ `other`
- **`shot_type`**（建筑构图）：
  - `exterior_full`（完整建筑外观与体量）/ `interior_space`（核心室内空间与光影结构）/ `facade_detail`（立面或材料构造细节）/ `aerial_context`（场地/鸟瞰关系）/ `collage`（拼图，禁止入可用池）/ `unknown`
- **准入硬门禁（`approved` / `featured`）**：
  1. 必须实际看图核对：`shot_type` 不得为 `unknown` 或 `collage`；`color_cast` 与 `color_reliable` 必填。
  2. 事实核查：`fact_verified = true`（建筑师、地点城市与国家、主要材料、建成年份可交叉核证）。
  3. 保留完整 `license_note`（优先采集 Wikimedia Commons CC / 公版高清摄影图，方便未来产品化授权合规）。

---

## 四、概念与哲学（`concepts` · 按书籍整理）质检标准

- **`concept_kind`**：
  - `aesthetic`（审美概念枢纽 → `AES-`）
  - `idea`（哲学/思想概念，只作解释、严禁独立推荐 → `IDEA-`）
- **`source_tier`**：`primary_book`（经典原著/设计史专著）/ `academic_encyclopedia`（SEP/Britannica）/ `museum_archive`（Tate/MoMA）/ `curated_media`
- **按书籍整理硬门禁（`approved` / `featured`）**：
  1. **`source_books` 必填**：每条进入可用池的概念必须附带**至少 1 本结构化书籍出处**（至少包含 `title` 书名与 `author` 作者，尽量补全出版年份与关键论点 `key_takeaway`）。
  2. **`fact_verified = true`**：书名、作者、起源年代与地域核实无误。
  3. **`factual_summary` 客观化**：说明历史起源、核心主张及跨领域的物理/结构特征，禁止空洞营销词或 AI 废话。
  4. **`recommendable` 锁死为 `false`**。

---

## 五、人物意象锚点（`persons` · 独立表、非推荐）质检标准

- **`primary_domain`**：`arch` / `home` / `fashion` / `music` / `art` / `film` / `philosophy` / `multi`
- **独立锚点红线**：
  1. 数据库 `CHECK (recommendable = 0 AND role_in_graph = 'imagery_anchor')` + Pydantic `Literal[False]` + 门禁校验三重锁死：**人物永不作为独立推荐结果**。
  2. **`fact_verified = true`**：国籍、活跃年代、客观代表作与作品特征可查证。
  3. 必须附带至少 1 本专著/访谈录（`source_books`）或权威官网/普利兹克/博物馆链接（`source_urls`）。
  4. `factual_bio` 写清其作品反复出现的客观材料、结构、光影或剪裁语言，禁止空洞赞美。

---

## 六、多域通用 `reject_reason`

`low_visibility` · `heavy_crop` · `duplicate_visual` · `text_overlay` · `watermark` · `unverifiable_fact` · `missing_book_reference` · `marketing_buzzword` · `too_vague` · `duplicate_concept` · `off_domain` · `other`
