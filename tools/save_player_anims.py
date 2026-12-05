"""Save the player sequences merge-players' For zombie mod puts in (a recipe).

A recipe (``tools/player_anims/male.json``, ``female.json``) lists, in order,
which sequence of which model goes where: a donor slot or ``"+"`` — appended
after the donor's 111 — under its name or ``"as"`` another. Everything a
player plays must sit below 101: the CS client lays the gait on the legs and
turns the torso with the 9 blends for sequences 0-100 only (and not 8, 9), so
the shipped recipes put the CSO sets into donor slots the game never plays
(longjump, the placeholders, ref_reload_c4, the second dualpistols, shields).
The models are read with the in-app decompiler; each sequence is saved with
only the donor's bones (props riding the hands are left out), gzipped, with
its QC lines, into the recipe's ``out`` folder (written anew).

    python tools/save_player_anims.py tools/player_anims/male.json
    python tools/save_player_anims.py tools/player_anims/female.json
"""

from __future__ import annotations

import argparse
import gzip
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from valve_qc_merger.merge_players.sequences import sequence_blocks  # noqa: E402
from valve_qc_merger.models.smd import BonePose, Frame, Node, Smd  # noqa: E402
from valve_qc_merger.parsers.smd import parse_smd_file  # noqa: E402
from valve_qc_merger.writers.smd import write_smd_text  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DONOR_QC = ROOT / "storage" / "players_donor" / "arctic.qc"


def _donor_bones() -> set[str]:
    anims = sorted((ROOT / "storage" / "players_donor").rglob("*.smd"),
                   key=lambda p: p.stat().st_size, reverse=True)
    return {n.name for n in parse_smd_file(anims[0]).nodes}


def _keep_bones(smd: Smd, keep: set[str]) -> Smd:
    """``smd`` with only the bones of ``keep`` (renumbered, parents kept)."""
    by_index = {n.index: n for n in smd.nodes}
    kept = [n for n in smd.nodes if n.name in keep]
    new_index = {n.index: i for i, n in enumerate(kept)}

    def parent_of(node: Node) -> int:
        parent = node.parent
        while parent >= 0 and parent not in new_index:
            parent = by_index[parent].parent
        return new_index.get(parent, -1)

    nodes = [Node(new_index[n.index], n.name, parent_of(n)) for n in kept]
    frames = [Frame(f.time, tuple(BonePose(new_index[p.bone], p.position, p.rotation)
                                  for p in f.poses if p.bone in new_index))
              for f in smd.frames]
    return Smd(nodes=nodes, frames=frames, triangles=[])


_FEET = ("Bip01 L Toe0", "Bip01 R Toe0", "Bip01 L Foot", "Bip01 R Foot")
GROUND_TOLERANCE = 3.0  # units a sequence's feet may sit off ours before it is moved


def _feet_z(smd: Smd) -> float | None:
    """The lowest foot over the sequence (world z, FK of the SMD's frames)."""
    import numpy as np

    from valve_qc_merger.studio.scene import euler_to_quat, quat_to_matrix
    parent = {n.index: n.parent for n in smd.nodes}
    feet = {n.index for n in smd.nodes if n.name in _FEET}
    if not feet:
        return None
    order: list[int] = []
    pending = [n.index for n in smd.nodes]
    while pending:  # parents first
        ready = [b for b in pending if parent[b] < 0 or parent[b] in order]
        order += ready
        pending = [b for b in pending if b not in ready] if ready else []
    lowest = None
    for frame in smd.frames:
        local = {p.bone: (np.array(tuple(p.position)),
                          quat_to_matrix(euler_to_quat(np.array([tuple(p.rotation)])))[0])
                 for p in frame.poses}
        world: dict[int, tuple] = {}
        for b in order:
            pos, rot = local.get(b, (np.zeros(3), np.eye(3)))
            if parent[b] < 0 or parent[b] not in world:
                world[b] = (pos, rot)
            else:
                ppos, prot = world[parent[b]]
                world[b] = (prot @ pos + ppos, prot @ rot)
        z = min(float(world[b][0][2]) for b in feet if b in world)
        lowest = z if lowest is None else min(lowest, z)
    return lowest


