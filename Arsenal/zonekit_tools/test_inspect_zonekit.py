"""Native inspect montage regression; writes only to the disposable /ArsenalInspectProbe mod.

CreatePlainMod.bat ArsenalInspectProbe, then start ZoneKit with -EnablePlugins=ArsenalInspectProbe.
Run this script from the Python bar, or with -run=pythonscript -script="<this file>".
Double Windows backslashes in quoted -script paths; Unreal unescapes those arguments.
Repeat in a fresh process with --verify-saved to check persisted sequences and playback slots.
Never point this test at a real weapon mod.
"""
from pathlib import Path
import sys

import unreal

MOUNT = '/ArsenalInspectProbe'
WEAPON = 'arsenalinspectprobe'


def main():
    source = Path(__file__).resolve().parents[1] / 'stalker2_arsenal'
    runtime = {'__name__': 'arsenal_inspect_test', '__file__': str(source / 'unreal_import.py')}
    exec(compile((source / 'unreal_import.py').read_text(encoding='utf-8').rsplit(
        '\nif unreal is not None or __name__', 1)[0], str(source / 'unreal_import.py'), 'exec'), runtime)
    setup = (source / 'unreal_setup.py').read_text(encoding='utf-8').rsplit(
        '\nif unreal is not None or __name__', 1)[0]
    runtime['SETUP_SOURCE'] = setup.replace(
        'PATCHER_SOURCE = None', 'PATCHER_SOURCE = ' + repr(
            (source / 'uasset_patch.py').read_text(encoding='utf-8')), 1)
    library = unreal.EditorAssetLibrary
    if not unreal.PluginBlueprintLibrary.is_plugin_mounted(MOUNT.strip('/')):
        raise RuntimeError('Enable the disposable ArsenalInspectProbe mod before running this test.')
    unreal.AssetRegistryHelpers.get_asset_registry().scan_paths_synchronous([MOUNT], force_rescan=True)
    roots = {'player': f'{MOUNT}/_STALKER2/Animations/Player/AnimSequences/ar/{WEAPON}',
             'weapon': f'{MOUNT}/_STALKER2/Animations/Weapons/ar/{WEAPON}'}
    stems = {'player': f'fp_{WEAPON}', 'weapon': f'{WEAPON}_fp'}
    manifest = {'weapon': WEAPON, 'game_root': MOUNT, 'animations': {}, 'inspect': {}}
    sequences = {}
    for kind, root in roots.items():
        folder = root + ('/Unique' if kind == 'player' else '/AnimSequences/fp/Unique')
        path = folder + f'/AS_{stems[kind]}_inspect'
        if '--verify-saved' not in sys.argv:
            donor_root = ('/Game/_STALKER2/Animations/Player/AnimSequences/ar/m16/Idle'
                          if kind == 'player' else
                          '/Game/_STALKER2/Animations/Weapons/ar/m16/AnimSequences/fp/Idle')
            donor_stem = 'fp_m16' if kind == 'player' else 'm16_fp'
            donor = library.load_asset(f'{donor_root}/AS_{donor_stem}_idle')
            if donor is None:
                raise RuntimeError(f'Cannot load the {kind} M16 idle donor.')
            skeleton_path = MOUNT + '/Skeletons/SK_' + kind
            skeleton = (library.load_asset(skeleton_path) if library.does_asset_exist(skeleton_path) else
                        library.duplicate_loaded_asset(donor.get_editor_property('skeleton'), skeleton_path))
            if skeleton is None:
                raise RuntimeError(f'Cannot load or create the disposable skeleton: {skeleton_path}')
            sequence = library.load_asset(path) if library.does_asset_exist(path) else None
            if sequence is not None and sequence.get_editor_property('skeleton') != skeleton:
                raise RuntimeError(f'Unexpected skeleton on the disposable fixture: {path}')
            if sequence is None:
                factory = unreal.AnimSequenceFactory()
                factory.set_editor_property('target_skeleton', skeleton)
                sequence = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
                    path.rsplit('/', 1)[1], folder, unreal.AnimSequence, factory)
            if skeleton is None or sequence is None:
                raise RuntimeError('Cannot create disposable inspect fixtures.')
            sequence.controller.set_number_of_frames(unreal.FrameNumber(21), False)
            if not unreal.AnimationLibrary.get_animation_track_names(sequence):
                pose = unreal.AnimPoseExtensions.get_anim_pose_at_time(donor, 0, runtime['raw_pose_options']())
                for name in unreal.AnimationLibrary.get_animation_track_names(donor):
                    transform = unreal.AnimPoseExtensions.get_bone_pose(pose, name, unreal.AnimPoseSpaces.LOCAL)
                    if (not sequence.controller.add_bone_curve(name, False)
                            or not sequence.controller.set_bone_track_keys(
                                name, [transform.translation] * 22, [transform.rotation] * 22,
                                [transform.scale3d] * 22, should_transact=False)):
                        raise RuntimeError(f'Cannot initialise inspect fixture track: {name}')
            reference_path = folder.rsplit('/Unique', 1)[0] + f'/Idle/AS_{stems[kind]}_idle'
            reference = (library.load_asset(reference_path) if library.does_asset_exist(reference_path)
                         else library.duplicate_loaded_asset(sequence, reference_path))
            if reference is None:
                raise RuntimeError('Cannot create the mod-owned inspect idle reference.')
            if kind == 'weapon':
                reference.set_editor_properties({
                    'force_root_lock': True,
                    'root_motion_root_lock': unreal.RootMotionRootLock.REF_POSE,
                    'enable_root_motion': False,
                })
                sequence.set_editor_property('force_root_lock', False)
            if not library.save_loaded_asset(reference, False):
                raise RuntimeError('Cannot save the mod-owned inspect idle reference.')
            if sequence.get_play_length() <= 0:
                raise RuntimeError('Cannot initialise the disposable inspect fixture duration.')
            if not library.save_loaded_asset(skeleton, False) or not library.save_loaded_asset(sequence, False):
                raise RuntimeError('Cannot save disposable inspect fixtures.')
        sequences[kind] = library.load_asset(path)
        if sequences[kind] is None:
            raise RuntimeError(f'Missing saved inspect fixture: {path}')
        manifest['animations'][kind] = [path[len(MOUNT) + 1:] + '.fbx']
        manifest['inspect'][kind] = {'sequence': path, 'montage': folder + f'/MG_{stems[kind]}_inspect'}
    importer = runtime['Importer'].__new__(runtime['Importer'])
    importer.manifest, importer.library = manifest, library
    importer.tools, importer.counts = unreal.AssetToolsHelpers.get_asset_tools(), {}
    def poses(sequence):
        names = unreal.AnimationLibrary.get_animation_track_names(sequence)
        if not names:
            raise RuntimeError('Inspect fixture needs raw tracks; recreate the disposable fixtures.')
        options = runtime['raw_pose_options']()
        result = []
        for fraction in (0, 0.5, 1):
            pose = unreal.AnimPoseExtensions.get_anim_pose_at_time(
                sequence, fraction * sequence.get_play_length(), options)
            result.extend(unreal.AnimPoseExtensions.get_bone_pose(
                pose, name, unreal.AnimPoseSpaces.LOCAL) for name in names)
        return result
    if '--verify-saved' not in sys.argv:
        before_poses = {kind: poses(sequence) for kind, sequence in sequences.items()}
        importer.create_inspect_montages()
        for kind, sequence in sequences.items():
            after = poses(sequence)
            if len(after) != len(before_poses[kind]) or any(
                    not runtime['transforms_equal'](a, b) for a, b in zip(before_poses[kind], after)):
                raise RuntimeError(f'Inspect additive configuration changed authored full poses: {kind}')
        for index, sequence in enumerate(sequences.values()):
            before = sequence.get_play_length()
            frames = 37 + index * 12
            sequence.controller.set_number_of_frames(unreal.FrameNumber(frames), False)
            if sequence.get_play_length() == before or not library.save_loaded_asset(sequence, False):
                raise RuntimeError('Inspect fixture duration did not change or could not be saved.')
        importer.create_inspect_montages()
        importer.create_inspect_montages()
    for kind, entry in manifest['inspect'].items():
        montage = library.load_asset(entry['montage'])
        if montage is None:
            raise RuntimeError(f'Missing generated inspect montage: {entry["montage"]}')
        importer.check_inspect_montage(
            montage, sequences[kind], 'MainActionSlot' if kind == 'player' else 'DefaultSlot')
        sequence = sequences[kind]
        expected = (unreal.AdditiveAnimationType.AAT_ROTATION_OFFSET_MESH_SPACE if kind == 'player'
                    else unreal.AdditiveAnimationType.AAT_NONE)
        if sequence.get_editor_property('additive_anim_type') != expected:
            raise RuntimeError(f'Unexpected inspect additive type: {kind}')
        if kind == 'weapon':
            reference = library.load_asset(
                entry['montage'].rsplit('/Unique/', 1)[0] + f'/Idle/AS_{stems[kind]}_idle')
            for key in ('force_root_lock', 'root_motion_root_lock', 'enable_root_motion'):
                if sequence.get_editor_property(key) != reference.get_editor_property(key):
                    raise RuntimeError(f'Inspect weapon did not retain idle root motion: {key}')
        if kind == 'player':
            reference = library.load_asset(roots[kind] + f'/Idle/AS_{stems[kind]}_idle')
            if (sequence.get_editor_property('ref_pose_seq') != reference
                    or sequence.get_editor_property('ref_pose_type') != unreal.AdditiveBasePoseType.ABPT_ANIM_FRAME
                    or sequence.get_editor_property('ref_frame_index') != 0):
                raise RuntimeError('Inspect did not retain its mod-owned idle reference.')
            options = runtime['raw_pose_options']()
            options.retrieve_additive_as_full_pose = False
            pose = unreal.AnimPoseExtensions.get_anim_pose_at_time(sequence, 0, options)
            for name in ('jnt_root', 'jnt_hips', 'jnt_spine_01', 'jnt_spine_02', 'jnt_spine_03'):
                transform = unreal.AnimPoseExtensions.get_bone_pose(pose, name, unreal.AnimPoseSpaces.LOCAL)
                if any(abs(value) > 1e-4 for value in (
                        transform.translation.x, transform.translation.y, transform.translation.z)):
                    raise RuntimeError(f'Neutral inspect pose has a nonzero additive offset: {name}')
        unreal.log(f'INSPECT_VERIFIED {kind} {montage.get_path_name()} {montage.get_play_length()}')
    if library.list_assets(MOUNT + '/Arsenal/InspectStaging', recursive=True, include_folder=False):
        raise RuntimeError('Inspect staging assets were not cleaned up.')
    unreal.log('INSPECT_NATIVE_TEST_PASSED')


main()
