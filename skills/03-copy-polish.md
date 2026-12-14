---
name: copy-polish
description: 把通过 scripts/validate_ids.py 校验的推荐结果块，写成 80–150 字、可溯源到卡片原文的导购推荐文案。仅由 skills/02 Step 3 调用。
---

# 03 · 导购文案润色

**目的**：只负责表达，不负责挑选。把已校验的推荐结果写成像真人安利朋友的一段话，每一句都能在库里找到出处。

**规则正文在 `prompts/guide/40-answer.md`**（取数、回答结构、推荐卡片、购买信息、推荐理由、自检），会话线的呈现格式在 `prompts/guide/50-output-session.md`。两者和产品线共用，改文案规则改那里，不改这里。

## 会话线怎么取数

- 输入：`skills/02` Step 2.5 中**已通过** `scripts/validate_ids.py check` 的结构化结果块。没有通过校验的结果块，不写文案。
- `read_cards`：每个 `look_id` 在 `looks_db/index.md` 找到「文件路径」，**重新 Read 这张卡片**；每个 `item_id` 读 `items_db/index.md` 的对应行。
- 图片、价格、链接：取 `validate_ids.py check --hydrate` 回表结果里的 `image_path`、`price_amount`、`price_currency`、`product_url`、`link_kind`、`link_ready`。
- 禁用词：`CLAUDE.md` 第四节。
