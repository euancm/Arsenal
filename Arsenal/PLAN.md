# STALKER 2 Arsenal Development Plan

Updated: 2026-12-11. Packaged add-on: **1.3.0**; Action Mapping recipes remain experimental.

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
   pairs; build the Rigify rig and independent inventory/upgrade render scenes.
3. **Retarget:** bake the imported actions onto character, weapon and camera
   controls. Edit the model and actions.
4. **Create Your Custom Weapon:** configure stats, magazines, attachments,
   upgrades, images and trader/NPC distribution. Use **Replace Base Weapon** only
   when intentionally patching the selected vanilla item.
5. **Action Mapping** (experimental recipe workflow): assign essential poses, motions and magazine
   stages. Derived transitions, reloads, magazine operations and aimed variants generate
   automatically with donor-fitted editable recipe timelines and blocking mode checks;
   supported native montage timelines follow recipe durations. Gameplay review remains required.
6. **Export All:** validate before writing, export assets and CFGs, and generate
   a fresh self-contained ZoneKit importer. Unchanged animation, mesh and texture
   files use content checks; CFG/localisation text is regenerated but identical
   files are not rewritten.
7. Run that importer in ZoneKit; unchanged raw imports are kept after source,
   settings and destination checks, while bindings/playback updates still run.
   Resolve warnings, then **Package Mod**.
8. Run the generated **Arsenal/prepare_release.py** from ZoneKit's Python bar or
   Blender's Text Editor. Install/distribute its verified release copy and test
   in game. No CMD launcher or manual dependency editing is required.

### Animation Recipes sidebar redesign (1.3.0)

- The **Recipes** N-panel tab replaces the normal viewport-overlay workflow.
  Two visual-only lanes support Action selection/replacement, reference deletion,
  moving/stretching, ruler scrubbing and one active normal-playback preview.
- Initialization/migration captures independent Action pointers. Mapping-slot changes
  do not replace existing recipe references; explicit reset uses the current mapping.
  Source Actions are not copied for authoring or edited/deleted by recipe operations.
- Timing is fixed at 30 FPS. Length changes scale clips and captured events together;
  quarter-frame clip ranges are validated before applying a scale.
  Full intersections determine crossfades. Multiple clips compose in start order;
  later clips take over permanently, including contained clips, avoiding reappearance
  discontinuities. Visual-track changes affect neither output nor event review.
- **Sounds & gameplay events** exposes captured player/weapon markers, state spans,
  precise frame dialogs and explicit review only with **Custom Event Timings (WIP)**
  enabled for all recipes. The default reuses current ZoneKit events/sections with
  clip-relative proportional adaptation, including supported multi-segment montages,
  without requiring captures or review. Stored Blender event edits remain intact but
  do not block default motion preview/export. Native payload/fingerprint protections
  remain in the opt-in event-editing path. New custom recipes bind existing
  template outputs, not new Blueprint routing.
- The sidebar draw callback has no RNA-operator owner. Only a pointer gesture is
  modal; cancel/save/load/disable clean up buffered edits and timers. Category selection
  waits for Blender to draw its runtime enum; search enum strings/IDs remain cached.
- Automated evidence: 175 focused recipe/evaluator/registration tests passed on
  Blender 5.2.2 and 5.3; 226 plain-Python setup/timing/import/protection tests passed.
  New regressions cover default export without capture/review, ignored stale event
  bounds/catalogues, opt-in controls and repeatable multi-segment native timing reuse.
  Interactive desktop delivery was unreliable: sidebar alignment, actual mouse/keymap
  routing, scrolling and viewport maximization still require a human smoke test.
  Gameplay animation/event acceptance remains separate. No real weapon project was
  changed during those checks. Version 1.3.0 packages this workflow; existing generated
  project scripts still require regeneration.

#### Animation Recipes TODOs (user feedback, 2026-12-10)

Requests and implementation status:

- [ ] Decouple timeline length from clip scaling. Clicking **Length** and typing a
  frame count should be the only way to change the timeline's duration, allowing
  shortening as well as lengthening without rescaling any clips. Dragging a clip
  farther right should not automatically extend the timeline. Define safe handling
  for clips beyond a newly shortened end when implementing.
- [ ] Replace the previous **Action Mapping** function/section completely with
  **Animation Recipes**; integrate into the same N-panel sidebar item if possible.
- [x] Gap behaviour (2026-12-11): blend from the preceding final pose to the next
  starting pose by default, including existing saved clips. Each outgoing clip has
  **Hold End Pose in Gap** in recipe **...** options to opt into holding instead.
  Clip timing, overlaps and leading/trailing holds are unchanged. The setting follows
  the clip through timeline edits and participates in composition/export signatures,
  live/drag preview invalidation and event review. All 159 focused Blender 5.2.2
  composition, mapping, sidebar and timeline tests pass, including different endpoint
  poses, per-clip holds, unchanged source actions and snapshot-based drag previews.
- [ ] Improve responsiveness when moving or resizing clips.
- [ ] Make clip resize handles easier to click.
- [ ] Prevent accidental clip deletion from misclicking the **X** button.

Generated scripts embed source. Updating/reloading the add-on does not update
previously exported scripts: regenerate them before testing fixes.

### Template material references (development source)

- Unchanged donor texture sets reuse original game materials, including Viper's `SM_`,
  `sm_` and `T_` textures. New imports retain pixel fingerprints; existing blends use
  their donor `materials.json` and unmodified source PNGs. Changed texture sets remain
  mod-owned exports rather than being mistaken for game references.
- The importer resolves referenced game materials without creating/saving local copies
  or loading deleted local namesakes. Missing originals fail explicitly. Both material
  instances and base materials are supported; game assets are never saved.
- Invalid donor catalogues block Export All before writing files. Generated manifests
  omit the referenced templates' material/texture copies; old files are not deleted.
- Validation: 50 focused cases passed on each of Blender 5.2.2 and 5.3, with two optional
  external-fixture cases skipped on each; 185 plain-Python setup/import tests passed.
  Native ZoneKit acceptance remains a user test. No real mod assets were modified.

## Package 1.2.0

- User-requested versioned ZIP/checksum containing the prepared source and required
  resources; the historical 1.1.0 package is preserved.
- Includes Action Mapping recipes, content-checked asset export and incremental
  ZoneKit import, local CFG ancestor-chain repair, inventory refinements and
  structural first-person installation support. See the
  [1.2.0 summary](../README.md#whats-new-in-120).
- Source readiness ran 714 tests: 708 passed and six optional external cases were
  skipped. Package registration/resource loading and integrity checks are separate
  from donor-specific gameplay acceptance.
- The final 59-entry 1.2.0 ZIP passed SHA-256 and source-content checks, registered/
  unregistered twice in disposable Blender and loaded both bundled libraries.
  Release-builder and registration regressions were rerun after the version bump.
  The package is built from an external staged snapshot with LF source and real
  LFS resources, avoiding Windows checkout newline differences.
- Regenerate existing embedded scripts with Export All after upgrading. Installed-kit
  checksum errors, gameplay retests and the Glock/upgrade TODOs remain open.
- Commit/push includes the installable package; a GitHub release tag is a separate
  publishing step, not part of this request.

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
  payload hashes and preserves original packages/editor settings. Import completion
  warns when the mod depends on PP Weapon Framework and shows the exact post-package
  command, including dependencies retained for other weapons in the same mod.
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
  installation works. The user now reports mesh visibility appears fixed;
  missing-node and default-layer reports below remain open.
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
- The 56-entry installable ZIP matches the released `f7fa44c` source/resources and its SHA-256
  checksum. It installed into an isolated Blender profile, enabled/disabled twice,
  and opened both bundled Blender libraries successfully.
  It intentionally does not include subsequent animation-variant source changes.
- Git LFS integrity, changed-file whitespace and local documentation link/anchor
  checks passed. These checks do not replace the gameplay acceptance listed below.

### Source push readiness (2026-12-06)

- Updated the README and developer guidance for incremental Blender export and
  ZoneKit import, force/recovery behaviour and the unreleased-source versus 1.1.0
  ZIP distinction. Newly generated importers are still required.
- Archived local AnimBP/CFG exports, inventory reference images and an obsolete
  ZIP outside the checkout with user approval. Required bundled resources and
  the published 1.1.0 ZIP/checksum remain unchanged; authored design/reference
  notes and regression tools are retained. Ignore rules protect local exports.
- Added main-push/PR asset-free tests and package validation; aligned the tagged
  release test list with the documented montage-timing and runtime-probe suites.
- 309 plain-Python tests ran: 306 passed and three optional cases were skipped.
  Thirteen Blender 5.2.2 suites ran 405 tests: 402 passed and three external
  donor-fixture cases were skipped. External-blend animation scripts are not
  asset-free tests and were excluded from this readiness run.
- An external 59-entry source ZIP passed integrity checks, registered/unregistered
  twice in a disposable Blender process and loaded both bundled Blender libraries.
  All 81 Python files passed Python 3.11 grammar validation; six JSON files and
  108 local documentation links/anchors passed validation. Git LFS integrity and
  changed-file whitespace checks passed.
- This is source-push preparation, not a new release: no version bump, tag, commit
  or push was made. ECMPistols packaging still needs the separate installed-kit
  checksum problem resolved; gameplay acceptance and the TODOs below remain open.

## Active work and acceptance

### Release 1.3.0

- Packages the two-track Animation Recipes sidebar, normal-playback preview, full-overlap
  blends and default gap blends with per-clip holds. Default exports reuse ZoneKit event
  timing; custom event editing remains opt-in.
- Includes upgrade slot grids, overflow arrangement and standalone upgrade prototypes
  with genuinely empty requirements, plus template-material, socket/image and independent
  distribution-patch fixes accumulated since 1.2.0.
- Release checks: 335 plain-Python tests (332 passed, three optional skips); 472
  disposable Blender 5.2.2 tests (469 passed, three optional skips) cover source registration,
  mapping/recipes, export, images, CFG/upgrades, sockets and import/retargeting. The event-timing expectation
  was updated for the per-clip hold parameter; catalogue comparisons normalize line
  endings so clean Git snapshots work on Windows too. No real mod fixtures were modified.
- The 62-entry install ZIP was built outside the checkout from staged Git bytes.
  Every packaged entry matched its staged blob or LFS SHA-256; both Blender libraries
  opened and the extracted add-on registered, reloaded and unregistered in Blender 5.2.2.
  Python 3.11 grammar, JSON, 100 local documentation links and whitespace checks passed.
- Linux CI exposed Windows-only test mocks for `CREATE_NO_WINDOW` and `os.startfile`.
  The mocks now supply those attributes explicitly; production code and the 1.3.0
  archive are unchanged. The version tag is not moved to rewrite a published source snapshot.
- Upgrade placement is confirmed in game; the latest phantom-requirement fix and
  donor-specific gameplay animation/event, inspect and component-image acceptance
  remain separate. Existing generated scripts must be regenerated after updating.

### Upgrade layout and donor requirements (2026-12-11)

- Read-only inspection of `Viper 5 - Animation Recipes.blend` found six custom nodes in
  CFG columns 3-5 (editor columns 4-6). All 1,288 installed retail upgrade definitions
  resolve to columns 0-2. The supported layout now rejects out-of-range exports and
  offers a three-column Upper/Lower slot grid, separate Upgrades/Modules bands and
  Centre (whole-column) placement. Existing saved numeric enum IDs are unchanged.
- **Arrange All** explicitly repairs the exported tree, retaining valid positions and
  moving overflow to other parts within its band when necessary (user-approved).
  It is undoable, does not alter gameplay relationships and fails atomically if full.
  Viewing a project never rearranges it; fitted-by-default nodes do not occupy slots.
- The return spring's donor `GunViper_Upgrade_Barrel_2_2` requires both Barrel_1
  alternatives and blocks Barrel_2_1. Empty `{bskipref}` override blocks left those
  references vulnerable to the known inherited-array merge behavior. The first repair
  padded unused indices with `empty`; **in-game follow-up rejected that approach**:
  the game treated it as a blank required upgrade and nameless blueprint, preventing
  installation. Do not use the attachment compatibility-list sentinel workaround here.
- Blender 5.3 read-only Viper dry run passed: six nodes moved, all 26 non-default
  upgrades collected/exported in memory, costs/relationship settings preserved, and
  the return spring explicitly clears both donor prerequisites and its exclusion.
  The blend's SHA-256 was unchanged; no real mod files were written. Fresh source
  reload, Arrange All, export/import, package and in-game acceptance are still required.
- Validation: 128 Blender 5.2.2 upgrade, CFG and registration tests passed, including
  shortened inherited arrays, full-grid atomic failure, separate-band slot placement
  and fitted-by-default nodes not consuming new-upgrade positions. Whitespace checks passed.
- User confirms all upgrade positions now appear correctly. Installation repair now emits
  standalone upgrade definitions without donor `refurl`/`refkey` inheritance. Empty lists
  have zero entries, including item/upgrade requirements, skills and global-variable gates.
  The catalogue captures remaining donor scalars (including sounds) and non-null global
  restrictions; icon, repair/discount values and selected gameplay relationships are
  preserved. This avoids inherited tails without inventing requirements. Regression
  checks cover every supported template plus real blueprint gate retention/removal.
  All 128 focused Blender tests pass. A read-only Blender 5.3 Viper dry run exported
  26 standalone upgrades with no `empty` entries; ShortBarrel and the return spring
  have zero upgrade/item/global prerequisites, and the saved blend hash is unchanged.
  Fresh export/import/package and in-game installation acceptance remain required.

### Gameplay follow-up (2026-12-07)

- The user reports the E18 idle-turn left-hand lag appears fixed after exporting
  from scratch. Treat the earlier report below as resolved by the fresh export;
  its precise cause was not established.
- The user reports the mesh-visibility issue appears fixed. Earlier pistol donor-slide
  and Viper replacement-visibility reports below are historical, not current blockers.
  This report does not establish a particular root cause or universal donor coverage.
  Missing upgrade choices and the separate inventory image-layer reports remain open.
- Image-layer fix awaiting in-game test: upgrades whose installed part replaces a
  preinstalled framework Barrel/Handguard/Stock of a different family now also install a
  generated, image-less `<Upgrade SID>_<Family>Slot` part inheriting that `PPWF_*` family.
  It reuses the replacement's mesh/socket and hides it while the replacement is fitted.
  The native slot swap should then remove the default's inventory/upgrade layer without
  changing the replacement's Grip/Silencer behaviour. Viper dry run (in memory, SD Barrel
  restored to Silencer): Short Barrel gains a Handguard slot part; SD Barrel gains Barrel
  and Handguard slot parts. Verify inventory/upgrade images, upgrade removal restoring
  the defaults, dropped-weapon appearance and conflicts with same-family upgrades.

