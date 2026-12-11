"""Run with Python: verify animation and localisation imports without starting ZoneKit."""
import copy
import importlib.util
import json
from pathlib import Path
import re
from types import SimpleNamespace
import unittest
import tempfile
from unittest.mock import Mock, mock_open, patch


path = Path(__file__).parents[1] / 'stalker2_arsenal' / 'unreal_import.py'
spec = importlib.util.spec_from_file_location('arsenal_unreal_import', path)
runtime = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runtime)


class IncrementalImportTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.content = self.root / 'Mod' / 'Content'
        self.content.mkdir(parents=True)
        self.source = self.root / 'T.png'
        self.source.write_bytes(b'source')
        self.package = '/TestMod/T'
        self.destination = self.content / 'T.uasset'
        self.dirty = set()
        self.settings = {'kind': 'texture'}
        self.asset = SimpleNamespace(get_class=lambda: SimpleNamespace(get_path_name=lambda: '/Script/Engine.Texture2D'))
        self.library = SimpleNamespace(
            does_asset_exist=lambda package: (self.content / (package.rsplit('/', 1)[-1] + '.uasset')).is_file(),
            load_asset=lambda package: self.asset)
        self.importer = runtime.Importer.__new__(runtime.Importer)
        self.importer.library = self.library
        self.importer.manifest = {'game_root': '/TestMod'}
        self.importer.overwrite = False
        self.importer.counts = {}
        self.importer.import_settings = lambda task: self.settings
        self.importer.tools = SimpleNamespace(import_asset_tasks=Mock(side_effect=self.import_files))
        self.reload_cache()

    def reload_cache(self):
        self.importer.import_cache = runtime.ImportCache(
            str(self.content), '/TestMod', self.library, lambda: self.dirty, 'code', 'engine')

    def import_files(self, tasks):
        for task in tasks:
            self.destination.write_bytes(b'imported ' + self.source.read_bytes())
            task.set_editor_property('imported_object_paths', [self.package + '.T'])

    def task(self):
        return Properties(filename=str(self.source), destination_path='/TestMod', destination_name='T',
                          options=None, factory=None, imported_object_paths=[])

    def run_import(self):
        return self.importer.import_tasks([self.task()])

    def test_texture_with_blender_suffix_imports_and_links_to_valid_package(self):
        relative = '_Stalker_2/weapons/pistol/p_viper/Textures/SM_smg_vip_D.png.png'
        manifest = {
            'game_root': '/TestMod',
            'textures': [{'file': relative, 'kind': 'D'}],
            'materials': [{'name': 'Body', 'textures': {'D': 'SM_smg_vip_D.png'}}],
            'static_meshes': [], 'animations': {'player': [], 'weapon': []},
        }
        plan = runtime.build_plan(manifest, str(self.root))
        filename, folder, name, _kind = plan['textures'][0]
        self.assertEqual(name, 'SM_smg_vip_D_png')
        self.assertEqual(plan['materials'][0][1]['D'], f'{folder}/{name}')
        self.source = Path(filename)
        self.source.parent.mkdir(parents=True)
        self.source.write_bytes(b'source')
        self.package = f'{folder}/{name}'
        self.destination = self.content.joinpath(*self.package[len('/TestMod/'):].split('/')).with_suffix('.uasset')
        self.destination.parent.mkdir(parents=True)
        self.library.does_asset_exist = lambda package: package == self.package and self.destination.is_file()
        task = lambda: Properties(filename=filename, destination_path=folder, destination_name=name,
                                  options=None, factory=None, imported_object_paths=[])
        self.importer.import_tasks([task()])
        self.assertTrue(self.destination.is_file())
        self.importer.commit_import_cache()
        self.reload_cache()
        self.assertEqual(self.importer.import_tasks([task()]), [self.package])
        self.assertEqual(self.importer.tools.import_asset_tasks.call_count, 1)

    def test_texture_names_that_sanitize_to_same_package_are_rejected(self):
        manifest = {
            'game_root': '/TestMod',
            'textures': [{'file': 'Textures/A.png.png', 'kind': 'D'},
                         {'file': 'Textures/A_png.png', 'kind': 'N'}],
            'materials': [], 'static_meshes': [], 'animations': {'player': [], 'weapon': []},
        }
        with self.assertRaisesRegex(RuntimeError, 'A.png.png.*A_png.png'):
            runtime.build_plan(manifest, str(self.root))

    def test_material_names_that_sanitize_to_same_package_are_rejected(self):
        manifest = {
            'game_root': '/TestMod', 'textures': [],
            'materials': [{'name': 'stalker original viper', 'textures': {}},
                          {'name': 'stalker_original_viper', 'textures': {}}],
            'static_meshes': [], 'animations': {'player': [], 'weapon': []},
        }
        with self.assertRaisesRegex(RuntimeError, 'stalker original viper.*stalker_original_viper'):
            runtime.build_plan(manifest, str(self.root))

    def test_keeps_unchanged_import_after_final_updates_and_restores_deleted_destination(self):
        self.run_import()
        self.destination.write_bytes(b'final texture settings')
        self.importer.commit_import_cache()
        self.reload_cache()
        self.assertEqual(self.run_import(), [self.package])
        self.assertEqual(self.importer.tools.import_asset_tasks.call_count, 1)
        self.destination.unlink()
        self.run_import()
        self.assertEqual(self.importer.tools.import_asset_tasks.call_count, 2)
        self.assertTrue(self.destination.is_file())

    def test_source_settings_dirty_packages_and_output_sidecars_invalidate(self):
        self.run_import()
        self.importer.commit_import_cache()
        for change in (
                lambda: self.source.write_bytes(b'edited source'),
                lambda: self.settings.update(kind='normal'),
                lambda: (self.content / 'T.ubulk').write_bytes(b'new bulk data'),
                lambda: self.dirty.add(self.package)):
            before = self.importer.tools.import_asset_tasks.call_count
            change()
            self.run_import()
            self.assertEqual(self.importer.tools.import_asset_tasks.call_count, before + 1)
            self.dirty.clear()
            self.importer.commit_import_cache()

    def test_overwrite_bypasses_cache_and_deleted_cache_is_unverified(self):
        self.run_import()
        self.importer.commit_import_cache()
        self.importer.overwrite = True
        self.run_import()
        self.assertEqual(self.importer.tools.import_asset_tasks.call_count, 2)
        self.importer.overwrite = False
        Path(self.importer.import_cache.path).unlink()
        self.reload_cache()
        self.run_import()
        self.assertEqual(self.importer.tools.import_asset_tasks.call_count, 3)

    def test_missing_sources_block_before_import_even_when_destination_exists(self):
        self.run_import()
        self.importer.commit_import_cache()
        self.source.unlink()
        self.importer.plan = {'textures': [(str(self.source), '/TestMod', 'T', 'D')]}
        with self.assertRaisesRegex(RuntimeError, 'Export All'):
            self.importer.validate_sources()
        self.assertEqual(self.importer.tools.import_asset_tasks.call_count, 1)

    def test_failed_import_does_not_publish_cache_and_changing_source_blocks_commit(self):
        self.run_import()
        self.importer.commit_import_cache()
        before = Path(self.importer.import_cache.path).read_bytes()
        self.source.write_bytes(b'new source')
        self.importer.tools.import_asset_tasks.side_effect = RuntimeError('Import failed')
        with self.assertRaisesRegex(RuntimeError, 'Import failed'):
            self.run_import()
        self.assertEqual(before, Path(self.importer.import_cache.path).read_bytes())
        self.importer.tools.import_asset_tasks.side_effect = self.import_files
        self.run_import()
        self.source.write_bytes(b'changed during import')
        with self.assertRaisesRegex(RuntimeError, 'changed during import'):
            self.importer.commit_import_cache()
        self.assertEqual(before, Path(self.importer.import_cache.path).read_bytes())

    def test_fbx_settings_include_the_resolved_mod_skeleton_and_factory(self):
        skeleton_path = '/TestMod/SK_Probe_Skeleton'
        (self.content / 'SK_Probe_Skeleton.uasset').write_bytes(b'skeleton')
        skeleton = SimpleNamespace(get_path_name=lambda: skeleton_path + '.SK_Probe_Skeleton')
        fields = dict(automated_import_should_detect_type=False, mesh_type_to_import='animation',
                      import_mesh=False, import_as_skeletal=False, import_animations=True,
                      import_materials=False, import_textures=False, create_physics_asset=False,
                      skeleton=skeleton, anim_sequence_import_data=Properties(
                          preserve_local_transform=True, use_default_sample_rate=False, custom_sample_rate=0))
        task = self.task()
        task.set_editor_property('options', Properties(**fields))
        task.set_editor_property('factory', SimpleNamespace(
            get_class=lambda: SimpleNamespace(get_path_name=lambda: '/Script/UnrealEd.FbxFactory')))
        api = SimpleNamespace(SystemLibrary=SimpleNamespace(
            get_console_variable_bool_value=lambda name: False))
        with patch.object(runtime, 'unreal', api):
            first = runtime.Importer.import_settings(self.importer, task)
            (self.content / 'SK_Probe_Skeleton.uasset').write_bytes(b'changed skeleton')
            second = runtime.Importer.import_settings(self.importer, task)
        self.assertNotEqual(first, second)
        self.assertEqual(first['factory'], '/Script/UnrealEd.FbxFactory')
        self.assertEqual(first['skeleton'], skeleton_path)


