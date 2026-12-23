# SPDX-License-Identifier: GPL-3.0-or-later
"""Works out what a Python script would do by reading it. It is NEVER run.

The code becomes a syntax tree. We follow aliases and simple variables, and
redo by hand a few known operations (joining text, base64...). When in doubt we
report: here a false alarm costs less than a behavior that goes unmentioned.
"""
import ast
import base64
import binascii
import codecs
import math
import re
import warnings
import zlib
from dataclasses import dataclass, field

MAX_TEXT = 5_000_000
MAX_DEPTH = 4

# A name matches if it equals an entry or is a "child" of one.
RULES = {
    "network": """urllib.request urllib3 requests http.client socket ftplib smtplib aiohttp httpx
        websocket websockets telnetlib xmlrpc.client webbrowser asyncio.open_connection
        bpy.ops.wm.url_open""",
    "programs": """subprocess ctypes pty _winapi win32api win32process os.system os.popen
        os.startfile os.execl os.execle os.execlp os.execv os.execve os.execvp os.execvpe
        os.spawnl os.spawnle os.spawnv os.spawnve os.posix_spawn os.fork nt.system posix.system
        asyncio.create_subprocess_shell asyncio.create_subprocess_exec""",
    "files": """os.remove os.unlink os.rename os.replace os.rmdir os.removedirs shutil.copy
        shutil.copy2 shutil.copyfile shutil.copytree shutil.move shutil.rmtree
        shutil.unpack_archive pathlib.Path().write_text pathlib.Path().write_bytes
        pathlib.Path().unlink zipfile.ZipFile().extract zipfile.ZipFile().extractall
        bpy.ops.wm.save_mainfile bpy.ops.wm.save_as_mainfile""",
    "dynamic": """exec eval compile __import__ importlib.import_module importlib.util marshal
        pickle runpy types.CodeType types.FunctionType bpy.utils.execfile
        bpy.ops.script.python_file_run""",
    "encoded": """base64.b64decode base64.b32decode base64.b16decode base64.b85decode
        base64.a85decode base64.urlsafe_b64decode base64.standard_b64decode base64.decodebytes
        codecs.decode binascii.unhexlify binascii.a2b_base64 bytes.fromhex zlib.decompress
        zlib.decompressobj lzma.decompress bz2.decompress gzip.decompress""",
    "startup": "winreg _winreg",
    "secrets": """bpy.context.window_manager.clipboard pyperclip PIL.ImageGrab win32crypt keyring
        browser_cookie3""",
    "persistent": """bpy.app.handlers bpy.app.timers threading atexit bpy.ops.preferences
        bpy.ops.extensions bpy.context.preferences""",
}
RULES = {kind: tuple(names.split()) for kind, names in RULES.items()}

STRING_RULES = {
    "startup": re.compile(r"start menu.{0,200}startup|currentversion\\+run|launchagents|crontab|"
                        r"schtasks|\.config/autostart", re.I),
    "secrets": re.compile(r"login data|local state|cookies\.sqlite|logins\.json|key4\.db|"
                       r"wallet\.dat|metamask|id_rsa|\.aws[\\/]credentials|\.ssh[\\/]", re.I),
}
NOT_BASE64 = re.compile(r"[^A-Za-z0-9+/_-]+")
URL = re.compile(r"https?://[^\s'\"<>()\\]+", re.I)
BUILTINS = {"exec", "eval", "compile", "__import__", "getattr", "open", "chr", "bytes",
            "vars", "globals", "locals"}
REFLECTIVE = ("os", "builtins", "subprocess", "importlib", "sys")
# Also reachable through other modules: `shutil.os`, `bpy.utils._os`...
SYSTEM_MODULES = {"os", "subprocess", "ctypes", "shutil", "nt", "posix", "importlib", "pickle",
                  "marshal", "winreg", "builtins"}
SYSTEM_FUNCTIONS = {n.split(".")[-1] for names in RULES.values() for n in names
                    if n.split(".")[0] in SYSTEM_MODULES and "." in n}
ESCAPES = {"__subclasses__", "__globals__", "__code__", "__builtins__"}
WRITING_METHODS = {"write_text", "write_bytes", "extractall"}
OPENERS = {"open", "io.open", "codecs.open", "os.open", "os.fdopen", "gzip.open", "bz2.open",
           "lzma.open"}


@dataclass(frozen=True)
class Behavior:
    kind: str
    line: int
    detail: str
    hidden: bool = False   # found inside encoded code


@dataclass
class Analysis:
    behaviors: list = field(default_factory=list)
    addresses: list = field(default_factory=list)
    readable: bool = True


class _Ref(str):
    """The full name of something imported, such as `os.system`."""


