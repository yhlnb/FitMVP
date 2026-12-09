# FitMVP · AI 穿搭导购验证环境

一个不写业务代码的 AI 穿搭导购 MVP。仓库分两层：

- **上游 `DATA/`**：素材资产层。负责采集品牌官网 lookbook、去重、逐图质检，维护 LLM Wiki，并通过 CLI 稳定供数。这一层有自己的 Python 代码和 [DATA/CLAUDE.md](DATA/CLAUDE.md)。
- **下游 FitMVP（根目录）**：导购应用层。靠本地 Markdown 库、两阶段检索和三个模块化 Skill 跑通闭环，覆盖从穿搭图拆解、人货匹配到推荐文案的全过程。

全局约束（路由、检索铁律、禁用词）见 [CLAUDE.md](CLAUDE.md)，版本改动见 [CHANGELOG.md](CHANGELOG.md)，两层的对接契约见 [DATA/wiki/contracts/fitmvp-interface.md](DATA/wiki/contracts/fitmvp-interface.md)。

## 流程

```
DATA/  采集 ──▶ 去重落盘 ──▶ 逐图质检（approved / featured / rejected）──▶ wiki/catalog/approved.md
                                                                              │ export-fitmvp
                                                                              ▼
FitMVP looks_db/sources.md 登记 ──01 拆图入库──▶ looks_db/ + items_db/

用户图片 / 文字 ──02 即时结构化──▶ validate_ids.py match（双库对比）──▶ 精排 ──▶ 结构化结果块
                                                                                       │
                                                           validate_ids.py check ◀─────┘
                                                │ 通过
                                                ▼
                                   03 文案润色 ──▶ 推荐方案 + 文案 ──▶ eval/ 复盘
```

## 目录

| 路径 | 作用 |
|---|---|
| `DATA/` | 上游素材资产层：`data/`（原图、缩略图、`snapshot.db`、质检账本）、`wiki/`（素材总索引、可用池、品牌档案、质检标准、对接契约）、`src/`（采集、质检、供数 CLI 与本地 API）、`eval/`（质检评测） |
| `looks_db/` | Look 卡片 + `index.md`（粗排索引）+ `sources.md`（从 DATA 领来的图的登记表，以 sha256 为凭据，不存原图）；2026-12-08 起清空，新卡片从 061 起编，从 DATA 重新拆图入库 |
| `items_db/index.md` | 单品汇总表，入库时同步抽取；新单品从 ITM-204 起编 |
| `schema/colors.md` | 颜色受控词表（13 个色系 + 2 个特殊值） |
| `skills/01-look-tagger.md` | 拆图、打标、入库 |
| `skills/02-guide-flow.md` | 导购（V3）：图片或文字即时拆成结构化查询 → `match` 双库对比 → 精排 ≤3 套 → 校验 |
| `skills/03-copy-polish.md` | 把已校验的结果写成可溯源的推荐文案 |
| `scripts/validate_ids.py` | FitMVP 侧唯一的代码：`match` 双库对比用户的结构化查询；`check` 校验推荐 ID 是否存在、是否满足色系 / 品类 / 温区硬约束 |
| `eval/` | 导购的 Badcase 与回归评测记录（只追加） |

## 准备环境

DATA 的原图和缩略图（约 205MB，品牌官网 lookbook，仅限个人学习）**不进 git**，由 `DATA/.gitignore` 排除。新 clone 下来的仓库没有 `DATA/data/images/`，卡片里的原图打不开，也没法拆图。需要在本地按 [DATA/README.md](DATA/README.md) 重新采集，或者从原机器拷过来。

DATA 的虚拟环境同样不进 git，第一次使用时新建：

```bash
cd DATA && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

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
# 预览 DATA 可用池里可领的图（按品牌轮流、自动跳过已登记）
cd DATA && .venv/bin/python -m src.wiki.manager export-fitmvp --limit 10 --format table --fitmvp-sources ../looks_db/sources.md

# 跨项目体检：FitMVP 登记的图在 DATA 里是否漂移、缺失或被废弃
cd DATA && .venv/bin/python -m src.wiki.manager lint --fitmvp-sources ../looks_db/sources.md

# DATA 本地画廊与 API（http://127.0.0.1:8000/）
cd DATA && .venv/bin/python -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000

# 导购结果校验（仅需 Python 标准库）
python3 scripts/validate_ids.py check eval/cases/R1.json

# V4：卡片体检、从 frontmatter 重建索引、意图识别评测
python3 scripts/validate_ids.py lint
python3 scripts/validate_ids.py index --write
python3 scripts/validate_ids.py intent eval/cases/intent/<轮次>/ --all
```

## Roadmap

**已完成**
- [x] V1：Markdown 库 + 两阶段检索 + 三个 Skill 跑通闭环
- [x] V2：颜色受控词表、`validate_ids.py` 程序兜底、单品层索引、回归评测 6 条全部通过
- [x] 精简 `skills/03`：只保留导购文案模式
- [x] 素材层切换到 DATA：移除含本人照片的旧素材与派生卡片（git 历史已清理），DATA 并入子目录，取数改为调用 DATA 的供数 CLI；FitMVP 的 `raw_images/` 并入 `looks_db/sources.md` 与 `skills/01`

**进行中**
- [ ] V3：推断优先导购（图片 / 文字即时结构化 + 双库对比，取消逐个选项问答）；`match` 已实测，端到端用例见 `eval/eval-log.md` 第四节，尚未运行
- [ ] DATA 逐图质检：540 张里已有 39 张通过（`approved` / `featured`）

**下一步**
- [ ] 从 DATA 可用池按品牌均衡领第一批图，拆图入库（新库从 Look 061 / ITM-204 起）
- [ ] 新库入库后重跑回归用例（R1–R3）和 V3 待测用例；旧库编号已失效
- [ ] 单品层补 ℃ 温区，让脚本的温区约束也能作用到单品
- [ ] 留存每次评测的最终推荐文案，便于版本间对比

**之后**
- [ ] 扩充品牌与场景：DATA 目前以男装和中性款为主，女装很少；补齐缺口色系（粉紫）
- [ ] 扩大评测集，把 4 维得分从执行者自评改成可复核的标准