def _grounded(smd: Smd, ground: float) -> Smd:
    """``smd`` with its root moved up or down so its feet stand on ``ground``
    (our arctic's: CSO saves some sequences with the origin at the feet —
    dominique's hammer, m134, chainsaw stood 36 units above the floor)."""
    low = _feet_z(smd)
    if low is None or abs(low - ground) <= GROUND_TOLERANCE:
        return smd
    from valve_qc_merger.models.geometry import Vector3
    roots = {n.index for n in smd.nodes if n.parent < 0}
    shift = ground - low
    return Smd(nodes=smd.nodes, triangles=smd.triangles, frames=[
        Frame(f.time, tuple(BonePose(p.bone, Vector3(p.position.x, p.position.y,
                                                     p.position.z + shift), p.rotation)
                            if p.bone in roots else p for p in f.poses))
        for f in smd.frames])


def _donor_ground() -> dict[str, float]:
    """Where our arctic's feet stand: standing (idle1) and crouched (crouch_idle)."""
    anims = ROOT / "storage" / "players_donor" / "arctic_anims"
    return {"stand": _feet_z(parse_smd_file(anims / "idle1.smd")),
            "crouch": _feet_z(parse_smd_file(anims / "crouch_idle.smd"))}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("recipe", type=Path)
    args = parser.parse_args(argv)
    from valve_qc_merger.mdl.decompile import decompile_mdl
    recipe = json.loads(args.recipe.read_text(encoding="utf-8"))
    out = ROOT / recipe["out"]
    donor_names = [n for n, _b in sequence_blocks(DONOR_QC.read_text(encoding="latin-1"))]
    keep = _donor_bones()
    ground = _donor_ground()
    moved: list[str] = []
    shutil.rmtree(out, ignore_errors=True)
    (out / "anims").mkdir(parents=True)
    entries = []
    append_at = len(donor_names)
    with tempfile.TemporaryDirectory() as tmp:
        folders = {key: decompile_mdl(ROOT / path, Path(tmp) / key).directory
                   for key, path in recipe["sources"].items()}
        blocks = {key: dict(sequence_blocks(next(f.glob("*.qc")).read_text(
            encoding="latin-1", errors="replace"))) for key, f in folders.items()}
        for item in recipe["sequences"]:
            source, name = item["from"], item["name"]
            target = item.get("as", name)
            if item["slot"] == "+":
                slot, append_at = append_at, append_at + 1
            else:
                slot = int(item["slot"])
            lines = []
            for raw in blocks[source][name].splitlines():
                line = raw.strip()
                if not line:
                    continue
                if line.startswith('"') and line.endswith('"'):
                    stem = line.strip('"').replace("\\", "/").split("/")[-1]
                    smd = _keep_bones(parse_smd_file(folders[source] / "anims" / f"{stem}.smd"),
                                      keep)
                    posture = "crouch" if target.startswith("crouch") else "stand"
                    before = _feet_z(smd)
                    smd = _grounded(smd, ground[posture])
                    if before is not None and abs(before - ground[posture]) > GROUND_TOLERANCE:
                        moved.append(f"{stem} {ground[posture] - before:+.1f}")
                    # named after the sequence it plays in (two sources may share a stem)
                    stored = stem.replace(name, target) if name != target else stem
                    stored = f"{source}_{stored}"
                    (out / "anims" / f"{stored}.smd.gz").write_bytes(
                        gzip.compress(write_smd_text(smd).encode("latin-1"), mtime=0))
                    line = f'"anims/{stored}"'
                lines.append(line)
            replaces = donor_names[slot] if slot < len(donor_names) else ""
            entries.append({"slot": slot, "name": target, "replaces": replaces,
                            "source": f"{recipe['sources'][source]}:{name}", "lines": lines})
    (out / "replacements.json").write_text(json.dumps(
        {"recipe": args.recipe.name, "sequences": entries}, indent=1), encoding="utf-8")
    if moved:
        print(f"grounded {len(moved)} SMD(s) (feet onto ours): " + ", ".join(moved[:6])
              + (" …" if len(moved) > 6 else ""))
    appended = sum(1 for e in entries if e["slot"] >= len(donor_names))
    print(f"{out}: {len(entries)} sequences, {len(donor_names) + appended} in all")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
