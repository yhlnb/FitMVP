# AGENTS.md — 三方共用规则

> 适用于在本仓库工作的所有 Agent：Claude Code、Codex、Antigravity。产品设计、版本路线与分工依据见 `docs/design-v7-web-product.md`。Claude 专属的导购规则见 `CLAUDE.md`，DATA 子项目的规则见 `DATA/CLAUDE.md`；和本文件冲突时以本文件为准。

## 1. 项目一句话

FitMVP 是邀请制的 AI 穿搭导购 Web 产品：用户用对话（文字 + 图片）提需求，系统从库里推荐整套搭配和可买单品，每条推荐都落回库内真实编号，价格和链接只取库里的值。版本 v0.1–v0.5：穿搭推荐 → 海淘链接 → Try-on。

## 2. 角色与任务

| Agent | 职责 |
|---|---|
| Claude Code | 项目经理兼架构：规划、写 Issue 规格、数据与 Skill、评测、视觉与交互规范、代码审查、git 整理 |
| Codex | 后端与工程：内容编译、API、模型适配层、部署、测试 |
| Antigravity | 前端与浏览器：界面实现、浏览器端到端测试、截图验收 |

- **任务只从 GitHub Issue 领**：一个版本一个里程碑；标签 `agent:claude` / `agent:codex` / `agent:antigravity` 标负责方。只做指派给自己的 Issue，范围以 Issue 正文为准，规格不清先在 Issue 里提问，不自行扩大范围。
- 分工可以调整：Issue 改派后按新标签执行。
- 用户负责最终决策和合并。

## 3. 目录

| 路径 | 作用 | 谁改 |
|---|---|---|
| `fitcore/` | 共享核心（检索、校验、回表），只用标准库 | Claude 主写，其他人改需 Issue 指派 |
| `prompts/` | 导购规则正文，会话线 Skill 和产品后端共用 | Claude |
| `app/server/` | FastAPI 后端 | Codex |
| `app/client/` | Vite + React + TS 前端 | Antigravity |
| `deploy/` | Docker、阿里云新加坡区部署、OSS 同步 | Codex |
| `scripts/` | `validate_ids.py`（CLI）、构建脚本 | 按 Issue |
| `looks_db/`、`items_db/`、`concepts_db/`、`rules_db/` | 内容数据，Markdown 卡片 | **只走 `skills/01` 和 `validate_ids.py`，不手改、不写代码批量改** |
| `skills/`、`schema/` | 会话线的流程规格与受控词表 | Claude |
| `eval/` | 评测题与结果 | Claude；人工判定由用户在 `web/` 标注台写 |
| `web/` | 评测标注台，和产品前端无关 | 按 Issue |
| `DATA/` | 上游素材层，有自己的代码和 `DATA/CLAUDE.md` | 按 Issue；数据只走它的 CLI |
| `build/` | 编译产物，不进 Git | 构建脚本生成 |

## 4. 红线

1. **不编造**：推荐里的 Look / 单品编号必须在库里真实存在；价格、币种、商品链接只能取库里的值，缺了显示「价格待补」「链接待补」。所有推荐结果必须过 `fitcore` 的 `check`。
2. **DATA 只读**：FitMVP 侧对 `DATA/` 只能用 `export-fitmvp`、`domain-export`、`resolve`、`lint`、`link-fitmvp` 五个命令；导购判断（风格、场景、单品拆分等）不写回 DATA。`python3 scripts/validate_ids.py boundary` 强制检查。
3. **原图不进 Git**：`DATA/data/images/`、`DATA/data/thumbs/`、`build/` 都不提交；线上图片走 OSS 私有 bucket + 签名 URL。
4. **仓库是公开的**：密钥、`.env`、内测用户的对话原文、照片、昵称一律不进仓库。密钥走环境变量，提供 `.env.example`。
5. **模型可替换**：后端只通过 OpenAI 兼容协议（Chat Completions + 流式 + 图片输入）调模型，每次回答固定 2 次调用（`docs/design-v7-web-product.md` 3.5）；规则文本不依赖某家模型的专有特性。
6. **文案禁用词**：面向用户的文案不得空洞堆砌「松弛感拉满、高级感、百搭、显气质、轻松拿捏、氛围感十足」，判断要落回廓形、比例、面料、颜色面积等具体依据。界面语言是中文。

