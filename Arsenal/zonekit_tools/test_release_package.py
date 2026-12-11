"""python -m unittest Arsenal.zonekit_tools.test_release_package

Set ARSENAL_UNREALPAK to ZoneKit's UnrealPak.exe to include disposable native-pak tests.
The tests do not cook, read or modify an installed mod.
"""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).parents[1] / 'stalker2_arsenal' / 'release_package.py'
spec = importlib.util.spec_from_file_location('release_package', SOURCE)
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)
NATIVE = os.environ.get('ARSENAL_UNREALPAK')


class ReleaseFixture:
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='arsenal-release-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = self.root / 'ZoneKit' / 'Stalker2' / 'Stalker2.uproject'
        self.project.parent.mkdir(parents=True)
        self.project.write_text('{}')
        self.descriptor = self.project.parent / 'Mods' / 'TestMod' / 'TestMod.uplugin'
        self.descriptor.parent.mkdir(parents=True)
        self.data = {'Mod': True, 'Description': 'Keep this', 'Plugins': [
            {'Name': 'Unrelated', 'Enabled': True},
            {'Name': 'PP_weapon_framework', 'Enabled': True, 'Activate': True, 'Custom': 17}]}
        self.descriptor.write_text(json.dumps(self.data))
        self.config = {'project': str(self.project), 'descriptor': str(self.descriptor)}
        self.tool = self.project.parent.parent / 'Engine' / 'Binaries' / 'Win64' / 'UnrealPak.exe'
        self.tool.parent.mkdir(parents=True)
        self.tool.touch()
        self.stage = self.project.parent / 'SavedMods' / 'Staged' / 'TestMod' / 'Windows'
        self.stage.mkdir(parents=True)
        self.addCleanup(patch.stopall)
        patch.object(release, 'ensure_idle').start()


