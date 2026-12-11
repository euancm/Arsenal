# Weapon CFG files

Panel **4. Create Your Custom Weapon** configures the CFG files a weapon mod needs.
**Export All** writes them. A CFG-writing failure blocks the export and new import-script
generation. Do not run an older script after a failed export; old CFG files can remain in the output folder.
Before exporting animations, Export All preflights valid weapon/magazine/attachment SIDs, upgrade
blocking/prerequisite/interchangeable references and inventory/upgrade image dimensions.
It also verifies that each positively weighted main-weapon part owns faces under the
static export's face-assignment rule. Overlapping weights or loose vertices must not
produce CFG references to nonexistent FBXs; see [static mesh checks](exporting_animations.md#static-meshes).

Files are written under the Output Folder, in `GameLite/ModGameData/<Mod>/`:

- `ItemPrototypes/<ID>WeaponPrototypes.cfg`
- `ItemPrototypes/<ID>AttachPrototypes.cfg`
- `MeshPrototypes/<ID>MeshPrototypes.cfg`
- `WeaponData/CharacterWeaponSettingsPrototypes/PlayerWeaponSettingsPrototypes/<ID>PlayerWeaponSettingsPrototypes.cfg`
- `WeaponData/WeaponAttributesPrototypes/PlayerWeaponAttributesPrototypes/<ID>PlayerWeaponAttributesPrototypes.cfg`
- `WeaponData/WeaponGeneralSetupPrototypes/<ID>WeaponGeneralSetupPrototypes.cfg`

Trader/NPC distribution settings are included in the generated import manifest. The ZoneKit
importer automatically combines every weapon in the mod into
`GameLite/GameData/ItemGeneratorPrototypes/<Mod>_ArsenalDistribution.cfg`.
It patches each base-game generator once and defines combined private pools in the same
namespace. These patches must not be loaded as new prototypes under `ModGameData`.

Custom upgrade trees additionally write `UpgradePrototypes/<ID>UpgradePrototypes.cfg` and
`EffectPrototypes/<ID>UpgradeEffects.cfg`.

For every template, the ZoneKit importer reads the installed base-game setup and creates
a private copy of its inheritance chain, with the donor's static mesh list removed.
Keeping the chain in the generated CFG lets ZoneKit resolve its parent references locally,
while retaining donor settings without inheriting extra donor mesh entries. The exported
general-setup CFG is an intermediate: do not copy it into a mod by hand, or run an older
importer against it. Re-export each weapon and run a newly generated importer before
packaging. First-person meshes still require in-game verification.

## Replacing a vanilla weapon

Enable **Replace Base Weapon** in **4. Create Your Custom Weapon > Weapon** to edit the
standard weapon selected in **Set Up**, rather than create another weapon item. It is off
by default and saved in the blend. Select it before generating setup/export scripts for
a replacement project. For example, the Viper 5 template targets `GunViper_PP`; the
**Weapon SID** display shows that original SID instead of a generated custom item SID.

The replacement exports the project's current stats, meshes, animations,
upgrade tree and attachments. It is not an animation-only/delta patch: review the other
settings before exporting. Keep the upgrade tree unchanged, or choose **Upgrades > Edit / Extend Existing Upgrades**
to edit a mod-owned tree with the usual technician registrations.
Existing attachment references gain compatibility with the vanilla SID; new attachments
and upgrades still have mod-owned SIDs.

Assets are isolated from retail packages. For an English name of `Viper 5` in `Viper5Mod`,
the asset namespace is `arsenal_viper5mod_viper5`, including static meshes even when the
main object has an artist-assigned name. The display name does not gain this prefix.
ZoneKit setup and import recovery accept these underscore-separated asset identifiers;
do not remove the generated prefix or change the display name to work around validation.
After updating the add-on, regenerate scripts with **Export All**: existing importers
contain their own embedded copy of setup validation.
The exported patch
`GameLite/GameData/ItemPrototypes/Viper5Mod_viper5WeaponReplacement.cfg` patches only
`GunViper_PP` and redirects its mesh, general setup and player attributes to mod-owned
definitions. The usual `ModGameData` weapon-item file is a placeholder, not a second item.
No shared base-game skeleton, animation blueprint or attachment asset is edited.

Replacement mode also retains the original item's name and description in every language.
Saved custom weapon text and text-key overrides are ignored in this mode; the English
Weapon Name in Set Up remains the internal project/asset identifier, not a renamed retail
weapon. Custom attachment and upgrade names still export normally.

Vanilla weapon spawning and trader stock remain unchanged: NPC distribution controls do
not apply in replacement mode. Enabled trader rules can still stock purchasable custom
attachments when **Stock Custom Attachments** is on. Named/unique variants are not
automatically patched; only the selected standard item is targeted. Do not combine
multiple replacements of the same weapon SID.

Reload the add-on, save the blend, **Export All**, run the newly generated ZoneKit importer,
then package. A clean mod is recommended for the first replacement test. This mode does
not bypass the vanilla-package collision guard: archive stale **mod-owned** vanilla-path
packages outside Content rather than editing or deleting their base-game counterparts.
Previously imported custom weapons/assets are not automatically removed.

Switching **Replace Base Weapon** off and exporting/importing again writes an inactive
placeholder over this project's replacement patch and updates existing-item attachment
compatibility. Keep the English name unchanged for this transition; renaming a project
leaves its old generated CFGs behind and requires manual cleanup before packaging.
The importer skips old-mod named replacement/compatibility patch exports. If an
already-installed old-mod replacement patch also targets the current vanilla weapon,
import stops and identifies its exact path. Back up and archive that obsolete CFG
outside the mod's `Content` folder before retrying; unrelated patches are not deleted.

The replacement CFG graph, namespaces, upgrades, distribution and generated importer are
regression-tested. The prepared Viper reaches gameplay; the user reports mesh visibility
appears fixed, but missing upgrade choices remain unresolved. Test a fresh vanilla weapon instance
in a disposable save, including edited animations, technician installation and attachment
fitting. Existing saves with installed upgrades need separate compatibility testing.

## You set (panel)

- Name & Description is the first section, above Weapon.
  In **Replace Base Weapon** mode it instead explains that the original weapon text is
  retained; use Set Up's Weapon Name only to identify your project/assets.
- Template (in Set Up): choose one of 38 standard firearms; named/unique variants are excluded.
  Selection fills stats, donor asset names, export category and trader/NPC defaults.
  The refresh button resets stats. Settings are stored in the blend. Gameplay coverage
  differs by donor and feature; see the [acceptance list](../PLAN.md#active-work-and-acceptance).
- Weapon: **Replace Base Weapon**, ID, base weapon, name SID, cost, weight, durability.
- **Weapon SID** in **Weapon** and **Magazine SID** for the selected entry in
  **Ammo & Magazines** show the exact exported item identifiers. Use the copy
  button beside either SID to paste it into another mod or blend. They update
  when the English weapon name, weapon template or magazine ID changes;
  reference-mode magazines show the existing SID instead of a generated one.
- Damage and range: damage, armor damage, piercing, bleeding, distances, loudness, comfort, UI stat bars.
- Handling and fire: tick the **Available Fire Modes** checkboxes for Semi-automatic, Burst and Automatic. At least one stays enabled; the last checked mode cannot be switched off. Under **Fire Mode Settings**, the dropdown shows only enabled modes. Select a mode and tick **Default fire mode** to make it the sole starting mode; the previous default is cleared automatically. The current default cannot be unchecked without choosing another, and disabling its available-mode checkbox selects an enabled replacement automatically. Burst Length appears when Burst is selected and is at least two shots. Fire interval, recoil and dispersion radius, aiming times and jam values are shared across modes, not separate per-mode settings. Export replaces the inherited `FireTypes` list, writes `DefaultFireType`, and uses `EFireType::Queue` / `FireQueueCount` for bursts. Existing blends without these settings keep their template's inherited modes until edited.
- Ammo and magazines: max ammo, caliber, and a magazine list (name, full/empty mesh objects, capacity, preinstalled, cost, weight, reload multipliers). If the list is empty, magazines are detected from extra weapon meshes (names containing `full` / `empty`).
- Attachments: existing game attachments or custom meshes, and either the unchanged template upgrade tree or an editable custom tree.

## Attachment and upgrade editor

**Attachments & Upgrades** has three tabs:

- **Attachments**: searchable, reorderable parts list with readable names and image previews.
  Edit names, descriptions, categories, price and weight in **Basic Info**. Expand
  **Visual Setup** for meshes, searchable sockets, **Replaces** selections and **Images**.
  **Gameplay Effects** and **Requirements** edit the linked technician upgrade without
  having to locate its internal ID. Upgrades that install configured attachments appear
  only here, not again in the Upgrades list. Their installation cost, effects, requirements,
  upgrade illustration, tree position and advanced settings remain editable on the attachment.
  Existing-item references and parts fitted by default hide the name, description and
  text-key controls; any saved text is retained if you change those settings later.
  **Replaces** selects the parts that disappear when the attachment is fitted, and
  supports selecting several parts at once.
- **Upgrades**: stat and behaviour upgrades without a configured attachment to install.
  Choose **New Upgrade** to add a meshless upgrade, including when the list is empty or
  all existing upgrades install attachments. This enables custom-tree editing, retaining
  saved edits or starting from the donor tree. **Edit / Extend Existing Upgrades** enables
  editing without adding a node. Select a listed upgrade to edit its effects, price,
  plain-language **Requires**, **Cannot be used
  with** and **Installs** relationships. The collapsed **Upgrade Tree** section contains
  a slot grid showing the selected weapon part and the upgrades occupying each position.
- **Economy**: trader and NPC inventory settings; they are hidden on the other tabs.

Custom upgrade trees enable the native technician section for each weapon part they use,
including sections disabled by the donor (for example Viper's Handguard). The donor's
section positions are retained. Individual node columns, branch positions, prerequisites
and technician availability are not silently rearranged or unlocked.
The supported retail layout has **three columns**, numbered **1 - Left**, **2 - Middle**
and **3 - Right** in the editor (CFG indices `0`, `1`, `2`). It does not assume a fourth
column is available. Old projects retain their saved positions, but export now rejects
columns outside this layout rather than producing invisible upgrades.
Each weapon part has separate **Upgrades** and **Modules** bands. Turn **Modules Band
(hardware)** on for attachment/feature installations; leave it off for ordinary stat upgrades.
Choose an **Upper** or **Lower** slot directly in the grid, or choose **Centre (whole column)**
in **Row**. Centre occupies both row slots. Occupied slots show their upgrade names and
cannot be clicked to overwrite another node. Untouched donor alternatives are accepted as
shipped; other overlaps block export.

**Arrange All** is an explicit, undoable repair for the whole exported tree, including
attachment installation nodes. It keeps valid slots and fits overlapping/out-of-range nodes
into visible free slots. If a part is full, overflow can move to another weapon part in the
same band. IDs, names, effects, prices and requirements are preserved; visual connection
lines on moved nodes are cleared for review. Fitted-by-default installation nodes do not
consume exported slots. If the entire band is full, it reports an error without partially
moving anything. Merely viewing the editor never rearranges a saved tree.
**Move to Free Position** repairs an overlap within the selected part. **New Upgrade** and
new attachment installations also choose visible free slots, using another part if necessary.

Generated upgrade prototypes are standalone definitions, not references inheriting the donor's
arrays. The donor still supplies presentation, sounds, repair/discount settings and any
retained quest restrictions, but only your selected prerequisites, items, exclusions,
attachments, skills, effects and connectors are written. Empty lists contain no entries:
`empty` is not a safe null for upgrade requirements, because the game displays it as a
blank required upgrade or a nameless blueprint and prevents installation.
Clearing **Requires** therefore removes the donor's prerequisites without adding phantom
ones. Turning off **Keep Base Global-variable Restrictions** writes genuinely empty
quest/blueprint gate lists too. After updating the add-on,
regenerate the CFG/import script, run the new importer and repackage; existing generated files
do not repair themselves.
For custom upgrades, **Cannot be used with** exports exclusions in both directions,
regardless of installation order, without changing the saved selections. An upgrade
cannot require another upgrade that excludes it.

The user reports the mesh-visibility and upgrade placement issues appear fixed. The phantom
requirement repair above still needs a fresh in-game test; component-image layering is separate. See the
[active investigation](../PLAN.md#viper-upgrades-and-replacement-visibility). Generated
slot parts for cross-family replacements target the image layering and await in-game
testing; see [Replacement behaviour](#replacement-behaviour).

Only **Basic Info** starts expanded. **Advanced Editing** reveals internal IDs, exact
behaviour donors, existing-item references, text-key overrides, tree ownership,
restrictions, connection lines and effect overrides. Existing projects retain their saved
parts, trees, effects, references and images; opening the editor does not reseed them.
**Add Manually**, built-in silencer/laser preview layers and the explicit tree reset remain
available in Advanced Editing. Reordering entries does not change their stable identity.
Wide sidebars show attachment list/details side by side; narrow sidebars stack them.

Older projects may store attachment installation links as generated SIDs rather than
stable project references. Local `Gun<OldWeaponID>_Attach<PartID>` links are recognised
after a weapon rename or replacement-mode change when the custom part ID still matches.
Explicitly external references retain their external meaning. Selecting the part again
under **Installs** stores a rename-safe project reference.
This also applies to **Replaces** on attachments and upgrades: an old generated SID follows
the uniquely matching mod-owned part after a Mod Name change. The picker preselects it;
confirming the selection stores a stable reference. Export does not rewrite saved fields.
Missing, ambiguous and referenced-only replacement targets remain errors, rather than
guessing a replacement or modifying another mod's item.

If several upgrades install the same part, Basic Info shows a warning and lets you select
each installation to compare its settings. They are not automatically merged or deleted:
they can have different effects, prerequisites or prices. Back up the project, select the
unwanted installation, then use **Advanced Editing > Advanced > Remove This Installation
Upgrade**. This removes the upgrade, not the physical attachment, and updates local upgrade
relationships. Review those relationships before exporting. Adding a technician upgrade
reuses an existing link rather than appending another duplicate.

### Leftover upgrades after removing or renaming parts

The **Attachments** tab shows **Unlinked Attachment Upgrades** whenever an installation
upgrade has no matching configured part. This includes old generated SIDs and mesh upgrades
whose installation list is empty. The section is visible without Advanced Editing and is
independent of the attachment/upgrade search filters.

- **Reassign Attachment** replaces the old installation links with your new selection,
  keeping the upgrade's effects, price and other settings. Cancel leaves it unchanged.
  On confirmation, the editor selects the assigned part.
- **Remove Upgrade** asks for confirmation, then removes only that upgrade and repairs
  local upgrade relationships. Mesh objects and configured attachments are not deleted.

For example, an old `FullStock` upgrade can still point to
`Gunviper5_AttachFullStock` after the part was replaced by `SolidStock`. Reassign it to
SolidStock if you want to keep those upgrade settings, or remove it if the new SolidStock
installation already has the intended settings. Review multiple installations before
discarding either version.

Removing a part now clears its local legacy-SID links as well as stable references. Its
installation upgrades are retained in this review section rather than deleted silently.
Explicitly external references are preserved. Save and Export All after resolving the
unwanted entries; don't enable external SIDs merely to silence a removed-part error.

### New Attachment

Use **New Attachment** for the workflow below. **Fitted by Default** needs only the first
two steps: choose the part and its mesh/socket, then **Create**. Replacement rules,
gameplay bonuses and images are skipped, including any selections left from changing
the installation mode. No technician upgrade or part description is generated.
Its image layers can still be rendered later under **Visual Setup > Images**.

1. Enter a readable name, category, installation mode, cost and weight.
2. Select the weighted mesh and socket. For a structural part on Viper, use the actual
   **jnt_offsetSocket** marker, not the **jnt_offset** bone. The wizard selects the available
   root socket automatically and checks the chosen name against the imported markers.
   Compatible native donors are chosen automatically;
   Advanced Editing allows a specific donor. Stock/barrel/handguard templates are automatic.
3. Tick any mod-owned parts the new part **Replaces**; multiple selections are supported.
4. Add signed gameplay bonuses, such as **Recoil -5**, for a technician-installed part.
5. Optionally select already aligned inventory/upgrade layers, then **Create**. Image
   dimensions are checked; leave them blank to render or select resized images afterwards
   under **Visual Setup > Images**.

**Technician Upgrade** creates the physical attachment and a linked upgrade that installs
it, without discarding existing tree edits. It is a permanent part, not trader stock, and
has weapon image layers rather than a standalone icon. Its **Installation Cost** edits the
linked upgrade's technician price; its underlying item value remains in Advanced Editing.
**Separate Attachment** creates
a purchasable native attachment without cloning the tree. **Fitted by Default** creates
a preinstalled part without a new upgrade. Its **Gameplay Effects** and **Requirements**
sections are hidden because it does not require installation; existing stored settings
are retained if its mode is changed later. Old technician upgrades that install only
fitted-by-default parts are excluded from export, including technician registrations,
without deleting their saved settings. Relationships to those excluded installation
nodes must be removed before export.
Structural PP framework families cannot be
separate items. Templates without technician upgrade donors cannot use the wizard's
Technician Upgrade mode. Back/Cancel do not append parts or activate tree editing.

For existing numerical effects, editing **Value** or **Display in UI** automatically enables
a mod-owned override; there is no extra custom-values checkbox to forget. Advanced effect
settings retain percentages, ranges, benefit and exact prototype choices. Values keep the
game stat's meaning: negative **Readiness** (aim transition time) is faster, not positive "aim
speed"; positive **Draw Time** and **Holster Time** are faster. The game colours custom effects
automatically from the value and the stat's direction: lighter **Weapon Weight** is green, more
**Recoil** is red. **Aimed Spread** has no in-game name, so it is hidden from upgrade details
by default. The game labels **Recoil**, **Spread** and **Weapon Weight** as "Recoil decrease",
"Spread decrease" and "Weight reduction"; turn **Display in UI** off for values that increase
them, otherwise they read as a negative decrease. The panel warns about both cases.
**Fire Interval (Rate of Fire)** uses the game's `FireInterval` effect. The default base is
the AK-74 effect at -25%; a shorter interval is expected to fire faster, but other game
reference effects use the opposite sign for an increased fire rate. Test positive and negative
values in game before relying on either direction or a particular percentage change. Upgrade
detail display is off and automatic benefit colour is neutral until that behaviour and
presentation are verified; Advanced settings allow an explicit benefit and display choice.
Non-numerical effects retain their behaviour selector.

The wizard uses the existing seeded, mod-owned upgrade exporter, not a new additive tree
patch format. Export All preflight remains authoritative for bone mappings, compatibility
and references. Generated definitions and Blender workflows are regression-tested; cooked
installation, slot replacement and final game presentation still require gameplay testing.

Native attachment requirements (for example Viper's holographic sight requiring its
top rail) are retained with a custom upgrade tree. They reference the corresponding
mod-owned upgrade, not the vanilla SID. When several custom nodes use the same donor,
the original seeded node is preferred; otherwise an ambiguous or missing gate blocks
export rather than silently permitting installation without its prerequisite.

**Import Weapon** fills **Attachments & Upgrades** with the donor's compatible attachments.
AR416's front/rear sights are one custom iron-sight item with two editable meshes. Other
items, including scopes and grenade launchers, default to **Reference Existing**. Optional
previews start hidden; show the desired mesh in Blender's Outliner to inspect its fit.
These previews are rigid reference poses, not independently animated underbarrel weapons.
Regenerate and run setup before a fresh import to export the expanded preview catalogue.

To reuse the M203, enable **Advanced Editing**, **Add Manually**, choose **Grenade Launcher**,
and in **Basic Info** enable **Reference Existing**, enter
`EN_GLaunch_1`, and choose `SocketOffset` for an AR416-based weapon. A preview mesh is optional.
Export writes the weapon's compatible-attachment entry and a mod-owned CFG patch appending
the custom weapon to that item's `FittingWeaponsSIDs` under an explicit per-weapon key (a
patch-file `[*]` would overwrite the item's first retail entry). It does not duplicate or save the
launcher's game assets, redefine its behaviour, or add it to traders again. The original
fitting-weapon entries are preserved. Other mods' referenced items must be installed.
Remove an entry to stop declaring that compatibility; re-export/import updates its CFG.
Existing projects keep their current list rather than being silently repopulated.

To reuse an existing sight on an attachment already configured in the project, select it
under **Attachments**, open **Basic Info**, enable **Reference Existing**, and enter its
exact **Existing Attachment SID**. For the `SM_rds01_en_colimscope_1` collimator, use
`EN_ColimScope_1`. Keep the weapon's socket and the preview mesh for rendering aligned
inventory and upgrade layers. The linked installation upgrade remains configured; verify
its intended behaviour in game. Re-export and run the regenerated importer. Previously
exported custom assets are not automatically deleted.

To edit a referenced single-mesh attachment for this weapon without creating a new item,
enable **Visual Setup > Override Mesh for This Weapon**. Edit its preview mesh or assign
another separate mesh weighted to a mapped weapon bone, and retain the correct socket.
Use **Import / Refresh Sockets** after changing the assignment. Export writes mod-owned
mesh assets and a weapon-specific mesh prototype override, while retaining the existing
attachment SID, behaviour, compatibility, text and standalone icon. Other weapons and the
shared attachment asset are not changed. The inventory and upgrade layers can be rendered
from the edited mesh. This option supports scopes, silencers, lasers, grips, muzzles,
scope rails and flashlights; iron sights, magazines and animated underbarrel weapons are
not supported. Test first-person and world appearance and attachment behaviour in game:
the weapon-specific runtime mesh override has not yet been verified in game.

For a custom item, disable **Reference Existing** and assign its separate, weighted mesh
and socket. Native attachment types other than **Grip** also need **Base Attachment SID**,
the game item whose behaviour they inherit. **Grip** and structural framework types choose
their template automatically.
The **Type** menu includes every real base-game attachment type; custom magazines still use
**Ammo & Magazines**, and animated underbarrel launchers/shotguns currently require
**Reference Existing**. Custom iron sights have separate rear/primary and front mesh/socket
fields. **Preinstalled** makes an item come fitted; its weapon-specific image layer remains
visible in the composed inventory icon.
For native types other than **Grip**, **Base Attachment SID** determines inherited game
behaviour, including attachment type and slot; changing **Type** alone does not convert the
donor. A silencer must inherit a real
silencer donor (for example `EN_Silen_2` for the Viper), not a scope rail such as `TopRailViper`.
Use the search button beside **Base Attachment SID** to choose a known donor matching
**Type**. Export rejects a known donor of the wrong native attachment type. Its native
slot and effects are inherited, not invented from the mesh's name or socket.
**Allow External Behaviour SID** explicitly permits a donor outside the bundled catalogue;
the supplying mod must exist and its behaviour cannot be verified by the add-on.
For a vertical grip, select **Grip**, then assign
the [native grip pose in Action Mapping](exporting_animations.md#native-vertical-grips).
Arsenal automatically inherits `EN_Grip_1`; no base attachment selection is required or
shown, even in Advanced Editing. Older saved donor selections are ignored for custom grips.
**Reference Existing** still uses the explicitly referenced item's own behaviour.
This also supports donors such as Viper whose original animation collection has no grip
pose. A structural **Barrel** or **Handguard** type does not itself activate grip playback,
even if its mesh includes a vertical grip; attachment behaviour is separate from mesh shape.
Custom **Barrel**, **Handguard** and **Stock** parts automatically inherit `PPWF_Barrel`,
`PPWF_Handguard` and `PPWF_Stock`, respectively, from
`@PP_weapon_framework/ItemPrototypes.cfg`. Their manual donor controls are hidden.
These are permanent, technician-installed parts (`bPermanent = true`), not foregrips or
scope rails. Parts in the same framework family share a slot and replace one another.
Mark the factory Stock, Handguard and Barrel **Preinstalled**. Arsenal exports these
custom structural defaults as hidden preinstalls (`bHiddenInInventory = true`), not
separate inventory items. Keep their meshes separate from the main weapon body.
Defaults and alternatives must use the same family for native slot replacement and
default restoration. The hidden-preinstall flag does not disable their fitted image layers.
For missing first-person `attaching_by_sid` entries, Arsenal copies the weapon's
`EquipWeapon` montages into mod-owned install montages and adds an owned
`FinishRequestedInstallAttach` notify at 0.03 seconds to the character clip.
The pair is shared by the structural parts; detach clips remain empty. Complete existing
entries are preserved; empty entries from older importers are repaired. A partially
authored pair fails explicitly rather than being overwritten.
**Internal** remains a visual classification with an explicitly chosen donor: there is no
verified generic PP internal-parts template. Pistol-grip/canted-sight families, PP optical/PiP
integration remain future work. [Inspect montage integration](exporting_animations.md#pp-weapon-framework-inspect)
is supported separately.

For an existing folding-stock project, change that part's **Type** from **Grip** to **Stock**.
Keep its mesh, socket, upgrade installation and replacement selections. Old manual donor
SIDs and imported donor-specific properties are retained in the blend but ignored for
custom framework types. They are not used to replace scope-rail animation entries.
An integrally silenced barrel should remain **Silencer** with a real silencer donor when it
needs inherited suppressed firing behaviour; **Barrel** alone does not supply silencer effects.
If an existing custom barrel has **Integral Silencer** enabled but export rejects it,
open **Attachments > Gameplay Effects** and choose **Use Silencer Behaviour**. This changes
its category and selects a real silencer donor from the current weapon's options (Viper:
`EN_Silen_2`), or the known catalogue if no weapon-specific option exists. It keeps the mesh,
socket, replacement selections and linked upgrade settings, and makes the part technician-only.
The mesh can still depict a complete barrel; the category controls game behaviour, not its shape.
Referenced items keep their original behaviour: select a real existing silencer under **Installs**.

Install the current [PP Weapon Framework](https://steamcommunity.com/sharedfiles/filedetails/?id=3839943708)
**source plugin** under ZoneKit's project `Mods` or `Plugins` directory before running a fresh
**Export All** importer. A Workshop subscription alone is not an unpacked editor dependency.
An exported [`inspect` action](exporting_animations.md#pp-weapon-framework-inspect) also
requires the framework, even without structural attachments. The importer checks that its
inspect component and input assets exist before changing the descriptor or importing assets.
The importer checks the plugin's `Content/GameLite/ModGameData/PP_weapon_framework/ItemPrototypes.cfg`
and required family definitions **before** setup recovery, CFG copying or asset imports.
It updates only the exporting mod's `.uplugin`, preserving other dependencies/settings,
with the exact `Name = PP_weapon_framework`, `Activate = true`, **`Enabled = true`** for
editor work and cooking. `Activate = true` alone does not activate a disabled dependency
in the cook commandlet. Otherwise `@PP_weapon_framework/ItemPrototypes.cfg` cannot resolve,
followed by missing inherited fields such as `Type`, `Icon` and `MaxStackCount` on stocks.
Do not fill in those fields manually: restore the dependency's editor settings instead.
Restart ZoneKit after a descriptor change and before retrying packaging. Regenerate older
importers with **Export All**, or they can switch the dependency off again.

**Release warning:** the editor/cook descriptor is not release-ready. The framework
documents that an enabled release dependency can crash startup when Workshop mount order
has not mounted it yet. Keep it enabled in the editor and use **Prepare Release** below;
the release copy alone gets **`Enabled = false`**. Changing the source descriptor after
packaging does not repair an existing archive; switching it off before cooking instead
reintroduces the unresolved-template failure. List PP Weapon Framework as a required
Workshop item and activate it alongside the weapon mod in game. Dependencies are not automatically
removed when a later export stops using structural parts or inspect, since another weapon in the same
mod may still require them. Native-only/legacy manifests do not change plugin descriptors.
**Reference Existing** parts keep their owning mod's definitions and do not automatically
declare a PP dependency just because their visual Type is Stock, Barrel or Handguard.
Generated inheritance, dependency handling and native binding readback are checked.
The user reports mesh visibility appears fixed; other donor and replacement configurations
still need their own gameplay acceptance.

The supplied SA58 example and mesh-swapping guide use permanent structural defaults
and replacements, matching the framework families above. They also require hidden
preinstalled defaults and real first-person install clips; Arsenal now writes those contracts.
Regenerate the CFGs and import script with **Export All**, then run the new script in
ZoneKit before packaging. An old script still contains the old empty-entry implementation.
Test a fresh weapon as well as install, swap, remove, re-equip and drop states; changing
generated data does not establish that an older weapon's saved upgrade state is repaired.

The AREV default muzzle remains a useful native comparison:
`GunArev_DefaultMuz` inherits zero weight, `bPermanent = false` and reverse
`HideOnAttachPrototypeIDInstalled` relationships from `DefaultMuzzleTemplate`; its preinstalled
entry also has `bHiddenInInventory = true`. The working SA58 confirms that structural
parts need not become non-permanent. Arsenal preserves their permanence, attachment types,
sockets and the existing world assembly; no speculative inherited-static-mesh padding is added.

### Preparing a release package

After a fresh **Export All**, run the new importer in ZoneKit. A successful import creates
`<ZoneKit>/Stalker2/Mods/<Mod>/Arsenal/prepare_release.py`, a self-contained Python script.
No `.cmd` launcher, separate Python installation or manual dependency editing is needed.
If the mod descriptor contains a PP Weapon Framework dependency, the completion dialog
warns against distributing the original package and shows the exact Python-bar command,
even if the dependency was added for another weapon in the same mod.

1. Use ZoneKit's normal **Package Mod** and wait for it to finish successfully.
2. In ZoneKit's **Python bar**, enter `py "<full path to Arsenal/prepare_release.py>"`.
   The importer also prints the exact command in the Output Log. Alternatively, open the same
   generated script in Blender's **Text Editor** and choose **Run Script** (`Alt+P`).
3. Use the files in the newly opened, timestamped **Arsenal/Releases** folder for installation
   or distribution, **not** the original editor-mode package. Replace the old installed
   version rather than installing both copies alongside one another.

The command reads the mod's native Windows staging output and creates a separate release
copy. It disables only the PP framework dependency in the **packaged** mod descriptor.
All other extracted pak payloads are hash-checked after native repacking; mounts and file
paths must match. Other paks and IoStore `.utoc`/`.ucas` companions are copied byte-for-byte
and verified. `verification.json` records source/output hashes. The editor descriptor,
original staging files, framework source and installed game files are not changed.
Each run keeps previous releases and opens the new folder only after verification succeeds.
Both editor entry points ignore the host application's command-line arguments and report
failures as Python errors without exiting the editor. Preparation runs synchronously, so
the editor can briefly appear busy. The script still uses ZoneKit's native UnrealPak.

Preparation stops on an active cook/archive tool, missing/partial output, duplicate or unsafe
paths, signed packages, a missing descriptor, native-tool errors or verification mismatches.
Details are in `Arsenal/prepare_release.log`. Failed work is not promoted to a release folder.
Only unsigned native Windows output under the project's `Mods` layout is supported.
Native asset bytes are preserved; this does not verify gameplay or fix unrelated crashes.
Preparation is not run automatically during import: the new package must finish first,
otherwise the staging folder may still contain an older package.

**Prepare Release does not upload or install the mod.** ZoneKit's original package/upload
buttons are unchanged; an uploader reading the original staging folder will still read the
editor-mode package. Publish the prepared output instead. PP Framework must still be
installed and enabled separately by players; it is not bundled.

### Replacement behaviour

Use **Visual Setup > Replaces > Select...** to tick one or several mod-owned project parts.
The installed attachment is added to each old part's native
`HideOnAttachPrototypeIDInstalled` list. For example, a silenced barrel can hide both
`StandardBarrel` and `StandardHandguard`. Referenced/shared items cannot be rewritten as
hide targets: make a mod-owned custom copy first. Advanced static-part names retain the
legacy `HideStaticMeshParts` route, but must name an actual exported part.
Same-family replacements use the native slot swap. Cross-family relationships, such as a
**Grip** Short Barrel or **Silencer** SD Barrel hiding a **Barrel** and **Handguard**,
keep their own behaviour and 3D hide rules. Native hide lists do not remove the old part's
inventory/upgrade image layer, so export also adds a generated **slot part** to the
installing upgrade for each replaced, **Preinstalled** Barrel, Handguard or Stock whose
family the upgrade does not already fill. For example, a Silencer SD Barrel replacing
Standard Barrel and Standard Handguard installs `<Upgrade SID>_BarrelSlot` and
`<Upgrade SID>_HandguardSlot` alongside the silencer. Each slot part:

- inherits the matching `PPWF_*` family, so installing it removes the default part and its
  picture layer through the native slot swap; removing the upgrade restores the default;
- has an empty `WeaponSpecificIcon`, zero cost/weight and `bPermanent = true`;
- reuses the replacement's own mesh and socket, but hides it while the replacement is
  installed, so it adds no visible geometry.

Nothing is added to the blend; select the replaced parts as before. Slot parts are only
generated for upgrade installations, not for parts fitted from the inventory. Two upgrades
that fill the same family slot evict one another's slot part; use **Blocking** between
them. This route still needs in-game confirmation of inventory/upgrade images, removal and
dropped-weapon appearance.
The list belongs to the part being hidden and names the installed replacements, not
itself. For example, Standard Stock's list names Solid Stock, Folding Stock and Buttcap.
Adding the same already-exported list again is not a verified remedy.
Price, weight, text and standalone image controls apply only to custom items. Referenced
items still have **Inventory image** and **Upgrade image** layers, because they show the item
on this weapon. The inventory layer is written as `WeaponSpecificIcon`; see
[Inventory images](inventory_images.md).

A custom item lists only this weapon in its in-game **Fits:** text. Its inherited
`FittingWeaponsSIDs` list is overwritten entry by entry, with unused donor entries set to
`empty`: struct-level `{bskipref}` alone merged the donor's list by index in game. An imported
scope entry whose **Reference Existing** was turned off is exported as a separate custom copy
(for example a second "Holographic sight"); turn it back on to keep using the game item.

Custom silencer/laser entries replace the corresponding checkbox fallback. Donor upgrade
requirements are retained while **Use Base Weapon Upgrade Tree** is enabled; manually added custom
entries have no donor upgrade requirement. Set the socket explicitly
(`SilencerMuzzleSocket` or `LaserSocket` normally). See [Weapon sockets](weapon_sockets.md)
to bind an existing project's previews without reimporting its weapon.

Every purchasable magazine and custom attachment has its own **Language**, **Display Name**, **Description**
and optional **Text Key Override**. Its ID is not its displayed name. Text exports through the
same automatic localisation asset update as the weapon, using
`sid_items_Gun<WeaponID>_Mag<MagazineID>_name` or
`sid_items_Gun<WeaponID>_Attach<AttachmentID>_name` (and `_description`).
Blank languages remain unmodified on an existing mod text asset. Do not give distinct items the
same text override unless their entered translations agree.

**Preinstalled magazines do not need localisation.** Their name/description controls are hidden
and their text and text-key override are omitted from exports. Owned and referenced preinstalled
magazines are exported as hidden in inventory, matching the game's default magazines.
Previously entered translations
stay in the blend in case you later make the magazine purchasable; existing ZoneKit entries are
not deleted.

Rendered images are exported and referenced automatically; see [Inventory images](inventory_images.md).

### Custom scope reticle

A custom scope can replace the reticle it inherits. In its **Attachments & Upgrades** entry,
choose or open an image under **Reticle Image**:

- Use a square image, ideally a **256 x 256** PNG (any format Blender opens works; larger square
  images are scaled down, non-square images are stretched).
- Draw the reticle in **white on black or transparent**, centred on the aim point. Only brightness
  is used: each pixel's strength is its brightest RGB channel times its alpha. Colours in the image
  are ignored; set the colour with the controls below.
- Leave about 35 pixels of empty margin; a soft glow is generated around the mark on export,
  as in the game's own reticle texture. The Goloscope reticle spans about 167 pixels of its
  256-pixel cell with an 8-pixel centre dot, as a size reference.

Tick **Custom Reticle Colours** to override the game material's colour parameters. Colours are
linear, as in the game's material. Defaults are the Goloscope's values:

| Control | Game parameter | Goloscope value |
|---|---|---|
| Reticle Colour, Intensity | `SightColor(RGB)Int(A)` | (1.0, 0.036, 0.036), 1.0 |
| Glow Colour, Intensity | `SighAddColor(RGB)Int(A)` | (0.333, 0.305, 0.305), 0.436 |
| Brightness | `SightBrightnes` | 5 |
| Night Vision Brightness | `NVGSightBrightnes` | 3 |

Leave it unticked to keep the values of the game scope this one is based on. Colours work with
or without a reticle image: without one, the inherited reticle shape is recoloured. Parallax
and the rest of the game material are unchanged. A reticle is a single colour plus a glow
colour; the game material does not support multi-coloured reticle images.

The scope mesh needs exactly one material slot whose name contains `mark` and matches a game
reticle material such as `MI_rds02_en_goloscope_1_mark`. That slot's material must not use its
own textures. The importer creates a mod-owned material instance of that game material with
your reticle and colours and assigns it to the scope's first-person and world meshes; the game
material is not modified. Each import resets that instance to the game values before applying
the current settings. Export All stops before writing anything if these conditions are not met.
Clear the image and untick the colours to go back to the inherited reticle. Reticle colours are
not yet verified in game.

White-on-transparent input is supported; an opaque reticle square is not a reason to add a black
background. The generated atlas is a mask, not a transparent sprite. It must match the game
material's texture sampler: the Goloscope uses a **Virtual Color** sampler, so its replacement
mask must enable **Virtual Texture Streaming**. The importer copies this flag from the inherited
`SightMask` texture. If an earlier export produced a filled coloured square, use **Export All**,
run the newly generated importer and repackage to repair the mod-owned texture setting.

### Sharing an existing magazine

In **Ammo & Magazines**, add/select a magazine entry and tick **Reference Existing
Magazine**. Enter the exact **Existing Magazine SID**, for example
`GunE9_MagExtended`. Keep the local ID descriptive (`Extended` or `Increased` for
an extended magazine): it selects the corresponding donor animation role; it
does not create another item SID.

Set **Socket** to this weapon's game magazine bone/socket (usually `jnt_magazine`,
but template names vary). **Preinstalled** and the two reload multipliers remain
weapon-specific. Capacity, cost/weight and text controls are hidden because the owning
item supplies those. Their previous values remain stored if the checkbox is later cleared,
but are not used to define the reference.

Export writes the existing SID into compatible attachments, reload settings and,
if selected, preinstalled attachments. The generated import manifest also uses
it for AnimCollection reload/attach maps and montage attachment notifies. No new
magazine item, mesh prototypes or localisation are generated for the
referenced entry. No weapon-specific geometry override is added.
Select a **Preview Full Mesh** to render aligned inventory/upgrade overlays for this weapon,
or select existing images. Export All requires both layers. Those PNGs and compatibility
icon references are mod-owned; the referenced magazine's meshes, behaviour, text and
standalone icon remain unchanged. Previously saved image assignments are used automatically.

On the **owning weapon**, leave **Reference Existing Magazine** unchecked and enter
the other weapons' item SIDs in **Extra Weapon SIDs**, separated by commas (for
example `GunE18, GunE19`). The current weapon is included automatically; use item
SIDs, not mod names, mesh names or magazine SIDs. Export writes these into the
magazine's `FittingWeaponsSIDs`, removes duplicates and preserves the list on
subsequent exports. This also works for preinstalled magazines. A blank field
keeps the previous export behaviour.

The original magazine must already exist and its `FittingWeaponsSIDs` must include
the new weapon's item SID. Re-export the owning weapon after editing its list.
**Extra Weapon SIDs** is hidden in reference mode, because referencing a magazine
does not modify the owner's definition or automatically add compatibility. Saved
extra SIDs are retained when toggling reference mode. If supplied
by another mod, that mod must be installed/enabled too. Only one mod should own
the magazine definition. Default behaviour for unchecked entries is unchanged.

Regenerate the import script after exporting, and run it to update animation SID
maps. Switching an existing entry to reference mode removes its generated definition
on the next CFG export; old assets or definitions already copied into ZoneKit are
not automatically deleted. Review those obsolete items before packaging.

## Trader and NPC inventories

Both sections initially load the selected weapon template's distribution from the bundled game
CFG catalogue, including which traders, roles and ranks use it. Settings are saved in the blend.
Selecting a different trader or faction switches the settings being edited; it does not discard
the previous selection's rules. **Changing the weapon Template resets trader and NPC distribution
settings to that template**, including previously edited traders and factions. Reset Stats to Template
does not reset distribution. The global **Stock Custom Attachments** setting is retained when
changing templates. Existing saved distribution edits remain until the template changes.
Defaults also apply on export when the sections have never been opened.

**Trader Inventories** selects a base-game weapon trader, then offers:

- **Stock Custom Attachments** applies to all traders for this weapon. When enabled (the default),
  each purchasable custom magazine or attachment gets an independent stock roll at each
  enabled weapon trader, at half the weapon's **effective** stock chance. For example, a 50%
  effective weapon chance gives each attachment a 25% chance; a 40% weapon-entry chance behind a
  50% pool gate gives each attachment a 10% chance. A successful roll stocks one item. The rolls
  are independent, so an attachment can appear without the weapon, or vice versa.
  Preinstalled magazines, referenced existing magazines and base-game attachments are not added.
  Turn this off to remove this weapon's automatic attachment stock on the next import.
- **Stocks this weapon** and **Stock chance %**: an independent weapon-entry roll in the trader's
  existing stock pool, not a change to the refresh interval. **Effective stock chance** includes
  the original pool's activation chance. Icarus retains its 50% weapon-pool gate, so a 40% entry
  chance means 20% overall. The template's matching weapon pool is preferred; if several routes
  contain it, an always-active route is preferred. A gated template pool keeps its original gate.
- **Min/Max quantity**, **Min/Max condition %**, and **Sell unloaded**.

Minimums must not exceed maximums; invalid ranges block CFG export. The catalogue follows NPC
trade prototypes to their shop generators, not the trader's personal loot. Armor-only vendors,
unused trade definitions and DLC shops are excluded. Some entries use location-based names.
Trader defaults copy the template gun's Chance, count, durability and unloaded fields.
If the template is absent, that trader starts unchecked with zero chance. Omitted count/condition
fields use the base item-generator prototype's values (including zero counts where specified);
they are not replaced with invented quantities. An omitted unloaded flag means false.

**NPC Inventories** selects a faction. Enable the desired **Roles** and **Ranks** and enter their
percentages. Unavailable roles are disabled. The nominal share within the selected weapon pool is
**role % x rank %**: Close Combat 20% and Veteran 15% means 3%, not 35% or 20%.
Unchecked roles/ranks and zero percentages add nothing.

**Template NPC percentages are approximate**, because separate role/rank columns cannot express
all the game's role/rank/difficulty combinations. For each combination, defaults calculate the
template gun's weight divided by the pool's total weight, then average equally across the four
difficulties. Each role percentage is its largest rank share. Each rank percentage is the mean
of `rank share / role maximum` across roles that contain the template. Roles/ranks with no template
occurrences start unchecked at zero. These defaults describe the weapon pool, excluding the
separate chance of receiving a pistol. They are editable and are not an exact reproduction of
the template's complete spawn distribution.

- Pistol templates use the pistol slot; other weapon templates use the primary slot. Animation
  and firing-sound donors do not affect this choice.
- Condition and spare rounds copy the **template weapon's** generator entry for that rank and
  difficulty. When the target pool lacks that weapon, export uses the same template weapon in
  another matching reference loadout, preferring the same faction, and reports this reuse.
  It does not substitute the first unrelated gun's values. Missing template defaults block export.
- Existing weights are retained. For multiple custom weapons in a pool, each new weight is
  `p * vanilla total / (1 - sum of custom shares)`, preserving each weapon's requested share.
  At a combined 100%, only that slot/rank/difficulty's original weapon candidates are replaced;
  other gear is untouched. If combined shares exceed 100%, the importer automatically scales
  the custom weapons proportionally to fill the pool, with no remaining vanilla candidates.
  It warns with the affected pool, weapons, requested percentages and effective percentages.
  For example, three weapons each requesting 100% receive one third each. Settings are retained:
  if another weapon is later disabled, the remaining shares are recalculated.
- Shared pistol generators are specialized per selected role. Combined-rank groups are split
  while retaining unselected ranks. If inherited template ammo/condition differs by difficulty,
  the affected group is also split by difficulty rather than applying one difficulty's defaults
  to every mode. The original chance of receiving a pistol remains unchanged:
  a 3% pistol-pool share behind a 30% pistol-generation roll is about 0.9% of those NPCs overall.

The generated distribution file patches existing generators rather than replacing their roots.
For trader-owned weapon groups it appends directly. For shared trader gun pools it specializes
one existing pool containing all applicable custom weapons and repoints only that trader's
existing route, avoiding an extra stock roll or changes to other traders. Each weapon retains
its own stock chance, quantity and condition. Shared-pool specializations and split rank groups retain the
bundled reference defaults, so they do not automatically incorporate another mod's edits to those
same pools. Other mods changing weights or routes can also change the effective share.
Appended rows use explicit list keys from a stable per-mod block above the retail indices, not
`[*]` (see [Technician availability](#technician-availability)).

The structured catalogue is generated from installed ZoneKit CFGs by
`zonekit_tools/build_distribution_defaults.py`. Users do not need the game data path configured
in Blender. Developers must regenerate and validate this catalogue after game updates that
change generator paths or defaults.

Export All, run the generated importer as usual, then repackage. No additional buttons, open
Blender projects or import order are required. The importer remembers each weapon's structured
distribution plan in `<mod folder>/Arsenal/distribution.json`, outside packaged Content. Importing
one weapon replaces only its record and rebuilds the combined CFG; disabling all its rules
removes only its distribution entries. Back up this state file with the mod project.

On the first updated import, recognized old Arsenal-generated per-weapon distribution CFGs
already installed in the mod are migrated automatically. Their stock settings and NPC shares
are recovered, then the obsolete generated files are removed after the combined CFG and state
are saved. Unrelated CFGs are left alone. Invalid migration or incompatible settings stop with
an error; write failures roll back the distribution changes. Old exports' distribution files
are not recopied over the combined result.

Reload the add-on and use **Export All** to regenerate an import script with this support before
running it in ZoneKit. Do not mix older generated import scripts into the updated workflow.
Re-export and import each existing weapon to add its custom attachment stock; other weapons'
previous distribution records remain unchanged until they are re-imported.
If you rename a weapon or mod, its old identity is not automatically removed: treat it as a
separate weapon and remove its old files/state record when intentionally retiring it.

These rules target generic faction/role loadouts, not every named or quest NPC. Inherited,
baked named-NPC copies and quest overrides are outside this MVP. Existing spawned inventories
do not reroll immediately. Verify fresh NPC spawns and a trader stock refresh in game, including
different ranks/difficulties; CFG regression tests do not establish runtime spawn frequencies.

## Custom upgrade tree

The default keeps the template's unmodified upgrades. In **Upgrades**, select
**Edit / Extend Existing Upgrades** to populate an editable tree from that template
(the selected individual weapon). All template upgrades appear, with their original effects,
costs, weapon parts, positions, prerequisites and mutually exclusive branches.
Weapons with no base upgrades, such as Gauss and RPG-7, seed an empty tree.

Select an upgrade to edit. The technical fields below live in **Advanced Editing** or the
corresponding collapsed section; they are not all displayed at once:

- **ID**: unique within this tree. Use **Select...** beside **Requires**, **Blocks** and
  **Interchangeable** for checkbox lists containing upgrade nodes, not attachment/mesh IDs.
  Selected local references survive renaming and are removed when their target is deleted.
  Legacy manually typed IDs are retained, but do not gain rename tracking until selected.
- **Cost**, **Weapon Part**, **Column**, **Row** and **Connection Lines** define the technician
  screen layout. Connectors are comma-separated `Top`, `Down` or `None`. A Centre (`None`) node fills
  its whole column. Two dots at the same position overlap and block export (see above).
- **Modification** writes the game's `IsModification` flag: game templates use it for hardware
  and feature conversions (rails, lasers, canted aim), not ordinary stat upgrades. It is not a
  switch to enable custom values and does not create an attachment or an effect by itself.
  Leave it off for a plain damage/recoil upgrade, or retain the donor's setting when editing.
- **Hide Without Required Item** hides an upgrade until its required item is available.
- **Has Mesh** and **Is Separate Item** mark visual/structural upgrades; they do not
  generate hardware themselves. Under **Installs Attachments**, select the actual configured
  parts. Under **Replaces / Hides**, tick every old part those installed attachments replace.
  Multiple selections generate native reverse hide relationships on the mod-owned old parts.
  Comma-separated local names/current SIDs also work in **Manual / External IDs**.
  **Integral Silencer** retains `IsSilencer = true` but now requires an installed silencer:
  the real silencer donor supplies suppressed behaviour, not the flag alone.
- **Prerequisite Upgrade IDs**, **Mutually Exclusive Upgrade IDs** and **Interchangeable Upgrade IDs**
  are remapped to this weapon's mod-owned upgrade SIDs on export. Invalid IDs, self-references,
  duplicate references and prerequisite cycles block export instead of generating a broken tree.
  **Requirements > Shares installation slot with** is available without Advanced Editing.
  Use it for alternatives such as Folding Stock, Buttcap and Solid Stock when installing
  one should replace another. Links are exported reciprocally without editing the saved
  selections. **Blocks upgrades** is a hard installed-upgrade restriction, not a part-swap
  relationship; detaching the visible attachment does not establish that its upgrade was
  removed. Do not select the same pair under both blocking and shared-slot settings:
  export rejects that contradiction. Changing these settings still needs in-game swap
  and removal/restoration testing, particularly on weapons already upgraded in a save.
  Blocking links are also reciprocal on export: to remove a hard block, clear the
  relationship on both upgrade nodes, including any manually entered donor references.
  For example, a laser requiring Railed Handguard can still be unavailable on a previously
  upgraded Viper if Short Barrel is explicitly blocked. The fresh-weapon Railed Handguard
  control permits the laser; the older weapon's exact retained state remains unverified.
  Keep prerequisite and hard-block restrictions distinct. Removing a hard block does not
  add automatic laser removal when its required handguard is replaced; test both installation
  orders and removal on fresh and previously upgraded weapons after exporting/importing.
- **Required Item SIDs**, **Required Skills** and **Keep Base Global-variable Restrictions** control
  access. The latter retains the donor's blueprint/quest variable restrictions unless unchecked.
  Clearing it does not clear the separately editable item or skill requirements.
- **Installs Attachments > Select...** lists configured attachments. Checkbox selections store
  stable project identities and resolve current SIDs at export, including after a weapon
  rename or toggling **Replace Base Weapon**. Legacy donor references still map to an
  unambiguous custom counterpart. Unknown/stale SIDs and ambiguous donor aliases block export.
  **Manual / External IDs** retains existing strings for review instead of discarding them;
  **Allow External Attachment SIDs** explicitly permits references supplied outside the
  project/native catalogue. Those external definitions must actually exist.
  An attachment SID never belongs in **Interchangeable**; choose another upgrade there.
- **Name & Description** supports the same multilingual inputs as weapons. Blank fields retain
  donor text. Entered fields export as `sid_upgrades_Gun<WeaponID>_Upgrade_<ID>_name` and
  `_description`, and are imported automatically into the mod's localisation text asset.
- **Select Image** packs a custom module illustration at its original dimensions and exports a
  mod-owned UI texture. **X** restores the donor illustration. This is separate from the large
  weapon/component **Upgrade image** preview. **Open Preview** opens the selected image in a
  separate Blender Image Editor for full-resolution inspection. Its **Image** menu provides
  native saving/copying and external editing; use **Select Image** to bring edits
  back. See [Inventory images](inventory_images.md#render-previews) for editor setup.
- **Gameplay Effects** groups effects by the stat they change. Choose **Damage**, **Recoil**, etc.
  once rather than searching through every 10/15/20-percent game preset. The Effect menu tooltip
  and the text below it explain each type. Editing a numerical value enables its override.
  For +15% damage, choose **Damage**, retain **Percentage** and set **Value** to `15`; for
  -20% recoil, choose **Recoil** and set **Value** to `-20`.
  **Value Range** exposes separate Minimum/Maximum inputs if needed. Signed values modify the
  affected game stat, not a generic "improvement" amount: negative recoil is beneficial, whereas
  negative damage is a penalty. **Automatic Benefit** (on by default) colours the effect as a
  benefit or penalty from that sign; turn it off in Advanced settings to set **Benefit** manually.
  Neither reverses the numerical sign. **Show Effect in Upgrade Details** controls presentation only.
  **Advanced: Base Effect** retains the exact game prototype selector for specialised inheritance.
  Changing that prototype resets the values to its defaults. Existing projects retain their exact
  prototypes, custom values and ranges until edited.
- Calibre, ammunition, feature flags, fire modes and weapon-pattern changes keep a **Base Effect**
  selector because they encode behaviour, not a single signed number. They cannot take numerical
  overrides. Their required hardware and weapon configuration must still be compatible.

The **+ / -** buttons add/remove custom upgrades and effects. An empty custom tree is permitted.
**Reset Tree to Template** replaces the custom tree, text and image assignments after confirmation.
It and **Use Base Weapon Upgrade Tree** are in **Advanced Editing > Advanced**.
Toggling back to the base tree preserves custom edits but excludes them from new exports. Changing
the weapon template does not discard an existing custom tree; reset explicitly to use the new one.

Generated upgrade/effect definitions inherit the donor through `@BaseGame` references and use
new SIDs. No shared base-game definitions or assets are edited.

### Technician availability

Custom upgrade SIDs also need entries in each technician's `NPCPrototypes.Upgrades` list.
Arsenal registers each custom node with the same technicians, and the same enabled/disabled
states, as its selected base upgrade. Renaming a node does not change this policy. Named
technicians inheriting those lists receive direct patches too; patching their parent alone
is insufficient. Native upgrade entries, technician skills and the custom node's item,
skill and blueprint/quest requirements remain intact.

The generated ZoneKit importer combines all imported weapons into
`Content/GameLite/GameData/NPCPrototypes/<Mod>_ArsenalTechnicianUpgrades.cfg`, with one
appending patch per technician. In a `{bpatch}` patch file the game numbers `[*]` rows from
`[0]` per file, so they overwrite the technician's first retail rows and another mod's rows
rather than appending. This blocked all upgrades, including vanilla ones, when two Arsenal mods
were installed. Arsenal therefore writes explicit keys from a stable block derived from the mod
name, between `[2000]` and about `[10000]`, above every retail index. Two mods have a small
chance of sharing a block; renaming one mod moves its block. Registration settings share the existing persistent
`<mod folder>/Arsenal/distribution.json` state outside Content. Keep this state with the
mod project; do not hand-edit the combined CFG. Reimporting one weapon preserves the others.
An empty custom tree, or switching back to **Use Base Weapon Upgrade Tree**, removes that
weapon's custom registrations on its next import.

For existing mods, reload the add-on, use **Export All**, run the freshly generated importer,
then repackage. Repeat for each weapon with custom upgrades: old exported scripts do not
contain these registrations. Mods imported before the explicit-key change must be re-exported,
reimported and repackaged too. No manual technician editing is required. Native-CFG extraction,
multi-weapon composition and importer regressions pass. The user confirmed successful custom
upgrade installation at Viper 5 technicians on 2026-12-01. This does not verify other templates,
every technician layout, numerical effects, mesh replacements or suppressed behaviour. Native-CFG extraction,
multi-weapon composition and importer regressions pass. The user confirmed successful custom
upgrade installation at Viper 5 technicians on 2026-12-01. This does not verify other templates,
every technician layout, numerical effects, mesh replacements or suppressed behaviour.

## Fire modes and recoil

The **Default fire mode** checkbox stays interactive when checked. Clicking it again keeps the existing default; to change the default, select another enabled mode and check it there.

**Recoil Recovery Delay** and **Recoil Recovery Time** control the camera's return after firing,
in seconds. They write `RecoilParams.ShootingStateParams.RadiusNormalizationModifiers`:
`RadiusNormalizationDelay` and `RadiusNormalizationInterval`. They are shared across fire modes.
The defaults retain the add-on's previous output: no delay and a 0.06-second recovery (also the
UDP donor's values). **Reset Stats to Template** restores these legacy recovery defaults for all
templates; the add-on does not infer a different recovery time for automatic fire. Increase
Recovery Time, for example to 0.3 seconds as a starting experiment, to test a slower return;
zero means immediate recovery. Re-export, run the fresh import script and repackage before
checking in game. This controls procedural camera recoil, not missing keys or arm continuity
in `shoot_aim_end`.

If the view still snaps back after the arm animation is repaired, check the exported
`RadiusNormalizationInterval`: the unchanged 0.06-second default is a very short return.
Try **Recovery Time = 0.3**, **Delay = 0**, then successfully re-export, run the fresh importer,
and repackage. Check the CFG copied into the mod as well as the Blender output. This is a
tuning test, not proof that every camera discontinuity is procedural recoil.

## Import namespace safety

The importer copies only the manifest's own `ModGameData/<Mod>` namespace. Stale export folders
for a previous mod name are skipped with a warning so they cannot reintroduce competing CFGs.
Already installed duplicate CFG copies still need removal before packaging; changing one copy
does not guarantee that its settings win when two files define the same SID.

## Set automatically

- Mod name (the **Mod Name** in Set Up, e.g. `MonkeyMod`; STALKER 2 repeats it as `GameLite/ModGameData/<Mod>`), weapon ID (or the weapon's English name), all SIDs (`Gun<ID>_...`), projectile SID (from caliber).
- Mesh names and paths (from the mesh object names), static mesh parts and sockets (from the weapon bones), magazine sockets (from weights).
- AnimBP path (from the exported weapon animation folder), category.

## Taken from the template weapon

Recoil pattern, blend curve and camera shake retain template defaults. Firing audio
defaults also follow the template, but **Firing Sound** can select a different verified
donor set as described below. The base upgrade tree is unchanged unless custom-tree
editing is enabled. Fresh imports retain donor-specific
attachment settings; legacy silencer/laser checkbox fallbacks still use UDP-style blocks.

## Name and description (localisation)

The **Name & Description** box in panel 4 has a language dropdown (en, uk, fr, de, ...). Pick a language, type or paste the name and description, then pick another language and repeat. Everything is saved in the .blend.

Export All writes `Localization/<Mod>-<Weapon>-localization.json`, with `sid_items_<key>_name` and `sid_items_<key>_description` entries (the key is the weapon SID, or the Text Key Override if set). The same entries are included in the ZoneKit import manifest. Running the generated import script automatically adds or updates these SIDs and translations in the mod's `LocalizationModTextToolAsset`. **You do not need to enter the SIDs in the Mod Editor.** Export All again to regenerate existing import scripts after updating the add-on; old scripts retain the old importer.

The importer reuses `<Mod>TextToolAsset`, or the mod's sole text asset even if named differently (for example `L_<Mod>`). If none exists it creates `<Mod>TextToolAsset`. Multiple text assets without that preferred name produce a warning instead of updating an arbitrary asset; resolve the ambiguity before retrying.

Text updates use Unreal's native array and struct text APIs, without requiring the localisation entry struct or language enum to be exposed as Python classes. Empty arrays are populated without a template entry. Blank rows created by the text tool (empty SID and no meaningful translations, including ZoneKit's `UNLOCALIZED MOD STRING` placeholder) are reused for new entries, not treated as corrupt SIDs. An empty SID with real text, or duplicate nonempty SIDs, still produces a warning rather than discarding data. Existing unrelated SIDs and translations in languages not supplied by this export are preserved. Re-running an unchanged export does not duplicate entries or save the text asset again. Removing a translation from Blender does not delete it from an existing text asset.

Languages absent from the asset fall back to English, so fill in English first. Type `\n` for a line break in the description. Exported values, including non-Latin text, quotes and line breaks, are checked against the asset before saving. A failed write or save produces a warning, not a successful localisation update; the JSON and all SID/language values in the Output Log remain available for diagnosis or manual recovery. Multiline log values use literal `\n` escapes.

No manual AnimCollection or localisation step is needed before packaging: the import script repoints the weapon's AnimCollection and writes the text entries. Check any import warnings in the Output Log, then package and test in game.

### Recovering missing ZoneKit setup

Fresh **Export All** import scripts embed the donor setup and reference patcher.
Before importing Blender assets, they create missing mod-owned sequences, additive
companions, montages, AnimCollections, AnimBPs and weapon mesh/skeleton copies,
then repair references between those copies. Existing target assets are not
duplicated or replaced by donor assets. The mod itself must already exist.
No donor FBXs are exported during recovery, and shared `/Game` assets are not saved.
Missing donors, failed saves or failed reference repairs stop recovery explicitly.

Regenerate the import script after updating the add-on; older generated scripts
cannot acquire this behaviour by reloading Blender.

## Notes

### Firing sound donor

Under **Handling & Fire**, choose **Firing Sound -> APB (automatic pistol)** for
a complete existing automatic-pistol sound set. The choice is saved in the blend.
It changes only `FireEventOneShot`, `FireEventLoop`, `FireEventBreak` and
`WeaponTypeSoundSwitch` in the generated general-setup CFG. Stats, fire rate,
animation templates, rattles and unload sounds remain unchanged. Viper and AK-74
are also available as complete automatic sound sets; UDP is single-shot only.

Existing blends default to **Follow Weapon Template**, preserving their sound.
Resetting stats does not reset an explicitly selected sound donor. Selecting UDP
explicitly clears the loop/break fields rather than retaining another donor's loop.
Missing automatic audio still warns in the panel and at export.

Select APB, save the blend, and export the CFGs (or **Export All**), then package the
updated CFGs using your normal workflow. No new audio files, Blueprint edits or
manual ZoneKit asset changes are required. APB sounds replace UDP firing sounds
in both semi-auto and automatic modes. Verify suppressed/unsuppressed fire, short
bursts, sustained fire and trigger release in game.

- Automatic-capable SMG/rifle sound presets export the donor's full Wwise
  `FireEventOneShot`, `FireEventLoop` and `FireEventBreak` set. Enabling automatic/burst
  fire on a single-shot donor such as UDP does not create a looping sound event.
  Export warns if the selected sound preset has no loop/break pair; it does not silently
  replace UDP with another weapon's sound. A UDP one-shot event assigned to
  `FireEventLoop` is not a verified repeating-fire solution.
- Stock silencer/laser inventory layers can be rendered or selected under
  **Attachments & Upgrades**. Use these aligned layers with a custom weapon icon;
  donor artwork/offsets can otherwise change the scale of the whole composed icon.

- The AnimBP is copied and repointed by setup, or recovered by a fresh generated importer; you do not create it by hand.
- Weapon and purchasable attachment text SIDs are generated from their IDs; no manual SID entry is needed.
- Verified in game with the pistol template: the weapon loads with its CFG stats, takes normal and extended magazines, fires and reloads.
