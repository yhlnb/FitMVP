from __future__ import annotations

import gzip

from src.pipeline.retail_probe import (
    RETAIL_SITES,
    brand_aliases,
    detect_bot_vendors,
    extract_product_facts,
    extract_sitemap_locs,
    is_product_path,
    is_sitemap_index,
    match_brand_name,
    match_brand_urls,
    match_brands,
    maybe_gunzip,
    parse_robots,
    pick_product_urls,
    rank_child_sitemaps,
    select_sites,
    split_brand_hits,
    summarize,
)


def test_site_list_is_design_v7_section_five_plus_farfetch():
    slugs = {s.slug for s in RETAIL_SITES}
    assert len(RETAIL_SITES) == len(slugs) == 30
    assert len(slugs - {"farfetch"}) == 29
    assert {s.category for s in RETAIL_SITES} == {"platform", "boutique", "department", "off_price"}


def test_parse_robots_reads_sitemaps_and_global_disallow():
    open_robots = parse_robots("User-agent: *\nDisallow: /cart\nCrawl-delay: 5\nSitemap: https://x.com/sm.xml\n")
    assert open_robots["sitemaps"] == ["https://x.com/sm.xml"]
    assert open_robots["crawl_delay"] == 5.0
    assert open_robots["root_allowed_for_bot"] is True

    closed = parse_robots("User-agent: Googlebot\nAllow: /\n\nUser-agent: *\nDisallow: /\n")
    assert closed["root_allowed_for_bot"] is False


def test_detect_bot_vendors_from_headers_and_cookies():
    assert detect_bot_vendors({"Server": "cloudflare", "CF-RAY": "abc"}) == ["cloudflare"]
    assert detect_bot_vendors({"Set-Cookie": "_abck=1; bm_sz=2"}) == ["akamai"]
    assert detect_bot_vendors({"Server": "nginx", "Content-Type": "text/html"}) == []


def test_sitemap_parsing_and_ranking():
    idx = (
        '<?xml version="1.0"?><sitemapindex><sitemap><loc>https://x.com/sm-pages.xml</loc></sitemap>'
        "<sitemap><loc>https://x.com/sm-products-1.xml</loc></sitemap>"
        "<sitemap><loc><![CDATA[https://x.com/sm-designers.xml]]></loc></sitemap></sitemapindex>"
    )
    assert is_sitemap_index(idx)
    locs = extract_sitemap_locs(idx)
    assert locs[2] == "https://x.com/sm-designers.xml"
    assert rank_child_sitemaps(locs)[:2] == ["https://x.com/sm-products-1.xml", "https://x.com/sm-designers.xml"]
    # filter / navigation sitemaps are not product sitemaps; a site hint wins over name guessing
    noisy = ["https://n.com/brand-filter-sitemap-1.xml", "https://n.com/navigation-sitemap.xml", "https://n.com/product-sitemap-1.xml"]
    assert rank_child_sitemaps(noisy)[0] == "https://n.com/product-sitemap-1.xml"
    regional = ["https://m.com/sitemaps/de_designer_bio_part_1.xml", "https://m.com/sitemaps/AT_de_Part1.xml", "https://m.com/sitemaps/US_en_Part1.xml"]
    assert rank_child_sitemaps(regional, "US_en_Part")[:2] == [regional[2], regional[0]]
    assert not is_sitemap_index("<urlset><url><loc>https://x.com/a</loc></url></urlset>")


def test_maybe_gunzip_handles_compressed_and_plain():
    assert maybe_gunzip(gzip.compress(b"<urlset/>")) == b"<urlset/>"
    assert maybe_gunzip(b"<urlset/>") == b"<urlset/>"


