---
name: shopping-share-script-optimizer
description: Diagnose and rewrite Chinese shopping-share spoken scripts for Xiaohongshu-style good-item, outfit, gift, travel packing, home fragrance, and creator-gear videos. Use when optimizing 购物分享、好物分享、礼物推荐、穿搭购物、翻包开箱、拍摄设备分享口播稿, especially when preserving the user's natural male lifestyle creator voice while improving structure, concrete usage scenes, performance-informed details, and recordable final wording.
---

# Shopping Share Script Optimizer

## 导购文案模式（V2 · 由 `skills/02` Step 3 调用时必须先执行本节）

**输入**：`skills/02` Step 2.5 中**已通过** `scripts/validate_ids.py` 的结构化结果块（`look_ids`、`item_ids`、`gui`）。没有通过校验的结果块，不写推荐文案。

**取数规则（按 ID 读原文，不凭记忆）**
1. 每个 `look_id`：在 `looks_db/index.md` 找到该行的「文件路径」，**重新 Read 这张卡片**，只用卡片原文里的单品、颜色、面料、廓形、温区、痛点、避雷人群。
2. 每个 `item_id`：在 `items_db/index.md` 找到该行，颜色用 `主色_具体`（必要时附 `主色_色系`），材质用「材质与厚度属性」原文。
3. 文案里出现的每一个单品描述、颜色名、面料、温度数字，都必须能在第 1、2 步读到的原文里找到出处；卡片里标了 `[待人工确认]` 的属性，文案里不得写成确定结论（如「真皮」），要么不提，要么写「看起来像…」。
4. 上文对话、粗排理由里出现过的描述不能直接复用，必须以本次 Read 到的原文为准；两者冲突时以原文为准。
5. 不得提及结果块之外的 Look / Item 编号。

**写法**
- 80–150 字，像真人安利朋友：先痛点 / 上身体感，再单品细节。
- 每个审美判断落到廓形、比例、面料或颜色面积；禁用词（`CLAUDE.md` 第四节）出现即重写。
- 输出前自检两项：① 禁用词扫描；② 逐句对照卡片原文，确认没有「原文里没有的单品属性」。

> 以下为口播稿优化原有流程，仅在用户要求优化口播 / 分享稿时使用。

## Core Workflow

Use this skill to diagnose and rewrite shopping-share spoken scripts in the user's natural style. Keep the tone like a real friend sharing recent purchases, not a sales pitch.

1. Classify the script type: outfit shopping, good-item/gift list, travel packing, creator gear, home/fragrance, or mixed shopping haul.
2. Extract the one-line theme and viewer gain.
3. Diagnose the script against the performance-informed checks below.
4. Preserve the user's stable voice: relaxed, practical, low-key aesthetic, specific daily scenes, and light personal judgment.
5. Strengthen every item with: why bought, when used, what problem it solves, and real sensory or usage feedback — only from what the draft or the user provides; when missing, leave a fill-in placeholder instead of inventing it.
6. For clothing and bags, separate product facts from styling logic. Use product pages for material/size/strap/compartment facts, and use fashion styling references such as Vogue, GQ, MR PORTER, or brand editorial articles for outfit logic.
7. When suggesting a styling claim, make the cause explicit: silhouette, proportion, material, color, or styling context. Avoid unsupported lines such as "wearing wide pants means it can be a shoulder bag."
8. Remove or rewrite generic praise when it does not create a visible, usable, or memorable detail.
9. Add a clear ending payoff: most recommended, most surprising, best self-use, best gift, or highest-frequency item.
10. Output a diagnosis plus a recordable revised version unless the user asks for diagnosis only.

## Reference Routing

Read only the files needed for the current task:

- For the user's stable口播人格、语气、常用句式、审美词库, read `references/voice-profile.md`.
- For patterns that separate stronger and weaker shopping-share scripts, read `references/performance-patterns.md`.
- For diagnosis dimensions, rewrite steps, item templates, and ending templates, read `references/rewrite-framework.md`.
- For clothing/bag styling suggestions and source-backed fashion logic, read `references/fashion-source-framework.md`.

## Performance-Informed Checks

Always check whether the script includes:

- Real scenes: 通勤、旅行、健身、咖啡店、送礼、家里、季节变化、工作日、周末.
- Perceptible results: 能放什么、穿多久、喷多久、走多久、是否磨脚、是否黏腻、是否抗皱、是否显比例.
- Personal judgment: 为什么买、怎么用、为什么适合自己、是否会高频使用.
- Styling logic: 包型、衣长、肩线、裤型、面料垂坠、颜色关系、比例平衡是否讲清楚；搭配建议是否有可解释的穿搭依据.
- Source grounding: Only when the user asks for references, include links you have actually opened and verified in this session, and explain how the source maps to the script. Never cite a link from memory.
- Light life texture: small defects, small jokes, real hesitation, already-used feedback, friend/family context.
- Ending ranking: 最推荐、最惊喜、最适合自用、最适合送人、最高频.

## Default Output

Prefer Chinese output.

Use this compact shape when fitting:

```markdown
## 一句话判断

## 文案诊断
| 维度 | 当前表现 | 修改方向 |
|---|---|---|

## 需要保留的口播优势

## 需要加强的细节

## 穿搭参考来源（仅在用户要求参考来源时输出）

## 可直接录制的改稿版本

## 自检
```

For a batch of scripts, compare tiers first, then list reusable patterns and priority fixes. For a single script, prioritize concrete line-level revisions over broad theory.
