import io
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import tempfile
from threading import Thread
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import zipfile

from PIL import Image

import server


class RunwayFixture(BaseHTTPRequestHandler):
    """Return real media from deterministic API-shaped generation jobs."""
    calls = []

    def log_message(self, *_):
        pass

    def send(self, payload, kind="application/json"):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).calls.append((self.path, payload))
        task = "video" if self.path.endswith("image_to_video") else "image"
        self.send(json.dumps({"id": task}).encode())

    def do_GET(self):
        if self.path.startswith("/v1/tasks/"):
            origin = "http://127.0.0.1:" + str(self.server.server_port)
            media = "loop.mp4" if self.path.endswith("video") else "reference.jpg"
            self.send(json.dumps({"status": "SUCCEEDED", "output": [origin + "/" + media]}).encode())
        else:
            filename = self.path.lstrip("/")
            sample = server.SAMPLES / "forest" / filename
            self.send(sample.read_bytes(), "video/mp4" if filename.endswith(".mp4") else "image/jpeg")


class DeliveryTest(unittest.TestCase):
    def start_server(self, instance):
        thread = Thread(target=instance.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 3)
        self.addCleanup(instance.server_close)
        self.addCleanup(instance.shutdown)
        return "http://127.0.0.1:" + str(instance.server_port)

    def setUp(self):
        scratch = self.enterContext(tempfile.TemporaryDirectory(prefix="ponyglyph-tests-"))
        self.enterContext(patch.object(server, "DATA", Path(scratch)))
        self.enterContext(patch.object(server, "KEY", ""))
        self.enterContext(patch.object(server, "JOBS", {}))
        self.enterContext(patch.object(server, "CLIENT_JOBS", {}))
        self.origin = self.start_server(server.Server(("127.0.0.1", 0), server.Handler))

    def request(self, path, body=None, headers=None):
        options = dict(headers or {})
        if body is not None:
            options["Content-Type"] = "application/json"
        request = Request(self.origin + path, data=json.dumps(body).encode() if body is not None else None, headers=options)
        try:
            with urlopen(request, timeout=10) as response:
                return response.status, response.headers, response.read()
        except HTTPError as exc:
            return exc.code, exc.headers, exc.read()

    def create(self, prompt, **base):
        status, _, body = self.request("/api/generate", {"prompt": prompt, **base})
        self.assertEqual(status, 202, body)
        job = json.loads(body)
        deadline = time.monotonic() + 160
        while time.monotonic() < deadline:
            state, _, body = self.request("/api/jobs/" + job["id"] + "?key=" + job["key"])
            self.assertEqual(state, 200, body)
            payload = json.loads(body)
            if payload["state"] == "complete":
                return payload["scene"]
            time.sleep(.2)
        self.fail("Timed out rendering the scene")

    def compare_assets(self, slug, key=None):
        suffix = "?key=" + key if key else ""
        prefix = "/asset/" + slug + "/"
        media = self.request(prefix + "loop.mp4" + suffix)[2]
        poster = self.request(prefix + "poster.jpg" + suffix)[2]
        package = self.request(prefix + "background.zip" + suffix)[2]
        self.assertEqual(media[4:8], b"ftyp")
        self.assertTrue(poster.startswith(bytes.fromhex("ffd8")))
        # The archive can be opened from bytes alone, without the studio.
        with zipfile.ZipFile(io.BytesIO(package)) as bundle:
            self.assertEqual(bundle.read("loop.mp4"), media)
            self.assertEqual(bundle.read("poster.jpg"), poster)
            self.assertIn(b"object-position", bundle.read("README.txt"))
            self.assertIn(b"Ponyglyph background", bundle.read("README.txt"))
        status, headers, partial = self.request(prefix + "loop.mp4" + suffix, headers={"Range": "bytes=0-31"})
        self.assertEqual((status, partial), (206, media[:32]))
        self.assertEqual(headers["Content-Range"], f"bytes 0-31/{len(media)}")
        self.assertEqual(self.request(prefix + "loop.mp4" + suffix, headers={"Range": "bytes=-0"})[0], 416)
        return media, poster

    def verify_public(self, slug, expected, original_prompt=None):
        status, _, page = self.request("/s/" + slug)
        self.assertEqual(status, 200)
        self.assertIn(b"Plain-text instructions", page)
        self.assertNotIn(b"<script", page)
        if original_prompt:
            self.assertNotIn(original_prompt.encode(), page)
        status, _, player = self.request("/s/" + slug + "/embed")
        self.assertEqual(status, 200)
        self.assertIn(f"/s/{slug}/loop.mp4".encode(), player)
        self.assertIn(f"/s/{slug}/poster.jpg".encode(), player)
        for name, media in zip(("loop.mp4", "poster.jpg"), expected):
            self.assertEqual(self.request(f"/s/{slug}/{name}")[2], media)

    def test_analytics_beacon_is_opt_in_and_excludes_checkout(self):
        beacon = b"https://static.cloudflareinsights.com/beacon.min.js"
        config = "PONYGLYPH_CLOUDFLARE_ANALYTICS_TOKEN"
        with patch.dict(os.environ, {config: ""}):
            self.assertNotIn(beacon, self.request("/")[2])
        with patch.dict(os.environ, {config: "a" * 32}):
            self.assertIn(beacon, self.request("/")[2])
            self.assertNotIn(beacon, self.request("/?checkout=test")[2])
            self.assertNotIn(beacon, self.request("/s/eclipse-abbey/embed")[2])
        with patch.dict(os.environ, {config: 'invalid"><script>'}):
            self.assertNotIn(beacon, self.request("/")[2])

    def test_posthog_only_tracks_homepage_without_checkout(self):
        settings = {
            "PONYGLYPH_POSTHOG_PROJECT_TOKEN": "phc_" + "Z" * 32,
            "PONYGLYPH_POSTHOG_REGION": "eu",
            "PONYGLYPH_CLOUDFLARE_ANALYTICS_TOKEN": "a" * 32,
        }
        with patch.dict(os.environ, settings):
            home = self.request("/")[2]
            self.assertIn(b'src="/posthog.js"', home)
            self.assertIn(b'data-region="eu"', home)
            self.assertNotIn(b"cloudflareinsights.com", home)
            for path in ("/?checkout=test", "/?checkout=", "/api/scenes", "/s/eclipse-abbey/embed"):
                self.assertNotIn(b"/posthog.js", self.request(path)[2], path)
            self.assertEqual(self.request("/posthog.js")[0], 200)
        settings["PONYGLYPH_POSTHOG_PROJECT_TOKEN"] = 'phc_invalid"><script>'
        with patch.dict(os.environ, settings):
            self.assertNotIn(b"/posthog.js", self.request("/")[2])

    def test_all_homepage_examples_use_identical_media_for_export(self):
        home = self.request("/")[2]
        self.assertIn(b'https://github.com/sponsors/OptimistOtaku', home)
        self.assertRegex(home, rb'<a href="mailto:[^"]+">Email</a>')
        self.assertNotRegex(home, rb'>[^<]*@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}[^<]*<')
        soundtrack = self.request("/dark-fantasy.mp3", headers={"Range": "bytes=0-31"})
        self.assertEqual(soundtrack[0], 206)
        self.assertEqual(len(soundtrack[2]), 32)
        response = json.loads(self.request("/api/scenes")[2])
        embedded = re.search(rb'<script type="application/json" id="studio-data">(.*?)</script>', home)[1]
        self.assertEqual(json.loads(embedded), response)
        self.assertEqual([scene["id"] for scene in response["scenes"]], ["aurora-fjord-glyphs", "starry-village-glyphs", "rainy-bookshop-glyphs", "lakeside-maple-fine-glyphs", "city-tram-fine-glyphs", "forest-cabin-fine-glyphs", "eclipse-abbey", "drowned-shrine", "ash-dragon", "moonfall-observatory"])
        for scene in response["scenes"]:
            self.assertIn(f'data-scene="{scene["id"]}"'.encode(), home)
            hero_status, hero_headers, hero = self.request(scene["assets"] + "hero.webp")
            self.assertEqual(hero_status, 200)
            self.assertEqual(hero_headers["Content-Type"], "image/webp")
            expected = self.compare_assets(scene["id"])
            self.assertLess(len(hero), len(expected[1]) // 3)
            with Image.open(io.BytesIO(hero)) as still:
                self.assertEqual(still.size, (1440, 810))
            self.verify_public(scene["id"], expected)
            with Image.open(io.BytesIO(expected[1])) as poster:
                self.assertEqual(poster.size, (2400, 1350))

        original = self.request("/s/lakeside/poster.jpg")[2]
        with Image.open(io.BytesIO(original)) as poster:
            self.assertEqual(poster.size, (1120, 630))

    def test_opening_scene_rotates_and_links_match_the_initial_still(self):
        cookie = ""
        previous = None
        for _ in range(5):
            status, headers, page = self.request("/", headers={"Cookie": cookie})
            self.assertEqual(status, 200)
            cookie = headers["Set-Cookie"].split(";", 1)[0]
            opening_id = cookie.split("=", 1)[1]
            self.assertNotEqual(opening_id, previous)
            previous = opening_id
            base = f"/asset/{opening_id}/".encode()
            self.assertEqual(page.count(base + b"hero.webp"), 2)
            self.assertIn(b'id="quick-download" href="' + base + b'background.zip"', page)
            self.assertIn(b"Send to Agent", page)
            self.assertNotIn(b"Copy embed", page)
            self.assertIn(b'<canvas id="arrival-static" hidden></canvas>', page)
            self.assertIn(b'aria-label="Background music" aria-pressed="false"', page)
            self.assertRegex(page, rb'<video id="video"[^>]*preload="none"></video>')

    def test_soundtrack_configuration_accepts_audio_urls(self):
        key = "PONYGLYPH_SOUNDTRACK_URL"
        for url, expected in [("/soundtrack.m4a", "/soundtrack.m4a"),
                              ("https://example.test/score.mp3", "https://example.test/score.mp3"),
                              ("//example.test/score.mp3", ""),
                              ("javascript:alert(1)", "")]:
            with patch.dict(os.environ, {key: url}):
                self.assertEqual(json.loads(self.request("/api/scenes")[2])["soundtrackUrl"], expected)
        status, headers, body = self.request("/soundtrack.m4a", headers={"Range": "bytes=0-31"})
        self.assertEqual(status, 206)
        self.assertEqual(headers["Content-Type"], "audio/mp4")
        self.assertEqual(body[4:8], b"ftyp")

    def test_opening_soundtrack_follows_the_collection(self):
        with patch.dict(os.environ, {"PONYGLYPH_SOUNDTRACK_URL": "/soundtrack.m4a"}):
            scenes = server.studio_catalog()["scenes"]
            for collection, expected in [("dark", "/soundtrack.m4a"), (None, "/meadow.mp3")]:
                scene = next(scene for scene in scenes if scene.get("collection") == collection)
                with patch.object(server.secrets, "choice", return_value=scene):
                    page = self.request("/")[2]
                self.assertIn(f'<audio id="score" src="{expected}" loop'.encode(), page)

    def test_customization_private_download_share_and_immutable_revision(self):
        prompt = "Deep blue night and purple mist. Keep the headline on the right."
        scene = self.create(prompt, base="lakeside")
        slug = scene["id"]
        self.assertEqual(scene["crop"], 34)
        self.assertFalse(scene["public"])
        initial = self.compare_assets(slug, scene["key"])
        self.assertNotEqual(initial[0], self.request("/asset/lakeside/loop.mp4")[2])
        self.assertEqual(self.request("/s/" + slug)[0], 404)
        self.assertEqual(self.request("/asset/" + slug + "/poster.jpg")[0], 404)
        self.assertEqual(self.request("/api/publish", {"id": slug, "key": "wrong"})[0], 404)
        self.assertEqual(self.request("/api/publish", {"id": slug, "key": "☃"})[0], 404)
        self.assertEqual(self.request("/api/publish", {"id": slug, "key": scene["key"]})[0], 200)
        self.verify_public(slug, initial, prompt)
        revised = self.create("Add gentle snowfall and binary glyphs.", base=slug)
        self.assertIn("binary", revised["localModes"])
        self.assertNotEqual(slug, revised["id"])
        self.assertNotEqual(self.request(revised["assets"] + "loop.mp4?key=" + revised["key"])[2], initial[0])
        self.verify_public(slug, initial)

    def test_open_ended_prompt_uses_anchored_media_and_all_exports(self):
        RunwayFixture.calls.clear()
        provider = self.start_server(ThreadingHTTPServer(("127.0.0.1", 0), RunwayFixture))
        self.enterContext(patch.object(server, "KEY", "fixture"))
        self.enterContext(patch.dict(os.environ, {"PONYGLYPH_RUNWAY_API": provider, "PONYGLYPH_POLL_SECONDS": "0.01"}))
        prompt = "A moonlit salt flat with a lone radio tower shifting to dawn."
        paid_session = "cs_test_ponyglyphfixture123"
        self.enterContext(patch.object(server, "checkout_link", return_value="https://buy.stripe.com/example"))
        self.enterContext(patch.object(server, "verify_checkout", side_effect=lambda session: session == paid_session))
        self.assertEqual(self.request("/api/generate", {"prompt": prompt, "mode": "ai"})[0], 402)
        scene = self.create(prompt, mode="ai", checkout=paid_session)
        self.assertEqual(self.request("/api/generate", {"prompt": prompt, "mode": "ai", "checkout": paid_session})[0], 409)
        routes = [path for path, _ in RunwayFixture.calls]
        self.assertEqual(routes, ["/v1/text_to_image", "/v1/text_to_image", "/v1/image_to_video"])
        first, anchored, video = [payload for _, payload in RunwayFixture.calls]
        self.assertIn(prompt, first["promptText"])
        self.assertIn("@scene", anchored["promptText"])
        self.assertEqual(anchored["referenceImages"][0]["uri"], video["promptImage"][0]["uri"])
        self.assertEqual([item["position"] for item in video["promptImage"]], ["first", "last"])
        media = self.compare_assets(scene["id"], scene["key"])
        self.assertEqual(self.request("/api/publish", {"id": scene["id"], "key": scene["key"]})[0], 200)
        self.verify_public(scene["id"], media, prompt)

    def test_failed_requests_leave_existing_background_available(self):
        self.assertEqual(self.request("/api/generate", {"prompt": ""})[0], 400)
        self.assertEqual(self.request("/api/generate", {"prompt": "A salt flat"})[0], 503)
        self.assertEqual(self.request("/api/generate", {"prompt": "Add a castle", "base": "lakeside"})[0], 422)
        self.assertEqual(self.request("/s/lakeside/loop.mp4")[0], 200)