def test_pick_product_urls_keeps_same_site_product_paths_spread_out():
    urls = [f"https://www.x.com/en-us/men/product/brand/item-{i}/{i}" for i in range(30)]
    urls += ["https://www.x.com/en-us/about", "https://other.com/product/a/b"]
    picked = pick_product_urls(urls, "www.x.com", limit=3)
    assert len(picked) == 3
    assert picked[0].endswith("item-0/0") and picked[1] != picked[0]
    assert all("x.com/en-us/men/product" in u for u in picked)
    assert pick_product_urls(["https://www.x.com/en-us/about"], "www.x.com") == []


def test_brand_matching_uses_word_boundaries():
    aliases = brand_aliases("Our Legacy", "our_legacy")
    assert "our-legacy" in aliases and "ourlegacy" in aliases
    brands = [("our_legacy", "Our Legacy", aliases), ("aton", "ATON", brand_aliases("ATON", "aton"))]
    assert match_brands("https://x.com/designers/our-legacy", brands) == ["our_legacy"]
    # 'aton' inside 'balenciaga-skeleton' must not count
    assert match_brands("https://x.com/product/skeletons-and-baton", brands) == []
    assert match_brands("https://x.com/designers/aton/", brands) == ["aton"]


def test_extract_product_facts_from_jsonld():
    html = """<html><head><script type="application/ld+json">
    {"@context":"https://schema.org","@type":"Product","name":"Wool Coat","brand":{"@type":"Brand","name":"Auralee"},
     "image":["https://img/x.jpg"],"offers":{"@type":"Offer","price":"1250.00","priceCurrency":"USD"}}
    </script></head><body></body></html>"""
    f = extract_product_facts(html)
    assert f["jsonld_product"] is True
    assert (f["price"], f["currency"], f["price_source"]) == ("1250.00", "USD", "jsonld")
    assert f["brand"] == "Auralee" and f["image"] == "https://img/x.jpg"


def test_extract_product_facts_falls_back_to_meta_then_reports_missing():
    meta_html = (
        '<html><head><meta property="og:title" content="Shirt"/>'
        '<meta property="product:price:amount" content="300"/>'
        '<meta property="product:price:currency" content="EUR"/></head></html>'
    )
    f = extract_product_facts(meta_html)
    assert (f["price"], f["currency"], f["price_source"], f["title"]) == ("300", "EUR", "meta", "Shirt")

    spa = '<html><body><div id="root"></div><script id="__NEXT_DATA__">{}</script></body></html>'
    g = extract_product_facts(spa)
    assert g["price"] is None and g["has_next_data"] is True


def _res(products, robots_ok=True, home_blocked=None):
    return {
        "robots": {"status": 200, "root_allowed_for_bot": robots_ok},
        "home": {"blocked": home_blocked},
        "products": products,
        "library_brands_seen": ["auralee"],
    }


def test_summarize_scores_open_stable_site_full_and_blocked_site_low():
    ok = {"robots_allowed": True, "blocked": None, "price": "10", "price_source": "jsonld"}
    full = summarize(_res([ok, dict(ok), dict(ok)]))
    assert full["crawlability_score"] == 5 and full["structure_stable"] is True

    blocked = {"robots_allowed": True, "blocked": "http_403"}
    low = summarize(_res([blocked], home_blocked="http_403"))
    assert low["crawlability_score"] == 1 and low["price_in_html"] == "0/1"

    disallowed = summarize(_res([{"robots_allowed": False, "blocked": "disallowed_by_robots_txt"}], robots_ok=False))
    assert disallowed["robots_allow_products"] is False


def test_is_product_path_accepts_pdp_shapes_and_rejects_listing_pages():
    for path in (
        "/en-us/women/product/hereu/brown-loafers/19556341",
        "/products/play-t-shirt-white",
        "/women/p/left-on-friday/sunday-top/646683",
        "/s/barbour-jacket/7712345",
        "/en-us/sal0365037pin.html",
        "/product/rag-bone/-depot-jacket/_/VRB545/product.lc",
        "/US/en/product/polo-ralph-lauren-suede-mini-dress_R04689718/",
        "/men/brands/ader-error/product-69-layered-wrinkle-pants-beige",
        "/us/en/women/the-row-ophelia-wool-and-cashmere-sweater-black-p00609826",
        "/berlin-illesteva/vp/v=1/1512702685.htm",
        "/shopping/men/malo-knitted-polo-shirt-item-41714894.aspx",
    ):
        assert is_product_path(path), path
    for path in (
        "/women/products/sale",
        "/women/products/designer/bottega-veneta/bags",
        "/brands/item-m6--10003095",
        "/ci/lp/shopbop-prime-shipping.html",
        "/gifts-home/br/v=1/58605.htm",
        "/shopping/men/auralee/items.aspx",
        "/en-us/about",
    ):
        assert not is_product_path(path), path


