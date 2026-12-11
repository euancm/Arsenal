import json
import os
import re
import shutil

import bpy

from . import export_animation as animation_export
from . import export_skeleton
from . import export_static_mesh as static_mesh

PARENT_MATERIAL = '/Game/_Stalker_2/Materials/Instance/MI_PBR_Weapons'
PHYSICAL_MATERIAL = '/Game/_Stalker_2/Materials/PhysMat/Common/PM_MetalSolid'
MANIFEST_VERSION = 1
TEMPLATE_NAME = 'unreal_import.py'
TEXTURE_PARAMETERS = {'D': 'Diffuse_VT', 'N': 'Normal_VT', 'RMA': 'RMAE_VT'}
KIND_SUFFIX = re.compile(r'_(D|N|RMA)$', re.IGNORECASE)
GAME_TEXTURE_PREFIX = 'T_'
UNREAL_PATH = re.compile(r'^/[A-Za-z0-9_\-/]+$')


def clean_material_name(name):
    return re.sub(r'\.\d{3}$', '', name)


def image_kind(node):
    """Return 'D', 'N' or 'RMA' for an image texture node, or None."""
    stem = os.path.splitext(node.image.name)[0]
    match = KIND_SUFFIX.search(stem)
    if match:
        return match.group(1).upper()
    for output in node.outputs:
        for link in output.links:
            if link.to_socket.name == 'Base Color':
                return 'D'
            if link.to_node.type == 'NORMAL_MAP':
                return 'N'
    return None


def material_images(material):
    images = {}
    if material and material.use_nodes:
        for node in material.node_tree.nodes:
            if node.type == 'TEX_IMAGE' and node.image:
                kind = image_kind(node)
                if kind and kind not in images:
                    images[kind] = node.image
    return images


def material_texture_signature(material):
    """Fingerprint a donor material's recognised texture images without changing them."""
    from .animation_cache import image_data
    return {'name': clean_material_name(material.name),
            'images': {kind: image_data(image) for kind, image in material_images(material).items()}}


def template_materials(source_root):
    if not source_root:
        return {}
    path = os.path.join(source_root, 'materials.json')
    try:
        with open(path, encoding='utf-8') as handle:
            table = json.load(handle)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as error:
        raise RuntimeError(f'Could not read donor material catalogue "{path}": {error}') from error
    if not isinstance(table, dict) or any(
            not isinstance(textures, dict) or not all(isinstance(value, str) for value in textures.values())
            for textures in table.values()):
        raise RuntimeError(f'Invalid donor material catalogue: "{path}". Regenerate the ZoneKit setup export.')
    return table


def unchanged_template_material(material, images, table, source_root):
    """Return None without provenance; otherwise distinguish original textures from overrides."""
    baseline = material.get('arsenal_template_material')
    if baseline:
        return json.loads(baseline) == material_texture_signature(material)
    name = clean_material_name(material.name)
    if name not in table:
        return None
    from .import_weapon import _with_colour_fallback
    paths = {os.path.normcase(os.path.abspath(os.path.join(source_root, *path.split('/'))))
             for path in _with_colour_fallback(source_root, table[name]).values()}
    for image in images.values():
        path = bpy.path.abspath(image.filepath, library=image.library)
        if (image.source != 'FILE' or image.is_dirty or not os.path.isfile(path)
                or os.path.normcase(os.path.abspath(path)) not in paths):
            return False
        if image.packed_file:
            with open(path, 'rb') as handle:
                if image.packed_file.data != handle.read():
                    return False
    return True


def collect_materials(objects, *, source_root=''):
    """Return ({material name: (material, {kind: image})}, [names left to the game's own materials])."""
    managed = {}
    game = []
    table = template_materials(source_root)
    for obj in objects:
        for slot in obj.material_slots:
            material = slot.material
            if material is None:
                continue
            name = clean_material_name(material.name)
            if name in managed or name in game:
                continue
            images = material_images(material)
            stem = os.path.splitext(images['D'].name)[0] if 'D' in images else ''
            unchanged = unchanged_template_material(material, images, table, source_root)
            legacy_game = (unchanged is None and not table and stem.startswith(GAME_TEXTURE_PREFIX)
                           and all(image.source == 'FILE' and not image.is_dirty for image in images.values()))
            if 'D' not in images or unchanged or legacy_game:
                game.append(name)
            else:
                managed[name] = (material, images)
    return managed, game


