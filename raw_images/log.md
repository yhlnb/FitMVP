# 素材层操作日志

> 只追加，不改写。每条以 `## [YYYY-MM-DD] 动作 | 对象` 开头，便于 `grep "^## \[" raw_images/log.md | tail -5` 查看最近操作。

## [2026-12-07] ingest | img_001–img_005 → 001–005
首批 5 张原图拆图入库（补记）。

## [2026-12-07] migrate | raw_images 重构为 LLM Wiki 素材层
- 原图 `1.jpg / 2.jpg / 3.jpg / 4.png / 5.png` 移入 `assets/`，重命名为 `img_001`–`img_005`（原文件名记于 `sources.md`）。
- 新增 `README.md`、`sources.md`、`log.md`、`_inbox/`。
- 同步更新 `looks_db/001`–`005` 卡片顶部的原图路径、`skills/01-look-tagger.md`、`skills/02-guide-flow.md`、`CLAUDE.md`。

## [2026-12-07] add | img_006–img_036 | image.png, image (1)–(30).png
31 张新图被直接放进 assets/（未经 _inbox/），按文件名序号补登记并改名；md5 校验无重复。

## [2026-12-07] ingest | img_006–img_036 → 006–036
- 31 张逐张拆图，一图一卡；index.md 追加 31 行。
- img_014 为四宫格开箱图，仅左下全身 look 入库；img_020 为社交平台截图。
- 服装信息有限（近景 / 自拍 / 出框）：img_021、img_028、img_029、img_035，卡片中多处标 [待人工确认]。

## [2026-12-07] add | img_037–img_060 | From instagram/pinterest/vogue/xiaohongshu.com + image.png
24 张新图直接放进 assets/（未经 _inbox/），按来源分组、序号排序补登记改名；来源按原文件名填写；md5 校验无重复。

## [2026-12-07] ingest | img_037–img_060 → 037–060
- 24 张逐张拆图，一图一卡；index.md 追加 24 行。
- 秀场图：img_046、049、050、052；品牌 lookbook：img_051、053、054、055，卡片场景标注「造型参考」，日常可穿性较低。

## [2026-12-08] migrate | 素材层切换到 DATA 快照，移除全部旧素材
- 旧素材 img_001–img_060 含大量本人照片，连同 `assets/`、`_inbox/` 一并删除；派生卡片 looks_db 001–060、单品 ITM-001–ITM-203 一并移除，`review_pack.md`（含卡片副本）删除。
- 原图改为引用同级 DATA 项目 `../DATA/data/images/`，不复制进本仓库；`sources.md` 改为新表头，以 sha256 为凭据应对 DATA 重建后的 ID 漂移。
- 卡片编号从 061、单品从 ITM-204 起编，不复用旧号。

## [2026-12-08] migrate | 取数改为调用 DATA 供数 CLI
- DATA 已上线 LLM Wiki 与质检层，对接契约见 `../DATA/wiki/contracts/fitmvp-interface.md`。
- add 改用 `export-fitmvp`（只领 `approved` / `featured`，自动按 sha256 去重）；lint 改用 DATA 的 `lint --fitmvp-sources` + `resolve`；新增上游废弃（`fitmvp_uses_rejected`）的处理规则。

## [2026-12-08] migrate | DATA 并入本仓库子目录 `DATA/`
- `DATA/` 原为同级独立目录，现移入 FitMVP 一起用 git 管理（含原图与缩略图）；`.venv`、缓存文件由 `.gitignore` 排除。
- 跨项目路径统一改为相对 FitMVP 根目录：原图 `DATA/data/images/...`；DATA 侧 `--fitmvp-sources ../raw_images/sources.md`。
