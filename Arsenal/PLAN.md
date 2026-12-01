# STALKER 2 Arsenal Development Plan

Updated: 2026-12-01. Add-on release: **1.1.0**.

## Goal and scope

One Blender 5.2.2+ add-on for importing a ZoneKit weapon, editing its model,
animations and game settings, and exporting a package-ready mod with minimal
manual configuration.

This checkout contains the add-on, required resources, tests and documentation,
not a playable weapon mod. Weapon projects, extracted assets, generated game
exports and packaged mods belong outside it. Named weapons below are external
test cases, not bundled dependencies.

This plan tracks current behaviour, unresolved work and durable decisions.
Superseded diagnoses, repeated test transcripts and completed implementation
checklists have been removed. See the [user guide](doc/arsenal.md) for instructions
and the focused regressions for reproducible technical evidence.

## Current workflow

1. **Set Up:** select one of 38 standard firearm templates, enter the weapon/mod
   names and working folder, generate the setup script and run it in ZoneKit.
   Setup exports the donor library and creates private, renamed mod copies.
2. **Import Weapon:** import meshes, textures, sockets and matching animation
   pairs; build the Rigify rig and inventory render scene.
3. **Retarget:** bake the imported actions onto character, weapon and camera
   controls. Edit the model and actions.
4. **Create Your Custom Weapon:** configure stats, magazines, attachments,
   upgrades, images and trader/NPC distribution. Use **Replace Base Weapon** only
   when intentionally patching the selected vanilla item.
5. **Export All:** validate before writing, export assets and CFGs, and generate
   a fresh self-contained ZoneKit importer. Unchanged animation FBXs and
   unchanged CFG/localisation text use their respective caches.
6. Run that importer in ZoneKit, resolve warnings, then **Package Mod**.
7. Run the generated **Arsenal/prepare_release.py** from ZoneKit's Python bar or
   Blender's Text Editor. Install/distribute its verified release copy and test
   in game. No CMD launcher or manual dependency editing is required.

Generated scripts embed source. Updating/reloading the add-on does not update
previously exported scripts: regenerate them before testing fixes.

## Release 1.1.0

### Implemented

- **Explicit vanilla replacement:** patch the selected standard item SID while
  using mod-qualified assets, attachment/upgrade SIDs and CFGs. Retain the
  original weapon's translated name/description and spawning/distribution.
  Custom attachment stock remains available. Do not edit shared game assets.
- **Attachment/upgrade editor:** Attachments / Upgrades / Economy tabs,
  progressive disclosure, readable searchable lists, thumbnails, reordering and
  Advanced Editing. The five-step New Attachment wizard links technician
  upgrades; fitted defaults finish after mesh/socket selection. New Upgrade
  creates a meshless node. Installation nodes are edited with their attachments.
- **Stable relationships:** checkbox pickers for installation, replacement and
  upgrade links; uniquely matching old local SIDs survive project/mod renames.
  Duplicate installations and unlinked upgrades remain visible for explicit
  reassignment/removal. Missing, ambiguous and wrong-kind references fail.
- **Technician registration:** compose donor-matched custom upgrade availability
  across all weapons in a mod, preserving native entries and requirements.
  Enable used native weapon-part sections without moving their donor layout.
- **Structural PP parts:** Stock, Barrel and Handguard use verified framework
  families and permanent technician bindings. Integral Silencer requires an
  actual silencer donor; Use Silencer Behaviour explicitly repairs an incorrectly
  classified custom barrel without moving its mesh.
- **PP inspect:** a rig action named `inspect` exports a player/weapon pair using
  idle donor skeletons. The importer creates clean, owned montages at the
  framework's canonical paths and rebuilds only its own targets on re-import.
  PP Weapon Framework handles input/interruptions; no duplicate handler or
  AnimCollection binding is added.
- **Editor/cook versus release dependency handling:** preflight the installed PP
  source plugin and keep its dependency enabled for cooking. Prepare Release
  changes only the descriptor in a separate package copy, verifies extracted
  payload hashes and preserves original packages/editor settings.
