# fitcore · 导购共享核心

`scripts/validate_ids.py`（命令行）和产品后端 `app/server/` 共用的检索与校验规则，只用 Python 标准库。规则只在这里维护一份；改了规则，命令行和后端同时生效。

## 用法

```python
import fitcore

fitcore.set_root("/path/to/FitMVP")      # 默认是本包的上一级；后端启动时调用一次

m = fitcore.run_match(query)              # 双库对比：选候选
r = fitcore.run_check(result, hydrate=True)  # 校验结果块，通过后回表出价格、链接、图片
```

两个入口的输入输出都是可以直接 `json.dumps` 的 dict。`query` 和 `result` 的格式与 `skills/02-guide-flow.md` 1.5 节、2.5 节一致（T2 之后以 `prompts/` 为准）。

### `run_match(query, top_items=8, top_looks=10)`

| 键 | 含义 |
|---|---|
| `ok` / `code` | `code`：0 正常，2 输入错误（颜色不在词表、品类不在枚举等，看 `reasons`） |
| `notes` | 说明，例如价格为空的单品没有被淘汰 |
| `items` | 每个单品查询一组：`{"key", "query", "color", "candidates"}`。`candidates` 的每项是 `{"score", "item"（单品索引行）, "color_mark", "layer_mark", "warmth_mark", "price_mark"}` |
| `looks` | `{"hits"（单品匹配分）, "temp_mark", "look"（Look 索引行）}`，已排序。`temp_mark`：✔ 覆盖 / △ 部分重叠 / ▽ 无交集 / – 未给温区 |
| `excluded` | 按硬约束温区淘汰的 Look 数 |
| `empty` | 两库都没有候选：要如实说明「当前库内缺口」 |

### `run_check(result, hydrate=False, strict_media=False)`

和 `validate_ids.py check --json [--hydrate] [--strict-media]` 的输出完全一致：

| 键 | 含义 |
|---|---|
| `ok` / `code` | `code`：0 通过，1 不通过（看 `reasons`，交回模型重选），2 输入错误 |
| `notes` / `reasons` | 说明 / 不通过的原因 |
| `hydrated` | `hydrate=True` 且通过时才有：`looks`、`items`、`alts`、`entities` 各自的图片路径、价格、币种、商品页、`link_kind`、`link_ready`，以及 `media_ready`、`warnings` |

**红线**：给用户看的价格、链接只能取 `hydrated` 里的值。`price_amount` 为空显示「价格待补」，`link_ready: false` 显示「链接待补」。

### 其他公开函数

`check`、`match`、`candidates`、`hydrate_result` 是上面两个入口的底层函数，返回元组，命令行在用。`load_looks`、`load_items`、`load_colors` 读索引和颜色词表；`load_cards`、`load_dimensions`、`parse_frontmatter` 逐张读卡片，只给离线维护和内容编译（T4）用，不在导购检索里调用。

## 模块

| 模块 | 内容 |
|---|---|
| `paths` | 根目录与数据文件路径；`set_root()` 切换根目录并清空缓存 |
| `tables` | 索引表读取、颜色词表、温区、硬约束归一、价格与购买链接 |
| `frontmatter` | 卡片 frontmatter 的 YAML 子集解析 |
| `cards` | 维度词表、卡片类型与各库、逐张读卡、按编号读其他领域索引 |
| `hydrate` | 只读回查 DATA 快照，回表出图和购买信息 |
| `check` | 结果块校验：编号存在、硬约束、价格上限、V4 跨领域追溯 |
| `match` | `candidates` 与双库对比 |
| `api` | `run_check`、`run_match` |

## 约束

- 只用标准库。在线入口（`run_match`、`run_check`）只读各库的 `index.md`、`schema/` 词表和 DATA 快照，不打开卡片正文（`CLAUDE.md` 检索铁律）。
- 包顶层导出的 `check`、`match` 是函数，和同名模块重名：要用模块里的其他函数时写 `from fitcore.check import load_banned`，不要写 `fitcore.check.load_banned`。
- 路径一律通过 `paths` 模块的属性读取（`P.LOOKS_INDEX`），不要在模块里缓存成局部常量，否则 `set_root()` 对它不生效。
- 改规则要在 `tests/test_validate_ids.py` 里各加一个应通过、一个应拦下的例子，跑 `python3 -m unittest discover tests`。
