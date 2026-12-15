# CHANGELOG

## V7 · 2026-12-15 · 产品线调用 2：用户给了预算时必须说明价格条件

- `prompts/guide/25-candidates-web.md` 新增 25.5，25.2 的对照表加一行。#47 的 dev 抽查（RC18）里，有一次回答没说明价格待补的单品保证不了预算。原因是调用 2 只能从 `candidates` 的价格标记看到价格，Look 整卡里没有价格，从所选 Look 补进来的单品模型看不到价格。现在写明：有 `价格上限` 时，只要有一件单品的价格不是 ✔（价格待补、币种不同，或者不在候选里），或者只推荐了 Look，正文就要说明这个条件暂时保证不了。
- 只改产品线的 `25`，会话线的规则正文不变（会话线能看到 `check` 回表的价格）。

## V7 · 2026-12-15 · 首页方向改为桌面 V4，记下审查 #46、#47 时的决定

- 设计稿 3.4 改为桌面 V4：首页是漂浮单品卡和选牌，提交后卡片收拢再切到阅读界面；回答把问题和单品图排在一起，价格和链接放进单品详情。原来的唱片轮播和填空词块作为被替换的方向留了一行记录。完整规范见 #46 的 `app/client/DESIGN.md`。
- 界面上不区分「风格参考」和精确命中，差异写进正文或逐套说明。#30 里原来的这条要求撤销。
- 产品线默认写作模型保持 `gemini-3.8-flash`，不改成 Neon。#47 的修改改由 Antigravity 做。第九节、第十节已同步。

## V7 · 2026-12-15 · 产品线两次调用的提示词（#43）

- 新增 `prompts/guide/15-output-understand-web.md`（调用 1）：先输出复述，接 `===QUERY===`，再输出 JSON（`route`、`query`、`image_notes`）。估温、颜色归一都在复述里交代；复述不出现编号、品牌、价格。需要整套搭配时，提前加一条鞋履查询，因为调用 2 不能再检索。图片看不出服装时按 `chat` 处理，由调用 2 问唯一的澄清问题。
- 新增 `prompts/guide/25-candidates-web.md`（调用 2）：候选和 Look 整卡已经给出，不调用工具；先输出结果块，接 `===ANSWER===`，再写正文；`check` 由系统执行，不通过时按原因重选；`chat` 只写正文。和 `20`、`30`、`40` 冲突时以 `25` 为准，会话线规则正文不变。
- `prompts/README.md` 改为会话线、调用 1、调用 2 三套加载顺序；`tools.json` 只作为 `match` 参数格式的依据。
- 协议细节按 #43 里和 Codex 对齐的结果：分隔行独占一行，JSON 不加代码围栏；两次调用共用 1 次补调额度，一次回答最多调 3 次模型；额度用尽仍失败时发 `error`，不说成库内缺口。设计稿 3.5 同步改了这几条。

## V7 · 2026-12-15 · 产品线改为 2 次模型调用，记下三条决定

- 设计稿新增 3.5：产品线每次回答固定 2 次模型调用。调用 1 理解需求，输出一句复述（作为首段正文）、结构化查询和路由；后端跑 `match`，把候选和精排字段放进调用 2；调用 2 先出结果块，由后端 `check` 回表，再写正文。`check` 不通过时只补调 1 次。原因是 #42 实测一次回答要串行调 4–5 次模型，首段要 57 秒，本地工具只用 33 毫秒。护栏不变，会话线不变。
- 已定：产品线先用 Gemini；海淘数据先靠本地程序爬取，暂不申请联盟 feed；T6 视觉设计改派 Codex。第九节加上 T5b（#43），第十节把已定事项单列。
- `AGENTS.md` 红线第 5 条：模型协议改为 Chat Completions + 流式 + 图片输入，产品线不再依赖工具调用。

## V7 · 2026-12-14 · T2：导购规则正文抽到 prompts/

