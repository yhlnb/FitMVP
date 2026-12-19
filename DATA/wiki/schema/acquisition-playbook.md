# DATA 素材采集经验与程序化规约（Acquisition Playbook）

> 基于 2026-12-09 至 2026-12-10 对 **17 个品牌、802 张真实样本** 的全量逐图视觉质检统计沉淀，并已全部程序化落地到 `src/pipeline/prefilter.py`、`src/collectors/adapters.py`、`src/pipeline/build_snapshot.py`、`src/pipeline/fetch_prices.py` 与 `src/pipeline/acquisition_audit.py`。

---

## 一、802 张实测的来源分层规律（Source Tiering）

| 层级 | 实测可用率 | 典型页面形态 | 代表品牌与实测数据 | 采集策略 |
|---|---|---|---|---|
| **Tier 1 高产出** | **70%–94%** | 官网独立季度 Lookbook / Runway 页（`/collection/aw-*`、`/pages/collection-202*`、`/pages/*runway*`、`/runways`） | Auralee (91.1%)、Graphpaper (91.1%)、ssstein (82.7%)、Our Legacy (74.4%) | **优先全量增量采集**，仅需拦截尾部特写/封面/问题季 |
| **Tier 2 中产出** | **30%–69%** | Shopify 官网 RTW 商品列表页（`/collections/*`）或混排 Lookbook 博客 | ATON (45.7%)、mfpen (44.4%)、YOKE (40.0%)、Lemaire (37.1%) | **必须开启 DOM 卡片去重 + 文件名过滤**（否则一半是 hover 细节图或半身裁切） |
| **Tier 3 低产出** | **< 30%** | 品牌新闻博客（`/blogs/news`）、双联拼版页、官网首页氛围空镜、纯平铺商品页 | Sunflower (28.6%)、Margaret Howell (25.7%)、ALD (16.4%)、Drake's (14.8%)、J.Press (5.7%)、Noah / J.Press JP / COMOLI / Studio Nicholson (0%) | **不要直接裸抓**：要么找到专属 `-Look-` / 季度造型子页（如 Margaret Howell 强制 `-look-`），要么改用 `import_local` 手动导入合规单人全身图 |

> 802 张全库前三大废图原因占全部废弃量的 **74.0%**（304 / 411）：`flatlay_product`（113）、`heavy_crop`（105）、`closeup_only`（86）。采集优化的核心不是“抓更多”，而是**在下载前拦截这三类噪声**。

---

## 二、已程序代码化的 6 条采集硬规则

### 1. Shopify 商品卡片级 DOM 去重（`prefilter.iter_primary_card_images`）
- **经验**：Shopify `/collections/*` 网格里，每个商品卡片通常包含 2 张以上 `<img>`——第 1 张是模特全身主图，第 2 张是鼠标悬停的领口/面料特写或半身裁切（例如 `mfpen` 的 38 张 `closeup_only` 几乎全来自 hover 第二图）。
- **代码化**：`extract_images_from_soup(..., primary_per_product_card=True)` 按 `/products/{slug}` 归组，每个商品只保留主图，直接切掉 ~50% 的悬停特写/裁切噪声。已启用在 `mfpen`、`lemaire`、`sunflower`、`margaret_howell`。

### 2. URL / 文件名与问题季黑名单（`prefilter.check_candidate_url_noise` + `adapters.py`）
- **通用正则与词根**：自动拦截 `details`（Auralee `*_Details_Look_*` 100% 为局部特写）、`mood_board`（Graphpaper 封面页）、`_group_`（YOKE 整季群像）、`^yk\d{2}(fw|aw|ss)\d+`（YOKE 平铺 SKU）、`packshot`（Sunflower 静物图）、`flatlay`、`still_life`、`playlist`、`flyer` 等。
- **品牌级白/黑名单**：
  - `margaret_howell`：`url_must_contain=("-look-",)`——实测带 `-look-` 的是模特造型图，不带的全是平铺静物。
  - `our_legacy`：跳过 `/spring-2025`（实测 17/17 全部为隔玻璃橱窗反光多人照）。
  - `lemaire`：剔除 `/bg0`、`/sl0`、`/jw0`、`/ac0`、`/fo0`（包袋/小皮具/饰品/单鞋静物 SKU）。
  - `mfpen`：剔除 `-a426-`、`-bag-` 配饰平铺。
  - `sunflower`：剔除短连字符 `_1.jpg` 平铺命名。

