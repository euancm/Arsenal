"""Animation family editor and disposable generation previews."""

import json
import hashlib
import math
import time
import uuid
from dataclasses import replace
from types import SimpleNamespace

import bpy

from . import animation_variants as variants
from . import animation_families as families
from . import export_animation as export
from . import recipe_timeline_ui
from . import recipe_sidebar
from . import animation_cache


_recipe_previews = {}


def _recipe_preview_key(data, digest):
    stages = [(stage['key'], stage.get('action', ''), stage.get('override', False),
               float(stage['start']), float(stage['end']), stage.get('hold_end_pose', False))
              for stage in sorted(data['stages'], key=lambda stage: stage['start'])]
    return json.dumps([data['end'], data['fps'], stages, digest], sort_keys=True)


def _recipe_source_fingerprint(scene, timeline):
    keys = families.recipe_source_keys(scene, timeline)
    sources = []
    for key in keys:
        slot = scene.arsenal_families.slots.get(key)
        action = slot.action if slot else None
        sources.append([key, [animation_cache.action_data(action, part) for part in action.slots]
                        if action else None])
    for index, stage in enumerate(timeline.stages):
        if getattr(stage, 'use_action', False):
            action = stage.action
            sources.append([f'clip:{index}', action.name if action else None,
                            [animation_cache.action_data(action, part) for part in action.slots] if action else None])
    return hashlib.sha256(json.dumps(sources, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _build_recipe_preview(scene, rig, recipe_name, data=None):
    settings = scene.stalker2_animation_importer
    pairs, *_unused = export.importer._scan_library(
        bpy.path.abspath(settings.animation_root), settings.weapon_name.strip())
    recipes, _consumed = families.stage_recipes(
        scene, [pair for pair in pairs if pair[0] == recipe_name], set())
    recipe = next((item for item in recipes if item.name == recipe_name), None)
    if recipe is None or recipe.timeline is None:
        raise ValueError('Recipe inputs are missing; refresh the action mapping.')
    if data is not None:
        ordered = sorted(data['stages'], key=lambda stage: stage['start'])
        stages = [SimpleNamespace(slot_key=stage['key'], start=stage['start'], end=stage['end'],
                                  use_action=stage.get('override', False),
                                  hold_end_pose=stage.get('hold_end_pose', False),
                                  action=bpy.data.actions.get(stage.get('action', '')))
                  for stage in ordered]
        timeline = SimpleNamespace(stages=stages, fps=data['fps'], end_frame=data['end'],
                                   customized=getattr(recipe.timeline, 'customized', False))
        sources = tuple(families.stage_action(scene, stage) for stage in stages)
        if isinstance(recipe, families.PlannedPose):
            sources += recipe.sources[-2:]
        recipe = replace(recipe, timeline=timeline, sources=sources,
                         **({'stage_count': len(stages)} if isinstance(recipe, families.PlannedPose) else {}))
    rate = recipe.timeline.fps
    if rate <= 0:
        raise ValueError('Recipe frame rate must be positive.')
    saved_rate = scene.render.fps, scene.render.fps_base
    try:
        scene.render.fps = max(1, round(rate))
        scene.render.fps_base = scene.render.fps / rate
        with variants.resolved_plans(scene, rig, [(recipe, None, [])], exporting=False) as resolved:
            source, source_slot, _outputs = resolved[0]
            action = source.copy()
            slot = action.slots[list(source.slots).index(source_slot)]
    finally:
        scene.render.fps, scene.render.fps_base = saved_rate
    action.name = '__ArsenalPreview_' + recipe_name
    return action, slot


class _LiveRecipePreview:
    def __init__(self, scene, rig, name, previous=None):
        self.scene, self.rig, self.name, self.previous = scene, rig, name, previous
        rig.animation_data_create()
        animation = rig.animation_data
        self.original_action, self.original_slot = animation.action, animation.action_slot
        self.original_nla = animation.use_nla
        self.original_range = scene.frame_start, scene.frame_end
        self.original_rate = scene.render.fps, scene.render.fps_base
        self.original_frame = scene.frame_current, scene.frame_subframe
        self.original_channels = [(bone.name, prop, tuple(getattr(bone, prop))) for bone in rig.pose.bones
                                  for prop, _rest in export.POSE_CHANNEL_RESTS]
        self.original_properties = [(bone.name, key, value) for bone in rig.pose.bones for key, value in bone.items()
                                    if isinstance(value, (int, float, bool, str))]
        self.action = None
        self.data = None
        self.status = 'Preview pending'
        self.key = None
        self.failed_key = None
        self.due = 0.0
        self._timer = self._tick
        self.closed = False

    def request(self, data=None):
        self.data = data
        self.due = time.monotonic() + 0.25
        self.failed_key = None
        self.status = 'Preview pending'
        if not bpy.app.timers.is_registered(self._timer):
            bpy.app.timers.register(self._timer, first_interval=0.25)

    def pause(self):
        if bpy.app.timers.is_registered(self._timer):
            bpy.app.timers.unregister(self._timer)

    def _remove_action(self):
        action, self.action = self.action, None
        try:
            if action and action.users == 0:
                bpy.data.actions.remove(action)
        except ReferenceError:
            pass

    def _invalidate(self, message):
        if self.rig.animation_data.action == self.action:
            self.rig.animation_data.action = None
        elif self.action is None and self.previous and self.rig.animation_data.action == self.previous.action:
            self.rig.animation_data.action = None
        self._remove_action()
        self.key = None
        for name, prop, value in self.original_channels:
            bone = self.rig.pose.bones.get(name)
            if bone:
                setattr(bone, prop, value)
        self.rig.update_tag()
        self.status = message

    def _tick(self):
        if self.closed:
            return None
        previous_status = self.status
        try:
            timeline = self.scene.arsenal_families.timelines.get(self.name)
            if timeline is None:
                self._invalidate('Preview unavailable: recipe was removed.')
                return 0.5
            data = self.data if self.data is not None else recipe_timeline_ui.snapshot(timeline)
            problem = recipe_timeline_ui.validate(data)
            if problem:
                self.key = None
                self._invalidate('Preview unavailable: ' + problem)
                return 0.5
            digest = _recipe_source_fingerprint(self.scene, timeline)
            key = _recipe_preview_key(data, digest)
            if time.monotonic() < self.due:
                return max(0.05, self.due - time.monotonic())
            if key == self.failed_key:
                return 0.5
            if key != self.key:
                current = self.scene.frame_current, self.scene.frame_subframe
                try:
                    action, slot = _build_recipe_preview(self.scene, self.rig, self.name, data)
                finally:
                    self.scene.frame_set(current[0], subframe=current[1])
                self.rig.animation_data.action = action
                self.rig.animation_data.action_slot = slot
                self._remove_action()
                self.action = action
                self.rig.animation_data.use_nla = False
                self.scene.render.fps = max(1, round(data['fps']))
                self.scene.render.fps_base = self.scene.render.fps / data['fps']
                self.scene.frame_start, self.scene.frame_end = 1, data['end'] + 1
                export.rest_unkeyed_channels(self.rig, action, slot)
                self.scene.frame_set(current[0], subframe=current[1])
                self.key, self.failed_key = key, None
            self.status = 'Live preview'
        except ReferenceError:
            self.closed = True
            for key, session in list(_recipe_previews.items()):
                if session is self:
                    del _recipe_previews[key]
            return None
        except (ValueError, RuntimeError, OSError, KeyError, TypeError) as error:
            self.failed_key = locals().get('key')
            self._invalidate('Preview unavailable: ' + str(error))
        finally:
            if self.status != previous_status:
                for window in bpy.context.window_manager.windows:
                    for area in window.screen.areas:
                        if area.type == 'VIEW_3D':
                            area.tag_redraw()
        return 0.5

    def close(self, *, restore=True):
        self.closed = True
        self.pause()
        try:
            if restore:
                animation = self.rig.animation_data
                animation.action = self.original_action
                if self.original_action and self.original_slot:
                    animation.action_slot = self.original_slot
                animation.use_nla = self.original_nla
                self.scene.frame_start, self.scene.frame_end = self.original_range
                self.scene.render.fps, self.scene.render.fps_base = self.original_rate
                self.scene.frame_set(self.original_frame[0], subframe=self.original_frame[1])
                for name, prop, value in self.original_channels:
                    bone = self.rig.pose.bones.get(name)
                    if bone:
                        setattr(bone, prop, value)
                for name, key, value in self.original_properties:
                    bone = self.rig.pose.bones.get(name)
                    if bone:
                        bone[key] = value
                self.rig.update_tag()
        except (ReferenceError, AttributeError, RuntimeError):
            pass
        self._remove_action()


def begin_recipe_live_preview(scene, recipe_name, data):
    previous = _recipe_previews.get(scene.as_pointer())
    rig, _backup = export.find_export_rig(bpy.context)
    if rig is None:
        raise ValueError('Select the generated weapon rig for live preview.')
    if previous and previous.rig != rig:
        raise ValueError('Clear the previous rig preview before previewing a different rig.')
    if previous:
        previous.pause()
    session = _LiveRecipePreview(scene, rig, recipe_name, previous)
    _recipe_previews[scene.as_pointer()] = session
    session.request(data)
    return session


def finish_recipe_live_preview(session, *, commit):
    if session is None:
        return
    try:
        key = session.scene.as_pointer()
    except ReferenceError:
        session.close()
        return
    previous = session.previous
    if not commit:
        session.close()
        if previous:
            _recipe_previews[key] = previous
            previous.request(previous.data)
        else:
            _recipe_previews.pop(key, None)
        return
    if previous:
        if session.action is None and session.rig.animation_data.action == previous.action:
            session.action, previous.action = previous.action, None
        for attr in ('original_action', 'original_slot', 'original_nla', 'original_range', 'original_rate',
                     'original_frame', 'original_channels', 'original_properties'):
            setattr(session, attr, getattr(previous, attr))
        previous.close(restore=False)
        session.previous = None
    session.request()


def recipe_timing_changed(scene, recipe_name):
    """Debounce refresh of an already active preview after RNA timing edits."""
    session = _recipe_previews.get(scene.as_pointer())
    if session and session.name == recipe_name:
        session.request()


def clear_recipe_live_preview(scene):
    session = _recipe_previews.pop(scene.as_pointer(), None)
    while session:
        previous = session.previous
        session.close()
        session = previous


def recipe_preview_status(scene, recipe_name):
    session = _recipe_previews.get(scene.as_pointer())
    return session.status if session and session.name == recipe_name else ''


@bpy.app.handlers.persistent
def _clear_live_previews_on_save(_unused):
    for session in list(_recipe_previews.values()):
        clear_recipe_live_preview(session.scene)


def selected(state):
    if 0 <= state.active_row < len(state.rows):
        row = state.rows[state.active_row]
        return next((item for item in state.variants if item.uid == row.uid), None)
    return None


def refresh(scene, rig, *, analyze=False):
    state = scene.arsenal_variants
    state.rows.clear()
    families = {}
    for action in export.exportable_actions(rig):
        families.setdefault(variants.family_name(action.name), []).append(action)
    for item in state.variants:
        families.setdefault(item.family or variants.family_name(item.name), [])
    for family, actions in sorted(families.items()):
        header = state.rows.add()
        header.name, header.kind = family, 'HEADER'
        base = min(actions, key=lambda action: (len(action.name), action.name.casefold())) if actions else None
        for action in actions:
            row = state.rows.add()
            row.name, row.action, row.kind, row.family = action.name, action, 'AUTHORED', family
            if analyze and base and action != base:
                row.source = base
                try:
                    row.kind, metrics = variants.compare_actions(rig, base, action)
                    row.kind = row.kind or 'REVIEW'
                    row.details = json.dumps(metrics, sort_keys=True)
                except ValueError as error:
                    row.kind, row.details = 'REVIEW', json.dumps({'error': str(error)})
                print(f'[Arsenal variants] {base.name} -> {action.name}: {row.kind}: {row.details}')
        for item in state.variants:
            if (item.family or variants.family_name(item.name)) == family:
                row = state.rows.add()
                row.name, row.uid, row.kind, row.family = item.name, item.uid, 'DEFINED', family
    state.active_row = min(state.active_row, max(0, len(state.rows) - 1))
    state.summary = (f'{len(families)} families, {sum(len(items) for items in families.values())} authored actions, '
                     f'{len(state.variants)} definitions. '
                     + ('Detector uses 17 normalized-time control-space samples; review suggestions.'
                        if analyze else 'Names group the list, not proof of shared motion.'))


class ARSENAL_OT_VariantFamilies(bpy.types.Operator):
    bl_idname = 'anim.arsenal_variant_families'
    bl_label = 'Run Relationship Detector'
    bl_description = 'Read-only comparison of durations, curves, local control trajectories and endpoints; never changes actions'
    analyze: bpy.props.BoolProperty(default=True)

    def execute(self, context):
        rig, _backup = export.find_export_rig(context)
        if rig is None:
            self.report({'ERROR'}, 'Select the generated weapon rig.')
            return {'CANCELLED'}
        refresh(context.scene, rig, analyze=self.analyze)
        return {'FINISHED'}


class ARSENAL_OT_VariantEdit(bpy.types.Operator):
    bl_idname = 'anim.arsenal_variant_edit'
    bl_label = 'New Variant'
    bl_description = 'Create or remove a non-destructive variant definition; suggestions start with export disabled'
    bl_options = {'REGISTER', 'UNDO'}
    operation: bpy.props.EnumProperty(items=(
        ('ADD', 'Add', ''), ('REMOVE', 'Remove Definition', ''), ('SUGGEST', 'Use Suggestion', '')))

    def execute(self, context):
        state = context.scene.arsenal_variants
        rig, _backup = export.find_export_rig(context)
        if rig is None:
            self.report({'ERROR'}, 'Select the generated weapon rig.')
            return {'CANCELLED'}
        item = selected(state)
        if self.operation == 'REMOVE':
            if item is None:
                self.report({'ERROR'}, 'Select a variant definition.')
                return {'CANCELLED'}
            variants.clear_previews(context.scene)
            state.variants.remove(list(state.variants).index(item))
            refresh(context.scene, rig)
            return {'FINISHED'}
        row = state.rows[state.active_row] if state.rows else None
        source = row.action if row and row.action else (
            rig.animation_data.action if rig.animation_data else None)
        if source is None or source.get(variants.GENERATED):
            self.report({'ERROR'}, 'Select an authored action or family entry first.')
            return {'CANCELLED'}
        offset = None
        if self.operation == 'SUGGEST':
            if row.kind not in {'POSE', 'TRANSITION'} or row.source is None:
                self.report({'ERROR'}, 'Select a measured pose/transition suggestion.')
                return {'CANCELLED'}
            offset = state.offsets.add()
            offset.name = unique_offset_name(state, row.source.name + ' -> ' + row.action.name)
            offset.source, offset.target = row.source, row.action
            try:
                variants.compute_offset(rig, offset)
            except ValueError as error:
                state.offsets.remove(len(state.offsets) - 1)
                self.report({'ERROR'}, str(error))
                return {'CANCELLED'}
            source = row.source
        item = state.variants.add()
        item.uid = uuid.uuid4().hex
        item.name = row.action.name if row and row.action else source.name + '_variant'
        item.family, item.source = variants.family_name(item.name), source
        if offset:
            item.kind, item.offset_name = row.kind, offset.name
        refresh(context.scene, rig)
        state.active_row = next(index for index, row in enumerate(state.rows) if row.uid == item.uid)
        return {'FINISHED'}


def unique_offset_name(state, name):
    existing = {item.name for item in state.offsets if item.name}
    original, index = name, 1
    while name in existing:
        index += 1
        name = f'{original} {index}'
    return name


class ARSENAL_OT_PoseOffset(bpy.types.Operator):
    bl_idname = 'anim.arsenal_pose_offset'
    bl_label = 'Compute Pose Offset'
    bl_description = 'Compute reusable local transform deltas from the first frames of two authored reference actions'
    bl_options = {'REGISTER', 'UNDO'}
    operation: bpy.props.EnumProperty(items=(
        ('COMPUTE', 'Compute', ''), ('ADD', 'Add', ''), ('REMOVE', 'Remove', '')))

    def execute(self, context):
        state = context.scene.arsenal_variants
        if self.operation == 'ADD':
            offset = state.offsets.add()
            offset.name = unique_offset_name(state, 'Pose Offset')
            state.active_offset = len(state.offsets) - 1
            return {'FINISHED'}
        if self.operation == 'REMOVE':
            if not 0 <= state.active_offset < len(state.offsets):
                self.report({'ERROR'}, 'Select a pose-offset entry.')
                return {'CANCELLED'}
            offset = state.offsets[state.active_offset]
            if any(item.offset_name == offset.name for item in state.variants):
                self.report({'ERROR'}, 'This offset is used by a variant; reassign or remove that definition first.')
                return {'CANCELLED'}
            state.offsets.remove(state.active_offset)
            state.active_offset = max(0, state.active_offset - 1)
            return {'FINISHED'}
        rig, _backup = export.find_export_rig(context)
        if rig is None or not 0 <= state.active_offset < len(state.offsets):
            self.report({'ERROR'}, 'Select a rig and pose-offset entry.')
            return {'CANCELLED'}
        try:
            variants.compute_offset(rig, state.offsets[state.active_offset])
        except ValueError as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        self.report({'INFO'}, 'Computed reusable first-frame control-local pose delta.')
        return {'FINISHED'}


class ARSENAL_OT_VariantPreview(bpy.types.Operator):
    bl_idname = 'anim.arsenal_variant_preview'
    bl_label = 'Regenerate Single Variant'
    bl_description = 'Build temporary previews; originals stay untouched. Clear or save to remove previews'
    operation: bpy.props.EnumProperty(items=(
        ('SINGLE', 'Regenerate Single Variant', ''), ('ALL', 'Generate & Preview All', ''),
        ('CLEAR', 'Clear Previews', '')))
    recipe_name: bpy.props.StringProperty()

    def execute(self, context):
        scene, state = context.scene, context.scene.arsenal_variants
        clear_recipe_live_preview(scene)
        if self.operation == 'CLEAR':
            variants.clear_previews(scene)
            return {'FINISHED'}
        rig, _backup = export.find_export_rig(context)
        if self.recipe_name:
            choices = [self.recipe_name]
        else:
            choices = list(state.variants) if self.operation == 'ALL' else [selected(state)]
        if rig is None or not choices or any(item is None for item in choices):
            self.report({'ERROR'}, 'Select the rig and a variant definition.')
            return {'CANCELLED'}
        generated = []
        try:
            for item in choices:
                if self.recipe_name:
                    settings = scene.stalker2_animation_importer
                    pairs, *_unused = export.importer._scan_library(
                        bpy.path.abspath(settings.animation_root), settings.weapon_name.strip())
                    recipes, _consumed = families.stage_recipes(scene, pairs, set())
                    recipe = next((recipe for recipe in recipes if recipe.name == self.recipe_name), None)
                    if recipe is None:
                        raise ValueError('Recipe inputs are missing or no longer mapped.')
                    timeline = recipe.timeline
                    if timeline is None:
                        raise ValueError('Refresh Mapping to initialize the recipe timeline.')
                    saved_rate = scene.render.fps, scene.render.fps_base
                    try:
                        scene.render.fps = round(timeline.fps)
                        scene.render.fps_base = scene.render.fps / timeline.fps
                        with variants.resolved_plans(scene, rig, [(recipe, None, [])], exporting=False) as resolved:
                            source, source_slot, _outputs = resolved[0]
                            action = source.copy()
                            slot = action.slots[list(source.slots).index(source_slot)]
                    finally:
                        scene.render.fps, scene.render.fps_base = saved_rate
                    name, uid = recipe.name, 'recipe:' + recipe.name
                else:
                    action, slot = variants.generate(state, item, rig)
                    name, uid = item.name, item.uid
                action.name = '__ArsenalPreview_' + name
                generated.append((uid, action, slot))
        except (ValueError, RuntimeError) as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        finally:
            if len(generated) != len(choices):
                for _uid, action, _slot in generated:
                    bpy.data.actions.remove(action)
        variants.clear_previews(scene)
        rig.animation_data_create()
        state.preview_rig, state.previous_action = rig, rig.animation_data.action
        state.previous_slot = (list(state.previous_action.slots).index(rig.animation_data.action_slot)
                               if state.previous_action and rig.animation_data.action_slot else 0)
        state.previous_state = json.dumps({
            'nla': rig.animation_data.use_nla, 'range': [scene.frame_start, scene.frame_end],
            'fps': [scene.render.fps, scene.render.fps_base],
            'frame': [scene.frame_current, scene.frame_subframe],
            'channels': [(bone.name, prop, tuple(getattr(bone, prop))) for bone in rig.pose.bones
                         for prop, _rest in export.POSE_CHANNEL_RESTS],
            'properties': [(bone.name, key, value) for bone in rig.pose.bones for key, value in bone.items()
                           if isinstance(value, (int, float, bool, str))],
        })
        for uid, action, _slot in generated:
            preview = state.previews.add()
            preview.uid, preview.action = uid, action
        rig.animation_data.action, rig.animation_data.action_slot = generated[0][1:]
        if self.recipe_name:
            scene.render.fps = round(timeline.fps)
            scene.render.fps_base = scene.render.fps / timeline.fps
        rig.animation_data.use_nla = False
        scene.frame_start = math.floor(generated[0][1].frame_range[0])
        scene.frame_end = math.ceil(generated[0][1].frame_range[1])
        export.rest_unkeyed_channels(rig, generated[0][1], generated[0][2])
        scene.frame_set(scene.frame_start)
        context.view_layer.update()
        if self.recipe_name:
            live = begin_recipe_live_preview(scene, self.recipe_name, None)
            live.action = generated[0][1]
            try:
                data = recipe_timeline_ui.snapshot(timeline)
                digest = _recipe_source_fingerprint(scene, timeline)
                live.key = _recipe_preview_key(data, digest)
            except (ValueError, KeyError, TypeError):
                pass
        self.report({'INFO'}, f'{len(generated)} temporary previews; first assigned. '
                    'Do not edit previews. Clear or save to restore the authored action.')
        return {'FINISHED'}


class ARSENAL_UL_AnimationFamilies(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_property, index):
        if item.kind == 'HEADER':
            layout.label(text=item.name, icon='TRIA_DOWN')
        elif item.kind == 'DEFINED':
            layout.label(text='    ' + item.name + ' [Generated]', icon='MODIFIER')
        else:
            suffix = ' [Suggestion]' if item.kind in {'POSE', 'TRANSITION'} else ' [Authored]'
            layout.label(text='    ' + item.name + suffix, icon='ACTION')


class ARSENAL_PT_AnimationVariants(bpy.types.Panel):
    bl_label = 'Earlier Variant Prototype'
    bl_idname = 'ARSENAL_PT_AnimationVariants'
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'STALKER 2'
    bl_order = 6
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        state = context.scene.arsenal_variants
        return bool(state.variants or state.previews or state.enabled)

    def draw(self, context):
        layout, state = self.layout, context.scene.arsenal_variants
        layout.label(text='Authored bases + reusable rules; originals are preserved.')
        layout.prop(state, 'enabled')
        row = layout.row(align=True)
        row.operator('anim.arsenal_variant_families')
        row.operator('anim.arsenal_variant_families', text='Refresh', icon='FILE_REFRESH').analyze = False
        columns = layout.split(factor=0.43) if context.region and context.region.width >= 520 else layout.column()
        left, right = columns.column(), columns.column()
        left.template_list('ARSENAL_UL_AnimationFamilies', '', state, 'rows', state, 'active_row', rows=10)
        row = left.row(align=True)
        row.operator('anim.arsenal_variant_edit', text='New Variant', icon='ADD').operation = 'ADD'
        row.operator('anim.arsenal_variant_edit', text='', icon='REMOVE').operation = 'REMOVE'
        item = selected(state)
        if item:
            right.prop(item, 'name', text='Generated Action Name')
            right.prop(item, 'family')
            right.prop(item, 'source')
            right.prop(item, 'kind')
            right.prop(item, 'export_enabled')
            right.prop(item, 'replace_authored')
            if item.kind == 'SEGMENT':
                right.prop(item, 'segments')
                right.label(text='Action markers: Name:start / Name:end')
                right.label(text='Preview only: native event retiming is not verified.', icon='ERROR')
            else:
                right.prop_search(item, 'offset_name', state, 'offsets')
                if item.kind == 'TRANSITION':
                    right.prop(item, 'blend_in')
                    right.prop(item, 'blend_out')
            right.operator('anim.arsenal_variant_preview')
        elif state.rows:
            row = state.rows[state.active_row]
            right.label(text=row.name)
            if row.kind in {'POSE', 'TRANSITION'}:
                right.label(text=dict((key, name) for key, name, _tip in variants.KINDS)[row.kind])
                right.operator('anim.arsenal_variant_edit', text='Use Suggestion').operation = 'SUGGEST'
            if row.details:
                metrics = json.loads(row.details)
                if 'error' in metrics:
                    right.label(text=metrics['error'], icon='ERROR')
                else:
                    right.label(text=f"Duration (frames): {metrics['source_duration']:g} -> "
                                     f"{metrics['target_duration']:g}")
                    right.label(text=f"Matching curves: {metrics['matching_curves']}; "
                                     f"{metrics['samples']} samples")
                    position, rotation, _scale = metrics['delta_residual']
                    right.label(text=f'Local residual: {position:.4g} units / {rotation:.3g} deg')
                    right.label(text='Suggestion only; preview and verify in game.')
        row = layout.row(align=True)
        row.operator('anim.arsenal_variant_preview', text='Generate & Preview All').operation = 'ALL'
        row.operator('anim.arsenal_variant_preview', text='Clear Previews').operation = 'CLEAR'
        box = layout.box()
        box.label(text='Reusable Pose Offsets (first frames)')
        box.template_list('UI_UL_list', 'arsenal_offsets', state, 'offsets', state, 'active_offset', rows=2)
        row = box.row(align=True)
        row.operator('anim.arsenal_pose_offset', text='New Offset', icon='ADD').operation = 'ADD'
        row.operator('anim.arsenal_pose_offset', text='', icon='REMOVE').operation = 'REMOVE'
        if 0 <= state.active_offset < len(state.offsets):
            offset = state.offsets[state.active_offset]
            box.prop(offset, 'name')
            box.prop(offset, 'source')
            box.prop(offset, 'target')
            box.operator('anim.arsenal_pose_offset')
        layout.label(text=state.summary)


class ARSENAL_OT_RefreshFamilies(bpy.types.Operator):
    bl_idname = 'anim.arsenal_refresh_families'
    bl_label = 'Refresh Action Mapping'
    bl_description = 'Re-scan donor animations and configured attachments, preserving manually assigned actions'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.scene.arsenal_families.enabled

    def execute(self, context):
        rig, _backup = export.find_export_rig(context)
        if rig is None:
            self.report({'ERROR'}, 'Select the generated weapon rig.')
            return {'CANCELLED'}
        try:
            families.scan_and_refresh(context.scene, rig)
        except (OSError, ValueError, RuntimeError) as error:
            self.report({'ERROR'}, f'Cannot refresh action mapping: {error}')
            return {'CANCELLED'}
        self.report({'INFO'}, context.scene.arsenal_families.summary)
        return {'FINISHED'}


class ARSENAL_OT_FamilyAssignment(bpy.types.Operator):
    bl_idname = 'anim.arsenal_family_assignment'
    bl_label = 'Use Mapping Assignment'
    bl_description = 'Use this slot action for its donor output, or reset the slot to automatic matching'
    bl_options = {'REGISTER', 'UNDO'}
    key: bpy.props.StringProperty()
    reset: bpy.props.BoolProperty()

    def execute(self, context):
        state = context.scene.arsenal_families
        slot = state.slots.get(self.key)
        if slot is None or not slot.active:
            self.report({'ERROR'}, 'Action mapping slot is no longer available.')
            return {'CANCELLED'}
        if self.reset:
            rig, _backup = export.find_export_rig(context)
            if rig is None:
                self.report({'ERROR'}, 'Select the generated weapon rig.')
                return {'CANCELLED'}
            try:
                settings = context.scene.stalker2_animation_importer
                root = bpy.path.abspath(settings.animation_root).strip()
                if not root or not settings.weapon_name.strip():
                    raise ValueError('Choose an exported-files folder and donor weapon before refreshing.')
                pairs, _player, _weapon, _ambiguous = export.importer._scan_library(root, settings.weapon_name.strip())
                slot.overridden = False
                families.refresh(context.scene, rig, pairs)
            except (OSError, ValueError, RuntimeError) as error:
                self.report({'ERROR'}, f'Cannot reset assignment: {error}')
                return {'CANCELLED'}
        else:
            if slot.action is None:
                self.report({'ERROR'}, 'Choose an action first.')
                return {'CANCELLED'}
            slot.overridden = True
        return {'FINISHED'}


class ARSENAL_PT_AnimationFamilies(bpy.types.Panel):
    bl_label = '5. Action Mapping'
    bl_idname = 'ARSENAL_PT_AnimationFamilies'
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'STALKER 2'
    bl_order = 5
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        layout, state = self.layout, context.scene.arsenal_families
        layout.prop(state, 'enabled')
        if not state.enabled:
            col = layout.column(align=True)
            col.label(text='Exporting template animations only.', icon='INFO')
            col.label(text='Rig actions must use the original animation names.')
            return
        rig, _backup = export.find_export_rig(context)
        families.request_refresh(context.scene, rig)
        if not state.initialized:
            layout.label(text='Refresh after retargeting to match actions.')
        layout.operator('anim.arsenal_refresh_families', text='Refresh Mapping', icon='FILE_REFRESH')
        layout.operator('anim.arsenal_open_recipes', text='Animation Recipes', icon='NLA')
        layout.label(text='Derived outputs are generated automatically.', icon='INFO')
        for name in families.FAMILIES:
            slots = [slot for slot in state.slots if slot.active and slot.family == name]
            section = state.sections.get(name)
            if not slots or section is None:
                continue
            box = layout.box()
            header = box.row()
            counted = [slot for slot in slots if slot.action or not slot.optional]
            header.prop(section, 'expanded', text=f'{name} ({sum(bool(slot.action) for slot in counted)}/{len(counted)})',
                        icon='TRIA_DOWN' if section.expanded else 'TRIA_RIGHT', emboss=False)
            if section.expanded:
                for slot in slots:
                    row = box.row(align=True)
                    row.label(text=slot.label)
                    row.prop(slot, 'action', text='')
                    if not slot.action:
                        row.label(text='Optional' if slot.optional else 'Missing',
                                  icon='INFO' if slot.optional else 'ERROR')
                    if slot.overridden:
                        op = row.operator('anim.arsenal_family_assignment', text='', icon='LOOP_BACK')
                        op.key, op.reset = slot.key, True
                    elif slot.action and slot.target and slot.action.name.casefold() != slot.target.casefold():
                        op = row.operator('anim.arsenal_family_assignment', text='', icon='CHECKMARK')
                        op.key = slot.key
        if state.initialized:
            if state.summary.startswith('Action mapping refresh failed:'):
                layout.label(text=state.summary, icon='ERROR')
            layout.label(text='Check generated motion and events in game.', icon='INFO')


class ARSENAL_OT_ReorderRecipe(bpy.types.Operator):
    bl_idname = 'anim.arsenal_reorder_recipe'
    bl_label = 'Reorder Recipe Stage'
    bl_description = 'Swap stage actions while retaining their timeline ranges'
    bl_options = {'REGISTER', 'UNDO'}
    recipe_name: bpy.props.StringProperty()
    index: bpy.props.IntProperty()
    direction: bpy.props.IntProperty()

    def execute(self, context):
        timeline = context.scene.arsenal_families.timelines.get(self.recipe_name)
        other = self.index + self.direction
        if (timeline is None or self.direction not in (-1, 1)
                or not 0 <= self.index < len(timeline.stages) or not 0 <= other < len(timeline.stages)):
            self.report({'ERROR'}, 'Recipe stage is no longer available.')
            return {'CANCELLED'}
        left, right = timeline.stages[self.index], timeline.stages[other]
        left.slot_key, right.slot_key = right.slot_key, left.slot_key
        left.action, right.action = right.action, left.action
        left.use_action, right.use_action = right.use_action, left.use_action
        for montage in timeline.montages:
            montage.reviewed = False
        recipe_timing_changed(context.scene, self.recipe_name)
        return {'FINISHED'}


class ARSENAL_OT_EditRecipeEvent(bpy.types.Operator):
    bl_idname = 'anim.arsenal_edit_recipe_event'
    bl_label = 'Edit Event Frames'
    bl_description = 'Edit this captured montage event timing in elapsed recipe frames'
    bl_options = {'REGISTER', 'UNDO'}
    recipe_name: bpy.props.StringProperty()
    montage_name: bpy.props.StringProperty()
    index: bpy.props.IntProperty()
    start: bpy.props.FloatProperty(name='Start', min=0, step=25)
    end: bpy.props.FloatProperty(name='End', min=0, step=25)
    is_state: bpy.props.BoolProperty(options={'HIDDEN'})

    def _find(self, context):
        timeline = context.scene.arsenal_families.timelines.get(self.recipe_name)
        montage = timeline.montages.get(self.montage_name) if timeline else None
        event = montage.events[self.index] if montage and 0 <= self.index < len(montage.events) else None
        return timeline, montage, event

    def invoke(self, context, event):
        _timeline, _montage, entry = self._find(context)
        if entry is None:
            self.report({'ERROR'}, 'Event is no longer available.')
            return {'CANCELLED'}
        self.start, self.end, self.is_state = entry.start, entry.end, entry.is_state
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        self.layout.prop(self, 'start')
        if self.is_state:
            self.layout.prop(self, 'end')

    def execute(self, context):
        timeline, montage, entry = self._find(context)
        if entry is None or entry.is_state != self.is_state:
            self.report({'ERROR'}, 'Event is no longer available.')
            return {'CANCELLED'}
        if self.start > timeline.end_frame or (self.is_state and not self.start < self.end <= timeline.end_frame):
            self.report({'ERROR'}, 'Event must fit within the recipe; states need positive duration.')
            return {'CANCELLED'}
        end = self.end if self.is_state else self.start
        if entry.start != self.start or entry.end != end:
            entry.start, entry.end = self.start, end
            montage.reviewed = False
            recipe_timing_changed(context.scene, self.recipe_name)
        return {'FINISHED'}


class ARSENAL_OT_RemoveRecipeEvents(bpy.types.Operator):
    bl_idname = 'anim.arsenal_remove_recipe_events'
    bl_label = 'Remove Captured Montage Events'
    bl_description = 'Remove this captured montage from the recipe without modifying the source asset'
    bl_options = {'REGISTER', 'UNDO'}
    recipe_name: bpy.props.StringProperty()
    montage_name: bpy.props.StringProperty()

    def execute(self, context):
        timeline = context.scene.arsenal_families.timelines.get(self.recipe_name)
        if timeline is None:
            self.report({'ERROR'}, 'Recipe timeline is no longer available.')
            return {'CANCELLED'}
        index = timeline.montages.find(self.montage_name)
        if index < 0:
            self.report({'ERROR'}, 'Captured montage is no longer available.')
            return {'CANCELLED'}
        timeline.montages.remove(index)
        return {'FINISHED'}


class ARSENAL_OT_ResetRecipe(bpy.types.Operator):
    bl_idname = 'anim.arsenal_reset_recipe'
    bl_label = 'Reset Recipe to Donor Timing'
    bl_description = 'Restore this recipe stage layout and duration from the original donor animation'
    bl_options = {'REGISTER', 'UNDO'}
    recipe_name: bpy.props.StringProperty()

    def execute(self, context):
        scene = context.scene
        settings = scene.stalker2_animation_importer
        try:
            pairs, *_unused = export.importer._scan_library(
                bpy.path.abspath(settings.animation_root), settings.weapon_name.strip())
            if not any(name == self.recipe_name for name, _player, _weapon in pairs):
                raise ValueError('Recipe donor is no longer available.')
            families.refresh_timelines(scene, pairs, reset=self.recipe_name)
            recipe_timing_changed(scene, self.recipe_name)
        except (OSError, ValueError, RuntimeError) as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


CLASSES = (ARSENAL_OT_VariantFamilies, ARSENAL_OT_VariantEdit, ARSENAL_OT_PoseOffset,
           ARSENAL_OT_VariantPreview, ARSENAL_UL_AnimationFamilies, ARSENAL_PT_AnimationVariants,
           ARSENAL_OT_RefreshFamilies, ARSENAL_OT_FamilyAssignment, ARSENAL_OT_ResetRecipe, ARSENAL_OT_ReorderRecipe,
           recipe_timeline_ui.ARSENAL_OT_RecipeTimeline, ARSENAL_OT_EditRecipeEvent, ARSENAL_OT_RemoveRecipeEvents,
           ARSENAL_PT_AnimationFamilies, *recipe_sidebar.CLASSES)