## 5. Git 与 PR

- **主目录只放 main**：`/Users/nemo/Documents/FitMVP` 本身永远停在 main，任何 Agent 都不在里面切分支或改文件。每个任务用自己的 worktree：

  ```bash
  git -C /Users/nemo/Documents/FitMVP fetch origin
  git -C /Users/nemo/Documents/FitMVP worktree add <你自己的临时目录>/<分支名> -b <分支名> origin/main
  ```

  做完、PR 合并后 `git worktree remove`。
- **分支名**：`<agent>/<issue号>-<简短英文>`，例如 `codex/12-library-build`、`antigravity/15-chat-ui`、`claude/10-fitcore`。
- **提交信息**：英文，`<范围>: <做了什么>`，例如 `app/server: stream chat replies`；结尾按各 Agent 自己的署名惯例。
- **PR**：
  - 一个 Issue 一个 PR，描述按 `.github/pull_request_template.md` 填写。
  - 第一行写依赖：「依赖 #X，请先合 #X」，没有依赖写「无依赖」。叠在别人分支上的 PR，前一个合并后由作者 rebase。
  - 验收截图不提交进仓库，PR 里贴 CI 产物里的图或直接拖图上传。
  - CI 必须是绿的。
  - Codex 和 Antigravity 的 PR 由 Claude 审查并在 PR 里留结论；没审过的不提交给用户合并。
  - 不推送 main，不合并 PR，不改别人的分支。

## 6. 测试命令（CI 会跑，提 PR 前本地先跑）

```bash
python3 -m unittest discover tests
python3 scripts/validate_ids.py boundary
python3 scripts/validate_ids.py lint
python3 scripts/validate_ids.py gold
python3 scripts/build_library.py --skip-webp
python3 scripts/validate_ids.py index --write && git diff --exit-code
```

内容编译会核对三库卡片与索引的编号，生成 `build/library.json` 和 `build/images.json`。本地去掉 `--skip-webp` 并使用装有 Pillow 的 Python 可生成两档 WebP。缺图或未安装 Pillow 时会提示并继续。用 DATA 虚拟环境覆盖转码测试：

```bash
DATA/.venv/bin/python -m unittest discover -s tests -p 'test_build_library.py'
```

后端在仓库根目录用独立虚拟环境运行，安装依赖后执行以下命令。测试用脚本模型和临时编译库，默认使用内存 SQLite。CI 另用独立 PostgreSQL 测试库设置 `TEST_DATABASE_URL`，重复执行相同测试。

```bash
python3 -m pip install -r app/server/requirements.txt
python3 -m unittest discover -s app/server/tests
```

前端在 `app/client/` 下用 Node.js 22+ 安装依赖后运行组件测试与生产构建：

```bash
npm --prefix app/client ci
npm --prefix app/client test
npm --prefix app/client run build
```

浏览器端到端测试同时启动真实 FastAPI 后端（假模型与临时编译库）和前端生产预览，需先安装后端 Python 依赖与 Playwright Chromium。CI 会设置 `E2E_SCREENSHOT_DIR` 并将截图作为产物上传（失败时附带 `test-results/`）；本地查看截图时可将该环境变量指向被忽略的目录（如 `app/client/e2e-screenshots`），不提交进仓库：

```bash
npx --prefix app/client playwright install --with-deps chromium
npm --prefix app/client run test:e2e
```

DATA 的测试在 `DATA/` 下用它的虚拟环境跑；`tests/test_api.py` 里有 2 项需要本地原图，CI 里跳过：

```bash
cd DATA && .venv/bin/python -m pytest -q
```

DATA 测试跑完要确认 `DATA/data/*_snapshot.json` 没有变化。新增的 `app/`、`fitcore/` 测试命令，由对应 Issue 加进本节和 CI。
