from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List


ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
IMAGES_DIR = DATA_DIR / "images"
THUMBS_DIR = DATA_DIR / "thumbs"
DB_PATH = DATA_DIR / "snapshot.db"
JSON_SNAPSHOT_PATH = DATA_DIR / "snapshot.json"
MANIFEST_PATH = DATA_DIR / "manifest.json"
PROBE_REPORT_PATH = DATA_DIR / "probe_report.json"
CURATION_LEDGER_PATH = DATA_DIR / "curation_ledger.json"
DOMAIN_CURATION_LEDGER_PATH = DATA_DIR / "domain_curation_ledger.json"
HOME_SNAPSHOT_PATH = DATA_DIR / "home_snapshot.json"
ARCH_SNAPSHOT_PATH = DATA_DIR / "arch_snapshot.json"
CONCEPTS_SNAPSHOT_PATH = DATA_DIR / "concepts_snapshot.json"
PERSONS_SNAPSHOT_PATH = DATA_DIR / "persons_snapshot.json"
ITEMS_SNAPSHOT_PATH = DATA_DIR / "items_snapshot.json"

# --- Multi-domain upstream asset vocabularies (V4 expansion) ---
DOMAIN_NAMES = ("items", "home", "arch", "concepts", "persons")

ITEM_SHOT_TYPES = (
    "unknown",
    "packshot_white",
    "flatlay",
    "ghost_mannequin",
    "on_model_crop",
    "look_crop",
    "collage",
)

HOME_CATEGORIES = ("furniture", "object", "lighting", "textile", "space")
HOME_CATEGORY_TO_FITMVP = {
    "furniture": "家具",
    "object": "器物",
    "lighting": "灯具",
    "textile": "织物",
    "space": "空间",
}
HOME_SHOT_TYPES = (
    "unknown",
    "full_product",
    "in_situ_space",
    "detail_closeup",
    "editorial_mood",
    "collage",
)

ARCH_BUILDING_TYPES = (
    "residence",
    "museum",
    "religious",
    "public",
    "commercial",
    "pavilion",
    "cultural",
    "other",
)
ARCH_SHOT_TYPES = (
    "unknown",
    "exterior_full",
    "interior_space",
    "facade_detail",
    "aerial_context",
    "collage",
)

CONCEPT_KINDS = ("aesthetic", "idea")
CONCEPT_KIND_TO_FITMVP = {
    "aesthetic": "审美概念 (AES)",
    "idea": "思想概念 (IDEA · 只作解释)",
}
CONCEPT_SOURCE_TIERS = (
    "primary_book",
    "academic_encyclopedia",
    "museum_archive",
    "curated_media",
)

PERSON_DOMAINS = ("arch", "home", "fashion", "music", "art", "film", "philosophy", "multi")
PERSON_DOMAIN_TO_FITMVP = {
    "arch": "建筑",
    "home": "家居",
    "fashion": "穿搭",
    "music": "音乐",
    "art": "艺术",
    "film": "电影",
    "philosophy": "哲学",
    "multi": "跨领域",
}

DOMAIN_REJECT_REASONS = (
    "",
    "low_visibility",
    "heavy_crop",
    "duplicate_visual",
    "text_overlay",
    "watermark",
    "unverifiable_fact",
    "missing_book_reference",
    "marketing_buzzword",
    "too_vague",
    "duplicate_concept",
    "off_domain",
    "other",
)

# Wider aspect tolerance for landscape architecture & interior space photography
DOMAIN_MIN_LONG_EDGE = 700
DOMAIN_MIN_SHORT_EDGE = 400
DOMAIN_MAX_ASPECT_RATIO = 2.60
DOMAIN_MIN_ASPECT_RATIO = 0.35

WIKI_DIR = ROOT_DIR / "wiki"
WIKI_LOG_PATH = WIKI_DIR / "log.md"
EVAL_DIR = ROOT_DIR / "eval"
EVAL_LOG_PATH = EVAL_DIR / "eval-log.md"
EVAL_CASES_DIR = EVAL_DIR / "cases"

BANNED_FLUFF_WORDS = (
    "松弛感拉满",
    "松弛感",
    "高级感",
    "百搭",
    "显气质",
    "轻松拿捏",
    "氛围感十足",
)

# Curation / Triage controlled vocabularies (upstream quality gate for FitMVP)
CURATION_STATUSES = (
    "unreviewed",
    "approved",
    "featured",
    "rejected",
    "archived",
)
READY_CURATION_STATUSES = ("approved", "featured")

SHOT_TYPES = (
    "unknown",
    "full_body",
    "three_quarter",
    "half_body",
    "closeup_detail",
    "flatlay_product",
    "editorial_mood",
    "multi_person",
    "collage",
)