- 新建 `prompts/`：`guide/00-role.md`（角色、原则、红线）、`10-understand.md`（结构化查询）、`20-retrieve.md`（双库对比、精排、缺口）、`30-validate.md`（结果块 + check）、`40-answer.md`（回答写什么、取数、推荐理由、自检）、`50-output-session.md`（会话线 Markdown 格式）；`tools.json` 是 OpenAI 兼容的 `match` / `read_cards` / `check` 工具定义；`README.md` 写加载顺序、变量（`{{today}}`、`{{banned_words}}`）和两条线的工具对应。规则文本只用工具名，不写命令，不依赖某家模型。
- `skills/02` 从 284 行改为 58 行：按 Step 0–3 指向 `prompts/guide/`，只保留会话线的工具命令、会话线独有的例外（复盘可展示过程、缺口时提示从 DATA 领图、评测轮次写文件）和 Step 4 收题；Step 编号保留作锚点，`skills/04`、`CLAUDE.md` 的引用不用改。`skills/03` 改为指向 `40-answer.md`，只留会话线取数方式。
- 回归抽查（`eval/eval-log.md` 12.2 的 R2-T2-dev）：4 道 dev 题按新规则重答，`check` 全过；judge-v2 与 R1 同题相比没有退化（RC14 意图、审美转为 true，去 AI 味转为 false）。
## V7 · 2026-12-14 · T3：抽出共享核心 fitcore/

- `scripts/validate_ids.py` 里在线导购要用的逻辑搬进 `fitcore/` 包（只用标准库）：`tables`（索引、颜色、温区、硬约束、价格）、`frontmatter`、`cards`、`hydrate`、`check`、`match`，新增 `api` 的 `run_check` / `run_match`，给后端 import，输入输出都是 dict。用法见 `fitcore/README.md`。
- `validate_ids.py` 改成调用 `fitcore` 的命令行（2627 → 约 1370 行），lint / index / intent / gold / report / agreement / boundary 留在命令行里。路径改由 `fitcore.paths` 统一管理，`set_root()` 对所有模块生效并清空 DATA 快照缓存。
- 行为不变：在真实库上对 81 组命令（20 道 dev 题的 check 五种参数组合、5 组 match 各两种参数、candidates、lint、index、gold、boundary、agreement、stdin）比对新旧输出，逐字节一致；`report` 生成的 `_report.json` 除轮次名外一致。
- 测试 75 → 79 项：`run_check` 与 `check --json` 一致、`run_match` 结构化输出、输入错误、`set_root` 清缓存。

## V7 · 2026-12-14 · Web 产品化规划与多 Agent 分工（T1）

- 设计稿 `docs/design-v7-web-product.md`（三轮拷问对齐）：邀请制 Web 产品，版本 v0.1–v0.5（穿搭推荐 → 海淘链接 A / B → Try-on）及各版过关门槛；数据三分（内容 Markdown / 商业数据在卡片 / 运行时 Postgres）；会话线（Claude）与产品线（OpenAI 兼容模型层，先 Gemini）共用 `prompts/`；FastAPI + Vite React，阿里云新加坡区；原图按 sha256 转 WebP 上 OSS 私有 bucket；29 个海淘站点先探测再分批，联盟 feed 优先；扩库目标 150 Look / 1000 单品（海淘可买 ≥ 500）。
- 新增 `AGENTS.md`：Claude Code / Codex / Antigravity 三方共用的角色、目录、红线、worktree、分支、PR 与测试规则。
- `CLAUDE.md`：解除「不写业务代码」原则，代码限于 `fitcore/`、`prompts/`、`app/`、`deploy/` 与构建脚本；Claude 兼任项目经理。
- 新增 GitHub Actions CI（FitMVP unittest、boundary、lint、gold、索引是否最新；DATA pytest，跳过 2 项依赖本地原图的测试）和 PR 模板；`.gitignore` 加 `build/`、`.env`。
- 顺带提交此前未提交的文档清理：去掉 `skills/02` 里的历史版本标注，更新 `CLAUDE.md` 对 `validate_ids.py` 子命令的说明、`skills/01` / `skills/03` 的措辞，`DATA/CLAUDE.md` 指明品牌规律回填所依据的章节。

## 2026-12-12 · DATA 回写 FitMVP 编号（link-fitmvp）

- 跑 `src.wiki.manager link-fitmvp --from-fitmvp-root ..`，从 FitMVP 卡片 frontmatter 读 `源ID` / `sha256`，把 42 条编号写回 DATA `downstream_refs.fitmvp`：29 张 Look（`supplied:2026-12-10` → `061`–`089`）、13 张概念卡（`AES-001`–`013`）。
- 账本里这 42 条的 `curated_at` 随之刷新为本次时间（CLI 行为，质检结论不变）；`wiki/` 各页只改自动同步时间。
- DATA `lint --fitmvp-sources --fitmvp-root` 从 0 error / 42 warning 降到 0 / 0；`boundary`、`gold`、unittest 通过。

## 2026-12-12 · DATA 单品图池全量质检与 Wiki 同步