class MeshFreeDonorTests(unittest.TestCase):
    source = """TemplateWeapon : struct.begin
   SID = TemplateWeapon
   ParentValue = 1
struct.end
TemplatePistol : struct.begin {refkey=TemplateWeapon}
   SID = TemplatePistol
   WeaponType = EWeaponType::Pistol
struct.end
GunUDP_HG : struct.begin {refkey=TemplatePistol}
   SID = GunUDP_HG
   SpecialValue = retained
   Nested : struct.begin {bskipref}
      [0] = retained
   struct.end
   WeaponStaticMeshParts : struct.begin
      [0] : struct.begin
         MeshPath = DonorSlide
      struct.end
   struct.end
   AfterMesh : struct.begin
      NestedValue = still_retained
   struct.end
struct.end
"""
    export = """// Arsenal mesh-free donor: GunUDP_HG
GunCustom_HG : struct.begin {refkey=GunCustom_HG_ArsenalMeshFreeBase}
   SID = GunCustom_HG
   WeaponStaticMeshParts : struct.begin {bskipref}
      [0] : struct.begin
         MeshPath = CustomSlide
      struct.end
   struct.end
struct.end
"""

    def test_creates_private_donor_without_static_parts(self):
        result = runtime.mesh_free_general_setup(self.export, self.source)
        self.assertIn('GunCustom_HG_ArsenalMeshFreeBase_Ancestor0 : struct.begin\n'
                      '   SID = GunCustom_HG_ArsenalMeshFreeBase_Ancestor0\n'
                      '   ParentValue = 1', result)
        self.assertIn('GunCustom_HG_ArsenalMeshFreeBase_Ancestor1 : struct.begin '
                      '{refkey=GunCustom_HG_ArsenalMeshFreeBase_Ancestor0}\n'
                      '   SID = GunCustom_HG_ArsenalMeshFreeBase_Ancestor1\n'
                      '   WeaponType = EWeaponType::Pistol', result)
        self.assertIn('GunCustom_HG_ArsenalMeshFreeBase : struct.begin '
                      '{refkey=GunCustom_HG_ArsenalMeshFreeBase_Ancestor1}', result)
        self.assertIn('SID = GunCustom_HG_ArsenalMeshFreeBase', result)
        self.assertNotIn('refurl=@BaseGame', result)
        self.assertNotIn('SID = TemplateWeapon', result)
        self.assertNotIn('SID = TemplatePistol', result)
        self.assertIn('SpecialValue = retained', result)
        self.assertIn('Nested : struct.begin {bskipref}', result)
        self.assertIn('NestedValue = still_retained', result)
        self.assertNotIn('DonorSlide', result)
        self.assertIn('MeshPath = CustomSlide', result)
        self.assertEqual(result.count('WeaponStaticMeshParts : struct.begin'), 1)

    def test_donor_without_parent_has_no_private_ancestors(self):
        source = self.source.replace('GunUDP_HG : struct.begin {refkey=TemplatePistol}',
                                     'GunUDP_HG : struct.begin')
        result = runtime.mesh_free_general_setup(self.export, source)
        self.assertIn('GunCustom_HG_ArsenalMeshFreeBase : struct.begin\n'
                      '   SID = GunCustom_HG_ArsenalMeshFreeBase', result)
        self.assertNotIn('_Ancestor', result)
        self.assertNotIn('DonorSlide', result)

    def test_rejects_missing_donor_and_ancestor_meshes(self):
        with self.assertRaisesRegex(RuntimeError, 'donor'):
            runtime.mesh_free_general_setup(self.export, self.source.replace('GunUDP_HG :', 'GunOther :'))
        source = self.source.replace('   ParentValue = 1', '   WeaponStaticMeshParts : struct.begin\n'
                                      '   struct.end')
        with self.assertRaisesRegex(RuntimeError, 'ancestor'):
            runtime.mesh_free_general_setup(self.export, source)
        source = self.source.replace('TemplateWeapon : struct.begin',
                                     'TemplateWeapon : struct.begin {refkey=TemplatePistol}')
        with self.assertRaisesRegex(RuntimeError, 'Circular'):
            runtime.mesh_free_general_setup(self.export, source)

    def test_import_prepares_every_exported_weapon_without_touching_sources(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            project = root / 'Project'
            donor = project / 'Content' / 'GameLite' / 'GameData' / 'WeaponData' / 'WeaponGeneralSetupPrototypes.cfg'
            donor.parent.mkdir(parents=True)
            donor.write_text(self.source, encoding='utf-8')
            export = root / 'Export'
            source_folder = (export / 'GameLite' / 'ModGameData' / 'TestMod' / 'WeaponData'
                             / 'WeaponGeneralSetupPrototypes')
            source_folder.mkdir(parents=True)
            first = source_folder / 'First.cfg'
            second = source_folder / 'Second.cfg'
            first.write_text(self.export, encoding='utf-8')
            second.write_text(self.export.replace('GunCustom_HG', 'GunSecond_HG'), encoding='utf-8')
            target = root / 'ModContent'
            target.mkdir()
            importer = runtime.Importer.__new__(runtime.Importer)
            importer.base_dir = str(export)
            importer.manifest = {'game_root': '/TestMod', 'weapon': 'first'}
            importer.mod_content_folder = Mock(return_value=str(target))
            importer.counts = {}
            api = SimpleNamespace(Paths=SimpleNamespace(project_dir=lambda: str(project)))
            with patch.object(runtime, 'unreal', api), patch.object(runtime, 'log'):
                importer.copy_game_data()
            for path, sid in ((first, 'GunCustom_HG'), (second, 'GunSecond_HG')):
                output = (target / 'GameLite' / path.relative_to(export / 'GameLite')).read_text(encoding='utf-8')
                self.assertIn(f'{sid}_ArsenalMeshFreeBase : struct.begin', output)
                self.assertNotIn('DonorSlide', output)
                self.assertIn('CustomSlide', output)
                self.assertNotIn('_ArsenalMeshFreeBase : struct.begin', path.read_text(encoding='utf-8'))
            self.assertEqual(donor.read_text(encoding='utf-8'), self.source)

    def test_invalid_export_is_rejected_before_copying_any_cfg(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            project = root / 'Project'
            donor = project / 'Content' / 'GameLite' / 'GameData' / 'WeaponData' / 'WeaponGeneralSetupPrototypes.cfg'
            donor.parent.mkdir(parents=True)
            donor.write_text(self.source, encoding='utf-8')
            export = root / 'Export'
            source_folder = (export / 'GameLite' / 'ModGameData' / 'TestMod' / 'WeaponData'
                             / 'WeaponGeneralSetupPrototypes')
            source_folder.mkdir(parents=True)
            (source_folder / 'Invalid.cfg').write_text(self.export.replace('GunUDP_HG', 'Unknown'),
                                                      encoding='utf-8')
            target = root / 'ModContent'
            target.mkdir()
            importer = runtime.Importer.__new__(runtime.Importer)
            importer.base_dir = str(export)
            importer.manifest = {'game_root': '/TestMod', 'weapon': 'first'}
            importer.mod_content_folder = Mock(return_value=str(target))
            importer.counts = {}
            api = SimpleNamespace(Paths=SimpleNamespace(project_dir=lambda: str(project)))
            with patch.object(runtime, 'unreal', api), self.assertRaisesRegex(RuntimeError, 'donor'):
                importer.copy_game_data()
            self.assertFalse((target / 'GameLite').exists())


class Properties:
    def __init__(self, **values):
        self.values = values

    def set_editor_property(self, name, value):
        self.values[name] = value

    def set_editor_properties(self, values):
        self.values.update(values)

    def get_editor_property(self, name):
        return self.values[name]

    def get_name(self):
        return self.values['path'].rsplit('/', 1)[-1]

    def get_path_name(self):
        return self.values['path']

    def get_play_length(self):
        return self.values['length']


class LocalizationText(Properties):
    def __init__(self, **values):
        super().__init__(SID='', LanguagesToLocalizedStrings={})
        self.values.update(values)

    def export_text(self):
        return json.dumps(self.values, ensure_ascii=False, sort_keys=True)

    def import_text(self, text):
        quoted = r'("(?:[^"\\]|\\.)*")'
        match = re.fullmatch(r'\(SID=' + quoted + r',LanguagesToLocalizedStrings=\((.*)\)\)', text, re.S)
        if not match:
            return False
        languages = {}
        position = 0
        for translation in re.finditer(r'\(([A-Za-z]+),' + quoted + r'\)(?:,|$)', match[2]):
            if translation.start() != position or translation[1] not in (
                    'English', 'French', 'German', 'Russian', 'ChineseSimplified', 'ChineseTraditional',
                    'SpanishEuropean', 'SpanishLatinoAmerican', 'PortugalBrazilian'):
                return False
            member = re.sub(r'(?<!^)(?=[A-Z])', '_', translation[1]).upper()
            languages[f'<LocalizationLanguage.{member}: 0>'] = json.loads(translation[2])
            position = translation.end()
        if position != len(match[2]):
            return False
        self.values.update(SID=json.loads(match[1]), LanguagesToLocalizedStrings=languages)
        return True


class GripStruct(Properties):
    def copy(self):
        return GripStruct(**self.values)

    def export_text(self):
        return json.dumps(self.values, sort_keys=True, default=lambda value: (
            value.export_text() if isinstance(value, GripStruct) else value.get_path_name()))


class GripImportTests(unittest.TestCase):
    def fixture(self):
        class SkeletalMesh(Properties):
            pass

        root = '/TestMod/_STALKER2'
        sequence_path = root + '/Animations/Player/AnimSequences/smg/test/Idle/AS_fp_test_idle_grip'
        collection_path = root + '/Animations/Weapons/smg/test/AnimCollections/AnimCollection_fp_test'
        skeleton_path = root + '/SkeletalMeshes/SK_Stalker'
        skeleton = Properties(path=skeleton_path)
        sequence = Properties(path=sequence_path, additive_anim_type='none', skeleton=skeleton)
        poses = GripStruct(grip_idle=None, grip_aim_idle=None, idle_additive='unchanged additive')
        original = GripStruct(player_weapon_base_poses=poses, player_anim_blueprint='shared player layer')
        collection = Properties(path=collection_path, weapon_animations=original)
        collection.modify = Mock()
        importer = runtime.Importer.__new__(runtime.Importer)
        importer.manifest = {
            'weapon': 'test', 'game_root': '/TestMod', 'grip_pose': sequence_path,
            'player_skeleton': skeleton_path, 'attachments': [{'kind': 'grip', 'sid': 'ShortBarrel'}],
            'animations': {'player': [sequence_path[len('/TestMod/'):] + '.fbx'], 'weapon': []}}
        importer.counts = {}
        assets = {sequence_path: sequence, skeleton_path: skeleton, collection_path: collection}
        importer.library = SimpleNamespace(load_asset=Mock(side_effect=assets.get),
                                           save_loaded_asset=Mock(return_value=True))
        importer.mod_assets = Mock(return_value={'collection': {collection_path.lower(): collection_path}})
        native = SimpleNamespace(AnimSequence=Properties, PlayerFirearmAnimCollection=Properties,
                                 SkeletalMesh=SkeletalMesh,
                                 AdditiveAnimationType=SimpleNamespace(AAT_NONE='none'))
        return importer, sequence, collection, original, native

    def test_grip_montage_roles_are_restricted_to_known_first_person_variants(self):
        root = '/TestMod/_STALKER2/Animations'
        player = root + '/Player/AnimSequences/smg/gun/Reload/MG_fp_gun_reload_tactical'
        weapon = root + '/Weapons/smg/gun/AnimSequences/fp/Reload/MG_gun_fp_reload_increased'
        self.assertEqual(runtime.grip_montage_role(player, 'gun'), ('player', 'reload_tactical'))
        self.assertEqual(runtime.grip_montage_role(weapon, 'gun'), ('weapon', 'reload_increased'))
        self.assertEqual(runtime.grip_montage_role(player.replace('reload_tactical', 'equip'), 'gun'),
                         ('player', 'equip'))
        for path in (player + '_other', player.replace('MG_fp_gun', 'MG_fp_other'),
                     player.replace('reload_tactical', 'reload_renewal'),
                     weapon.replace('Weapons', 'Characters')):
            self.assertIsNone(runtime.grip_montage_role(path, 'gun'))

    def test_missing_grip_curve_uses_scaled_variant_and_preserves_existing(self):
        importer = runtime.Importer.__new__(runtime.Importer)
        importer.manifest = {'game_root': '/TestMod'}
        importer.counts = {}
        importer.library = SimpleNamespace(save_loaded_asset=Mock(return_value=True))
        montage = Properties(path='/TestMod/MG_reload', length=9.2)
        curves = {}
        api = SimpleNamespace(
            get_animation_curve_names=lambda _montage, _type: list(curves),
            add_curve=lambda _montage, name, _type: curves.update({name: ([], [])}),
            add_float_curve_keys=lambda _montage, name, times, values: curves.update({name: (times, values)}),
            get_float_keys=lambda _montage, name: curves[name],
            remove_curve=lambda _montage, name, _remove_skeleton: curves.pop(name))
        native = SimpleNamespace(AnimationLibrary=api, RawCurveTrackTypes=SimpleNamespace(RCT_FLOAT='float'))
        with patch.object(runtime, 'unreal', native), patch.object(runtime, 'log'):
            self.assertTrue(importer.initialize_grip_reload_curve(montage, 'player', 'reload'))
            times, values = curves['left_hand_curve']
            self.assertAlmostEqual(times[2], 6.4833334)
            self.assertEqual(values, [0, 1, 1, 0])
            curves['left_hand_curve'] = ([0.7], [0.42])
            self.assertFalse(importer.initialize_grip_reload_curve(montage, 'player', 'reload'))
        self.assertEqual(curves['left_hand_curve'], ([0.7], [0.42]))
        importer.library.save_loaded_asset.assert_called_once_with(montage, False)

    def test_grip_curve_readback_failure_removes_only_new_curve(self):
        importer = runtime.Importer.__new__(runtime.Importer)
        importer.manifest = {'game_root': '/TestMod'}
        importer.library = SimpleNamespace(save_loaded_asset=Mock(return_value=True))
        montage = Properties(path='/TestMod/MG_reload', length=4.6)
        curves = {'existing': ([1], [1])}
        api = SimpleNamespace(
            get_animation_curve_names=lambda _montage, _type: list(curves),
            add_curve=lambda _montage, name, _type: curves.update({name: ([], [])}),
            add_float_curve_keys=lambda *_args: None,
            get_float_keys=lambda _montage, name: curves[name],
            remove_curve=lambda _montage, name, _remove_skeleton: curves.pop(name))
        native = SimpleNamespace(AnimationLibrary=api, RawCurveTrackTypes=SimpleNamespace(RCT_FLOAT='float'))
        with patch.object(runtime, 'unreal', native), self.assertRaisesRegex(RuntimeError, 'did not read back'):
            importer.initialize_grip_reload_curve(montage, 'player', 'reload')
        self.assertEqual(curves, {'existing': ([1], [1])})
        importer.library.save_loaded_asset.assert_not_called()

    def test_grip_curve_refuses_unowned_and_empty_assets(self):
        importer = runtime.Importer.__new__(runtime.Importer)
        importer.manifest = {'game_root': '/TestMod'}
        importer.library = SimpleNamespace(save_loaded_asset=Mock())
        api = SimpleNamespace(get_animation_curve_names=lambda *_args: [])
        native = SimpleNamespace(AnimationLibrary=api, RawCurveTrackTypes=SimpleNamespace(RCT_FLOAT='float'))
        with patch.object(runtime, 'unreal', native):
            with self.assertRaisesRegex(RuntimeError, 'mod-owned'):
                importer.initialize_grip_reload_curve(Properties(path='/Game/MG_reload', length=4), 'player', 'reload')
            for length in (0, float('nan'), float('inf')):
                with self.subTest(length=length), self.assertRaisesRegex(RuntimeError, 'empty montage'):
                    importer.initialize_grip_reload_curve(
                        Properties(path='/TestMod/MG_reload', length=length), 'player', 'reload')
        importer.library.save_loaded_asset.assert_not_called()

    def test_grip_curve_save_failure_removes_only_new_curve(self):
        importer = runtime.Importer.__new__(runtime.Importer)
        importer.manifest = {'game_root': '/TestMod'}
        importer.library = SimpleNamespace(save_loaded_asset=Mock(return_value=False))
        montage = Properties(path='/TestMod/MG_reload', length=4.6)
        curves = {'existing': ([1], [1])}
        api = SimpleNamespace(
            get_animation_curve_names=lambda _montage, _type: list(curves),
            add_curve=lambda _montage, name, _type: curves.update({name: ([], [])}),
            add_float_curve_keys=lambda _montage, name, times, values: curves.update({name: (times, values)}),
            get_float_keys=lambda _montage, name: curves[name],
            remove_curve=lambda _montage, name, _remove_skeleton: curves.pop(name))
        native = SimpleNamespace(AnimationLibrary=api, RawCurveTrackTypes=SimpleNamespace(RCT_FLOAT='float'))
        with patch.object(runtime, 'unreal', native), self.assertRaisesRegex(RuntimeError, 'could not save'):
            importer.initialize_grip_reload_curve(montage, 'player', 'reload')
        self.assertEqual(curves, {'existing': ([1], [1])})

    def test_reload_initialization_is_gated_by_an_exported_grip(self):
        importer, _sequence, _collection, _original, _native = self.fixture()
        package = '/TestMod/_STALKER2/Animations/Player/AnimSequences/smg/test/Reload/MG_fp_test_reload'
        montage = Properties(path=package)
        importer.mod_assets = Mock(return_value={'montage': {package.lower(): package}, 'collection': {}})
        importer.library.load_asset = Mock(return_value=montage)
        importer.retime_recipe_montage = Mock(return_value=False)
        importer.repoint_montage = Mock(return_value=False)
        importer.sync_attachment_notifies = Mock(return_value=False)
        importer.initialize_grip_reload_curve = Mock(return_value=True)
        importer.create_inspect_montages = Mock()
        with patch.object(runtime, 'log'), patch.object(runtime, 'warn'):
            importer.manifest['grip_pose'] = None
            importer.update_montages()
            importer.initialize_grip_reload_curve.assert_not_called()
            importer.manifest['grip_pose'] = (
                '/TestMod/_STALKER2/Animations/Player/AnimSequences/smg/test/Idle/AS_fp_test_idle_grip')
            importer.update_montages()
        importer.initialize_grip_reload_curve.assert_called_once_with(montage, 'player', 'reload')

    def test_authored_duration_manifest_accepts_only_current_mod_owned_exports(self):
        manifest = {
            'game_root': '/TestMod',
            'animations': {'player': ['Animations/reload.fbx'], 'weapon': ['Weapons/reload.fbx']},
            'retimed_sequences': ['/TestMod/Animations/reload', '/TestMod/Weapons/reload']}
        self.assertEqual(runtime.validate_retimed_sequences(manifest), set(manifest['retimed_sequences']))
        for paths in ('/TestMod/Animations/reload', [None], ['/Game/Animations/reload'],
                      ['/OtherMod/Animations/reload'], ['/TestMod/Animations/stale']):
            with self.subTest(paths=paths), self.assertRaises(RuntimeError):
                runtime.validate_retimed_sequences(dict(manifest, retimed_sequences=paths))
        self.assertEqual(runtime.validate_retimed_sequences({}), set())

    def test_authored_duration_reload_failure_restores_original_package_and_surfaces_error(self):
        importer, sequence, _collection, _original, _native = self.fixture()
        sequence.values['length'] = 1.0
        sequence_path = sequence.get_path_name()
        importer.manifest['retimed_sequences'] = [sequence_path]
        montage = Properties(path='/TestMod/Animations/MG_reload')
        montage.get_first_anim_reference = lambda: sequence
        timing = SimpleNamespace(
            lengths=[4], rates=[1], reference_paths=lambda: [sequence_path], retime=Mock(return_value=b'new'))
        patcher = SimpleNamespace(
            Package=lambda _data: SimpleNamespace(referenced_packages=lambda: [(sequence_path, [])]),
            MontageTiming=lambda _data: timing)
        native = SimpleNamespace(AnimSequence=Properties, AnimationLibrary=SimpleNamespace(
            get_montage_slot_names=lambda _asset: ['NativeSlot'],
            get_animation_notify_events=lambda _asset: []))
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / 'MG_reload.uasset'
            file.write_bytes(b'original')

            def native_save(_asset, _dirty):
                file.write_bytes(b'native save clamped timeline')
                return True

            importer.library.save_loaded_asset.side_effect = native_save
            setup = SimpleNamespace(load_patcher=lambda: patcher, mod_file=lambda *_args: str(file),
                                    reload_packages=Mock(side_effect=[False, True]))
            importer.setup_module = lambda: setup
            importer.base_dir = folder
            with patch.object(runtime, 'unreal', native), self.assertRaisesRegex(RuntimeError, 'could not reload'):
                importer.retime_recipe_montage(montage)
            self.assertEqual(file.read_bytes(), b'original')
            self.assertEqual([call.args for call in importer.library.save_loaded_asset.call_args_list],
                             [(montage, False), (montage, False)])
            self.assertEqual(setup.reload_packages.call_count, 2)
            backups = list((Path(folder) / 'montage_timing_backups').glob('*.bak'))
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].read_bytes(), b'original')
            self.assertFalse(list(Path(folder).glob('*.tmp')))

    def test_grip_requires_configured_attachment_and_exported_owned_player_pose(self):
        importer, *_rest = self.fixture()
        manifest = importer.manifest
        self.assertEqual(runtime.validate_grip_pose(manifest), manifest['grip_pose'])
        for field, value in (('grip_pose', '/Game/Untouched'),
                             ('attachments', []), ('animations', {'player': [], 'weapon': []})):
            invalid = dict(manifest, **{field: value})
            with self.assertRaises(RuntimeError):
                runtime.validate_grip_pose(invalid)
        self.assertIsNone(runtime.validate_grip_pose({}))

    def test_synthetic_weapon_grip_inherits_idle_root_motion_and_is_repeatable(self):
        importer, _player, _collection, _original, native = self.fixture()
        root = '/TestMod/_STALKER2/Animations/Weapons/smg/test/AnimSequences/fp/Idle'
        grip_path, idle_path = root + '/AS_test_fp_idle_grip', root + '/AS_test_fp_idle'
        skeleton = Properties(path='/TestMod/Skeleton')
        grip = Properties(path=grip_path, length=1, skeleton=skeleton, additive_anim_type='none',
                          force_root_lock=False, root_motion_root_lock='ref_pose', enable_root_motion=False)
        idle = Properties(path=idle_path, length=1, skeleton=skeleton, additive_anim_type='none',
                          force_root_lock=True, root_motion_root_lock='ref_pose', enable_root_motion=False)
        importer.manifest['weapon_grip_pose'] = grip_path
        importer.manifest['animations']['weapon'] = [grip_path[len('/TestMod/'):] + '.fbx']
        importer.library.load_asset.side_effect = {grip_path: grip, idle_path: idle}.get
        with patch.object(runtime, 'unreal', native), patch.object(runtime, 'log'):
            importer.update_weapon_grip_pose()
            importer.update_weapon_grip_pose()
        self.assertTrue(grip.get_editor_property('force_root_lock'))
        self.assertEqual(grip.get_editor_property('root_motion_root_lock'), 'ref_pose')
        self.assertFalse(grip.get_editor_property('enable_root_motion'))
        self.assertEqual(grip.get_editor_property('additive_anim_type'), 'none')
        importer.library.save_loaded_asset.assert_called_once_with(grip, False)

    def test_weapon_grip_refuses_unowned_missing_or_incompatible_assets(self):
        importer, _player, _collection, _original, native = self.fixture()
        root = '/TestMod/_STALKER2/Animations/Weapons/smg/test/AnimSequences/fp/Idle'
        grip_path, idle_path = root + '/AS_test_fp_idle_grip', root + '/AS_test_fp_idle'
        skeleton = Properties(path='/TestMod/Skeleton')
        grip = Properties(path=grip_path, length=1, skeleton=skeleton, additive_anim_type='none',
                          force_root_lock=False, root_motion_root_lock='ref_pose', enable_root_motion=False)
        idle = Properties(path=idle_path, length=1, skeleton=skeleton, additive_anim_type='none',
                          force_root_lock=True, root_motion_root_lock='ref_pose', enable_root_motion=False)
        importer.manifest['weapon_grip_pose'] = grip_path
        importer.manifest['animations']['weapon'] = [grip_path[len('/TestMod/'):] + '.fbx']
        assets = {grip_path: grip, idle_path: idle}
        importer.library.load_asset.side_effect = assets.get
        with patch.object(runtime, 'unreal', native):
            for path in ('/Game/Shared', root + '/missing'):
                with self.subTest(path=path), self.assertRaises(RuntimeError):
                    runtime.validate_weapon_grip_pose(dict(importer.manifest, weapon_grip_pose=path))
            with self.assertRaises(RuntimeError):
                runtime.validate_weapon_grip_pose(dict(importer.manifest, grip_pose=None))
            for field, value in (('path', '/Game/Shared'), ('skeleton', Properties()), ('additive_anim_type', 'mesh')):
                with self.subTest(field=field):
                    original = grip.values[field]
                    grip.values[field] = value
                    with self.assertRaises(RuntimeError):
                        importer.update_weapon_grip_pose()
                    grip.values[field] = original
            assets[idle_path] = None
            with self.assertRaises(RuntimeError):
                importer.update_weapon_grip_pose()
        importer.library.save_loaded_asset.assert_not_called()

    def test_weapon_grip_reports_root_motion_readback_and_save_failures(self):
        importer, _player, _collection, _original, native = self.fixture()
        root = '/TestMod/_STALKER2/Animations/Weapons/smg/test/AnimSequences/fp/Idle'
        grip_path, idle_path = root + '/AS_test_fp_idle_grip', root + '/AS_test_fp_idle'
        importer.manifest['weapon_grip_pose'] = grip_path
        importer.manifest['animations']['weapon'] = [grip_path[len('/TestMod/'):] + '.fbx']
        for failure in ('readback', 'save'):
            with self.subTest(failure=failure):
                grip = Properties(path=grip_path, length=1, skeleton='weapon', additive_anim_type='none',
                                  force_root_lock=False, root_motion_root_lock='ref_pose', enable_root_motion=False)
                idle = Properties(path=idle_path, length=1, skeleton='weapon', additive_anim_type='none',
                                  force_root_lock=True, root_motion_root_lock='ref_pose', enable_root_motion=False)
                if failure == 'readback':
                    grip.set_editor_properties = Mock()
                importer.library.load_asset.side_effect = {grip_path: grip, idle_path: idle}.get
                importer.library.save_loaded_asset.reset_mock(return_value=True)
                importer.library.save_loaded_asset.return_value = False
                error = 'Could not configure' if failure == 'readback' else 'Could not save'
                with patch.object(runtime, 'unreal', native), self.assertRaisesRegex(RuntimeError, error):
                    importer.update_weapon_grip_pose()
                if failure == 'readback':
                    importer.library.save_loaded_asset.assert_not_called()

    def test_native_grip_binding_is_detached_repeatable_and_keeps_other_pose_fields(self):
        importer, sequence, collection, original, native = self.fixture()
        before = original.export_text()
        with patch.object(runtime, 'unreal', native), patch.object(runtime, 'log'):
            importer.update_grip_pose()
            importer.update_grip_pose()
        self.assertEqual(original.export_text(), before)
        animations = collection.get_editor_property('weapon_animations')
        poses = animations.get_editor_property('player_weapon_base_poses')
        self.assertIs(poses.get_editor_property('grip_idle'), sequence)
        self.assertIs(poses.get_editor_property('grip_aim_idle'), sequence)
        self.assertEqual(poses.get_editor_property('idle_additive'), 'unchanged additive')
        self.assertEqual(animations.get_editor_property('player_anim_blueprint'), 'shared player layer')
        importer.library.save_loaded_asset.assert_called_once_with(collection)

    def test_failed_grip_readback_or_save_restores_original_collection(self):
        for failure in ('readback', 'save'):
            with self.subTest(failure=failure):
                importer, _sequence, collection, original, native = self.fixture()
                before = original.export_text()
                if failure == 'readback':
                    collection.set_editor_property = Mock()
                else:
                    importer.library.save_loaded_asset.return_value = False
                with patch.object(runtime, 'unreal', native), self.assertRaises(RuntimeError):
                    importer.update_grip_pose()
                self.assertEqual(collection.get_editor_property('weapon_animations').export_text(), before)
                self.assertEqual(original.export_text(), before)

    def test_grip_binding_resolves_the_exported_player_mesh_to_its_skeleton(self):
        importer, sequence, collection, _original, native = self.fixture()
        player_path = importer.manifest['player_skeleton']
        skeleton = sequence.get_editor_property('skeleton')
        skeleton.values['path'] = player_path + '_Skeleton'
        mesh = native.SkeletalMesh(path=player_path, skeleton=skeleton)
        load_asset = importer.library.load_asset.side_effect
        importer.library.load_asset.side_effect = lambda path: mesh if path == player_path else load_asset(path)
        with patch.object(runtime, 'unreal', native), patch.object(runtime, 'log'):
            importer.update_grip_pose()
        poses = collection.get_editor_property('weapon_animations').get_editor_property('player_weapon_base_poses')
        self.assertIs(poses.get_editor_property('grip_idle'), sequence)
        self.assertIs(poses.get_editor_property('grip_aim_idle'), sequence)
        importer.library.save_loaded_asset.assert_called_once_with(collection)

    def test_grip_binding_still_refuses_a_missing_or_different_player_skeleton(self):
        for skeleton in (None, Properties(path='/OtherMod/Skeleton')):
            with self.subTest(skeleton=skeleton):
                importer, sequence, collection, _original, native = self.fixture()
                sequence.values['skeleton'] = skeleton
                with patch.object(runtime, 'unreal', native), self.assertRaisesRegex(
                        RuntimeError, 'does not use the exported player skeleton'):
                    importer.update_grip_pose()
                collection.modify.assert_not_called()
                importer.library.save_loaded_asset.assert_not_called()

    def test_grip_binding_uses_the_same_missing_reference_fallback_as_animation_import(self):
        importer, sequence, collection, _original, native = self.fixture()
        player_path = importer.manifest['player_skeleton']
        skeleton = sequence.get_editor_property('skeleton')
        skeleton.values['path'] = '/Game/_STALKER2/SkeletalMeshes/SK_Stalker'
        load_asset = importer.library.load_asset.side_effect
        importer.library.load_asset.side_effect = lambda path: None if path == player_path else load_asset(path)
        importer.find_skeleton_asset = Mock(return_value=skeleton)
        with patch.object(runtime, 'unreal', native), patch.object(runtime, 'log'):
            importer.update_grip_pose()
        importer.find_skeleton_asset.assert_called_once_with(player_path)
        importer.library.save_loaded_asset.assert_called_once_with(collection)

    def test_grip_binding_refuses_redirects_to_shared_assets_before_modifying(self):
        for redirected in ('sequence', 'collection'):
            with self.subTest(redirected=redirected):
                importer, sequence, collection, _original, native = self.fixture()
                asset = sequence if redirected == 'sequence' else collection
                asset.values['path'] = '/Game/Untouched'
                with patch.object(runtime, 'unreal', native), self.assertRaises(RuntimeError):
                    importer.update_grip_pose()
                collection.modify.assert_not_called()
                importer.library.save_loaded_asset.assert_not_called()


