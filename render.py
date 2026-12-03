"""Convert a still or fixed-camera clip to colored ASCII and encode a silent loop."""
from dataclasses import dataclass
import io
import math
import os
from pathlib import Path
import shutil
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageFilter

COLS, ROWS, CELL, FPS = 480, 270, 5, 18
WIDTH, HEIGHT = COLS * CELL, ROWS * CELL


def ffmpeg():
    executable = os.getenv("FFMPEG_PATH") or shutil.which("ffmpeg")
    if executable:
        return executable
    roots = (Path(os.getenv("LOCALAPPDATA", ".")), Path.home() / "AppData" / "Local")
    for root in roots:
        winget = root / "Microsoft" / "WinGet" / "Packages"
        matches = sorted(winget.glob("Gyan.FFmpeg_*/*/bin/ffmpeg.exe"))
        if matches:
            return str(matches[-1])
    raise RuntimeError("Install FFmpeg or set FFMPEG_PATH before rendering backgrounds.")


def fitted_image(data, size):
    with Image.open(io.BytesIO(data)) as image:
        return ImageOps.fit(image.convert("RGB"), size, Image.Resampling.LANCZOS)


def reference_jpeg(data):
    output = io.BytesIO()
    fitted_image(data, (1280, 720)).save(output, format="JPEG", quality=92)
    return output.getvalue()


def glyph_masks(alphabet=".:,;+=ox%#@|-/" + chr(92)):
    font = None
    for name in ("consola.ttf", "DejaVuSansMono.ttf"):
        try:
            font = ImageFont.truetype(name, CELL + 1)
            break
        except OSError:
            continue
    font = font or ImageFont.load_default(size=CELL + 1)
    masks = []
    for char in alphabet:
        image = Image.new("L", (CELL, CELL))
        ImageDraw.Draw(image).text((CELL / 2, CELL / 2 + .3), char, fill=255, font=font, anchor="mm")
        masks.append(np.asarray(image, dtype=np.float32) / 255)
    return np.stack(masks)


GLYPHS = glyph_masks()
GRID_Y, GRID_X = np.mgrid[0:ROWS, 0:COLS]
GRAIN = np.random.default_rng(19).uniform(-.009, .009, (ROWS, COLS)).astype(np.float32)
LUMA = np.array([.2126, .7152, .0722], dtype=np.float32)


@dataclass
class GlyphFrame:
    pixels: np.ndarray
    codes: np.ndarray
    ink: np.ndarray
    opacity: np.ndarray


def ascii_frame(pixels, atlas=GLYPHS):
    layer = pixels if isinstance(pixels, GlyphFrame) else None
    if layer is not None:
        pixels = layer.pixels
    color = pixels.astype(np.float32) / 255
    luma = color @ LUMA
    density = np.clip((luma ** .78 + GRAIN) * 11, 0, 10).astype(np.intp)
    # Align strokes with strong contours to preserve branches, rails and rooflines.
    dy, dx = np.gradient(luma)
    direction = np.where(abs(dx) > 2 * abs(dy), 11,
                         np.where(abs(dy) > 2 * abs(dx), 12, np.where(dx * dy > 0, 13, 14)))
    density = np.where(np.hypot(dx, dy) > .072, direction, density)
    if layer is not None:
        density = np.where(layer.opacity > .08, layer.codes, density)
    background = color ** .88 * .92 + .018
    light_ink = np.minimum(1, color ** .55 * 1.46 + .16)
    dark_ink = color ** 1.2 * .47
    ink_mix = np.clip((luma - .55) / .23, 0, 1)[..., None]
    glyph_color = light_ink * (1 - ink_mix) + dark_ink * ink_mix
    contrast = np.full((*luma.shape, 1), .55, dtype=np.float32)
    if layer is not None:
        weight = layer.opacity[..., None]
        glyph_color = glyph_color * (1 - weight) + layer.ink * weight
        contrast += .45 * weight
    stroke = (glyph_color - background) * contrast

    # Keep float compositing buffers small on constrained hosting instances.
    height, width = luma.shape
    result = np.empty((height * CELL, width * CELL, 3), np.uint8)
    for start in range(0, height, 16):
        rows = slice(start, min(start + 16, height))
        cells = atlas[density[rows]][..., None] * stroke[rows, :, None, None, :]
        cells += background[rows, :, None, None, :]
        np.clip(cells, 0, 1, out=cells)
        cells *= 255
        np.rint(cells, out=cells)
        strip = cells.transpose(0, 2, 1, 3, 4).reshape(-1, width * CELL, 3)
        result[rows.start * CELL:rows.stop * CELL] = strip
    return result


