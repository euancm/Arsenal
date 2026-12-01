# Animation Variant System: design proposal

**Status: proposed, not implemented in Arsenal 1.1.0.** This brief describes future
work, not the current export interface. See the [development plan](Arsenal/PLAN.md#roadmap)
for priorities and the [animation guide](Arsenal/doc/exporting_animations.md) for
the released workflow. [Visual reference](New%20Animation%20Workflow%20Redesign%20Mockup.png).

## Problem and goals

A weapon can import 70-100 or more independent actions. Some differ by aim,
magazine, underbarrel, grip, scope, tactical/full reload or idle state. Maintaining
every variant independently can duplicate authoring effort.

Let artists maintain a smaller set of base animations and reusable variant rules
while exporting every original name/path required by ZoneKit and the game.
Existing projects must continue exporting unchanged when they do not opt in.
Never overwrite an authored action without explicit confirmation. Leave room
for future custom animation blueprints and action types.

Similar names do not prove interchangeable motion. The examples below are
candidate relationships to measure against real donor actions, not established
rules for all weapons.

## Data model

- **Base action:** a normal authored Blender action, such as a reload, empty click,
  shot or fire-mode change.
- **Variant definition:** a source action, one or more transformation rules,
  reference poses/segments, expected generated action name and export-enabled
  state. Definitions remain separate from the source.
- **Pose offset:** reusable per-bone transform deltas computed from two reference
  actions, with an explicit recompute operation when references change.
- **Generated action:** temporary export-only data composed from the base, rules
  and offsets. Show generated-versus-authored status in the UI without keeping
  unnecessary generated actions in the saved blend.

Prefer Blender-native data structures and integrate with existing Arsenal
import/export code after inspecting its actual contracts.

## Variant rules

### Pose offset

Candidate: `EmptyClick_01` versus `EmptyClick_Aim_01`.

If motion comparison proves the difference is a reusable pose offset, derive
`AimOffset` from the first frames of `Idle` and `Idle_Aim` and apply it to the base
motion. Support arbitrary reference pairs, such as idle-to-underbarrel or
idle-to-grip, not just aim.

The same offset could serve empty click, fire-mode change and shooting where
validated. Transform space, bone hierarchy and rotation composition must be
specified before applying deltas; matching endpoints alone is insufficient.

### Attachment transition

Candidate: `Reload-MagDefault_01` versus `Reload-MagDefault_EnGL_01` or
`Reload-MagDefault_BL01_01`.

Where only entry/exit differs, blend the start/end toward the alternate idle and
leave the middle motion untouched. Expose **Blend In %** and **Blend Out %**.
Approximately 10% at each end is a proposed starting point, not a measured native
constant; choose defaults after donor comparison.

### Segment removal

Candidate: full versus tactical reload, such as `Reload-MagDefault_01` and
`Reload-MagDefault_Tactical_01`.

Support named segments or animation markers, for example `RemoveMagazine`,
`InsertMagazine` and `RackBolt`. A tactical variant could exclude `RackBolt` if
the actual donor relationship supports that derivation. Native timeline/pose
markers may be suitable; decide the precise marker contract during design.

Removing time requires coherent joins and a defined relationship to montage
sections/notifies. Do not silently drop, duplicate or mistime gameplay events.

## Relationship analysis

An optional read-only analysis tool should compare:

1. Frame counts and timebases.
2. FCurve structure.
3. Bone trajectories throughout the action.
4. First/last poses and transition regions.

Suggest pose-offset or attachment-transition relationships with supporting
differences. Present suggestions for review; do not modify actions or infer
equivalence solely from filenames.

## Artist interface

A proposed Animation Families view groups authored bases and generated variants:

```text
Reload
  Base
  Tactical
  EnGL
  BL
Shoot
  Base
  Aim
```

For each variant show its source, type, generated output name, regenerate control
and export checkbox. Make provenance and authored/generated distinctions clear.
Pose offsets must be reusable and explicitly recomputable.

## Export contract

1. Export normal authored actions as before.
2. Resolve enabled variant definitions and validate dependencies/collisions.
3. Generate missing derived motion into temporary actions.
4. Bake/export under the exact expected donor names and paths.
5. Clean temporary data and restore scene/action state, including on failure.

Existing authored actions must not be silently replaced by generated variants.
Decide precedence/confirmation before implementation. Trace each generated
output to its base/rules/reference inputs and include those dependencies in
incremental cache invalidation.

Preserve donor skeletons, additive playback modes and existing one-sided pairing
behaviour. Native montage event/timing support must be proved before promising
retimed segment-removal exports.

## Desired result and acceptance

Instead of separately maintaining reload, aimed reload, underbarrel reload,
aimed-underbarrel reload, empty-click/aim and fire-mode-change/aim actions, the
artist maintains the unique base motions, AimOffset and attachment states.
The exporter still supplies every required original animation.

Before release, prove:

- Opt-out projects retain their current output/behaviour.
- Generated poses match validated donor relationships at whole and subframes.
- Endpoints, joins, durations, events and additive runtime composition are correct.
- Authored actions and source keys survive generation, cancellation and failure.
- Collisions, invalid/cyclic dependencies and stale caches fail explicitly.
- Temporary actions do not clutter the saved project.