def write_texture(image, path, *, cache=None, force=False):
    from .animation_cache import asset_code_data, image_data
    os.makedirs(os.path.dirname(path), exist_ok=True)
    source = bpy.path.abspath(image.filepath) if image.source == 'FILE' and not image.packed_file and not image.is_dirty else ''
    copy_source = source and os.path.isfile(source) and source.lower().endswith('.png')
    sources = (source,) if copy_source else ()
    payload = [asset_code_data('export_unreal'), image_data(image) if not copy_source else 'png-copy']
    key = os.path.normcase(os.path.abspath(path))
    if cache is not None and not force and cache.is_current(key, sources, payload):
        print(f'[Arsenal export] {image.name}: unchanged, kept the existing PNG')
        return
    if copy_source:
        shutil.copyfile(source, path)
        if cache is not None:
            cache.record(key, sources, payload)
        return
    if image.size[0] == 0 or image.size[1] == 0:
        raise RuntimeError(f'Image "{image.name}" has no pixel data (missing file?).')
    previous = image.file_format
    image.file_format = 'PNG'
    try:
        image.save(filepath=path)
    finally:
        image.file_format = previous
    if cache is not None:
        cache.record(key, sources, payload)


def relative(path, root):
    return os.path.relpath(path, root).replace(os.sep, '/')


def find_animation_files(output_root, weapon_name):
    found = {'player': [], 'weapon': []}
    wanted = weapon_name.casefold()
    for folder, _dirs, files in os.walk(output_root):
        parts = [part.casefold() for part in os.path.relpath(folder, output_root).split(os.sep)]
        if wanted not in parts or 'animations' not in parts:
            continue
        index = parts.index('animations')
        kind = {'player': 'player', 'weapons': 'weapon'}.get(parts[index + 1] if index + 1 < len(parts) else '')
        if not kind:
            continue
        for name in sorted(files):
            if name.lower().endswith('.fbx') and not name.lower().endswith('.partial.fbx'):
                found[kind].append(relative(os.path.join(folder, name), output_root))
    return found


def validated_unreal_path(value, label):
    if not UNREAL_PATH.match(value):
        if label == 'Mod Name':
            raise RuntimeError('Set the Mod Name in 1. Set Up to the name of your mod in ZoneKit, e.g. MonkeyMod.')
        raise RuntimeError(f'{label} must be an Unreal path such as /Game/..., not "{value}".')
    return value.rstrip('/')


def inspect_animation(info, animations):
    weapon = info['weapon_id']
    stems = {'player': f'AS_fp_{weapon}_inspect', 'weapon': f'AS_{weapon}_fp_inspect'}
    found = {}
    for kind, stem in stems.items():
        paths = [path for path in animations[kind]
                 if os.path.splitext(os.path.basename(path))[0].casefold() == stem.casefold()]
        if len(paths) > 1:
            raise RuntimeError(f'Multiple {kind} inspect animations were exported.')
        if paths:
            found[kind] = paths[0]
    if not found:
        return None
    if len(found) != 2:
        raise RuntimeError('Inspect requires both the player and weapon animation; export the inspect action again.')
    root = info['animation_dir']
    player_root = re.sub('/Animations/Weapons/', '/Animations/Player/AnimSequences/', root, flags=re.IGNORECASE)
    if player_root == root:
        raise RuntimeError('Inspect requires the weapon AnimBP under an Animations/Weapons folder.')
    targets = {'player': f'{player_root}/Unique/MG_fp_{weapon}_inspect',
               'weapon': f'{root}/AnimSequences/fp/Unique/MG_{weapon}_fp_inspect'}
    return {kind: {'sequence': info['mount'] + '/' + os.path.splitext(path)[0],
                   'montage': targets[kind]}
            for kind, path in found.items()}


