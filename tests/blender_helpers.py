# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared by the scripts that write samples. Only works inside Blender."""
import os
import re
import sys

import bpy
import zstandard

OUT = os.path.abspath(sys.argv[sys.argv.index("--") + 1])
os.makedirs(OUT, exist_ok=True)


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=False)


def add_text(name, body, register=False):
    text = bpy.data.texts.new(name)
    text.write(body)
    text.use_module = register
    return text


def add_driver(expression, index=0):
    fcurve = bpy.data.objects["Cube"].driver_add("location", index)
    fcurve.driver.type = "SCRIPTED"
    fcurve.driver.expression = expression


def scrub(path):
    """Blanks the folder names of local paths that Blender saves in the file.

    Same length, so the file structure does not change. Every folder is handled
    on its own because Blender can leave the tail of an old path behind.
    """
    folders = set(re.split(r"[\\/]", OUT + os.sep + os.path.expanduser("~"))) - {"", "Users", "tests", "samples"}
    with open(path, "rb") as fh:
        data = fh.read()
    packed = data[:4] == b"\x28\xb5\x2f\xfd"
    if packed:
        data = zstandard.ZstdDecompressor().stream_reader(data, read_across_frames=True).read()
    for name in folders:
        if not name.endswith(":"):
            data = re.sub(rb"(?i)(?<=[\\/])" + re.escape(name.encode()) + rb"(?=[\\/\0])",
                          b"x" * len(name.encode()), data)
    if packed:  # several frames in a row, as Blender does
        half = len(data) // 2
        data = b"".join(zstandard.ZstdCompressor().compress(d) for d in (data[:half], data[half:]))
    with open(path, "wb") as fh:
        fh.write(data)


def save(name, compress=False):
    path = os.path.join(OUT, name)
    bpy.ops.wm.save_as_mainfile(filepath=path, compress=compress, copy=True)
    scrub(path)
    with open(path, "rb") as fh:
        print("SAMPLE", name, os.path.getsize(path), fh.read(17))
