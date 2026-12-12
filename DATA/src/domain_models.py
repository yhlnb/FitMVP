from __future__ import annotations

from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field

from src.models import ColorCast, CurationStatus, VisibleCategory


# --- Controlled Vocabularies for Multi-Domain Upstream Assets (V4 alignment) ---

ItemShotType = Literal[
    "unknown",
    "packshot_white",
    "flatlay",
    "ghost_mannequin",
    "on_model_crop",
    "look_crop",
    "collage",
]

HomeCategory = Literal["furniture", "object", "lighting", "textile", "space"]
HomeShotType = Literal[
    "unknown",
    "full_product",
    "in_situ_space",
    "detail_closeup",
    "editorial_mood",
    "collage",
]

ArchBuildingType = Literal[
    "residence",
    "museum",
    "religious",
    "public",
    "commercial",
    "pavilion",
    "cultural",
    "other",
]
ArchShotType = Literal[
    "unknown",
    "exterior_full",
    "interior_space",
    "facade_detail",
    "aerial_context",
    "collage",
]

ConceptKind = Literal["aesthetic", "idea"]
ConceptSourceTier = Literal[
    "primary_book",
    "academic_encyclopedia",
    "museum_archive",
    "curated_media",
]

PersonDomain = Literal[
    "arch",
    "home",
    "fashion",
    "music",
    "art",
    "film",
    "philosophy",
    "multi",
]

DomainRejectReason = Literal[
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
]


class BookSource(BaseModel):
    """Structured book / primary-text citation for book-curated concepts and persons."""

    title: str
    author: str
    year: Optional[int] = None
    edition_or_isbn: str = ""
    chapter_or_page: str = ""
    key_takeaway: str = ""


class ItemAssetRecord(BaseModel):
    """Upstream single-item product asset (recommendable entity -> FitMVP items_db / ITM-).

    Stores strictly objective product & visual metadata (no styling judgments).
    """

    id: str
    product_name: str
    category: VisibleCategory
    brand: str
    brand_slug: str
    season: str = "unknown"
    sku_code: str = ""
    materials_raw: str = ""
    color_name_raw: str = ""
    price_amount: Optional[float] = None
    price_currency: str = ""
    product_url: str = ""
    source_look_id: str = ""
    source_look_sha256: str = ""
    crop_bbox: Optional[List[int]] = None
    tags: List[str] = Field(default_factory=list)
    dominant_colors: List[str] = Field(default_factory=list)
    color_families: List[str] = Field(default_factory=list)
    image_path: str
    image_url: str
    thumb_path: str
    thumb_url: str
    original_image_url: str
    source_page_url: str
    source: str
    license_note: str = ""
    width: int
    height: int
    aspect_ratio: float
    file_size_bytes: int
    sha256: str
    dhash: str
    snapshot_at: str
    recommendable: Literal[True] = True
    # --- Curation / Quality Gate ---
    curation_status: CurationStatus = "unreviewed"
    item_shot_type: ItemShotType = "unknown"
    color_cast: ColorCast = "unknown"
    color_reliable: Optional[bool] = None
    fact_verified: bool = False
    reject_reason: str = ""
    quality_score: Optional[int] = None
    curation_notes: str = ""
    curated_at: Optional[str] = None
    curated_by: str = ""
    downstream_refs: Dict[str, str] = Field(default_factory=dict)


class HomeAssetRecord(BaseModel):
    """Upstream home/object/space asset (recommendable entity -> FitMVP home_db / HOM-)."""

    id: str
    title: str
    title_en: str = ""
    home_category: HomeCategory
    designer: str = ""
    brand: str = ""
    brand_slug: str
    materials: List[str] = Field(default_factory=list)
    year: Optional[int] = None
    origin_country: str = ""
    dimensions_spec: str = ""
    tags: List[str] = Field(default_factory=list)
    dominant_colors: List[str] = Field(default_factory=list)
    color_families: List[str] = Field(default_factory=list)
    image_path: str
    image_url: str
    thumb_path: str
    thumb_url: str
    original_image_url: str
    source_page_url: str
    source: str
    license_note: str = ""
    width: int
    height: int
    aspect_ratio: float
    file_size_bytes: int
    sha256: str
    dhash: str
    snapshot_at: str
    recommendable: Literal[True] = True
    # --- Curation / Quality Gate ---
    curation_status: CurationStatus = "unreviewed"
    shot_type: HomeShotType = "unknown"
    color_cast: ColorCast = "unknown"
    color_reliable: Optional[bool] = None
    fact_verified: bool = False
    reject_reason: str = ""
    quality_score: Optional[int] = None
    curation_notes: str = ""
    curated_at: Optional[str] = None
    curated_by: str = ""
    downstream_refs: Dict[str, str] = Field(default_factory=dict)


