# prompts/ · 导购规则正文

两条线共用同一份规则文本（`docs/design-v7-web-product.md` 3.2）：

- **会话线**：Claude Code 按 `skills/02-guide-flow.md` 执行，Skill 引用这里的文件，并把工具换成本地命令。
- **产品线**：Web 后端（`app/server/`，T5）按下面的清单拼成系统提示词，工具由后端调用 `fitcore` 实现。

改导购规则只改这里；会话线调好的规则，产品线自动生效。规则文本不依赖某家模型的专有特性。

## 文件与加载顺序

| 顺序 | 文件 | 内容 | 会话线 | 产品线 |
|---|---|---|---|---|
| 1 | `guide/00-role.md` | 角色、四条原则、红线 | ✔ | ✔ |
| 2 | `guide/10-understand.md` | 第一步：输入拆成结构化查询 | ✔ | ✔ |
| 3 | `guide/20-retrieve.md` | 第二步：`match` 双库对比、精排、库内缺口 | ✔ | ✔ |
| 4 | `guide/30-validate.md` | 第三步：结果块 + `check` | ✔ | ✔ |
| 5 | `guide/40-answer.md` | 第四步：回答写什么、取数、推荐理由、自检 | ✔ | ✔ |
| 6 | `guide/50-output-session.md` | 会话线的 Markdown 输出格式 | ✔ | — |
| 6 | `guide/50-output-web.md` | 产品线的输出格式（T5 / T6 定，尚未建） | — | ✔ |

产品线按顺序拼接 1–5 和 `50-output-web.md`，文件之间空一行。

## 变量

拼接时替换：

| 变量 | 值 |
|---|---|
| `{{today}}` | 当天日期，`YYYY-MM-DD`（估温区用） |
| `{{banned_words}}` | 禁用词，用「、」连接。唯一来源是 `CLAUDE.md` 第四节，用 `from fitcore.check import load_banned` 读取 |

会话线不替换，Claude 按字面理解：`{{today}}` 是今天，`{{banned_words}}` 是 `CLAUDE.md` 第四节的禁用词。

## 工具

`tools.json` 是 OpenAI 兼容的工具定义（Chat Completions 的 `tools` 参数）。规则正文只用工具名，不写命令。

| 工具 | 产品线（后端） | 会话线（`skills/02`） |
|---|---|---|
| `match` | `fitcore.run_match(参数)` | `python3 scripts/validate_ids.py match -` |
| `read_cards` | 从 `build/library.json` 取卡片原文（Look 一次最多 3 张，只限 `match` 返回过的编号） | 按 `looks_db/index.md`、`items_db/index.md` 的「文件路径」打开卡片 |
| `check` | `fitcore.run_check(参数, hydrate=True)` | `python3 scripts/validate_ids.py check - --hydrate` |

## 不在这里的

只属于会话线的操作留在 Skill 里，不进 `prompts/`：具体命令、把真实问题收进评测题集（`skills/02` 第 5 节）、复盘时展示过程、提示从 DATA 领图入库。