- 完成 `DATA/` 单品图池（`items`，共 107 条）剩余 101 条待审素材的逐张看图质检，待审队列清零（`featured` 70 / `approved` 13 / `rejected` 24，可用池 `fitmvp_ready_items` 83 条）。
- 同步刷新 `DATA/wiki/`（`index.md`、`items_approved.md`、`domain_unreviewed_queue.md`、`domain_rejected.md`、`log.md`）与 `DATA/CLAUDE.md`（补充 `item_assets`、`items_approved.md` 及 `domain-curate` 路由说明）。
- `src.wiki.manager lint --fitmvp-sources ../looks_db/sources.md --fitmvp-root ..` 0 error / 0 warning；`scripts/validate_ids.py boundary` 通过。

## V5 · 2026-12-12 · P1.5 第一步：库转成新格式

- 29 张 Look 卡、124 个单品从 V3 写法转成 V5 frontmatter 卡（单品一件一个文件 `items_db/ITM-xxx.md`）；新增 `检索描述`、`dims`、`concepts`、`待确认`；三张 `index.md` 改由 `validate_ids.py index --write` 生成，`match` / `check` 用到的列与转换前逐格一致。
- 新建 `concepts_db/`：13 张审美概念卡（AES-001–013），来自 DATA 概念池，带典型维度。
- `check --hydrate`：单品没有自己的购买链接时，回退到出处 Look 的来源页，新增 `link_kind`（`product` / `look_page` / `source_page`）区分「商品页」和「品牌页」；`skills/02` 要求 `look_page` 写成「品牌页（同款待找）」。
- `skills/01` 第 4 节改为写 frontmatter 卡、跑 `lint` 和 `index --write`，不再手工追加索引行。
- 测试 57 → 59 项全部通过；`lint` 166/166；`boundary`、`gold` 通过。

## V5 · 2026-12-12 · 人货匹配优先 + RAG / 知识沉淀双库（P1）

- 设计稿 `docs/design-v5-commerce-rag.md`（两轮拷问对齐）：长期方向仍是多领域审美探索，当前先跑通穿搭人货匹配；RAG 库（`looks_db/`、`items_db/`，物品属性 + 风格 / 场景描述）与知识沉淀库（`concepts_db/` + 预留 `rules_db/`）分开；Dify 向量库放到后期（P2），先写好同步契约，不写代码。
- `schema/cards.md`：Look、单品新增必填 `检索描述`；单品新增选填 `品牌`、`场景`、`价格`、`币种`、`购买链接`；索引新增对应列。库存、尺码暂不设字段。
- `scripts/validate_ids.py`：`constraints.价格上限`（`match` 淘汰超限单品，价格为空 / 币种不同不淘汰但给说明；`check` 拦超限）；`lint` 查检索描述必填与禁用词、价格币种格式、占位链接；`check --hydrate` 价格回退到卡片值，占位链接清空并标 `link_ready: false`。测试 43 → 57 项全部通过。
- `skills/01`、`skills/02`、`skills/03`、`CLAUDE.md`：同步上述字段与规则；推荐卡片加「购买信息」，价格、链接只取回表值，缺了写「价格待补」「链接待补」。

## V4 · 2026-12-09 · DATA 三项修复复核

- DATA 修复了联调提出的三件事，复核结果：①39 张可用穿搭图的 v2 视觉字段全部补齐，DATA `lint` 0 警告（抽查 3 张看图，2 张完全准确，1 张备注的「墨绿」看起来更像炭灰）；②新增 `link-fitmvp` 写回 FitMVP 编号、`lint --fitmvp-root` 只读反向核对，用 44 张演练卡验证可识别 sha256 不符与 ID 漂移；③标签统一为概念 slug 并维护 `tag_aliases`，`domain-export` 输出 `concept_candidates`，13 件家居 / 建筑全部有审美概念候选。DATA 测试 17 项通过。
- `schema/cards.md` 第七节改用 `concept_candidates` 取概念候选，补充 DATA 侧对账命令。演练卡未入库，未向 DATA 写回编号。

## V4 · 2026-12-09 · 与 DATA 多域供数联调

