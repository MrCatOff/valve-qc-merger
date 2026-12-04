# `retarget` — retarget a weapon's animations onto the reference hands

Takes a GoldSource viewmodel (weapon mesh + its original hands + animation set)
and rebuilds it on the project's reference hands (our `male`/`female`), producing
a directory that compiles with `studiomdl` as-is. Driven by headless Blender (one
worker process per sequence) with the Blender Source Tools add-on; everything the
workers emit is re-verified at text level before the run reports success.

A **hand-compatibility gate** runs first. A weapon whose bundled hands ARE ours
(finger-chain length 1:1 with the reference — the native CSO-2009 hands) takes a
straight male/female mesh swap with its authored grip intact; a weapon with
foreign (differently-sized) hands is reported and skipped — the shape conversion
for it is not available yet. `--force` bypasses the gate and runs the geometric
offset retarget on any hands (the pipeline in "How it works" below).

## Quick start

```bash
# Native-hand weapon -> storage/retarget/{category}/{model} (default output):
python -m valve_qc_merger retarget \
    --weapon-dir tmp/cso_nexon/pistols/v_deagle_automagv --category pistols

# Explicit output directory (overrides the --category location):
python -m valve_qc_merger retarget --weapon-dir tmp/usp --out tmp/final_usp

# Foreign hands: force the geometric offset retarget instead of skipping:
python -m valve_qc_merger retarget \
    --weapon-dir tmp/pistols/view/v_elite \
    --anims 'v_elite_anims/*.smd' --force --out tmp/final_v_elite
```

## What ends up in the output directory

The output directory is `storage/retarget/{category}/{model}` (from `--category`,
default `uncategorized`) unless `--out` overrides it. It contains:

| File | Content |
|---|---|
| `<weapon>.qc` | GoldSource-ready QC: one `$bodygroup "weapon"` per weapon part + `$bodygroup "hands"`, carried `$texrendermode` lines (additive/masked effects), original sequences (fps + events), surviving `$attachment` lines |
| `<part>.smd` | One weapon mesh per part on the unified skeleton — a single-part weapon emits one (named after its studio); a multi-part weapon emits one per `$bodygroup "weapon"` studio (see below) |
| `hands_<variant>.smd` | One mesh per hand variant (default `hands_female`, `hands_male`), all sharing the same skeleton and node table |
| `anims/<sequence>.smd` | Every retargeted sequence |
| `*.bmp` | Every referenced texture, staged next to the QC, validated 8-bit |
| `report.json` | Full run record: per-sequence worker reports, derived hand offset, verify outcome |
| `report/<sequence>.json` | Per-sequence worker report (bone map, counts, metrics) |
| `report/<sequence>.blend` | The final Blender scene for that sequence — open it and scrub the timeline to inspect the grip (unified skeleton, keyed animation, both hand variants, weapon mesh). Disable with `save_blend = false`. |

All emitted SMDs use the classic exporter indentation (two-space node/vertex
lines, `  time N`, four-space pose lines) — the layout GoldSource `studiomdl`
is known to compile. To build: copy nothing, just run `studiomdl <weapon>.qc`
inside the output directory.

## Inputs and how they are discovered

The weapon's QC (found in `--weapon-dir`) is the manifest:

- every `$bodygroup "weapon" { studio "..." }` → a weapon mesh SMD. Most weapons
  have one; a weapon whose geometry is split across several **always-on** weapon
  bodyparts lists more than one (see "Multi-part weapons" below). The first is
  the rig source.
- `$bodygroup "hands" { studio "..." ... }` → the original hand meshes; the
  first entry is used as the grip-contact ground truth,
- each `$sequence "name" { "dir\name" ... }` → an animation SMD (backslash
  paths and missing `.smd` extensions are handled).

Overrides: `--weapon-pv`, `--original-hands`, `--anims <glob>`. Without a QC,
the weapon mesh falls back to `*-PV.smd` and the hands to `f_*_hand_Low.smd`
globs, and `--anims` becomes required.

