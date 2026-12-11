# Animation operators

## Retarget animation

Select the animated source armature and the generated Rigify rig, then run **Retarget animation**. The operator resolves the bundled UE mannequin mapping against the source bone names, including `jnt_*` names, and retargets each layered Object action that animates mapped bones. When the blend contains clips made by **Import Weapon** (marked `stalker2_animation_importer`), only those are retargeted; other actions, such as raw FBX takes named `jnt_root|Unreal Take|Base Layer.001`, are ignored. The bake uses the source armature's placement from when it started, so object keys in a source action cannot shift the result, and the placement is restored afterwards.

**Convert char by mapping** keeps a hidden copy of the original armature and model in the `Arsenal Retarget Backups` collection. To retarget again later, select only the generated Rigify rig and run **Retarget animation**; the operator finds and temporarily reveals its saved source automatically. You can also select a source armature and rig together to retarget a different source manually.

Each source action is baked onto the Rigify controls as a separate action with the same name as the source action (e.g. `reload`, `reload_tactical`). In Blender, an Action is assigned to the rig object; within the Action Editor, its channels are grouped by Rigify control bone. The original source actions are removed once baked (if they are kept, the baked ones get a `rig_` prefix). Temporary helper bones and constraints are removed after baking.

Only bones animated by the source action produce motion on their mapped controls. For example, a reload clip that animates only the upper body will leave the spine and leg controls static.

After retargeting, select the Rigify rig and choose the desired action in the Action Editor.
Use Blender's timeline tools to adjust the preview range.

### Blends retargeted before the leftover-take fix

Older versions could leave raw FBX takes behind on some Blender setups and retarget them too. That took about three times longer, moved the hidden source armature, and corrupted every clip baked after the first `jnt_…` action (alphabetically). Signs: the action list contains `jnt_root|Unreal Take|…` or `jnt_wpn_…|Unreal Take|…` entries, or the source armature in **Arsenal Retarget Backups** is no longer at the origin. The simplest fix is to run **Import Weapon** again in a fresh blend and retarget there, then bring across any edits you made. That also picks up a later fix for rotations near 180° (for example a fire selector or magazine) that could spin the long way between frames.

The built-in animation mapping targets UE mannequin bones and Rigify FK controls, plus `jnt_offset` to `Weapon` and `jnt_camera` to `Camera`. Custom weapon sub-control mappings are not currently available.

## Editing helpers

The old **Animation Tools** sidebar panel is removed; use Blender's normal animation
tools. **F3 > Copy Hand Grip** remains available on an active rig action to copy arm IK,
fingers, or both from a source action. It creates keyed snapshots, not live links;
see [grip editing](exporting_animations.md#overlays-edited-in-blender).

The internal Add Keyframe/Bake operators remain registered for existing scripts.
Normal retargeting already creates baked actions; they are not extra workflow steps.
Version 1.2.0 includes [Action Mapping](exporting_animations.md#action-mapping):
collapsible authored-input slots and automatic guarded reload, magazine, aimed/canted/scoped-fire,
fire-mode, pose-switch and configured underbarrel-state motion recipes. Module shooting/reloading
stays independently authored. Inspect is included by action assignment. Sparse reload stages
retain authored durations and receive short join blends. Missing stage channels inherit
the configured Idle's first pose rather than dropping calibrated body controls to rest;
explicit stage keys win, and incompatible modes still block export.
Version 1.3.0 adds the two-track [Animation Recipes editor](exporting_animations.md#animation-recipes)
with independent Action references, full-overlap crossfades and live preview.
Gaps blend to the next clip's first pose by default; enable **Hold End Pose in Gap**
on the outgoing clip in recipe **...** options to hold instead. Outer gaps still hold.
Existing ZoneKit events are reused by default; opt into custom event editing when needed.
New weapon and animation FBX imports strip Maya's `lockInfluenceWeights` metadata and its
imported animation channels without touching existing scene data or other custom properties.
Older projects need no matching keys for this unused metadata. Properties used by drivers
and other custom controls still require
compatible keys; source properties and actions are not rewritten.
Bounded recipe montage-timing repair has disposable native write/reload and fresh-process coverage; gameplay
acceptance remains outstanding. Existing earlier prototype definitions
remain accessible; their named segment cuts are preview-only. Action Mapping is included
in 1.2.0, not the historical 1.1.0 ZIP.
