# 海淘零售站可采性探测（FitMVP #36）

> 探测日期：2026-12-18 至 2026-12-19。命令：`.venv/bin/python -m src.pipeline.retail_probe`，原始结果在 `data/retail_probe.json`。
> 站点清单来自 `../../../docs/design-v7-web-product.md` 第五节（29 个），另加用户 2026-12-19 追加的 Farfetch（发发奇），共 30 个。本页只记客观探测事实与可采性排序；首批站点已由用户选定，见第三节。

## 一、探测方法

每站最多发约 11 个请求，同一主机间隔 2 秒，用 DATA 采集程序同一个 UA（`PersonalLookbookArchiveBot/1.0`），不伪装浏览器，被拦就记下，不重试、不绕过：

1. `robots.txt`：能否读到、列出的 sitemap、对本 UA 和 `*` 是否整站禁止、`Crawl-delay`。首页跳到其他域名时，按跳转后的域名重新读。
2. 首页：HTTP 状态、挑战页标记、响应头和 Cookie 里的反爬厂商指纹（Cloudflare、Akamai、DataDome、PerimeterX、Incapsula、Kasada、Forter）。
3. sitemap：先读一个商品 sitemap，再读一个品牌/设计师 sitemap，最多 5 个，单个文件截断在 6 MB。
4. 商品页：从 sitemap 里均匀抽 3 个商品 URL（sitemap 拿不到时退到首页链接），逐个确认 robots 允许后抓取，看静态 HTML 里有没有价格、币种、标题、主图，以及是从哪条路径解析出来的（JSON-LD `Product` / `product:price` meta / microdata）。
5. 与现有库的品牌重合：在拿到的 sitemap URL、首页站内链接和商品页品牌字段里，匹配 `src/config.py` `BRAND_SPECS` 的 21 个品牌。
   - 多数品牌名按整词匹配。YOKE、Sunflower、Noah、ATON、Drake's 同时是普通词或别家的商品名，必须单独占一段路径（如 `/designers/yoke`）才算；其余命中记在 `library_brands_unconfirmed`，不计数。
   - 这个数只说明站点有该品牌的页面或链接，**不代表现在有货**；没读到的 sitemap 分片里可能还有，所以会漏。Prada 的命中有一部分是眼镜线。

**可采性分（0–5）**：robots 可读且允许商品页 +1，首页没被拦 +1，商品页能打开 +1，静态 HTML 里有价格 +1，抽样的商品页都由同一路径解析出价格（结构稳定）+1。

## 二、逐站结果

