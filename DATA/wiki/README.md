# DATA LLM Wiki 使用指南

> 本目录是 DATA 项目的 **知识与资产管理层（Wiki Layer）**，构建在 `../data/snapshot.db` 与 `../data/images/` 之上，由 `src/wiki/manager.py` 维护并与 SQLite 保持单向一致。

## 目录结构

```text
wiki/
├── README.md                    # 本文件
├── index.md                     # 自动生成：资产总仪表盘、质检进度、品牌导航
├── log.md                       # 只追加：所有 curate / sync / lint / export 操作日志
├── schema/
│   └── curation.md              # 质检状态、构图类型、废弃原因的受控词表与判定规则
├── contracts/
│   └── fitmvp-interface.md      # 上游 DATA ↔ 下游 FitMVP 的正式对接契约
├── catalog/
│   ├── approved.md              # 自动生成：FitMVP 可直接消费的可用素材总表（approved + featured）
│   ├── unreviewed_queue.md      # 自动生成：待质检队列（按品牌分组）
│   └── rejected.md              # 自动生成：软废弃账本（隔离于 FitMVP 之外）
└── brands/
    ├── {brand_slug}.md          # 自动生成 + 保留手写备注区：逐品牌档案与素材清单
    └── _unreachable.md          # 自动生成：探活受阻/未采集品牌记录
```

## 常用工作流

### 1. 可视化快速质检（推荐人工审图）
启动本地服务后访问 `http://127.0.0.1:8000/`：
- 点击筛选条中的 **`待审 unreviewed`**，点开任意卡片进入灯箱；
- 使用快捷键极速过图：
  - `A`：标记 `approved`（通过）并自动切下一张
  - `F`：标记 `featured`（精选标杆）并自动切下一张
  - `R`：标记 `rejected`（废弃）并自动切下一张
  - `←` / `→`：切换上一张 / 下一张
- 审完一批后，点击右上角 **「同步 Wiki」** 按钮（或运行 `sync`），所有变更自动写入 `snapshot.db`、`data/curation_ledger.json` 与 `wiki/`。

### 2. LLM / CLI 批量质检
```bash
# 单张或少量标注
.venv/bin/python -m src.wiki.manager curate \
  --ids auralee-2025-001 auralee-2025-002 \
  --status approved --shot-type full_body --score 4 \
  --notes "正面全身、自然光清晰、上下装与鞋履完整" --by llm_triage

# 批量 JSON 落盘（适合 Agent 批量看图后一次性提交）
.venv/bin/python -m src.wiki.manager curate --batch-json /tmp/triage_batch.json --by llm_triage
```

### 3. 给 FitMVP 供数
```bash
# 生成可直接追加到 FitMVP/raw_images/sources.md 的表格行（自动跳过 FitMVP 已登记的 sha256）
.venv/bin/python -m src.wiki.manager export-fitmvp \
  --limit 15 \
  --fitmvp-sources ../raw_images/sources.md \
  --format sources-md \
  --mark-exported
```

### 4. 一致性体检（lint）与 LLM 质检评测 / Badcase 闭环
```bash
# 跨仓库一致性体检
.venv/bin/python -m src.wiki.manager lint --verify-sha256 --fitmvp-sources ../raw_images/sources.md

# 跑全量 eval/cases/ 门禁与视觉真值回归套件
.venv/bin/python -m src.wiki.manager eval-suite

# 追加记录一条 LLM 质检 Badcase（自动编 BC-DATA-NNN，不改写历史）
.venv/bin/python -m src.wiki.manager badcase \
  --stage "质检/构图" \
  --sample "auralee-2025-001 (sha256前12位)" \
  --raw-output "status=featured, shot_type=full_body, notes=鞋子出框" \
  --failed-reason "构图与标签一致度=false：鞋出框应为 three_quarter" \
  --fix-action "补充鞋出框判别规则并固化回归用例"
```
