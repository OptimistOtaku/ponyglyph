"""Render a new version of the examples from the retained source artwork."""
import subprocess
import sys
from pathlib import Path
from PIL import Image

from catalog import LIVE_SCENES, SAMPLES, pack
from render import ffmpeg, encode_loop, reference_jpeg, still_loop

if len(sys.argv) != len(LIVE_SCENES) + 1:
    raise SystemExit("Usage: python build_samples.py aurora stars bookshop lakeside city forest")
for (slug, scene), source in zip(LIVE_SCENES.items(), sys.argv[1:], strict=True):
    folder = SAMPLES / slug
    folder.mkdir(exist_ok=False)
    artwork = reference_jpeg(Path(source).read_bytes())
    (folder / "reference.jpg").write_bytes(artwork)
    encode_loop(still_loop(artwork, set(scene["localModes"])), folder)
    with Image.open(folder / "poster.jpg") as thumbnail:
        thumbnail.thumbnail((640, 360), Image.Resampling.LANCZOS)
        thumbnail.save(folder / "thumb.jpg", quality=82, optimize=True)
    subprocess.run([ffmpeg(), "-loglevel", "error", "-i", str(folder / "loop.mp4"),
                    "-vf", "scale=480:270,fps=12", "-crf", "24", "-an", "-movflags", "+faststart",
                    str(folder / "preview.mp4")], check=True)
    pack(folder, scene)
    print("Rendered", slug, flush=True)