def grip_animation(context, info, animations):
    from . import animation_families
    slot = animation_families.grip_slot(context.scene)
    if slot is None:
        return None
    _settings, importer, _rig, _backup, weapon, output, library = animation_export._export_basics(context)
    pairs, *_rest = animation_export.importer._scan_library(library, importer.weapon_name.strip())
    outputs, _status = animation_export.plan_grip_export(
        context.scene, pairs, importer.weapon_name.strip(), weapon, output, library)
    player = next((target for kind, _donor, target in outputs if kind == 'player' and target), None)
    if player is None:
        raise RuntimeError('The selected grip pose was not exported as a player animation.')
    path = relative(player, output)
    if path not in animations['player']:
        raise RuntimeError('The selected grip pose was not exported; export its animation before writing the importer.')
    weapon_path = None
    if not slot.target:
        weapon_target = next((target for kind, _donor, target in outputs if kind == 'weapon' and target), None)
        if weapon_target is None or relative(weapon_target, output) not in animations['weapon']:
            raise RuntimeError('The weapon grip pose was not exported; export its animation before writing the importer.')
        weapon_path = info['mount'] + '/' + os.path.splitext(relative(weapon_target, output))[0]
    return info['mount'] + '/' + os.path.splitext(path)[0], weapon_path


def recipe_animations(export, output_root, mount, animations):
    exported = {path for paths in animations.values() for path in paths}
    paths = {relative(path, output_root) for item in getattr(export, 'actions', ())
             for path in json.loads(getattr(item, 'recipe_files', '') or '[]')}
    return sorted(mount + '/' + os.path.splitext(path)[0] for path in paths if path in exported)


def recipe_montages(scene, sequences):
    from . import animation_families, recipe_events
    state = animation_families.active_state(scene)
    if state is None or not state.edit_event_timing:
        return {}
    result = {}
    for timeline in state.timelines:
        if not timeline.active or not timeline.montages:
            continue
        if not set(recipe_events.targets(scene, timeline).values()) & set(sequences):
            continue
        entries = recipe_events.payloads(scene, timeline)
        if set(result) & set(entries):
            raise RuntimeError('Multiple recipe timelines edit the same montage.')
        if any(entry['sequence'] not in sequences for entry in entries.values()):
            raise RuntimeError(f'{timeline.name}: montage events reference a sequence absent from this export.')
        result.update(entries)
    return result


