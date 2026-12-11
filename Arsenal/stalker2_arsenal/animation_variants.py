"""Non-destructive control-space variants; native montage retiming is not implied."""

from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
import hashlib
import json
import math
import re
from types import SimpleNamespace

import bpy
from bpy.app.handlers import persistent
from mathutils import Euler, Matrix, Quaternion, Vector

from . import export_animation as export
from .animation_cache import action_data
from .retarget_animation import action_slot_curves, get_pose_bone_name


GENERATED = 'arsenal_generated_variant'
SIGNATURE = 'arsenal_variant_signature'
OUTPUT = 'arsenal_variant_output'
RECIPE = 'arsenal_stage_recipe'
TIMELINE = 'arsenal_stage_timeline'
TRANSFORMS = {'location', 'rotation_euler', 'rotation_quaternion', 'rotation_axis_angle', 'scale'}
DEFAULTS = {
    'location': (0.0, 0.0, 0.0), 'scale': (1.0, 1.0, 1.0),
    'rotation_euler': (0.0, 0.0, 0.0), 'rotation_quaternion': (1.0, 0.0, 0.0, 0.0),
    'rotation_axis_angle': (0.0, 0.0, 1.0, 0.0),
}
KINDS = (
    ('POSE', 'Pose Offset', 'Apply a reusable control-local pose delta throughout the action'),
    ('TRANSITION', 'Attachment Transition', 'Blend alternate idle offsets at the start and end only'),
    ('SEGMENT', 'Exclude Segments (Preview)', 'Preview named cuts; automatic native event retiming is not supported'),
)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def slot_for(action, rig):
    if action is None or action.get(GENERATED) or action.get(export.importer.ACTION_MARKER):
        raise ValueError('Choose an authored/retargeted source action, not a generated preview or raw importer source.')
    return _rig_slot(action, rig)


def _rig_slot(action, rig):
    slots = [slot for slot in action.slots if slot.target_id_type == 'OBJECT' and any(
        get_pose_bone_name(curve.data_path) in rig.pose.bones
        for curve in action_slot_curves(action, slot) if get_pose_bone_name(curve.data_path))]
    if len(slots) != 1:
        raise ValueError(f'{action.name}: expected one rig action slot, found {len(slots)}.')
    if len(action.layers) != 1 or len(action.layers[0].strips) != 1:
        raise ValueError(f'{action.name}: flatten layered animation before deriving variants.')
    return slots[0]


def curves_for(action, rig, *, _source_slot=None):
    curves = {(curve.data_path, curve.array_index): curve
              for curve in action_slot_curves(action, _source_slot or slot_for(action, rig))
              if not curve.mute and (curve.keyframe_points or curve.sampled_points or curve.modifiers)}
    metadata = unused_import_metadata(rig, (path for path, _index in curves))
    curves = {key: curve for key, curve in curves.items() if key[0] not in metadata}
    for path, index in curves:
        bone = transform_bone(rig, path)
        if bone:
            prop = path.rsplit('.', 1)[-1]
            rotation = {'QUATERNION': 'rotation_quaternion', 'AXIS_ANGLE': 'rotation_axis_angle'}.get(
                bone.rotation_mode, 'rotation_euler')
            if index >= len(DEFAULTS[prop]) or (prop.startswith('rotation_') and prop != rotation):
                raise ValueError(f'{action.name}: {bone.name} has incompatible transform channels. '
                                 'Use the rotation mode matching its authored keys.')
    return curves


def unused_import_metadata(rig, paths):
    metadata = {bone.path_from_id('["lockInfluenceWeights"]') for bone in rig.pose.bones
                if 'lockInfluenceWeights' in bone}
    metadata.intersection_update(paths)
    if metadata:
        # Maya's FBX skin-weight editing flag is not a pose control unless a driver uses it.
        owners = {rig, *bpy.data.user_map(subset={rig}).get(rig, ())}
        for owner in owners:
            animation = getattr(owner, 'animation_data', None)
            if animation:
                metadata.difference_update(
                    target.data_path for curve in animation.drivers
                    for variable in curve.driver.variables for target in variable.targets
                    if target.id == rig)
    return metadata


def transform_bone(rig, path):
    name = get_pose_bone_name(path)
    bone = rig.pose.bones.get(name) if name else None
    prop = path.rsplit('.', 1)[-1]
    return bone if bone and prop in TRANSFORMS and path == bone.path_from_id(prop) else None


def values(curves, path, frame, defaults, fallback=None):
    if fallback is not None:
        defaults = [fallback.get((path, index), value) for index, value in enumerate(defaults)]
    result = [curves[path, index].evaluate(frame) if (path, index) in curves else value
              for index, value in enumerate(defaults)]
    if not all(math.isfinite(value) for value in result):
        raise ValueError(f'Non-finite animation values in {path} at {frame:g}.')
    return result


def basis_at(bone, curves, frame, fallback=None):
    location = values(curves, bone.path_from_id('location'), frame, DEFAULTS['location'], fallback)
    scale = values(curves, bone.path_from_id('scale'), frame, DEFAULTS['scale'], fallback)
    if any(value <= 1e-8 for value in scale):
        raise ValueError(f'{bone.name}: variants require positive, nonzero control scales.')
    mode = bone.rotation_mode
    if mode == 'QUATERNION':
        rotation = Quaternion(values(curves, bone.path_from_id('rotation_quaternion'), frame,
                                     DEFAULTS['rotation_quaternion'], fallback))
        if rotation.magnitude < 1e-8:
            raise ValueError(f'{bone.name}: zero quaternion at {frame:g}.')
        rotation.normalize()
    elif mode == 'AXIS_ANGLE':
        angle, *axis = values(curves, bone.path_from_id('rotation_axis_angle'), frame,
                              DEFAULTS['rotation_axis_angle'], fallback)
        if Vector(axis).length < 1e-8 and abs(angle) > 1e-8:
            raise ValueError(f'{bone.name}: zero rotation axis at {frame:g}.')
        rotation = Quaternion(Vector(axis) if Vector(axis).length else Vector((0, 1, 0)), angle)
    else:
        rotation = Euler(values(curves, bone.path_from_id('rotation_euler'), frame,
                                DEFAULTS['rotation_euler'], fallback), mode).to_quaternion()
    return Matrix.LocRotScale(Vector(location), rotation, Vector(scale))


