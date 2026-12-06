"""Verify native grip import/binding on /ArsenalGripProbe only.

Create that empty disposable mod in ZoneKit first. Run in its Python bar:
    py "<this file>" --fbx "<external grip FBX>" --report "<external report.json>"

Imports one player pose, copies the native player skeleton and Viper collection,
then verifies native grip references after save/reload. Never targets a real weapon mod.
"""
import argparse
import json
from pathlib import Path

import unreal


MOUNT = '/ArsenalGripProbe'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--fbx', required=True)
    parser.add_argument('--report', required=True)
    args = parser.parse_args()
    if not unreal.PluginBlueprintLibrary.is_plugin_mounted(MOUNT[1:]):
        raise RuntimeError('Create and mount the disposable ArsenalGripProbe mod first.')
    fbx = Path(args.fbx).resolve(strict=True)
    source = Path(__file__).resolve().parents[1] / 'stalker2_arsenal' / 'unreal_import.py'
    runtime = {'__name__': 'arsenal_grip_integration', '__file__': str(source)}
    exec(compile(source.read_text(encoding='utf-8').rsplit(
        '\nif unreal is not None or __name__', 1)[0], str(source), 'exec'), runtime)
    library = unreal.EditorAssetLibrary
    donor = library.load_asset(
        '/Game/_STALKER2/Animations/Weapons/smg/viper/AnimCollections/AnimCollection_fp_viper')
    donor_pose = library.load_asset(
        '/Game/_STALKER2/Animations/Player/AnimSequences/smg/viper/Idle/AS_fp_viper_idle')
    if donor is None or donor_pose is None:
        raise RuntimeError('Cannot read the Viper collection/player idle donors.')
    donor_before = donor.get_editor_property('weapon_animations').export_text()
    skeleton_path = MOUNT + '/Skeletons/SK_Stalker'
    skeleton = (library.load_asset(skeleton_path) if library.does_asset_exist(skeleton_path) else
                library.duplicate_loaded_asset(donor_pose.get_editor_property('skeleton'), skeleton_path))
    if skeleton is None or not library.save_loaded_asset(skeleton, False):
        raise RuntimeError('Cannot create/save the disposable player skeleton.')
    root = MOUNT + '/_STALKER2/Animations'
    collection_path = root + '/Weapons/smg/gripprobe/AnimCollections/AnimCollection_fp_gripprobe'
    collection = (library.load_asset(collection_path) if library.does_asset_exist(collection_path) else
                  library.duplicate_loaded_asset(donor, collection_path))
    if collection is None or not library.save_loaded_asset(collection, False):
        raise RuntimeError('Cannot create/save the disposable Viper collection.')
    folder = root + '/Player/AnimSequences/smg/gripprobe/Idle'
    name = 'AS_fp_gripprobe_idle_grip'
    sequence_path = folder + '/' + name
    importer = runtime['Importer'].__new__(runtime['Importer'])
    importer.manifest = {
        'game_root': MOUNT, 'weapon': 'gripprobe', 'player_skeleton': skeleton_path,
        'grip_pose': sequence_path, 'attachments': [{'sid': 'ProbeGrip', 'kind': 'grip'}],
        'animations': {'player': [sequence_path[len(MOUNT) + 1:] + '.fbx'], 'weapon': []}}
    importer.library, importer.tools = library, unreal.AssetToolsHelpers.get_asset_tools()
    importer.overwrite, importer.counts = True, {}
    importer.import_animations([(str(fbx), folder, name)], skeleton_path)
    unreal.AssetRegistryHelpers.get_asset_registry().scan_paths_synchronous([MOUNT], force_rescan=True)
    importer.update_grip_pose()
    importer.update_grip_pose()
    mode = unreal.ReloadPackagesInteractionMode.ASSUME_POSITIVE
    if not unreal.EditorLoadingAndSavingUtils.reload_packages([collection.get_package()], mode):
        raise RuntimeError('Cannot reload the saved disposable grip collection.')
    collection = library.load_asset(collection_path)
    sequence = library.load_asset(sequence_path)
    poses = collection.get_editor_property('weapon_animations').get_editor_property('player_weapon_base_poses')
    assert poses.get_editor_property('grip_idle') == sequence
    assert poses.get_editor_property('grip_aim_idle') == sequence
    assert sequence.get_editor_property('skeleton') == skeleton
    assert donor.get_editor_property('weapon_animations').export_text() == donor_before
    report = Path(args.report).resolve()
    report.write_text(json.dumps({
        'collection': collection_path, 'sequence': sequence_path,
        'saved_reloaded': True, 'native_donor_unchanged': True,
        'counts': importer.counts,
    }, indent=2), encoding='utf-8')
    unreal.log('GRIP_NATIVE_BINDING_PASSED: saved/reloaded disposable assets; donor unchanged')


if __name__ == '__main__':
    main()
