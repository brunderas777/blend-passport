# SPDX-License-Identifier: GPL-3.0-or-later
"""Reads a .blend as plain bytes: no Blender, and no code is ever run.

The file may be hostile. One rule: when something looks wrong, add a problem or
raise CannotRead. Never return a result that looks clean.

Format: https://github.com/blender/blender, folders blenloader_core and makesdna.
"""
import re
import struct
import zlib
from dataclasses import dataclass, field

from .messages import Message, text as translate

TXT_ISMEM, TXT_ISEXT, TXT_ISSCRIPT = 1 << 2, 1 << 3, 1 << 4
DRIVER_TYPE_PYTHON = 1
GZIP_MAGIC, ZSTD_MAGIC = b"\x1f\x8b", b"\x28\xb5\x2f\xfd"
MAX_BYTES = 2 * 1024 ** 3
MAX_NESTING = 3


class CannotRead(Exception):
    """The file cannot be read at all. `message` is meant for the user."""

    def __init__(self, key, *values):
        self.message = Message(key, values)
        super().__init__(translate(self.message, "en"))


@dataclass
class Text:
    name: str
    body: str = ""
    auto_run: bool = False      # "Register" flag: starts when the file is opened
    freestyle: bool = False     # starts during a Freestyle render
    external_path: str = ""     # the content is in another file
    inside: bool = False        # it is in a .blend packed inside this one


@dataclass
class Blend:
    version: str
    texts: list = field(default_factory=list)
    drivers: list = field(default_factory=list)
    libraries: list = field(default_factory=list)
    programs: int = 0           # executables hidden in the data
    problems: list = field(default_factory=list)


@dataclass
class Block:
    code: bytes
    old: int
    struct_index: int
    count: int
    data: bytes


# ----------------------------------------------------------------- compression

def _zstd_module():
    try:
        import zstandard
        return zstandard
    except ImportError:
        return None


def zstd_available():
    return _zstd_module() is not None


def _unzstd(data, limit):
    reader = _zstd_module().ZstdDecompressor().stream_reader(data, read_across_frames=True)
    return reader.read(limit)


def _ungzip(data, limit):
    return zlib.decompressobj(wbits=31).decompress(data, limit)


def _decompress(data, zstd, max_bytes):
    if data[:2] == GZIP_MAGIC:
        method = _ungzip
    elif data[:4] == ZSTD_MAGIC:
        method = (_unzstd if zstd_available() else None) if zstd == "auto" else zstd
        if method is None:
            raise CannotRead("zstd_missing")
    else:
        return data
    try:
        plain = method(data, max_bytes + 1)
    except Exception as error:
        raise CannotRead("bad_compression", str(error)) from None
    if len(plain) > max_bytes:
        raise CannotRead("too_big")
    return plain


# -------------------------------------------------------------- file structure

class _Layout:
    """File header: pointer size and byte order."""

    def __init__(self, data):
        old = re.match(rb"BLENDER([_-])([vV])(\d)(\d\d)", data)
        new = re.match(rb"BLENDER17-01v(\d\d)(\d\d)", data)
        if old:
            self.pointer = 4 if old[1] == b"_" else 8
            self.endian = "<" if old[2] == b"v" else ">"
            self.start = 12
            self.block = struct.Struct(self.endian + ("4siIii" if self.pointer == 4 else "4siQii"))
            self.version = f"{int(old[3])}.{int(old[4]) if old[3] != b'2' else old[4].decode()}"
        elif new:
            self.pointer, self.endian, self.start = 8, "<", 17
            self.block = struct.Struct("<4siQqq")
            self.version = f"{int(new[1])}.{int(new[2])}"
        elif data[:7] == b"BLENDER":
            raise CannotRead("unknown_format")
        else:
            raise CannotRead("not_blend")
        self.large = bool(new)

    def pointer_at(self, data, offset):
        return struct.unpack_from(self.endian + ("I" if self.pointer == 4 else "Q"), data, offset)[0]

    def int_at(self, data, offset):
        return struct.unpack_from(self.endian + "i", data, offset)[0]


