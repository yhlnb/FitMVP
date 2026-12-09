# DATA LLM Wiki — 素材资产总索引

> 上游素材资产层与质检知识库（为下游 `FitMVP` 提供干净、稳定、零 ID 漂移的多域数据支持，兼作个人外置大脑与产品上游池）。
> 最近同步：`2026-12-09T16:28:48Z` · 快照版本：`2026-12-09T16:21:37Z`

## 一、资产池概览（Dashboard）

| 指标 | 数值 | 说明 |
|---|---|---|
| 总素材数（穿搭 Looks） | **656** | 覆盖 **12** 个品牌 |
| FitMVP 穿搭可用池（`approved` + `featured`） | **250** | 精选 `154` + 可用 `96`（对应 SQLite 视图 `fitmvp_ready_looks`） |
| 穿搭待质检（`unreviewed`） | **111** | 质检完成率 `83.1%` |
| 穿搭已软废弃（`rejected`） | **295** | 保留原图与 sha256 防重，隔离于 FitMVP 之外 |
| 历史归档（`archived`） | **0** | 暂不推送给下游 |
| 家居可用池（`home` · 可推荐实体） | **6** / 8 | 精选 `6` · 可用 `0` · 待审 `0`（视图 `fitmvp_ready_home`） |
| 建筑可用池（`arch` · 可推荐实体） | **7** / 9 | 精选 `5` · 可用 `2` · 待审 `0`（视图 `fitmvp_ready_arch`） |
| 概念与哲学可用池（`concepts` · 书目整理） | **21** / 21 | 审美枢纽 `13` + 思想概念 `8`（不作独立推荐） |
| 人物意象锚点池（`persons` · 独立非推荐） | **10** / 10 | 精选 `7` · 可用 `3`（`recommendable=false`，视图 `fitmvp_ready_persons_anchor_only`） |

## 二、核心导航

- **穿搭下游供数总表（FitMVP 入口）**：[catalog/approved.md](catalog/approved.md)
- **家居可用总表（`HOM-` 上游）**：[catalog/home_approved.md](catalog/home_approved.md)
- **建筑可用总表（`ARC-` 上游）**：[catalog/arch_approved.md](catalog/arch_approved.md)
- **概念与哲学书目总表（`AES-` / `IDEA-` 上游）**：[catalog/concepts_approved.md](catalog/concepts_approved.md)
- **人物意象锚点总表（`PER-` 上游 · 不可独立推荐）**：[catalog/persons_anchor_approved.md](catalog/persons_anchor_approved.md)
- **待质检队列**：[catalog/unreviewed_queue.md](catalog/unreviewed_queue.md) · 多域待审：[catalog/domain_unreviewed_queue.md](catalog/domain_unreviewed_queue.md)
- **已废弃账本**：[catalog/rejected.md](catalog/rejected.md) · 多域已弃：[catalog/domain_rejected.md](catalog/domain_rejected.md)
- **质检标准与枚举词表**：穿搭 [schema/curation.md](schema/curation.md) · 多域 [schema/domain-curation.md](schema/domain-curation.md)
- **上游 ↔ FitMVP 对接契约**：[contracts/fitmvp-interface.md](contracts/fitmvp-interface.md)
- **LLM 质检评估标准与 Badcase 台账**：[../eval/eval-log.md](../eval/eval-log.md)
- **未采集 / 受阻品牌探活记录**：[brands/_unreachable.md](brands/_unreachable.md)
- **只追加操作日志**：[log.md](log.md)

## 三、品牌档案与质检进度

| 品牌 | 风格线（参考） | 总数 | 精选 | 可用 | 待审 | 已弃 | 档案页 |
|---|---|---|---|---|---|---|---|
| Auralee | `minimalist, daily_ootd, japanese_clean` | 90 | 42 | 15 | 30 | 3 | [brands/auralee.md](brands/auralee.md) |
| Our Legacy | `minimalist, daily_ootd, scandinavian_minimal` | 90 | 8 | 39 | 24 | 19 | [brands/our_legacy.md](brands/our_legacy.md) |
| ssstein | `minimalist, daily_ootd, japanese_clean` | 75 | 30 | 22 | 11 | 12 | [brands/ssstein.md](brands/ssstein.md) |
| mfpen | `minimalist, daily_ootd, scandinavian_minimal` | 72 | 24 | 3 | 14 | 31 | [brands/mfpen.md](brands/mfpen.md) |
| Aimé Leon Dore | `ivy_prep, classic_heritage, daily_ootd` | 67 | 8 | 3 | 0 | 56 | [brands/aime_leon_dore.md](brands/aime_leon_dore.md) |
| Lemaire | `intellectual_luxury, designer_minimal, minimalist, daily_ootd` | 62 | 21 | 2 | 0 | 39 | [brands/lemaire.md](brands/lemaire.md) |
| Graphpaper | `minimalist, daily_ootd, japanese_clean` | 56 | 19 | 3 | 32 | 2 | [brands/graphpaper.md](brands/graphpaper.md) |
| Drake's | `ivy_prep, classic_heritage, daily_ootd` | 54 | 2 | 6 | 0 | 46 | [brands/drakes.md](brands/drakes.md) |
| J.Press | `ivy_prep, classic_heritage, daily_ootd` | 53 | 0 | 3 | 0 | 50 | [brands/j_press.md](brands/j_press.md) |
| Noah | `ivy_prep, classic_heritage, daily_ootd` | 16 | 0 | 0 | 0 | 16 | [brands/noah.md](brands/noah.md) |
| J.Press Originals | `ivy_prep, classic_heritage, daily_ootd` | 15 | 0 | 0 | 0 | 15 | [brands/j_press_jp.md](brands/j_press_jp.md) |
| Studio Nicholson | `minimalist, daily_ootd, scandinavian_minimal` | 6 | 0 | 0 | 0 | 6 | [brands/studio_nicholson.md](brands/studio_nicholson.md) |

## 四、构图类型分布（`shot_type`）

| 构图类型 | 数量 |
|---|---|
| `full_body` | 243 |
| `unknown` | 111 |
| `flatlay_product` | 81 |
| `half_body` | 74 |
| `closeup_detail` | 66 |
| `multi_person` | 30 |
| `editorial_mood` | 26 |
| `three_quarter` | 21 |
| `collage` | 4 |
