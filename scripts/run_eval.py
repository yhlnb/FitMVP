"""产品线跑题（#35）：把导购金标准题逐条交给后端的导购流程，结果存成标注台和 judge 能读的文件。

在进程内调用 `app/server/guide.py` 的 `guide()`，和 `/api/chat` 同一套提示词、检索、校验与过滤，
不启动服务、不写数据库、不占限流额度。这样才拿得到第一次调用得出的硬约束（公开接口不返回它）。

    python scripts/run_eval.py R3-web-dev --dry-run        # 只列出会跑哪些题
    python scripts/run_eval.py R3-web-dev                  # 跑 dev，要先设置 MODEL_API_KEY
    python scripts/run_eval.py R3-web-dev --only RC05 --overwrite
    python scripts/validate_ids.py report eval/cases/guide/R3-web-dev/

- 默认只跑 dev。test 封存，只在发版时跑：`--split test --release`，且只跑已确认的题。
- 图片题从 `--images 目录` 找 `{题号}.jpg|jpeg|png|webp`，找不到就跳过并列出。图片不复制、不进仓库。
- 已有结果默认不重跑；带人工 `label` 或 `judge` 的文件连 `--overwrite` 也不覆盖，请换轮次名。
- 失败的题照样存盘（`answer` 为空，原因在 `run.error`），不自动重试，免得通过率虚高。
- 耗时从进入导购流程计，不含网络传输和图片缩放；线上首字延迟要另外实测。
"""
import argparse
import asyncio
from contextlib import aclosing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402
from fastapi import HTTPException  # noqa: E402

import fitcore  # noqa: E402
from app.server.catalog import Catalog  # noqa: E402
from app.server.guide import Invalid, Prompts, guide  # noqa: E402
from app.server.model import ChatModel  # noqa: E402
from app.server.reply import ReplyFilter  # noqa: E402
from app.server.timing import Timing  # noqa: E402
from app.server.upload import image_url  # noqa: E402

ROUND = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
# 金标准用「[图片：外观说明] + 原话」记录图片题。外观说明不能发给模型，否则等于替它看图。
IMAGE_NOTE = re.compile(r"^\s*\[[^\]]*\]\s*\+?\s*")
IMAGE_TYPES = ("jpg", "jpeg", "png", "webp")


class Recorder:
    """转发模型流，顺便记下调用次数和第二次调用收到的上下文（含硬约束）。"""

    def __init__(self, model):
        self.model = model
        self.calls = 0
        self.context = {}

    async def stream(self, messages, *, understand):
        self.calls += 1
        if not understand:
            # 不带历史时，第二次调用的首条用户消息就是后端拼好的上下文 JSON。
            self.context = json.loads(messages[1]["content"])
        async with aclosing(self.model.stream(messages, understand=understand)) as source:
            async for chunk in source:
                yield chunk


def is_image(row):
    return row["入口"].startswith("图片")


def find_image(folder, gid):
    if folder is None:
        return None
    return next((p for ext in IMAGE_TYPES if (p := folder / f"{gid}.{ext}").is_file()), None)


def load_questions(root, split, only=()):
    rows = [json.loads(p.read_text(encoding="utf-8")) for p in (root / "eval/gold/guide").glob("RC*.json")]
    rows = sorted((r for r in rows if r["划分"] == split), key=lambda r: int(r["编号"][2:]))
    if missing := set(only) - {r["编号"] for r in rows}:
        raise ValueError(f"{split} 里没有这些题：{'、'.join(sorted(missing))}")
    return [r for r in rows if not only or r["编号"] in only]


def skip_reason(row, out, images, overwrite):
    if row["划分"] == "test" and row["状态"] != "已确认":
        return "test 题还没确认"
    if is_image(row) and not find_image(images, row["编号"]):
        return "没有图片"
    if out.exists():
        saved = json.loads(out.read_text(encoding="utf-8"))
        if "label" in saved or "judge" in saved:
            return "已有人工标注或 judge，不覆盖"
        if not overwrite:
            return "已有结果"
    return None


def failure(exc):
    # 只记类别。模型和网络异常的正文可能带请求内容或凭据。
    if isinstance(exc, httpx.HTTPStatusError):
        return f"模型服务返回 {exc.response.status_code}"
    if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
        return "超时"
    if isinstance(exc, Invalid):
        return f"模型输出修正后仍未通过：{exc}"
    if isinstance(exc, HTTPException):
        return f"图片无法读取：{exc.detail}"
    return type(exc).__name__