def transform_channels(bone, location, rotation, scale, previous):
    name, mode = bone.name, bone.rotation_mode
    if mode == 'QUATERNION':
        if name in previous:
            rotation.make_compatible(previous[name])
        previous[name] = rotation.copy()
        prop = 'rotation_quaternion'
    elif mode == 'AXIS_ANGLE':
        axis, angle = rotation.to_axis_angle()
        prop, rotation = 'rotation_axis_angle', (angle, *axis)
    else:
        rotation = rotation.to_euler(mode, previous.get(name, Euler((0, 0, 0), mode)))
        previous[name] = rotation.copy()
        prop = 'rotation_euler'
    return {(bone.path_from_id(channel), index): value
            for channel, vector in (('location', location), (prop, rotation), ('scale', scale))
            for index, value in enumerate(vector)}


def mode_values(rig, curves, frame):
    return {f'{path}\t{index}': curve.evaluate(frame) for (path, index), curve in curves.items()
            if transform_bone(rig, path) is None}


def require_modes(expected, actual):
    problems = []
    for path in sorted(expected.keys() | actual.keys()):
        default = 1.0 if path.split('\t')[0].endswith('["IK_FK"]') else None
        left, right = expected.get(path, default), actual.get(path, default)
        if left is None or right is None or not math.isclose(left, right, abs_tol=1e-6):
            problems.append(f'{path.split(chr(9))[0]} '
                            f'({left if left is not None else "unkeyed"} vs '
                            f'{right if right is not None else "unkeyed"})')
    if problems:
        raise ValueError('Incompatible or unkeyed IK/FK, constraint, object or custom channel: ' +
                         '; '.join(problems) + '. Key matching modes before deriving a pose variant.')


def reference_signature(rig, source, target):
    bones = [(bone.name, bone.rotation_mode, bone.parent.name if bone.parent else '',
              bone.bone.inherit_scale, bone.bone.use_inherit_rotation, bone.bone.use_local_location,
              [list(row) for row in bone.bone.matrix_local])
             for bone in rig.pose.bones]
    source_slot, target_slot = slot_for(source, rig), slot_for(target, rig)
    metadata = unused_import_metadata(rig, (
        curve.data_path for action, slot in ((source, source_slot), (target, target_slot))
        for curve in action_slot_curves(action, slot)))
    return digest([action_data(source, source_slot), action_data(target, target_slot),
                   bones, sorted(metadata)])


def compute_offset(rig, offset):
    source, target = offset.source, offset.target
    first, second = curves_for(source, rig), curves_for(target, rig)
    start, end = source.frame_range[0], target.frame_range[0]
    modes = mode_values(rig, first, start)
    require_modes(modes, mode_values(rig, second, end))
    names = {get_pose_bone_name(path) for path, _index in first.keys() | second.keys()
             if transform_bone(rig, path)}
    if not names:
        raise ValueError('Reference actions must animate bone transforms.')
    deltas = {}
    for name in sorted(names):
        bone = rig.pose.bones[name]
        delta = basis_at(bone, second, end) @ basis_at(bone, first, start).inverted()
        reconstructed = Matrix.LocRotScale(*delta.decompose())
        if max(abs(delta[i][j] - reconstructed[i][j]) for i in range(4) for j in range(4)) > 1e-5:
            raise ValueError(f'{name}: pose delta contains shear; use compatible control scale/rotation.')
        if max(abs(delta[i][j] - (1 if i == j else 0)) for i in range(4) for j in range(4)) > 1e-7:
            deltas[name] = [list(row) for row in delta]
    signature = reference_signature(rig, source, target)
    payload = json.dumps({'deltas': deltas, 'modes': modes, 'references': signature})
    offset.data, offset.signature = payload, signature


def offset_data(state, variant, rig):
    offset = state.offsets.get(variant.offset_name)
    if offset is None or not offset.data:
        raise ValueError(f'{variant.name}: compute/select a reusable pose offset first.')
    if offset.signature != reference_signature(rig, offset.source, offset.target):
        raise ValueError(f'{offset.name}: reference actions or rig changed. Recompute Pose Offset.')
    return json.loads(offset.data)


def cuts_for(action, text):
    names = [name.strip() for name in text.split(',') if name.strip()]
    if not names or len(set(names)) != len(names):
        raise ValueError('Choose distinct segment names, separated by commas.')
    markers = {marker.name: marker.frame for marker in action.pose_markers}
    start, end = action.frame_range
    cuts = []
    for name in names:
        if name + ':start' not in markers or name + ':end' not in markers:
            raise ValueError(f'{name}: add action pose markers "{name}:start" and "{name}:end".')
        a, b = markers[name + ':start'], markers[name + ':end']
        if not start <= a < b <= end:
            raise ValueError(f'{name}: segment must have start < end inside the source action.')
        cuts.append((float(a), float(b)))
    cuts.sort()
    if any(right[0] < left[1] for left, right in zip(cuts, cuts[1:])):
        raise ValueError('Excluded segments overlap.')
    if end - start - sum(b - a for a, b in cuts) <= 0:
        raise ValueError('Segment removal must leave a positive-duration animation.')
    return cuts


def source_frame(frame, cuts):
    for start, end in cuts:
        if frame < start:
            break
        frame += end - start
    return frame


