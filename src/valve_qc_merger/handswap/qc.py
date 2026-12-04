"""QC parsing and rewriting (text surgery on the original Crowbar QC).

We only *structurally* need: reference SMDs (body/bodygroup), sequence
SMDs, and every bone reference ($attachment/$hbox/$controller). The output
QC is the original text with hand bodygroups replaced, dead-bone references
re-anchored or dropped, and paths normalized — everything else (events,
fps, flags, textures) passes through untouched, which preserves timing.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field


@dataclass
class QcInfo:
    path: str
    text: str
    modelname: str
    references: list[tuple[str, str]]  # (bodygroup/body name, smd base name)
    sequences: list[dict]              # {name, smd, fps}
    attachments: list[dict]            # {idx, bone, offset}
    hboxes: list[str]                  # bone names
    controllers: list[str]             # bone names
    mirrored: list[str] = field(default_factory=list)


_SEQ_BLOCK = re.compile(
    r'\$sequence\s+(?P<name>"[^"]+"|\S+)\s*(?P<body>\{[^}]*\}|\S+[^\n]*)',
    re.IGNORECASE)
_ATTACH = re.compile(
    r'(?im)^\s*\$attachment\s+(?P<idx>\d+)\s+(?P<bone>"[^"]+"|\S+)'
    r'\s+(?P<x>-?[\d.]+)\s+(?P<y>-?[\d.]+)\s+(?P<z>-?[\d.]+)')
_HBOX = re.compile(r'(?im)^\s*\$hbox\s+\d+\s+(?P<bone>"[^"]+"|\S+)')
_CONTROLLER = re.compile(
    r'(?im)^\s*\$controller\s+\S+\s+(?P<bone>"[^"]+"|\S+)')
_BODYGROUP = re.compile(
    r'\$bodygroup\s+(?P<name>"[^"]+"|\S+)\s*\{(?P<inner>[^}]*)\}',
    re.IGNORECASE)
_STUDIO = re.compile(r'studio\s+(?P<studio>"[^"]+"|\S+)', re.IGNORECASE)
# studiomdl syntax: ``$body <name> "<smd>"``. decompilers often name the body
# "studio" (``$body studio "x"``), which an older pattern mistook for a keyword
# and so missed every other name (``$body "weapon" "ref"``: the weapon mesh
# vanished and hand detection "ate the whole model").
_BODY = re.compile(r'(?im)^\s*\$body\s+(?P<name>"[^"]+"|\S+)\s+'
                   r'(?P<studio>"[^"]+"|\S+)')


def _unq(s: str) -> str:
    return s.strip().strip('"')


def parse(path: str) -> QcInfo:
    with open(path, "r", encoding="latin-1") as f:
        text = f.read()

    m = re.search(r'(?im)^\s*\$modelname\s+("[^"]+"|\S+)', text)
    modelname = _unq(m.group(1)) if m else os.path.basename(path)[:-3] + ".mdl"

    references = []
    for bg in _BODYGROUP.finditer(text):
        for st in _STUDIO.finditer(bg.group("inner")):
            references.append((_unq(bg.group("name")),
                               _unq(st.group("studio"))))
    for b in _BODY.finditer(text):
        references.append((_unq(b.group("name") or b.group("studio")),
                           _unq(b.group("studio"))))

    sequences = []
    for sm in _SEQ_BLOCK.finditer(text):
        body = sm.group("body")
        fm = re.search(r'\bfps\s+([\d.]+)', body)
        # the sequence's SMD: first quoted/bare path token in the block
        smd = None
        for tok in re.finditer(r'"([^"]+)"|(?<![{\w])([\w\\/.-]+)', body):
            cand = tok.group(1) or tok.group(2)
            if cand and not cand.startswith("$") and \
                    not re.match(r'^(fps|frame|event|loop|\d)', cand.lower()):
                smd = cand.replace("\\", "/")
                break
        if smd:
            sequences.append({
                "name": _unq(sm.group("name")),
                "smd": smd,
                "fps": float(fm.group(1)) if fm else 30.0,
            })

    attachments = [{
        "idx": int(m.group("idx")),
        "bone": _unq(m.group("bone")),
        "offset": (float(m.group("x")), float(m.group("y")),
                   float(m.group("z"))),
    } for m in _ATTACH.finditer(text)]
    hboxes = [_unq(m.group("bone")) for m in _HBOX.finditer(text)]
    controllers = [_unq(m.group("bone")) for m in _CONTROLLER.finditer(text)]

    return QcInfo(path=os.path.abspath(path), text=text,
                  modelname=modelname, references=references,
                  sequences=sequences, attachments=attachments,
                  hboxes=hboxes, controllers=controllers)


def rewrite(qc: QcInfo, *, drop_studios: set[str],
            attachment_fixes: dict[int, tuple[str, tuple] | None],
            survivors: set[str], modelname: str | None = None,
            hands_studio: str | list[str] = "hands") -> str:
    """Original text -> output QC text (see module docstring)."""
    text = qc.text.replace("\\", "/")

    def attachment_sub(m):
        idx = int(m.group("idx"))
        if idx not in attachment_fixes:
            return m.group(0)
        fix = attachment_fixes[idx]
        if fix is None:
            return "// (dropped, bone removed) " + m.group(0)
        bone, (x, y, z) = fix
        return '$attachment %d "%s" %.4f %.4f %.4f' % (idx, bone, x, y, z)

    # NOTE: [ \t]* only — \s* would swallow the preceding newline and put
    # the replacement comment on the previous line, leaving the directive
    # alive
    text = re.sub(
        r'(?im)^[ \t]*\$attachment\s+(?P<idx>\d+)\s+("[^"]+"|\S+)'
        r'\s+-?[\d.]+\s+-?[\d.]+\s+-?[\d.]+.*$',
        attachment_sub, text)

    def hbox_sub(m):
        return m.group(0) if _unq(m.group("bone")) in survivors else ""
    text = re.sub(r'(?im)^[ \t]*\$hbox\s+\d+\s+(?P<bone>"[^"]+"|\S+)'
                  r'[^\n]*\n?', hbox_sub, text)

    def controller_sub(m):
        return m.group(0) if _unq(m.group("bone")) in survivors \
            else "// (dropped, bone removed) " + m.group(0)
    text = re.sub(r'(?im)^[ \t]*\$controller\s+\S+\s+(?P<bone>"[^"]+"|\S+)'
                  r'[^\n]*', controller_sub, text)

    if modelname:
        text = re.sub(r'(?im)^(\s*\$modelname\s+)\S+.*$',
                      r'\1"%s"' % modelname, text)
    text = re.sub(r'(?im)^(\s*\$cd\s+)\S+.*$', r'\1"."', text)
    text = re.sub(r'(?im)^(\s*\$cdtexture\s+)\S+.*$', r'\1"."', text)

    studios = [hands_studio] if isinstance(hands_studio, str) else list(hands_studio)
    hands_block = ('$bodygroup "hands"\n{\n'
                   + "".join('\tstudio "%s"\n' % s for s in studios) + '}\n')
    state = {"replaced": False}

    def _norm(studio_tok):
        return _unq(studio_tok).replace("\\", "/").split("/")[-1].lower()

    def _swap():
        if not state["replaced"]:
            state["replaced"] = True
            return hands_block
        return ""

    def _kept_name(name):
        """Output name for a bodygroup that KEEPS geometry. We inject the new
        hands under ``$bodygroup "hands"``, so a surviving group whose own name
        contains "hand" (a gauntlet/claw whose weapon shell lived under a
        "hands" bodygroup, e.g. v_balrog9's ``balrog9_hand_*``) must be
        renamed — two same-named bodygroups both confuse the merge and are a
        duplicate-``$bodygroup`` studiomdl rejects."""
        return '"weapon"' if "hand" in _unq(name).lower() else name

    def bodygroup_sub(m):
        """A bodygroup may hold SEVERAL studio variants (male + female
        hands): swap the whole block if every variant is a dropped hand,
        strip just the dropped variants otherwise."""
        inner = m.group("inner")
        studios = _STUDIO.findall(inner)
        if not studios or not any(_norm(s) in drop_studios
                                  for s in studios):
            name = m.group("name")
            kept = _kept_name(name)
            if kept != name:
                return '$bodygroup %s\n{%s}\n' % (kept, inner)
            return m.group(0)
        if all(_norm(s) in drop_studios for s in studios):
            return _swap()
        kept_lines = [ln for ln in inner.splitlines()
                      if not (_STUDIO.search(ln)
                              and _norm(_STUDIO.search(ln).group("studio"))
                              in drop_studios)]
        block = '$bodygroup %s\n{%s\n}\n' % (_kept_name(m.group("name")),
                                             "\n".join(kept_lines))
        return block + _swap()

    text = re.sub(
        r'\$bodygroup\s+(?P<name>"[^"]+"|\S+)\s*\{(?P<inner>[^}]*)\}\s*\n?',
        bodygroup_sub, text)

    def body_sub(m):
        if _norm(m.group("studio")) in drop_studios:
            return _swap()
        return m.group(0)
    text = re.sub(r'(?im)^[ \t]*\$body\s+(?:"[^"]+"|\S+)[ \t]+'
                  r'(?P<studio>"[^"]+"|\S+)[ \t]*\n?', body_sub, text)

    if not state["replaced"]:
        # no dedicated hand bodygroup (single-reference models): append ours
        text = re.sub(
            r'((\$bodygroup\s+("[^"]+"|\S+)\s*\{[^}]*\}\s*\n)+)',
            r'\1' + hands_block, text, count=1)
        if hands_block not in text:
            text = re.sub(r'(?im)^(\s*\$body\b[^\n]*\n)',
                          r'\1' + hands_block, text, count=1)
        state["replaced"] = hands_block in text
    if not state["replaced"]:
        raise RuntimeError("could not place the hands bodygroup in the QC")
    return text
