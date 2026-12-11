"""Run: blender --background --factory-startup --python-exit-code 1 --python this_file."""

import copy
from contextlib import contextmanager
from pathlib import Path
import sys
from types import MethodType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import stalker2_arsenal as addon
from stalker2_arsenal import recipe_timeline_ui as ui
from stalker2_arsenal import variant_editor as editor
from stalker2_arsenal import animation_families as families
from stalker2_arsenal import recipe_events


class TimelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        addon.register()

    @classmethod
    def tearDownClass(cls):
        addon.unregister()

    def setUp(self):
        state = bpy.context.scene.arsenal_families
        state.edit_event_timing = True
        state.timelines.clear()
        state.slots.clear()
        self.timeline = state.timelines.add()
        self.timeline.name = 'Reload'
        self.timeline.end_frame, self.timeline.fps = 30, 30
        self.timeline.binding = '["player", "weapon", []]'
        for key, start, end in [('out', 0, 10), ('in', 10, 20)]:
            stage = self.timeline.stages.add()
            stage.slot_key, stage.start, stage.end = key, start, end
        for side in ('player', 'weapon'):
            montage = self.timeline.montages.add()
            montage.name, montage.side = side, side
            montage.source_data, montage.snapshot, montage.reviewed = 'payload', 'snapshot', True
            event = montage.events.add()
            event.name, event.index, event.track = 'sound', 4, 2
            event.start, event.end = 5, 5
            state_event = montage.events.add()
            state_event.name, state_event.index, state_event.track = 'state', 5, 3
            state_event.is_state, state_event.start, state_event.end = True, 8, 12
            montage.reviewed = True

    def tearDown(self):
        bpy.context.scene.arsenal_families.edit_event_timing = False

    def test_reuse_mode_ignores_pending_event_bounds_but_still_validates_clips(self):
        bpy.context.scene.arsenal_families.edit_event_timing = False
        self.timeline.montages[0].events[1].end = 100
        data = ui.snapshot(self.timeline)
        self.assertEqual(ui.validate(data), '')
        edited = copy.deepcopy(data)
        edited['stages'][0]['start'] = 1
        ui.apply(self.timeline, data, edited)
        self.assertEqual(self.timeline.montages[0].events[1].end, 100)
        invalid = ui.snapshot(self.timeline)
        invalid['stages'][0]['end'] = invalid['stages'][0]['start']
        self.assertIn('positive duration', ui.validate(invalid))
        bpy.context.scene.arsenal_families.edit_event_timing = True
        self.assertIn('states', ui.validate(ui.snapshot(self.timeline)))

    def test_coordinate_conversion_and_drag(self):
        self.assertAlmostEqual(ui.x_frame(ui.frame_x(8.25, 100, 400, 40), 100, 400, 40), 8.25)
        self.assertEqual(ui.drag_range(2, 8, -8, 'move'), (0, 6))
        self.assertEqual(ui.drag_range(2, 8, 9, 'left'), (7.75, 8))
        self.assertEqual(ui.drag_range(2, 8, -9, 'right'), (2, 2.25))
        self.assertEqual(ui.drag_range(2, 2, 0.62, 'move', point=True), (2.5, 2.5))

    def test_reorder_preserves_stage_sources_and_invalidates_all_reviews(self):
        before = ui.snapshot(self.timeline)
        edited = copy.deepcopy(before)
        edited['stages'][0]['start'], edited['stages'][0]['end'] = 15, 25
        key = editor._recipe_preview_key(edited, editor._recipe_source_fingerprint(bpy.context.scene, self.timeline))
        ui.apply(self.timeline, before, edited)
        self.assertEqual(key, editor._recipe_preview_key(
            ui.snapshot(self.timeline), editor._recipe_source_fingerprint(bpy.context.scene, self.timeline)))
        self.assertEqual([(s.slot_key, s.start, s.end) for s in self.timeline.stages],
                         [('in', 10, 20), ('out', 15, 25)])
        self.assertTrue(all(not m.reviewed for m in self.timeline.montages))
        self.assertEqual(self.timeline.montages[0].source_data, 'payload')
        self.assertEqual(self.timeline.montages[0].snapshot, 'snapshot')

    def test_event_edit_only_invalidates_its_montage(self):
        before = ui.snapshot(self.timeline)
        edited = copy.deepcopy(before)
        edited['montages'][0]['events'][0]['start'] = 6.25
        edited['montages'][0]['events'][0]['end'] = 6.25
        edited['montages'][0]['events'][1]['end'] = 13
        ui.apply(self.timeline, before, edited)
        player, weapon = self.timeline.montages
        self.assertFalse(player.reviewed)
        self.assertTrue(weapon.reviewed)
        self.assertEqual((player.events[0].name, player.events[0].index, player.events[0].track),
                         ('sound', 4, 2))
        self.assertEqual((player.events[0].start, player.events[1].end), (6.25, 13))

    def test_end_and_invalid_or_concurrent_edit(self):
        before = ui.snapshot(self.timeline)
        edited = copy.deepcopy(before)
        edited['end'] = 15
        with self.assertRaises(ValueError):
            ui.apply(self.timeline, before, edited)
        self.assertEqual(ui.snapshot(self.timeline), before)
        edited['end'] = 40
        ui.apply(self.timeline, before, edited)
        self.assertTrue(all(not m.reviewed for m in self.timeline.montages))
        with self.assertRaises(ValueError):
            ui.apply(self.timeline, before, edited)

    def test_nested_clips_allowed_and_invalid_states_rejected(self):
        edited = ui.snapshot(self.timeline)
        edited['stages'][1]['start'], edited['stages'][1]['end'] = 2, 8
        self.assertEqual(ui.validate(edited), '')
        edited = ui.snapshot(self.timeline)
        edited['montages'][0]['events'][1]['end'] = 8
        self.assertIn('states', ui.validate(edited))

    @contextmanager
    def native_editor(self):
        cls = ui.ARSENAL_OT_RecipeTimeline
        bpy.utils.unregister_class(cls)
        # Background Blender has no invoke event; execute the same entry point natively.
        cls.execute = lambda operator, context: operator.invoke(context, None)
        bpy.utils.register_class(cls)
        session = None
        window = bpy.context.window
        area = next(area for area in window.screen.areas if area.type == 'VIEW_3D')
        region = next(region for region in area.regions if region.type == 'WINDOW')
        try:
            with bpy.context.temp_override(window=window, area=area, region=region):
                with patch.object(editor, 'begin_recipe_live_preview', return_value=None):
                    self.assertEqual(bpy.ops.anim.arsenal_recipe_timeline(
                        'EXEC_DEFAULT', recipe_name='Reload'), {'RUNNING_MODAL'})
                session = ui._RecipeTimelineSession._instances[-1]
                yield session._operator, session
        finally:
            if session is not None:
                session._cancel()
            if 'bl_rna' in cls.__dict__:
                bpy.utils.unregister_class(cls)
            del cls.execute
            bpy.utils.register_class(cls)

    def test_native_operator_cancel_and_commit_release_callbacks(self):
        for key in ('ESC', 'RET'):
            with self.subTest(key=key), self.native_editor() as (operator, session):
                callback = session._draw
                session._data['stages'][0]['start'] = 1
                self.assertEqual(operator.modal(bpy.context, SimpleNamespace(type=key, value='PRESS')),
                                 {'CANCELLED'} if key == 'ESC' else {'FINISHED'})
                self.assertIsNone(session._handle)
                self.assertIsNone(session._timer)
                self.assertNotIn(session, ui._RecipeTimelineSession._instances)
                callback()
                self.assertEqual(self.timeline.stages[0].start, 0 if key == 'ESC' else 1)

    def test_native_unregister_cleans_session_before_rna_is_removed(self):
        with self.native_editor() as (operator, session):
            callback = session._draw
            bpy.utils.unregister_class(ui.ARSENAL_OT_RecipeTimeline)
            with self.assertRaises(ReferenceError):
                operator.recipe_name
            callback()
            self.assertTrue(session._closed)
            self.assertIsNone(session._handle)
            self.assertIsNone(session._timer)
            self.assertNotIn(session, ui._RecipeTimelineSession._instances)

    def test_draw_after_native_operator_removal_cancels_orphan_once(self):
        scene = bpy.context.scene
        saved_frame = scene.frame_current, scene.frame_subframe
        try:
            scene.frame_set(9, subframe=0.5)
            with self.native_editor() as (operator, session):
                callback = session._draw
                handle, timer = session._handle, session._timer
                self.assertIsNotNone(handle)
                self.assertIsNotNone(timer)
                scene.frame_set(20)
                self.timeline.montages[0].reviewed = False
                cls = ui.ARSENAL_OT_RecipeTimeline
                with patch.object(cls, 'unregister', classmethod(lambda cls: None)):
                    bpy.utils.unregister_class(cls)
                with self.assertRaises(ReferenceError):
                    operator.recipe_name
                with patch.object(bpy.types.SpaceView3D, 'draw_handler_remove',
                                  wraps=bpy.types.SpaceView3D.draw_handler_remove) as remove, \
                        patch.object(editor, 'finish_recipe_live_preview',
                                     wraps=editor.finish_recipe_live_preview) as finish, \
                        patch('builtins.print') as report:
                    callback()
                    callback()
                remove.assert_called_once_with(handle, 'WINDOW')
                finish.assert_called_once_with(None, commit=False)
                report.assert_called_once()
                self.assertIn('has been removed', report.call_args.args[0])
                self.assertTrue(session._closed)
                self.assertIsNone(session._handle)
                self.assertIsNone(session._timer)
                self.assertNotIn(session, ui._RecipeTimelineSession._instances)
                self.assertEqual((scene.frame_current, scene.frame_subframe), (9, 0.5))
                self.assertTrue(self.timeline.montages[0].reviewed)
        finally:
            scene.frame_set(saved_frame[0], subframe=saved_frame[1])

    def test_draw_error_releases_native_operator_resources_and_stops_modal(self):
        with self.native_editor() as (operator, session):
            with patch.object(session, '_draw_contents', side_effect=RuntimeError('draw failed')) as draw:
                session._draw()
                session._draw()
            draw.assert_called_once()
            self.assertIsNone(session._handle)
            self.assertIsNone(session._timer)
            self.assertEqual(operator.modal(bpy.context, SimpleNamespace(type='TIMER')), {'CANCELLED'})

    def viewport_editor(self):
        cls = ui._RecipeTimelineSession
        window = bpy.context.window
        area = next(area for area in window.screen.areas if area.type == 'VIEW_3D')
        region = next(region for region in area.regions if region.type == 'WINDOW')
        instance = SimpleNamespace(
            _window=window, _space=area.spaces.active, _area=area, _region=region,
            _scene=bpy.context.scene, recipe_name='Reload',
            _data=ui.snapshot(self.timeline), _original=ui.snapshot(self.timeline),
            _scroll=0, _drag=None, _message='', _live=None, _cancel=Mock(), report=Mock())
        for name in ('_rows', '_layout', '_modal', '_sync_viewport'):
            setattr(instance, name, MethodType(getattr(cls, name), instance))
        return instance

    def test_modal_dispatch_accepts_real_blender_area_collection(self):
        instance = self.viewport_editor()
        with bpy.context.temp_override(window=instance._window, area=instance._area, region=instance._region):
            event = SimpleNamespace(type='TIMER', value='NOTHING', mouse_x=0, mouse_y=0)
            self.assertEqual(ui._RecipeTimelineSession.modal(instance, bpy.context, event), {'RUNNING_MODAL'})
        instance._cancel.assert_not_called()

    def test_maximise_and_restore_keep_editor_bound_to_same_viewport(self):
        instance = self.viewport_editor()
        window, original_area, original_region = instance._window, instance._area, instance._region
        original_screen = window.screen
        cls = ui._RecipeTimelineSession
        try:
            with bpy.context.temp_override(window=window, area=original_area, region=original_region):
                shortcut = SimpleNamespace(type='SPACE', value='PRESS', ctrl=True)
                self.assertEqual(cls.modal(instance, bpy.context, shortcut), {'PASS_THROUGH'})
                bpy.ops.screen.screen_full_area()
            maximised = next(area for area in window.screen.areas if area.type == 'VIEW_3D')
            self.assertNotEqual(maximised, original_area)
            for area in (maximised, original_area):
                region = next(region for region in area.regions if region.type == 'WINDOW')
                with bpy.context.temp_override(window=window, area=area, region=region):
                    event = SimpleNamespace(type='TIMER', value='NOTHING', mouse_x=0, mouse_y=0)
                    self.assertEqual(cls.modal(instance, bpy.context, event), {'RUNNING_MODAL'})
                    self.assertEqual(instance._area, area)
                    self.assertEqual(instance._region, region)
                    with patch.object(ui, '_rect') as rectangles, patch.object(ui, '_text'), \
                            patch.object(ui.gpu.state, 'blend_set'):
                        cls._draw_contents(instance)
                        rectangles.assert_called()
                    left, right, top, _bottom, _visible, extent, _rows = instance._layout()
                    stage = instance._data['stages'][0]
                    start = stage['start']
                    midpoint = (start + stage['end']) / 2
                    x = ui.frame_x(midpoint, left, right - left, extent) + region.x
                    moved = ui.frame_x(midpoint + 1, left, right - left, extent) + region.x
                    for kind, value, mouse_x in [('LEFTMOUSE', 'PRESS', x),
                                                  ('MOUSEMOVE', 'NOTHING', moved),
                                                  ('LEFTMOUSE', 'RELEASE', moved)]:
                        event = SimpleNamespace(type=kind, value=value, mouse_x=mouse_x,
                                                mouse_y=region.y + top - 15, shift=False)
                        self.assertEqual(cls.modal(instance, bpy.context, event), {'RUNNING_MODAL'})
                    self.assertEqual(stage['start'], start + 1)
                    if area == maximised:
                        bpy.ops.screen.screen_full_area()
            instance._cancel.assert_not_called()
        finally:
            if window.screen != original_screen:
                area = next(area for area in window.screen.areas if area.type == 'VIEW_3D')
                with bpy.context.temp_override(window=window, area=area):
                    bpy.ops.screen.screen_full_area()

    def test_modal_type_error_cancels_and_reports_instead_of_leaving_overlay(self):
        instance = self.viewport_editor()
        instance._modal = Mock(side_effect=TypeError('bad event'))
        with bpy.context.temp_override(window=instance._window, area=instance._area, region=instance._region):
            result = ui._RecipeTimelineSession.modal(instance, bpy.context, SimpleNamespace(type='TIMER'))
        self.assertEqual(result, {'CANCELLED'})
        instance._cancel.assert_called_once()
        self.assertIn('bad event', instance.report.call_args.args[1])

    def test_modal_drag_cancel_and_commit(self):
        cls = ui._RecipeTimelineSession

        def editor():
            result = SimpleNamespace(
                _data=ui.snapshot(self.timeline), _original=ui.snapshot(self.timeline),
                _scene=bpy.context.scene, recipe_name='Reload',
                _region=SimpleNamespace(x=0, y=0, width=900, height=600),
                _area=SimpleNamespace(tag_redraw=Mock()), _scroll=0, _drag=None,
                _message='', _cleanup=Mock())
            result._rows = MethodType(cls._rows, result)
            result._layout = MethodType(cls._layout, result)
            result._cancel = MethodType(cls._cancel, result)
            return result

        def event(kind, value='PRESS', x=0, y=0):
            return SimpleNamespace(type=kind, value=value, mouse_x=x, mouse_y=y, shift=False)

        for finish in ('ESC', 'RET'):
            instance = editor()
            left, right, top, _bottom, _visible, extent, _rows = instance._layout()
            x = ui.frame_x(5, left, right - left, extent)
            x2 = ui.frame_x(7, left, right - left, extent)
            y = top - 15
            cls._modal(instance, None, event('LEFTMOUSE', x=x, y=y))
            cls._modal(instance, None, event('MOUSEMOVE', 'NOTHING', x2, y))
            cls._modal(instance, None, event('LEFTMOUSE', 'RELEASE', x2, y))
            self.assertEqual(self.timeline.stages[0].start, 0)
            result = cls._modal(instance, None, event(finish))
            self.assertEqual(result, {'CANCELLED'} if finish == 'ESC' else {'FINISHED'})
            instance._cleanup.assert_called_once()
            if finish == 'ESC':
                self.assertTrue(all(m.reviewed for m in self.timeline.montages))
            else:
                self.assertEqual(self.timeline.stages[0].start, 2)
                self.assertTrue(all(not m.reviewed for m in self.timeline.montages))

    def test_modal_end_marker_and_state_edge(self):
        cls = ui._RecipeTimelineSession
        instance = SimpleNamespace(
            _data=ui.snapshot(self.timeline), _original=ui.snapshot(self.timeline),
            _scene=bpy.context.scene, recipe_name='Reload',
            _region=SimpleNamespace(x=0, y=0, width=900, height=600),
            _area=SimpleNamespace(tag_redraw=Mock()), _scroll=0, _drag=None,
            _message='', _cleanup=Mock())
        instance._rows = MethodType(cls._rows, instance)
        instance._layout = MethodType(cls._layout, instance)

        def drag(start, stop, y):
            left, right, _top, _bottom, _visible, extent, _rows = instance._layout()
            x1 = ui.frame_x(start, left, right - left, extent)
            x2 = ui.frame_x(stop, left, right - left, extent)
            for kind, value, x in [('LEFTMOUSE', 'PRESS', x1),
                                   ('MOUSEMOVE', 'NOTHING', x2),
                                   ('LEFTMOUSE', 'RELEASE', x2)]:
                cls._modal(instance, None, SimpleNamespace(
                    type=kind, value=value, mouse_x=x, mouse_y=y, shift=False))

        top = instance._layout()[2]
        drag(30, 32, top + 10)
        drag(5, 6, top - 75)
        drag(12, 14, top - 105)
        data = instance._data
        self.assertEqual(data['end'], 32)
        self.assertEqual(data['montages'][0]['events'][0]['start'], 6)
        self.assertEqual(data['montages'][0]['events'][1]['end'], 14)
        self.assertEqual(self.timeline.end_frame, 30)
        result = cls._modal(instance, None, SimpleNamespace(type='RET', value='PRESS'))
        self.assertEqual(result, {'FINISHED'})
        self.assertEqual(self.timeline.end_frame, 32)
        self.assertEqual(self.timeline.montages[0].events[1].end, 14)
        instance._cleanup.assert_called_once()

    def test_cancel_restores_original_review_fingerprint(self):
        state = bpy.context.scene.arsenal_families
        montage = self.timeline.montages[0]
        original = ui.snapshot(self.timeline)
        signature = montage.review_signature
        action = bpy.data.actions.new('Changed source action')
        try:
            slot = state.slots.add()
            slot.name = slot.key = 'out'
            slot.action = action
            montage.reviewed = False
            instance = SimpleNamespace(_scene=bpy.context.scene, recipe_name='Reload',
                                       _original=original, _cleanup=Mock())
            ui._RecipeTimelineSession._cancel(instance)
            self.assertTrue(montage.reviewed)
            self.assertEqual(montage.review_signature, signature)
            instance._cleanup.assert_called_once()
            self.assertNotEqual(recipe_events.review_digest(bpy.context.scene, self.timeline), signature)
        finally:
            state.slots.clear()
            bpy.data.actions.remove(action)

    def test_cancel_cleans_up_after_addon_scene_property_is_removed(self):
        instance = SimpleNamespace(_scene=SimpleNamespace(), recipe_name='Reload',
                                   _original={}, _cleanup=Mock())
        ui._RecipeTimelineSession._cancel(instance)
        instance._cleanup.assert_called_once()

    def test_scrub_ruler_uses_elapsed_quarter_frames_and_cancel_restores_time(self):
        scene = bpy.context.scene
        scene.frame_set(9, subframe=0.5)
        cls = ui._RecipeTimelineSession
        instance = SimpleNamespace(
            _data=ui.snapshot(self.timeline), _original=ui.snapshot(self.timeline),
            _original_frame=(9, 0.5), _live=None,
            _scene=scene, recipe_name='Reload',
            _region=SimpleNamespace(x=0, y=0, width=900, height=600),
            _area=SimpleNamespace(tag_redraw=Mock()), _scroll=0, _drag=None,
            _message='', _cleanup=Mock())
        instance._rows = MethodType(cls._rows, instance)
        instance._layout = MethodType(cls._layout, instance)
        instance._scrub = MethodType(cls._scrub, instance)
        instance._cancel = MethodType(cls._cancel, instance)
        left, right, _top, bottom, _visible, extent, _rows = instance._layout()
        x = ui.frame_x(4.25, left, right - left, extent)
        cls._modal(instance, None, SimpleNamespace(type='LEFTMOUSE', value='PRESS',
                                                  mouse_x=x, mouse_y=bottom - 10, shift=False))
        self.assertEqual((scene.frame_current, scene.frame_subframe), (5, 0.25))
        cls._modal(instance, None, SimpleNamespace(type='ESC', value='PRESS'))
        self.assertEqual((scene.frame_current, scene.frame_subframe), (9, 0.5))

    def test_debounced_preview_cache_source_change_and_cleanup(self):
        scene = bpy.context.scene
        bpy.ops.object.armature_add()
        rig = bpy.context.object
        rig.animation_data_create()
        source = bpy.data.actions.new('Live preview source')
        rig.animation_data.action = source
        rig.keyframe_insert(data_path='location', frame=1)
        slot = scene.arsenal_families.slots.add()
        slot.name = slot.key = 'out'
        slot.action = source
        before = (scene.frame_current, scene.frame_subframe, scene.frame_start, scene.frame_end,
                  scene.render.fps, scene.render.fps_base)
        session = editor._LiveRecipePreview(scene, rig, 'Reload')
        built = []

        def build(*_args):
            action = source.copy()
            built.append(action)
            return action, action.slots[0]

        try:
            with patch.object(editor, '_build_recipe_preview', side_effect=build), \
                    patch.object(editor.export, 'rest_unkeyed_channels'), \
                    patch.object(editor.time, 'monotonic', return_value=10) as clock:
                session.request()
                session._tick()
                self.assertEqual(len(built), 0)
                clock.return_value = 10.3
                session._tick()
                session._tick()
                self.assertEqual(len(built), 1)
                self.assertEqual(rig.animation_data.action, built[0])
                self.timeline.montages[0].events[0].start = 6
                session.request()
                clock.return_value = 10.6
                session._tick()
                self.assertEqual(len(built), 1, 'Notify changes do not change the generated action')
                curves = recipe_events.review_digest(scene, self.timeline)
                source.frame_end = 12
                source.use_frame_range = True
                self.assertNotEqual(recipe_events.review_digest(scene, self.timeline), curves)
                session._tick()
                self.assertEqual(len(built), 2)
                self.assertEqual(rig.animation_data.action, built[1])
                self.timeline.stages[0].end = 0
                session.request()
                session._tick()
                self.assertIsNone(rig.animation_data.action)
                self.assertIn('Preview unavailable', session.status)
        finally:
            session.close()
            self.assertFalse(bpy.app.timers.is_registered(session._timer))
            self.assertEqual(rig.animation_data.action, source)
            self.assertEqual((scene.frame_current, scene.frame_subframe, scene.frame_start, scene.frame_end,
                              scene.render.fps, scene.render.fps_base), before)
            scene.arsenal_families.slots.clear()
            armature = rig.data
            bpy.data.objects.remove(rig, do_unlink=True)
            bpy.data.armatures.remove(armature)
            bpy.data.actions.remove(source)

    def test_numeric_change_requests_only_matching_active_recipe(self):
        scene = bpy.context.scene
        session = SimpleNamespace(name='Reload', request=Mock())
        with patch.dict(editor._recipe_previews, {scene.as_pointer(): session}, clear=True):
            editor.recipe_timing_changed(scene, 'Other')
            session.request.assert_not_called()
            editor.recipe_timing_changed(scene, 'Reload')
            session.request.assert_called_once_with()

    def test_preview_builder_composes_buffered_stage_order_without_mutating_timeline(self):
        scene = bpy.context.scene
        state = scene.arsenal_families
        bpy.ops.object.armature_add()
        rig = bpy.context.object
        actions = []
        saved_fps = scene.render.fps, scene.render.fps_base
        try:
            for name, value in [('remove_mag', 1), ('insert_mag', 2)]:
                action = bpy.data.actions.new(name)
                actions.append(action)
                rig.animation_data_create()
                rig.animation_data.action = action
                bone = rig.pose.bones[0]
                bone.location.x = value
                bone.keyframe_insert('location', frame=1)
                bone.keyframe_insert('location', frame=5)
            pairs = [('reload_tactical', 'player_reload_tactical', 'weapon_reload_tactical')]
            families.refresh(scene, rig, pairs)
            with patch.object(editor.export, 'fbx_frame_rate', return_value=30), \
                    patch.object(editor.export, 'fbx_take_duration', return_value=1.4):
                families.refresh_timelines(scene, pairs)
            timeline = state.timelines['reload_tactical']
            before = ui.snapshot(timeline)
            changed = copy.deepcopy(before)
            changed['stages'][0]['start'], changed['stages'][0]['end'] = 15, 30
            changed['stages'][1]['start'], changed['stages'][1]['end'] = 0, 20
            self.assertEqual(ui.validate(changed), '')
            with patch.object(editor.export.importer, '_scan_library', return_value=(pairs, [], [], [])):
                action, slot = editor._build_recipe_preview(scene, rig, 'reload_tactical', changed)
            actions.append(action)
            self.assertEqual(ui.snapshot(timeline), before)
            rig.animation_data.action, rig.animation_data.action_slot = action, slot
            scene.frame_set(1)
            self.assertAlmostEqual(rig.pose.bones[0].location.x, 2)
            self.assertEqual(tuple(action.frame_range), (1, 43))
        finally:
            scene.render.fps, scene.render.fps_base = saved_fps
            state.timelines.clear()
            state.slots.clear()
            armature = rig.data
            bpy.data.objects.remove(rig, do_unlink=True)
            bpy.data.armatures.remove(armature)
            for action in actions:
                bpy.data.actions.remove(action)

    def test_modal_preview_cancel_restores_previous_preview_and_time(self):
        scene = bpy.context.scene
        bpy.ops.object.armature_add()
        rig = bpy.context.object
        rig.animation_data_create()
        source = bpy.data.actions.new('Prior preview source')
        rig.animation_data.action = source
        rig.keyframe_insert(data_path='location', frame=1)
        scene.frame_set(4, subframe=0.5)
        made = []

        def build(*_args):
            action = source.copy()
            made.append(action)
            return action, action.slots[0]

        try:
            with patch.object(editor.export, 'find_export_rig', return_value=(rig, None)), \
                    patch.object(editor, '_build_recipe_preview', side_effect=build), \
                    patch.object(editor.export, 'rest_unkeyed_channels'), \
                    patch.object(editor.time, 'monotonic', return_value=10) as clock:
                parent = editor.begin_recipe_live_preview(scene, 'Reload', None)
                clock.return_value = 10.3
                parent._tick()
                prior = rig.animation_data.action
                scene.frame_set(7, subframe=0.25)
                child = editor.begin_recipe_live_preview(scene, 'Reload', ui.snapshot(self.timeline))
                clock.return_value = 10.6
                child._tick()
                self.assertNotEqual(rig.animation_data.action, prior)
                scene.frame_set(15)
                editor.finish_recipe_live_preview(child, commit=False)
                self.assertEqual(rig.animation_data.action, prior)
                self.assertEqual((scene.frame_current, scene.frame_subframe), (7, 0.25))
                self.assertFalse(bpy.app.timers.is_registered(child._timer))
                self.assertTrue(bpy.app.timers.is_registered(parent._timer))
                child = editor.begin_recipe_live_preview(scene, 'Reload', ui.snapshot(self.timeline))
                editor.finish_recipe_live_preview(child, commit=True)
                self.assertEqual(child.action, prior)
                editor.clear_recipe_live_preview(scene)
                self.assertEqual(rig.animation_data.action, source)
                self.assertEqual((scene.frame_current, scene.frame_subframe), (4, 0.5))
        finally:
            editor.clear_recipe_live_preview(scene)
            armature = rig.data
            bpy.data.objects.remove(rig, do_unlink=True)
            bpy.data.armatures.remove(armature)
            bpy.data.actions.remove(source)


if __name__ == '__main__':
    result = unittest.main(argv=[__file__], exit=False).result
    if not result.wasSuccessful():
        raise SystemExit(1)