def transition_weight(position, blend_in, blend_out):
    weight = 0.0
    if blend_in and position < blend_in:
        weight = 1.0 - position / blend_in
    if blend_out and position > 1.0 - blend_out:
        weight = max(weight, (position - (1.0 - blend_out)) / blend_out)
    return weight * weight * (3.0 - 2.0 * weight)


def validate_variant(state, variant, rig, *, exporting=False, _source_slot=None):
    if not variant.name.strip() or export.INVALID_FILENAME_CHARS.search(variant.name):
        raise ValueError('Enter an exact, valid donor output action name.')
    if _source_slot is None:
        source_slot = slot_for(variant.source, rig)
    else:
        if (not variant.source.get(GENERATED) or not variant.source.get(RECIPE)
                or variant.source.get(export.importer.ACTION_MARKER)
                or _source_slot != _rig_slot(variant.source, rig)):
            raise ValueError('Internal stage composition requires its validated generated recipe slot.')
        source_slot = _source_slot
    start, end = variant.source.frame_range
    if end < start or (end == start and variant.kind != 'POSE'):
        raise ValueError(f'{variant.name}: source must have positive duration.')
    if variant.kind == 'SEGMENT':
        cuts_for(variant.source, variant.segments)
        if exporting:
            raise ValueError(f'{variant.name}: segment cuts are preview-only until native montage '
                             'notify/section retiming is verified. Disable Export Enabled for this variant.')
    else:
        if variant.kind == 'TRANSITION' and (
                variant.blend_in + variant.blend_out > 100 or
                variant.blend_in + variant.blend_out <= 0):
            raise ValueError('Transition blend regions must cover more than 0% and no more than 100%.')
        payload = offset_data(state, variant, rig)
        if any(rig.pose.bones[name].rotation_mode == 'AXIS_ANGLE' for name in payload['deltas']):
            raise ValueError('Convert affected axis-angle controls to Euler or quaternion animation before '
                             'generating pose variants; axis-angle branch continuity is not supported.')
        curves = curves_for(variant.source, rig, _source_slot=source_slot)
        keyed = export.keyed_pose_channels(variant.source, source_slot)
        for parent, control, _fk, props in export.ik_base_fallbacks(rig, keyed):
            mode = payload['modes'].get(parent.path_from_id('["IK_FK"]') + '\t0', 1.0)
            if mode < 1 and control.name in payload['deltas'] and props:
                raise ValueError(f'{control.name}: key its IK-base transforms before applying local pose offsets; '
                                 'the normal exporter derives these unkeyed channels from FK.')
        # Check every bake sample, not only endpoints: switches can change in the middle.
        for frame in export.bake_frames(start, end):
            require_modes(payload['modes'], mode_values(rig, curves, frame))
            for name in payload['deltas']:
                basis_at(rig.pose.bones[name], curves, frame)


def generate(state, variant, rig, *, _source_slot=None):
    validate_variant(state, variant, rig, _source_slot=_source_slot)
    original = variant.source
    original_slot = _source_slot or slot_for(original, rig)
    cuts = cuts_for(original, variant.segments) if variant.kind == 'SEGMENT' else []
    payload = offset_data(state, variant, rig) if not cuts else None
    start, end = original.frame_range
    end -= sum(b - a for a, b in cuts)
    temporary = original.copy()
    temporary.name = '__ArsenalVariant_' + variant.uid
    temporary.use_fake_user = False
    temporary[GENERATED] = True
    temporary[OUTPUT] = variant.name
    temporary[SIGNATURE] = digest([
        action_data(original, original_slot), [(marker.name, marker.frame) for marker in original.pose_markers],
        variant.kind, variant.name, variant.blend_in, variant.blend_out, cuts, payload])
    try:
        slot = temporary.slots[list(original.slots).index(original_slot)]
        bag = temporary.layers[0].strips[0].channelbag(slot)
        # Normalize snap wraps before resampling can hide the original whole-turn jump.
        export.unwrap_ik_twist_curves(temporary, slot, export.wrapped_ik_twists(rig, temporary, slot))
        source = {(curve.data_path, curve.array_index): curve for curve in bag.fcurves
                  if not curve.mute and (curve.keyframe_points or curve.sampled_points or curve.modifiers)}
        if cuts:
            samples = {(path, index): [] for path, index in source}
        else:
            samples = {}
            for name in payload['deltas']:
                bone = rig.pose.bones[name]
                rotation = {'QUATERNION': 'rotation_quaternion', 'AXIS_ANGLE': 'rotation_axis_angle'}.get(
                    bone.rotation_mode, 'rotation_euler')
                for prop in ('location', rotation, 'scale'):
                    for index in range(len(DEFAULTS[prop])):
                        samples[bone.path_from_id(prop), index] = []
        previous = {}
        for frame in export.bake_frames(start, end):
            source_time = source_frame(frame, cuts)
            if cuts:
                row = {key: curve.evaluate(source_time) for key, curve in source.items()}
            else:
                weight = 1.0 if variant.kind == 'POSE' else transition_weight(
                    min(1.0, max(0.0, (frame - start) / (end - start))),
                    variant.blend_in / 100, variant.blend_out / 100)
                row = {}
                for name, matrix in payload['deltas'].items():
                    bone = rig.pose.bones[name]
                    delta = Matrix(matrix)
                    loc, rot, scale = delta.decompose()
                    blended = Matrix.LocRotScale(loc * weight, Quaternion().slerp(rot, weight),
                                                Vector((1, 1, 1)).lerp(scale, weight))
                    result = export.compose_transform(blended, basis_at(bone, source, frame))
                    loc, rot, scale = result.decompose()
                    row.update(transform_channels(bone, loc, rot, scale, previous))
            for key, value in row.items():
                samples[key].append((frame, value))
        if cuts:
            bag.fcurves.clear()
        else:
            for curve in list(bag.fcurves):
                if (curve.data_path, curve.array_index) in samples:
                    bag.fcurves.remove(curve)
        for (path, index), points in samples.items():
            curve = bag.fcurves.new(path, index=index)
            curve.keyframe_points.add(len(points))
            curve.keyframe_points.foreach_set('co', [value for point in points for value in point])
            for point in curve.keyframe_points:
                point.interpolation = 'LINEAR'
            curve.update()
            curve.update_autoflags(rig)
        temporary.use_frame_range = True
        temporary.frame_end, temporary.frame_start = end, start
        for marker in list(temporary.pose_markers):
            temporary.pose_markers.remove(marker)
        return temporary, slot
    except BaseException:
        bpy.data.actions.remove(temporary)
        raise


