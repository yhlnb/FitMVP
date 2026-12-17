# 设计 V7 附篇：安全与部署沙箱（2026-12-17）

> 主稿见 `docs/design-v7-web-product.md`。本篇规划 v0.1 上线到 v0.2 邀请内测期间的安全措施，按「上线前必须」「v0.2 前必须」「以后」分三档，每项落到一个 Issue 或一个由用户本人做的操作。

## 一、要保护什么

| 资产 | 丢了会怎样 |
|---|---|
| 模型密钥 | 被刷接口烧钱；密钥泄露后可被拿去做别的事 |
| Postgres 里的对话与反馈 | 内测用户的穿搭诉求、体型描述外泄 |
| OSS 里的原图 | 被整库下载，版权风险（主稿第四节） |
| 服务器本身 | 被拿来挖矿、做跳板，或读到环境变量里的全部密钥 |
| 公开仓库与 CI | 有人往 main 塞代码，或密钥被误提交 |

## 二、主要威胁与现状（2026-12-17 审查）

| 威胁 | 现状 | 处理 |
|---|---|---|
| 刷接口烧模型费 | 无限流、无访问控制 | #62 限流与总时限；#34 口令；服务商控制台设花费上限 |
| 未授权访问 | 后端无鉴权（`app/server/README.md` 已注明） | v0.1 口令会话（S2），v0.2 邀请码 |
| 对话串号 | `conversation_id` 是唯一凭据：知道 ID 就能续聊，模型会读到原对话历史；`message_id` 同理可投票 | v0.1 只有作者，接受；v0.2 对话和反馈绑定用户（S5） |
| 上传图片打穿解码器 | Pillow 在 Web 进程里解码；已有 10 MB 上限与炸弹检测 | #63 像素上限；容器内存上限兜底（S1）；v0.2 评估子进程解码 |
| 提示词注入 | 用户文字、图片里的字、库内卡片文本（v0.2 起含海淘采集来的商品名）都会进提示词 | 守住「模型无副作用」不变量（第四节）；红队题进 dev（S6） |
| 接口文档暴露 | FastAPI 默认开着 `/docs`、`/openapi.json` | 生产关掉（S2） |
| XSS / 恶意链接 | 已防：链接只放行 http(s)（`fitcore/tables.py`、前端 `getSafeHttpUrl`），外链带 `noopener noreferrer`，前端不用 `innerHTML` | 再加 CSP 兜底（S2） |
| 错误与日志外泄 | 已防：流内错误不转发异常正文；耗时日志不记内容 | 保持；日志保留期写进运维说明 |
| 密钥进仓库 | `.env` 已忽略，有 `.env.example` | 打开 GitHub 密钥扫描与推送拦截（S4） |
| main 被直接推送 | main 没有分支保护 | 开分支保护，要求 PR + CI 绿（S4） |
| 依赖投毒 | Python 依赖是范围版本；CI 未声明 `permissions` | 镜像用带哈希的锁文件；CI 只读权限；Dependabot（S1、S4） |

## 三、服务器沙箱（S1）

原则：假设 Web 进程哪天被打穿，攻击者在容器里也拿不到别的东西、出不去、留不下来。

### 3.1 容器

- 基础镜像用 `python:3.13-slim`（按 digest 固定），多阶段构建：前端在 Node 阶段打包，运行阶段只留静态文件、后端代码、`fitcore/`、`prompts/`、`build/library.json` 与 `build/images.json`。不带编译器、`git`、`curl`。
- Python 依赖在镜像里按 `requirements.lock`（`pip-compile --generate-hashes` 生成）带哈希安装。
- 运行参数（`deploy/compose.yaml` 写死，不靠手敲）：
  - 非 root 用户（固定 UID），`read_only: true`，只给 `/tmp` 一个 `tmpfs`（64 MB、`noexec,nosuid`）。
  - `cap_drop: [ALL]`，`security_opt: [no-new-privileges:true]`，保留 Docker 默认 seccomp。
  - `mem_limit` 1 GB、`pids_limit` 256、`cpus` 1.5：图片解码出问题时只杀掉这个容器，不拖垮整机。
  - 不挂 Docker socket，不挂宿主目录（数据库除外，见 3.2）。
  - `restart: unless-stopped`，健康检查走 `/api/health`。
- uvicorn 只监听容器内网，对外只有反向代理。

### 3.2 网络

- 两个 Docker 网络：`edge`（反向代理 ↔ 应用）和 `internal: true` 的 `db`（应用 ↔ Postgres）。Postgres 不映射端口到宿主，更不开公网。
- 反向代理用 Caddy：自动 HTTPS、HSTS；请求体上限、`/api/chat` 不缓冲、读超时按 #34 的补充评论设置；只把 Caddy 自身配成 `TRUSTED_PROXY`。
- 阿里云安全组入站只开 443（和 80 用于证书签发跳转）。**不开 22**：运维用阿里云云助手 / Workbench 登录；必须开时只放行作者当前 IP，并且只用密钥登录。
- 出站：应用只需要访问模型端点和 OSS。v0.1 不做出站白名单（模型端点 IP 不固定），但代码层保证**不按用户输入或模型输出去请求任何 URL**，没有 SSRF 入口；以后若加「贴链接识图」之类功能，必须先过这一条再设计出站代理。

### 3.3 密钥与云账号

