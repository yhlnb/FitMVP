# raw_images/ — 原始素材层（Raw Sources）

> 参照 Karpathy「LLM Wiki」三层结构：**原始素材层（本目录） → 知识层（`looks_db/` + `items_db/`） → 规则层（`CLAUDE.md` + `skills/`）**。
> `looks_db/` 卡片里的每一个判断，都必须能回溯到这里登记的某一张图。

## 素材来源：DATA（上游素材资产层 + LLM Wiki）

原图不放进本仓库，统一由同级目录的 **DATA 项目**供数。DATA 负责采集、去重、逐图质检（`approved` / `featured` / `rejected`）和 ID 稳定；FitMVP 只消费它质检通过的池子，负责拆图、建卡和导购。对接契约以 `../DATA/wiki/contracts/fitmvp-interface.md` 为准。

| 名称 | 位置（相对 FitMVP 根目录） |
|---|---|
| 可用素材总表（只含 `approved` + `featured`） | `../DATA/wiki/catalog/approved.md` |
| 品牌档案 | `../DATA/wiki/brands/{brand_slug}.md` |
| 原图 | `../DATA/data/images/{brand_slug}/{season}/{id}.jpg` |
| 质检标准 | `../DATA/wiki/schema/curation.md` |
| 供数 CLI | 在 DATA 根目录运行 `.venv/bin/python -m src.wiki.manager {export-fitmvp / lint / resolve}` |

本目录只保留三个文件：

```
raw_images/
├── README.md     # 本文件：本层规则
├── sources.md    # 素材登记表：从 DATA 领进来的图、状态、派生卡片
└── log.md        # 只追加的操作日志：add / ingest / lint
```

## 铁律

1. **不复制原图、不改 DATA**：DATA 的图片仅限个人学习使用，不得复制、提交进本仓库。FitMVP 侧对 DATA 只读，只调用它的供数 CLI，不直接改 `snapshot.db`、`curation_ledger.json` 或 `wiki/`。卡片和导购输出只引用 `../DATA/data/images/...` 路径。
2. **只领质检通过的图**：只能从 DATA 的 `approved` / `featured` 池领图（`export-fitmvp`、`approved.md` 或 `fitmvp_ready_looks` 视图），不得从 `unreviewed` / `rejected` 池或 `looks` 全表直接选。
3. **以 sha256 为准**：DATA 默认增量采集、承诺 ID 不漂移，但跨项目引用仍以 `sha256` 为唯一凭据。登记时必须同时记下 sha256 前 12 位；对不上时用 `resolve` 找回并回写（见 lint）。
4. **DATA 的标签只作参考**：`styles` / `tags` 是品牌级配置，`color_families` 是像素统计（会把背景墙算进去，词表也与 `schema/colors.md` 不同），不得抄进卡片或 `items_db`。DATA 质检给的 `shot_type` / `curation_notes`（如「鞋子出框」）是逐图的客观记录，可作拆图提示，但结论仍以看图为准。
5. **先登记后拆解**：图片必须先写进 `sources.md`，`skills/01` 才能对它拆图入库。
6. **废弃不删**：DATA 已在上游拦截非穿搭图；领进来后拆图时仍发现不能拆的，在 `sources.md` 里标 `discarded` 并写原因，行保留，并在回报里提示用户把这张图回报给 DATA 质检。

## 操作流程

### add（登记）— 从 DATA 领图

1. 在 DATA 根目录调用供数 CLI。它按品牌轮流抽取、`featured` 优先，并自动跳过 `sources.md` 里已登记的 sha256：
   ```bash
   cd ../DATA && .venv/bin/python -m src.wiki.manager export-fitmvp \
     --limit 10 --fitmvp-sources ../FitMVP/raw_images/sources.md \
     --format sources-md --mark-exported
   ```
   - 可加筛选：`--brands auralee our_legacy`、`--shot-types full_body three_quarter`、`--featured-only`、`--genders menswear`、`--seed 42`（可复现）。
   - 先不带 `--mark-exported`、用 `--format table` 预览；确认要领的批次再带 `--mark-exported` 正式导出（它会在 DATA 侧记下供数去向）。
   - 输出为空 = DATA 可用池里没有符合条件的图（或已全部领过），如实告诉用户，需要先在 DATA 侧质检，不得改从未审池取图。
2. 把输出的行原样追加到 `sources.md` 末尾（列与本表一致，状态为 `pending`）。
3. `log.md` 追加 `## [YYYY-MM-DD] add | {DATA ID 列表或范围} | 筛选条件`。

### ingest（拆图入库）— 执行 `skills/01-look-tagger.md`

1. 输入为 `sources.md` 中已登记的源 ID；拆图前用 `resolve {sha256 前 12 位}` 核对图片仍是登记的那张、且 DATA 没有把它改成 `rejected`。
2. 看图发现不是可拆的穿搭图 → 不建卡，状态改 `discarded` 并写原因。
3. 卡片落盘、`looks_db/index.md` 与 `items_db/index.md` 追加后，回写 `sources.md` 该行：状态改 `ingested`，填派生卡片编号与入库日期。
4. `log.md` 追加 `## [YYYY-MM-DD] ingest | {源 ID} → {卡片编号}`。

### lint（体检）— 用户说「体检素材库 / lint」时执行

1. 跨项目核对交给 DATA（只读 `sources.md`，不改 FitMVP）：
   ```bash
   cd ../DATA && .venv/bin/python -m src.wiki.manager lint --fitmvp-sources ../FitMVP/raw_images/sources.md
   ```
   按报告处理 `issues`：
   - `fitmvp_id_drift`：用 `resolve {sha256 前 12 位}` 查到新 ID 和路径，回写 `sources.md` 的源 ID 与原图路径，并同步改派生卡片头部的 `原图：` 行。
   - `fitmvp_missing_sha256`：DATA 里已找不到这张图，状态改 `missing`。
   - `fitmvp_uses_rejected`：DATA 后来把图判为废弃。`pending` 的改 `discarded`；`ingested` 的保留卡片，在备注写明「上游已废弃：{原因}」，交用户决定是否下架卡片。
2. FitMVP 侧再自查（只读 `sources.md` 与 `looks_db/index.md`，不打开卡片全文）：
   - `ingested` 但 `looks_db/index.md` 中找不到派生卡片编号的条目。
   - `pending` 积压：已登记但迟迟未拆图的素材。

结果写入 `log.md`：`## [YYYY-MM-DD] lint | 发现 N 项`，并逐条列出。

## 状态枚举

| 状态 | 含义 |
|---|---|
| `pending` | 已登记，尚未拆图 |
| `ingested` | 已拆图，派生卡片已入 `looks_db` |
| `discarded` | 不入库（注明原因） |
| `missing` | DATA 重建后按 sha256 也找不到这张图；派生卡片保留，原图缺失 |
