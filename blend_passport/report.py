# SPDX-License-Identifier: GPL-3.0-or-later
"""Turns raw findings into a report for people who do not write code.

Everything that comes from the file is hostile until proven otherwise: control
characters are made visible in text, and HTML is also escaped.
"""
import html
import re
from dataclasses import asdict, dataclass, field

from .analysis import analyze, driver_is_simple
from .messages import Message, text as translate

SENSITIVE = {"network", "programs", "startup", "secrets"}
ORDER = ["none", "low", "medium", "high"]
# When Python cannot parse a text, one of these lines tells code from plain notes.
_CODE_LINE = re.compile(r"^[ \t]*(?:import[ \t]+[\w.]+(?:[ \t]*(?:$|[,;#\r])|[ \t]+as\b)"
                        r"|from[ \t]+[\w.]+[ \t]+import\b"
                        r"|def[ \t]+\w+[ \t]*\(|class[ \t]+\w+[ \t]*[(:])", re.M)


@dataclass
class Item:
    title: Message
    starts: str                 # message key: when it runs
    level: str
    behaviors: list = field(default_factory=list)
    addresses: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    code: str = ""


@dataclass
class Passport:
    level: str
    version: str = ""
    items: list = field(default_factory=list)
    problems: list = field(default_factory=list)


def unreadable(message):
    return Passport("unreadable", problems=[message])


def _looks_like_code(script):
    return script.name.lower().endswith(".py") or bool(_CODE_LINE.search(script.body))


def _script(script):
    result = analyze(script.body)
    kinds = {b.kind for b in result.behaviors}
    alone = script.auto_run or script.freestyle
    if kinds & SENSITIVE or "dynamic" in kinds and kinds & {"encoded", "unknown"}:
        level = "high" if alone else "medium"
    elif "unknown" in kinds or alone and (kinds or not result.readable) \
            or not result.readable and _looks_like_code(script):
        level = "medium"
    else:
        level = "low"
    if script.inside:
        starts = "on_inner_open"
    elif script.auto_run:
        starts = "on_open"
    else:
        starts = "on_freestyle" if script.freestyle else "on_demand"
    notes = []
    if script.external_path:
        notes.append(Message("external_text", (script.external_path,)))
    if not result.readable:
        notes.append(Message("not_understood"))
    return Item(Message("script", (script.name,)), starts, level, result.behaviors,
                result.addresses, notes, script.body)


def _driver(expression):
    result = analyze(expression)
    return Item(Message("driver"), "on_update", "high" if result.behaviors else "low",
                result.behaviors, result.addresses, code=expression)


def assess(blend):
    items = [_script(script) for script in blend.texts]
    items += [_driver(e) for e in dict.fromkeys(blend.drivers) if not driver_is_simple(e)]
    if blend.programs:
        items.append(Item(Message("program"), "not_expected", "high",
                          notes=[Message("programs_found", (blend.programs,))]))
    items += [Item(Message("library", (path,)), "on_link", "low")
              for path in dict.fromkeys(blend.libraries)]
    items.sort(key=lambda item: -ORDER.index(item.level))
    level = items[0].level if items else "none"
    if blend.problems and level in ("none", "low"):
        level = "incomplete"
    return Passport(level, blend.version, items, list(dict.fromkeys(blend.problems)))


# --------------------------------------------------------------- presentation

# Control characters, invisible spaces and text reversals used to fool the eye.
_TRICKY = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u00ad\u061c\u200b-\u200f\u2028-\u202e"
                     "\u2060-\u2069\ufeff\ud800-\udfff]")


def _clean(value):
    return _TRICKY.sub(lambda m: f"\\u{ord(m[0]):04x}", str(value))


def _one_line(value):
    return _clean(value).replace("\n", "\\n")


def _details(item, language):
    """One sentence per kind of behavior, then notes and addresses."""
    places = {}
    for b in item.behaviors:
        where = Message("line_hidden" if b.hidden else "line", (b.line, b.detail))
        places.setdefault(b.kind, []).append(translate(where, language))
    for kind, where in places.items():
        more = "; …" if len(where) > 4 else ""
        yield f"{translate(kind, language)} ({'; '.join(where[:4])}{more})"
    for note in item.notes + [Message("address", (url,)) for url in item.addresses]:
        yield translate(note, language)


