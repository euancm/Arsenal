"""Run: blender --background --factory-startup --python-exit-code 1 --python this_file."""

import copy
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import stalker2_arsenal as addon
from stalker2_arsenal import animation_families as families
from stalker2_arsenal import animation_variants as variants
from stalker2_arsenal import export_animation as export
from stalker2_arsenal import recipe_sidebar as ui
from stalker2_arsenal import recipe_timeline_ui as timeline_ui
from stalker2_arsenal import variant_editor as editor
from stalker2_arsenal.animation_cache import action_data


class SidebarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        addon.register()

    @classmethod
    def tearDownClass(cls):
        addon.unregister()

    def setUp(self):
        self.scene = bpy.context.scene
        self.state = self.scene.arsenal_families
        self.previous_enabled = self.state.get(families.ENABLED_KEY)
        self.previous_initialized = self.state.initialized
        self.state.enabled = self.state.initialized = True
        self.state.edit_event_timing = False
        self.state.timelines.clear()
        self.state.slots.clear()
        self.original_frame = self.scene.frame_current, self.scene.frame_subframe
        self.original_rate = self.scene.render.fps, self.scene.render.fps_base
        self.scene.render.fps, self.scene.render.fps_base = 30, 1
        self.before = set(bpy.data.actions)
        bpy.ops.object.armature_add()
        self.rig = bpy.context.object
        self.action = self.make_action('Sidebar Source', 0, 10)
        self.other = self.make_action('Sidebar Alternative', 20, 40)
        self.recipe = self.make_recipe('reload_tactical')

    def tearDown(self):
        ui._cancel_tab_requests()
        for drag in list(ui._drags.values()):
            drag.close(cancel=True)
        editor.clear_recipe_live_preview(self.scene)
        self.state.timelines.clear()
        self.state.slots.clear()
        self.state.initialized = self.previous_initialized
        self.state.edit_event_timing = False
        if self.previous_enabled is None:
            if families.ENABLED_KEY in self.state:
                del self.state[families.ENABLED_KEY]
        else:
            self.state[families.ENABLED_KEY] = self.previous_enabled
        self.scene.render.fps, self.scene.render.fps_base = self.original_rate
        self.scene.frame_set(self.original_frame[0], subframe=self.original_frame[1])
        armature = self.rig.data
        bpy.data.objects.remove(self.rig, do_unlink=True)
        bpy.data.armatures.remove(armature)
        for action in set(bpy.data.actions) - self.before:
            bpy.data.actions.remove(action)

    def make_action(self, name, first, last):
        action = bpy.data.actions.new(name)
        self.rig.animation_data_create()
        self.rig.animation_data.action = action
        bone = self.rig.pose.bones[0]
        for frame, value in ((1, first), (11, last)):
            bone.location.x = value
            bone.keyframe_insert('location', frame=frame)
        for curve in variants.curves_for(action, self.rig).values():
            for point in curve.keyframe_points:
                point.interpolation = 'LINEAR'
        return action

    def make_recipe(self, name):
        recipe = self.state.timelines.add()
        recipe.name, recipe.binding = name, '["player", "weapon", []]'
        recipe.fps, recipe.end_frame = 30, 100
        recipe.active = recipe.expanded = recipe.customized = True
        return recipe

    def add(self, action=None, frame=1, track=0, recipe=None):
        self.scene.frame_set(frame)
        return bpy.ops.anim.arsenal_recipe_clip(
            recipe_name=(recipe or self.recipe).name, operation='ADD',
            action_name=(action or self.action).name, visual_track=track)

    def test_event_controls_are_opt_in_and_default_to_existing_zonekit_timings(self):
        self.recipe.events_expanded = True
        montage = self.recipe.montages.add()
        montage.name, montage.side, montage.expanded = '/TestMod/MG_reload', 'player', True
        items, _height = ui.canvas(self.scene, 400, 1000, 1)
        self.assertTrue(any(item.kind == 'event_mode' for item in items))
        self.assertTrue(any(item.text == 'Using existing ZoneKit events.' for item in items))
        self.assertFalse(any(item.kind in {'montage', 'event', 'review', 'load'} for item in items))
        self.state.edit_event_timing = True
        items, _height = ui.canvas(self.scene, 400, 1000, 1)
        self.assertTrue({'montage', 'review', 'load'} <= {item.kind for item in items})

    def test_action_references_are_independent_and_replacement_preserves_span(self):
        original = action_data(self.action, variants.slot_for(self.action, self.rig))
        self.assertEqual(self.add(frame=31, track=1), {'FINISHED'})
        stage = self.recipe.stages[0]
        self.assertEqual((stage.start, stage.end, stage.visual_track), (30, 40, 1))
        second = self.make_recipe('reload')
        self.add(frame=61, recipe=second)
        self.assertEqual(bpy.ops.anim.arsenal_recipe_clip(
            recipe_name=self.recipe.name, operation='REPLACE', index=0, action_name=self.other.name), {'FINISHED'})
        self.assertEqual((stage.start, stage.end), (30, 40))
        self.assertEqual(stage.action, self.other)
        self.assertEqual(second.stages[0].action, self.action)
        self.assertEqual(bpy.ops.anim.arsenal_recipe_clip(
            recipe_name=self.recipe.name, operation='DELETE', index=0), {'FINISHED'})
        self.assertEqual(len(self.recipe.stages), 0)
        self.assertEqual(action_data(self.action, variants.slot_for(self.action, self.rig)), original)
        self.assertIn(self.other, bpy.data.actions[:])

    def test_length_scales_positions_spans_and_events_without_changing_actions(self):
        for frame in (1, 31, 61):
            self.add(frame=frame)
        montage = self.recipe.montages.add()
        montage.name, montage.reviewed = 'player', True
        event = montage.events.add()
        event.start, event.end, event.is_state = 20, 40, True
        montage.reviewed = True
        before = action_data(self.action, variants.slot_for(self.action, self.rig))
        self.assertEqual(bpy.ops.anim.arsenal_recipe_length(
            recipe_name=self.recipe.name, length=150), {'FINISHED'})
        self.assertEqual([(s.start, s.end) for s in self.recipe.stages], [(0, 15), (45, 60), (90, 105)])
        self.assertEqual((event.start, event.end, self.recipe.end_frame), (30, 60, 150))
        self.assertFalse(montage.reviewed)
        self.assertEqual(action_data(self.action, variants.slot_for(self.action, self.rig)), before)
        self.recipe.stages[0].start, self.recipe.stages[0].end = 0, 0.25
        before = timeline_ui.snapshot(self.recipe)
        with self.assertRaisesRegex(ValueError, 'quarter frame'):
            families.scale_recipe(self.recipe, 1)
        self.assertEqual(timeline_ui.snapshot(self.recipe), before)

    def test_tracks_change_neither_output_nor_review_or_preview_fingerprint(self):
        self.add()
        self.add(self.other, frame=7)
        montage = self.recipe.montages.add()
        montage.name, montage.reviewed = 'player', True
        self.recipe.baseline = json.dumps(families.timeline_values(self.recipe))
        before = timeline_ui.snapshot(self.recipe)
        signature = editor._recipe_preview_key(before, editor._recipe_source_fingerprint(self.scene, self.recipe))
        pair = [(self.recipe.name, 'player', 'weapon')]
        outputs = []
        for toggle in (False, True):
            if toggle:
                edited = copy.deepcopy(before)
                edited['stages'][0]['track'] = 1
                timeline_ui.apply(self.recipe, before, edited)
            plan = families.stage_recipes(self.scene, pair, set())[0][0]
            with variants.resolved_plans(self.scene, self.rig, [(plan, None, [])], exporting=False) as resolved:
                action, slot, _outputs = resolved[0]
                outputs.append(action_data(action, slot))
        self.assertEqual(outputs[0], outputs[1])
        self.assertTrue(montage.reviewed)
        self.assertEqual(json.dumps(families.timeline_values(self.recipe)), self.recipe.baseline)
        self.assertEqual(signature, editor._recipe_preview_key(
            timeline_ui.snapshot(self.recipe), editor._recipe_source_fingerprint(self.scene, self.recipe)))

    def test_gap_hold_is_per_clip_and_invalidates_preview_and_event_review(self):
        self.add()
        self.add(self.other, frame=31)
        montage = self.recipe.montages.add()
        montage.name, montage.reviewed = 'player', True
        before = timeline_ui.snapshot(self.recipe)
        signature = editor._recipe_preview_key(before, 'sources')
        edited = copy.deepcopy(before)
        edited['stages'][0]['hold_end_pose'] = True
        timeline_ui.apply(self.recipe, before, edited)
        self.assertTrue(self.recipe.stages[0].hold_end_pose)
        self.assertFalse(self.recipe.stages[1].hold_end_pose)
        self.assertFalse(montage.reviewed)
        self.assertNotEqual(signature, editor._recipe_preview_key(timeline_ui.snapshot(self.recipe), 'sources'))
        plan = families.stage_recipes(self.scene, [(self.recipe.name, 'player', 'weapon')], set())[0][0]
        self.assertEqual(families.recipe_timing(self.scene, plan, exporting=False)['hold_end_poses'], [True, False])
        path = self.rig.pose.bones[0].path_from_id('location')
        # A drag previews snapshot settings, which can differ from the saved clip.
        pair = [(self.recipe.name, 'player', 'weapon')]
        for data, expected in ((before, 15), (edited, 10)):
            with patch.object(export.importer, '_scan_library', return_value=(pair, None, None)):
                action, slot = editor._build_recipe_preview(self.scene, self.rig, self.recipe.name, data)
            try:
                self.assertAlmostEqual(variants.curves_for(action, self.rig, _source_slot=slot)[path, 0].evaluate(21),
                                       expected)
            finally:
                bpy.data.actions.remove(action)

    def test_new_recipe_binds_template_and_survives_refresh_without_core_slots(self):
        pair = ('custom_template_output', 'player_unique', 'weapon_unique')
        with patch.object(export.importer, '_scan_library', return_value=([pair], None, None)), \
                patch.object(export, 'fbx_take_duration', return_value=1.4):
            self.assertEqual(bpy.ops.anim.arsenal_recipe_new(output=pair[0]), {'FINISHED'})
        recipe = self.state.timelines[pair[0]]
        self.assertEqual((recipe.end_frame, recipe.fps, len(recipe.stages)), (42, 30, 0))
        self.add(recipe=recipe)
        families.refresh_timelines(self.scene, [pair])
        planned, _consumed = families.stage_recipes(self.scene, [pair], set())
        self.assertTrue(recipe.active)
        self.assertEqual(planned[0].sources, (self.action,))
        with patch.object(export.importer, '_scan_library', return_value=([pair], None, None)):
            preview, _slot = editor._build_recipe_preview(self.scene, self.rig, pair[0])
        self.assertEqual(tuple(preview.frame_range), (1, 43))
        bpy.data.actions.remove(preview)
        self.assertEqual(bpy.ops.anim.arsenal_recipe_remove(recipe_name=pair[0]), {'FINISHED'})
        self.assertIsNone(self.state.timelines.get(pair[0]))
        self.assertIn(self.action, bpy.data.actions[:])

    def test_legacy_fps_migration_preserves_seconds_and_untouched_baseline(self):
        self.add()
        self.recipe.fps, self.recipe.end_frame = 24, 80
        self.recipe.baseline = json.dumps(families.timeline_values(self.recipe))
        pair = (self.recipe.name, 'player', 'weapon')
        families.refresh_timelines(self.scene, [pair])
        self.assertEqual((self.recipe.fps, self.recipe.end_frame), (30, 100))
        self.assertEqual(self.recipe.stages[0].end, 12.5)
        self.assertEqual(json.loads(self.recipe.baseline), json.loads(json.dumps(families.timeline_values(self.recipe))))

    def test_initialized_references_survive_slot_changes_until_explicit_reset(self):
        self.state.timelines.clear()
        slot = self.state.slots.add()
        slot.name = slot.key = 'core:remove_mag'
        slot.active = True
        slot.action = self.action
        pairs = [('reload', 'player_full', 'weapon_full'), ('reload_tactical', 'player_tactical', 'weapon_tactical')]
        with patch.object(families, '_stage_keys', return_value=[slot.key]), \
                patch.object(export, 'fbx_take_duration', return_value=1.4):
            families.refresh_timelines(self.scene, pairs)
            full = self.state.timelines['reload']
            digest = editor._recipe_source_fingerprint(self.scene, full)
            slot.action = None
            families.refresh_timelines(self.scene, pairs)
            plans, _consumed = families.stage_recipes(self.scene, pairs, set())
            self.assertEqual([plan.sources for plan in plans], [(self.action,), (self.action,)])
            self.assertEqual(editor._recipe_source_fingerprint(self.scene, full), digest)
            slot.action = self.other
            families.refresh_timelines(self.scene, pairs, reset='reload')
            self.assertEqual(full.stages[0].action, self.other)
            self.assertEqual(self.state.timelines['reload_tactical'].stages[0].action, self.action)

    def test_first_open_defers_category_selection_and_releases_timer(self):
        window = bpy.context.window
        area = next(area for area in window.screen.areas if area.type == 'VIEW_3D')
        region = next(region for region in area.regions if region.type == 'WINDOW')
        visible = area.spaces.active.show_region_ui
        try:
            with bpy.context.temp_override(window=window, area=area, region=region):
                self.assertEqual(bpy.ops.anim.arsenal_open_recipes(), {'FINISHED'})
            self.assertEqual(len(ui._tab_timers), 1)
            callback = next(iter(ui._tab_timers))
            self.assertEqual(callback(), 0.1)
            ui._cancel_tab_requests()
            self.assertFalse(bpy.app.timers.is_registered(callback))
        finally:
            area.spaces.active.show_region_ui = visible

    def test_custom_recipe_replaces_named_authored_candidate_in_export_plan(self):
        self.action.name = self.recipe.name
        self.add(self.other)
        with tempfile.TemporaryDirectory() as root:
            player = os.path.join(root, 'donor', '_STALKER2', 'Animations', 'Player', 'smg', 'viper',
                                  'Reload', 'AS_fp_viper_reload_tactical.fbx')
            weapon = os.path.join(root, 'donor', '_STALKER2', 'Animations', 'Weapons', 'smg', 'viper',
                                  'AnimSequences', 'fp', 'Reload', 'AS_viper_fp_reload_tactical.fbx')
            pair = (self.recipe.name, player, weapon)
            self.recipe.binding = json.dumps([player, weapon, []])
            basics = (self.scene.arsenal_export, SimpleNamespace(weapon_name='viper'),
                      self.rig, self.rig, 'custom', os.path.join(root, 'export'), os.path.join(root, 'donor'))
            with patch.object(export, '_export_basics', return_value=basics), \
                    patch.object(export.importer, '_scan_library', return_value=([pair], [], [], [])), \
                    patch.object(families, 'refresh'), patch.object(families, 'refresh_timelines'):
                _rig, _backup, plans, errors = export._build_plans(bpy.context)
                with patch.object(variants, 'planned_actions', return_value=[
                        variants.PlannedVariant(SimpleNamespace(name=self.recipe.name))]):
                    with self.assertRaisesRegex(ValueError, 'earlier variant'):
                        export._build_plans(bpy.context)
                slot = self.state.slots.add()
                slot.active, slot.target, slot.action = True, self.recipe.name, self.other
                with self.assertRaisesRegex(ValueError, 'family assignment'):
                    export._build_plans(bpy.context)
        self.assertEqual(errors, 0, [item.status for item in self.scene.arsenal_export.actions])
        self.assertEqual(len(plans), 1)
        self.assertIsInstance(plans[0][0], families.PlannedStages)
        self.assertEqual(plans[0][0].sources, (self.other,))

    def test_preview_switch_uses_one_session_and_restores_authored_state(self):
        self.add()
        second = self.make_recipe('reload')
        self.add(self.other, recipe=second)
        original_action = self.rig.animation_data.action
        self.scene.render.fps = 24
        self.scene.frame_set(333)
        with patch.object(export, 'find_export_rig', return_value=(self.rig, None)), \
                patch.object(export.importer, '_scan_library', return_value=(
                    [(self.recipe.name, 'player', 'weapon'), (second.name, 'player', 'weapon')], [], [], [])):
            self.assertEqual(bpy.ops.anim.arsenal_recipe_active(recipe_name=self.recipe.name), {'FINISHED'})
            first = editor._recipe_previews[self.scene.as_pointer()]
            first.due = 0
            first._tick()
            self.assertEqual((first.status, self.scene.frame_current), ('Live preview', 1))
            self.assertEqual(bpy.ops.anim.arsenal_recipe_active(recipe_name=second.name), {'FINISHED'})
            session = editor._recipe_previews[self.scene.as_pointer()]
            session.due = 0
            session._tick()
            self.assertTrue(first.closed)
            self.assertFalse(bpy.app.timers.is_registered(first._timer))
            self.assertEqual((len(editor._recipe_previews), ui.active_preview(self.scene)), (1, second.name))
            self.assertEqual(bpy.ops.anim.arsenal_recipe_active(recipe_name=second.name), {'FINISHED'})
        self.assertFalse(editor._recipe_previews)
        self.assertFalse(bpy.app.timers.is_registered(session._timer))
        self.assertEqual(self.rig.animation_data.action, original_action)
        self.assertEqual((self.scene.render.fps, self.scene.frame_current), (24, 333))

    def test_geometry_collapses_and_hits_on_scaled_narrow_panels(self):
        self.add()
        self.add(frame=41, track=1)
        for scale, width in ((1, 240), (1, 520), (1.5, 600)):
            items, height = ui.canvas(self.scene, width, 0, scale)
            clips = [item for item in items if item.kind == 'clip']
            self.assertEqual([item.track for item in clips], [0, 1])
            self.assertGreater(height, 180 * scale)
            for clip in clips:
                x, y, w, h = clip.rect
                self.assertEqual(ui.hit_test(items, x + w / 2, y + h / 2), clip)
            self.assertTrue(any(item.kind == 'length' and '3.33s' in item.text for item in items))
        self.recipe.expanded = False
        items, _height = ui.canvas(self.scene, 400, 0)
        self.assertFalse(any(item.kind == 'clip' for item in items))

    def drag(self, kind='clip', shift=False):
        items, _height = ui.canvas(self.scene, 500, 300)
        item = next(item for item in items if item.kind == kind)
        event = SimpleNamespace(mouse_region_x=item.rect[0] + item.rect[2] / 2, shift=shift)
        owner = SimpleNamespace()
        context = SimpleNamespace(scene=self.scene, window=bpy.context.window,
                                  space_data=bpy.context.space_data, preferences=bpy.context.preferences)
        with patch.object(ui, '_geometry', return_value=items):
            drag = ui._Drag(owner, context, item, event)
        ui._drags[self.scene.as_pointer()] = drag
        return drag, event

    def test_drag_move_stretch_absolute_snap_scrub_and_cancel(self):
        self.add()
        self.recipe.stages[0].start, self.recipe.stages[0].end = 0.25, 10.25
        drag, event = self.drag(shift=True)
        event.mouse_region_x += 3.3 * drag.width / drag.extent
        drag.update(event)
        self.assertEqual((drag.data['stages'][0]['start'], drag.data['stages'][0]['end']), (4, 14))
        self.assertEqual(self.recipe.stages[0].start, 0.25)
        drag.close(cancel=True)
        drag, event = self.drag()
        drag.part = 'right'
        event.mouse_region_x += 20 * drag.width / drag.extent
        drag.update(event)
        self.assertEqual(drag.data['stages'][0]['end'], 30.25)
        drag.close(cancel=True)
        self.scene.frame_set(9)
        drag, event = self.drag(kind='ruler')
        event.mouse_region_x = drag.left + 20.25 * drag.width / drag.extent
        drag.update(event)
        self.assertEqual((self.scene.frame_current, self.scene.frame_subframe), (21, 0.25))
        drag.close(cancel=True)
        self.assertEqual(self.scene.frame_current, 9)
        self.assertFalse(ui._drags)

    @contextmanager
    def native_pointer(self):
        cls = ui.ARSENAL_OT_RecipePointer
        items, _height = ui.canvas(self.scene, 500, 300)
        clip = next(item for item in items if item.kind == 'clip')
        event = SimpleNamespace(mouse_region_x=clip.rect[0] + clip.rect[2] / 2,
                                mouse_region_y=clip.rect[1] + clip.rect[3] / 2, shift=False)
        bpy.utils.unregister_class(cls)
        cls.execute = lambda operator, context: operator.invoke(context, event)
        original_poll = cls.__dict__['poll']
        # Background Blender never draws panel categories. Keep native operator
        # lifetime/modal dispatch, but bypass this foreground-only category guard.
        cls.poll = classmethod(lambda cls, context: context.region.type == 'UI')
        bpy.utils.register_class(cls)
        window = bpy.context.window
        area = next(area for area in window.screen.areas if area.type == 'VIEW_3D')
        region = next(region for region in area.regions if region.type == 'UI')
        try:
            with bpy.context.temp_override(window=window, area=area, region=region), \
                    patch.object(ui, '_geometry', return_value=items):
                self.assertEqual(bpy.ops.anim.arsenal_recipe_pointer('EXEC_DEFAULT'), {'RUNNING_MODAL'})
                drag = ui._drags[self.scene.as_pointer()]
                yield drag.owner, drag
        finally:
            ui._cancel_drags(None)
            if 'bl_rna' in cls.__dict__:
                bpy.utils.unregister_class(cls)
            del cls.execute
            cls.poll = original_poll
            bpy.utils.register_class(cls)

    def test_native_pointer_track_commit_and_orphan_cleanup(self):
        self.add()
        with self.native_pointer() as (operator, drag):
            self.assertEqual(operator.modal(bpy.context, SimpleNamespace(type='MIDDLEMOUSE', value='PRESS')),
                             {'RUNNING_MODAL'})
            self.assertEqual(operator.modal(bpy.context, SimpleNamespace(type='LEFTMOUSE', value='RELEASE')),
                             {'FINISHED'})
            self.assertEqual(self.recipe.stages[0].visual_track, 1)
            self.assertTrue(drag.closed)
            self.assertIsNone(drag.owner)
        with self.native_pointer() as (_operator, drag):
            bpy.utils.unregister_class(ui.ARSENAL_OT_RecipePointer)
            ui._cancel_drags(None)
            self.assertTrue(drag.closed)
            self.assertFalse(ui._drags)

    def test_single_pose_action_can_fill_an_explicit_span(self):
        action = self.make_action('Sidebar hold', 7, 7)
        for curve in variants.curves_for(action, self.rig).values():
            curve.keyframe_points.remove(curve.keyframe_points[-1])
        self.add(action)
        self.recipe.stages[0].end = 20
        planned = families.stage_recipes(self.scene, [(self.recipe.name, 'player', 'weapon')], set())[0][0]
        with variants.resolved_plans(self.scene, self.rig, [(planned, None, [])], exporting=False) as resolved:
            result, _slot, _outputs = resolved[0]
            path = self.rig.pose.bones[0].path_from_id('location')
            curve = variants.curves_for(result, self.rig, _source_slot=_slot)[path, 0]
            self.assertEqual([curve.evaluate(frame) for frame in (1, 11, 21, 101)], [7, 7, 7, 7])


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0]])
