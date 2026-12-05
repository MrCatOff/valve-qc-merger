"""merge-players tests: grouping, sub-bone collapse + prune, placeholder, e2e.

Fixtures are built programmatically into ``tmp_path`` (a full CS 1.6 donor ships
641 SMDs; a synthetic 5-bone donor exercises every code path). A CSO body adds a
non-donor sub-bone (collapsed) and omits the donor's mouth ``Bone01`` (pruned as
a vertexless leaf, so its ``$controller`` is dropped).
"""

from __future__ import annotations

from pathlib import Path

from valve_qc_merger.cli import main
from valve_qc_merger.merge_players.discovery import (
    PlayerModel,
    load_donor,
    load_player_body,
)
from valve_qc_merger.merge_players.grouping import group_models
from valve_qc_merger.merge_players.sequences import PLACEHOLDER_STEM, build_sequences
from valve_qc_merger.merge_players.skeleton import reduce_body
from valve_qc_merger.models.geometry import Vector2, Vector3
from valve_qc_merger.models.smd import (
    BonePose,
    Frame,
    Node,
    Smd,
    Triangle,
    Vertex,
)
from valve_qc_merger.writers.smd import write_smd_file

ORIGIN = Vector3(0.0, 0.0, 0.0)
NORMAL = Vector3(0.0, 0.0, 1.0)
UV = Vector2(0.0, 0.0)


def _skel(nodes: list[tuple[int, str, int]], frames: int = 1) -> tuple[list[Node], list[Frame]]:
    node_objs = [Node(i, name, parent) for i, name, parent in nodes]
    frame_objs = [
        Frame(t, tuple(BonePose(i, Vector3(float(i), 0.0, 0.0), ORIGIN) for i, _, _ in nodes))
        for t in range(frames)
    ]
    return node_objs, frame_objs


def _tri(material: str, bones: tuple[int, int, int], base: float) -> Triangle:
    return Triangle(material, tuple(  # type: ignore[arg-type]
        Vertex(b, Vector3(base + k, float(b), 0.0), NORMAL, UV)
        for k, b in enumerate(bones)
    ))


def _write_smd(path: Path, nodes, tris=None, frames=1) -> None:
    n, f = _skel(nodes, frames)
    write_smd_file(Smd(nodes=n, frames=f, triangles=list(tris or [])), path)


# 5-bone donor rig: Bip01 / Spine / Head / R Hand / Bone01 (mouth, leaf).
_DONOR_NODES = [
    (0, "Bip01", -1), (1, "Bip01 Spine", 0), (2, "Bip01 Head", 1),
    (3, "Bip01 R Hand", 0), (4, "Bone01", 2),
]
_DONOR_QC = """$modelname "donor.mdl"
$bodygroup "studio" { studio "donor" }
$flags 0
$attachment 0 "Bip01 R Hand" 1 2 3
$hbox 1 "Bip01 Head" -1 -1 -1 1 1 1
$controller Mouth "Bone01" ZR 0 30
$sequence "idle" {
\t"anims/idle"
\tfps 15
\tloop
}
$sequence "walk" {
\t"anims/walk"
\tfps 30
\tloop
}
$sequence "ref_aim_shieldgun" {
\t"anims/ref_aim_shieldgun"
\tfps 20
\tloop
}
$sequence "I_am_a_stupid_placeholder" {
\t"anims/I_am_a_stupid_placeholder"
\tfps 30
\tloop
}
""".replace("\\t", "\t")


def _make_donor(root: Path) -> Path:
    d = root / "donor"
    (d / "anims").mkdir(parents=True)
    # Donor body weights every bone incl the mouth (so donor is self-consistent).
    _write_smd(d / "donor.smd", _DONOR_NODES,
               [_tri("skin.bmp", (0, 1, 2), 0.0), _tri("skin.bmp", (2, 3, 4), 5.0)])
    (d / "skin.bmp").write_bytes(b"BM")  # placeholder texture bytes
    for seq in ("idle", "walk", "ref_aim_shieldgun", "I_am_a_stupid_placeholder"):
        _write_smd(d / "anims" / f"{seq}.smd", _DONOR_NODES, frames=2)
    (d / "donor.qc").write_text(_DONOR_QC)
    return d


