# CLAUDE.md — DATA 上游素材资产层与 LLM Wiki 规则

## 一、定位与上下游关系

`DATA/`（FitMVP 仓库的子目录）是项目的**上游多域素材资产层（Data Asset & Triage Layer）**，负责穿搭、家居、建筑、书目概念与独立人物锚点的素材采集、去重落盘、本地逐条质检筛选与稳定供数；既服务个人「第二大脑」持续沉淀，也作为未来产品与下游 FitMVP 知识图谱的干净上游池。

参照 Karpathy「LLM Wiki」三层结构，本仓库内部划分为：

1. **原始数据层（`data/`）**：只读原图 `images/`（含 `home/`、`arch/`）、缩略图 `thumbs/`、元数据库 `snapshot.db`（含 `looks`、`item_assets`、`home_assets`、`arch_assets`、`concept_assets`、`person_assets` 六张表与对应 `fitmvp_ready_*` 视图）、JSON 快照导出与按 `sha256` 持久化的质检账本（`curation_ledger.json` + `domain_curation_ledger.json`）。
2. **知识与索引层（`wiki/`）**：
   - `wiki/index.md`：全资产池总仪表盘（穿搭 + 单品 + 家居 + 建筑 + 概念 + 人物锚点）
   - `wiki/catalog/approved.md`：**穿搭可用素材总表**（`approved` / `featured`）
   - `wiki/catalog/items_approved.md`：**单品可用素材总表**（`approved` / `featured`，`fitmvp_ready_items`）
   - `wiki/catalog/home_approved.md` / `arch_approved.md`：**家居与建筑可用实体总表**
   - `wiki/catalog/concepts_approved.md`：**按书目整理的审美与哲学概念总表**（不独立推荐）
   - `wiki/catalog/persons_anchor_approved.md`：**独立人物意象锚点总表**（`recommendable=false`，严禁独立推荐）
   - `wiki/catalog/unreviewed_queue.md` / `domain_unreviewed_queue.md`：待质检队列
   - `wiki/catalog/rejected.md` / `domain_rejected.md`：软废弃账本
   - `wiki/brands/{brand_slug}.md`：穿搭品牌档案与「品牌规律」区块
   - `wiki/schema/curation.md` / `wiki/schema/domain-curation.md` / `wiki/schema/acquisition-playbook.md`：质检受控词表、判别标准与采集经验规约
   - `wiki/contracts/fitmvp-interface.md`：与 FitMVP 的正式对接契约
   - `wiki/log.md`：只追加操作日志
3. **规则与操作层（本文件 + `src/wiki/` + `src/pipeline/` + `eval/`）**：所有写库、同步、质检、体检、供数、评测与 Badcase 记录都通过标准 CLI 或 API 执行，禁止手改 `snapshot.db` 绕过账本。

## 二、路由规则（Agent 执行指南）

| 用户意图 / 触发词 | 必须执行的动作 |
|---|---|
| “质检 / 审图 / 筛图 / 标注素材” + 品牌或批次 | 穿搭读取 `wiki/schema/curation.md`、多域与单品读取 `wiki/schema/domain-curation.md`；逐张**实际看图**后判断 `curation_status`、`shot_type`、`reject_reason`、`quality_score`、客观 `curation_notes` 及视觉字段，穿搭用 `.venv/bin/python -m src.wiki.manager curate`，单品与多域用 `.venv/bin/python -m src.wiki.manager domain-curate --domain {items|home|arch|concepts|persons}`（批量 JSON 默认自动过 `eval-check` 门禁，构图字段统一用 `shot_type`）落盘并同步 `wiki/`；每审完一个品牌的一批穿搭图，按 `wiki/schema/curation.md` 第七节把确认到的规律回填到 `wiki/brands/{slug}.md` 的「品牌规律」区块 |
| “记 Badcase / 复盘 / 评测 / 跑 eval” | 参照 `eval/eval-log.md` 的 4 维度 true/false 标准判定，使用 `.venv/bin/python -m src.wiki.manager badcase` **只追加** `BC-DATA-NNN` 记录（不得改写历史），必要时同步固化复现 JSON 到 `eval/cases/` 并跑 `.venv/bin/python -m src.wiki.manager eval-suite` 回归 |
| “给 FitMVP 供数 / 选图 / 导出素材” | 仅从 `approved` / `featured` 池抽取，执行 `.venv/bin/python -m src.wiki.manager export-fitmvp`（默认可配合 `--fitmvp-sources ../looks_db/sources.md` 自动去重），严禁将 `unreviewed` 或 `rejected` 素材交给 FitMVP |
| “增量采集 / 扩充品牌 / 导入本地图” | 先读 `wiki/schema/acquisition-playbook.md` 并跑 `.venv/bin/python -m src.pipeline.acquisition_audit` 确认高产出源；官网增量采集使用 `.venv/bin/python -m src.pipeline.build_snapshot --mode incremental`（默认启用 `prefilter.py` 竖幅/黑白/噪声预过滤）；官网价格带刷新用 `.venv/bin/python -m src.pipeline.fetch_prices --write`；本地图片导入使用 `.venv/bin/python -m src.pipeline.import_local`；完成后执行 `sync` 与 `lint` |
| “同步 Wiki / 更新索引” | 执行 `.venv/bin/python -m src.wiki.manager sync --log` |
| “体检 / lint / 核对 FitMVP” | 执行 `.venv/bin/python -m src.wiki.manager lint`（需要跨项目核对时加 `--fitmvp-sources ../looks_db/sources.md`） |
| “按 sha256 查图 / 反查 ID” | 执行 `.venv/bin/python -m src.wiki.manager resolve <sha256前12位>` |

## 三、核心铁律（禁止违反）

1. **零 ID 漂移原则**：新增采集与本地导入一律使用 **增量模式（`--mode incremental`）**，永不清空既有 `images/` 与既有 `id`。若极特殊情况必须 `--mode rebuild`，需先确认下游影响，且系统会通过 `data/curation_ledger.json` 按 `sha256` 自动恢复质检状态。
2. **以 `sha256` 为唯一真值**：所有跨项目引用与质检持久化均以 `sha256` 为锚点。
3. **软废弃，不硬删**：非穿搭图（单品平铺、博客封面、局部特写、严重遮挡等）标记为 `curation_status = 'rejected'` 并填写 `reject_reason`，原图与 `sha256` 保留以便去重与防重抓，但通过 `fitmvp_ready_looks` 视图彻底与下游隔离。
4. **质检必须以看图为准，严禁瞎猜**：
   - DATA 的 `styles` / `tags` / `color_families` 为品牌级与像素统计粗标，仅作检索粗筛，不代表逐图事实。
   - `curation_notes` 只写客观视觉事实（如“正面全身、自然光清晰、鞋包完整”或“仅鞋部局部特写”），禁止堆砌“高级感/松弛感/百搭”等空洞形容词。
5. **只读边界**：不越界修改 FitMVP 内部的 `looks_db/`、`items_db/` 或业务 Skill；DATA 专注把上游素材资产和 LLM Wiki 维护到干净、精准、即取即用。
