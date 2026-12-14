# FitMVP Web API

在仓库根目录使用 Python 3.13 或更新版本。服务要同时访问编译产物、提示词和 `fitcore` 所用的索引、卡片及 DATA 快照。

```bash
python3 -m venv build/server-venv
source build/server-venv/bin/activate
python -m pip install -r app/server/requirements.txt
python scripts/build_library.py
export DATABASE_URL=sqlite:///build/dev.sqlite3
python -m app.server.db
python -m uvicorn app.server.main:app --host 127.0.0.1 --port 8000
```

运行前设置 `MODEL_API_KEY`。默认采用 [Gemini 的 OpenAI 兼容端点](https://ai.google.dev/gemini-api/docs/openai)，也可读取 `GEMINI_API_KEY`。更换模型时同时设置 `MODEL_BASE_URL`、`MODEL_NAME` 和 `MODEL_API_KEY`，详见 [.env.example](.env.example)。配置从进程环境读取。服务不会自动加载 .env。模型需支持 Chat Completions 流、工具调用和图片输入。

默认数据库是 PostgreSQL，通过 `DATABASE_URL` 指向已创建的库。支持 `postgresql://` 和 `postgresql+psycopg://`。迁移脚本 [001_initial.sql](migrations/001_initial.sql) 可重复执行，启动时也会执行。单轮成功后同时保存用户文字、助手文字和卡片，续聊读取最近 20 条文字消息。图片只在当前请求内使用，会随请求发往所配置的模型服务。请在本地或受控网络运行，此版本没有账号鉴权。

## 调用示例

```bash
curl -N -F 'message=周末 15℃ 怎么穿？' http://127.0.0.1:8000/api/chat
curl http://127.0.0.1:8000/api/entrances
curl http://127.0.0.1:8000/api/health
```

聊天表单可加 `image`（JPG、PNG、WebP，最大 10 MiB）和 `conversation_id`。SSE 先发 `meta`，再发进度 `status`、按句输出的 `delta`、一次 `cards` 和 `done`。流中出错时以 `error` 结束。用 `meta.message_id` 向 `POST /api/feedback` 发送 JSON，例如 `{"message_id":"…","vote":"up"}`，再次提交 `down` 可改票。

本地图片由 `/api/images/{480|1200}/{sha256}.webp` 提供。仅执行 `--skip-webp` 不会生成图片文件，原图缺失或 DATA 状态不可用时卡片的 `image` 为空。部署时可向 `create_app(image_url=...)` 传入接收宽度档、完整 SHA-256 的签名函数。

## 对话耗时日志

Uvicorn 的 `uvicorn.error.fitmvp` 日志在 INFO 级别输出耗时。用每次请求随机生成的 `trace` 关联记录。`round` 从 1 开始，每次模型请求计一轮，同一轮可以调用多个工具。`model_ms` 统计等待模型流的时间，`tool_ms` 统计单次本地工具调用。`first_delta_ms` 从进入聊天接口计到准备发出首段非空正文，只有状态事件时为空。`total_ms` 记录整轮对话请求耗时。日志不记录用户输入、回答、工具参数、图片或密钥。

## 测试

`python -m unittest discover -s app/server/tests` 默认使用内存 SQLite、临时编译库和脚本模型。设置 `TEST_DATABASE_URL` 后可在独立的 PostgreSQL 测试库运行相同测试，测试库会保留合成消息和反馈。不要指向生产库。