class InspectImportTests(unittest.TestCase):
    def manifest(self):
        root = '/TestMod/_STALKER2/Animations'
        folders = {'player': root + '/Player/AnimSequences/ar/test/Unique',
                   'weapon': root + '/Weapons/ar/test/AnimSequences/fp/Unique'}
        stems = {'player': 'fp_test_inspect', 'weapon': 'test_fp_inspect'}
        return {'game_root': '/TestMod', 'weapon': 'test',
                'animations': {kind: [folder[len('/TestMod/'):] + '/AS_' + stems[kind] + '.fbx']
                               for kind, folder in folders.items()},
                'inspect': {kind: {'sequence': folder + '/AS_' + stems[kind],
                                   'montage': folder + '/MG_' + stems[kind]}
                            for kind, folder in folders.items()}}

    def test_inspect_validates_both_exported_sequences_and_framework_paths(self):
        manifest = self.manifest()
        self.assertEqual(runtime.validate_inspect(manifest), manifest['inspect'])
        for field in ('sequence', 'montage'):
            invalid = copy.deepcopy(manifest)
            invalid['inspect']['player'][field] = '/Game/Untouched'
            with self.assertRaisesRegex(RuntimeError, 'mod-owned'):
                runtime.validate_inspect(invalid)
        manifest['animations']['weapon'] = []
        with self.assertRaisesRegex(RuntimeError, 'not in this animation export'):
            runtime.validate_inspect(manifest)
        manifest = self.manifest()
        manifest['inspect']['player']['montage'] = '/TestMod/Wrong/MG_fp_test_inspect'
        with self.assertRaisesRegex(RuntimeError, 'Framework player'):
            runtime.validate_inspect(manifest)
        del manifest['inspect']['weapon']
        with self.assertRaisesRegex(RuntimeError, 'pair'):
            runtime.validate_inspect(manifest)

    def test_inspect_does_not_replace_authored_or_unloadable_montages(self):
        importer = runtime.Importer.__new__(runtime.Importer)
        importer.manifest = self.manifest()
        importer.setup_module = Mock()
        importer.tools = Mock()
        sequence = Properties(length=1, skeleton='mod skeleton')
        existing = Properties()
        importer.library = SimpleNamespace(
            does_asset_exist=Mock(return_value=True), get_metadata_tag=Mock(return_value=''),
            load_asset=Mock(side_effect=lambda path: sequence if '/AS_' in path else existing))
        with patch.object(runtime, 'unreal', SimpleNamespace(AnimSequence=Properties, AnimMontage=Properties)):
            with self.assertRaisesRegex(RuntimeError, 'not Arsenal-generated'):
                importer.create_inspect_montages()
            importer.library.load_asset.side_effect = lambda path: sequence if '/AS_' in path else None
            with self.assertRaisesRegex(RuntimeError, 'Cannot load the existing'):
                importer.create_inspect_montages()
        importer.tools.create_asset.assert_not_called()

    def test_inspect_rejects_bad_native_montage_readback(self):
        sequence = Properties(length=4, skeleton='mod skeleton')
        montage = Properties(length=4, skeleton='mod skeleton', path='/TestMod/MG_inspect')
        montage.get_first_anim_reference = lambda: sequence
        slots = Mock(return_value=['MainActionSlot'])
        notifies = Mock(return_value=[])
        native = SimpleNamespace(AnimationLibrary=SimpleNamespace(
            get_montage_slot_names=slots, get_animation_notify_events=notifies))
        with patch.object(runtime, 'unreal', native):
            runtime.Importer.check_inspect_montage(montage, sequence, 'MainActionSlot')
            for value in (3, 5):
                montage.values['length'] = value
                with self.assertRaisesRegex(RuntimeError, 'length'):
                    runtime.Importer.check_inspect_montage(montage, sequence, 'MainActionSlot')
            montage.values['length'] = 4
            slots.return_value = ['DefaultSlot']
            with self.assertRaisesRegex(RuntimeError, 'slot'):
                runtime.Importer.check_inspect_montage(montage, sequence, 'MainActionSlot')
            slots.return_value = ['MainActionSlot']
            notifies.return_value = ['unsafe donor notify']
            with self.assertRaisesRegex(RuntimeError, 'notifies'):
                runtime.Importer.check_inspect_montage(montage, sequence, 'MainActionSlot')

    def test_inspect_uses_mesh_space_additive_against_owned_idle_and_is_repeatable(self):
        importer = runtime.Importer.__new__(runtime.Importer)
        importer.manifest = self.manifest()
        importer.counts = {}
        sequence = Properties(path='/TestMod/AS_fp_test_inspect', length=4, skeleton='player',
                              additive_anim_type='none', ref_pose_type='none',
                              ref_frame_index=0, ref_pose_seq=None)
        sequence.set_editor_property = Mock(side_effect=AssertionError('Unsafe intermediate additive state'))
        sequence.set_editor_properties = Mock(wraps=sequence.set_editor_properties)
        reference = Properties(length=1, skeleton='player', additive_anim_type='none')
        importer.library = SimpleNamespace(load_asset=Mock(return_value=reference),
                                           save_loaded_asset=Mock(return_value=True))
        native = SimpleNamespace(AnimSequence=Properties,
                                 AdditiveAnimationType=SimpleNamespace(
                                     AAT_NONE='none', AAT_ROTATION_OFFSET_MESH_SPACE='mesh'),
                                 AdditiveBasePoseType=SimpleNamespace(ABPT_ANIM_FRAME='frame'))
        with patch.object(runtime, 'unreal', native), patch.object(runtime, 'log'):
            importer.configure_inspect_playback(sequence, importer.manifest['inspect']['player'])
            importer.configure_inspect_playback(sequence, importer.manifest['inspect']['player'])
        importer.library.load_asset.assert_called_with(
            '/TestMod/_STALKER2/Animations/Player/AnimSequences/ar/test/Idle/AS_fp_test_idle')
        self.assertEqual(sequence.values['additive_anim_type'], 'mesh')
        self.assertEqual(sequence.values['ref_pose_type'], 'frame')
        self.assertIs(sequence.values['ref_pose_seq'], reference)
        self.assertEqual(sequence.values['ref_frame_index'], 0)
        self.assertEqual(sequence.get_play_length(), 4)
        importer.library.save_loaded_asset.assert_called_once_with(sequence)
        sequence.set_editor_property.assert_not_called()
        sequence.set_editor_properties.assert_called_once()

    def test_inspect_rejects_missing_invalid_or_incompatible_idle_without_saving(self):
        importer = runtime.Importer.__new__(runtime.Importer)
        importer.manifest = self.manifest()
        sequence = Properties(length=4, skeleton='player')
        importer.library = SimpleNamespace(load_asset=Mock(), save_loaded_asset=Mock())
        native = SimpleNamespace(AnimSequence=Properties,
                                 AdditiveAnimationType=SimpleNamespace(AAT_NONE='none'))
        references = (
            (None, 'mod-owned player idle'),
            (Properties(length=0), 'mod-owned player idle'),
            (Properties(length=1, skeleton='weapon'), 'different skeleton'),
            (Properties(length=1, skeleton='player', additive_anim_type='mesh'), 'full-pose'),
        )
        with patch.object(runtime, 'unreal', native):
            for reference, error in references:
                with self.subTest(error=error):
                    importer.library.load_asset.return_value = reference
                    with self.assertRaisesRegex(RuntimeError, error):
                        importer.configure_inspect_playback(sequence, importer.manifest['inspect']['player'])
        importer.library.save_loaded_asset.assert_not_called()
        self.assertEqual(sequence.values, {'length': 4, 'skeleton': 'player'})

    def test_weapon_inspect_inherits_idle_root_lock_without_changing_additive_mode(self):
        for force_lock in (True, False):
            with self.subTest(force_lock=force_lock):
                importer = runtime.Importer.__new__(runtime.Importer)
                importer.manifest = self.manifest()
                sequence = Properties(length=4, skeleton='weapon', additive_anim_type='none',
                                      force_root_lock=not force_lock, root_motion_root_lock='first_frame',
                                      enable_root_motion=True)
                reference = Properties(length=1, skeleton='weapon', additive_anim_type='none',
                                       force_root_lock=force_lock, root_motion_root_lock='ref_pose',
                                       enable_root_motion=False)
                before_reference = dict(reference.values)
                importer.library = SimpleNamespace(load_asset=Mock(return_value=reference),
                                                   save_loaded_asset=Mock(return_value=True))
                native = SimpleNamespace(AnimSequence=Properties,
                                         AdditiveAnimationType=SimpleNamespace(AAT_NONE='none'))
                with patch.object(runtime, 'unreal', native), patch.object(runtime, 'log'):
                    for _ in range(2):
                        importer.configure_inspect_playback(
                            sequence, importer.manifest['inspect']['weapon'], kind='weapon')
                importer.library.load_asset.assert_called_with(
                    '/TestMod/_STALKER2/Animations/Weapons/ar/test/AnimSequences/fp/Idle/AS_test_fp_idle')
                self.assertEqual(sequence.values['force_root_lock'], force_lock)
                self.assertEqual(sequence.values['root_motion_root_lock'], 'ref_pose')
                self.assertFalse(sequence.values['enable_root_motion'])
                self.assertEqual(sequence.values['additive_anim_type'], 'none')
                self.assertEqual(sequence.get_play_length(), 4)
                self.assertEqual(reference.values, before_reference)
                importer.library.save_loaded_asset.assert_called_once_with(sequence, False)

    def test_weapon_inspect_reports_root_motion_readback_and_save_failures(self):
        for failure in ('readback', 'save'):
            with self.subTest(failure=failure):
                importer = runtime.Importer.__new__(runtime.Importer)
                importer.manifest = self.manifest()
                sequence = Properties(length=4, skeleton='weapon', force_root_lock=False,
                                      root_motion_root_lock='ref_pose', enable_root_motion=False)
                reference = Properties(length=1, skeleton='weapon', additive_anim_type='none',
                                       force_root_lock=True, root_motion_root_lock='ref_pose',
                                       enable_root_motion=False)
                if failure == 'readback':
                    sequence.set_editor_properties = Mock()
                importer.library = SimpleNamespace(load_asset=Mock(return_value=reference),
                                                   save_loaded_asset=Mock(return_value=False))
                native = SimpleNamespace(AnimSequence=Properties,
                                         AdditiveAnimationType=SimpleNamespace(AAT_NONE='none'))
                error = 'Could not configure' if failure == 'readback' else 'Could not save'
                with patch.object(runtime, 'unreal', native), self.assertRaisesRegex(RuntimeError, error):
                    importer.configure_inspect_playback(
                        sequence, importer.manifest['inspect']['weapon'], kind='weapon')
                if failure == 'readback':
                    importer.library.save_loaded_asset.assert_not_called()


class UIImportTests(unittest.TestCase):
    def importer(self):
        importer = runtime.Importer.__new__(runtime.Importer)
        importer.manifest = {'game_root': '/TestMod', 'replace_existing_assets': True}
        importer.plan = {'ui_images': [('image.png', '/TestMod/UI/Arsenal/Test', 'T_Test_body_inventory')]}
        importer.wanted = Mock(return_value=True)
        importer.task = Mock(return_value='task')
        importer.import_tasks = Mock(return_value=[
            '/TestMod/UI/Arsenal/Test/T_Test_body_inventory.T_Test_body_inventory'])
        texture = Properties()
        importer.library = SimpleNamespace(load_asset=Mock(return_value=texture),
                                           save_loaded_asset=Mock(return_value=True))
        return importer, texture

    def run_import(self, importer):
        enums = SimpleNamespace(
            TextureCompressionSettings=SimpleNamespace(TC_EDITOR_ICON='UI_RGBA'),
            TextureGroup=SimpleNamespace(TEXTUREGROUP_UI='UI'),
            TextureMipGenSettings=SimpleNamespace(TMGS_NO_MIPMAPS='NO_MIPS'))
        with patch.object(runtime, 'unreal', enums):
            importer.import_ui_images()

    def test_import_ui_preserves_alpha_disables_virtual_textures_and_replaces_exported_images(self):
        importer, texture = self.importer()
        self.run_import(importer)
        self.assertEqual(texture.values, {
            'srgb': True, 'compression_settings': 'UI_RGBA', 'lod_group': 'UI',
            'mip_gen_settings': 'NO_MIPS', 'virtual_texture_streaming': False})
        importer.wanted.assert_called_once_with(
            '/TestMod/UI/Arsenal/Test', 'T_Test_body_inventory', replace=True)
        importer.import_tasks.assert_called_once_with(['task'])
        importer.library.save_loaded_asset.assert_called_once_with(texture)

    def test_import_ui_accepts_mount_spelling_from_unreal(self):
        importer, texture = self.importer()
        importer.import_tasks.return_value = [
            '/TESTMOD/UI/Arsenal/Test/T_Test_body_inventory.T_Test_body_inventory']
        self.run_import(importer)
        importer.library.save_loaded_asset.assert_called_once_with(texture)

    def test_import_ui_reports_missing_texture_and_failed_save(self):
        importer, _texture = self.importer()
        importer.library.load_asset.return_value = None
        with self.assertRaisesRegex(RuntimeError, 'import failed'):
            self.run_import(importer)
        importer, _texture = self.importer()
        importer.library.save_loaded_asset.return_value = False
        with self.assertRaisesRegex(RuntimeError, 'Could not save'):
            self.run_import(importer)

    def test_failed_reimport_does_not_save_existing_texture_as_success(self):
        importer, _texture = self.importer()
        importer.import_tasks.return_value = []
        with self.assertRaisesRegex(RuntimeError, 'not refreshed'):
            self.run_import(importer)
        importer.library.save_loaded_asset.assert_not_called()

    def test_import_ui_never_writes_shared_game_assets(self):
        importer, _texture = self.importer()
        importer.manifest['game_root'] = '/Game'
        with self.assertRaisesRegex(RuntimeError, 'mod-owned'):
            self.run_import(importer)
        importer.import_tasks.assert_not_called()

    def test_old_manifests_have_no_ui_images(self):
        manifest = dict(textures=[], materials=[], static_meshes=[],
                        animations={'player': [], 'weapon': []}, game_root='/TestMod')
        self.assertEqual(runtime.build_plan(manifest, '.')['ui_images'], [])


class WeaponTextureImportTests(unittest.TestCase):
    FOLDER = '/TestMod/_Stalker_2/weapons/ar/p_Test/Textures'

    def importer(self, imported):
        importer = runtime.Importer.__new__(runtime.Importer)
        importer.manifest = {'replace_existing_assets': True, 'virtual_textures': False}
        importer.overwrite = False
        importer.counts = {}
        importer.plan = {'textures': [('Body_D.png', self.FOLDER, 'Body_D', 'D')]}
        importer.task = Mock(return_value='task')
        importer.import_tasks = Mock(return_value=imported)
        importer.library = SimpleNamespace(does_asset_exist=Mock(return_value=True),
                                           load_asset=Mock(return_value=Properties()),
                                           save_loaded_asset=Mock(return_value=True))
        return importer

    def run_import(self, importer):
        enums = SimpleNamespace(TextureCompressionSettings=SimpleNamespace(
            TC_DEFAULT='DEFAULT', TC_NORMALMAP='NORMAL', TC_MASKS='MASKS'))
        with patch.object(runtime, 'unreal', enums):
            importer.import_textures()

    def test_export_all_reimport_replaces_existing_textures(self):
        importer = self.importer([f'{self.FOLDER}/Body_D.Body_D'])
        self.run_import(importer)
        importer.import_tasks.assert_called_once_with(['task'])
        importer.task.assert_called_once_with('Body_D.png', self.FOLDER, 'Body_D')
        importer.library.save_loaded_asset.assert_called_once()

    def test_original_material_references_bypass_deleted_local_copies_and_material_creation(self):
        importer = self.importer([])
        importer.manifest = {'game_materials': ['MI_smg_vip', 'M_Template']}
        importer.plan = {'materials': []}
        importer.managed, importer.game_materials = {}, None
        importer.tools = Mock()
        original, base = object(), object()
        local = '/TestMod/Materials/MI_smg_vip'
        game = '/Game/Weapons/MI_smg_vip'
        registry = Mock()
        registry.get_assets_by_class.side_effect = lambda path, subclasses: [
            Properties(asset_name='MI_smg_vip', package_name=game),
            Properties(asset_name='MI_smg_vip', package_name=local)
        ] if path == 'MaterialInstanceConstant' else [
            Properties(asset_name='M_Template', package_name='/Game/Weapons/M_Template')]
        importer.library.load_asset.side_effect = lambda path: {
            game: original, '/Game/Weapons/M_Template': base}[path]
        api = SimpleNamespace(AssetRegistryHelpers=SimpleNamespace(get_asset_registry=lambda: registry),
                              TopLevelAssetPath=lambda module, name: name)
        with patch.object(runtime, 'unreal', api):
            importer.import_materials()
        mesh = SimpleNamespace(
            get_name=lambda: 'Viper', set_material=Mock(),
            get_editor_property=lambda name: [Properties(material_slot_name='MI_smg_vip')])
        importer.assign_materials(mesh)
        mesh.set_material.assert_called_once_with(0, original)
        importer.tools.create_asset.assert_not_called()
        importer.library.save_loaded_asset.assert_not_called()
        importer.library.does_asset_exist.assert_not_called()

    def test_original_material_reference_fails_explicitly_instead_of_using_mod_duplicate(self):
        importer = self.importer([])
        importer.manifest = {'game_materials': ['MI_smg_vip']}
        importer.plan = {'materials': []}
        importer.managed = {}
        importer.game_materials = {runtime.norm('MI_smg_vip'): '/TestMod/Materials/MI_smg_vip'}
        with self.assertRaisesRegex(RuntimeError, 'Could not load original game material'):
            importer.import_materials()
        importer.library.load_asset.assert_not_called()
        importer.library.save_loaded_asset.assert_not_called()

    def test_failed_texture_reimport_is_not_reported_as_success(self):
        importer = self.importer([])
        with self.assertRaisesRegex(RuntimeError, 'not refreshed'):
            self.run_import(importer)
        importer.library.save_loaded_asset.assert_not_called()

    def test_existing_materials_are_refreshed_with_their_textures(self):
        importer = self.importer([])
        importer.manifest.update(material_folder='/TestMod/Materials', parent_material='/Game/Parent')
        importer.plan['materials'] = [('Body', {'D': f'{self.FOLDER}/Body_D'})]
        importer.managed = {}
        parent, material, texture = object(), object(), object()
        importer.library.load_asset = Mock(side_effect=lambda path: {
            '/Game/Parent': parent, '/TestMod/Materials/Body': material,
            f'{self.FOLDER}/Body_D': texture}[path])
        editing = Mock()
        with patch.object(runtime, 'unreal', SimpleNamespace(MaterialEditingLibrary=editing)):
            importer.import_materials()
        editing.set_material_instance_parent.assert_called_once_with(material, parent)
        editing.set_material_instance_texture_parameter_value.assert_called_once_with(
            material, 'Diffuse_VT', texture)
        importer.library.save_loaded_asset.assert_called_once_with(material)

    def test_material_with_spaces_uses_valid_asset_name_and_preserves_slot_lookup(self):
        importer = self.importer([])
        importer.manifest.update(material_folder='/TestMod/Materials', parent_material='/Game/Parent',
                                 phys_material='/Game/Phys')
        importer.plan['materials'] = [('stalker original viper', {})]
        importer.managed = {}
        material = Properties()
        parent, phys = object(), object()
        importer.library.does_asset_exist = Mock(return_value=False)
        importer.library.load_asset = Mock(side_effect=lambda path: {
            '/Game/Parent': parent, '/Game/Phys': phys}[path])
        importer.tools = SimpleNamespace(create_asset=Mock(return_value=material))
        api = SimpleNamespace(MaterialEditingLibrary=Mock(), MaterialInstanceConstant=object(),
                              MaterialInstanceConstantFactoryNew=lambda: object())
        with patch.object(runtime, 'unreal', api):
            importer.import_materials()
        self.assertEqual(importer.tools.create_asset.call_args.args[0], 'stalker_original_viper')
        self.assertIs(importer.managed[runtime.norm('stalker original viper')], material)
        mesh = SimpleNamespace(
            get_name=lambda: 'Viper',
            get_editor_property=lambda name: [Properties(material_slot_name='stalker_original_viper')],
            set_material=Mock())
        importer.assign_materials(mesh)
        mesh.set_material.assert_called_once_with(0, material)

    def test_material_creation_failure_reports_asset_path_before_using_it(self):
        importer = self.importer([])
        importer.manifest.update(material_folder='/TestMod/Materials', parent_material='/Game/Parent')
        importer.plan['materials'] = [('Body', {})]
        importer.managed = {}
        importer.library.does_asset_exist = Mock(return_value=False)
        importer.library.load_asset = Mock(return_value=object())
        importer.tools = SimpleNamespace(create_asset=Mock(return_value=None))
        editing = Mock()
        api = SimpleNamespace(MaterialEditingLibrary=editing, MaterialInstanceConstant=object(),
                              MaterialInstanceConstantFactoryNew=lambda: object())
        with patch.object(runtime, 'unreal', api), self.assertRaisesRegex(
                RuntimeError, 'Could not create or load material: /TestMod/Materials/Body'):
            importer.import_materials()
        editing.set_material_instance_parent.assert_not_called()


class ReticleImportTests(unittest.TestCase):
    TEXTURES = '/TestMod/_Stalker_2/weapons/ar/p_Test/Textures'
    MATERIALS = '/TestMod/_Stalker_2/weapons/ar/p_Test/Materials'

    def importer(self, root='/TestMod'):
        importer = runtime.Importer.__new__(runtime.Importer)
        importer.manifest = {'game_root': root, 'material_folder': self.MATERIALS}
        importer.counts, importer.managed, importer.slot_overrides = {}, {}, {}
        entry = {'texture': 'T_Test_Dot_Reticle', 'material': 'MI_Test_Dot_Reticle',
                 'slot': 'MI_rds02_en_goloscope_1_mark', 'meshes': ['SM_wpn_Test_SM_dot', 'SM_Test_dot']}
        importer.plan = {'reticles': [('dot.png', self.TEXTURES, 'T_Test_Dot_Reticle', entry)]}
        importer.task = Mock(return_value='task')
        importer.import_tasks = Mock(return_value=[f'{self.TEXTURES}/T_Test_Dot_Reticle.T_Test_Dot_Reticle'])
        self.texture = Properties()
        self.instance = Properties(path=f'{self.MATERIALS}/MI_Test_Dot_Reticle')
        self.parent = object()
        importer.library = SimpleNamespace(
            does_asset_exist=Mock(return_value=False),
            load_asset=Mock(side_effect=lambda path: {
                f'{self.TEXTURES}/T_Test_Dot_Reticle': self.texture}.get(path)),
            save_loaded_asset=Mock(return_value=True))
        importer.tools = SimpleNamespace(create_asset=Mock(return_value=self.instance))
        importer.find_game_material = Mock(side_effect=lambda key: self.parent if key == runtime.norm(
            'MI_rds02_en_goloscope_1_mark') else None)
        return importer

    def run_import(self, importer):
        self.editing = Mock()
        self.editing.set_material_instance_texture_parameter_value.return_value = False
        original = Properties(virtual_texture_streaming=getattr(self, 'virtual_mask', True))
        self.editing.get_material_instance_texture_parameter_value.side_effect = (
            lambda instance, name: original if instance is self.parent else self.texture)
        fake = SimpleNamespace(
            MaterialEditingLibrary=self.editing, MaterialInstanceConstant='MIC',
            MaterialInstanceConstantFactoryNew=Mock(), LinearColor=lambda *channels: channels,
            TextureCompressionSettings=SimpleNamespace(TC_DEFAULT='DEFAULT'))
        with patch.object(runtime, 'unreal', fake):
            importer.import_reticles()

    def test_colour_only_reticle_keeps_game_texture_and_overrides_parameters(self):
        importer = self.importer()
        _path, _folder, _name, entry = importer.plan['reticles'][0]
        entry.update(file=None, texture=None, parameters={
            'scalars': {'SightBrightnes': 8}, 'vectors': {'SightColor(RGB)Int(A)': [0, 1, 0, 1]}})
        importer.plan['reticles'] = runtime.build_plan(
            {'game_root': '/TestMod', 'textures': [], 'materials': [], 'static_meshes': [],
             'animations': {'player': [], 'weapon': []}, 'reticles': [entry]}, 'base')['reticles']
        self.run_import(importer)
        importer.import_tasks.assert_not_called()
        self.editing.set_material_instance_texture_parameter_value.assert_not_called()
        self.editing.clear_all_material_instance_parameters.assert_called_once_with(self.instance)
        self.editing.set_material_instance_scalar_parameter_value.assert_called_once_with(
            self.instance, 'SightBrightnes', 8.0)
        self.editing.set_material_instance_vector_parameter_value.assert_called_once_with(
            self.instance, 'SightColor(RGB)Int(A)', (0.0, 1.0, 0.0, 1.0))
        self.assertIs(importer.slot_overrides[runtime.norm('SM_Test_dot')][runtime.norm(entry['slot'])],
                      self.instance)

    def test_reticle_material_is_a_mod_owned_child_of_the_game_mark_material(self):
        importer = self.importer()
        self.run_import(importer)
        self.assertEqual(self.texture.values, {
            'srgb': True, 'compression_settings': 'DEFAULT', 'virtual_texture_streaming': True})
        importer.tools.create_asset.assert_called_once()
        self.assertEqual(importer.tools.create_asset.call_args[0][:2], ('MI_Test_Dot_Reticle', self.MATERIALS))
        self.editing.set_material_instance_parent.assert_called_once_with(self.instance, self.parent)
        self.editing.set_material_instance_texture_parameter_value.assert_called_once_with(
            self.instance, 'SightMask', self.texture)

    def test_reticle_texture_matches_nonvirtual_donor_sampler_too(self):
        self.virtual_mask = False
        importer = self.importer()
        self.run_import(importer)
        self.assertIs(self.texture.values['virtual_texture_streaming'], False)

    def test_only_the_scope_meshes_mark_slot_is_overridden(self):
        importer = self.importer()
        self.run_import(importer)
        game_mark, body = object(), object()
        importer.find_game_material = Mock(side_effect=lambda key: {
            runtime.norm('MI_rds02_en_goloscope_1_mark'): game_mark, runtime.norm('Body'): body}[key])

        def mesh(name):
            slots = [Properties(material_slot_name=slot) for slot in ('Body', 'MI_rds02_en_goloscope_1_mark')]
            return SimpleNamespace(get_name=lambda: name, set_material=Mock(),
                                   get_editor_property=lambda _name: slots)

        scope, other = mesh('SM_wpn_Test_SM_dot'), mesh('SM_wpn_Test_SM_golo')
        with patch.object(runtime, 'warn'):
            importer.assign_materials(scope)
            importer.assign_materials(other)
        self.assertEqual([call.args for call in scope.set_material.call_args_list],
                         [(0, body), (1, self.instance)])
        self.assertEqual([call.args for call in other.set_material.call_args_list],
                         [(0, body), (1, game_mark)])

    def test_reticles_are_never_written_to_shared_game_content(self):
        importer = self.importer('/Game')
        with self.assertRaisesRegex(RuntimeError, 'mod-owned'):
            self.run_import(importer)
        importer.import_tasks.assert_not_called()

    def test_failed_reticle_texture_import_stops_before_material_changes(self):
        importer = self.importer()
        importer.import_tasks.return_value = []
        with self.assertRaisesRegex(RuntimeError, 'texture import failed'):
            self.run_import(importer)
        self.editing.set_material_instance_parent.assert_not_called()


