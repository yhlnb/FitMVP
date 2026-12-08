# FitMVP · AI 穿搭导购验证环境

一个不写业务代码的 AI 穿搭导购 MVP。整个闭环靠本地 Markdown 库、两阶段检索和三个模块化 Skill 跑通：从穿搭图拆解到人货匹配，再到推荐文案。

全局约束（路由、检索铁律、禁用词）见 [CLAUDE.md](CLAUDE.md)，版本改动见 [CHANGELOG.md](CHANGELOG.md)。

## 流程

```
DATA 质检通过池 ──export-fitmvp──▶ raw_images/sources.md 登记 ──01 拆图入库──▶ looks_db/ + items_db/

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
| `raw_images/` | 素材登记层：原图由子目录 `DATA/` 供数（只领质检通过的图），这里只存 `sources.md` 登记表（sha256 为凭据） |
| `looks_db/` | Look 卡片 + `index.md`（粗排索引）；2026-12-08 起清空，从 DATA 重新拆图入库 |
| `items_db/index.md` | 单品汇总表，入库时同步抽取 |
| `schema/colors.md` | 颜色受控词表（13 个色系 + 2 个特殊值） |
| `skills/01-look-tagger.md` | 拆图、打标、入库 |
| `skills/02-guide-flow.md` | 导购（V3）：图片或文字即时拆成结构化查询 → `match` 双库对比 → 精排 ≤3 套 → 校验 |
| `skills/03-copy-polish.md` | 把已校验的结果写成可溯源的推荐文案 |
| `scripts/validate_ids.py` | 唯一的代码：`match` 双库对比用户的结构化查询；`check` 校验推荐 ID 是否存在、是否满足色系 / 品类 / 温区硬约束 |
| `eval/` | Badcase 与回归评测记录（只追加） |

## 用法

在 Claude Code 里直接对话，按 `CLAUDE.md` 的路由触发：

| 你说 | 触发 |
|---|---|
| 「拆图 / 入库」+ 图片 | `skills/01` |
| 「梨形，12℃ 见家长穿什么」「我有件黑皮夹克怎么搭」 | `skills/02` → 校验 → `skills/03` |
| 「登记素材 / lint」 | `raw_images/README.md` |
| 「记 Badcase / 复盘」 | `eval/eval-log.md` |

单独跑校验（仅需 Python 标准库）：

```bash
python3 scripts/validate_ids.py check eval/cases/R1.json
python3 scripts/validate_ids.py candidates -h
```

## Roadmap

**已完成**
- [x] V1：Markdown 库 + 两阶段检索 + 三个 Skill 跑通闭环
- [x] V2：颜色受控词表、`validate_ids.py` 程序兜底、单品层索引、回归评测 6 条全部通过
- [x] 精简 `skills/03`：只保留导购文案模式

**进行中**
- [ ] V3：推断优先导购（图片 / 文字即时结构化 + 双库对比，取消逐个选项问答）；`match` 已实测，端到端用例见 `eval/eval-log.md` 第四节，尚未运行

**下一步**（来自 V2 已知遗留）
- [ ] 温区两段写法（单穿 / 叠穿）推广到 001 以外的叠穿卡片（006、010、023、026、030 等）并逐张复核
- [ ] 处理 4 条颜色 `待人工确认` 单品：ITM-028、065、066、182
- [ ] 单品层补 ℃ 温区，让脚本的温区约束也能作用到单品
- [ ] 留存每次评测的最终推荐文案，便于版本间对比

**之后**
- [ ] 扩充库：补齐缺口色系（粉紫目前 0 件）和更多场景 / 季节
- [ ] 扩大评测集，把 4 维得分从执行者自评改成可复核的标准