class ArchAssetRecord(BaseModel):
    """Upstream architecture asset (recommendable entity -> FitMVP arch_db / ARC-)."""

    id: str
    title: str
    title_en: str = ""
    architect: str
    architect_slug: str
    location_city: str
    location_country: str
    building_type: ArchBuildingType = "other"
    materials: List[str] = Field(default_factory=list)
    year_completed: Optional[int] = None
    tags: List[str] = Field(default_factory=list)
    dominant_colors: List[str] = Field(default_factory=list)
    color_families: List[str] = Field(default_factory=list)
    image_path: str
    image_url: str
    thumb_path: str
    thumb_url: str
    original_image_url: str
    source_page_url: str
    reference_urls: List[str] = Field(default_factory=list)
    source: str
    license_note: str = ""
    width: int
    height: int
    aspect_ratio: float
    file_size_bytes: int
    sha256: str
    dhash: str
    snapshot_at: str
    recommendable: Literal[True] = True
    # --- Curation / Quality Gate ---
    curation_status: CurationStatus = "unreviewed"
    shot_type: ArchShotType = "unknown"
    color_cast: ColorCast = "unknown"
    color_reliable: Optional[bool] = None
    fact_verified: bool = False
    reject_reason: str = ""
    quality_score: Optional[int] = None
    curation_notes: str = ""
    curated_at: Optional[str] = None
    curated_by: str = ""
    downstream_refs: Dict[str, str] = Field(default_factory=dict)


class ConceptAssetRecord(BaseModel):
    """Book-curated aesthetic concept (hub) or philosophical idea (explanation-only).

    Neither aesthetic hubs nor philosophical ideas are directly recommended as standalone items;
    ideas are strictly explanation-only in FitMVP V4.
    """

    id: str
    concept_kind: ConceptKind
    title: str
    aliases: List[str] = Field(default_factory=list)
    tag_aliases: List[str] = Field(default_factory=list)
    origin_era: str = ""
    origin_region: str = ""
    primary_domains: List[str] = Field(default_factory=list)
    factual_summary: str
    domain_manifestations: Dict[str, str] = Field(default_factory=dict)
    source_books: List[BookSource] = Field(default_factory=list)
    source_urls: List[str] = Field(default_factory=list)
    source_tier: ConceptSourceTier = "primary_book"
    related_concept_ids: List[str] = Field(default_factory=list)
    sha256: str
    snapshot_at: str
    recommendable: Literal[False] = False
    # --- Curation / Quality Gate ---
    curation_status: CurationStatus = "unreviewed"
    fact_verified: bool = False
    reject_reason: str = ""
    quality_score: Optional[int] = None
    curation_notes: str = ""
    curated_at: Optional[str] = None
    curated_by: str = ""
    downstream_refs: Dict[str, str] = Field(default_factory=dict)


class PersonAssetRecord(BaseModel):
    """Independent person imagery-anchor asset (-> FitMVP concepts_db / PER-).

    Hard contract aligned with FitMVP V4: persons act as descriptive imagery anchors
    ('in the spirit of X') and are NEVER recommended independently.
    """

    id: str
    name: str
    aliases: List[str] = Field(default_factory=list)
    primary_domain: PersonDomain
    nationality: str = ""
    active_era: str = ""
    factual_bio: str
    notable_works: List[str] = Field(default_factory=list)
    related_concept_ids: List[str] = Field(default_factory=list)
    source_books: List[BookSource] = Field(default_factory=list)
    source_urls: List[str] = Field(default_factory=list)
    sha256: str
    snapshot_at: str
    recommendable: Literal[False] = False
    role_in_graph: Literal["imagery_anchor"] = "imagery_anchor"
    # --- Curation / Quality Gate ---
    curation_status: CurationStatus = "unreviewed"
    fact_verified: bool = False
    reject_reason: str = ""
    quality_score: Optional[int] = None
    curation_notes: str = ""
    curated_at: Optional[str] = None
    curated_by: str = ""
    downstream_refs: Dict[str, str] = Field(default_factory=dict)
