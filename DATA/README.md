# Minimalist OOTD Lookbook Snapshot, LLM Wiki & Upstream Data Layer

个人穿搭灵感库数据快照、**LLM Wiki 素材资产管理系统**与本地 HTTP API 服务（基于 FastAPI + SQLite + 本地原图/缩略图），同时作为下游 `FitMVP` 项目的上游数据层。

聚焦 **日系/北欧极简（Auralee、Our Legacy、ssstein、Graphpaper、mfpen、Studio Nicholson）**、**美式学院/Ivy（Aimé Leon Dore、Drake's、J.Press、Noah）** 与 **智性极简（Lemaire）** 三大风格线。

## 三层 LLM Wiki 架构

```text
FitMVP/DATA/
├── CLAUDE.md                       # 规则层：Agent 路由规则、质检铁律与上下游边界
├── wiki/                           # 知识层：LLM Wiki（素材管理与 FitMVP 供数视图）
│   ├── README.md                   # Wiki 使用指南
│   ├── index.md                    # 自动同步：资产总仪表盘、质检进度与品牌导航
│   ├── log.md                      # 只追加：curate / sync / lint / export 操作日志
│   ├── schema/curation.md          # 质检状态、构图类型、废弃原因受控词表
│   ├── contracts/fitmvp-interface.md # 上游 DATA ↔ 下游 FitMVP 正式对接契约
│   ├── catalog/
│   │   ├── approved.md             # FitMVP 可用素材总表（approved + featured）
│   │   ├── unreviewed_queue.md     # 待质检队列
│   │   └── rejected.md             # 软废弃账本
│   └── brands/{brand_slug}.md      # 逐品牌档案（自动统计 + 保留人工观察备注）
├── eval/                           # 评测与 Badcase 层（与 FitMVP eval/ 同构）
│   ├── eval-log.md                 # 4 维度 true/false 标准 + 只追加 BC-DATA-NNN 台账
│   └── cases/                      # 可复跑的 JSON 门禁与视觉真值回归用例
├── src/
│   ├── config.py                   # 品牌配置、受控质检词表、禁用词与画质阈值
│   ├── models.py                   # Pydantic 数据模型（含 curation 质检字段）
│   ├── db.py                       # SQLite 自动迁移、fitmvp_ready_looks 视图、sha256 账本
│   ├── wiki/
│   │   ├── manager.py              # LLM Wiki CLI：sync / curate / lint / export-fitmvp / resolve / eval / badcase
│   │   └── eval_runner.py          # 4 维度门禁校验器、回归套件与 Badcase 追加器
│   ├── collectors/                 # 礼貌限速官网采集器 + 本地目录扫描器
│   ├── pipeline/
│   │   ├── probe.py                # 品牌官网可达性与 robots.txt 探活
│   │   ├── color_tagger.py         # 主色调提取与色系粗标
│   │   ├── build_snapshot.py       # 增量采集（默认 --mode incremental，零 ID 漂移）
│   │   └── import_local.py         # 本地图片目录增量导入 CLI
│   └── api/
│       ├── main.py                 # FastAPI 查询/质检/Wiki 同步接口
│       └── static/index.html       # 瀑布流画廊 + 快捷键灯箱质检台（A/F/R）
├── tests/                          # 数据完整性、API、质检账本与 Wiki 自动化测试
└── data/                           # 原始数据层（Raw Data）
    ├── images/{brand}/{season}/    # 本地标准 JPEG 高清原图
    ├── thumbs/{brand}/{season}/    # 480px WebP 缩略图
    ├── snapshot.db                 # SQLite 元数据库（含 fitmvp_ready_looks 视图）
    ├── curation_ledger.json        # 按 sha256 持久化的质检账本（防重建丢失）
    ├── snapshot.json               # 全量 JSON 导出
    ├── manifest.json               # 快照构建统计
    └── probe_report.json           # 官网探活报告
```

## 快速启动画廊与 API 服务

```bash
cd DATA
.venv/bin/uvicorn src.api.main:app --host 127.0.0.1 --port 8000 --reload
```

启动后访问：
- **本地画廊 & 快捷键质检台**：`http://127.0.0.1:8000/`（支持按质检状态/风格/品牌/色系/季节/性别筛选，灯箱内按 `A` 通过 / `F` 精选 / `R` 废弃并自动切下一张，右上角可一键同步 Wiki）
- **交互式 API 文档（Swagger UI）**：`http://127.0.0.1:8000/docs`
- **API 索引**：`http://127.0.0.1:8000/api/v1`

## LLM Wiki 与 FitMVP 对接常用命令

```bash
# 1. 同步刷新 wiki/ 全量索引与品牌档案
.venv/bin/python -m src.wiki.manager sync --log

# 2. CLI 单张或批量标注质检状态（自动落库 + 写 sha256 账本 + 同步 Wiki）
.venv/bin/python -m src.wiki.manager curate \
  --ids auralee-2025-001 \
  --status featured --shot-type full_body --score 5 \
  --notes "正面全身、自然光清晰、鞋包完整" --by llm_triage

# 3. 为 FitMVP 导出干净的可用素材（仅 approved/featured，自动按 FitMVP sources.md 去重）
.venv/bin/python -m src.wiki.manager export-fitmvp \
  --limit 15 \
  --fitmvp-sources ../raw_images/sources.md \
  --format sources-md \
  --mark-exported

# 4. 跨仓库一致性体检（检查文件、sha256、孤儿图、质检规范及 FitMVP sources.md）
.venv/bin/python -m src.wiki.manager lint --verify-sha256 --fitmvp-sources ../raw_images/sources.md

# 5. 按 sha256 前缀反查当前 ID 与路径
.venv/bin/python -m src.wiki.manager resolve <sha256前12位>

# 6. 运行 LLM 质检门禁 & 回归评测套件 / 追加记录 Badcase
.venv/bin/python -m src.wiki.manager eval-suite
.venv/bin/python -m src.wiki.manager badcase --stage "质检" --sample "<id>" --raw-output "..." --failed-reason "..." --fix-action "..."
```

## 增量扩充素材（零 ID 漂移）

```bash
# 1. 增量采集官网新图（默认 --mode incremental，不删除既有图片与 ID）
.venv/bin/python -m src.pipeline.build_snapshot --mode incremental --target 600 --per-brand-cap 95

# 2. 增量导入本地图片目录
.venv/bin/python -m src.pipeline.import_local /path/to/folder \
  --brand "Personal Archive" --season AW25 --gender menswear --status approved --shot-type full_body

# 3. 运行自动化测试
.venv/bin/pytest -v
```

## 合规说明

- 所有采集脚本均遵守 `robots.txt` 与礼貌限速策略，仅抓取公开可访问的品牌官网页面，不包含任何绕过登录、破解 WAF/验证码或逆向私有接口的逻辑。
- 每条数据均完整保留 `brand`、`season`、`original_image_url` 与 `source_page_url` 溯源字段，仅限个人灵感库学习使用，请勿用于商业用途或二次公开分发。
