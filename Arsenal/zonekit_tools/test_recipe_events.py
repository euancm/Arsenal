"""Blender --background --factory-startup --python-exit-code 1 --python this_file."""

import base64
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import bpy

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parents[2]))

import stalker2_arsenal as addon
from stalker2_arsenal import animation_families as families, recipe_events, export_animation as export, export_unreal
from Arsenal.zonekit_tools import test_montage_timing as fixtures
from Arsenal.zonekit_tools.test_unreal_setup import setup


class RecipeEventTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registered_here = not hasattr(bpy.types.Scene, 'arsenal_families')
        if cls.registered_here:
            addon.register()

    @classmethod
    def tearDownClass(cls):
        if cls.registered_here:
            addon.unregister()

    def setUp(self):
        self.scene = bpy.context.scene
        self.state = self.scene.arsenal_families
        self.state.timelines.clear()
        self.state.slots.clear()
        self.state.initialized, self.state.enabled = True, True
        self.state.edit_event_timing = True
        self.timeline = self.state.timelines.add()
        self.timeline.name, self.timeline.fps, self.timeline.end_frame = 'reload_tactical', 30, 60
        self.timeline.active = True
        self.timeline.binding = json.dumps(['player', 'weapon', []])
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.file = Path(self.folder.name) / 'TestMod' / 'Content' / 'MG_reload.uasset'
        self.file.parent.mkdir(parents=True)
        data, package = fixtures.MontageTimingTests().fixture(rate=1.5)
        self.file.write_bytes(data)
        self.original = data
        for mock in (patch.object(recipe_events.uasset_patch, 'Package', side_effect=package),
                     patch.object(export, 'mod_mount', return_value='/TestMod'),
                     patch.object(recipe_events, 'targets', return_value={'player': '/TestMod/Sequence'})):
            mock.start()
            self.addCleanup(mock.stop)

    def tearDown(self):
        self.state.timelines.clear()
        self.state.initialized = False
        self.state.edit_event_timing = False

    def test_default_reuses_existing_events_without_capture_review_or_mutating_saved_edits(self):
        self.state.property_unset('edit_event_timing')
        self.assertFalse(self.state.edit_event_timing)
        self.timeline.customized = True
        self.timeline.baseline = '{}'
        stage = self.timeline.stages.add()
        stage.start, stage.end = 0, 40
        recipe = SimpleNamespace(name=self.timeline.name, timeline=self.timeline)
        render = self.scene.render
        self.addCleanup(setattr, render, 'fps', render.fps)
        self.addCleanup(setattr, render, 'fps_base', render.fps_base)
        render.fps, render.fps_base = 30, 1
        with patch.object(recipe_events, 'payloads', side_effect=AssertionError('Ignored events must not be read')):
            self.assertEqual(families.recipe_timing(self.scene, recipe),
                             {'layout': [(0, 40)], 'hold_end_poses': [False], 'end_frame': 60})
            montage = recipe_events.load_montage(self.scene, self.timeline, self.file)
            montage.snapshot, montage.source_data = 'pending old capture', 'pending old bytes'
            montage.events[0].start, montage.events[0].end = 100, 200
            self.assertEqual(families.recipe_timing(self.scene, recipe)['end_frame'], 60)
            self.assertEqual(export_unreal.recipe_montages(self.scene, ['/TestMod/Sequence']), {})
        self.assertEqual((montage.snapshot, montage.source_data), ('pending old capture', 'pending old bytes'))
        self.assertEqual((montage.events[0].start, montage.events[0].end), (100, 200))
        self.assertFalse(montage.reviewed)
        settings = self.scene.stalker2_animation_importer
        self.addCleanup(setattr, settings, 'animation_root', settings.animation_root)
        settings.animation_root = self.folder.name
        (Path(self.folder.name) / recipe_events.CATALOGUE_FILE).write_text('unfinished catalogue', encoding='utf-8')
        self.assertEqual(recipe_events.load_setup_events(self.scene), 0)
        self.assertEqual(self.file.read_bytes(), self.original)

    def setup_catalogue(self):
        settings = self.scene.stalker2_animation_importer
        self.addCleanup(setattr, settings, 'animation_root', settings.animation_root)
        settings.animation_root = self.folder.name
        config = {'mod': 'TestMod', 'weapon': 'newgun', 'export_dir': self.folder.name}
        plan = {'selection': {'montages': ['donor']},
                'copies': [('donor', '', '/TestMod/MG_reload')]}
        with patch.object(setup, 'load_patcher', return_value=recipe_events.uasset_patch), \
                patch.object(setup, 'mod_file', return_value=str(self.file)):
            path = setup.export_recipe_montages(plan, config)
        identity = patch.object(export, 'weapon_name', return_value='newgun')
        identity.start()
        self.addCleanup(identity.stop)
        return Path(path)

    def test_setup_capture_loads_on_refresh_preserves_edits_and_keeps_default_export_working(self):
        path = self.setup_catalogue()
        keys = ['core:remove_mag', 'core:insert_mag']
        self.timeline.binding = json.dumps(['player', 'weapon', keys])
        for index, key in enumerate(keys):
            action = bpy.data.actions.new(key)
            self.addCleanup(bpy.data.actions.remove, action)
            slot = self.state.slots.add()
            slot.name = slot.key = key
            slot.action, slot.active = action, True
            stage = self.timeline.stages.add()
            stage.slot_key, stage.start, stage.end = key, index * 30, (index + 1) * 30
        self.timeline.baseline = json.dumps(families.timeline_values(self.timeline))
        pairs = [(self.timeline.name, 'player', 'weapon')]
        render = self.scene.render
        self.addCleanup(setattr, render, 'fps', render.fps)
        self.addCleanup(setattr, render, 'fps_base', render.fps_base)
        render.fps, render.fps_base = 30, 1
        families.refresh_timelines(self.scene, pairs)
        montage = self.timeline.montages['/TestMod/MG_reload']
        self.assertEqual(base64.b64decode(montage.source_data), self.original)
        self.assertEqual(self.file.read_bytes(), self.original)
        self.assertTrue(montage.automatic)
        self.assertFalse(montage.reviewed)
        self.assertAlmostEqual(montage.events[0].start, 22.5)
        recipe = SimpleNamespace(name=self.timeline.name, timeline=self.timeline)
        families.recipe_timing(self.scene, recipe)
        default = export_unreal.recipe_montages(self.scene, ['/TestMod/Sequence'])
        self.assertEqual(default[montage.name]['source_package_digest'],
                         json.loads(montage.snapshot)['source_package_digest'])
        self.assertAlmostEqual(default[montage.name]['events'][0]['start'], 22.5 / 30 / 1.5)
        self.assertFalse(montage.reviewed)
        self.timeline.stages[0].end = 29
        with self.assertRaisesRegex(ValueError, 'review'):
            families.recipe_timing(self.scene, recipe)
        self.timeline.stages[0].end = 30
        montage.events[0].start = 12
        self.assertFalse(montage.automatic)
        with self.assertRaisesRegex(ValueError, 'review'):
            export_unreal.recipe_montages(self.scene, ['/TestMod/Sequence'])
        montage.reviewed = True
        exported = export_unreal.recipe_montages(self.scene, ['/TestMod/Sequence'])
        self.assertAlmostEqual(exported[montage.name]['events'][0]['start'], 12 / 30 / 1.5)
        catalogue = json.loads(path.read_text(encoding='utf-8'))
        catalogue['montages'][0]['source_data'] = 'changed catalogue must not replace an existing capture'
        path.write_text(json.dumps(catalogue), encoding='utf-8')
        families.refresh_timelines(self.scene, pairs)
        self.assertEqual(len(self.timeline.montages), 1)
        self.assertEqual(montage.events[0].start, 12)
        self.assertTrue(montage.reviewed)
        self.assertEqual(base64.b64decode(montage.source_data), self.original)
        for slot in self.state.slots:
            slot.action = None

    def test_setup_capture_rejects_wrong_identity_bad_payload_and_shared_assets(self):
        path = self.setup_catalogue()
        original = json.loads(path.read_text(encoding='utf-8'))
        for field, value in [('mod', 'OtherMod'), ('weapon', 'othergun'), ('version', 2),
                             ('source_data', '!invalid base64!'), ('package', '/Game/SharedMontage')]:
            with self.subTest(field=field):
                catalogue = json.loads(json.dumps(original))
                if field in ('source_data', 'package'):
                    catalogue['montages'][0][field] = value
                else:
                    catalogue[field] = value
                path.write_text(json.dumps(catalogue), encoding='utf-8')
                with self.assertRaises(ValueError):
                    recipe_events.load_setup_events(self.scene)
                self.assertEqual(len(self.timeline.montages), 0)

    def test_older_setup_exports_still_allow_manual_capture(self):
        settings = self.scene.stalker2_animation_importer
        self.addCleanup(setattr, settings, 'animation_root', settings.animation_root)
        settings.animation_root = self.folder.name
        self.assertEqual(recipe_events.load_setup_events(self.scene), 0)
        montage = recipe_events.load_montage(self.scene, self.timeline, self.file)
        self.assertFalse(montage.automatic)
        self.assertEqual(base64.b64decode(montage.source_data), self.original)

    def test_capture_is_read_only_scales_native_rates_and_exports_reviewed_positions(self):
        montage = recipe_events.load_montage(self.scene, self.timeline, self.file)
        self.assertEqual(self.file.read_bytes(), self.original)
        self.assertEqual(base64.b64decode(montage.source_data), self.original)
        self.assertAlmostEqual(montage.events[0].start, 22.5, places=5)
        self.assertAlmostEqual(montage.events[0].end, 37.5, places=5)
        with self.assertRaisesRegex(ValueError, 'review'):
            recipe_events.payloads(self.scene, self.timeline, require_complete=True)
        montage.events[0].start, montage.events[0].end = 12, 30
        montage.reviewed = True
        entries = recipe_events.payloads(self.scene, self.timeline, require_complete=True)
        payload = entries['/TestMod/MG_reload']
        self.assertAlmostEqual(payload['events'][0]['start'], 12 / 30 / 1.5)
        self.assertAlmostEqual(payload['events'][0]['end'], 30 / 30 / 1.5)
        self.assertEqual(payload['length'], 2)
        self.assertEqual(export_unreal.recipe_montages(self.scene, ['/TestMod/Sequence']), entries)
        self.assertEqual(export_unreal.recipe_montages(self.scene, []), {})
        saved = str(Path(self.folder.name) / 'recipe.blend')
        bpy.ops.wm.save_as_mainfile(filepath=saved, copy=True)
        with bpy.data.libraries.load(saved, link=False) as (_available, loaded):
            loaded.scenes = [self.scene.name]
        restored = loaded.scenes[0]
        self.addCleanup(bpy.data.scenes.remove, restored)
        saved_montage = restored.arsenal_families.timelines[self.timeline.name].montages[0]
        self.assertEqual(saved_montage.source_data, montage.source_data)
        self.assertEqual(saved_montage.snapshot, montage.snapshot)
        self.assertEqual(saved_montage.review_signature, montage.review_signature)
        self.assertTrue(saved_montage.reviewed)
        self.assertEqual(saved_montage.events[0].end, 30)
        with patch.object(addon.variant_editor, 'recipe_timing_changed') as changed:
            montage.events[0].end = 33
            self.assertFalse(montage.reviewed)
            montage.reviewed = True
            self.timeline.end_frame = 66
            self.assertFalse(montage.reviewed)
            self.assertEqual(changed.call_count, 2)
            changed.assert_called_with(self.scene, self.timeline.name)
        self.assertEqual(self.file.read_bytes(), self.original)

    def test_capture_rejects_shared_or_unrelated_assets_and_incomplete_event_pairs(self):
        with self.assertRaisesRegex(ValueError, 'Content'):
            recipe_events.load_montage(self.scene, self.timeline, Path(self.folder.name) / 'Shared.uasset')
        with patch.object(recipe_events, 'targets', return_value={'weapon': '/TestMod/Other'}):
            with self.assertRaisesRegex(ValueError, 'does not reference'):
                recipe_events.load_montage(self.scene, self.timeline, self.file)
        montage = recipe_events.load_montage(self.scene, self.timeline, self.file)
        montage.reviewed = True
        with patch.object(recipe_events, 'targets', return_value={
                'player': '/TestMod/Sequence', 'weapon': '/TestMod/WeaponSequence'}):
            with self.assertRaisesRegex(ValueError, 'weapon'):
                recipe_events.payloads(self.scene, self.timeline, require_complete=True)
        montage.events[0].end = montage.events[0].start
        montage.reviewed = True
        with self.assertRaisesRegex(ValueError, 'invalid time'):
            recipe_events.payloads(self.scene, self.timeline)

    def test_source_action_edits_require_another_event_review(self):
        action = bpy.data.actions.new('RecipeEventSource')
        self.addCleanup(bpy.data.actions.remove, action)
        action_slot = action.slots.new('OBJECT', 'Source')
        strip = action.layers.new('Source').strips.new(type='KEYFRAME')
        curve = strip.channelbag(action_slot, ensure=True).fcurves.new(data_path='location', index=0)
        curve.keyframe_points.insert(1, 0)
        curve.keyframe_points.insert(31, 1)
        slot = self.state.slots.add()
        slot.name = slot.key = 'reload:remove_mag'
        slot.action = action
        stage = self.timeline.stages.add()
        stage.slot_key, stage.start, stage.end = slot.key, 0, 60
        montage = recipe_events.load_montage(self.scene, self.timeline, self.file)
        montage.reviewed = True
        recipe_events.payloads(self.scene, self.timeline)
        curve.keyframe_points[1].co.y = 2
        with self.assertRaisesRegex(ValueError, 'source actions changed'):
            recipe_events.payloads(self.scene, self.timeline)
        self.assertFalse(montage.reviewed)
        montage.reviewed = True
        recipe_events.payloads(self.scene, self.timeline)
        slot.action = None


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0]])
