# DATA LLM Wiki — 素材资产总索引

> 上游素材资产层与质检知识库（为下游 `FitMVP` 提供干净、稳定、零 ID 漂移的数据支持）。
> 最近同步：`2026-12-08T14:38:04Z` · 快照版本：`2026-12-08T13:24:26Z`

## 一、资产池概览（Dashboard）

| 指标 | 数值 | 说明 |
|---|---|---|
| 总素材数 | **540** | 覆盖 **12** 个品牌 |
| FitMVP 可用池（`approved` + `featured`） | **39** | 精选 `33` + 可用 `6`（对应 SQLite 视图 `fitmvp_ready_looks`） |
| 待质检（`unreviewed`） | **440** | 质检完成率 `18.5%` |
| 已软废弃（`rejected`） | **61** | 保留原图与 sha256 防重，隔离于 FitMVP 之外 |
| 历史归档（`archived`） | **0** | 暂不推送给下游 |

## 二、核心导航

- **下游供数总表（FitMVP 入口）**：[catalog/approved.md](catalog/approved.md)
- **待质检队列**：[catalog/unreviewed_queue.md](catalog/unreviewed_queue.md)
- **已废弃账本**：[catalog/rejected.md](catalog/rejected.md)
- **质检标准与枚举词表**：[schema/curation.md](schema/curation.md)
- **上游 ↔ FitMVP 对接契约**：[contracts/fitmvp-interface.md](contracts/fitmvp-interface.md)
- **LLM 质检评估标准与 Badcase 台账**：[../eval/eval-log.md](../eval/eval-log.md)
- **未采集 / 受阻品牌探活记录**：[brands/_unreachable.md](brands/_unreachable.md)
- **只追加操作日志**：[log.md](log.md)

## 三、品牌档案与质检进度

| 品牌 | 风格线（参考） | 总数 | 精选 | 可用 | 待审 | 已弃 | 档案页 |
|---|---|---|---|---|---|---|---|
| Aimé Leon Dore | `ivy_prep, classic_heritage, daily_ootd` | 67 | 0 | 0 | 59 | 8 | [brands/aime_leon_dore.md](brands/aime_leon_dore.md) |
| Our Legacy | `minimalist, daily_ootd, scandinavian_minimal` | 66 | 1 | 3 | 58 | 4 | [brands/our_legacy.md](brands/our_legacy.md) |
| ssstein | `minimalist, daily_ootd, japanese_clean` | 64 | 7 | 1 | 55 | 1 | [brands/ssstein.md](brands/ssstein.md) |
| Auralee | `minimalist, daily_ootd, japanese_clean` | 60 | 9 | 0 | 51 | 0 | [brands/auralee.md](brands/auralee.md) |
| mfpen | `minimalist, daily_ootd, scandinavian_minimal` | 58 | 5 | 0 | 50 | 3 | [brands/mfpen.md](brands/mfpen.md) |
| Lemaire | `intellectual_luxury, designer_minimal, minimalist, daily_ootd` | 57 | 3 | 0 | 48 | 6 | [brands/lemaire.md](brands/lemaire.md) |
| Drake's | `ivy_prep, classic_heritage, daily_ootd` | 54 | 1 | 1 | 45 | 7 | [brands/drakes.md](brands/drakes.md) |
| J.Press | `ivy_prep, classic_heritage, daily_ootd` | 53 | 0 | 1 | 44 | 8 | [brands/j_press.md](brands/j_press.md) |
| Graphpaper | `minimalist, daily_ootd, japanese_clean` | 24 | 7 | 0 | 16 | 1 | [brands/graphpaper.md](brands/graphpaper.md) |
| Noah | `ivy_prep, classic_heritage, daily_ootd` | 16 | 0 | 0 | 7 | 9 | [brands/noah.md](brands/noah.md) |
| J.Press Originals | `ivy_prep, classic_heritage, daily_ootd` | 15 | 0 | 0 | 7 | 8 | [brands/j_press_jp.md](brands/j_press_jp.md) |
| Studio Nicholson | `minimalist, daily_ootd, scandinavian_minimal` | 6 | 0 | 0 | 0 | 6 | [brands/studio_nicholson.md](brands/studio_nicholson.md) |

## 四、构图类型分布（`shot_type`）

| 构图类型 | 数量 |
|---|---|
| `unknown` | 440 |
| `full_body` | 40 |
| `flatlay_product` | 21 |
| `half_body` | 14 |
| `closeup_detail` | 11 |
| `editorial_mood` | 5 |
| `multi_person` | 5 |
| `three_quarter` | 2 |
| `collage` | 2 |
