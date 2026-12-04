"""Hand variants (Project ▸ Settings ▸ Hands): several skins of our hand in
the retarget's "hands" bodygroup."""

from __future__ import annotations

from pathlib import Path

import pytest

from valve_qc_merger.handswap import variants
from valve_qc_merger.project import Project
from valve_qc_merger.project.model import outdated_swap

_ANACONDA = Path("tests/examples/v_anaconda")
_HUNTER = "storage/hands/textures/female/hunter.bmp"


def test_plan_names_the_studios() -> None:
    planned = variants.plan(["male", "female", f"female:{_HUNTER}", "male:x.bmp"])
    assert [v.studio for v in planned] == ["hands", "hands_female", "hands_female2",
                                           "hands_male2"]
    assert planned[0].texture == variants.DEFAULT_TEXTURES["male"]
    assert planned[2].texture == _HUNTER


def test_parse_refuses_bad_names() -> None:
    with pytest.raises(ValueError):
        variants.parse("Female Hand:x.bmp")
    with pytest.raises(ValueError):
        variants.parse("gold")  # no default skin for it


def test_every_skin_in_storage_is_a_512_bmp() -> None:
    skins = sorted(Path("storage/hands/textures").glob("*/*.bmp"))
    assert len(skins) == 64 and Path(variants.DEFAULT_TEXTURES["female"]).is_file()
    for skin in skins:
        data = skin.read_bytes()
        assert data[:2] == b"BM" and int.from_bytes(data[18:22], "little") == 512


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Project:
    project = Project.create(tmp_path_factory.mktemp("variants") / "pack")
    project.import_decompiled(_ANACONDA)
    return project


def test_retarget_puts_every_variant_in_the_hands_bodygroup(project: Project) -> None:
    result, plain = project.derive_asset("v_anaconda", "hands")
    assert result.ok and "hand_variant" not in plain.derived["options"]
    assert not outdated_swap(plain, project.settings.hand_variants)

    project.settings.hand_variants = ["male", f"female:{_HUNTER}"]
    assert outdated_swap(plain, project.settings.hand_variants)  # other hands now
    result, made = project.rederive_asset(plain.name)
    assert result.ok
    assert made.derived["options"]["hand_variant"] == ["male", f"female:{_HUNTER}"]
    assert not outdated_swap(made, project.settings.hand_variants)
    folder = project.asset_dir(made.name)
    qc = next(folder.glob("*.qc")).read_text(encoding="latin-1")
    assert 'studio "hands"\n\tstudio "hands_female"\n}' in qc
    skin = (folder / "hands_female.bmp").read_bytes()  # the skin, edge-padded
    assert skin[:2] == b"BM" and skin[18:26] == Path(_HUNTER).read_bytes()[18:26]
    female = (folder / "hands_female.smd").read_text(encoding="latin-1")
    assert "hands_female.bmp" in female and "hands.bmp" not in female

    reopened = Project.open(project.root)
    assert reopened.settings.hand_variants == ["male", f"female:{_HUNTER}"]


def test_manifest_names_each_shared_hand(tmp_path: Path) -> None:
    import json

    from valve_qc_merger.merge_view.merger import _hand_labels
    (tmp_path / "conversion_info.json").write_text(json.dumps({"hand_variants": [
        {"studio": "hands", "name": "male"}, {"studio": "hands_female", "name": "female"},
        {"studio": "hands_female2", "name": "female"}]}))
    assert _hand_labels(tmp_path, ["hands", "hands_female", "hands_female2"]) == [
        "male", "female", "female2"]
    # a CSO model's own pair, no retarget info: told by the mesh name
    assert _hand_labels(tmp_path / "none", ["CSO_Hand_Male_L_2009",
                                            "CSO_Hand_Female_L_2009"]) == ["male", "female"]


def test_pad_skin_grows_islands_into_the_background(tmp_path: Path) -> None:
    import numpy as np

    from valve_qc_merger.handswap.variants import pad_skin
    from valve_qc_merger.merge_view.bmp8 import Bmp8, read_bmp8, write_bmp8
    palette = [(0, 0, 0), (200, 150, 120)] + [(i, i, i) for i in range(2, 256)]
    pix = np.zeros((32, 32), np.uint8)
    pix[8:24, 8:24] = 1  # an island
    pix[14:18, 14:18] = 0  # black drawn inside it (a buckle)
    source = tmp_path / "skin.bmp"
    source.write_bytes(write_bmp8(Bmp8(32, 32, palette, bytearray(pix.tobytes()))))
    filled = pad_skin(str(source), str(tmp_path / "out.bmp"), passes=3)
    out = np.frombuffer(bytes(read_bmp8((tmp_path / "out.bmp").read_bytes()).pixels),
                        np.uint8).reshape(32, 32)
    assert filled > 0
    assert out[5, 16] == 1 and out[4, 16] == 0  # grown 3 px (4-neighbour), no further
    assert (out[14:18, 14:18] == 0).all()  # the buckle drawn inside stays black
    assert out[0, 0] == 0  # far background untouched