def _make_cso(root: Path, name: str, *, sub_bone: bool = True) -> Path:
    """A CSO body: core bones + optional non-donor sub-bone; NO mouth Bone01."""
    d = root / "nexon" / name
    d.mkdir(parents=True)
    nodes = [(0, "Bip01", -1), (1, "Bip01 Spine", 0), (2, "Bip01 Head", 1),
             (3, "Bip01 R Hand", 0)]
    tris = [_tri(f"{name}.bmp", (0, 1, 2), 0.0), _tri(f"{name}.bmp", (2, 3, 3), 5.0)]
    if sub_bone:
        nodes.append((4, "Chest_Sub", 1))  # child of Spine, carries verts
        tris.append(_tri(f"{name}.bmp", (4, 4, 1), 9.0))
    _write_smd(d / f"{name}.smd", nodes, tris)
    (d / f"{name}.bmp").write_bytes(b"BM")
    (d / f"{name}.qc").write_text(
        f'$modelname "{name}.mdl"\n$bodygroup "studio" {{ studio "{name}" }}\n'
        '$hbox 1 "Bip01 Head" -1 -1 -1 1 1 1\n'
        '$sequence "cso_extra" { "cso/cso_extra" fps 30 }\n'
    )
    return d


# --------------------------------------------------------------------------- #
def test_reduce_body_collapses_subbones_and_prunes_leaves(tmp_path):
    donor = load_donor(_make_donor(tmp_path))
    _make_cso(tmp_path, "trooper")
    model = load_player_body(tmp_path / "nexon" / "trooper")
    mesh = model.body_meshes[0]
    before = {(v.position, v.normal) for t in mesh.triangles for v in t.vertices}

    collapsed = reduce_body(mesh, donor)

    assert collapsed == ["Chest_Sub"]
    names = {n.name for n in mesh.nodes}
    assert "Chest_Sub" not in names  # sub-bone collapsed
    assert names <= {name for name, _ in donor.table}  # only donor bones remain
    # Positions/normals never move (only bone bindings change).
    after = {(v.position, v.normal) for t in mesh.triangles for v in t.vertices}
    assert after == before
    # Every leaf is weighted (no vertexless leaf studiomdl would prune).
    used = {v.bone for t in mesh.triangles for v in t.vertices}
    has_child = {n.parent for n in mesh.nodes}
    assert all(n.index in has_child or n.index in used for n in mesh.nodes)


def test_build_sequences_voids_shields_keeps_order(tmp_path):
    donor = load_donor(_make_donor(tmp_path))
    out = tmp_path / "out"
    plan = build_sequences(donor, out, placeholder_globs=("*shield*",))

    assert plan.names == ["idle", "walk", "ref_aim_shieldgun", "I_am_a_stupid_placeholder"]
    assert plan.placeholdered == ["ref_aim_shieldgun"]
    # The voided slot points at the placeholder; kept slots copied their SMDs.
    joined = "\n".join(plan.qc_lines)
    assert f'"anims/{PLACEHOLDER_STEM}"' in joined
    assert (out / "anims" / "idle.smd").exists()
    assert (out / "anims" / f"{PLACEHOLDER_STEM}.smd").exists()


def test_group_by_sex_splits_female_male(tmp_path):
    def pm(name: str) -> PlayerModel:
        return PlayerModel(name, tmp_path, tmp_path / "x.qc", "", [], [],
                           hitbox_sig="sig", proportions=(), proportion_sig="p",
                           height=69.0)

    groups = dict(group_models(
        [pm("gign"), pm("marinegirl"), pm("terror")], mode="sex"))
    assert set(groups) == {"male", "female"}
    assert [m.name for m in groups["female"]] == ["marinegirl"]
    assert sorted(m.name for m in groups["male"]) == ["gign", "terror"]


def test_end_to_end_merge_passes_gate(tmp_path):
    donor = _make_donor(tmp_path)
    _make_cso(tmp_path, "trooper")
    _make_cso(tmp_path, "raider", sub_bone=False)
    out = tmp_path / "out"

    code = main([
        "merge-players", str(tmp_path / "nexon"), "--base", str(donor),
        "--out", str(out), "--name", "pl", "--group-by", "size",
    ])
    assert code == 0  # gate passed for every part

    qcs = list(out.rglob("pl*.qc"))
    assert qcs, "no QC emitted"
    # one group: named like merge-v, the output name alone (no 3_4_4_… key)
    assert [q.relative_to(out).as_posix() for q in qcs] == ["pl/pl.qc"]
    qc = qcs[0].read_text()
    # Canonical sequence order preserved; mouth controller dropped (Bone01 pruned).
    assert qc.index('"idle"') < qc.index('"walk"') < qc.index('"ref_aim_shieldgun"')
    assert "$controller" not in qc
    assert '$bodygroup "body0"' in qc


def test_max_skins_splits_into_parts(tmp_path):
    donor = _make_donor(tmp_path)
    for name in ("a_body", "b_body", "c_body"):
        _make_cso(tmp_path, name)
    out = tmp_path / "out"

    code = main([
        "merge-players", str(tmp_path / "nexon"), "--base", str(donor),
        "--out", str(out), "--name", "pl", "--group-by", "size", "--max-skins", "1",
    ])
    assert code == 0
    assert len(list(out.rglob("pl_*.qc"))) >= 3  # one part per skin


