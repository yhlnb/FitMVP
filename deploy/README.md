# FitMVP 单机部署沙箱

当前用于本机验收，默认仅发布到回环地址。公网开放前还需完成 #34 的 OSS 与上线验收。此阶段镜像没有原图，图像字段可能为空。

## 本机启动

使用支持 isolated 网桥的 Docker Engine 与 Compose v2 或更新版本。在仓库根目录操作。让 80 和 443 保持空闲，或在本地配置中改 HTTP_PORT 和 HTTPS_PORT。默认域名为 localhost。

```bash
python3 scripts/build_library.py --skip-webp
cd deploy
umask 077
cp -n .env.example .env
chmod 600 .env
```

在 .env 中给 POSTGRES_PASSWORD 和 APP_DB_PASSWORD 分别填写独立的随机十六进制串（各运行一次 `openssl rand -hex 32`），后者会拼入数据库 URL。填写测试用 MODEL_API_KEY。容器固定使用生产模式，请按[访问口令说明](../app/server/README.md#访问口令)生成 ACCESS_PASSPHRASE_HASH 和 SESSION_SECRET。PUBLIC_ORIGIN 填实际访问的 HTTPS 来源，非默认端口也要写入，例如 `https://localhost:8443`。IMAGE_ORIGIN 在启用外部图片域名前留空。不要将密钥写进命令行、日志或 Git。保留默认回环绑定。首次启动会在空数据卷创建普通应用角色，修改环境文件不会更新已初始化的数据库密码。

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
- 应用没有直连外网的路由。经 Caddy 的 edge 专用端口调用固定的模型 HTTPS 上游。更换模型时同时调整 MODEL_HOST（只填可信主机名）、MODEL_PATH（完整 Chat Completions 路径）、两个模型名与密钥。无需推理参数时将 UNDERSTAND_REASONING_EFFORT 留空。模型转发口不发布到宿主。后续 #34 需要单独验证 RAM 角色凭据获取路径。
- 应用单进程运行，UID/GID 10001，根文件系统只读，临时目录是受限内存盘，使用 Docker 默认 seccomp。不要挂载 Docker socket 或主机目录给应用。使用 `docker compose config -q` 校验，避免直接打印含密钥的配置。
- 构建上下文由 Dockerfile.dockerignore 限定。fitcore 校验 Look 文件路径并从卡头回查来源、许可和哈希，因此保留两库索引与运行所需卡片。静态路由只挂载前端 dist。更新卡片后重新编译并构建。

## 更新依赖

用 Linux Python 3.13 的隔离环境安装 pip-tools，在 app/server 目录运行以下命令，审查版本和哈希后提交锁文件。更新基础镜像时一并核对多架构镜像 digest。

```bash
pip-compile --generate-hashes --strip-extras --no-emit-index-url --output-file requirements.lock requirements.txt
```

## 用户本人操作清单

- [ ] 阿里云新加坡 ECS 安全组入站只开 80/443，不开 22。使用云助手登录，数据库和 Uvicorn 不映射端口。
- [ ] ECS 绑定 RAM 角色，只授予目标私有 bucket 的 GetObject，服务器不保存 OSS 长期 AccessKey。
- [ ] 本机同步用单独的 RAM 子账号，仅授目标 bucket 的 PutObject 和 ListObjects。不要将同步凭据放进服务器。
- [ ] 在模型服务商控制台为项目单独创建密钥，设置每日花费上限或硬配额，验证超额会停止调用。密钥与额度不写入仓库。
- [ ] 由 root 创建并填写 deploy/.env，执行 `chown root:root deploy/.env` 和 `chmod 600 deploy/.env`。生产使用独立数据库密码。配置日志轮换，禁止记录请求正文、照片和密钥。
- [ ] 完成全部上线前置项后，再配置域名 DNS、SITE_HOST 和公网绑定，验证 HTTPS、口令、图片权限与流式导购。由本人手动部署。