class FrameworkDependencyTests(unittest.TestCase):
    def make(self, root):
        project = root / 'Project'
        content = project / 'Mods' / 'TestMod' / 'Content'
        content.mkdir(parents=True)
        descriptor = content.parent / 'TestMod.uplugin'
        original = {'Mod': True, 'Description': 'Keep me', 'Plugins': [
            {'Name': 'Unrelated', 'Enabled': True},
            {'Name': 'PP_weapon_framework', 'Enabled': False, 'CustomField': 3}]}
        descriptor.write_text(json.dumps(original))
        framework = project / 'Mods' / 'FrameworkFolder'
        framework.mkdir()
        (framework / 'PP_weapon_framework.uplugin').write_text('{}')
        cfg = framework / 'Content' / 'GameLite' / 'ModGameData' / 'PP_weapon_framework' / 'ItemPrototypes.cfg'
        cfg.parent.mkdir(parents=True)
        cfg.write_text('PPWF_Stock : struct.begin\nstruct.end\n')
        importer = runtime.Importer.__new__(runtime.Importer)
        importer.manifest = {
            'game_root': '/TestMod', 'required_plugins': ['PP_weapon_framework'],
            'attachments': [{'sid': 'GunTest_Stock', 'kind': 'stock', 'permanent': True,
                             'framework_template': 'PPWF_Stock'}]}
        importer.mod_content_folder = Mock(return_value=str(content))
        api = SimpleNamespace(Paths=SimpleNamespace(project_dir=lambda: str(project)))
        return importer, api, descriptor, cfg, original

    def test_dependency_enables_cooking_preserves_other_settings_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as folder:
            importer, api, descriptor, cfg, original = self.make(Path(folder))
            framework_before = cfg.read_bytes()
            with patch.object(runtime, 'unreal', api), patch.object(runtime, 'log'), patch.object(
                    runtime, 'warn') as warning:
                importer.configure_required_plugins()
                result = json.loads(descriptor.read_text())
                stamp = descriptor.stat().st_mtime_ns
                importer.configure_required_plugins()
            self.assertEqual(result['Description'], original['Description'])
            self.assertEqual(result['Plugins'][0], original['Plugins'][0])
            self.assertEqual(result['Plugins'][1], {
                'Name': 'PP_weapon_framework', 'Enabled': True, 'Activate': True, 'CustomField': 3})
            self.assertEqual(descriptor.stat().st_mtime_ns, stamp)
            self.assertEqual(cfg.read_bytes(), framework_before)
            self.assertIn('Do not publish this descriptor', warning.call_args.args[0])
            self.assertIn('prepare_release.py', warning.call_args.args[0])

    def test_existing_enabled_dependency_with_wrong_case_is_canonicalized(self):
        with tempfile.TemporaryDirectory() as folder:
            importer, api, descriptor, _cfg, original = self.make(Path(folder))
            original['Plugins'][1].update(Name='PP_weapon_Framework', Enabled=True, Activate=True)
            descriptor.write_text(json.dumps(original))
            with patch.object(runtime, 'unreal', api), patch.object(runtime, 'log'), patch.object(
                    runtime, 'warn'):
                importer.configure_required_plugins()
            result = json.loads(descriptor.read_text())
            self.assertEqual(result['Plugins'][1], {
                'Name': 'PP_weapon_framework', 'Enabled': True, 'Activate': True, 'CustomField': 3})
            self.assertEqual(len(result['Plugins']), 2)

    def test_missing_or_outdated_framework_stops_before_descriptor_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            importer, api, descriptor, cfg, _original = self.make(Path(folder))
            before = descriptor.read_bytes()
            with patch.object(runtime, 'unreal', api):
                cfg.write_text('OldFramework : struct.begin\nstruct.end\n')
                with self.assertRaisesRegex(RuntimeError, 'PPWF_Stock'):
                    importer.configure_required_plugins()
                cfg.unlink()
                with self.assertRaisesRegex(RuntimeError, 'ItemPrototypes.cfg'):
                    importer.configure_required_plugins()
                (cfg.parents[4] / 'PP_weapon_framework.uplugin').unlink()
                with self.assertRaisesRegex(RuntimeError, 'found 0'):
                    importer.configure_required_plugins()
            self.assertEqual(descriptor.read_bytes(), before)

    def test_inspect_only_requires_current_framework_before_descriptor_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            importer, api, descriptor, cfg, _original = self.make(Path(folder))
            importer.manifest.update(attachments=[], inspect=InspectImportTests().manifest()['inspect'])
            before = descriptor.read_bytes()
            with patch.object(runtime, 'unreal', api), patch.object(runtime, 'log'), patch.object(runtime, 'warn'):
                with self.assertRaisesRegex(RuntimeError, 'missing inspect support'):
                    importer.configure_required_plugins()
                self.assertEqual(descriptor.read_bytes(), before)
                inspect = cfg.parents[3] / 'Inspect'
                for relative in ('BPC_PPWF_Inspect.uasset', 'Input/IA_PPWF_InspectWeapon.uasset',
                                 'Input/IMC_PPWF_Inspect.uasset'):
                    asset = inspect / relative
                    asset.parent.mkdir(parents=True, exist_ok=True)
                    asset.touch()
                importer.configure_required_plugins()
            self.assertTrue(json.loads(descriptor.read_text())['Plugins'][1]['Enabled'])

    def test_new_dependency_is_added_and_failed_replacement_preserves_the_descriptor(self):
        with tempfile.TemporaryDirectory() as folder:
            importer, api, descriptor, _cfg, original = self.make(Path(folder))
            del original['Plugins'][1]
            descriptor.write_text(json.dumps(original))
            before = descriptor.read_bytes()
            with patch.object(runtime, 'unreal', api), patch.object(runtime, 'log'), patch.object(
                    runtime, 'warn'):
                with patch.object(runtime.os, 'replace', side_effect=OSError('read only')):
                    with self.assertRaisesRegex(OSError, 'read only'):
                        importer.configure_required_plugins()
                self.assertEqual(descriptor.read_bytes(), before)
                self.assertFalse(list(descriptor.parent.glob('*.tmp')))
                importer.configure_required_plugins()
            result = json.loads(descriptor.read_text())
            self.assertEqual(result['Plugins'][-1], {
                'Name': 'PP_weapon_framework', 'Enabled': True, 'Activate': True})

    def test_native_and_legacy_exports_do_not_touch_plugin_descriptors(self):
        importer = runtime.Importer.__new__(runtime.Importer)
        importer.mod_content_folder = Mock(side_effect=AssertionError('Must not look up a plugin'))
        for manifest in ({}, {'required_plugins': []}):
            importer.manifest = manifest
            importer.configure_required_plugins()
        importer.mod_content_folder.assert_not_called()

    def test_import_installs_a_self_contained_release_command_for_the_current_mod(self):
        source = (path.parent / 'release_package.py').read_text(encoding='utf-8')
        with tempfile.TemporaryDirectory() as folder:
            importer, api, descriptor, _cfg, _original = self.make(Path(folder))
            project = Path(api.Paths.project_dir())
            python = project.parent / 'Engine' / 'Binaries' / 'ThirdParty' / 'Python3' / 'Win64' / 'python.exe'
            python.parent.mkdir(parents=True)
            python.touch()
            before = descriptor.read_bytes()
            with patch.object(runtime, 'unreal', api), patch.object(runtime, 'log'), patch.object(
                    runtime, 'RELEASE_SOURCE', source):
                required, command_path = importer.install_release_command()
            command = descriptor.parent / 'Arsenal' / 'prepare_release.py'
            self.assertTrue(required)
            self.assertEqual(command_path, str(command))
            namespace = {'__name__': 'test_generated_release'}
            exec(compile(command.read_text(), 'release', 'exec'), namespace)
            self.assertEqual(namespace['CONFIG'], {
                'project': str(project / 'Stalker2.uproject'), 'descriptor': str(descriptor)})
            self.assertEqual(descriptor.read_bytes(), before)

    def test_release_handoff_detects_dependency_retained_from_another_weapon(self):
        source = (path.parent / 'release_package.py').read_text(encoding='utf-8')
        with tempfile.TemporaryDirectory() as folder:
            importer, api, descriptor, _cfg, original = self.make(Path(folder))
            importer.manifest['required_plugins'] = []
            with patch.object(runtime, 'unreal', api), patch.object(runtime, 'log'), patch.object(
                    runtime, 'RELEASE_SOURCE', source):
                required, _command = importer.install_release_command()
                self.assertTrue(required)
                original['Plugins'].pop()
                descriptor.write_text(json.dumps(original))
                required, _command = importer.install_release_command()
            self.assertFalse(required)

    def test_missing_release_source_keeps_framework_handoff(self):
        importer = runtime.Importer.__new__(runtime.Importer)
        importer.manifest = {'required_plugins': ['PP_weapon_framework']}
        with patch.object(runtime, 'RELEASE_SOURCE', None), patch.object(runtime, 'warn'):
            self.assertEqual(importer.install_release_command(), (True, None))