def write_unreal_import(context, *, animation_paths=None):
    export = context.scene.arsenal_export
    rig, backup, bone_joints, plan = animation_export._build_static_plan(context)
    output_root = bpy.path.abspath(export.output_folder).strip()
    category = static_mesh.validate_names('x', animation_export.static_category(context.scene))
    mesh_name, _plan = static_mesh.plan_static_meshes(
        rig, bone_joints, category, output_root, context.scene)
    animation_name = animation_export.weapon_name(context.scene)
    mount = validated_unreal_path(animation_export.mod_mount(export), 'Mod Name')

    missing = [path for _label, _stem, path in plan if not os.path.isfile(path)]
    if missing:
        raise RuntimeError('Static mesh files are missing from the export; export all static meshes before '
                           'writing the importer:\n' + '\n'.join(missing))
    static_files = [relative(path, output_root) for _label, _stem, path in plan]
    if not static_files:
        raise RuntimeError('No static meshes found in the output folder; export them first.')
    animation_files = find_animation_files(output_root, animation_name)
    if animation_paths is not None:
        expected = {relative(path, output_root) for path in animation_paths}
        found = {path for paths in animation_files.values() for path in paths}
        if expected - found:
            raise RuntimeError('Fresh animation files are missing from the export: ' + ', '.join(sorted(expected - found)))
        animation_files = {kind: [path for path in paths if path in expected]
                           for kind, paths in animation_files.items()}
    retimed = recipe_animations(export, output_root, mount, animation_files)
    montage_edits = recipe_montages(context.scene, retimed)

    from . import inventory_images, setup_panel, weapon_cfg, weapon_sockets, weapon_distribution, weapon_references
    info = weapon_cfg.build_context(context)
    inspect = inspect_animation(info, animation_files)
    grip = grip_animation(context, info, animation_files)
    main, main_bones, others = static_mesh.classify_meshes(rig, context.scene, bone_joints)
    managed, game = collect_materials(
        [main] + [obj for obj, _bones in others],
        source_root=bpy.path.abspath(context.scene.stalker2_animation_importer.animation_root).strip())
    from .animation_cache import AssetCache
    cache = AssetCache(output_root)

    weapon_folder = os.path.join(output_root, '_Stalker_2', 'weapons', category, f'p_{mesh_name}')
    textures = []
    materials = []
    for name, (_material, images) in managed.items():
        entry = {'name': name, 'textures': {}}
        for kind, image in images.items():
            stem = os.path.splitext(image.name)[0]
            path = os.path.join(weapon_folder, 'Textures', stem + '.png')
            write_texture(image, path, cache=cache, force=export.reexport_all)
            if not any(texture['file'] == relative(path, output_root) for texture in textures):
                textures.append({'file': relative(path, output_root), 'kind': kind})
            entry['textures'][kind] = stem
        materials.append(entry)

    player_skeleton = f'{mount}/_STALKER2/SkeletalMeshes/SK_Stalker'
    skeletal_file = ''
    try:
        _donor, skeleton_path, _name = export_skeleton.plan_skeleton(context)
        if os.path.isfile(skeleton_path):
            skeletal_file = relative(skeleton_path, output_root)
    except (OSError, ValueError):
        pass
    if skeletal_file:
        weapon_skeleton = f'{mount}/{os.path.splitext(skeletal_file)[0]}'.replace('\\', '/')
    else:
        weapon_skeleton = f'{mount}/_STALKER2/SkeletalMeshes/weapons/pt/{animation_name}/SK_{animation_name}'

    world_sockets = static_mesh.world_mesh_sockets(
        context.scene, rig, backup, bone_joints, info['magazines'],
        info['world_mesh'].split("'")[1].split('.')[0])
    socket_state = getattr(context.scene, 'arsenal_sockets', None)
    if socket_state is not None and socket_state.entries:
        if socket_state.rig != rig:
            raise RuntimeError('Socket markers belong to a different weapon rig than the one being exported.')
        cfg_mesh = info['skeletal_mesh'].split("'")[1].split('.')[0]
        if cfg_mesh != weapon_skeleton:
            raise RuntimeError('Socket destination differs from the weapon CFG mesh; export the skeletal mesh first.')
    socket_payload = weapon_sockets.export_payload(context.scene, weapon_skeleton)
    localization = weapon_cfg.localization_entries(info)
    magazines = [{'sid': weapon_cfg.magazine_sid(info, magazine), 'name': magazine['name'],
                  'preinstalled': bool(magazine['preinstalled'])} for magazine in info['magazines']]
    info['asset_cache'] = cache
    info['force_export'] = export.reexport_all
    ui_images = inventory_images.export_images(info)
    from . import weapon_upgrades
    ui_images.extend(weapon_upgrades.export_images(info))
    from . import scope_reticles
    scope_reticles.check_reticles(info)
    reticles = scope_reticles.export_reticles(info, weapon_folder, relative)
    cache.save()
    setup_config = setup_panel.build_config(context)
    setup_config.update(export_dir=output_root, dry_run=False, export=False)
    distribution = weapon_distribution.payload(info)
    distribution['technician_upgrades'] = weapon_upgrades.technician_upgrades(info)

    plugins = weapon_references.required_plugins(info)
    if inspect and weapon_references.FRAMEWORK_PLUGIN not in plugins:
        plugins.append(weapon_references.FRAMEWORK_PLUGIN)
    manifest = {
        'version': MANIFEST_VERSION,
        'setup': setup_config,
        'distribution': distribution,
        'localization': localization,
        'ui_images': ui_images,
        'reticles': reticles,
        'magazines': magazines,
        'attachments': weapon_cfg.compatible_attachment_sids(info),
        'required_plugins': plugins,
        'native_magazine_features': bool(info['cfg'].native_magazine_features),
        'native_magazine_options': {
            'visible_rounds': bool(info['cfg'].native_visible_rounds),
            'ammo_check': bool(info['cfg'].native_ammo_check),
            'inspect': bool(info['cfg'].native_inspect),
            'emergency_reload': bool(info['cfg'].native_emergency_reload),
        } if info['cfg'].native_magazine_features else {},
        'weapon': animation_name,
        'template_weapon': context.scene.stalker2_animation_importer.weapon_name.strip(),
        'replace_existing_assets': True,
        'mesh_name': mesh_name,
        'game_root': mount,
        'player_skeleton': validated_unreal_path(player_skeleton, 'Player Skeleton'),
        'weapon_skeleton': validated_unreal_path(weapon_skeleton, 'Weapon Skeleton'),
        'parent_material': PARENT_MATERIAL,
        'phys_material': PHYSICAL_MATERIAL,
        'material_folder': f'{mount}/_Stalker_2/weapons/{category.replace(os.sep, "/")}/p_{mesh_name}/Materials',
        'texture_parameters': TEXTURE_PARAMETERS,
        'animations': animation_files,
        'retimed_sequences': retimed,
        'recipe_montages': montage_edits,
        'skeletal_mesh': skeletal_file,
        'static_meshes': static_files,
        'textures': textures,
        'materials': materials,
        'game_materials': game,
    }
    if inspect:
        manifest['inspect'] = inspect
    if grip:
        manifest['grip_pose'], weapon_grip = grip
        if weapon_grip:
            manifest['weapon_grip_pose'] = weapon_grip
    if socket_payload is not None:
        manifest['weapon_sockets'] = socket_payload
    if getattr(info['cfg'], 'replace_base_weapon', False):
        manifest['replacement_weapon'] = info['sid']
    if world_sockets is not None:
        manifest['world_mesh_sockets'] = world_sockets

    base = f'import_{animation_name}'
    manifest_path = os.path.join(output_root, base + '.json')
    script_path = os.path.join(output_root, base + '.py')
    with open(manifest_path, 'w', encoding='utf-8') as handle:
        json.dump(manifest, handle, indent=2)
    template = os.path.join(os.path.dirname(__file__), TEMPLATE_NAME)
    with open(template, encoding='utf-8') as handle:
        script = handle.read()
    import hashlib
    script = script.replace('IMPORT_CACHE_CODE = None',
                            f'IMPORT_CACHE_CODE = {hashlib.sha256(script.encode("utf-8")).hexdigest()!r}', 1)
    script = script.replace('BAKED_MANIFEST = None', f'BAKED_MANIFEST = {manifest_path!r}', 1)
    version = setup_panel.addon_version()
    script = script.replace('ARSENAL_VERSION = None', f'ARSENAL_VERSION = {version!r}', 1)
    with open(os.path.join(os.path.dirname(__file__), 'unreal_setup.py'), encoding='utf-8') as handle:
        setup_source = handle.read().rsplit("\nif unreal is not None or __name__", 1)[0]
    setup_source = setup_source.replace('ARSENAL_VERSION = None', f'ARSENAL_VERSION = {version!r}', 1)
    with open(os.path.join(os.path.dirname(__file__), 'uasset_patch.py'), encoding='utf-8') as handle:
        setup_source = setup_source.replace('PATCHER_SOURCE = None', f'PATCHER_SOURCE = {handle.read()!r}', 1)
    script = script.replace('SETUP_SOURCE = None', f'SETUP_SOURCE = {setup_source!r}', 1)
    with open(os.path.join(os.path.dirname(__file__), 'distribution_compose.py'), encoding='utf-8') as handle:
        script = script.replace('DISTRIBUTION_SOURCE = None', f'DISTRIBUTION_SOURCE = {handle.read()!r}', 1)
    script = script.replace('DISTRIBUTION_DEFAULTS = None',
                            f'DISTRIBUTION_DEFAULTS = {weapon_distribution.DEFAULTS!r}', 1)
    with open(os.path.join(os.path.dirname(__file__), 'release_package.py'), encoding='utf-8') as handle:
        script = script.replace('RELEASE_SOURCE = None', f'RELEASE_SOURCE = {handle.read()!r}', 1)
    with open(script_path, 'w', encoding='utf-8') as handle:
        handle.write(script)
    return script_path, manifest


CLASSES = ()