### Multi-part weapons

Some viewmodels split the weapon mesh across several always-on `$bodygroup
"weapon"` blocks — a pistol body plus a thrown projectile plus muzzle/effect
meshes (e.g. `v_bloodhunter`, `v_vulcanus1`, `v_kingcobra`). All of them render
at once; each is a separate submodel so it stays under the engine's 2048-vertex
cap. The command retargets **every** part onto the one unified skeleton (all the
parts' gun subtrees are discovered and attached together) and emits **one weapon
SMD and one `$bodygroup "weapon"` per part**, preserving that structure — merging
them into a single mesh would overflow the vertex cap. Nothing to configure: the
parts are found and split automatically. The output QC/model is named after the
weapon's `$modelname` (e.g. `v_bloodhunter.qc`), not the first part's studio.

The reference hands default to `storage/hands/reference_hands.smd`; the hand
bodygroup variants default to `storage/hands/{female,male}.smd`. Both can be
changed in the config (see `configs/example_retarget.toml`) or per-run with
`--reference` / `--hands NAME=PATH` (repeatable; `--hands blank` disables
bodygroups and merges the reference hands with the weapon into a single SMD).

## Options

| Flag | Meaning |
|---|---|
| `--weapon-dir DIR` | weapon directory (required) |
| `--category NAME` | destination bucket: output lands in `storage/retarget/{category}/{model}` (default `uncategorized`) |
| `--out DIR` | explicit output directory; overrides the `--category` location |
| `--force` | run the geometric retarget even when the hands are not ours (bypasses the compatibility gate) |
| `--anims GLOB` | animation selection; default: the QC's `$sequence` paths |
| `--reference SMD` | reference hands; default from config |
| `--hands NAME=PATH` | add/override a hand bodygroup variant (repeatable); `blank` disables |
| `--weapon-pv SMD` | override the weapon mesh |
| `--original-hands SMD` | override the contact ground-truth hand mesh |
| `--config TOML` | config file; omitted keys take defaults |
| `--sequences a,b` | run a subset of sequences |
| `--dry-run` | import + rig discovery + correspondence only; writes the bone map, no export |
| `--no-export` | retarget but skip skeleton unification/SMD export |
| `--blender PATH` | Blender executable (else `VQM_BLENDER`, `PATH`, then the macOS default) |
| `--jobs N` | reserved (workers currently run sequentially) |

## Hand variants (male, female, skins)

By default the retarget puts one hand on the weapon: our hand with
`storage/hands/male.bmp` (`hands.smd` + `hands.bmp`). It can put several, all
in the model's `hands` bodygroup:

```
valve-qc-merger retarget --weapon-dir … \
    --hand-variant male \
    --hand-variant female:storage/hands/textures/female/hunter.bmp
```

Each variant is a name and a skin of **our** hand: the same mesh, bones and
animation under another texture (`hands.smd`, `hands_female.smd`,
`hands_female2.smd`, … with their `.bmp`). The first is always `hands`. A name
alone takes its default skin (`male`: `storage/hands/male.bmp`, `female`:
`storage/hands/textures/female/classic.bmp`).

`storage/hands/textures/` holds the 64 skins of the *CSO Hands Texture Pack*
(GameBanana, GNU GPL): `male/` and `female/`, `tattoo_` with tattoos and
sleeves. Male and female skins alike are painted for our hand's UV layout,
so every one fits.

In Studio it is a project setting: **Project ▸ Settings ▸ Hands** (Add male
hand / Add female hand, a skin each). Every retarget of the project uses it;
changing it marks the swap-hands assets outdated, and the next build makes
them again. A merge-v with shared hands then offers all the variants as one
choice (the male / female `+2` of `pev_body`).

## Exit codes

| Code | Meaning |
|---|---|
| 0 | every sequence exported and the verification gate passed — or the hands were foreign, so the weapon was reported ("Hand conversion is currently not possible…") and skipped |
| 2 | a sequence failed, or the exported model failed the gate |
| 3 | input/rig-discovery/correspondence failure (bad paths, unmappable rig) |
| 4 | environment/assertion failure (Blender missing, §5 node-table gate, worker crash) |

## How it works (pipeline)

For a native-hand weapon (the default gate result) the size compensations in
step 4 are zero and the tip-solve is off — the reference hands already fit, so
the authored grip is reproduced with only the male/female mesh swap. The full
geometric path below runs on a size mismatch, i.e. under `--force`.

1. **Text gates before any Blender runs** — the weapon, original hands and all
   animations must share one node table; every hand variant must share the
   reference skeleton exactly (names, parents, rest transforms).
2. **Import & consolidate** (per sequence, in a fresh headless Blender) — the
   animation attaches to the weapon rig; the original hand mesh is rebound to
   it as the posed ground truth; hand variants are rebound to the reference rig.
3. **Rig discovery & correspondence** — arms, wrists, and finger chains are
   found geometrically (weights + structure; bone names are never required, but
   L/R names decide arm pairing when both rigs carry them). Thumbs are
   identified by abduction of real joint positions, cross-checked against the
   knuckle plane. Reversed-hierarchy rigs (forearm as a child of the hand,
   helper/bullet stubs under the wrist) are handled.
4. **Hand placement** — each wrist anchors at its source wrist, shifted back
   along the source grip's palm-forward axis by `hand_center_fraction` (default
   1.0 = fingertip alignment) of the measured hand-length difference. The
   default is calibrated against a ground-truth pair in the corpus:
   `v_g_deagle` is the author-converted version of `v_deagle`'s weapon (same
   gun, correct hands), and fingertip alignment reproduces its authored
   weapon-to-wrist placement to 0.001u along the palm axis (0.5 — centre
   alignment — recovered only half the shift). The command prints the measured
   hand scale and the offset it will apply before any sequence runs; the
   derived vector is recorded in the report (`hand_offset_auto`); an explicit
   `hand_offset` overrides it, and `hand_center_fraction = 0.5` restores the
   old centring behaviour.