REJECT_REASONS = (
    "",
    "flatlay_product",
    "blog_cover",
    "closeup_only",
    "heavy_crop",
    "low_visibility",
    "duplicate_visual",
    "non_outfit",
    "text_overlay",
    "watermark",
    "unwearable_runway",
    "other",
)

# --- Curation schema v2: per-image objective visual fields (see wiki/schema/curation.md §六) ---
CURATION_SCHEMA_VERSION = 2

SOURCE_CONTEXTS = (
    "unknown",
    "runway",
    "lookbook",
    "campaign",
    "pdp_on_model",
)

VIEW_ANGLES = (
    "unknown",
    "front",
    "three_quarter",
    "side",
    "back",
)

# English codes ↔ FitMVP items_db 品类 (外套 / 内搭 / 下装 / 鞋履 / 包袋配饰)
VISIBLE_CATEGORIES = (
    "outerwear",
    "top",
    "bottom",
    "footwear",
    "bag_accessory",
)
VISIBLE_CATEGORY_TO_FITMVP = {
    "outerwear": "外套",
    "top": "内搭",
    "bottom": "下装",
    "footwear": "鞋履",
    "bag_accessory": "包袋配饰",
}

COLOR_CASTS = (
    "unknown",
    "none",
    "warm",
    "cool",
    "bw",
    "heavy_filter",
)
# Casts under which garment colour can never be trusted for FitMVP 色系 matching
UNRELIABLE_COLOR_CASTS = ("bw", "heavy_filter")

USER_AGENT ="PersonalLookbookArchiveBot/1.0 (+local personal inspiration snapshot; polite rate-limited)"
REQUEST_TIMEOUT_SEC = 20.0
MIN_REQUEST_INTERVAL_SEC = 0.6
MAX_RETRIES = 2

# Quality filtering thresholds
MIN_LONG_EDGE = 750
MIN_SHORT_EDGE = 450
MAX_ASPECT_RATIO = 1.65  # exclude wide banners/headers
MIN_ASPECT_RATIO = 0.35  # exclude ultra-tall slivers
THUMB_WIDTH = 480
THUMB_QUALITY = 82
DHASH_MAX_DISTANCE = 5  # perceptual near-duplicate threshold

TARGET_TOTAL_LOOKS = 500


@dataclass(frozen=True)
class BrandSpec:
    slug: str
    name: str
    source: str
    base_url: str
    probe_urls: List[str]
    styles: List[str]
    base_tags: List[str]
    tier: str
    default_gender: str = "unisex"
    target_quota: int = 75


