# raw_images/ — 原始素材层（Raw Sources）

> 参照 Karpathy「LLM Wiki」三层结构：**原始素材层（本目录） → 知识层（`looks_db/` + `items_db/`） → 规则层（`CLAUDE.md` + `skills/`）**。
> `looks_db/` 卡片里的每一个判断，都必须能回溯到这里登记的某一张图。

## 素材来源：DATA 快照

原图不再放进本仓库，统一来自同级目录的 **DATA 项目**（品牌官网 lookbook 快照，自带溯源字段）：

| 名称 | 位置（相对 FitMVP 根目录） |
|---|---|
| DATA 根 | `../DATA/data/` |
| 原图 | `../DATA/data/images/{brand_slug}/{season}/{id}.jpg` |
| 元数据库 | `../DATA/data/snapshot.db`（SQLite，表 `looks`） |
| 快照说明 | `../DATA/data/manifest.json` |

本目录只保留三个文件：

```
raw_images/
├── README.md     # 本文件：本层规则
├── sources.md    # 素材登记表：从 DATA 选进来的图、状态、派生卡片
└── log.md        # 只追加的操作日志：add / ingest / lint
```

## 铁律

1. **不复制原图**：DATA 的图片仅限个人学习使用，不得复制、提交进本仓库，也不得修改 DATA 里的文件。卡片和导购输出只引用 `../DATA/data/images/...` 路径。
2. **以 sha256 为准，不以 ID 为准**：DATA 每次重建快照会清空图片目录、按顺序重新编号，`auralee-2025-001` 这类 ID 和路径可能变成另一张图。登记时必须同时记下 `sha256`；引用前用 sha256 核对，对不上就按 sha256 找回新 ID 并回写（见 lint）。
3. **DATA 的标签只作参考**：DATA 的 `styles` / `tags` 是按品牌整体配置的，不是逐图判断；`color_families` 由像素统计得出，会把背景墙算进去，词表也与 `schema/colors.md` 不同。拆图时一律以肉眼看图为准，不得把 DATA 的风格、颜色字段直接抄进卡片或 `items_db`。
4. **先登记后拆解**：图片必须先写进 `sources.md`，`skills/01` 才能对它拆图入库。
5. **废弃不删**：非穿搭图（博客封面、单品平铺、局部特写）、重复、看不清的图，在 `sources.md` 里把状态标为 `discarded` 并写原因，行保留。

## 操作流程

### add（登记）— 从 DATA 选图

1. 选图：用户可直接给 DATA ID，也可以给筛选条件（品牌 / 季节 / 性别 / 张数）。按条件选图时用 SQLite 查元数据，不要整份读入 `snapshot.json`：
   ```bash
   sqlite3 -separator ' | ' ../DATA/data/snapshot.db \
     "SELECT id, brand, season, gender, image_path, sha256 FROM looks
      WHERE brand_slug IN ('auralee','our_legacy') ORDER BY random() LIMIT 10;"
   ```
   一次选多个品牌时，各品牌数量尽量均衡。
2. 跳过 `sources.md` 里已有同一 `sha256` 的图。
3. `sources.md` 末尾逐行追加，状态 `pending`。`源 ID` 填 DATA ID，`sha256` 填前 12 位，`来源` 填 `品牌 · 季节`，`来源页` 填 `source_page_url`。
4. `log.md` 追加 `## [YYYY-MM-DD] add | {DATA ID 列表或范围} | 筛选条件`。

### ingest（拆图入库）— 执行 `skills/01-look-tagger.md`

1. 输入为 `sources.md` 中已登记的源 ID；拆图前用 sha256 核对图片仍是登记的那张。
2. 看图发现不是可拆的穿搭图 → 不建卡，状态改 `discarded` 并写原因。
3. 卡片落盘、`looks_db/index.md` 与 `items_db/index.md` 追加后，回写 `sources.md` 该行：状态改 `ingested`，填派生卡片编号与入库日期。
4. `log.md` 追加 `## [YYYY-MM-DD] ingest | {源 ID} → {卡片编号}`。

### lint（体检）— 用户说「体检素材库 / lint」时执行

只读 `sources.md`、`looks_db/index.md` 和 DATA 元数据库（不打开卡片全文），检查：

- **ID 漂移**：逐行按 `源 ID` 查 DATA，`sha256` 前 12 位对不上，或 ID 已不存在：
  ```bash
  sqlite3 ../DATA/data/snapshot.db "SELECT id, image_path FROM looks WHERE sha256 LIKE '{前12位}%';"
  ```
  查到 → 回写 `sources.md` 的源 ID 和原图路径，并同步改派生卡片头部的 `原图：` 行；查不到 → 状态改 `missing`。
- **断链**：原图路径在 `../DATA/data/` 下不存在。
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
