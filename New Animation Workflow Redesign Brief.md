# Arsenal Feature Design Brief: Action Mapping & Variant System

## 1. Overview & Objective

Arsenal is a Blender addon for importing, editing, and exporting **STALKER** 2 weapon animations. Currently, each imported animation becomes an independent Blender `Action` (often 70–**100**+ actions per weapon), causing heavy duplication across aim states, magazine types, scopes, silencers, and underbarrel attachments.

The goal of the **Action Mapping & Variant System** is to drastically reduce authoring overhead while preserving full compatibility with **STALKER** 2 and ZoneKit export pipelines:
- **Author once, derive many:** Artists author or clip a small set of base poses, actions, and reload segments, while Arsenal automatically derives variant actions during export.
- **Attachment-aware:** Expected families and slots adapt automatically to the weapon's configured attachments (scopes, magazine types, silencers, foregrips, underbarrel launchers/shotguns).
- **Simple, artist-friendly UI:** Complexity is handled by pre-defined internal recipes—invisible to the user—while the UI exposes clean collapsible families and action dropdowns.
- **Non-destructive:** Source and clipped actions are never overwritten during cooking or export.

### Current implementation status

The source-checkout workflow implements stage composition, aimed/canted/scoped offsets,
scoped and underbarrel pose switches, and underbarrel-state endpoint recipes for existing
native donor outputs. Module shooting/reloading remains independently authored; it is
not derived from ordinary weapon shooting/reloading. Explicit optional motion overrides
still take precedence. Native grip routing is separate from these baked recipes.

Conditional grip playback remains an acceptance gap: the Viper's exported pose and both
native collection bindings are verified, but installation still fails to select the authored
grip idle in game. The required behaviour is grip idle while installed, reload entry/exit
between that pose and the ordinary reload motion, and ordinary idle/reload after removal.
Do not treat binding alone as completion or offset shared no-grip reload outputs.

Sparse stage composition and short transform-join blends are implemented. Authored-duration
native montage repair has disposable write/reload and fresh-process coverage; it retains per-clip event proportions,
not authored event/contact alignment. Native-safe segment-cut export, general join repair,
multi-rule stacks and advanced paired/twin/one-hand magazine mechanics remain future work.
Matching timing and pose endpoints is not native gameplay acceptance.

---

## 2. User Interface Design (`Action Mapping`)

The UI stays intentionally minimal and integrates alongside Arsenal's existing weapon setup workflow (`4. Create Your Custom Weapon` / Attachments & Upgrades).

### Layout & Visual Structure

- **Collapsible Family Headers:** Each family displays its name and a `(matched / total)` completion counter (e.g., `Idle (5/5)`, `Fire (3/3)`, `Holster (1/2)`).
- **Slot Rows:** Expanding a family reveals named animation slots. Each row displays:
    - **Slot Label** (human-readable role, e.g., `idle pose`, `aim pose`, `canted aim pose`, `jam pose`, `empty pose`)
    - **Assigned Action Name** (or a clear **Missing** indicator when unassigned)
    - **Blender Action Dropdown Selector** (`bpy.types.Action` picker)

### Example Panel Structure

```text Action Mapping

Idle (5/5) >
    idle pose          *idle*                 [v]
    aim pose           *idle_aim*             [v]
    canted aim pose    *OffsetAim-Idle_01*    [v]
    jam pose           *break_bullet_idle*    [v]
    empty pose         *idle_boltlock*        [v]

Fire (3/3) >
    shoot              *shoot*                [v]
    shoot end          *shoot_end*            [v]
    empty click        *empty_click*          [v]

Reload (3/3) v Holster (1/2) v Attach (1/1) v Melee (5/5) v Jam (1/1) v Fire mode (1/2) v Inspect (1/1) v

```

---

## 3. Action Mapping & Slot Taxonomy

Cross-referencing **STALKER** 2 weapon action sets (e.g., `**AREV**`, `**AKS74**`, `**UDP** **PISTOL**`, `AS Lavina`) consolidates all weapon animations into **8 core families** (plus an optional `Inspect` family for custom/modded setups).