async def run_one(row, model, prompts, catalog, image, timeout):
    recorder = Recorder(model)
    timing = Timing()
    start = perf_counter()
    message = IMAGE_NOTE.sub("", row["问题"]) if is_image(row) else row["问题"]
    cards = {"looks": [], "items": [], "gaps": []}
    answer = []
    error = None
    try:
        content = message
        if image:
            content = [{"type": "text", "text": message},
                       {"type": "image_url", "image_url": {"url": image_url(image.read_bytes())}}]
            timing = Timing()
            start = perf_counter()
        reply = ReplyFilter(message, set(), prompts.banned)
        async with asyncio.timeout(timeout), aclosing(
                guide(recorder, prompts, catalog, [], content, reply, timing)) as events:
            async for name, data in events:
                if name == "delta":
                    timing.delta(data["text"])
                    answer.append(data["text"])
                elif name == "cards":
                    cards = data
    except Exception as exc:
        error = failure(exc)
        # 线上这一轮会以 error 结束、不保存，半截内容不能当成回答去判。
        answer, cards = [], {"looks": [], "items": [], "gaps": []}
    total = round((perf_counter() - start) * 1000, 2)
    query = recorder.context.get("query") or {}
    ids = {role: [i["id"] for i in cards["items"] if i["role"] == role] for role in ("item", "alt", "anchor")}
    result = {
        "query": row["问题"],
        "input_type": row["入口"],
        "constraints": query.get("constraints", {}),
        "inferred": query.get("look_query", {}),
        "anchor_item_ids": ids["anchor"],
        "look_ids": [look["id"] for look in cards["looks"]],
        "item_ids": ids["item"],
        "answer": "".join(answer),
        "cards": cards,
        "run": {"route": recorder.context.get("route"), "model_calls": recorder.calls,
                "first_delta_ms": timing.first_delta_ms, "total_ms": total, "error": error},
    }
    if ids["alt"]:
        result["alt_item_ids"] = ids["alt"]
    return result


def summarize(results):
    done = [r["run"] for r in results.values() if not r["run"]["error"]]
    lines = [f"跑了 {len(results)} 题，失败 {len(results) - len(done)} 题"]
    first = [r["first_delta_ms"] for r in done if r["first_delta_ms"] is not None]
    if first:
        lines.append(f"首段：中位数 {statistics.median(first) / 1000:.1f} 秒，最慢 {max(first) / 1000:.1f} 秒，"
                     f"超过 5 秒 {sum(v > 5000 for v in first)} 题（不含网络传输）")
    return lines


async def run(root, name, *, model, split="dev", only=(), images=None, overwrite=False, dry_run=False,
              timeout=90, meta=None):
    folder = root / "eval/cases/guide" / name
    todo = []
    for row in load_questions(root, split, only):
        reason = skip_reason(row, folder / f"{row['编号']}.json", images, overwrite)
        print(f"{row['编号']}　{'跳过：' + reason if reason else '要跑'}")
        if not reason:
            todo.append(row)
    if dry_run or not todo:
        return {}
    prompts, catalog = Prompts(root), Catalog(root / "build")
    folder.mkdir(parents=True, exist_ok=True)
    results = {}
    # 逐题跑，避免并发互相拖慢，影响耗时。每题跑完即存盘。
    for row in todo:
        gid = row["编号"]
        image = find_image(images, gid) if is_image(row) else None
        result = results[gid] = await run_one(row, model, prompts, catalog, image, timeout)
        result["run"].update(meta or {}, at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        (folder / f"{gid}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                                           encoding="utf-8")
        print(f"{gid}　{result['run']['error'] or '完成'}　{result['run']['total_ms'] / 1000:.1f} 秒", flush=True)
    return results


def commit(root):
    done = subprocess.run(["git", "-C", str(root), "describe", "--always", "--dirty", "--exclude=*"],
                          capture_output=True, text=True)
    return done.stdout.strip() or None


async def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("round", help="轮次名，结果写到 eval/cases/guide/{轮次}/")
    parser.add_argument("--split", choices=("dev", "test"), default="dev")
    parser.add_argument("--release", action="store_true", help="确认这是发版评测，--split test 必须带上")
    parser.add_argument("--only", nargs="+", default=(), metavar="RC01", help="只跑这些题")
    parser.add_argument("--images", type=Path, help="图片题的原图目录，放在仓库外")
    parser.add_argument("--overwrite", action="store_true", help="重跑已有结果")
    parser.add_argument("--dry-run", action="store_true", help="只列题，不调用模型")
    args = parser.parse_args(argv)
    if not ROUND.fullmatch(args.round):
        parser.error("轮次名只能用字母、数字、点、横线和下划线")
    if args.split == "test" and not args.release:
        parser.error("test 题只在发版时跑，确认要跑请加 --release")
    if args.images and not args.images.is_dir():
        parser.error(f"找不到图片目录：{args.images}")
    if not args.dry_run and not (ROOT / "build/library.json").is_file():
        parser.error("先运行 python scripts/build_library.py --skip-webp")
    fitcore.set_root(ROOT)
    async with httpx.AsyncClient(timeout=httpx.Timeout(30, connect=10)) as client:
        model = ChatModel(client)
        if not args.dry_run and not model.key:
            parser.error("先设置环境变量 MODEL_API_KEY")
        try:
            results = await run(ROOT, args.round, model=model, split=args.split, only=args.only,
                                images=args.images, overwrite=args.overwrite, dry_run=args.dry_run,
                                timeout=float(os.getenv("GUIDE_TIMEOUT_SECONDS", "90")),
                                meta={"model": model.name, "understand_model": model.fast, "commit": commit(ROOT)})
        except ValueError as exc:
            parser.error(str(exc))
    if results:
        print("\n".join(summarize(results)))
        print(f"下一步：python3 scripts/validate_ids.py report eval/cases/guide/{args.round}/")


if __name__ == "__main__":
    asyncio.run(main())