class GameDataImportTests(unittest.TestCase):
    def test_embedded_composer_persists_technician_bindings_for_multiple_weapons(self):
        from .test_weapon_distribution import distribution
        composer_source = (path.parent / 'distribution_compose.py').read_text(encoding='utf-8')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / 'mod' / 'Content'
            importer = runtime.Importer.__new__(runtime.Importer)
            importer.base_dir = str(root / 'export')
            importer.mod_content_folder = Mock(return_value=str(target))
            importer.counts = {}
            with patch.object(runtime, 'DISTRIBUTION_SOURCE', composer_source), patch.object(
                    runtime, 'DISTRIBUTION_DEFAULTS', distribution.DEFAULTS), patch.object(runtime, 'log'):
                for weapon in ('First', 'Second', 'Second'):
                    record = dict(version=1, mod='TestMod', weapon=weapon, sid=f'Gun{weapon}_HG',
                                  operations=[], technician_upgrades=[{'root': 'Linza', 'upgrades': [
                                      {'sid': f'Gun{weapon}_Upgrade_Custom', 'enabled': True}]}])
                    importer.manifest = dict(game_root='/TestMod', weapon=weapon, distribution=record)
                    importer.copy_game_data()
            generated = (target / 'GameLite' / 'GameData' / 'NPCPrototypes'
                         / 'TestMod_ArsenalTechnicianUpgrades.cfg').read_text()
            self.assertEqual(generated.count('Linza : struct.begin'), 1)
            for weapon in ('First', 'Second'):
                self.assertEqual(generated.count(f'Gun{weapon}_Upgrade_Custom'), 1)
            state = json.loads((target.parent / 'Arsenal' / 'distribution.json').read_text())
            self.assertEqual(set(state['weapons']), {'First', 'Second'})
            self.assertEqual(importer.counts['distribution weapons'], 2)

    def test_combined_distribution_migrates_existing_files_and_ignores_old_export_snapshots(self):
        from .test_weapon_distribution import distribution, faction, trader
        composer_source = (path.parent / 'distribution_compose.py').read_text(encoding='utf-8')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            export, target = root / 'export', root / 'mod' / 'Content'
            def info(weapon):
                return dict(mod='TestMod', weapon_id=weapon, sid=f'Gun{weapon}_HG',
                            magazines=[{'name': 'Extended', 'preinstalled': False}],
                            attachments=[],
                            cfg=SimpleNamespace(setup_template='TemplatePistol',
                                                npc_factions=[faction()], traders=[trader()],
                                                stock_custom_attachments=True))
            first = info('First')
            second = info('Second')
            relative = (Path('GameLite') / 'GameData' / 'ItemGeneratorPrototypes'
                        / 'TestMod_FirstDistribution.cfg')
            legacy = target / relative
            legacy.parent.mkdir(parents=True)
            legacy.write_text('// Generated by Arsenal.\n' + '\n'.join(
                distribution.trader_lines(first) + distribution.npc_lines(first)))
            snapshot = export / relative
            snapshot.parent.mkdir(parents=True)
            snapshot.write_text('// Generated by Arsenal. Obsolete export snapshot.\n')
            other = export / 'GameLite' / 'ModGameData' / 'TestMod' / 'ItemPrototypes' / 'Second.cfg'
            other.parent.mkdir(parents=True)
            other.write_text('New weapon prototype')
            importer = runtime.Importer.__new__(runtime.Importer)
            importer.base_dir = str(export)
            importer.manifest = dict(game_root='/TestMod', weapon='Second',
                                     distribution=distribution.payload(second))
            importer.mod_content_folder = Mock(return_value=str(target))
            importer.counts = {}
            with patch.object(runtime, 'DISTRIBUTION_SOURCE', composer_source), patch.object(
                    runtime, 'DISTRIBUTION_DEFAULTS', distribution.DEFAULTS), patch.object(runtime, 'log'):
                importer.copy_game_data()
                importer.copy_game_data()
            combined = (target / 'GameLite' / 'GameData' / 'ItemGeneratorPrototypes'
                        / 'TestMod_ArsenalDistribution.cfg')
            self.assertIn('GunFirst_HG', combined.read_text())
            self.assertIn('GunSecond_HG', combined.read_text())
            self.assertIn('GunSecond_MagExtended', combined.read_text())
            self.assertFalse(legacy.exists())
            self.assertTrue((target / other.relative_to(export)).is_file())
            self.assertEqual(importer.counts['distribution weapons'], 2)
            self.assertEqual(importer.counts['CFG files copied'], 0)
            self.assertEqual(importer.counts['unchanged CFG files kept'], 1)

    def test_distribution_validation_failure_precedes_cfg_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target, export = root / 'Content', root / 'export'
            incoming = export / 'GameLite' / 'Test.cfg'
            incoming.parent.mkdir(parents=True)
            incoming.write_text('Must not be copied')
            importer = runtime.Importer.__new__(runtime.Importer)
            importer.base_dir = str(export)
            importer.manifest = dict(game_root='/TestMod', weapon='First',
                                     distribution=dict(mod='DifferentMod', weapon='First'))
            importer.mod_content_folder = Mock(return_value=str(target))
            importer.counts = {}
            with self.assertRaisesRegex(RuntimeError, 'do not match'):
                importer.copy_game_data()
            self.assertFalse((target / 'GameLite').exists())

    def test_distribution_migration_overwrites_legacy_cfg_and_copies_base_patch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            export, target = root / 'export', root / 'mod'
            legacy = (Path('GameLite') / 'ModGameData' / 'TestMod'
                      / 'ItemGeneratorPrototypes' / 'TestDistribution.cfg')
            current = (Path('GameLite') / 'GameData' / 'ItemGeneratorPrototypes'
                       / 'TestMod_TestDistribution.cfg')
            stale = target / legacy
            stale.parent.mkdir(parents=True)
            stale.write_text('Incomplete prototype : struct.begin {bpatch}\nstruct.end')
            for path, text in ((legacy, '// Distribution moved to GameData\n'),
                               (current, 'ExistingGenerator : struct.begin {bpatch}\nstruct.end\n')):
                output = export / path
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(text, encoding='utf-8')
            importer = runtime.Importer.__new__(runtime.Importer)
            importer.base_dir = str(export)
            importer.manifest = {'game_root': '/TestMod'}
            importer.mod_content_folder = Mock(return_value=str(target))
            importer.counts = {}
            with patch.object(runtime, 'log'):
                importer.copy_game_data()
            self.assertEqual(stale.read_text(), '// Distribution moved to GameData\n')
            self.assertEqual((target / current).read_text(), (export / current).read_text())
            self.assertEqual(importer.counts['CFG files copied'], 2)

    def test_old_mod_cfg_namespace_is_not_recopied_and_current_data_is_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            export, target = root / 'export', root / 'mod'
            for mod, value in (('OldName', 'RadiusNormalizationInterval = 0.06'),
                               ('TestMod', 'RadiusNormalizationInterval = 0.3')):
                path = export / 'GameLite' / 'ModGameData' / mod / 'WeaponData' / 'Weapon.cfg'
                path.parent.mkdir(parents=True)
                path.write_text(value, encoding='utf-8')
            patch_file = export / 'GameLite' / 'GameData' / 'Patch.cfg'
            patch_file.parent.mkdir()
            patch_file.write_text('Custom patch', encoding='utf-8')
            importer = runtime.Importer.__new__(runtime.Importer)
            importer.base_dir = str(export)
            importer.manifest = {'game_root': '/TestMod'}
            importer.mod_content_folder = Mock(return_value=str(target))
            importer.counts = {}
            with patch.object(runtime, 'warn') as warning, patch.object(runtime, 'log'):
                importer.copy_game_data()
            self.assertFalse((target / 'GameLite' / 'ModGameData' / 'OldName').exists())
            self.assertEqual((target / 'GameLite' / 'ModGameData' / 'TestMod' / 'WeaponData'
                              / 'Weapon.cfg').read_text(), 'RadiusNormalizationInterval = 0.3')
            self.assertEqual((target / 'GameLite' / 'GameData' / 'Patch.cfg').read_text(), 'Custom patch')
            self.assertEqual(importer.counts['CFG files copied'], 2)
            self.assertIn('OldName', warning.call_args.args[0])

    def test_mod_cfg_folder_with_different_case_is_copied(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            export, target = root / 'export', root / 'mod'
            path = export / 'GameLite' / 'ModGameData' / 'TestMod' / 'WeaponData' / 'Weapon.cfg'
            path.parent.mkdir(parents=True)
            path.write_text('Weapon', encoding='utf-8')
            importer = runtime.Importer.__new__(runtime.Importer)
            importer.base_dir = str(export)
            importer.manifest = {'game_root': '/TESTMOD'}
            importer.mod_content_folder = Mock(return_value=str(target))
            importer.counts = {}
            with patch.object(runtime, 'warn') as warning, patch.object(runtime, 'log'):
                importer.copy_game_data()
            warning.assert_not_called()
            self.assertEqual(importer.counts['CFG files copied'], 1)

    def test_old_mod_base_game_patches_are_not_recopied(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            export, target = root / 'export', root / 'mod'
            patches = export / 'GameLite' / 'GameData' / 'ItemPrototypes'
            patches.mkdir(parents=True)
            for name in ('OldMod_TestWeaponReplacement.cfg', 'OldMod_TestAttachmentCompatibility.cfg',
                         'TestMod_TestWeaponReplacement.cfg', 'UserPatch.cfg'):
                (patches / name).write_text(name, encoding='utf-8')
            importer = runtime.Importer.__new__(runtime.Importer)
            importer.base_dir = str(export)
            importer.manifest = {'game_root': '/TestMod'}
            importer.mod_content_folder = Mock(return_value=str(target))
            importer.counts = {}
            with patch.object(runtime, 'warn') as warning, patch.object(runtime, 'log'):
                importer.copy_game_data()
            copied = target / 'GameLite' / 'GameData' / 'ItemPrototypes'
            self.assertEqual({file.name for file in copied.iterdir()},
                             {'TestMod_TestWeaponReplacement.cfg', 'UserPatch.cfg'})
            self.assertEqual(warning.call_count, 2)

    def test_installed_old_mod_replacement_conflict_blocks_without_deleting_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            export, target = root / 'export', root / 'mod'
            incoming = export / 'GameLite' / 'Test.cfg'
            incoming.parent.mkdir(parents=True)
            incoming.write_text('new settings')
            stale = target / 'GameLite' / 'GameData' / 'ItemPrototypes' / 'OldMod_TestWeaponReplacement.cfg'
            stale.parent.mkdir(parents=True)
            text = 'GunViper_PP : struct.begin {bpatch}\n   LocalizationSID = OldName\nstruct.end\n'
            stale.write_text(text)
            importer = runtime.Importer.__new__(runtime.Importer)
            importer.base_dir = str(export)
            importer.manifest = {'game_root': '/TestMod', 'replacement_weapon': 'GunViper_PP'}
            importer.mod_content_folder = Mock(return_value=str(target))
            importer.counts = {}
            with self.assertRaisesRegex(RuntimeError, 'archive this old-mod CFG outside Content'):
                importer.copy_game_data()
            self.assertEqual(stale.read_text(), text)
            self.assertFalse((target / 'GameLite' / 'Test.cfg').exists())
            stale.write_text('GunOther : struct.begin {bpatch}\nstruct.end\n')
            with patch.object(runtime, 'log'):
                importer.copy_game_data()
            self.assertTrue((target / 'GameLite' / 'Test.cfg').exists())


class LocalizationArray(list):
    """Model native TArray value copying and default construction of hidden structs."""

    def copy(self):
        return LocalizationArray(LocalizationText(**copy.deepcopy(item.values)) for item in self)

    def resize(self, size):
        while len(self) < size:
            self.append(LocalizationText())


class LocalizationImportTests(unittest.TestCase):
    def make_importer(self, entries=None, texts=()):
        importer = runtime.Importer.__new__(runtime.Importer)
        importer.manifest = {'game_root': '/TestMod', 'localization': entries or [{
            'SID': 'sid_items_GunTest_name',
            'LanguagesToLocalizedStrings': {'ELocalizationLanguage::English': 'Test Weapon'},
        }]}
        asset = Properties(LocalizedTexts=LocalizationArray(texts))
        asset.modify = Mock()
        importer.text_tool_asset = Mock(return_value=asset)
        importer.library = SimpleNamespace(save_loaded_asset=Mock(return_value=True))
        importer.counts = {}
        return importer, asset

    def run_import(self, importer):
        with patch.object(runtime, 'unreal', SimpleNamespace(Object=object)), \
                patch.object(runtime, 'log'), patch.object(runtime, 'warn') as warning:
            importer.import_localization()
        return warning

    def test_localization_success_logs_all_languages_and_preserves_other_entries(self):
        entries = [{
            'SID': 'sid_items_GunTest_name',
            'LanguagesToLocalizedStrings': {
                'ELocalizationLanguage::English': 'Test Weapon',
                'ELocalizationLanguage::French': 'Arme test'},
        }]
        existing = LocalizationText(SID='unrelated', metadata='preserve me')
        importer, asset = self.make_importer(entries, [existing])
        with patch.object(runtime, 'unreal', SimpleNamespace(Object=object)), \
                patch.object(runtime, 'log') as log, patch.object(runtime, 'warn') as warning:
            importer.import_localization()
        output = '\n'.join(call.args[0] for call in log.call_args_list)
        for text in ('sid_items_GunTest_name', 'English', 'Test Weapon', 'French', 'Arme test'):
            self.assertIn(text, output)
        self.assertEqual(asset.values['LocalizedTexts'][0].export_text(), existing.export_text())
        self.assertEqual(runtime.Importer.localization_snapshot(asset.values['LocalizedTexts'])
                         ['sid_items_GunTest_name']['languages'],
                         {'English': 'Test Weapon', 'French': 'Arme test'})
        importer.library.save_loaded_asset.assert_called_once_with(asset)
        warning.assert_not_called()

    def test_localization_values_are_logged_even_when_text_tool_is_unavailable(self):
        importer = runtime.Importer.__new__(runtime.Importer)
        importer.manifest = {'localization': [{
            'SID': 'sid_items_GunTest_name',
            'LanguagesToLocalizedStrings': {'ELocalizationLanguage::English': 'Test Weapon'},
        }, {
            'SID': 'sid_items_GunTest_description',
            'LanguagesToLocalizedStrings': {'ELocalizationLanguage::English': 'Line one\nLine two'},
        }]}
        importer.text_tool_asset = Mock(side_effect=RuntimeError('not exposed'))
        with patch.object(runtime, 'log') as log, patch.object(runtime, 'warn') as warning:
            importer.import_localization()
        output = '\n'.join(call.args[0] for call in log.call_args_list)
        for text in ('sid_items_GunTest_name', 'Test Weapon', 'sid_items_GunTest_description',
                     'English', 'Line one\\nLine two'):
            self.assertIn(text, output)
        warning.assert_called_once()

    def test_empty_asset_needs_no_template_or_exposed_struct_or_enum(self):
        importer, asset = self.make_importer()
        warning = self.run_import(importer)
        self.assertEqual(asset.values['LocalizedTexts'][0].values['SID'], 'sid_items_GunTest_name')
        self.assertEqual(importer.counts['text entries'], 1)
        asset.modify.assert_called_once()
        warning.assert_not_called()

    def test_native_unlocalized_placeholder_row_is_reused(self):
        placeholder = LocalizationText(LanguagesToLocalizedStrings={
            '<LocalizationLanguage.ENGLISH: 1>': 'UNLOCALIZED MOD STRING',
        })
        unrelated = LocalizationText(SID='sid_items_Unrelated_name', LanguagesToLocalizedStrings={
            '<LocalizationLanguage.ENGLISH: 1>': 'Unrelated weapon',
        })
        importer, asset = self.make_importer(texts=[placeholder, unrelated])
        warning = self.run_import(importer)
        rows = asset.values['LocalizedTexts']
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].values['SID'], 'sid_items_GunTest_name')
        self.assertEqual(rows[1].export_text(), unrelated.export_text())
        self.assertEqual(importer.counts['text entries'], 1)
        warning.assert_not_called()

    def test_native_placeholder_does_not_hide_meaningful_unnamed_text(self):
        placeholder = LocalizationText(LanguagesToLocalizedStrings={
            '<LocalizationLanguage.ENGLISH: 1>': 'UNLOCALIZED MOD STRING',
            '<LocalizationLanguage.FRENCH: 2>': 'Keep this text',
        })
        importer, asset = self.make_importer(texts=[placeholder])
        warning = self.run_import(importer)
        warning.assert_called_once()
        asset.modify.assert_not_called()
        importer.library.save_loaded_asset.assert_not_called()
        self.assertEqual(asset.values['LocalizedTexts'][0].export_text(), placeholder.export_text())

    def test_native_placeholder_text_with_valid_sid_is_preserved(self):
        unrelated = LocalizationText(SID='sid_items_Unrelated_name', LanguagesToLocalizedStrings={
            '<LocalizationLanguage.ENGLISH: 1>': 'UNLOCALIZED MOD STRING',
        })
        importer, asset = self.make_importer(texts=[unrelated])
        warning = self.run_import(importer)
        self.assertEqual(asset.values['LocalizedTexts'][0].export_text(), unrelated.export_text())
        self.assertEqual(len(asset.values['LocalizedTexts']), 2)
        warning.assert_not_called()

    def test_upsert_preserves_unmanaged_languages_and_is_idempotent(self):
        existing = LocalizationText(SID='sid_items_GunTest_name', LanguagesToLocalizedStrings={
            '<LocalizationLanguage.ENGLISH: 0>': 'Old name',
            '<LocalizationLanguage.CHINESE_SIMPLIFIED: 1>': 'Existing translation',
            '<LocalizationLanguage.FRENCH: 2>': 'Arme test',
        }, metadata='unchanged')
        importer, asset = self.make_importer(texts=[existing])
        warning = self.run_import(importer)
        after = runtime.Importer.localization_snapshot(asset.values['LocalizedTexts'])
        self.assertEqual(after['sid_items_GunTest_name']['languages'], {
            'English': 'Test Weapon', 'ChineseSimplified': 'Existing translation', 'French': 'Arme test'})
        self.assertEqual(asset.values['LocalizedTexts'][0].values['metadata'], 'unchanged')
        self.assertEqual(existing.values['LanguagesToLocalizedStrings']['<LocalizationLanguage.ENGLISH: 0>'],
                         'Old name')
        warning.assert_not_called()
        warning = self.run_import(importer)
        warning.assert_not_called()
        importer.library.save_loaded_asset.assert_called_once()
        asset.modify.assert_called_once()

    def test_multiple_new_entries_and_special_characters_round_trip(self):
        text = 'Quoted "weapon" at C:\\mods\\test\r\nSecond line\t\u041e\u0440\u0443\u0436\u0438\u0435'
        entries = [
            {'SID': 'sid_items_Override_name',
             'LanguagesToLocalizedStrings': {'ELocalizationLanguage::English': text}},
            {'SID': 'sid_items_Override_description', 'LanguagesToLocalizedStrings': {
                'ELocalizationLanguage::ChineseSimplified': '\u6d4b\u8bd5',
                'ELocalizationLanguage::SpanishLatinoAmerican': 'Descripcion'}},
        ]
        importer, asset = self.make_importer(entries)
        warning = self.run_import(importer)
        after = runtime.Importer.localization_snapshot(asset.values['LocalizedTexts'])
        self.assertEqual(after['sid_items_Override_name']['languages'], {'English': text})
        self.assertEqual(after['sid_items_Override_description']['languages'],
                         {'ChineseSimplified': '\u6d4b\u8bd5', 'SpanishLatinoAmerican': 'Descripcion'})
        self.assertEqual(importer.counts['text entries'], 2)
        warning.assert_not_called()

    def test_invalid_sources_do_not_touch_asset(self):
        valid = {'SID': 'sid_items_GunTest_name',
                 'LanguagesToLocalizedStrings': {'ELocalizationLanguage::English': 'Weapon'}}
        for entries in (
                [valid, valid],
                [dict(valid, SID='bad"sid')],
                [dict(valid, LanguagesToLocalizedStrings={})],
                [dict(valid, LanguagesToLocalizedStrings={'English': ' '})],
                [dict(valid, LanguagesToLocalizedStrings={'English': 42})],
                [dict(valid, LanguagesToLocalizedStrings={'English': 'A',
                                                         'ELocalizationLanguage::English': 'B'})]):
            with self.subTest(entries=entries):
                importer, asset = self.make_importer(entries)
                warning = self.run_import(importer)
                warning.assert_called_once()
                importer.text_tool_asset.assert_not_called()
                importer.library.save_loaded_asset.assert_not_called()
                asset.modify.assert_not_called()

    def test_duplicate_existing_sids_are_not_overwritten(self):
        existing = LocalizationText(SID='duplicate')
        importer, asset = self.make_importer(texts=[existing, existing])
        warning = self.run_import(importer)
        self.assertIn('duplicate', warning.call_args.args[0])
        asset.modify.assert_not_called()
        importer.library.save_loaded_asset.assert_not_called()

    def test_empty_text_tool_rows_are_reused_and_real_entry_indices_are_preserved(self):
        existing = LocalizationText(SID='sid_items_GunTest_name',
                                    LanguagesToLocalizedStrings={'English': 'Old name'})
        unrelated = LocalizationText(SID='other', LanguagesToLocalizedStrings={'French': 'Keep me'})
        entries = [
            {'SID': 'sid_items_GunTest_name', 'LanguagesToLocalizedStrings': {'English': 'New name'}},
            {'SID': 'sid_items_GunTest_description', 'LanguagesToLocalizedStrings': {'English': 'Description'}},
            {'SID': 'sid_items_GunTest_MagExtended_name', 'LanguagesToLocalizedStrings': {'English': 'Magazine'}},
        ]
        importer, asset = self.make_importer(entries, [
            LocalizationText(), existing, LocalizationText(LanguagesToLocalizedStrings={'English': ''}), unrelated])
        original = [entry.export_text() for entry in asset.values['LocalizedTexts']]
        warning = self.run_import(importer)
        warning.assert_not_called()
        after = asset.values['LocalizedTexts']
        self.assertEqual(len(after), 4)
        self.assertEqual(after[1].values['SID'], 'sid_items_GunTest_name')
        self.assertEqual(after[0].values['SID'], 'sid_items_GunTest_description')
        self.assertEqual(after[2].values['SID'], 'sid_items_GunTest_MagExtended_name')
        self.assertEqual(after[3].export_text(), original[3])
        self.assertEqual(importer.counts['text entries'], 3)
        self.run_import(importer).assert_not_called()
        importer.library.save_loaded_asset.assert_called_once()

    def test_empty_sid_with_meaningful_translation_is_not_discarded(self):
        importer, asset = self.make_importer(texts=[
            LocalizationText(LanguagesToLocalizedStrings={'English': 'Unassigned text'})])
        warning = self.run_import(importer)
        self.assertIn("empty or duplicate", warning.call_args.args[0])
        asset.modify.assert_not_called()
        importer.library.save_loaded_asset.assert_not_called()

    def test_empty_placeholder_rows_are_restored_when_save_fails(self):
        importer, asset = self.make_importer(texts=[LocalizationText()])
        original = asset.values['LocalizedTexts']
        importer.library.save_loaded_asset.return_value = False
        warning = self.run_import(importer)
        self.assertIn('could not save', warning.call_args.args[0])
        self.assertIs(asset.values['LocalizedTexts'], original)
        self.assertEqual(original[0].values['SID'], '')

    def test_struct_updates_are_written_back_when_array_getter_returns_a_value_copy(self):
        class ValueCopyArray(LocalizationArray):
            def copy(self):
                return ValueCopyArray(super().copy())

            def __getitem__(self, index):
                value = super().__getitem__(index)
                return LocalizationText(**copy.deepcopy(value.values))

        importer, asset = self.make_importer()
        asset.values['LocalizedTexts'] = ValueCopyArray([LocalizationText()])
        warning = self.run_import(importer)
        warning.assert_not_called()
        self.assertEqual(asset.values['LocalizedTexts'][0].values['SID'], 'sid_items_GunTest_name')
        importer.library.save_loaded_asset.assert_called_once()

    def test_rejected_struct_text_leaves_original_unchanged(self):
        importer, asset = self.make_importer()
        original = asset.values['LocalizedTexts']
        with patch.object(LocalizationText, 'import_text', return_value=False):
            warning = self.run_import(importer)
        self.assertIn('rejected', warning.call_args.args[0])
        self.assertIs(asset.values['LocalizedTexts'], original)
        asset.modify.assert_not_called()
        importer.library.save_loaded_asset.assert_not_called()

    def test_save_failure_restores_original_and_reports_warning(self):
        importer, asset = self.make_importer()
        original = asset.values['LocalizedTexts']
        importer.library.save_loaded_asset.return_value = False
        warning = self.run_import(importer)
        self.assertIn('could not save', warning.call_args.args[0])
        self.assertIs(asset.values['LocalizedTexts'], original)
        self.assertNotIn('text entries', importer.counts)

    def test_readback_mismatch_is_not_saved(self):
        importer, asset = self.make_importer()
        original = asset.values['LocalizedTexts']

        def drop_entries(name, value):
            asset.values[name] = original if value is original else LocalizationArray()

        asset.set_editor_property = drop_entries
        warning = self.run_import(importer)
        self.assertIn('SID set differs', warning.call_args.args[0])
        self.assertIs(asset.values['LocalizedTexts'], original)
        importer.library.save_loaded_asset.assert_not_called()

    def test_silent_struct_translation_failure_is_detected_before_assignment(self):
        importer, asset = self.make_importer()
        original = asset.values['LocalizedTexts']
        native_import = LocalizationText.import_text

        def incorrect_translation(item, text):
            native_import(item, text)
            item.values['LanguagesToLocalizedStrings'] = {'English': 'Wrong text'}
            return True

        with patch.object(LocalizationText, 'import_text', incorrect_translation):
            warning = self.run_import(importer)
        self.assertIn('translations differ', warning.call_args.args[0])
        self.assertIs(asset.values['LocalizedTexts'], original)
        asset.modify.assert_not_called()
        importer.library.save_loaded_asset.assert_not_called()

    def test_unrelated_entry_change_is_detected(self):
        item = LocalizationText(SID='unrelated', metadata='original')
        before = runtime.Importer.localization_snapshot([item])
        item.values['metadata'] = 'corrupted'
        with self.assertRaisesRegex(RuntimeError, 'unrelated'):
            runtime.Importer.validate_localization([item], before, {})

    def test_save_exception_restores_original(self):
        importer, asset = self.make_importer()
        original = asset.values['LocalizedTexts']
        importer.library.save_loaded_asset.side_effect = RuntimeError('Read only')
        warning = self.run_import(importer)
        self.assertIn('Read only', warning.call_args.args[0])
        self.assertIs(asset.values['LocalizedTexts'], original)
        self.assertNotIn('text entries', importer.counts)

    def test_no_localization_does_not_touch_asset(self):
        importer, asset = self.make_importer()
        importer.manifest['localization'] = []
        warning = self.run_import(importer)
        warning.assert_not_called()
        importer.text_tool_asset.assert_not_called()
        asset.modify.assert_not_called()

    def test_dry_run_reports_sids_without_constructing_importer(self):
        importer, _ = self.make_importer()
        manifest = dict(importer.manifest, textures=[], materials=[], static_meshes=[],
                        animations={'player': [], 'weapon': []})
        with patch.object(runtime, 'unreal', SimpleNamespace()), \
                patch.object(runtime, 'find_manifest', return_value=r'C:\export\import_test.json'), \
                patch('builtins.open', mock_open(read_data=json.dumps(manifest))), \
                patch('builtins.print') as output, patch.object(runtime, 'Importer') as constructor:
            runtime._main(['--dry-run'])
        constructor.assert_not_called()
        output.assert_any_call('localization: 1')
        output.assert_any_call('   ', 'sid_items_GunTest_name')

    def test_language_names_from_manifest_and_native_enums(self):
        for key, expected in (
                ('ELocalizationLanguage::English', 'English'),
                ('<LocalizationLanguage.CHINESE_SIMPLIFIED: 13>', 'ChineseSimplified'),
                ('LocalizationLanguage.PORTUGAL_BRAZILIAN', 'PortugalBrazilian'),
                ('ChineseTraditional', 'ChineseTraditional')):
            with self.subTest(key=key):
                self.assertEqual(runtime.Importer.localization_language(key), expected)

    def registry_unreal(self, names):
        assets = [SimpleNamespace(
            asset_name=name, package_name=f'/TestMod/Localization/{name}',
            asset_class_path=SimpleNamespace(asset_name='LocalizationModTextToolAsset'),
            get_asset=Mock(return_value=object())) for name in names]
        registry = SimpleNamespace(get_assets_by_path=Mock(return_value=assets))
        tools = SimpleNamespace(create_asset=Mock(return_value=object()))
        unreal = SimpleNamespace(
            AssetRegistryHelpers=SimpleNamespace(get_asset_registry=lambda: registry),
            AssetToolsHelpers=SimpleNamespace(get_asset_tools=lambda: tools),
            LocalizationModTextToolAsset=object())
        return unreal, registry, tools, assets

    def test_selects_existing_nonstandard_asset_or_preferred_name(self):
        for names, index in ((['L_TestMod'], 0), (['Other', 'TestModTextToolAsset'], 1)):
            importer, _ = self.make_importer()
            unreal, registry, tools, assets = self.registry_unreal(names)
            with patch.object(runtime, 'unreal', unreal):
                self.assertIs(runtime.Importer.text_tool_asset(importer), assets[index].get_asset())
            registry.get_assets_by_path.assert_called_once_with('/TestMod', recursive=True)
            tools.create_asset.assert_not_called()

    def test_ambiguous_assets_require_explicit_resolution(self):
        importer, _ = self.make_importer()
        unreal, _, tools, _ = self.registry_unreal(['First', 'Second'])
        with patch.object(runtime, 'unreal', unreal), self.assertRaisesRegex(RuntimeError, 'multiple'):
            runtime.Importer.text_tool_asset(importer)
        tools.create_asset.assert_not_called()

    def test_creates_mod_asset_when_none_exists(self):
        importer, _ = self.make_importer()
        unreal, _, tools, _ = self.registry_unreal([])
        with patch.object(runtime, 'unreal', unreal):
            self.assertIs(runtime.Importer.text_tool_asset(importer), tools.create_asset.return_value)
        tools.create_asset.assert_called_once_with(
            'TestModTextToolAsset', '/TestMod', unreal.LocalizationModTextToolAsset, None)

    def test_shared_content_mounts_are_rejected(self):
        for mount in ('/Game', '/Engine', '/Game/Subfolder', '/'):
            importer, _ = self.make_importer()
            importer.manifest['game_root'] = mount
            with patch.object(runtime, 'unreal', SimpleNamespace()), self.assertRaisesRegex(
                    RuntimeError, 'mod-owned'):
                runtime.Importer.text_tool_asset(importer)

    def test_socket_paths_allow_hyphenated_mod_assets(self):
        path = '/TRS301MOD/_Stalker_2/weapons/sturm_riffle/p_TRs-301/SM_TRs-301'
        self.assertEqual(runtime.socket_mod_path(path, '/TRS301MOD'), path)
        for bad in ('/Game/p_TRs-301/SM_TRs-301', '/TRS301MOD/a b/SM', '/TRS301MOD//SM'):
            with self.assertRaisesRegex(RuntimeError, 'mod-owned'):
                runtime.socket_mod_path(bad, '/TRS301MOD')


