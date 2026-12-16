// 静态演示，购买信息来自 fitcore.run_check(hydrate=True) 通过后的 Catalog.cards。
// 本组样例的同套单品共享品牌页。category 取自 items_db/index.md，short 为展示短名，detail 为手工选定的局部视窗 [中心 x%, 中心 y%, 宽度%]。
const examples = {
  '061': {
    title: '复古工装 / 常春藤 · 城市周末 · 秋',
    purchase: {price_label: '价格待补', link_kind: 'look_page', link_label: '品牌页（同款待找）', product_url: 'https://www.aimeleondore.com/blogs/news'},
    source_page_url: 'https://www.aimeleondore.com/blogs/news',
    file: 'c49ce7c2f10cb1ec8ec31f948e9764c88c0cd04557c81ed730026249a545e498.webp',
    items: [
      {id: 'ITM-204', category: '外套', name: '落肩短款牛仔工装夹克，灯芯绒翻领，翻盖贴袋，衣长到胯', short: '牛仔工装夹克', detail: [47.6,35.5,52]},
      {id: 'ITM-207', category: '下装', name: '高腰宽直筒牛仔裤，裤长盖鞋面', short: '高腰直筒牛仔裤', detail: [50,59,50]},
      {id: 'ITM-208', category: '鞋履', name: '鳄鱼压纹皮革便士乐福鞋', short: '压纹便士乐福鞋', detail: [57.5,85,47]},
    ]
  },
  '064': {
    title: '复古工装 / 常春藤 · 城市周末 · 秋',
    purchase: {price_label: '价格待补', link_kind: 'look_page', link_label: '品牌页（同款待找）', product_url: 'https://www.drakes.com/blogs/news/the-winter-lookbook-26'},
    source_page_url: 'https://www.drakes.com/blogs/news/the-winter-lookbook-26',
    file: 'd589bdc28bd265cb26cb6b65c54439c0e0daee372165490657e8e058d70cc292.webp',
    items: [
      {id: 'ITM-218', category: '外套', name: '直身帆布工装夹克，灯芯绒领，胸袋+下贴袋，衣长过胯', short: '帆布工装夹克', detail: [53,35,44]},
      {id: 'ITM-220', category: '下装', name: '原色直筒牛仔裤，卷边', short: '卷边直筒牛仔裤', detail: [52,61,41]},
      {id: 'ITM-221', category: '鞋履', name: '麂皮便士乐福鞋', short: '麂皮便士乐福鞋', detail: [55,86,39]},
    ]
  },
  '071': {
    title: '灰阶层叠 · 通勤办公 · 冬',
    purchase: {price_label: '价格待补', link_kind: 'look_page', link_label: '品牌页（同款待找）', product_url: 'https://ssstein.com/pages/26fw-runway-paris'},
    source_page_url: 'https://ssstein.com/pages/26fw-runway-paris',
    file: 'e58b89883900db3306074261380d48ba6e1c620476930d6e4408fbb8547ed3bf.webp',
    items: [
      {id: 'ITM-249', category: '外套', name: '立领落肩长毛呢大衣，衣长到小腿', short: '落肩长毛呢大衣', detail: [50,35,53]},
      {id: 'ITM-251', category: '下装', name: '打褶宽阔腿西裤', short: '打褶阔腿西裤', detail: [50,63,45]},
      {id: 'ITM-252', category: '鞋履', name: '麂皮便士乐福鞋', short: '麂皮便士乐福鞋', detail: [49,88,31]},
    ]
  },
  '062': {
    title: '极简同色 · 艺廊看展 · 秋',
    purchase: {price_label: '价格待补', link_kind: 'look_page', link_label: '品牌页（同款待找）', product_url: 'https://aton-tokyo.com/pages/2026-fw'},
    source_page_url: 'https://aton-tokyo.com/pages/2026-fw',
    file: 'a0803f98d3d3e07e10848a9f5bba15813d6c6726af8e34df7445f246fb8ac301.webp',
    items: [
      {id: 'ITM-210', category: '外套', name: '单扣宽松西装，落肩，衣长过臀，平驳领，翻盖袋', short: '宽松单扣西装', detail: [48,35,49]},
      {id: 'ITM-211', category: '下装', name: '过踝直筒长裙，侧开衩，前中缝线', short: '直筒长裙', detail: [49,68,46]},
      {id: 'ITM-212', category: '鞋履', name: '厚底系带麂皮德比鞋', short: '厚底德比鞋', detail: [49,87,33]},
    ]
  },
};

// 这几组单品都只有出处图和品牌页。演示缺链接时仅移除字段，不补造商品数据。
const scenes = {
  weekend: {id:'061', title:'城市周末', subtitle:'复古工装', temp:'10–18℃'},
  gallery: {id:'062', title:'艺廊看展', subtitle:'同色搭配', temp:'15–22℃'},
  office: {id:'071', title:'通勤办公', subtitle:'灰阶叠穿', temp:'0–8℃'}
};
const notes = {
  '061': '夹克下摆刚好到胯，搭高腰裤显得腿更长。深棕乐福鞋呼应灯芯绒领，裤脚轻轻盖住鞋面就好。',
  '064': '早上只有 10℃，在驼色夹克里加件针织开衫。把深蓝牛仔裤卷起一折，露出一截白袜。',
  '062': '让西装下摆盖过臀部，直筒裙落到脚踝。从肩膀到裙摆是一整块浅色，走动时侧衩刚好能露出鞋面。',
  '071': '领口露一小截浅蓝衬衫，把炭灰大衣和深灰针织分开。裤脚盖住鞋面，走动时露出深棕色麂皮。'
};