- **World assembly:** sample the first retargeted idle frame in weapon-root space,
  with explicit world representations and full attachment mounts. Preserve
  first-person socket-local geometry and authored rig/rest data.
- **Inventory layers:** keep replaceable default parts separate from the body;
  rendering a weapon creates missing default layers without replacing existing
  artwork. Referenced default magazines opt into weapon-specific layers.
  Selected images are independent packed copies. Weapon canvases follow bundled
  templates; standalone canvases follow attachment grids.
- **Donor/import fixes:** AREV numbered idle/action names and separate stock/
  handguard geometry; GP37/FORA aliases; exact donor-scoped attachment discovery;
  configured magazine bones; iron sights, pump and distinct laser sockets.
  Character-only canted clips compose the idle weapon under the animated player
  carrier; existing baked actions require deliberate regeneration.
- **Export reliability:** CFG/SID, graph, image and socket preflight before
  animation writes; failure prevents a fresh importer. Existing exported textures
  and generated materials are refreshed. Removed the redundant Animation Tools
  panel while retaining the underlying operators.

### Evidence and acceptance boundaries

- Historical UDP custom-pistol round trips are gameplay-confirmed, including
  edited reloads, firing, aim transitions, crouch lean and normal/extended mags.
- The user has also packaged/tested TRS-301 in game and confirmed the reload arm
  flash fix, standard-tree upgrades, stock and composed icons. Individual scope,
  world-placement and texture changes still need their own retests.
- The prepared Viper release starts without crashes and custom technician
  installation works. This does **not** close the missing-node, replacement
  visibility or default-layer reports below.
- The actual saved Viper `inspect` action (frames 1-132) baked both FBXs in a
  disposable Blender 5.3 run without saving the project or changing normal exports.
  Native ZoneKit tests passed clean montage creation, changed-duration rebuilds,
  repeated re-import, package load/reload, reference/skeleton/slot/length/notify
  readback and staging-asset cleanup. The disposable mod was removed.
  Fresh-process inspect verification is supported but was not run.
- The native inspect regression reached `INSPECT_NATIVE_TEST_PASSED`; commandlet
  exit 1 also contained existing Cloud-DDC Host and DLC1 asset-domain startup
  errors. Do not equate that exit status with a clean editor startup or with a
  failed Python assertion.
- Native collection alias persistence and socket/reference writers have separate
  disposable tests. A correct standalone sequence, Blender alignment check or
  Python readback does not establish runtime additive/component composition.