| 站点 | 类别 | 分 | robots | 首页 | 反爬指纹 | 商品页 | 价格在 HTML | 解析路径 | 币种 | 库内品牌重合 |
|---|---|---|---|---|---|---|---|---|---|---|
| SSENSE | 平台 | 5 | 200 | 通 | Cloudflare | 3/3 | 3/3 | JSON-LD | CAD / USD | 12：Auralee、Drake's、Jil Sander、Lemaire、mfpen、Noah、Our Legacy、Prada、Ralph Lauren、Studio Nicholson、Sunflower、YOKE |
| Mytheresa | 平台 | 3 | 200 | 通 | Akamai | 3/3 | 0/3 | — | — | 7：Auralee、Jil Sander、Lemaire、Our Legacy、Prada、Ralph Lauren、Studio Nicholson |
| Net-a-Porter | 平台 | 0 | 403 | 403 | — | 未取样 | — | — | — | — |
| Mr Porter | 平台 | 0 | 403 | 403 | — | 未取样 | — | — | — | — |
| LuisaViaRoma | 平台 | 0 | 200 | 403 | Cloudflare | 未取样 | — | — | — | — |
| Cettire | 平台 | 0 | 200 | 403 | DataDome、Forter | 未取样 | — | — | — | — |
| FWRD | 平台 | 0 | 超时 / 断连 | 超时 / 断连 | — | 未取样 | — | — | — | — |
| Moda Operandi | 平台 | 5 | 200 | 通 | — | 3/3 | 3/3 | JSON-LD | USD | 1：Prada |
| 24S | 平台 | 0 | 403 | 403 | Akamai | 未取样 | — | — | — | — |
| HBX | 平台 | 4 | 200 | 通 | — | 3/3 | 3/3 | JSON-LD + microdata | USD / 未标 | 5：Jil Sander、Lemaire、Our Legacy、Prada、YOKE |
| Farfetch | 平台 | 1 | 200 | 403 | Akamai | 0/3 | 0/3 | — | — | 18：Aimé Leon Dore、ATON、Auralee、COMOLI、Drake's、J.Press、Jil Sander、Lemaire、Margaret Howell、mfpen、Noah、Our Legacy、Prada、Ralph Lauren、Séfr、ssstein、Studio Nicholson、Sunflower |
| END. Clothing | 买手店 | 5 | 200 | 通 | Cloudflare | 3/3 | 3/3 | JSON-LD | GBP | 8：Auralee、Drake's、Jil Sander、mfpen、Our Legacy、Prada、Ralph Lauren、Studio Nicholson |
| Antonioli | 买手店 | 5 | 200 | 通（跳到 antonioli.eu） | Cloudflare | 3/3 | 3/3 | JSON-LD | EUR | 7：Jil Sander、Lemaire、Our Legacy、Prada、Ralph Lauren、Studio Nicholson、Sunflower |
| TheDoubleF | 买手店 | 5 | 200 | 通 | Cloudflare | 3/3 | 3/3 | JSON-LD | USD | 8：Auralee、Jil Sander、Lemaire、Our Legacy、Prada、Ralph Lauren、Séfr、Studio Nicholson |
| LN-CC | 买手店 | 5 | 200 | 通 | Cloudflare | 1/1 | 1/1 | JSON-LD | USD | 9：Jil Sander、Lemaire、Margaret Howell、mfpen、Noah、Our Legacy、Prada、ssstein、Studio Nicholson |
| Slam Jam | 买手店 | 5 | 200 | 通（跳到 slamjam.com） | Cloudflare | 3/3 | 3/3 | JSON-LD | EUR | 7：Auralee、Jil Sander、mfpen、Noah、Our Legacy、Prada、Ralph Lauren |
| Dover Street Market | 买手店 | 5 | 200 | 通 | Cloudflare | 3/3 | 3/3 | JSON-LD | GBP | 5：Auralee、Lemaire、mfpen、Our Legacy、Prada |
| Lane Crawford | 买手店 | 5 | 200 | 通 | — | 3/3 | 3/3 | meta | HKD | 4：Drake's、Lemaire、Prada、Ralph Lauren |
| Selfridges | 百货 | 5 | 200 | 通 | Cloudflare | 3/3 | 3/3 | JSON-LD | USD | 2：Prada、Ralph Lauren |
| Harrods | 百货 | 0 | 403 | 403 | Akamai | 未取样 | — | — | — | — |
| Saks Fifth Avenue | 百货 | 0 | 403 | 403 | DataDome | 未取样 | — | — | — | — |
| Neiman Marcus | 百货 | 0 | 403 | 403 | DataDome | 未取样 | — | — | — | — |
| Nordstrom | 百货 | 3 | 200 | 通 | — | 3/3 | 0/3 | — | — | 7：Drake's、Jil Sander、Lemaire、Noah、Our Legacy、Prada、Ralph Lauren |
| Bergdorf Goodman | 百货 | 0 | 403 | 403 | DataDome | 未取样 | — | — | — | — |
| Bloomingdale's | 百货 | 0 | 403 | 403 | — | 未取样 | — | — | — | — |
| YOOX | 折扣 | 0 | 403 | 403 | Akamai | 未取样 | — | — | — | — |
| The Outnet | 折扣 | 5 | 200 | 通（跳到 theoutnet.com） | Cloudflare | 3/3 | 3/3 | JSON-LD | USD | 1：Jil Sander |
| Shopbop | 折扣 | 5 | 200 | 通 | — | 3/3 | 3/3 | JSON-LD | USD | 5：Jil Sander、Lemaire、Our Legacy、Prada、Ralph Lauren |
| Gilt | 折扣 | 0 | 403 | 403 | DataDome | 未取样 | — | — | — | 1：Prada |
| Saks OFF 5TH | 折扣 | 1 | 200 | 通 | — | 未取样 | — | — | — | — |

