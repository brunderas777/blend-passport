# SPDX-License-Identifier: GPL-3.0-or-later
"""Writes REAL, HARMLESS .blend files for the tests. Run it with Blender:

    blender --background --factory-startup --disable-autoexec \
            --python tests/make_samples.py -- tests/samples

No sample does anything harmful: the "suspicious" ones keep their code inside
`if False:` and use the reserved `.invalid` domain, which cannot exist.
"""
import os
import re
import sys

import bpy
import zstandard

OUT = os.path.abspath(sys.argv[sys.argv.index("--") + 1])
os.makedirs(OUT, exist_ok=True)

RIG_UI = '''import bpy

class TEST_PT_rig(bpy.types.Panel):
    bl_label = "Rig controls"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Rig"

    def draw(self, context):
        self.layout.label(text="Test panel")

def register():
    bpy.utils.register_class(TEST_PT_rig)

register()
'''

# Has the SHAPE of a downloader, but never runs.
FAKE_DOWNLOADER = '''import base64
import subprocess
import urllib.request

if False:  # test sample: never runs
    url = base64.b64decode("aHR0cHM6Ly90ZXN0LmludmFsaWQvZmlsZS56aXA=").decode()
    data = urllib.request.urlopen(url).read()
    subprocess.Popen(["program-that-does-not-exist"])
'''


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


reset()
save("clean.blend")

reset()
add_text("hello.py", 'print("hello from the test file")\n', register=True)
save("auto_hello.blend")

reset()
add_text("notes", 'print("name without extension")\n', register=True)
save("auto_no_extension.blend")

reset()
add_text("tool.py", 'print("only starts by hand")\n')
save("manual.blend")

reset()
add_text("rig_ui.py", RIG_UI, register=True)
save("rig_panel.blend")

reset()
add_text("texture_loader.py", FAKE_DOWNLOADER, register=True)
save("fake_downloader.blend")
save("fake_downloader_compressed.blend", compress=True)

reset()
add_driver("sin(frame / 10) * 2", 0)
add_driver("__import__('os').getpid() * 0", 1)
save("driver.blend")

reset()
style = add_text("style.py", 'print("freestyle style")\n')
layer = bpy.context.scene.view_layers[0]
layer.freestyle_settings.mode = "SCRIPT"
layer.freestyle_settings.modules.new().script = style
save("freestyle.blend")

reset()
source = os.path.join(OUT, "clean.blend")
with bpy.data.libraries.load(source, link=True) as (src, dst):
    dst.objects = ["Cube"]
bpy.context.scene.collection.objects.link(dst.objects[0])
save("linked.blend")

# A library with an auto-run script, packed INSIDE another file.
source = os.path.join(OUT, "auto_hello.blend")
reset()
with bpy.data.libraries.load(source, link=True) as (src, dst):
    dst.objects = ["Cube"]
bpy.context.scene.collection.objects.link(dst.objects[0])
# Blender only packs libraries with a relative path, so save first.
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "packed_library.blend"))
bpy.ops.file.make_paths_relative()
bpy.ops.file.pack_libraries()
save("packed_library.blend")

# A real Rigify rig: it has legitimate scripts that start on their own.
reset()
bpy.ops.preferences.addon_enable(module="rigify")
bpy.ops.object.armature_human_metarig_add()
bpy.ops.pose.rigify_generate()
save("rigify_rig.blend")

print("DONE")
