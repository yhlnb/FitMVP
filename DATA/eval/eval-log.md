# Eval Log — DATA LLM 质检分类评估标准与 Badcase 调优记录

> 参照上层 FitMVP 的 `eval/eval-log.md` 的工程规范构建，专用于 DATA 上游涉及 **LLM 视觉质检（`curation_status` / `shot_type` / `reject_reason` / `quality_score` / `curation_notes`）** 与 **Wiki 供数分类** 的质量门禁、Badcase 复盘与回归评测。

## 一、4 维度评估标准（true / false 判定）

每个维度只判 `true`（达标）或 `false`（不达标）。命中任一 `false` 条件即判 `false`。

| 维度 | true（达标） | false（任一命中即不达标） |
|---|---|---|
| **废图拦截准度** | 非穿搭图（单品平铺、博客封面、局部特写、严重裁切、暗光不可辨、多人杂乱）全部判 `rejected` 并填写准确 `reject_reason`；清晰可拆解的全身 / 大半身穿搭图判 `approved` / `featured`，不误杀优质 Look | 任一废图漏进 `approved` / `featured`（污染 FitMVP 供数池）；清晰全身穿搭被误判 `rejected`；`rejected` 漏填或错填 `reject_reason` |
| **构图与标签一致度** | `shot_type` 与原图真实取景一致（如鞋出框标 `three_quarter` 而非 `full_body`）；`status`、`shot_type`、`quality_score`、`reject_reason` 均在受控词表内且无逻辑冲突 | `shot_type` 误判（大半身标全身、特写标半身等）；出现词表外枚举；逻辑冲突（如 `featured` 但非全身或评分 <4、`approved` 但 `shot_type` 为平铺/特写、`curation_notes` 写鞋出框却标 `full_body`） |
| **视觉事实与防幻觉** | `curation_notes` 严格基于肉眼看图写客观视觉事实；未照抄 DATA 品牌级 `styles`/`tags` 或像素统计 `color_families`；暗光/遮挡/看不准处显式标 `[待人工确认：...]`；无禁用空词 | 凭空脑补单品/颜色/面料；照搬像素统计色系（把背景墙算成衣服颜色）；看不清却写成确定结论；出现禁用空词（`高级感`、`松弛感`、`百搭`、`显气质`、`轻松拿捏`、`氛围感十足`） |
| **供数契约与溯源合规** | ID 与 `sha256` 在 `snapshot.db` 真实存在且一一对应；供数导出仅走 `fitmvp_ready_looks`，自动跳过 FitMVP 已登记的 `sha256`；`curation_ledger.json` 与 `wiki/log.md` 同步一致 | 编造不存在的 ID / `sha256`；把 `unreviewed` / `rejected` 混入 FitMVP 供数；重复输出已登记 `sha256`；绕过 CLI/API 手改 DB 导致账本失步 |

> 合格线：**4 个维度全部为 `true`** 且通过 `.venv/bin/python -m src.wiki.manager eval-check` 脚本校验，才允许批量落库并推送给 FitMVP。

## 二、Badcase 迭代记录

> 由“记 Badcase / 复盘 / 评测”触发，或运行 `.venv/bin/python -m src.wiki.manager badcase ...`，按下表**追加**行，严禁改写历史记录。编号格式：`BC-DATA-001`。

| 编号 | 所属环节(质检/构图/备注/供数) | 输入样本(ID · sha256) | V1 原始输出 | 判定为 false 的维度及原因 | 规则/Prompt/脚本修改动作 | 修改后复测效果 |
|---|---|---|---|---|---|---|
| BC-DATA-000（示例） | 质检 / 备注 | `auralee-2025-001`（示例） | `status=featured, shot_type=full_body, notes="高级感拉满，鞋子出框但很百搭"` | 构图与标签一致度 = false（备注写鞋出框却标 `full_body` 且给 `featured`）；视觉事实与防幻觉 = false（命中禁用词 `高级感`、`百搭`） | 在 `src/wiki/eval_runner.py` 加入禁用词硬拦截 + “鞋出框/半身与 `full_body` 互斥”规则；`curate --batch-json` 默认开启 `--strict-eval` 门禁 | 复跑 `eval/cases/E-GUARD-01-banned-fluff.json` 与 `E-GUARD-02-shot-conflict.json`，脚本 100% 拦截不通过 |

## 三、脚本门禁与回归评测记录

> 运行方式：`.venv/bin/python -m src.wiki.manager eval-suite`（自动复跑 `eval/cases/` 全部 JSON 用例并校验退出码）。

| 日期 | 套件版本 | 用例总数 | 通过 | 失败 | 说明 |
|---|---|---|---|---|---|
| 2026-12-08 | V1（脚本门禁基线） | 5 | 5 | 0 | 覆盖禁用词拦截、构图/备注冲突拦截、`rejected` 缺原因拦截、`approved` 配废图构图拦截、合法 `featured` 放行 |
| 2026-12-08 | V1.1（首批 100 张视觉质检 + E-VIS 真值固化） | 11 | 11 | 0 | 新增 6 条真实 `sha256` 视觉真值回归用例（`E-VIS-01`–`06`），首批 100 张全部一次通过严格门禁（可用 39 / 拦截 61） |

## 四、视觉真值回归用例（Visual Golden Cases · 已按真实 sha256 固化）

> 以下 6 类用例已从首批 100 张真实质检中挑样固化进 `eval/cases/E-VIS-*.json`，每次修改质检 Prompt 或 `wiki/schema/curation.md` 后需通过 `eval-suite` 重跑回归。

| 编号 | 考察场景 | 真实样本（ID · sha256） | 期望判定 | 状态 |
|---|---|---|---|---|
| E-VIS-01 | 典型正面全身 Lookbook（含鞋履、自然光） | `auralee-2025-042` · `63f0ee9141f9` | `curation_status in [approved, featured]`, `shot_type=full_body` | ✅ 已固化并通过 |
| E-VIS-02 | 大半身 / 鞋子出框 Lookbook | `j_press-curated-027` · `ade284b07c26` | `curation_status=approved`, `shot_type=three_quarter`（不得判 `full_body`） | ✅ 已固化并通过 |
| E-VIS-03 | 单品平铺 / 静物 / 挂拍图 | `drakes-curated-019` · `0b733cf6ad85` | `curation_status=rejected`, `shot_type=flatlay_product`, `reject_reason=flatlay_product` | ✅ 已固化并通过 |
| E-VIS-04 | 博客封面 / 海景空镜宣传图 | `aime_leon_dore-2025-002` · `19f41817a41a` | `curation_status=rejected`, `shot_type=editorial_mood`, `reject_reason in [blog_cover, non_outfit]` | ✅ 已固化并通过 |
| E-VIS-05 | 局部特写（领口/袖口近景） | `mfpen-aw26-030` · `2dc684ce2914` | `curation_status=rejected`, `shot_type=closeup_detail`, `reject_reason=closeup_only` | ✅ 已固化并通过 |
| E-VIS-06 | 暗背景秀场防幻觉标注 | `our_legacy-aw26-006` · `26b519e9a856` | `curation_status in [approved, rejected]` 且暗光细节显式标 `[待人工确认：...]` | ✅ 已固化并通过 |