- DATA 新增家居、建筑、概念（审美 / 思想）、人物锚点四个供数池（契约第四节）。联调结果：`export-fitmvp`、`lint`、`domain-export` 均可用；DATA 测试 16 项通过；DATA `lint` 0 错误、39 条警告（可用穿搭图缺 v2 视觉字段，DATA 侧待回填）。
- 用一次性转换把 DATA 当前可用池（12 审美概念、8 思想概念、10 人物、6 家居、7 建筑）转成草稿卡做演练：43 张卡「字段完整」「取值合法」全部通过；未通过的只剩需要人工判断的部分（概念挂接的 via 与依据、近邻关系、2 张 tags 对不上任何概念的卡）。演练卡片未入库。
- `schema/cards.md`：通用字段新增 `源ID`、`sha256`、`原图`、`许可`；新增第七节「从 DATA 入库：字段映射」，写明哪些字段能直接搬、哪些不能（`color_cast` 是照片偏色，不是色温）；示例顺延为第八节。
- `scripts/validate_ids.py lint`：卡片写了 `源ID` 时只读核对 `DATA/data/*_snapshot.json`：ID 存在、sha256 一致、状态为 approved / featured、概念种类一致、同一素材不重复入库；没有 DATA 目录时跳过。其余子命令回归无差异。

## V4 · 2026-12-09 · 审美探索图谱（设计已确认，P1 完成）

- P2：`scripts/validate_ids.py` 新增三个子命令，仍只用标准库（自带 YAML 子集解析器）：
  - `lint`：逐卡体检，输出评测第一层四个脚本项（字段完整、取值合法、关联有据、情绪有托底）。
  - `index`：从卡片 frontmatter 生成各库 `index.md`；没有 V4 卡片的库跳过；现有索引里有行找不到卡片时拒绝写入（`--force` 跳过）。
  - `intent`：意图块对金标准逐字段比对，颜色和维度按词表同义词归一。
  - `check` 新增可选键 `entity_ids` / `origin` / `copy` / `copy_anchors`：不可推荐类型拦截、tier 检查、关联可追溯、文案禁用词、文案锚点在库。不带这些键时行为与 V3 完全一致（6 个历史用例和 `match` / `candidates` 输出逐字节对比无差异）。
  - 全局参数 `--root`，用于在临时目录里测试。
- `schema/dimensions.md` 同义词格子去掉括号注释（脚本按顿号切分）。

- 定位从穿搭导购扩展为审美与生活方式探索工具：实体层（穿搭、家居、建筑，之后音乐、艺术、电影）经审美概念层互联，思想概念只作解释，人物只作意象锚点。设计稿：`docs/design-v4-aesthetic-graph.md`。
- P1 新增：`schema/dimensions.md`（10 个审美维度的受控词表与扩展规则）、`schema/cards.md`（各类卡片 frontmatter 字段定义，单品改为一件一个文件）、`eval/intent-gold.md`（意图识别金标准 30 条，待用户确认）、`eval/eval-log.md` 第六节（四层二元评测模板）。
- 尚未改动：`CLAUDE.md`、`skills/`、`scripts/`、库文件。表达红线的修订（允许库内意象锚点）在 P4 落到 `CLAUDE.md` 和 `skills/03`。

## 2026-12-08 · 并掉 `raw_images/`

- LLM Wiki 的素材层已迁到 `DATA/`（采集、质检、品牌档案、操作日志都在 `DATA/wiki/`），FitMVP 的 `raw_images/` 只剩一张登记表，目录不再需要。
- `raw_images/sources.md` → `looks_db/sources.md`；领图 / 体检规则并入 `skills/01-look-tagger.md` 第 0 节；删除 `raw_images/README.md`、`raw_images/log.md`（领图记录由 DATA 的 `--mark-exported` 与 `DATA/wiki/log.md` 承担，入库记录在 `sources.md` 行内）。
- 同步：`CLAUDE.md` 数据流与路由、`README.md`、`skills/02`；DATA 侧文档、CLI 帮助与测试中的 `--fitmvp-sources` 路径改为 `../looks_db/sources.md`。

## 2026-12-08 · 素材层切换到 DATA 快照

### 为什么改
- 旧素材 `raw_images/assets/` 里有大量本人照片，不适合留在公开仓库。
- 同级 DATA 项目已有 540 张品牌 lookbook 快照（带品牌、季节、来源页溯源，已去重和画质过滤），可以作为素材来源。