### 逐站备注

- **首页 403 的 13 个站**（Net-a-Porter、Mr Porter、LuisaViaRoma、Cettire、24S、Farfetch、Harrods、Saks、Neiman Marcus、Bergdorf、Bloomingdale's、YOOX、Gilt）：拒绝了本采集程序的访问，多数连 `robots.txt` 也 403。没做对照测试，分不清是因为 UA、不执行 JS 还是出口 IP。按 DATA 规矩不绕过，现有的本地爬取路线用不了。
- **Farfetch**：`robots.txt` 没有整站禁止，商品和品牌 sitemap 都开放（每个商品分片 5 万条链接），但首页和抽到的 3 个商品页全部 403，拿不到价格。库内品牌重合 18 个，是 30 个站里最多的；没找到的是 Graphpaper、YOKE、J.Press Originals。
- **FWRD**：每次都在读 `robots.txt` 和首页时超时或断连，没拿到任何事实，当作不可采。
- **Mytheresa、Nordstrom**：商品页能打开，但静态 HTML 里没有价格。Mytheresa 的商品页约 10 KB，是 JS 外壳；Nordstrom 的商品页约 256 KB，但没有 JSON-LD 和价格字段。价格要靠浏览器渲染才有，现有采集程序拿不到。
- **Saks OFF 5TH**：`sitemap.xml` 能读，但里面没有 `<loc>`，首页也没有可识别的商品链接，没取到商品页。
- **LN-CC**：sitemap 只有分类页，商品样本是从首页链接拿的，只抽到 1 个。采集时要从分类页翻商品，比直接读商品 sitemap 慢。
- **Selfridges**：商品样本来自首页链接（sitemap 分片里没抽到商品 URL）。抽到的样本是珠宝和女装，库内品牌重合只有 2 个，和现有库的方向偏离大。
- **HBX**：取价路径不统一，有的商品页是 JSON-LD（标 USD），有的是 microdata（没标币种），所以没拿到「结构稳定」那 1 分。采集时两条路径都要支持。
- **SSENSE**：币种跟着链接里的地区走，`/en-us/` 是 USD，`/en-ca/` 是 CAD。采集时要固定用一个地区。
- **TheDoubleF**：品牌名写在分类链接里（如 `/collections/man-auralee`），按品牌采集很直接。
- **Lane Crawford**：价格在 `product:price` meta 里，币种是港币；抽到的样本里有美妆和腕表，品类混杂。
- **The Outnet**：页面能采，但品牌重合只有 Jil Sander，和现有库的方向不合。

## 三、可采性 × 审美契合度排序

审美契合度用「库内品牌重合数」衡量，再看品类构成：现有库以日系、北欧系的安静男装为主（Auralee、Lemaire、Our Legacy、Studio Nicholson、mfpen、YOKE 等）。

| 排名 | 站点 | 可采性 | 库内品牌重合 | 说明 |
|---|---|---|---|---|
| 1 | SSENSE | 5 | 12 | 可采的站里重合最多，商品 sitemap 完整；币种按地区变，要固定地区 |
| 2 | LN-CC | 5 | 9 | 有 Margaret Howell、ssstein；商品 sitemap 缺，要从分类页翻，且只抽到 1 个商品页 |
| 3 | END. Clothing | 5 | 8 | 有 Auralee、Studio Nicholson、mfpen、Drake's，GBP |
| 4 | TheDoubleF | 5 | 8 | 有 Auralee，可采的站里只有它有 Séfr，USD |
| 5 | Antonioli | 5 | 7 | Shopify，商品 sitemap 完整，EUR |
| 6 | Slam Jam | 5 | 7 | 有 Auralee、mfpen，EUR；整体偏街头 |
| 7 | Dover Street Market | 5 | 5 | Shopify，GBP；样本里香水、配饰多 |
| 8 | Shopbop | 5 | 5 | 偏女装当代品牌 |
| 9 | HBX | 4 | 5 | 商品 sitemap 1 万+ 条；取价路径不统一 |
| 10 | Lane Crawford | 5 | 4 | HKD，品类混杂 |
| 11 | Selfridges | 5 | 2 | 方向偏离 |
| 12 | Moda Operandi | 5 | 1 | 偏女装高定和家居 |
| 13 | The Outnet | 5 | 1 | 方向偏离 |
| — | Mytheresa、Nordstrom | 3 | 7 / 7 | 契合度高，但静态 HTML 里没有价格，现有程序拿不到 |
| — | Farfetch | 1 | 18 | 契合度最高，但首页和商品页 403 |
| — | 其余 14 个 | 0–1 | — | 403、超时，或没取到商品页 |

