# raw_images/ — 原始素材层（Raw Sources）

> 参照 Karpathy「LLM Wiki」三层结构：**原始素材层（本目录） → 知识层（`looks_db/`） → 规则层（`CLAUDE.md` + `skills/`）**。
> 本目录是全库的**事实来源（source of truth）**：`looks_db/` 卡片里的每一个判断，都必须能回溯到这里的某一张图。

## 目录结构

```
raw_images/
├── README.md     # 本文件：本层规则
├── sources.md    # 素材登记表：每张图的源 ID、状态、派生卡片（素材层的 index）
├── log.md        # 只追加的操作日志：add / ingest / lint
├── _inbox/       # 投放区：人随手丢图，文件名不限
└── assets/       # 正式库：已登记的原图，按源 ID 命名，只读
```

## 铁律

1. **只读不改**：`assets/` 内的图片一经登记，不得裁剪、调色、压缩、覆盖、重命名或删除。LLM 只读取，不修改。
2. **稳定命名**：`assets/` 内文件统一为 `img_{三位编号}.{原扩展名}`，如 `img_006.jpg`。编号 = `sources.md` 当前最大编号 + 1，**永不复用**（即使某张图被废弃）。
3. **源 ID ≠ Look ID**：`img_xxx` 是素材编号，`looks_db` 的 `001` 是方案编号。目前一图一卡，但允许一图拆多卡（同图多套穿搭）或一图零卡（废图），对应关系只记在 `sources.md`。
4. **先登记后拆解**：任何图片必须先从 `_inbox/` 进入 `assets/` 并写入 `sources.md`，`skills/01` 才能对它拆图入库。卡片顶部的原图路径只能指向 `assets/`。
5. **废弃不删**：不可用的图（糊图、重复、非穿搭）在 `sources.md` 中把状态标为 `discarded` 并写原因，文件保留。

## 操作流程

### add（登记）— 图片从 `_inbox/` 进入 `assets/`
1. 读 `sources.md` 取最大编号 + 1。
2. 把图片移入 `assets/img_xxx.ext`（这是该文件**唯一一次**移动/改名）。
3. `sources.md` 末尾追加一行，状态 `pending`，记录原文件名与来源。
4. `log.md` 追加 `## [YYYY-MM-DD] add | img_xxx | 原文件名`。

### ingest（拆图入库）— 执行 `skills/01-look-tagger.md`
1. 输入路径必须是 `raw_images/assets/img_xxx.ext`。
2. 卡片落盘、`looks_db/index.md` 追加后，回写 `sources.md` 该行：状态改 `ingested`，填派生卡片编号与入库日期。
3. `log.md` 追加 `## [YYYY-MM-DD] ingest | img_xxx → 006`。

### lint（体检）— 用户说“体检素材库 / lint”时执行
只读 `sources.md`、`looks_db/index.md` 与 `assets/` 文件列表（不打开卡片全文），检查：
- `assets/` 中存在但 `sources.md` 未登记的文件（野图）
- `sources.md` 中登记但文件缺失的条目（断链）
- `ingested` 但 `index.md` 中找不到派生卡片编号的条目
- `pending` 积压：已登记但迟迟未拆图的素材
- `_inbox/` 中滞留未登记的图片

结果写入 `log.md`：`## [YYYY-MM-DD] lint | 发现 N 项`，并逐条列出。

## 状态枚举

| 状态 | 含义 |
|---|---|
| `pending` | 已登记，尚未拆图 |
| `ingested` | 已拆图，派生卡片已入 `looks_db` |
| `discarded` | 废弃（保留文件，注明原因） |
