"""Hand variants: the hands a retarget puts into the ``hands`` bodygroup.

By default one — our hand with ``storage/hands/male.bmp`` (studio ``hands``).
A project can ask for more (Project ▸ Settings ▸ Hands): each a skin of our
hand under a name, e.g. ``male`` with the default skin plus ``female`` with a
skin of the CSO Hands Texture Pack (``storage/hands/textures``) — its male
and female skins are both painted for our hand's UV layout. Every variant is
the same mesh on the same bones and animation, under its own texture; a merge
with shared hands then offers them all as one choice.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

import numpy as np

from .asset import _project_root

_HANDS = os.path.join(_project_root(), "storage", "hands")
DEFAULT_TEXTURES = {
    "male": os.path.join(_HANDS, "male.bmp"),
    "female": os.path.join(_HANDS, "textures", "female", "classic.bmp"),
}
_NAME = re.compile(r"^[a-z][a-z0-9_]*$")


@dataclass(frozen=True)
class Variant:
    studio: str   # the SMD / bodygroup entry: "hands", "hands_female", ...
    name: str     # what the project calls it: "male", "female", ...
    texture: str  # the BMP copied as <studio>.bmp


def parse(spec: str) -> tuple[str, str]:
    """``"female:path/to/skin.bmp"`` -> ("female", path). A name alone
    (``"male"``, ``"female"``) takes its default skin."""
    name, sep, texture = spec.partition(":")
    name = name.strip().lower()
    if not _NAME.match(name):
        raise ValueError(f"hand variant name {name!r} in {spec!r}: [a-z0-9_], "
                         "starting with a letter")
    texture = texture.strip() if sep else ""
    if not texture:
        if name not in DEFAULT_TEXTURES:
            raise ValueError(f"hand variant {name!r} needs a texture ({name}:skin.bmp)")
        texture = DEFAULT_TEXTURES[name]
    return name, texture


def plan(specs: list[str]) -> list[Variant]:
    """Studio names for ``specs``: the first is ``hands`` (what every merge
    and the client expect), the others ``hands_<name>``, numbered when a name
    repeats (``hands_male2``)."""
    out: list[Variant] = []
    seen: dict[str, int] = {}
    for index, spec in enumerate(specs):
        name, texture = parse(spec)
        seen[name] = seen.get(name, 0) + 1
        studio = "hands" if index == 0 else (
            f"hands_{name}" if seen[name] == 1 else f"hands_{name}{seen[name]}")
        out.append(Variant(studio, name, texture))
    return out


PAD_PIXELS = 8  # how far the skin's islands are grown into its background
BACKGROUND_TOLERANCE = 24  # summed RGB difference from the corner still background


def pad_skin(source: str, target: str, passes: int = PAD_PIXELS) -> int:
    """Copy the skin ``source`` to ``target`` with its islands grown into the
    background (edge padding). A skin painted a little tighter than our
    hand's UV layout (the female skins of the texture pack), and the
    texture filtering at an island's edge, otherwise show its black
    background as seams. The background is the corner's colour (within
    BACKGROUND_TOLERANCE) where it is connected to the border — black drawn
    inside an island stays. Returns
    the pixels filled (0: copied as it is)."""
    from collections import deque

    from valve_qc_merger.merge_view.bmp8 import BmpError, read_bmp8, write_bmp8
    data = open(source, "rb").read()
    try:
        image = read_bmp8(data)
    except BmpError:
        open(target, "wb").write(data)
        return 0
    h, w = image.height, image.width
    pix = np.frombuffer(bytes(image.pixels), np.uint8).reshape(h, w).copy()
    palette = np.array(image.palette)
    # the corner's colour, give or take the noise of a re-saved skin
    corner = palette[pix[0, 0]].astype(int)
    background = np.abs(palette[pix].astype(int) - corner).sum(axis=2) <= BACKGROUND_TOLERANCE
    outside = np.zeros((h, w), dtype=bool)  # background reached from the border
    queue = deque((y, x) for y in range(h) for x in (0, w - 1) if background[y, x])
    queue.extend((y, x) for x in range(w) for y in (0, h - 1) if background[y, x])
    for y, x in queue:
        outside[y, x] = True
    while queue:
        y, x = queue.popleft()
        for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
            if 0 <= ny < h and 0 <= nx < w and background[ny, nx] and not outside[ny, nx]:
                outside[ny, nx] = True
                queue.append((ny, nx))
    filled = 0
    for _ in range(passes):
        known = ~outside
        grow = outside.copy()
        grow[1:-1, 1:-1] &= (known[:-2, 1:-1] | known[2:, 1:-1]
                             | known[1:-1, :-2] | known[1:-1, 2:])
        grow[0, :] = grow[-1, :] = grow[:, 0] = grow[:, -1] = False
        if not grow.any():
            break
        ys, xs = np.nonzero(grow)
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            take = known[ys + dy, xs + dx] & grow[ys, xs]
            pix[ys[take], xs[take]] = pix[ys[take] + dy, xs[take] + dx]
            grow[ys[take], xs[take]] = False
        outside[ys, xs] = False
        filled += len(ys)
    image.pixels = bytearray(pix.tobytes())
    open(target, "wb").write(write_bmp8(image))
    return filled


__all__ = ["DEFAULT_TEXTURES", "PAD_PIXELS", "Variant", "pad_skin", "parse", "plan"]
