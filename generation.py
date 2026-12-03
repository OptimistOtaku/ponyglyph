"""Server-side Runway integration. Rendering and exports remain local."""
import base64
import json
from pathlib import Path
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from render import encode_loop, reference_jpeg, video_loop
from settings import studio_setting


class GenerationError(RuntimeError):
    pass


def as_data(jpeg):
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")


def fetch_media(url, limit):
    if urlsplit(url).scheme != "https" and not studio_setting("RUNWAY_API"):
        raise GenerationError("The generation service returned an invalid media link.")
    with urlopen(url, timeout=45) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise GenerationError("The generated media exceeded the rendering size limit.")
    return data


class Runway:
    def __init__(self, key):
        self.origin = studio_setting("RUNWAY_API", "https://api.dev.runwayml.com").rstrip("/")
        self.poll_interval = float(studio_setting("POLL_SECONDS", "5"))
        self.headers = {
            "Authorization": "Bearer " + key,
            "X-Runway-Version": "2024-11-06",
            "Content-Type": "application/json",
        }

    def request(self, path, payload=None):
        body = json.dumps(payload).encode() if payload is not None else None
        try:
            with urlopen(Request(self.origin + path, data=body, headers=self.headers), timeout=45) as response:
                return json.load(response)
        except HTTPError as exc:
            hints = {
                401: "Check the Runway API key configured on the server.",
                402: "The Runway account needs generation credits.",
                429: "Runway is busy or rate limited. Try again shortly.",
            }
            raise GenerationError(hints.get(exc.code, f"Runway returned an error ({exc.code}). Try a different prompt.")) from exc

    def task(self, endpoint, payload):
        task_id = self.request(endpoint, payload)["id"]
        deadline = time.monotonic() + 540
        while time.monotonic() < deadline:
            time.sleep(self.poll_interval)
            task = self.request("/v1/tasks/" + task_id)
            state = task["status"]
            if state == "SUCCEEDED" and task.get("output"):
                return task["output"][0]
            if state in {"FAILED", "CANCELLED", "SUCCEEDED"}:
                raise GenerationError("Runway could not create this scene. Try revising the prompt.")
        raise GenerationError("Generation took too long. Try again in a moment.")

    def image(self, prompt, reference=None):
        payload = {"model": "gen4_image", "ratio": "1280:720", "promptText": prompt[:1000]}
        if reference is not None:
            payload["referenceImages"] = [{"uri": as_data(reference), "tag": "scene"}]
        return reference_jpeg(fetch_media(self.task("/v1/text_to_image", payload), 20 * 1024 * 1024))

    def clip(self, prompt, first, last):
        payload = {
            "model": "kling3.0_standard",
            "promptImage": [{"uri": as_data(first), "position": "first"},
                            {"uri": as_data(last), "position": "last"}],
            "ratio": "1280:720", "duration": 5, "audio": False,
            "promptText": prompt[:1000],
        }
        return fetch_media(self.task("/v1/image_to_video", payload), 64 * 1024 * 1024)


def generate(client, prompt, folder, source, render_status):
    art_direction = (" Cinematic website background. Fixed wide camera, rich lighting, high silhouette contrast, "
                     "no words, graphics or letterboxing. Allow breathing room for foreground web text.")
    if source:
        starting = source
        final = client.image("Edit @scene as follows, preserving the framing and landmarks: " + prompt + art_direction, source)
        # Full-scene edits become the next editable reference.
        reference = final
    else:
        starting = client.image("Show the opening state only. " + prompt + art_direction)
        final = client.image(
            "Use @scene as the exact same fixed-camera composition. Show the final requested state, or only a "
            "small ambient change if no transformation is specified. " + prompt + art_direction, starting,
        )
        reference = starting
    clip = Path(folder) / "source.mp4"
    clip.write_bytes(client.clip("Locked camera. Add visible, gentle motion to natural features present in the scene, such as drifting clouds, flowing curtains of light, wind in foliage, or rippling water reflections. Keep buildings and terrain anchored. Animate continuously without cuts. " + prompt, starting, final))
    try:
        render_status()
        encode_loop(video_loop(clip), folder, binary="binary" in prompt.lower())
        (folder / "reference.jpg").write_bytes(reference)
    finally:
        clip.unlink(missing_ok=True)