class AnimationImportTests(unittest.TestCase):
    def test_collection_curves_and_nested_collections_are_not_missing_animations(self):
        importer = runtime.Importer.__new__(runtime.Importer)
        importer.manifest = {'game_root': '/TestMod', 'weapon': 'trs301'}
        report = {'lines': [], 'unmatched': []}
        text = ('(A=/Game/Weapons/m16/Curves/Curve_m16_Pushback_hip_rotation.Curve_m16_Pushback_hip_rotation,'
                'B=/Game/Weapons/m16/AnimCollection_fp_m16_BuckGrenLauncher.AnimCollection_fp_m16_BuckGrenLauncher,'
                'C=/Game/Anims/m16/AS_fp_m16_reload.AS_fp_m16_reload)')
        self.assertEqual(importer.repoint_text(text, {'montage': {}, 'sequence': {}}, report, 'test'), text)
        self.assertEqual(report['unmatched'], ['/Game/Anims/m16/AS_fp_m16_reload'])

    def make_importer(self):
        importer = runtime.Importer.__new__(runtime.Importer)
        importer.manifest = {}
        importer.wanted = Mock(return_value=True)
        importer.skeleton = Mock(return_value=object())
        importer.counts = {}
        importer.library = SimpleNamespace(
            does_asset_exist=Mock(return_value=False), load_asset=Mock(),
            save_loaded_asset=Mock(return_value=True))
        imported = []

        def import_tasks(tasks):
            imported.extend(tasks)
            for task in tasks:
                task.set_editor_property(
                    'imported_object_paths', [task.get_editor_property('destination_name')])

        importer.tools = SimpleNamespace(import_asset_tasks=import_tasks)
        unreal = SimpleNamespace(
            log=Mock(),
            log_warning=Mock(),
            FbxImportUI=lambda: Properties(anim_sequence_import_data=Properties()),
            AssetImportTask=Properties,
            FbxFactory=Properties,
            FBXImportType=SimpleNamespace(FBXIT_ANIMATION='animation'),
            AnimPoseEvaluationOptions=SimpleNamespace,
            AnimDataEvalType=SimpleNamespace(RAW='raw'),
            AnimPoseSpaces=SimpleNamespace(LOCAL='local'),
            AdditiveAnimationType=SimpleNamespace(AAT_NONE='none', AAT_LOCAL_SPACE_BASE='local'),
            SystemLibrary=SimpleNamespace(
                get_console_variable_bool_value=Mock(return_value=True),
                execute_console_command=Mock()),
        )
        return importer, unreal, imported

    def test_reimport_preserves_custom_additive_settings(self):
        importer, unreal, _ = self.make_importer()
        reference = object()
        values = dict(path='/Test/reload', additive_anim_type='mesh', ref_pose_type='frame',
                      ref_frame_index=3, ref_pose_seq=reference)
        asset = Properties(**values)
        importer.library.does_asset_exist.return_value = True
        importer.library.load_asset.return_value = asset
        native_import = importer.tools.import_asset_tasks

        def reset_settings(tasks):
            native_import(tasks)
            asset.values.update(additive_anim_type='none', ref_pose_type='skeleton',
                                ref_frame_index=0, ref_pose_seq=None)

        importer.tools.import_asset_tasks = reset_settings
        with patch.object(runtime, 'unreal', unreal):
            importer.import_animations([(r'C:\export\reload.fbx', '/Test', 'reload')], '/Game/Skeleton')
        self.assertEqual(asset.values, values)
        importer.library.save_loaded_asset.assert_called_once_with(asset)

    def test_inspect_reimport_restores_additive_settings_together(self):
        importer, unreal, _ = self.make_importer()
        importer.manifest = {'inspect': {'player': {'sequence': '/Test/inspect'}}}
        values = dict(path='/Test/inspect', additive_anim_type='mesh', ref_pose_type='frame',
                      ref_frame_index=0, ref_pose_seq=object())
        asset = Properties(**values)
        asset.set_editor_property = Mock(side_effect=AssertionError('Unsafe intermediate additive state'))
        asset.set_editor_properties = Mock(wraps=asset.set_editor_properties)
        importer.library.does_asset_exist.return_value = True
        importer.library.load_asset.return_value = asset
        native_import = importer.tools.import_asset_tasks

        def reset_settings(tasks):
            native_import(tasks)
            asset.values.update(additive_anim_type='none', ref_pose_type='none', ref_pose_seq=None)

        importer.tools.import_asset_tasks = reset_settings
        with patch.object(runtime, 'unreal', unreal):
            importer.import_animations([(r'C:\export\inspect.fbx', '/Test', 'inspect')], '/Game/Skeleton')
        self.assertEqual(asset.values, values)
        asset.set_editor_property.assert_not_called()
        asset.set_editor_properties.assert_called_once()
        importer.library.save_loaded_asset.assert_called_once_with(asset)

    def test_exported_overlay_recovers_lost_template_additive_settings(self):
        importer, unreal, _ = self.make_importer()
        unreal.AdditiveAnimationType = SimpleNamespace(AAT_NONE='none', AAT_LOCAL_SPACE_BASE='local')
        package = '/Mod/Animations/Player/gun/Reload/AS_fp_gun_reload'
        original_package = '/Game/Animations/Player/udp/Reload/AS_fp_udp_reload'
        base = Properties(path='/Mod/Animations/Player/gun/Idle/AS_fp_gun_idle', additive_anim_type='none')
        original_base = Properties(path='/Game/Animations/Player/udp/Idle/AS_fp_udp_idle')
        asset = Properties(path=package, additive_anim_type='none', ref_pose_type='skeleton',
                           ref_frame_index=0, ref_pose_seq=None, tracks='edited')
        original = Properties(path=original_package, additive_anim_type='local',
                              ref_pose_type='frame', ref_frame_index=2, ref_pose_seq=original_base)
        packages = {package: asset, original_package: original, base.get_path_name(): base}
        importer.manifest = {'weapon': 'gun', 'template_weapon': 'udp', 'game_root': '/Mod'}
        importer.plan = {'player_animations': [('reload.fbx', *package.rsplit('/', 1))]}
        importer.mod_assets = lambda: {'sequence': {p.lower(): p for p in (package, base.get_path_name())}}
        importer.library = SimpleNamespace(
            does_asset_exist=lambda path: path in packages,
            load_asset=lambda path: packages[path], save_loaded_asset=Mock(return_value=True))
        with patch.object(runtime, 'unreal', unreal):
            importer.update_additive_playback()
            importer.update_additive_playback()
        self.assertEqual(asset.get_editor_property('additive_anim_type'), 'local')
        self.assertEqual(asset.get_editor_property('ref_pose_type'), 'frame')
        self.assertEqual(asset.get_editor_property('ref_frame_index'), 2)
        self.assertIs(asset.get_editor_property('ref_pose_seq'), base)
        self.assertEqual(asset.get_editor_property('tracks'), 'edited')
        importer.library.save_loaded_asset.assert_called_once_with(asset)

    def test_additive_restore_reports_save_failure(self):
        importer, unreal, _ = self.make_importer()
        asset = Properties(path='/Test/reload', additive_anim_type='none')
        importer.library.save_loaded_asset.return_value = False
        with patch.object(runtime, 'unreal', unreal):
            with self.assertRaisesRegex(RuntimeError, 'Could not save additive settings'):
                importer.restore_additive_settings(asset, {'additive_anim_type': 'local'})

    def test_additive_restore_sets_reference_after_other_properties(self):
        importer, unreal, _ = self.make_importer()
        reference = object()

        class ResettingProperties(Properties):
            def set_editor_property(self, key, value):
                super().set_editor_property(key, value)
                if key != 'ref_pose_seq':
                    self.values['ref_pose_seq'] = None

        asset = ResettingProperties(path='/Test/reload', ref_pose_seq=None,
                                    ref_pose_type='skeleton', additive_anim_type='none')
        settings = {'ref_pose_seq': reference, 'ref_pose_type': 'frame', 'additive_anim_type': 'local'}
        with patch.object(runtime, 'unreal', unreal):
            importer.restore_additive_settings(asset, settings)
        self.assertIs(asset.get_editor_property('ref_pose_seq'), reference)
        importer.library.save_loaded_asset.assert_called_once_with(asset)

    def test_additive_restore_reports_failed_readback_without_saving(self):
        importer, unreal, _ = self.make_importer()

        class RejectingProperties(Properties):
            def set_editor_property(self, key, value):
                if key != 'ref_pose_seq':
                    super().set_editor_property(key, value)

        asset = RejectingProperties(path='/Test/reload', ref_pose_seq=None)
        with patch.object(runtime, 'unreal', unreal):
            with self.assertRaisesRegex(RuntimeError, 'Could not restore additive settings.*ref_pose_seq'):
                importer.restore_additive_settings(asset, {'ref_pose_seq': object()})
        importer.library.save_loaded_asset.assert_not_called()

    def test_unchanged_additive_settings_are_not_saved(self):
        importer, unreal, _ = self.make_importer()
        asset = Properties(path='/Test/idle', additive_anim_type='none')
        with patch.object(runtime, 'unreal', unreal):
            importer.restore_additive_settings(asset, {'additive_anim_type': 'none'})
        importer.library.save_loaded_asset.assert_not_called()

    def test_animation_tasks_preserve_baked_local_transforms(self):
        importer, unreal, imported = self.make_importer()
        files = [
            (r'C:\export\reload.fbx', '/Test/Animations', 'reload'),
            (r'C:\export\idle.fbx', '/Test/Animations', 'idle'),
        ]
        with patch.object(runtime, 'unreal', unreal):
            importer.import_animations(files, '/Game/TestSkeleton')
        self.assertEqual(len(imported), 2)
        self.assertEqual(importer.counts, {'imported': 2})
        factories = []
        for task, (filename, folder, name) in zip(imported, files):
            self.assertEqual(task.get_editor_property('filename'), filename)
            self.assertEqual(task.get_editor_property('destination_path'), folder)
            self.assertEqual(task.get_editor_property('destination_name'), name)
            self.assertTrue(task.get_editor_property('replace_existing_settings'))
            options = task.get_editor_property('options')
            self.assertEqual(options.get_editor_property('mesh_type_to_import'), 'animation')
            self.assertIs(options.get_editor_property('skeleton'), importer.skeleton.return_value)
            self.assertTrue(options.get_editor_property('anim_sequence_import_data').get_editor_property(
                'preserve_local_transform'))
            self.assertFalse(options.get_editor_property('anim_sequence_import_data').get_editor_property(
                'use_default_sample_rate'))
            self.assertEqual(options.get_editor_property('anim_sequence_import_data').get_editor_property(
                'custom_sample_rate'), 0)
            factories.append(task.get_editor_property('factory'))
            self.assertIsInstance(factories[-1], Properties)
        self.assertIsNot(factories[0], factories[1])
        self.assertEqual(unreal.SystemLibrary.execute_console_command.call_args_list, [
            ((None, 'Interchange.FeatureFlags.Import.FBX 0'),),
            ((None, 'Interchange.FeatureFlags.Import.FBX 1'),),
        ])

    def test_interchange_setting_restored_after_import_failure(self):
        importer, unreal, _imported = self.make_importer()
        importer.tools.import_asset_tasks = Mock(side_effect=RuntimeError('import failed'))
        with patch.object(runtime, 'unreal', unreal):
            with self.assertRaisesRegex(RuntimeError, 'import failed'):
                importer.import_animations([(r'C:\export\reload.fbx', '/Test', 'reload')], '/Game/Skeleton')
        self.assertEqual(unreal.SystemLibrary.execute_console_command.call_count, 2)
        self.assertEqual(unreal.SystemLibrary.execute_console_command.call_args.args,
                         (None, 'Interchange.FeatureFlags.Import.FBX 1'))

    def test_disabled_interchange_setting_is_left_alone(self):
        importer, unreal, _imported = self.make_importer()
        unreal.SystemLibrary.get_console_variable_bool_value.return_value = False
        with patch.object(runtime, 'unreal', unreal):
            importer.import_animations([(r'C:\export\reload.fbx', '/Test', 'reload')], '/Game/Skeleton')
        unreal.SystemLibrary.execute_console_command.assert_not_called()

    def test_skipped_animations_do_not_create_import_tasks(self):
        importer, unreal, imported = self.make_importer()
        importer.wanted.return_value = False
        with patch.object(runtime, 'unreal', unreal):
            importer.import_animations([(r'C:\export\reload.fbx', '/Test', 'reload')], '/Game/TestSkeleton')
        self.assertEqual(imported, [])
        importer.skeleton.assert_not_called()

    def test_static_import_rejects_planned_vanilla_package_collision(self):
        importer, unreal, imported = self.make_importer()
        importer.manifest = {'game_root': '/Test'}
        importer.plan = {'static_meshes': [(r'C:\export\mesh.fbx', '/Test/Weapons', 'VanillaMesh')]}
        importer.library = SimpleNamespace(does_asset_exist=lambda path: path == '/Game/Weapons/VanillaMesh')
        unreal.AssetRegistryHelpers = SimpleNamespace(get_asset_registry=lambda: SimpleNamespace(
            get_assets_by_path=lambda *args, **kwargs: []))
        with patch.object(runtime, 'unreal', unreal):
            with self.assertRaisesRegex(RuntimeError, 'override vanilla weapons'):
                importer.import_static_meshes()
        self.assertEqual(imported, [])

    def test_static_import_rejects_stale_mod_override_not_in_manifest(self):
        importer, unreal, imported = self.make_importer()
        importer.manifest = {'game_root': '/Test'}
        importer.plan = {'static_meshes': []}
        importer.library = SimpleNamespace(does_asset_exist=lambda path: path == '/Game/Weapons/OldMesh')
        old = SimpleNamespace(package_name='/Test/Weapons/OldMesh',
                              asset_class_path=SimpleNamespace(asset_name='StaticMesh'))
        unreal.AssetRegistryHelpers = SimpleNamespace(get_asset_registry=lambda: SimpleNamespace(
            get_assets_by_path=lambda *args, **kwargs: [old]))
        with patch.object(runtime, 'unreal', unreal):
            with self.assertRaisesRegex(RuntimeError, 'OldMesh'):
                importer.import_static_meshes()
        self.assertEqual(imported, [])

    def test_template_package_swaps_only_complete_weapon_tokens(self):
        self.assertEqual(runtime.template_sequence_package(
            '/Mod/ladybuggun/AS_fp_ladybuggun_shoot', 'ladybuggun', 'udp', '/Mod'),
            '/Game/udp/AS_fp_udp_shoot')
        self.assertEqual(runtime.template_sequence_package(
            '/Mod/ladybuggun_extra/ladybuggunner', 'ladybuggun', 'udp', '/Mod'),
            '/Game/udp_extra/ladybuggunner')
        with self.assertRaises(ValueError):
            runtime.template_sequence_package('/Game/udp/idle', 'ladybuggun', 'udp', '/Mod')

    def test_raw_comparison_checks_every_track_key(self):
        importer, unreal, _ = self.make_importer()
        a = Properties(path='/Mod/shoot', length=1)
        b = Properties(path='/Game/shoot', length=1)
        keys = [SimpleNamespace(x=0, y=0, z=0), SimpleNamespace(x=1, y=0, z=0)]
        tracks = {a: {'hand': (keys, keys, keys)}, b: {'hand': (list(keys), keys, keys)}}
        unreal.AnimationLibrary = SimpleNamespace(
            get_animation_track_names=lambda asset: list(tracks[asset]),
            get_num_frames=lambda _asset: 1,
            get_animation_interpolation_type=lambda _asset: 'linear')
        unreal.AnimPoseExtensions = SimpleNamespace(
            get_anim_pose_at_time=lambda asset, time, _options: (asset, round(time)),
            get_bone_pose=lambda pose, name, _space: SimpleNamespace(
                translation=tracks[pose[0]][name][0][pose[1]],
                rotation=SimpleNamespace(x=0, y=0, z=0, w=1),
                scale3d=SimpleNamespace(x=1, y=1, z=1)))
        with patch.object(runtime, 'unreal', unreal):
            self.assertTrue(importer.same_raw_animation(a, b))
            unreal.AnimationLibrary.get_animation_interpolation_type = lambda asset: 'step' if asset is b else 'linear'
            self.assertFalse(importer.same_raw_animation(a, b))
            unreal.AnimationLibrary.get_animation_interpolation_type = lambda _asset: 'linear'
            tracks[b]['hand'] = ([keys[0], SimpleNamespace(x=1.01, y=0, z=0)], keys, keys)
            self.assertFalse(importer.same_raw_animation(a, b))
            tracks[b] = {}
            self.assertFalse(importer.same_raw_animation(a, b))

    def test_quaternion_sign_does_not_trigger_an_idle_rewrite(self):
        def transform(rotation, x=0):
            return SimpleNamespace(
                translation=SimpleNamespace(x=x, y=0, z=0),
                rotation=rotation, scale3d=SimpleNamespace(x=1, y=1, z=1))

        a = transform(SimpleNamespace(x=.1, y=.2, z=.3, w=.9))
        b = transform(SimpleNamespace(x=-.1, y=-.2, z=-.3, w=-.9), x=4.8e-5)
        self.assertTrue(runtime.transforms_equal(a, b))
        b.translation.x = 1.1e-4
        self.assertFalse(runtime.transforms_equal(a, b))
        b.translation.x = 0
        b.scale3d.x += 2e-5
        self.assertFalse(runtime.transforms_equal(a, b))
        b.scale3d.x = 1
        b.rotation.z = -.4
        self.assertFalse(runtime.transforms_equal(a, b))

    def test_additive_idle_uses_exported_pose_without_changing_timing_or_base(self):
        importer, unreal, _ = self.make_importer()
        source = Properties(path='/Mod/Idle/idle', length=2, additive_anim_type='none')
        target = Properties(path='/Mod/Additive/idle_add', length=1,
                            additive_anim_type='local', ref_pose_seq='common', curves='retained')
        tracks = {source: {'hand': ([], [], [])}, target: {'stale': ([], [], [])}}
        controller = Mock()
        controller.remove_all_bone_tracks.side_effect = lambda _transact: tracks[target].clear()
        controller.add_bone_curve.return_value = True

        def set_keys(name, positions, rotations, scales, should_transact):
            tracks[target][name] = (positions, rotations, scales)
            return True

        controller.set_bone_track_keys.side_effect = set_keys
        target.controller = controller
        importer.library = SimpleNamespace(save_loaded_asset=Mock())
        importer.count = Mock()
        unreal.AnimationLibrary = SimpleNamespace(
            get_num_frames=lambda _asset: 2,
            get_animation_track_names=lambda asset: list(tracks[asset]),
            get_raw_track_data=lambda asset, name: tracks[asset][name])
        unreal.AdditiveAnimationType = SimpleNamespace(
            AAT_NONE='none', AAT_LOCAL_SPACE_BASE='local', AAT_ROTATION_OFFSET_MESH_SPACE='mesh')
        unreal.AnimDataEvalType = SimpleNamespace(RAW='raw')
        unreal.AnimPoseSpaces = SimpleNamespace(LOCAL='local')
        unreal.AnimPoseEvaluationOptions = SimpleNamespace
        unreal.AnimPoseExtensions = SimpleNamespace(
            get_anim_pose_at_time=lambda asset, time, _options: (asset, time),
            get_bone_pose=lambda pose, name, _space: SimpleNamespace(
                translation=(SimpleNamespace(x=pose[1], y=0, z=0) if pose[0] is source
                             else tracks[target][name][0][round(pose[1] * 2)]),
                rotation=SimpleNamespace(x=0, y=0, z=0, w=1),
                scale3d=SimpleNamespace(x=1, y=1, z=1)))
        with patch.object(runtime, 'unreal', unreal):
            importer.sync_additive_idle(source, target)
            self.assertEqual([v.x for v in tracks[target]['hand'][0]], [0, 1, 2])
            self.assertNotIn('stale', tracks[target])
            self.assertEqual(target.get_play_length(), 1)
            self.assertEqual(target.get_editor_property('ref_pose_seq'), 'common')
            self.assertEqual(target.get_editor_property('curves'), 'retained')
            self.assertEqual(target.get_editor_property('additive_anim_type'), 'local')
            importer.sync_additive_idle(source, target)
        controller.open_bracket.assert_called_once()
        importer.library.save_loaded_asset.assert_called_once_with(target)

    def test_exported_aim_transitions_keep_their_additive_mode_and_reference(self):
        importer, unreal, _ = self.make_importer()
        unreal.AdditiveAnimationType = SimpleNamespace(
            AAT_NONE='none', AAT_LOCAL_SPACE_BASE='local', AAT_ROTATION_OFFSET_MESH_SPACE='mesh')
        package = '/Mod/Animations/Player/gun/Idle/AS_fp_gun_idle_to_aim'
        asset = Properties(path=package, additive_anim_type='local', tracks='edited',
                           ref_pose_seq='common', ref_pose_type='frame', ref_frame_index=0)
        importer.plan = {'player_animations': [('aim.fbx', *package.rsplit('/', 1))]}
        importer.manifest = {'weapon': 'gun', 'template_weapon': 'udp', 'game_root': '/Mod'}
        importer.mod_assets = lambda: {'sequence': {package.lower(): package}}
        importer.library = SimpleNamespace(load_asset=lambda _path: asset, save_loaded_asset=Mock(return_value=True))
        with patch.object(runtime, 'unreal', unreal):
            importer.update_additive_playback()
            importer.update_additive_playback()
            self.assertEqual(asset.get_editor_property('additive_anim_type'), 'local')
            asset.set_editor_property('additive_anim_type', 'mesh')
            importer.update_additive_playback()
            self.assertEqual(asset.get_editor_property('additive_anim_type'), 'mesh')
        self.assertEqual(asset.get_editor_property('tracks'), 'edited')
        self.assertEqual(asset.get_editor_property('ref_pose_seq'), 'common')
        self.assertEqual(asset.get_editor_property('ref_pose_type'), 'frame')
        self.assertEqual(asset.get_editor_property('ref_frame_index'), 0)
        importer.library.save_loaded_asset.assert_not_called()
        self.assertEqual(importer.counts, {})

    def test_overlay_reference_restored_only_when_raw_tracks_unchanged(self):
        importer, unreal, _ = self.make_importer()
        base = Properties(path='/Mod/udp_idle')
        original_base = Properties(path='/Game/udp_idle')
        overlay = Properties(path='/Mod/Animations/Player/gun/AS_fp_gun_shoot',
                             additive_anim_type='local', ref_pose_seq=base, ref_pose_type='frame', ref_frame_index=0)
        original = Properties(path='/Game/Animations/Player/udp/AS_fp_udp_shoot',
                              additive_anim_type='local', ref_pose_seq=original_base, ref_pose_type='frame', ref_frame_index=0)
        packages = {overlay.get_path_name(): overlay, original.get_path_name(): original}
        importer.library = SimpleNamespace(
            load_asset=packages.__getitem__, does_asset_exist=packages.__contains__,
            save_loaded_asset=Mock())
        importer.manifest = {'weapon': 'gun', 'template_weapon': 'udp', 'game_root': '/Mod'}
        importer.plan = {'player_animations': []}
        importer.mod_assets = lambda: {'sequence': {overlay.get_path_name().lower(): overlay.get_path_name()}}
        importer.same_raw_animation = Mock(return_value=False)
        importer.count = Mock()
        unreal.AdditiveAnimationType = SimpleNamespace(AAT_NONE='none')
        with patch.object(runtime, 'unreal', unreal):
            importer.update_additive_playback()
            self.assertIs(overlay.get_editor_property('ref_pose_seq'), base)
            importer.same_raw_animation.return_value = True
            overlay.set_editor_property('ref_frame_index', 1)
            importer.update_additive_playback()
            self.assertIs(overlay.get_editor_property('ref_pose_seq'), base)
            overlay.set_editor_property('ref_frame_index', 0)
            importer.update_additive_playback()
            self.assertIs(overlay.get_editor_property('ref_pose_seq'), original_base)
            importer.update_additive_playback()
        importer.library.save_loaded_asset.assert_called_once_with(overlay)

    def test_explicitly_exported_additive_idle_is_not_regenerated(self):
        importer, unreal, _ = self.make_importer()
        idle = '/Mod/Animations/Player/gun/Idle/AS_fp_gun_idle'
        companion = '/Mod/Animations/Player/gun/Additive/AS_fp_gun_idle_add'
        importer.manifest = {'weapon': 'gun', 'template_weapon': 'udp', 'game_root': '/Mod'}
        importer.plan = {'player_animations': [
            ('idle.fbx', *idle.rsplit('/', 1)), ('idle_add.fbx', *companion.rsplit('/', 1))]}
        importer.mod_assets = lambda: {'sequence': {p.lower(): p for p in (idle, companion)}}
        importer.sync_additive_idle = Mock()
        importer.library = SimpleNamespace(
            load_asset=lambda path: Properties(additive_anim_type='none' if path == idle else 'local'),
            does_asset_exist=Mock(return_value=False), save_loaded_asset=Mock())
        with patch.object(runtime, 'unreal', unreal):
            importer.update_additive_playback()
        importer.sync_additive_idle.assert_not_called()
        importer.library.save_loaded_asset.assert_not_called()


