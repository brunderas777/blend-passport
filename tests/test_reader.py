# SPDX-License-Identifier: GPL-3.0-or-later
import gzip
import random
import re
import unittest
from pathlib import Path

from blend_passport import reader
from tests.factory import REGISTER, SHORT_END, LegacyBlend

SAMPLES = Path(__file__).parent / "samples"


def sample(name):
    return (SAMPLES / name).read_bytes()


class RealFiles(unittest.TestCase):
    """Files written by the real Blender 5.3 (see make_samples.py)."""

    def test_reads_blender_version(self):
        self.assertEqual(reader.read_blend(sample("clean.blend")).version, "5.3")

    def test_clean_file_has_no_code_and_no_problems(self):
        blend = reader.read_blend(sample("clean.blend"))
        self.assertEqual((blend.texts, blend.drivers, blend.problems), ([], [], []))

    def test_registered_text_is_auto_run_with_exact_body(self):
        (text,) = reader.read_blend(sample("auto_hello.blend")).texts
        self.assertEqual(text.name, "hello.py")
        self.assertEqual(text.body, 'print("hello from the test file")\n')
        self.assertTrue(text.auto_run)

    def test_registered_text_without_py_extension_is_auto_run(self):
        (text,) = reader.read_blend(sample("auto_no_extension.blend")).texts
        self.assertEqual((text.name, text.auto_run), ("notes", True))

    def test_unregistered_text_is_not_auto_run(self):
        (text,) = reader.read_blend(sample("manual.blend")).texts
        self.assertFalse(text.auto_run)

    def test_driver_expressions_are_found(self):
        blend = reader.read_blend(sample("driver.blend"))
        self.assertEqual(sorted(blend.drivers),
                         ["__import__('os').getpid() * 0", "sin(frame / 10) * 2"])

    def test_freestyle_script_is_marked(self):
        (text,) = reader.read_blend(sample("freestyle.blend")).texts
        self.assertTrue(text.freestyle)
        self.assertFalse(text.auto_run)

    def test_linked_library_is_listed(self):
        libraries = reader.read_blend(sample("linked.blend")).libraries
        self.assertTrue(any(p.endswith("clean.blend") for p in libraries), libraries)


class Compression(unittest.TestCase):
    def test_gzip_file_reads_like_plain_file(self):
        blend = reader.read_blend(gzip.compress(sample("auto_hello.blend"), 1))
        self.assertEqual(blend.texts[0].name, "hello.py")

    @unittest.skipUnless(reader.zstd_available(), "zstandard is not installed")
    def test_zstd_file_reads_like_plain_file(self):
        plain = reader.read_blend(sample("fake_downloader.blend"))
        packed = reader.read_blend(sample("fake_downloader_compressed.blend"))
        self.assertEqual(plain.texts, packed.texts)

    def test_zstd_without_decoder_is_refused_not_reported_clean(self):
        with self.assertRaises(reader.CannotRead):
            reader.read_blend(sample("fake_downloader_compressed.blend"), zstd=None)

    def test_decompression_bomb_is_refused(self):
        with self.assertRaises(reader.CannotRead):
            reader.read_blend(gzip.compress(b"BLENDER" + bytes(5_000_000)), max_bytes=1_000_000)


class OldFormats(unittest.TestCase):
    def test_reads_every_pointer_size_and_endianness(self):
        for pointer in (4, 8):
            for endian in "<>":
                with self.subTest(pointer=pointer, endian=endian):
                    data = LegacyBlend(pointer, endian).add_text(
                        "old.py", ["import bpy", "print(1)"], REGISTER).build()
                    blend = reader.read_blend(data)
                    self.assertEqual(blend.version, "2.79")
                    self.assertEqual(blend.texts[0].body, "import bpy\nprint(1)")
                    self.assertTrue(blend.texts[0].auto_run)
                    self.assertEqual(blend.problems, [])

    def test_short_end_marker_is_a_complete_file(self):
        data = LegacyBlend(4, ">").add_text("old.py", ["a = 1"]).build(end=SHORT_END)
        self.assertEqual(reader.read_blend(data).problems, [])

    def test_file_that_stops_inside_a_block_header_is_reported(self):
        data = LegacyBlend(4, ">").add_text("old.py", ["a = 1"]).build(end=b"DATA" + bytes(4))
        self.assertTrue(reader.read_blend(data).problems)

    def test_python_driver_from_before_2_50_is_found(self):
        for endian in "<>":
            with self.subTest(endian=endian):
                old = LegacyBlend(4, endian, 249)
                for number, (kind, name) in enumerate([(1, b"__import__('os')"), (0, b"Bone")]):
                    old.add(b"DATA", 5 + number, old.pack(
                        "IpoDriver", {"type": kind, "name": name}), "IpoDriver")
                blend = reader.read_blend(old.build())
                self.assertEqual(blend.drivers, ["__import__('os')"])
                self.assertEqual(blend.problems, [])