def _matches(ref, names):
    return any(ref == n or ref.startswith((n + ".", n + "(")) for n in names)


def _unzlib(data):
    return zlib.decompressobj().decompress(data, MAX_TEXT)


DECODERS = {
    "base64.b64decode": base64.b64decode, "base64.standard_b64decode": base64.b64decode,
    "base64.decodebytes": base64.b64decode, "binascii.a2b_base64": base64.b64decode,
    "base64.urlsafe_b64decode": base64.urlsafe_b64decode,
    "base64.b32decode": base64.b32decode, "base64.b16decode": base64.b16decode,
    "base64.b85decode": base64.b85decode, "base64.a85decode": base64.a85decode,
    "binascii.unhexlify": binascii.unhexlify, "bytes.fromhex": bytes.fromhex,
    "zlib.decompress": _unzlib, "chr": chr,
}


def _unmasked(text):
    """Base64 found in a text, also with junk characters in front of it.

    Base64 works in groups of 4 characters, so 4 starting points cover junk of
    any length. Most results are noise: look only for clear signs in them.
    """
    for run in NOT_BASE64.split(text):
        run = run.replace("-", "+").replace("_", "/")
        for start in range(4 if len(run) >= 12 else 0):
            part = run[start:]
            if len(part) % 4 != 1:
                yield base64.b64decode(part + "=" * (-len(part) % 4))


