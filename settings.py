"""Environment settings with compatibility for existing deployments."""
import os


def studio_setting(name, default=""):
    return os.getenv("PONYGLYPH_" + name, os.getenv("GLYPHFIELD_" + name, default))
