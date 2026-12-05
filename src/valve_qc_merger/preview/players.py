"""Player previews: every player model of a project in a pose of your choice,
drawn from the front on a transparent background — a PNG per model, named
like it, a grid sheet and an HTML page (MOTD, a site).

The pose comes from another model's sequence — a CSO shop model's
``shop_Default_Upper``, say — and is put on each player by bone name: its
bones' rotations, each player's own bone lengths (the proportions stay; CSO
player rigs share the Biped's names). A ``.mdl`` source is read with the
in-app decompiler into a cache folder.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from valve_qc_merger.preview.catalog import Entry, catalog_html
from valve_qc_merger.preview.render import Options, Preview, draw_triangles
from valve_qc_merger.services.base import Reporter
from valve_qc_merger.studio.scene import ModelScene, build_scene

PLAYER_SIZES = [(256, 384), (320, 480), (384, 576), (512, 768)]
_SHOP = re.compile(r"(?i)^shop_default")


@dataclass
class PlayerOptions:
    width: int = 384
    height: int = 576
    supersample: int = 3
    padding: float = 0.04
    yaw: float = 20.0  # degrees the model turns from facing the camera (a 3/4 view)


@dataclass
class PlayerCatalog:
    folder: Path
    entries: list[Entry] = field(default_factory=list)
    previews: list[Preview] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)


def pose_folder(source: Path, cache: Path) -> Path:
    """The decompiled folder of a pose source: a folder as it is, a ``.mdl``
    decompiled once into ``cache`` (again when the file changes)."""
    source = Path(source)
    if source.is_dir():
        return source
    stamp = f"{source.stem}_{int(source.stat().st_mtime)}_{source.stat().st_size}"
    target = Path(cache) / stamp
    if not any(target.glob("*/*.qc")):
        from valve_qc_merger.mdl.decompile import decompile_mdl
        target.mkdir(parents=True, exist_ok=True)
        return decompile_mdl(source, target).directory
    return next(target.glob("*/*.qc")).parent


def pose_sequences(folder: Path) -> list[str]:
    """The sequences a pose may come from, the shop ones first."""
    names = [q.name for q in build_scene(Path(folder)).sequences]
    return sorted(names, key=lambda n: (not _SHOP.match(n), names.index(n)))


@dataclass
class Pose:
    """A pose to put on other rigs: per bone, the world directions to its
    children (by name) as posed — what a bone points at, whatever its own
    axes — and the root's turn from its bind."""

    aims: dict[str, dict[str, np.ndarray]]
    root_turn: dict[str, np.ndarray]
    # the pose's model's core-bone lengths: Auto gives a model the pose of the
    # nearest skeleton (a woman in a men's category still gets the female one)
    proportions: tuple[float, ...] = ()
    # every bone's turn from its bind, world space: the twist a bone takes
    # (the aims alone left the neck's twist to chance: davidblack's shoulders
    # rose to his ears)
    turns: dict[str, np.ndarray] = field(default_factory=dict)


# hands and fingers are not posed: they carry on from the forearm as the
# model's bind has them — the poses' hands do not fit other rigs (the female
# one has no fingers and bends the wrist 90 deg; the male one has mitten
# fingers that curled two of five)
_UNPOSED = re.compile(r"(?i)\b(hand|finger\d*)")
POSED_FORWARD = np.array([0.0, -1.0, 0.0])  # SMD space: a model faces -Y
POSES_DIR = Path("storage") / "poses"  # saved poses (tools/save_poses.py), shipped
_FEMALE = re.compile(r"(?i)wom[ae]n|female|girl")
_MALE = re.compile(r"(?i)(?<![a-z])m[ae]n(?![a-z])|(?<!fe)male|(?<!wo)m[ae]n_|_m[ae]n")


