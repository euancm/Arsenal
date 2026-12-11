"""Verify explicit recipe events on disposable native montages.

Run in ZoneKit with the existing empty ArsenalGripProbe mod mounted:
    py "<this file>" --report "<external report.json>"
Then repeat in a fresh process with --verify-saved. Only uniquely named assets in
ArsenalGripProbe/RecipeEventProbe are written; native donors are read-only.
Commandlets can enable the disposable mount with -EnablePlugins=ArsenalGripProbe.
Double Windows backslashes in the complete -script argument (including report
paths): the commandlet otherwise interprets them as string escapes.
"""

import argparse
import base64
import hashlib
import json
import math
from pathlib import Path
import types
import uuid

import unreal


MOUNT = '/ArsenalGripProbe'
DONOR = '/Game/_STALKER2/Animations/Player/AnimSequences/smg/viper/Reload/MG_fp_viper_reload_tactical'


def module(name, filename):
    path = Path(__file__).parents[1] / 'stalker2_arsenal' / filename
    source = path.read_text(encoding='utf-8')
    source = source.rsplit('\nif unreal is not None or __name__', 1)[0]
    result = types.ModuleType(name)
    exec(compile(source, str(path), 'exec'), result.__dict__)
    return result


def package(asset):
    return str(asset.get_path_name()).split('.')[0]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--report', required=True)
    parser.add_argument('--verify-saved', action='store_true')
    args, _unknown = parser.parse_known_args()
    report = Path(args.report).resolve()
    library = unreal.EditorAssetLibrary
    if not unreal.PluginBlueprintLibrary.is_plugin_mounted(MOUNT[1:]):
        raise RuntimeError('Mount the disposable ArsenalGripProbe mod before testing recipe events.')
    patcher, setup = module('recipe_probe_patcher', 'uasset_patch.py'), module('recipe_probe_setup', 'unreal_setup.py')
    setup.load_patcher = lambda: patcher
    runtime = module('recipe_probe_import', 'unreal_import.py')
    registry = unreal.AssetRegistryHelpers.get_asset_registry()
    registry.scan_paths_synchronous([MOUNT], force_rescan=True)

    def file(asset_path):
        return Path(setup.mod_file(asset_path, MOUNT[1:]))

    def instance(manifest):
        importer = runtime.Importer.__new__(runtime.Importer)
        importer.manifest, importer.library = manifest, library
        importer.base_dir, importer.counts = str(report.parent), {}
        importer.setup_module = lambda: setup
        return importer

    if args.verify_saved:
        proof = json.loads(report.read_text(encoding='utf-8'))
        if not proof['montage'].startswith(MOUNT + '/RecipeEventProbe/'):
            raise RuntimeError('Report does not identify a disposable recipe montage.')
        montage = library.load_asset(proof['montage'])
        if not isinstance(montage, unreal.AnimMontage):
            raise RuntimeError('Saved recipe montage could not be loaded.')
        importer = instance(proof['manifest'])
        importer.preflight_recipe_montages()
        importer.retime_recipe_montage(montage)
        actual = patcher.MontageTiming(file(proof['montage']).read_bytes()).timeline_snapshot()
        entry = proof['manifest']['recipe_montages'][proof['montage']]
        wanted = entry['events']
        if len(actual['events']) != len(wanted):
            raise RuntimeError('Fresh-process notify count differs.')
        source = patcher.MontageTiming(base64.b64decode(entry['source_data'])).timeline_snapshot()
        by_guid = {event['guid']: event for event in actual['events']}
        if None in by_guid or len(by_guid) != len(wanted):
            raise RuntimeError('Fresh-process notify identities are missing or duplicated.')
        for original, expected in zip(source['events'], wanted):
            event = by_guid[original['guid']]
            if (not math.isclose(event['start'], expected['start'], rel_tol=0, abs_tol=0.0001)
                    or event['end'] is not None and
                    not math.isclose(event['end'], expected['end'], rel_tol=0, abs_tol=0.0001)):
                raise RuntimeError('Fresh-process notify positions differ.')
        proof['fresh_process_verified'] = True
        report.write_text(json.dumps(proof, indent=2), encoding='utf-8')
        print('RECIPE_EVENTS_FRESH_PROCESS_PASSED')
        return

    donor = library.load_asset(DONOR)
    if not isinstance(donor, unreal.AnimMontage):
        raise RuntimeError('Cannot load the read-only Viper tactical reload montage.')
    original_sequence = donor.get_first_anim_reference()
    original_skeleton = donor.get_editor_property('skeleton')
    if not isinstance(original_sequence, unreal.AnimSequence) or original_skeleton is None:
        raise RuntimeError('Native reload donor is missing its sequence or skeleton.')
    folder = MOUNT + '/RecipeEventProbe/' + uuid.uuid4().hex
    skeleton = library.duplicate_loaded_asset(original_skeleton, folder + '/SK_Recipe')
    sequence = library.duplicate_loaded_asset(original_sequence, folder + '/AS_Recipe')
    montage = library.duplicate_loaded_asset(donor, folder + '/MG_Recipe')
    if any(asset is None for asset in (skeleton, sequence, montage)):
        raise RuntimeError('Could not create disposable recipe assets.')
    for asset in (skeleton, sequence, montage):
        if not library.save_loaded_asset(asset, False):
            raise RuntimeError('Could not save disposable recipe assets.')
    patcher.patch_file(str(file(package(sequence))), {
        package(original_skeleton): package(skeleton), original_skeleton.get_name(): skeleton.get_name()})
    if not setup.reload_packages([sequence]):
        raise RuntimeError('Could not reload disposable sequence skeleton.')
    sequence = library.load_asset(folder + '/AS_Recipe')
    if sequence.get_editor_property('skeleton') != skeleton:
        raise RuntimeError('Disposable sequence still references the native skeleton.')
    if not library.save_loaded_asset(sequence, False):
        raise RuntimeError('Could not save disposable sequence skeleton.')
    mapping = {
        package(original_sequence): package(sequence), original_sequence.get_name(): sequence.get_name(),
        package(original_skeleton): package(skeleton), original_skeleton.get_name(): skeleton.get_name(),
    }
    patcher.patch_file(str(file(package(montage))), mapping)
    if not setup.reload_packages([montage]):
        raise RuntimeError('Could not reload disposable recipe references.')
    montage = library.load_asset(folder + '/MG_Recipe')
    if montage.get_first_anim_reference() != sequence or montage.get_editor_property('skeleton') != skeleton:
        raise RuntimeError('Disposable montage still references the native sequence/skeleton.')
    if not library.save_loaded_asset(montage, False):
        raise RuntimeError('Could not save disposable montage references.')
    source = file(package(montage)).read_bytes()
    snapshot = patcher.MontageTiming(source).timeline_snapshot()
    if not snapshot['events'] or len(snapshot['segments']) != 1:
        raise RuntimeError('Expected existing reload notifies in a single native clip.')
    edits = [{'start': event['start'] * 0.8,
              'end': event['end'] * 0.8 if event['end'] is not None else None}
             for event in snapshot['events']]
    instant = [index for index, event in enumerate(edits) if event['end'] is None]
    if len(instant) < 2:
        raise RuntimeError('Expected two instantaneous reload events to verify crossing notify positions.')
    first, last = instant[0], instant[-1]
    if math.isclose(edits[first]['start'], edits[last]['start'], rel_tol=0, abs_tol=0.0001):
        raise RuntimeError('Expected distinct reload event times for crossing-position validation.')
    edits[first]['start'], edits[last]['start'] = edits[last]['start'], edits[first]['start']
    entry = {
        'source_data': base64.b64encode(source).decode('ascii'),
        'source_package_digest': hashlib.sha256(source).hexdigest(),
        'sequence': package(sequence), 'length': sequence.get_play_length(), 'events': edits,
    }
    sequence_file = package(sequence)[len(MOUNT) + 1:] + '.fbx'
    manifest = {'game_root': MOUNT, 'weapon': 'recipe',
                'animations': {'player': [sequence_file], 'weapon': []},
                'retimed_sequences': [package(sequence)], 'recipe_montages': {package(montage): entry}}
    importer = instance(manifest)
    importer.preflight_recipe_montages()
    importer.retime_recipe_montage(montage)
    montage = library.load_asset(folder + '/MG_Recipe')
    importer.retime_recipe_montage(montage)
    # Inject a failed reload and verify that the last accepted package is restored.
    before = file(package(montage)).read_bytes()
    real_reload, calls = setup.reload_packages, []

    def fail_once(assets):
        calls.append(True)
        return False if len(calls) == 1 else real_reload(assets)

    setup.reload_packages = fail_once
    try:
        try:
            importer.retime_recipe_montage(montage)
        except RuntimeError as error:
            if 'Original package restored' not in str(error):
                raise
        else:
            raise RuntimeError('Injected native reload failure was not surfaced.')
    finally:
        setup.reload_packages = real_reload
    if file(package(montage)).read_bytes() != before:
        raise RuntimeError('Native rollback did not preserve the accepted package.')
    dirty = unreal.EditorLoadingAndSavingUtils.get_dirty_content_packages()
    if original_skeleton.get_package() in dirty or original_sequence.get_package() in dirty or donor.get_package() in dirty:
        raise RuntimeError('Recipe test dirtied a native donor asset.')
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps({'montage': folder + '/MG_Recipe', 'manifest': manifest,
                                  'native_verified': True, 'rollback_verified': True,
                                  'crossing_events_verified': True}, indent=2), encoding='utf-8')
    print('RECIPE_EVENTS_NATIVE_PASSED')


if __name__ == '__main__':
    main()