class ReleaseTests(ReleaseFixture, unittest.TestCase):
    def test_refuses_missing_output_signed_packages_incomplete_pairs_and_wrong_owner(self):
        with self.assertRaisesRegex(RuntimeError, 'First run Package Mod'):
            release.prepare_release(self.config)
        (self.stage / 'TestMod-NewContent.pak').write_bytes(b'pak')
        for name, message in [('data.sig', 'Signed'), ('data.utoc', 'Incomplete IoStore')]:
            with self.subTest(name=name):
                part = self.stage / name
                part.write_bytes(b'data')
                with self.assertRaisesRegex(RuntimeError, message):
                    release.prepare_release(self.config)
                part.unlink()
        outside = self.root / 'TestMod.uplugin'
        outside.write_text(json.dumps(self.data))
        with self.assertRaisesRegex(RuntimeError, 'mod-owned'):
            release.prepare_release(dict(self.config, descriptor=str(outside)))

    def test_rejects_disabled_editor_dependency_without_changing_it(self):
        self.data['Plugins'][1]['Enabled'] = False
        self.descriptor.write_text(json.dumps(self.data))
        before = self.descriptor.read_bytes()
        with self.assertRaisesRegex(RuntimeError, 'editor framework dependency enabled'):
            release.prepare_release(self.config)
        self.assertEqual(self.descriptor.read_bytes(), before)

    def test_native_failure_cannot_create_a_ready_release_and_preserves_originals(self):
        package = self.stage / 'TestMod-NewContent.pak'
        package.write_bytes(b'original')
        before = self.descriptor.read_bytes()
        with patch.object(release, 'rewrite_pak', side_effect=RuntimeError('native failure')):
            with self.assertRaisesRegex(RuntimeError, 'native failure'):
                release.prepare_release(self.config)
        self.assertEqual(package.read_bytes(), b'original')
        self.assertEqual(self.descriptor.read_bytes(), before)
        self.assertFalse(list((self.descriptor.parent / 'Arsenal' / 'Releases').iterdir()))
        self.assertFalse((self.descriptor.parent / 'Arsenal' / 'prepare_release.lock').exists())

    def test_missing_descriptor_or_source_changes_prevent_promotion(self):
        package = self.stage / 'TestMod-NewContent.pak'
        package.write_bytes(b'original')

        def fake_rewrite(_tool, source, target, *_args):
            target.write_bytes(source.read_bytes())
            source.write_bytes(b'changed')
            return 1

        with patch.object(release, 'rewrite_pak', return_value=0):
            with self.assertRaisesRegex(RuntimeError, 'exactly one'):
                release.prepare_release(self.config)
        with patch.object(release, 'rewrite_pak', side_effect=fake_rewrite):
            with self.assertRaisesRegex(RuntimeError, 'changed during preparation'):
                release.prepare_release(self.config)
        self.assertFalse(list((self.descriptor.parent / 'Arsenal' / 'Releases').iterdir()))

    def test_native_error_text_with_zero_exit_is_failure_and_logged(self):
        result = subprocess.CompletedProcess([], 0, 'LogPakFile: Error: broken', '')
        log = self.root / 'native.log'
        with patch.object(release.subprocess, 'CREATE_NO_WINDOW', 0, create=True), \
                patch.object(release.subprocess, 'run', return_value=result):
            with self.assertRaisesRegex(RuntimeError, 'Native archive tool failed'):
                release.run_tool(self.tool, ['-List'], log)
        self.assertIn('broken', log.read_text())

    def test_partial_override_only_output_is_not_promoted(self):
        (self.stage / 'TestMod-OverrideContent.pak').write_bytes(b'partial')
        with self.assertRaisesRegex(RuntimeError, 'No completed native NewContent'):
            release.prepare_release(self.config)

    def test_active_cook_and_process_query_failure_block_preparation(self):
        patch.stopall()
        active = subprocess.CompletedProcess([], 0, '{"Name":"UnrealPak.exe","ProcessId":123}', '')
        with patch.object(release.subprocess, 'CREATE_NO_WINDOW', 0, create=True), \
                patch.object(release.subprocess, 'run', return_value=active):
            with self.assertRaisesRegex(RuntimeError, 'still running'):
                release.ensure_idle()
        with patch.object(release.subprocess, 'CREATE_NO_WINDOW', 0, create=True), \
                patch.object(release.subprocess, 'run', side_effect=subprocess.CalledProcessError(1, 'query')):
            with self.assertRaises(subprocess.CalledProcessError):
                release.ensure_idle()

    def test_listing_rejects_traversal_and_duplicate_paths_before_extraction(self):
        for entries in [('../escape',), ('Content/./escape',), ('NUL.cfg',), ('a', 'A')]:
            with self.subTest(entries=entries):
                listing = 'LogPakFile: Display: Listing data.pak with mount point "../../../Stalker2/"\n'
                listing += ''.join(f'LogPakFile: Display: "{entry}" offset: 0\n' for entry in entries)
                listing += f'LogPakFile: Display: {len(entries)} files (10 bytes)\n'
                with patch.object(release, 'run_tool', return_value=listing):
                    with self.assertRaises(RuntimeError):
                        release.pak_listing(self.tool, self.stage / 'data.pak', self.root / 'log')

    def test_install_writes_self_contained_python_script_without_a_cmd_launcher(self):
        before = self.descriptor.read_bytes()
        command = release.install(self.project, self.descriptor, SOURCE.read_text())
        namespace = {'__name__': 'generated_release'}
        exec(compile(command.read_text(), 'generated_release', 'exec'), namespace)
        self.assertEqual(namespace['CONFIG'], self.config)
        self.assertEqual(command.name, 'prepare_release.py')
        self.assertFalse(list(command.parent.glob('*.cmd')))
        self.assertEqual(self.descriptor.read_bytes(), before)

    def test_editor_entry_ignores_host_arguments_without_raising_system_exit(self):
        with patch.dict(sys.modules, {'unreal': object()}), \
                patch.object(sys, 'argv', ['UnrealEditor', '-project=Stalker2.uproject']), \
                patch.object(release, 'CONFIG', self.config), \
                patch.object(release, 'prepare_release', return_value=self.root) as prepare, \
                patch.object(release.os, 'startfile', create=True) as open_folder:
            release.run()
        prepare.assert_called_once_with(self.config)
        open_folder.assert_called_once_with(self.root)

    def test_editor_failure_is_reported_as_an_exception_not_a_success_or_system_exit(self):
        with patch.dict(sys.modules, {'unreal': object()}), \
                patch.object(sys, 'argv', ['UnrealEditor', '-unattended']), \
                patch.object(release, 'CONFIG', self.config), \
                patch.object(release, 'prepare_release', side_effect=RuntimeError('Still cooking')), \
                patch.object(release.os, 'startfile', create=True) as open_folder:
            with self.assertRaisesRegex(RuntimeError, 'FAILED: Still cooking'):
                release.run()
        open_folder.assert_not_called()


