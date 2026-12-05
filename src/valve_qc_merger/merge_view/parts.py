"""Part splitting for merge-v (spec M5): respect studiomdl's hard budgets.

HLSDK studiomdl stores submodels in fixed arrays of ``MAXSTUDIOMODELS`` (32)
entries with NO bounds checks: a ``$bodygroup`` set exceeding 32 total
submodels silently corrupts the compiler's memory and produces a model whose
triangles detach from its bones (community builds raise vertex limits but keep
the 32-model arrays, so they crash or corrupt exactly the same way). Textures
cap at ``MAXSTUDIOSKINS`` (100) and degrade in tools well before that.

So the merge is split into parts: each part compiles to its own .mdl whose
submodel count (weapon groups + blanks + hand meshes) and texture count
stay inside the budget. Models are packed greedily in input order. With
texture packing on, a part's textures are counted as they compile: four to
an atlas where the atlas stage would pack them (``atlas.pack_textures``).
"""

from __future__ import annotations

import fnmatch
import hashlib
import re
from dataclasses import dataclass, field

from valve_qc_merger import limits
from valve_qc_merger.merge_view.attachments import attachment_slots
from valve_qc_merger.merge_view.bodygroups import ModelParts
from valve_qc_merger.merge_view.bonepool import plan_pool
from valve_qc_merger.merge_view.discovery import ModelInput
from valve_qc_merger.writers.smd import write_smd_text

# Hard studiomdl array size; exceeding it is memory corruption, not an error.
SUBMODEL_LIMIT = 32
TEXTURE_BUDGET = 80
BONE_BUDGET = 127
# Per-weapon hands (default): parts are submodel-bound (~16 weapons) and a
# looser sequence budget only packs more reparent-heavy models together.
SEQUENCE_BUDGET = 111
# --shared-hands: 31 weapons fit the submodel cap, so sequences bind instead.
# The game picks a viewmodel animation by a BYTE (SendWeaponAnim ->
# WRITE_BYTE): one v_ model addresses 256 sequences; 255 keeps a margin.
SHARED_HANDS_SEQUENCE_BUDGET = 255

Pair = tuple[ModelInput, ModelParts]


@dataclass(frozen=True)
class PartBudget:
    """Per-part ceilings; submodels is a hard compiler limit."""

    submodels: int = field(default_factory=lambda: limits.submodels())
    textures: int = TEXTURE_BUDGET
    bones: int = BONE_BUDGET
    sequences: int = SEQUENCE_BUDGET
    pack: bool = False  # textures are packed into atlases after the split
    no_pack: tuple[str, ...] = ()  # globs kept standalone (--no-pack-texture)


def _texture_keys(model: ModelInput, parts: ModelParts) -> set[tuple[str, str]]:
    """Approximate the staged-texture identity: (material, file content)."""
    stems = [stem for group in parts.weapon_stems for stem in group]
    if parts.hands_stem is not None:
        stems.append(parts.hands_stem)
    from valve_qc_merger.merge_view.merger import _find_texture
    keys: set[tuple[str, str]] = set()
    for stem in stems:
        for material in {t.material for t in model.meshes[stem].triangles}:
            digest = ""
            found = _find_texture(model.directory, material)  # also in maps_8bit/
            if found is not None:
                data = found.read_bytes()
                digest = hashlib.md5(data).hexdigest()
                TEXTURE_SIZES[(material.lower(), digest)] = limits.texture_bytes(found)
            keys.add((material.lower(), digest))
    return keys


# (material, digest) -> bytes in a compiled .mdl, filled by _texture_keys
TEXTURE_SIZES: dict[tuple[str, str], int] = {}

_RENDER_MODE_RE = re.compile(r'^\s*\$texrendermode\s+"?([^"\r\n]+?)"?\s+(\w+)\s*$',
                             re.MULTILINE)
_UNPACKED_MODES = ("additive", "chrome", "fullbright", "flatshade")
_UV_EPSILON = 1e-3


