# Attachment and upgrade editor: design reference

**Status: the core artist-facing redesign is implemented in Arsenal 1.1.0.**
This replaces the original implementation request with its retained design
principles and remaining boundaries. Use the
[current editor guide](Arsenal/doc/cfg_export.md#attachment-and-upgrade-editor)
for exact controls and the [development plan](Arsenal/PLAN.md) for open issues.
[Visual reference](Upgrades%20UI%20Redesign%20Mockup.png).

## Goals

Prioritise artists assigning meshes, sockets, images and text, and modders setting
effects, costs and simple relationships. Keep expert controls available without
requiring knowledge of SIDs or prototype internals for ordinary tasks.

- Prefer discoverable workflows and plain language over long technical forms.
- Show identity and purpose before implementation details.
- Reduce scrolling with searchable lists and progressive disclosure.
- Preserve existing project data; never reseed a saved tree merely by viewing it.

## Implemented structure

- **Attachments:** meshes, sockets, replacement selections, images and the
  technician upgrades that install those parts.
- **Upgrades:** stat/behaviour-only nodes, effects, requirements and optional
  tree layout. Installation nodes are not duplicated here.
- **Economy:** trader and NPC distribution.
- **Basic Info** starts expanded; Visual Setup, Gameplay Effects, Requirements,
  Upgrade Tree and Advanced expose detail as needed.
- **Advanced Editing** reveals exact IDs/donors, references, text overrides,
  restrictions and tree internals without removing expert functionality.

**New Attachment** covers type/installation, mesh/socket, replacements, effects
and images. Fitted-by-default parts finish after mesh/socket selection. Technician
parts get a linked upgrade; **New Upgrade** creates a meshless node separately.

Readable effects group numerical presets by purpose, with signed values and
optional ranges. Behaviour effects retain their specialised selectors.
Relationship pickers use configured parts/upgrades, not unvalidated SID typing.
Duplicate installations and orphan links remain visible for explicit repair.

## Remaining boundaries

- The tree view uses native Blender lists and a three-column slot grid, with separate
  Upgrades/Modules bands and explicit overflow arrangement, not a graphical node/arrow editor.
- Edit / Extend Existing Upgrades edits a private seeded tree; a genuinely
  append-only donor-tree backend remains future work.
- Interactive layout review and donor-specific technician/effect/visibility
  acceptance are separate from implementing the editor.
- Viper's off-grid nodes and inherited donor requirements now have export/layout repairs;
  fresh import/package and in-game acceptance remain required. Handguard image-layer
  acceptance is separate. The redesign does not itself prove runtime relationships.
