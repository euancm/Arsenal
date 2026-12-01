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
    if '--verify-saved' not in sys.argv:
        importer.create_inspect_montages()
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
        unreal.log(f'INSPECT_VERIFIED {kind} {montage.get_path_name()} {montage.get_play_length()}')
    if library.list_assets(MOUNT + '/Arsenal/InspectStaging', recursive=True, include_folder=False):
        raise RuntimeError('Inspect staging assets were not cleaned up.')
    unreal.log('INSPECT_NATIVE_TEST_PASSED')


main()