def test_donor_body_wraps_as_a_skin_with_its_proportions() -> None:
    # --include-base: the donor's own body is skin 0 (it lacked the grouping
    # fields once and the build failed with a TypeError)
    from valve_qc_merger.merge_players.merger import _donor_skin
    skin = _donor_skin(load_donor(Path("storage/players_donor")))
    assert skin.name == "base" and skin.proportions and skin.proportion_sig


def test_proportions_are_the_animated_bone_lengths(tmp_path):
    # twtrclass: legs bound at 9 u, animated (and drawn by the engine) at 16.6
    from valve_qc_merger.merge_players.discovery import runtime_positions
    anim = tmp_path / "anims"
    anim.mkdir()
    (anim / "idle.smd").write_text(
        "version 1\nnodes\n0 \"Bip01\" -1\n1 \"Bip01 L Calf\" 0\nend\nskeleton\ntime 0\n"
        "0 0 0 40 0 0 0\n1 16.57 0 0 0 0 0\nend\n")
    qc = '$modelname "m.mdl"\n$sequence "idle" {\n\t"anims\\\\idle"\n}\n'
    runtime = runtime_positions(tmp_path, qc)
    assert "Bip01" not in runtime  # the root moves the model, not a length
    assert abs(runtime["Bip01 L Calf"].x - 16.57) < 1e-6
    assert runtime_positions(tmp_path, '$modelname "m.mdl"\n') == {}


def test_valve_body_keeps_pev_body_under_256(tmp_path):
    # two body slots: pev_body spans body0 x (1 + skins with a second part);
    # 30 two-part skins would span 30 x 31 = 930 > 256
    from valve_qc_merger.merge_players.parts import split_parts
    mesh = Smd(nodes=[Node(0, "Bip01", -1)], frames=[], triangles=[])
    skins = [PlayerModel(f"s{i:02d}", tmp_path, tmp_path / "x.qc", "", [mesh, mesh], ["a", "b"],
                         hitbox_sig="sig", proportions=(), proportion_sig="p", height=69.0)
             for i in range(30)]
    assert len(split_parts(skins, submodel_limit=1024)) == 1
    parts = split_parts(skins, submodel_limit=1024, body_values=256)
    assert len(parts) > 1
    assert all(len(p) * (1 + len(p)) <= 256 for p in parts)


def test_zombie_mod_puts_its_sequences_in_the_donor_slots(tmp_path):
    import json

    from valve_qc_merger.merge_players.discovery import load_donor
    from valve_qc_merger.merge_players.sequences import (
        build_sequences,
        load_replacements,
        sequence_blocks,
    )
    donor = load_donor(_make_donor(tmp_path))
    names = [n for n, _b in sequence_blocks(donor.qc_text)]
    slot = len(names) - 1
    zm = tmp_path / "zm"
    (zm / "anims").mkdir(parents=True)
    (zm / "anims" / "ref_aim_hammer.smd").write_text(
        "version 1\nnodes\n0 \"Bip01\" -1\nend\nskeleton\ntime 0\n0 0 0 0 0 0 0\nend\n")
    (zm / "replacements.json").write_text(json.dumps({"sequences": [
        {"slot": slot, "name": "ref_aim_hammer",
         "lines": ['"anims/ref_aim_hammer"', "fps 12", "loop"]}]}))
    plan = build_sequences(donor, tmp_path / "out", replacements=load_replacements(zm))
    assert plan.names[slot] == "ref_aim_hammer" and len(plan.names) == len(names)
    assert (tmp_path / "out" / "anims" / "ref_aim_hammer.smd").is_file()
    assert plan.replaced == [f"{names[slot]} -> ref_aim_hammer"]


def test_shipped_zombie_sequences_load():
    from valve_qc_merger.merge_players.sequences import load_replacements
    sets = {sex: {r.slot: r.name for r in load_replacements(Path("storage/players_zombie") / sex)}
            for sex in ("male", "female")}
    assert sets["male"] == sets["female"]  # the same sequences, each in its own version
    swaps = sets["male"]
    # all below 101 (the client lays gait and blends there only), into slots
    # the game never plays; nothing appended, deaths (101-110) as they are
    assert set(swaps) == {7, 54, 55, *range(64, 73), *range(83, 99)}
    assert swaps[83] == "crouch_aim_hammer" and swaps[93] == "crouch_aim_at4"
    assert swaps[7] == "ref_aim_skullaxe" and swaps[69] == "crouch_aim_katana"
    # chainsaw's 46-frame swing (its shoot2) plays as its shoot
    assert swaps[66] == "crouch_shoot_chainsaw" and swaps[68] == "ref_shoot_chainsaw"
    assert not any("shoot2" in n or "emotion" in n for n in swaps.values())
    assert len(set(swaps.values())) == len(swaps)
    assert all(p.suffix == ".gz" for p in Path("storage/players_zombie/male/anims").iterdir())
