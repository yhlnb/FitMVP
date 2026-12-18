# 海淘零售站可采性探测（FitMVP #36）

> 探测日期：2026-12-18 至 2026-12-19。命令：`.venv/bin/python -m src.pipeline.retail_probe`，原始结果在 `data/retail_probe.json`。
> 站点清单来自 `../../../docs/design-v7-web-product.md` 第五节（29 个）。本页只记客观探测事实与可采性排序；首批站点由用户拍板。

## 一、探测方法

每站最多发约 10 个请求，同一主机间隔 2 秒，用 DATA 采集程序同一个 UA（`PersonalLookbookArchiveBot/1.0`），不伪装浏览器，被拦就记下，不重试、不绕过：

1. `robots.txt`：能否读到、列出的 sitemap、对本 UA 和 `*` 是否整站禁止、`Crawl-delay`。首页跳到其他域名时，按跳转后的域名重新读。
2. 首页：HTTP 状态、挑战页标记、响应头和 Cookie 里的反爬厂商指纹（Cloudflare、Akamai、DataDome、PerimeterX、Incapsula、Kasada、Forter）。
3. sitemap：先读一个商品 sitemap，再读一个品牌/设计师 sitemap，最多 5 个，单个文件截断在 6 MB。
4. 商品页：从 sitemap 里均匀抽 3 个商品 URL（sitemap 拿不到时退到首页链接），逐个确认 robots 允许后抓取，看静态 HTML 里有没有价格、币种、标题、主图，以及是从哪条路径解析出来的（JSON-LD `Product` / `product:price` meta / microdata）。
5. 与现有库的品牌重合：在拿到的 sitemap URL 和首页文本里，按词边界匹配 `src/config.py` `BRAND_SPECS` 的 21 个品牌。**这是下限**：没读到的 sitemap 分片里还可能有。

**可采性分（0–5）**：robots 可读且允许商品页 +1，首页没被拦 +1，商品页能打开 +1，静态 HTML 里有价格 +1，抽样的商品页都由同一路径解析出价格（结构稳定）+1。

## 二、逐站结果

| 站点 | 类别 | 分 | robots | 首页 | 反爬指纹 | 商品页 | 价格在 HTML | 解析路径 | 币种 | 库内品牌重合（下限） |
|---|---|---|---|---|---|---|---|---|---|---|
| SSENSE | 平台 | 5 | 200 | 通 | Cloudflare | 3/3 | 3/3 | JSON-LD | USD | 12：Auralee、Drake's、Jil Sander、Lemaire、mfpen、Noah、Our Legacy、Prada、Ralph Lauren、Studio Nicholson、Sunflower、YOKE |
| Mytheresa | 平台 | 3 | 200 | 通 | Akamai | 3/3 | 0/3 | — | — | 9：Auralee、Jil Sander、Lemaire、Noah、Our Legacy、Prada、Ralph Lauren、Studio Nicholson、Sunflower |
| Net-a-Porter | 平台 | 0 | 403 | 403 | — | — | — | — | — | — |
| Mr Porter | 平台 | 0 | 403 | 403 | — | — | — | — | — | — |
| LuisaViaRoma | 平台 | 0 | 200 | 403 | Cloudflare | — | — | — | — | — |
| Cettire | 平台 | 0 | 200 | 403 | DataDome、Forter | — | — | — | — | — |
| FWRD | 平台 | 0 | 超时 | 超时 / 断连 | — | — | — | — | — | — |
| Moda Operandi | 平台 | 5 | 200 | 通 | — | 3/3 | 3/3 | JSON-LD | USD | 4：Noah、Prada、Ralph Lauren、YOKE |
| 24S | 平台 | 0 | 403 | 403 | Akamai | — | — | — | — | — |
| HBX | 平台 | 5 | 200 | 通 | — | 3/3 | 3/3 | microdata | 页面未标 | 7：Jil Sander、Lemaire、Noah、Our Legacy、Prada、Sunflower、YOKE |
| END. Clothing | 买手店 | 5 | 200 | 通 | Cloudflare | 3/3 | 3/3 | JSON-LD | GBP | 6：Auralee、Drake's、Jil Sander、Our Legacy、Prada、Studio Nicholson |
| Antonioli | 买手店 | 5 | 200 | 通（跳到 antonioli.eu） | Cloudflare | 3/3 | 3/3 | JSON-LD | EUR | 7：Jil Sander、Lemaire、Our Legacy、Prada、Ralph Lauren、Studio Nicholson、Sunflower |
| TheDoubleF | 买手店 | 5 | 200 | 通 | Cloudflare | 3/3 | 3/3 | JSON-LD | USD | 5：Auralee、Lemaire、Our Legacy、Ralph Lauren、Séfr |
| LN-CC | 买手店 | 5 | 200 | 通 | Cloudflare | 1/1 | 1/1 | JSON-LD | USD | 9：Jil Sander、Lemaire、Margaret Howell、mfpen、Noah、Our Legacy、Prada、ssstein、Studio Nicholson |
| Slam Jam | 买手店 | 5 | 200 | 通 | Cloudflare | 3/3 | 3/3 | JSON-LD | EUR | 4：Jil Sander、Noah、Our Legacy、Prada |
| Dover Street Market | 买手店 | 5 | 200 | 通 | Cloudflare | 3/3 | 3/3 | JSON-LD | GBP | 5：Auralee、Lemaire、mfpen、Our Legacy、Prada |
| Lane Crawford | 买手店 | 5 | 200 | 通 | — | 3/3 | 3/3 | meta | HKD | 5：Lemaire、Prada、Ralph Lauren、Sunflower、YOKE |
| Selfridges | 百货 | 5 | 200 | 通 | Cloudflare | 3/3 | 3/3 | JSON-LD | USD | 2：Prada、Ralph Lauren |
| Harrods | 百货 | 0 | 403 | 403 | Akamai | — | — | — | — | — |
| Saks Fifth Avenue | 百货 | 0 | 403 | 403 | DataDome | — | — | — | — | — |
| Neiman Marcus | 百货 | 0 | 403 | 403 | DataDome | — | — | — | — | — |
| Nordstrom | 百货 | 3 | 200 | 通 | — | 3/3 | 0/3 | — | — | 10：ATON、Drake's、Jil Sander、Lemaire、Noah、Our Legacy、Prada、Ralph Lauren、Sunflower、YOKE |
| Bergdorf Goodman | 百货 | 0 | 403 | 403 | DataDome | — | — | — | — | — |
| Bloomingdale's | 百货 | 0 | 403 | 403 | — | — | — | — | — | — |
| YOOX | 折扣 | 0 | 连接失败 | 403 | Akamai | — | — | — | — | — |
| The Outnet | 折扣 | 5 | 200 | 通 | Cloudflare | 3/3 | 3/3 | JSON-LD | USD | 1：Jil Sander |
| Shopbop | 折扣 | 5 | 200 | 通 | — | 3/3 | 3/3 | JSON-LD | USD | 8：Jil Sander、Lemaire、Noah、Our Legacy、Prada、Ralph Lauren、Sunflower、YOKE |
| Gilt | 折扣 | 0 | 403 | 403 | DataDome | — | — | — | — | 1：Prada（来自 sitemap） |
| Saks OFF 5TH | 折扣 | 1 | 200 | 通 | — | 未取样 | — | — | — | — |

