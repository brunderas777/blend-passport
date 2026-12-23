# blend-passport

**Know what code is inside a `.blend` file before you open it.**

[Italiano](README.it.md)

A `.blend` file can carry Python code that starts when you open it. In 2025,
[free 3D models on CGTrader](https://www.kaspersky.com/blog/malicious-blender-model-files/54948/)
were used this way to spread malware that steals passwords.

blend-passport reads the file as plain bytes and explains, in plain language,
which code it contains, when it would start and what it would do. It does not
need Blender, it never runs the code, and it sends nothing over the network.

![Report for a test file: high attention, with the reasons listed](docs/report.jpg)

## Use it

Download this repository, then double-click `BlendPassport.pyw` and choose your
files. Or use a terminal:

```
python -m pip install zstandard
python -m blend_passport model.blend
python -m blend_passport folder/ --html report.html
python -m blend_passport model.blend --json
```

You need Python 3.12 or later. `zstandard` reads files saved with Blender's
"Compress" option; without it, those files are reported as "not read", never as
clean. Reports are in English or Italian (`--lang en`, `--lang it`).

Exit code: `0` nothing relevant, `1` medium or high attention, `2` something
was not read.

## What it finds

- Text scripts, with or without `.py` in the name, and whether they start on
  their own. Blender runs any text marked "Register", whatever its name.
- Drivers with Python code, and Freestyle scripts.
- `.blend` files packed inside other `.blend` files.
- Programs hidden in the data, and links to other files.
- Code that hides: aliases, split names, base64, zlib, hexadecimal, and web
  addresses in base64 with junk characters in front.
- Steps that it cannot work out: it says so instead of staying silent.

It reads files from Blender 2.30 to 5.3.

## Tried on the tricks of a real campaign

In 2025 attackers hid a downloader in a Rigify script, `Rig_Ui.py`. We rebuilt
the tricks described by [Morphisec](https://www.morphisec.com/blog/morphisec-thwarts-russian-linked-stealc-v2-campaign-targeting-blender-users-via-malicious-blend-files/)
and by [Blender Artists users](https://blenderartists.org/t/blend-files-can-execute-malware/1591331)
in files that do nothing, with
[make_campaign_samples.py](tests/make_campaign_samples.py).

In those files blend-passport gives "high attention", flags only the lines added
to the real 2,000-line rig script, and reveals the masked web address. If only
pieces of an address are hidden, it cannot show it: it says that there is
something it could not work out. The files are our reconstructions from public
reports, **not the malware itself**.

## Limits

- **It is not an antivirus and it cannot prove that a file is safe.** Someone
  who studies the rules can find a trick that it does not know.
- It has been tested on harmless samples and reconstructions, not yet on real
  malware.
- It does not look for files built to exploit bugs in Blender itself.
- It does not check add-on `.zip` files, OSL shaders or linked files.
- Older formats were checked on 149 files from Blender's official demo
  collection, saved by versions 2.30 to 5.2. None of them had a script with
  "Register" turned on, so for older formats that part is only tested with
  hand-built files.
- It cannot read code that only works in Python 2, used before Blender 2.50. It
  says so, and when it recognizes it as code it gives at least medium attention.
- Blender 2.49 and earlier could also start scripts through "script links",
  which it does not check: for those versions, do not rely on "Does not start on
  its own".

Keep "Auto Run Python Scripts" turned off in Blender's preferences, whatever
the report says.

## Related tools

- [BlendScan](https://github.com/BitBytesIO/BlendScan) is an add-on that checks
  files and blocks scripts from inside Blender.
- [vrchat-scanner](https://github.com/vicentefelipechile/vrchat-scanner) checks
  Unity and VRChat packages.

## Develop

```
python -m unittest discover -s tests -t .
```

The samples in `tests/samples` are harmless and were written by Blender 5.3
with the `tests/make_*.py` scripts. The "suspicious" ones do nothing
harmful and point to `test.invalid`, a domain that cannot exist.

Found something it misses? See [SECURITY.md](SECURITY.md).

## License

[GPL-3.0-or-later](LICENSE). Built with Claude Code. Not affiliated with the
Blender Foundation.