def pose_transition(rig, name, sources, duration):
    """Blend the first authored poses over a verified donor duration."""
    if not math.isfinite(duration) or duration <= 0 or not math.isclose(
            duration, round(duration), rel_tol=0, abs_tol=0.01):
        raise ValueError(f'{name}: native transition duration must be a positive whole number of scene frames.')
    source, target = sources
    first, second = curves_for(source, rig), curves_for(target, rig)
    a, b = source.frame_range[0], target.frame_range[0]
    modes = mode_values(rig, first, a)
    require_modes(modes, mode_values(rig, second, b))
    names = {get_pose_bone_name(path) for path, _index in first.keys() | second.keys()
             if transform_bone(rig, path)}
    if not names:
        raise ValueError(f'{name}: reference poses must animate bone transforms.')
    if any(rig.pose.bones[bone].rotation_mode == 'AXIS_ANGLE' for bone in names):
        raise ValueError(f'{name}: convert axis-angle controls to Euler or quaternion before blending poses.')
    endpoints = {bone: (basis_at(rig.pose.bones[bone], first, a).decompose(),
                        basis_at(rig.pose.bones[bone], second, b).decompose()) for bone in names}
    result = source.copy()
    try:
        result.name = '__ArsenalTransition_' + name
        result.use_fake_user = False
        result[GENERATED], result[OUTPUT], result[RECIPE] = True, name, True
        result[SIGNATURE] = digest([reference_signature(rig, source, target), name, duration])
        slot = result.slots[list(source.slots).index(slot_for(source, rig))]
        bag = result.layers[0].strips[0].channelbag(slot)
        bag.fcurves.clear()
        samples, previous = {}, {}
        for frame in export.bake_frames(1, 1 + round(duration)):
            weight = (frame - 1) / round(duration)
            weight = weight * weight * (3 - 2 * weight)
            row = {}
            for bone_name, (left, right) in endpoints.items():
                bone = rig.pose.bones[bone_name]
                location = left[0].lerp(right[0], weight)
                rotation = left[1].slerp(right[1], weight)
                scale = left[2].lerp(right[2], weight)
                row.update(transform_channels(bone, location, rotation, scale, previous))
            row.update({(path, index): curve.evaluate(a) for (path, index), curve in first.items()
                        if transform_bone(rig, path) is None})
            for key, value in row.items():
                samples.setdefault(key, []).append((frame, value))
        for (path, index), points in samples.items():
            curve = bag.fcurves.new(path, index=index)
            curve.keyframe_points.add(len(points))
            curve.keyframe_points.foreach_set('co', [value for point in points for value in point])
            for point in curve.keyframe_points:
                point.interpolation = 'LINEAR'
            curve.update()
            curve.update_autoflags(rig)
        result.use_frame_range = True
        result.frame_end, result.frame_start = 1 + round(duration), 1
        for marker in list(result.pose_markers):
            result.pose_markers.remove(marker)
        return result, slot
    except BaseException:
        bpy.data.actions.remove(result)
        raise


def fit_stage_layout(durations, end_frame):
    """Proportionally fit authored stage durations to a whole-frame donor duration."""
    if (not durations or any(not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0
                             for value in durations)):
        raise ValueError('Stage durations must be finite and positive.')
    if (not isinstance(end_frame, (int, float)) or not math.isfinite(end_frame) or end_frame <= 0
            or not math.isclose(end_frame, round(end_frame), rel_tol=0, abs_tol=1e-5)):
        raise ValueError('Donor duration must be a positive whole number of frames.')
    total = sum(durations)
    if not math.isfinite(total):
        raise ValueError('Combined stage duration must be finite.')
    frames, boundaries, elapsed = round(end_frame), [0.0], 0.0
    for duration in durations[:-1]:
        elapsed += duration
        boundaries.append(round(elapsed * frames / total * export.BAKE_SUBSTEPS) / export.BAKE_SUBSTEPS)
    boundaries.append(float(frames))
    ranges = list(zip(boundaries, boundaries[1:]))
    if any(end <= start for start, end in ranges):
        raise ValueError('Donor duration is too short to fit every stage on the quarter-frame grid.')
    return ranges