def save_pose(pose: Pose, path: Path, *, sex: str, source: str, sequence: str) -> None:
    """A pose as JSON (``storage/poses/<name>.json``): the bones' aims and
    the root's turn — no mesh, no textures."""
    data = {"sex": sex, "source": source, "sequence": sequence,
            "proportions": [round(v, 4) for v in pose.proportions],
            "turns": {k: np.round(v, 6).tolist() for k, v in sorted(pose.turns.items())},
            "root_turn": {k: np.round(v, 6).tolist() for k, v in pose.root_turn.items()},
            "aims": {bone: {child: np.round(d, 6).tolist() for child, d in kids.items()}
                     for bone, kids in sorted(pose.aims.items())}}
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, indent=1), encoding="utf-8")


def read_pose(path: Path) -> tuple[Pose, dict[str, str]]:
    """A saved pose and its labels (sex, source, sequence)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    pose = Pose({bone: {child: np.asarray(d, dtype=float) for child, d in kids.items()}
                 for bone, kids in data["aims"].items()},
                {k: np.asarray(v, dtype=float) for k, v in data["root_turn"].items()},
                tuple(float(v) for v in data.get("proportions", ())),
                {k: np.asarray(v, dtype=float) for k, v in data.get("turns", {}).items()})
    return pose, {k: str(data.get(k, "")) for k in ("sex", "source", "sequence")}


def saved_poses() -> dict[str, Path]:
    """The shipped poses by name (``female_shop_default``, ...)."""
    from valve_qc_merger.resources import resource_path
    folder = resource_path(POSES_DIR)
    return {p.stem: p for p in sorted(folder.glob("*.json"))} if folder.is_dir() else {}


def model_sex(name: str, category: str = "") -> str:
    """female / male: by the category (sp_players_woman, …), else the name."""
    for text in (category, name):
        if _FEMALE.search(text):
            return "female"
        if _MALE.search(text):
            return "male"
    from valve_qc_merger.merge_players.grouping import classify_sex
    return classify_sex(name)


def load_pose(folder: Path, sequence: str, frame: float = 0.0) -> Pose:
    """The pose of ``sequence`` at ``frame`` of a model folder."""
    scene = build_scene(Path(folder))
    names = [q.name for q in scene.sequences]
    if sequence not in names:
        raise ValueError(f"no sequence {sequence!r} in {Path(folder).name}")
    posed, trans = scene.world(*scene.local_pose(names.index(sequence), frame))
    bind, _t = scene.world(scene.bind_positions, scene.bind_quats)
    aims: dict[str, dict[str, np.ndarray]] = {}
    root_turn: dict[str, np.ndarray] = {}
    for child, parent in enumerate(scene.parents):
        if parent < 0:
            root_turn[scene.bone_names[child]] = posed[child] @ bind[child].T
            continue
        offset = trans[child] - trans[parent]
        if np.linalg.norm(offset) > 1e-4:
            aims.setdefault(scene.bone_names[parent], {})[scene.bone_names[child]] = (
                offset / np.linalg.norm(offset))
    turns = {name: posed[i] @ bind[i].T for i, name in enumerate(scene.bone_names)}
    return Pose(aims, root_turn, _proportions(scene), turns)


def _runtime(scene: ModelScene) -> np.ndarray:
    """Local bone positions as the model's own animations have them (frame 0
    of its first sequence): the engine's lengths — a bind may differ
    (twctclass's legs). The bind where it has no animation."""
    positions = scene.bind_positions.copy()
    if scene.sequences:
        animated, _q = scene.local_pose(0, 0.0)
        for b, parent in enumerate(scene.parents):
            if parent >= 0:
                positions[b] = animated[b]
    return positions


def _proportions(scene: ModelScene) -> tuple[float, ...]:
    from valve_qc_merger.merge_players.discovery import _SIG_BONES
    positions = _runtime(scene)
    index = {n: i for i, n in enumerate(scene.bone_names)}
    return tuple(float(np.linalg.norm(positions[index[b]])) if b in index else 0.0
                 for b in _SIG_BONES)


def nearest_pose(directory: Path, poses: dict[str, Pose], fallback: str) -> Pose:
    """Of ``poses`` (by sex), the one whose model's skeleton is nearest to
    this model's; ``fallback`` (the sex by category / name) when they carry
    no proportions."""
    known = {k: p for k, p in poses.items() if p.proportions}
    if len(known) < 2:
        return poses.get(fallback) or next(iter(poses.values()))
    mine = np.array(_proportions(build_scene(Path(directory))))
    return min(known.values(),
               key=lambda p: float(np.abs(np.array(p.proportions) - mine).sum()))


def _forward(scene: ModelScene, rot: np.ndarray, trans: np.ndarray) -> np.ndarray:
    """Where the model faces, horizontally: from its heels to its toes (SMD
    space faces -Y when the feet tell nothing)."""
    index = {n.lower(): i for i, n in enumerate(scene.bone_names)}
    steps = []
    for side in ("l", "r"):
        foot, toe = index.get(f"bip01 {side} foot"), index.get(f"bip01 {side} toe0")
        if foot is not None and toe is not None:
            steps.append(trans[toe] - trans[foot])
    forward = np.sum(steps, axis=0) if steps else np.array([0.0, -1.0, 0.0])
    left, right = index.get("bip01 l thigh"), index.get("bip01 r thigh")
    if left is not None and right is not None:
        # square to the hips (the toes only tell which way)
        across = trans[right] - trans[left]
        hips = np.cross(across, np.array([0.0, 0.0, 1.0]))
        forward = hips if np.dot(hips, forward) >= 0 else -hips
    forward[2] = 0.0
    length = np.linalg.norm(forward)
    return forward / length if length > 1e-6 else np.array([0.0, -1.0, 0.0])


def _posed(scene: ModelScene, pose: Pose) -> tuple[np.ndarray, np.ndarray]:
    """Bone world matrices with ``pose`` on this model: its own bone lengths
    (as animated), every bone turned from its bind as the pose turns it (the
    twist), then aimed at its main child as that points in the pose — where
    the binds differ (an A- against a T-pose, other bone axes) the turn alone
    points it wrong."""
    from valve_qc_merger.studio.scene import quat_to_matrix
    bind_rot, _t = scene.world(scene.bind_positions, scene.bind_quats)
    local = quat_to_matrix(scene.bind_quats)
    lengths = _runtime(scene)  # as the engine draws it, not the bind's
    children: dict[int, list[int]] = {}
    for child, parent in enumerate(scene.parents):
        if parent >= 0:
            children.setdefault(int(parent), []).append(child)
    rot = np.empty_like(bind_rot)
    trans = np.empty((len(scene.bone_names), 3))
    for b in scene.order:
        parent = scene.parents[b]
        name = scene.bone_names[b]
        frame = local[b] if parent < 0 else rot[parent] @ local[b]
        if parent >= 0 and _UNPOSED.search(name):
            rot[b] = frame
            trans[b] = rot[parent] @ lengths[b] + trans[parent]
            continue
        if name in pose.turns:  # turned from its bind as the pose turns it: the twist
            frame = pose.turns[name] @ bind_rot[b]
        elif parent < 0 and name in pose.root_turn:
            frame = pose.root_turn[name] @ bind_rot[b]
        aims = pose.aims.get(name, {})
        source, target, weights = [], [], []
        for child in children.get(b, []):
            aim = aims.get(scene.bone_names[child])
            offset = lengths[child]
            if aim is not None and np.linalg.norm(offset) > 1e-4:
                source.append(aim)
                target.append(frame @ (offset / np.linalg.norm(offset)))
                weights.append(float(np.linalg.norm(offset)))
        if source:
            # then aimed: where the binds differ (an A- against a T-pose) the
            # turn alone points the bone wrong
            main = int(np.argmax(weights))
            from valve_qc_merger.handswap.math3d import rotation_between
            frame = rotation_between(target[main], source[main]) @ frame
        rot[b] = frame
        trans[b] = (scene.bind_positions[b] if parent < 0
                    else rot[parent] @ lengths[b] + trans[parent])
    return rot, trans


def render_player(directory: Path, pose: Pose | None,
                  options: PlayerOptions | None = None) -> Preview:
    """One player model in ``pose`` (None: its own first frame), from the front."""
    options = options or PlayerOptions()
    scene = build_scene(Path(directory))
    if pose:
        rot, trans = _posed(scene, pose)
    else:
        rot, trans = scene.world(*scene.local_pose(0 if scene.sequences else None, 0.0))
    batches = [b for b in scene.visible_batches({}) if len(b.bones) >= 3]
    skinned = [scene.skin(b, rot, trans) for b in batches]
    parts = []
    for b, (pos, _n) in zip(batches, skinned, strict=True):
        # no faces of no area: a part collapsed to a point (buffclass19s4tr's,
        # under its feet) set the frame and the model floated in it
        corners = pos.reshape(-1, 3, 3)
        area = np.linalg.norm(np.cross(corners[:, 1] - corners[:, 0],
                                       corners[:, 2] - corners[:, 0]), axis=1)
        parts.append((b, np.nonzero(area > 1e-6)[0]))
    keep = [i for i, (_b, tris) in enumerate(parts) if len(tris)]
    parts, skinned = [parts[i] for i in keep], [skinned[i] for i in keep]
    warnings: list[str] = []
    if not parts:
        return Preview(scene.name, np.zeros((options.height, options.width, 4), np.uint8),
                       "none", 0, ["nothing to draw"])
    up = np.array([0.0, 0.0, 1.0])
    turn = np.radians(options.yaw)
    # the way the model faces in its bind (feet straight ahead) — a pose's
    # stance turns the feet out (the shop girls stand side on to their toes)
    # posed: seen along the model axis, as a shop shows its pose (the bones
    # point as the pose's do, whatever this model's bind heading — twctclass's
    # is 30 deg off); its own frame: the way its bind faces
    forward = (POSED_FORWARD if pose is not None
               else _forward(scene, *scene.world(scene.bind_positions, scene.bind_quats)))
    side = np.cross(up, forward)
    toward = forward * np.cos(turn) + side * np.sin(turn)  # the camera's side of the model
    depth = -toward  # the camera looks at the model
    right = np.cross(up, depth)
    basis = np.stack([right, up, depth])
    draw = Options(width=options.width, height=options.height,
                   supersample=options.supersample, padding=options.padding)
    image, count = draw_triangles(scene, parts, skinned, basis, draw, warnings)
    return Preview(scene.name, image, "none", count, warnings)


def build_player_catalog(models: list[tuple[str, str, str, Path]], folder: Path,
                         pose: Pose | dict[str, Pose] | None,
                         options: PlayerOptions | None = None, *, title: str = "",
                         reporter: Reporter | None = None) -> PlayerCatalog:
    """``models``: (name, category, notes, decompiled folder) each — a PNG per
    model in ``folder``/images named like it, and ``index.html``. ``pose``:
    one for all, or ``{"female": …, "male": …}`` picked by :func:`model_sex`."""
    reporter = reporter or Reporter()
    folder = Path(folder)
    (folder / "images").mkdir(parents=True, exist_ok=True)
    catalog = PlayerCatalog(folder)
    for done, (name, category, notes, directory) in enumerate(models):
        reporter.check()
        reporter.progress(done, len(models), name)
        try:
            chosen = (nearest_pose(directory, pose, model_sex(name, category))
                      if isinstance(pose, dict) and pose else pose)
            preview = render_player(directory, chosen, options)
        except Exception as exc:  # noqa: BLE001 - one broken model must not stop the rest
            catalog.failed.append(f"{name}: {exc}")
            continue
        image = f"images/{name}.png"
        (folder / image).write_bytes(preview.png())
        catalog.previews.append(preview)
        catalog.entries.append(Entry(name, name, category, notes, image, "none",
                                     preview.warnings))
    (folder / "index.html").write_text(catalog_html(catalog.entries, title or "Players"),
                                       encoding="utf-8")
    return catalog


__all__ = ["PLAYER_SIZES", "POSES_DIR", "PlayerCatalog", "PlayerOptions", "Pose",
           "build_player_catalog", "load_pose", "model_sex", "nearest_pose", "pose_folder",
           "pose_sequences", "read_pose", "render_player", "save_pose", "saved_poses"]