**首批站点（用户 2026-12-19 选定，5 个）**：SSENSE、LN-CC、END. Clothing、TheDoubleF、Antonioli。
- 五家合计覆盖库内 21 个品牌中的 15 个。没覆盖到的是 Aimé Leon Dore、ATON、COMOLI、Graphpaper、J.Press、J.Press Originals；其中 Aimé Leon Dore、ATON、COMOLI、J.Press 在 Farfetch 有品牌页。
- 币种分散（USD / EUR / GBP），入库时要统一换算口径。这件事放到 v0.3 定。
- 备选：Slam Jam、Dover Street Market、HBX。
- **更正**：本页初版推荐的是 HBX 而不是 TheDoubleF。初版的品牌匹配会把 `cotton-yoke-shirt` 这类商品名算成品牌，又漏读了 Shopify 站的品牌分类页；修正后 HBX 重合从 7 降到 5，TheDoubleF 从 5 升到 8。
- **数据来源**：探测只说明技术上能读到，不代表允许采集。读过条款后，路线改为联盟 feed 优先、未获授权不爬，见第四节。

## 四、服务条款与数据路线（2026-12-19）

**路线：联盟 feed 优先，未获授权不爬。** 设计依据见 `../../../docs/design-v7-web-product.md` 第五节。下表是对条款原文的阅读摘要，不是法律意见；条款会变，申请前要重读。

