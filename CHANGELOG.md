# Changelog

All notable changes to valve-qc-merger and Valve QC Studio. Each release's
downloads (CLI, Studio, studiomdl for Windows, macOS and Linux) are on its
[GitHub release](https://github.com/MrCatOff/valve-qc-merger/releases).

## [Unreleased]

## [0.24.0] - 2026-12-07

### Merge-v
- **Hand skins are never packed into an atlas**: halved into a 256 tile, the
  dark outline painted round each UV island blended across the seams and left
  a dark line down every finger (worst on light female skins). The one or two
  hand skins of a merge stay whole at 512; everything else packs as before.

### Retarget
- **Several hands on every weapon** (Project ▸ Settings ▸ Hands, `retarget
  --hand-variant name[:skin.bmp]`): our hand in more than one skin — e.g. male
  and female — all in the model's `hands` bodygroup, the same mesh, bones and
  animation; a merge-v with shared hands offers them as one choice. The 64
  skins of the *CSO Hands Texture Pack* (GameBanana, GNU GPL) are in
  `storage/hands/textures/`, male and female, every one painted for our
  hand's UV layout. Changing the hands marks the swap-hands assets outdated;
  any build re-makes outdated swap-hands assets before it takes them (not only
  builds that retarget).
- Hand skins are edge-padded as the retarget copies them (their islands grown
  into the background): the female skins of the pack, painted a little
  tighter than our hand's UV layout, showed black seams.
- The merge-v manifest gives every weapon's body with each shared hand:
  `pev_body_male`, `pev_body_female`, … (named as in Settings ▸ Hands; a CSO
  model's own pair by its mesh names) next to `pev_body` (the first hand).
- **Shoulders stay off screen**: the shoulder half of the upper arm never
  shows, and while the original hand is still below the screen our forearm
  shows no more than the original's (v_ak47's draw: our support arm came in by
  the eye before the original's). Retargeted assets are redone on the next
  build.

### Merges
- **Max model size (MB)** for merge-players, merge-v, merge-p and merge-props
  builds (`--max-model-mb`): the merge splits into models of at most that size
  (estimated; the compile warns when one comes out bigger). Empty: under 16 MB
  as before. 38 player skins of 14.9 MB at 10 MB: two models, 9.7 + 6.3 MB.

### Players
- **For zombie mod** (merge-players, `--zombie-mod`): our arctic set of 111
  with the zombie-mod sets in the slots the game never plays — hammer, m134
  (83–92) and at4 (93–98) where the shields were; chainsaw (65–68: its
  46-frame swing as its shoot) and katana (69–72) where the second
  dualpistols was; skullaxe in longjump (7), the donor's placeholders (54–55)
  and ref_reload_c4 (64). Nothing is appended: the CS client lays the gait on
  the legs and turns the torso with the 9 blends for sequences 0–100 only, so
  anything past 100 played with frozen legs and head (deaths stay at
  101–110). A female and a male set, the same names in their own versions
  (CSO animates women apart), each group getting the one of its skeleton;
  rebased to each group's proportions, feet on our arctic's ground (CSO saves
  some sequences with the origin at the feet); shipped gzipped in
  `storage/players_zombie` (3.4 MB). `tools/save_player_anims.py
  tools/player_anims/male.json` (and `female.json`) rebuilds a set from its
  recipe.
- The zombie-mod sets hold their head as CS does: CSO's heads stood upright
  or raised (20–30° prouder than CS's in the aim). Each set, posture and
  blend gets one turn of the head (in the neck's space) that makes its aim
  look like our arctic's mean head, on every frame of the set — the motion
  stays; the neck is left alone (the clavicles hang on it). A recipe's
  `"align_head": true` (`tools/save_player_anims.py`).
- Every part of a merge-players group takes the bone lengths of the group's
  first model (each part took its own first before: the women's toes differed
  by 2.5 units between parts).
- **Fit Valve's delta.lst (pev_body ≤ 255)** for merge-players
  (`--valve-body`): the models split so every skin's pev_body stays 0–255,
  the 8 bits Valve's delta.lst gives players — no wider delta.lst needed on
  the server. (38 skins with two-part bodies spanned up to 574 in one model.)
- merge-players takes a model's bone lengths from its own animations (what
  the engine draws it with), not from its mesh's bind: twtrclass (legs bound
  at 9 units, animated at 16.6) and the allstar pair no longer split off into
  groups of their own, and twtrclass's run no longer breaks its legs.
- **Readable model names** like merge-v's: one group → the output name alone
  (`sp_woman.mdl`, not `players_3_4_4_4_2_3_16_17_3_10_3_10.mdl`); several
  groups → `<name>_<group>`, a size group by its number; split parts `_p1`,
  `_p2`. An unnamed project build takes its category's name.
- merge-players with the donor's own body (Include base) failed with a TypeError
  (the base skin lacked its proportions).

### Studio
- **Project ▸ Player previews**: every player model (of a category) in a pose
  taken from another model's sequence — a CSO shop model's
  `shop_Default_Upper`, say (a `.mdl` is read by the in-app decompiler) —
  from the front (a turn of your choice) on a transparent background: a PNG
  per model named like it, `sheet.png` and an HTML page for a MOTD. Each
  bone is turned from its bind as the pose turns it (the twist), then aimed
  at its main child as in the pose, so rigs with other bone axes or binds
  (A- / T-pose) take it alike, each with its own proportions (no raised
  shoulders, no arm through a leg).
- Shipped poses (`storage/poses`, from the CSO shop models: shop default,
  carbine, machine gun, sniper… female and male): **Auto** puts the female
  pose on women and the male one on men — by the nearest skeleton (a woman
  in a men's category still gets the female pose), else the category or the
  name — no model to pick. `tools/save_poses.py MODEL --sex female|male`
  adds more. Posed models are seen along the model axis, as a shop shows
  them (a bind turned 30°, twctclass, no longer shows side on), with the bone
  lengths their animations have (twtrclass's legs).
- Hands and fingers keep the model's own (straight) hand on the forearm — the
  poses' did not fit other rigs (the female wrist bent 90°, the male mitten
  fingers curled two of five); faces of no area no longer set the frame (a
  part collapsed to a point left buffclass19s4tr floating).
- The preview unites the skeletons of a model's meshes by bone name, as
  studiomdl does: a merge-players output without the donor's body failed
  to preview ("'Bip01 L Finger1' is not in list").
- The first-person preview clips like the game (near plane 4 units): what the
  engine does not draw by the eye, the preview does not either.

### Merges
- merge-v counts a part's textures as packed into atlases when texture packing
  is on: 29 stock weapons (134 textures, 40 once packed) now merge into one
  model instead of two.

## [0.23.0] - 2026-11-26

### Maps
- **`valve-qc-merger map check MAP… [--game DIR] [--json OUT]`**: what would
  break a compiled map (BSP v30) on a server, with the operation that cures
  each issue. Critical: models / sprites in no folder, models not version 10,
  WADs or textures not found, lit faces past 256 texels ("Bad surface
  extents"), geometry past ±4096, too few spawns for a full server. Warnings:
  spawns under the profile's count (`zp`: 48 a team) or in a wall (hull 1),
  classes CS 1.6 drops (`particle_emitter`), sounds not found, names only a
  case-insensitive file system finds, textures over 256, model / sound slots
  near 512 with ReGameDLL's own. Rules and profiles from a JSON file
  (`configs/mapkit.json`). Exit code 0 / 1 / 2 / 3.
- **`map fix MAP [--spawns 48] [--markers zp_supply:24] [--ent] [--out DIR]`**:
  fixes without recompiling (the CRC stays): CSO classes removed (brush ones
  kept as `func_wall`), entities with missing models removed or the files
  copied from `--source`, names put in the disk's case, stuck spawns moved,
  spawns generated up to the count a team (reachable on foot, through water
  and up ladders; apart; facing open space; the same every run), plugin
  markers, the WAD list tidied, `.res` written; the BSP (with a `.bak`) or a
  ReHLDS `.ent`. All 8 maps of the CSO ZM pack: 48 + 48 spawns, no critical
  issue, CRC unchanged.
- **`map textures MAP list | replace NAME IMAGE | embed | extract OUT.wad
  [--strip] | prune-wads`** and **`map shared-wad MAPS --out pack.wad`**:
  texture replacement at the texture's own size (PNG / TGA / BMP read
  without Pillow; `{` textures keep see-through), embedded or in a copy of
  its WAD; embedding from the map's WADs, extraction to a WAD; one WAD for a
  pack with duplicates kept once and name conflicts reported. Changes the
  CRC → the map is saved as `<map>_sp`; every other lump checked byte for
  byte after writing.
- **`map props MAPS [--shared NAME] [--gc]`**: a map's prop models
  (`cycler_sprite`, `env_sprite`) merged with merge-props into one model,
  compiled, each checked against its original (first frame within 0.05
  units), named `models/<map>/<name>_<hash8>.mdl` so clients re-download a
  changed set; entities get `model` / `body` / `sequence`, the CRC stays. The
  CSO ZM pack: 16 → 1, 14 → 1, 7 → 1, 20 → 2 model slots.
- **`map import MAPNAMES --source DIR --out GAME_DIR [--game DIR]`**: a map
  with everything it needs from unpacked CSO / Nexon folders (WADs found
  anywhere, sky, detail and overview files, models with their companions and
  event sounds, sprites, sounds); files the base game has are skipped (or
  renamed `_cso` when different), names lower-cased with the entities, v9
  models made v10, sounds converted to 16-bit mono PCM; `import.json`; the
  source listing cached in the user's cache folder.
- **`map build MAPS --profile zp [--source DIR] [--out GAME_DIR]`**: import →
  check → fix → props → `.res` → check for every map, JSON report with each
  step. The CSO ZM pack into an empty `cstrike`: all 8 maps without a
  critical issue in 18 s.
- **External tools** (`map tools`, `map decompile`, `map compile`, `map edit`,
  `map shrink`): VHLT / SDHLT compilers, bspguy, a BSP -> MAP decompiler and
  TrenchBroom found in `map-tools.json`, `VQM_<TOOL>` or `PATH` (`.exe`
  through Wine on macOS / Linux), run on copies with their errors reported;
  compiled maps checked and installed under a new name; big textures shrunk
  by decompiling, rescaling them in the `.map` and recompiling.
- **`map preview MAP --out plan.png`**: the map from above in its textures'
  colours, shaded by height, with the spawns and where they face.
- **Map Workshop** (Project ▸ Map Workshop…, Ctrl+Shift+M): open maps or
  import them from CSO folders; Overview with one-click fixes, a Plan from
  above where spawns are dragged, added, turned and removed, a textured 3D
  view with W A S D flight, Entities, Textures (drop a picture to replace),
  Props, Build; every change goes into an undoable plan that says whether the
  CRC is kept and which name Apply writes. Server ▸ Maps opens a map in it.
- **Walk a map** (Map Workshop ▸ 3D ▸ Walk from spawn): appear at a spawn as a
  player and run around — mouse look, W A S D, jump, crouch, noclip — with the
  engine's movement cut down (hull traces, 18-unit steps, 45-unit jumps,
  sliding along walls), told where a player gets stuck; the 3D view draws
  faces as bright as their lightmaps and the models entities show.
- Props: look-alikes (same geometry, other textures) become skins of one
  model, `props_groups.json` groups, `--compare` (a set a map vs one for all),
  the original models no map needs any more listed.
- Textures: area and prefixes in `list`, animated textures replaced frame by
  frame (`name_0.png` …), replacements of one WAD in one copy, before / after
  in the workshop.
- Import: names `[a-z0-9_]`, `<model>T.mdl` with the engine's capital T, WADs
  and skies the base game has otherwise renamed `_cso`, `--shrink-sky`, model
  size and skin checks.
- `map preview --issues`, `map fix --preview`, `map bspguy` (the commands your
  bspguy lists), `map extents` (recompile with `-subdivide`); the workshop got
  progress and Cancel, issue → plan, Server ▸ Entities ▸ Open in Map Workshop.
- New `mapkit` package (no Qt): BSP v30 read / write lump by lump (an
  unchanged map writes back byte for byte, a resized lump moves the ones
  after it), the engine's map CRC, faces, surface extents, hull 0-3 point
  contents, hull traces as the engine's. Server ▸ Maps / Budget read maps
  through it.

### Retarget
- **Hands on the right sides.** A pair of hands without left / right in its
  names is now sided by position (the left hand is the one farther along +x,
  as on every model whose hands are named), not by the palm's shape, which
  swapped the hands of `v_ddeagle`, `v_elite` and `v_sg550`. A five-finger
  hand's thumb is the finger off the knuckle line (`v_ddeagle`'s right hand
  had taken its pinky for the thumb).
- The fingers now fit to both hands' skin: a model with separate `rhand` and
  `lhand` meshes fitted the second hand by its fingertips only.
- **New grip options** (Studio ▸ Retarget ▸ Options, all off by default):
  *Keep hands out of the weapon* (`--weapon-aware`: the palm moves clear of
  the weapon, the fingers fit against its surface, never deeper than the
  original hands sat), *Seat the palm by contact* (`--contact-seat`: our hand
  touches the weapon where the original did — for a pistol that looks glued
  to the palm with the fingers off the grip; best on pistols), *Natural
  finger bend* (`--coupled-curl`: the last joint follows the middle one), and
  under Advanced *Fit to the first hand mesh only* (`--one-fit-mesh`, the old
  fit). Retargeted assets are redone on the next build.

## [0.22.0] - 2026-11-08

### Textures
- **Exact texel UVs.** studiomdl reads an SMD UV as `int(u * (width - 1))`;
  the decompiler wrote `s / width`, so every texel but the first came back one
  short and UV islands slid onto the texture's black background — the dark
  seams on hands (Valve's v_knife: 938 of 1224 finger vertices on another
  texel). The decompiler now writes the texel's middle on studiomdl's scale:
  all 31 Valve view models round-trip to the very same texels.
- Our CSO hands asset (every retarget's hands) and storage's hand and player
  SMDs were a texel off too: rewritten.
- Older projects are fixed when opened (project format 3), and imported
  decompiled folders on import, when their UVs name whole texels (another
  tool's artist UVs are left alone).
- The viewport and renders sample textures on the texels the game draws (no
  specks at UV seams the compiled model does not have).

### Retarget
- An arm the original keeps out of view stays out of view: v_c4's draw rises
  from below the screen, and our forearm and upper arm were already up in it.
  The retarget check counts arms in view while the original's are not
  (73 nexon models: 164 → 39 frames; v_c4: 5 → 0).
- Retarget revision 7: swap-hands results are re-made by the next build.

### Projects and builds
- **Server folder** (Project ▸ Settings): every build puts its models in
  `models/<folder>/` and the sounds it ships in `sound/<folder>/…` (sound
  events rewritten when staged); the game's own sounds stay where they are,
  player models stay in `models/player/`.
- **One skin count per weapon**: a staged p_ / w_ model gets as many skin
  rows as its v_ (and its w_ / p_ sibling) — the sibling's real variants over
  the same textures first (w_dragonsword gets p_dragonsword's second skin),
  then its first row again — so every `<model>_skin<k>` exists in the v_, p_
  and w_ manifests.
- A build's server files no longer ship the sounds the game install has (the
  server package already did not).

### Studio
- **Asset ▸ Sounds of this model…**: every sound the weapon's events play
  (sequences, frames) with a picker over the library and the game's sounds,
  play before and after, import a WAV; saving replaces the sound in every
  sequence (Undo restores). No QC editing.
- The sequence dialog's sound events use the same picker; *Add a sound at
  frame N* adds one on the frame the viewport shows.

## [0.21.0] - 2026-10-12

- **Game install** (Project ▸ Settings, read only): a clean game's sounds
  (`cstrike/sound` and Half-Life's `valve/sound`) take part in Find similar
  sounds, a game sound kept first; the server package precaches but never
  ships them and warns about a sound of yours under a game sound's name.
  `valve-qc-merger project sounds PROJECT --game-install … [--similar] [--share]`.
- Find similar sounds about 5x faster, with progress.
- merge-zhands: body 2 draws nothing (as merge-v in 0.20.0). **pev_body
  values change** — rebuild and take them from models.ini.

## [0.20.0] - 2026-10-12

- merge-v: body 2 draws nothing — CS's client draws view model body 2 by
  itself (fire events, the post-prediction fix-up, `cl_lw 1`); the low-order
  group keeps a second blank at index 2. **pev_body values change**; shared
  hands `pev_body = (weapon + 1) × 4 + 1`, second hands `+2`.
- `vqm_resources.inc` number tables wrapped (amxxpc refused long lines).
- Release builds are attached to the GitHub release.

## [0.19.0] - 2026-10-12

- merge-zhands: **one frog for all** — every zombie's grenade animation is
  redrawn for one frog of one size (mirrored frogs included);
  `--own-grenades` keeps a frog per rig.
- merge-zhands: **grenade skins** (`--grenade-skin BMP`) as extra grenade
  entries; models.ini gives `pev_body_<skin>`.

## [0.18.0] - 2026-10-12

- **Retarget check**: every swap-hands result is checked against its original
  frame by frame (weapon moved, arms jumping, hands off the grip, shoulder in
  view); Asset ▸ Check retargets, Compare with original…, `project audit`.
- Retarget: weapon parts on old arm bones stay put; arms turn no faster than
  the original's; Valve's v_famas / v_knife / v_shield_r handled. Revision 5.
- merge-zhands: one grenade entry per grenade rig.
- CI: releases built only after the full 3-OS test suite.

## [0.17.0] - 2026-10-11

- Retarget: shoulders stay off screen (the upper arm bends at the elbow, at
  most 60°, until the shoulder leaves a widescreen view).
- Swap-hands assets record their retarget revision; builds re-make older ones.

## [0.16.0] - 2026-10-11

- **Workers** (Settings ▸ Workers): retarget, import, normalise and compile
  run in parallel processes; a 540-model server imports in ~1 min.
- Import: categories from source folders, packs told by content, sound event
  paths normalised.
- Retarget: hand sides by the hand's own shape; worn weapons not swapped;
  results over 127 bones not used.
- merge-zhands split in minutes with progress; many merge fixes; big projects
  open in seconds.

## [0.15.0] - 2026-10-10

- **studiomdl with 1024 submodels** and a 16 MB output check, for Windows,
  macOS and Linux; builds read the compiler's limit.
- pev_body limits from the server (`delta.lst`); parts close under 16 MB.
- View models: every bodygroup leads with a blank (body 0 draws nothing).
- merge-players conformed to the donor skeleton; merge-zhands rigs pooled.

## [0.14.0] - 2026-10-10

- Import a whole server: portable names, placeholders for missing textures.
- **merge-props** for effects, projectiles and props.
- Packs unpacked by content; "hands are the model" view models go to a
  no-hands part; zombie claws with a shared grenade.

## [0.13.0] - 2026-10-08

- Server files per build (`builds/<name>/cstrike/`), Deploy copies them.
- QC preflight before studiomdl; `valve-qc-merger project …` command line;
  incremental compile.
- ReAPI weapon plugin `vqm_weapons.sma` in the server package.

## [0.12.0] - 2026-10-07

- Heavy jobs run in their own process; viewport fixes for Windows / NVIDIA;
  Help ▸ Graphics report.

## [0.11.0] - 2026-10-06

- Project ▸ **Find similar sounds** (identical, same sound saved another
  way, similar) with sharing by aliases.
- One skin name across v_ / p_ / w_ manifests (`<model>_skin<k>`).

## [0.10.0] - 2026-10-06

- Builds ship every model (rejected ones on their own); sounds others hear go
  through `precache_sound`; Budget with measured ReGameDLL counts; levelled
  weapon previews.

## [0.9.0] - 2026-10-05

- Budget: as imported vs after merge, ReGameDLL's real precache; smoother
  imports; retargets saved as `<name>_hands` assets.

## [0.8.0] - 2026-10-05

- Server tools: Maps, Download, Logs; package updates without client
  conflicts (versioned names, `update/`).

## [0.7.0] - 2026-10-04

- Server tools: Unprecache, Config, Entities, FastDL; weapon previews; sprays
  and WAD browser; ReChecker rules.

## [0.6.0] - 2026-10-04

- Server budget and doctor, sound library and fixes, server package, sprites
  and weapon HUDs.

## [0.5.0] - 2026-10-04

- Redesigned Studio (dark theme, toolbar, viewport, first person as in the
  game, inspector, readable forms); merge fixes.

## [0.4.0] - 2026-10-03

- Zombie grenades (`zhands-grenade`); retarget quality measured on 174
  native weapons.

## [0.3.0] - 2026-10-03

- Valve QC Studio; pure-Python retarget engine; merge-players and
  merge-zhands; merge-v shared hands; commands renamed merge-v / merge-p /
  merge-w.

## [0.2.0] - 2026-08-02

- Blender retargeting pipeline; GoldSrc model decompiler; QC parser for both
  dialects.

## [0.1.0] - 2026-08-01

- First release: merge-view, merge-player, merge-world, retarget.

[0.22.0]: https://github.com/MrCatOff/valve-qc-merger/releases/tag/v0.22.0
[0.21.0]: https://github.com/MrCatOff/valve-qc-merger/releases/tag/v0.21.0
[0.20.0]: https://github.com/MrCatOff/valve-qc-merger/releases/tag/v0.20.0
[0.19.0]: https://github.com/MrCatOff/valve-qc-merger/releases/tag/v0.19.0
[0.18.0]: https://github.com/MrCatOff/valve-qc-merger/releases/tag/v0.18.0
[0.17.0]: https://github.com/MrCatOff/valve-qc-merger/releases/tag/v0.17.0
[0.16.0]: https://github.com/MrCatOff/valve-qc-merger/releases/tag/v0.16.0
[0.15.0]: https://github.com/MrCatOff/valve-qc-merger/releases/tag/v0.15.0
[0.14.0]: https://github.com/MrCatOff/valve-qc-merger/releases/tag/v0.14.0
[0.13.0]: https://github.com/MrCatOff/valve-qc-merger/releases/tag/v0.13.0
[0.12.0]: https://github.com/MrCatOff/valve-qc-merger/releases/tag/v0.12.0
[0.11.0]: https://github.com/MrCatOff/valve-qc-merger/releases/tag/v0.11.0
[0.10.0]: https://github.com/MrCatOff/valve-qc-merger/releases/tag/v0.10.0
[0.9.0]: https://github.com/MrCatOff/valve-qc-merger/releases/tag/v0.9.0
[0.8.0]: https://github.com/MrCatOff/valve-qc-merger/releases/tag/v0.8.0
[0.7.0]: https://github.com/MrCatOff/valve-qc-merger/releases/tag/v0.7.0
[0.6.0]: https://github.com/MrCatOff/valve-qc-merger/releases/tag/v0.6.0
[0.5.0]: https://github.com/MrCatOff/valve-qc-merger/releases/tag/v0.5.0
[0.4.0]: https://github.com/MrCatOff/valve-qc-merger/releases/tag/v0.4.0
[0.3.0]: https://github.com/MrCatOff/valve-qc-merger/releases/tag/v0.3.0
[0.2.0]: https://github.com/MrCatOff/valve-qc-merger/releases/tag/v0.2.0
[0.1.0]: https://github.com/MrCatOff/valve-qc-merger/releases/tag/v0.1.0