### 逐站备注

- **403 的 12 个站**（Net-a-Porter、Mr Porter、LuisaViaRoma、Cettire、24S、Harrods、Saks、Neiman Marcus、Bergdorf、Bloomingdale's、YOOX、Gilt）：首页直接拒绝本 UA，多数连 `robots.txt` 也 403。按 DATA 规矩不绕过，**本地爬取路线不可行**，只能走联盟 feed。
- **FWRD**：两轮都在读 `robots.txt` 和首页时超时或断连，没拿到任何事实，当作不可采。
- **Mytheresa、Nordstrom**：商品页能打开，但静态 HTML 里没有价格。Mytheresa 的商品页约 10 KB，是 JS 外壳；Nordstrom 的商品页约 256 KB，但没有 JSON-LD 和价格字段。价格要靠浏览器渲染才有，现有采集程序拿不到。
- **Saks OFF 5TH**：`sitemap.xml` 能读，但里面没有 `<loc>`，首页也没有可识别的商品链接，没取到商品页。
- **LN-CC**：sitemap 只有分类页，商品样本是从首页链接拿的，只抽到 1 个。采集时要从分类页翻商品，比直接读商品 sitemap 慢。
- **Selfridges**：商品样本来自首页链接（sitemap 分片里没抽到商品 URL）。抽到的样本是珠宝和女装，库内品牌重合只有 2 个，和现有库的方向偏离大。
- **HBX**：价格用 microdata 标记，页面没标币种，采集时要按站点固定币种处理。
- **Lane Crawford**：价格在 `product:price` meta 里，币种是港币；抽到的样本里有美妆和腕表，品类混杂。
- **The Outnet**：页面能采，但品牌重合只有 Jil Sander，和现有库的方向不合。

## 三、可采性 × 审美契合度排序

审美契合度用「库内品牌重合数（下限）」衡量，再看品类构成：现有库以日系、北欧系的安静男装为主（Auralee、Lemaire、Our Legacy、Studio Nicholson、mfpen、YOKE 等）。

