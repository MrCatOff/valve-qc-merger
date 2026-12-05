"""Player previews: a pose put on other rigs by where each bone points."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from valve_qc_merger.models.geometry import Vector2, Vector3
from valve_qc_merger.models.smd import BonePose, Frame, Node, Smd, Triangle, Vertex
from valve_qc_merger.preview.players import _posed, build_player_catalog, load_pose
from valve_qc_merger.studio.scene import build_scene
from valve_qc_merger.writers.smd import write_smd_file


def _rig(folder: Path, upper_rot: float, arm_out: float, anim: bool = False) -> Path:
    """A root, a shoulder and an arm 10 u long. ``upper_rot`` turns the
    shoulder's local axes (another rig's convention), ``arm_out`` lifts the arm
    in the bind (an A- or T-pose)."""
    folder.mkdir(parents=True)
    zero = Vector3(0.0, 0.0, 0.0)
    nodes = [Node(0, "Bip01", -1), Node(1, "Bip01 L UpperArm", 0), Node(2, "Bip01 L Forearm", 1)]
    # the forearm 10 u along the shoulder's x, its axes turned by upper_rot about z
    c, s = np.cos(-upper_rot), np.sin(-upper_rot)
    arm = Vector3(10.0 * c, 10.0 * s, 0.0)
    bind = (BonePose(0, zero, zero), BonePose(1, Vector3(0.0, 0.0, 50.0), Vector3(0.0, arm_out,
                                                                               upper_rot)),
            BonePose(2, arm, zero))
    vertex = Vertex(bone=2, position=Vector3(0.0, 0.0, 50.0), normal=Vector3(0.0, 0.0, 1.0),
                    uv=Vector2(0.5, 0.5))
    write_smd_file(Smd(nodes=nodes, frames=[Frame(0, bind)],
                       triangles=[Triangle("skin.bmp", (vertex, vertex, vertex))]),
                   folder / "body.smd")
    qc = '$modelname "m.mdl"\n$body "body" "body"\n'
    if anim:
        # the pose: the arm straight down
        down = (BonePose(0, zero, zero), BonePose(1, Vector3(0.0, 0.0, 50.0),
                                                  Vector3(0.0, np.pi / 2, upper_rot)),
                BonePose(2, arm, zero))
        write_smd_file(Smd(nodes=nodes, frames=[Frame(0, down)], triangles=[]),
                       folder / "pose.smd")
        qc += '$sequence "shop_Default_Upper" "pose"\n'
    (folder / "m.qc").write_text(qc)
    return folder


def _arm_direction(rot: np.ndarray, trans: np.ndarray) -> np.ndarray:
    d = trans[2] - trans[1]
    return d / np.linalg.norm(d)


def test_a_pose_points_bones_alike_on_rigs_with_other_axes(tmp_path: Path) -> None:
    source = _rig(tmp_path / "shop", upper_rot=0.0, arm_out=0.0, anim=True)
    target = _rig(tmp_path / "player", upper_rot=np.pi / 2, arm_out=-0.7)  # other axes, A-pose
    pose = load_pose(source, "shop_Default_Upper")
    scene = build_scene(source)
    posed = scene.world(*scene.local_pose(0, 0.0))
    want = _arm_direction(*posed)
    got = _arm_direction(*_posed(build_scene(target), pose))
    assert np.allclose(got, want, atol=1e-6)
    rot, trans = _posed(build_scene(target), pose)
    assert np.isclose(np.linalg.norm(trans[2] - trans[1]), 10.0)  # its own length


def test_catalog_names_each_png_after_its_model(tmp_path: Path) -> None:
    source = _rig(tmp_path / "shop", upper_rot=0.0, arm_out=0.0, anim=True)
    models = [(name, "sp_woman", "", _rig(tmp_path / name, 0.0, 0.0))
              for name in ("alice", "blair")]
    pose = load_pose(source, "shop_Default_Upper")
    catalog = build_player_catalog(models, tmp_path / "out", pose)
    assert sorted(p.name for p in (tmp_path / "out" / "images").glob("*.png")) == [
        "alice.png", "blair.png"]
    assert (tmp_path / "out" / "index.html").is_file() and not catalog.failed


def test_saved_poses_round_trip_and_ship(tmp_path: Path) -> None:
    from valve_qc_merger.preview.players import read_pose, save_pose, saved_poses
    source = _rig(tmp_path / "shop", upper_rot=0.0, arm_out=0.0, anim=True)
    pose = load_pose(source, "shop_Default_Upper")
    save_pose(pose, tmp_path / "female_test.json", sex="female", source="shop.mdl",
              sequence="shop_Default_Upper")
    again, labels = read_pose(tmp_path / "female_test.json")
    assert labels == {"sex": "female", "source": "shop.mdl", "sequence": "shop_Default_Upper"}
    target = build_scene(_rig(tmp_path / "player", upper_rot=np.pi / 2, arm_out=-0.7))
    assert np.allclose(_arm_direction(*_posed(target, again)),
                       _arm_direction(*_posed(target, pose)), atol=1e-5)
    shipped = saved_poses()
    assert {"female_shop_default", "male_shop_default"} <= set(shipped)


def test_auto_pose_follows_the_category_then_the_name() -> None:
    from valve_qc_merger.preview.players import model_sex
    assert model_sex("blair", "sp_players_woman") == "female"
    assert model_sex("twtrclass", "sp_players_man") == "male"
    assert model_sex("marinegirl") == "female" and model_sex("gign") == "male"


def test_auto_takes_the_pose_of_the_nearest_skeleton(tmp_path: Path) -> None:
    from valve_qc_merger.preview.players import Pose, nearest_pose
    model = _rig(tmp_path / "m", 0.0, 0.0)
    mine = load_pose(_rig(tmp_path / "shop", 0.0, 0.0, anim=True), "shop_Default_Upper")
    far = Pose(mine.aims, mine.root_turn, tuple(v + 5.0 for v in mine.proportions))
    # a woman in a men's category: the skeleton decides, not the category
    assert nearest_pose(model, {"female": mine, "male": far}, "male") is mine