def read_video(path):
    run = subprocess.run(
        [ffmpeg(), "-hide_banner", "-loglevel", "error", "-i", str(path), "-t", "9",
         "-an", "-vf", f"fps={FPS},scale={COLS}:{ROWS}:force_original_aspect_ratio=increase,crop={COLS}:{ROWS}",
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True, timeout=90, check=True,
    )
    frames = np.frombuffer(run.stdout, dtype=np.uint8).reshape(-1, ROWS, COLS, 3)
    if len(frames) < 2:
        raise RuntimeError("The video service returned too few frames.")
    return frames


def video_loop(path, starting_frame=None):
    frames = read_video(path)
    if starting_frame is not None:
        frames = list(frames)
        frames[0] = np.asarray(fitted_image(starting_frame, (COLS, ROWS)))
    # Traverse the same fixed camera path on the return trip. Avoid repeated endpoint frames.
    yield from frames
    yield from frames[-2:0:-1]


def effects(prompt):
    prompt = prompt.lower()
    wants = {
        "binary": ("binary", "zeros and ones", "zeroes and ones"),
        "warm": ("gold", "warm", "sunset", "orange", "amber", "autumn", "fall", "pink", "rose", "red", "sunrise"),
        "night": ("night", "blue", "darker", "darken", "deepen", "moon", "midnight", "cool"),
        "snow": ("snow", "winter", "frost", "blizzard", "icy"),
        "mist": ("mist", "fog", "haze", "purple", "lilac", "violet"),
        "rain": ("rain", "drizzle", "storm"),
    }
    return {mode for mode, words in wants.items() if any(word in prompt for word in words)}


# Normalized shorelines and silhouettes traced on the six retained paintings.
REGIONS = {
    "eclipse": [(0,.7),(.45,.65),(.82,.7),(1,.87),(1,1),(0,1)],
    "shrine": [(0,.74),(.35,.71),(.66,.73),(1,.81),(1,1),(0,1)],
    "embers": [(0,.23),(1,.2),(1,.82),(0,.87)],
    "wisps": [(.05,.43),(.92,.45),(.88,.88),(.13,.87)],
    "fjord": [(0,.62),(.49,.60),(.55,.64),(.92,.80),(.83,.88),(.55,.99),(0,1)],
    "lake": [(0,.57),(.54,.56),(.45,.64),(.39,.70),(.72,.80),(.75,.9),(.56,1),(0,.91)],
    "stream": [(.21,.70),(.38,.70),(.34,.76),(.49,.80),(.72,.88),(.81,.94),(.84,1),(.52,1),(.37,.87),(.20,.78)],
    "puddles": [(0,1),(.26,.58),(.35,.58),(.42,.79),(.83,1)],
    "aurora": [(0,0),(.93,0),(.90,.16),(.73,.32),(.57,.40),(.43,.44),(.31,.37),(.20,.20),(.09,.17),(0,.23)],
    "village": [(0,.17),(.23,.22),(.44,.14),(.64,.09),(.57,.24),(.35,.38),(.14,.39),(0,.35)],
    "leaves": [(.28,.01),(1,0),(1,.29),(.79,.32),(.67,.26),(.49,.40),(.27,.48),(.35,.29)],
    "harbour": [(.33,0),(1,0),(1,.24),(.76,.24),(.59,.16),(.48,.17)],
}

def soft_region(points):
    mask = Image.new("L", (COLS, ROWS))
    ImageDraw.Draw(mask).polygon([(round(x * COLS), round(y * ROWS)) for x, y in points], fill=255)
    return np.asarray(mask.filter(ImageFilter.GaussianBlur(2)), dtype=np.float32) / 255


def glyph_layer(still, modes, rng):
    # Each mote owns a starting cell and travel path. Paint its glyph at the
    # destination on each frame; never sample the painting at displaced coordinates.
    regions = {name: soft_region(points) for name, points in REGIONS.items() if name in modes}
    water = next((regions[k] for k in ("fjord", "lake", "stream", "puddles", "eclipse", "shrine") if k in regions), None)
    tracks = []
    def seed(mask, count, kind, color):
        rows, cols = np.where(mask > .5)
        if not len(rows):
            return
        pick = rng.integers(len(rows), size=count)
        tracks.append((kind, rows[pick], cols[pick], rng.random(count), mask, color))

    if "aurora" in regions:
        sky = regions["aurora"]
        # Retire the painted ribbons inside the sky and rebuild the light with glyphs.
        sky_color = np.array([45, 64, 108]) + (GRID_Y / ROWS)[..., None] * [50, 65, 70]
        still[:] = still * (1 - .90 * sky[..., None]) + sky_color * .90 * sky[..., None]
    if water is not None:
        seed(water, 1900, "ripple", [.73, .93, .95])
    if "embers" in regions:
        seed(regions["embers"], 170, "ember", [1, .58, .33])
    if "wisps" in regions:
        seed(regions["wisps"], 115, "wisp", [.43, 1, .87])
    if "stars" in modes:
        seed((GRID_Y < ROWS * .23) & (GRID_X < COLS * .70), 105, "star", [1, .93, .72])
    for name in ("leaves", "harbour", "village"):
        if name in regions:
            seed(regions[name], 240, "breeze", [.93, .87, .70])
    if modes & {"snow", "rain"}:
        seed(np.ones((ROWS, COLS)), 290, "rain" if "rain" in modes else "snow", [.84, .92, 1])

    x, y = GRID_X / COLS, GRID_Y / ROWS
    def draw(frame, turn):
        codes = np.zeros((ROWS, COLS), np.uint8)
        ink = np.zeros((ROWS, COLS, 3), np.float32)
        opacity = np.zeros((ROWS, COLS), np.float32)
        angle = math.tau * turn
        if "aurora" in regions:
            for band, tint in enumerate(([.58,1,.81], [.62,.78,1], [.76,1,.83])):
                # A moving crest emits upright strokes; its thin lower edge and
                # vertically fading rays are synthesized directly on the lattice.
                crest = .12 + .078*band + .075*np.sin(7*x - angle + band) + .027*np.sin(17*x + angle)
                above = crest - y
                rays = .54 + .46*np.cos(133*x - 2*angle + 2*np.sin(17*x + angle))
                energy = np.exp(-np.abs(above) / np.where(above > 0, .06, .007))
                weight = regions["aurora"] * energy * rays
                active = weight > opacity
                opacity[active] = weight[active]
                codes[active] = np.where(weight[active] > .48, 11, np.where(weight[active] > .18, 13, 1))
                ink[active] = tint
                frame += (weight[..., None] * np.array(tint) * 51).astype(np.float32)
        for kind, row, col, offset, mask, tint in tracks:
            life = (turn + offset) % 1
            if kind in ("snow", "rain"):
                r = (row + int(turn * ROWS)) % ROWS
                c = (col + np.rint(2*np.sin(angle + offset*6)).astype(int)) % COLS
                glyph = 13 if kind == "rain" else 5
            elif kind in ("ember", "wisp"):
                r = np.clip(row - (life * (34 if kind == "ember" else 18)).astype(int), 0, ROWS - 1)
                c = np.clip(col + np.rint(9*np.sin(math.tau*life)).astype(int), 0, COLS - 1)
                glyph = 5 if kind == "wisp" else 2
            else:
                r = (row + np.rint(1.5*np.sin(math.tau*life)).astype(int)) % ROWS
                c = (col + (life * (3 if kind == "star" else 22)).astype(int)) % COLS
                glyph = {"ripple":12, "star":5, "breeze":2}[kind]
            strength = np.sin(math.pi*life)**2 * mask[r,c]
            codes[r,c], ink[r,c], opacity[r,c] = glyph, tint, strength
        return GlyphFrame(np.clip(frame,0,255).astype(np.uint8), codes, ink, opacity)
    return draw


def still_loop(source, modes, seed=17, initial_effect=0):
    still = np.asarray(fitted_image(source, (COLS, ROWS)), dtype=np.float32)
    rng = np.random.default_rng(seed)
    draw = glyph_layer(still, modes, rng)
    mist = (1 + np.sin(GRID_Y * .12 + GRID_X * .018)) * .5
    luma = still @ np.array([.2126, .7152, .0722])
    middle = np.clip(1 - np.abs(luma / 255 - .46) * 2, .0, 1)
    tree_mask = (middle * (GRID_Y > ROWS * .23))[..., None]

    for index in range(FPS * 6):
        turn = index / (FPS * 6)
        travel = (1 - math.cos(math.tau * turn)) * .5
        phase = initial_effect + (1 - initial_effect) * travel
        frame = still.copy()
        if "warm" in modes:
            frame += phase * middle[..., None] * np.array([55, 9, -30])
        if "night" in modes:
            frame *= 1 - phase * .28
            frame += phase * middle[..., None] * np.array([-12, 7, 31])
        if "mist" in modes:
            wave = .7 + .3 * np.sin(GRID_X * .045 + math.tau * turn)
            frame += phase * (mist * wave)[..., None] * np.array([26, 12, 42])
        if "snow" in modes:
            frame = frame * (1 - phase * tree_mask * .32) + phase * tree_mask * np.array([27, 35, 46])
        yield draw(frame, turn)


def encode_loop(frames, destination, binary=False):
    atlas = glyph_masks("010110101010101") if binary else GLYPHS
    command = [
        ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo",
        "-pixel_format", "rgb24", "-video_size", f"{WIDTH}x{HEIGHT}", "-framerate", str(FPS),
        "-i", "-", "-an", "-c:v", "libx264", "-threads", "2", "-preset", "veryfast",
         "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(destination / "loop.mp4"),
    ]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE) as process:
        try:
            for index, frame in enumerate(frames):
                rendered = ascii_frame(frame, atlas)
                if index == 0:
                    Image.fromarray(rendered).save(destination / "poster.jpg", quality=92, subsampling=0)
                process.stdin.write(rendered.tobytes())
        finally:
            process.stdin.close()
        error = process.stderr.read().decode(errors="replace")
        if process.wait():
            raise RuntimeError("The ASCII loop could not be encoded. " + error.strip())

