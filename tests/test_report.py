# SPDX-License-Identifier: GPL-3.0-or-later
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from blend_passport.__main__ import main
from blend_passport.messages import LANGUAGES, TEXTS, Message
from blend_passport.reader import Blend, Text, read_blend
from blend_passport.report import assess, render_html, render_text

SAMPLES = Path(__file__).parent / "samples"
DOWNLOAD = "import subprocess\nsubprocess.run(['x'])"


def passport_of(name):
    return assess(read_blend((SAMPLES / name).read_bytes()))


def level_of(**fields):
    return assess(Blend("5.3", **fields)).level


class Levels(unittest.TestCase):
    def test_real_files(self):
        expected = {
            "clean.blend": "none", "manual.blend": "low", "auto_hello.blend": "low",
            "rig_panel.blend": "low", "rigify_rig.blend": "low", "linked.blend": "low",
            "packed_library.blend": "low", "fake_downloader.blend": "high", "driver.blend": "high",
            "campaign_rig_script.blend": "high", "campaign_loader.blend": "high",
        }
        self.assertEqual({name: passport_of(name).level for name in expected}, expected)

    def test_same_code_weighs_less_if_it_does_not_start_alone(self):
        self.assertEqual(level_of(texts=[Text("a", DOWNLOAD, auto_run=True)]), "high")
        self.assertEqual(level_of(texts=[Text("a", DOWNLOAD, freestyle=True)]), "high")
        self.assertEqual(level_of(texts=[Text("a", DOWNLOAD)]), "medium")

    def test_hidden_dynamic_code_that_starts_alone_is_high(self):
        code = "import base64\nexec(base64.b64decode(x))"
        self.assertEqual(level_of(texts=[Text("a", code, auto_run=True)]), "high")

    def test_unreadable_script_that_starts_alone_is_medium(self):
        self.assertEqual(level_of(texts=[Text("a", 'print "x"', auto_run=True)]), "medium")

    def test_code_that_cannot_be_read_is_never_low(self):
        for code in ("import Blender\nprint 'x'", "from os import system\nsystem 'x'",
                     "def run():\n\tprint 'x'", "class A:\n  exec 'x' in y", "import os; print 'x'"):
            with self.subTest(code=code):
                self.assertEqual(level_of(texts=[Text("a", code)]), "medium")
        self.assertEqual(level_of(texts=[Text("tool.py", "print 'x'")]), "medium")

    def test_plain_notes_stay_low(self):
        notes = "Press P to start the game!\nimport the file first,\nfrom the File menu."
        self.assertEqual(level_of(texts=[Text("README", notes)]), "low")

    def test_something_unknown_is_never_low(self):
        self.assertEqual(level_of(texts=[Text("a", "exec(x)")]), "medium")

    def test_unknown_code_that_starts_alone_weighs_like_encoded_code(self):
        self.assertEqual(level_of(texts=[Text("a", "exec(x)", auto_run=True)]), "high")
        self.assertEqual(passport_of("variant_numbers.blend").level, "high")

    def test_program_inside_is_high(self):
        self.assertEqual(level_of(programs=1), "high")

    def test_problems_never_look_clean(self):
        self.assertEqual(level_of(problems=[Message("truncated")]), "incomplete")


class Languages(unittest.TestCase):
    def test_every_text_exists_in_every_language(self):
        for key, versions in TEXTS.items():
            self.assertEqual(set(versions), set(LANGUAGES), key)

    def test_report_explains_what_starts_and_what_it_does(self):
        passport = passport_of("fake_downloader.blend")
        expected = {
            "en": ("HIGH ATTENTION", "texture_loader.py", "when the file is opened",
                   "connects to the internet", "https://test.invalid/file.zip"),
            "it": ("ATTENZIONE ALTA", "texture_loader.py", "all'apertura",
                   "si collega a internet", "https://test.invalid/file.zip"),
        }
        for language, parts in expected.items():
            text = render_text("model.blend", passport, language)
            for part in parts:
                with self.subTest(language=language, part=part):
                    self.assertIn(part, text)

    def test_report_admits_what_it_could_not_work_out(self):
        passport = passport_of("variant_numbers.blend")
        self.assertIn("could not work out", render_text("a", passport, "en"))
        self.assertIn("non riesco a ricostruire", render_text("a", passport, "it"))

    def test_nested_problem_is_fully_translated(self):
        passport = assess(Blend("5.3", problems=[Message("inner_problem", (Message("truncated"),))]))
        self.assertIn("truncated or damaged", render_text("a", passport, "en"))
        self.assertIn("troncato o danneggiato", render_text("a", passport, "it"))