| 站点 | 自动采集 | 复制、展示商品图 | 放链接 | 原文 |
|---|---|---|---|---|
| SSENSE（首批） | 明文禁止（robots、抓取、数据挖掘） | 商业用途须书面许可 | 商业用途须书面许可 | [条款](https://www.ssense.com/en-us/terms-conditions)，2026-02-14 版 |
| END. Clothing（首批） | 没单独写；只许个人非商业使用 | 禁止复制站点内容 | 须书面许可 | [条款](https://www.endclothing.com/en-us/policies/terms-of-service)，2026-04-12 版 |
| Antonioli（首批） | 没单独写；只许个人非商业使用 | 未经授权禁止复制、发布 | 没写 | [条款](https://antonioli.eu/en-us/pages/site-policy) |
| TheDoubleF（首批） | 没找到相关规定 | 没找到相关规定 | 没找到 | [条款](https://www.thedoublef.com/en-us/pages/terms-conditions) |
| LN-CC（首批） | 没找到相关规定 | 没找到相关规定 | 没找到 | [条款](https://www.ln-cc.com/en-us/read-terms-and-conditions) |
| HBX | 明文禁止 | 须书面许可 | 没写 | [条款](https://hbx.com/terms) |
| Dover Street Market | 明文禁止，除非书面同意 | 限个人非商业使用 | 可链首页 | [条款](https://shop.doverstreetmarket.com/pages/faqs_terms-and-conditions_our-terms-and-conditions-of-sale) |
| Slam Jam | 没读到条款正文 | 同左 | 同左 | [条款页](https://slamjam.com/pages/terms-and-conditions) |
| 其余 22 个 | 没查 | 没查 | 没查 | — |

- 条款没写不等于允许，商品图通常仍有版权。没查过条款的站一律按未授权处理。
- 本页第二节的探测在查条款之前完成，也属于自动访问。`retail_probe` 现在会跳过 SSENSE、HBX、Dover Street Market，不再对它们发请求。

**首批五家的下一步**（申请由用户本人提交）：

| 站点 | 怎么申请 | 已确认能拿到什么 |
|---|---|---|
| END. Clothing | [Impact](https://www.endclothing.com/en-us/pages/affiliate-program) | 官方页写明提供商品 feed、商品信息和图片 |
| Antonioli | [CJ Affiliate](https://antonioli.eu/en-us/pages/affiliates) | 官方页写明商品 feed 每日更新 |
| SSENSE | [发邮件到 affiliates@ssense.com](https://www.ssense.com/en-us/affiliates) | 官方页提到可使用商品目录，没写格式 |
| TheDoubleF | 在 CJ 里确认（只有[第三方目录](https://www.affilitizer.com/programs/thedoublef.com)列出） | 待核实 |
| LN-CC | 没查到联盟计划，发邮件问授权 | 答复前不采 |

拿到 feed 后，先核对协议是否允许展示图片、用于 AI 推荐，再入库。

## 五、联盟计划

> 下表只列公开信息；来源大多是第三方目录，说法互相矛盾的标「待核实」，申请时以各站官方页面为准，由用户本人操作。

| 站点 | 联盟计划 | 网络 | 依据 |
|---|---|---|---|
| Antonioli | 有 | CJ Affiliate | 官方 affiliates 页 |
| TheDoubleF | 有 | CJ Affiliate（待核实） | 第三方目录 |
| HBX、Slam Jam | 有联盟页 | 待核实 | 官方联盟页，没读到网络 |
| SSENSE | 有 | 待核实（官方页让发邮件 affiliates@ssense.com；第三方目录有 Rakuten、Skimlinks、CJ 等不同说法） | 官方 affiliates 页 |
| Mytheresa | 有 | CJ Affiliate、Rakuten；达人走 LTK、ShopMy | 官方 affiliate 页 |
| Mr Porter / Net-a-Porter / The Outnet | 有 | Mr Porter 条款签在 Partnerize；Net-a-Porter、The Outnet 待核实 | 官方条款 PDF、官方 affiliates 页 |
| Farfetch | 有 | 待核实（官方页说发邮件申请，七天内答复，并提供每日商品 feed；没写网络） | [官方 affiliate 页](https://www.farfetch.com/hk/pag1987.aspx)，只看到搜索摘要 |
| LuisaViaRoma | 有 | CJ Affiliate；达人走 Klarna、LTK、ShopMy | 官方 affiliate 页 |
| END. Clothing | 有 | Impact（分英国和其他地区两个计划） | 官方 affiliate 页 |
| FWRD | 有 | 待核实（官方页写 6% 佣金，没写网络） | 官方 Affiliate 页 |
| Bloomingdale's | 有 | Rakuten Advertising | 第三方目录、Rakuten 案例 |
| Harrods | 有 | Rakuten Advertising（待核实） | 第三方目录 |
| YOOX | 有 | 待核实（第三方说 Rakuten、Partnerize、Awin） | 第三方目录 |
| Cettire | 有 | 待核实（FlexOffers 有收录） | 第三方目录 |
| 其余（LN-CC、DSM、Lane Crawford、Selfridges、Saks、Neiman Marcus、Nordstrom、Bergdorf、Moda Operandi、24S、Shopbop、Gilt、Saks OFF 5TH） | 未查到 | 待核实 | — |

注意：403 的站以后要用，可以走联盟 feed，或联系网站申请授权、加白名单。其中查到有联盟计划的是 Farfetch、Net-a-Porter、Mr Porter、YOOX、Harrods、Bloomingdale's、Cettire、LuisaViaRoma。如果只申请一家，优先 Farfetch，它的品牌重合最多。

## 六、复跑

```bash
cd DATA
.venv/bin/python -m src.pipeline.retail_probe --list                 # 列出 30 个站点 slug
.venv/bin/python -m src.pipeline.retail_probe --sites ln_cc thedoublef   # 只复跑指定站，结果合并进 data/retail_probe.json
```

探测只用来了解技术情况，不是采集授权。条款禁止自动访问的站（`automation_prohibited=True`）会被跳过，点名也不跑；已有的历史结果保留。新加站点前先读条款。