@unittest.skipUnless(NATIVE, 'Set ARSENAL_UNREALPAK for disposable native archive checks')
class NativeReleaseTests(ReleaseFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        native_run = release.run_tool
        patch.object(release, 'run_tool', side_effect=lambda _tool, args, log: native_run(
            Path(NATIVE), args, log)).start()

    def make_archive(self, name, files):
        inputs = self.root / (name + '-inputs')
        inputs.mkdir()
        response = self.root / (name + '.txt')
        lines = []
        for index, (destination, content) in enumerate(files.items()):
            source = inputs / str(index)
            source.write_bytes(content)
            lines.append(f'"{source}" "{destination}"\n')
        response.write_text(''.join(lines), encoding='utf-8')
        archive = self.stage / name
        release.run_tool(Path(NATIVE), [archive, f'-Create={response}', '-compress'], self.root / 'create.log')
        return archive

    def test_native_release_preserves_payload_mounts_iostore_and_editor_configuration(self):
        packaged = dict(self.data, Description='Packaged metadata', NativeField=[1, 2, 3])
        target = '../../../Stalker2/Mods/TestMod/TestMod.uplugin'
        cfg = '../../../Stalker2/Mods/TestMod/Content/GameLite/ModGameData/TestMod/ItemPrototypes.cfg'
        new = self.make_archive('TestMod-NewContent.pak', {
            target: json.dumps(packaged).encode(), cfg: b'payload to preserve\n' * 100})
        override = self.make_archive('TestMod-OverrideContent.pak', {
            '../../../Stalker2/Content/test file.cfg': b'untouched override'})
        for suffix in ('.utoc', '.ucas'):
            (self.stage / ('TestMod-NewContent' + suffix)).write_bytes(b'unchanged IoStore companion')
        editor_before = self.descriptor.read_bytes()
        source_before = release.digest(new)
        output = release.prepare_release(self.config)
        self.assertEqual(self.descriptor.read_bytes(), editor_before)
        self.assertEqual(release.digest(new), source_before)
        self.assertEqual(release.digest(output / override.name), release.digest(override))
        extracted = self.root / 'result'
        release.run_tool(Path(NATIVE), [output / new.name, '-Extract', extracted], self.root / 'check.log')
        checked = json.loads((extracted / 'TestMod.uplugin').read_text())
        packaged['Plugins'][1].update(Enabled=False)
        self.assertEqual(checked, packaged)
        self.assertEqual((extracted / 'Content' / 'GameLite' / 'ModGameData' / 'TestMod'
                          / 'ItemPrototypes.cfg').read_bytes(), b'payload to preserve\n' * 100)
        self.assertEqual((output / 'TestMod-NewContent.ucas').read_bytes(), b'unchanged IoStore companion')
        self.assertTrue((output / 'verification.json').is_file())
        second = release.prepare_release(self.config)
        self.assertNotEqual(second, output)
        self.assertTrue(output.is_dir())

    def test_native_wrong_mod_descriptor_fails_without_promoting_output(self):
        self.make_archive('TestMod-NewContent.pak', {
            '../../../Stalker2/Mods/Other/Other.uplugin': json.dumps(self.data).encode()})
        with self.assertRaisesRegex(RuntimeError, 'Unexpected mod descriptor'):
            release.prepare_release(self.config)
        self.assertFalse(list((self.descriptor.parent / 'Arsenal' / 'Releases').iterdir()))

    def test_native_payload_mismatch_blocks_publication(self):
        self.make_archive('TestMod-NewContent.pak', {
            '../../../Stalker2/Mods/TestMod/TestMod.uplugin': json.dumps(self.data).encode(),
            '../../../Stalker2/Mods/TestMod/Content/payload.cfg': b'payload'})
        original = release.extracted_files

        def corrupted_readback(folder, entries):
            hashes = original(folder, entries)
            if folder.name == 'verified':
                hashes['Content/payload.cfg'] = '0' * 64
            return hashes

        with patch.object(release, 'extracted_files', side_effect=corrupted_readback):
            with self.assertRaisesRegex(RuntimeError, 'payload verification failed'):
                release.prepare_release(self.config)
        self.assertFalse(list((self.descriptor.parent / 'Arsenal' / 'Releases').iterdir()))


if __name__ == '__main__':
    unittest.main()