def _pack_kinds(model: ModelInput, parts: ModelParts, keys: set[tuple[str, str]],
                no_pack: tuple[str, ...]) -> dict[tuple[str, str], str]:
    """How the atlas stage would treat each texture of ``keys``: "plain" or
    "masked" (packed four to an atlas with its own kind) or "single" (render
    modes that never pack, tiling UVs, ``no_pack`` globs, no readable BMP) —
    the rules of ``atlas.pack_textures``."""
    modes = {name.lower(): mode for name, mode in _RENDER_MODE_RE.findall(model.qc_text)}
    stems = [stem for group in parts.weapon_stems for stem in group]
    if parts.hands_stem is not None:
        stems.append(parts.hands_stem)
    tiling: set[str] = set()
    for stem in stems:
        for triangle in model.meshes[stem].triangles:
            material = triangle.material.lower()
            if material in tiling:
                continue
            if any(not (-_UV_EPSILON <= v.uv.u <= 1 + _UV_EPSILON
                        and -_UV_EPSILON <= v.uv.v <= 1 + _UV_EPSILON)
                   for v in triangle.vertices):
                tiling.add(material)
    hand_stems = [parts.hands_stem, *parts.hand_variants]
    hands = {t.material.lower() for stem in hand_stems if stem in model.meshes
             for t in model.meshes[stem].triangles}  # merger: hand skins stay whole
    kinds = {}
    for key in keys:
        material, digest = key
        mode = modes.get(material)
        if (not digest or mode in _UNPACKED_MODES or material in tiling or material in hands
                or any(fnmatch.fnmatch(material, glob.lower()) for glob in no_pack)):
            kinds[key] = "single"
        else:
            kinds[key] = "masked" if mode == "masked" else "plain"
    return kinds


def packed_count(kinds: list[str]) -> int:
    """Textures a part compiles to once packed: each kind four to an atlas,
    a lone leftover standalone."""
    count = kinds.count("single")
    for kind in ("plain", "masked"):
        n = kinds.count(kind)
        count += n // 4 + (1 if n % 4 else 0)
    return count


def texture_bytes(keys: set[tuple[str, str]]) -> int:
    """What the textures ``keys`` add to a compiled model (pixels + palette)."""
    return sum(TEXTURE_SIZES.get(key, 0) for key in keys)


def _sequence_keys(model: ModelInput) -> list[tuple[str, float | None, tuple[str, ...]]]:
    """Dedupe identity of each sequence: (anim bytes, fps, events).

    Matches the merge-time dedupe: recolour variants of one weapon carry
    byte-identical animations, so within a part they compile to ONE
    $sequence that every variant's manifest entries point at.
    """
    keys = []
    for seq_name, anim in model.anims.items():
        meta = next((s for s in model.sequences if s.name == seq_name), None)
        keys.append((
            hashlib.md5(write_smd_text(anim).encode("latin-1")).hexdigest(),
            meta.fps if meta is not None else None,
            meta.events if meta is not None else (),
        ))
    return keys


def _part_counts(
    part: list[Pair],
    textures: dict[str, set[tuple[str, str]]],
    seq_keys: dict[str, list[tuple[str, float | None, tuple[str, ...]]]],
    *,
    shared_hands: bool = False,
    kinds: dict[str, dict[tuple[str, str], str]] | None = None,
) -> tuple[int, int, int]:
    """(submodels, textures, sequences) a part would compile to.

    Hands are one submodel per model (kept per-model so every hands SMD pairs
    with its own weapon's bind; models without hands get a "blank" entry, and
    a blank still occupies one of studiomdl's model slots). With
    ``shared_hands`` the merger emits ONE hands group holding the first
    model's variants (male/female), whatever the part size -- counting a
    hands entry per model capped shared-hands parts at ~15 weapons instead
    of 31.
    """
    groups = [len(parts.weapon_stems) for _, parts in part]
    max_groups = max(groups)
    blanks = max_groups - 1 if max_groups > 1 else 0
    any_hands = any(parts.hands_stem is not None for _, parts in part)
    if shared_hands:
        hands = len(part[0][1].hand_variants)
    else:
        hands = len(part) if any_hands else 0
    submodels = sum(groups) + blanks + hands
    # the leading blank of the weapon group and of the hands group (view
    # models: pev_body 0 draws nothing — see merge_models' blank_first) and
    # the low-order group's second blank (body 2, the client's own)
    submodels += 1 + (1 if hands else 0) + 1
    materials: set[tuple[str, str]] = set()
    sequences: set[tuple[str, float | None, tuple[str, ...]]] = set()
    for model, _ in part:
        materials |= textures[model.name]
        sequences.update(seq_keys[model.name])
    if kinds is None:
        return submodels, len(materials), len(sequences)
    # packing on: a texture packs unless some model keeps it standalone
    rank = {"plain": 0, "masked": 1, "single": 2}
    merged: dict[tuple[str, str], str] = {}
    for model, _ in part:
        for key, kind in kinds[model.name].items():
            merged[key] = max(merged.get(key, kind), kind, key=rank.__getitem__)
    return submodels, packed_count(list(merged.values())), len(sequences)


_MESH_BYTES: dict[int, int] = {}  # id(model) -> its kept meshes' bytes (estimated)


