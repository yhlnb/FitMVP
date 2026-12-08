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