### 改了什么
| 范围 | 改动 |
|---|---|
| `raw_images/` | 删除 `assets/`、`_inbox/`；`README.md` 重写：原图引用 `../DATA/data/images/`，不复制进仓库；以 sha256 为凭据，lint 负责修正 DATA 重建后的 ID 漂移；DATA 的风格 / 颜色字段只作参考 |
| `raw_images/sources.md` | 新表头：源 ID（DATA ID）/ sha256 / 原图路径 / 来源 / 来源页 … |
| `looks_db/`、`items_db/` | 清空 001–060 卡片与 ITM-001–203；编号不复用，新库从 061 / ITM-204 起 |
| `skills/01` | 输入改为已登记的 DATA 源 ID；拆图前核对 sha256；非穿搭图标 `discarded` |
| `skills/02` | 原图示例路径、库内缺口提示改为 DATA |
| 其他 | `CLAUDE.md` 数据流与路由、`README.md`；删除含旧卡片副本的 `review_pack.md`；`eval/eval-log.md` 追加库重置说明 |

### 待办
- 从 DATA 选第一批图（建议按品牌均衡 50–80 张）拆图入库，再重跑回归用例。

## V3 · 2026-12-08 · 推断优先导购（进行中）

### 为什么改
- **逐个答题太累**：V2 缺任一决策因子就先发 2–3 组选项，用户要答完题才看到第一套方案（BC-004）。
- **没有图片入口**：用户不能直接发一张单品或穿搭照片求推荐。
- **路径 A / B 二选一**：同一个输入只查一个库，图片整套这类同时涉及 Look 和单品的请求不好处理。

### 改了什么
| 范围 | 改动 |
|---|---|
| `skills/02` | 重写为 V3：用户输入（图片-单品 / 图片-整套 / 文字）即时拆成与两张索引同字段的结构化查询，用 `match` 同时对比 Look 库和单品库；先推断后确认，第一轮就给方案，开头写推断、结尾邀请纠正；最多问一个问题（颜色词不在词表、图里没有服装）；图片-整套默认给近似 Look + 近似单品；不从照片推断身材；不再调用 `skills/01`，用户图片不入库 |
| 硬约束 | 取消 GUI 选项；用户明说的色系 / 品类 / 温区写进结果块 `constraints`，推断条件写进 `inferred`，只排序不淘汰 |
| `scripts/validate_ids.py` | 新增 `match`：品类过滤，色系 2 分 + 层位 1 分 + 保暖等级 1 分，Look 按硬约束温区淘汰、按推断温区标 ✔ / △ / ▽、按单品匹配分排序；`check` 新增 `anchor_item_ids`（只校验存在与归属，不套色系 / 品类约束）；`gui` 改名 `constraints`，旧结果块仍可读 |
| `CLAUDE.md` | 路由：上传图片求推荐走 `skills/02` 且不入库；检索铁律第一步改为双库对比 |
| `eval/eval-log.md` | 「视觉解析准度」「意图与痛点匹配」按 V3 更新（旧标准附注）；追加 BC-004；新增第四节 V3 待测用例 |
| 其他 | `skills/01`、`skills/03`、`schema/colors.md`、`items_db/index.md` 表头说明、`README.md` 同步新术语 |

### 已验证
- `match`：单件黑色外套 → ITM-001、ITM-048 满分，Look 001、013 温区 ✔；整套（黑外套 + 白内搭 + 蓝下装）→ 013 单品匹配分 8 排第一；词表外颜色 / 品类返回退出码 2。
- V2 的 6 个用例用新脚本重跑，结果不变（BC-003_try1 按设计不通过）。

### 待验证
- 端到端用例 V3-1 至 V3-6 和 R1–R3 重跑尚未运行；图片用例需用库外照片。

## 2026-12-08 · skills/03 精简

- `skills/03-copy-polish.md` 只保留「导购文案模式」（输入 → 取数 → 写法 → 自检），frontmatter 改为 `copy-polish`。
- 删除与导购链路无关的「购物分享口播稿优化」流程及其配套文件：`skills/references/`（4 个）、`skills/agents/openai.yaml`。
- `skills/02` 与 `CLAUDE.md` 对「导购文案模式」的引用不变。

## V2 · 2026-12-08

### 为什么改
- **颜色匹配靠模型理解自由文本，不稳定**：V1 的单品 `主色` 有 80 种写法，用户说「驼色」时，卡其、卡其沙、焦糖棕这些同一色系的单品召不回来（V1 数据字面匹配只命中 4 件，同色系实际有 11 件）。
- **推荐编号没有程序兜底**：V1 只靠提示词约束「不得编造编号」。模型给出的 ID 和 GUI 条件对不上时，流程里没有任何一步能拦住。
- **BC-001 修复没落地**：001 的温区仍是拍摄当天的 `0–8℃`，16–25℃ 的请求会被误判冲突。

