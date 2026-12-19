import csv, unittest
from datetime import date
from scripts.check_catalog import check, fields, problems


class Tests(unittest.TestCase):
    def setUp(self):
        self.d = date(2026, 12, 19)
        self.r = dict.fromkeys(fields, "")
        self.r.update(
            merchant="fixture",
            market="CN",
            merchant_product_id="001",
            brand="test",
            style_code="TEST",
            color="black",
            category="内搭",
            product_name="test",
            product_url="https://example.org/products/001",
            price_amount="10",
            price_currency="GBP",
            availability="in_stock",
            checked_on=self.d.isoformat(),
            rights_ref="test",
            display_ok="yes",
            ai_ok="yes",
            link_ok="yes",
            ship_to_cn="yes",
            shipping_ref="test",
            price_market="CN",
            evidence="merchant_feed",
        )

    def test_exclusions(self):
        for k, vals in dict(
            checked_on=["2026-12-18", "2026-12-20", ""],
            availability=["sold_out", "backorder", ""],
            ship_to_cn=["no", ""],
            shipping_ref=[""],
            price_market=["JP"],
            evidence=["snapshot"],
            price_currency=["¥", ""],
            price_amount=["0", "-2"],
            ai_ok=[""],
            rights_ref=[""],
            image_url=["https://example.org/test.jpg"],
            product_url=[
                "https://example.org/collections/test",
                "https://brandavenue.rakuten.co.jp/item/SV5579/",
            ],
        ).items():
            for v in vals:
                with self.subTest(k=k, v=v):
                    self.assertTrue(problems(dict(self.r, **{k: v}), self.d))

    def test_merge(self):
        self.assertEqual(
            check(
                [self.r, dict(self.r, merchant="other"), dict(self.r, color="blue")],
                self.d,
            ),
            (3, 3, 2),
        )

    def test_template(self):
        from pathlib import Path

        with (Path(__file__).resolve().parents[1] / "docs/catalog-template.csv").open(
            encoding="utf-8-sig"
        ) as f:
            self.assertEqual(next(csv.reader(f)), fields)

    def test_bad_width(self):
        with self.assertRaises(ValueError):
            check([dict(self.r, market=None)], self.d)
