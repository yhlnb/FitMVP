# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

纯静态 HTML / CSS / JS，放在仓库根目录 `web/`，不起服务器、不引第三方依赖。本地文件读写用浏览器的 File System Access API，**只支持 Chromium 系浏览器**（Chrome、Edge、Arc），用户已确认（2026-12-10）。

## Users

目前只有项目作者本人。场景：在自己的电脑上，日常给评测题和每轮评测结果做标注，一次连续处理几十条，要快。不做账号、多人协作和新手引导。

## Product Purpose

FitMVP 是一个 AI 审美与生活方式探索工具：从穿搭导购起步，把穿搭、家居、建筑（之后是音乐、艺术、电影）挂到同一层审美概念上，可以从一个人、一件衣服、一栋房子或一个念头出发做跨领域推荐，并说清楚为什么能连在一起。它同时是作者个人的「外置大脑」，也是将来产品化（前端页面、iOS）的数据底座。

`web/` 目前只承担一件事：**评测标注台**。让作者在一个页面里浏览金标准与评测结果、编辑题目、确认题目、给运行结果打二元标注，再把结果导出或交给 Claude 用脚本汇总分析。成功的标准是：标注比在 Markdown 里改表格明显更快，且不会把数据写坏。

## Positioning

推荐必须可追溯：每条推荐都能落回库内真实编号、受控维度取值和具体的视觉依据（廓形、比例、面料、颜色面积），由脚本校验，不靠模型自由联想。人物和作品只作意象锚点，不作被推荐对象。

## Operating Context

- 数据在仓库内：金标准一题一个 JSON（`eval/gold/intent/G*.json`、`eval/gold/guide/RC*.json`），每轮模型输出在 `eval/cases/intent/{轮次}/`、`eval/cases/guide/{轮次}/`。
- `eval/intent-gold.md`、`eval/guide-gold.md` 里的题目表由 `python3 scripts/validate_ids.py gold --write` 从 JSON 生成，只供阅读和看 diff。
- 评测分四层：入库质量、意图识别、推荐结果、文案（`eval/eval-log.md` 第六节）。导购层的人工判定是 4 维：视觉解析准度、意图与痛点匹配、审美与搭配逻辑、去 AI 味。
- 标注页要覆盖两类结果：意图题（G）的意图块逐字段比对 + 期望概念人工判定；导购题（RC）的 4 维人工判定。
- 上游素材在 `DATA/`（另一个 Agent 维护），FitMVP 对它只读；标注数据不得写进 `DATA/`（`validate_ids.py boundary` 检查）。

## Capabilities and Constraints

- 评测**只用二元判定**：true / false，用户不接受打分。
- 金标准状态只有「待确认」「已确认」；来源只有「合成」「真实·YYYY-MM-DD」。通过率按来源分开报，以真实题为准。
- JSON 字段值是单行文本、不含 `|`（Markdown 表格生成的约束）。
- 项目原则是「不写业务代码」，`web/` 与 `scripts/validate_ids.py` 是写进 `CLAUDE.md` 的例外。
- 未定：每轮运行结果 JSON 的标注字段格式在本次实现时确定。

## Brand Commitments

- 文案红线：禁止空洞堆砌「松弛感拉满、高级感、百搭、显气质、轻松拿捏、氛围感十足」，判断要落回具体视觉或穿着依据（见 `CLAUDE.md` 第四节）。
- 界面语言：中文。

## Evidence on Hand

- 金标准：意图题 30 条（已确认）、导购题 18 条（待确认），均为合成种子题。
- 尚无任何一轮导购题的运行结果；`looks_db` / `items_db` 还是空的。不要在界面或文档里虚构评测数字。

## Product Principles

1. 可追溯优先于流畅：说不清依据的推荐不如如实说明库内缺口。
2. 二元判定，不打分。
3. JSON 是唯一数据源，派生视图都由脚本生成。
4. 真实对话优先于合成题。