| Family | Core & Conditional Slots | Notes & Normalization Rules |
| --- | --- | --- |
| **Idle** | `idle`, `idle_aim`, canted aim (`OffsetAim-Idle_01`), jam idle (`break_bullet_idle`), empty bolt-lock idle (`idle_boltlock`), plus conditional `idle_grip`, scoped firing poses and inactive/active underbarrel idle (`Idle_EnGL01_01`, `IdleActive-EnGL01_01`, `BL01` equivalents). | Aim/scoped/canted and underbarrel switches are derived outputs, not pose inputs. Vertical grips use native shared-pose routing rather than baked grip variants. |
| **Fire** | `shoot`, `shoot_end`, `empty_click`, plus derived/overridable aim, scope wildcard (`shoot_aim_scope_<scope_id>`, `shoot_aim_scope_<scope_id>_end`), and underbarrel fire slots (`shoot_GrenLauncher`, `Shoot-EnGL01_01`, `Shoot-BL01_01`). | Configured scopes add optional firing aim poses under Idle. Scoped-fire recipes use matching native donor output tags; custom scope names do not invent new outputs. |
| **Reload** | **Start (Optional)** (`reload_start`), Remove/Insert Magazine and Bolt Rack, configured extended-magazine Remove/Insert, independent Module Reload (`Reload-EnGL01_01`) and shotgun Module Tactical Reload, plus optional main-weapon state-reload overrides. | Empty/tactical/renewal and state-qualified main-weapon reloads use stage recipes. Module reload is not main-weapon reload. Advanced paired/twin/one-hand mechanics remain unverified. |
| **Holster** | `equip`, `unequip`, plus optional underbarrel-state motion overrides. | State-qualified outputs wrap the base motion; equip uses exit blending and unequip entry blending. Normalizes `unqeuip` to `unequip`. |
| **Attach** | Magazine attach/detach (`mag_<mag_id>_attach`, `mag_<mag_id>_detach`, `Attach-Mag*`, `Detach-Mag*`), scope attach (`sight_<scope_id>_attach`), `silencer_attach`, and underbarrel attach (`grenlaunch_attach`, `Attach-EnGL01_01`, `Attach-BL01_01`). | Dynamically populated from configured attachments. Can reuse clipped `remove_mag` / `insert_mag` actions when standalone mag attach/detach actions are not authored. |
| **Melee** | `melee_in`, `melee_out`, and numbered strike variations (`melee_action_01..N`), plus underbarrel variants (`*_GrenLauncher`, `*_BL01`) if applicable. | Supports variable numbers of melee strike actions per weapon. |
| **Jam** | `break_bullet` (`BreakBullet_01`), plus optional underbarrel-state clear-jam overrides. | State-qualified clear-jam outputs wrap the authored base jam motion; no automatic bolt-rack substitution is implemented. |
| **Fire Mode** | Selector transitions (`change_level_*` / `FireType-*`) and aimed variants (`*_aim`). | Hidden on single-mode weapons (e.g., pistols without fire selectors). |
| **Inspect** *(Optional)* | Custom inspect action slot(s). | Included only when inspect animations are present or enabled for custom weapon mods. |

---

## 4. End-to-End User Workflow

1. **Import Weapon:**
- The user imports a weapon and its animations using the existing Arsenal import pipeline.
- Arsenal inspects the weapon's configured **Attachments & Upgrades** (scopes, magazine variants, silencers, grips, underbarrel modules) to determine which families and attachment-specific slots apply.

2. **Auto-Match & Flag Missing Slots:**
- Arsenal scans imported Blender Actions, normalizes naming conventions (`camelCase`, `snake_case`, `-` vs. `_`, `_01` suffixes, known typos like `unqeuip`), and auto-populates matching family slots.
- Any expected slot without a matching imported action is marked as **Missing**, reflected in the family's `(matched / total)` counter.

3. **Clip or Author Missing Actions:**
- To fill a missing slot (for example, `bolt_rack` or a standalone `idle_boltlock`), the user either duplicates an existing action (such as `reload`) and trims/clips it to the target section, or animates a new action.
- The user opens **Action Mapping**, locates the missing entry, and selects their newly created or clipped action from the dropdown.

4. **Export & Automatic Recipe Cooking:**
- When the user exports, Arsenal evaluates all active capabilities and slot assignments using **pre-defined internal recipes**.
- Generated and re-composed actions are baked into temporary actions, exported with exact **STALKER** 2 / ZoneKit action names, and cleaned up immediately after export.

---

## 5. Internal Re-Composition Architecture (Pre-Defined Recipes)

Re-composition logic is defined internally within Arsenal and remains completely hidden from the user interface.

### How Recipes Cook Output Actions

1. **Sequential Stage Composition (`Reload` & `Attach`):**
- The first Reload entry is **Start (Optional)** (`reload_start`), for motions such as pulling the bolt back before removing the empty magazine. Empty optional inputs are not marked Missing.
- Core reload inputs are stitched in sequence to produce target actions:
- `reload` = optional `reload_start` $\rightarrow$ `remove_mag` $\rightarrow$ `insert_mag` $\rightarrow$ `bolt_rack`
- With Start unassigned, `reload` = `remove_mag` $\rightarrow$ `insert_mag` $\rightarrow$ `bolt_rack`.
- `reload_tactical` = `remove_mag` $\rightarrow$ `insert_mag` *(omits `bolt_rack`)*
- `reload_renewal` = `insert_mag` *(omits `remove_mag` and `bolt_rack`)*
- Start is never used in tactical/renewal reloads or magazine attach/detach. Extended empty reloads share Start and Bolt Rack, using their own remove/insert stages.

