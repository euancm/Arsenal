"""Incremental raw-import regression on disposable /ArsenalGripProbe textures only.

Create that empty mod first. Run in ZoneKit's Python bar:
    py "<this file>" --source "<external PNG>" --report "<external folder>/import_cache_proof.json"
The source PNG is read only. Test assets are removed at the end.
Commandlets require -EnablePlugins=ArsenalGripProbe.
"""
import argparse
import json
from pathlib import Path
import uuid

import unreal


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', required=True)
    parser.add_argument('--report', required=True)
    args, _unknown = parser.parse_known_args()
    source = Path(args.source).resolve()
    report = Path(args.report).resolve()
    if not source.is_file() or source.suffix.lower() != '.png':
        raise RuntimeError('Supply an existing external PNG for the disposable import.')
    path = Path(__file__).resolve().parents[1] / 'stalker2_arsenal' / 'unreal_import.py'
    namespace = {'__name__': 'arsenal_incremental_integration', '__file__': str(path)}
    exec(compile(path.read_text(encoding='utf-8').rsplit(
        '\nif unreal is not None or __name__', 1)[0], str(path), 'exec'), namespace)
    if not unreal.PluginBlueprintLibrary.is_plugin_mounted('ArsenalGripProbe'):
        raise RuntimeError('Create and mount the disposable ArsenalGripProbe mod first.')
    library = unreal.EditorAssetLibrary
    folder = '/ArsenalGripProbe/ZZ_ImportCache_' + uuid.uuid4().hex
    package = folder + '/T_Probe'
    importer = namespace['Importer'].__new__(namespace['Importer'])
    importer.manifest = {'game_root': '/ArsenalGripProbe'}
    importer.library = library
    importer.tools = unreal.AssetToolsHelpers.get_asset_tools()
    importer.counts = {}
    importer.overwrite = False
    importer.prepare_import_cache()
    report.parent.mkdir(parents=True, exist_ok=True)
    importer.import_cache.path = str(report.with_suffix('.cache.json'))
    importer.import_cache.entries = {}

    def run():
        return importer.import_tasks([importer.task(str(source), folder, 'T_Probe')])

    try:
        run()
        texture = library.load_asset(package)
        assert isinstance(texture, unreal.Texture2D)
        texture.set_editor_property('srgb', False)
        assert library.save_loaded_asset(texture)
        importer.commit_import_cache()
        before = dict(importer.counts)
        run()
        assert importer.counts['imported'] == before['imported']
        assert importer.counts['unchanged imports kept'] == 1
        assert library.delete_asset(package)
        run()
        assert importer.counts['imported'] == before['imported'] + 1
        importer.commit_import_cache()
        texture = library.load_asset(package)
        texture.modify()
        texture.set_editor_property('srgb', not texture.get_editor_property('srgb'))
        assert importer.import_cache.current(
            package, importer.import_cache.signature(str(source), {'factory': None})) is None
        assert library.save_loaded_asset(texture)
        run()
        assert importer.counts['imported'] == before['imported'] + 2
        importer.commit_import_cache()
        importer.overwrite = True
        run()
        assert importer.counts['imported'] == before['imported'] + 3
        importer.overwrite = False
        importer.plan = {'textures': [(str(source) + '.missing', folder, 'T_Probe', 'D')]}
        try:
            importer.validate_sources()
        except RuntimeError as error:
            assert 'Export All' in str(error), error
        else:
            raise AssertionError('Missing export sources were not blocked.')
        options = unreal.FbxImportUI()
        options.set_editor_property('import_animations', True)
        options.set_editor_property('skeleton', None)
        task = importer.task(str(source), folder, 'T_Probe', options)
        task.set_editor_property('factory', unreal.FbxFactory())
        signature = importer.import_settings(task)
        assert 'animation' in signature and 'fbx' in signature
        proof = {'missing_destination_reimported': True, 'unchanged_import_skipped': True,
                 'dirty_and_modified_asset_detected': True, 'force_reimport_verified': True,
                 'missing_source_blocked': True, 'fbx_settings': signature, 'counts': importer.counts}
    finally:
        if library.does_directory_exist(folder):
            if not library.delete_directory(folder):
                raise RuntimeError(f'Could not remove disposable test assets: {folder}')
        cache = Path(importer.import_cache.path)
        if cache.is_file():
            cache.unlink()
    proof['cleaned_up'] = True
    report.write_text(json.dumps(proof, indent=2), encoding='utf-8')
    unreal.log('INCREMENTAL_IMPORT_PASSED')


if __name__ == '__main__':
    main()
