# 海淘目录离线初筛

按 [CSV 模板](catalog-template.csv) 整理已获准处理的商品目录，真实文件保存在仓库外。在仓库根目录运行以下命令。

```bash
python3 scripts/check_catalog.py /path/to/catalog.csv
```

试算采用中国大陆直邮、核验当天有效的口径。程序使用本机日期。每行是一条款色报价，尺码行可以重复。所有列都要保留，允许空值的列见下表。

| 字段 | 填写方式 |
|---|---|
| merchant、market、merchant_product_id | 商户、来源市场、商户商品编号 |
| brand、style_code、color、product_name | 统一品牌、品牌款号、统一色码、商品名。缺款号时留空待核 |
| category | 外套、内搭、下装、鞋履、包袋配饰 |
| product_url、affiliate_url | 商品详情页，联盟跳转地址可空。按[乐天时尚配送说明](https://brandavenue.rakuten.co.jp/guide/shipping/?l-id=brn_item_note)，其日本站仅作日本收货或转运候选 |
| price_market、price_amount、price_currency | 报价适用地区 CN、正数售价（小数点格式，无千分位）、CNY / JPY / USD / EUR / GBP。仅有 ¥ 时先查币种 |
| checked_on、availability、evidence | 实际核验日 YYYY-MM-DD、有货填 in_stock、授权商户目录填 merchant_feed。网页快照不可标为商户目录 |
| ship_to_cn、shipping_ref | 确认该商品可直邮大陆填 yes，同时填写配送依据 |
| rights_ref、display_ok、ai_ok、link_ok | 授权依据，允许展示、模型推荐、购买跳转的项目分别填 yes |
| image_url、image_ok | 图片及许可可同时留空。有图片时需确认使用许可并填 yes |

脚本仅计算字段通过率所需的计数，不联网、不写库。按品牌、款号、颜色合并，保留商户、市场、价格、币种不同的报价计数。排除原因可重叠。通过初筛仍须人工核对证据、商品详情、可配送尺码与库存，不能直接作为推荐。测试由根目录 unittest 发现并执行。