def compose_stages(rig, name, stages, *, reference=None, layout=None, end_frame=None, hold_end_poses=None):
    """Compose temporary motion, filling unkeyed channels from the reference's first pose or rest."""
    if not stages:
        raise ValueError(f'{name}: no stage actions were supplied.')
    holds = [False] * len(stages) if hold_end_poses is None else list(hold_end_poses)
    if len(holds) != len(stages) or any(not isinstance(value, bool) for value in holds):
        raise ValueError(f'{name}: each stage needs a boolean end-pose hold setting.')
    slots = [slot_for(action, rig) for action in stages]
    duration = [float(action.frame_range[1] - action.frame_range[0]) for action in stages]
    if any(value < 0 or value == 0 and layout is None or not math.isclose(value * export.BAKE_SUBSTEPS,
                                          round(value * export.BAKE_SUBSTEPS), rel_tol=0, abs_tol=1e-5)
           for value in duration):
        raise ValueError(f'{name}: stages need positive durations on the quarter-frame sample grid.')
    if layout is None:
        if end_frame is not None:
            raise ValueError(f'{name}: an end frame requires an explicit stage layout.')
        total = sum(duration)
        ranges, elapsed = [], 0.0
        for length in duration:
            ranges.append((elapsed, elapsed + length))
            elapsed += length
    else:
        if not isinstance(layout, (tuple, list)) or len(layout) != len(stages):
            raise ValueError(f'{name}: each stage needs a timeline range.')
        if not isinstance(end_frame, (int, float)) or not math.isfinite(end_frame) or end_frame <= 0:
            raise ValueError(f'{name}: the timeline needs a positive end frame.')
        total = float(end_frame)
        ranges = []
        for index, interval in enumerate(layout):
            if (not isinstance(interval, (tuple, list)) or len(interval) != 2 or
                    any(not isinstance(value, (int, float)) or not math.isfinite(value) for value in interval)):
                raise ValueError(f'{name}: invalid stage timeline range.')
            start, end = interval
            if (not 0 <= start < end <= total or
                    any(not math.isclose(value * export.BAKE_SUBSTEPS, round(value * export.BAKE_SUBSTEPS),
                                         rel_tol=0, abs_tol=1e-5) for value in interval)):
                raise ValueError(f'{name}: stage ranges must be positive and on the quarter-frame grid.')
            if ranges and start < ranges[-1][0]:
                raise ValueError(f'{name}: stage ranges must follow timeline start order.')
            ranges.append((float(start), float(end)))
    if not math.isclose(total, round(total), rel_tol=0, abs_tol=1e-5):
        raise ValueError(f'{name}: the composed duration must be a whole number of frames.')
    source_data = [action_data(action, slot) for action, slot in zip(stages, slots)]
    reference_curves = curves_for(reference, rig) if reference else {}
    reference_values = {key: curve.evaluate(reference.frame_range[0])
                        for key, curve in reference_curves.items()}
    reference_data = action_data(reference, slot_for(reference, rig)) if reference else None
    signature = digest([name, source_data, reference_data] if layout is None else
                       [name, source_data, reference_data, ranges, total, holds])
    # Authored action ranges do not establish native montage event ownership.
    timeline = []
    for action, slot, data, (start, end) in zip(stages, slots, source_data, ranges):
        timeline.append({'action': action.name, 'slot': slot.identifier, 'action_signature': digest(data),
                         'source_frames': list(action.frame_range), 'output_frames': [1 + start, 1 + end],
                         'hold_end_pose': holds[len(timeline)]})
    with ExitStack() as copies:
        curves = []
        for action, slot in zip(stages, slots):
            curves_for(action, rig)
            temporary = action.copy()
            copies.callback(bpy.data.actions.remove, temporary)
            copied_slot = temporary.slots[list(action.slots).index(slot)]
            export.unwrap_ik_twist_curves(temporary, copied_slot, export.wrapped_ik_twists(rig, temporary, copied_slot))
            curves.append({(curve.data_path, curve.array_index): curve
                           for curve in action_slot_curves(temporary, copied_slot)
                           if not curve.mute and (curve.keyframe_points or curve.sampled_points or curve.modifiers)})
        keys = set().union(*(row.keys() for row in curves))
        keys.update(reference_curves)
        names = sorted({get_pose_bone_name(path) for path, _index in keys if transform_bone(rig, path)})
        if not names:
            raise ValueError(f'{name}: stages must animate bone transforms.')
        if any(rig.pose.bones[bone].rotation_mode == 'AXIS_ANGLE' for bone in names):
            raise ValueError(f'{name}: convert axis-angle controls to Euler or quaternion before blending stages.')
        modes = {key for key in keys if transform_bone(rig, key[0]) is None}
        defaults = {}
        for path, index in modes:
            if (path, index) in reference_values:
                defaults[path, index] = reference_values[path, index]
            elif path.endswith('["IK_FK"]'):
                defaults[path, index] = 1.0
            else:
                try:
                    value = rig.path_resolve(path)
                    defaults[path, index] = float(value if isinstance(value, (int, float)) else value[index])
                except (ValueError, KeyError, TypeError, IndexError) as error:
                    raise ValueError(f'{name}: cannot resolve unkeyed channel {path}[{index}].') from error

        def mode_at(index, key, frame):
            value = curves[index][key].evaluate(frame) if key in curves[index] else defaults[key]
            if not math.isfinite(value):
                raise ValueError(f'{name}: non-finite value in {key[0]}[{key[1]}].')
            return value

        boundaries, elapsed = [], 0
        for index in range(len(stages) - 1):
            elapsed += duration[index]
            left_frame, right_frame = stages[index].frame_range[1], stages[index + 1].frame_range[0]
            if layout is None or ranges[index + 1][0] >= ranges[index][1]:
                for key in modes:
                    if not math.isclose(mode_at(index, key, left_frame), mode_at(index + 1, key, right_frame),
                                        rel_tol=0, abs_tol=1e-6):
                        raise ValueError(f'{name}: stage join {index + 1} changes IK/FK, constraint, object '
                                         f'or custom channel {key[0]}[{key[1]}]. Key matching modes first.')
            if layout is not None:
                continue
            changed = set()
            for bone_name in names:
                bone = rig.pose.bones[bone_name]
                left = basis_at(bone, curves[index], left_frame, reference_values)
                right = basis_at(bone, curves[index + 1], right_frame, reference_values)
                if max(abs(left[i][j] - right[i][j]) for i in range(4) for j in range(4)) > 1e-4:
                    changed.add(bone_name)
            boundaries.append((elapsed, min(1.0, duration[index] / 2, duration[index + 1] / 2), changed))

        result = stages[0].copy()
        try:
            result.name = '__ArsenalRecipe_' + name
            result.use_fake_user = False
            result[GENERATED], result[OUTPUT], result[SIGNATURE] = True, name, signature
            result[RECIPE] = True
            render = bpy.context.scene.render
            provenance = {'version': 1, 'unit': 'frames',
                          'fps': render.fps / render.fps_base, 'stages': timeline}
            if reference:
                provenance['reference'] = {'action': reference.name, 'frame': float(reference.frame_range[0]),
                                           'action_signature': digest(reference_data)}
            result[TIMELINE] = json.dumps(provenance)
            result_slot = result.slots[list(stages[0].slots).index(slots[0])]
            bag = result.layers[0].strips[0].channelbag(result_slot)
            bag.fcurves.clear()
            samples, previous = {}, {}
            for frame in export.bake_frames(1, 1 + round(total)):
                offset, index = frame - 1, 0
                if layout is None:
                    while index < len(duration) - 1 and offset >= duration[index] - 1e-7:
                        offset -= duration[index]
                        index += 1
                    source_frame = min(float(stages[index].frame_range[1]),
                                       float(stages[index].frame_range[0]) + offset)
                else:
                    # A later clip takes over permanently, including when its span
                    # is contained by an earlier clip.
                    active = [i for i, (start, _end) in enumerate(ranges) if start <= offset] or [0]
                    blends = []
                    for position, current in enumerate(active):
                        start, end = ranges[current]
                        fraction = max(0.0, min(1.0, (offset - start) / (end - start)))
                        current_frame = float(stages[current].frame_range[0]) + fraction * duration[current]
                        if position:
                            previous_index, previous_frame, _weight = blends[-1]
                            overlap_end = min(ranges[previous_index][1], end)
                            if offset <= overlap_end and any(
                                    not math.isclose(mode_at(previous_index, key, previous_frame),
                                                     mode_at(current, key, current_frame),
                                                     rel_tol=0, abs_tol=1e-6) for key in modes):
                                raise ValueError(f'{name}: overlapping stages change a mode during the blend.')
                            overlap = overlap_end - start
                            weight = min(1.0, max(0.0, (offset - start) / overlap)) if overlap > 0 else 1.0
                        else:
                            weight = 1.0
                        blends.append((current, current_frame, weight * weight * (3 - 2 * weight)))
                    current = active[-1]
                    following = current + 1
                    if (following < len(stages) and not holds[current]
                            and ranges[current][1] < offset < ranges[following][0]):
                        weight = ((offset - ranges[current][1]) /
                                  (ranges[following][0] - ranges[current][1]))
                        blends.append((following, float(stages[following].frame_range[0]),
                                       weight * weight * (3 - 2 * weight)))
                    index, source_frame, _weight = blends[-1]
                row = {}
                for bone_name in names:
                    bone = rig.pose.bones[bone_name]
                    if layout is None:
                        transform = basis_at(bone, curves[index], source_frame, reference_values).decompose()
                    else:
                        first, first_frame, _weight = blends[0]
                        transform = basis_at(bone, curves[first], first_frame, reference_values).decompose()
                        for other, other_frame, weight in blends[1:]:
                            right = basis_at(bone, curves[other], other_frame, reference_values).decompose()
                            transform = (transform[0].lerp(right[0], weight), transform[1].slerp(right[1], weight),
                                         transform[2].lerp(right[2], weight))
                    for join, (boundary, half_width, changed) in enumerate(boundaries):
                        if bone_name not in changed or abs(frame - 1 - boundary) >= half_width:
                            continue
                        left_frame = stages[join].frame_range[1] + min(0, frame - 1 - boundary)
                        right_frame = stages[join + 1].frame_range[0] + max(0, frame - 1 - boundary)
                        if any(not math.isclose(mode_at(join, key, left_frame),
                                                mode_at(join + 1, key, right_frame),
                                                rel_tol=0, abs_tol=1e-6) for key in modes):
                            raise ValueError(f'{name}: stage join {join + 1} changes a mode inside the blend window. '
                                             'Key matching modes throughout the join.')
                        a = basis_at(bone, curves[join], left_frame, reference_values).decompose()
                        b = basis_at(bone, curves[join + 1], right_frame, reference_values).decompose()
                        weight = (frame - 1 - boundary + half_width) / (2 * half_width)
                        weight = weight * weight * (3 - 2 * weight)
                        transform = (a[0].lerp(b[0], weight), a[1].slerp(b[1], weight), a[2].lerp(b[2], weight))
                        break
                    row.update(transform_channels(bone, *transform, previous))
                row.update({key: mode_at(index, key, source_frame) for key in modes})
                for key, value in row.items():
                    samples.setdefault(key, []).append((frame, value))
            for (path, index), points in samples.items():
                curve = bag.fcurves.new(path, index=index)
                curve.keyframe_points.add(len(points))
                curve.keyframe_points.foreach_set('co', [value for point in points for value in point])
                for point in curve.keyframe_points:
                    point.interpolation = 'LINEAR'
                curve.update()
                curve.update_autoflags(rig)
            result.use_frame_range = True
            result.frame_end, result.frame_start = 1 + round(total), 1
            for marker in list(result.pose_markers):
                result.pose_markers.remove(marker)
            return result, result_slot
        except BaseException:
            bpy.data.actions.remove(result)
            raise


