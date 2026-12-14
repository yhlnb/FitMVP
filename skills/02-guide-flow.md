# Skill 02 — Guide Flow（推断优先 · 即时结构化 + 双库对比）

> 触发：用户上传穿搭或单品图片求推荐，或用文字提出穿搭诉求、模拟粉丝提问。全程遵守 `CLAUDE.md` 的检索铁律与禁用词红线。
> 本 Skill 自成一套，不调用 `skills/01`：`skills/01` 只负责入库，用户上传的图片只用于本次导购，**不落盘**。
> **规则正文在 `prompts/guide/`**，和产品线（Web 后端）共用；本 Skill 只写会话线怎么执行：工具换成哪条命令、会话线独有的例外，以及收题进评测集。改导购规则改 `prompts/`，不改这里。

---

## 执行：按顺序读取并严格执行

| Step | 规则文件 | 内容 |
|---|---|---|
| Step 0 | `prompts/guide/00-role.md` | 角色、四条原则、红线 |
| Step 1 | `prompts/guide/10-understand.md` | 即时结构化：输入拆成两张索引的同款字段 |
| Step 2 | `prompts/guide/20-retrieve.md` | 双库对比、精排、库内缺口 |
| Step 2.5 | `prompts/guide/30-validate.md` | 结果块 + `check` 校验 |
| Step 3 | `prompts/guide/40-answer.md` + `prompts/guide/50-output-session.md` | 写回答；会话线用 Markdown 格式 |

`{{today}}` 是今天的日期；`{{banned_words}}` 是 `CLAUDE.md` 第四节的禁用词。

## 会话线的工具

规则里的工具在会话线这样执行（工具定义见 `prompts/tools.json`）：

| 工具 | 会话线怎么做 |
|---|---|
| `match` | `python3 scripts/validate_ids.py match - <<'JSON' …结构化查询… JSON`；退出码 2 = 输入错误 |
| `read_cards` | 按 `looks_db/index.md`、`items_db/index.md` 的「文件路径」打开卡片（Read）。**严禁遍历 `looks_db/` 详情文件**，只能按 `match` 输出的路径点名打开，Look 一次回答最多 3 张 |
| `check` | `python3 scripts/validate_ids.py check - --hydrate <<'JSON' …结果块… JSON`；退出码 0 通过 / 1 不通过 / 2 输入错误。脚本按 `源ID` / `sha256` 只读回查 `DATA/data/` 快照给出 `image_path` 等回表字段 |

## 会话线独有的例外

1. **过程可以展示**：用户要求看过程，或在「复盘 / 评测」里，把结构化查询、粗排、结果块和脚本输出原样贴出。
2. **库内缺口时**：除了规则里的缺口说明，再提示用户可从 DATA 可用池领同类图（`skills/01` 第 0 节 add），走 `skills/01` 入库。
3. **评测轮次**：跑评测时按 `web/README.md` 的格式，把结果块和完整回答写进 `eval/cases/guide/{轮次}/RC*.json`。

---

## Step 4 · 收进评测题集（真实对话积累金标准）

> 真实对话里问过的导购问题，答完就收进题集，来源记为「真实」。规则见 `eval/guide-gold.md`、`eval/intent-gold.md` 开头的「来源」说明。

**什么时候收**：用户为自己的真实需求提问、走完 Step 3 之后。以下情况不收：跑评测或复盘时重跑的题；用户明说是「模拟 / 测试 / 假设粉丝问」的题；与题集里已有题目意思相同的题（只在已有行的备注里记一笔「真实·日期 又问过」）。

**收什么**（只新增文件，编号顺延，不复用，不改已有题）：
1. 新建 `eval/gold/guide/RC{下一个编号}.json`，键与已有文件相同（参照任一 RC 文件），值都是单行文本、不含 `|`：
   - 问题：用户原话；图片入口写 `[图片：一句客观描述] + 原话`，图片本身不落盘。
   - 硬约束、明说痛点：照抄本次结果块的 `constraints` 和用户明说的身材情况。
   - 期望行为：用户这一轮纠正过或说答错了，就把用户的纠正写成期望（如「12℃ 要给大衣」）；没有反馈就写 `待你确认时补`，**不由模型自己替用户写期望**。
   - 库内覆盖要求：本次答出了就写用到的 Look 类型；答不出就写缺什么（这就是下一批领图的依据）。
   - 来源：`真实·YYYY-MM-DD`；状态：`待确认`。
   - 划分（`docs/design-v6-eval.md` 第二节）：数一数 `eval/gold/guide/` 里来源为「真实」的题，dev 和 test 哪边少就填哪边，一样多填 `test`。这次对话里如果已经拿这道题改过 Skill 或记了 Badcase，只能填 `dev`。
2. 同步新建 `eval/gold/intent/G{下一个编号}.json`，各字段按本次结构化查询填，来源、划分、状态同上（同一句问题必须在同一边）；RC 文件的「意图」填这个编号。
3. 跑 `python3 scripts/validate_ids.py gold --write` 重新生成两份 Markdown 表格；报错先修 JSON。

**怎么告诉用户**：在 Step 3 回答的最后单独加一行，例如 `（这题已收进评测题集 RC19，待你确认）`。不展示表格内容。

**答错了怎么办**：用户说「记 Badcase」时，按 `eval/eval-log.md` 第二节模板追加 Badcase，并在对应 RC 行备注里写上 Badcase 编号。只记录，不自行判定。