- Stage clips can also feed attachment recipes (e.g., `remove_mag` $\rightarrow$ `mag_*_detach`, `insert_mag` $\rightarrow$ `mag_*_attach`).

2. **Pose Offset Deltas (`Aim`, `Scope`, `Canted Aim`) and Native Grip Poses:**
- Reference pose pairs (such as `idle` $\rightarrow$ `idle_aim`) automatically compute per-bone transform deltas.
- Recipes apply these deltas to base animations to produce variants like `shoot_aim`, `empty_click_aim`, and `shoot_aim_scope_<scope_id>`.
- Configured scopes expose optional **firing aim pose** inputs under Idle. Matching native
  scoped shoot/shoot-end/empty-click outputs use that pose; blank inputs keep the generic
  Aim pose. Tags match configured identifiers, native source SIDs or unambiguous native
  Attach targets. Scoped entry/exit transitions use the same selection; OffsetAim/canted
  firing uses the Canted pose.
  Ambiguous selected scope mappings fail explicitly. No new donor output names or held
  scoped-idle animations are invented; other scopes and ordinary aimed fire are unchanged.
- Vertical grips instead follow native AREV-style playback: one authored grip pose feeds
  both native GripIdle/GripAimIdle fields. Viper-like donors without a grip clip get a
  player-only pose export bound to their mod-owned collection. No baked grip-fire/reload
  variants or Blueprint edits are added. Selecting **Grip** automatically chooses native
  grip behaviour, without a manual donor setting; a barrel-shaped mesh alone does not
  activate the state. Native save/reload is verified; in-game transitions and placement
  still require acceptance.

3. **Attachment Transition Blends (`Underbarrel GL / **BL01**`, `Silencer`):**
- When an underbarrel or attachment state is active on the weapon, recipes blend the entry and exit windows of base sequences into the attachment's idle pose while keeping core middle motion intact—producing outputs such as `reload_gl_tactical_extended` or `Reload-MagDefault_EnGL01_01`.
- Configured underbarrels expose inactive Idle and active/module-selected Idle separately.
  Native SwitchOn/SwitchOff blend those first poses over the original donor duration.
- Main-weapon state-qualified reloads and magazine attach/detach first compose the
  appropriate stages, then apply the ordinary-Idle-to-state-Idle delta in the first/last
  10%. Scope/silencer attach, jam, melee and holster reuse corresponding base motions.
  Equip blends only at exit; unequip blends only at entry.
- Module Shoot, Module Reload and shotgun Module Tactical Reload are distinct authored
  inputs. Optional main-weapon reload/equip/unequip/jam overrides can replace a generated
  output; clearing them restores automatic generation. Missing or ambiguous state poses
  skip the recipe instead of guessing. No Blueprint graph or new gameplay notifies are added.

### Fallback & Warning Rules on Export

- **Guarded Standard Stage Reuse:** Recognized extended/increased/large/huge outputs without
  a corresponding configured magazine can reuse standard stages with a warning. Configured
  extended magazines require their own Remove/Insert inputs. Underbarrel state wrappers
  also require their state pose; module shooting/reloading never falls back to ordinary
  weapon shooting/reloading.
- **Non-Blocking Export Warning:** Whenever a recipe falls back to a standard clip—or skips an output because a required base slot is still **Missing**—Arsenal logs a clear, non-blocking warning during export listing which output action used a fallback or was skipped.
- **Zero File Clutter:** Temporary baked actions (`ARTMP_*`) are purged once ZoneKit export completes, leaving only user-authored and raw imported actions in the `.blend` file.
- **Authored Timing and Guarded Joins:** Sparse stages use export defaults for missing
  transforms and compatible modes, with positive quarter-frame durations and a whole-frame
  total. Small transform discontinuities blend over two frames without trimming source actions.
  Unsafe recipes fail preflight before animation writes. The generated importer repairs
  supported mod-owned montage timelines to recipe durations, retaining native playback rates,
  section links and per-clip notify proportions. Disposable native write/reload/save,
  changed-duration/repeated import, forced-rollback and fresh-process readback checks passed;
  contact/event timing still requires gameplay review.

---

## 6. Technical Constraints & Compatibility

- **Backward Compatibility:** Projects whose families have never been initialized retain
  normal name-based export. Initialized families always generate supported recipes;
  explicit authored overrides take precedence. Sources and old assignments remain saved.
- **Safe Segment Editing:** Manually authored/clipped actions can feed recipes. Earlier
  pose-marker segment cuts remain preview-only until cut-specific native event remapping is verified.
- **Inspect Existing Codebase First:** Implementation should hook into Arsenal's existing attachment registry, import action scanner, and ZoneKit export routine using Blender-native `PropertyGroup`, `CollectionProperty`, and `PointerProperty` (`bpy.types.Action`) data structures.

```