def _split_blocks(data, layout, problems):
    blocks, offset = [], layout.start
    while True:
        if data[offset:offset + 4] == b"ENDB":      # may be shorter than a block header
            return blocks
        if offset + layout.block.size > len(data):
            break
        values = layout.block.unpack_from(data, offset)
        if layout.large:
            code, index, old, length, count = values
        else:
            code, length, old, index, count = values
        offset += layout.block.size
        if layout.endian == ">" and code[:2] == b"\0\0":
            code = code[2:] + code[:2]      # there, "TX\0\0" is written "\0\0TX"
        if not 0 <= length <= len(data) - offset:
            break
        blocks.append(Block(code, old, index, count, data[offset:offset + length]))
        offset += length
    problems.append(Message("truncated"))
    return blocks


class _Schema:
    """SDNA: the map of fields that every .blend carries with it."""

    def __init__(self, data, layout):
        self.layout, self.data, self.offset = layout, data, 4
        if data[:4] != b"SDNA":
            raise ValueError("no schema")
        names = self._strings(b"NAME")
        types = self._strings(b"TYPE")
        self._tag(b"TLEN")
        self.sizes = dict(zip(types, self._shorts(len(types))))
        self._tag(b"STRC")
        self.names, self.fields = [], {}
        for _ in range(self._count()):
            type_index, total = self._shorts(2)
            position, fields = 0, {}
            pairs = self._shorts(total * 2)
            for field_type, field_name in zip(pairs[::2], pairs[1::2]):
                name = names[field_name]
                size = self._field_size(types[field_type], name)
                fields[name.strip("*()").split("[")[0]] = (position, size, types[field_type])
                position += size
            self.names.append(types[type_index])
            self.fields[types[type_index]] = fields

    def _field_size(self, type_name, name):
        size = self.layout.pointer if name[:1] in "*(" else self.sizes[type_name]
        for dimension in re.findall(r"\[(\d+)\]", name):
            size *= int(dimension)
        return size

    def _tag(self, expected):
        self.offset += -self.offset % 4
        if self.data[self.offset:self.offset + 4] != expected:
            raise ValueError("damaged schema")
        self.offset += 4

    def _count(self):
        value = self.layout.int_at(self.data, self.offset)
        self.offset += 4
        if not 0 <= value <= len(self.data):
            raise ValueError("damaged schema")
        return value

    def _shorts(self, count):
        values = struct.unpack_from(f"{self.layout.endian}{count}H", self.data, self.offset)
        self.offset += 2 * count
        return values

    def _strings(self, tag):
        self._tag(tag)
        found = []
        for _ in range(self._count()):
            end = self.data.index(b"\0", self.offset)
            found.append(self.data[self.offset:end].decode("latin-1"))
            self.offset = end + 1
        return found

    # --- reading the fields of a block

    def raw(self, struct_name, data, *aliases):
        for alias in aliases:
            if alias in self.fields[struct_name]:
                position, size, _ = self.fields[struct_name][alias]
                if position + size > len(data):
                    raise ValueError(f"{struct_name}.{alias} is outside its block")
                return data[position:position + size]
        raise KeyError(f"{struct_name} has no {aliases[0]}")

    def pointer(self, struct_name, data, *aliases):
        return self.layout.pointer_at(self.raw(struct_name, data, *aliases), 0)

    def integer(self, struct_name, data, *aliases):
        return self.layout.int_at(self.raw(struct_name, data, *aliases), 0)

    def short(self, struct_name, data, *aliases):
        return struct.unpack_from(self.layout.endian + "h", self.raw(struct_name, data, *aliases))[0]

    def id_name(self, struct_name, data):
        return _string(self.raw("ID", self.raw(struct_name, data, "id"), "name"))[2:]


def _string(data):
    return data.split(b"\0", 1)[0].decode("utf-8", "replace")


# --------------------------------------------------------------------- contents

_DAMAGE = (ValueError, KeyError, IndexError, struct.error)