class _Reader(ast.NodeVisitor):
    def __init__(self, depth):
        self.depth, self.names = depth, {}
        self.found, self.addresses, self.readable = {}, {}, True

    # ---------------------------------------------------- value of an expression
    # Returns a known str/bytes/int, a _Ref, or None when it cannot be known.

    def value(self, node):
        method = getattr(self, "_value_" + type(node).__name__, None)
        result = method(node) if method else None
        too_long = isinstance(result, (str, bytes)) and len(result) > MAX_TEXT
        return None if too_long else result

    def _value_Constant(self, node):
        return node.value if type(node.value) in (str, bytes, int) else None

    def _value_Name(self, node):
        if node.id in self.names:
            return self.names[node.id]
        if node.id == "__builtins__":
            return _Ref("builtins")
        return _Ref(node.id) if node.id in BUILTINS else None

    def _value_NamedExpr(self, node):
        return self.value(node.value)

    def _value_Attribute(self, node):
        base = self.value(node.value)
        if isinstance(base, _Ref) or node.attr.strip("_") in SYSTEM_MODULES:
            return self._member(base, node.attr)
        return None

    @staticmethod
    def _member(base, name):
        if name.strip("_") in SYSTEM_MODULES:
            return _Ref(name.strip("_"))
        return _Ref(name if base in ("builtins", "globals()", "locals()") else f"{base}.{name}")

    def _value_BinOp(self, node):
        left, right = self.value(node.left), self.value(node.right)
        same = type(left) is type(right) and type(left) in (str, bytes)
        return left + right if same and isinstance(node.op, ast.Add) else None

    def _value_JoinedStr(self, node):
        parts = [self.value(p.value if isinstance(p, ast.FormattedValue) else p)
                 for p in node.values]
        return "".join(parts) if all(type(p) is str for p in parts) else None

    def _value_Subscript(self, node):
        base = self.value(node.value)
        if type(base) in (str, bytes) and isinstance(node.slice, ast.Slice):
            step = node.slice.step
            backwards = isinstance(step, ast.UnaryOp) and isinstance(step.op, ast.USub) \
                and self.value(step.operand) == 1
            return base[::-1] if backwards and not (node.slice.lower or node.slice.upper) else None
        key = self.value(node.slice)
        if isinstance(base, _Ref) and type(key) is str:
            if base == "sys.modules":
                return _Ref(key)
            if base == "builtins":
                return self._member(base, key)
            for ending in (".__dict__", "()"):
                if base.endswith(ending) and (ending != "()" or base in ("globals()", "locals()")):
                    owner = base if ending == "()" else base[: -len(ending)]
                    return self._member(owner, key)
        return None

    def _value_Call(self, node):
        args = [self.value(a) for a in node.args]
        if isinstance(node.func, ast.Attribute):
            owner = self.value(node.func.value)
            if type(owner) in (str, bytes):
                return self._string_method(owner, node.func.attr, node, args)
        func = self.value(node.func)
        if not isinstance(func, _Ref):
            return None
        first = args[0] if args else None
        if func in ("__import__", "importlib.import_module") and type(first) is str:
            return _Ref(first)
        if func == "getattr" and len(args) > 1 and isinstance(first, _Ref) and type(args[1]) is str:
            return self._member(first, args[1])
        if func == "vars" and isinstance(first, _Ref):
            return _Ref(first + ".__dict__")
        if func == "bytes" and node.args and isinstance(node.args[0], (ast.List, ast.Tuple)):
            numbers = [self.value(e) for e in node.args[0].elts]
            if all(type(n) is int and 0 <= n < 256 for n in numbers):
                return bytes(numbers)
        try:
            if func in DECODERS and first is not None and not isinstance(first, _Ref):
                return DECODERS[func](first)
            if func == "codecs.decode" and len(args) > 1 and str(args[1]).replace("_", "") == "rot13":
                return codecs.decode(first, "rot13")
        except Exception:  # invalid data: the value stays unknown
            return None
        return _Ref(func + "()")

    def _string_method(self, owner, name, node, args):
        try:
            if name == "decode" and type(owner) is bytes:
                return owner.decode(errors="replace")
            if name == "encode" and type(owner) is str:
                return owner.encode()
            if name == "join" and isinstance(node.args[0], (ast.List, ast.Tuple)):
                return owner.join([self.value(e) for e in node.args[0].elts])
            if name == "replace" and len(args) == 2:
                return owner.replace(*args)
        except (TypeError, IndexError, UnicodeError):
            pass
        return None

    # ----------------------------------------------------------------- reporting

    def note(self, kind, line, detail, hidden=False):
        """One entry per kind and line; the longest name wins."""
        known = self.found.get((kind, line))
        if known is None or len(detail) > len(known.detail):
            self.found[(kind, line)] = Behavior(kind, line, detail, hidden)

    def note_ref(self, ref, line, imported=False):
        for kind, names in RULES.items():
            # A bare module name was already reported on its import line.
            bare_module = ref in names and not imported and "." not in ref \
                and ref not in BUILTINS
            if _matches(ref, names) and not bare_module:
                self.note(kind, line, ref.replace("()", ""))

    def note_string(self, text, line):
        if type(text) is bytes:
            text = text.decode("utf-8", "replace")
        for url in URL.findall(text):
            self.addresses.setdefault(url)
        for kind, pattern in STRING_RULES.items():
            match = pattern.search(text)
            if match:
                self.note(kind, line, match[0])

    def note_masked(self, text, line):
        """Reports addresses and paths hidden in a constant, however it is decoded."""
        for data in _unmasked(text.decode("latin-1") if type(text) is bytes else text):
            if URL.search(data.decode("utf-8", "replace")):
                self.note("encoded", line, "base64")
            self.note_string(data, line)

    def note_hidden_code(self, code, line, must_be_code=False):
        if type(code) is bytes:
            code = code.decode("utf-8", "replace")
        if self.depth >= MAX_DEPTH:
            self.readable = False
            return
        inner = analyze(code, self.depth + 1)
        if must_be_code and not inner.readable:
            self.readable = False
        for behavior in inner.behaviors:
            self.note(behavior.kind, line, behavior.detail, hidden=True)
        self.addresses.update(dict.fromkeys(inner.addresses))

    # --------------------------------------------------------- walking the tree

    def visit_Import(self, node):
        for alias in node.names:
            self.note_ref(alias.name, node.lineno, imported=True)
            if alias.asname:
                self.names[alias.asname] = _Ref(alias.name)
            else:
                top = alias.name.split(".")[0]
                self.names[top] = _Ref(top)

    def visit_ImportFrom(self, node):
        module = node.module or ""
        for alias in node.names:
            if alias.name == "*":
                self.note_ref(module, node.lineno, imported=True)
                for name in (n for names in RULES.values() for n in names):
                    if name.startswith(module + "."):
                        self.names[name[len(module) + 1:]] = _Ref(name)
                continue
            ref = self._member(_Ref(module), alias.name)
            self.note_ref(ref, node.lineno, imported=True)
            self.names[alias.asname or alias.name] = ref

    def _assign(self, target, value):
        if isinstance(target, ast.Name):
            # Never forget a known reference: `if 0: os = 1` must not hide it.
            if value is not None and not (isinstance(self.names.get(target.id), _Ref)
                                          and not isinstance(value, _Ref)):
                self.names[target.id] = value
        else:
            self.visit(target)

    def visit_Assign(self, node):
        self.visit(node.value)
        for target in node.targets:
            self._assign(target, self.value(node.value))

    def visit_AnnAssign(self, node):
        if node.value:
            self.visit(node.value)
            self._assign(node.target, self.value(node.value))

    def visit_AugAssign(self, node):
        self.visit(node.value)
        self._assign(node.target, self.value(ast.BinOp(node.target, node.op, node.value)))

    def visit_NamedExpr(self, node):
        self.visit(node.value)
        self._assign(node.target, self.value(node.value))

    def visit_Constant(self, node):
        if type(node.value) in (str, bytes):
            self.note_string(node.value, node.lineno)
            self.note_masked(node.value, node.lineno)

    def visit_Name(self, node):
        value = self.value(node)
        if isinstance(value, _Ref):
            self.note_ref(value, node.lineno)

    def visit_Attribute(self, node):
        self.visit_Subscript(node)
        if node.attr in ESCAPES:
            self.note("dynamic", node.lineno, node.attr)
        elif node.attr in WRITING_METHODS:
            self.note("files", node.lineno, node.attr)

    def visit_Subscript(self, node):
        self.visit_Name(node)
        self.generic_visit(node)

    def visit_BinOp(self, node):
        value = self.value(node)
        if type(value) in (str, bytes):
            self.note_string(value, node.lineno)
        else:
            self.generic_visit(node)

    def visit_Call(self, node):
        value, func = self.value(node), self.value(node.func)
        if type(value) in (str, bytes):
            self.note_string(value, node.lineno)
            self.note_hidden_code(value, node.lineno)
        elif isinstance(value, _Ref):
            self.note_ref(value, node.lineno)
        if self._is_unknown(node, value, func):
            self.note("unknown", node.lineno, func.replace("()", ""))
        if func in ("exec", "eval", "compile") and node.args:
            code = self.value(node.args[0])
            if type(code) in (str, bytes):
                self.note_hidden_code(code, node.lineno, must_be_code=True)
        elif func == "getattr" and len(node.args) > 1 and value == "getattr()" \
                and self.value(node.args[0]) in REFLECTIVE:
            self.note("dynamic", node.lineno, "getattr")
        elif func in ("operator.attrgetter", "operator.methodcaller") and not (
                node.args and isinstance(node.args[0], ast.Constant)
                and str(node.args[0].value).split(".")[-1] not in SYSTEM_FUNCTIONS):
            self.note("dynamic", node.lineno, func)
        elif func in OPENERS and self._opens_for_writing(node):
            self.note("files", node.lineno, "open")
        self.generic_visit(node)

    def _is_unknown(self, node, value, func):
        """True if the call runs or decodes something that we cannot work out."""
        if not isinstance(func, _Ref) or not node.args and func in BUILTINS:
            return False
        if func in ("exec", "eval", "compile"):
            code = self.value(node.args[0])
            # `exec(compile(...))`: the inner call already answers.
            return type(code) not in (str, bytes) and code != "compile()"
        if func in ("__import__", "importlib.import_module"):
            return value == func + "()"
        if func == "getattr":
            return value == "getattr()" and self.value(node.args[0]) in REFLECTIVE
        return _matches(func, RULES["encoded"]) and type(value) not in (str, bytes)

    def _opens_for_writing(self, node):
        modes = node.args[1:2] + [k.value for k in node.keywords if k.arg == "mode"]
        if not modes:
            return False
        mode = self.value(modes[0])
        return type(mode) is not str or bool(set(mode) & set("wax+"))


