"""Animation family editor and disposable generation previews."""

import json
import math
import uuid

import bpy

from . import animation_variants as variants
from . import animation_families as families
from . import export_animation as export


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

    def execute(self, context):
        scene, state = context.scene, context.scene.arsenal_variants
        if self.operation == 'CLEAR':
            variants.clear_previews(scene)
            return {'FINISHED'}
        rig, _backup = export.find_export_rig(context)
        choices = list(state.variants) if self.operation == 'ALL' else [selected(state)]
        if rig is None or not choices or any(item is None for item in choices):
            self.report({'ERROR'}, 'Select the rig and a variant definition.')
            return {'CANCELLED'}
        generated = []
        try:
            for item in choices:
                action, slot = variants.generate(state, item, rig)
                action.name = '__ArsenalPreview_' + item.name
                generated.append((item.uid, action, slot))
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
        rig.animation_data.use_nla = False
        scene.frame_start = math.floor(generated[0][1].frame_range[0])
        scene.frame_end = math.ceil(generated[0][1].frame_range[1])
        export.rest_unkeyed_channels(rig, generated[0][1], generated[0][2])
        scene.frame_set(scene.frame_start)
        context.view_layer.update()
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
        rig, _backup = export.find_export_rig(context)
        families.request_refresh(context.scene, rig)
        if not state.initialized:
            layout.label(text='Refresh after retargeting to match actions.')
        layout.operator('anim.arsenal_refresh_families', text='Refresh Mapping', icon='FILE_REFRESH')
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


CLASSES = (ARSENAL_OT_VariantFamilies, ARSENAL_OT_VariantEdit, ARSENAL_OT_PoseOffset,
           ARSENAL_OT_VariantPreview, ARSENAL_UL_AnimationFamilies, ARSENAL_PT_AnimationVariants,
           ARSENAL_OT_RefreshFamilies, ARSENAL_OT_FamilyAssignment, ARSENAL_PT_AnimationFamilies)
