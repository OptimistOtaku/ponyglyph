"""Ponyglyph studio and immutable background delivery."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hmac
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from pathlib import Path
import re
import secrets
from threading import Lock
import time
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit

from catalog import ROOT, SAMPLES, BUILT_IN_SCENES, FEATURED_SCENES, instructions, pack
from checkout import checkout_link, claim_checkout, verify_checkout
from generation import GenerationError, Runway, generate
from render import effects, encode_loop, ffmpeg, still_loop
from settings import studio_setting

logger = logging.getLogger("ponyglyph")
PUBLIC = ROOT / "public"
DATA = Path(studio_setting("DATA", ROOT / "data")).resolve()
ORIGIN = studio_setting("PUBLIC_ORIGIN", "").rstrip("/")
KEY = os.getenv("RUNWAYML_API_SECRET", "").strip()
CURSOR = studio_setting("CURSOR", "") == "1"
ASSETS = {"loop.mp4": "video/mp4", "poster.jpg": "image/jpeg", "background.zip": "application/zip"}
STATIC = {
    "/styles.css": ("styles.css", "text/css"),
    "/studio.js": ("studio.js", "text/javascript"), "/player.js": ("player.js", "text/javascript"),
    "/posthog.js": ("posthog.js", "text/javascript"),
    "/dark-fantasy.mp3": ("dark-fantasy.mp3", "audio/mpeg"),
    "/meadow.mp3": ("meadow.mp3", "audio/mpeg"),
    "/soundtrack.m4a": ("soundtrack.m4a", "audio/mp4"),
    "/player.css": ("player.css", "text/css"),
}
ID = re.compile(r"[0-9a-f]{24}")
JOBS = {}
JOBS_LOCK = Lock()
CLIENT_JOBS = {}
WORKERS = ThreadPoolExecutor(max_workers=1 if os.getenv("RENDER") == "true" else 2)


def analytics_script():
    project_token = studio_setting("POSTHOG_PROJECT_TOKEN").strip()
    region = studio_setting("POSTHOG_REGION", "us").strip().lower()
    if region in {"us", "eu"} and re.fullmatch(r"phc_[A-Za-z0-9]{12,128}", project_token):
        return (f'<script defer src="/posthog.js" data-token="{project_token}" '
                f'data-region="{region}"></script>')

    token = studio_setting("CLOUDFLARE_ANALYTICS_TOKEN").strip()
    if re.fullmatch(r"[0-9a-fA-F]{32}", token):
        configuration = escape(json.dumps({"token": token}), quote=True)
        return ('<script defer src="https://static.cloudflareinsights.com/beacon.min.js" '
                f'data-cf-beacon="{configuration}"></script>')
    return ""


def matches_key(expected, supplied):
    return supplied.isascii() and hmac.compare_digest(expected, supplied)


def scene_for(scene_id, key="", public_only=False):
    if scene_id in BUILT_IN_SCENES:
        return {**BUILT_IN_SCENES[scene_id], "id": scene_id, "public": True}, SAMPLES / scene_id
    if not ID.fullmatch(scene_id):
        return None, None
    folder = DATA / scene_id
    if not (folder / "scene.json").is_file():
        return None, None
    meta = json.loads((folder / "scene.json").read_text(encoding="utf-8"))
    public = (folder / "shared").exists()
    if not public and (public_only or not matches_key(meta["key"], key)):
        return None, None
    info = {name: value for name, value in meta.items() if name != "key"}
    return {**info, "id": scene_id, "public": public}, folder


def client_scene(scene, key=""):
    result = {**scene, "assets": "/asset/" + scene["id"] + "/"}
    if key and not scene["public"]:
        result["key"] = key
    return result


def studio_catalog():
    soundtrack = studio_setting("SOUNDTRACK_URL").strip()
    if "\\" in soundtrack or not re.fullmatch(r"(?:https://[^/\s]+/|/(?!/))[^\s]+", soundtrack):
        soundtrack = ""
    return {
        "scenes": [client_scene({**scene, "id": slug, "public": True}) for slug, scene in FEATURED_SCENES.items()],
        "generation": bool(KEY and checkout_link()), "checkoutUrl": checkout_link() if KEY else "",
        "publicOrigin": ORIGIN, "cursor": CURSOR, "soundtrackUrl": soundtrack,
    }


def gallery_cards(scenes, selected_id, dark=False):
    return "".join(
        f'<button class="example" type="button" data-scene="{escape(scene["id"])}" '
        f'aria-label="{escape(scene["title"])}" aria-pressed="{str(scene["id"] == selected_id).lower()}">'
        f'<img src="{escape(scene["assets"])}thumb.jpg" alt="" loading="lazy" '
        'decoding="async" width="640" height="360"></button>'
        for scene in scenes if (scene.get("collection") == "dark") == dark
    )


def update_job(job_id, **fields):
    with JOBS_LOCK:
        JOBS[job_id].update(fields)


def worker(job_id, job_key, prompt, parent, local_effects, claim):
    folder = DATA / job_id
    try:
        folder.mkdir(parents=True, exist_ok=False)
        source = (parent[1] / "reference.jpg").read_bytes() if parent[1] else None
        if claim:
            generate(Runway(KEY), prompt, folder, source,
                     lambda: update_job(job_id, state="rendering"))
        else:
            update_job(job_id, state="rendering")
            local_effects |= set(parent[0].get("localModes", ()))
            encode_loop(still_loop(source, local_effects, initial_effect=.38), folder, binary="binary" in local_effects)
            (folder / "reference.jpg").write_bytes(source)

        original = parent[0]
        base_title = original["title"].removesuffix(" · Custom") if original else ""
        title = (base_title + " · Custom") if original else "Your ASCII scene"
        if re.search(r"\b(?:headline|text|copy)\b.{0,36}\bright\b", prompt, re.I):
            crop = 34
        elif re.search(r"\b(?:headline|text|copy)\b.{0,36}\bleft\b", prompt, re.I):
            crop = 68
        else:
            crop = original["crop"] if original else 62
        info = {
            "title": title, "description": "An animated ASCII background.",
            "crop": crop, "heading": original["heading"] if original else "Your next|chapter.",
            "kicker": original["kicker"] if original else "A NEW POINT OF VIEW",
        }
        if original and original.get("collection"):
            info["collection"] = original["collection"]
        if not claim:
            info["localModes"] = sorted(local_effects)
        pack(folder, info)
        staged = folder / "scene.tmp"
        staged.write_text(json.dumps({**info, "key": job_key}), encoding="utf-8")
        staged.replace(folder / "scene.json")
        scene = client_scene({**info, "id": job_id, "public": False}, job_key)
        update_job(job_id, state="complete", scene=scene)
    except (GenerationError, URLError, OSError, RuntimeError, ValueError) as exc:
        logger.warning("Generation %s failed (%s)", job_id, type(exc).__name__)
        if isinstance(exc, GenerationError):
            message = str(exc)
        elif isinstance(exc, URLError):
            message = "The generation service could not be reached. Try again in a moment."
        else:
            message = "The background could not be rendered. Verify FFmpeg is available and try again."
        update_job(job_id, state="error", error=message)
    except Exception:
        logger.error("Unexpected generation failure for %s", job_id)
        update_job(job_id, state="error", error="Generation failed. Try again in a moment.")
    finally:
        complete = (folder / "scene.json").exists()
        if claim and not complete:
            claim.unlink(missing_ok=True)
        if not complete and folder.is_dir():
            for filename in ("loop.mp4", "poster.jpg", "background.zip", "reference.jpg", "source.mp4", "scene.tmp"):
                (folder / filename).unlink(missing_ok=True)
            try:
                folder.rmdir()
            except OSError:
                pass


def queue_job(prompt, parent, local_effects, address, claim=None):
    job_id, job_key = secrets.token_hex(12), secrets.token_urlsafe(24)
    now = time.monotonic()
    with JOBS_LOCK:
        for old, job in list(JOBS.items()):
            if job["state"] in {"complete", "error"} and now - job["created"] > 3600:
                del JOBS[old]
        for client, times in list(CLIENT_JOBS.items()):
            recent = [value for value in times if now - value < 3600]
            if recent:
                CLIENT_JOBS[client] = recent
            else:
                del CLIENT_JOBS[client]
        if sum(item["state"] not in {"complete", "error"} for item in JOBS.values()) >= 4:
            return None
        if len(CLIENT_JOBS.get(address, [])) >= 5:
            return None
        CLIENT_JOBS.setdefault(address, []).append(now)
        JOBS[job_id] = {"key": job_key, "state": "generating", "created": now}
    WORKERS.submit(worker, job_id, job_key, prompt, parent, local_effects, claim)
    return {"id": job_id, "key": job_key}


def snapshot_html(scene):
    slug = scene["id"]
    title = escape(scene["title"])
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex,nofollow">
<title>{title} — Ponyglyph background</title><link rel="stylesheet" href="/styles.css"></head>
<body><main class="snapshot"><a class="brand" href="/">✳ Ponyglyph.</a>
<h1>{title}</h1><img src="/s/{slug}/poster.jpg" alt="Still frame of the ASCII scene">
<div class="dialog-actions"><a class="button primary" href="/s/{slug}/background.zip">Download ZIP</a>
<a class="button" href="/s/{slug}/loop.mp4">Silent loop MP4</a>
<a class="button" href="/s/{slug}/poster.jpg">Poster JPG</a>
<a class="button" href="/s/{slug}/instructions.txt">Plain-text instructions</a></div>
<p>{escape(instructions(scene)).replace(chr(10), " ")}</p>
</main></body></html>"""