def _parse(code, mode="exec"):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return ast.parse(code, mode=mode)


def analyze(code, depth=0):
    if len(code) > MAX_TEXT:
        return Analysis(readable=False)
    reader = _Reader(depth)
    try:
        reader.visit(_parse(code))
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        reader.readable = False
    ordered = sorted(reader.found.values(), key=lambda b: (b.line, b.kind))
    return Analysis(ordered, list(reader.addresses), reader.readable)


# --------------------------------------------------------------------- driver

# Functions that Blender lets drivers use even with scripts turned off
# (python/intern/bpy_driver.cc), plus everything in `math`.
DRIVER_FUNCTIONS = {"all", "any", "len", "max", "min", "pow", "round", "sum", "bool", "float",
                    "int", "clamp", "lerp", "smoothstep"} | {n for n in dir(math) if n[0] != "_"}
DRIVER_NODES = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare, ast.IfExp,
                ast.Constant, ast.Name, ast.Call, ast.Tuple, ast.List, ast.operator, ast.unaryop,
                ast.boolop, ast.cmpop, ast.expr_context)


def driver_is_simple(expression):
    """True if it is only arithmetic: no attributes and no unknown functions."""
    try:
        nodes = list(ast.walk(_parse(expression.strip(), "eval")))
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return False
    return all(
        isinstance(n, DRIVER_NODES)
        and not (isinstance(n, ast.Name) and n.id.startswith("_"))
        and not (isinstance(n, ast.Call)
                 and not (isinstance(n.func, ast.Name) and n.func.id in DRIVER_FUNCTIONS))
        for n in nodes)