class Rendering(unittest.TestCase):
    def test_script_in_an_inner_file_is_not_said_to_start_on_open(self):
        # Checked with Blender 5.3: opening the outer file did not start it.
        text = render_text("a.blend", passport_of("packed_library.blend"), "en")
        self.assertIn("hidden inside this file", text)
        self.assertNotIn("Starts on its own", text)

    def test_report_never_promises_safety(self):
        passport = assess(Blend("5.3"))
        for language, warning in (("en", "not a guarantee"), ("it", "non è una garanzia")):
            self.assertIn(warning, render_text("a.blend", passport, language))
            self.assertIn(warning, render_html([("a.blend", passport)], language))

    def test_html_does_not_run_what_the_file_contains(self):
        evil = "<script>alert(1)</script>"
        passport = assess(Blend("5.3", texts=[Text(evil, f"x = '{evil}'", auto_run=True, external_path=evil)],
                                libraries=[evil], drivers=[evil],
                                problems=[Message("script_line_missing", (evil,))]))
        html = render_html([(evil, passport)], "en")
        self.assertNotIn("<script", html)
        self.assertIn("default-src 'none'", html)

    def test_invisible_and_control_characters_are_shown(self):
        passport = assess(Blend("5.3", texts=[Text("a\x1b[2J\u202egnp.py", "", auto_run=True)]))
        for output in (render_text("x", passport, "en"), render_html([("x", passport)], "en")):
            self.assertNotIn("\x1b", output)
            self.assertNotIn("\u202e", output)
            self.assertIn("\\u202e", output)


class CommandLine(unittest.TestCase):
    def run_main(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main([str(a) for a in args])
        return code, out.getvalue()

    def test_exit_code_follows_the_level(self):
        self.assertEqual(self.run_main(SAMPLES / "clean.blend")[0], 0)
        self.assertEqual(self.run_main(SAMPLES / "fake_downloader.blend")[0], 1)

    def test_unreadable_file_is_exit_code_2_and_explained(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fake.blend"
            path.write_bytes(b"this is not a blend")
            code, out = self.run_main(path, "--lang", "en")
        self.assertEqual(code, 2)
        self.assertIn("not a .blend file", out)

    def test_missing_file_is_exit_code_2(self):
        self.assertEqual(self.run_main("does-not-exist.blend")[0], 2)

    def test_folder_without_blend_files_is_exit_code_2(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(self.run_main(folder)[0], 2)

    def test_folder_is_scanned_and_html_written_in_the_chosen_language(self):
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / "r.html"
            self.run_main(SAMPLES, "--html", page, "--lang", "it")
            html = page.read_text(encoding="utf-8")
        self.assertIn("fake_downloader.blend", html)
        self.assertIn("clean.blend", html)
        self.assertIn("<html lang='it'>", html)

    def test_works_without_a_console(self):
        # With pythonw (BlendPassport.pyw) there is no screen output at all.
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(None):
            page = Path(folder) / "r.html"
            self.assertEqual(main([str(SAMPLES / "clean.blend"), "--html", str(page)]), 0)
            self.assertTrue(page.exists())

    def test_json_is_the_same_in_every_language(self):
        outputs = {self.run_main(SAMPLES / "fake_downloader.blend", "--json", "--lang", language)[1]
                   for language in LANGUAGES}
        self.assertEqual(len(outputs), 1)
        (entry,) = json.loads(outputs.pop())
        self.assertEqual(entry["level"], "high")
        self.assertEqual(entry["items"][0]["starts"], "on_open")
        self.assertIn({"kind": "network", "line": 3, "detail": "urllib.request", "hidden": False},
                      entry["items"][0]["behaviors"])


if __name__ == "__main__":
    unittest.main()
