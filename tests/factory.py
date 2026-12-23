# SPDX-License-Identifier: GPL-3.0-or-later
"""Builds tiny .blend files in the OLD format (before Blender 5).

They cover what the installed Blender can no longer write: 32-bit pointers,
big endian, and files broken on purpose. Field names follow versions
2.7x-2.8x (`*name` instead of `*filepath`). The byte order of the block codes
and the short end marker were checked against real Blender 2.30-2.48 files.
"""
import struct

SIZES = {"char": 1, "short": 2, "int": 4, "float": 4, "double": 8, "void": 0}

STRUCTS = {
    "Link": [("Link", "*next"), ("Link", "*prev")],
    "ListBase": [("void", "*first"), ("void", "*last")],
    "ID": [("void", "*next"), ("void", "*prev"), ("ID", "*newid"),
           ("void", "*lib"), ("char", "name[66]"), ("short", "flag"),
           ("int", "us")],
    "TextLine": [("TextLine", "*next"), ("TextLine", "*prev"),
                 ("char", "*line"), ("char", "*format"), ("int", "len"),
                 ("int", "blen")],
    "Text": [("ID", "id"), ("char", "*name"), ("void", "*compiled"),
             ("int", "flags"), ("int", "nlines"), ("ListBase", "lines"),
             ("TextLine", "*curl"), ("TextLine", "*sell"), ("int", "curc"),
             ("int", "selc"), ("double", "mtime")],
    "IpoDriver": [("void", "*ob"), ("short", "blocktype"), ("short", "adrcode"),
                  ("short", "type"), ("short", "flag"), ("char", "name[128]")],
}
REGISTER = 1 << 4
SHORT_END = b"ENDB" + bytes(4)      # how some old files end


class LegacyBlend:
    def __init__(self, pointer=8, endian="<", version=279):
        self.pointer, self.endian, self.version = pointer, endian, version
        self.types = list(SIZES) + list(STRUCTS)
        self.sizes = dict(SIZES)
        for name in STRUCTS:
            self.sizes[name] = sum(self._size(*f) for f in STRUCTS[name])
        self.blocks = []

    def _size(self, type_name, field):
        count = int(field[field.index("[") + 1:-1]) if "[" in field else 1
        return (self.pointer if field[0] == "*" else self.sizes[type_name]) * count

    def pack(self, struct_name, values):
        out = b""
        for type_name, field in STRUCTS[struct_name]:
            value = values.get(field.lstrip("*").split("[")[0], 0)
            size = self._size(type_name, field)
            if isinstance(value, dict):
                out += self.pack(type_name, value)
            elif isinstance(value, bytes):
                out += value.ljust(size, b"\0")
            elif field[0] == "*":
                out += struct.pack(self.endian + ("Q" if self.pointer == 8 else "I"), value)
            elif type_name in ("int", "short"):
                out += struct.pack(self.endian + type_name[0].replace("s", "h"), value)
            else:
                out += bytes(size)
        return out

    def add(self, code, old, data, struct_name="Link"):
        self.blocks.append((code, old, data, list(STRUCTS).index(struct_name)))

    def add_text(self, name, lines, flags=0, loop=False):
        base = 0x1000 * (len(self.blocks) + 1)
        addr = [base + 0x100 + i * 0x10 for i in range(len(lines))]
        self.add(b"TX\0\0", base, self.pack("Text", {
            "id": {"name": b"TX" + name.encode()}, "flags": flags,
            "lines": {"first": addr[0], "last": addr[-1]}}), "Text")
        for i, line in enumerate(lines):
            following = addr[i + 1] if i + 1 < len(addr) else (addr[0] if loop else 0)
            self.add(b"DATA", addr[i], self.pack("TextLine", {
                "next": following, "line": addr[i] + 8, "len": len(line)}), "TextLine")
        for i, line in enumerate(lines):
            self.add(b"DATA", addr[i] + 8, line.encode() + b"\0")
        return self

    def _dna(self):
        names = sorted({f for fields in STRUCTS.values() for _, f in fields})
        e = self.endian
        pad = lambda b: b + bytes(-len(b) % 4)
        strings = lambda items: b"".join(s.encode() + b"\0" for s in items)
        out = pad(b"SDNANAME" + struct.pack(e + "i", len(names)) + strings(names))
        out = pad(out + b"TYPE" + struct.pack(e + "i", len(self.types)) + strings(self.types))
        out = pad(out + b"TLEN" + b"".join(struct.pack(e + "h", self.sizes[t]) for t in self.types))
        out += b"STRC" + struct.pack(e + "i", len(STRUCTS))
        for name, fields in STRUCTS.items():
            out += struct.pack(e + "hh", self.types.index(name), len(fields))
            for type_name, field in fields:
                out += struct.pack(e + "hh", self.types.index(type_name), names.index(field))
        return out

    def build(self, end=None):
        out = b"BLENDER" + (b"-" if self.pointer == 8 else b"_")
        out += (b"v" if self.endian == "<" else b"V") + str(self.version).encode()
        fmt = self.endian + ("4siQii" if self.pointer == 8 else "4siIii")
        for code, old, data, index in self.blocks + [(b"DNA1", 1, self._dna(), 0)]:
            data += bytes(-len(data) % 4)
            if self.endian == ">" and code[2:] == b"\0\0":
                code = code[2:] + code[:2]      # two-letter codes are swapped
            out += struct.pack(fmt, code, len(data), old, index, 1) + data
        return out + (struct.pack(fmt, b"ENDB", 0, 0, 0, 0) if end is None else end)
