# 素材质检标准与受控词表（Curation Schema）

> 本标准用于 DATA 上游逐图质检，核心目标：**在数据离开 DATA 进入 FitMVP 之前，把所有无法做穿搭拆解的废图拦截掉**，同时把构图完整、光线清晰、版型可读的高价值 Look 标成 `approved` / `featured`。

## 一、`curation_status`（5 选 1）

| 状态值 | 含义 | 是否进入 FitMVP 供数池（`fitmvp_ready_looks`） |
|---|---|---|
| `unreviewed` | 新入库，尚未经过人工或 LLM 视觉质检 | ❌ 否 |
| `approved` | **可用穿搭图**：单人为主，主体清晰，至少可见上下装完整搭配关系（全身或大半身），可供 FitMVP 拆解入库 | ✅ 是 |
| `featured` | **精选标杆图**：满足 `approved` 全部条件，且全身完整（含鞋履）、光线自然无偏色、廓形/面料/层次极具代表性 | ✅ 是（优先推送） |
| `rejected` | **软废弃**：非穿搭图、局部特写、单品平铺、严重裁切、画质模糊或重复图；原图与 `sha256` 保留但不供数 | ❌ 否 |
| `archived` | 历史归档：素材本身无硬伤，但当前阶段暂不推给下游（如过季实验批次） | ❌ 否 |

## 二、`shot_type`（构图类型）

| 值 | 含义 | 通常对应质检结论 |
|---|---|---|
| `full_body` | 全身照（头到脚/鞋履完整） | 优先 `featured` / `approved` |
| `three_quarter` | 大半身照（头到膝下/小腿，上下装比例清晰但鞋出框） | 通常 `approved`（备注鞋子出框） |
| `half_body` | 半身照（仅到腰部/胯部，看不到下装版型） | 视情况 `rejected`（`heavy_crop`）或仅当上装清晰时低分 `approved` |
| `closeup_detail` | 面料/纽扣/鞋包局部特写 | 一律 `rejected`（`closeup_only`） |
| `flatlay_product` | 单品平铺/静物/挂拍/无上身模特 | 一律 `rejected`（`flatlay_product`） |
| `editorial_mood` | 风景、建筑、门店空镜、博客文章头图 | 一律 `rejected`（`blog_cover` 或 `non_outfit`） |
| `multi_person` | 多人合照/群像（难以锁定单一拆解对象） | 通常 `rejected`（`non_outfit`）；若某一人绝对居中清晰可特批 `approved` 并备注 |
| `collage` | 拼图/多宫格/截图 | 通常 `rejected`（`non_outfit`） |
| `unknown` | 未标注 | 仅用于 `unreviewed` |

## 三、`reject_reason`（`rejected` 时必填）

| 代码 | 含义 |
|---|---|
| `flatlay_product` | 单品平铺、静物或无模特商品图 |
| `blog_cover` | 品牌博客封面、活动海报、店铺空镜 |
| `closeup_only` | 仅局部特写（领口/袖口/鞋/包），无法拆解整套穿搭 |
| `heavy_crop` | 裁切过重（半身以上缺失、下装或关键外套看不清） |
| `low_visibility` | 严重暗光、逆光剪影、过曝、运动模糊或大面积遮挡 |
| `duplicate_visual` | 与库内已有某张图高度雷同（同套同角度微调） |
| `non_outfit` | 其他非穿搭类图片（群像杂乱、拼图、纯文字图等） |
| `text_overlay` | 画面有大面积文字/Logo/排版遮挡服装主体 |
| `watermark` | 含明显第三方水印 |
| `unwearable_runway` | 极端概念秀场造型，无日常穿搭参考价值 |
| `other` | 其他原因（必须在 `curation_notes` 中写明） |

## 四、`quality_score`（可选，1–5 分）

