# FitMVP · 审美探索图谱

一个 AI 审美与生活方式探索工具，正在产品化为邀请制的 AI 穿搭导购 Web 产品（V7，版本路线、架构与三个 Agent 的分工见 [docs/design-v7-web-product.md](docs/design-v7-web-product.md)，共用协作规则见 [AGENTS.md](AGENTS.md)）。它从穿搭导购起步，V4 起把穿搭、家居、建筑（之后是音乐、艺术、电影）挂到同一层**审美概念**上，可以从一个人、一件衣服、一栋房子或一个念头出发做跨领域推荐，并说清楚为什么能连在一起。它同时是个人的「外置大脑」和将来要产品化（前端页面、iOS）的数据底座。

仓库分两层：

- **上游 `DATA/`**：多领域素材资产层。负责采集（品牌 lookbook、Wikimedia 公开图、按书目整理的概念与人物）、去重、逐条质检，维护 LLM Wiki，并通过 CLI 稳定供数。这一层有自己的 Python 代码和 [DATA/CLAUDE.md](DATA/CLAUDE.md)。
- **下游 FitMVP（根目录）**：知识图谱与推荐层。靠本地 Markdown 卡片（YAML frontmatter + 正文）、受控词表、两阶段检索和模块化 Skill 跑通闭环；唯一的代码是只用标准库的校验脚本 `scripts/validate_ids.py`。

全局约束（路由、检索铁律、禁用词）见 [CLAUDE.md](CLAUDE.md)，V4 设计见 [docs/design-v4-aesthetic-graph.md](docs/design-v4-aesthetic-graph.md)，版本改动见 [CHANGELOG.md](CHANGELOG.md)，两层的对接契约见 [DATA/wiki/contracts/fitmvp-interface.md](DATA/wiki/contracts/fitmvp-interface.md)。

> **当前状态**：V4 的设计、词表、卡片字段、评测与脚本（P1、P2）已完成，并已和 DATA 的多领域供数联调通过。`CLAUDE.md` 与 `skills/` 仍是 V3 的穿搭导购流程，V4 的意图路由和各领域入库会在 P4 落地；家居、建筑、概念库还没有正式入库的卡片（P3）。

## 图谱结构

```
 实体层（可被推荐）   Look · 单品 · 家居 · 建筑 ·（之后）音乐 · 艺术 · 电影
        │  每个实体挂 1–N 个审美概念，必须写明经由哪些维度取值、依据是什么
 审美概念层（枢纽）   侘寂、极简主义、粗野主义、包豪斯功能主义 ……   ◀── 人物：只作意象锚点（「很有某某的感觉」），不可推荐
        │
 思想层（只作解释）   无常、形式追随功能、少即是多 ……
```

所有卡片和概念都用同一套**受控维度**描述（质感、结构、体量、色温、明度、饱和度、情绪、时代、文化源、亚文化，见 `schema/dimensions.md`），跨领域推荐按维度取值计算，不靠模型自由联想。

## 流程

```
DATA/  采集 ──▶ 去重落盘 ──▶ 逐条质检（approved / featured / rejected）──▶ wiki/catalog/*_approved.md
          │ export-fitmvp（穿搭）  domain-export（家居 / 建筑 / 概念 / 人物，附 concept_candidates）
          ▼
FitMVP 入库：卡片 frontmatter 记 源ID + sha256 ──▶ validate_ids.py lint（体检 + 核对 DATA 快照）
          │                                           ──▶ validate_ids.py index --write（生成各库 index.md）
          ▼                                           ──▶ DATA link-fitmvp（把 FitMVP 编号写回 DATA）
用户输入 ──意图识别（领域 / 精准·模糊·混合 / 任务）──▶ 各领域两阶段检索（跨领域时可交给子代理并行）
          ──▶ 结构化结果块 ──▶ validate_ids.py check ──▶ 文案润色 ──▶ eval/ 四层评测
```

穿搭导购目前按 V3 流程运行：`skills/02` 即时结构化 → `match` 双库对比 → 精排 → `check` → `skills/03` 文案。

