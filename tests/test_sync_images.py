"""OSS 同步只依赖清单和两档 WebP，测试不连接云端。"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Record
import unittest
from unittest.mock import Mock

from deploy.sync_images import inventory, upload


DIGEST = "a" * 64
SMALL = f"images/480/{DIGEST}.webp"
LARGE = f"images/1200/{DIGEST}.webp"
SDK = Record(ListObjectsV2Request=Record, PutObjectRequest=Record)


class SyncTest(unittest.TestCase):
    def setUp(self):
        self.build = Path(self.enterContext(TemporaryDirectory()))
        self.manifest = self.build / "images.json"
        self.manifest.write_text(json.dumps([{"sha256": DIGEST, "image_path": "../private.jpg"}] * 2))
        for key in (SMALL, LARGE, "images/480/unused.webp"):
            path = self.build / key
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"RIFF\x08\x00\x00\x00WEBPtest")
        self.client = Mock()
        self.pages = self.client.list_objects_v2_paginator.return_value.iter_page

    def test_only_missing_tier_after_pagination(self):
        files = inventory(self.build)
        self.assertEqual(set(files), {SMALL, LARGE})
        self.pages.return_value = [Record(contents=None), Record(contents=[Record(key=LARGE, size=16)])]
        self.assertEqual(upload(files, self.client, "test", SDK), 1)
        self.pages.assert_called_once_with(Record(bucket="test", prefix="images/"))
        self.client.put_object.assert_called_once_with(Record(
            bucket="test", key=SMALL, content_type="image/webp", forbid_overwrite=True,
            cache_control="public, max-age=31536000, immutable",
            body=(self.build / SMALL).read_bytes()))

    def test_failure_can_resume_without_overwriting(self):
        files = inventory(self.build)
        self.pages.return_value = []
        self.client.put_object.side_effect = [None, OSError(), None]
        with self.assertRaises(OSError):
            upload(files, self.client, "test", SDK)
        existing = [Record(key=SMALL, size=16)]
        self.pages.return_value = [Record(contents=existing)]
        self.assertEqual(upload(files, self.client, "test", SDK), 1)
        existing.append(Record(key=LARGE, size=16))
        self.assertEqual(upload(files, self.client, "test", SDK), 0)
        self.assertEqual([call.args[0].key for call in self.client.put_object.call_args_list],
                         [SMALL, LARGE, LARGE])

    def test_remote_conflict_stops_before_writes(self):
        self.pages.return_value = [Record(contents=[Record(key=LARGE, size=0)])]
        with self.assertRaises(ValueError):
            upload(inventory(self.build), self.client, "test", SDK)
        self.client.put_object.assert_not_called()

    def test_reject_missing_truncated_or_symlinked_file(self):
        path = self.build / LARGE
        path.unlink()
        with self.assertRaises(ValueError):
            inventory(self.build)
        path.write_bytes(b"RIFF\x08\x00\x00\x00WEBP")
        with self.assertRaises(ValueError):
            inventory(self.build)
        path.unlink()
        path.symlink_to(self.build / SMALL)
        with self.assertRaises(ValueError):
            inventory(self.build)

    def test_manifest_requires_full_digest(self):
        for invalid in ([], [{}], [{"sha256": DIGEST[:12]}], [{"sha256": "../../private"}]):
            self.manifest.write_text(json.dumps(invalid))
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                inventory(self.build)