def player_html(scene):
    slug = scene["id"]
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex,nofollow">
<title>ASCII background — Ponyglyph</title><link rel="stylesheet" href="/player.css"><script defer src="/player.js"></script></head>
<body style="--crop:{scene['crop']}%"><img src="/s/{slug}/poster.jpg" alt="">
<video muted loop playsinline preload="none" aria-hidden="true" data-src="/s/{slug}/loop.mp4"></video>
</body></html>"""


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        logger.debug("A client connection was closed before its response finished.")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        # Request targets can contain private capability keys.
        return

    def headers_for(self, status, size, kind, cache="no-store", extra=None):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", cache)
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        for name, value in (extra or {}).items():
            self.send_header(name, value)
        self.end_headers()

    def content(self, body, kind="text/html", status=200, cache="no-store", extra=None):
        data = body.encode("utf-8")
        self.headers_for(status, len(data), kind + "; charset=utf-8", cache, extra)
        if self.command != "HEAD":
            self.wfile.write(data)

    def json(self, body, status=200):
        return self.content(json.dumps(body), "application/json", status)

    def file(self, path, kind, public=False, download=False):
        if not path.is_file():
            return self.json({"error": "This asset is unavailable."}, 404)
        size = path.stat().st_size
        start, end, status = 0, size - 1, 200
        extra = {"Accept-Ranges": "bytes"}
        requested = self.headers.get("Range")
        if requested and kind in {"video/mp4", "audio/mpeg", "audio/mp4"}:
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", requested)
            valid = bool(match and (match[1] or match[2]))
            if valid and match[1]:
                start = int(match[1])
                end = min(end, int(match[2])) if match[2] else end
            elif valid:
                start = max(0, size - int(match[2]))
            if not valid or start > end:
                self.headers_for(416, 0, kind, extra={"Content-Range": f"bytes */{size}"})
                return
            extra["Content-Range"] = f"bytes {start}-{end}/{size}"
            status = 206
        if download:
            extra["Content-Disposition"] = 'attachment; filename="ponyglyph-background.zip"'
        cache = "public, max-age=31536000, immutable" if public else "no-store"
        self.headers_for(status, end - start + 1, kind, cache, extra)
        if self.command == "HEAD":
            return
        with path.open("rb") as source:
            source.seek(start)
            remaining = end - start + 1
            while remaining:
                chunk = source.read(min(remaining, 65536))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        url = urlsplit(self.path)
        path = url.path
        query = parse_qs(url.query)
        key = query.get("key", [""])[0]
        if path == "/":
            page = (PUBLIC / "index.html").read_text(encoding="utf-8")
            catalog = studio_catalog()
            data = json.dumps(catalog, separators=(",", ":")).replace("<", "\\u003c")
            scenes = catalog["scenes"]
            last_scene = re.search(r"(?:^|;\s*)ponyglyph_scene=([a-z0-9-]+)(?:;|$)",
                                   self.headers.get("Cookie", ""))
            previous_id = last_scene[1] if last_scene else None
            opening = secrets.choice([scene for scene in scenes if scene["id"] != previous_id] or scenes)
            opening_id = opening["id"]
            landscape = gallery_cards(scenes, opening_id)
            dark = gallery_cards(scenes, opening_id, dark=True)
            # Pages containing a checkout receipt must never send analytics.
            beacon = "" if "checkout" in parse_qs(url.query, keep_blank_values=True) else analytics_script()
            dark_scene = opening.get("collection") == "dark"
            score = (catalog["soundtrackUrl"] or "/dark-fantasy.mp3") if dark_scene else "/meadow.mp3"
            extra = {"Set-Cookie": f"ponyglyph_scene={opening_id}; Path=/; Max-Age=604800; SameSite=Lax; HttpOnly"}
            return self.content(page.replace("<!-- landscape-cards -->", landscape)
                                .replace("<!-- dark-cards -->", dark)
                                .replace("{{scene-id}}", opening_id)
                                .replace("{{scene-assets}}", opening["assets"])
                                .replace("{{scene-crop}}", str(opening["crop"]))
                                .replace("{{scene-class}}", "dark-scene" if dark_scene else "")
                                .replace("{{scene-score}}", escape(score))
                                .replace("{{scene-title}}", escape(opening["title"]))
                                .replace("{{scene-description}}", escape(opening["description"]))
                                .replace("<!-- scene-position -->", f"{scenes.index(opening) + 1} / {len(scenes)}")
                                .replace("<!-- studio-data -->", f'<script type="application/json" id="studio-data">{data}</script>')
                                .replace("<!-- web-analytics -->", beacon), extra=extra)
        if path in STATIC:
            filename, mime = STATIC[path]
            return self.file(PUBLIC / filename, mime if mime.startswith("audio/") else mime + "; charset=utf-8")

        if path == "/api/scenes":
            return self.json(studio_catalog())
        if path.startswith("/api/jobs/"):
            with JOBS_LOCK:
                job = JOBS.get(path.rsplit("/", 1)[-1])
                result = dict(job) if job and matches_key(job["key"], key) else None
            if result is None:
                return self.json({"error": "This generation job could not be found."}, 404)
            if result["state"] == "error":
                return self.json({"error": result["error"]}, 422)
            return self.json({field: value for field, value in result.items() if field not in {"key", "created"}})

        match = re.fullmatch(r"/(s|asset)/([a-z0-9-]+)(?:/([a-z0-9.]+))?/?", path)
        if match:
            route, slug, name = match.groups()
            scene, folder = scene_for(slug, key, public_only=route == "s")
            if scene:
                if route == "asset" and slug in BUILT_IN_SCENES and name == "thumb.jpg" and (folder / name).is_file():
                    return self.file(folder / name, "image/jpeg", True)
                if route == "asset" and slug in FEATURED_SCENES and name == "hero.webp":
                    return self.file(folder / name, "image/webp", True)
                if route == "asset" and slug in FEATURED_SCENES and name == "preview.mp4":
                    return self.file(folder / name, "video/mp4", True)
                if name in ASSETS:
                    return self.file(folder / name, ASSETS[name], scene["public"], name == "background.zip")
                if route == "s" and name == "embed":
                    return self.content(player_html(scene),
                                        extra={"Content-Security-Policy": "default-src 'none'; img-src 'self'; media-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'"})
                if route == "s" and name == "instructions.txt":
                    return self.content(instructions(scene), "text/plain")
                if route == "s" and name is None:
                    return self.content(snapshot_html(scene))
        return self.json({"error": "Page not found."}, 404)

    def do_POST(self):
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            self.close_connection = True
            return self.json({"error": "Use the Ponyglyph studio to make this request."}, 403)
        path = urlsplit(self.path).path
        if path not in {"/api/generate", "/api/publish"}:
            self.close_connection = True
            return self.json({"error": "Page not found."}, 404)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 8192 or self.headers.get_content_type() != "application/json":
                raise ValueError
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError
        except (ValueError, UnicodeError):
            self.close_connection = True
            return self.json({"error": "Send a valid JSON request."}, 400)
        if path == "/api/publish":
            slug, key = body.get("id"), body.get("key")
            if not isinstance(slug, str) or not isinstance(key, str):
                return self.json({"error": "A scene and its share key are required."}, 400)
            scene, folder = scene_for(slug, key)
            if scene is None:
                return self.json({"error": "This scene could not be found."}, 404)
            if not scene["public"]:
                (folder / "shared").touch(exist_ok=True)
            return self.json({"snapshot": "/s/" + slug})
        prompt = body.get("prompt")
        if not isinstance(prompt, str) or not 1 <= len(prompt.strip()) <= 1000:
            return self.json({"error": "Enter a prompt between 1 and 1000 characters."}, 400)
        base = body.get("base")
        base_key = body.get("key") or ""
        if (base is not None and not isinstance(base, str)) or not isinstance(base_key, str):
            return self.json({"error": "Choose a valid starting scene."}, 400)
        parent = scene_for(base, base_key) if base else (None, None)
        if base and not parent[0]:
            return self.json({"error": "The selected scene could not be found."}, 404)
        local_effects = effects(prompt)
        mode = body.get("mode", "local" if not KEY else "ai")
        if mode not in ("local", "ai"):
            return self.json({"error": "Choose a supported rendering mode."}, 400)
        claim = None
        if mode == "local":
            if not base:
                return self.json({"error": "New scenes require paid AI generation."}, 503)
            if not local_effects:
                return self.json({"error": "Free edits support binary glyphs, golden light, blue night, snowfall, rain and purple mist."}, 422)
        else:
            if not KEY or not checkout_link():
                return self.json({"error": "Paid AI generation is unavailable."}, 503)
            session = body.get("checkout")
            if not verify_checkout(session):
                return self.json({"error": "A completed Ponyglyph checkout is required for AI generation."}, 402)
            claim = claim_checkout(DATA, session)
            if not claim:
                return self.json({"error": "This checkout is already in use or has been redeemed."}, 409)
        job = queue_job(prompt.strip(), parent, local_effects, self.client_address[0], claim)
        if job is None:
            if claim:
                claim.unlink(missing_ok=True)
            return self.json({"error": "Generation is busy or your hourly limit was reached. Try again later."}, 429)
        return self.json(job, 202)


def main():
    if ORIGIN:
        origin = urlsplit(ORIGIN)
        if origin.scheme not in {"http", "https"} or not origin.hostname or origin.path or origin.query or origin.fragment or origin.username or re.search(r'[\s"<>]', ORIGIN):
            raise SystemExit("PONYGLYPH_PUBLIC_ORIGIN must be a plain HTTP or HTTPS origin.")
    parser = argparse.ArgumentParser(description="Start Ponyglyph")
    parser.add_argument("--host", default=studio_setting("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8765")))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    try:
        ffmpeg()
    except RuntimeError as exc:
        logger.warning("%s", exc)
    with Server((args.host, args.port), Handler) as server:
        print(f"Ponyglyph is ready at http://{args.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