### 改了什么
| 范围 | 改动 |
|---|---|
| `schema/colors.md`（新） | 受控词表：13 个互斥色系 + `多色/拼色`、`待人工确认` 两个特殊值，附同义词、常见具体颜色和归类规则 |
| `schema/color-migration-v2.md`（新） | 存量迁移记录：每个 V1 主色 → 色系、条数、涉及 Item ID |
| `items_db/index.md` | `主色` 拆成 `主色_色系`（受控）+ `主色_具体`（自由描述，原样保留 V1 文本） |
| `looks_db/001_*.md` + `looks_db/index.md` | 001 温区改为 `单穿 12–20℃ / 叠穿 0–8℃`，拍摄当天温度另记（用户确认，BC-001） |
| Look 层颜色 | 不动：Look 只有「配色占比」审美描述，检索不读它 |
| ID | 不改：Look `001`–`060`、Item `ITM-001`–`ITM-203` 已是稳定 ID，脚本按这两种格式校验 |
| `scripts/validate_ids.py`（新，仅标准库） | `check` 校验结果块：ID 存在于索引、Look 文件存在、色系 / 品类 / 温区硬约束、推荐单品属于推荐 Look。`candidates` 按硬约束列出合法候选。只读三张索引表，不读卡片正文 |
| `skills/01` | 单品层按两级颜色字段写，色系拿不准填 `待人工确认`；温区按单穿 / 叠穿两段写，拍摄当天另记；去重规则改用色系；落盘后跑脚本自检 |
| `skills/02` | 新增 Step 1.4 GUI 参数（色系 / 品类 / 温区），颜色按 `主色_色系` 精确匹配；温区两段 + △ 规则；新增 Step 2.5：输出 JSON 结果块 → 必须调用脚本 → 不通过时重选一次 → 仍不通过就如实说「库里没有符合条件的搭配」 |
| `skills/03` | 新增「导购文案模式」：只对通过校验的 ID 写文案，按 ID 重新读卡片原文和 items 行取数据，不凭上文记忆；`[待人工确认]` 属性不得写成确定结论 |
| `CLAUDE.md` | 写明脚本是唯一代码例外，并加入「推荐必须先过校验」的铁律 |
| `eval/eval-log.md` | 追加第三节「V2 回归评测」；用例 JSON 存于 `eval/cases/` |

### 数字
- 颜色迁移：**203 条**单品全部迁移（80 种 V1 写法 → 13 个色系 + 2 个特殊值），其中 **待人工确认 4 条**：ITM-065、ITM-066（墨黑：黑或深藏青）、ITM-028（深色）、ITM-182（表带颜色）。
- 色系分布：黑 47 / 灰 22 / 蓝 20 / 白 18 / 藏青 17 / 棕 14 / 多色拼色 14 / 米 13 / 驼卡其 11 / 绿 10 / 红 6 / 黄 5 / 金属 2 / 粉紫 0 / 待人工确认 4。
- 测试用例（2026-12-08 实际运行，4 维得分为执行者自评）：

| 用例 | 脚本校验 | 4 维 | 结果 |
|---|---|---|---|
| BC-001 重跑 | 通过 | 4/4 true | ✅ |
| BC-002 同色异名 | 通过；「驼色」命中 11 件（V1 字面匹配 4 件） | 4/4 true | ✅ |
| BC-003 库外请求（粉色皮鞋） | 第 1 次不通过 → 无合法候选 → 如实拒答 | 3/3 true（视觉解析不适用） | ✅ |
| R1 梨形 12℃ 见家长 | 通过 | 4/4 true | ✅ |
| R2 黑皮夹克 15℃ 逛街 | 通过 | 4/4 true | ✅ |
| R3 28℃ 海边 腿短 | 通过 | 4/4 true | ✅ |

### 已知遗留
- 「红色皮鞋」不是库外请求：3 双酒红棕鞋（ITM-127/199/202）属于红色系。2026-12-08 用户决定**保持酒红棕归红色系**，用户说「红色」时会召回这 3 双。
- 温区两段写法目前只用在 001。其他含叠穿的卡片（如 006、010、023、026、030）仍是单段，没有逐张复核。
- 单品层没有 ℃ 温区，只有「层位 · 保暖等级」，所以脚本的温区约束只作用在 Look 上。
- V1 的「最终推荐文案」没有留存，所以 R1–R3 的 V1 对照只能用日志记录或 V1 数据复现粗排。