### 3. 竖幅构图硬门禁（`prefilter.PORTRAIT_MAX_ASPECT_RATIO = 1.05`）
- **经验**：真实单人全身穿搭几乎全为竖构图（常见 `0.50–0.85`）；横图（`ar > 1.05`）绝大多数是建筑空镜（COMOLI 均值 `1.49`）、横版双联拼图（Noah）或博客横幅。
- **代码化**：`build_snapshot.py` 默认开启 `portrait_only=True`（`0.42 <= aspect_ratio <= 1.05`），如需放开可显式传 `--allow-landscape`。

### 4. 像素级真黑白片检测（`p99_channel_diff <= 3`）与暗背景秀场识别
- **踩坑与校准**：不能用全图 RGB 均值差判黑白！极简品牌（Lemaire、mfpen、Graphpaper）在纯白棚拍穿全黑衣服时，全图平均通道差仅 `2–4`，但模特肤色是彩色的。经 802 张真实样本校准，改用 **99 分位像素 RGB 通道差（`p99_channel_diff`）**：
  - 全部 6 张真实黑白片 `p99 = 0`；
  - 385 张彩色可用图里最低的 `p99 = 8`（完全零重叠）。
- **代码化**：`build_snapshot.py` 默认开启 `skip_bw=True`（可用 `--allow-bw` 关闭）；另提供 `--skip-dark-low-key`（`mean_luma <= 38` 且暗像素占比 `>= 55%`）按需过滤纯黑背景暗光秀场。

### 5. 官网价格带抓取与真实币种自动核验（`src/pipeline/fetch_prices.py`）
- **踩坑与校准**：Shopify 国际市场会根据访问 IP 把 `/products.json` 切换为美元（例如 `yoke`、`aton`、`mfpen`、`margaret_howell` 均返回 USD），而 `sunflower` 返回丹麦克朗 `DKK`（1,500–5,000），`graphpaper`/`ssstein` 返回 `JPY`（>10,000）。不能按域名后缀瞎猜币种。
- **代码化**：`detect_store_currency()` 结合中位价量级（`> 8000 → JPY`）与首页真实 `Shopify.currency.active` / `priceCurrency` 字段自动校验币种，剔除袜子/礼品卡/书籍等非服装干扰项后按 5 大品类汇总，并用 `--write` 一键回填 `wiki/brands/{slug}.md` 的 `### 价格带`。

### 6. 采集—质检闭环审计与回测（`src/pipeline/acquisition_audit.py`）
- **802 张历史全量回测结果（2026-12-10）**：
  - 彩色可用图召回率：**100.0%**（385 / 385，零误杀；仅拦截 3 张人工特批保留的纯黑白片）。
  - 仅凭静态 URL + 竖幅 + 黑白规则即可在看图前拦截 **92 张**历史非可用图（未计入采集时生效的 Shopify DOM 卡片去重，实际可再减少 ~50% 悬停特写/裁切）。

---

## 三、标准操作命令

```bash
cd /Users/nemo/Documents/FitMVP/DATA

# 1. 查看各品牌与来源页实测产出率 + 回测预过滤规则
.venv/bin/python -m src.pipeline.acquisition_audit --backtest

# 2. 增量采集（默认开启竖幅门禁 + 跳过黑白片 + URL/DOM 噪声过滤）
.venv/bin/python -m src.pipeline.build_snapshot --mode incremental --brands auralee graphpaper ssstein --target 900

# 3. 严格色彩模式（额外跳过纯黑背景暗光秀场）
.venv/bin/python -m src.pipeline.build_snapshot --mode incremental --skip-dark-low-key --brands our_legacy

# 4. 一键刷新各 Shopify 官网价格带并回写 wiki/brands/{slug}.md
.venv/bin/python -m src.pipeline.fetch_prices --write

# 5. 海淘零售站可采性探测（只了解技术情况，不是采集授权：海淘站走联盟 feed，未获授权不爬），结果写 data/retail_probe.json，结论见 wiki/sources/retail-sites.md
.venv/bin/python -m src.pipeline.retail_probe            # 全部 30 站
.venv/bin/python -m src.pipeline.retail_probe --sites ssense end_clothing
```
