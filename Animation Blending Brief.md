# Arsenal Feature Design Brief: Animation Blending & Live Recipe Preview

## Revised timeline design (2026-12-10)

The revised timeline design supersedes the shared inline blend-control design below.
Each generated recipe, including full and tactical reload,
needs its own editable timeline. Stages can be reordered, moved and stretched or
compressed without changing their source actions. Gaps blend to the next start pose by
default; each outgoing clip can opt into holding its final pose instead.
overlaps define crossfades. The user can set durations in frames, including durations
longer or shorter than the donor. Duration is elapsed time: 42 frames at 30 fps is
1.4 seconds.

On initial generation or migration, fit the stages proportionally to the original donor
duration, including existing mappings. This may change a previously satisfactory reload;
show the resulting timeline and let the user adjust it independently. Do not silently
substitute a guessed donor duration if the original cannot be read. The mockup also
requests template-appropriate recipes, including pistol one-handed and Deadeye variants;
these require verified donor-specific mappings rather than name-based guesses.

Show existing montage notifies as editable timeline markers and notify states as ranges.
This initial scope moves existing events; it does not create events or edit their payloads.
Player and weapon montages, sections, native clip rates and repeated imports require
separate identification and verification. Capture the original mod-owned montage timeline
and its package fingerprint before modifying it. Do not infer native event ownership from
authored action ranges, and do not silently export unresolved timing.

