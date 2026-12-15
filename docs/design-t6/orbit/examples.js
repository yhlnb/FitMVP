// 静态演示，仅保留 fitcore.run_check(hydrate=True) 通过后 Catalog.cards 的展示字段。
const examples = {
  '061': {
    title: '复古工装 / 常春藤 · 城市周末 · 秋',
    source_page_url: 'https://www.aimeleondore.com/blogs/news',
    file: 'c49ce7c2f10cb1ec8ec31f948e9764c88c0cd04557c81ed730026249a545e498.webp',
    items: [
      {id: 'ITM-204', name: '落肩短款牛仔工装夹克，灯芯绒翻领，翻盖贴袋，衣长到胯'},
      {id: 'ITM-207', name: '高腰宽直筒牛仔裤，裤长盖鞋面'},
      {id: 'ITM-208', name: '鳄鱼压纹皮革便士乐福鞋'},
    ]
  },
  '064': {
    title: '复古工装 / 常春藤 · 城市周末 · 秋',
    source_page_url: 'https://www.drakes.com/blogs/news/the-winter-lookbook-26',
    file: 'd589bdc28bd265cb26cb6b65c54439c0e0daee372165490657e8e058d70cc292.webp',
    items: [
      {id: 'ITM-218', name: '直身帆布工装夹克，灯芯绒领，胸袋+下贴袋，衣长过胯'},
      {id: 'ITM-220', name: '原色直筒牛仔裤，卷边'},
      {id: 'ITM-221', name: '麂皮便士乐福鞋'},
    ]
  },
  '071': {
    title: '灰阶层叠 · 通勤办公 · 冬',
    source_page_url: 'https://ssstein.com/pages/26fw-runway-paris',
    file: 'e58b89883900db3306074261380d48ba6e1c620476930d6e4408fbb8547ed3bf.webp',
    items: [
      {id: 'ITM-249', name: '立领落肩长毛呢大衣，衣长到小腿'},
      {id: 'ITM-251', name: '打褶宽阔腿西裤'},
      {id: 'ITM-252', name: '麂皮便士乐福鞋'},
    ]
  },
  '062': {
    title: '极简同色 · 艺廊看展 · 秋',
    source_page_url: 'https://aton-tokyo.com/pages/2026-fw',
    file: 'a0803f98d3d3e07e10848a9f5bba15813d6c6726af8e34df7445f246fb8ac301.webp',
    items: [
      {id: 'ITM-210', name: '单扣宽松西装，落肩，衣长过臀，平驳领，翻盖袋'},
      {id: 'ITM-211', name: '过踝直筒长裙，侧开衩，前中缝线'},
      {id: 'ITM-212', name: '厚底系带麂皮德比鞋'},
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
  '061': '短夹克收在胯部，露出高腰裤的腰线。让裤脚轻轻盖住鞋面，深棕乐福鞋和灯芯绒领就能上下呼应。',
  '064': '换成驼色帆布夹克，保留直筒裤和乐福鞋。外套比上一套长，裤脚卷一折，露出一截白袜。',
  '062': '浅米灰西装盖过臀部，下接同色直筒长裙。让颜色一路延伸到脚踝，只在鞋面留一小块黑色。',
  '071': '用炭灰长大衣接住深灰阔腿裤。领口露一小截浅蓝衬衫，让深浅两层灰分开。'
};
