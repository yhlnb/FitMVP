"""口令与来源在路由、上传解析和流式调用之前检查。"""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import secrets
import tempfile
import unittest
from unittest.mock import patch

import httpx
from sqlalchemy import text

from app.server.main import create_app
from app.server.session import COOKIE, LIFETIME, hash_passphrase
from app.server.tests.test_api import CHAT, MATCH, Script, check, make_library


SITE = "https://fit.test"
LOGIN = "/api/session"


class SessionTest(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.digest = make_library(cls.root, all_images=True)
        cls.phrase = secrets.token_hex(18)
        cls.env = dict(ENV="production", PUBLIC_ORIGIN=SITE, IMAGE_ORIGIN="https://images.test",
                       CDN_SIGNING_KEY=secrets.token_hex(16),
                       SESSION_SECRET=secrets.token_hex(32), TRUSTED_PROXY="127.0.0.1",
                       ACCESS_PASSPHRASE_HASH=hash_passphrase(cls.phrase))

    async def asyncSetUp(self):
        self.enterContext(patch.dict(os.environ, self.env))
        self.model = Script()
        self.app = create_app(root=self.root, model=self.model, db_url=os.getenv("TEST_DATABASE_URL", "sqlite://"))
        await self.enterAsyncContext(self.app.router.lifespan_context(self.app))
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app, raise_app_exceptions=False),
            base_url=SITE, headers={"Origin": SITE}))

    async def login(self, **kwargs):
        return await self.client.post(LOGIN, json={"passphrase": self.phrase}, **kwargs)

    def assert_headers(self, response):
        self.assertEqual(response.headers["Content-Security-Policy"],
                         "default-src 'self'; img-src 'self' data: https://images.test; "
                         "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response.headers["Referrer-Policy"], "strict-origin-when-cross-origin")
        self.assertEqual(response.headers["X-Robots-Tag"], "noindex, nofollow")

    async def test_protected_routes_login_chat_logout(self):
        image = f"/api/images/480/{self.digest}.webp"
        for method, path in (("GET", image), ("GET", "/api/entrances"), ("POST", "/api/chat"),
                             ("POST", "/api/feedback"), ("GET", "/api/health/"), ("GET", "/api/new")):
            response = await self.client.request(method, path)
            self.assertEqual(response.status_code, 401, path)
            self.assert_headers(response)
        self.assertFalse(self.app.state.guard.hits)
        self.assertFalse(self.model.requests)
        response = await self.login()
        self.assertEqual(response.status_code, 200)
        for flag in ("HttpOnly", "Secure", "SameSite=strict", "Path=/", f"Max-Age={LIFETIME}"):
            self.assertIn(flag, response.headers["set-cookie"])
        self.assert_headers(response)
        self.assertEqual((await self.client.get(image)).status_code, 302)
        self.assertEqual((await self.client.get("/api/entrances")).status_code, 200)
        self.model.steps = [CHAT, ["好的。"]]
        response = await self.client.post("/api/chat", files={"message": (None, "你好")})
        self.assertIn("event: done", response.text)
        self.assert_headers(response)
        response = await self.client.delete(LOGIN)
        self.assertIn("Max-Age=0", response.headers["set-cookie"])
        self.assertEqual((await self.client.get(image)).status_code, 401)

    async def test_local_images_still_require_login(self):
        with patch.dict(os.environ, IMAGE_ORIGIN="", CDN_SIGNING_KEY=""):
            app = create_app(root=self.root, model=self.model, db_url="sqlite://")
        async with app.router.lifespan_context(app), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=SITE, headers={"Origin": SITE}
        ) as client:
            path = f"/api/images/480/{self.digest}.webp"
            self.assertEqual((await client.get(path)).status_code, 401)
            await client.post(LOGIN, json={"passphrase": self.phrase})
            self.assertEqual((await client.get(path)).status_code, 200)

    async def test_cdn_redirect_on_demand_and_after_expiry(self):
        await self.login()
        unknown = self.digest[:12] + ("0" if self.digest[12] != "0" else "1") * 52
        for path in (f"/api/images/480/{unknown}.webp", f"/api/images/720/{self.digest}.webp"):
            self.assertEqual((await self.client.get(path)).status_code, 404)
        for width in (480, 1200):
            path = f"/images/{width}/{self.digest}.webp"
            for now in (1800000000, 1800000301):
                with patch("app.server.images.time", return_value=now):
                    response = await self.client.get("/api" + path)
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.headers["Cache-Control"], "private, max-age=240")
                self.assert_headers(response)
                base, auth = response.headers["Location"].split("?auth_key=")
                self.assertEqual(base, "https://images.test" + path)
                fields, signature = auth.rsplit("-", 1)
                self.assertRegex(fields, rf"^{now}-[a-f0-9]{{32}}-0$")
                expected = f"{path}-{fields}-{self.env['CDN_SIGNING_KEY']}"
                self.assertEqual(signature, hashlib.md5(expected.encode()).hexdigest())

    async def test_cdn_rejects_manifest_image_without_data_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            digest = make_library(root, all_images=True)
            snapshot = root / "DATA/data/snapshot.json"
            rows = json.loads(snapshot.read_text())
            rows[0]["curation_status"] = "rejected"
            snapshot.write_text(json.dumps(rows))
            app = create_app(root=root, model=self.model, db_url="sqlite://")
            async with app.router.lifespan_context(app), httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url=SITE, headers={"Origin": SITE}
            ) as client:
                await client.post(LOGIN, json={"passphrase": self.phrase})
                self.assertIsNone((await client.get("/api/entrances")).json()[0]["image"])
                self.assertEqual((await client.get(f"/api/images/480/{digest}.webp")).status_code, 404)

    async def test_cdn_images_without_local_original(self):
        await self.login()
        catalog = self.app.state.catalog
        row = catalog.front["061"]
        row["image_exists"] = False
        self.assertIsNone(catalog.image({**row, "data_ready": False}))
        self.assertIsNone(catalog.image({**row, "sha256": "unknown"}))
        response = await self.client.get("/api/entrances")
        self.assert_headers(response)
        self.assertIn("no-store", response.headers["Cache-Control"])
        image = next(e["image"] for e in response.json() if e["look_id"] == "061")
        for width in (480, 1200):
            self.assertEqual(image[f"w{width}"], f"/api/images/{width}/{self.digest}.webp")

        self.model.steps = [MATCH, [check(item_ids=["ITM-204"]), "\n===ANSWER===\n", "夹克敞开穿。"]]
        response = await self.client.post("/api/chat", files={"message": (None, "周末怎么穿？")})
        self.assertIn("event: done", response.text)
        events = {}
        for block in response.text.strip().split("\n\n"):
            event, data = block.splitlines()
            events[event] = json.loads(data.removeprefix("data: "))
        for group in ("looks", "items"):
            for field in ("w480", "w1200"):
                self.assertEqual(events["event: cards"][group][0]["image"][field], image[field])
        with self.app.state.store.engine.connect() as conn:
            saved = conn.execute(text("SELECT cards FROM messages WHERE id=:id"),
                                 {"id": events["event: done"]["message_id"]}).scalar_one()
        self.assertEqual(json.loads(saved), events["event: cards"])
        self.assertNotIn("auth_key", saved)

    async def test_cookie_signature_expiry_and_rotation(self):
        with patch("app.server.session.time", return_value=100):
            await self.login()
            token = self.client.cookies[COOKIE]
            for fake in ("invalid", "9" + token, token[:-1] + ("1" if token[-1] == "0" else "0")):
                response = await self.client.get("/api/entrances", headers={"Cookie": f"{COOKIE}={fake}"})
                self.assertEqual(response.status_code, 401)
            with patch.dict(os.environ, SESSION_SECRET=secrets.token_hex(32)):
                transport = httpx.ASGITransport(app=create_app())
                async with httpx.AsyncClient(transport=transport, base_url=SITE, cookies=self.client.cookies) as new:
                    self.assertEqual((await new.get("/api/entrances")).status_code, 401)
        with patch("app.server.session.time", return_value=100 + LIFETIME):
            self.assertEqual((await self.client.get("/api/entrances")).status_code, 401)

    async def test_origin_required_including_login_and_logout(self):
        del self.client.headers["Origin"]
        self.assertEqual((await self.login()).status_code, 403)
        self.assertEqual((await self.login(headers={"Origin": SITE})).status_code, 200)
        for method, path in (("POST", LOGIN), ("DELETE", LOGIN), ("POST", "/api/chat"), ("POST", "/api/feedback")):
            for origin in ("null", SITE + ".invalid", "http://fit.test", SITE + ":8443"):
                response = await self.client.request(method, path, headers={"Origin": origin})
                self.assertEqual(response.status_code, 403)
                self.assert_headers(response)
        self.assertEqual((await self.client.get("/api/entrances")).status_code, 200)

    async def test_login_limit_concurrent_and_proxy(self):
        with patch("app.server.session.monotonic", return_value=0) as clock:
            self.assertEqual((await self.login(headers={"X-Forwarded-For": "192.0.2.1"})).status_code, 200)
            attempts = await asyncio.gather(*(self.client.post(
                LOGIN, json={"passphrase": "wrong"}, headers={"X-Forwarded-For": f"192.0.2.{i}, 192.0.2.1"})
                for i in range(11)))
            self.assertEqual(sorted(r.status_code for r in attempts), [401] * 10 + [429])
            clock.return_value = 10.5
            limited = await self.login(headers={"X-Forwarded-For": "192.0.2.1"})
            self.assertEqual(limited.status_code, 429)
            self.assertEqual(limited.headers["Retry-After"], "890")
            self.assert_headers(limited)
            self.assertEqual((await self.login(headers={"X-Forwarded-For": "192.0.2.2"})).status_code, 200)
            clock.return_value = 900
            self.assertEqual((await self.login(headers={"X-Forwarded-For": "192.0.2.1"})).status_code, 200)

    async def test_health_docs_and_errors(self):
        self.assertEqual((await self.client.get("/api/health")).status_code, 200)
        for path in ("/docs", "/redoc", "/openapi.json"):
            response = await self.client.get(path)
            self.assertEqual(response.status_code, 404)
            self.assert_headers(response)
        response = await self.client.post(LOGIN, json={"passphrase": [self.phrase]})
        self.assertEqual(response.status_code, 400)
        self.assertNotIn(self.phrase, response.text)
        self.assertEqual((await self.client.post(LOGIN, content=b"x" * 8193)).status_code, 413)
        await self.login()
        with patch.object(self.app.state.catalog, "home", side_effect=RuntimeError(self.phrase)):
            response = await self.client.get("/api/entrances")
            self.assertEqual(response.status_code, 500)
            self.assertNotIn(self.phrase, response.text)
            self.assert_headers(response)

    def test_configuration(self):
        for key, value in (("ACCESS_PASSPHRASE_HASH", ""), ("ACCESS_PASSPHRASE_HASH", "bad"),
                           ("SESSION_SECRET", ""), ("PUBLIC_ORIGIN", ""), ("PUBLIC_ORIGIN", "http://fit.test"),
                           ("CDN_SIGNING_KEY", ""), ("CDN_SIGNING_KEY", "short"),
                           ("IMAGE_ORIGIN", ""), ("IMAGE_ORIGIN", "http://images.test"),
                           ("IMAGE_ORIGIN", "https://images.test; script-src *")):
            with patch.dict(os.environ, {key: value}), self.assertRaisesRegex(ValueError, key):
                create_app()
        with patch.dict(os.environ, ENV="development", ACCESS_PASSPHRASE_HASH="",
                        IMAGE_ORIGIN="", CDN_SIGNING_KEY=""):
            self.assertEqual(create_app().docs_url, "/docs")