def _read_text(block, owned, schema, problems):
    """`owned`: this text's DATA blocks (its pointers are only valid there)."""
    text = Text(schema.id_name("Text", block.data))
    flags = schema.integer("Text", block.data, "flags")
    text.auto_run = bool(flags & TXT_ISSCRIPT)
    path = owned.get(schema.pointer("Text", block.data, "filepath", "name"))
    if flags & TXT_ISEXT and not flags & TXT_ISMEM:
        text.external_path = _string(path.data) if path else "?"

    # `lines` is a ListBase: its first pointer is the start of the list.
    address = schema.pointer("Text", block.data, "lines")
    lines, seen = [], set()
    while address:
        node = owned.get(address)
        if node is None or address in seen:
            problems.append(Message("script_lines_odd", (text.name,)))
            break
        seen.add(address)
        content = owned.get(schema.pointer("TextLine", node.data, "line"))
        if content is None:
            problems.append(Message("script_line_missing", (text.name,)))
        lines.append(_string(content.data) if content else "")
        address = schema.pointer("TextLine", node.data, "next")
    text.body = "\n".join(lines)
    return text


def _owned_blocks(blocks, start):
    owned = {}
    for block in blocks[start + 1:]:
        if block.code != b"DATA":
            break
        owned[block.old] = block
    return owned


def _items(block, schema, struct_name):
    """The single items, if the block holds structs of that type."""
    size = schema.sizes.get(struct_name, 0)
    if size and 0 <= block.struct_index < len(schema.names) \
            and schema.names[block.struct_index] == struct_name:
        for start in range(0, len(block.data) - size + 1, size):
            yield block.data[start:start + size]


def _is_program(data):
    """A Windows (MZ + PE), Linux (ELF) or macOS executable."""
    if data[:2] == b"MZ" and len(data) >= 0x40:
        start = int.from_bytes(data[0x3C:0x40], "little")
        return data[start:start + 4] == b"PE\0\0"
    return data[:4] in (b"\x7fELF", b"\xcf\xfa\xed\xfe")


def _read_inner_file(data, blend, zstd, max_bytes, depth):
    """A .blend packed in the data: Blender treats it as a library."""
    if depth >= MAX_NESTING:
        blend.problems.append(Message("too_nested"))
        return
    try:
        inner = read_blend(data, zstd, max_bytes, depth + 1)
    except CannotRead as error:
        blend.problems.append(Message("inner_unreadable", (error.message,)))
        return
    for text in inner.texts:
        text.inside = True
    blend.texts += inner.texts
    blend.drivers += inner.drivers
    blend.libraries += inner.libraries
    blend.programs += inner.programs
    blend.problems += [Message("inner_problem", (problem,)) for problem in inner.problems]


def read_blend(data, zstd="auto", max_bytes=MAX_BYTES, depth=0):
    data = _decompress(data, zstd, max_bytes)
    layout = _Layout(data)
    blend = Blend(layout.version)
    blocks = _split_blocks(data, layout, blend.problems)
    for block in blocks:
        if block.code == b"DATA":
            blend.programs += _is_program(block.data)
            if block.data[:7] == b"BLENDER" or block.data[:4] == ZSTD_MAGIC:
                _read_inner_file(block.data, blend, zstd, max_bytes, depth)
    try:
        dna = next(b.data for b in blocks if b.code == b"DNA1")
        schema = _Schema(dna, layout)
    except (StopIteration, *_DAMAGE):
        blend.problems.append(Message("no_schema"))
        return blend

    by_address, freestyle = {}, set()
    for position, block in enumerate(blocks):
        try:
            if block.code == b"TX\0\0":
                text = _read_text(block, _owned_blocks(blocks, position), schema, blend.problems)
                blend.texts.append(text)
                by_address[block.old] = text
            elif block.code == b"LI\0\0":
                blend.libraries.append(_string(schema.raw("Library", block.data, "filepath", "name")))
            for item in _items(block, schema, "ChannelDriver"):
                if schema.integer("ChannelDriver", item, "type") == DRIVER_TYPE_PYTHON:
                    blend.drivers.append(_string(schema.raw("ChannelDriver", item, "expression")))
            # Before 2.50. Blender turns them into the drivers above, up to 4.5.
            for item in _items(block, schema, "IpoDriver"):
                if schema.short("IpoDriver", item, "type") == DRIVER_TYPE_PYTHON:
                    blend.drivers.append(_string(schema.raw("IpoDriver", item, "name")))
            for item in _items(block, schema, "FreestyleModuleConfig"):
                freestyle.add(schema.pointer("FreestyleModuleConfig", item, "script"))
        except _DAMAGE as error:
            blend.problems.append(Message("bad_element", (str(error),)))
    for address in freestyle & by_address.keys():
        by_address[address].freestyle = True
    return blend
