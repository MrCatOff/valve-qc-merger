"""Model merging for merge-v (spec §3.8–3.9).

Combines canonicalised, pooled models into one output: per-model mesh SMDs
(weapon pieces concatenated per submodel, identical hand meshes shared by
content hash), all sequences, a fresh QC with ``$bodygroup`` blocks aligned so
one ``pev_body`` value selects a weapon's meshes together, staged textures
(md5-deduped; same-name-different-bytes renamed per model), and a per-model
manifest (ini/json/toml) with ``pev_body`` and merged sequence indices.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from valve_qc_merger import limits
from valve_qc_merger.merge_view.animsize import SEQ_DATA_LIMIT, sequence_sizes
from valve_qc_merger.merge_view.atlas import (
    TextureOptions,
    downscale_textures,
    pack_textures,
)
from valve_qc_merger.merge_view.attachments import share_attachments
from valve_qc_merger.merge_view.bodygroups import ModelParts
from valve_qc_merger.merge_view.decimate import unique_vertices
from valve_qc_merger.merge_view.discovery import ModelInput
from valve_qc_merger.merge_view.skeleton_ops import (
    conform_to_table,
    fk_worlds,
)
from valve_qc_merger.models.geometry import Vector3
from valve_qc_merger.models.smd import Smd, Triangle
from valve_qc_merger.retarget.qc_build import QcSequence
from valve_qc_merger.transform import matrix_to_euler
from valve_qc_merger.writers.smd import write_smd_text

BONE_LIMIT = 127
BODYPART_LIMIT = 32
SUBMODEL_LIMIT = 32  # hard studiomdl array size; exceeding = memory corruption
STOCK_VERT_LIMIT = 2048  # stock MAXSTUDIOVERTS per submodel (verts and normals)
SUBMODEL_TRI_WARN = 4080  # old GoldSrc renderers degrade past this per submodel
TEXTURE_WARN = 80
# the view model body CS's client draws by itself: its fire events and its
# animation fix-up call EV_WeaponAnimation(seq, 2) (cl_lw 1)
PREDICTED_BODY = 2


class MergeError(RuntimeError):
    """A merge-level failure (inconsistent skeletons, budget violations)."""


@dataclass
class MergeReport:
    """What the merge produced, plus budget accounting."""

    bones: int = 0
    bodyparts: int = 0
    sequences: int = 0
    sequences_deduped: int = 0
    textures: int = 0
    attachments: int = 0
    pev_body: dict[str, int] = field(default_factory=dict)
    # shared hands: model -> {hand name: pev_body with that hand} (male, female, …)
    hand_bodies: dict[str, dict[str, int]] = field(default_factory=dict)
    atlas: dict[str, str] = field(default_factory=dict)
    manifest: dict[str, dict[str, int | str]] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    # (model, sequence) whose anim stream is over studiomdl's 64K
    oversized: list[tuple[str, str]] = field(default_factory=list)


def merged_skeleton(models: list[ModelInput]) -> dict[str, str | None]:
    """One global name -> parent-name table, first owner wins.

    Pooling may hand a later model a slot whose canonical parent that model
    never carried, so its SMDs still show the natural parent; the first
    owner's (= the pool's) parentage is canonical and ``unify_skeletons``
    re-solves every disagreeing SMD onto it exactly, per frame.
    """
    merged: dict[str, str | None] = {}
    for model in models:
        fullest = max(model.meshes.values(), key=lambda m: len(m.nodes))
        name_of = {n.index: n.name for n in fullest.nodes}
        for node in fullest.nodes:
            parent = name_of.get(node.parent) if node.parent >= 0 else None
            merged.setdefault(node.name, parent)
    return merged


def unify_skeletons(models: list[ModelInput], skeleton: dict[str, str | None]) -> None:
    """Graft the full merged skeleton into every SMD (prior-art _unify_skeleton).

    Every mesh and sequence SMD of every model ends up with the identical node
    table (names, parents, order). Missing bones are grafted statically at the
    bind-local transform taken from the first model that owns them — those are
    always another weapon's (hidden) bones, so a foreign bind is harmless,
    while studiomdl no longer invents defaults for absent sequence bones.
    """
    # Global topological order, deterministic: parents first, then name.
    order: list[str] = []
    seen: set[str] = set()

    def visit(name: str) -> None:
        if name in seen:
            return
        parent = skeleton.get(name)
        if parent is not None:
            visit(parent)
        seen.add(name)
        order.append(name)

    for name in sorted(skeleton):
        visit(name)
    table = [(name, skeleton[name]) for name in order]

    # Bind locals from each bone's first owner (world -> parent-local).
    bind_locals: dict[str, tuple[Vector3, Vector3]] = {}
    for model in models:
        fullest = max(model.meshes.values(), key=lambda m: len(m.nodes))
        if not fullest.frames:
            continue
        worlds = fk_worlds(fullest, fullest.frames[0])
        name_of = {n.index: n.name for n in fullest.nodes}
        world_by_name = {name_of[i]: t for i, t in worlds.items()}
        for name, transform in world_by_name.items():
            if name in bind_locals:
                continue
            parent = skeleton.get(name)
            if parent is not None and parent in world_by_name:
                local = world_by_name[parent].inverse().compose(transform)
            else:
                local = transform
            bind_locals[name] = (local.translation, matrix_to_euler(local.rotation))
    zero = Vector3(0.0, 0.0, 0.0)
    for name, _parent in table:
        bind_locals.setdefault(name, (zero, zero))

    # Each mesh SMD KEEPS ITS OWN BIND for its native bones (only missing
    # bones are grafted at the first owner's bind): studiomdl recomputes
    # bonefixup from every reference file's own skeleton before localising
    # that file's vertices (Build_Reference at the top of Grab_Triangles), so
    # per-file binds are exactly what it expects — and every weapon.smd stays
    # byte-faithful to the decompiled original when inspected in Blender.
    # (Prior art: goldsource-models _unify_skeleton, which never moved verts.)
    for model in models:
        for _key, smd in model.all_smds():
            conform_to_table(smd, table, bind_locals)


def _sequence_size_warnings(models: list[ModelInput], report: MergeReport) -> None:
    """Check every sequence against studiomdl's 64K anim-stream cap.

    Uses the byte-exact quantization+RLE replica (animsize module); with
    reparent-free pooling an overflow here means the SOURCE model's sequence
    is too big to recompile with stock studiomdl at all.
    """
    for (model_name, seq_name), size in sequence_sizes(models).items():
        if size > SEQ_DATA_LIMIT:
            report.oversized.append((model_name, seq_name))
            report.warnings.append(
                f"{model_name}: sequence {seq_name!r} anim data is {size} "
                f"bytes (studiomdl caps one sequence's stream at 64K); "
                "studiomdl will refuse to compile this part"
            )


def _concat_meshes(meshes: list[Smd]) -> Smd:
    """One submodel SMD from several meshes sharing a node table."""
    first = meshes[0]
    table = [(n.index, n.name, n.parent) for n in first.nodes]
    triangles: list[Triangle] = []
    for mesh in meshes:
        if [(n.index, n.name, n.parent) for n in mesh.nodes] != table:
            raise MergeError("always-on meshes of one model disagree on the skeleton")
        triangles.extend(mesh.triangles)
    return Smd(nodes=list(first.nodes), frames=list(first.frames),
               triangles=triangles)


TEXTURE_NAME_LIMIT = 56  # studiomdl: char[64] names, "./" path prefix, margin


def fit_texture_name(name: str) -> str:
    """Keep a texture file name within :data:`TEXTURE_NAME_LIMIT` characters.

    studiomdl copies texture names into ``char[64]`` buffers together with
    the ``$cdtexture`` prefix; a 63-character name crashed it outright
    (SIGTRAP, no output). Long names keep their head plus a short hash of
    the full name, so distinct names stay distinct.
    """
    if len(name) <= TEXTURE_NAME_LIMIT:
        return name
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    tag = hashlib.md5(name.encode("utf-8")).hexdigest()[:6]
    keep = TEXTURE_NAME_LIMIT - len(tag) - 1 - (len(ext) + 1 if ext else 0)
    return f"{stem[:keep]}_{tag}" + (f".{ext}" if ext else "")


def _sanitize_material(material: str) -> str:
    """Delivery contract: printable ASCII, no spaces, .bmp extension, and a
    name short enough for studiomdl (:func:`fit_texture_name`).

    Spaces are outright fatal: studiomdl tokenizes SMD triangle headers on
    whitespace, so a material like ``king cobra scope.bmp`` crashes the
    compile mid-parse.
    """
    cleaned = "".join(ch if "!" <= ch <= "~" else "_" for ch in material)
    if not cleaned.lower().endswith(".bmp"):
        cleaned += ".bmp"
    return fit_texture_name(cleaned)


def _find_texture(directory: Path, material: str) -> Path | None:
    """The material's BMP next to the QC, else in a subfolder (decompilers
    use ``maps_8bit/``)."""
    wanted = {material.lower(), (material + ".bmp").lower()}
    for candidate in sorted(directory.iterdir()):
        if candidate.is_file() and candidate.name.lower() in wanted:
            return candidate
    for candidate in sorted(directory.rglob("*")):
        if candidate.is_file() and candidate.name.lower() in wanted:
            return candidate
    return None


def _stage_textures(
    out_dir: Path, models: list[ModelInput],
    written: dict[str, list[Smd]], report: MergeReport,
) -> tuple[dict[str, dict[str, str]], list[str]]:
    """Copy every referenced texture next to the QC, deduped by content.

    Returns each model's material renames (original -> staged name) and
    the ordered list of staged file names.
    """
    staged: dict[str, bytes] = {}
    by_content: dict[bytes, str] = {}  # texture bytes -> the name staged for them
    all_renames: dict[str, dict[str, str]] = {}
    for model in models:
        renames: dict[str, str] = all_renames.setdefault(model.name, {})
        for smd in written[model.name]:
            for material in sorted({t.material for t in smd.triangles}):
                source = _find_texture(model.directory, material)
                if source is None:
                    report.warnings.append(
                        f"{model.name}: texture for material {material!r} not found"
                    )
                    sanitized = _sanitize_material(material)
                    if sanitized != material:
                        renames[material] = sanitized
                    continue
                data = source.read_bytes()
                final = renames.get(material, _sanitize_material(material))
                if final in staged and staged[final] != data:
                    # the same image may be staged already under another
                    # model's name: one copy, whatever names point at it
                    final = by_content.get(data) or _sanitize_material(
                        f"{model.name}__{material}")
                if final != material:
                    renames[material] = final
                if final not in staged:
                    staged[final] = data
                    by_content.setdefault(data, final)
                    (out_dir / final).write_bytes(data)
        if renames:
            for smd in written[model.name]:
                smd.triangles = [
                    dataclasses.replace(t, material=renames.get(t.material, t.material))
                    for t in smd.triangles
                ]
    report.textures = len(staged)
    return all_renames, list(staged)


_TEXRENDERMODE_RE = re.compile(
    r'^\s*\$texrendermode\s+"?([^"\r\n]+?)"?\s+(\w+)\s*$', re.MULTILINE,
)


def _collect_render_modes(
    models: list[ModelInput],
    written: dict[str, list[Smd]],
    staged_renames: dict[str, dict[str, str]],
    staged_names: list[str],
    report: MergeReport,
) -> dict[str, str]:
    """Carry ``$texrendermode`` (additive/masked/...) into the merged QC.

    Names are rewritten to the staged texture names; entries whose texture is
    not used by any kept mesh of this part are dropped silently (they belonged
    to a collapsed bodygroup variant). Conflicting modes for one staged file
    keep the first and warn.
    """
    canonical = {name.lower(): name for name in staged_names}
    modes: dict[str, str] = {}
    for model in models:
        used = {t.material.lower()
                for smd in written[model.name] for t in smd.triangles}
        renames = {k.lower(): v for k, v in staged_renames.get(model.name, {}).items()}
        for original, mode in _TEXRENDERMODE_RE.findall(model.qc_text):
            final = renames.get(original.lower(), original)
            if final.lower() not in used:
                continue
            final = canonical.get(final.lower(), final)
            existing = modes.get(final)
            if existing is not None and existing != mode:
                report.warnings.append(
                    f"{model.name}: texture {final!r} has conflicting "
                    f"$texrendermode ({existing!r} vs {mode!r}); keeping "
                    f"{existing!r}"
                )
                continue
            modes[final] = mode
    return modes


_SOUND_EVENT_RE = re.compile(r'"([^"]+\.wav)"', re.IGNORECASE)


def _rewrite_sound_events(
    events: tuple[str, ...], template: str,
) -> tuple[str, ...]:
    """Point every sound event at ``template`` (``${fileBasename}`` = the
    original file's basename), e.g. ``csforce/pistols/${fileBasename}``."""
    def replace(match: re.Match[str]) -> str:
        basename = match.group(1).replace("\\", "/").rsplit("/", 1)[-1]
        return '"' + template.replace("${fileBasename}", basename) + '"'
    return tuple(_SOUND_EVENT_RE.sub(replace, event) for event in events)


QC_PATH_LIMIT = 60  # studiomdl: 64-byte file names, ".smd" included
SEQ_NAME_LIMIT = 31  # studiomdl strcpy's labels into char[32] unchecked


def _sanitize_label(label: str) -> str:
    """A sequence label studiomdl and the file system both take: printable
    ASCII, no spaces or quotes. A decompiled label can hold bytes of another
    code page (``"\ufffd\ufffd KakTyc"``): written into the QC as one byte
    string and into the SMD's file name as another, studiomdl then cannot
    find the animation and the whole compile fails."""
    return "".join(ch if "!" <= ch <= "~" and ch != '"' else "_" for ch in label) or "seq"


def _prefixed(tag: str, label: str, room: int) -> str:
    """``<model>__<label>`` within ``room`` characters: the model name gives
    way first (down to 4 characters), so the label stays readable (unpacking
    a pack reads the full ``<model>__`` prefix back where it fits)."""
    keep = max(4, room - len(label) - 2)
    return f"{tag[:keep]}__{label}"[:room]


def _unique_sequence_names(models: list[ModelInput]) -> dict[tuple[str, str], str]:
    """A label per (model, sequence), unique over the merge: the label
    itself, else ``<model>__<label>`` — within studiomdl's 31 characters
    and short enough that ``<model>/<label>.smd`` fits its 64-byte paths."""
    taken: set[str] = set()
    out: dict[tuple[str, str], str] = {}
    for model in models:
        room = max(8, min(SEQ_NAME_LIMIT, QC_PATH_LIMIT - len(model.name) - 1))
        tag = model.name
        for original in model.anims:
            seq_name = _sanitize_label(original)
            final = seq_name[:room]
            if final in taken:
                final = _prefixed(tag, seq_name, room)
            counter = 2
            while final in taken:
                suffix = f"_{counter}"
                final = _prefixed(tag, seq_name, room - len(suffix)) + suffix
                counter += 1
            taken.add(final)
            out[(model.name, original)] = final
    return out



def _hand_labels(directory: Path, studios: list[str]) -> list[str]:
    """What the manifest calls each shared hand (``pev_body_<label>``): the
    names the retarget gave them (Project ▸ Settings ▸ Hands, kept in the
    model's conversion_info.json), numbered like their studios when a name
    repeats; else told by the mesh name (CSO's ``…Female…`` / ``…Male…``)."""
    named: dict[str, str] = {}
    info = directory / "conversion_info.json"
    if info.is_file():
        try:
            for entry in json.loads(info.read_text(encoding="utf-8")).get("hand_variants", []):
                studio, name = str(entry["studio"]), str(entry["name"])
                suffix = studio[len(f"hands_{name}"):] if studio.startswith(f"hands_{name}") else ""
                named[studio.lower()] = name + suffix
        except (OSError, ValueError, KeyError, TypeError):
            named = {}
    labels: list[str] = []
    for studio in studios:
        label = named.get(studio.lower())
        if label is None:
            lower = studio.lower()
            label = ("female" if "female" in lower else "male" if "male" in lower
                     else re.sub(r"[^a-z0-9_]+", "_", lower).strip("_") or "hands")
        base, number = label, 2
        while label in labels:
            label, number = f"{base}{number}", number + 1
        labels.append(label)
    return labels

def merge_models(
    pairs: list[tuple[ModelInput, ModelParts]],
    out_dir: Path,
    name: str,
    *,
    manifest_format: str = "ini",
    write_manifest: bool = True,
    textures: TextureOptions | None = None,
    sound_path: str | None = None,
    shared_hands: bool = False,
    blank_first: bool = True,
) -> MergeReport:
    """Write the merged model directory; returns the budget report.

    ``blank_first`` (view models): every bodygroup leads with a ``blank``, so
    ``pev_body 0`` draws nothing — the client's weapon prediction (which
    plays the stock animations with body 0) shows nothing, and the plugin sets
    the body and starts the animation itself. Every weapon's pev_body moves
    up by one entry in each group. The client also draws ``pev_body 2`` on
    its own (the fire events and its animation fix-up), so the low-order
    group keeps a second blank at index 2: body 2 draws nothing either,
    never another weapon (or the hands alone).

    With ``shared_hands`` the models all wear the same hands (our retargeted
    male/female, identical bind): one shared ``hands`` bodygroup (2 submodels)
    is emitted for the whole model instead of one hands entry per weapon, so
    ``pev_body`` stays ``hand + (weapon + 1) x 3`` (< 255) rather than ``weapon x hands``.
    """
    report = MergeReport()
    models = [model for model, _ in pairs]
    skeleton = merged_skeleton(models)
    report.bones = len(skeleton)
    unify_skeletons(models, skeleton)
    # Shared muzzle/shell slots: each weapon's sequences drive them to its own
    # attachment points (GoldSrc keeps 4 per model, not 4 per weapon).
    # The slot bones' keep-alive anchor triangles go into the weapon
    # submodel with the most vertex headroom: a folded multi-part weapon
    # sits exactly at the 2048 budget and would overflow by the anchors.
    def submodel_vertices(model: ModelInput, group: list[str]) -> int:
        return sum(unique_vertices(model.meshes[stem]) for stem in group)

    anchor_model, anchor_group = min(
        ((model, group) for model, parts in pairs for group in parts.weapon_stems),
        key=lambda mg: submodel_vertices(*mg),
    )
    shared = share_attachments(models, anchor_model.meshes[anchor_group[0]])
    report.attachments = shared.slots
    report.bones += shared.bones
    report.warnings.extend(shared.warnings)
    _sequence_size_warnings(models, report)
    if report.bones > BONE_LIMIT:
        report.warnings.append(
            f"merged skeleton has {report.bones} bones (limit {BONE_LIMIT})"
        )

    out_dir.mkdir(parents=True, exist_ok=True)

    # Shared hands: take the first model's hand variants as ONE shared
    # bodygroup. The service drops every model whose hands differ (bone-local
    # comparison, merge_view/handcheck.py), so the first model is representative.
    shared_hand_meshes: list[tuple[str, Smd]] = []
    if shared_hands and pairs[0][1].hand_variants:
        first_model, first_parts = pairs[0]
        for stem in first_parts.hand_variants:
            variant = Path(stem.replace("\\", "/")).name
            shared_hand_meshes.append((variant, first_model.meshes[stem]))

    # --- textures ---------------------------------------------------------
    # Sanitise material names and stage files FIRST, so the renames land in
    # every mesh written below.
    kept: dict[str, list[Smd]] = {}
    for model, parts in pairs:
        stems = [stem for group in parts.weapon_stems for stem in group]
        if not shared_hands and parts.hands_stem is not None:
            stems.append(parts.hands_stem)
        kept[model.name] = [model.meshes[stem] for stem in stems]
    if shared_hand_meshes:
        # Stage the shared hand textures once, under the first model (whose
        # directory carries male.bmp/female.bmp); the meshes are rewritten in
        # place, then written to the shared hands folder below.
        kept[pairs[0][0].name].extend(mesh for _v, mesh in shared_hand_meshes)
    staged_renames, staged_names = _stage_textures(out_dir, models, kept, report)
    render_modes = _collect_render_modes(
        models, kept, staged_renames, staged_names, report,
    )
    if textures is not None and textures.max_size is not None:
        downscale_textures(out_dir, staged_names, textures.max_size,
                           report.warnings)
    if textures is not None and textures.pack:
        flat_kept = [smd for smds in kept.values() for smd in smds]
        # the hands' skins stay whole: halved into a 256 tile their islands'
        # painted outline and the background blend at the seams (dark lines
        # down the fingers); a merge holds one or two of them
        hand_meshes = [mesh for _v, mesh in shared_hand_meshes] + [
            model.meshes[parts.hands_stem] for model, parts in pairs
            if not shared_hands and parts.hands_stem is not None
            and parts.hands_stem in model.meshes]
        hand_skins = {t.material.lower() for mesh in hand_meshes for t in mesh.triangles}
        report.atlas = pack_textures(
            out_dir, flat_kept, staged_names, render_modes, textures,
            report.warnings, standalone=hand_skins,
        )
        atlas_files = {target.split(":")[0] for target in report.atlas.values()}
        for packed in report.atlas:
            render_modes.pop(packed, None)
        for atlas_file in sorted(atlas_files):
            if atlas_file.startswith("atlasm"):
                render_modes[atlas_file] = "masked"
        report.textures = (len(staged_names) - len(report.atlas)
                           + len(atlas_files))

    # --- meshes -----------------------------------------------------------
    written: dict[str, list[Smd]] = {}
    weapon_paths: dict[str, list[str]] = {}  # model -> qc studio paths
    hands_paths: dict[str, str] = {}
    max_weapon_groups = 0
    for model, parts in pairs:
        model_dir = out_dir / model.name
        model_dir.mkdir(exist_ok=True)
        written[model.name] = []
        paths: list[str] = []
        for index, group in enumerate(parts.weapon_stems):
            merged_mesh = _concat_meshes([model.meshes[s] for s in group])
            stem = "weapon" if index == 0 else f"weapon_{index + 1}"
            written[model.name].append(merged_mesh)
            paths.append(f"{model.name}/{stem}")
            (model_dir / f"{stem}.smd").write_text(
                write_smd_text(merged_mesh), encoding="latin-1"
            )
        weapon_paths[model.name] = paths
        max_weapon_groups = max(max_weapon_groups, len(paths))
        if not shared_hands and parts.hands_stem is not None:
            # Hands live IN the model's folder (prior-art layout): every mesh
            # SMD keeps its model's own bind, so a hands file only pairs with
            # its own weapon's armature — a shared folder invites importing a
            # foreign-bind hands mesh, which shreds in Blender.
            hands = model.meshes[parts.hands_stem]
            (model_dir / "hands.smd").write_text(
                write_smd_text(hands), encoding="latin-1"
            )
            hands_paths[model.name] = f"{model.name}/hands"
            written[model.name].append(hands)

    # Shared hands: all models share the reference bind, so ONE copy of each
    # variant serves the whole model (folder shared safely — no foreign bind).
    shared_hand_paths: list[str] = []
    if shared_hand_meshes:
        hands_dir = out_dir / "hands"
        hands_dir.mkdir(exist_ok=True)
        for variant, mesh in shared_hand_meshes:
            (hands_dir / f"{variant}.smd").write_text(
                write_smd_text(mesh), encoding="latin-1"
            )
            shared_hand_paths.append(f"hands/{variant}")
            written[pairs[0][0].name].append(mesh)  # count toward overrun checks
    hand_labels = _hand_labels(pairs[0][0].directory,
                               [p.split("/", 1)[1] for p in shared_hand_paths])

    # --- animations (deduped within the part) -----------------------------
    # Recolour variants of one weapon ship byte-identical animations (and a
    # model's shoot1/shoot2 are often the same file); each unique
    # (content, fps, events) triple becomes ONE $sequence owned by its first
    # model, and every duplicate's manifest entry points at that index.
    seq_names = _unique_sequence_names(models)
    # (owner model, final name, qc path, sequence meta)
    sequence_order: list[tuple[str, str, str, QcSequence | None]] = []
    manifest_anim: dict[str, dict[str, int]] = {m.name: {} for m in models}
    seen_sequences: dict[tuple[str, float | None, tuple[str, ...]], int] = {}
    for model in models:
        for seq_name, anim in model.anims.items():
            meta = next(
                (s for s in model.sequences if s.name == seq_name), None
            )
            if meta is not None and sound_path is not None:
                meta = dataclasses.replace(
                    meta, events=_rewrite_sound_events(meta.events, sound_path)
                )
            text = write_smd_text(anim)
            key = (
                hashlib.md5(text.encode("latin-1")).hexdigest(),
                meta.fps if meta is not None else None,
                meta.events if meta is not None else (),
            )
            seq_index = seen_sequences.get(key)
            if seq_index is None:
                final = seq_names[(model.name, seq_name)]
                (out_dir / model.name / f"{final}.smd").write_text(
                    text, encoding="latin-1"
                )
                seq_index = len(sequence_order)
                sequence_order.append(
                    (model.name, final, f"{model.name}/{final}", meta)
                )
                seen_sequences[key] = seq_index
            else:
                report.sequences_deduped += 1
            manifest_anim[model.name][seq_name] = seq_index
    report.sequences = len(sequence_order)

    # --- bodygroups + pev_body -------------------------------------------
    empty = [m.name for m in models if not weapon_paths.get(m.name)]
    if empty:
        raise MergeError(f"no weapon mesh in {', '.join(empty)} (only hands): "
                         "nothing to put in the weapon bodygroup")
    lead = ["blank"] if blank_first else []
    groups: list[tuple[str, list[str]]] = []
    if shared_hand_paths:
        # ONE shared hands bodygroup for the whole model (male/female), emitted
        # FIRST as the low-order dimension: pev_body = (weapon + 1) x 4 + hand, so the
        # male/female choice is the cheap +2 the game toggles (index 2 is the
        # prediction blank). (Independent of the weapon, not weapon x hands.)
        groups.append(("hands", lead + list(shared_hand_paths)))
        groups.append(("weapon", lead + [weapon_paths[m.name][0] for m in models]))
    else:
        groups.append(("weapon", lead + [weapon_paths[m.name][0] for m in models]))
        for extra in range(1, max_weapon_groups):
            entries = ["blank"] + [
                weapon_paths[m.name][extra] for m in models
                if len(weapon_paths[m.name]) > extra
            ]
            groups.append((f"weapon_{extra + 1}", entries))
        if hands_paths:
            # One entry per model, aligned with the weapon group, so one pev_body
            # index pairs each weapon with its own hands (prior-art layout).
            groups.append(("hands", lead + [
                hands_paths.get(m.name, "blank") for m in models
            ]))
    if blank_first:
        # the client draws body 2 by itself (CS fire events and its animation
        # fix-up call EV_WeaponAnimation(seq, 2)): a blank there too, in the
        # low-order group, so it shows nothing instead of the second weapon
        low_name, low = groups[0]
        groups[0] = (low_name, [*low[:PREDICTED_BODY], "blank", *low[PREDICTED_BODY:]])
    report.bodyparts = len(groups)
    if report.bodyparts > BODYPART_LIMIT:
        report.warnings.append(
            f"{report.bodyparts} bodyparts (limit {BODYPART_LIMIT})"
        )
    submodels = sum(len(entries) for _name, entries in groups)
    if submodels > limits.submodels():
        raise MergeError(
            f"{submodels} submodels in one model exceed studiomdl's hard "
            f"{limits.submodels()}-entry arrays (silent memory corruption: "
            "compiled meshes detach from bones); split into more parts"
        )
    if report.textures > TEXTURE_WARN:
        report.warnings.append(
            f"{report.textures} textures staged (studiomdl degrades past "
            f"~{TEXTURE_WARN}; lower the texture budget to split further)"
        )
    overruns: set[str] = set()
    for model_name, smds in written.items():
        for smd in smds:
            verts = {(v.position, v.bone) for t in smd.triangles for v in t.vertices}
            norms = {(v.normal, v.bone, t.material.lower())  # per texture, as studiomdl counts
                 for t in smd.triangles for v in t.vertices}
            if len(verts) > STOCK_VERT_LIMIT or len(norms) > STOCK_VERT_LIMIT:
                overruns.add(
                    f"{model_name}: submodel has {len(verts)} verts / "
                    f"{len(norms)} normals (stock studiomdl caps both at "
                    f"{STOCK_VERT_LIMIT}; needs a raised-limit compiler)"
                )
            if len(smd.triangles) > SUBMODEL_TRI_WARN:
                overruns.add(
                    f"{model_name}: submodel has {len(smd.triangles)} tris "
                    f"(GoldSrc renderers degrade past ~{SUBMODEL_TRI_WARN} "
                    "per submodel)"
                )
    report.warnings.extend(sorted(overruns))

    for position, model in enumerate(models):
        value = 0
        stride = 1
        for number, (group_name, entries) in enumerate(groups):
            if group_name == "weapon":
                index = position + len(lead)
            elif group_name.startswith("weapon_"):
                extra = int(group_name.split("_")[1]) - 1
                paths = weapon_paths[model.name]
                index = entries.index(paths[extra]) if len(paths) > extra else 0
            elif shared_hand_paths:  # shared hands: independent group, its first variant
                index = len(lead)
            else:  # per-weapon hands, aligned with the weapon group
                index = position + len(lead)
            if number == 0 and blank_first and index >= PREDICTED_BODY:
                index += 1  # past the prediction blank
            value += index * stride
            stride *= len(entries)
        report.pev_body[model.name] = value
        if shared_hand_paths:
            # the same weapon with each hand: the hands group is the low-order
            # one (stride 1), so a hand only swaps its own index
            first = groups[0][1].index(shared_hand_paths[0])
            report.hand_bodies[model.name] = {
                label: value - first + groups[0][1].index(path)
                for label, path in zip(hand_labels, shared_hand_paths, strict=True)}

    # --- QC ---------------------------------------------------------------
    lines: list[str] = [
        "// Generated by valve-qc-merger merge-v: canonical hands, pooled",
        "// weapon bones, one weapon per pev_body selection.",
        "",
        f'$modelname "{name}.mdl"',
        '$cd "."',
        '$cdtexture "."',
        "$cliptotextures",
        "$scale 1.0",
        "",
    ]
    render_lines = [f'$texrendermode "{name}" {mode}'
                    for name, mode in sorted(render_modes.items())]
    if render_lines:
        lines.extend(render_lines)
        lines.append("")
    for group_name, entries in groups:
        lines.append(f'$bodygroup "{group_name}"')
        lines.append("{")
        for entry in entries:
            lines.append("\tblank" if entry == "blank" else f'\tstudio "{entry}"')
        lines.append("}")
    lines.append("")
    lines.append("$flags 0")
    lines.append("")

    # One shared set of slot bones; every weapon's sequences move them.
    lines.extend(shared.qc_lines)
    lines.append("")

    for _model_name, final, smd_path, seq_meta in sequence_order:
        lines.append(f'$sequence "{final}" {{')
        lines.append(f'\t"{smd_path}"')
        if seq_meta is not None:
            for event in seq_meta.events:
                lines.append(f"\t{event}")
            if seq_meta.fps is not None:
                fps = int(seq_meta.fps) if seq_meta.fps == int(seq_meta.fps) else seq_meta.fps
                lines.append(f"\tfps {fps}")
            if seq_meta.loop:
                lines.append("\tloop")
            if seq_meta.activity:
                lines.append(f"\t{seq_meta.activity}")
        lines.append("}")
    (out_dir / f"{name}.qc").write_text("\n".join(lines) + "\n", encoding="latin-1")

    report.manifest = {
        model.name: {
            "pev_body": report.pev_body.get(model.name, 0),
            **{f"pev_body_{label}": body
               for label, body in report.hand_bodies.get(model.name, {}).items()},
            **{f"anim_{k}": v for k, v in manifest_anim[model.name].items()},
        }
        for model in models
    }
    if write_manifest:
        data: dict[str, dict[str, object]] = {
            key: dict(value) for key, value in report.manifest.items()
        }
        if report.atlas:
            data["textures"] = dict(report.atlas)
        write_manifest_data(out_dir, data, manifest_format)
    return report


def write_manifest_data(
    out_dir: Path, data: Mapping[str, Mapping[str, object]],
    manifest_format: str,
) -> None:
    """Write the models manifest in the chosen format."""
    if manifest_format == "json":
        (out_dir / "models.json").write_text(json.dumps(data, indent=1))
    elif manifest_format == "toml":
        chunks = []
        for section, values in data.items():
            chunks.append(f'["{section}"]')
            chunks.extend(
                f'{k} = "{v}"' if isinstance(v, str) else f"{k} = {v}"
                for k, v in values.items()
            )
            chunks.append("")
        (out_dir / "models.toml").write_text("\n".join(chunks))
    else:
        chunks = []
        for section, values in data.items():
            chunks.append(f"[{section}]")
            chunks.extend(f"{k} = {v}" for k, v in values.items())
            chunks.append("")
        (out_dir / "models.ini").write_text("\n".join(chunks))


__all__ = ["MergeError", "MergeReport", "merge_models", "write_manifest_data"]
