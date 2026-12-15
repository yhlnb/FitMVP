# prompts/ · 导购规则正文

两条线共用同一份规则文本（`docs/design-v7-web-product.md` 3.2）：

- **会话线**：Claude Code 按 `skills/02-guide-flow.md` 执行，Skill 引用这里的文件，并把工具换成本地命令。
- **产品线**：Web 后端（`app/server/`）每次回答固定 2 次模型调用（`docs/design-v7-web-product.md` 3.5），两次调用各按下面的清单拼系统提示词；检索、读卡、校验由后端调用 `fitcore` 执行，模型不调工具。

改导购规则只改这里；会话线调好的规则，产品线自动生效。规则文本不依赖某家模型的专有特性。

## 文件与加载顺序

| 文件 | 内容 | 会话线 | 产品线调用 1 | 产品线调用 2 |
|---|---|---|---|---|
| `guide/00-role.md` | 角色、四条原则、红线 | ✔ | ✔ | ✔ |
| `guide/10-understand.md` | 第一步：输入拆成结构化查询 | ✔ | ✔ | — |
| `guide/15-output-understand-web.md` | 调用 1 的输出：复述 + `===QUERY===` + JSON（`route`、`query`、`image_notes`） | — | ✔ | — |
| `guide/20-retrieve.md` | 第二步：`match` 双库对比、精排、库内缺口 | ✔ | — | ✔ |
| `guide/25-candidates-web.md` | 调用 2：候选已经给出、不调工具；输出结果块 + `===ANSWER===` + 正文 | — | — | ✔ |
| `guide/30-validate.md` | 第三步：结果块 + `check` | ✔ | — | ✔ |
| `guide/40-answer.md` | 第四步：回答写什么、取数、推荐理由、自检 | ✔ | — | ✔ |
| `guide/50-output-session.md` | 会话线的 Markdown 输出格式 | ✔ | — | — |
| `guide/50-output-web.md` | 产品线回答正文的格式（随 #42 合入） | — | — | ✔ |

按表中从上到下的顺序拼接，文件之间空一行：

- 会话线：`00`、`10`、`20`、`30`、`40`、`50-output-session`。
- 产品线调用 1：`00`、`10`、`15`。
- 产品线调用 2：`00`、`20`、`25`、`30`、`40`、`50-output-web`。`25` 和 `20`、`30`、`40` 冲突时以 `25` 为准，会话线的规则正文不因产品线改动。

两个分隔行 `===QUERY===`、`===ANSWER===` 都独占一行；分隔行之前的内容（调用 1 的复述、调用 2 的结果块）怎么处理，见 `docs/design-v7-web-product.md` 3.5 和 #43。

## 变量

拼接时替换：

| 变量 | 值 |
|---|---|
| `{{today}}` | 当天日期，`YYYY-MM-DD`（估温区用） |
| `{{banned_words}}` | 禁用词，用「、」连接。唯一来源是 `CLAUDE.md` 第四节，用 `from fitcore.check import load_banned` 读取 |

会话线不替换，Claude 按字面理解：`{{today}}` 是今天，`{{banned_words}}` 是 `CLAUDE.md` 第四节的禁用词。

## 工具

`tools.json` 是 OpenAI 兼容的工具定义。产品线不再把它作为 `tools` 参数传给模型，但 `match` 的参数格式仍以它为准：调用 1 输出的 `query` 必须符合其中 `match` 的 `parameters`。规则正文只用工具名，不写命令。

| 工具 | 产品线（后端代码直接执行） | 会话线（`skills/02`） |
|---|---|---|
| `match` | `fitcore.run_match(参数)` | `python3 scripts/validate_ids.py match -` |
| `read_cards` | 从 `build/library.json` 取 `match` 排名靠前的 Look 整卡，放进调用 2 的 `look_cards` | 按 `looks_db/index.md`、`items_db/index.md` 的「文件路径」打开卡片 |
| `check` | `fitcore.run_check(参数, hydrate=True)` | `python3 scripts/validate_ids.py check - --hydrate` |

## 不在这里的

只属于会话线的操作留在 Skill 里，不进 `prompts/`：具体命令、把真实问题收进评测题集（`skills/02` 第 5 节）、复盘时展示过程、提示从 DATA 领图入库。