## 目录

| 路径 | 作用 |
|---|---|
| `DATA/` | 上游多领域素材资产层：`data/`（原图、缩略图、`snapshot.db`、质检账本、各领域 JSON 快照）、`wiki/`（总索引、各领域可用池、品牌档案、质检标准、对接契约）、`src/`（采集、质检、供数 CLI 与本地 API）、`eval/`（质检评测） |
| `docs/design-v4-aesthetic-graph.md` | V4 设计稿：定位、三层结构、意图识别、子代理分发、表达红线、四层评测、落地顺序 |
| `schema/dimensions.md` | 审美维度受控词表与扩展规则（加取值、加维度不用改旧卡片） |
| `schema/cards.md` | 各类卡片的 frontmatter 字段、编号、索引列，以及从 DATA 入库的字段映射 |
| `schema/colors.md` | 穿搭颜色受控词表（13 个色系 + 2 个特殊值） |
| `looks_db/` | Look 卡片 + `index.md` + `sources.md`（从 DATA 领来的图的登记表，以 sha256 为凭据）；新卡片从 061 起编 |
| `items_db/` | 单品；新单品从 ITM-204 起编，V4 起一件一个文件 |
| `concepts_db/`、`home_db/`、`arch_db/` | V4 新库：审美概念 / 思想概念 / 人物锚点、家居、建筑（P3 入库后出现） |
| `skills/01-look-tagger.md` | 穿搭拆图、打标、入库 |
| `prompts/` | 导购规则正文与工具定义，会话线（Skill）和产品线（Web 后端）共用，见 `prompts/README.md` |
| `skills/02-guide-flow.md` | 穿搭导购：会话线怎么执行 `prompts/guide/` 的规则 |
| `skills/03-copy-polish.md` | 文案：会话线怎么取数，规则正文在 `prompts/guide/40-answer.md` |
| `tests/` | `validate_ids.py` 的单元测试（标准库 unittest，临时目录里搭迷你库，不碰真实数据） |
| `fitcore/` | 导购共享核心（只用标准库）：检索、校验、回表；命令行和产品后端共用，见 `fitcore/README.md` |
| `scripts/validate_ids.py` | FitMVP 侧唯一的代码（只用标准库）：`check` / `candidates` / `match`（在线导购，只读索引）；`lint` / `index`（离线维护）；`intent`（意图识别评测）；`gold`（金标准 JSON → Markdown 表）；`boundary`（导购判断不回写 DATA） |
| `web/` | 评测标注台（纯静态，Chromium 里直接读写 `eval/` 的 JSON），用法见 `web/README.md` |
| `eval/gold/` | 金标准数据源：`intent/G*.json` 意图题、`guide/RC*.json` 导购题，一题一个文件 |
| `eval/intent-gold.md`、`eval/guide-gold.md` | 判定口径与说明；题目表由 `gold --write` 从 JSON 生成，不手改 |
| `eval/eval-log.md` | Badcase、回归评测与 V4 四层评测记录（只追加） |

## 准备环境

DATA 的原图和缩略图（品牌 lookbook 仅限个人学习；家居、建筑多为 Wikimedia CC / 公版图，授权见各条 `license_note`）**不进 git**，由 `DATA/.gitignore` 排除。新 clone 下来的仓库没有 `DATA/data/images/`，卡片里的原图打不开，也没法拆图，需要在本地按 [DATA/README.md](DATA/README.md) 重新采集，或者从原机器拷过来。

DATA 的虚拟环境同样不进 git，第一次使用时新建：