5. **Pose transfer** — rotation retargeting through per-arm anatomical frames;
   fingers copy the original grip by direction transfer (each joint's segment
   is aimed exactly where the source finger's segment points — no IK, nothing
   to break). Only one bone per arm ever receives translation; the reference
   hands are never renamed, reparented, rescaled or reshaped.
6. **Weapon placement** — zero offset: the weapon stays exactly where its own
   animation puts it (attachments, dual-gun sync and screen framing preserved).
7. **Unify & export** — every gun subtree (one per weapon part) is appended
   under the correct wrist on the reference skeleton, the weapon animation is
   transferred verbatim, and the mesh/animation SMDs are exported and normalised
   to the compile-proven indented layout. Each weapon part exports its own mesh
   SMD on the shared unified skeleton, so a multi-part weapon stays split into
   separate submodels. Euler tracks are unwrapped in place for continuity. The
   regenerated QC emits one `$bodygroup "weapon"` per part and carries the
   source's `$texrendermode` lines so additive/masked effect meshes render right.
8. **Verification gate (12 checks)** — parses the emitted text and proves:
   node tables identical across every mesh and animation; reference bones,
   rest transforms and mesh geometry unchanged vs the input reference; hand
   translations frozen (bar the per-arm anchor); no NaN/Inf; rotation
   continuity (authored cuts in the source are recognised and excused);
   frame counts/indices match the source; every weapon bone's world pose equals
   the source's per frame; all referenced textures exist as ASCII-named,
   space-free 8-bit BMPs (spaces and missing `.bmp` extensions are fixed
   automatically, in both the SMD and the staged file).

## Measuring it: the round-trip benchmark

`tools/retarget_bench.py <corpus> --out <dir>` turns "looks better" into a
number. Every *native* view model in the corpus — one already wearing our
exact hands, the CSO 2009 set — is retargeted two ways and compared with the
original frame by frame:

- **identity**: native → ours directly. Nothing needs to change, so this is
  the engine's own floor (rig differences, finger-fit side effects).
- **round trip**: native → foreign hands → ours. The foreign hands are built
  from a donor weapon by `handswap/foreign.py` (default: the corpus'
  classic `v_deagle`, i.e. the old small Valve hands; a rig with a forearm
  only gets its upper arm synthesised on the forearm's line, no mesh on it).

The error is measured on the SKIN, so it needs no agreement between the two
rigs (they weight the same mesh differently): sampled vertices of our hand →
the nearest point of the native hand's surface, at three frames of every
sequence. `grip` is palm + fingers, `tips` the distal segments, `arm` the
rest — reported apart because the arm's direction follows the weapon by
design and is the same whatever the hand size. `tools/rescore_bench.py`
re-scores an existing work folder with the current metric.

**What the benchmark has decided so far (174 native weapons):**

| engine | round-trip grip | tips | identity grip |
|---|---|---|---|
| joint-based finger fit (before) | 0.095 u | 0.161 u | 0.071 u |
| finger fit on skin (distal centroid, then the finger's whole surface) | 0.069 u | 0.081 u | 0.060 u |
| + small abduction per joint (±10°) | 0.064 u | 0.066 u | 0.058 u |
| + weapon chains off the wrist no longer evict a finger | **0.063 u** | **0.063 u** | **0.054 u** |

Better on every weapon (no regression). The last row fixed 8 weapons whose
blade / pin / second gun hangs off a wrist like a sixth finger and used to
push the middle finger out (giantknife, dualkriss, the grenades). Tried and rejected on the numbers:
seating the palm from skin centroids (worse: centroids depend on each rig's
weights) and refining the palm by ICP onto the original palm skin (the
identity seat is already within 0.03 u; on foreign hands it turned the palm
5° and got worse). The error is nearly constant across sequences (median
spread 0.016 u): what remains is the static grip.

## Natural wrist and the grip offset

**Wrist.** A foreign animation's wrist bend was made for its own rig's hinge;
copied onto our mesh it overbends — the support hand's wrist peaks above the
arm (`---^--`). Measured on the native CSO weapons (the same mesh, posed by
CSO's animators), the forearm direction in the palm frame stays within
pitch −32…+22° / −46…+38° and yaw −29…+26° / −30…+51° (left / right, p2…p98,
relative to rest). Each frame the bend is pulled halfway toward the native
median and clamped to that range (`WRIST_NATIVE`, `WRIST_KEEP` in
`handswap/retarget.py`); only the forearm (elbow) moves — hand and grip stay.
On the example weapons the support-hand median went +35° → +14°.

**Grip offset.** `grip_offset` (dialog, `--grip-offset`, `grip_tuning.json`)
moves the chosen palm seat; it no longer takes part in the finger-pairing
search — applied before it, the old `v_deagle` tuning offset made the engine
pick the wrong thumb and cross every finger of that hand.

## Troubleshooting

- **"thumb signals disagree"** — the rig's finger geometry is ambiguous; check
  the named bones, or re-run with `--dry-run` and inspect the map in
  `report/<sequence>.json`.
- **Ambiguous/wrong left-right pairing** on rigs without L/R bone names — set
  `swap_arms = true` in the config.
- **Hands sit too far forward/back on the grip** — tune `hand_center_fraction`
  (0 = wrist-anchored, 1 = fingertip-aligned) or set an explicit `hand_offset`.
- **The elbow/shoulder appears to run along the barrel** — this is by design: the
  shoulder continues off-screen along the original forearm line, and the game
  camera crops it. On a long two-handed gun the near part of that line overlaps
  the weapon in a debug render, but it is not visible in game.
- **Texture errors** — the gate lists the missing/invalid file and where it
  searched; textures must be 8-bit indexed BMPs.
- **`verify FAIL` with outputs on disk** — deliberate: files are kept for
  inspection, the non-zero exit code is the failure signal.