The Blender stage composer now supports explicitly placed, proportionally resampled
stages, default gap blends with per-clip holds and overlap blends, and can fit stage ranges to an original
whole-frame duration. The patcher has a tested serialized-fixture backend for explicitly
positioning every existing notify against a fingerprinted original montage, including
state endpoints and cross-clip links. A read-only snapshot includes event names, tracks,
positions, clip references and the source package fingerprint. It successfully read the
saved Viper tactical reload player and weapon montages (seven and twelve events).
Per-recipe timing now has persistent numeric Start/End controls, duration, reorder arrows,
reset and temporary preview in Action Mapping. Refresh/export initializes donor-fitted
layouts for existing mappings. Preview and export share the evaluator. Custom layouts
require captured, reviewed player/weapon montage events; the generated importer applies
complete explicit positions from immutable original bytes, including unchanged-duration
edits. Source fingerprints and an accepted-import journal prevent repeated-import drift
and reject unsaved/outside edits. Explicit event editing initially supports a single
full-clip native segment. See the [user workflow](Arsenal/doc/exporting_animations.md#action-mapping)
for supported layouts and review requirements.
The graphical editor provides movable/resizable stage bars and existing-event markers,
alongside precise numeric fields. Enter applies the editing session; Escape cancels it
without retaining stage/event edits or invalidated review flags.
Preview retains a temporary generated action until its inputs change, debounces rebuilds,
and supports ruler scrubbing. Clear, save and add-on shutdown stop live-update timers.
Disposable native Viper player reload checks passed crossing event moves, repeat imports,
forced rollback and fresh-process persisted readback. Native reload reorders notify arrays,
so verification follows stable event GUIDs. This does not certify every donor layout or
in-game animation composition.

## 1. Overview & Objective
When Arsenal stitches together discrete animation stages (such as `bolt_lock` $\rightarrow$ `remove_mag` $\rightarrow$ `insert_mag` $\rightarrow$ `bolt_rack`) or applies attachment/aim transitions during export, hard cuts between clips can produce visible pops whenever an artist edits one clip independently.

The goal of the **Animation Blending & Live Recipe Preview** feature is to provide:
- **Smooth Transitions:** Crossfade stitched stages while retaining mode validation. Hand/weapon contacts and intentional rotations still require review.
- **Minimal, Intuitive Controls:** A single `Blend Frames` integer control per transition—no curve editors, node graphs, or per-bone weight sliders.
- **Live Viewport Preview:** Real-time playback of cached, temporary generated actions using the same evaluator as export. Edits trigger a refresh; instant rebuilds are a performance target, not a guarantee. A native NLA strip editor is not required for the first implementation.

---

## 2. Core Blending Architecture

The automatic shared-join defaults below describe the earlier proposal. The implemented
per-recipe timeline above takes precedence: explicit overlaps blend inside the chosen
output duration; they do not silently change its End.

### A. Overlapping Crossfades (Sequential Stages)
When a pre-defined recipe stitches Clip A into Clip B:
- **Overlap Window:** The final $N$ frames of Clip A overlap with the first $N$ frames of Clip B, shortening total duration by $N$ frames while smoothly transitioning between poses.
- **Per-Channel Interpolation:**
  - **Location & Scale:** Linear interpolation (`lerp`) across the overlap window.
  - **Rotation:** Quaternion spherical linear interpolation (`slerp`) for shortest-path blending. This does not by itself guarantee contact preservation or preserve every deliberate full turn.
- **Smart Default Blend Values:**
  - **`0` frames (Hard Cut):** Use for proven unchanged adjacent segments of the same original action. Source-range provenance and unchanged curves must be established; zero overlap alone does not guarantee lossless round-tripping. The required splitter provenance is not yet implemented.
  - **`4` frames at 30fps (`8` at 60fps):** Automatic starting point for new/replaced or non-adjacent stage joins. Defaults scale with export FPS. Explicit artist-entered values, including zero, are never silently replaced on refresh.

### B. Attachment & Pose Transition Blends
- **Attachment Entry / Exit Windows:** When an attachment state (e.g., `EnGL01`, `BL01`, `Silencer`) modifies a base sequence, Arsenal blends the first ~10% and last ~10% of the sequence into the attachment's target idle pose while keeping the middle motion untouched.
- **Additive / Combined Pose Deltas (deferred):** Keep existing pose-offset behaviour for the first implementation. Combined offsets need explicit reference poses, composition order and mutually exclusive aim-state rules; native grip playback must not be double-applied.

---

## 3. User Interface Design

### Inline Blend Control (Per Transition)
Inside **Animation Slots**, stage slots that follow another clip include a compact, inline integer field right beside the action selector:

This earlier shared-pair proposal is superseded by the per-recipe timelines above.

```text
Reload (4/4) v
  bolt lock         "mp5_bolt_lock"        [v]
  remove magazine   "mp5_mag_out"          [v]  [ 0f ]
  insert magazine   "mp5_mag_in"           [v]  [ 4f ]
  bolt rack         "mp5_bolt_slap"        [v]  [ 5f ]
```

## 4. Accepted Scope and Safety Decisions (2026-12-03)

- Implement configurable per-recipe stage timing and recipe preview; combined offsets follow later.
- Overlaps define crossfades inside the recipe's explicit duration. Existing mappings
  fit their original donor durations when migrated, as specified in the revised design above.
- Preserve authored actions and existing user NLA data. Preview and export share one
  authoritative evaluator; native NLA blending is not assumed to reproduce quaternion blending.
- Automatically map gameplay events only where source-stage ownership is established.
  Unresolved event timing blocks export rather than silently scaling the whole sequence.
- Use verified original native timelines for mapping. A previously retimed package is not
  automatically a valid source baseline, even if its total duration stayed the same.
- Preview parity concerns the generated base sequence at export FPS, not every additional
  native montage rate, grip layer or procedural in-game effect.

## 5. Implementation Progress

The first backend foundation is implemented:

- Temporary stage recipes record source actions/slots, channel fingerprints, authored
  frame ranges, nominal output frame ranges and generation FPS.
- Sparse stage channels inherit the configured Idle's first pose, whose fingerprint
  is recorded too. Explicit motion wins; this preserves body calibration without
  changing authored actions or enabling duration-shortening overlaps.
- These are authored-action coordinates, not proof of where native montage events belong.
- The self-contained asset patcher accepts explicit source-to-target stage time maps in
  sequence-local seconds and converts through native montage playback rates.
- Stage-aware package edits require the original package's SHA-256 fingerprint and matching
  clip durations. Missing/ambiguous ownership, reversed section order and reversed/collapsed
  notify states fail.
- Per-recipe layouts supersede the shared-pair controls and automatic overlap defaults
  proposed above. New/migrated layouts fit the original donor duration proportionally;
  artists explicitly create gaps or overlaps and can change the total duration.
- Default layouts retain proportional native montage repair. Custom layouts export complete,
  reviewed existing-event placements, bound to original mod-owned package snapshots.
  Authored source actions and native event payloads remain unchanged.
- Gameplay acceptance still requires checking contact, sounds, AnimBP routing and grip curves;
  standalone preview and editor timing checks are not runtime composition proof.