def enabled_variants(scene, rig):
    state = getattr(scene, 'arsenal_variants', None)
    if state is None or not state.enabled:
        return []
    result = [variant for variant in state.variants if variant.export_enabled]
    names = set()
    authored = {action.name.casefold(): action for action in export.exportable_actions(rig)}
    for variant in result:
        validate_variant(state, variant, rig, exporting=True)
        name = variant.name.casefold()
        if name in names:
            raise ValueError(f'Multiple variants target "{variant.name}".')
        names.add(name)
        if name in authored and not variant.replace_authored:
            raise ValueError(f'{variant.name}: an authored action exists. Explicitly enable '
                             'Use Generated on Export to substitute it; the authored action is retained.')
    return result


@dataclass(frozen=True)
class PlannedVariant:
    definition: 'ARSENAL_AnimationVariant'

    @property
    def name(self):
        return self.definition.name


def planned_actions(scene, rig):
    variants = enabled_variants(scene, rig)
    replaced = {variant.name.casefold() for variant in variants}
    return [action for action in export.exportable_actions(rig) if action.name.casefold() not in replaced] + [
        PlannedVariant(variant) for variant in variants]


@contextmanager
def resolved_plans(scene, rig, plans, *, exporting=True):
    from . import animation_families
    generated = []
    resolved = []
    animation = rig.animation_data
    previous_action = animation.action if animation else None
    previous_slot = animation.action_slot if animation else None
    try:
        for action, slot, outputs in plans:
            if isinstance(action, PlannedVariant):
                action, slot = generate(scene.arsenal_variants, action.definition, rig)
                generated.append(action)
            elif isinstance(action, animation_families.PlannedStages):
                try:
                    action, slot = compose_stages(
                        rig, action.name, action.sources, reference=action.reference,
                        **animation_families.recipe_timing(scene, action, exporting=exporting))
                except ValueError as error:
                    raise export.RecipeSkipped(str(error)) from error
                generated.append(action)
            elif isinstance(action, animation_families.PlannedTransition):
                fps = scene.render.fps / scene.render.fps_base
                durations = [export.fbx_take_duration(donor) * fps
                             for _kind, donor, target in outputs if target is not None]
                if not durations or any(not math.isclose(duration, durations[0], rel_tol=0, abs_tol=0.01)
                                        for duration in durations[1:]):
                    raise export.RecipeSkipped(f'{action.name}: player and weapon donor transition timing differs.')
                try:
                    action, slot = pose_transition(rig, action.name, action.sources, durations[0])
                except ValueError as error:
                    raise export.RecipeSkipped(str(error)) from error
                generated.append(action)
            elif isinstance(action, animation_families.PlannedPose):
                recipe = action
                source_slot = None
                if recipe.stage_count:
                    base, aim = recipe.sources[-2:]
                    try:
                        source, source_slot = compose_stages(
                            rig, recipe.name, recipe.sources[:recipe.stage_count], reference=base,
                            **animation_families.recipe_timing(scene, recipe, exporting=exporting))
                    except ValueError as error:
                        raise export.RecipeSkipped(str(error)) from error
                    generated.append(source)
                else:
                    source, base, aim = recipe.sources
                offset = SimpleNamespace(source=base, target=aim, data='', signature='')
                try:
                    compute_offset(rig, offset)
                    variant = SimpleNamespace(name=recipe.name, source=source, uid='auto',
                                              kind='TRANSITION' if recipe.blend_in or recipe.blend_out else 'POSE',
                                              offset_name='auto', segments='',
                                              blend_in=recipe.blend_in, blend_out=recipe.blend_out)
                    action, slot = generate(SimpleNamespace(offsets={'auto': offset}), variant, rig,
                                            _source_slot=source_slot)
                except ValueError as error:
                    raise export.RecipeSkipped(str(error)) from error
                action[RECIPE] = True
                generated.append(action)
            elif isinstance(action, animation_families.PlannedAssignment):
                action = action.source
            resolved.append((action, slot, outputs))
        yield resolved
    finally:
        if rig.animation_data and rig.animation_data.action in generated:
            rig.animation_data.action = previous_action
            if previous_action:
                rig.animation_data.action_slot = previous_slot
        for action in generated:
            bpy.data.actions.remove(action)


