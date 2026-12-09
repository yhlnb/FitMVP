# 未采集 / 受阻品牌记录（Probe Archive）

> 自动同步自 `data/probe_report.json`（2026-12-09T16:33:10Z）。合规策略不绕过 WAF/登录墙；如需扩充这些品牌，请使用 `src.pipeline.import_local` 手动导入合规获取的本地图。

| 品牌 | Slug | 探活状态 | 备注 |
|---|---|---|---|
| Prada | `prada` | `unreachable` | https://www.prada.com/ww/en/pradasphere/fashion-shows.html -> timeout; https://www.prada.com/ -> timeout |
| Jil Sander | `jil_sander` | `blocked_by_waf` | https://www.jilsander.com/en-us/collections/ -> blocked_http_403; https://www.jilsander.com/ -> blocked_http_403 |