class HiddenInside(unittest.TestCase):
    def test_script_in_a_packed_library_is_found(self):
        (text,) = reader.read_blend(sample("packed_library.blend")).texts
        self.assertEqual((text.name, text.auto_run, text.inside), ("hello.py", True, True))

    def test_top_level_script_is_not_marked_as_inside(self):
        self.assertFalse(reader.read_blend(sample("auto_hello.blend")).texts[0].inside)

    def test_windows_program_is_counted(self):
        program = b"MZ".ljust(0x3C, b"\0") + (0x40).to_bytes(4, "little") + b"PE\0\0"
        blend = LegacyBlend()
        blend.add(b"DATA", 5, program)
        blend.add(b"DATA", 6, b"MZ is just two letters".ljust(80))
        self.assertEqual(reader.read_blend(blend.build()).programs, 1)

    def test_endless_nesting_is_reported(self):
        data = LegacyBlend().add_text("x.py", ["a = 1"]).build()
        for _ in range(8):
            outer = LegacyBlend()
            outer.add(b"DATA", 5, data)
            data = outer.build()
        self.assertTrue(reader.read_blend(data).problems)

    def test_damaged_inner_file_is_reported(self):
        outer = LegacyBlend()
        outer.add(b"DATA", 5, b"BLENDER-v279 and then nothing")
        self.assertTrue(reader.read_blend(outer.build()).problems)


class HostileFiles(unittest.TestCase):
    def test_other_file_type_is_rejected(self):
        with self.assertRaises(reader.CannotRead):
            reader.read_blend(b"PK\x03\x04 not a blend file")

    def test_looping_line_list_stops_and_is_reported(self):
        data = LegacyBlend().add_text("loop.py", ["a = 1", "b = 2"], loop=True).build()
        blend = reader.read_blend(data)
        self.assertEqual(blend.texts[0].body, "a = 1\nb = 2")
        self.assertTrue(blend.problems)

    def test_truncated_file_is_reported_as_problem(self):
        data = sample("auto_hello.blend")
        self.assertTrue(reader.read_blend(data[: len(data) // 2]).problems)

    def test_random_damage_never_crashes_the_reader(self):
        original = LegacyBlend().add_text("x.py", ["import os", "os.getcwd()"], REGISTER).build()
        rng = random.Random(7)
        for _ in range(3000):
            data = bytearray(original)
            for _ in range(rng.randint(1, 6)):
                data[rng.randrange(12, len(data))] = rng.randrange(256)
            try:
                reader.read_blend(bytes(data))
            except reader.CannotRead:
                pass


class Privacy(unittest.TestCase):
    def test_samples_do_not_contain_local_paths(self):
        """Blender saves local paths in .blend files: keep them off GitHub.

        It also leaves the tail of an old path behind when it shortens one, so
        single folder names are checked, not only whole paths.
        """
        folders = {part for part in SAMPLES.resolve().parts[1:-2] if len(part) > 4} - {"Users"}
        local = [rb"\\users\\(?!x+[\\\0])", rb"\\appdata\\"]
        local += [rb"\\" + re.escape(name.encode()) + rb"\\" for name in folders]
        for path in SAMPLES.glob("*.blend"):
            data = path.read_bytes()
            if data[:4] == reader.ZSTD_MAGIC:
                if not reader.zstd_available():
                    continue
                data = reader._unzstd(data, reader.MAX_BYTES)
            with self.subTest(path.name):
                found = re.search(b"|".join(local), data, re.I)
                self.assertIsNone(found)


if __name__ == "__main__":
    unittest.main()