| 排名 | 站点 | 可采性 | 库内品牌重合 | 说明 |
|---|---|---|---|---|
| 1 | SSENSE | 5 | 12 | 重合最多，商品 sitemap 完整，JSON-LD 价格稳定，USD |
| 2 | LN-CC | 5 | 9 | 重合多，独有 Margaret Howell、ssstein；商品 sitemap 缺，要从分类页翻 |
| 3 | Antonioli | 5 | 7 | Shopify，商品 sitemap 完整，EUR |
| 4 | HBX | 5 | 7 | 商品 sitemap 1 万+ 条；价格无币种标注 |
| 5 | END. Clothing | 5 | 6 | 男装强，有 Auralee、Studio Nicholson，GBP |
| 6 | Shopbop | 5 | 8 | 重合多，但偏女装当代品牌 |
| 7 | Dover Street Market | 5 | 5 | Shopify，GBP；样本里香水、配饰多 |
| 8 | TheDoubleF | 5 | 5 | 有 Auralee、Séfr，USD |
| 9 | Lane Crawford | 5 | 5 | HKD，品类混杂 |
| 10 | Moda Operandi | 5 | 4 | 偏女装高定和家居 |
| 11 | Slam Jam | 5 | 4 | 偏街头 |
| 12 | Selfridges | 5 | 2 | 方向偏离 |
| 13 | The Outnet | 5 | 1 | 方向偏离 |
| — | Mytheresa、Nordstrom | 3 | 9 / 10 | 契合度高，但价格要 JS 渲染才有，现有程序拿不到 |
| — | 其余 14 个 | 0–1 | — | 403、超时，或没取到商品页 |

**推荐首批（5 个）**：SSENSE、LN-CC、Antonioli、HBX、END. Clothing。
- 五家合计覆盖库内 21 个品牌中的 14 个（没覆盖到的：Aimé Leon Dore、ATON、COMOLI、Graphpaper、J.Press 两条线、Séfr，多是日本本土或品牌直营为主），全部是静态 HTML 带价格，用现有 `PoliteHttpClient` 就能采，不用浏览器渲染。
- 币种分散（USD / EUR / GBP，HBX 未标），入库时要统一换算口径。这件事放到 v0.3 定。
- 备选：Dover Street Market、TheDoubleF（同样能采，重合 5 个）。

## 四、联盟计划（供用户决定是否申请 feed）

> 设计稿已定「先本地爬取，暂不申请」。下表只列公开信息；来源大多是第三方目录，说法互相矛盾的标「待核实」，申请时以各站官方页面为准，由用户本人操作。

| 站点 | 联盟计划 | 网络 | 依据 |
|---|---|---|---|
| SSENSE | 有 | 待核实（官方页让发邮件 affiliates@ssense.com；第三方目录有 Rakuten、Skimlinks、CJ 等不同说法） | 官方 affiliates 页 |
| Mytheresa | 有 | CJ Affiliate、Rakuten；达人走 LTK、ShopMy | 官方 affiliate 页 |
| Mr Porter / Net-a-Porter / The Outnet | 有 | Mr Porter 条款签在 Partnerize；Net-a-Porter、The Outnet 待核实 | 官方条款 PDF、官方 affiliates 页 |
| LuisaViaRoma | 有 | CJ Affiliate；达人走 Klarna、LTK、ShopMy | 官方 affiliate 页 |
| END. Clothing | 有 | Impact（分英国和其他地区两个计划） | 官方 affiliate 页 |
| FWRD | 有 | 待核实（官方页写 6% 佣金，没写网络） | 官方 Affiliate 页 |
| Bloomingdale's | 有 | Rakuten Advertising | 第三方目录、Rakuten 案例 |
| Harrods | 有 | Rakuten Advertising（待核实） | 第三方目录 |
| YOOX | 有 | 待核实（第三方说 Rakuten、Partnerize、Awin） | 第三方目录 |
| Cettire | 有 | 待核实（FlexOffers 有收录） | 第三方目录 |
| 其余（HBX、Antonioli、TheDoubleF、LN-CC、Slam Jam、DSM、Lane Crawford、Selfridges、Saks、Neiman Marcus、Nordstrom、Bergdorf、Moda Operandi、24S、Shopbop、Gilt、Saks OFF 5TH） | 未查到 | 待核实 | — |

注意：403 的站如果以后要用，联盟 feed 是唯一合规路线。其中有公开计划的是 Net-a-Porter、Mr Porter、YOOX、Harrods、Bloomingdale's、Cettire、LuisaViaRoma。

## 五、复跑

```bash
cd DATA
.venv/bin/python -m src.pipeline.retail_probe --list                 # 列出 29 个站点 slug
.venv/bin/python -m src.pipeline.retail_probe --sites ssense ln_cc   # 只复跑指定站，结果合并进 data/retail_probe.json
```

站点的反爬策略会变。首批采集前一周内要复跑一次。