def test_pick_product_urls_rejects_other_subdomains():
    urls = ["https://bookings.x.com/product/a/b", "https://x.com/product/a/b"]
    assert pick_product_urls(urls, "www.x.com") == ["https://x.com/product/a/b"]


def test_sitemap_locs_decode_xml_entities():
    xml = "<loc>https://x.com/sitemap_products_1.xml?from=1&amp;to=2</loc><loc><![CDATA[https://x.com/a?b=1&c=2]]></loc>"
    assert extract_sitemap_locs(xml) == ["https://x.com/sitemap_products_1.xml?from=1&to=2", "https://x.com/a?b=1&c=2"]


def test_maybe_gunzip_keeps_partial_data_and_survives_corruption():
    body = b"".join(b"<loc>https://x.com/p/%d</loc>" % (i * 7919) for i in range(5000))
    partial = maybe_gunzip(gzip.compress(body)[:-2000])
    assert partial and body.startswith(partial) and len(partial) < len(body)
    assert maybe_gunzip(b"\x1f\x8b" + b"\xff" * 50) == b""


def test_brand_urls_need_a_whole_segment_outside_the_product_name():
    brands = [(s, n, brand_aliases(n, s)) for s, n in (("yoke", "YOKE"), ("sunflower", "Sunflower"), ("mfpen", "mfpen"), ("noah", "Noah"))]
    for url, slug in (
        ("https://x.com/en-us/men/designers/yoke", "yoke"),
        ("https://x.com/en-us/men/product/yoke/blue-shirt/123", "yoke"),
        ("https://x.com/collections/sunflower", "sunflower"),
        ("https://x.com/shopping/men/designer-mfpen/items.aspx", "mfpen"),
        ("https://x.com/brands/noah--12345", "noah"),
    ):
        assert match_brand_urls([url], brands) == [slug], url
    for url in (
        "https://x.com/products/cotton-yoke-shirt",
        "https://x.com/products/sunflower-print-dress",
        "https://x.com/products/sunflower",
    ):
        assert match_brand_urls([url], brands) == [], url


def test_brand_name_field_matches_whole_name_only():
    brands = [("our_legacy", "Our Legacy", brand_aliases("Our Legacy", "our_legacy"))]
    assert match_brand_name("OUR LEGACY", brands) == ["our_legacy"]
    assert match_brand_name("Our Legacy Work Shop Denim", brands) == []
    assert match_brand_name(None, brands) == []


def test_ambiguous_brand_names_need_segment_evidence():
    # distinctive name in a product slug counts; a yoke detail or a "Noah" jacket by another label does not
    assert split_brand_hits([], ["our_legacy", "yoke", "noah"]) == (["our_legacy"], ["noah", "yoke"])
    assert split_brand_hits(["yoke"], ["yoke"]) == (["yoke"], [])


def test_sites_whose_terms_forbid_automation_are_never_selected():
    prohibited = {"ssense", "hbx", "dover_street_market"}
    to_probe, skipped = select_sites()
    assert {s.slug for s in skipped} == prohibited
    assert len(to_probe) == 27 and not prohibited & {s.slug for s in to_probe}
    # naming a site explicitly does not override its terms
    to_probe, skipped = select_sites(["ssense", "ln_cc"])
    assert [s.slug for s in to_probe] == ["ln_cc"] and [s.slug for s in skipped] == ["ssense"]