def family_name(name):
    tokens = re.findall(r'[A-Z]?[a-z]+|[A-Z]+(?=[A-Z]|$)|\d+', name.replace('_', ' '))
    text = ''.join(tokens).casefold()
    for label, prefix in (('Empty Click', 'emptyclick'), ('Fire Mode', 'firetype'),
                          ('Reload', 'reload'), ('Shoot', 'shoot'), ('Idle', 'idle'),
                          ('Equip', 'equip'), ('Unequip', 'unequip')):
        if text.startswith(prefix):
            return label
    return re.split(r'[_-]', name)[0]


def compare_actions(rig, source, target, sample_count=17):
    if sample_count < 5:
        raise ValueError('Relationship analysis requires at least five samples.')
    a, b = curves_for(source, rig), curves_for(target, rig)
    names = sorted({get_pose_bone_name(path) for path, _index in a.keys() | b.keys()
                    if transform_bone(rig, path)})
    metrics = {'samples': sample_count, 'source_duration': float(source.frame_range[1] - source.frame_range[0]),
               'target_duration': float(target.frame_range[1] - target.frame_range[0]),
               'source_curves': len(a), 'target_curves': len(b),
               'matching_curves': len(a.keys() & b.keys()),
               'source_only_curves': len(a.keys() - b.keys()), 'target_only_curves': len(b.keys() - a.keys())}
    residuals, direct = [], []
    baseline = {}
    for index in range(sample_count):
        fraction = index / (sample_count - 1)
        ta = source.frame_range[0] + fraction * metrics['source_duration']
        tb = target.frame_range[0] + fraction * metrics['target_duration']
        require_modes(mode_values(rig, a, ta), mode_values(rig, b, tb))
        residual, difference = [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]
        for name in names:
            bone = rig.pose.bones[name]
            left, right = basis_at(bone, a, ta), basis_at(bone, b, tb)
            delta = right @ left.inverted()
            if index == 0:
                baseline[name] = delta.copy()
            for matrix, output in ((delta @ baseline[name].inverted(), residual), (delta, difference)):
                loc, rot, scale = matrix.decompose()
                values_ = (loc.length, math.degrees(min(rot.angle, math.tau - rot.angle)),
                           max(abs(value - 1) for value in scale))
                for axis, value in enumerate(values_):
                    output[axis] = max(output[axis], value)
        residuals.append(residual)
        direct.append(difference)
    maxima = [max(row[axis] for row in residuals) for axis in range(3)]
    metrics['delta_residual'] = maxima
    metrics['endpoint_residual'] = residuals[-1]
    middle = [row for index, row in enumerate(direct) if 0.2 <= index / (sample_count - 1) <= 0.8]
    metrics['middle_difference'] = [max(row[axis] for row in middle) for axis in range(3)]
    same_length = math.isclose(metrics['source_duration'], metrics['target_duration'], abs_tol=0.01)
    close = lambda row: row[0] <= 0.01 and row[1] <= 0.1 and row[2] <= 0.001
    kind = 'POSE' if same_length and close(maxima) else (
        'TRANSITION' if same_length and close(metrics['middle_difference']) and close(residuals[-1])
        and not close(direct[0]) else '')
    return kind, metrics


