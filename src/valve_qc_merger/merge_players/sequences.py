"""Adopt the donor's canonical sequence set; void unneeded slots with a placeholder.

CS 1.6 selects player animations by sequence index/activity, so the donor's
sequence *order* must be preserved exactly for in-game playback. We copy the
donor's ``$sequence`` blocks verbatim (blends, fps, loop, events all intact),
only rewriting animation paths to the merged ``anims/`` folder. Sequences the
server does not need (shields, by default) keep their slot but have their body
swapped for the tiny ``I_am_a_stupid_placeholder`` SMD — the same trick the
donor itself uses — dropping the heavy blend data without shifting any index.
CSO animations are ignored entirely.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path

from valve_qc_merger.merge_players.discovery import Donor
from valve_qc_merger.models.geometry import Vector3
from valve_qc_merger.models.smd import BonePose, Frame, Smd
from valve_qc_merger.parsers.smd import parse_smd_text
from valve_qc_merger.retarget.qc_build import _matching_brace
from valve_qc_merger.writers.smd import write_smd_text

PLACEHOLDER_STEM = "I_am_a_stupid_placeholder"
DEFAULT_PLACEHOLDER_GLOBS = ("*shield*",)

_SEQ_KW_RE = re.compile(r"\$sequence\b")
_TOKEN_RE = re.compile(r'\s*(?:"(?P<q>[^"]+)"|(?P<w>[^\s{}"]+))')
_QUOTED_PATH_RE = re.compile(r'^"([^"]+)"$')
_FPS_RE = re.compile(r"\bfps\s+([0-9.]+)")


@dataclass
class SequencePlan:
    qc_lines: list[str] = field(default_factory=list)
    names: list[str] = field(default_factory=list)
    placeholdered: list[str] = field(default_factory=list)
    replaced: list[str] = field(default_factory=list)  # "donor -> replacement"
    appended: list[str] = field(default_factory=list)  # after the donor's
    copied: int = 0
    warnings: list[str] = field(default_factory=list)


def _split_token(path: str) -> tuple[str, str]:
    """``arctic_anims\\ref_aim`` -> (``arctic_anims``, ``ref_aim``)."""
    parts = path.replace("\\", "/").split("/")
    return "/".join(parts[:-1]), parts[-1]


def _rebase_positions(smd: Smd, bind: dict[str, Vector3]) -> Smd:
    """Set every non-root bone's position to the group bind (keep rotations).

    GoldSrc bakes bone POSITIONS (lengths) into the compiled animation, so a
    donor animation would impose the DONOR's proportions on every mesh (the
    stretch). Rebasing non-root positions to the target group's own bind lengths
    makes the animation carry only rotations; each mesh keeps its proportions.
    The root keeps its per-frame position (locomotion).
    """
    name_of = {n.index: n.name for n in smd.nodes}
    roots = {n.index for n in smd.nodes if n.parent < 0}
    smd.frames = [
        Frame(f.time, tuple(
            p if p.bone in roots or name_of.get(p.bone) not in bind
            else BonePose(p.bone, bind[name_of[p.bone]], p.rotation)
            for p in f.poses
        ))
        for f in smd.frames
    ]
    return smd


def _emit_smd(src: Path, dst: Path, bind: dict[str, Vector3] | None) -> bool:
    """Write an anim SMD to ``dst``: rebased to ``bind`` if given, else copied
    (LF). ``src`` may be stored gzipped beside its name (``<stem>.smd.gz``:
    the shipped zombie-mod set)."""
    packed = src.with_name(src.name + ".gz")
    if not src.exists() and not packed.exists():
        return False
    if dst.exists():
        return True
    if src.exists():
        data = src.read_bytes()
    else:
        import gzip
        data = gzip.decompress(packed.read_bytes())
    if bind is None:
        dst.write_bytes(data.replace(b"\r\n", b"\n"))
    else:
        smd = parse_smd_text(data.decode("latin-1"))
        dst.write_text(write_smd_text(_rebase_positions(smd, bind)), encoding="latin-1")
    return True


def sequence_blocks(text: str) -> list[tuple[str, str]]:
    """``(name, body)`` of every ``$sequence`` of a QC, in order (body: what
    follows the name — the braces' content, or the rest of the line)."""
    blocks = []
    for kw in _SEQ_KW_RE.finditer(text):
        name_m = _TOKEN_RE.match(text, kw.end())
        if name_m is None:
            continue
        name = name_m.group("q") or name_m.group("w")
        cursor = name_m.end()
        while cursor < len(text) and text[cursor] in " \t":
            cursor += 1
        if cursor < len(text) and text[cursor] == "{":
            body = text[cursor + 1:_matching_brace(text, cursor)]
        else:
            end = text.find("\n", cursor)
            body = text[cursor:len(text) if end == -1 else end]
        blocks.append((name, body))
    return blocks


@dataclass(frozen=True)
class Replacement:
    """A sequence put in a donor slot (For zombie mod: ``ref_aim_hammer`` where
    the donor has ``crouch_aim_shieldgren``): its name, its QC lines (paths
    ``anims/<stem>``), and the folder its SMDs are in."""

    slot: int
    name: str
    lines: tuple[str, ...]
    directory: Path


def load_replacements(folder: Path) -> list[Replacement]:
    """The replacement set of ``folder`` (``storage/players_zombie``):
    ``replacements.json`` + its ``anims/``."""
    import json
    data = json.loads((Path(folder) / "replacements.json").read_text(encoding="utf-8"))
    return [Replacement(int(e["slot"]), str(e["name"]), tuple(e["lines"]), Path(folder))
            for e in data["sequences"]]


def build_sequences(
    donor: Donor,
    out_dir: Path,
    *,
    placeholder_globs: tuple[str, ...] = DEFAULT_PLACEHOLDER_GLOBS,
    anims_subdir: str = "anims",
    bind_positions: dict[str, Vector3] | None = None,
    replacements: list[Replacement] | None = None,
) -> SequencePlan:
    """Emit the donor's sequence blocks (paths rewritten) and copy/rebase their SMDs.

    With ``bind_positions`` (the target group's bind), each anim is rebased so it
    carries only rotations — the meshes keep their own proportions (no stretch).
    ``replacements``: sequences put in donor slots instead of the donor's,
    or (a slot past them) appended after them — For zombie mod — rebased the
    same way.
    """
    plan = SequencePlan()
    anims_out = out_dir / anims_subdir
    anims_out.mkdir(parents=True, exist_ok=True)
    text = donor.qc_text
    donor_anim_dirs: list[str] = []

    by_slot = {r.slot: r for r in replacements or []}

    def emit(swap: Replacement) -> None:
        plan.names.append(swap.name)
        plan.qc_lines.append(f'$sequence "{swap.name}" {{')
        for line in swap.lines:
            path_m = _QUOTED_PATH_RE.match(line)
            if path_m:
                _src_dir, stem = _split_token(path_m.group(1))
                if _emit_smd(swap.directory / "anims" / f"{stem}.smd",
                             anims_out / f"{stem}.smd", bind_positions):
                    plan.copied += 1
                else:
                    plan.warnings.append(f"sequence {swap.name!r}: missing anim {stem}.smd")
                plan.qc_lines.append(f'\t"{anims_subdir}/{stem}"')
            else:
                plan.qc_lines.append(f"\t{line}")
        plan.qc_lines.append("}")

    blocks = sequence_blocks(text)
    for slot, (name, body) in enumerate(blocks):
        swap = by_slot.get(slot)
        if swap is not None:
            plan.replaced.append(f"{name} -> {swap.name}")
            emit(swap)
            continue

        plan.names.append(name)
        placeholder = any(fnmatch(name, g) for g in placeholder_globs)

        if placeholder:
            plan.placeholdered.append(name)
            fps_m = _FPS_RE.search(body)
            plan.qc_lines.append(f'$sequence "{name}" {{')
            plan.qc_lines.append(f'\t"{anims_subdir}/{PLACEHOLDER_STEM}"')
            if fps_m:
                plan.qc_lines.append(f"\tfps {fps_m.group(1)}")
            if re.search(r"\bloop\b", body):
                plan.qc_lines.append("\tloop")
            plan.qc_lines.append("}")
            continue

        # Kept verbatim: rewrite each source path to anims/<stem>, copy its SMD.
        plan.qc_lines.append(f'$sequence "{name}" {{')
        for raw in body.splitlines():
            stripped = raw.strip()
            if not stripped:
                continue
            path_m = _QUOTED_PATH_RE.match(stripped)
            if path_m:
                src_dir, stem = _split_token(path_m.group(1))
                if src_dir:
                    donor_anim_dirs.append(src_dir)
                if _emit_smd(donor.directory / src_dir / f"{stem}.smd",
                             anims_out / f"{stem}.smd", bind_positions):
                    plan.copied += 1
                else:
                    plan.warnings.append(f"sequence {name!r}: missing anim {stem}.smd")
                plan.qc_lines.append(f'\t"{anims_subdir}/{stem}"')
            else:
                plan.qc_lines.append(f"\t{stripped}")
        plan.qc_lines.append("}")

    # past the donor's slots: appended, in slot order (the game looks a
    # player's sequence up by name, so where it sits does not matter)
    for slot in sorted(s for s in by_slot if s >= len(blocks)):
        plan.appended.append(by_slot[slot].name)
        emit(by_slot[slot])

    # Ensure the placeholder SMD is present whenever any slot was voided.
    if plan.placeholdered:
        anim_dir = max(set(donor_anim_dirs), key=donor_anim_dirs.count) \
            if donor_anim_dirs else f"{donor.directory.name}_anims"
        if not _emit_smd(donor.directory / anim_dir / f"{PLACEHOLDER_STEM}.smd",
                         anims_out / f"{PLACEHOLDER_STEM}.smd", bind_positions):
            plan.warnings.append(
                f"placeholder SMD {PLACEHOLDER_STEM}.smd not found in donor "
                f"{anim_dir!r}; voided sequences will not compile"
            )
    return plan


__all__ = ["DEFAULT_PLACEHOLDER_GLOBS", "PLACEHOLDER_STEM", "Replacement", "SequencePlan",
           "build_sequences", "load_replacements", "sequence_blocks"]