See [developer validation](doc/arsenal.md#developer-validation) for commands and
external-fixture requirements. Retail inspect playback and combat interruptions
remain pending.

### Release validation (2026-12-01)

- 251 plain-Python build/setup/import/notification/distribution/socket/release
  tests passed, including disposable native UnrealPak round trips.
- Nine Blender 5.2.2 suites ran 238 tests: 235 passed and three optional external
  donor-fixture cases were skipped. Coverage includes registration, CFG/upgrades,
  import/retarget, IK export, static meshes, socket markers and actual image renders.
- The 56-entry installable ZIP matches current source/resources and its SHA-256
  checksum. It installed into an isolated Blender profile, enabled/disabled twice,
  and opened both bundled Blender libraries successfully.
- Git LFS integrity, changed-file whitespace and local documentation link/anchor
  checks passed. These checks do not replace the gameplay acceptance listed below.

## Active work and acceptance

### Viper upgrades and replacement visibility

Latest report: at Diode in Slag Heap, only Short Barrel and Folding Stock were
offered. Buttcap, Solid Stock/Full Stock and SD Barrel were missing. Installed
replacements did not hide standard first-person parts; the technician image
retained the standard handguard silhouette.

Already implemented, awaiting a fresh packaged retest:

- Preserve original weapon text in replacement mode.
- Generate missing default inventory/upgrade layers, including the default mag.
- Enable used technician sections, including donor-disabled Viper Handguard.
- Emit native reverse `HideOnAttachPrototypeIDInstalled` relationships for all
  selected mod-owned replacement targets.

Still unresolved:

- Why the remaining technician choices are absent.
- Why first-person old parts remain visible and the handguard image persists.
- Default/upgrade component spawning in world view and full integral-suppressor
  sound, VFX and loudness behaviour.

Exported technician bindings and hide lists exist; the source-body check found
no complete duplicated default parts. Neither absent registrations nor duplicate
body geometry is an established remaining cause. Do not guess node positions or
pad native arrays without runtime evidence.

Next acceptance: reload, regenerate both weapon image families (refresh existing
component layers separately), save, Export All, run the fresh importer, package
and Prepare Release. Test a fresh vanilla weapon instance in a disposable save.
Keep old installed-upgrade/save compatibility as a separate check.

### PP inspect

Test the freshly imported/packaged Viper with the framework enabled: correct
hands/weapon motion and duration, configured input, entry/exit blending, and
aim/fire/reload/sprint cancellation. Framework variant lookup falls back to the
plain montage names. Successful generation is not gameplay acceptance.

### Known non-pistol import issues

- **Dnipro idle end frames:** exported FBXs already contain the reported wobble;
  native frame-interval/end-sample handling needs investigation. Do not flatten
  donor motion automatically. `twin_clip_shift_pose` remains imported/exported;
  its precise runtime use is unverified.
- **One-sided rifle clips:** verify hands/weapon composition for
  `Attach-RuColimScope02_01`, `reload_renewal_GrenLauncher`,
  `reload_renewal_tactical_GrenLauncher`, `shoot_aim_colim_scope_end`,
  `mag_paired_detach_shift`, `ReloadRenewal_GL`, `ReloadRenewal_tactical_GL`,
  `shoot_GrenLauncher` and `shoot_GrenLauncher_end`.
- **Canted aim:** fresh AK74 imports/retargets and subframe FBX round trips match
  composed donors. No independent wrist-axis inversion was reproduced. Review
  regenerated enter/held/exit clips visually and in game before closing the
  wrist report; old baked actions are not repaired on reload.
- **Control shapes:** donor-family filtering is implemented; additional rifle/
  sniper shapes require artist-supplied library assets.
- **Sights/pump/accessories:** synthetic and real Dnipro/GP37 placement checks
  match native reference frames. Freshly included sights/pump, shotgun transition
  pairing and other donors still need visual/gameplay checks.
- **Underbarrel placement is paused at the user's request.** M203 parked-round
  removal is already implemented. Reference-pose AREV/M203/buck-launcher checks
  did not justify another offset. Resume only after the user reassesses and
  supplies the affected project/action/frame; do not apply speculative offsets.

### Other outstanding acceptance

- TRS-301 dropped silencer/scope mounts and refreshed textures after a fresh
  importer; custom scope eye sockets, reticle virtual streaming/colour, and
  clean Fits lists with inherited scalar-array padding.
- Custom scope donor price/weight defaults (reported 2500/0.1 versus 3700/0.3).
- APB automatic-pistol sound selection on the relevant custom pistol; camera
  recoil tuning is separate from missing aimed-fire recovery keys.
- Inventory canvas/grid differences on wider SMG/sniper templates; default/
  replacement composition for each donor, PDA art and upgrade-module close-ups.
- Fresh NPC spawns and trader refreshes across ranks/difficulties for composed
  multi-weapon distribution; other languages and named/quest NPC overrides are
  not established by English/generic-loadout testing.
- Interactive editor progress/completion dialogs, sidebar layout and the
  broader 38-donor animation/gameplay matrix. Native full-detail skeletal FBX
  export remains an editor workflow; headless crashes are not donor corruption.

## Roadmap

1. **Close Viper gameplay blockers** using the next packaged report. Keep inspect,
   technician availability, numerical effects, component hiding and icon
   composition as separate acceptance checks.
2. **Finish donor-specific regressions** from the open list above. Improve export
   summaries so total/fresh/unchanged/skipped actions and output file counts
   cannot be mistaken for a fixed two-files-per-action rule.
3. **Animation Variant System:** evaluate the
   [new workflow brief](../New%20Animation%20Workflow%20Redesign%20Brief.md).
   This is a proposal, not a released feature. Prove real action relationships
   before deriving pose offsets, transition windows or tactical segment removals.
   Preserve authored actions and exact donor output names; settle transform
   spaces, collision precedence, retimed notify/section behaviour and cache
   dependencies before implementing export-only generation.
4. **True additive upgrade-tree extension:** append donor nodes without requiring
   a full private seeded tree. Today's Edit / Extend workflow edits that seeded
   tree; it is not an append-only backend. Retain the artist-facing
   [attachment/upgrade design principles](../Upgrades%20UI%20Redesign%20Brief.md).
5. **Broader PP ecosystem:** verify pistol-grip/canted families and
   PP_Optical_Sights PiP/dual-render material/socket contracts before adding them.
   Internal has no verified generic PP family. Broader custom-scope compatibility
   needs animation aliases and per-weapon eye sockets, not just a Fits list.
6. **Incremental asset export:** animation and CFG/localisation caches exist.
   Extend to textures/meshes only with complete invalidation and file checks;
   preserve reliable output over faster but stale exports.
7. **Native magazine/reload mechanics (future, no UE4SS):** optional advanced
   flags currently record intent only. Individual magazine counts/ammo subtypes,
   chambered `+1`, inventory rig slots/top-off, tactical/emergency reload input,
   ammo-check HUD, marker-to-notify export and visible-round sockets/notifies
   need verified native Blueprint/CFG contracts and safe mod-owned writers.
   Do not present speculative PKP socket/visibility behaviour as implemented.
   PP inspect is implemented independently of these flags.

## Decisions and invariants

Historical decision IDs are retained where useful to explain existing code.

| ID | Current rule |
|---|---|
| D1 | Minimum Blender 5.2.2; support newer releases without rewriting saved user projects automatically. |
| D3 | Never consolidate, delete, redirect or save shared `/Game` assets. Use mod-owned copies and disposable fixtures. |
| D4-D7 | Preserve existing donor montage slots, sections, timing and notifies through verified name-table reference patching. Do not rebuild those montages with a factory. A **new clean inspect montage** is an explicit exception: native factory creation plus canonical path/player-slot patching and readback are verified. Unsupported package layouts fail/report rather than corrupting assets; reference backups remain outside Content. |
| D8 | New native writes require approved disposable mod-owned assets. Use the actual ZoneKit executable, allow its long startup, inspect Python success and startup errors separately, and never test destructive writes on a real mod. |
| D9 | Magazine variants retain native role/bone bindings; use the configured default/increased/twin/drum mapping rather than guessing from unrelated geometry. |
| D11-D15 | Repoint private asset graphs, not shared skeletons. Preserve donor root names/hierarchy, remove the FBX wrapper without losing world transforms, and point CFGs at the owned skeletal carrier. Static naming is shared by planning, export and CFG generation; retain retail-package collision guards in replacement mode too. |
| D16-D18 | Bake evaluated deform bindings, retain translation/rotation/scale, solve Unreal TRS locals, and import animations through the legacy FBX factory with preserved locals. Temporarily disable Interchange routing and restore it in `finally`. Joint-only agreement does not prove skin deformation. |
| D19-D21 | Retain donor additive modes and references; regenerate additive idle companions from current idles. Restore original bases only for unchanged, unexported overlays. Preserve unmapped weapon-socket component motion. Mesh-space conversion was rejected after gameplay failure. |
| D20 | Bake four substeps/frame, retain subframes in FBX and detect their source rate on import. Compare native RAW/COMPRESSED poses rather than unreliable legacy track arrays. |
| D22-D24 | Lower spine keeps donor translation/twist/scale with authored swing; upper-arm deform bones carry full twist. Reset action-unkeyed channels and restore them afterwards; do not compensate procedural-frame errors by moving the camera. |
| D25-D26 | Export matching weapon-specific overlays whether edited or not. One-sided clips use an idle stand-in but export only their real half. Shared movement clips remain game-owned. Retarget starts controls at rest and keys FK switches. |
| D27 | Replace obsolete donor AnimCollection keys, preserving existing targets. If the donor stays configured, copy an alias and duplicate/rebind only owned attachment montages. Use detached native struct/map snapshots and validated editor-property/text readback, never generic `import_text` mutation. |
| D28 | Remove only FBX-import-created takes, even with stray users. Retarget importer-marked actions when present, pin/restore object matrices, preserve rotation continuity, and minimize rig updates without changing poses. |
| D29 | Derive unkeyed no-pole IK-base twist/scale from FK; preserve hand/foot keys. Unwrap keyed IK-base Euler-Y full turns on a temporary action for subframe export; retain original keys and whole-frame poses. |
| D30 | Fingerprint complete animation inputs and verify output files. Keep cached FBXs in manifests. Parallel background Blender workers and a custom FBX writer are permanently rejected. |
| D31 | Expanded magazine/reload mechanics are a future native ZoneKit feature, not a UE4SS dependency or a promise that experimental flags implement gameplay. |

Additional invariants:

- Keep template/effect enum numbers stable: Blender stores saved enums numerically.
- Validate all detectable blockers before writes. A later bake/import can still
  fail; never generate a success-shaped importer after animation/CFG failure.
- Preserve the user's scene state, source actions, authored images and external
  assets. Never auto-save a weapon project during a diagnostic or migration.
- Use complete native reference frames for sockets (`AnimPose`, optional mesh,
  WORLD reference pose). Avoid unregistered-component transforms.
- Write sockets only to owned meshes. Static sockets use named lookup and owned
  subobjects; skeletal reset restores baseline placement because removal is not
  exposed. Never use `SkeletalMesh.rename_socket` to name a new custom scope eye:
  it also dirties the shared skeleton. New custom-SID eye sockets remain manual.
- World geometry/mounts use idle in weapon-root space; first-person geometry
  stays socket/bone-local. Inventory idle snapshots are a separate explicit
  option. Do not apply socket offsets twice.
- Scalar inherited `FittingWeaponsSIDs` must overwrite every inherited index,
  padding with `empty`; `{bskipref}` alone merged that array in game.
- Preserve other weapons' distribution/technician records in external
  `Arsenal/distribution.json`. Generated combined CFGs are not hand-edited.
- Match reticle texture virtual-streaming mode to its inherited material sampler.
  Generated/edited Blender image copies must copy pixel data explicitly.
- Use the native mod cook/stage pipeline, then verified release preparation.
  Never disable required editor dependencies before cooking or modify installed
  game files as part of release preparation.

## Explicit scope limits

- Iron-sight alignment remains artist-authored. Scope eye-point alignment uses
  existing markers; a general automatic sight-calibration system is not planned.
- Keep Weapon Max Ammo independent of the selected magazine. Do not hide or
  derive it automatically.
- New Wwise audio, new ammo types, a custom LOD pipeline and generic shared
  locomotion authoring are outside the current workflow.
- No project-health/Upgrade Project dashboard, automatic project backups,
  resumable crash records, game-update detection, save-SID warning system,
  table-architecture rewrite or licence change is requested.
- No unattended editor automation framework. Focused, explicitly scoped
  disposable native regressions remain available for validation.
- Do not resume underbarrel-placement work until the user asks.

## Completion criteria

An implemented feature is not accepted merely because its exporter succeeds.
Validate the produced files, saved native assets and consuming runtime separately.
For each donor, verify import/retarget, meshes and materials, first-person and
world assembly, firing/reloads/aim blends, attachments and effects, technician
choices, composed images, text and distribution in a prepared package. Preserve
vanilla weapons and unrelated mods, and leave all gameplay checks not actually
performed explicitly open.
