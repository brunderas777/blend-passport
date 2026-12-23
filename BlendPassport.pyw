# SPDX-License-Identifier: GPL-3.0-or-later
"""Double-click to choose .blend files; the report opens in your browser.

You can also drop files onto this icon.
"""
import sys
import tempfile
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blend_passport.__main__ import main
from blend_passport.messages import system_language, text

paths = sys.argv[1:]
if not paths:
    from tkinter import Tk, filedialog
    Tk().withdraw()
    paths = filedialog.askopenfilenames(title=text("choose_files", system_language()),
                                        filetypes=[("Blender", "*.blend *.blend1")])
if paths:
    page = Path(tempfile.mkdtemp(prefix="blend-passport-")) / "report.html"
    main([*paths, "--html", str(page)])
    webbrowser.open(page.as_uri())
