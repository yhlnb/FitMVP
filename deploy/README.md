# FitMVP 单机部署沙箱

默认仅发布到回环地址。镜像不含原图和 WebP。本机可留空 CDN 配置，此时图片字段为空。公网部署前先完成私有图片发布和文末的检查。

## 本机启动

使用支持 isolated 网桥的 Docker Engine 与 Compose v2 或更新版本。在仓库根目录操作。让 80 和 443 保持空闲，或在本地配置中改 HTTP_PORT 和 HTTPS_PORT。默认域名为 localhost。

```bash
python3 scripts/build_library.py --skip-webp
cd deploy
umask 077
cp -n .env.example .env
chmod 600 .env
```

在 .env 中给 POSTGRES_PASSWORD 和 APP_DB_PASSWORD 分别填写独立的随机十六进制串（各运行一次 `openssl rand -hex 32`），后者会拼入数据库 URL。填写测试用 MODEL_API_KEY。容器固定使用生产模式，请按[访问口令说明](../app/server/README.md#访问口令)生成 ACCESS_PASSPHRASE_HASH 和 SESSION_SECRET。PUBLIC_ORIGIN 填实际访问的 HTTPS 来源，非默认端口也要写入，例如 `https://localhost:8443`。IMAGE_ORIGIN 和 CDN_SIGNING_KEY 在启用外部图片域名前均留空。不要将密钥写进命令行、日志或 Git。保留默认回环绑定。首次启动会在空数据卷创建普通应用角色，修改环境文件不会更新已初始化的数据库密码。

```bash
docker compose config -q
docker compose up -d --build --wait
docker compose ps
docker compose exec -T caddy cat /data/caddy/pki/authorities/local/root.crt > /tmp/fitmvp-local-ca.crt
curl --cacert /tmp/fitmvp-local-ca.crt https://localhost/api/health
curl --cacert /tmp/fitmvp-local-ca.crt -i https://localhost/api/entrances
jar=$(mktemp)
python3 -c 'import getpass,json; print(json.dumps(dict(passphrase=getpass.getpass())))' | \
  curl --cacert /tmp/fitmvp-local-ca.crt -c "$jar" -H 'Origin: https://localhost' \
    -H 'Content-Type: application/json' --data-binary @- https://localhost/api/session
curl --cacert /tmp/fitmvp-local-ca.crt -b "$jar" -H 'Origin: https://localhost' \
  -N -F 'message=周末 15℃ 逛街怎么穿？' https://localhost/api/chat
rm -f "$jar"
docker compose down
```

本地用 Caddy 的私有 CA，只在上述测试请求中信任导出的公有证书。自定义端口时同步修改 URL 和 Origin。健康检查应返回 ok，未登录时入口返回 401，登录后导购应看到 cards 和 done。数据库和证书使用独立具名卷，停服务保留卷。仅在开发环境使用合成对话，测试库和生产库的账号、卷及项目名必须独立。

## 网络与运行边界

- 只有 Caddy 接入 public 网络并发布 HTTP 与 HTTPS。公网域名使用自动 HTTPS，证书持久化在 /data。入口限制整个请求体为 10616832 字节，与后端一致。反代立即刷新响应，读取超时 120 秒，覆盖默认的 90 秒导购时限。
- edge 和 db 是无宿主网关的内部网络。应用只加入这两个网络。Postgres 只加入 db。Caddy 在 edge 的固定 IP 是唯一可信代理，Uvicorn 不提前改写对端地址。若 172.30.166.0/28 有冲突，需同时调整网段、固定地址、TRUSTED_PROXY 和 Caddyfile 的 bind。
- 应用没有直连外网的路由。经 Caddy 的 edge 专用端口调用固定的模型 HTTPS 上游。更换模型时同时调整 MODEL_HOST（只填可信主机名）、MODEL_PATH（完整 Chat Completions 路径）、两个模型名与密钥。无需推理参数时将 UNDERSTAND_REASONING_EFFORT 留空。模型转发口不发布到宿主。应用在本地计算 CDN 签名，无需访问 ECS 元数据服务或直接连接 OSS。
- 应用单进程运行，UID/GID 10001，根文件系统只读，临时目录是受限内存盘，使用 Docker 默认 seccomp。不要挂载 Docker socket 或主机目录给应用。使用 `docker compose config -q` 校验，避免直接打印含密钥的配置。
- 构建上下文由 Dockerfile.dockerignore 限定。fitcore 校验 Look 文件路径并从卡头回查来源、许可和哈希，因此保留两库索引与运行所需卡片。静态路由只挂载前端 dist。更新卡片后重新编译并构建。

## 私有图片发布

### 设置私有源站和图片域名

1. 在阿里云新加坡区（`ap-southeast-1`）创建专用 OSS 私有 bucket，开启阻止公共访问。只放两档 WebP。给本机同步账号授予该 bucket 的 `oss:ListObjects` 和 `images/*` 下的 `oss:PutObject`。不要授予公开读、删除或修改 ACL 的权限。
2. 为图片域名配置 HTTPS 和 OSS 源站。先启用 [CDN URL 鉴权方式 A](https://www.alibabacloud.com/help/en/cdn/user-guide/type-a-signing)，参数名用 `auth_key`，有效期 **300 秒**，覆盖所有路径。用 `openssl rand -hex 16` 生成独立密钥，在 CDN 和服务器的 `CDN_SIGNING_KEY` 填入同一值。应用签发当前 Unix 时间，有效期由 CDN 控制，保持服务器时钟同步。
3. 在 CDN 设置 Referer 白名单，只放行产品站点域名，拒绝空 Referer。设置同账号 [OSS 私有 bucket 回源](https://www.alibabacloud.com/help/zh/cdn/user-guide/grant-alibaba-cloud-cdn-access-permissions-on-private-oss-buckets)，使用 CDN 服务角色和临时凭据，检查回源权限范围。CDN 校验签名后去掉鉴权参数，回源时自行鉴权。ECS 无需 OSS 读权限或长期 AccessKey。确认配置生效后再发布图片域名 CNAME 和图片。
4. 将服务器 `deploy/.env` 中的 `IMAGE_ORIGIN` 设置为图片域名的 HTTPS 来源，例如 `https://img.example.com`。不带路径和尾斜杠。保持产品域名与图片域名分离。不要将带签名的查询串记入访问日志。

### 在有原图的本机增量同步

使用与服务器相同的 Git 提交，在仓库根目录运行。先核对编译警告、引用范围和图片许可。默认只检查本机文件，无需凭据。

```bash
python3 -m venv build/sync-venv
source build/sync-venv/bin/activate
python -m pip install 'Pillow==13.0.0' 'alibabacloud-oss-v2==1.4.2'
python scripts/build_library.py
python -m deploy.sync_images
shasum -a 256 build/images.json
```

本人通过本机密钥管理工具向当前进程注入 `OSS_BUCKET`、`OSS_ACCESS_KEY_ID`、`OSS_ACCESS_KEY_SECRET`，临时凭据还需 `OSS_SESSION_TOKEN`。确认目标是专用私有 bucket 后执行以下命令。不要把同步凭据写入部署文件。

```bash
python -m deploy.sync_images --upload
unset OSS_BUCKET OSS_ACCESS_KEY_ID OSS_ACCESS_KEY_SECRET OSS_SESSION_TOKEN
```

脚本只从清单取完整哈希，按 `images/{480|1200}/{sha256}.webp` 分档检查和上传。远端同名同大小跳过，大小冲突停止，缺档只补缺档。中断后可重跑。脚本不删除对象，撤下图片时由管理员单独处理源站和 CDN 缓存。

新上传的 WebP 带 `Cache-Control: public, max-age=31536000, immutable`。这只控制缓存，OSS 仍保持私有。已有对象不会补写该响应头。应用的 302 跳转由浏览器私有缓存 240 秒，CDN 签名有效期需保持 300 秒。

**同名文件大小冲突时**，先停下发布。对象名取原图的 SHA-256，换机器或更换转码器可能使同一原图生成不同的 WebP。请保留并复用首次发布的 `build/images/`，从备份恢复冲突档位后重新同步。若原文件无法恢复，先由管理员核对原图、档位和转码结果，确认需要替换后仅删除对应的 OSS 对象，立即重跑同步并刷新该路径的 CDN 缓存。不要给同步账号增加删除权限。已缓存旧文件的浏览器可能继续使用旧版本。

### 在新加坡 ECS 发布

本人在服务器检出同一已合并提交，在仓库根目录执行 `python3 scripts/build_library.py --skip-webp`，用 `sha256sum build/images.json` 与本机清单摘要比对。若清单不一致或上传未完成，先排查卡片、快照与转码结果。应用不对每个对象发起远端探测。

完成下方的上线准备后，将站点 DNS 指向 ECS，`SITE_HOST` 填站点域名，`PUBLIC_ORIGIN` 填对应 HTTPS 来源，`BIND_IP` 设为 `0.0.0.0`。在 `deploy/` 中运行 `docker compose config -q` 和 `docker compose up -d --build --wait`。更新时先同步新增图片，再切换应用。回滚时检出上一版本，重新编译、构建并启动，保留数据库卷。

## 更新依赖

用 Linux Python 3.13 的隔离环境安装 pip-tools，在 app/server 目录运行以下命令，审查版本和哈希后提交锁文件。更新基础镜像时一并核对多架构镜像 digest。

```bash
pip-compile --generate-hashes --strip-extras --no-emit-index-url --output-file requirements.lock requirements.txt
```

## 用户本人操作清单

- [ ] 阿里云新加坡 ECS 安全组入站只开 80/443，不开 22。使用云助手登录，数据库和 Uvicorn 不映射端口。
- [ ] 已配置专用私有 bucket、CDN 私有回源、HTTPS、鉴权和 Referer 白名单，完成增量同步并核对清单。
- [ ] 本机同步用单独的 RAM 子账号，仅授目标 bucket 的 PutObject 和 ListObjects。不要将同步凭据放进服务器。
- [ ] 在模型服务商控制台为项目单独创建密钥，设置每日花费上限或硬配额，验证超额会停止调用。密钥与额度不写入仓库。
- [ ] 由 root 创建并填写 deploy/.env，执行 `chown root:root deploy/.env` 和 `chmod 600 deploy/.env`。生产使用独立数据库密码。配置日志轮换，禁止记录请求正文、照片和密钥。

## 上线验收

- 未登录时入口、图片、导购和反馈 API 均返回 401。电脑与 iPhone Safari 分别登录，检查入口、推荐、追问和赞踩改票。用 iPhone 上传竖拍测试图，确认预览方向正确。
- 在页面停留超过 5 分钟后再打开详情或切换搭配，检查两档 WebP 正常加载。网络面板中应看到同源图片路径跳转到 CDN，Referer 为产品站点来源，CSP 放行该图片域名。禁用浏览器缓存重新请求，确认空或外站 Referer、无签名、改签名和超过 300 秒的旧 URL 均被 CDN 拒绝，直接匿名请求 OSS 对象也被拒绝。
- 已授权浏览器可以保存已收到的 WebP。短时签名限制再次请求，无法撤回已下载的内容。验收记录中去掉口令、Cookie、图片签名、照片和对话原文。