### Glock / upgrade TODOs

- Fixed (awaiting in-game retest): effect colours came from the donor prototype's
  `Positive` flag, so a -5% weight upgrade inheriting `WeightNeg20Effect` showed red.
  Custom effects now derive `EBeneficial` from the value sign and the stat direction
  confirmed by retail weapon effects (Automatic Benefit; manual Benefit remains under
  Advanced). Draw/Holster help corrected: positive is faster. Aim Transition Time is
  labelled Readiness, as in game.
- Partly fixed: effects without proper names. Aimed Spread (`DispersionAimModifier`)
  defaults to Display in UI off and warns if shown. Recoil/Spread/Weight read as
  "... decrease/reduction" in game; the panel warns when a positive value is displayed.
  Other unnamed stats still need in-game identification.
- Fixed (awaiting in-game retest): "two dots too close together" was overlapping upgrade
  nodes. The ZoneKit copy of e9gen7 has `Upgrade4` and `Upgrade6` both at Barrel column 1 /
  `None`, beside `Upgrade1` at column 1 / Top. ecme9 stacks `Body_2` and `Upgrade1` at Body
  column 1 / Top. Retail never shares a column with a `None` node. It stacks identical
  positions only for its own seeded alternatives (Interchangeable muzzles and lasers, SPSA
  Barrel_3). Export now rejects other overlaps per part and modification grid. New and
  attachment installation upgrades choose a free Top/Down position instead of `None`.
  E9.blend (2026-12-07): Upgrade1 and Upgrade6 are custom New Upgrade nodes (Laser donor),
  both at Barrel column 1 / Top. **Move to Free Position** moves Upgrade6 to column 2 / Top.
- Fix the RDS delta: move it halfway down the sight frame.

### UDP pistol retest: open issues

- Earlier report: E9 Gen 7, ECM E9 and E18 Auto showed a UDP slide in first person, including
  with ViperMod disabled. Their exported setups each inherit `GunUDP_HG` and
  replace six `WeaponStaticMeshParts`; the donor has ten, with its slide at
  index 7. A surviving inherited tail is a hypothesis, not a resolved runtime
  readback. The exported E9 skeletal placeholder is only a tiny triangle.
- All 38 supported donor setups have a mesh-free class-template ancestor. The
  generated importer now creates a private copy of the selected donor's setup
  from the installed ZoneKit CFG, excluding its static mesh list, then inherits
  that copy from the exported weapon setup. All other donor fields and options
  are preserved. Missing donors or an ancestor containing static meshes stop
  import rather than silently producing an unsafe setup. Exported general CFGs
  are intermediate and must be processed by the newly generated importer.
  The first implementation referenced the base-game class template directly;
  ECMPistols cooking reported that its `TemplatePistol` could not resolve
  `TemplateWeapon`. The importer now copies the complete ancestor chain into
  the private setup, using local references. A disposable ZoneKit cook reproduced
  the reference error with the old CFG and passed parser loading with the local
  chain; the test was stopped after the separate GameData checksum error.
  At that point a complete package and gameplay retest were still required.
  The later mesh-visibility report above supersedes this blocker; the inherited-tail
  hypothesis was not proven.
- Diode upgrades a vanilla UDP with both mods enabled. With ViperMod disabled,
  Diode can upgrade all three custom pistols, which were fully repaired. With
  both mods enabled the custom pistols cannot be upgraded. Both mods append
  to the `Konder.Upgrades` technician profile.
  Investigation: the installed paks match the ZoneKit sources;
  no file paths collide; the only shared top-level keys are the 18 technicians, each
  `{bpatch}`ed by both `NPCPrototypes/<Mod>_ArsenalTechnicianUpgrades.cfg` files with
  `[*]` rows. No other installed mod touches NPCPrototypes. Vanilla `Hors` (refkey
  Konder) uses `[*]` to add new SIDs, so inheritance appends. The symptom fits patch
  `[*]` rows being numbered from `[0]` per file, with the later file (`ViperMod_`)
  overwriting earlier rows by index.
  Confirmed in game: with a single Arsenal mod installed, a vanilla PM could not install
  any upgrades, because the patch had overwritten the technician's first retail rows.
  Fixed (awaiting in-game retest): technician, distribution and attachment-compatibility
  patches now write explicit keys from a stable CRC32 block per mod (or per weapon for
  compatibility) in `[2000, 10000)`, above the largest retail index (`[1360]`). Retail lists
  have gaps of up to 320, so sparse keys parse; whether the game pads gaps is unverified,
  hence the moderate range. Both mods must be re-exported, reimported and repackaged.
- Earlier report: E18's left hand lagged behind the weapon during idle turning even
  with ViperMod disabled; the user reports a fresh export appears to have fixed it.
  The similar Viper symptom does not establish a common cause.
  At the first frame of the exported idle FBXs, player wrist/weapon/IK helper
  transforms and weapon root/hand-target transforms match across all three pistols
  to the displayed precision. This is not a runtime composition or full-clip test.
- Do not infer success from standalone poses or pad the inherited mesh array with
  null entries. Use disposable fixtures and confirm each correction in gameplay.
- The new donor-copy regressions failed before implementation. The importer
  regression suite passes 182 tests; 57 CFG tests pass on Blender 5.2.2 and 5.3
  and 51 upgrade tests pass on 5.3. All 38 installed donors retain their parsed
  non-mesh fields and parent after preparation. Read-only Blender checks of all
  three saved pistol projects produce six owned parts each. A fresh game test
  is still required.

### Action Mapping (experimental, author-only workflow)