```bash
cd DATA && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

FitMVP 侧的 `scripts/validate_ids.py` 只需要 Python 3.9+ 标准库。

## 用法

在 Claude Code 里直接对话，按 `CLAUDE.md` 的路由触发：

| 你说 | 触发 |
|---|---|
| 「质检 / 审图」+ 品牌或批次 | `DATA/CLAUDE.md`：逐张看图后写入质检状态 |
| 「从 DATA 领图 / 登记素材 / lint」 | `skills/01` 第 0 节：调用 DATA 的 `export-fitmvp` / `lint` |
| 「拆图 / 入库」+ 源 ID | `skills/01` |
| 「梨形，12℃ 见家长穿什么」「我有件黑皮夹克怎么搭」 | `skills/02` → 校验 → `skills/03` |
| 「记 Badcase / 复盘」 | `eval/eval-log.md` |

常用命令：

```bash
# 预览 DATA 穿搭可用池里可领的图（按品牌轮流、自动跳过已登记）
cd DATA && .venv/bin/python -m src.wiki.manager export-fitmvp --limit 10 --format table --fitmvp-sources ../looks_db/sources.md

# 导出 DATA 其他领域的可用素材（json 自带 concept_candidates）
cd DATA && .venv/bin/python -m src.wiki.manager domain-export --domain home --format json

# 跨项目体检：穿搭登记表 + V4 卡片 frontmatter 在 DATA 里是否漂移、缺失或被废弃
cd DATA && .venv/bin/python -m src.wiki.manager lint --fitmvp-sources ../looks_db/sources.md --fitmvp-root ..

# 入库后把 FitMVP 编号写回 DATA
cd DATA && .venv/bin/python -m src.wiki.manager link-fitmvp --from-fitmvp-root ..

# 数据边界：FitMVP 只调白名单命令，DATA 里没有回流的导购判断（入库、改 Skill 后都要跑）
python3 scripts/validate_ids.py boundary

# 校验脚本自己的单元测试（改 validate_ids.py 后必跑）
python3 -m unittest discover tests

# DATA 本地画廊与 API（http://127.0.0.1:8000/）
cd DATA && .venv/bin/python -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000

# 导购结果校验
python3 scripts/validate_ids.py check eval/cases/R1.json

# V4：卡片体检（含 DATA 快照核对）、从 frontmatter 重建索引、意图识别评测
python3 scripts/validate_ids.py lint
python3 scripts/validate_ids.py index --write
python3 scripts/validate_ids.py intent eval/cases/intent/<轮次>/
```

## Roadmap

**已完成**
- [x] V1：Markdown 库 + 两阶段检索 + 三个 Skill 跑通闭环
- [x] V2：颜色受控词表、`validate_ids.py` 程序兜底、单品层索引、回归评测 6 条全部通过
- [x] 素材层切换到 DATA：移除含本人照片的旧素材与派生卡片，DATA 并入子目录，取数改为调用 DATA 的供数 CLI
- [x] V4 P1：设计稿、审美维度词表、卡片字段定义、意图识别金标准 30 条（已确认）、四层二元评测模板
- [x] V4 P2：`validate_ids.py` 新增 `lint` / `index` / `intent`，`check` 扩展到新领域
- [x] DATA 多领域供数（家居、建筑、概念、人物锚点）并与 FitMVP 联调：字段映射、概念候选、sha256 双向对账；39 张可用穿搭图补齐 v2 视觉字段

**进行中**
- [ ] V3：推断优先导购的端到端用例（`eval/eval-log.md` 第四节）尚未在新库上运行
- [ ] DATA 逐图质检：穿搭 540 张里已有 39 张通过

**下一步**
- [ ] V4 P3：按 `schema/cards.md` 第七节入库——先从 DATA 领第一批 Look（新格式），再建审美概念、思想概念、人物锚点，然后开家居、建筑
- [ ] V4 P4：写 `skills/00-intent-router.md`；`skills/01` 改写 frontmatter；`skills/02` 改为接收意图块、按领域分发；`skills/03` 按新红线改（允许库内意象锚点）；更新 `CLAUDE.md`
- [ ] V4 P5：跑意图金标准与回归，按 Badcase 迭代；合格线为金标准逐字段通过率 ≥ 90%

**之后**
- [ ] 按 穿搭 → 家居 → 建筑 之后的顺序开放音乐、艺术、电影
- [ ] 扩充品牌与场景：DATA 目前以男装和中性款为主，女装很少；补齐缺口色系（粉紫）
- [ ] 产品化前处理图片授权（品牌 lookbook 不能直接对外展示）