def render_text(name, passport, language):
    def say(message):
        return translate(message, language)

    version = f"  (Blender {passport.version})" if passport.version else ""
    out = [f"{_one_line(name)}{version}",
           f"  {say(passport.level)}. {say(passport.level + '_advice')}"]
    for item in passport.items:
        out += ["", f"  [{say(item.level + '_short')}] {_one_line(say(item.title))}",
                f"      {say(item.starts)}"]
        out += [f"      - {_one_line(detail)}" for detail in _details(item, language)]
    if passport.problems:
        out += [""] + [f"  ! {_one_line(say(problem))}" for problem in passport.problems]
    return "\n".join(out + ["", f"  {say('disclaimer')}"])


def to_dict(name, passport):
    """For other programs: the same in every language."""
    return {
        "file": name, "level": passport.level, "blender_version": passport.version,
        "items": [{"type": i.title.key, "name": i.title.values[0] if i.title.values else "",
                   "starts": i.starts, "level": i.level,
                   "behaviors": [asdict(b) for b in i.behaviors], "addresses": i.addresses,
                   "notes": [translate(n, "en") for n in i.notes], "code": i.code}
                  for i in passport.items],
        "problems": [{"type": p.key, "text": translate(p, "en")} for p in passport.problems],
    }


_STYLE = """
:root{color-scheme:light dark;--bg:#f6f5f2;--card:#fff;--ink:#1d1c1a;--soft:#66625a;--line:#dedad2;
--high:#b3261e;--medium:#9a5b00;--low:#2f6690;--none:#2e6b3e}
@media(prefers-color-scheme:dark){:root{--bg:#171614;--card:#211f1d;--ink:#eeebe4;--soft:#a8a297;
--line:#3a3733;--high:#ff8a80;--medium:#f2b155;--low:#8cc3ea;--none:#8fd0a0}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:16px/1.55 system-ui,sans-serif}main{max-width:820px;margin:auto;padding:32px 16px 64px}
h1{font-size:1.5rem;margin:0 0 24px}h2{font-size:1.05rem;margin:0;overflow-wrap:anywhere}
h3{font-size:1rem;margin:0;overflow-wrap:anywhere}p{margin:4px 0}.soft{color:var(--soft)}
article{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:20px;margin:0 0 20px}
.level{font-weight:700;font-size:1.25rem;margin-top:8px}section{border-top:1px solid var(--line);
margin-top:16px;padding-top:16px}ul{margin:8px 0;padding-left:20px}li{overflow-wrap:anywhere}
.high{color:var(--high)}.medium,.incomplete,.unreadable{color:var(--medium)}.low{color:var(--low)}
.none{color:var(--none)}pre{overflow:auto;max-height:420px;padding:12px;background:var(--bg);
border-radius:6px;font-size:.85rem}summary{cursor:pointer}
"""


def _safe(value):
    return html.escape(_clean(value))


def _html_item(item, language):
    def say(message):
        return _safe(translate(message, language))

    rows = "".join(f"<li>{_safe(detail)}</li>" for detail in _details(item, language))
    code = (f"<details><summary>{say('see_code')}</summary><pre>{_safe(item.code)}</pre></details>"
            if item.code else "")
    return (f"<section><h3>{say(item.title)} <span class='{item.level}'>· {say(item.level + '_short')}"
            f"</span></h3><p class='soft'>{say(item.starts)}</p>"
            f"{f'<ul>{rows}</ul>' if rows else ''}{code}</section>")


def render_html(entries, language):
    def say(message):
        return _safe(translate(message, language))

    cards = []
    for name, passport in entries:
        version = (f"<p class='soft'>{say(Message('saved_with', (passport.version,)))}</p>"
                   if passport.version else "")
        problems = "".join(f"<li>{say(problem)}</li>" for problem in passport.problems)
        cards.append(
            f"<article><h2>{_safe(name)}</h2>{version}"
            f"<p class='level {passport.level}'>{say(passport.level)}</p>"
            f"<p>{say(passport.level + '_advice')}</p>"
            + "".join(_html_item(item, language) for item in passport.items)
            + (f"<section><h3>{say('problems_title')}</h3><ul>{problems}</ul></section>" if problems else "")
            + "</article>")
    return (f"<!DOCTYPE html><html lang='{language}'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<meta http-equiv='Content-Security-Policy' content=\"default-src 'none'; style-src 'unsafe-inline'\">"
            f"<title>{say('page_title')}</title><style>{_STYLE}</style></head><body><main>"
            f"<h1>{say('page_title')}</h1>{''.join(cards)}<p class='soft'>{say('disclaimer')}</p>"
            "</main></body></html>")
