"""Verify grip reload initialization on a disposable ZoneKit mod.

Create and mount an empty ArsenalGripProbe mod, then run in ZoneKit:
    py "<this file>" --report "<external report.json>"
Repeat in a fresh process with the same report and --verify-saved. This test creates
uniquely named disposable assets and never writes to the shared donor skeleton.
"""
import argparse
import json
import math
from pathlib import Path
import types
import uuid

import unreal


MOUNT = '/ArsenalGripProbe'
DONOR = '/Game/_STALKER2/Animations/Player/AnimSequences/smg/viper/Idle/AS_fp_viper_idle'


def importer():
    source = Path(__file__).resolve().parents[1] / 'stalker2_arsenal' / 'unreal_import.py'
    code = source.read_text(encoding='utf-8').rsplit('\nif unreal is not None or __name__', 1)[0]
    module = types.ModuleType('arsenal_grip_curve_test')
    exec(compile(code, str(source), 'exec'), module.__dict__)
    result = module.Importer.__new__(module.Importer)
    result.manifest = {'game_root': MOUNT}
    result.library = unreal.EditorAssetLibrary
    result.counts = {}
    return result


def keys(montage):
    times, values = unreal.AnimationLibrary.get_float_keys(montage, 'left_hand_curve')
    return [list(times), list(values)]


def close_keys(actual, expected):
    return (len(actual) == len(expected)
            and all(len(a) == len(b) and all(math.isclose(x, y, rel_tol=0, abs_tol=0.0001)
                                             for x, y in zip(a, b))
                    for a, b in zip(actual, expected)))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--report', required=True)
    parser.add_argument('--verify-saved', action='store_true')
    args, _unknown = parser.parse_known_args()
    report = Path(args.report).resolve()
    library = unreal.EditorAssetLibrary
    if not unreal.PluginBlueprintLibrary.is_plugin_mounted(MOUNT[1:]):
        raise RuntimeError('Mount the disposable ArsenalGripProbe mod before running this test.')
    registry = unreal.AssetRegistryHelpers.get_asset_registry()
    registry.scan_paths_synchronous([MOUNT], force_rescan=True)
    if args.verify_saved:
        proof = json.loads(report.read_text(encoding='utf-8'))
        if not proof['asset'].startswith(MOUNT + '/GripReloadCurveProbe/'):
            raise RuntimeError('Report does not identify a disposable grip-curve fixture.')
        montage = library.load_asset(proof['asset'])
        if not isinstance(montage, unreal.AnimMontage) or not close_keys(keys(montage), proof['edited_keys']):
            raise RuntimeError('Artist-adjusted curve did not survive a fresh-process reload.')
        if importer().initialize_grip_reload_curve(montage, 'player', 'reload_tactical'):
            raise RuntimeError('Fresh-process reimport replaced the artist-adjusted curve.')
        proof['fresh_process_verified'] = True
        report.write_text(json.dumps(proof, indent=2), encoding='utf-8')
        print('GRIP_RELOAD_CURVE_FRESH_PROCESS_PASSED')
        return

    donor = library.load_asset(DONOR)
    if not isinstance(donor, unreal.AnimSequence):
        raise RuntimeError('Cannot load the read-only Viper idle donor.')
    folder = MOUNT + '/GripReloadCurveProbe/' + uuid.uuid4().hex
    skeleton_path, sequence_path, montage_path = (folder + '/SK_Probe', folder + '/AS_Probe', folder + '/MG_Probe')
    skeleton = library.duplicate_loaded_asset(donor.get_editor_property('skeleton'), skeleton_path)
    if skeleton is None or not str(skeleton.get_path_name()).startswith(skeleton_path + '.'):
        raise RuntimeError('Could not create the disposable skeleton.')
    tools = unreal.AssetToolsHelpers.get_asset_tools()
    factory = unreal.AnimSequenceFactory()
    factory.set_editor_property('target_skeleton', skeleton)
    sequence = tools.create_asset('AS_Probe', folder, unreal.AnimSequence, factory)
    if sequence is None or sequence.get_editor_property('skeleton') != skeleton:
        raise RuntimeError('Could not create the disposable sequence.')
    sequence.controller.set_number_of_frames(unreal.FrameNumber(30), False)
    if not library.save_loaded_asset(skeleton, False) or not library.save_loaded_asset(sequence, False):
        raise RuntimeError('Could not save the disposable skeleton and sequence.')
    factory = unreal.AnimMontageFactory()
    factory.set_editor_property('source_animation', sequence)
    factory.set_editor_property('target_skeleton', skeleton)
    montage = tools.create_asset('MG_Probe', folder, unreal.AnimMontage, factory)
    if (not isinstance(montage, unreal.AnimMontage)
            or str(montage.get_path_name()).split('.')[0] != montage_path
            or montage.get_editor_property('skeleton') != skeleton):
        raise RuntimeError('Could not create a montage using the disposable skeleton.')
    length = montage.get_play_length()
    instance = importer()
    if not instance.initialize_grip_reload_curve(montage, 'player', 'reload_tactical'):
        raise RuntimeError('Missing curve was not initialized.')
    expected = [[value * length / 1.7333333 for value in (0, 0.2, 1.5416667, 1.7416667)],
                [0, 1, 1, 0]]
    if not close_keys(keys(montage), expected):
        raise RuntimeError('Initialized curve does not contain the scaled tactical reference keys.')
    if skeleton.get_package() in unreal.EditorLoadingAndSavingUtils.get_dirty_content_packages():
        raise RuntimeError('Curve initialization dirtied the disposable skeleton.')
    unreal.AnimationLibrary.add_float_curve_key(montage, 'left_hand_curve', 0.3 * length, 0.42)
    edited = keys(montage)
    if not library.save_loaded_asset(montage, False):
        raise RuntimeError('Could not save the artist-adjusted test curve.')
    if instance.initialize_grip_reload_curve(montage, 'player', 'reload_tactical') or not close_keys(
            keys(montage), edited):
        raise RuntimeError('Reimport replaced the artist-adjusted curve.')
    mode = unreal.ReloadPackagesInteractionMode.ASSUME_POSITIVE
    if not unreal.EditorLoadingAndSavingUtils.reload_packages([montage.get_package()], mode):
        raise RuntimeError('Could not reload the disposable montage.')
    montage = library.load_asset(montage_path)
    if not isinstance(montage, unreal.AnimMontage) or not close_keys(keys(montage), edited):
        raise RuntimeError('Artist-adjusted curve did not survive the package reload.')
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps({'asset': montage_path, 'edited_keys': edited}, indent=2), encoding='utf-8')
    print('GRIP_RELOAD_CURVE_TEST_PASSED')


if __name__ == '__main__':
    main()