class Name(str):
    """Stands in for unreal.Name map keys."""


class Struct:
    """Detached struct fixture; the native-view regression also exercises aliased reads."""
    def __init__(self, **values):
        self.values = values

    def get_editor_property(self, name):
        return copy.deepcopy(self.values[name])

    def set_editor_property(self, name, value):
        self.values[name] = copy.deepcopy(value)

    def copy(self):
        return copy.deepcopy(self)

    def export_text(self):
        def render(value):
            if isinstance(value, Struct):
                return value.export_text()
            if hasattr(value, 'get_path_name'):
                return value.get_path_name()
            if isinstance(value, dict):
                return '{' + ','.join(f'{key}:{render(item)}' for key, item in sorted(value.items())) + '}'
            return repr(value)
        return render(self.values)


class Collection(Struct):
    def __init__(self, **values):
        super().__init__(**values)
        self.dirty = False

    def modify(self):
        self.dirty = True

    def get_name(self):
        return 'AnimCollection_fp_gun'


class SetupRecoveryImportTests(unittest.TestCase):
    def make(self):
        importer = runtime.Importer.__new__(runtime.Importer)
        importer.manifest = {
            'game_root': '/TestMod', 'weapon': 'gun',
            'setup': {'mod': 'TestMod', 'weapon': 'gun', 'export_dir': 'stale',
                      'dry_run': True, 'export': True}}
        importer.base_dir = 'moved_export'
        return importer

    def test_embedded_setup_uses_current_export_folder_without_donor_export(self):
        importer = self.make()
        calls = []
        source = 'def ensure_mod_assets(config):\n    capture(config)\n'
        real_exec = exec

        def execute(code, namespace):
            namespace['capture'] = calls.append
            real_exec(code, namespace)

        with patch.object(runtime, 'SETUP_SOURCE', source), patch('builtins.exec', side_effect=execute):
            importer.ensure_setup()
        self.assertEqual(calls, [{'mod': 'TestMod', 'weapon': 'gun', 'export_dir': 'moved_export',
                                  'dry_run': False, 'export': False}])

    def test_missing_embedded_source_and_mismatched_mod_are_fatal(self):
        importer = self.make()
        with self.assertRaisesRegex(RuntimeError, 'source is missing'):
            importer.ensure_setup()
        importer.manifest['setup']['mod'] = 'OtherMod'
        with patch.object(runtime, 'SETUP_SOURCE', 'source'):
            with self.assertRaisesRegex(RuntimeError, 'does not match'):
                importer.ensure_setup()

    def test_legacy_manifest_reports_missing_recovery_data(self):
        importer = self.make()
        del importer.manifest['setup']
        with patch.object(runtime, 'warn') as warn:
            importer.ensure_setup()
        warn.assert_called_once()

    def test_setup_precedes_mesh_import_and_socket_application(self):
        importer = self.make()
        importer.manifest.update(weapon_skeleton='weapon', player_skeleton='player')
        importer.plan = {'player_animations': [], 'weapon_animations': []}
        importer.counts = {}
        calls = Mock()
        for name in ('configure_required_plugins', 'ensure_setup', 'prepare_import_cache', 'commit_import_cache', 'copy_game_data',
                     'import_skeletal_mesh', 'apply_weapon_sockets',
                     'import_textures', 'import_ui_images', 'import_materials', 'import_static_meshes',
                     'import_animations', 'update_additive_playback', 'update_montages', 'import_localization',
                     'tidy_empty_folders'):
            method = Mock()
            setattr(importer, name, method)
            calls.attach_mock(method, name)
        with patch.object(runtime, 'log'):
            importer.run()
        self.assertEqual([call[0] for call in calls.mock_calls[:6]],
                         ['configure_required_plugins', 'ensure_setup', 'prepare_import_cache', 'copy_game_data',
                          'import_skeletal_mesh', 'apply_weapon_sockets'])
        calls.reset_mock()
        importer.configure_required_plugins.side_effect = RuntimeError('Missing framework')
        with patch.object(runtime, 'log'), self.assertRaisesRegex(RuntimeError, 'Missing framework'):
            importer.run()
        self.assertEqual([call[0] for call in calls.mock_calls], ['configure_required_plugins'])
        importer.configure_required_plugins.side_effect = None
        importer.update_montages.side_effect = RuntimeError('Montage update failed')
        importer.commit_import_cache.reset_mock()
        with patch.object(runtime, 'log'), self.assertRaisesRegex(RuntimeError, 'Montage update failed'):
            importer.run()
        importer.commit_import_cache.assert_not_called()


def reload_entry(montage):
    return Struct(magazine_reload_animations={'full': montage}, magazine_reload_states={})


def attach_entry(attach, detach=None):
    return Struct(attach_animation=Struct(character=attach, weapon=attach + '_w'),
                  detach_animation=Struct(character=detach, weapon=detach))


class CollectionSidTests(unittest.TestCase):
    MAGAZINES = [{'sid': 'GunGun_MagDefault', 'name': 'Default', 'preinstalled': True},
                 {'sid': 'GunGun_MagExtended', 'name': 'Extended', 'preinstalled': False}]

    def make(self, reloading=None, attaching=None, attachments=({'sid': 'EN_Silen_2', 'kind': 'silencer'},)):
        reloading = reloading or {Name('GunGun_MagDefault'): reload_entry('MG_reload'),
                                  Name('GunGun_MagExtended'): reload_entry('MG_reload_increased')}
        one_hand = {Name('GunUDP_MagDefault'): reload_entry('MG_reload_one_hand'),
                    Name('GunUDP_MagIncreased'): reload_entry('MG_reload_increased_one_hand')}
        attaching = attaching or {'GunGun_MagDefault': attach_entry('MG_mag_attach', 'MG_mag_detach'),
                                  'EN_Silen_1': attach_entry('MG_silencer_attach')}
        collection = Collection(internal_animations=Struct(
            reloading=reloading, one_hand_reloading=one_hand, attaching_by_sid=attaching,
            shooting={'loose': 'MG_shoot'}))
        importer = runtime.Importer.__new__(runtime.Importer)
        importer.manifest = {'magazines': self.MAGAZINES, 'attachments': list(attachments)}
        importer.library = SimpleNamespace(save_loaded_asset=Mock(return_value=True))
        return importer, collection

    @staticmethod
    def maps(collection):
        internal = collection.get_editor_property('internal_animations')
        return {field: internal.get_editor_property(field) for field in runtime.COLLECTION_SID_MAPS}

    def test_plan_maps_template_magazines_and_attachment_kinds(self):
        plan = runtime.planned_collection_sids(
            ['GunUDP_MagDefault', 'GunUDP_MagIncreased', 'EN_Silen_1'], self.MAGAZINES,
            [{'sid': 'EN_Silen_2', 'kind': 'silencer'}, {'sid': 'EN_Laser_1', 'kind': 'laser'}])
        self.assertEqual(plan, {'GunUDP_MagDefault': 'GunGun_MagDefault',
                                'GunUDP_MagIncreased': 'GunGun_MagExtended',
                                'EN_Silen_1': 'EN_Silen_2'})

    def test_custom_iron_sights_remap_the_exact_donor_animation_key(self):
        self.assertEqual(runtime.planned_collection_sids(
            ['Ironsights_03', 'EN_GLaunch_1'], [], [
                {'sid': 'GunTRS_AttachSights', 'kind': 'iron_sight', 'source_sid': 'Ironsights_03'},
                {'sid': 'EN_GLaunch_1', 'kind': 'grenade_launcher', 'source_sid': 'EN_GLaunch_1'}]),
            {'Ironsights_03': 'GunTRS_AttachSights'})

    def test_permanent_structural_parts_get_complete_entries_and_repair_empty_legacy_entries(self):
        default = Struct(attach_animation=Struct(character=None, weapon=None),
                         detach_animation=Struct(character=None, weapon=None))
        api = SimpleNamespace(AttachDetachAnimations=lambda: default.copy(), Name=Name, log_warning=Mock())
        parts = [{'sid': 'GunGun_Stock', 'kind': 'stock', 'permanent': True},
                 {'sid': 'GunGun_FoldingStock', 'kind': 'stock', 'permanent': True},
                 {'sid': 'GunGun_ShortBarrel', 'kind': 'grip', 'permanent': True},
                 {'sid': 'GunGun_SDBarrel', 'kind': 'silencer', 'permanent': True}]
        for empty in (False, True):
            with self.subTest(empty=empty):
                importer, collection = self.make(attachments=parts)
                importer.manifest['magazines'] = []
                internal = collection.get_editor_property('internal_animations')
                existing = {} if empty else {
                    Name('TopRailViper'): attach_entry('MG_rail'),
                    Name('GunGun_Stock'): attach_entry('MG_custom_stock'),
                    Name('GunGun_FoldingStock'): default.copy()}
                internal.set_editor_property('attaching_by_sid', existing)
                collection.set_editor_property('internal_animations', internal)
                generated = attach_entry('MG_structural_install')
                with patch.object(runtime, 'unreal', api), patch.object(
                        runtime.Importer, 'structural_attach_entry', create=True,
                        return_value=generated) as factory:
                    self.assertTrue(importer.sync_collection_sids(collection, {'lines': []}))
                    self.assertFalse(importer.sync_collection_sids(collection, {'lines': []}))
                factory.assert_called_once()
                result = self.maps(collection)['attaching_by_sid']
                self.assertEqual(set(result), set(existing) | {part['sid'] for part in parts})
                for sid, value in existing.items():
                    if sid != 'GunGun_FoldingStock':
                        self.assertEqual(result[sid].export_text(), value.export_text())
                for sid in {part['sid'] for part in parts} - (
                        set(existing) - {'GunGun_FoldingStock'}):
                    self.assertEqual(result[sid].export_text(), generated.export_text())
                    self.assertIsInstance(next(key for key in result if key == sid), Name)
                importer.library.save_loaded_asset.assert_called_once_with(collection)

    def test_failed_structural_binding_save_restores_original_and_is_fatal(self):
        importer, collection = self.make(attachments=[
            {'sid': 'GunGun_Stock', 'kind': 'stock', 'permanent': True}])
        before = collection.get_editor_property('internal_animations').export_text()
        importer.library.save_loaded_asset.return_value = False
        api = SimpleNamespace(AttachDetachAnimations=lambda: Struct(), Name=Name)
        with patch.object(runtime, 'unreal', api), patch.object(
                runtime.Importer, 'structural_attach_entry', create=True,
                return_value=attach_entry('MG_structural_install')):
            with self.assertRaisesRegex(RuntimeError, 'structural attachment bindings were restored'):
                importer.sync_collection_sids(collection, {'lines': []})
        self.assertEqual(collection.get_editor_property('internal_animations').export_text(), before)
        importer.library.save_loaded_asset.reset_mock()
        with patch.object(runtime, 'planned_collection_sids', side_effect=ValueError('Ambiguous donor')):
            with self.assertRaisesRegex(RuntimeError, 'cannot plan structural attachment bindings'):
                importer.sync_collection_sids(collection, {'lines': []})
        importer.library.save_loaded_asset.assert_not_called()
        self.assertEqual(collection.get_editor_property('internal_animations').export_text(), before)

    def test_partial_authored_structural_pair_is_not_silently_overwritten(self):
        partial = Struct(attach_animation=Struct(character='MG_custom', weapon=None))
        importer, collection = self.make(
            attaching={Name('GunGun_Stock'): partial},
            attachments=[{'sid': 'GunGun_Stock', 'kind': 'stock', 'permanent': True}])
        before = collection.get_editor_property('internal_animations').export_text()
        with self.assertRaisesRegex(RuntimeError, 'both character and weapon'):
            importer.sync_collection_sids(collection, {'lines': []})
        self.assertEqual(collection.get_editor_property('internal_animations').export_text(), before)
        importer.library.save_loaded_asset.assert_not_called()

    def test_structural_bindings_preserve_string_keyed_entries_without_duplicate_name_keys(self):
        class NativeName(str):
            def __hash__(self):
                return super().__hash__() ^ 1

        custom = attach_entry('MG_custom')
        importer, collection = self.make(attaching={
            'ProbeCustom': custom,
            'ProbeStock': Struct(attach_animation=Struct(character=None, weapon=None))},
            attachments=[
            {'sid': sid, 'kind': 'stock', 'permanent': True}
            for sid in ('ProbeBarrel', 'ProbeCustom', 'ProbeStock')])
        importer.manifest['magazines'] = []
        with patch.object(runtime, 'unreal', SimpleNamespace(Name=NativeName)), patch.object(
                runtime.Importer, 'structural_attach_entry',
                return_value=attach_entry('MG_install')):
            self.assertTrue(importer.sync_collection_sids(collection, {'lines': []}))
        result = self.maps(collection)['attaching_by_sid']
        self.assertEqual(len(result), 3)
        self.assertEqual(result['ProbeCustom'].export_text(), custom.export_text())
        self.assertEqual(result['ProbeStock'].export_text(), attach_entry('MG_install').export_text())

    def test_existing_shared_magazine_sid_replaces_donor_in_all_collection_maps(self):
        source = {
            Name('GunUDP_MagDefault'): reload_entry('MG_reload'),
            Name('GunUDP_MagIncreased'): reload_entry('MG_reload_increased')}
        attaching = {'GunUDP_MagIncreased': attach_entry('MG_mag_attach', 'MG_mag_detach')}
        importer, collection = self.make(reloading=source, attaching=attaching, attachments=())
        importer.manifest['magazines'] = [
            self.MAGAZINES[0], {'sid': 'SharedMagazine30', 'name': 'Extended', 'preinstalled': False}]
        before = self.maps(collection)
        with patch.object(runtime, 'warn') as warn:
            self.assertTrue(importer.sync_collection_sids(collection, {'lines': []}))
        warn.assert_not_called()
        after = self.maps(collection)
        for field in runtime.COLLECTION_SID_MAPS:
            self.assertIn('SharedMagazine30', after[field])
            self.assertNotIn('GunUDP_MagIncreased', after[field])
            self.assertEqual(after[field]['SharedMagazine30'].export_text(),
                             before[field]['GunUDP_MagIncreased'].export_text())
        self.assertFalse(importer.sync_collection_sids(collection, {'lines': []}))
        importer.library.save_loaded_asset.assert_called_once_with(collection)
        magazines = importer.manifest['magazines']
        self.assertEqual(runtime.swap_magazine_sids('GunUDP_MagIncreased', magazines), 'SharedMagazine30')
        self.assertEqual(runtime.swap_magazine_sids('SharedMagazine30', magazines), 'SharedMagazine30')

    def test_plan_removes_donor_even_when_target_already_present(self):
        self.assertEqual(runtime.planned_collection_sids(
            ['GunGun_MagDefault', 'GunUDP_MagDefault', 'EN_Silen_2'], self.MAGAZINES,
            [{'sid': 'EN_Silen_2', 'kind': 'silencer'}]),
            {'GunUDP_MagDefault': 'GunGun_MagDefault'})

    def test_attachment_key_is_not_used_as_a_magazine_template(self):
        self.assertEqual(runtime.planned_collection_sids(
            ['EN_Silen_1'], self.MAGAZINES, [{'sid': 'EN_Silen_2', 'kind': 'silencer'}]),
            {'EN_Silen_1': 'EN_Silen_2'})

    def test_missing_one_hand_and_silencer_entries_are_copied_from_template(self):
        importer, collection = self.make()
        before = self.maps(collection)
        report = {'lines': []}
        with patch.object(runtime, 'warn') as warn:
            self.assertTrue(importer.sync_collection_sids(collection, report))
        warn.assert_not_called()
        after = self.maps(collection)
        self.assertEqual({k: v.export_text() for k, v in after['reloading'].items()},
                         {k: v.export_text() for k, v in before['reloading'].items()})
        one_hand = after['one_hand_reloading']
        self.assertEqual(set(one_hand), {'GunGun_MagDefault', 'GunGun_MagExtended'})
        self.assertIsInstance(next(key for key in one_hand if key == 'GunGun_MagDefault'), Name)
        self.assertEqual(one_hand['GunGun_MagDefault'].export_text(),
                         before['one_hand_reloading']['GunUDP_MagDefault'].export_text())
        self.assertEqual(one_hand['GunGun_MagExtended'].export_text(),
                         before['one_hand_reloading']['GunUDP_MagIncreased'].export_text())
        attaching = after['attaching_by_sid']
        self.assertNotIn('EN_Silen_1', attaching)
        self.assertEqual(attaching['EN_Silen_2'].export_text(),
                         before['attaching_by_sid']['EN_Silen_1'].export_text())
        self.assertEqual(attaching['GunGun_MagDefault'].export_text(),
                         before['attaching_by_sid']['GunGun_MagDefault'].export_text())
        self.assertEqual(collection.get_editor_property('internal_animations').get_editor_property('shooting'),
                         {'loose': 'MG_shoot'})
        importer.library.save_loaded_asset.assert_called_once_with(collection)
        self.assertIn('collection one_hand_reloading: GunUDP_MagDefault -> GunGun_MagDefault (replaced)',
                      report['lines'])
        self.assertIn('collection attaching_by_sid: EN_Silen_1 -> EN_Silen_2 (replaced)', report['lines'])

    def test_existing_targets_are_preserved_and_old_duplicates_removed_in_every_map(self):
        importer, collection = self.make()
        internal = collection.get_editor_property('internal_animations')
        for field in runtime.COLLECTION_SID_MAPS:
            entries = internal.get_editor_property(field)
            entries[Name('GunUDP_MagDefault')] = reload_entry('MG_donor')
            entries[Name('GunGun_MagDefault')] = reload_entry('MG_custom')
            if field == 'attaching_by_sid':
                entries['EN_Silen_2'] = attach_entry('MG_custom_silencer')
                entries['UnrelatedAttachment'] = attach_entry('MG_unrelated')
            internal.set_editor_property(field, entries)
        collection.set_editor_property('internal_animations', internal)
        self.assertTrue(importer.sync_collection_sids(collection, {'lines': []}))
        for field, entries in self.maps(collection).items():
            self.assertNotIn('GunUDP_MagDefault', entries)
            self.assertEqual(entries['GunGun_MagDefault'].export_text(), reload_entry('MG_custom').export_text())
        entries = self.maps(collection)['attaching_by_sid']
        self.assertNotIn('EN_Silen_1', entries)
        self.assertEqual(entries['EN_Silen_2'].export_text(), attach_entry('MG_custom_silencer').export_text())
        self.assertEqual(entries['UnrelatedAttachment'].export_text(), attach_entry('MG_unrelated').export_text())

    def test_failed_save_restores_original_maps(self):
        importer, collection = self.make()
        before = collection.get_editor_property('internal_animations').export_text()
        importer.library.save_loaded_asset.return_value = False
        with patch.object(runtime, 'warn') as warn:
            self.assertFalse(importer.sync_collection_sids(collection, {'lines': []}))
        self.assertEqual(collection.get_editor_property('internal_animations').export_text(), before)
        self.assertIn('could not save', warn.call_args.args[0])

    def test_second_run_changes_nothing(self):
        importer, collection = self.make()
        importer.sync_collection_sids(collection, {'lines': []})
        importer.library.save_loaded_asset.reset_mock()
        self.assertFalse(importer.sync_collection_sids(collection, {'lines': []}))
        importer.library.save_loaded_asset.assert_not_called()

    def test_save_marks_the_owning_collection_dirty(self):
        importer, collection = self.make()
        saved = []

        def save(asset):
            if asset.dirty:
                saved.append(asset.get_editor_property('internal_animations').export_text())
            return True

        importer.library.save_loaded_asset.side_effect = save
        self.assertTrue(importer.sync_collection_sids(collection, {'lines': []}))
        self.assertEqual(saved, [collection.get_editor_property('internal_animations').export_text()])

    def test_generic_collection_repoint_never_text_imports_internal_maps(self):
        importer, collection = self.make()
        collection.__class__ = type('ExposedCollection', (Collection,), {
            '__dir__': lambda self: ['internal_animations']})
        with patch.object(importer, 'swap_magazines') as swap, \
                patch.object(importer, 'repoint_value') as repoint:
            self.assertFalse(importer.repoint_collection(collection, {}, {'lines': []}))
        swap.assert_not_called()
        repoint.assert_not_called()
        importer.library.save_loaded_asset.assert_not_called()

    def test_unchanged_collection_does_not_warn_that_magazines_need_manual_edits(self):
        importer, collection = self.make()
        importer.manifest['weapon'] = 'gun'
        importer.counts = {}
        importer.mod_assets = Mock(return_value={
            'sequence': {}, 'montage': {}, 'collection': {'gun': '/TestMod/gun/AnimCollection_fp_gun'}})
        importer.library.load_asset = Mock(return_value=collection)
        importer.repoint_collection = Mock(return_value=False)
        importer.sync_collection_sids = Mock(return_value=False)
        with patch.object(runtime, 'warn') as warn:
            importer.update_montages()
        warn.assert_not_called()

    def test_readback_mismatch_restores_original_and_does_not_save(self):
        importer, collection = self.make()
        before = collection.get_editor_property('internal_animations').export_text()
        with patch.object(runtime.Importer, 'collection_sids_match', return_value=False), \
                patch.object(runtime, 'warn') as warn:
            self.assertFalse(importer.sync_collection_sids(collection, {'lines': []}))
        self.assertEqual(collection.get_editor_property('internal_animations').export_text(), before)
        importer.library.save_loaded_asset.assert_not_called()
        warn.assert_called_once()

    def test_native_struct_and_map_views_do_not_mutate_the_rollback_snapshot(self):
        importer, collection = self.make()
        original = collection.get_editor_property('internal_animations')

        class NativeView(Struct):
            def get_editor_property(self, name):
                return self.values[name]

        internal = NativeView(**original.values)
        collection.values['internal_animations'] = internal
        collection.get_editor_property = lambda name: collection.values[name]
        before = internal.export_text()
        with patch.object(runtime, 'warn') as warn:
            self.assertTrue(importer.sync_collection_sids(collection, {'lines': []}))
        warn.assert_not_called()
        self.assertEqual(internal.export_text(), before)
        self.assertFalse(importer.sync_collection_sids(collection, {'lines': []}))

    def test_changed_existing_entry_fails_readback(self):
        importer, collection = self.make()
        original = collection.get_editor_property('internal_animations')
        internal = collection.get_editor_property('internal_animations')
        attaching = internal.get_editor_property('attaching_by_sid')
        attaching['EN_Silen_2'] = attaching['EN_Silen_1']
        attaching['EN_Silen_1'] = attach_entry('MG_other')
        internal.set_editor_property('attaching_by_sid', attaching)
        collection.set_editor_property('internal_animations', internal)
        self.assertFalse(runtime.Importer.collection_sids_match(
            collection, original, {'attaching_by_sid': {'EN_Silen_1': 'EN_Silen_2'}}))

    def test_silencer_without_template_entry_warns(self):
        importer, collection = self.make(attaching={'GunGun_MagDefault': attach_entry('MG_mag_attach')})
        with patch.object(runtime, 'warn') as warn:
            importer.sync_collection_sids(collection, {'lines': []})
        self.assertTrue(any('EN_Silen_2' in call.args[0] for call in warn.call_args_list))

    def test_no_magazines_or_attachments_leaves_collection_alone(self):
        importer, collection = self.make()
        importer.manifest = {}
        before = collection.get_editor_property('internal_animations').export_text()
        self.assertFalse(importer.sync_collection_sids(collection, {'lines': []}))
        self.assertEqual(collection.get_editor_property('internal_animations').export_text(), before)


