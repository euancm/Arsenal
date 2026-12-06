"""Verify structural install entries on disposable /ArsenalGripProbe assets.

Create that empty mod first, then run in ZoneKit's Python bar:
    py "<this file>" --report "<external folder>/structural_parts.json"
Repeat in a fresh process with --verify-saved, optionally --cleanup.
Commandlets need -EnablePlugins=ArsenalGripProbe. No real weapon mod is changed.
"""
import argparse
import json
from pathlib import Path
import re
import uuid

import unreal


MOUNT = '/ArsenalGripProbe'
DONOR = '/Game/_STALKER2/Animations/Weapons/smg/viper/AnimCollections/AnimCollection_fp_viper'


def snapshot(collection):
    entries = collection.get_editor_property('internal_animations').get_editor_property('attaching_by_sid')
    return {str(key): value.export_text() for key, value in entries.items()}


def check_install(collection, sids):
    entries = collection.get_editor_property('internal_animations').get_editor_property('attaching_by_sid')
    pairs = set()
    for sid in sids:
        entry = entries[unreal.Name(sid)]
        attach = entry.get_editor_property('attach_animation')
        player, weapon = (attach.get_editor_property(role) for role in ('character', 'weapon'))
        assert player is not None and weapon is not None, sid
        assert player.get_path_name().startswith(MOUNT + '/') and weapon.get_path_name().startswith(MOUNT + '/')
        pairs.add((player.get_path_name(), weapon.get_path_name()))
        finish = [event for event in unreal.AnimationLibrary.get_animation_notify_events(player)
                  if (notify := event.get_editor_property('notify')) is not None
                  and notify.get_class().get_name() == 'AnimNotify_AttachItem'
                  and 'FINISH_REQUESTED_INSTALL_ATTACH' in str(notify.get_editor_property('attach_action'))]
        assert len(finish) == 1, (sid, finish)
        assert abs(unreal.AnimationLibrary.get_anim_notify_event_trigger_time(finish[0]) - 0.03) < 1e-5
        for role in ('character', 'weapon'):
            assert entry.get_editor_property('detach_animation').get_editor_property(role) is None
    assert len(pairs) == 1, pairs


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--report', required=True)
    parser.add_argument('--verify-saved', action='store_true')
    parser.add_argument('--cleanup', action='store_true')
    args, _unknown = parser.parse_known_args()
    report = Path(args.report).resolve()
    source = Path(__file__).resolve().parents[1] / 'stalker2_arsenal' / 'unreal_import.py'
    runtime = {'__name__': 'arsenal_structural_integration', '__file__': str(source)}
    exec(compile(source.read_text(encoding='utf-8').rsplit(
        '\nif unreal is not None or __name__', 1)[0], str(source), 'exec'), runtime)
    library = unreal.EditorAssetLibrary
    report.parent.mkdir(parents=True, exist_ok=True)
    unreal.AssetRegistryHelpers.get_asset_registry().scan_paths_synchronous([MOUNT], force_rescan=True)
    donor = library.load_asset(DONOR)
    assert donor is not None
    donor_before = snapshot(donor)
    if args.verify_saved:
        proof = json.loads(report.read_text(encoding='utf-8'))
        runtime['socket_mod_path'](proof['collection'], MOUNT)
        assert re.fullmatch(re.escape(MOUNT) + r'/ZZ_Structural_[0-9a-f]{32}', proof['folder'])
        assert proof['collection'] == proof['folder'] + '/AnimCollection_fp_structural'
        collection = library.load_asset(proof['collection'])
        assert snapshot(collection) == proof['expected']
        assert snapshot(donor) == proof['donor']
        check_install(collection, proof['generated'])
        proof['fresh_process_verified'] = True
        if args.cleanup:
            assert library.delete_directory(proof['folder'])
            proof['cleaned_up'] = True
        report.write_text(json.dumps(proof, indent=2), encoding='utf-8')
        unreal.log('STRUCTURAL_INSTALL_FRESH_READ_PASSED')
        return
    if not unreal.PluginBlueprintLibrary.is_plugin_mounted(MOUNT[1:]):
        raise RuntimeError('Create and mount the disposable ArsenalGripProbe mod first.')
    folder = MOUNT + '/ZZ_Structural_' + uuid.uuid4().hex
    collection_path = folder + '/AnimCollection_fp_structural'
    collection = library.duplicate_asset(DONOR, collection_path)
    assert collection is not None
    report.write_text(json.dumps({'folder': folder, 'collection': collection_path}), encoding='utf-8')
    internal = collection.get_editor_property('internal_animations').copy()
    preserved = next(value for value in internal.get_editor_property('attaching_by_sid').values()
                     if all(value.get_editor_property('attach_animation').get_editor_property(role) is not None
                            for role in ('character', 'weapon'))).copy()
    internal.set_editor_property('attaching_by_sid', {
        unreal.Name('ProbeStock'): unreal.AttachDetachAnimations(),
        unreal.Name('ProbeCustom'): preserved})
    collection.set_editor_property('internal_animations', internal)
    assert library.save_loaded_asset(collection)
    original = snapshot(collection)
    importer = runtime['Importer'].__new__(runtime['Importer'])
    importer.library = library
    parts = [('ProbeStock', 'stock'), ('ProbeHandguard', 'handguard'), ('ProbeBarrel', 'barrel'),
             ('ProbeGrip', 'grip'), ('ProbeSD', 'silencer'), ('ProbeCustom', 'stock')]
    importer.manifest = {'game_root': MOUNT, 'attachments': [
        {'sid': sid, 'kind': kind, 'permanent': True} for sid, kind in parts]}

    class FailCollectionSave:
        def __getattr__(self, name):
            return getattr(library, name)

        def save_loaded_asset(self, asset):
            return False if asset == collection else library.save_loaded_asset(asset)

    importer.library = FailCollectionSave()
    try:
        importer.sync_collection_sids(collection, {'lines': []})
    except RuntimeError as error:
        assert 'structural attachment bindings were restored' in str(error), error
    else:
        raise AssertionError('The induced save failure did not fail')
    assert snapshot(collection) == original
    assert set(library.list_assets(folder)) == {collection_path + '.AnimCollection_fp_structural'}
    importer.library = library
    lines = {'lines': []}
    assert importer.sync_collection_sids(collection, lines)
    assert not importer.sync_collection_sids(collection, {'lines': []})
    generated = [sid for sid, _kind in parts if sid != 'ProbeCustom']
    check_install(collection, generated)
    if snapshot(collection)['ProbeCustom'] != original['ProbeCustom']:
        report.write_text(json.dumps({
            'folder': folder, 'collection': collection_path, 'before': original,
            'after': snapshot(collection), 'lines': lines['lines'],
        }, indent=2), encoding='utf-8')
        raise AssertionError('Complete custom entry changed; see the report before/after values.')
    mode = unreal.ReloadPackagesInteractionMode.ASSUME_POSITIVE
    assert unreal.EditorLoadingAndSavingUtils.reload_packages([collection.get_package()], mode)
    collection = library.load_asset(collection_path)
    check_install(collection, generated)
    assert snapshot(donor) == donor_before
    report.write_text(json.dumps({
        'folder': folder, 'collection': collection_path, 'generated': generated,
        'expected': snapshot(collection), 'donor': donor_before, 'lines': lines['lines'],
        'native_key_types': sorted({type(key).__name__ for key in
                                    collection.get_editor_property('internal_animations').get_editor_property(
                                        'attaching_by_sid')}),
        'rollback_verified': True, 'fresh_process_verified': False,
    }, indent=2), encoding='utf-8')
    unreal.log('STRUCTURAL_INSTALL_NATIVE_PASSED')


if __name__ == '__main__':
    main()
