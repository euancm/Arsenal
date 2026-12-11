"""Plain-Python end-to-end serialized recipe notify import and repeat-import checks."""

import base64
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock, patch

from . import test_animation_import as imports, test_montage_timing as fixtures


runtime = imports.runtime


class RecipeMontageImportTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.content = self.root / 'TestMod' / 'Content'
        self.content.mkdir(parents=True)
        self.file = self.content / 'MG_reload.uasset'
        self.original, package_factory = fixtures.MontageTimingTests().fixture()
        self.file.write_bytes(self.original)
        self.patcher = fixtures.patcher

        def package(data):
            result = package_factory(data)
            result.referenced_packages = lambda: [('/TestMod/Sequence', [])]
            return result

        mock = patch.object(self.patcher, 'Package', side_effect=package)
        mock.start()
        self.addCleanup(mock.stop)
        self.entry = {
            'source_data': base64.b64encode(self.original).decode('ascii'),
            'source_package_digest': hashlib.sha256(self.original).hexdigest(),
            'sequence': '/TestMod/Sequence', 'length': 2,
            'events': [{'start': 0.3, 'end': 0.7}]}
        self.manifest = {
            'game_root': '/TestMod', 'weapon': 'test', 'animations': {'player': ['Sequence.fbx'], 'weapon': []},
            'retimed_sequences': ['/TestMod/Sequence'], 'recipe_montages': {'/TestMod/MG_reload': self.entry}}
        self.sequence = imports.Properties(path='/TestMod/Sequence', length=2)
        self.montage = imports.Properties(path='/TestMod/MG_reload')
        self.montage.get_first_anim_reference = lambda: self.sequence
        self.montage.get_play_length = lambda: self.patcher.MontageTiming(self.file.read_bytes()).length
        self.setup = SimpleNamespace(
            load_patcher=lambda: self.patcher,
            mod_file=lambda package, _mod: str(self.content / (package.rsplit('/', 1)[-1] + '.uasset')),
            reload_packages=Mock(return_value=True))
        self.importer = runtime.Importer.__new__(runtime.Importer)
        self.importer.manifest = self.manifest
        self.importer.base_dir = str(self.root / 'Export')
        self.importer.counts = {}
        self.importer.setup_module = lambda: self.setup
        self.importer.mod_assets = Mock(return_value={'montage': {'fixture': '/TestMod/MG_reload'}})
        self.importer.library = SimpleNamespace(
            load_asset=lambda package: self.sequence if package == '/TestMod/Sequence' else self.montage,
            save_loaded_asset=Mock(return_value=True))
        native = SimpleNamespace(
            log=Mock(),
            AnimSequence=imports.Properties,
            EditorLoadingAndSavingUtils=SimpleNamespace(get_dirty_content_packages=lambda: []),
            AnimationLibrary=SimpleNamespace(
                get_montage_slot_names=lambda _asset: ['NativeSlot'],
                get_animation_notify_events=lambda _asset: []))
        mock = patch.object(runtime, 'unreal', native)
        mock.start()
        self.addCleanup(mock.stop)

    def test_explicit_events_apply_at_equal_length_and_repeat_from_original_without_drift(self):
        self.importer.preflight_recipe_montages()
        self.assertTrue(self.importer.retime_recipe_montage(self.montage))
        first = self.file.read_bytes()
        timing = self.patcher.MontageTiming(first)
        event, end = timing.events[0]
        self.assertAlmostEqual(timing.scalar(event, 'LinkValue', 'FloatProperty'), 0.3)
        self.assertAlmostEqual(timing.scalar(end, 'LinkValue', 'FloatProperty'), 0.7)
        self.assertEqual(timing.scalar(event, 'NotifyName', 'NameProperty'), 'WeaponAction')
        self.assertTrue(self.importer.retime_recipe_montage(self.montage))
        self.assertEqual(self.file.read_bytes(), first)
        self.entry['events'] = [{'start': 0.6, 'end': 1.2}]
        self.assertTrue(self.importer.retime_recipe_montage(self.montage))
        timing = self.patcher.MontageTiming(self.file.read_bytes())
        self.assertAlmostEqual(timing.scalar(timing.events[0][0], 'LinkValue', 'FloatProperty'), 0.6)
        self.assertEqual(timing.length, 2)
        state = self.content.parent / 'Arsenal' / 'recipe_timing.json'
        self.assertEqual(json.loads(state.read_text())['/TestMod/MG_reload']['source'],
                         self.entry['source_package_digest'])

    def test_reuse_mode_retimes_multisegment_montage_without_captures_or_explicit_event_positions(self):
        original, package_factory = fixtures.MontageTimingTests().fixture(count=2)

        def package(data):
            result = package_factory(data)
            result.referenced_packages = lambda: [('/TestMod/Sequence', [])]
            return result

        self.file.write_bytes(original)
        self.manifest['recipe_montages'] = {}
        self.importer.mod_assets.return_value = {'montage': {
            'fixture': '/TestMod/Animations/test/MG_reload'}, 'collection': {}}
        self.importer.repoint_montage = Mock(return_value=False)
        self.importer.sync_attachment_notifies = Mock(return_value=False)
        with patch.object(self.patcher, 'Package', side_effect=package):
            self.importer.preflight_recipe_montages()
            self.importer.update_montages()
            first = self.file.read_bytes()
            timing = self.patcher.MontageTiming(first)
            self.assertEqual(timing.lengths, [2, 2])
            self.assertEqual(timing.length, 4)
            event, end = timing.events[0]
            self.assertAlmostEqual(timing.scalar(event, 'LinkValue', 'FloatProperty'), 0.75)
            self.assertAlmostEqual(timing.scalar(end, 'LinkValue', 'FloatProperty'), 1.25)
            self.assertEqual(timing.scalar(event, 'NotifyName', 'NameProperty'), 'WeaponAction')
            self.importer.update_montages()
            self.assertEqual(self.file.read_bytes(), first)
        self.assertFalse((self.content.parent / 'Arsenal' / 'recipe_timing.json').exists())

    def test_external_edits_and_dirty_packages_are_rejected_before_save(self):
        self.file.write_bytes(self.original + b'artist changes')
        with self.assertRaisesRegex(RuntimeError, 'changed outside'):
            self.importer.preflight_recipe_montages()
        self.assertEqual(self.file.read_bytes(), self.original + b'artist changes')
        self.importer.library.save_loaded_asset.assert_not_called()
        self.file.write_bytes(self.original)
        dirty = SimpleNamespace(get_name=lambda: '/TestMod/MG_reload')
        with patch.object(runtime.unreal.EditorLoadingAndSavingUtils, 'get_dirty_content_packages',
                          return_value=[dirty]):
            with self.assertRaisesRegex(RuntimeError, 'pending ZoneKit edits'):
                self.importer.preflight_recipe_montages()

    def test_failed_native_reload_rolls_back_original_and_does_not_accept_new_fingerprint(self):
        self.setup.reload_packages.side_effect = [False, True]
        with self.assertRaisesRegex(RuntimeError, 'Original package restored'):
            self.importer.retime_recipe_montage(self.montage)
        self.assertEqual(self.file.read_bytes(), self.original)
        self.assertFalse((self.content.parent / 'Arsenal' / 'recipe_timing.json').exists())

    def test_another_montage_using_the_sequence_requires_its_own_capture(self):
        other = self.content / 'MG_other.uasset'
        other.write_bytes(self.original)
        self.importer.mod_assets.return_value = {'montage': {
            'fixture': '/TestMod/MG_reload', 'other': '/TestMod/MG_other'}}
        with self.assertRaisesRegex(RuntimeError, 'also uses a custom-timed sequence'):
            self.importer.preflight_recipe_montages()
        self.importer.library.save_loaded_asset.assert_not_called()
        self.assertEqual(self.file.read_bytes(), self.original)
        self.assertEqual(other.read_bytes(), self.original)
        self.importer.mod_assets.assert_called_once_with(entire_mount=True)

    def test_explicit_montage_outside_standard_folder_is_applied_by_verified_sequence(self):
        self.importer.mod_assets.return_value = {'montage': {}, 'collection': {}}
        self.importer.repoint_montage = Mock(return_value=False)
        self.importer.sync_attachment_notifies = Mock(return_value=False)
        self.importer.update_montages()
        timing = self.patcher.MontageTiming(self.file.read_bytes())
        self.assertAlmostEqual(timing.scalar(timing.events[0][0], 'LinkValue', 'FloatProperty'), 0.3)

    def test_invalid_fingerprint_or_foreign_montage_is_rejected(self):
        invalid = dict(self.entry, source_package_digest='0' * 64)
        with self.assertRaisesRegex(RuntimeError, 'fingerprint'):
            runtime.validate_recipe_montages(dict(self.manifest, recipe_montages={'/TestMod/MG_reload': invalid}))
        with self.assertRaisesRegex(RuntimeError, 'mod-owned'):
            runtime.validate_recipe_montages(dict(self.manifest, recipe_montages={'/Game/MG_reload': self.entry}))


if __name__ == '__main__':
    unittest.main()