class AttachmentNotify(Properties):
    def get_class(self):
        return SimpleNamespace(get_name=lambda: self.values.get('class_name', 'AnimNotify_AttachItem'))


class AttachmentNotifyTests(unittest.TestCase):
    PATH = '/Mod/Animations/Player/gun/Attaches/MG_fp_gun_silencer_attach'

    def setUp(self):
        self.unreal = SimpleNamespace(AnimationLibrary=SimpleNamespace(
            get_animation_notify_events=Mock(side_effect=lambda asset: asset.values['events'])))
        patcher = patch.object(runtime, 'unreal', self.unreal)
        patcher.start()
        self.addCleanup(patcher.stop)

    def make(self, sids=('EN_Silen_1', 'EN_Silen_1')):
        importer = runtime.Importer.__new__(runtime.Importer)
        importer.manifest = {
            'game_root': '/Mod', 'weapon': 'gun', 'magazines': CollectionSidTests.MAGAZINES,
            'attachments': [{'sid': 'EN_Silen_2', 'kind': 'silencer'}],
        }
        importer.library = SimpleNamespace(save_loaded_asset=Mock(return_value=True))
        notifies = [
            AttachmentNotify(path=self.PATH + '.MG_fp_gun_silencer_attach:Notify_' + str(index),
                             binded_attach_sid=Name(sid), attach_action=action)
            for index, (sid, action) in enumerate(zip(sids, ('join_hand', 'attach_weapon')))
        ]
        montage = Properties(path=self.PATH + '.MG_fp_gun_silencer_attach',
                             events=[Properties(notify=n) for n in notifies])
        return importer, montage, notifies

    def test_both_donor_silencer_notifies_use_configured_sid(self):
        importer, montage, notifies = self.make()
        report = {'lines': []}
        self.assertTrue(importer.sync_attachment_notifies(montage, report))
        self.assertEqual([n.get_editor_property('binded_attach_sid') for n in notifies],
                         ['EN_Silen_2', 'EN_Silen_2'])
        self.assertTrue(all(isinstance(n.get_editor_property('binded_attach_sid'), Name) for n in notifies))
        self.assertEqual([n.get_editor_property('attach_action') for n in notifies],
                         ['join_hand', 'attach_weapon'])
        importer.library.save_loaded_asset.assert_called_once_with(montage)
        self.unreal.AnimationLibrary.get_animation_notify_events.assert_called_once_with(montage)
        self.assertEqual(len(report['lines']), 2)
        self.assertIn('notify BindedAttachSid EN_Silen_1 -> EN_Silen_2', report['lines'][0])
        importer.library.save_loaded_asset.reset_mock()
        self.assertFalse(importer.sync_attachment_notifies(montage, {'lines': []}))
        importer.library.save_loaded_asset.assert_not_called()

    def test_magazine_notifies_follow_default_and_extended_roles(self):
        importer, montage, notifies = self.make(('GunUDP_MagDefault', 'GunUDP_MagIncreased'))
        self.assertTrue(importer.sync_attachment_notifies(montage, {'lines': []}))
        self.assertEqual([n.get_editor_property('binded_attach_sid') for n in notifies],
                         ['GunGun_MagDefault', 'GunGun_MagExtended'])

    def test_custom_silencer_sid_is_used(self):
        importer, montage, notifies = self.make()
        importer.manifest['attachments'] = [{'sid': 'GunGun_Silencer', 'kind': 'silencer'}]
        self.assertTrue(importer.sync_attachment_notifies(montage, {'lines': []}))
        self.assertEqual(notifies[0].get_editor_property('binded_attach_sid'), 'GunGun_Silencer')

    def test_unrelated_notifies_and_unbound_sids_are_untouched(self):
        importer, montage, notifies = self.make(('', 'UnknownAttachment'))
        notifies[1].values['class_name'] = 'AnimNotify_AkEvent_C'
        self.assertFalse(importer.sync_attachment_notifies(montage, {'lines': []}))
        self.assertEqual([n.get_editor_property('binded_attach_sid') for n in notifies],
                         ['', 'UnknownAttachment'])
        importer.library.save_loaded_asset.assert_not_called()

    def test_ambiguous_custom_silencers_warn_before_changing_anything(self):
        importer, montage, notifies = self.make()
        importer.manifest['attachments'] = [
            {'sid': sid, 'kind': 'silencer'} for sid in ('CustomA', 'CustomB')]
        with patch.object(runtime, 'warn') as warn:
            self.assertFalse(importer.sync_attachment_notifies(montage, {'lines': []}))
        self.assertEqual(notifies[0].get_editor_property('binded_attach_sid'), 'EN_Silen_1')
        self.assertIn('multiple silencer replacements', warn.call_args.args[0])
        importer.library.save_loaded_asset.assert_not_called()

    def test_bad_readback_restores_both_notifies_without_saving(self):
        importer, montage, notifies = self.make()
        setter = notifies[1].set_editor_property
        notifies[1].set_editor_property = lambda field, value: setter(
            field, Name('wrong') if value == 'EN_Silen_2' else value)
        with patch.object(runtime, 'warn') as warn:
            self.assertFalse(importer.sync_attachment_notifies(montage, {'lines': []}))
        self.assertEqual([n.get_editor_property('binded_attach_sid') for n in notifies],
                         ['EN_Silen_1', 'EN_Silen_1'])
        self.assertIn('did not read back', warn.call_args.args[0])
        importer.library.save_loaded_asset.assert_not_called()

    def test_failed_save_restores_notifies_and_warns(self):
        importer, montage, notifies = self.make()
        importer.library.save_loaded_asset.return_value = False
        with patch.object(runtime, 'warn') as warn:
            self.assertFalse(importer.sync_attachment_notifies(montage, {'lines': []}))
        self.assertEqual([n.get_editor_property('binded_attach_sid') for n in notifies],
                         ['EN_Silen_1', 'EN_Silen_1'])
        self.assertIn('could not save', warn.call_args.args[0])

    def test_shared_montage_is_rejected(self):
        importer, montage, notifies = self.make()
        montage.values['path'] = '/Game/Attaches/MG_fp_udp_silencer_attach.MG_fp_udp_silencer_attach'
        with self.assertRaisesRegex(RuntimeError, 'mod-owned'):
            importer.sync_attachment_notifies(montage, {'lines': []})
        self.assertEqual(notifies[0].get_editor_property('binded_attach_sid'), 'EN_Silen_1')
        importer.library.save_loaded_asset.assert_not_called()

    def test_notify_update_runs_when_sequence_repoint_changes_nothing(self):
        importer, montage, notifies = self.make()
        importer.counts = {}
        importer.mod_assets = lambda: {'montage': {self.PATH.lower(): self.PATH}, 'collection': {}}
        importer.library.load_asset = Mock(return_value=montage)
        importer.repoint_montage = Mock(return_value=False)
        with patch.object(runtime, 'warn'), patch.object(runtime, 'log'):
            importer.update_montages()
        self.assertEqual(notifies[0].get_editor_property('binded_attach_sid'), 'EN_Silen_2')
        self.assertEqual(importer.counts['montages/collections updated'], 1)


class FakeAssetLibrary:
    """Path-keyed montage store with EditorAssetLibrary's duplicate/delete/save calls."""
    def __init__(self, *montages):
        self.assets = {m.get_path_name().split('.')[0]: m for m in montages}
        self.saved = []
        self.failing = set()

    def does_asset_exist(self, path):
        return path in self.assets

    def load_asset(self, path):
        return self.assets.get(path)

    def duplicate_asset(self, source, target):
        name = target.rsplit('/', 1)[-1]
        copy_ = copy.deepcopy(self.assets[source])
        copy_.values['path'] = f'{target}.{name}'
        for event in copy_.values['events']:
            notify = event.values['notify']
            notify.values['path'] = f'{target}.{name}:' + notify.values['path'].rsplit(':', 1)[-1]
        self.assets[target] = copy_
        return copy_

    def delete_asset(self, path):
        return self.assets.pop(path, None) is not None

    def save_loaded_asset(self, asset):
        self.saved.append(asset.get_name())
        return asset.get_name() not in self.failing


class CollectionAliasTests(unittest.TestCase):
    """A custom optic copied from a donor that stays configured needs its own AttachingBySID entry."""
    FOLDER = '/Mod/Animations/Player/gun/Attaches/'
    ATTACHMENTS = [{'sid': 'EN_GoloScope_1', 'source_sid': 'EN_GoloScope_1'},
                   {'sid': 'GunGun_AttachDot', 'kind': 'scope', 'source_sid': 'EN_GoloScope_1'}]

    def setUp(self):
        patcher = patch.object(runtime, 'unreal', SimpleNamespace(AnimationLibrary=SimpleNamespace(
            get_animation_notify_events=lambda asset: asset.values['events'])))
        patcher.start()
        self.addCleanup(patcher.stop)

    @classmethod
    def montage(cls, name, sids=()):
        path = cls.FOLDER + name
        return Properties(path=f'{path}.{name}', events=[
            Properties(notify=AttachmentNotify(path=f'{path}.{name}:Notify_{index}', binded_attach_sid=Name(sid)))
            for index, sid in enumerate(sids)])

    def make(self, attachments=ATTACHMENTS):
        player = self.montage('MG_fp_gun_sight_attach', ('EN_GoloScope_1', 'EN_GoloScope_1'))
        weapon = self.montage('MG_gun_fp_sight_attach')
        detach = self.montage('MG_fp_gun_sight_detach')
        empty = Struct(character=None, character_left_hand=None, weapon=None)
        entry = Struct(attach_animation=Struct(character=player, character_left_hand=None, weapon=weapon),
                       detach_animation=Struct(character=detach, character_left_hand=None, weapon=None),
                       detach_twin_magazine_shifted=empty)
        collection = Collection(internal_animations=Struct(
            reloading={}, one_hand_reloading={}, attaching_by_sid={Name('EN_GoloScope_1'): entry}))
        importer = runtime.Importer.__new__(runtime.Importer)
        importer.manifest = {'game_root': '/Mod', 'attachments': list(attachments)}
        importer.library = FakeAssetLibrary(player, weapon, detach)
        return importer, collection, player

    @staticmethod
    def attaching(collection):
        return collection.get_editor_property('internal_animations').get_editor_property('attaching_by_sid')

    @staticmethod
    def sids(montage):
        return [e.values['notify'].get_editor_property('binded_attach_sid') for e in montage.values['events']]

    def test_custom_scope_without_its_own_eye_socket_warns(self):
        class Mesh:
            def __init__(self, sockets):
                self.sockets = sockets

            def find_socket(self, name):
                return object() if name in self.sockets else None

            def get_name(self):
                return 'SK_gun'
        meshes = {'/Mod/SK_gun': Mesh({'EN_GoloScope_1'}),
                  '/Mod/SK_ok': Mesh({'EN_GoloScope_1', 'GunGun_AttachDot'})}
        importer = runtime.Importer.__new__(runtime.Importer)
        importer.library = SimpleNamespace(load_asset=meshes.get)
        with patch.object(runtime, 'unreal', SimpleNamespace(SkeletalMesh=Mesh)):
            for path, expected in (('/Mod/SK_gun', 1), ('/Mod/SK_ok', 0)):
                importer.manifest = {'attachments': self.ATTACHMENTS, 'weapon_sockets': {'mesh': path}}
                with patch.object(runtime, 'warn') as warn:
                    importer.check_custom_scope_sockets()
                self.assertEqual(warn.call_count, expected, path)
                if expected:
                    self.assertIn('mesh socket GunGun_AttachDot', warn.call_args[0][0])

    def test_plan_aliases_only_custom_items_whose_donor_entry_stays(self):
        self.assertEqual(runtime.planned_attachment_aliases(['EN_GoloScope_1'], self.ATTACHMENTS, {}),
                         {'GunGun_AttachDot': 'EN_GoloScope_1'})
        self.assertEqual(runtime.planned_attachment_aliases(
            ['EN_GoloScope_1', 'GunGun_AttachDot'], self.ATTACHMENTS, {}), {})
        shared = [{'sid': sid, 'kind': 'scope', 'source_sid': 'EN_GoloScope_1'} for sid in ('DotA', 'DotB')]
        replacements = runtime.planned_collection_sids(['EN_GoloScope_1'], [], shared)
        self.assertEqual(replacements, {})
        self.assertEqual(runtime.planned_attachment_aliases(['EN_GoloScope_1'], shared, replacements),
                         {'DotA': 'EN_GoloScope_1', 'DotB': 'EN_GoloScope_1'})
        self.assertEqual(runtime.planned_attachment_aliases(
            ['EN_GoloScope_1'], self.ATTACHMENTS[1:], {'EN_GoloScope_1': 'GunGun_AttachDot'}), {})

    def test_custom_sid_gets_copied_entry_with_its_own_attach_montage(self):
        importer, collection, player = self.make()
        before = self.attaching(collection)['EN_GoloScope_1'].export_text()
        report = {'lines': []}
        with patch.object(runtime, 'warn') as warn:
            self.assertTrue(importer.sync_collection_sids(collection, report))
        warn.assert_not_called()
        entries = self.attaching(collection)
        self.assertEqual(entries['EN_GoloScope_1'].export_text(), before)
        self.assertIsInstance(next(key for key in entries if key == 'GunGun_AttachDot'), Name)
        attach = entries['GunGun_AttachDot'].get_editor_property('attach_animation')
        copied = attach.get_editor_property('character')
        self.assertEqual(copied.get_path_name().split('.')[0],
                         self.FOLDER + 'MG_fp_gun_sight_attach_GunGun_AttachDot')
        self.assertEqual(self.sids(copied), ['GunGun_AttachDot'] * 2)
        self.assertEqual(self.sids(player), ['EN_GoloScope_1'] * 2)
        self.assertEqual(attach.get_editor_property('weapon').get_path_name(),
                         self.FOLDER + 'MG_gun_fp_sight_attach.MG_gun_fp_sight_attach')
        detach = entries['GunGun_AttachDot'].get_editor_property('detach_animation')
        self.assertEqual(detach.get_editor_property('character').get_path_name(),
                         self.FOLDER + 'MG_fp_gun_sight_detach.MG_fp_gun_sight_detach')
        self.assertIn('collection attaching_by_sid: GunGun_AttachDot copied from EN_GoloScope_1', report['lines'])
        self.assertFalse(importer.sync_collection_sids(collection, {'lines': []}))

    def test_failed_collection_save_deletes_the_copied_montage(self):
        importer, collection, _player = self.make()
        before = collection.get_editor_property('internal_animations').export_text()
        importer.library.failing = {'AnimCollection_fp_gun'}
        with patch.object(runtime, 'warn'):
            self.assertFalse(importer.sync_collection_sids(collection, {'lines': []}))
        self.assertEqual(collection.get_editor_property('internal_animations').export_text(), before)
        self.assertFalse(importer.library.does_asset_exist(self.FOLDER + 'MG_fp_gun_sight_attach_GunGun_AttachDot'))

    def test_failed_montage_copy_save_deletes_the_copy_and_skips_the_alias(self):
        importer, collection, _player = self.make()
        before = collection.get_editor_property('internal_animations').export_text()
        importer.library.failing = {'MG_fp_gun_sight_attach_GunGun_AttachDot.MG_fp_gun_sight_attach_GunGun_AttachDot'}
        with patch.object(runtime, 'warn') as warn:
            self.assertFalse(importer.sync_collection_sids(collection, {'lines': []}))
        self.assertIn('could not save', warn.call_args.args[0])
        self.assertEqual(collection.get_editor_property('internal_animations').export_text(), before)
        self.assertFalse(importer.library.does_asset_exist(self.FOLDER + 'MG_fp_gun_sight_attach_GunGun_AttachDot'))

    def test_uncopyable_alias_warns_but_keeps_other_replacements(self):
        importer, collection, _player = self.make()
        importer.manifest['magazines'] = [{'sid': 'GunGun_MagDefault', 'name': 'Default', 'preinstalled': True}]
        internal = collection.get_editor_property('internal_animations')
        internal.set_editor_property('reloading', {Name('GunUDP_MagDefault'): reload_entry('MG_reload')})
        collection.set_editor_property('internal_animations', internal)
        importer.manifest['game_root'] = '/Other'
        with patch.object(runtime, 'warn') as warn:
            self.assertTrue(importer.sync_collection_sids(collection, {'lines': []}))
        self.assertIn('not a mod-owned montage', warn.call_args.args[0])
        internal = collection.get_editor_property('internal_animations')
        self.assertIn('GunGun_MagDefault', internal.get_editor_property('reloading'))
        self.assertNotIn('GunGun_AttachDot', self.attaching(collection))


if __name__ == '__main__':
    unittest.main()