BRAND_SPECS: List[BrandSpec] = [
    # --- Japanese Minimalist / Clean Fit ---
    BrandSpec(
        slug="auralee",
        name="Auralee",
        source="auralee_official",
        base_url="https://auralee.jp",
        probe_urls=[
            "https://auralee.jp/collection/",
            "https://auralee.jp/projects/",
        ],
        styles=["minimalist", "daily_ootd", "japanese_clean"],
        base_tags=["auralee", "minimalist", "japanese_clean", "relaxed", "fabric_forward"],
        tier="core",
        target_quota=90,
    ),
    BrandSpec(
        slug="comoli",
        name="COMOLI",
        source="comoli_official",
        base_url="https://www.comoli.jp",
        probe_urls=[
            "https://www.comoli.jp/look/",
            "https://www.comoli.jp/",
        ],
        styles=["minimalist", "daily_ootd", "japanese_clean"],
        base_tags=["comoli", "minimalist", "japanese_clean", "fluid_silhouette", "city_boy"],
        tier="japanese_minimal",
        target_quota=65,
    ),
    BrandSpec(
        slug="aton",
        name="ATON",
        source="aton_official",
        base_url="https://aton-tokyo.com",
        probe_urls=[
            "https://aton-tokyo.com/lookbook/",
            "https://aton-tokyo.com/collection/",
            "https://aton-tokyo.com/",
        ],
        styles=["minimalist", "daily_ootd", "japanese_clean"],
        base_tags=["aton", "minimalist", "japanese_clean", "clean_fit", "essential"],
        tier="japanese_minimal",
        target_quota=65,
    ),
    BrandSpec(
        slug="graphpaper",
        name="Graphpaper",
        source="graphpaper_official",
        base_url="https://graphpaper-tokyo.com",
        probe_urls=[
            "https://graphpaper-tokyo.com/pages/collection",
            "https://graphpaper-tokyo.com/blogs/collection",
            "https://graphpaper-tokyo.com/",
        ],
        styles=["minimalist", "daily_ootd", "japanese_clean"],
        base_tags=["graphpaper", "minimalist", "japanese_clean", "oversized", "modern_basic"],
        tier="japanese_minimal",
        target_quota=65,
    ),
    BrandSpec(
        slug="yoke",
        name="YOKE",
        source="yoke_official",
        base_url="https://www.yoketokyo.com",
        probe_urls=[
            "https://www.yoketokyo.com/collection",
            "https://www.yoketokyo.com/",
        ],
        styles=["minimalist", "daily_ootd", "japanese_clean"],
        base_tags=["yoke", "minimalist", "japanese_clean", "layering", "muted_tones"],
        tier="japanese_minimal",
        target_quota=65,
    ),
    BrandSpec(
        slug="ssstein",
        name="ssstein",
        source="ssstein_official",
        base_url="https://ssstein.com",
        probe_urls=[
            "https://ssstein.com/pages/lookbook",
            "https://ssstein.com/blogs/lookbook",
            "https://ssstein.com/",
        ],
        styles=["minimalist", "daily_ootd", "japanese_clean"],
        base_tags=["ssstein", "stein", "minimalist", "japanese_clean", "structured_relaxed"],
        tier="japanese_minimal",
        target_quota=65,
    ),
    # --- Scandinavian / Contemporary Minimalist ---
    BrandSpec(
        slug="our_legacy",
        name="Our Legacy",
        source="ourlegacy_official",
        base_url="https://www.ourlegacy.com",
        probe_urls=[
            "https://www.ourlegacy.com/runways",
            "https://www.ourlegacy.com/collections",
            "https://www.ourlegacy.com/",
        ],
        styles=["minimalist", "daily_ootd", "scandinavian_minimal"],
        base_tags=["our_legacy", "minimalist", "scandinavian", "contemporary", "textured"],
        tier="core",
        target_quota=90,
    ),
    BrandSpec(
        slug="mfpen",
        name="mfpen",
        source="mfpen_official",
        base_url="https://mfpen.com",
        probe_urls=[
            "https://mfpen.com/pages/lookbook",
            "https://mfpen.com/pages/collections",
            "https://mfpen.com/collections/all",
            "https://mfpen.com/",
        ],
        styles=["minimalist", "daily_ootd", "scandinavian_minimal"],
        base_tags=["mfpen", "minimalist", "scandinavian", "relaxed_tailoring", "copenhagen"],
        tier="scandinavian_minimal",
        target_quota=65,
    ),
    BrandSpec(
        slug="studio_nicholson",
        name="Studio Nicholson",
        source="studionicholson_official",
        base_url="https://www.studionicholson.com",
        probe_urls=[
            "https://www.studionicholson.com/pages/lookbooks",
            "https://www.studionicholson.com/blogs/lookbooks",
            "https://www.studionicholson.com/",
        ],
        styles=["minimalist", "daily_ootd", "scandinavian_minimal"],
        base_tags=["studio_nicholson", "minimalist", "modular_wardrobe", "architectural"],
        tier="scandinavian_minimal",
        target_quota=65,
    ),
    BrandSpec(
        slug="sefr",
        name="Séfr",
        source="sefr_official",
        base_url="https://www.sefr-online.com",
        probe_urls=[
            "https://www.sefr-online.com/pages/lookbook",
            "https://www.sefr-online.com/pages/collections",
            "https://www.sefr-online.com/",
        ],
        styles=["minimalist", "daily_ootd", "scandinavian_minimal"],
        base_tags=["sefr", "minimalist", "scandinavian", "retro_tailoring"],
        tier="scandinavian_minimal",
        target_quota=55,
    ),
    BrandSpec(
        slug="sunflower",
        name="Sunflower",
        source="sunflower_official",
        base_url="https://hellosunflower.com",
        probe_urls=[
            "https://hellosunflower.com/pages/lookbook",
            "https://hellosunflower.com/pages/collections",
            "https://hellosunflower.com/",
        ],
        styles=["minimalist", "daily_ootd", "scandinavian_minimal"],
        base_tags=["sunflower", "minimalist", "scandinavian", "menswear_classic"],
        tier="scandinavian_minimal",
        target_quota=55,
    ),
    BrandSpec(
        slug="margaret_howell",
        name="Margaret Howell",
        source="margarethowell_official",
        base_url="https://www.margarethowell.co.uk",
        probe_urls=[
            "https://www.margarethowell.co.uk/collections",
            "https://www.margarethowell.co.uk/",
        ],
        styles=["minimalist", "daily_ootd", "british_minimal"],
        base_tags=["margaret_howell", "minimalist", "british_classic", "timeless"],
        tier="scandinavian_minimal",
        target_quota=55,
    ),
    # --- American Prep / Ivy / Heritage ---
    BrandSpec(
        slug="ralph_lauren",
        name="Ralph Lauren",
        source="ralphlauren_official",
        base_url="https://www.ralphlauren.com",
        probe_urls=[
            "https://www.ralphlauren.com/brands-polo-ralph-lauren-men-lookbook",
            "https://www.ralphlauren.com/",
        ],
        styles=["ivy_prep", "classic_heritage", "daily_ootd"],
        base_tags=["ralph_lauren", "ivy_prep", "old_money", "american_classic"],
        tier="core",
        target_quota=75,
    ),
    BrandSpec(
        slug="j_press",
        name="J.Press",
        source="jpress_official",
        base_url="https://jpressonline.com",
        probe_urls=[
            "https://jpressonline.com/pages/lookbook",
            "https://jpressonline.com/blogs/lookbook",
            "https://jpressonline.com/",
        ],
        styles=["ivy_prep", "classic_heritage", "daily_ootd"],
        base_tags=["j_press", "ivy_league", "trad", "preppy", "heritage"],
        tier="core",
        target_quota=75,
    ),
    BrandSpec(
        slug="j_press_jp",
        name="J.Press Originals",
        source="jpress_jp_official",
        base_url="https://www.jpress.jp",
        probe_urls=[
            "https://www.jpress.jp/lookbook/",
            "https://www.jpress.jp/",
        ],
        styles=["ivy_prep", "classic_heritage", "daily_ootd"],
        base_tags=["j_press", "japanese_ivy", "ivy_prep", "trad"],
        tier="ivy_prep",
        target_quota=65,
    ),
    BrandSpec(
        slug="drakes",
        name="Drake's",
        source="drakes_official",
        base_url="https://www.drakes.com",
        probe_urls=[
            "https://www.drakes.com/blogs/news",
            "https://www.drakes.com/pages/lookbooks",
            "https://www.drakes.com/",
        ],
        styles=["ivy_prep", "classic_heritage", "daily_ootd"],
        base_tags=["drakes", "ivy_prep", "relaxed_tailoring", "old_money", "smart_casual"],
        tier="ivy_prep",
        target_quota=65,
    ),
    BrandSpec(
        slug="noah",
        name="Noah",
        source="noah_official",
        base_url="https://noahny.com",
        probe_urls=[
            "https://noahny.com/blogs/lookbooks",
            "https://noahny.com/pages/lookbooks",
            "https://noahny.com/",
        ],
        styles=["ivy_prep", "classic_heritage", "daily_ootd"],
        base_tags=["noah", "ivy_prep", "east_coast_prep", "casual_heritage"],
        tier="ivy_prep",
        target_quota=60,
    ),
    BrandSpec(
        slug="aime_leon_dore",
        name="Aimé Leon Dore",
        source="ald_official",
        base_url="https://www.aimeleondore.com",
        probe_urls=[
            "https://www.aimeleondore.com/blogs/news",
            "https://www.aimeleondore.com/",
        ],
        styles=["ivy_prep", "classic_heritage", "daily_ootd"],
        base_tags=["aime_leon_dore", "ivy_prep", "new_york_prep", "smart_casual"],
        tier="ivy_prep",
        target_quota=60,
    ),
    # --- Intellectual Minimalist / Designer ---
    BrandSpec(
        slug="prada",
        name="Prada",
        source="prada_official",
        base_url="https://www.prada.com",
        probe_urls=[
            "https://www.prada.com/ww/en/pradasphere/fashion-shows.html",
            "https://www.prada.com/",
        ],
        styles=["intellectual_luxury", "designer_minimal", "minimalist"],
        base_tags=["prada", "intellectual_luxury", "designer_minimal", "sharp_tailoring"],
        tier="core",
        target_quota=75,
    ),
    BrandSpec(
        slug="lemaire",
        name="Lemaire",
        source="lemaire_official",
        base_url="https://www.lemaire.fr",
        probe_urls=[
            "https://www.lemaire.fr/pages/collections",
            "https://www.lemaire.fr/pages/lookbook",
            "https://www.lemaire.fr/",
        ],
        styles=["intellectual_luxury", "designer_minimal", "minimalist", "daily_ootd"],
        base_tags=["lemaire", "parisian_minimal", "intellectual_luxury", "muted_tones", "layering"],
        tier="designer_minimal",
        target_quota=75,
    ),
    BrandSpec(
        slug="jil_sander",
        name="Jil Sander",
        source="jilsander_official",
        base_url="https://www.jilsander.com",
        probe_urls=[
            "https://www.jilsander.com/en-us/collections/",
            "https://www.jilsander.com/",
        ],
        styles=["intellectual_luxury", "designer_minimal", "minimalist"],
        base_tags=["jil_sander", "designer_minimal", "pure_minimal", "architectural"],
        tier="designer_minimal",
        target_quota=65,
    ),
]

BRAND_MAP: Dict[str, BrandSpec] = {b.slug: b for b in BRAND_SPECS}
