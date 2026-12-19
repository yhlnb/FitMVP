"""E2E 端到端测试后端启动脚本。

使用正式编译器构建隔离的临时内容库（含合成几何卡片图与两档 WebP），
启动真实的 FastAPI 应用（fitcore 检索、校验、回表、文案过滤与 SQLite 存储），
仅将模型适配层替换为确定性的假流式实现，确保本地与 CI 浏览器回归稳定、不访问外网。

与真实库的依赖约定：
- 临时 Look 索引为精简 5 列（真实 `looks_db/index.md` 为 20 列），仅包含当前
  `fitcore.run_match` / `run_check` 校验所需的 ID、风格、适用场景、温区、文件路径列；
- 临时单品表借用 `ITM-204` 等编号，但按测试需求显式构造了「有价+商品页」「价格待补+
  品牌页」「价格待补+链接待补」等组合，不代表真实 `items_db/` 的商业字段；
- 启动时会从真实仓库读取 `load_looks()` 的全部 Look ID 以通过 `entrances.json` 校验，
  且假模型路由依赖 `061`、`063`、`071` 编号在真实索引中存在。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw
import uvicorn

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT))

import fitcore  # noqa: E402
from fitcore.tables import load_looks  # noqa: E402
from app.server.main import create_app  # noqa: E402
from app.server.session import hash_passphrase  # noqa: E402


PALETTES = {
    "workwear": {
        "bg": "#EAE6DF",
        "card": "#DFD9CE",
        "outer": "#1F2E4A",
        "collar": "#5B3A29",
        "inner": "#8A3333",
        "bottom": "#C5AE87",
        "shoe": "#4A2E1E",
    },
    "tailoring": {
        "bg": "#ECEAE6",
        "card": "#E0DDD7",
        "outer": "#4B352A",
        "collar": "#3A2820",
        "inner": "#DCE3EC",
        "bottom": "#534136",
        "shoe": "#1E1E22",
    },
    "overcoat": {
        "bg": "#E6E8EC",
        "card": "#D9DCE2",
        "outer": "#393D45",
        "collar": "#2B2E35",
        "inner": "#595E68",
        "bottom": "#4A4E57",
        "shoe": "#3E2B22",
    },
    "minimal": {
        "bg": "#EFECE8",
        "card": "#E4E0DA",
        "outer": "#C8C1B6",
        "collar": "#B7AFA3",
        "inner": "#EAE5DD",
        "bottom": "#BFB8AC",
        "shoe": "#232327",
    },
}

LOOK_PROFILES: dict[str, dict[str, str]] = {
    "061": {
        "title": "复古工装 · 城市周末",
        "style": "复古工装",
        "temp": "10–18℃",
        "palette": "workwear",
        "source_page_url": "https://atelier-nord.test/looks/061",
    },
    "062": {
        "title": "同色西装长裙 · 艺廊看展",
        "style": "极简同色",
        "temp": "15–22℃",
        "palette": "minimal",
        "source_page_url": "https://atelier-nord.test/looks/062",
    },
    "063": {
        "title": "复古飞行员皮夹克 · 城市日常",
        "style": "复古飞行夹克",
        "temp": "10–18℃",
        "palette": "tailoring",
        # 无来源页地址，关联的无外链单品回表真实生成「链接待补」
        "source_page_url": "",
    },
    "066": {
        "title": "美式学院针织 · 校园日常",
        "style": "美式学院",
        "temp": "10–18℃",
        "palette": "workwear",
        "source_page_url": "https://atelier-nord.test/looks/066",
    },
    "069": {
        "title": "北欧街头短夹克 · 城市日常",
        "style": "北欧街头",
        "temp": "12–20℃",
        "palette": "minimal",
        "source_page_url": "https://atelier-nord.test/looks/069",
    },
    "071": {
        "title": "灰阶长款毛呢大衣 · 通勤办公",
        "style": "灰阶层叠",
        "temp": "0–8℃",
        "palette": "overcoat",
        "source_page_url": "https://atelier-nord.test/looks/071",
    },
    "072": {
        "title": "复古三扣西装 · 晚餐约会",
        "style": "复古西装",
        "temp": "12–20℃",
        "palette": "tailoring",
        "source_page_url": "https://atelier-nord.test/looks/072",
    },
    "075": {
        "title": "暗黑宽肩长大衣 · 夜间聚会",
        "style": "暗黑廓形",
        "temp": "0–8℃",
        "palette": "overcoat",
        "source_page_url": "https://atelier-nord.test/looks/075",
    },
    "077": {
        "title": "暗黑针织皮裤 · 现场演出",
        "style": "暗黑摇滚",
        "temp": "14–22℃",
        "palette": "overcoat",
        "source_page_url": "https://atelier-nord.test/looks/077",
    },
    "083": {
        "title": "毛领短款飞行夹克 · 逛街购物",
        "style": "复古飞行夹克",
        "temp": "10–18℃",
        "palette": "tailoring",
        "source_page_url": "https://atelier-nord.test/looks/083",
    },
    "089": {
        "title": "短袖叠针织背心 · 创意通勤",
        "style": "极简叠穿",
        "temp": "20–28℃",
        "palette": "minimal",
        "source_page_url": "https://atelier-nord.test/looks/089",
    },
}


def draw_look_illustration(dest: Path, palette_name: str) -> str:
    """绘制合成几何服装廓形图，避免引入任何真实品牌原图。"""
    p = PALETTES[palette_name]
    img = Image.new("RGB", (720, 960), p["bg"])
    draw = ImageDraw.Draw(img)

    # 内框背景与地面参考线
    draw.rounded_rectangle((56, 56, 664, 904), radius=28, fill=p["card"])
    draw.line((120, 824, 600, 824), fill="#C5BFB5", width=2)

    # 上装外套与内搭几何剪影
    draw.rounded_rectangle((216, 176, 504, 492), radius=22, fill=p["outer"])
    draw.polygon([(216, 200), (156, 448), (212, 464), (244, 260)], fill=p["outer"])
    draw.polygon([(504, 200), (564, 448), (508, 464), (476, 260)], fill=p["outer"])
    draw.polygon([(312, 176), (408, 176), (384, 344), (336, 344)], fill=p["inner"])
    draw.rectangle((296, 158, 424, 192), fill=p["collar"])

    # 下装长裤 / 长裙几何剪影
    draw.rectangle((248, 486, 352, 774), fill=p["bottom"])
    draw.rectangle((368, 486, 472, 774), fill=p["bottom"])
    draw.rectangle((248, 476, 472, 536), fill=p["bottom"])

    # 鞋履剪影
    draw.rounded_rectangle((236, 774, 348, 818), radius=12, fill=p["shoe"])
    draw.rounded_rectangle((372, 774, 484, 818), radius=12, fill=p["shoe"])

    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest, format="JPEG", quality=90)
    return hashlib.sha256(dest.read_bytes()).hexdigest()


def build_fixture_library(tmp_root: Path) -> None:
    """在临时目录构建完整三库并执行正式 build_library.py 转码。"""
    fitcore.set_root(REPO_ROOT)
    real_look_ids = sorted(load_looks())

    for folder in ("looks_db", "items_db", "concepts_db", "DATA/data/images"):
        (tmp_root / folder).mkdir(parents=True, exist_ok=True)
    for folder in ("prompts", "schema"):
        shutil.copytree(REPO_ROOT / folder, tmp_root / folder)
    shutil.copy2(REPO_ROOT / "CLAUDE.md", tmp_root / "CLAUDE.md")

    palette_digests: dict[str, tuple[str, str]] = {}
    for name in PALETTES:
        rel_img = f"images/{name}.jpg"
        digest = draw_look_illustration(tmp_root / "DATA/data" / rel_img, name)
        palette_digests[name] = (rel_img, digest)

    snapshot_records = []
    look_index_lines = [
        "| ID | 风格 | 适用场景 | 温区 | 文件路径 |",
        "|---|---|---|---|---|",
    ]

    palette_cycle = ("workwear", "minimal", "tailoring", "overcoat")
    for idx, lid in enumerate(real_look_ids):
        profile = LOOK_PROFILES.get(
            lid,
            {
                "title": f"日常搭配 {lid}",
                "style": "简约日常",
                "temp": "12–20℃",
                "palette": palette_cycle[idx % len(palette_cycle)],
                "source_page_url": f"https://atelier-nord.test/looks/{lid}",
            },
        )
        rel_img, digest = palette_digests[profile["palette"]]
        src_id = f"e2e-look-{lid}"
        snapshot_records.append(
            {
                "id": src_id,
                "sha256": digest,
                "image_path": rel_img,
                "curation_status": "approved",
                "brand": "Atelier Nord",
                "source_page_url": profile["source_page_url"],
            }
        )

        card_rel = f"looks_db/{lid}.md"
        look_index_lines.append(
            f"| {lid} | {profile['style']} | 城市日常 | {profile['temp']} | {card_rel} |"
        )
        (tmp_root / card_rel).write_text(
            f'---\n'
            f'id: "{lid}"\n'
            f'type: look\n'
            f'title: "{profile["title"]}"\n'
            f'源ID: {src_id}\n'
            f'原图: "DATA/data/{rel_img}"\n'
            f'sha256: {digest[:12]}\n'
            f'---\n'
            f'# {lid} {profile["title"]}\n\n'
            f'落肩外套与高腰直筒下装组合，适合 {profile["temp"]} 出行。\n',
            encoding="utf-8",
        )

    (tmp_root / "DATA/data/snapshot.json").write_text(
        json.dumps(snapshot_records, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (tmp_root / "looks_db/index.md").write_text(
        "\n".join(look_index_lines) + "\n", encoding="utf-8"
    )
    (tmp_root / "concepts_db/index.md").write_text("# 概念库\n", encoding="utf-8")

    items_rows = [
        # Look 061 单品：覆盖「价格待补 + 品牌页」与「真实价格 + 商品页」
        (
            "ITM-204",
            "外套",
            "落肩短款牛仔工装夹克，灯芯绒翻领",
            "藏青色系",
            "深靛蓝",
            "外层·防风不保暖",
            "061",
            "Atelier Nord",
            "—",
            "—",
        ),
        (
            "ITM-205",
            "内搭",
            "细针提花圆领开衫，前襟明扣",
            "多色/拼色",
            "米白酒红提花",
            "中层·中厚",
            "061",
            "Atelier Nord",
            "1280 CNY",
            "https://shop.atelier-nord.test/items/205",
        ),
        (
            "ITM-207",
            "下装",
            "高腰宽直筒牛仔裤，裤长盖鞋面",
            "驼卡其色系",
            "卡其沙",
            "下装·中厚",
            "061",
            "Atelier Nord",
            "960 CNY",
            "—",
        ),
        # Look 063 单品（关联 Look 无 source_page_url）：回表真实产出「价格待补」+「链接待补」
        (
            "ITM-213",
            "外套",
            "宽松落肩飞行员皮夹克，罗纹收摆",
            "棕色系",
            "深棕做旧",
            "外层·防风不保暖",
            "063",
            "Studio K",
            "—",
            "—",
        ),
        (
            "ITM-216",
            "下装",
            "打褶宽松直筒羊毛西裤",
            "棕色系",
            "深棕灰",
            "下装·中厚",
            "063",
            "Studio K",
            "—",
            "—",
        ),
        # Look 071 单品：用于 0–8℃ 追问修正
        (
            "ITM-249",
            "外套",
            "立领落肩长毛呢大衣，衣长到小腿",
            "灰色系",
            "炭灰",
            "外层·厚实保暖",
            "071",
            "Atelier Nord",
            "—",
            "—",
        ),
        (
            "ITM-251",
            "下装",
            "打褶宽阔腿法兰绒西裤",
            "灰色系",
            "深灰",
            "下装·中厚",
            "071",
            "Atelier Nord",
            "1580 CNY",
            "https://shop.atelier-nord.test/items/251",
        ),
    ]

    item_index_lines = [
        "| Item ID | 品类 | 单品描述（版型+特征） | 主色_色系 | 主色_具体 | 适用温区层 | 关联 Look IDs | 品牌 | 价格 | 购买链接 | 文件路径 |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for iid, cat, desc, fam, detail, layer, looks_str, brand, price, url in items_rows:
        card_rel = f"items_db/{iid}.md"
        item_index_lines.append(
            f"| {iid} | {cat} | {desc} | {fam} | {detail} | {layer} | {looks_str} | {brand} | {price} | {url} | {card_rel} |"
        )
        (tmp_root / card_rel).write_text(
            f"---\nid: {iid}\ntype: item\n---\n{desc}\n",
            encoding="utf-8",
        )

    (tmp_root / "items_db/index.md").write_text(
        "\n".join(item_index_lines) + "\n", encoding="utf-8"
    )

    subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts/build_library.py"), "--root", str(tmp_root)],
        check=True,
    )


def extract_user_input(content) -> tuple[str, bool]:
    """提取最后一轮用户文字与是否附带合法 data:image 图片。"""
    if isinstance(content, str):
        return content, False
    text_parts: list[str] = []
    has_image = False
    if isinstance(content, list):
        for part in content:
            if not isinstance(part, dict):
                continue
            if part.get("type") == "text":
                text_parts.append(str(part.get("text") or ""))
            elif part.get("type") == "image_url":
                url = str((part.get("image_url") or {}).get("url") or "")
                if url.startswith("data:image/"):
                    has_image = True
    return " ".join(text_parts).strip(), has_image


class FakeGuideModel:
    """遵循产品线两次调用协议（===QUERY=== / ===ANSWER===）的确定性假模型。"""

    async def stream(self, messages, *, understand: bool = False):
        history = messages[1:-1]
        history_turns = len(history) // 2
        last_content = messages[-1]["content"]

        if understand:
            chunks = self._plan_understand(last_content, history_turns=history_turns)
        else:
            context = json.loads(last_content)
            chunks = self._plan_write(context, history_turns=history_turns)

        for chunk in chunks:
            yield chunk

    def _plan_understand(self, content, *, history_turns: int) -> list[str]:
        text, has_image = extract_user_input(content)

        if has_image:
            recap = "已收到你上传的牛仔夹克参考图，按 10–18℃ 给你搭一套高腰卡其宽直筒裤与提花针织叠穿。"
            payload = {
                "route": "recommend",
                "image_notes": "深靛蓝落肩短款牛仔工装夹克，深棕灯芯绒翻领",
                "query": {
                    "constraints": {"温区": "10–18℃"},
                    "look_query": {"温区": "10–18℃"},
                    "item_queries": [
                        {"品类": "外套", "主色_色系": "藏青色系"},
                        {"品类": "下装", "主色_色系": "驼卡其色系"},
                    ],
                },
            }
        elif "40℃" in text or "高温" in text:
            recap = "你想找 40℃ 高温天气下的出行搭配，我先在库里检索对应温区。"
            payload = {
                "route": "recommend",
                "image_notes": "",
                "query": {
                    "constraints": {"温区": "40℃"},
                    "look_query": {"温区": "40℃"},
                    "item_queries": [],
                },
            }
        elif "粉紫" in text or "紫色" in text:
            recap = "你想找 15℃ 穿的粉紫色系外套，我先核对单品库的颜色与版型。"
            payload = {
                "route": "recommend",
                "image_notes": "",
                "query": {
                    "constraints": {
                        "色系": ["粉紫色系"],
                        "品类": ["外套"],
                        "温区": "15℃",
                    },
                    "look_query": {"温区": "15℃"},
                    "item_queries": [{"品类": "外套", "主色_色系": "粉紫色系"}],
                },
            }
        elif history_turns > 0:
            # 0–8℃ 追问修正方案严格由后端真实传入的会话历史触发，不靠关键词兜底
            recap = (
                f"已承接前 {history_turns} 轮对话，天更冷时按 0–8℃ 为你换成厚实挡风的灰阶长款毛呢大衣方案。"
            )
            payload = {
                "route": "recommend",
                "image_notes": "",
                "query": {
                    "constraints": {"温区": "5℃"},
                    "look_query": {"温区": "0–8℃"},
                    "item_queries": [
                        {"品类": "外套", "主色_色系": "灰色系"},
                        {"品类": "下装", "主色_色系": "灰色系"},
                    ],
                },
            }
        elif text in ("谢谢", "你好", "在吗"):
            return [
                '===QUERY===\n{"route":"chat","image_notes":""}'
            ]
        else:
            recap = "按 10–18℃ 城市周末出行，给你挑了两套短外套配高腰直筒裤的耐走方案。"
            payload = {
                "route": "recommend",
                "image_notes": "",
                "query": {
                    "constraints": {"温区": "15℃"},
                    "look_query": {"温区": "10–18℃"},
                    "item_queries": [
                        {"品类": "外套"},
                        {"品类": "下装"},
                    ],
                },
            }

        return [
            recap[:12],
            recap[12:] + "\n===QU",
            "ERY===\n",
            json.dumps(payload, ensure_ascii=False),
        ]

    def _plan_write(self, context: dict, *, history_turns: int) -> list[str]:
        if context.get("route") == "chat":
            return ["不用客气，随时告诉我你要去的场景、气温或想搭的单品。"]

        query = context.get("query") or {}
        constraints = query.get("constraints") or {}
        image_notes = str(context.get("image_notes") or "")

        if constraints.get("温区") == "40℃":
            selection = {"look_ids": []}
            body = (
                "库里目前收录的搭配集中在 0–28℃ 的春秋与冬季温区，暂时没有 40℃ 极端高温方案。"
                "建议把温度条件调整到 20–28℃ 查看轻薄短袖叠穿，或在下方追问换个出行场景。"
            )
        elif "粉紫色系" in (constraints.get("色系") or []):
            selection = {
                "look_ids": ["061"],
                "alt_item_ids": ["ITM-204"],
                "styling_notes": {
                    "061": "深靛蓝短款牛仔夹克衣长到胯，敞开穿露出浅色针织内搭能提亮上半身。",
                },
            }
            body = (
                "单品库里暂时没有粉紫色系的外套，先给你列出一件同温区的**落肩短款牛仔工装夹克**作为近似色参考。"
                "深靛蓝原色牛仔硬挺有骨感，配深棕灯芯绒翻领压住领口层次，衣长到胯不会压低重心。"
            )
        elif image_notes:
            selection = {
                "look_ids": ["061"],
                "anchor_item_ids": ["ITM-204"],
                "item_ids": ["ITM-205", "ITM-207"],
                "styling_notes": {
                    "061": "牛仔工装夹克敞开穿，内层提花开衫扣中间两粒扣，卡其宽裤自然盖住鞋面。",
                },
            }
            body = (
                "围绕你上传的深靛蓝短款牛仔工装夹克，内搭选**米白酒红细针提花开衫**丰富门襟色彩面积；"
                "下装接**卡其沙高腰宽直筒牛仔裤**，用上短下长的廓形对比把腰线抬高。"
            )
        elif history_turns > 0:
            selection = {
                "look_ids": ["071"],
                "item_ids": ["ITM-249", "ITM-251"],
                "styling_notes": {
                    "071": "炭灰长毛呢大衣立领防风，内搭针织下摆收进高腰法兰绒阔腿裤里固定比例。",
                },
            }
            body = (
                "相比上一轮的薄夹克，外层换成**炭灰立领落肩长毛呢大衣**，双面羊毛呢厚实垂坠、衣长到小腿挡风；"
                "下装搭同色系**打褶宽阔腿法兰绒西裤**，纵向顺色拉长下半身线条。"
            )
        else:
            selection = {
                "look_ids": ["061", "063"],
                "item_ids": ["ITM-204", "ITM-205", "ITM-207", "ITM-213", "ITM-216"],
                "styling_notes": {
                    "061": "短款牛仔夹克衣长到胯，下接高腰宽直筒卡其裤，裤脚盖在鞋面延伸腿长。",
                    "063": "做旧皮革飞行员夹克靠罗纹下摆收住腰线，配深棕垂坠打褶西裤平衡体量。",
                },
            }
            body = (
                "第一套用**落肩短款牛仔工装夹克**叠**细针提花圆领开衫**，硬挺原色牛仔与软针织形成面料对比，"
                "下接高腰宽直筒卡其裤做到上短下长；第二套换**宽松落肩飞行员皮夹克**配**打褶宽松直筒羊毛西裤**，适合步行逛街。"
            )

        return [
            json.dumps(selection, ensure_ascii=False),
            "\n===ANS",
            "WER===\n",
            body[:28],
            body[28:],
        ]


def main() -> None:
    parser = argparse.ArgumentParser(description="Run FitMVP E2E backend with FakeGuideModel.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="fitmvp-e2e-") as tmp_dir:
        tmp_root = Path(tmp_dir)
        build_fixture_library(tmp_root)
        db_path = tmp_root / "e2e.sqlite3"
        os.environ.setdefault("CHAT_PER_MINUTE", "30")  # 同一地址连续跑多轮浏览器用例
        if phrase := os.getenv("E2E_PASSPHRASE"):
            os.environ["ACCESS_PASSPHRASE_HASH"] = hash_passphrase(phrase)
            os.environ["SESSION_SECRET"] = secrets.token_hex(32)
        app = create_app(
            root=tmp_root,
            model=FakeGuideModel(),
            db_url=f"sqlite:///{db_path.as_posix()}",
        )
        uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