- **5 分**：`featured` 级别。正面或自然 3/4 侧面全身、鞋包完整、自然光色彩真实、廓形与面料质感一眼可辨。
- **4 分**：高质量 `approved`。全身或大半身、细节清楚，仅有极轻微背景/姿态干扰。
- **3 分**：合格 `approved`。可拆解核心单品与配色，但存在小缺陷（如鞋子出框、轻度偏色或轻微遮挡）。
- **2 分**：勉强可用（边缘样本），仅在品牌稀缺时保留。
- **1 分**：极差，通常应直接 `rejected`。

## 五、`curation_notes` 写作规范

- 只写**一句话客观视觉事实**，为下游 FitMVP 拆图提供预处理提示。
- ✅ 推荐写法：`正面全身、自然光、灰大衣+白针织+直筒西裤，鞋履完整`、`大半身、鞋子出框、光线偏暖`、`仅皮革托特包特写`
- ❌ 禁止写法：`高级感拉满`、`非常百搭`、`很有氛围感`

## 六、逐图客观视觉字段（Curation Schema v2）

> v2 新增 5 个字段，**只记看图可得的客观事实**，不做风格 / 场景 / 人群等导购判断（那些归 FitMVP）。
> `approved` / `featured` 必须全部填写，`curate --batch-json` 门禁（`eval-check`）会拦截缺填；`rejected` / `archived` 可留空。
> 2026-12-09 之前已审的可用图暂缺这些字段，`lint` 会报 `ready_missing_v2_fields`，需看图回填。

### 6.1 `source_context`（来源语境，5 选 1）

| 值 | 含义 | 对下游的意义 |
|---|---|---|
| `runway` | 秀场走秀图 | 造型偏概念，留意 `unwearable_runway` |
| `lookbook` | 品牌当季 Lookbook / 棚拍整套造型 | 整套搭配参考价值最高 |
| `campaign` | 广告大片、editorial、户外叙事图 | 光线与滤镜常有风格化处理，留意 `color_cast` |
| `pdp_on_model` | 电商商品详情页的模特上身图 | 通常突出一件单品，更适合喂 `items_db` |
| `unknown` | 未判断 | 仅用于 `unreviewed` |

判据优先看来源页（`source_page_url` / `collection`）：商品页 URL（`/products/`、`/collections/{品类}`）→ `pdp_on_model`；季度 lookbook 页 → `lookbook`；runway 页 → `runway`；拿不准时看画面（纯色棚拍逐套编号 vs 户外叙事）。

### 6.2 `view_angle`（人物朝向，5 选 1）

| 值 | 含义 |
|---|---|
| `front` | 正面，门襟、领口、腰线可见 |
| `three_quarter` | 3/4 侧身，正面结构大部分可见 |
| `side` | 正侧面，主要看廓形与长度 |
| `back` | 背面为主，正面结构不可见（下游拆图会大量出现“待人工确认”） |
| `unknown` | 未判断 |

### 6.3 `visible_categories`（可见品类，多选列表）

只标“画面里能看清的”品类，不描述款式。英文代码与 FitMVP `items_db` 品类一一对应：

| 代码 | FitMVP 品类 | 判定 |
|---|---|---|
| `outerwear` | 外套 | 大衣、夹克、西装外套、开衫外穿等最外层 |
| `top` | 内搭 | 衬衫、针织、T 恤等（被外套完全遮住则不标） |
| `bottom` | 下装 | 裤、裙 |
| `footwear` | 鞋履 | 鞋子完整或大部分入镜 |
| `bag_accessory` | 包袋配饰 | 包、围巾、帽子、腰带等可辨认配饰 |

一致性规则（门禁强制）：
- 可用图须同时可见上装（`top` 或 `outerwear`）与 `bottom`，否则 `ready_missing_top_or_bottom`。
- `shot_type = full_body` 时必须含 `footwear`，否则 `full_body_missing_footwear`。

### 6.4 `color_cast` + `color_reliable`（颜色可信度）