def clear_previews(scene):
    state = scene.arsenal_variants
    rig = state.preview_rig
    actions = [item.action for item in state.previews if item.action and item.action.get(GENERATED)]
    saved = json.loads(state.previous_state) if state.previous_state else None
    if rig and rig.animation_data and saved:
        rig.animation_data.use_nla = saved['nla']
        scene.frame_start, scene.frame_end = saved['range']
        if 'fps' in saved:
            scene.render.fps, scene.render.fps_base = saved['fps']
    if rig and rig.animation_data and rig.animation_data.action in actions:
        rig.animation_data.action = state.previous_action
        if state.previous_action and state.previous_slot < len(state.previous_action.slots):
            rig.animation_data.action_slot = state.previous_action.slots[state.previous_slot]
        if saved:
            scene.frame_set(saved['frame'][0], subframe=saved['frame'][1])
            for name, prop, value in saved['channels']:
                setattr(rig.pose.bones[name], prop, value)
            for name, key, value in saved['properties']:
                rig.pose.bones[name][key] = value
            rig.update_tag()
    state.previews.clear()
    state.preview_rig = None
    state.previous_action = None
    state.previous_state = ''
    for action in actions:
        if action.users:
            print(f'[Arsenal variants] Retaining externally used preview "{action.name}"; '
                  'it remains excluded from normal export.')
        else:
            bpy.data.actions.remove(action)


@persistent
def clear_saved_previews(_unused):
    for scene in bpy.data.scenes:
        if hasattr(scene, 'arsenal_variants'):
            clear_previews(scene)


def register_handlers():
    if clear_saved_previews not in bpy.app.handlers.save_pre:
        bpy.app.handlers.save_pre.append(clear_saved_previews)


def unregister_handlers():
    clear_saved_previews(None)
    if clear_saved_previews in bpy.app.handlers.save_pre:
        bpy.app.handlers.save_pre.remove(clear_saved_previews)


class ARSENAL_PoseOffset(bpy.types.PropertyGroup):
    source: bpy.props.PointerProperty(name='From Pose', type=bpy.types.Action)
    target: bpy.props.PointerProperty(name='To Pose', type=bpy.types.Action)
    data: bpy.props.StringProperty()
    signature: bpy.props.StringProperty()


class ARSENAL_AnimationVariant(bpy.types.PropertyGroup):
    uid: bpy.props.StringProperty()
    family: bpy.props.StringProperty(name='Family')
    source: bpy.props.PointerProperty(name='Source Action', type=bpy.types.Action)
    kind: bpy.props.EnumProperty(name='Rule', items=KINDS)
    offset_name: bpy.props.StringProperty(name='Pose Offset')
    export_enabled: bpy.props.BoolProperty(
        name='Export Enabled', default=False,
        description='Enable only after checking donor duration and preview. Source duration is retained; '
                    'native notify/section retiming is not provided')
    replace_authored: bpy.props.BoolProperty(
        name='Use Generated on Export', description='Explicitly substitute the generated export, keeping the authored action')
    blend_in: bpy.props.FloatProperty(name='Blend In %', default=10, min=0, max=100)
    blend_out: bpy.props.FloatProperty(name='Blend Out %', default=10, min=0, max=100)
    segments: bpy.props.StringProperty(name='Exclude Segments', description='Comma-separated names with :start/:end action pose markers')


class ARSENAL_VariantRow(bpy.types.PropertyGroup):
    family: bpy.props.StringProperty()
    uid: bpy.props.StringProperty()
    action: bpy.props.PointerProperty(type=bpy.types.Action)
    source: bpy.props.PointerProperty(type=bpy.types.Action)
    kind: bpy.props.StringProperty()
    details: bpy.props.StringProperty()


class ARSENAL_VariantPreview(bpy.types.PropertyGroup):
    uid: bpy.props.StringProperty()
    action: bpy.props.PointerProperty(type=bpy.types.Action)


class ARSENAL_VariantState(bpy.types.PropertyGroup):
    enabled: bpy.props.BoolProperty(name='Enable Variant Exports', default=False)
    variants: bpy.props.CollectionProperty(type=ARSENAL_AnimationVariant)
    offsets: bpy.props.CollectionProperty(type=ARSENAL_PoseOffset)
    rows: bpy.props.CollectionProperty(type=ARSENAL_VariantRow)
    active_row: bpy.props.IntProperty()
    active_offset: bpy.props.IntProperty()
    previews: bpy.props.CollectionProperty(type=ARSENAL_VariantPreview)
    preview_rig: bpy.props.PointerProperty(type=bpy.types.Object)
    previous_action: bpy.props.PointerProperty(type=bpy.types.Action)
    previous_slot: bpy.props.IntProperty()
    previous_state: bpy.props.StringProperty()
    summary: bpy.props.StringProperty(default='Refresh families or run the read-only relationship detector.')


CLASSES = (ARSENAL_PoseOffset, ARSENAL_AnimationVariant, ARSENAL_VariantRow,
           ARSENAL_VariantPreview, ARSENAL_VariantState)
