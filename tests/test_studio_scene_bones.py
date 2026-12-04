"""The preview's skeleton: meshes with skeletons of their own are united by
bone name, as studiomdl does (merge-players parts are each reduced to the
bones they use)."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from valve_qc_merger.models.geometry import Vector2, Vector3
from valve_qc_merger.models.smd import BonePose, Frame, Node, Smd, Triangle, Vertex
from valve_qc_merger.studio.scene import build_scene
from valve_qc_merger.writers.smd import write_smd_file


def _mesh(bones: list[tuple[str, int, tuple[float, float, float]]], skin_bone: int) -> Smd:
    zero = Vector3(0.0, 0.0, 0.0)
    nodes = [Node(i, name, parent) for i, (name, parent, _p) in enumerate(bones)]
    poses = tuple(BonePose(i, Vector3(*p), zero) for i, (_n, _parent, p) in enumerate(bones))
    vertex = Vertex(bone=skin_bone, position=Vector3(1.0, 0.0, 0.0),
                    normal=Vector3(0.0, 0.0, 1.0), uv=Vector2(0.5, 0.5))
    return Smd(nodes=nodes, frames=[Frame(0, poses)],
               triangles=[Triangle("skin.bmp", (vertex, vertex, vertex))])


def test_bones_of_every_mesh_are_in_the_preview(tmp_path: Path) -> None:
    root = [("Bip01", -1, (0.0, 0.0, 0.0)), ("Bip01 Spine", 0, (0.0, 0.0, 10.0)),
            ("Bip01 L Hand", 1, (5.0, 0.0, 0.0))]
    # the fullest part lacks the finger the smaller part rides
    write_smd_file(_mesh(root, 2), tmp_path / "a.smd")
    finger_part = [root[0], root[1], ("Bip01 L Finger1", 1, (6.0, 1.0, 0.0))]
    write_smd_file(_mesh(finger_part, 2), tmp_path / "b.smd")
    (tmp_path / "m.qc").write_text('$modelname "m.mdl"\n$bodygroup "body0"\n{\n'
                                   '\tstudio "a"\n\tstudio "b"\n}\n')
    scene = build_scene(tmp_path)
    assert "Bip01 L Finger1" in scene.bone_names
    finger = scene.bone_names.index("Bip01 L Finger1")
    assert scene.bone_names[scene.parents[finger]] == "Bip01 Spine"
    assert np.allclose(scene.bind_positions[finger], [6.0, 1.0, 0.0])
