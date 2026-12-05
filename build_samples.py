"""Render a new version of the examples from the retained source artwork."""
import argparse
import subprocess
from pathlib import Path
from PIL import Image

from catalog import DARK_SCENES, LIVE_SCENES, SAMPLES, pack
from render import ffmpeg, encode_loop, reference_jpeg, still_loop

parser = argparse.ArgumentParser()
parser.add_argument("--dark", action="store_true")
parser.add_argument("--scene", action="append", help="Render only these scene IDs, in the order given.")
parser.add_argument("sources", nargs="+")
args = parser.parse_args()
scenes = DARK_SCENES if args.dark else LIVE_SCENES
if args.scene:
    unknown = set(args.scene) - scenes.keys()
    if unknown or len(args.scene) != len(set(args.scene)):
        parser.error("Choose distinct scene IDs from the selected collection.")
    scenes = {slug: scenes[slug] for slug in args.scene}
if len(args.sources) != len(scenes):
    parser.error("Supply one image for each scene in catalog order.")
for (slug, scene), source in zip(scenes.items(), args.sources, strict=True):
    folder = SAMPLES / slug
    folder.mkdir(exist_ok=False)
    artwork = reference_jpeg(Path(source).read_bytes())
    (folder / "reference.jpg").write_bytes(artwork)
    encode_loop(still_loop(artwork, set(scene["localModes"])), folder)
    with Image.open(folder / "poster.jpg") as thumbnail:
        hero = thumbnail.copy()
        hero.thumbnail((1440, 810), Image.Resampling.LANCZOS)
        hero.save(folder / "hero.webp", quality=82, method=6)
        thumbnail.thumbnail((640, 360), Image.Resampling.LANCZOS)
        thumbnail.save(folder / "thumb.jpg", quality=82, optimize=True)
    subprocess.run([ffmpeg(), "-loglevel", "error", "-i", str(folder / "loop.mp4"),
                    "-vf", "scale=480:270,fps=12", "-crf", "24", "-an", "-movflags", "+faststart",
                    str(folder / "preview.mp4")], check=True)
    pack(folder, scene)
    print("Rendered", slug, flush=True)

