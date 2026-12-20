# web/ · 评测标注台

一个纯静态页面，用来在浏览器里看评测题、改金标准、给每轮运行结果打二元标注。页面直接读写本地文件，不经过任何服务器。

## 打开

只支持 Chromium 系浏览器（Chrome、Edge、Arc），因为要用浏览器的本地文件夹读写能力。

不用命令行：在访达里右键 `web/index.html` →「打开方式」→ Chrome（或 Edge、Arc），建议加成书签，以后点书签就能打开。页面只用普通脚本、不请求服务器，`file://` 下就能直接读写本地文件夹。

打开后点「选择文件夹」，选 **FitMVP 仓库根目录**（推荐：回答里的原图能显示），或其中的 `eval/`。第二次打开可以点「继续上次的文件夹」，浏览器会再问一次读写权限。「上次的文件夹」按页面地址记：`file://` 打开和用本地服务器打开（`python3 -m http.server 8765 --bind 127.0.0.1 --directory web` → http://127.0.0.1:8765/ ，仍可用）是两个地址，各要选一次。

页面只写两处：`eval/gold/{guide,intent}/*.json` 和 `eval/cases/{guide,intent}/{轮次}/*.json`。

## 视图

| 视图 | 看什么 | 能改什么 |
|---|---|---|
| 导购运行 | 每道 RC 题：金标准期望 ↔ 模型回答，脚本判定 | 4 维判定（合 / 否）、每维理由、整题备注 |
| 意图运行 | 每道 G 题：金标准 ↔ 模型意图块逐字段对照，脚本判定 | 「期望概念」判定、理由、备注 |
| 导购金标准 / 意图金标准 | 题目全部字段 | 所有字段；确认 / 改回待确认 |
| 汇总 | 当前轮次各维度合 / 否 / 未判，按真实 / 合成分开 | — |

键盘：`J` `K` 上下题，`N` 下一道未判定（金标准视图里是下一道待确认），`1`–`4` 选维度，`T` 合，`F` 否，再按一次同一个键撤销，`/` 写理由，`Esc` 退出输入框，金标准里 `⌘↵` 确认此题。

判定自动保存。本次打开期间改过的判定，旧印会留一道作废线，刷新后消失。

改了金标准之后，Markdown 表要另外重新生成（页面会提示）：

```bash
python3 scripts/validate_ids.py gold --write
```

## 运行结果的文件格式

每轮一个目录，目录名就是轮次名（如 `R1`、`R2-2026-12-12`），每题一个文件，文件名是题号。

**导购**：`eval/cases/guide/{轮次}/RC01.json`，前半是 `skills/02` Step 2.5 的结果块，加上给用户的完整回答：

```json
{
  "query": "梨形，12℃ 见家长穿什么",
  "input_type": "文字",
  "constraints": {"温区": "12℃"},
  "inferred": {"适用场景": "见家长"},
  "anchor_item_ids": [],
  "look_ids": ["061"],
  "item_ids": ["ITM-204"],
  "answer": "模型给用户的完整回答。保留换行，支持 **粗体** 和 ![说明](DATA/data/images/…) 图片。",
  "label": {
    "判定": {"视觉解析准度": true, "意图与痛点匹配": false},
    "理由": {"意图与痛点匹配": "没说明淘汰了哪些 Look"},
    "备注": "",
    "标注时间": "2026-12-10T13:23:03Z"
  }
}
```

**意图**：`eval/cases/intent/{轮次}/G01.json`，是模型输出的意图块（格式见 `eval/intent-gold.md`），加同样的 `label`，判定维度只有「期望概念」。

产品线（Web 后端）的轮次由脚本生成，用后端的虚拟环境在仓库根目录跑，参数说明见脚本开头：

```bash
python scripts/build_library.py --skip-webp
python scripts/run_eval.py R3-web-dev --dry-run
python scripts/run_eval.py R3-web-dev
```

脚本多写两个键：`cards` 是用户看到的卡片（价格、链接、穿法说明、缺口），`run` 是模型、提交号、耗时和失败原因。标注台目前只显示 `answer` 和编号，不显示 `cards`。

`label` 由标注台写，模型跑评测时不要写。某一维不在「判定」里 = 还没判。文字入口的导购题不判「视觉解析准度」，页面上这一维显示为不适用。

**judge（V6）**：`skills/04-judge.md` 会在同一个文件里写 `judge` 键（与 `label` 并列，格式见 `docs/design-v6-eval.md` 4.3），标注台不改它。页面只显示 `_report.json` 里校验通过的 judge 判定（理由里引用的原文核对过），并且**某一维你判完以后才显示 judge 的判定**，免得先看 judge 再判、一致率虚高。和你不一致的会标「与你不同」。顶栏「划分」可以只看 dev 或 test；汇总视图多一列「judge 一致 / 都判过」。judge 是否可信看：

```bash
python3 scripts/validate_ids.py agreement
```

每轮跑完、或改过结果块后，生成脚本判定（标注台读它）：

```bash
python3 scripts/validate_ids.py report eval/cases/guide/R1/
python3 scripts/validate_ids.py report eval/cases/intent/R1/
```

## 导出

右上角「导出」下载当前视图的 JSON：运行视图导出每题的判定、理由、备注和脚本判定；汇总视图导出计数。要我分析时，把导出文件给 Claude，或直接让它读 `eval/cases/`。