def part_bytes(part: list[Pair], textures: dict[str, set[tuple[str, str]]]) -> int:
    """Estimated textures + meshes of a merged part (a .mdl stays under 16 MB)."""
    keys: set[tuple[str, str]] = set()
    meshes = 0
    for model, parts in part:
        keys |= textures[model.name]
        if id(model) not in _MESH_BYTES:
            stems = [s for group in parts.weapon_stems for s in group]
            stems += [parts.hands_stem] if parts.hands_stem is not None else []
            _MESH_BYTES[id(model)] = limits.mesh_bytes(model.meshes[s] for s in stems
                                                       if s in model.meshes)
        meshes += _MESH_BYTES[id(model)]
    return texture_bytes(keys) + meshes


def view_body_range(part: list[Pair], *, shared_hands: bool = False) -> int:
    """pev_body values a merged view model of ``part`` spans (merge-v's
    layout, every group leading with a blank): the weapon group, each extra
    weapon group (blank + the weapons with that many submodels), and the hands
    — shared (male/female) or one per weapon, aligned with it. A view model's
    body is ONE byte: 256 values. The low-order group (the shared hands, else
    the weapons) holds one more blank, at index 2 (the client's own body 2)."""
    weapons = len(part)
    total = weapons + 1  # every group leads with a blank
    if not shared_hands:
        total += 1  # the low-order group's body-2 blank
    groups = max(len(parts.weapon_stems) for _m, parts in part)
    for k in range(1, groups):
        total *= 1 + sum(1 for _m, parts in part if len(parts.weapon_stems) > k)
    if shared_hands:
        total *= max(len(part[0][1].hand_variants), 1) + 2
    elif any(parts.hands_stem is not None for _m, parts in part):
        total *= weapons + 1
    return total


def split_parts(
    pairs: list[Pair],
    budget: PartBudget | None = None,
    *,
    model_bones: dict[str, dict[str, str | None]] | None = None,
    shared: set[str] | None = None,
    shared_hands: bool = False,
) -> list[list[Pair]]:
    """Greedily pack models into parts that fit the budget.

    When ``model_bones``/``shared`` are given, a part must also fit the bone
    budget under structure-matched pooling (prior-art rules: the pool stays
    near the largest single model's weapon-bone count, so a dozen weapons
    share ~90 slots). The CLI previews each part's pooled sequence sizes and
    falls back to reparent-free pooling if the 64K cap would be hit.

    A single model that alone exceeds the budget still gets its own part —
    the merger warns about the overrun rather than dropping the model.
    """
    if budget is None:
        budget = PartBudget()
    textures: dict[str, set[tuple[str, str]]] = {}
    seq_keys: dict[str, list[tuple[str, float | None, tuple[str, ...]]]] = {}
    kinds: dict[str, dict[tuple[str, str], str]] | None = {} if budget.pack else None
    for model, parts in pairs:
        textures[model.name] = _texture_keys(model, parts)
        seq_keys[model.name] = _sequence_keys(model)
        if kinds is not None:
            kinds[model.name] = _pack_kinds(model, parts, textures[model.name],
                                            budget.no_pack)

    def bones_fit(part: list[Pair]) -> bool:
        if model_bones is None or shared is None:
            return True
        # Shared attachment slot bones are appended at merge time.
        reserved = len(shared) + attachment_slots([m for m, _ in part])
        plan = plan_pool(
            {m.name: model_bones[m.name] for m, _ in part}, shared,
            max_slots=budget.bones - reserved,
        )
        return reserved + plan.size <= budget.bones

    out: list[list[Pair]] = []
    current: list[Pair] = []
    for pair in pairs:
        trial = current + [pair]
        submodels, texcount, seqcount = _part_counts(
            trial, textures, seq_keys, shared_hands=shared_hands, kinds=kinds)
        if current and (submodels > budget.submodels
                        or texcount > budget.textures
                        or seqcount > budget.sequences
                        or part_bytes(trial, textures) > limits.part_bytes()
                        or view_body_range(trial, shared_hands=shared_hands)
                        > limits.VIEW_BODY_VALUES
                        or not bones_fit(trial)):
            out.append(current)
            current = [pair]
        else:
            current = trial
    if current:
        out.append(current)
    return out


__all__ = ["PartBudget", "SEQUENCE_BUDGET", "SHARED_HANDS_SEQUENCE_BUDGET", "SUBMODEL_LIMIT",
           "TEXTURE_BUDGET", "TEXTURE_SIZES", "packed_count", "part_bytes", "split_parts",
           "texture_bytes", "view_body_range"]