- 密钥只放服务器上的 `deploy/.env`（属主 root、权限 600），由用户本人填写；Agent 不接触生产密钥。
- OSS：ECS 绑定 RAM 角色，后端只有目标 bucket 的 `GetObject`（签名 URL 用）权限，不放 AccessKey；原图同步脚本在作者本机跑，用另一个只有 `PutObject` / `ListObjects` 的 RAM 子账号。
- 模型密钥：本项目单独一把，服务商控制台设每日花费上限（#34 评论已列）。
- 生产、测试数据库分开账号；测试永远不指向生产库（README 已写）。

### 3.4 图片解码的进一步隔离（以后）

v0.1 靠 #63 的像素上限 + 容器内存上限。v0.2 若用户量上来，把「解码—转正—缩图—重编码」挪进一个带 `RLIMIT_AS` 和 CPU 时限的子进程（或单独的无网络容器），Web 进程只收处理后的 JPEG 字节。

## 四、模型侧的不变量（提示词注入）

公开仓库里提示词本来就是公开的，所以不防「提示词泄露」，只防「注入后造成实际影响」。守住三条，注入就只能让一条回答变差，不能越权：

1. **模型没有带副作用的工具**：工具循环只调用 `fitcore` 的只读检索与校验，不写库、不发请求、不读文件。新增工具必须满足这一条，写进 `AGENTS.md` 红线。
2. **模型输出不直接生效**：推荐必须过 `check`，价格与链接只取回表值，正文逐句过滤（主稿 3.5），现状已满足。
3. **库内文本当数据**：`build_library.py` 编译时给自由文本字段设长度上限，去掉控制字符和看起来像分隔行（`===QUERY===` 等）的内容；提示词里库内文本放在明确的数据段里。

S6 在 dev 集里加几道红队题（文字注入、图片里写指令、要求输出别的对话内容），每次改提示词都跑。

## 五、应用层（S2、S5）

### v0.1（S2，上线前）

- **口令会话**：`POST /api/session` 校验口令（常量时间比较，口令哈希放环境变量），成功后发 `HttpOnly; Secure; SameSite=Strict` 的签名 cookie，有效期 30 天。除 `/api/health` 和 `/api/session` 外的全部 `/api/*` 校验 cookie（#34 评论要求的范围）。口令登录单独限流：同一 IP 每 15 分钟 10 次。
- **安全响应头**（Caddy 或中间件统一加）：
  - `Content-Security-Policy: default-src 'self'; img-src 'self' data: <OSS CDN 域名>; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'`
  - `X-Content-Type-Options: nosniff`、`Referrer-Policy: strict-origin-when-cross-origin`、`X-Robots-Tag: noindex, nofollow`
- **关掉** `/docs`、`/redoc`、`/openapi.json`（`ENV=production` 时）。
- 写接口（`/api/chat`、`/api/feedback`、`/api/session`）校验 `Origin` 与站点一致，和 `SameSite=Strict` 一起防 CSRF。

### v0.2（S5，邀请内测前）

- 邀请码一次性兑换成账号（只存昵称），会话 cookie 绑用户 ID；邀请码可吊销。
- `conversations` 加 `user_id`，续聊、投票都校验归属，不属于自己的一律 404。
- 限流从按 IP 改按用户（#62 已预告），并加每用户每日回答数上限。
- 数据保留：对话默认保存 180 天后删除；用户可在页面上删除自己的全部对话；数据库每日快照（阿里云自动备份，加密，保留 7 天）。
- 管理操作（发码、吊销、导出脱敏题）只走服务器上的命令行，不开 Web 管理后台。

## 六、仓库与 CI（S4）

- main 开分支保护：必须走 PR、CI 绿、禁止强推和删除。合并仍由用户点（AGENTS.md 规则不变）。
- 打开 GitHub Secret scanning 与 Push protection；打开 Dependabot（pip、npm、GitHub Actions，每周一次，合并按普通 PR 走审查）。
- `ci.yml` 顶部加 `permissions: contents: read`；不使用 `pull_request_target`。
- 部署不走 CI：v0.1 由用户在服务器上 `git pull` + `docker compose up -d --build`，CI 不持有任何云端密钥。

## 七、分档与对应 Issue

| 档 | 编号 | 内容 | 负责 | 去向 |
|---|---|---|---|---|
| 上线前 | — | 请求保护、图片缩图去 EXIF、前端提示 | Codex / Antigravity | 已开 #62、#63、#64 |
| 上线前 | S1 | 容器与网络沙箱（第三节 3.1、3.2，锁文件） | Codex | 新 Issue，#34 依赖它 |
| 上线前 | S2 | 口令会话、安全头、关文档、Origin 校验 | Codex | 新 Issue，#34 依赖它 |
| 上线前 | S3 | 云账号操作清单：安全组、RAM 角色与子账号、花费上限、`.env` 权限 | **用户本人** | 写进 `deploy/README.md`（S1 交付），用户照做 |
| 上线前 | S4 | 分支保护、密钥扫描、Dependabot、CI 只读权限 | Claude（仓库设置需用户确认） | 新 Issue |
| v0.2 前 | S5 | 邀请码账号、对话归属、按用户限流、数据保留与删除 | Codex 后端 + Antigravity 前端 | v0.2 里程碑新 Issue |
| v0.2 前 | S6 | 库内文本清洗、红队题进 dev、「无副作用工具」写进红线 | Claude | v0.2 里程碑新 Issue |
| 以后 | — | 图片子进程解码、出站白名单、WAF | 视用户量 | 暂不开 Issue |
