from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent
SAMPLES = ROOT / "samples"
SCENES = {
    "lakeside": {
        "title": "Lakeside seasons", "description": "Autumn light fades into winter.",
        "crop": 68, "heading": "Find your|still point.", "kicker": "THE QUIET HOURS",
    },
    "city": {
        "title": "City after dark", "description": "Dusk gives way to violet city lights.",
        "crop": 70, "heading": "After the|last light.", "kicker": "AFTER HOURS",
    },
    "forest": {
        "title": "First snowfall", "description": "A blue-hour clearing fills with snow.",
        "crop": 64, "heading": "Into the|quiet.", "kicker": "WINTER FIELD NOTES",
    },
}
HD_SCENES = {f"{slug}-hd": scene for slug, scene in SCENES.items()}
PAINTINGS = {
    "lakeside-maple": {**SCENES["lakeside"], "title": "The lakeside swing",
                      "description": "An amber maple leans over the alpine shallows.", "crop": 70},
    "city-tram": {**SCENES["city"], "title": "The harbour tram",
                  "description": "A scarlet tram above the tiled roofs of a coastal town.", "crop": 52},
    "forest-cabin": {**SCENES["forest"], "title": "Shelter in the pines",
                     "description": "A red cabin beside a snow-lined mountain stream.", "crop": 53},
}
FINE_SCENES = {
    "aurora-fjord": {"title": "Northern lights", "description": "A warm window beneath the aurora on a quiet fjord.",
                     "crop": 65, "heading": "Under the|northern sky.", "kicker": "ARCTIC EVENING"},
    "starry-village": {"title": "Starry night", "description": "A crescent moon watches over the village rooftops.",
                       "crop": 60, "heading": "When the|village sleeps.", "kicker": "MOONRISE"},
    "rainy-bookshop": {"title": "The rainy bookshop", "description": "Lamplight spills across rain-polished cobblestones.",
                       "crop": 56, "heading": "A place|to linger.", "kicker": "RAINY MORNING"},
    **{slug + "-fine": info for slug, info in PAINTINGS.items()},
}
SCENE_MOTION = {
    "aurora-fjord": ("aurora", "fjord"),
    "starry-village": ("stars", "village"),
    "rainy-bookshop": ("rain", "puddles"),
    "lakeside-maple-fine": ("lake", "leaves", "night", "snow"),
    "city-tram-fine": ("harbour", "night", "mist"),
    "forest-cabin-fine": ("stream", "snow", "mist"),
}
MOTION_SCENES = {slug + "-motion": {**info, "localModes": SCENE_MOTION[slug]}
               for slug, info in FINE_SCENES.items()}
LIVE_SCENES = {slug + "-glyphs": {**info, "localModes": SCENE_MOTION[slug]} for slug, info in FINE_SCENES.items()}
DARK_SCENES = {
    "eclipse-abbey": {"title": "The Eclipse Abbey", "description": "An abandoned bell tower watches a copper eclipse.",
                     "crop": 58, "heading": "When the|bells stop.", "kicker": "DARK FANTASY",
                     "collection": "dark", "localModes": ("eclipse", "embers")},
    "drowned-shrine": {"title": "The Drowned Shrine", "description": "Cold lights lead deeper into a flooded forest.",
                      "crop": 52, "heading": "Follow the|cold lights.", "kicker": "DARK FANTASY",
                      "collection": "dark", "localModes": ("shrine", "wisps")},
    "ash-dragon": {"title": "The Ash Dragon's Grave", "description": "Ash drifts through the ribs of a dragon that became a bridge.",
                   "crop": 58, "heading": "Under the|ancient bones.", "kicker": "DARK FANTASY",
                   "collection": "dark", "localModes": ("embers",)},
    "moonfall-observatory": {"title": "The Moonfall Observatory", "description": "Cold lights rise around a broken astrolabe above the clouds.",
                             "crop": 54, "heading": "Where the|moon fell.", "kicker": "DARK FANTASY",
                             "collection": "dark", "localModes": ("wisps", "stars")},
}
FEATURED_SCENES = {**LIVE_SCENES, **DARK_SCENES}
BUILT_IN_SCENES = {**SCENES, **HD_SCENES, **PAINTINGS, **FINE_SCENES, **MOTION_SCENES, **FEATURED_SCENES}

GUIDE = """Ponyglyph background

Place the MP4 and poster in your site's static assets. Use a native <video>
with muted, loop, and playsinline. Fill the hero with object-fit: cover and
keep the video behind the existing content with pointer-events: none.
Leave the provided poster visible until playback starts and whenever playback
fails or reduced motion is requested. Add a keyboard-accessible pause button.
Verify the crop, text readability, and button interactions at desktop and
mobile sizes. These two media files can be served by your own site.
"""


def instructions(scene):
    return f"{scene['title']}\nSuggested CSS object-position: {scene['crop']}% center.\n\n" + GUIDE


def pack(directory, scene):
    with zipfile.ZipFile(directory / "background.zip", "w", zipfile.ZIP_DEFLATED) as bundle:
        for name in ("loop.mp4", "poster.jpg"):
            bundle.write(directory / name, name, compress_type=zipfile.ZIP_STORED)
        bundle.writestr("README.txt", instructions(scene))