`color_cast`（6 选 1）：`none`（色彩自然）/ `warm`（偏暖）/ `cool`（偏冷）/ `bw`（黑白片）/ `heavy_filter`（重滤镜、强色调分级）/ `unknown`。

`color_reliable`（true / false）：衣服颜色能否用于 FitMVP `schema/colors.md` 的色系精确匹配。
- `bw`、`heavy_filter` → 必须为 `false`（填 `true` 触发 `color_cast_reliable_conflict`；不填时自动置 `false`）。
- `warm` / `cool` → 看偏色程度：仍能分清驼色与棕色、藏青与黑色时为 `true`，否则 `false`。
- 暗光导致深色层次分不清（如 E-VIS-06 场景）→ `false`，并在 `curation_notes` 写明。

### 6.5 批量 JSON 示例

```json
{
  "id": "auralee-aw26-001",
  "curation_status": "approved",
  "shot_type": "full_body",
  "quality_score": 4,
  "source_context": "lookbook",
  "view_angle": "front",
  "visible_categories": ["outerwear", "top", "bottom", "footwear"],
  "color_cast": "none",
  "color_reliable": true,
  "curation_notes": "正面全身棚拍、自然光，灰粗呢大衣+白针织+直筒西裤，鞋履完整"
}
```

单张 CLI：`curate --ids <id> --source-context lookbook --view-angle front --visible outerwear top bottom footwear --color-cast none --color-reliable true`。

## 七、品牌规律（`wiki/brands/{slug}.md` 的「品牌规律」区块）

> 目的：沉淀**看过足够多张图后才成立**的品牌级客观规律，给 FitMVP 拆图与导购当先验（例如图上看不清面料时的候选、尺码建议、平替比价）。
> 它**不是**品牌宣传口径，也**不替代**逐图看图：逐图字段永远以该图为准，品牌规律只用来缩小候选或触发“待人工确认”。

### 7.1 五个固定小节

| 小节 | 写什么 | 证据来源 |
|---|---|---|
| 版型与尺码 | 肩线（落肩 / 正肩）、衣长、裤型、整体放量；官方尺码表相对常规的偏差 | 库内 Look ID；官网尺码表 URL |
| 常用面料 | 反复出现的面料与成分（精纺羊毛、粗花呢、牛津布、做旧棉…）及厚薄倾向 | 库内 Look ID；官网商品成分 URL |
| 色板 | 该品牌 / 该季反复出现的颜色，用 FitMVP `schema/colors.md` 的色系名表述 | 库内 Look ID（`color_reliable=true` 的图） |
| 价格带 | 主力品类的官网价格区间与币种，注明抓取日期 | 官网商品页 URL |
| 拍摄惯例 | 秀场 / 棚拍 / 户外、常见光线与滤镜、模特身高（官网注明时） | 库内 Look ID；官网模特信息 URL |

### 7.2 写法

- 每条规律一行，以 `- ` 开头，末尾附证据：`｜证据：auralee-2025-034, auralee-2025-043` 或 `｜来源：https://…（2026-12 抓取）`。
- 看图归纳的规律至少附 **2 张本品牌库内图**；单张图只说明那一张，不构成规律。
- 未梳理的小节保留 `_待梳理_`。
- ✅ `- 西装外套普遍落肩、肩线落到上臂，裤型直筒宽松到脚面｜证据：auralee-2025-042, auralee-2025-043`
- ❌ `- 极简克制，高级感拉满`（无具体廓形、无证据）

### 7.3 何时回填与校验

- **每审完一个品牌的一批图**，顺手把本批确认到的规律补进对应小节（附刚审过的图 ID）。
- `lint` 会检查：缺小节（`brand_trait_section_missing`）、条目无证据（`brand_trait_no_evidence`）、证据图不存在或不属于本品牌（`brand_trait_bad_evidence`）、命中禁用空词（`brand_trait_fluff`）。
- 审美解读（某种廓形适合什么身材、品牌之间如何互为平替）属于导购判断，写在 FitMVP 侧，不写进 DATA。
