# Exporting animations

The **6. Export** panel turns the actions on the Rigify rig back into STALKER 2 FBX files that use the original game skeletons (a player FBX and a weapon FBX per action).

This guide follows **1.3.0**. The historical **1.1.0 ZIP** still has
**5. Export**, without Action Mapping or the new mesh/texture and ZoneKit import caches.

## Steps

1. Select the generated rig (the one with the hidden retarget backup).
2. Enter the weapon's English **Name** (4. Create Your Custom Weapon > Name & Description); normal file names use its lowercase letters and digits, e.g. "Cool Pistol" becomes `coolpistol`. Enter **Mod Name** in **1. Set Up**. To modify the selected vanilla item, enable **Weapon > Replace Base Weapon**: assets use `arsenal_<mod>_<name>` instead, while the item keeps its vanilla SID. See [replacement scope and setup](cfg_export.md#replacing-a-vanilla-weapon). The working folder supplies the default **Output Folder**, which can still be changed in Export.
3. Keep each edited or replacement action's original name. The supported exception is a new [`inspect` action](#pp-weapon-framework-inspect). Other names without a donor animation are skipped with a warning (and listed as skipped in the summary); duplicate destinations and ambiguous donor files block export.
4. Optionally enable **Use Action Mapping** and review [Action Mapping](#action-mapping) to assign the authored poses, motions and reload stages. With it off, only rig actions named after the template's original animations export.
5. Press **Export All**. Checks run automatically; there is no export Refresh, All/None list, Template/Folder override or separate Validate step. Old saved action selections/overrides are ignored.

The template supplies the weapon category and original animation folders. All matching rig
actions export, even unedited ones. An animation absent from the blend stays as the setup copied
it in ZoneKit. At least one retargeted rig action is required. The import manifest includes only
animation files from this successful export, not stale FBXs left in the output folder.
CFG or animation failures block generation of the new import script and clear the clipboard.

Single-frame pose actions are supported. Export repeats the exact sampled pose across
one frame so the FBX contains an animation take rather than only a rest skeleton.
The source action stays single-frame; you do not need to add duplicate or stray keys.

**Unchanged animations are kept.** Export remembers what each action was baked from, in
`arsenal_animation_cache.json` in the output folder. It skips an action when nothing has changed
since its last successful export, and keeps its FBXs and their place in the import manifest. The
check covers:

- the action's keys;
- the rig and its settings;
- the bone mapping;
- the donor animation files;
- the frame rate;
- the add-on version and relevant export code;
- variant source/reference keys, markers, pose-offset provenance and generation rules.

A deleted or replaced FBX is exported again. The summary reports how many were kept, e.g.
`120 animation files for 64 actions (0 failed, 63 unchanged and kept)`. Tick **Re-export
Unchanged Files** to export animations, meshes and textures again.

**Unchanged meshes and textures are kept too.** `arsenal_export_cache.json` records
the final static/world geometry, normals, UVs, material settings and converted mount
transforms. Geometry is still prepared and checked each time; unchanged parts skip
the FBX writer. The skeletal carrier checks its donor FBX and export code before
importing it. Texture checks include source PNG bytes or the actual pixels of
packed/generated/edited images. Inventory, upgrade and reticle textures use the
same checks. Missing or modified output files are regenerated.

CFG and localisation text is inexpensive to generate, so it is always generated
and compared with the existing file; identical text is not rewritten. Import scripts
and manifests are regenerated and still include every required asset, including
unchanged files. The export cache speeds up Blender export; ZoneKit uses a separate
import cache described below.
Deleting either cache forces the corresponding assets to export again.

**ZoneKit imports also keep unchanged assets.** Freshly generated importers store
successful imports in `<mod>/Arsenal/import_cache.json`, outside `Content`.
They compare source file content, configured import settings, importer code and
engine version, then check the destination packages and bulk-data files. Missing,
modified or unsaved destination assets are reimported. A deleted export source is
an error: run Blender **Export All** to regenerate it before importing.

Material, socket, additive playback, montage and collection updates still run even
when raw FBX/PNG imports are skipped. Cache entries are written only after the
import and its follow-up steps finish. The completion log counts unchanged imports.
Add `--overwrite` after the importer script path to force reimport, or delete its
import cache. CFG files are compared directly and copied only when different.
Existing generated import scripts must be regenerated to gain this behaviour.

**Export All** shows one completion message. Successes and warnings open an Arsenal popup.
Failures use Blender's own error popup, so the same error is not shown twice. Details remain in
Blender's report log and system console. Imports and retargeting use the same notifications.
Background Blender runs print completion instead of opening a popup.

Long steps can take many minutes, and Blender may look frozen while they run. Open
**Window > Toggle System Console** to watch progress. Animation import, retargeting and export
print a line per clip, such as `Importing: 65% (42/64 idle, elapsed 3:10, about 1:42 left)`. The mouse
cursor also shows the percentage, but Blender always formats it as a bare number (`65.00`) and
cannot label it. In ZoneKit, the setup script shows a
progress dialog while it exports files, and you can cancel it there; nothing has been copied into
the mod at that point. The import script shows a progress dialog for each stage. Both scripts log
the Arsenal version that generated them. The setup script exports the textured player body last,
after your mod's assets are saved.

<a id="animation-families-unreleased"></a>
<a id="action-mapping-unreleased"></a>

## Action Mapping

Included in 1.2.0 as an experimental recipe workflow; donor-specific gameplay
acceptance is still required.

**Use Action Mapping**, at the top of the panel, enables the workflow. When it is off,
export ignores mappings and recipes: every rig action named after an original template
animation, including authored reloads and aimed/transition clips, exports directly, and
no grip pose is rebound. The mapping is kept, so turning the switch back on restores it.
New projects start with it off. Projects saved before this switch existed keep using a
mapping they had already refreshed; turn it off for projects animated the traditional way.

**5. Action Mapping** groups editable Rigify actions under collapsible Idle, Fire,
Reload, Holster, Attach, Melee, Jam, Fire Mode and optional Inspect headers. Author the
ingredients, not every runtime output. Each header shows assigned/total active slots,
excluding empty optional inputs;
unassigned required rows show **Missing**. Families are matched
after retargeting. While the panel is open, it refreshes after action-list, attachment,
magazine, fire-mode or integral-silencer changes; export also refreshes the list. Use
**Refresh Mapping** to rescan files changed outside Blender or retry a reported refresh error.
Configured grips, magazines and installable attachments add relevant authored inputs.
Integral silencers and fitted-by-default attachments do not need attach inputs.
The Attach section contains only configured, attachable items: native donor rows are
not shown separately. An unambiguous native scope/silencer attach action maps to the
eligible configured item, ignoring integral silencers when counting candidates.
Saved donor-row assignments transfer to the configured row unless it already has an
explicit assignment; source actions and old saved rows are retained.
Migration is checked once per row; Reset returns to automatic matching without
restoring the old donor-row override.
Melee includes entry/exit motions and three numbered attack inputs. Strike numbers
remain distinct during donor scanning, so `melee_action_01`, `_02` and `_03` do not
collapse into an ambiguous entry. Additional donor strikes remain available.
Fire Mode follows **Available Fire Modes** in the order shown in Handling and Fire:
one mode hides the family, two modes provide A to B and B to A, and three provide
A to B, B to C and C to A. Aimed switches are generated, not separately authored.
Where the donor has only its original outgoing switch for a starting mode, Arsenal
retains that native output name and warns to verify the configured cycle in game.
Known `EnGL01`/`BL01` underbarrel and grip donor names are matched to a configured
attachment only when exactly one attachment of that kind is configured. With multiple
choices, independent pose/motion donors remain separate slots rather than being attributed
arbitrarily; derived state outputs warn instead of guessing.
Attach rows remain configuration-owned, with ambiguous native attach matches left Missing.

<a id="native-vertical-grips"></a>

**Native vertical grips:** set the attachment's **Type** to **Grip**. Arsenal configures
native grip routing; no base attachment selection is needed. With **Use Action Mapping** on, assign its
**grip idle** input under Idle;
`idle_grip`, `grip_idle` and AREV's `Idle_EnGrip01_01` are recognized for a single grip.
The mesh can include a barrel or handguard, but a **Barrel** classification alone does
not select native Grip routing. Gameplay activation still needs verification.

AREV and Viper use the same native player weapon layer. AREV supplies one nonadditive
sequence to both `weapon_animations.player_weapon_base_poses.grip_idle` and
`grip_aim_idle`; Viper leaves both empty. Arsenal follows that contract:

- Existing native grip clips retain their original output names and pairing.
- Donors without a grip clip export both player and weapon `idle_grip` poses using the
  corresponding native Idle donors as bake templates. The weapon pose includes the
  hand target derived from the same authored action. The importer binds the player pose
  to both grip fields on the mod-owned primary animation collection, checking readback
  before saving.
- For a newly generated weapon grip pose, the importer copies root-motion enablement,
  root-lock mode and forced root locking from the compatible mod-owned weapon Idle.
  This preserves the donor's playback contract without changing the authored tracks.
- For recognized Viper-style full, tactical, increased and increased tactical reload
  montages, the importer adds a missing `left_hand_curve` to the player and weapon
  montage using the corresponding Viper reference key times scaled to montage length.
  These are **linear starting keys**, not an exact copy of the Viper curve tangents.
  Existing curves, including your edits, are left unchanged on reimport; if a reload
  duration changes, review its existing curve timing manually. Other reload names are
  reported for manual review.
- The exported player reference may name a skeletal mesh rather than a Skeleton asset.
  Grip validation resolves its assigned skeleton using the same resolver as FBX import;
  this also supports the existing base-game lookup when the named mod copy is absent.
  It still rejects a sequence using a different skeleton and does not modify the shared
  skeleton.
- No extra grip firing/reload clips, attach animation or Blueprint graph edits are added.
  Native playback remains responsible for combining the pose with weapon actions.
- This is one shared grip pose per weapon, not a SID-keyed pose for every attachment.
  Different selected poses for multiple configured grips are rejected rather than guessed.
- An unassigned grip input warns instead of creating a pose. Clearing an input does not
  delete an earlier exported asset or reset an already imported collection.

Reload the source add-on, refresh Action Mapping and run **Export All**, then run the
newly generated ZoneKit importer; older generated scripts do not contain this binding
or the new weapon-pose requirement. A previously exported player pose alone is not
enough. Re-export and regenerate the importer after this root-motion change; older
scripts leave the new weapon grip's root lock at the FBX import default. Native
player-pose import/save/reload was verified on disposable assets. The Viper project
has since been tested in game with its mod-owned weapon graph, equip notify and
reload curves edited as described below.

The importer does not change animation Blueprints. If the mod-owned weapon AnimBP uses
ordinary Idle directly, it also needs a grip branch. For example, Viper's original graph
lacks the weapon-idle selection present in M16. In your **mod-owned** Viper AnimBP:

1. Follow the M16 graph's `FirearmData.IdleType` enum blend before `WeaponIdleCached`:
   use Viper's ordinary weapon idle as the default and the newly imported
   `AS_arsenal_vipermod_vipercustom_fp_idle_grip` as the Grip pose. Replace any M16
   placeholder; the sequence must use the Viper weapon skeleton.
2. Cache that blend as `WeaponIdleCached` and use it in the downstream idle/aim blend
   wherever the original Viper weapon Idle was used, following the M16 wiring. Do not
   leave additional enum branches unconnected; remove unused branches or supply an
   appropriate compatible pose.
3. Follow AREV's post-slot grip branch: blend the mod-owned weapon grip pose onto
   `jnt_l_hand` over `SlotsCached`, with the blend weight bound to
   `FirearmData.WeaponLeftHandCurveValueInverse`. Select that branch for Grip and
   retain `SlotsCached` for ordinary idle.
4. On the mod-owned **player equip montage**, add a `WeaponAction` notify for
   `Unlock Left Hand Idle` with **Is Unlocked** checked. The tested Viper notify
   is at approximately 0.144 seconds; check the timing for your equip animation.
5. Check or adjust `left_hand_curve` on the mod-owned player and weapon reload
   montages. Arsenal initializes missing curves on recognized Viper-style reloads;
   add any others manually. The tested Viper curves rise from 0 to 1 near the start, then return
   to 0 at the appropriate hand-return point. Player and weapon timings can differ,
   and each reload variant must be checked against its own animation. Preserve
   existing authored curves unless they need editing.
6. Compile and save only the mod-owned Blueprint. Test the installed grip in idle and
   during reload, then remove it and test ordinary idle and reload. Also check aiming,
   firing and hand tracking while turning. A correct asset preview does not prove that
   the game selects or composes the pose correctly.

Do not modify the shared base-game Blueprint or skeleton. Grip routing is separate from
the underbarrel recipes below.

The user reports that the edited Viper grip idle works and that all four reload
variants were adjusted and tested with the grip. The importer does not automate the
Blueprint edits or equip notify; its scaled reload keys need adjustment for other weapons.
Acceptance must also cover ordinary idle/reload after removal. Do not bake a grip
offset into ordinary reloads that also play without the grip.

For investigation in ZoneKit Play in Editor, the read-only developer
[grip runtime probe](../zonekit_tools/probe_grip_runtime.py) logs the active idle type,
hand blend gates, collection, grip references and the first active montage on the player
instance roughly ten times per second for 30 seconds. It does not report every montage
or linked animation instance. Start PIE, release the mouse with **Shift+F1**, run
`py "<absolute path to probe_grip_runtime.py>"` in the Output Log's **Cmd**
input, and return to PIE. Exercise idle and reload; the `ARSENAL_GRIP_TRACE` lines
appear in the Output Log and ZoneKit log. No assets are saved. The probe is not a
playback fix. Montage capture has been verified in live PIE.

Automatic matching handles casing, separators, common numbered names and the `unqeuip` typo;
an unambiguous donor suffix `_01` or `-01` can also match an unnumbered action.
Ambiguous matches are left unassigned. A match does not assert that motions are equivalent.
For each donor-backed row, choose an Action to explicitly export that action under the donor
name; the original donor-named action remains in the blend. The reset icon returns the row to
automatic matching. A checkmark appears for a normalized match whose name differs from the
donor: click it to explicitly use that action for the donor output. Clearing an explicitly
assigned required donor-backed input skips that output with a warning. Clearing an optional
underbarrel motion override returns that output to automatic generation. Projects whose families
have never been initialized retain normal name-based export.

Derived generation is always enabled for initialized families; there is no
**Generate Missing Variants** checkbox. Derived outputs have no separate action selectors; existing underbarrel motion rows remain
available as optional authored overrides:

- Reload starts with **Start (Optional)**, followed by Remove Magazine, Insert Magazine
  and Bolt Rack. Assign a short authored action here for weapons such as Viper that
  pull the bolt back before removing the empty magazine. `reload_start` or `start_reload`
  auto-matches this input; any action can be selected manually.
  - Empty reload: Start (if assigned) -> Remove Magazine -> Insert Magazine -> Bolt Rack.
  - Empty reload with Start left blank: Remove Magazine -> Insert Magazine -> Bolt Rack.
  - Tactical reload: Remove Magazine -> Insert Magazine; Start is never included.
  - Renewal reload: Insert Magazine only.
  Configured extended magazines have their own Remove/Insert inputs and share the
  optional Start and Bolt Rack.
  Their binding follows the same default/extended magazine selection as the ZoneKit
  importer, including custom magazine IDs.
  Magazine attach/detach reuses the appropriate Insert/Remove input, including base magazines.
- Aimed, canted and scoped shoot, shoot-end and empty-click outputs, and aimed fire-mode switches,
  use the authored motion plus the Idle-to-selected-aim-pose difference.
  Native OffsetAim/canted fire outputs use the Canted Aim pose instead of ordinary Aim.
  Each configured scope adds an optional **[scope] firing aim pose** input under Idle.
  Leave it blank to keep using the ordinary Aim pose. Assign a pose to use its
  Idle-to-pose difference only for that scope's matching native scoped-fire outputs;
  ordinary aimed fire and other scopes are unchanged. Names such as
  `idle_aim_scope_holographic` and `idle_aim_x4_scope` auto-match when their tag matches
  the configured scope identifier, base attachment SID or its unambiguous native Attach target
  (for example, `sight_holographic_attach`). Any authored action can be selected manually.
  A selected scoped pose does not require the ordinary Aim input, but still requires Idle
  and the corresponding Shoot, Shoot End or Empty Click input.
  Arsenal does not invent new native output names or infer a scope type from an arbitrary
  custom SID. An unmatched assignment warns that it was not exported. If multiple
  configured scopes match one native tag and a scoped pose is selected, export reports
  the ambiguity instead of choosing one. This does not change scope sockets/camera alignment
  or add a held scoped-idle animation where the donor has none.
- Idle-to-Aim, Aim-to-Idle and canted-aim pose transitions blend the first authored
  poses over the original donor duration, using smooth translation/scale interpolation
  and shortest-path rotations. Matching keyed IK/FK and other custom modes are required.
  Native scoped entry/exit transitions also use the matching configured scope pose,
  falling back to ordinary Aim when that optional input is blank.
- Configured underbarrel launchers and shotguns have separate **idle** (inactive) and
  **active idle** (module selected) inputs. AREV's `Idle_EnGL01_01` and
  `IdleActive-EnGL01_01` identify these states; `BL01` equivalents identify the shotgun.
  Native `SwitchOn`/`SwitchOff` outputs blend between their corresponding first poses.
  Module **shoot**, **module reload** and shotgun **module tactical reload** are independent
  authored inputs; physical module attach/detach is not a state-wrapped weapon motion.
  `Reload-EnGL01_01` reloads the module; it is not the main weapon's
  `Reload-MagDefault_EnGL01_01`.
  - Main-weapon state-qualified reloads and magazine attach/detach compose the ordinary
    or configured-magazine stages, then apply the ordinary-Idle-to-underbarrel-idle
    offset in the first and last 10% of the motion. The core middle motion is unchanged.
  - State-qualified scope/silencer attach, jam, melee and holster outputs reuse their
    corresponding authored base motion with the same endpoint windows. Equip uses only
    the exit window; unequip uses only the entry window.
  - Optional weapon-reload, equip, unequip and clear-jam overrides retain explicit authored
    substitutions. Missing module poses or base ingredients warn and skip the recipe;
    ordinary weapon shooting/reloading is never substituted for module shooting/reloading.
  Only recognized outputs already present in the donor library are generated. Unconfigured
  underbarrel states retain their existing name-based export behaviour.
- Inspect has an always-available optional action selector. Assigning it includes inspect;
  leaving it empty excludes inspect. There is no **Add Inspect Slot** checkbox.

Previously imported/authored derived actions and old derived-slot assignments remain in
the blend, but they no longer block generation or appear as authoring inputs.
Earlier advanced variant definitions remain explicit output substitutions.
Confirm a normalized donor-backed input match before it can feed a recipe.
Missing or ambiguous ingredients produce explicit export warnings rather than silently
using an old derived action. Recognized extended/increased/large/huge outputs without
a corresponding configured magazine can reuse standard stages with a fallback warning;
a configured extended magazine must supply its own stages.
**Per-recipe timing.** Refresh Mapping initializes separate timing
layouts for Reload and magazine Attach recipes, including existing mappings. The
initial layout fits all stages proportionally to the original donor clip duration.
These timeline additions ship in 1.3.0; reload the updated add-on before testing them.
Previously packaged ZIPs and generated importers are not updated automatically.
Full reload and tactical reload remain independent even when they share source actions.
This migration can change the timing of an already-working generated reload; preview it
before exporting. Existing authored actions are never rewritten.

<a id="animation-recipes"></a>

Click **Animation Recipes** in Action Mapping, or open the **Recipes** N-panel tab.
Each recipe collapses independently. Its two tracks are visual lanes only: moving a
clip between them never changes the generated animation or its event-review status.
Full reload and tactical reload have independent Action references and timing.
Initialization captures the mapped Actions; subsequent mapping-slot changes do not replace
those references. Replace a clip explicitly, or reset that recipe to use the current mapping.

The editor uses elapsed frames at a fixed **30 FPS**.
Zero is the beginning: an End of 42 at 30 fps means 1.4 seconds (the generated Blender
action spans frames 1 through 43). Stage boundaries use quarter-frame increments and
the complete duration must be whole-frame. Increasing a stage range slows its complete
source motion; decreasing it speeds it up. Gaps blend smoothly from the preceding clip's
final pose to the next clip's first pose by default, without changing either clip's timing.
In the recipe's **...** options, enable **Hold End Pose in Gap** on the outgoing clip to
hold its final pose until the next clip starts instead. This setting is per clip and
applies only to the gap after it; existing clips also default to blending.
Overlaps still crossfade over their full intersection, without an artificial blend cap.
Leading/trailing gaps hold the first/last pose. Multiple overlaps compose in start order;
a later-starting clip takes over permanently. If it is entirely inside an earlier clip,
its final pose holds after it ends rather than abruptly revealing the earlier motion.

- Click or drag the ruler to scrub. The orange playhead follows Blender's current frame.
- Click either lane's **+** and search for an existing Action. The reference starts at
  the playhead; it does not duplicate animation data. Actions may be reused in any recipe.
- Drag a clip's centre to move it, or either edge to stretch its complete motion.
  Hold Shift for whole-frame snapping, including when moving a narrow clip.
  Middle-click during a drag to switch its visual track.
- Use a clip's **v** to replace its Action while preserving its span; **x** removes
  only that reference, never the source Action. Narrow clips have the same controls
  in the recipe's **...** options, alongside precise Start/End fields.
- Click **Length** to scale all clip positions, durations and captured event timings
  proportionally. Source Action keys are untouched. Moving a clip past the end extends
  the recipe automatically; shortening a clip does not shrink the overall duration.
- Release the mouse to apply a drag; **Esc** or right-click cancels it. **Ctrl-Z** undoes
  an applied edit. Scroll the sidebar normally to reach other recipes.

**New Recipe** creates an empty recipe for an unused output in the selected template.
It starts at that donor's duration. Add at least one clip before preview/export.
This binds existing gameplay outputs; it does not invent new animation slots or Blueprint
routing. **Remove Custom Recipe** in **...** abandons a manually created recipe without
deleting its source Actions.

**Enable Preview** selects the only active recipe preview. Use Blender's normal timeline
playback; the recipe drives the rig through a temporary Action using the export evaluator.
Stage/duration edits rebuild the temporary action
after a 0.25-second debounce; unchanged inputs reuse it. Source-action edits also invalidate
the preview. An unfinished empty recipe does not prevent previewing another recipe.
Invalid layouts clear the generated preview and report the error rather than showing stale motion.
Click **Active Preview** again to restore the previous Action, scene range, frame and frame rate;
saving, loading another file or disabling the add-on also stops the preview and discards
unapplied drags. **Reset to Template Timing** in **...** restores an automatically generated
recipe's original stage references and donor-fitted layout. Ordinary refresh preserves edits.
Older non-30-FPS timelines migrate to 30 FPS on refresh, rounded to the supported frame grid;
review their events again if custom event editing is enabled. Donor animation exports must also use 30 FPS.

The old modal viewport overlay is no longer the normal editing interface. If an older version
has already left a stuck overlay or repeated console errors, save and restart Blender before
loading this updated source.

**Existing event timings are reused by default.** Animation Recipes remain a work in progress,
but custom motion layouts can export without loading montage files or confirming event review.
The importer retains ZoneKit's current sounds, gameplay events and sections, adapting their
clip-relative proportions when animation lengths change. Absolute timestamps are not frozen,
and events do not automatically follow magazine-contact stages. Check sound/gameplay sync in game.
Supported contiguous multi-segment montages can use this existing retiming path; unsupported
native layouts and unrelated export/import errors still surface.

Leave **Custom Event Timings (WIP)** off in **...**, or leave **Custom events (all recipes)**
unchecked under **Sounds & gameplay events**, to use this default. Stored Blender captures
and review state are retained but ignored for export and preview validation.
For an existing project, reload the updated add-on, run **Export All**, and run the newly
generated importer. There is no need to recapture montages for this mode.

**Optional custom event editing (WIP):** enable **Custom Event Timings (WIP)** to edit captured
events in Blender. This setting applies to all recipes and restores mandatory review for
custom stage/event timing, along with the capture and fingerprint protections below.

Newly generated ZoneKit setup scripts automatically capture the saved, mod-owned montages
after copying, repointing and saving them. The snapshots are written to `recipe_montages.json`
beside the exported donor files. With custom event editing enabled, Blender matches them to recipe timelines when
Action Mapping initializes or refreshes, including timelines created later as inputs are assigned.
Existing captures and edited event positions are never replaced automatically.

In custom event mode, untouched donor-fitted layouts keep proportional event timing and export without requiring
**Event Timing Reviewed**. Custom stage or event timings still require review; automatic
capture does not mark them approved. Captured originals participate in the importer's
repeat-import protection even before the captured event positions are edited.

For a new mod using custom event editing, use a freshly generated setup script, then the normal import/retarget workflow.
There is no montage file-selection step for supported captures. Unsupported montage layouts
or failed captures are listed in the ZoneKit setup warnings/report.

Expand **Sounds & gameplay events**, then **Player events** or **Weapon events**, to see
captured markers and state bars. Drag a marker to move it; drag a state bar or either
edge to move/stretch it. Click its name for precise frame values. Confirm **Event timing
reviewed** in each group after checking custom timing.

**Load saved events...** (also in **...**) remains available for older setup exports, additional montages and
intentional changes made in ZoneKit. To capture those manually:

1. In ZoneKit, save the mod-owned player and weapon montages that use this recipe's
   exported sequences. Do not select a shared base-game montage.
2. Load each saved `.uasset` into the recipe using **Load saved events...**
   (the file picker is titled **Load Saved Mod Montage Events**).
   The add-on reads it without modifying it and retains the original package snapshot
   in the blend. Capture every montage using an edited sequence, not just the first one.

After automatic or manual capture:

1. Position the existing notify markers and notify-state endpoints in recipe frames.
   Initial positions are proportional starting points, not inferred magazine-contact times.
   Native montage playback rates are preserved; frame fields are sequence-local.
2. Preview the motion, check sounds/contact/reload events, then confirm **Event Timing Reviewed**
   for each captured montage. Timing edits invalidate confirmation; changes to source action
   keys require another review before export.
3. Run **Export All** to regenerate the FBXs and embedded importer, then run that new importer.
   The importer applies the complete event placement from the captured original, even
   when total duration is unchanged. Repeated imports do not compound previous retiming.

Explicit event editing currently supports one slot containing one uncropped, non-looping,
full-clip segment. Captures outside that restriction cannot use custom event editing; leave
the mode off to reuse existing timing in supported multi-segment montages.
Events, notify-state payloads and event counts are preserved; creating notifies or editing
their payloads remains a ZoneKit operation. Section positions retain proportional timing.
An event state must have a positive duration and stay within the output clip.
Native notify arrays can reorder when markers cross; readback follows stable event
identities rather than assuming array positions stay unchanged.

Unsaved montage edits or changes made outside the last accepted recipe import block import.
Save those intentional ZoneKit changes, reload the montage's events in Blender and review
them again. Also reload the current saved montages before returning to custom event editing
if imports in reuse mode have changed them. Accepted fingerprints are stored in `<mod>/Arsenal/recipe_timing.json`, outside
`Content`; keep this journal for repeat imports. Resetting a recipe restores its stage
layout and resets captured event positions proportionally from the original snapshots.
Review them again after resetting; save a blend copy first to preserve your edits.

Pistol one-handed and Deadeye reloads remain separate authored donor mappings. Ordinary
two-handed stages are not guessed to be valid substitutes for those motions.

Internal stage recipes without an initialized timing layout retain authored durations,
including optional Start. They require positive
quarter-frame durations and a whole-frame total, but need not have identical keyed
channels. Stage recipes use the first frame of the configured **Idle** action for
unkeyed transforms and mode channels, preserving body calibration in partial magazine
clips. Explicit stage keys take precedence. Channels absent from Idle, or recipes
without an assigned Idle, retain the exporter's rest/FK defaults. Source actions are
not filled or rewritten; changing Idle invalidates the generated recipe's fingerprint.
Small transform discontinuities blend across two frames, one on either side of a join,
without shortening the complete motion or changing source keys. Actual IK/FK, constraint,
object or custom-channel discontinuities still fail: match the modes while preserving
the intended pose, rather than merely changing an IK/FK slider.

The [timeline workflow](<../../Animation Blending Brief.md>) uses explicit reviewed event
positions: authored stage ranges are not automatically treated as native event provenance.
Preview covers generated base motion, not native AnimBP/grip/procedural layers. Existing
grip curves are not retimed by event edits; check their timing in ZoneKit.

Imported Maya `lockInfluenceWeights` bone properties are skin-weight editing metadata,
not IK/FK controls. New weapon and animation FBX imports discard this property and its
matching imported animation channels, preserving other custom properties and existing scene data.
Existing projects are not automatically cleaned: recipes ignore their metadata channels
unless a Blender driver references the property, including drivers on other datablocks.
You do not need to key this flag
across actions or remove existing keys. Source properties/keys remain unchanged;
all other custom controls and genuine mode mismatches retain their blocking checks.

**Validate** and **Export All** resolve recipes before writing animation files. Unsafe
recipes block export instead of producing a successful-looking importer with stale donor
motions. Generation uses the donor FBX frame rate, even if the saved scene has a different
rate, and restores the original scene/action/pose afterwards. Ingredient actions can have
custom names: assign the desired action in its input slot; do not rename a copied ingredient
to a complete runtime output name.

When paired player and weapon donors use different frame rates, their imported motions are
aligned by time. Export uses the weapon donor's rate for a pair, or the real donor's rate
when the other half is an idle stand-in, and samples each donor at its own rate. Previously
imported or authored actions are not rewritten; check their timing before reimporting, which
may replace an existing action.

The generated importer marks only recipes included in the current export for authored-duration
montage repair. It reads the saved mod-owned timeline before any native save: loading a shorter
sequence can otherwise clamp events before they are retimed. Supported montages have one slot
and contiguous, uncropped, non-looping full-clip segments. Changed clips retain their native
positive playback rates; later segments shift without stretching unrelated clips. Sections
and notify endpoints retain their proportions within each clip, including notify states that
cross clip boundaries. Slot names, section links and notify payloads remain intact.
Unsupported layouts fail explicitly, with backups outside Content and rollback on write/readback
failure. This is not arbitrary segment-cut support. Six disposable player/weapon montages
passed native write/reload/save, changed-duration re-import and repeat-import checks,
including multi-clip reloads and rate-scaled aimed fire. Forced native readback failure
restored the original package. All six also passed fresh-process readback of their saved
references, timeline fields, event counts and playback slots.

**Review every generated result in ZoneKit and in game.** Export warns for generated
and fallback outputs because timing alone does not prove that motion, reload/attachment
events or additive playback match the donor. For example, sampled AREV aimed-fire recipes
have the same durations as their authored counterparts but differ in control rotations.
Proportional event placement does not guarantee that a magazine contact, eject/insert event
or sound matches newly authored stage boundaries. Review these in ZoneKit and in game.
Explicitly assigned replacements and earlier advanced variant definitions are not automatically
enrolled in recipe timing repair and still need manual timing review.
Native grip poses use the routing described above, not baked motion transitions.
Underbarrel endpoint recipes implement the authoring rule above, but do not establish
equivalence to authored AREV motions or correct native attachment events. A standard-stage
fallback alone is not an attachment transition.
Disposable full-player sequences have passed fresh-process ZoneKit readback of their
skeleton, duration, state endpoints and unchanged middle motion. Those nonadditive fixtures
do not verify runtime additive composition; retain the donor's existing additive settings.

### Earlier variant prototype

Projects with existing definitions can still open **Earlier Variant Prototype**. It is an
opt-in source-checkout workflow. Existing projects keep
exporting their authored actions until **Enable Variant Exports** is enabled; individual
definitions also start with **Export Enabled** off. No generated action replaces saved keys.

1. Select the generated rig and press **Refresh** to group authored actions by family.
   **Run Relationship Detector** also compares 17 normalized-time samples, durations,
   channel structure, local transforms and endpoints. Select an entry to see measured
   duration/curve/residual information; full measurements are printed to the console.
   A suggestion is not proof of donor equivalence and never enables export automatically.
2. Under **Reusable Pose Offsets**, create a **New Offset**, choose authored **From Pose**
   and **To Pose** reference actions, and **Compute Pose Offset**. The first frames define
   per-control deltas `target_basis @ source_basis.inverted()`, in control-local space.
   Arbitrary compatible pairs work, not only idle/aim. Recompute after changing references,
   rig rest hierarchy or rotation modes. Referenced actions remain ordinary editable actions.
3. Select an authored family entry, press **New Variant**, choose **Source Action** and enter
   the exact original donor **Generated Action Name**. Select the computed **Pose Offset**.
   **Use Suggestion** instead creates a reviewed definition/offset from the selected pair,
   still disabled for export.
4. Choose **Pose Offset** for a constant local delta, or **Attachment Transition** to fade
   the same delta out at entry and back in at exit. **Blend In % / Blend Out %** default to
   10% each, using smoothstep weights. These are editable starting values, not measured game
   constants; middle poses match the source at the export's quarter-frame bake samples.
5. **Regenerate Single Variant** or **Generate & Preview All** makes disposable previews.
   The first is assigned to the rig; others are available in Blender's Action Editor as
   `__ArsenalPreview_<output>`. Do not edit them. **Clear Previews**, saving the blend or
   disabling the add-on restores the authored binding and removes owned unused previews.
   An action explicitly adopted by another object/NLA/fake user is retained with a console
   warning, still excluded from normal export. A newly selected authored action is not replaced.
6. Only after checking motion and **target donor duration**, enable the definition and the
   global export switch. If that output already has an authored action, explicitly enable
   **Use Generated on Export**. The original remains intact. Duplicate, unknown, stale or
   incompatible definitions block export; the usual donor names and one-sided pairing apply.

Source duration is retained. Earlier explicit prototype variants do **not** automatically
retime target montage notifies/sections,
prove additive runtime composition or automatically fit different-duration aim clips.
For example, real Viper raw empty-click donors span frames 1-12 versus 1-24 when aimed;
an idle/aim delta does not reproduce their motion. Similar names are not a safe replacement rule.
Preview and gameplay-test each enabled relationship. Generated export actions are made one
at a time and removed even after failure; the cache includes their inputs and provenance.

### Segment previews and current limits

Choose **Exclude Segments (Preview)** and add source **Action pose markers** named
`RackBolt:start` / `RackBolt:end`, for example. Enter `RackBolt` in **Exclude Segments**;
use commas for multiple distinct, non-overlapping segments. Timeline markers are not used.
The preview shortens the action and resamples the surviving motion; inspect joins yourself.
There is no automatic continuity repair. **Segment export is blocked**, including when
Export Enabled is accidentally left on, until cut-specific native notify/section remapping is verified.

Each definition currently has one rule, not a stack. Generated previews/raw importer sources
cannot be used as bases. Flatten multi-layer/multi-slot sources and keep keyed IK/FK, custom,
constraint and object channels compatible with the references throughout the action.
Unused imported `lockInfluenceWeights` metadata is exempt as described above. Existing
advanced offsets may request **Compute Pose Offset** once after updating to metadata-aware
validation; automatic Action Mapping recipes recompute their offsets themselves.
Affected controls require positive scale and matching Euler/quaternion keys; axis-angle pose
generation and sheared pose deltas are rejected. Key active IK-base transforms before deriving
their local offsets rather than relying on the normal exporter's implicit FK fallback.
The detector samples controls, not evaluated deform motion, and can miss between-sample
differences. Refresh the family list after renaming actions/definitions.

## PP Weapon Framework inspect

Author an action named **`inspect`** on the generated rig, keying both hands and weapon
controls as required. Start and finish near the idle pose for smooth blending. Keep a
complete player/weapon `idle` donor pair in the original library: Arsenal uses it for the
export skeletons, not for the inspect motion. No donor inspect clip is needed.

Run **Export All**, then run its **newly generated importer** in ZoneKit. There is no
additional Blender checkbox or manual montage/AnimCollection wiring.
In ZoneKit's **Python** input mode, paste the bare script path without `py` or
quotes. The `py "<path>"` form is for **Cmd** input mode instead.

The importer requires a current PP Weapon Framework source plugin with inspect support
and declares the framework dependency even when the weapon has no structural attachments.
It creates two mod-owned, single-sequence montages:

- Player: `MG_fp_<weapon>_inspect`, in the matching player animation folder's `Unique`
  subfolder, using `MainActionSlot`.
- Weapon: `MG_<weapon>_fp_inspect`, in the weapon AnimBP folder's
  `AnimSequences/fp/Unique` subfolder, using `DefaultSlot`.

These are the names and locations the framework resolves from the weapon's AnimBP.
The native weapon layer applies the player slot as a mesh-space additive overlay.
Arsenal configures player inspect relative to frame 0 of the mod-owned
`Idle/AS_fp_<weapon>_idle`; that non-additive idle must exist and use the same
skeleton. The weapon sequence remains non-additive and inherits forced root locking,
the root-lock reference mode and root-motion enablement from the mod-owned
`AnimSequences/fp/Idle/AS_<weapon>_fp_idle`, which must also exist with the same skeleton.
Fresh FBX imports otherwise lack the donor's root lock and can expose the weapon
root's calibration translation during inspect. This changes playback settings,
not authored keys, timing or positional offsets.
Arsenal creates fresh montages rather than copying draw/fire notifies. Re-import rebuilds
Arsenal-generated inspect montages to follow the current sequences and durations. Do not
edit those generated montages manually. A conflicting authored montage is reported rather
than overwritten. Removing the action does not delete previously generated inspect assets.

The framework supplies inspect input, availability checks and interruption handling;
Arsenal does not install a second input implementation. Activate the framework in game
and use its configured inspect binding. Package and **Prepare Release** as usual.
Preview and gameplay-test the new animation, including aiming/firing/reloading interruptions;
successful asset generation alone does not establish runtime acceptance.
Viper gameplay testing confirmed triggering and firing interruption, but the
vertical offset persisted after the player additive repair: the gun and both hands
rise together immediately. Native readback then found weapon inspect lacked the
forced reference-pose root lock used by working weapon Idle/reload/equip. Its root
track contains a 147.534 cm height offset while the mesh reference root is at zero.
The importer now preserves that weapon root-lock contract too. Re-export with
current source to regenerate the importer, then re-import and repackage.
Correct inspect positioning and blending still need a fresh gameplay check;
do not move the authored animation to compensate.

## Preparing the packaged mod

Run the latest generated importer in ZoneKit. It creates **prepare_release.py** in the
mod's **Arsenal** folder. Use ZoneKit's **Package Mod**, wait for successful completion,
then run `py "<full path to Arsenal/prepare_release.py>"` in ZoneKit's Python bar, or open
that generated file in Blender's Text Editor and choose **Run Script**. No `.cmd` file is
needed. If the mod depends on PP Weapon Framework, the import completion dialog shows
the exact command and warns not to distribute the original package. Preparation runs
after packaging, not automatically during import. It creates and verifies a separate release copy without changing
your editor settings or original packages. Install/distribute the files from the folder it
opens; do not install both the old editor-mode package and the prepared copy.
See [release preparation and framework requirements](cfg_export.md#preparing-a-release-package).

## Updating old canted-aim actions

Character-only canted/offset-aim imports now compose the idle weapon under the animated
character weapon carrier. Previously the hands moved while the weapon stayed at idle.
The idle weapon remains a preview/baking stand-in: export still writes only the character
FBX, not a replacement weapon idle.

**Reloading the add-on does not change actions already baked into a saved project.**
Regenerate the affected actions with **Import Weapon**, then **Retarget Animation**, in
a separate new scene using the same donor and existing **ZoneKit Export** folder. For AK74:

- `Idle_IdleToOffsetAim_01`
- `Idle_OffsetAim-Idle_01`
- `Idle_OffsetAimToIdle_01`

For an existing edited project, keep a backup. Rename the old clips with a suffix such as
`__BeforeCantedFix` and give them a fake user (the shield icon) to retain them. Append only
the regenerated actions from the separate saved project, keeping the corrected actions'
exact original names; export matches those names, not an appended `.001` variant.
Select the corrected action in the Action Editor to preview it. Review/reapply any edits
you made to those clips; do not delete edited actions or rebuild your existing scene in place.
Other actions and custom meshes do not need replacing. Export skips the renamed backups.
Then **Export All**, run its fresh ZoneKit importer and repackage. Native donor files are unchanged.

## Keeping edited animations correct on export

**If a control's pose matters in an animation, key it in that animation.** A pose that looks right
in the viewport is not necessarily stored in the selected action.

Blender can keep an unkeyed control where you left it while editing another action. Export treats
each action independently and resets unkeyed transforms to rest, so one animation's changes do not
leak into the others. This can make a hand jump away from the gun or an elbow bend differently in
the FBX, even though the viewport looked correct.
Action Mapping stage recipes first fill omitted channels from their configured Idle pose.
Key a channel in the stage when it should differ from that baseline.

### Which controls need keys?

For an arm using IK, check these controls on the generated Rigify rig. `.L` and `.R` mean the
character's left and right, not the left and right of the screen.

| Purpose | Left arm | Right arm | What to key |
| --- | --- | --- | --- |
| Hand position and orientation | `hand_ik.L` | `hand_ik.R` | Location, Rotation and Scale |
| Upper-arm IK orientation and scale; affects the elbow bend | `upper_arm_ik.L` | `upper_arm_ik.R` | Optional: see below |
| Elbow pole target, when used | `upper_arm_ik_target.L` | `upper_arm_ik_target.R` | Location, Rotation and Scale |
| Selects FK or IK | `upper_arm_parent.L` | `upper_arm_parent.R` | The **IK/FK** custom property |

On this Rigify rig, **IK/FK = 0 is IK; 1 is FK**. Intermediate values blend them.
Keying that switch does **not** key the hand, upper-arm or pole-target transforms.

**Unkeyed upper-arm IK twist.** You do not need to key `upper_arm_ik.L/R` (or `thigh_ik.L/R`).
If the action leaves its rotation or scale unkeyed while the limb uses IK with the pole off,
export calculates them on every frame from the FK arm. It turns the IK upper arm about its own
axis until it points the same way as the FK upper arm, and matches the FK arm's scale. That
is the result Rigify's **Snap IK->FK** gives, but the hand stays where you keyed it. The
viewport may still show a leftover twist from another action. To see exactly what will be
exported, use Snap IK->FK and key the control.

Key the control yourself to choose a different elbow direction. Keyed poses are preserved.
Its location is still reset to rest when unkeyed.

**Brief arm flips visible only in game.** Rigify's **Snap IK->FK (Action)** can key equivalent
upper-arm or thigh IK twist angles a full turn apart, for example 0.1 and 6.4 radians.
Whole-frame poses look correct, but interpolating between them spins the limb. Export samples
four times per frame, so those intermediate poses also reach the game.
Export unwraps these Euler Y twist jumps along the shortest angular path on a temporary action,
including the curve handles. Your saved keys and keyed poses are unchanged; hand controls,
IK/FK switches and constraint influences are not rewritten. Reload the updated add-on and
**Export All** again, run its fresh ZoneKit importer, then repackage. The export-code change
invalidates the old animation cache automatically.

If you edit a leg using IK, the equivalent controls are `foot_ik.L/R`, `thigh_ik.L/R` and
`thigh_ik_target.L/R`, with the IK/FK switch on `thigh_parent.L/R`.

Also key anything else you deliberately animate:

- In FK, the arm controls are `upper_arm_fk.L/R`, `forearm_fk.L/R` and `hand_fk.L/R`.
- Key `Weapon`, `Camera`, finger controls and other pose controls in each action that depends on
  their edited transforms.
- If you change a **Child Of** or other constraint's Influence, key that property too.
  Constraint keys do not replace transform keys, and transform keys do not store the Influence.

You do not need to key every bone in the rig. Key the controls you use and the offsets they depend
on; leave generated `ORG-`, `MCH-` and `DEF-` bones alone.

### A safe editing workflow

1. **Choose the action first.** Select the generated rig, enter Pose Mode and select the intended
   action in the Action Editor. Check the action name before inserting keys.
2. **Choose FK or IK for each arm.** Set the IK/FK property and key it by right-clicking the
   property and choosing **Insert Keyframe**. If switching modes mid-animation, use Rigify's
   snapping controls to preserve the pose and key the controls on both sides of the switch.
3. **Store the starting offsets.** For an IK arm, select its hand, upper-arm IK and any pole-target
   controls you use from the table above. At the action's first frame, insert keys for
   **Location, Rotation and Scale**. Use that keying set, or insert keys on those transform
   properties in the Item panel. Do not rely on an unspecified default keying set.
4. **Animate and key your edits.** Add transform keys wherever the intended pose changes.
   Key constraint Influence separately when it changes. Auto Keying can help, but do not assume
   it stored controls or properties you did not touch.
5. **Check the end pose.** Scrub to the last frame and confirm the hands, elbows and weapon are
   correct. Add keys for the intended end pose. For a fixed offset, the first and last values
   should be identical; for motion, key the different poses you actually want.
6. **Repeat for every affected action.** Keys in `reload` do not supply offsets for
   `idle_to_aim`, `aim_to_idle` or `idle_aim`. Check both transitions separately.
7. **Export and inspect before packaging.** Review export errors, then preview the imported
   sequences in ZoneKit. Compare the first, middle and last frames with Blender.

When checking an existing action, first establish the pose you actually intend. Do not blindly
key a hand position inherited from whichever action you viewed previously. Save a copy before
repairing keys.

### If export reports an unkeyed IK control

The exporter checks every integer frame and rejects active IK-chain controls with non-rest
transform properties that are not keyed in the action. Pole targets are checked only while
Rigify's **Toggle Pole** is on; disabled pole targets do not block export. If the toggle is
animated, the check follows its value at each frame. Hand IK controls are still checked while
IK is active, regardless of the pole toggle. Unkeyed upper-arm IK rotation and scale are
calculated from the FK arm instead (see above), unless the pole is on. The error names the
control, action, frame and missing properties.

Select that action and control, restore the intended pose, and key **Location, Rotation and
Scale**. For example, an error naming `upper_arm_ik.R` needs keys on that control, not just
`hand_ik.R` or the IK/FK switch. Then re-export.

**Export All stops if any selected action fails.** It clears the copied import-script path and
does not generate a new import script. Successfully written FBXs and older files may still exist
in the output folder; do not run an old import script or package those files as a successful export.
Fix every reported action, then export again.

The error popup names each failed action and its reason; the system console includes
the traceback. There is no separate action-selection/status panel to maintain.

Hip-fire recovery (`shoot_end`) and aimed-fire recovery (`shoot_aim_end`) are separate actions.
Repairing keys in one does not repair the other. If only aimed recovery throws the elbow out,
compare its `upper_arm_ik.R` transforms with the intended aimed pose in `idle_aim`/`shoot_aim`;
the hand can stay on the gun while an unkeyed upper-arm orientation changes the elbow drastically.
Restore the intended upper-arm pose and key Location, Rotation and Scale in `shoot_aim_end`,
including its end pose. Do not copy the whole idle action over the recovery animation.

This check is a safety net, not proof that every edit is keyed: it does not validate all FK,
finger, camera, constraint or other custom-property changes. If an FBX differs from the viewport,
check those keys too.

## Static meshes

Static FBXs are written to `<output>/_Stalker_2/weapons/<Weapon Category>/p_<weapon>/AnimMesh/`.
The main mesh name supplies the weapon namespace (falling back to the custom weapon name
when it is still named after the donor); mapped joints and attachment object names supply
the part names. The weapon category is inferred from the selected template, not entered manually.

- Every mesh bound to the weapon rig (parented to it, or with an Armature modifier pointing at it) is exported.
- The **main weapon mesh** is the one weighted to the most weapon bones. Its object name is the weapon name (`e9`), and it is split per bone: each face goes to the bone with the highest summed positive vertex weight, and the file is `SM_wpn_e9_SM_<joint>` (for example `Weapon` → `jnt_offset` → `SM_wpn_e9_SM_offset`). A positively weighted bone with no assigned faces blocks export in preflight: otherwise the CFG would reference a mesh that cannot be written.
- If a part has vertices but no assigned faces, check overlapping vertex groups, not just
  whether its group exists. Vertices weighted equally to both `jnt_bullet` and
  `jnt_bullet_shell` cannot produce both parts from the same faces. Select the intended
  shell geometry and remove its unintended bullet influence, retaining its shell weight;
  do not delete the shell geometry. Weights only on loose vertices cannot produce a part.
  Zero-weight group assignments do not own faces.
- If the main mesh still has the template's name (`udp`), the custom weapon name supplies its export namespace instead (`coolpistol`). The object itself is not renamed. Keeping the retail folder/file names would make ZoneKit classify those assets as overrides, replacing UDP and its unique variants. Artist-assigned custom mesh names are still respected. The CFG and import manifest use the same resolved name.
- In **Replace Base Weapon** mode, all static meshes use the mod-qualified replacement namespace
  regardless of the main object's name. Replacement is implemented by patching the selected item
  to reference those assets, not by shadowing retail mesh or animation packages.
- **Every other mesh** is exported whole as `SM_wpn_<weapon>_SM_<object name>`, for example a separate mesh called `magazine_full` gives `SM_wpn_e9_SM_magazine_full`. Its origin is the head of the mapped bone with the most weight on it. Use this for variants such as full and empty magazines: separate the mesh, keep the same Armature modifier and vertex group.
- Attachment names drop an existing `SM_` prefix and Blender's `.001` suffix, and replace a
  standalone donor token with the weapon namespace. For example, `SM_pt_udp_mag_full.001`
  becomes `SM_wpn_e9_SM_pt_e9_mag_full`, not a doubled-prefix or donor-named asset.
- Object names must be unique after naming; collisions block Export All. The error lists
  each conflicting output name followed by its source object/bone-part names.
  Numeric suffixes such as `.001` and `.002` do not make distinct export names.
  Rename intentionally different meshes distinctly; delete or unbind only unwanted copies.
- Generating the Unreal importer requires every planned static FBX to exist, not merely
  one of them. Missing files block importer generation without overwriting the old script.
  Correct the source geometry/weights and export again; do not run the old importer
  after a blocked export.
- First-person `AnimMesh` pieces are taken from the rest pose, so the current pose does not matter.
- Bone-mounted parts use their bone head as origin (translation only). Custom socket-mounted
  attachments use the socket's full local frame, including rotation.

### World model

The same button also writes the non-animated world model into the parent folder of `AnimMesh`: `<output>/_Stalker_2/weapons/<category>/p_<weapon>/SM_<weapon>.FBX` for the whole main mesh (not split per bone), and `SM_<weapon>_<object name>.FBX` for every other mesh (for example `SM_e9_magazine_full.FBX`). Geometry and mounts use the **first frame of the retargeted idle action**, normalised into the `Weapon` root's reference space. Idle weapon/player carrier motion is removed, but local part movement is retained. An offset magazine rest pose is not baked into the world model.

Export requires one unambiguous retargeted idle action, preferring this rig's action slots
and a canonical `idle` where present. Missing/ambiguous idle blocks Export All in preflight;
import/retarget idle or rename spare idle variants. Sampling restores the selected action,
slot, frame/subframe, pose position, pose channels and NLA setting. It does not change rig
rest data or first-person animation. Static outputs are rebuilt on export, so editing idle
updates the world geometry and mounts even when unchanged animation FBXs use the cache.

World models exclude bullet and shell geometry. Separate meshes weighted only to mapped `bullet` / `shell` joints are omitted; faces embedded in the main weapon or an attachment are removed when their highest summed vertex weight belongs to one of those joints. Keep ammunition weighted to the correct mapped joint. Magazines and other weapon parts remain, and the first-person `AnimMesh` exports still include ammunition for animations.

Installed magazines use their bone-local `AnimMesh` meshes, including when referencing an
existing magazine SID shared by several weapons. The importer automatically creates the
matching magazine mount sockets on the main world static mesh. Their positions come from
the mapped bone frames at idle relative to the world model's root, including the rotation
needed to reuse the existing bone-local mesh. No trial-and-error magazine offset is needed. A missing world
mount previously left the magazine at the weapon origin, making it protrude above the body.
This fix changes neither first-person animation nor shared magazine geometry.

Scopes, silencers and other configured attachments also need mounts on the world static mesh,
including **Reference Existing** items. Export now includes these sockets, with their full
idle-pose position and rotation converted into the world model's root-relative space.
They follow the same socket-marker edits and **Use Edits** setting as the first-person model.
Missing markers block Export All before writing files; use **Refresh Weapon Sockets** to restore
them. Do not offset the attachment geometry to compensate for a missing world mount: that would
break its first-person placement. The importer changes only the mod-owned world mesh, not shared
attachment assets or base-game skeletons.

Mod-owned attachments and magazines explicitly bind `MeshInWorldPrototypeSID` to their
socket/bone-local mesh prototypes; first-person geometry is shared, not offset a second time.
Configured attachment sockets take precedence over old vertex bindings when assembling a
world preview. Variants remain separate rather than being permanently merged into the body.
Referenced items keep their owner's world representation unless **Override Mesh for This
Weapon** is enabled; the override requires in-game first-person and world verification.
Actual in-game default/upgrade
component spawning and composed inventory icons still require acceptance for the chosen donor.

After updating the add-on, **Export All**, run the newly generated importer and repackage.
Previously generated import scripts do not contain the world-socket fix. Repeat for each
affected weapon's world model; sharing a magazine SID does not share the weapon's mount sockets.

### Skeletal carrier mesh

The export also writes `SK_<weapon>.FBX` from the donor's skeletal carrier mesh. Its root must keep the donor name (`jnt_wpn_udp` for the pistol). The donor FBX's outer `SK_udp` empty is removed from the exported hierarchy while preserving the armature's world transform: exporting that wrapper as `SK_<weapon>` makes Unreal import an extra root bone, which cannot merge with the template skeleton. Renaming only the armature does not fix an extra wrapper.

## Importing into ZoneKit

**Export All** also writes the import script and copies its path to the clipboard. It also writes:

- `Textures/*.png` next to the world model, from the weapon's Blender material (`_D`, `_N`, `_RMA` images). Materials whose diffuse image starts with `T_` are treated as original game materials and are not exported.
- `import_<weapon>.json`, a manifest of every exported file, texture and material.
- `import_<weapon>.py`, a script for the ZoneKit editor.

After **Export All**, paste the clipboard (the script's path, e.g.
`D:\WeaponWork\Blender Export\import_monkeygun.py`) into the ZoneKit editor's Python bar and
press Enter. The mod must already exist. Fresh scripts first recover missing donor copies and
repair their references, then import the skeletal carrier and apply socket edits, followed by
textures, materials, static meshes and animations. Generated manifests replace existing exported skeletal meshes, static meshes,
material textures and animations automatically, and refresh the mod's generated material instances with the
current texture assignments. UI images are also refreshed. A texture that cannot be reimported stops the
import instead of leaving the old one in place. The mount point is the **Mod Name** (e.g.
`/MonkeyMod`). Player/weapon skeletons come from the export settings; the standard material
defaults are `MI_PBR_Weapons` and `PM_MetalSolid`. See [setup recovery](cfg_export.md#recovering-missing-zonekit-setup).

Texture asset names replace punctuation such as periods with underscores; the exported PNG
filenames are unchanged. If two textures would map to the same asset, rename one image in
Blender and export again. Regenerate older import scripts to pick up this behavior.
Managed material asset names similarly replace spaces and other unsupported characters with
underscores; Blender material names and mesh slot matching are unchanged. If material names
would map to the same asset or mesh slot, rename one material and export again.

The latest generated setup/export and import scripts show an OK dialog when finished, with a
success, warning or error category. Warnings are counted for that run; inspect the Output Log
(and the setup report for setup/export) before packaging. Failures still raise the original
exception. Older generated scripts must be regenerated to gain notifications. Unreal's
`-unattended` mode logs the dialog without waiting for input; an import `--dry-run` prints its
plan without a completion dialog.

Animation tasks explicitly use `FbxFactory` with **Preserve Local Transform** enabled.
Interchange's global-to-local reconstruction changes rotations and scales in stretched hierarchies,
even when that option is set. An explicit factory alone does not route existing Interchange assets
through the legacy importer: the script temporarily disables `Interchange.FeatureFlags.Import.FBX`
for the animation batch and restores its previous value in `finally`, including on failure.
No persistent global setting change or base-game skeleton save is needed.

The importer rejects both planned static-mesh package collisions with `/Game` and old vanilla-named
static meshes still present in the mod. Re-exporting under a new name does not remove previously
imported assets: back up and archive the old **mod-owned** packages outside `Content` before importing
again. Do not delete or check out the corresponding base-game assets.
This protection also applies in **Replace Base Weapon** mode; only its selected vanilla item
CFG is patched intentionally. Regenerate with **Export All** after changing modes.

### Additive playback and handoff

The game's collection plays `idle_add` and `idle_aim_add`, not the nonadditive `idle` and
`idle_aim` used as additive reference poses. After importing an edited idle, the script
regenerates its existing additive companion's bone tracks from that idle. It retains the
companion's duration, curves, additive mode and base-pose reference settings. An explicitly exported
additive companion is left alone. This keeps the runtime resting pose and the edited transition
in the same local-bone representation, even where their visible hand positions were already equal.

Do not convert these assets to mesh-space additives based only on a graph node name.
That conversion was tested in game and caused a tilted default view and severe arm
deformation in game; it has been reverted. The importer preserves the donor's local-space
idle mode and preserves exported overlays' additive settings across FBX reimport. Full-pose comparisons and
isolated virtual-attachment composition do not validate the complete runtime graph.

The legacy FBX importer can reset an existing sequence's additive mode and reference settings
when replacing it. The script captures those settings before import and restores them afterwards.
It checks the restored values and reports an error instead of silently saving a missing reference.
If an exported player overlay has already lost its additive settings, the script recovers them
from the matching template sequence, using the mod's matching reference animation when available.
Existing nonzero additive modes and custom reference settings are preserved. Plain `idle` and
`idle_aim` remain nonadditive. A correct full-pose sequence preview alone does not confirm that an
overlay is configured correctly for the game's additive graph.

### Overlays edited in Blender

Fire (`shoot`, `shoot_end`, `shoot_aim`, `shoot_aim_end`), `empty_click`, `empty_click_aim`, `equip`,
`unequip` and the offset aim clips are additive overlays, like reload, melee, `break_bullet` and the aim
transitions. The setup script exports all of them except the `*_add` idles, so they are imported and
exported like any other clip, edited or not. An exported overlay keeps its additive mode and the mod's
reference (for most, the mod's exported idle), so the game shows the pose you see in Blender. The
weapon-only clips (`idle_boltlock`, `break_bullet_idle`) and the character-only offset aim clips write
just their own half. Character and weapon clips whose names differ only by a trailing number, such as
the M16's `sight_holographic_attach_BuckGrenLaunch2` and `..._BuckGrenLaunch`, import as one action and
export both halves. Delete actions imported before this pairing, then import and retarget them again.
Until then, export skips them with a warning.

The donor's offset (canted) aim clips have no weapon half and still hold the donor's FK arms, so the left hand
slides along the weapon and ends at the donor's grip, not yours. To fix this, select the rig in Pose Mode, make
`IdleToOffsetAim_01`, `OffsetAim-Idle_01` and `OffsetAimToIdle_01` active in turn, and use
**F3 > Copy Hand Grip** with `idle_aim` as the source. This replaces the arm's IK channels with constant keys copied from
the source's first frame. The IK hand follows the weapon, so the hand stays at your aimed grip while the weapon
cants. Then export again.

**Copy** selects **Arm IK** (the original behaviour), **Fingers Only**, or **Arm IK and Fingers**.
Use **Fingers Only** to match a transition's grip to `idle_aim` without replacing its arm motion.
Run it for each hand that needs matching, then re-export. This copies palm and finger controls,
including the master curls, and explicitly keys unkeyed masters at rest so another action's curl
cannot leak into the preview. It holds that grip for the whole target action; do not use it on
reloads or other clips with intentional finger movement.

Check `idle_to_aim`, `aim_to_idle` and the three canted-aim clips against the idles they join.
Smooth playback of each individual action does not guarantee a smooth in-game blend: a transition
can still have the donor's finger pose while an edited idle has your new grip. Export resets
unkeyed controls, so switch actions after resetting the pose when checking these joins in Blender.
If you change the source grip later, reapply the copy to the affected transitions; the copies
are keyed snapshots, not live links to the source action.

Clips absent from the blend stay as the setup copied them, as described next.

### Copied overlays left unexported

Copied, unedited shooting/recovery and equip overlays must still subtract their **original**
reference pose. Repointing them to an edited idle without rebasing their raw tracks introduces
an unwanted offset. The import manifest records the template weapon; the importer restores an
overlay's original reference only when every raw track/key and its additive settings still
match the template. Exported or independently modified overlays keep their custom references.
Using a base-game reference is intentional; the base-game package is never edited or saved.

Unmapped `jnt_l_weapon` and `jnt_r_weapon` sockets retain their donor component-space animation.
Their hidden Rigify raw-copy bones are not animated controls and do not drive the character mesh;
exporting their static poses can corrupt runtime attachment/IK behavior despite perfectly matching
visible wrist and fingertip poses. Explicit control mappings still take precedence.

The bake samples four times per action frame (120 Hz with a 30 FPS template), including evaluated
FK/IK constraints at subframes. Socket component poses interpolate between the donor's native
samples; their compensated local transforms are then solved at every bake sample. Integer-frame-only
tests miss the excursions produced when Unreal interpolates changing parent/child compensation.
The FBX exporter retains those subframe samples, and the importer uses automatic source-rate
detection instead of forcing 30 Hz. Clip durations still follow the template FBX frame rate, as
before; the saved scene FPS is restored after export. For real-time viewport comparisons, use
the template rate too (30 FPS for UDP). A scene saved at 25 FPS plays the same keys more slowly.

### Animation montages

The setup script copies and renames the template's montages into your mod (for example
`MG_monkeygun_fp_reload`) and patches references between the mod-owned assets. Fresh import
scripts can recover this setup if copies are missing. Montage slot tracks are not rewritten
through editor Python: the embedded reference patcher changes the mod copies' package name
tables while preserving slots, sections, timing and notifies. The importer updates the
`AnimCollection` and reports montages still referencing template sequences. Resolve those
warnings before packaging; do not rebuild donor montages or modify the shared `/Game` originals.
The new, clean [inspect montages](#pp-weapon-framework-inspect) are a separate generated
asset type, not a reconstruction of an existing donor montage.

The collection's `Reloading`, `OneHandReloading` (used while holding a detector),
and `AttachingBySID` magazine keys are **replaced**, not duplicated. A normal
donor magazine becomes your preinstalled magazine; an extended donor magazine
(name containing extend/increase/big/large/long/drum) becomes your first other
magazine. `AttachingBySID` silencer/laser keys are similarly replaced with the
configured attachment SID of the same kind, including custom IDs. For example,
`EN_Silen_1` becomes `EN_Silen_2`, and the obsolete `EN_Silen_1` entry is removed.
The full animation structs are retained, not rebuilt from text. If the target
SID already exists, its value is preserved and only the obsolete donor entry
is removed. This also cleans up duplicates created by earlier importer versions.
Unrelated entries remain unchanged. Ambiguous same-kind attachment replacements
produce a warning rather than choosing a target arbitrarily.

A custom attachment copied from a donor that is **still configured** (for example
a custom red dot copied from `EN_GoloScope_1` while `EN_GoloScope_1` stays
compatible) cannot take over the donor key. Instead it gets its own
`AttachingBySID` entry copied from the donor's. Mod-owned attach/detach montages
whose `AnimNotify_AttachItem` notifies spawn the donor are duplicated as
`<montage>_<your SID>`, and the copies' notifies are rebound to your SID. The
donor entry and montages are unchanged. Without this entry the game has no attach
animation for the item and the weapon stays in the attach state: the scope is
invisible, and the weapon cannot fire or sprint. Check
`collection attaching_by_sid: <your SID> copied from <donor SID>` in the log.
Donor montages outside the mod cannot be copied; a warning asks you to add the entry
by hand. A failed donor copy for a permanent structural part blocks import.

Permanent structural/technician parts without attach donors use mod-owned copies of
the weapon's `EquipWeapon` pair, with a `FinishRequestedInstallAttach` notify at
0.03 seconds on the character montage. The same pair can finish installing any of
these parts; it does not spawn a hard-coded donor SID. Detach clips remain empty.
The importer repairs empty structural entries written by older versions, preserves
complete custom pairs and rejects partially authored pairs. Regenerate the import
script before importing; existing generated scripts embed the older implementation.

Check `collection <map>: <donor SID> -> <your SID> (replaced)` in the log.
The exact resulting keys and values are checked before saving; failed readback
or save restores the original collection. If the template has no silencer attach
entry to copy, a warning says so. Detaching a silencer has no animation, matching
the base game. The step is safe to re-run.

The importer takes detached native struct copies and ordinary map snapshots before
editing. ZoneKit property reads can be shared views: changing one also changed the
old rollback/readback state in earlier scripts, leaving visible but unsaved entries.
The owning collection is now marked dirty before saving. Internal animation maps
are never rewritten through generic struct text import. These are SID-keyed maps,
not ordered magazine lists; editor display order does not select the magazine's
animation. Existing configured values win over obsolete donor duplicates.

The importer also updates `BindedAttachSid` on the mod montages' `AnimNotify_AttachItem`
notifies. These select the item joined to the hand and then attached to the weapon; adding
an `AttachingBySID` collection entry alone does not update them. Donor magazine SIDs are
mapped by magazine role, and donor silencer/laser SIDs to the configured attachment of
the same kind (including custom attachment IDs). For a UDP-based weapon using
`EN_Silen_2`, both silencer notifies change from `EN_Silen_1` to `EN_Silen_2`.
Check the `notify BindedAttachSid` log lines. Other notify properties, timing, sounds,
and the CFG's mounted mesh overrides are left unchanged. Readback/save failures restore
the previous SIDs and produce a warning. Multiple configured attachments of the same
kind cannot be resolved to a single notify target automatically; set those notifies
on separate attachment-specific montages by hand.

After updating the add-on, re-export to regenerate the embedded import script, run it
in ZoneKit, and repackage. Check both the in-hand attachment model during the animation
and the mounted model afterwards in game.

Running the script with a normal Python prints the import plan without needing Unreal (`--dry-run`).

## Output

Files mirror the library: `<output>/_STALKER2/Animations/Player/AnimSequences/pt/<new>/<Category>/AS_fp_<new>_<action>.fbx` and `<output>/_STALKER2/Animations/Weapons/pt/<new>/AnimSequences/fp/<Category>/AS_<new>_fp_<action>.fbx`. The action name is the file suffix. The export refuses to write inside the library folder. `<output>/arsenal_animation_cache.json` records what each action was last baked from; it is not imported into ZoneKit.

## Debug output

Debug output is a developer diagnostic, not an Export-panel button. In Blender's Python Console,
run `bpy.ops.object.arsenal_debug_report()` to write a plain-text summary of settings,
rigs/meshes, static plans, derived weapon data and the last import manifest. It goes to the
clipboard, system console and an "Arsenal Debug" text block.

## How it works

- The exported pose is sampled after Rigify evaluates its constraints. Mesh-driving `DEF-` bones supply the hand, finger/palm, arm-twist and sleeve deformation. `ORG-` bones or controls are used only where no deform counterpart exists.
- Mapped bones export the evaluated translation, rotation and scale. A rotation-only **retarget input** mapping does not discard translation or stretch on export: doing so moves an IK wrist and breaks the pose. Bone names and the rest skeleton remain unchanged.
- Conversion saves the complete source-to-deform mapping, including bones with no corresponding Rigify control.
- Local transforms are solved using Unreal's TRS composition, rather than Blender's shearing matrix hierarchy. The paired weapon uses the same reconstructed character pose.
- Bones with no matching rig bone keep the template animation. If an action is longer than the template, the last template frame is held.
- Each action is exported on its own: any control the action does not key is treated as being at rest, not wherever another action left it. Blender's viewport doesn't do this, so when switching actions a control keyed only in one action (for example a finger edited only in `reload`) stays posed in the viewport. Key a control in every action where its pose matters.
- The rig's first upper-arm deform bone carries the arm's full twist, as the game's `jnt_*_arm` does (Rigify's default removes it), because the game blends our clips with its own bone by bone.
- `jnt_spine_01` and `jnt_spine_02` keep the template's twist, length and translation; only their bend follows the rig. Rigify's stretchy spine matches the joint positions but not those frames, and the game's look and crouch layers rotate the spine in those frames. Everything from `jnt_spine_03` outwards follows the rig exactly.
- Existing animation additive types and reference poses are retained on reimport. Raw-pose validation alone is insufficient: additive extraction, the consuming graph and its virtual attachment bones must also be checked. A distorted idle reference can change reload, equip and shooting overlays even when the reload's own raw joints match.
- The weapon file follows the character's `jnt_weapon` bone, uses the rig's `Weapon` control for `jnt_offset`, and copies the character's hands.
- The template frame rate is kept; the first action frame is written at time 0, and the action length can change. Export restores the saved scene FPS afterwards.

## Known limitations

- Arbitrary Blender shear cannot be represented exactly by FBX/Unreal TRS tracks. The reload regression checks 4,510 evaluated arm/hand/sleeve vertices over 94 frames in FK, blended and IK modes. The saved Unreal reload pair was also checked in both raw and compressed evaluation (14,852 bone poses): maximum position/rotation error 0.000438 cm / 0.000207 degrees. Comparing those actual Unreal transforms with the evaluated viewport gives index-finger error below 0.000374 cm and sleeve error below 0.000684 cm. The largest remaining geometric error is approximately 0.0251 cm (0.251 mm), on the non-uniformly scaled pinky tip. Matching joint transforms alone does not prove matching deformation. Runtime montage blends, aim offsets and other procedural layers remain additional sources of differences.
- `idle_aim` and related frames export the aim-compensated weapon position, so they differ slightly from the original FBX.
- The weapon FBX keeps the original root node name (`jnt_wpn_udp`).
