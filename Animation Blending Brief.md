# Arsenal Feature Design Brief: Animation Blending & Live Recipe Preview

## 1. Overview & Objective
When Arsenal stitches together discrete animation stages (such as `bolt_lock` $\rightarrow$ `remove_mag` $\rightarrow$ `insert_mag` $\rightarrow$ `bolt_rack`) or applies attachment/aim transitions during export, hard cuts between clips can produce visible pops whenever an artist edits one clip independently.

The goal of the **Animation Blending & Live Recipe Preview** feature is to provide:
- **Smooth Transitions:** Crossfade stitched stages while retaining mode validation. Hand/weapon contacts and intentional rotations still require review.
- **Minimal, Intuitive Controls:** A single `Blend Frames` integer control per transition—no curve editors, node graphs, or per-bone weight sliders.
- **Live Viewport Preview:** Real-time playback of cached, temporary generated actions using the same evaluator as export. Edits trigger a refresh; instant rebuilds are a performance target, not a guarantee. A native NLA strip editor is not required for the first implementation.

---

## 2. Core Blending Architecture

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

The value belongs to the ordered pair of stage slots, not the action datablock.
Recipes sharing the same pair share its setting. A first stage has no incoming blend.
Display the resulting recipe duration so overlap shortening is visible.

```text
Reload (4/4) v
  bolt lock         "mp5_bolt_lock"        [v]
  remove magazine   "mp5_mag_out"          [v]  [ 0f ]
  insert magazine   "mp5_mag_in"           [v]  [ 4f ]
  bolt rack         "mp5_bolt_slap"        [v]  [ 5f ]
```

## 4. Accepted Scope and Safety Decisions (2026-12-03)

- Implement configurable stage overlaps and recipe preview first; combined offsets follow later.
- Overlaps shorten total duration. Existing projects keep their current duration-preserving
  joins until the new workflow is explicitly enabled.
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
- Existing proportional montage repair and duration-preserving Blender joins remain the
  live workflow. Stage-aware maps are not yet emitted by the exporter or consumed by the
  generated importer.

Next: verified native source-stage bindings/preserved baselines and event data available to
Blender preflight, then opt-in shared join settings, overlap evaluation, cached recipe preview,
and strict export integration. No overlap controls or new recipe-preview UI are available yet.