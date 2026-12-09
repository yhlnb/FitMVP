from __future__ import annotations

from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field


CurationStatus = Literal["unreviewed", "approved", "featured", "rejected", "archived"]
ShotType = Literal[
    "unknown",
    "full_body",
    "three_quarter",
    "half_body",
    "closeup_detail",
    "flatlay_product",
    "editorial_mood",
    "multi_person",
    "collage",
]
SourceContext = Literal["unknown", "runway", "lookbook", "campaign", "pdp_on_model"]
ViewAngle = Literal["unknown", "front", "three_quarter", "side", "back"]
VisibleCategory = Literal["outerwear", "top", "bottom", "footwear", "bag_accessory"]
ColorCast = Literal["unknown", "none", "warm", "cool", "bw", "heavy_filter"]


class LookRecord(BaseModel):
    id: str
    brand: str
    brand_slug: str
    source: str
    season: str = "unknown"
    collection: str = ""
    look_number: Optional[int] = None
    gender: str = "unisex"
    styles: List[str] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)
    dominant_colors: List[str] = Field(default_factory=list)
    color_families: List[str] = Field(default_factory=list)
    image_path: str
    image_url: str
    thumb_path: str
    thumb_url: str
    original_image_url: str
    source_page_url: str
    width: int
    height: int
    aspect_ratio: float
    file_size_bytes: int
    sha256: str
    dhash: str
    snapshot_at: str
    # --- Curation / Triage metadata (upstream quality gate for FitMVP) ---
    curation_status: CurationStatus = "unreviewed"
    shot_type: ShotType = "unknown"
    reject_reason: str = ""
    quality_score: Optional[int] = None
    curation_notes: str = ""
    curated_at: Optional[str] = None
    curated_by: str = ""
    downstream_refs: Dict[str, str] = Field(default_factory=dict)
    # --- Curation schema v2: per-image objective visual fields ---
    source_context: SourceContext = "unknown"
    view_angle: ViewAngle = "unknown"
    visible_categories: List[VisibleCategory] = Field(default_factory=list)
    color_reliable: Optional[bool] = None
    color_cast: ColorCast = "unknown"


class CurationUpdateRequest(BaseModel):
    curation_status: Optional[CurationStatus] = None
    shot_type: Optional[ShotType] = None
    source_context: Optional[SourceContext] = None
    view_angle: Optional[ViewAngle] = None
    visible_categories: Optional[List[VisibleCategory]] = None
    color_reliable: Optional[bool] = None
    color_cast: Optional[ColorCast] = None
    reject_reason: Optional[str] = None
    quality_score: Optional[int] = Field(default=None, ge=1, le=5)
    curation_notes: Optional[str] = None
    curated_by: Optional[str] = None
    downstream_refs: Optional[Dict[str, str]] = None


class PaginatedLooksResponse(BaseModel):
    total: int
    page: int
    page_size: int
    total_pages: int
    items: List[LookRecord]


class FacetBucket(BaseModel):
    value: str
    count: int


class FacetsResponse(BaseModel):
    total_looks: int
    ready_looks: int = 0
    brands: List[FacetBucket]
    sources: List[FacetBucket]
    styles: List[FacetBucket]
    tags: List[FacetBucket]
    seasons: List[FacetBucket]
    genders: List[FacetBucket]
    color_families: List[FacetBucket]
    curation_statuses: List[FacetBucket] = Field(default_factory=list)
    shot_types: List[FacetBucket] = Field(default_factory=list)


class StatsResponse(BaseModel):
    total_looks: int
    ready_looks: int = 0
    total_brands: int
    total_sources: int
    avg_width: float
    avg_height: float
    total_image_size_mb: float
    by_brand: Dict[str, int]
    by_style: Dict[str, int]
    by_season: Dict[str, int]
    by_curation_status: Dict[str, int] = Field(default_factory=dict)
    by_shot_type: Dict[str, int] = Field(default_factory=dict)
    snapshot_at: Optional[str] = None