The revised [workflow brief](../New%20Animation%20Workflow%20Redesign%20Brief.md) and
mockup supersede the earlier rule-editor design; see the
[artist workflow](doc/exporting_animations.md#action-mapping-unreleased).

- Attachment rows now come only from configured attachable items, without duplicate
  native donor rows. Integral/default-fitted items do not count against unambiguous
  scope/silencer matching. Existing donor assignments migrate without overwriting an
  explicitly configured assignment. Migration is checked once per row so Reset can
  return to automatic matching without resurrecting an old override.
- Melee has entry/exit and three numbered attack inputs. The scanner previously stripped
  all strike numbers and marked the Viper's three attacks ambiguous; it now preserves
  their identities and will not pair different strike numbers.
- Renamed the visible feature and refresh button to Action Mapping / Refresh Mapping.
  Existing Blender property names, operator IDs and saved data remain compatible.
- Reload now begins with **Start (Optional)**, including on existing saved mappings.
  An assigned `reload_start`/`start_reload` action precedes remove/insert/rack only for
  empty reloads. Extended empty reloads share it; tactical, renewal and magazine
  attach/detach recipes exclude it. Clearing it restores the three-stage empty recipe
  and survives refresh. Empty optional rows show Optional rather than Missing and do
  not lower the family's completion counter. Positive-duration and compatible-mode guards
  apply to the complete selected stage sequence; see the export repair below.
- Optional-start validation: 118 focused mapping/variant/export/registration tests passed
  on each of Blender 5.2.2 and 5.3. Regressions cover existing-project row order, sidebar
  optional/missing counts, assignment/clearing, standard and extended recipe selection,
  and a four-stage player/weapon FBX export/re-import with timing/join rejection and
  temporary-action cleanup. No weapon project or generated mod was saved.
- Configured scopes now add optional firing aim poses under Idle. Matching scoped shoot,
  shoot-end and empty-click recipes use Idle-to-scoped-pose instead of the generic Aim
  difference; blank inputs preserve generic Aim. Matching uses configured identifiers
  or unambiguous native Attach tags, not guessed custom-SID optics types. Other scopes,
  ordinary aim and fire-mode recipes are unchanged. A valid scoped pose does not require
  generic Aim. Removing scopes deactivates their inputs; explicit clearing survives refresh.
  Multiple configured scopes sharing one native tag reject a selected scoped pose rather
  than choosing arbitrarily; explicit advanced output substitutions still take precedence.
  No new donor names, held scoped-idle outputs, socket changes or underbarrel blends are added.
- Scoped-pose validation: 121 focused mapping/variant/export/registration tests passed
  on each of Blender 5.2.2 and 5.3, including generic fallback, tag isolation, ambiguity,
  clearing/removal, missing generic Aim and scoped-pose FBX export/re-import with temporary
  cleanup. Source syntax and whitespace checks passed. Gameplay alignment remains unverified;
  the existing native timing/mode guards and generated-motion review warnings still apply.
- Native vertical-grip routing is implemented. Read-only AREV/Viper inspection confirmed
  the same player weapon layer; AREV points both
  `weapon_animations.player_weapon_base_poses.grip_idle` and `grip_aim_idle` at its
  `Idle_EnGrip01_01` player sequence, while Viper leaves them empty. This is native pose
  composition, not a reason to synthesize grip firing/reload clips. Existing grip donors
  keep their names/pairing. A configured Grip on a donor without that clip exports
  player and weapon `idle_grip` using the respective native Idle bake templates, then
  binds the exported nonadditive player pose on the owned primary collection. The
  weapon AnimBP is not edited automatically.
  Shared/redirected asset paths, missing exports, incompatible skeletons, additive poses,
  ambiguous collections and different selected grip poses are rejected. Detached nested
  structs, full readback, repeat no-op and rollback preserve unrelated collection fields.
- Selecting **Grip** now automatically inherits native `EN_Grip_1` behaviour, including
  for existing custom parts with an empty or stale saved donor. Manual donor controls
  are hidden for Grip in both attachment editing and the creation wizard. Standalone
  icon sizing follows the same inferred donor; Reference Existing remains explicit.
  Empty/stale donor export and wizard regressions reproduced before the fix; 141 focused
  attachment, Action Mapping and inventory tests passed on each of Blender 5.2.2 and 5.3.
- Grip validation: 123 mapping/variant/export/registration tests passed per Blender
  version (5.2.2 and 5.3); 166 plain-Python setup/import/completion tests passed.
  A disposable Blender 5.3 load exported the real Viper `idle_grip` to the external
  session fixture with its source blend SHA-256 unchanged. The saved ShortBarrel was
  still **Barrel**; a **Grip**/`EN_Grip_1` override was used only in that unsaved fixture.
  In the approved `/ArsenalGripProbe` mod, the user ran the focused native regression:
  actual FBX import, shared-pose binding, repeat no-op and saved collection reload passed;
  the native Viper collection was unchanged. No real weapon mod or blend was saved.
  In-game grip placement, action blending and removal/default restoration remain unverified.
  Regenerate embedded import scripts after updating the source.
- Fixed the Viper grip import failure reported on 2026-12-03: validation loaded only the
  literal exported `SK_Stalker` reference, bypassing animation import's mesh-to-skeleton
  conversion and missing-reference lookup. It now uses the same resolver as animation import.
  The exported manifest names `/ViperMod/_STALKER2/SkeletalMeshes/SK_Stalker`, but that
  mod asset is absent on disk. Tests cover both resolving a mesh and finding the existing
  skeleton when the named mod copy is absent; direct Skeleton references and genuine
  mismatch rejection remain covered. Shared skeletons are read, never modified.
  The current external ViperMod importer was patched with the same one-line fix so
  the user can rerun it without re-exporting FBXs. No ZoneKit assets or blend were changed.
  All seven focused grip-import tests pass. Source/test syntax and whitespace checks pass;
  the patched generated binder parses and matches the source. ZoneKit rerun acceptance
  remains pending.
- Follow-up validation: 94 focused mapping/scanner/export/registration tests passed on
  both Blender 5.2.2 and 5.3, including migration/reset and mixed-format numbered melee
  regressions. Syntax and whitespace checks passed. A read-only refresh of the saved
  Viper project produced exactly two assigned, donor-backed Attach rows
  (`EN_Silen_2`, `EN_GoloScope_1`) and five Melee rows, with no ambiguous strikes;
  SDBarrel was excluded. The project was not saved. This verifies mapping, not gameplay.

- Collapsible family headers/counters, human-readable authored-input slots, Missing
  indicators and action selectors. After retargeting, scan donor pairs and auto-match
  unambiguous actions; refresh preserves explicit assignments, including cleared slots.
- The configured grip, magazine, installable attachment and underbarrel registry adds inputs;
  fire-mode slots are hidden for single-mode weapons and otherwise follow the selected
  two-/three-mode cycle. Integral silencers and default-fitted parts have no attach input.
  The open panel coalesces action and
  configuration changes into a deferred refresh; export re-evaluates the registry. Manual
  refresh rescans external files and retries errors. Unsupported recipe-only assignments
  produce warnings.
- AREV's `EnGL01`/`BL01` attachment, idle, shoot, default weapon-reload and jam donors
  match configured underbarrel inputs. Generic grip/underbarrel names are not attributed
  when multiple attachments of that kind are configured. Independent authored motions
  remain available; derived catalogue entries do not have selectors.
- Explicit donor-slot assignments override that output without changing either authored
  action; collisions with earlier variant definitions fail. Unconfigured projects retain
  normal name-based export. Automatic alias matches need explicit confirmation to export
  under a different donor name. Numbered donor names can match an unnumbered action only
  when the match is unambiguous; a native inspect donor has one slot with its exact name.
- Generation is always enabled for initialized families, including old saved unchecked
  settings; its checkbox is hidden. Standard empty reload uses optional start/remove/insert/rack, tactical
  uses remove/insert, and renewal uses insert. Configured extended magazines have their
  own remove/insert inputs; base and extended attach/detach reuse those stages. Bindings
  reuse the importer's default/extended selection, including custom IDs. Recognized
  unconfigured extended/increased/large/huge outputs can reuse standard stages with an
  explicit fallback warning. Missing/ambiguous ingredients warn instead of using old
  derived actions. Old derived actions/assignments remain saved, but no longer block generation.
- Aimed/scoped shoot, shoot-end, empty-click and aimed fire-mode outputs combine their
  motion with Idle-to-Aim, using a matching optional scoped pose where assigned.
  Idle/aim/canted transitions smoothly blend the first authored
  poses over verified native donor durations, preserving quaternion/Euler continuity.
  Fire-mode cycles retain native outgoing clip names when the donor lacks the configured
  direct pair; this adaptation warns and still needs gameplay acceptance.
- Action Mapping attachment-state completion: canted/OffsetAim firing uses Canted rather
  than ordinary Aim. Configured native scope SIDs and actual `Attach-EnX*Scope*` names
  route scoped firing poses and scoped entry/exit transitions, without inventing outputs.
  Underbarrels have separate inactive/active Idle, module Shoot, module Reload and shotgun
  module Tactical Reload inputs; native SwitchOn/SwitchOff blend the corresponding poses.
  State-qualified main-weapon reload and magazine attach/detach compose existing stages,
  then apply the state pose at the first/last 10%. Scope/silencer attach, jam, melee and
  holster reuse corresponding base motions; equip uses exit only and unequip entry only.
  Weapon reload/equip/unequip/jam rows remain optional authored overrides; explicit
  assignments win, and clearing an optional override restores automatic generation.
  Physical module attach/detach stays independent; unconfigured native EnGL/BL state
  outputs retain normal export rather than receiving a new ordinary-stage substitution.
  The existing legacy GL standard-stage fallback remains available with its warning.
  Changing the default magazine or scope source SID invalidates the mapping refresh.
  Internal stage-to-pose composition validates generated recipe provenance and the rig
  slot without allowing raw imports or ordinary generated previews as authored sources.
  Both intermediate and final actions are cleaned up, with source keys/binding preserved.
- Attachment-state completion validation: Blender 5.2.2 and 5.3 passed all 99 focused
  family/variant tests, including native-name routing, explicit override/clear behaviour,
  unconfigured-state preservation, module-attach independence and an actual composed-state
  reload FBX round trip. Endpoints, unchanged middle motion, donor duration, source keys,
  binding restoration and temporary cleanup are checked. Final Python syntax and whitespace
  checks passed. A disposable full-player fixture also exported four 109-bone FBXs through
  the actual planner/generator/exporter, each with the expected 0.266667 s native take.
  This is not donor-motion equivalence or in-game acceptance.
- Disposable ZoneKit recipe readback passed (`MAPPING_NATIVE_RECIPE_PASSED`): four
  full-player sequences were imported/saved under `/ArsenalGripProbe/ActionMappingRecipeProbe`
  on its owned skeleton. A fresh read-only process verified 110 native tracks, 0.26666668 s
  duration, state-pose entry/exit and unchanged base middle motion. Maximum local residuals
  were 0.00012221 cm, 0.00104532 degrees and 0.00000251 scale, below explicit round-trip
  limits of 0.01 cm, 0.01 degrees and 0.0001 scale. Baseline entry/exit matched exactly.
  These are nonadditive full-pose fixtures, not native runtime composition acceptance.
  ZoneKit still exited 1 for existing Cloud DDC Host/DLC asset-domain startup errors.
  A separate probe-only attempt to set a fresh unbaked sequence to mesh-space additive
  hit ACLImpl.cpp's unsupported-unbaked-data crash; it is not an add-on writer or a
  workaround. Saved fixtures retained `AAT_NONE`, confirmed in the fresh process.
  ViperMod and shared assets were not modified. Preserve donor additive contracts.
- Inspect is available as an optional action selector, with inclusion derived from its
  assignment rather than an Add Inspect Slot checkbox. Earlier advanced variants remain
  explicit output substitutions; donor-backed input assignment collisions still fail.
- Stage recipes accept sparse keyed transforms and compatible custom/mode channels, with
  positive quarter-frame durations and whole-frame totals. Discontinuous transforms blend
  over two frames; actual mode changes fail preflight. Authored durations replace the former
  donor-duration equality restriction. Source keys remain unchanged; event timing and
  gameplay still require review.
- Earlier author-only workflow validation: Blender 5.2.2 and 5.3 passed 162 focused family, variant,
  inventory, registration, export and retarget tests, including a generated transition
  FBX round trip, shortest-path rotation, mismatched-native-timing rejection, configured
  magazine stages, fire-mode cycles, legacy settings and source preservation. The final
  family/variant/export changes also passed a 100-test focused rerun on both versions. The related
  plain-Python setup/import/notification suites passed 162 tests. Interactive and in-game
  acceptance remain outstanding; this does not supersede the earlier donor-motion concerns.
- Earlier validation: Blender 5.2.2 and 5.3 passed the focused registration, family, variant,
  export and retarget suites (109 tests per version), including temporary composed-reload
  and aimed-pose FBX round trips and skip/cache/source-preservation cases. The plain-Python
  setup, animation-import and completion-notification suites passed 149 tests. A read-only
  Viper blend probe before the author-only redesign planned no replacements for its existing authored outputs and left its
  SHA-256 unchanged. After the attachment-matching changes, registration, family, variant
  and   export suites passed 103 tests per Blender version, including native-take and fractional
  baked-range duration guards. The related plain-Python suites passed 151 tests after
  additive restoration changes. Interactive and in-game acceptance remain outstanding.
- Read-only ZoneKit montage probes on 2026-12-02 succeeded after an earlier initialization
  stall. AnimationLibrary can read notify events and times, but montage `notifies` is
  protected, `composite_sections` and event `link_value` are unavailable. M16 standard
  and large-mag reloads are about 3.433 s and 3.767 s; an equal-length GL variant has an
  additional WeaponAction event. This does not verify safe event/section retiming or gameplay.
- A read-only AREV Rigify probe compared an experimental 10% underbarrel reload transition
  to its authored target: both span 96 frames, but 17 control samples differ by up to
  45 degrees locally in the middle. This transition was not shipped. Earlier aimed-fire
  pose recipes also differed from same-duration AREV targets by up to 26.3 degrees for
  shoot and shoot-end, and 34.2 degrees for empty-click (maximum sampled local rotation
  residuals). Authored targets still take precedence; review generated motion, not only
  duration and events. These control measurements do not establish evaluated gameplay.
- Exporter-sampled AREV deform and weapon bones also differed from authored aimed-fire
  targets by up to 24.58, 22.53 and 21.93 degrees for shoot, shoot-end and empty-click;
  the withheld underbarrel transition reached 49.13 degrees on `jnt_safety`. These are
  sampled poses, not in-game acceptance.
- An AREV donor FBX imported into Blender with a five-frame action range although its
  native take spans four frames. The original duration guard allowed a 0.166667 s
  generated sequence against the 0.133333 s native sequence; that guard was repaired to read
  FBX take timing and check the actual baked range. Family recipes now instead retain
  authored durations with the montage repair below. A deliberately shortened disposable action
  produced 0.133333 s player and weapon sequences in ZoneKit, matching both native
  donors and original-FBX reimports. Existing user actions are never automatically
  shortened. Matching durations does not prove event alignment or runtime composition.
- The same disposable ZoneKit test exposed additive reference loss when restoring
  the reference before other properties. Restoring it last and verifying readback
  retained all four settings for player and weapon sequences across reimport on
  mod-owned skeletons (`RECIPE_NATIVE_IMPORT_PASSED`). The commandlet still exited 1
  with existing startup errors; this is not gameplay or clean-startup validation.

The earlier prototype remains accessible for projects with existing definitions:

- Its saved definitions and reusable reference offsets are separate from authored actions.
- Constant pose offsets and smoothstep entry/exit transitions, with editable 10% defaults.
  Deltas use `target_first_basis @ source_first_basis.inverted()` in control-local space.
  Quarter-frame generation preserves source keys, Euler/quaternion continuity and the
  existing IK snap-twist unwrapping before resampling.
- Read-only 17-sample relationship comparisons expose duration, channel, motion residual,
  middle and endpoint evidence. Suggestions require an explicit creation step and start
  with export disabled. Names group families but do not prove equivalent motion.
- Global/per-definition export opt-in, explicit authored-output substitution, strict
  collision/name/mode/stale-reference validation, exact donor names/one-sided pairing,
  dependency-aware caching and one temporary generated export action at a time.
- Single/all disposable previews, authored binding/slot/pose/frame restoration, save and
  unregister cleanup, and failure/interruption cleanup. Externally adopted previews are
  retained/logged rather than deleting another binding; they remain excluded from export.
- Named Action pose-marker segment cuts are preview-only. Overlap, duplicates and removal
  of the whole clip are rejected. Export is blocked until cut-specific native event remapping is verified.

Evidence:

- Final validation: ten Blender 5.2.2 suites ran 263 tests (260 passed, three optional
  external-fixture skips), including 25 variant regressions. Registration/variant/export
  suites passed all 63 tests in Blender 5.3. Release-builder/notification suites passed
  all 16 plain-Python tests. New modules passed Pylance syntax checks.
- Disposable Blender tests cover local transforms with rotated parent/rest axes, transition
  endpoints/middle, fractional frame boundaries, mode/stale-reference guards, explicit
  substitution, one-sided output planning, cache hits/invalidation, cleanup/interruption,
  saved definition persistence and an actual generated FBX export/re-import.
- Read-only measurements of four external Viper player FBXs preserved their SHA-256 hashes.
  Raw empty-click/aim spans are frames 1-12 versus 1-24. Idle/aim was also not a constant
  local offset across samples. Applying its first-frame delta to empty click left about
  21.52 degrees maximum local rotation error at 17 normalized samples. Neither relationship
  is automatically accepted. Raw donor controls are not proof of Rigify/runtime equivalence.

Remaining acceptance:

- Interactive sidebar layout and artist usability; evaluated Rigify/deform motion and
  donor-specific in-game additive/attachment behaviour.
- Source duration is retained. Bounded family-recipe montage repair passed disposable native
  write/reload and fresh-process checks; explicit assignments and earlier prototype variants still require manual
  timing review. Per-clip proportional events are not proof of correct authored contacts.
- Native-safe segment export, general join repair and multi-rule stacks remain future work.
  Axis-angle pose generation, sheared deltas and incompatible keyed modes fail explicitly.
- Core scoped/canted routing and underbarrel state/switch recipes are implemented as
  described above. Donor-specific evaluated motion, event alignment and in-game acceptance
  remain outstanding; the earlier AREV residual measurements are not resolved by these
  recipes. Native vertical-grip routing also needs in-game acceptance and does not add baked
  grip transitions. Advanced paired/twin/one-hand magazine mechanics remain unverified;
  default/extended SID selection must stay consistent with the native importer.
- The user requested the 1.2.0 package with these experimental boundaries documented.
  Keep donor-specific gameplay acceptance open and preserve the historical 1.1.0 ZIP.

### Mapped animation export repair (2026-12-03)

- Read-only inspection confirmed `core:remove_mag` is assigned to `mag_out_alt`. The routing
  was correct; sparse stage channels and strict native-duration checks prevented the
  complete reloads/magazine operations from replacing their donors.
- All six saved Viper reload recipes now compose. A disposable actual export/reimport
  compared the assigned alternate with the original `mag_out`: both player/weapon takes
  span 105 frames at 30 Hz (3.5 s), while the weapon magazine track differs by up to
  33.2763 units. Player tracks are unchanged, consistent with the edited magazine motion.
  Both source action data and the saved blend's SHA-256 remained unchanged.
- Donor FPS is established before generation, not implicitly halfway through FBX import.
  Validate/Export All preflight all recipes before animation writes; unsafe recipes now
  block instead of being reported as successful-looking skips.
- The initial saved project had genuine canted-transition mode differences: both arm
  `IK_FK` controls were 1 in `idle` and 0 in `idle_canted`. The user subsequently matched
  these controls. The remaining metadata-only blockers are resolved by the follow-up below.
  Genuine mode differences still block, and Arsenal does not silently edit source keys.
- Native montages are not necessarily one sequence: Viper reload also contains renewal,
  and aimed fire has a non-unit segment playback rate. The new strict timing writer
  reflows contiguous full clips independently, preserving positive native rates and
  section/notify proportions, with ownership checks, external backups and rollback.
  Six disposable player/weapon montage fixtures passed native write/reload/save,
  changed-duration/repeated import and forced-readback-failure rollback. All six passed
  independent fresh-process reference, timeline, event-count and slot readback after an
  explicit asset-registry rescan; the initial cached registry did not discover the new fixtures.
  Never save a loaded, shortened montage before
  reading its on-disk timing: Unreal clamps sequence bounds and some event links on load/save.
- Focused validation passed 130 Blender tests on each of 5.2.2 and 5.3, plus 177 plain-Python
  timing/import/setup/notification tests. Gameplay motion/event alignment remains outstanding.
  Successful Python assertions reached `MAPPING_TIMING_PROBE_COMPLETE` and
  `MAPPING_TIMING_FRESH_READ_COMPLETE`; process exit 1 also contained existing DDC/DLC1
  startup errors. Disposable timing assets and scratch helpers were removed after verification;
  JSON/log/FBX evidence remains outside the checkout. No real mod or saved blend was changed.

### Imported weight-lock metadata validation (2026-12-03)

- The original Viper skeletal-mesh FBX contains Maya's `lockInfluenceWeights` flag,
  previously retained on the imported weapon and Rigify `Weapon` bone. FBX custom-property import,
  Rigify property copying and property-inclusive baking preserve such attributes; the
  saved file cannot establish which edit first keyed it on only some authored actions.
- Pose-mode checks incorrectly classified every non-transform channel as a rig control.
  Keying Idle to match Idle Canted merely propagated the metadata requirement into nine
  aimed-fire/fire-mode/empty-click/aim-transition recipes. Both failure states were reproduced.
- Recipe channel extraction now excludes this exact bone property when no driver references
  it. Driver references on the rig and other datablocks preserve strict validation.
  Other custom controls, IK/FK, constraints and object channels remain guarded.
  Source properties/keys are neither deleted nor rewritten.
- Reusable-offset signatures include the metadata classification, invalidating stale
  validation payloads and offsets whose property becomes driver-controlled. Earlier advanced
  offsets need recomputing once; Action Mapping recipes recompute automatically.
- All 43 actual saved Viper plans now pass recipe preflight both before and after the
  unsaved Idle-key workaround. Source-action fingerprints, the saved blend hash and all
  80 existing planned output files remained unchanged; temporary actions were cleaned up.
  Focused variants/families/IK regression suites passed 133 tests on each Blender 5.2.2
  and 5.3, including unchanged real-mode rejection and local/external driver guards.
  This verifies recipe preflight, not a new export, ZoneKit import or gameplay acceptance.
- Future weapon/attachment and animation FBX imports now remove this exact property from
  newly imported objects, object data, bones and pose bones, plus matching imported
  animation channels. Other properties/keys and pre-existing scene data are preserved.
  Existing projects are not migrated; the recipe exception remains for those projects.
  Import/retarget/variant suites passed 70 tests on each Blender 5.2.2 and 5.3, with two
  unrelated optional external-fixture cases skipped on each.
  A disposable real Viper mesh import removed all 14 metadata properties through both
  FBX entry points while preserving all 13 bones' hierarchy and rest matrices. The source
  FBX was unchanged; no user blend was opened or saved.

### Stage blending timing foundation (2026-12-03)

- Accepted [blending design](<../Animation Blending Brief.md>): independent per-recipe timelines
  supersede the shared-pair overlap proposal. Fit new/existing mappings proportionally to
  donor duration, then permit explicit stage moves, resampling, held gaps and two-stage
  crossfades. Generated preview and export share the evaluator; unresolved captured-event
  timing blocks export only in opt-in custom event mode. Default exports reuse native
  timing proportions. Preserve source actions and saved timing edits.
  Combined pose offsets and editable native NLA layouts are deferred.
- Temporary stage recipes now capture authored action/slot identities, channel fingerprints,
  source frame ranges, nominal output ranges and generation FPS. Fingerprints detect source
  edits without modifying source actions. These ranges do not establish original native
  reload subranges or notify ownership.
- The self-contained `uasset_patch.StageTimeMap` foundation maps explicit sequence-local
  source ranges to target ranges. Opt-in montage retiming converts links through each native
  clip's positive playback rate, including notify states spanning native clips. Missing or
  ambiguous ownership, invalid ranges, mismatched durations, reversed section order and
  reversed/collapsed notify states fail without writing a package.
- Maps must match the verified original package's SHA-256. Reusing an already retimed
  package is rejected when its bytes changed, including internal-event-only changes at
  unchanged total duration. Future importer integration needs preserved original baselines;
  action names or equal durations are not adequate provenance.
- Default length-only retiming remains proportional. With custom event mode enabled,
  saved custom timelines export complete reviewed notify/state positions captured from original mod-owned montage packages.
  Explicit event editing currently supports single full-clip segments; native clip rates,
  event identities and payloads are preserved. Package fingerprints and the external
  accepted-import journal reject outside edits and avoid repeated-import drift.
- Validation: 186 plain-Python timing/import/setup/notification tests and 134 focused Blender
  tests on each of 5.2.2 and 5.3 passed. Read-only Viper checks passed all 43 plans and verified
  fingerprints/ranges for ten stage-based outputs at 30 Hz. Saved blend, source action data
  and existing export files were unchanged; temporary actions were removed.
  The new mapping path has serialized-fixture coverage, not native editor/gameplay acceptance.
- Source-stage ranges are not native event ownership. In custom event mode, artists explicitly review captured
  events, including contacts/sounds, for each custom recipe. Timeline edits invalidate
  review; source-action edits are fingerprinted and require renewed confirmation.
- One-handed/Deadeye pistol reloads remain distinct authored donor mappings rather than
  guesses from ordinary two-handed stages. AnimBP routing and existing grip-curve timing
  remain separate gameplay checks.
- Timeline/event integration regressions currently pass 149 tests on each of Blender
  5.2.2 and 5.3.0, including exact 42-frame FBX duration, source preservation, saved
  snapshots/review fingerprints, live preview, scrubbing, registration/reload and
  graphical-editor interaction helpers. Another 224 plain-Python setup/timing/import/notification
  tests cover equal-duration explicit edits, repeated imports,
  outside-edit/dirty-package rejection, dependent montage capture and rollback.
  Automated interaction-helper coverage is not visual UI or gameplay acceptance.
- Disposable native Viper player reload validation passed explicit unchanged-duration
  edits with crossing notify positions, repeat imports, forced reload-failure rollback,
  and a fresh-process reimport/readback. Native reload sorts notifies by time; verification
  now follows stable event GUIDs and compares payload multisets instead of array order.
  Original donors remained clean; disposable packages and their test journal were removed.

### Viper runtime regression retest (2026-12-03)

- Historical report: the 2026-12-07 mesh-visibility follow-up above supersedes
  the first-person hiding observations in this section.
- Initial gameplay report: default attachments still remain in first person; inspect
  raises the character's head; magazine removal/insertion changes the camera while
  reload start/end are correct; aim/canted transitions distort fingers and miss the
  authored final pose; idle hands lag the gun during horizontal look movement.
  These reports supersede any implication that correct standalone poses closed runtime
  composition or first-person hiding.
- Confirmed a sparse-stage defect in the saved Viper: `mag_out_alt` and `mag_in` omit
  torso/spine/head channels, whereas Idle and reload start/end key their calibration.
  Their Camera control keys rotation but omits location. Actual old player FBXs put
  `jnt_camera` at Z=0 during magazine stages (and throughout tactical reload), versus
  Idle's Z=160.338 cm, exactly reproducing the floor-camera report.
  Legacy rest fallback changed head height from about 151.535 to 162.746 cm and changed
  its orientation. Read-only native sequence evaluation reproduced the same middle-only
  head-pose change in reload and throughout tactical reload.
- Stage recipes now fill missing channels from the configured Idle's first frame.
  Explicit stage curves win; channels not in Idle retain the existing rest/FK defaults.
  Stateful stage recipes use their base Idle before applying the existing pose delta.
  Reference data participates in generated fingerprints and temporary provenance.
  Source keys, authored durations, native additive settings and world assembly are unchanged.
- Validation: 135 mapping/variant/IK-export tests passed on each Blender 5.2.2 and 5.3.
  All 43 Viper plans passed preflight. Both actual reload recipes exported and reimported
  in an external disposable folder with head height within 0.001 cm of calibrated Idle
  at five points each. Their actual camera bones stay at Z=160.338 cm at all five samples,
  with zero displacement from exported Idle instead of the old Z=0 middle section.
  The saved project and normal export folder were not written.
  Subsequent gameplay retest confirmed reload now looks correct with no strange
  camera movement. This closes the reported reload camera regression.
- The proposed Standard Stock, Buttcap and Solid Stock SIDs are correct for the current
  namespace. The actual generated Standard Stock list already contains Solid Stock,
  Folding Stock and Buttcap; default handguard/barrel lists are present too. A list
  must not name its own owner. No speculative null-tail padding or framework/type
  changes were applied. Resolved inherited static-part tails still need safe verification.
- Read-only native inspection confirms inspect already has mesh-space additive settings
  against the owned Idle and its raw head pose matches Idle. Merely repeating the previous
  additive flag repair is not a confirmed solution. Inspect, aim/canted finger composition,
  and idle look-sway hand contact were open at that time.
  The loaded ordinary Aim transition endpoint matches the loaded Aim sequence's sampled
  hands/index-finger joints within 0.00005 cm and 0.00013 degrees. This does not establish
  Blender parity or correct layered runtime playback, and does not close the canted report.
  Partial native readback also found no RAW/COMPRESSED difference in sampled camera,
  head and hand transforms across eleven clips, including inspect and the Additive-folder
  idle companions. The auxiliary probe later stopped at a nonexistent guessed companion
  for an idle-ending transition; this is not a full native regression pass or retail proof.
- Retest after reloading the add-on, Export All, importing the regenerated script and
  repackaging. Do not repair this sparse-stage defect by keying over the user's source clips.

Inspect weapon root-lock follow-up (2026-12-03):

- The later gameplay report leaves inspect open: the gun and both hands rise
  together immediately, rather than only the head moving during the authored motion.
  Correct player mesh-space additive settings against owned Idle are present.
- Read-only native comparisons found no large retargeting offset, no RAW/COMPRESSED
  discrepancy, and no inspect-specific weapon coordinate convention. Weapon Idle,
  inspect and working reload share the donor's root/hand calibration. The weapon
  Blueprint's DefaultSlot path does not justify converting weapon inspect to additive;
  working reload is also non-additive.
- Found a concrete missing playback setting: working weapon Idle/reload/equip have
  `force_root_lock=True`, `root_motion_root_lock=REF_POSE` and root motion disabled;
  freshly imported weapon inspect has the same reference mode but forced locking off.
  Native mesh-aware readback shows `jnt_wpn_vip` tracks (18.35, 6.559, 147.534) cm,
  whereas the actual weapon mesh reference root is (0, 0, 0). An unlocked root is
  therefore a strong explanation for the immediate whole-weapon upward displacement.
- Inspect import now copies the three root-motion settings from the compatible,
  non-additive mod-owned weapon Idle, verifies readback and saves only changed inspect
  settings. It does not hard-code a Viper height or force every weapon to one lock mode.
  Weapon additive mode, raw authored poses, source keys and timing remain unchanged.
  Existing inspect assets are repaired on re-import as well as fresh imports.
- Focused tests cover locked/unlocked donor contracts, repeated import, unchanged
  additive mode/reference/duration and explicit readback/save failures. The disposable
  native inspect regression now creates a weapon Idle reference and checks root settings.
  All 175 plain-Python setup/import/completion-notification tests passed; the changed
  Python files pass syntax checks and the worktree passes `git diff --check`.
  The current live probe was read-only; the new disposable fixture has not yet been run.
  A separate read-only commandlet stalled during startup and was stopped; the probe
  completed in the already-open editor instead.
- Raw AnimPose samples still expose the tracked root on already-locked working clips,
  so those samples alone do not validate runtime root locking. Re-export the regenerated
  importer, import and package, then verify inspect entry, movement, exit and interruption
  in game. Do not mark inspect fixed until that retest. Aim/canted composition and
  Viper idle look-sway hand contact remain open.

Static mesh naming collision after restoring ammunition (2026-12-03):

- Read-only inspection of the saved Viper found `SM_smg_vip_mag_full` weighted to
  `jnt_clip_base` and `SM_smg_vip_mag_full.002` weighted to `jnt_bullet` and
  `jnt_bullet_shell`. Both normalize to the same exported static mesh name.
  These are differently weighted objects, not evidence of an unwanted duplicate magazine.
- Collision errors now list every conflicting source object/bone part beside its output
  name and recommend distinct names for intended meshes, not indiscriminate deletion.
  Renaming the ammunition object to `Viper_ammunition` in a disposable Blender 5.3
  process clears static preflight with 33 planned outputs, without saving the user's
  blend or writing FBXs. All nine static-export regression tests pass on Blender 5.2.2;
  syntax and whitespace checks pass. The subsequent export succeeds; the user's later
  main-mesh merge supersedes the proposed separate-object rename.

Inherited mesh-list replacement research (2026-12-03):

- The user will merge the restored bullet/shell geometry into the main weapon mesh
  for the next export, so those joints participate in the generated part list.
  This is not a permanent solution to shorter lists inheriting a donor tail.
- The supplied [CFG reference](https://modding.wiki/en/stalker2heartofchornobyl/developers/ConfigFiles)
  describes `{bskipref}` as ignoring the original property, but explicitly calls the
  operator semantics inferred. Current export already emits that flag on
  `WeaponStaticMeshParts`; adding it again does not establish a fix.
- [Independent loader research](https://github.com/noahsemus/stalker2-immersive-fixes/blob/main/harness/docs/cfg-reference.md)
  documents plain-node replacement, `{bpatch}` merging and `removenode` deletion.
  Test replacement/removal on a disposable mod-owned inherited setup, checking the
  resolved list has exactly the exported entries and that unrelated donor settings
  survive. Patch/reference-resolution order remains unverified for this case.
  Do not test by modifying the shared base-game weapon or by adding arbitrary null meshes.
- If scoped patching cannot remove inherited entries, a complete resolved mod-owned
  setup without parent inheritance is the structural alternative; it must retain all
  donor fields, including ones not exposed in Blender. No exporter change or native
  clearing test has been made from this research alone.

Latest Viper offline build audit and source repair (2026-12-03):

- The exported and installed general-setup CFGs are byte-identical and now contain seven
  main parts: offset, bolt, bullet, bullet_shell, clip_latch, level_selector and trigger.
  The saved weapon inspect has forced root locking enabled, the player inspect retains
  mesh-space additive playback, and both saved Idle sequences have the new one-frame
  duration (1/30 second). These establish that the earlier fixes reached saved assets,
  not that inspect or aim/sway playback is accepted in game.
- Fixed numeric FName reconstruction in the offline package import reader: Unreal stores
  a numeric suffix separately, with number 10 meaning `_9`. Discarding that number
  misreported valid `mat_9`/`mat_11` imports as missing `mat` and could also misidentify
  numbered montage references. Raw name-table strings, indexes and package bytes are
  unchanged. A failing binary-table regression now covers unnumbered names, `_0` and `_9`.
  All 171 focused timing/import/setup tests pass.
- The corrected native reference audit parses all 236 Viper packages with no dangling
  imports or skipped packages. Remaining donor curve and unchanged fire-mode Idle
  references are not established defects. This audit does not inspect CFG references.
- A separate check of all 34 mod-owned CFG asset references found one genuine missing
  asset: `SM_wpn_arsenal_vipermod_vipercustom_SM_bullet_shell`. Neither its FBX nor its
  native package exists, despite its CFG entry. Read-only Blender 5.2.2 and 5.3 checks
  explain why: all 136 shell vertices have weight 1 in both `jnt_bullet` and
  `jnt_bullet_shell`; every shell face therefore exports with the bullet part.
- Export preflight now blocks positively weighted main parts that own no faces, naming
  the object, rig bones and game joints before any outputs are written. It ignores
  zero-weight assignments when assigning faces. Importer generation also rejects any
  missing planned static FBX instead of silently omitting it from the manifest.
  Regressions cover overlapping influences, loose vertices, zero weights and preserving
  old importer/output files on failure. All 43 focused Blender 5.2.2 static/export-safety
  and dependent manifest tests pass; changed Python files pass syntax checks.
- Verified the exact source repair in memory on Blender 5.3: remove those 136 shell
  vertices from `jnt_bullet`, retaining `jnt_bullet_shell`. Preflight then passes with
  34 planned static outputs, including separate 478-face bullet and 268-face shell parts.
  This probe did not save the blend, write FBXs or modify the real mod/package.
- Also found a real material follow-up, not an unused-slot warning: the small stock has
  218 faces using `mat_12.004`, whose imported slot resolves to Engine WorldGridMaterial.
  The correct intended material/texture needs author review. Do not remove that slot
  as unused or guess an artistic replacement. Its `mat_9`/`mat_11` slots do resolve to
  owned materials after correcting the audit reader.

Next Viper acceptance sequence:

1. In the saved project's main `Viper` mesh, deselect all vertices, select only the
   intended shell geometry (the current shell group has 136 positively weighted
   vertices), then remove those vertices from `jnt_bullet`, not from `jnt_bullet_shell`.
   Keep the shell geometry and its shell weight. Confirm the bullet and shell now own
   separate faces. Review the small stock's `mat_12.004` faces/material.
2. Reload the add-on and Export All. Confirm both ammunition FBXs exist and the new
   importer includes every planned static mesh. Import that fresh script in ZoneKit
   and resolve material warnings before packaging again. After Package Mod finishes,
   run Prepare Release and install the verified release output, not the editor package.
   No packaging or release preparation was launched by this offline investigation.
3. Use a fresh weapon instance in a disposable save. Check inspect entry, motion, exit and
   interruption. Inspect remains pending despite its corrected saved root-lock flags.
4. Check ordinary aim and canted transitions/endpoints/fingers; then horizontal look-sway
   while idle and hand contact with the gun. Correct standalone/FBX endpoints are not
   runtime acceptance. Reload camera motion is already gameplay-accepted; smoke-test
   reload and jam ammunition visibility after the shell repair.
5. Check every intended technician attachment choice, installation completion and
   exclusions. A seven-entry source CFG is not proof of count-independent replacement
   of the donor's nine-entry list. If default pieces persist, verify resolved inheritance
   using a disposable native fixture before changing CFG clearing semantics.

Blender endpoint checks after idle-key cleanup (2026-12-03):

- Read the Viper saved at 22:36:43 in a separate Blender 5.3 process. Idle, Aim and
  Canted Aim each contain only frame 1, with no animated curve values. All 43 plans
  build without planning errors. Four generated transitions match their intended first
  source/target poses: mapped pre-FBX endpoint errors below 0.00008 cm and 0.00034 degrees,
  including the fingers.
- Found and reproduced a separate export defect exposed by these legitimate single-frame
  poses: a zero-duration FBX contains no animation take and reimports as the rest skeleton.
  The three pose exports lost their authored transforms while transition FBXs remained
  animated. This is not proof of what caused an earlier packaged runtime report.
- Export now repeats a single-frame action's sampled pose over a one-frame hold,
  without editing the source or sampling beyond its range. Multi-frame
  actions and generated transition durations are unchanged. Existing source-code cache
  fingerprints invalidate old outputs automatically.
- Actual Viper proof exported seven plans / eleven FBXs to a disposable folder and
  reimported every output. All three pose exports now have animation takes. At both ends
  of all four transitions, player finger-joint differences from the corresponding exported
  pose are below 0.00023 cm and 0.00040 degrees; ordinary weapon endpoints are below
  0.00003 cm and 0.00005 degrees. Canted transitions/pose are player-only by design.
- Full-skeleton parity is not claimed: donor-derived helper/socket transforms differ
  between clips. Examples include `jnt_l_weapon`, `jnt_r_weapon`, `jnt_second_weapon`
  and IK-hand helpers; canted versus Idle IK-hand differences reach about 3.53 cm /
  20.34 degrees. Export explicitly preserves unmapped donor weapon sockets, so changing
  these requires a verified native contract, not forcing every bone to match. This is a
  concrete next lead for layered runtime hand contact, not a confirmed gameplay cause.
- Validation: the new single-frame FBX regression failed before the repair; 136 focused
  mapping/variant/IK-export tests pass on each Blender 5.2.2 and 5.3. Syntax checks pass.
  Source action fingerprints are unchanged after both comparisons and actual exports.
  The saved blend, normal exports, packaging build and ZoneKit assets were untouched.
  Reload the updated add-on and re-export/reimport before testing this new repair.

### Viper upgrades and replacement visibility

The earlier 3D mesh-hiding reports in this section are superseded by the user's
2026-12-07 report that mesh visibility appears fixed. Separate upgrade availability,
image-layer and grip-playback issues remain open.

Grip and magazine UI follow-up (2026-12-04):

- The four planned magazine switches only record manifest metadata; they do not
  implement gameplay. Their controls were removed from the UI; saved properties
  remain for compatibility. Ordinary magazine/reload support and PP inspect are
  separate.
- Referenced magazines now always expose weapon-layer image controls and export their
  saved layers regardless of the old opt-in. Export All preflight requires both layers;
  standalone artwork and meshes remain owned by the referenced item. The saved Viper's
  two referenced magazines already have correctly sized inventory and upgrade images;
  a read-only Blender check left the project hash unchanged.
- Traced the exported native player-layer graph: `WeaponUnderbarrelIdleLayer` selects
  the grip branch using `WeaponData.FirearmData.IdleType`, and its arm/hand blends
  depend on `LeftHandCurveValueInverse` and `bIsLeftHandIdleUnlocked`. The saved Viper
  grip sequence has a distinct left-arm pose and valid references, but those facts do
  not establish the values of these runtime gates. A new read-only ZoneKit commandlet
  stalled during startup before running its curve probe and was stopped. Grip playback
  and cross-slot image replacement remain open; no animation graph, shared skeleton,
  user blend or mod asset was modified.
- The user found that M16's weapon AnimBP selects default, grip and grenade-launcher
  weapon idle poses by `FirearmData.IdleType` before `WeaponIdleCached`, whereas Viper
  uses its ordinary idle directly. The user is editing a mod-owned Viper graph, but
  Arsenal previously produced no corresponding Viper weapon `idle_grip` sequence.
  Synthetic grip export now requires and writes both donor halves; the generated
  importer rejects an incomplete pair while continuing to bind the player sequence.
  The graph change remains manual and gameplay activation is unverified.
- A disposable Blender 5.3 export of the saved Viper grip action produced both FBXs.
  On reimport the weapon `jnt_l_hand` target differed from ordinary Idle and aligned
  with the exported player hand within 0.000039 Blender world units. The source blend
  hash was unchanged. This does not verify ZoneKit import or gameplay composition.
  The animation-family suite passed 66 tests each on Blender 5.2.2 and 5.3; 179
  setup/import/notification/runtime-probe tests passed in plain Python.
- A read-only native commandlet confirmed that `AnimInstancePlayer` exposes the
  firearm idle type, left-hand blend gates and active collection to Python. The Viper
  exported idle and grip sequences have no float animation curves, as do the inspected
  vanilla Viper idles; that observation alone does not establish runtime gate values.
  Added a read-only PIE trace for those gates and references; live capture and grip
  playback still need verification. A separate commandlet successfully sampled the
  native player animation class default object and verified the editor game-world and
  Slate tick APIs; both commandlets exited 1 because of the existing Cloud DDC Host
  and S2_DLC1 startup errors despite their scripts completing successfully. Four
  plain-Python probe tests passed.
- Image/CFG suites passed 114 tests on each Blender 5.2.2 and 5.3; Export All/IK
  regressions passed 27 tests on 5.3. The 175 plain-Python setup/import/notification
  tests also passed.

Viper grip reference follow-up (2026-12-09):

- The user reports that checking `Is Unlocked` on the player equip's
  `Unlock Left Hand Idle` notify fixed grip idle. The earlier failed test had
  left that flag unchecked. The saved notify is at approximately 0.144 seconds.
- The user adjusted and tested all four Viper reload variants with the grip.
  Their saved player and weapon montages have distinct `left_hand_curve` timings;
  for example the full player reload returns to zero at approximately 3.442 s
  of 4.6 s, not at the montage end. The supplied weapon graph selects
  `FirearmData.IdleType`, and its post-slot `jnt_l_hand` grip blend is weighted by
  `FirearmData.WeaponLeftHandCurveValueInverse`.
- For future automatic initialization, preserve existing curves and scale the
  appropriate player/weapon Viper variant's timing to each new montage length.
  These are starting points, not proof of stage correspondence; the user must
  check and adjust them in ZoneKit. Saved editor adjustments must survive reimport.
  The importer now initializes missing curves on recognized Viper-style full,
  tactical, increased and increased tactical montages only when a grip pose is
  exported. Existing curves are left untouched; other reload names are reported.
  ZoneKit's Python key-creation API produces linear keys, not Viper's original
  interpolation/tangents. The result requires editor adjustment and gameplay
  verification. Existing import scripts must be regenerated.
- Saved reference curve keys (seconds, values in parentheses), read from the
  mod-owned montage packages without modifying them:

  | Variant | Length | Player `left_hand_curve` | Weapon `left_hand_curve` |
  | --- | ---: | --- | --- |
  | Full | 4.6 | 0(0), 0.2(1), 3.24167(1), 3.44167(0) | 0.01667(0), 0.21667(1), 2.69167(1), 3.375(0), 4.63333(0) |
  | Increased | 4.9 | 0(0), 0.2(1), 4.6(1), 4.8(0) | 0(0), 0.2(1), 3.15833(1), 3.475(0) |
  | Tactical | 1.73333 | 0(0), 0.2(1), 1.54167(1), 1.74167(0) | 0(0), 0.2(1), 1.49167(1), 1.69167(0) |
  | Increased tactical | 1.8 | 0(0), 0.2(1), 1.58333(1), 1.78333(0) | 0(0), 0.2(1), 1.575(1), 1.775(0) |

  Some final keys are beyond the saved montage length. Keys alone do not describe
  the interpolation and tangents; copying only these values is not an exact
  reproduction. Actual gameplay with the generated curves remains unverified.
- A disposable native regression created a curve using a mod-owned skeleton, kept
  an edited key on repeated initialization and verified it after a package reload
  and a fresh ZoneKit process. Both commandlets reached their Python pass markers
  but returned exit 1 with the installed kit's separate startup errors. Test assets
  were removed after ZoneKit exited; the Viper equip package's hash was unchanged.
- A separate disposable native notify test saved and reloaded the correct unlocked
  action, but the cached event name was `ToggleTwinMagazineShift`; the notify's
  dynamic name was `UnlockLeftHandIdle`, and the event array is protected from
  Python. Runtime effects and an accurate cached label are not verified. The
  importer therefore does not create that notify and warns to check it manually.
  Weapon AnimBP graph automation also remains manual.
- A read-only graph API probe on the installed ZoneKit 5.5.4 found the AREV
  AnimGraph and enumerated 61 animation nodes with
  `AnimationLibrary.get_nodes_of_class`. The graph's `nodes` property was
  protected and the root node's `pins` property was not exposed. The available
  `BlueprintEditorLibrary` had no node-text import or pin-connection methods.
  The packaged editor executable also did not export `FEdGraphUtilities`
  functions. Clipboard text therefore does not by itself provide a verified
  Python graph-editing path. A compatible native helper or another supported
  editor API still needs investigation; do not overwrite existing Blueprints
  with a donor graph. The probe completed, though the commandlet returned 1
  with the existing Cloud DDC and asset-domain startup errors.

Viper gameplay follow-up (2026-12-04):

- Retest after the user connected the second `WeaponIdleCached` input and enabled Force
  Root Lock on the weapon grip sequence: the raised hands are fixed, and installing
  Short Barrel changes the grip pose. The resulting pose still differs from Blender.
  Selection of at least part of the grip path is working; the active player blend
  weights, IK and resulting gameplay pose remain unverified. Canted-pose distortion
  may have a related composition cause but this has not been established.
- The user reports the left hand broadly reaches the short barrel and remains attached
  when turning, but the thumb is misaligned and appears similar to ordinary idle.
  Read-only reimport of the 19:20 grip FBX and 19:18 ordinary Idle FBX found left-thumb
  local rotation differences of approximately 44.23, 21.42 and 87.25 degrees across
  the three thumb joints. The authored grip thumb is therefore present in that exported
  FBX. The native player graph separately gates the left-hand blend; whether it is
  retaining the ordinary thumb at runtime is still a hypothesis, not a measured value.
- The user tested an exaggerated grip pose and reported unchanged gameplay. The
  21:57 grip FBX's left-thumb rotations differ from the earlier grip export; its
  third joint's angle relative to ordinary Idle changed from 87.25 to 18.48 degrees.
  The user confirmed the exaggerated thumb was visible in the imported ZoneKit
  player grip sequence. This supports investigating runtime pose selection/blending,
  but does not establish which layer supplies the visible thumb. The next control is
  to exaggerate ordinary Idle instead, in a disposable copy, and compare gameplay.
- The user then tested an exaggerated ordinary Idle with the standard grip pose. The
  in-game thumb more closely matched the exaggerated ordinary Idle, supporting an
  ordinary-idle contribution to the visible hand despite the grip-equipped arm pose.
  The player graph separately gates the hand blend with `bIsLeftHandIdleUnlocked`;
  its runtime value and the cause of the contribution remain unverified. The saved
  mod collection references its player equip montage, whose serialized events are
  MotionAudioEnveloper, HandIK and PlayerAction, with no WeaponAction event. A
  read-only ZoneKit comparison found the same events on vanilla Viper, but both M16
  and AREV equip also send `WeaponAction.UNLOCK_LEFT_HAND_IDLE` after HandIK.
  This is a strong diagnostic lead, not proof of the runtime gate's value or a fix;
  verify the notify on a disposable copy and then in gameplay before automating it.
  A disposable Viper equip copy saved an added unlock action 0.139589 seconds in,
  preserving the source sequence and existing event times. Its cached notify name
  still read `ToggleTwinMagazineShift` after setting the action, so this is not yet a
  validated automation method. ZoneKit crashed while deleting the disposable copy;
  its leftover file was removed after exit. No gameplay or source-mod changes were made.
- The user tested an unlock notify on the Viper player equip montage in game and
  reported no grip-pose change. A later AREV weapon-graph export shows a second use
  of the weapon grip sequence after `SlotsCached`: a `jnt_l_hand` layered blend
  controlled by `FirearmData.WeaponLeftHandCurveValueInverse`, selected for Grip
  before the graph output. The older saved Viper graph exports its slot directly
  to the output, without that layer. The saved Viper graph predates the user's
  second cached-pose connection; current wiring and runtime effects remain unverified.
  This weapon-side target blend may affect IK, but does not directly set player fingers.
- After the user added the extra AREV-style weapon grip wiring, idle still looked
  incorrect, and during reload the hand stayed in the grip while the magazine moved.
  The user copied AREV's `left_hand_curve` to the Viper reload montages and reports
  that reload now works correctly. This does not establish a fix for static idle or
  identify the runtime player-hand gate; gameplay confirmation remains required.
- A read-only native comparison found the saved Viper collection binds both player
  grip fields to the mod-owned pose, whose saved thumb tracks differ from ordinary
  Idle. The saved weapon equip already has `UNLOCK_LEFT_HAND_IDLE`; the saved player
  equip does not, although its disk state may not represent the user's notify test.
  The player graph uses `bIsLeftHandIdleUnlocked` to weight the grip hand separately
  from the arm, then runs weapon-targeted hand IK on the non-busy branch. These
  static facts do not reveal the active collection or blend weights in gameplay.
- The user's updated Viper graph routes `BaseIdle` through `LeftHandSlot` into
  `SlotsCached`, and selects the mod-owned weapon grip sequence both for
  `WeaponIdleCached` and the post-slot `jnt_l_hand` blend, as in AREV's Grip
  path. Both offset-aim blend inputs also use `WeaponIdleCached`. This rules out
  the previously observed slot-source error in the copied graph, but does not
  prove that the copied graph is the packaged runtime graph or fix player fingers.
- Latest retest: the standard weapon and Folding Stock plus SD Barrel work, including
  inspect. Tactical reload remains faster than desired given the authored magazine stages.
  With or without Short Barrel, canted aim has a pinky/wrist mismatch and an odd final
  return frame. Short Barrel and Standard Barrel still overlap in both images.
  With Short Barrel fitted, the hands rise immediately on equip; normal aim works.
  After using canted aim, releasing aim returns to ordinary rather than grip idle.
  The user had replaced the M16 placeholder with the imported Viper weapon grip pose.
- The user confirmed the weapon Idle has Force Root Lock enabled, root lock Ref Pose,
  and root motion disabled; the newly imported weapon grip pose differs only in Force
  Root Lock being disabled. This reproduces the playback-settings mismatch previously
  corrected for inspect, and is a plausible cause of the rising weapon/hands, not yet
  proof of the gameplay cause. The importer now synchronizes synthetic weapon-grip
  root settings from the compatible, mod-owned weapon Idle and validates readback.
  Re-export, run the regenerated importer and repackage before retesting. The real Viper
  paths pass manifest validation without changing the saved blend; 67 animation-family
  tests pass on each Blender version and 182 setup/import/notification/probe tests pass.
- The user also found and connected a second `WeaponIdleCached` use to input B of the
  offset-aim two-way blend. This is a plausible lead for the canted-state-dependent
  return but remains unverified in game. The add-on does not modify the Blueprint.
- Before upgrades, both images, full reload including the edited magazine removal,
  and inspect passed. Tactical reload looks correct with minor expected sound timing
  work. The dropped models look correct.
- Full stock and railed handguard replace their defaults correctly in 3D and both
  images. Folding stock also works, but Short Barrel leaves Standard Barrel in
  both images, does not select the authored grip idle at idle/reload boundaries,
  and the left hand lags when turning. SD Barrel and Buttcap images and effects
  passed; the missing standard barrel in 3D may be project configuration.
- Removing either magazine through the inventory right-click menu crashes, both
  with the weapon equipped and unequipped. The default magazine also appears as a
  blank, attachable inventory item. The installed setup explicitly exports its referenced
  `GunViper_MagDefault` with `bHiddenInInventory = false`, whereas vanilla Viper
  uses `true`. The exporter now writes `true` for owned and referenced preinstalled
  magazines, as its UI already promises. Re-export/import/package and test on a fresh
  weapon; existing scripts and packages are unchanged. This corrects the observed
  configuration mismatch but is not yet a proven crash fix.
- The two latest retail crash reports have the same unsymbolicated access violation
  reading address `0xc`; they do not identify a magazine function or establish its
  cause. Do not remove detach clips or change shared game assets speculatively.
  Short Barrel is a native Grip in the Handguard slot, while Standard Barrel occupies
  the framework Barrel slot. Hide lists hide 3D meshes, not image layers; resolving
  both replacement and grip behavior needs a verified multi-part/slot design and
  runtime activation/composition evidence.
- The new magazine regression failed before the flag correction and passed afterward.
  All 56 CFG tests passed on Blender 5.2.2 and 5.3; 175 plain-Python setup/import/
  notification tests passed. No Viper project or mod assets were modified.

Inventory preview usability follow-up:

- Enlarged square icon frames left large vertical gaps around widescreen canvases.
  The attempted native texture-preview replacement was withdrawn: it tiled the image,
  exposed transparency over the underlying viewport and shares a render buffer per editor
  area, so it cannot faithfully display multiple PNG previews here.
  The user approved compact thumbnails plus **Open Preview**, which opens the actual
  full-resolution packed image in a separate Blender Image Editor, fitted with colour/alpha
  and pinned to the chosen image. The original working editor is not replaced.
  No PNG export, source-image edits or rerenders are required.
  Unused experimental texture wrappers are cleaned up without removing the packed images
  or textures explicitly adopted elsewhere. Source alignment margins and export sizes remain.
- The user confirmed **Open Preview** works. Restored the original side-by-side inventory
  and upgrade cards instead of full-width stacked cards to reduce wasted horizontal space.
  Standalone item images remain below, and every card keeps Open Preview.
  Native thumbnail widgets still use square display space; source canvases are
  not cropped or resized to fill that space.
- Halved the native thumbnail area from six to three UI units to conserve vertical space,
  including standalone images and custom upgrade illustrations. Inline images are smaller;
  packed source dimensions and the full-resolution Image Editor remain unchanged.
- Removed the duplicate **Save PNG Copy...** and **Edit PNG Copy...** buttons at the user's
  request. Open Preview exposes Blender's native **Image > Save a Copy...**, **Save As...**
  and **Edit Externally** instead. PNG copies should use RGBA and stay outside the checkout.
  The preview explicitly shows its header so those menus remain accessible even when
  the originating editor's header was hidden.
  Edit Externally needs a configured application and a valid disk path; Save As establishes
  that path, while Save a Copy retains the original path. Edited files return through
  Select Image. The existing copy operator remains registered for compatibility.
- Reviewed the linked GPU shader example and current API: GPU drawing supports arbitrary
  rectangular textures, but the example installs a fixed-coordinate WINDOW/POST_PIXEL
  viewport overlay, not a widget in a scrolling UILayout card. Larger GPU-rendered inline
  previews remain unimplemented; a renderer alone does not solve panel anchoring/layout.
- Fixed the follow-up blank Images panel: the initial thumbnail migration wrote
  `ImagePreview.image_size` during panel drawing, which Blender rejects as a read-only
  context. Thumbnail updates now run through one deferred refresh outside drawing.
  Pending requests are coalesced, tolerate renamed/deleted images and
  are cancelled when the add-on is unregistered.
- Validation before the height-only follow-up: 106 inventory and attachment/upgrade tests passed on each of Blender 5.2.2
  and 5.3. Focused cases cover current thumbnail pixels, old-thumbnail refresh,
  read-only drawing with a real region context, deferred refresh/cancellation,
  Image Editor setup/fit with an actual native space, full packed-image selection,
  unchanged original editors, compact side-by-side cards with standalone images below,
  window/fit failure reporting, withdrawn-wrapper cleanup,
  full-resolution PNG/alpha output, preserved source data and external-open/write failures.
  External application launches are mocked; Photoshop integration and interactive layout
  acceptance of the restored compact cards remain to be checked in the artist's configured
  environment; the separate Image Editor preview has been confirmed working by the user.
  The height-only follow-up passed both focused UI wiring/layout tests on each Blender
  version; its interactive spacing still needs visual acceptance.
  The preview-only button/header follow-up passed four focused card, selection and native
  Image Editor tests on each version. Python syntax and whitespace checks passed.

Latest follow-up gameplay report and read-only diagnosis (2026-12-03):

- Folding Stock and Short Barrel technician installation succeeded; the other technician
  upgrades are reported working. Folding Stock replaces Standard Stock in images, Solid
  Stock replaces Folding Stock in the upgrade image, Short Barrel removal works, and
  Railed Handguard installation works. SD Barrel successfully suppresses firing.
  Short Barrel still leaves Standard Barrel in images. First-person Railed Handguard,
  Solid Stock and Short Barrel still leave their default parts visible. Preserve the
  earlier accepted world/dropped assembly; these are separate unresolved runtime paths.
- The technician lasers remain unavailable on the previously upgraded weapon after
  installing Railed Handguard. A fresh Viper with only Railed Handguard installed permits
  the laser upgrade, confirming that this prerequisite can work. Both laser nodes
  explicitly block Short Barrel; Short Barrel also blocks the custom and native laser
  upgrade references. Railed Handguard and Short Barrel share an installation slot.
  The failure is history-dependent; retained Short Barrel upgrade state remains a lead,
  not a verified native flag readback. Review hard blocks on both sides before retesting:
  export makes blocking reciprocal, so clearing only one side is insufficient.
  Do not remove the native compatible-laser self-installer gate speculatively: vanilla
  Viper uses it too, and the fresh control succeeds with it retained.
- The current blend correctly classifies Short Barrel as Grip with automatic `EN_Grip_1`
  behaviour and assigns `idle_grip`. Replacement references resolve to the configured
  fitted Standard Barrel/Handguard/Stock parts. The read-only blend audit preserved its
  SHA-256; no project settings, action keys or generated mod outputs were changed.
- Fresh-process read-only ZoneKit inspection confirms the current Viper collection binds
  both `grip_idle` and `grip_aim_idle` to the exported nonadditive grip sequence, with the
  same resolved player skeleton as ordinary Idle. At time zero its native left hand
  differs from ordinary Idle by 7.13892 cm and 33.45416 degrees. The pose is present and
  distinct; this does not establish runtime selection or animation composition.
  The IK-hand track is unchanged between these poses; whether the runtime uses it still
  needs verification. Python inspection completed successfully; process exit 1 came
  from the existing Cloud DDC Host/S2_DLC1 startup errors. No native assets were saved.
- The user's grip acceptance requirement is explicit: installing Short Barrel must select
  the authored grip idle, reload must leave that pose for the ordinary reload motion and
  return to it, and removing the grip must restore ordinary idle/reload behaviour.
  Current native grip binding does not prove those transitions and does not bake
  conditional grip reload variants. The saved Idle/Grip control-space comparison rejects
  incompatible/unkeyed IK-mode channels; do not suppress that guard or change source keys.
  Verify native grip activation/IK targeting and conditional routing before adding recipes;
  never offset shared ordinary reload outputs unconditionally.
- First-person inherited `WeaponStaticMeshParts` tails and cross-type runtime image hiding
  remain unverified leads from the previous report. No null padding, attachment-type
  changes or shared-framework/skeleton edits were introduced as speculative fixes.
- AREV's native `GunArev_DefaultMuz` is preinstalled with `bHiddenInInventory = true` and
  inherits zero weight, `bPermanent = false` and reverse hiding rules from
  `DefaultMuzzleTemplate`. Arsenal already emits reverse hiding rules, but its structural
  technician bindings are permanent and its preinstalled layers are not inventory-hidden.
  This is a verified contract difference, not a confirmed cause of Viper first-person
  hiding. No speculative flag changes were made; world assembly remains untouched.

SA58 mesh-swapping reference implementation (2026-12-03):

- Analysed the supplied external SA58 item definitions (archived outside the checkout)
  and [mesh-swapping guide](<../Upgrades adding and removing meshes.md>). The working
  contract is one attachment type/slot per structural family, separate part meshes,
  hidden preinstalled defaults and real first-person install clips. Permanent structural
  parts are valid; changing `bPermanent` is not the fix.
- Custom preinstalled framework/technician parts now export `bHiddenInInventory = true`.
  Ordinary magazines, ordinary attachments and referenced items retain their prior flags.
  The read-only Viper generation proof verified Standard Stock, Standard Handguard and
  Standard Barrel as hidden defaults and all configured reverse hide lists. It preserved
  the Short Barrel's Grip type and SD Barrel's Silencer type, and the saved blend SHA-256.
- Missing structural install entries now use mod-owned copies of the weapon's
  `EquipWeapon` montages. The character copy has an owned
  `AnimNotify_AttachItem / FinishRequestedInstallAttach` at 0.03 seconds. One pair serves
  the structural parts, with empty detach clips. Older empty entries are repaired,
  complete custom entries are preserved and partially authored pairs fail explicitly.
  Re-export to regenerate the embedded importer; old scripts retain the old implementation.
- Native migration testing exposed string keys in the reflected collection maps:
  mixing `unreal.Name` keys with string keys can create duplicate logical SIDs in the
  staged Python dictionary. Preserve the existing key type when repairing entries.
  The focused control failed with five entries instead of three before the fix.
- Validation: 105 CFG/upgrade tests on each Blender 5.2.2 and 5.3; 179 plain-Python
  timing/import/setup/notification tests. A disposable native fixture verified real
  montage creation, notify action/timing, repair of an empty entry, preservation of a
  complete entry, repeat-import no-op, induced-save-failure rollback and package reload.
  An independent fresh process verified the saved collection and notify data against
  the original donor snapshot. All six disposable fixture folders created during this
  investigation were removed; no real mod or shared asset was saved.
- Same-family Stock/Handguard/Barrel swaps follow the framework slot contract.
  Cross-family Grip/Silencer replacements still use native 3D hide relationships, not
  multi-slot eviction. Hide lists do not remove fitted inventory image layers; the
  Short Barrel inventory-layer issue remains open. Do not silently convert either part
  to Barrel and lose its native behaviour.
- Gameplay acceptance remains required on a fresh Viper and through install, swap,
  remove, re-equip and drop states. Inherited static-part tails remain an unverified
  lead, not a reason to add speculative null padding. The accepted world assembly,
  shared assets and deferred source IK/FK keys were not changed.

Previous follow-up gameplay report (2026-12-02):

- World/dropped assembly is now reported correct, including replacements. First-person
  Short Barrel, Folding Stock, SD Barrel and Buttcap still leave originals visible.
  A read-only audit of the latest saved Viper and installed CFG confirms the configured
  replacement targets and separate default attachments; no first-person fix is claimed.
  A further inheritance lead needs native verification: the original Viper declares nine
  `WeaponStaticMeshParts`, including its complete native offset mesh at index 5, while
  this project writes five replacement entries. Check the resolved native list before
  assuming container `{bskipref}` removes the donor tail or adding null mesh placeholders.
  Headless native API inspection executed successfully, but exposed no resolved weapon-CFG
  getter, including through `CppMediator`. Startup Cloud DDC/S2_DLC1 errors yielded process
  exit 1 despite explicit Python success. PIE is unavailable in the user's setup because
  it crashes ZoneKit; do not make further PIE testing a prerequisite. Confirm whether
  donor meshes survive through a safe non-PIE inspection or disposable retail experiment
  before changing array inheritance. All diagnostic commandlets exited; no shared or mod
  assets were changed.
  Cross-type Short Barrel/SD Barrel replacements also retain the Standard Handguard icon;
  that runtime installed-layer issue remains separate from render occlusion.
- Standard Barrel/Handguard image overlap exposed missing inter-part holdouts. Component
  renders now include coexisting fitted defaults as holdouts, excluding replaced targets
  from both attachment and active upgrade relationships and same-type defaults.
  Pixel-alpha regressions verify opposite inventory/upgrade viewing directions.
  Existing packed artwork is preserved: refresh attachment and magazine layers explicitly.
- The saved SD Barrel and Railed Handguard explicitly block one another. Folding Stock,
  Buttcap and SolidStock2 are also mutually blocking, with no interchangeability links.
  These settings were inspected, not changed or saved. The ordinary Requirements panel
  now exposes **Shares installation slot with**, distinct from **Blocks upgrades**.
  Export makes interchangeability reciprocal and rejects pairs configured to both block
  and replace one another. Runtime stock swapping/removal still needs acceptance after
  deliberately correcting the project relationships; do not silently convert hard blocks.
- Validation: 93 attachment/upgrade and inventory tests passed on each of Blender 5.2.2
  and 5.3, including real transparent renders, replacement-aware holdouts and reciprocal
  upgrade links. The external Viper audit verified its source blend hash was unchanged.

Earlier follow-up:

- Standard inventory and replacement inventory/technician image composition are now
  reported correct. First-person Short Barrel, Railed Handguard and Solid Stock still
  leave the original handguard/stock visible. Inspect still raises both arms; the user
  will rerun Export All/import to establish whether the additive fix was included.
- Standard Handguard incorrectly appears as a technician option. Export now excludes
  saved installation nodes that install only fitted-by-default parts, without deleting
  the nodes. References to excluded installation nodes fail explicitly.
- Holographic sight could be installed without the top rail. Custom-tree export was
  discarding native compatible-attachment gates. It now remaps them to owned upgrade
  SIDs, preferring the original seeded node when donors are reused; missing/ambiguous
  gates block export.
- Inventory/standalone and upgrade renders now use separate studios with independent
  geometry, lights, worlds and compositors. New lighting is camera-relative; existing
  inventory lighting edits are preserved. Upgrade migration copies the old Upgrade
  camera's framing. Studio creation uses idle when available and retarget refreshes
  both studios, rather than leaving an initial rest preview.
- Read-only saved Viper validation confirms no Standard Handguard offer, the custom
  rail gate, two independent studios, and correct configured replacement targets.
  The donor skeletal carrier contains only a single triangle, not duplicate weapon
  geometry. Those observations do not explain or close runtime 3D hiding/restoration.
- Six focused Blender suites ran 194 tests on each of 5.2.2 and 5.3: 193 passed,
  one optional external-fixture test skipped. Coverage includes real renders, idle
  previews, independent studios, fitted-default upgrade filtering, native gate
  remapping, socket/static export and retargeting. The real blend/mod were not saved
  or exported by these checks.

Earlier full export/import/package/prepared-release gameplay report (2026-12-02):

- Startup and fresh vanilla Viper acquisition succeeded. Equip, idle, aim, fire,
  empty click and reload worked, including magazine visibility.
- Replacement text still failed: displayed the generated name and an obsolete
  `sid_items_Gunarsenal_viper5mod_vipercustom_Setup_name` key.
- Default magazine image was misplaced and standard barrel absent in inventory
  and technician images; default handguard and stock appeared.
- Short Barrel and Folding Stock were offered; Buttcap appeared but was greyed
  out. Full Stock and SD Barrel remained absent.
- Short Barrel appeared in 3D and images without hiding the originals. Folding
  Stock replaced the image layer correctly but not the original 3D stock.
- Railed Handguard and Short Barrel could both be installed. Suppressed firing
  could not be tested because SD Barrel was unavailable.

Read-only follow-up found an installed old-mod patch,
`Content/GameLite/GameData/ItemPrototypes/Viper5Mod_vipercustomWeaponReplacement.cfg`,
still modifying `GunViper_PP` with the obsolete localisation redirect. The current
ViperMod patch has no such redirect. Import now skips old-mod named base-game
patch exports as well as old ModGameData folders, and explicitly blocks a
conflicting installed old-mod replacement patch before CFG copying. Back up and
archive that exact old patch outside Content; the importer does not delete it.

The saved Viper setup has one-sided exclusions: Railed Handguard blocks Short
Barrel, but Short Barrel does not block Railed Handguard. Custom exclusions now
export in both directions without editing saved choices; contradictory
prerequisites fail. Gameplay verification in both installation orders remains
pending. Buttcap already blocks Folding Stock, so test it on a fresh weapon
before installing another stock.
The import/notification suites passed 139 tests; the upgrade suite passed 44 tests
on each of Blender 5.2.2 and 5.3 after these changes.

Full Stock is saved at Stock column 5 / branch None; SD Barrel at Barrel column
4 / branch None. These are evidence, not proof of the missing-node cause; do not
silently move them. The saved image setting used rest-pose geometry; the current source now always uses
retargeted idle for actual image rendering and hides that checkbox. Studio defaults are
initialized only on first import, preserving later lighting/world/compositor edits.
Fitted-by-default attachments hide Gameplay Effects and Requirements without erasing
stored settings. Standard Barrel and Handguard both use the native
Grip donor; whether that explains image composition remains unverified.
`FrontRailViper` exists in the native MeshPrototypes catalogue; the export warning
only says it is absent from generated CFGs, not that the game lacks the prototype.

At the time, technician availability, 3D replacement hiding/restoration,
world spawning and integral-suppressor sound/VFX/loudness remained unresolved.
Existing registrations/hide lists and source-body geometry
checks did not establish runtime correctness. The later mesh-visibility report
supersedes the 3D hiding issue; the other items remain separate.

Next acceptance: resolve the stale patch, reload source, regenerate image layers
(including magazines), Export All, run the fresh importer, package and Prepare
Release. Keep individual part tests and old installed-upgrade/save compatibility
separate.

### PP inspect

The 2026-12-02 Viper gameplay test triggered inspect successfully and confirmed
firing interrupts it. Playback was vertically offset above the screen, as though
the player stretched upward.

Read-only native probes on 2026-12-02 confirmed player inspect was non-additive,
while the working Viper equip used mesh-space additive playback against the
mod-owned idle frame. Inspect's initial root/spine positions matched idle/equip;
its initial hands matched idle within about 0.005 cm. The framework's Toggle
graph calls normal Montage_Play without an added positional transform.
Crucially, the active AnimBP_PlayerWeaponLayer **WeaponLayer** graph routes
MainActionSlot into Apply Mesh Space Additive's **Additive** input. The older
standalone AnimBP_Player_Slots graph alone does not establish that contract.

The importer now configures player inspect as mesh-space additive against frame
0 of the mod-owned non-additive player idle. Missing, empty, additive or
skeleton-incompatible references fail before montage creation. That repair left weapon
playback, authored keys and durations unchanged; no positional compensation was applied.
Repeated configuration is a no-op when settings already match. Initial setup and
inspect re-import restore the properties together: individual notifications
temporarily produced an invalid additive clip and crashed native ACL compression.
Ordinary animation restoration retains its existing behaviour.
The focused import/notification suites passed 142 tests. The disposable native
commandlet reached INSPECT_NATIVE_TEST_PASSED, verifying full-pose preservation,
zero neutral body translation deltas, idle-reference readback and repeated
montage regeneration with changed durations. Exit 1 included existing Cloud
DDC/missing S2_DLC1 domain startup errors, not a Python test failure.
The subsequent fresh-process `--verify-saved` check stalled in asset-registry
initialization before Python ran and was stopped. Fresh-process reload remains
unverified. The disposable ArsenalInspectProbe mod was removed afterward;
ViperMod and shared game assets were not modified by these probes.

The 2026-12-03 gameplay retest still showed the immediate whole-gun/hand height offset.
See the inspect weapon root-lock follow-up above: the importer now also preserves the
owned weapon Idle's root-motion settings on inspect. That additional repair still needs
gameplay acceptance; the earlier player additive repair alone did not close the report.

Regenerate the importer with current source, re-import and repackage before a new
gameplay test. Aim/reload/sprint cancellation, correct positioning and blending
still need acceptance. Framework variant lookup falls back to plain montage names.
The 2026-12-03 retest still reports the raised-head problem; the current native
inspect already has the intended mesh-space/owned-Idle settings. It remains open,
not a stale-flag failure established by the earlier standalone test.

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
3. **Action Mapping:** the
   [author-only workflow](doc/exporting_animations.md#action-mapping-unreleased)
   is implemented above, including core attachment-state motion composition. Verify
   generated motion, configured fire-mode routing, authored durations and gameplay events.
   Native montage-timing write/reload and fresh-process checks passed on six disposable
   fixtures. Complete interactive and in-game acceptance before publishing it.
   TODO: properly define recipes (inputs, stages and outputs per template), and design
   a timeline UI for stage blending and re-ordering.
4. **True additive upgrade-tree extension:** append donor nodes without requiring
   a full private seeded tree. Today's Edit / Extend workflow edits that seeded
   tree; it is not an append-only backend. Retain the artist-facing
   [attachment/upgrade design principles](../Upgrades%20UI%20Redesign%20Brief.md).
5. **Broader PP ecosystem:** verify pistol-grip/canted families and
   PP_Optical_Sights PiP/dual-render material/socket contracts before adding them.
   Internal has no verified generic PP family. Broader custom-scope compatibility
   needs animation aliases and per-weapon eye sockets, not just a Fits list.
6. **Incremental asset export:** implemented for animation, static/world FBXs,
   donor skeletal carriers and material/UI/reticle textures. Mesh fingerprints use
   final converted geometry and evaluated modifiers; PNGs use source bytes or
   actual Blender pixels. Output hashes detect replaced/deleted assets. CFG and
   localisation text uses direct comparison, without a fingerprint cache.
   Disposable Blender tests verify real FBX cache hits and geometry/missing-file
   invalidation, plus pixel edits and damaged/deleted PNG recovery.
   Fresh ZoneKit importers also persist successful imports outside Content in
   `Arsenal/import_cache.json`. They check source hashes, configured import settings,
   code/engine identity, destination package/bulk hashes and unsaved packages;
   missing sources block before any import. Follow-up reconciliation still runs,
   and `--overwrite` bypasses cache hits. CFG copies use direct content comparison.
   A disposable native texture test verified unchanged-import skipping, deleted
   asset recovery, dirty/saved modification detection, force reimport and missing
   source blocking. Its script passed and cleaned up; commandlet exit remained
   nonzero because of the separate installed-kit checksum/asset-domain errors.
7. **Native magazine/reload mechanics (future, lowest priority, no UE4SS):**
   legacy saved flags record intent only and are not exposed in the UI.
   Individual magazine counts/ammo subtypes,
   chambered `+1`, inventory rig slots/top-off, tactical/emergency reload input,
   ammo-check HUD, marker-to-notify export and visible-round sockets/notifies
   need verified native Blueprint/CFG contracts and safe mod-owned writers.
   Do not present speculative PKP socket/visibility behaviour as implemented.
   PP inspect is implemented independently of these flags.
8. **TODO: Integrate PP_Core packaging scripts** into the Arsenal export/import
   workflow, so packaging a mod no longer needs manual PP_Core steps.

## Decisions and invariants

Historical decision IDs are retained where useful to explain existing code.

| ID | Current rule |
|---|---|
| D1 | Minimum Blender 5.2.2; support newer releases without rewriting saved user projects automatically. |
| D3 | Never consolidate, delete, redirect or save shared `/Game` assets. Use mod-owned copies and disposable fixtures. |
| D4-D7 | Preserve existing donor montage slots, section links and notify payloads through verified name-table reference patching. Do not rebuild those montages with a factory. Authored-duration recipe timing repair separately remaps supported contiguous clips, with disposable native write/reload/save, rollback and fresh-process coverage. A **new clean inspect montage** is an explicit exception: native factory creation plus canonical path/player-slot patching and readback are verified. Unsupported layouts fail rather than guessing; backups remain outside Content. |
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
