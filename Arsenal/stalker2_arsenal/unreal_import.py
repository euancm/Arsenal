"""Imports a Stalker 2 Arsenal export into the Unreal editor.

Run it once from the editor's Python console:

    py "<path to this file>"

Options (after the path): --overwrite forces re-import, bypassing content checks.
Run with a normal Python (outside Unreal) to print the plan without importing anything.
"""
import base64
import binascii
from collections import Counter
import hashlib
import json
import math
import os
import re
import shutil
import sys
import types
import uuid

BAKED_MANIFEST = None
SETUP_SOURCE = None
DISTRIBUTION_SOURCE = None
DISTRIBUTION_DEFAULTS = None
RELEASE_SOURCE = None
ARSENAL_VERSION = None
IMPORT_CACHE_CODE = None

try:
    import unreal
except ImportError:
    unreal = None


def norm(name):
    """Compare material names regardless of Blender's .001 suffixes and Unreal's name clean-up."""
    name = re.sub(r'[._]\d{3}$', '', str(name))
    return re.sub(r'[^0-9A-Za-z]+', '_', name).lower()


def game_folder(root, relative_file):
    folder = os.path.dirname(relative_file).replace('\\', '/').strip('/')
    return f'{root}/{folder}' if folder else root


def asset_name(relative_file):
    return os.path.splitext(os.path.basename(relative_file))[0]


def unreal_safe_name(name):
    return re.sub(r'[^A-Za-z0-9_-]', '_', name)


GRIP_RELOAD_REFERENCE = {
    'player': {
        'reload': (4.6, (0, 0.2, 3.2416667, 3.4416667), (0, 1, 1, 0)),
        'reload_increased': (4.9, (0, 0.2, 4.6, 4.8), (0, 1, 1, 0)),
        'reload_tactical': (1.7333333, (0, 0.2, 1.5416667, 1.7416667), (0, 1, 1, 0)),
        'reload_increased_tactical': (1.8, (0, 0.2, 1.5833333, 1.7833333), (0, 1, 1, 0)),
    },
    'weapon': {
        'reload': (4.6, (0.0166667, 0.2166667, 2.6916667, 3.375, 4.6333333), (0, 1, 1, 0, 0)),
        'reload_increased': (4.9, (0, 0.2, 3.1583333, 3.475), (0, 1, 1, 0)),
        'reload_tactical': (1.7333333, (0, 0.2, 1.4916667, 1.6916667), (0, 1, 1, 0)),
        'reload_increased_tactical': (1.8, (0, 0.2, 1.575, 1.775), (0, 1, 1, 0)),
    },
}


def grip_montage_role(package, weapon):
    """Only recognize unambiguous Viper-style first-person montage names."""
    path = package.lower()
    name = path.rsplit('/', 1)[-1]
    weapon = weapon.lower()
    if '/animations/player/animsequences/' in path:
        prefix, side = f'mg_fp_{weapon}_', 'player'
    elif '/animations/weapons/' in path:
        prefix, side = f'mg_{weapon}_fp_', 'weapon'
    else:
        return None
    if not name.startswith(prefix):
        return None
    role = name[len(prefix):]
    if role in GRIP_RELOAD_REFERENCE[side] or (side == 'player' and role == 'equip'):
        return side, role
    return None


def validate_inspect(manifest):
    payload = manifest.get('inspect')
    if payload is None:
        return None
    if not isinstance(payload, dict) or set(payload) != {'player', 'weapon'}:
        raise RuntimeError('Inspect requires a player and weapon animation pair.')
    mount = manifest['game_root'].rstrip('/')
    weapon = manifest['weapon']
    for kind, entry in payload.items():
        if not isinstance(entry, dict) or set(entry) != {'sequence', 'montage'}:
            raise RuntimeError(f'Invalid {kind} inspect animation.')
        for path in entry.values():
            try:
                socket_mod_path(path, mount)
            except RuntimeError as error:
                raise RuntimeError(f'Inspect requires mod-owned asset paths, not {path!r}.') from error
        exported = {game_folder(mount, path) + '/' + asset_name(path)
                    for path in manifest['animations'][kind]}
        if entry['sequence'] not in exported:
            raise RuntimeError(f'The {kind} inspect sequence is not in this animation export.')
    suffix = f'/AnimSequences/fp/Unique/MG_{weapon}_fp_inspect'
    target = payload['weapon']['montage']
    if not target.endswith(suffix):
        raise RuntimeError('Incorrect PP Weapon Framework weapon inspect montage path.')
    root = target[:-len(suffix)]
    player_root = re.sub('/Animations/Weapons/', '/Animations/Player/AnimSequences/', root, flags=re.IGNORECASE)
    if (player_root == root or not root.endswith('/' + weapon)
            or payload['player']['montage'] != f'{player_root}/Unique/MG_fp_{weapon}_inspect'):
        raise RuntimeError('Incorrect PP Weapon Framework player inspect montage path.')
    return payload


def validate_grip_pose(manifest):
    sequence = manifest.get('grip_pose')
    if sequence is None:
        return None
    mount = manifest['game_root'].rstrip('/')
    socket_mod_path(sequence, mount)
    if not any(item.get('kind') == 'grip' for item in manifest.get('attachments', [])):
        raise RuntimeError('A grip pose requires a configured Grip attachment.')
    exported = {game_folder(mount, path) + '/' + asset_name(path)
                for path in manifest['animations']['player']}
    if sequence not in exported:
        raise RuntimeError('The grip pose is not in this player animation export.')
    return sequence


def validate_weapon_grip_pose(manifest):
    sequence = manifest.get('weapon_grip_pose')
    if sequence is None:
        return None
    if validate_grip_pose(manifest) is None:
        raise RuntimeError('A weapon grip pose requires a player grip pose.')
    mount = manifest['game_root'].rstrip('/')
    socket_mod_path(sequence, mount)
    exported = {game_folder(mount, path) + '/' + asset_name(path)
                for path in manifest['animations']['weapon']}
    if sequence not in exported:
        raise RuntimeError('The weapon grip pose is not in this weapon animation export.')
    suffix = f'/Idle/AS_{manifest["weapon"]}_fp_idle_grip'
    if not sequence.endswith(suffix):
        raise RuntimeError('The weapon grip pose does not use the generated idle-grip path.')
    return sequence


def validate_retimed_sequences(manifest):
    paths = manifest.get('retimed_sequences', [])
    if not isinstance(paths, list) or any(not isinstance(path, str) for path in paths):
        raise RuntimeError('Invalid generated animation timing list.')
    if not paths:
        return set()
    mount = manifest['game_root'].rstrip('/')
    exported = {game_folder(mount, path) + '/' + asset_name(path)
                for files in manifest['animations'].values() for path in files}
    for path in paths:
        socket_mod_path(path, mount)
        if path not in exported:
            raise RuntimeError(f'Retimed sequence is not in this animation export: {path}')
    return set(paths)


def validate_recipe_montages(manifest):
    entries = manifest.get('recipe_montages', {})
    if not isinstance(entries, dict):
        raise RuntimeError('Invalid recipe montage event edits.')
    sequences = validate_retimed_sequences(manifest)
    mount = manifest.get('game_root')
    for package, entry in entries.items():
        socket_mod_path(package, mount)
        if not isinstance(entry, dict) or set(entry) != {
                'source_data', 'source_package_digest', 'sequence', 'length', 'events'}:
            raise RuntimeError(f'Invalid recipe montage event edit: {package}')
        socket_mod_path(entry['sequence'], mount)
        if entry['sequence'] not in sequences:
            raise RuntimeError(f'Recipe montage sequence is absent from this export: {package}')
        if (isinstance(entry['length'], bool) or not isinstance(entry['length'], (int, float))
                or not math.isfinite(entry['length']) or entry['length'] <= 0):
            raise RuntimeError(f'Invalid recipe montage sequence length: {package}')
        if not isinstance(entry['source_data'], str) or not isinstance(entry['source_package_digest'], str):
            raise RuntimeError(f'Invalid recipe montage source data: {package}')
        try:
            original = base64.b64decode(entry['source_data'], validate=True)
        except (ValueError, binascii.Error) as error:
            raise RuntimeError(f'Invalid recipe montage source encoding: {package}') from error
        if hashlib.sha256(original).hexdigest() != entry['source_package_digest']:
            raise RuntimeError(f'Recipe montage source fingerprint differs: {package}')
        if not isinstance(entry['events'], list):
            raise RuntimeError(f'Invalid recipe montage notify positions: {package}')
        for event in entry['events']:
            if not isinstance(event, dict) or set(event) != {'start', 'end'}:
                raise RuntimeError(f'Invalid recipe montage notify position: {package}')
            for value in (event['start'], event['end']):
                if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))
                                          or not math.isfinite(value) or value < 0):
                    raise RuntimeError(f'Invalid recipe montage notify time: {package}')
            if event['start'] is None or event['end'] is not None and event['end'] <= event['start']:
                raise RuntimeError(f'Invalid recipe montage notify state: {package}')
    return entries


def socket_mod_path(path, root):
    if not isinstance(root, str):
        raise RuntimeError('Sockets require a valid mod mount.')
    root = root.rstrip('/')
    if (not re.fullmatch(r'/[A-Za-z0-9_]+', root) or root.casefold() in ('/game', '/engine')
            or not isinstance(path, str) or not path.startswith(root + '/')
            or not re.fullmatch(r'/[A-Za-z0-9_/-]+', path)
            or '//' in path):
        raise RuntimeError(f'Sockets require a mod-owned asset path, not {path!r}.')
    return path


def validate_socket_transform(value):
    if not isinstance(value, dict):
        raise RuntimeError('Invalid socket transform.')
    for field in ('location', 'rotation', 'scale'):
        values = value.get(field)
        if (not isinstance(values, list) or len(values) != 3
                or any(type(v) not in (int, float) or not math.isfinite(v) for v in values)):
            raise RuntimeError(f'Socket {field} must contain three finite numbers.')
    if any(v <= 0 for v in value['scale']) or max(value['scale']) - min(value['scale']) > 0.00001:
        raise RuntimeError('Mirrored, singular or nonuniform socket scale is unsupported.')
    return value


def validate_weapon_sockets(manifest):
    payload = manifest.get('weapon_sockets')
    if payload is None:
        return None
    if (not isinstance(payload, dict) or type(payload.get('version')) is not int
            or payload['version'] != 1 or payload.get('units') != 'cm'):
        raise RuntimeError('Unsupported weapon socket payload version or units.')
    mesh = socket_mod_path(payload.get('mesh'), manifest['game_root'])
    if mesh != manifest['weapon_skeleton']:
        raise RuntimeError('Socket destination must be the weapon mesh used by the export.')
    if ('source_mesh' in payload and (not isinstance(payload['source_mesh'], str)
            or not re.fullmatch(r'/[A-Za-z0-9_]+(?:/[A-Za-z0-9_]+)+', payload['source_mesh']))):
        raise RuntimeError('Invalid socket source mesh path.')
    entries = payload.get('entries')
    if not isinstance(entries, list):
        raise RuntimeError('Socket entries must be a list.')
    names = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise RuntimeError('Invalid socket entry.')
        for field in ('name', 'bone'):
            if not isinstance(entry.get(field), str) or not re.fullmatch(r'[A-Za-z0-9_]+', entry[field]):
                raise RuntimeError(f'Invalid socket {field}.')
        key = entry['name'].casefold()
        if key in names:
            raise RuntimeError(f'Duplicate socket: {entry["name"]}')
        names.add(key)
        if type(entry.get('enabled')) is not bool:
            raise RuntimeError(f'Socket {entry["name"]} needs an explicit override state.')
        baseline = validate_socket_transform(entry.get('baseline'))
        transform = validate_socket_transform(entry.get('transform'))
        if transform['scale'] != baseline['scale']:
            raise RuntimeError(f'Scale editing is unsupported for socket {entry["name"]}.')
    return payload


def validate_world_mesh_sockets(manifest):
    payload = manifest.get('world_mesh_sockets')
    if payload is None:
        return None
    if (not isinstance(payload, dict) or type(payload.get('version')) is not int
            or payload['version'] != 1 or payload.get('units') != 'cm'):
        raise RuntimeError('Unsupported world mesh socket payload version or units.')
    mesh = socket_mod_path(payload.get('mesh'), manifest['game_root'])
    packages = {manifest['game_root'].rstrip('/') + '/' + os.path.splitext(path)[0].replace('\\', '/')
                for path in manifest['static_meshes']}
    if mesh not in packages:
        raise RuntimeError('World socket destination is not one of the exported static meshes.')
    if not isinstance(payload.get('entries'), list):
        raise RuntimeError('World mesh socket entries must be a list.')
    names = set()
    for entry in payload['entries']:
        if (not isinstance(entry, dict) or not isinstance(entry.get('name'), str)
                or not re.fullmatch(r'[A-Za-z0-9_]+', entry['name'])):
            raise RuntimeError('Invalid world mesh socket name.')
        if entry['name'].casefold() in names:
            raise RuntimeError(f'Duplicate world mesh socket: {entry["name"]}')
        names.add(entry['name'].casefold())
        validate_socket_transform(entry)
    return payload


def socket_transform(socket):
    def values(property_name, components):
        value = socket.get_editor_property(property_name)
        return [float(getattr(value, axis)) for axis in components]
    return {
        'location': values('relative_location', 'xyz'),
        'rotation': values('relative_rotation', ('roll', 'pitch', 'yaw')),
        'scale': values('relative_scale', 'xyz'),
    }


def socket_quaternion(rotation):
    roll, pitch, yaw = [math.radians(v) / 2 for v in rotation]
    sr, cr = math.sin(roll), math.cos(roll)
    sp, cp = math.sin(pitch), math.cos(pitch)
    sy, cy = math.sin(yaw), math.cos(yaw)
    return (cr * sp * sy - sr * cp * cy, -cr * sp * cy - sr * cp * sy,
            cr * cp * sy - sr * sp * cy, cr * cp * cy + sr * sp * sy)


def socket_transforms_equal(left, right):
    dot = abs(sum(a * b for a, b in zip(socket_quaternion(left['rotation']),
                                       socket_quaternion(right['rotation']))))
    angle = math.degrees(2 * math.acos(min(1.0, dot)))
    return (math.dist(left['location'], right['location']) <= 0.001
            and max(abs(a - b) for a, b in zip(left['scale'], right['scale'])) <= 0.00001
            and angle <= 0.01)


def set_socket_transform(socket, transform):
    socket.set_editor_property('relative_location', unreal.Vector(*transform['location']))
    roll, pitch, yaw = transform['rotation']
    socket.set_editor_property('relative_rotation', unreal.Rotator(pitch=pitch, yaw=yaw, roll=roll))
    socket.set_editor_property('relative_scale', unreal.Vector(*transform['scale']))


def build_plan(manifest, base_dir):
    root = manifest['game_root'].rstrip('/')

    def files(rels):
        return [(os.path.join(base_dir, rel), game_folder(root, rel), asset_name(rel)) for rel in rels]

    textures = []
    texture_names = {}
    destinations = {}
    for texture in manifest['textures']:
        path, folder, stem = files([texture['file']])[0]
        name = unreal_safe_name(stem)
        destination = f'{folder}/{name}'.casefold()
        previous = destinations.get(destination)
        if previous is not None and previous != texture['file']:
            raise RuntimeError(f'Texture files {previous} and {texture["file"]} map to the same '
                               f'Unreal asset {folder}/{name}; rename one image and export again.')
        destinations[destination] = texture['file']
        textures.append((path, folder, name, texture['kind']))
        texture_names.setdefault(stem, f'{folder}/{name}')
    materials = []
    material_names = {}
    for material in manifest['materials']:
        name = material['name']
        key = norm(unreal_safe_name(name))
        previous = material_names.get(key)
        if previous is not None and previous != name:
            raise RuntimeError(f'Materials {previous!r} and {name!r} map to the same Unreal asset or '
                               'mesh slot; rename one material in Blender and export again.')
        material_names[key] = name
        entries = {}
        for kind, stem in material['textures'].items():
            entries[kind] = texture_names.get(stem)
        materials.append((name, entries))
    return {
        'ui_images': files([entry['file'] for entry in manifest.get('ui_images', [])]),
        'reticles': [(*(files([entry['file']])[0] if entry.get('file') else (None, None, None)), entry)
                     for entry in manifest.get('reticles', [])],
        'textures': textures,
        'materials': materials,
        'static_meshes': files(manifest['static_meshes']),
        'player_animations': files(manifest['animations']['player']),
        'weapon_animations': files(manifest['animations']['weapon']),
        'skeletal_mesh': files([manifest['skeletal_mesh']]) if manifest.get('skeletal_mesh') else [],
    }


def find_manifest():
    if BAKED_MANIFEST and os.path.isfile(BAKED_MANIFEST):
        return BAKED_MANIFEST
    try:
        candidate = os.path.splitext(os.path.abspath(__file__))[0] + '.json'
    except NameError:
        candidate = ''
    if os.path.isfile(candidate):
        return candidate
    raise RuntimeError('Cannot find the import manifest (import_<weapon>.json) next to this script.')


def log(message):
    print(message)
    if unreal is not None:
        unreal.log(message)


WARNINGS = []


def warn(message):
    WARNINGS.append(message)
    print('WARNING: ' + message)
    if unreal is not None:
        unreal.log_warning(message)


MESH_FREE_DONOR = re.compile(r'^// Arsenal mesh-free donor: ([A-Za-z0-9_]+)\r?\n')


def mesh_free_general_setup(exported, source):
    """Create a private donor retaining its settings but not its static mesh array."""
    marker = MESH_FREE_DONOR.match(exported)
    if not marker:
        raise RuntimeError('Invalid mesh-free donor marker in exported weapon setup.')
    child = re.match(r'([A-Za-z0-9_]+) : struct\.begin '
                     r'\{refkey=([A-Za-z0-9_]+)\}\r?\n', exported[marker.end():])
    if not child or child[2] != child[1] + '_ArsenalMeshFreeBase':
        raise RuntimeError('Invalid private donor reference in exported weapon setup.')

    blocks = {}
    depth = 0
    name = None
    body = []
    option = ''
    for line in source.splitlines():
        code = line.split('//', 1)[0].strip()
        begin = re.fullmatch(r'(.+?)\s*:\s*struct\.begin(?:\s+(\{[^{}]+\}))?', code)
        if begin:
            if depth == 0:
                name = begin[1]
                option = begin[2] or ''
                if name in blocks:
                    raise RuntimeError(f'Duplicate weapon setup donor: {name}')
                body = []
            else:
                body.append(line)
            depth += 1
        elif code == 'struct.end':
            if depth == 0:
                raise RuntimeError('Unexpected struct.end in ZoneKit weapon setup CFG.')
            depth -= 1
            if depth == 0:
                blocks[name] = (option, body)
            else:
                body.append(line)
        elif depth:
            body.append(line)
        elif code:
            raise RuntimeError(f'Unsupported top-level weapon setup CFG line: {code}')
    if depth:
        raise RuntimeError('Unclosed block in ZoneKit weapon setup CFG.')

    def parent(name):
        if name not in blocks:
            raise RuntimeError(f'Missing weapon setup donor or ancestor: {name}')
        options = blocks[name][0]
        if not options:
            return None
        match = re.fullmatch(r'\{refkey=([A-Za-z0-9_]+)\}', options)
        if not match:
            raise RuntimeError(f'Unsupported weapon setup inheritance for {name}: {options}')
        return match[1]

    donor = marker[1]
    chain = []
    current = donor
    while current:
        if current in chain:
            raise RuntimeError(f'Circular weapon setup ancestor: {current}')
        chain.append(current)
        current = parent(current)
    chain.reverse()
    base = child[2]
    names = [f'{base}_Ancestor{i}' for i in range(len(chain) - 1)] + [base]
    result = []
    for index, name in enumerate(chain):
        private_name = names[index]
        ref = f' {{refkey={names[index - 1]}}}' if index else ''
        result.extend([f'{private_name} : struct.begin{ref}', f'   SID = {private_name}'])
        level = 0
        skipped = False
        skipping = False
        sid_count = 0
        for line in blocks[name][1]:
            code = line.split('//', 1)[0].strip()
            begin = re.match(r'.+?\s*:\s*struct\.begin\b', code)
            if level == 0 and re.match(r'SID\s*=', code):
                sid_count += 1
                continue
            if level == 0 and re.fullmatch(
                    r'WeaponStaticMeshParts\s*:\s*struct\.begin(?:\s+\{[^{}]+\})?', code):
                if name != donor:
                    raise RuntimeError(f'Weapon setup ancestor {name} contains static meshes; '
                                       'cannot safely isolate the donor.')
                if skipped:
                    raise RuntimeError(f'Duplicate static mesh list in donor {donor}.')
                skipped = True
                skipping = True
                level = 1
                continue
            if skipping:
                if begin:
                    level += 1
                elif code == 'struct.end':
                    level -= 1
                    if level == 0:
                        skipping = False
                continue
            result.append(line)
            if begin:
                level += 1
            elif code == 'struct.end':
                level -= 1
        if sid_count > 1 or (name == donor and sid_count != 1) or level:
            raise RuntimeError(f'Invalid SID or static mesh structure in weapon setup {name}.')
        result.extend(['struct.end', ''])
    return '\n'.join(result) + '\n' + exported


class Progress:
    """ZoneKit progress dialog without Cancel (a half-finished import is worse than waiting)."""

    def __init__(self, total, label):
        self.total, self.label, self.task = total, label, None

    def __enter__(self):
        if unreal is not None and self.total:
            try:
                self.task = unreal.ScopedSlowTask(self.total, self.label)
                self.task.__enter__()
            except Exception:
                self.task = None
            else:
                try:
                    self.task.make_dialog(False)
                except Exception:
                    pass
        return self

    def step(self, text):
        log(f'[{text}]')
        if self.task is not None:
            self.task.enter_progress_frame(1, text)

    def __exit__(self, *error):
        if self.task is not None:
            self.task.__exit__(*error)
        return False


def notify_completion(error=None, release=None):
    framework_required, command = release if release is not None else (False, None)
    has_warnings = bool(WARNINGS) or (error is None and framework_required)
    status = 'failed' if error is not None else 'finished with warnings' if has_warnings else 'complete'
    message = str(error) if error is not None else (
        f'{len(WARNINGS)} warnings. See the Output Log for details.' if WARNINGS
        else 'Import finished.')
    if error is None:
        if framework_required:
            message += ('\n\nPP Weapon Framework is required. If the mod descriptor changed, '
                        'restart ZoneKit before packaging. Use Package Mod and wait for it to finish.')
            if command:
                message += f'\n\nThen enter this in the ZoneKit Python bar:\npy "{command}"'
            else:
                message += ('\n\nRegenerate the importer with Export All to create '
                            'Arsenal/prepare_release.py, then run it after packaging.')
            message += ('\n\nUse the verified release copy, not the original package. '
                        'List PP Weapon Framework as a required Workshop item, then test in game.')
        else:
            message += '\n\nPackage the mod in the Mod Editor, then test it in game.'
    if unreal is not None:
        category = (unreal.AppMsgCategory.ERROR if error is not None else
                    unreal.AppMsgCategory.WARNING if has_warnings else unreal.AppMsgCategory.INFO)
        unreal.EditorDialog.show_message(
            f'Arsenal import {status}', message, unreal.AppMsgType.OK, message_category=category)


def name_key(name, token):
    """An asset name without its AS_/MG_ prefix and the weapon name, e.g. AS_udp_fp_reload -> fp_reload."""
    name = str(name).lower().split('_', 1)[-1]
    name = name.replace(str(token).lower(), '')
    return '_'.join(part for part in name.split('_') if part)


def find_replacement(ref_package, weapon, mount, mod_assets):
    """Find the mod asset that replaces a template weapon's asset (sequence or montage).

    ref_package is the template asset's package path, e.g.
    /Game/_STALKER2/Animations/Weapons/pt/udp/AnimSequences/fp/Reload/AS_udp_fp_reload.
    mod_assets maps lower-case package path -> package path of the assets in the mod.
    The template weapon name is whichever folder in the path the new weapon's name takes the place of.
    """
    parts = ref_package.strip('/').split('/')
    name = parts[-1]
    folders = parts[1:-1]
    mount_name = mount.strip('/').split('/')[0]
    weapon_lower = weapon.lower()
    for index, folder in enumerate(folders):
        if folder.lower() == weapon_lower:
            continue
        swapped = folders[:index] + [weapon] + folders[index + 1:]
        candidate_name = re.sub(re.escape(folder), weapon, name, flags=re.IGNORECASE)
        candidate = '/' + '/'.join([mount_name] + swapped + [candidate_name])
        found = mod_assets.get(candidate.lower())
        if found:
            return found
    for folder in folders:
        key = name_key(name, folder)
        prefix = name.split('_', 1)[0].lower()
        matches = [package for package in mod_assets.values()
                   if package.rsplit('/', 1)[-1].lower().startswith(prefix + '_')
                   and name_key(package.rsplit('/', 1)[-1], weapon) == key
                   and weapon_lower in [part.lower() for part in package.split('/')]]
        if len(matches) == 1:
            return matches[0]
    return None


def template_sequence_package(package, weapon, template_weapon, mount):
    if not package.startswith(mount.rstrip('/') + '/'):
        raise ValueError(f'Not a mod package: {package}')
    pattern = re.compile(rf'(?<![a-z0-9]){re.escape(weapon)}(?![a-z0-9])', re.IGNORECASE)
    return '/Game' + pattern.sub(template_weapon, package[len(mount.rstrip('/')):])


def transforms_equal(left, right):
    # Additive base subtraction/reapplication rounds native-key positions by up to ~5e-5 cm.
    for field, tolerance in (('translation', 1e-4), ('rotation', 1e-5), ('scale3d', 1e-5)):
        a, b = getattr(left, field), getattr(right, field)
        axes = ('x', 'y', 'z', 'w') if field == 'rotation' else ('x', 'y', 'z')
        if all(abs(getattr(a, axis) - getattr(b, axis)) <= tolerance for axis in axes):
            continue
        if field == 'rotation' and all(abs(getattr(a, axis) + getattr(b, axis)) <= tolerance for axis in axes):
            continue
        return False
    return True


def raw_pose_options():
    options = unreal.AnimPoseEvaluationOptions()
    options.evaluation_type = unreal.AnimDataEvalType.RAW
    options.should_retarget = False
    options.retrieve_additive_as_full_pose = True
    return options


MAGAZINE_SID = re.compile(r'\bGun[A-Za-z0-9_]*?_Mag[A-Za-z0-9_]*')
EXTENDED_WORDS = ('extend', 'increas', 'big', 'large', 'long', 'drum', 'ext')


def is_extended(sid):
    return any(word in sid.split('_Mag', 1)[-1].lower() for word in EXTENDED_WORDS)


def new_magazine_sid(sid, magazines):
    """The mod's magazine SID replacing a template weapon's magazine SID, or None to leave it alone."""
    if not magazines or any(sid == magazine['sid'] for magazine in magazines):
        return None
    default = next((m for m in magazines if m.get('preinstalled')), magazines[0])
    others = [m for m in magazines if m is not default]
    if not is_extended(sid):
        return default['sid']
    extended = next((m for m in others if is_extended(m['name'])), others[0] if others else None)
    return extended['sid'] if extended else None


def swap_magazine_sids(text, magazines, lines=None, label=''):
    def swap(match):
        new = new_magazine_sid(match.group(0), magazines)
        if new is None:
            return match.group(0)
        if lines is not None:
            lines.append(f'collection {label}: {match.group(0)} -> {new}')
        return new
    return MAGAZINE_SID.sub(swap, text)


# SID-keyed maps of the anim collection's internal_animations. The game looks entries up by the CFG's
# magazine/attachment SID, so a missing key means no animation and a stuck weapon state.
COLLECTION_SID_MAPS = ('reloading', 'one_hand_reloading', 'attaching_by_sid')
TEMPLATE_ATTACHMENT_PREFIXES = {'silencer': 'EN_Silen_', 'laser': 'EN_Laser_'}


def new_attachment_sid(sid, attachments):
    """Resolve a donor attachment SID to the configured attachment of the same kind."""
    if any(item['sid'] == sid for item in attachments):
        return None
    targets = {item['sid'] for item in attachments if item.get('source_sid') == sid}
    if len(targets) > 1:
        # Several custom items share this donor: each gets its own copied entry (planned_attachment_aliases).
        return None
    if targets:
        return next(iter(targets))
    for kind, prefix in TEMPLATE_ATTACHMENT_PREFIXES.items():
        if sid.startswith(prefix):
            targets = {item['sid'] for item in attachments if item.get('kind') == kind}
            if len(targets) > 1:
                raise ValueError(f'{sid} has multiple {kind} replacements: {", ".join(sorted(targets))}')
            return next(iter(targets), None)
    return None


def planned_collection_sids(keys, magazines, attachments=None):
    """{donor SID: configured SID} replacements, including obsolete duplicate keys."""
    plan = {}
    for key in sorted(str(key) for key in keys):
        new = (new_magazine_sid(key, magazines) if MAGAZINE_SID.fullmatch(key)
               else new_attachment_sid(key, attachments or []))
        if new and new != key:
            plan[key] = new
    return plan


def planned_attachment_aliases(keys, attachments, replacements):
    """{custom SID: donor SID} for custom attachments whose donor entry must stay (still configured
    or shared), so the custom SID needs its own copy of the donor's attach animations."""
    keys = {str(key) for key in keys}
    present = keys | set(replacements.values())
    aliases = {}
    for item in attachments or []:
        sid, source = item.get('sid'), item.get('source_sid')
        if source and sid != source and sid not in present and source in keys and source not in replacements:
            aliases[sid] = source
    return aliases


ATTACH_ANIMATION_SLOTS = ('attach_animation', 'detach_animation', 'detach_twin_magazine_shifted')
ATTACH_ANIMATION_ROLES = ('character', 'character_left_hand', 'weapon')


def export_value_text(value):
    return value.export_text() if hasattr(value, 'export_text') else repr(value)


def file_digest(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


class ImportCache:
    """Successful raw imports, checked against sources and final mod-owned packages."""
    VERSION = 1
    EXTENSIONS = ('.uasset', '.uexp', '.ubulk', '.m.ubulk', '.uptnl')

    def __init__(self, content, mount, library, dirty_packages, code, engine):
        self.content = os.path.abspath(content)
        self.mount = mount.rstrip('/')
        socket_mod_path(self.mount + '/CacheCheck', self.mount)
        self.library = library
        self.dirty_packages = dirty_packages
        self.code = code
        self.engine = engine
        self.path = os.path.join(os.path.dirname(self.content), 'Arsenal', 'import_cache.json')
        self.entries = {}
        self.pending = {}
        try:
            with open(self.path, encoding='utf-8') as handle:
                stored = json.load(handle)
        except FileNotFoundError:
            return
        except (ValueError, UnicodeError) as error:
            warn(f'Import cache is unreadable; assets will be imported again: {error}')
            return
        if (not isinstance(stored, dict) or stored.get('version') != self.VERSION
                or not isinstance(stored.get('assets'), dict)):
            warn('Import cache is incompatible; assets will be imported again.')
            return
        self.entries = stored['assets']

    def signature(self, filename, settings):
        return {'source': os.path.normcase(os.path.abspath(filename)), 'digest': file_digest(filename),
                'settings': json.loads(json.dumps(settings)), 'code': self.code, 'engine': self.engine}

    def snapshot(self, packages):
        dirty = {str(package).casefold() for package in self.dirty_packages()}
        result = {}
        for package in packages:
            socket_mod_path(package, self.mount)
            if package.casefold() in dirty or not self.library.does_asset_exist(package):
                return None
            asset = self.library.load_asset(package)
            if asset is None:
                return None
            relative = package[len(self.mount) + 1:].split('/')
            base = os.path.join(self.content, *relative)
            hashes = {}
            for extension in self.EXTENSIONS:
                try:
                    hashes[extension] = file_digest(base + extension)
                except FileNotFoundError:
                    if extension == '.uasset':
                        return None
            result[package] = {'class': asset.get_class().get_path_name(), 'files': hashes}
        return result

    def current(self, package, signature):
        if signature['settings'].get('skeleton_packages', {}) is None:
            return None
        entry = self.entries.get(package.casefold())
        if (not isinstance(entry, dict) or entry.get('signature') != signature
                or not isinstance(entry.get('outputs'), dict) or package not in entry['outputs']):
            return None
        outputs = self.snapshot(entry['outputs'])
        if outputs is None or outputs != entry['outputs']:
            return None
        return list(outputs)

    def stage(self, package, signature, outputs):
        self.pending[package.casefold()] = (signature, sorted(set(outputs)))

    def commit(self):
        for key, (signature, packages) in self.pending.items():
            if file_digest(signature['source']) != signature['digest']:
                raise RuntimeError(f'Export source changed during import: {signature["source"]}. Import again.')
            outputs = self.snapshot(packages)
            if outputs is None:
                self.entries.pop(key, None)
                warn(f'Import cache not recorded for {key}: destination packages are missing or unsaved.')
            else:
                self.entries[key] = {'signature': signature, 'outputs': outputs}
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        partial = self.path + '.' + uuid.uuid4().hex + '.tmp'
        try:
            with open(partial, 'x', encoding='utf-8') as handle:
                json.dump({'version': self.VERSION, 'assets': self.entries}, handle, indent=2)
            os.replace(partial, self.path)
        finally:
            if os.path.exists(partial):
                os.remove(partial)
        self.pending.clear()


class Importer:
    PARAMETER_DEFAULTS = {'D': 'Diffuse_VT', 'N': 'Normal_VT', 'RMA': 'RMAE_VT'}
    ADDITIVE_SETTINGS = ('ref_pose_seq', 'ref_pose_type', 'ref_frame_index', 'additive_anim_type')

    def __init__(self, manifest, base_dir, overwrite):
        self.manifest = manifest
        self.base_dir = base_dir
        self.plan = build_plan(manifest, base_dir)
        validate_inspect(manifest)
        validate_retimed_sequences(manifest)
        validate_recipe_montages(manifest)
        self.overwrite = overwrite
        self.library = unreal.EditorAssetLibrary
        self.tools = unreal.AssetToolsHelpers.get_asset_tools()
        self.managed = {}
        self.slot_overrides = {}
        self.game_materials = None
        self.counts = {}
        self.import_cache = None

    def count(self, label):
        self.counts[label] = self.counts.get(label, 0) + 1

    def wanted(self, folder, name, replace=False):
        """True if the asset should be imported (missing, --overwrite, or replace for copies made by the setup script)."""
        replace = replace and self.manifest.get('replace_existing_assets', False)
        if self.library.does_asset_exist(f'{folder}/{name}') and not (self.overwrite or replace):
            self.count('skipped (exists)')
            return False
        return True

    def import_tasks(self, tasks):
        if not tasks:
            return []
        done = []
        cache = getattr(self, 'import_cache', None)
        pending = []
        signatures = {}
        for task in tasks:
            if cache is not None:
                filename = task.get_editor_property('filename')
                package = (task.get_editor_property('destination_path').rstrip('/') + '/'
                           + task.get_editor_property('destination_name'))
                socket_mod_path(package, cache.mount)
                signature = cache.signature(filename, self.import_settings(task))
                signatures[package] = signature
                current = None if self.overwrite else cache.current(package, signature)
                if current is not None:
                    done.extend(current)
                    cache.stage(package, signature, current)
                    self.count('unchanged imports kept')
                    log(f'  unchanged: {package}')
                    continue
            pending.append(task)
        if pending:
            self.tools.import_asset_tasks(pending)
        for task in pending:
            objects = list(task.get_editor_property('imported_object_paths'))
            if objects:
                if cache is not None:
                    package = (task.get_editor_property('destination_path').rstrip('/') + '/'
                               + task.get_editor_property('destination_name'))
                    outputs = [str(path).split('.', 1)[0] for path in objects]
                    if package.casefold() not in {path.casefold() for path in outputs}:
                        raise RuntimeError(f'Import did not produce the requested asset: {package}')
                    # Unreal can report the mounted folder's own case.
                    mount = self.manifest['game_root'].rstrip('/')
                    if any(not path.casefold().startswith(mount.casefold() + '/') for path in outputs):
                        raise RuntimeError(f'Import produced an asset outside the mod: {outputs}')
                    outputs = [package if path.casefold() == package.casefold() else
                               mount + path[len(mount):] for path in outputs]
                    cache.stage(package, signatures[package], outputs)
                self.count('imported')
                done.extend(objects)
            else:
                warn(f'Nothing was imported from {task.get_editor_property("filename")}')
                self.count('failed')
                if cache is not None:
                    raise RuntimeError(f'Asset import failed: {task.get_editor_property("filename")}')
        return done

    def import_settings(self, task):
        options = task.get_editor_property('options')
        factory = task.get_editor_property('factory')
        settings = {'factory': factory.get_class().get_path_name() if factory else None}
        if options is None:
            return settings
        settings['interchange_fbx'] = unreal.SystemLibrary.get_console_variable_bool_value(
            'Interchange.FeatureFlags.Import.FBX')
        fields = ('automated_import_should_detect_type', 'mesh_type_to_import', 'import_mesh',
                  'import_as_skeletal', 'import_animations', 'import_materials', 'import_textures',
                  'create_physics_asset')
        settings['fbx'] = {name: str(options.get_editor_property(name)) for name in fields}
        skeleton = options.get_editor_property('skeleton')
        if skeleton is not None:
            package = self.package_of(skeleton)
            settings['skeleton'] = package
            if package.startswith(self.import_cache.mount + '/'):
                settings['skeleton_packages'] = self.import_cache.snapshot([package])
        if options.get_editor_property('import_animations'):
            data = options.get_editor_property('anim_sequence_import_data')
            settings['animation'] = {name: str(data.get_editor_property(name)) for name in
                                     ('preserve_local_transform', 'use_default_sample_rate', 'custom_sample_rate')}
        return settings

    def validate_sources(self):
        sources = []
        for kind in ('textures', 'ui_images', 'static_meshes', 'skeletal_mesh',
                     'player_animations', 'weapon_animations', 'reticles'):
            sources.extend(item[0] for item in self.plan.get(kind, []) if item[0])
        missing = sorted({path for path in sources if not os.path.isfile(path)})
        if missing:
            raise RuntimeError('Export source files are missing. Run Blender Export All before importing:\n'
                               + '\n'.join(missing))

    def prepare_import_cache(self):
        content = self.mod_content_folder()
        if content is None:
            raise RuntimeError('Cannot find the mod Content folder for incremental import.')
        dirty = lambda: [package.get_path_name()
                         for package in unreal.EditorLoadingAndSavingUtils.get_dirty_content_packages()]
        self.import_cache = ImportCache(
            content, self.manifest['game_root'], self.library, dirty,
            IMPORT_CACHE_CODE or file_digest(__file__), unreal.SystemLibrary.get_engine_version())

    def commit_import_cache(self):
        if self.import_cache is not None:
            self.import_cache.commit()

    def task(self, filename, folder, name, options=None):
        task = unreal.AssetImportTask()
        task.set_editor_property('filename', filename)
        task.set_editor_property('destination_path', folder)
        task.set_editor_property('destination_name', name)
        task.set_editor_property('replace_existing', True)
        task.set_editor_property('replace_existing_settings', True)
        task.set_editor_property('automated', True)
        task.set_editor_property('save', True)
        if options is not None:
            task.set_editor_property('options', options)
        return task

    def find_skeleton_asset(self, path):
        """Look for the skeleton by name anywhere in the project, e.g. the base game's /Game/_STALKER2/... copy."""
        name = path.rstrip('/').rsplit('/', 1)[-1]
        candidates = []
        try:
            registry = unreal.AssetRegistryHelpers.get_asset_registry()
            for class_name in ('SkeletalMesh', 'Skeleton'):
                class_path = unreal.TopLevelAssetPath('/Script/Engine', class_name)
                for data in registry.get_assets_by_class(class_path, False):
                    asset_name = str(data.get_editor_property('asset_name'))
                    if asset_name.lower() in (name.lower(), name.lower() + '_skeleton'):
                        candidates.append(str(data.get_editor_property('package_name')))
        except Exception as error:
            warn(f'Could not search the asset registry for "{name}" ({error}).')
        # Prefer the base game copy, then an exact name match
        candidates.sort(key=lambda package: (not package.startswith('/Game/'),
                                             package.rsplit('/', 1)[-1].lower() != name.lower()))
        for package in candidates:
            asset = self.library.load_asset(package)
            if asset is not None:
                log(f'Using {package} for the missing "{path}".')
                return asset
        return None

    def skeleton(self, path):
        asset = (self.library.load_asset(path) or self.library.load_asset(path + '_Skeleton')
                 or self.find_skeleton_asset(path))
        if asset is None:
            raise RuntimeError(
                f'Cannot find "{path}". Create the skeleton first (import the weapon skeletal mesh), '
                'or check the skeleton name.')
        if isinstance(asset, unreal.SkeletalMesh):
            asset = asset.get_editor_property('skeleton')
        return asset

    def import_textures(self):
        settings = {
            'D': (True, unreal.TextureCompressionSettings.TC_DEFAULT),
            'N': (False, unreal.TextureCompressionSettings.TC_NORMALMAP),
            'RMA': (False, unreal.TextureCompressionSettings.TC_MASKS),
        }
        planned = [(path, folder, name) for path, folder, name, _kind in self.plan['textures']
                   if self.wanted(folder, name, replace=True)]
        imported = {str(path).split('.', 1)[0].casefold()
                    for path in self.import_tasks([self.task(path, folder, name) for path, folder, name in planned])}
        missing = [f'{folder}/{name}' for _path, folder, name in planned
                   if f'{folder}/{name}'.casefold() not in imported]
        if missing:
            raise RuntimeError('Texture import failed; existing textures were not refreshed: '
                               + ', '.join(sorted(missing)))
        for _path, folder, name, kind in self.plan['textures']:
            texture = self.library.load_asset(f'{folder}/{name}')
            if texture is None:
                continue
            srgb, compression = settings[kind]
            texture.set_editor_property('srgb', srgb)
            texture.set_editor_property('compression_settings', compression)
            if self.manifest.get('virtual_textures', True):
                texture.set_editor_property('virtual_texture_streaming', True)
            self.library.save_loaded_asset(texture)

    def import_ui_images(self):
        if not self.plan['ui_images']:
            return
        root = self.manifest['game_root'].rstrip('/')
        if not re.fullmatch(r'/[A-Za-z0-9_]+', root) or root.lower() in ('/game', '/engine'):
            raise RuntimeError(f'UI images require a mod-owned content mount, not {root!r}')
        for _path, folder, _name in self.plan['ui_images']:
            if not folder.startswith(root + '/UI/Arsenal/'):
                raise RuntimeError(f'UI image is outside the mod-owned Arsenal image folder: {folder}')
        planned = [(path, folder, name) for path, folder, name in self.plan['ui_images']
                   if self.wanted(folder, name, replace=True)]
        tasks = [self.task(path, folder, name) for path, folder, name in planned]
        # Unreal package names ignore case and report the mount's own spelling (e.g. /TRS301Mod).
        imported = {str(path).split('.', 1)[0].casefold() for path in self.import_tasks(tasks)}
        missing = [f'{folder}/{name}' for _path, folder, name in planned
                   if f'{folder}/{name}'.casefold() not in imported]
        if missing:
            raise RuntimeError('UI texture import failed; existing images were not refreshed: '
                               + ', '.join(sorted(missing)))
        for _path, folder, name in self.plan['ui_images']:
            path = f'{folder}/{name}'
            texture = self.library.load_asset(path)
            if texture is None:
                raise RuntimeError(f'UI texture import failed: {path}')
            texture.set_editor_property('srgb', True)
            texture.set_editor_property('compression_settings',
                                        unreal.TextureCompressionSettings.TC_EDITOR_ICON)
            texture.set_editor_property('lod_group', unreal.TextureGroup.TEXTUREGROUP_UI)
            texture.set_editor_property('mip_gen_settings', unreal.TextureMipGenSettings.TMGS_NO_MIPMAPS)
            texture.set_editor_property('virtual_texture_streaming', False)
            if not self.library.save_loaded_asset(texture):
                raise RuntimeError(f'Could not save UI texture: {path}')

    def import_materials(self):
        for name in self.manifest.get('game_materials', []):
            material = self.find_game_material(norm(name), game_only=True)
            if material is None:
                raise RuntimeError(f'Could not load original game material "{name}". '
                                   'Check the donor material name and ZoneKit asset registry.')
            self.managed[norm(name)] = material
        if not self.plan['materials']:
            return
        folder = self.manifest['material_folder']
        parent = self.library.load_asset(self.manifest['parent_material'])
        phys = self.library.load_asset(self.manifest['phys_material']) if self.manifest.get('phys_material') else None
        parameters = dict(self.PARAMETER_DEFAULTS, **self.manifest.get('texture_parameters', {}))
        if parent is None:
            warn(f'Parent material {self.manifest["parent_material"]} not found; materials were not created.')
            return
        editing = unreal.MaterialEditingLibrary
        for name, textures in self.plan['materials']:
            target_name = unreal_safe_name(name)
            path = f'{folder}/{target_name}'
            existed = self.library.does_asset_exist(path)
            if existed and not (self.overwrite or self.manifest.get('replace_existing_assets', False)):
                instance = self.library.load_asset(path)
                if instance is None:
                    raise RuntimeError(f'Could not create or load material: {path}')
                self.managed[norm(name)] = instance
                self.count('skipped (exists)')
                continue
            instance = self.library.load_asset(path) if existed else self.tools.create_asset(
                target_name, folder, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
            if instance is None:
                raise RuntimeError(f'Could not create or load material: {path}')
            editing.set_material_instance_parent(instance, parent)
            for kind, texture_path in textures.items():
                texture = self.library.load_asset(texture_path) if texture_path else None
                if texture is None:
                    warn(f'{name}: texture for {kind} not found ({texture_path}).')
                    continue
                editing.set_material_instance_texture_parameter_value(instance, parameters[kind], texture)
            if phys is not None:
                instance.set_editor_property('phys_material', phys)
            if self.manifest.get('virtual_textures', True):
                try:
                    editing.set_material_instance_static_switch_parameter_value(
                        instance, 'UseVirtualTexture_DoNotRename', True)
                except Exception as error:
                    warn(f'{name}: could not enable UseVirtualTexture_DoNotRename ({error}); set it by hand.')
            editing.update_material_instance(instance)
            self.library.save_loaded_asset(instance)
            self.managed[norm(name)] = instance
            self.count('imported')

    def find_game_material(self, key, *, game_only=False):
        if self.game_materials is None:
            self.game_materials = {}
            try:
                registry = unreal.AssetRegistryHelpers.get_asset_registry()
                for kind in ('MaterialInstanceConstant', 'Material'):
                    path = unreal.TopLevelAssetPath('/Script/Engine', kind)
                    for data in registry.get_assets_by_class(path, False):
                        name = norm(data.get_editor_property('asset_name'))
                        package = str(data.get_editor_property('package_name'))
                        if name not in self.game_materials or package.startswith('/Game/'):
                            self.game_materials[name] = package
            except Exception as error:
                warn(f'Could not search the asset registry for existing materials ({error}).')
        package = self.game_materials.get(key)
        if game_only and package and not package.startswith('/Game/'):
            return None
        return self.library.load_asset(package) if package else None

    def import_reticles(self):
        """Mod-owned reticle atlas and a child of the scope's game mark material that uses it."""
        planned = self.plan.get('reticles', [])
        if not planned:
            return
        root = self.manifest['game_root'].rstrip('/')
        if not re.fullmatch(r'/[A-Za-z0-9_]+', root) or root.lower() in ('/game', '/engine'):
            raise RuntimeError(f'Reticles require a mod-owned content mount, not {root!r}')
        tasks = [self.task(path, folder, name) for path, folder, name, _entry in planned if path]
        imported = {str(path).split('.', 1)[0].casefold() for path in self.import_tasks(tasks)} if tasks else set()
        editing = unreal.MaterialEditingLibrary
        folder = self.manifest['material_folder']
        for file_path, texture_folder, name, entry in planned:
            parent = self.find_game_material(norm(entry['slot']))
            if parent is None:
                raise RuntimeError(f'Reticle parent material "{entry["slot"]}" was not found in the game.')
            texture = None
            if file_path:
                texture_path = f'{texture_folder}/{name}'
                texture = self.library.load_asset(texture_path)
                if texture_path.casefold() not in imported or texture is None:
                    raise RuntimeError(f'Reticle texture import failed: {texture_path}')
                texture.set_editor_property('srgb', True)
                texture.set_editor_property('compression_settings', unreal.TextureCompressionSettings.TC_DEFAULT)
                original_mask = editing.get_material_instance_texture_parameter_value(parent, 'SightMask')
                if original_mask is None:
                    raise RuntimeError(f'Reticle parent material "{entry["slot"]}" has no SightMask texture.')
                # The game's VirtualColor sampler cannot read an ordinary texture.
                texture.set_editor_property(
                    'virtual_texture_streaming', original_mask.get_editor_property('virtual_texture_streaming'))
                if not self.library.save_loaded_asset(texture):
                    raise RuntimeError(f'Could not save reticle texture: {texture_path}')
            path = f'{folder}/{entry["material"]}'
            instance = self.library.load_asset(path) if self.library.does_asset_exist(path) else \
                self.tools.create_asset(entry['material'], folder, unreal.MaterialInstanceConstant,
                                        unreal.MaterialInstanceConstantFactoryNew())
            if instance is None or not instance.get_path_name().casefold().startswith(root.casefold() + '/'):
                raise RuntimeError(f'Could not create mod-owned reticle material: {path}')
            editing.set_material_instance_parent(instance, parent)
            # Start from the game values each run, so removed overrides do not linger.
            editing.clear_all_material_instance_parameters(instance)
            if texture is not None:
                editing.set_material_instance_texture_parameter_value(instance, 'SightMask', texture)
                if editing.get_material_instance_texture_parameter_value(instance, 'SightMask') != texture:
                    raise RuntimeError(f'Could not assign SightMask on reticle material: {path}')
            parameters = entry.get('parameters', {})
            for parameter, value in parameters.get('scalars', {}).items():
                editing.set_material_instance_scalar_parameter_value(instance, parameter, float(value))
            for parameter, value in parameters.get('vectors', {}).items():
                editing.set_material_instance_vector_parameter_value(
                    instance, parameter, unreal.LinearColor(*[float(channel) for channel in value]))
            editing.update_material_instance(instance)
            if not self.library.save_loaded_asset(instance):
                raise RuntimeError(f'Could not save reticle material: {path}')
            for mesh in entry['meshes']:
                self.slot_overrides.setdefault(norm(mesh), {})[norm(entry['slot'])] = instance
            self.count('reticles')

    def assign_materials(self, mesh):
        overrides = getattr(self, 'slot_overrides', {}).get(norm(mesh.get_name()), {})
        for index, slot in enumerate(mesh.get_editor_property('static_materials')):
            slot_name = str(slot.get_editor_property('material_slot_name'))
            key = norm(slot_name)
            material = overrides.get(key) or self.managed.get(key) or self.find_game_material(key)
            if material is None:
                warn(f'{mesh.get_name()}: no material found for slot "{slot_name}".')
                continue
            mesh.set_material(index, material)

    def import_static_meshes(self):
        mount = self.manifest['game_root'].rstrip('/')
        packages = {
            f'{folder}/{name}' for _path, folder, name in self.plan['static_meshes']
        }
        registry = unreal.AssetRegistryHelpers.get_asset_registry()
        for data in registry.get_assets_by_path(mount + '/_Stalker_2/weapons', recursive=True):
            if str(data.asset_class_path.asset_name) == 'StaticMesh':
                packages.add(str(data.package_name))
        collisions = [
            package for package in sorted(packages)
            if self.library.does_asset_exist('/Game' + package[len(mount):])
        ]
        if collisions:
            raise RuntimeError(
                'Static mesh packages would override vanilla weapons. Archive the old mod-owned '
                'packages outside Content and export with a unique weapon mesh name: '
                + ', '.join(collisions))
        options = unreal.FbxImportUI()
        options.set_editor_property('automated_import_should_detect_type', False)
        options.set_editor_property('mesh_type_to_import', unreal.FBXImportType.FBXIT_STATIC_MESH)
        options.set_editor_property('import_mesh', True)
        options.set_editor_property('import_as_skeletal', False)
        options.set_editor_property('import_animations', False)
        options.set_editor_property('import_materials', False)
        options.set_editor_property('import_textures', False)
        pending = [(path, folder, name) for path, folder, name in self.plan['static_meshes']
                   if self.wanted(folder, name, replace=True)]
        imported = self.import_tasks([self.task(path, folder, name, options) for path, folder, name in pending])
        for object_path in imported:
            mesh = self.library.load_asset(object_path)
            if mesh is not None:
                self.assign_materials(mesh)
                self.library.save_loaded_asset(mesh)
        self.apply_world_mesh_sockets()

    def apply_world_mesh_sockets(self):
        payload = validate_world_mesh_sockets(self.manifest)
        if payload is None or not payload['entries']:
            return
        mesh = self.library.load_asset(payload['mesh'])
        if not isinstance(mesh, unreal.StaticMesh):
            raise RuntimeError(f'Cannot load world socket destination static mesh: {payload["mesh"]}')
        changes = []
        for entry in payload['entries']:
            names = [name for name in mesh.get_socket_names()
                     if str(name).casefold() == entry['name'].casefold()]
            if len(names) > 1:
                raise RuntimeError(f'Duplicate existing world mesh socket: {entry["name"]}')
            socket = mesh.find_socket(names[0]) if names else None
            if socket is not None and socket.get_outer() != mesh:
                raise RuntimeError(f'World socket is not owned by its static mesh: {entry["name"]}')
            before = socket_transform(socket) if socket is not None else None
            if before is None or not socket_transforms_equal(before, entry):
                changes.append((entry, socket, before))
        if not changes:
            log('  world mesh sockets unchanged; no save needed')
            return
        changed = []
        mesh.modify()
        try:
            for entry, socket, before in changes:
                if socket is None:
                    socket = unreal.StaticMeshSocket(outer=mesh)
                    socket.set_editor_property('socket_name', entry['name'])
                    mesh.add_socket(socket)
                changed.append((socket, before))
                socket.modify()
                set_socket_transform(socket, entry)
                if (mesh.find_socket(entry['name']) != socket
                        or not socket_transforms_equal(socket_transform(socket), entry)):
                    raise RuntimeError(f'World socket readback failed: {entry["name"]}')
            if not self.library.save_loaded_asset(mesh):
                raise RuntimeError(f'Could not save world mesh sockets on {payload["mesh"]}')
        except Exception as error:
            rollback_errors = []
            for socket, before in reversed(changed):
                try:
                    if before is None:
                        mesh.remove_socket(socket)
                    else:
                        set_socket_transform(socket, before)
                except Exception as rollback_error:
                    rollback_errors.append(str(rollback_error))
            if changed:
                try:
                    if not self.library.save_loaded_asset(mesh):
                        rollback_errors.append('could not save restored world mesh sockets')
                except Exception as rollback_error:
                    rollback_errors.append(str(rollback_error))
            if rollback_errors:
                raise RuntimeError(f'{error}; world socket rollback failed: {rollback_errors}') from error
            raise
        self.counts['world mesh sockets'] = len(changes)
        log(f'  saved {len(changes)} world mesh sockets on {payload["mesh"]}')

    def import_animations(self, files, skeleton_path):
        pending = [(path, folder, name) for path, folder, name in files if self.wanted(folder, name, replace=True)]
        if not pending:
            return
        playback = {}
        inspect_player = (self.manifest.get('inspect') or {}).get('player', {}).get('sequence', '')
        for _path, folder, name in pending:
            package = f'{folder}/{name}'
            if self.library.does_asset_exist(package):
                asset = self.library.load_asset(package)
                if asset is None:
                    raise RuntimeError(f'Cannot read animation settings before import: {package}')
                playback[package] = {key: asset.get_editor_property(key) for key in self.ADDITIVE_SETTINGS}
        skeleton = self.skeleton(skeleton_path)
        options = unreal.FbxImportUI()
        options.set_editor_property('automated_import_should_detect_type', False)
        options.set_editor_property('mesh_type_to_import', unreal.FBXImportType.FBXIT_ANIMATION)
        options.set_editor_property('import_mesh', False)
        options.set_editor_property('import_as_skeletal', False)
        options.set_editor_property('import_animations', True)
        options.set_editor_property('import_materials', False)
        options.set_editor_property('import_textures', False)
        options.set_editor_property('skeleton', skeleton)
        animation_options = options.get_editor_property('anim_sequence_import_data')
        animation_options.set_editor_property('preserve_local_transform', True)
        animation_options.set_editor_property('use_default_sample_rate', False)
        animation_options.set_editor_property('custom_sample_rate', 0)
        tasks = [self.task(path, folder, name, options) for path, folder, name in pending]
        for task in tasks:
            # Interchange recomputes locals from sheared globals, changing the baked pose.
            task.set_editor_property('factory', unreal.FbxFactory())
        flag = 'Interchange.FeatureFlags.Import.FBX'
        interchange_enabled = unreal.SystemLibrary.get_console_variable_bool_value(flag)
        try:
            if interchange_enabled:
                unreal.SystemLibrary.execute_console_command(None, flag + ' 0')
            self.import_tasks(tasks)
            for package, settings in playback.items():
                asset = self.library.load_asset(package)
                if asset is None:
                    raise RuntimeError(f'Cannot restore animation settings after import: {package}')
                if package.casefold() == inspect_player.casefold():
                    self.restore_additive_settings(asset, settings, batch=True)
                else:
                    self.restore_additive_settings(asset, settings)
        finally:
            if interchange_enabled:
                unreal.SystemLibrary.execute_console_command(None, flag + ' 1')

    def restore_additive_settings(self, asset, settings, *, batch=False):
        if all(asset.get_editor_property(key) == value for key, value in settings.items()):
            return
        ordered = {key: settings[key] for key in sorted(settings, key=lambda name: name == 'ref_pose_seq')}
        if batch:
            # Avoid compressing an invalid intermediate state when enabling additive inspect.
            asset.set_editor_properties(ordered)
        else:
            for key, value in ordered.items():
                asset.set_editor_property(key, value)
        mismatched = [key for key, value in settings.items()
                      if asset.get_editor_property(key) != value]
        if mismatched:
            raise RuntimeError(f'Could not restore additive settings on {asset.get_path_name()}: '
                               f'{", ".join(mismatched)}')
        if not self.library.save_loaded_asset(asset):
            raise RuntimeError(f'Could not save additive settings on {asset.get_path_name()}')
        log(f'  restored additive settings on {asset.get_name()}')
        self.count('additive settings restored')

    def update_grip_pose(self):
        path = validate_grip_pose(self.manifest)
        if path is None:
            return
        sequence = self.library.load_asset(path)
        if not isinstance(sequence, unreal.AnimSequence):
            raise RuntimeError(f'Cannot load the exported grip pose: {path}')
        socket_mod_path(self.package_of(sequence), self.manifest['game_root'])
        if sequence.get_editor_property('additive_anim_type') != unreal.AdditiveAnimationType.AAT_NONE:
            raise RuntimeError(f'The native grip pose must be nonadditive: {path}')
        skeleton = self.skeleton(self.manifest['player_skeleton'])
        if skeleton is None or sequence.get_editor_property('skeleton') != skeleton:
            raise RuntimeError(f'The grip pose does not use the exported player skeleton: {path}')
        name = f'AnimCollection_fp_{self.manifest["weapon"]}'.casefold()
        targets = [package for package in self.mod_assets()['collection'].values()
                   if package.rsplit('/', 1)[-1].casefold() == name]
        if len(targets) != 1:
            raise RuntimeError('Grip playback requires exactly one mod-owned primary animation collection.')
        socket_mod_path(targets[0], self.manifest['game_root'])
        collection = self.library.load_asset(targets[0])
        if not isinstance(collection, unreal.PlayerFirearmAnimCollection):
            raise RuntimeError(f'Cannot load the primary grip animation collection: {targets[0]}')
        socket_mod_path(self.package_of(collection), self.manifest['game_root'])
        original = collection.get_editor_property('weapon_animations').copy()
        animations = original.copy()
        poses = animations.get_editor_property('player_weapon_base_poses').copy()
        fields = ('grip_idle', 'grip_aim_idle')
        if all(poses.get_editor_property(field) == sequence for field in fields):
            return
        for field in fields:
            poses.set_editor_property(field, sequence)
        animations.set_editor_property('player_weapon_base_poses', poses)
        expected = animations.export_text()
        try:
            collection.modify()
            collection.set_editor_property('weapon_animations', animations)
            if collection.get_editor_property('weapon_animations').export_text() != expected:
                raise RuntimeError('native grip pose references did not read back correctly')
            if not self.library.save_loaded_asset(collection):
                raise RuntimeError('could not save native grip pose references')
        except Exception:
            collection.set_editor_property('weapon_animations', original)
            if collection.get_editor_property('weapon_animations').export_text() != original.export_text():
                raise RuntimeError('Could not restore the primary collection after a grip binding failure.')
            raise
        self.count('native grip poses bound')
        log(f'  {collection.get_name()}: GripIdle and GripAimIdle <- {sequence.get_name()}')

    def update_weapon_grip_pose(self):
        path = validate_weapon_grip_pose(self.manifest)
        if path is None:
            return
        sequence = self.library.load_asset(path)
        if not isinstance(sequence, unreal.AnimSequence) or sequence.get_play_length() <= 0:
            raise RuntimeError(f'Cannot load the exported weapon grip pose: {path}')
        socket_mod_path(self.package_of(sequence), self.manifest['game_root'])
        idle_path = path.rsplit('/', 1)[0] + f'/AS_{self.manifest["weapon"]}_fp_idle'
        reference = self.library.load_asset(idle_path)
        if not isinstance(reference, unreal.AnimSequence) or reference.get_play_length() <= 0:
            raise RuntimeError(f'Weapon grip needs a mod-owned weapon idle reference: {idle_path}')
        socket_mod_path(self.package_of(reference), self.manifest['game_root'])
        if reference.get_editor_property('skeleton') != sequence.get_editor_property('skeleton'):
            raise RuntimeError('Weapon grip and idle use different skeletons.')
        if any(asset.get_editor_property('additive_anim_type') != unreal.AdditiveAnimationType.AAT_NONE
               for asset in (sequence, reference)):
            raise RuntimeError('Weapon grip and idle must be nonadditive.')
        self.sync_weapon_root_motion(sequence, reference, path, 'Weapon grip')

    def import_skeletal_mesh(self):
        """Create SK_<weapon> (and its skeleton) from the exported armature before any animation needs it."""
        pending = [(path, folder, name) for path, folder, name in self.plan['skeletal_mesh']
                   if self.wanted(folder, name, replace=True)]
        if not pending:
            return
        options = unreal.FbxImportUI()
        options.set_editor_property('automated_import_should_detect_type', False)
        options.set_editor_property('mesh_type_to_import', unreal.FBXImportType.FBXIT_SKELETAL_MESH)
        options.set_editor_property('import_mesh', True)
        options.set_editor_property('import_as_skeletal', True)
        options.set_editor_property('import_animations', False)
        options.set_editor_property('import_materials', False)
        options.set_editor_property('import_textures', False)
        options.set_editor_property('create_physics_asset', False)
        self.import_tasks([self.task(path, folder, name, options) for path, folder, name in pending])

    def check_custom_scope_sockets(self):
        """Warn when a custom scope lacks the SID-named eye socket its donor scope has on the weapon.
        Creating one would rename a socket on the shared base-game skeleton, so it is a manual step."""
        payload = self.manifest.get('weapon_sockets') or {}
        scopes = [item for item in self.manifest.get('attachments') or []
                  if item.get('kind') == 'scope' and item.get('source_sid')
                  and item.get('source_sid') != item.get('sid')]
        if not scopes or not payload.get('mesh'):
            return
        mesh = self.library.load_asset(payload['mesh'])
        if not isinstance(mesh, unreal.SkeletalMesh):
            return
        for item in scopes:
            source, sid = item['source_sid'], item['sid']
            if mesh.find_socket(source) is not None and mesh.find_socket(sid) is None:
                warn(f'{mesh.get_name()} has a {source} eye socket but none named {sid}; in the skeletal '
                     f'mesh editor add a mesh socket {sid} on the same bone with the {source} transform '
                     'so the scope aims correctly.')

    def apply_weapon_sockets(self):
        payload = validate_weapon_sockets(self.manifest)
        if payload is None or not payload['entries']:
            return
        mesh = self.library.load_asset(payload['mesh'])
        if not isinstance(mesh, unreal.SkeletalMesh):
            raise RuntimeError(f'Cannot load socket destination skeletal mesh: {payload["mesh"]}')
        tag = 'ArsenalWeaponSocketsV1'
        old_tag = self.library.get_metadata_tag(mesh, tag)
        try:
            managed = json.loads(old_tag) if old_tag else {}
        except ValueError as error:
            raise RuntimeError(f'Invalid Arsenal socket metadata on {payload["mesh"]}') from error
        if not isinstance(managed, dict):
            raise RuntimeError(f'Invalid Arsenal socket metadata on {payload["mesh"]}')
        updated = dict(managed)
        changes = []
        pending = []
        donor = None
        reference = unreal.SkeletalMeshComponent()
        reference.set_skeletal_mesh_asset(mesh)
        # Preflight every requested socket before modifying any UObject.
        for entry in payload['entries']:
            name = entry['name']
            if reference.get_bone_index(entry['bone']) < 0:
                raise RuntimeError(f'Socket {name} has no destination bone {entry["bone"]}.')
            previous = managed.get(name)
            desired = entry['transform'] if entry['enabled'] else entry['baseline']
            socket = mesh.find_socket(name)
            missing = socket is None
            if missing and payload.get('source_mesh'):
                if donor is None:
                    donor = self.library.load_asset(payload['source_mesh'])
                    if not isinstance(donor, unreal.SkeletalMesh) or donor == mesh:
                        raise RuntimeError(f'Cannot load independent socket donor: {payload["source_mesh"]}')
                socket = donor.find_socket(name)
            if socket is None or str(socket.get_editor_property('bone_name')) != entry['bone']:
                raise RuntimeError(f'Socket {name} is missing or its original bone changed; rerun setup/import.')
            current = socket_transform(socket)
            if missing and not socket_transforms_equal(current, entry['baseline']):
                raise RuntimeError(f'Donor socket {name} changed; review the donor catalogue.')
            if previous is not None:
                if (not isinstance(previous, dict) or previous.get('bone') != entry['bone']
                        or not socket_transforms_equal(validate_socket_transform(previous.get('baseline')),
                                                       entry['baseline'])):
                    raise RuntimeError(f'Source changed for managed socket {name}; review the donor catalogue.')
                last = validate_socket_transform(previous.get('last'))
                if not (socket_transforms_equal(current, last)
                        or socket_transforms_equal(current, entry['baseline'])):
                    raise RuntimeError(f'Socket {name} changed outside Arsenal; refusing to overwrite it.')
            elif not missing and (not entry['enabled'] or socket_transforms_equal(desired, entry['baseline'])):
                continue
            elif not socket_transforms_equal(current, entry['baseline']):
                raise RuntimeError(f'Socket {name} has an unmanaged override; refusing to overwrite it.')
            owner = socket.get_outer()
            source_mesh = donor if missing else mesh
            if owner != source_mesh and owner != source_mesh.get_editor_property('skeleton'):
                raise RuntimeError(f'Unexpected owner for socket {name}: {owner.get_path_name()}')
            created = previous.get('created', False) if previous else False
            needs_copy = missing or (owner != mesh and not socket_transforms_equal(current, desired))
            if needs_copy:
                for api_owner, method in ((self.library, 'duplicate_asset'), (self.library, 'delete_loaded_asset'),
                                          (unreal, 'load_object'), (mesh, 'add_socket'), (socket, 'rename')):
                    if not callable(getattr(api_owner, method, None)):
                        raise RuntimeError(f'Cannot create an independent mesh socket: missing {method}.')
                created = True
            if entry['enabled'] and not socket_transforms_equal(desired, entry['baseline']):
                updated[name] = {'bone': entry['bone'], 'baseline': entry['baseline'],
                                 'last': desired, 'created': created}
            elif created:
                updated[name] = {'bone': entry['bone'], 'baseline': entry['baseline'],
                                 'last': entry['baseline'], 'created': True}
            else:
                updated.pop(name, None)
            if needs_copy or not socket_transforms_equal(current, desired):
                pending.append((entry, socket, current, desired, needs_copy))
        if not pending and updated == managed:
            return
        clones = {}
        added = []
        mesh.modify()
        try:
            for entry, source, before, desired, needs_copy in pending:
                socket = source
                if needs_copy:
                    owner_path = source.get_outer().get_path_name()
                    if owner_path not in clones:
                        staging = (self.manifest['game_root'].rstrip('/') + '/_ArsenalSocketStaging/'
                                   + uuid.uuid4().hex + '/SocketSource')
                        clone = self.library.duplicate_asset(owner_path, staging)
                        if clone is None or clone == source.get_outer():
                            raise RuntimeError(f'Cannot independently copy socket owner {owner_path}')
                        clones[owner_path] = clone
                    clone = clones[owner_path]
                    socket = unreal.load_object(None, clone.get_path_name() + ':' + source.get_name())
                    if (socket is None or socket == source or socket.get_outer() != clone
                            or str(socket.get_editor_property('socket_name')) != entry['name']
                            or str(socket.get_editor_property('bone_name')) != entry['bone']
                            or not socket_transforms_equal(socket_transform(socket), before)):
                        raise RuntimeError(f'Independent socket copy failed: {entry["name"]}')
                    if not socket.rename(name='ArsenalSocket_' + uuid.uuid4().hex, outer=mesh):
                        raise RuntimeError(f'Cannot assign copied socket {entry["name"]} to the weapon mesh')
                    mesh.add_socket(socket, add_to_skeleton=False)
                    added.append((entry, socket, before))
                    if mesh.find_socket(entry['name']) != socket or socket.get_outer() != mesh:
                        raise RuntimeError(f'Mesh-only socket lookup failed: {entry["name"]}')
                changes.append((socket, before, desired))
            for socket, before, desired in changes:
                set_socket_transform(socket, desired)
                if not socket_transforms_equal(socket_transform(socket), desired):
                    raise RuntimeError(f'Socket readback failed: {socket.get_path_name()}')
                log(f'  socket {socket.get_editor_property("socket_name")}: {before} -> {desired}')
            self.library.set_metadata_tag(mesh, tag, json.dumps(updated, sort_keys=True))
            for _entry, source, before, _desired, needs_copy in pending:
                if needs_copy and not socket_transforms_equal(socket_transform(source), before):
                    raise RuntimeError('A source socket changed while creating a mesh-only copy.')
            if not self.library.save_loaded_asset(mesh):
                raise RuntimeError(f'Could not save socket owner {payload["mesh"]}')
        except Exception as error:
            failures = []
            for socket, before, _desired in changes:
                try:
                    set_socket_transform(socket, before)
                except Exception as rollback_error:
                    failures.append(f'{socket.get_path_name()}: {rollback_error}')
            try:
                if added:
                    restored = dict(managed)
                    for entry, socket, before in added:
                        set_socket_transform(socket, before)
                        restored[entry['name']] = {
                            'bone': entry['bone'], 'baseline': entry['baseline'], 'last': before, 'created': True}
                    self.library.set_metadata_tag(mesh, tag, json.dumps(restored, sort_keys=True))
                    failures.append('New mesh-only overrides remain at donor placement; '
                                    'ZoneKit exposes no socket removal API')
                elif old_tag:
                    self.library.set_metadata_tag(mesh, tag, old_tag)
                else:
                    self.library.remove_metadata_tag(mesh, tag)
                if not self.library.save_loaded_asset(mesh):
                    failures.append(f'Could not save rollback: {payload["mesh"]}')
            except Exception as rollback_error:
                failures.append(str(rollback_error))
            if failures:
                raise RuntimeError(f'{error}; socket rollback failed: {"; ".join(failures)}') from error
            raise
        finally:
            cleanup_errors = []
            for clone in clones.values():
                try:
                    if not self.library.delete_loaded_asset(clone):
                        cleanup_errors.append(f'Could not clean up temporary socket source {clone.get_path_name()}')
                except Exception as cleanup_error:
                    cleanup_errors.append(str(cleanup_error))
            if cleanup_errors:
                active_error = sys.exception()
                raise RuntimeError(f'{active_error or "Socket save completed"}; {"; ".join(cleanup_errors)}') \
                    from active_error
        for entry in payload['entries']:
            previous = managed.get(entry['name'])
            if (previous and previous.get('created') and not entry['enabled']
                    and not socket_transforms_equal(previous['last'], entry['baseline'])):
                warn(f'{entry["name"]}: restored donor placement; the baseline mesh-only override is retained '
                     'because ZoneKit exposes no socket removal API.')
        for entry, socket, _before in added:
            if mesh.find_socket(entry['name']) != socket or socket.get_outer() != mesh:
                raise RuntimeError(f'Socket ownership changed after temporary-source cleanup: {entry["name"]}')
        self.count('socket meshes saved')
        log(f'  applied {len(changes)} socket changes to {payload["mesh"]}')

    @staticmethod
    def same_raw_animation(asset, original):
        library = unreal.AnimationLibrary
        if abs(asset.get_play_length() - original.get_play_length()) > 1e-6:
            return False
        frames = library.get_num_frames(asset)
        if (frames != library.get_num_frames(original)
                or library.get_animation_interpolation_type(asset) != library.get_animation_interpolation_type(original)):
            return False
        names = library.get_animation_track_names(asset)
        if set(names) != set(library.get_animation_track_names(original)):
            return False
        if not names:
            raise RuntimeError(f'No raw animation tracks on {asset.get_path_name()}')
        if frames < 1:
            raise RuntimeError(f'No animation intervals on {asset.get_path_name()}')
        options = raw_pose_options()
        for frame in range(frames + 1):
            time = asset.get_play_length() * frame / frames
            ours = unreal.AnimPoseExtensions.get_anim_pose_at_time(asset, time, options)
            theirs = unreal.AnimPoseExtensions.get_anim_pose_at_time(original, time, options)
            for name in names:
                a = unreal.AnimPoseExtensions.get_bone_pose(ours, name, unreal.AnimPoseSpaces.LOCAL)
                b = unreal.AnimPoseExtensions.get_bone_pose(theirs, name, unreal.AnimPoseSpaces.LOCAL)
                if not transforms_equal(a, b):
                    return False
        return True

    def sync_additive_idle(self, source, target):
        """The collection plays *_idle*_add, not the nonadditive FBX reference clip."""
        if source.get_editor_property('additive_anim_type') != unreal.AdditiveAnimationType.AAT_NONE:
            raise RuntimeError(f'Expected a nonadditive idle: {source.get_path_name()}')
        if target.get_editor_property('additive_anim_type') != unreal.AdditiveAnimationType.AAT_LOCAL_SPACE_BASE:
            raise RuntimeError(f'Expected a local additive idle: {target.get_path_name()}')
        frames = unreal.AnimationLibrary.get_num_frames(target) + 1
        if frames < 2:
            raise RuntimeError(f'Cannot resample an idle with fewer than two keys: {target.get_path_name()}')
        names = unreal.AnimationLibrary.get_animation_track_names(source)
        if not names:
            raise RuntimeError(f'No raw idle tracks on {source.get_path_name()}')
        options = raw_pose_options()
        tracks = {name: ([], [], []) for name in names}
        unchanged = set(unreal.AnimationLibrary.get_animation_track_names(target)) == set(names)
        for frame in range(frames):
            time = source.get_play_length() * frame / (frames - 1)
            pose = unreal.AnimPoseExtensions.get_anim_pose_at_time(source, time, options)
            current = unreal.AnimPoseExtensions.get_anim_pose_at_time(
                target, target.get_play_length() * frame / (frames - 1), options) if unchanged else None
            for name, (positions, rotations, scales) in tracks.items():
                transform = unreal.AnimPoseExtensions.get_bone_pose(pose, name, unreal.AnimPoseSpaces.LOCAL)
                positions.append(transform.translation)
                rotations.append(transform.rotation)
                scales.append(transform.scale3d)
                if unchanged:
                    actual = unreal.AnimPoseExtensions.get_bone_pose(current, name, unreal.AnimPoseSpaces.LOCAL)
                    unchanged = transforms_equal(transform, actual)
        if unchanged:
            return
        controller = target.controller
        controller.open_bracket('Sync exported additive idle', False)
        try:
            controller.remove_all_bone_tracks(False)
            if unreal.AnimationLibrary.get_animation_track_names(target):
                raise RuntimeError(f'Could not clear idle tracks on {target.get_path_name()}')
            for name, values in tracks.items():
                if not controller.add_bone_curve(name, False) or not controller.set_bone_track_keys(
                        name, *values, should_transact=False):
                    raise RuntimeError(f'Could not write {name} on {target.get_path_name()}')
        finally:
            controller.close_bracket(False)
        if not self.library.save_loaded_asset(target):
            raise RuntimeError(f'Could not save additive idle {target.get_path_name()}')
        log(f'  additive idle {target.get_name()} <- {source.get_name()} (kept timing, curves and additive base)')
        self.count('additive idles synced')

    def update_additive_playback(self):
        assets = self.mod_assets()['sequence']
        exported = {
            f'{folder}/{name}'.lower()
            for _path, folder, name in self.plan['player_animations']
        }
        template_weapon = self.manifest.get('template_weapon')
        mount = self.manifest['game_root'].rstrip('/')
        weapon = self.manifest['weapon']
        if template_weapon:
            for package in sorted(exported):
                if package not in assets:
                    warn(f'Cannot verify additive settings: exported animation not found in registry: {package}')
                    continue
                asset = self.library.load_asset(assets[package])
                if asset.get_editor_property('additive_anim_type') != unreal.AdditiveAnimationType.AAT_NONE:
                    continue
                original_path = template_sequence_package(assets[package], weapon, template_weapon, mount)
                if not self.library.does_asset_exist(original_path):
                    continue
                original = self.library.load_asset(original_path)
                if original.get_editor_property('additive_anim_type') == unreal.AdditiveAnimationType.AAT_NONE:
                    continue
                settings = {key: original.get_editor_property(key) for key in self.ADDITIVE_SETTINGS}
                reference = settings['ref_pose_seq']
                if reference is not None:
                    replacement = find_replacement(self.package_of(reference), weapon, mount, assets)
                    if replacement is not None:
                        settings['ref_pose_seq'] = self.library.load_asset(replacement)
                        if settings['ref_pose_seq'] is None:
                            raise RuntimeError(f'Cannot load additive reference: {replacement}')
                self.restore_additive_settings(asset, settings)
        for package in sorted(exported):
            if package.endswith(('_idle', '_idle_aim')):
                companion = package.rsplit('/', 1)[-1] + '_add'
                matches = [path for path in assets.values()
                           if path.rsplit('/', 1)[-1].lower() == companion]
                if len(matches) > 1:
                    raise RuntimeError(f'Ambiguous additive idle for {package}: {matches}')
                if matches and matches[0].lower() not in exported:
                    self.sync_additive_idle(self.library.load_asset(assets[package]),
                                            self.library.load_asset(matches[0]))

        if not template_weapon:
            warn('Regenerate the import script to preserve unchanged overlays\' original additive references.')
            return
        for package in sorted(assets.values()):
            if package.lower() in exported or '/animations/player/' not in package.lower():
                continue
            if not re.search(rf'(?<![a-z0-9]){re.escape(weapon)}(?![a-z0-9])', package, re.IGNORECASE):
                continue
            asset = self.library.load_asset(package)
            if asset.get_editor_property('additive_anim_type') == unreal.AdditiveAnimationType.AAT_NONE:
                continue
            reference = asset.get_editor_property('ref_pose_seq')
            if reference is None or not self.package_of(reference).startswith(mount + '/'):
                continue
            original_path = template_sequence_package(package, weapon, template_weapon, mount)
            if not self.library.does_asset_exist(original_path):
                warn(f'Cannot verify additive reference for {package}: missing template {original_path}')
                continue
            original = self.library.load_asset(original_path)
            settings = ('additive_anim_type', 'ref_pose_type', 'ref_frame_index')
            if any(asset.get_editor_property(key) != original.get_editor_property(key) for key in settings):
                log(f'  kept custom additive settings on {asset.get_name()}')
                continue
            if not self.same_raw_animation(asset, original):
                log(f'  kept custom additive reference on {asset.get_name()} (raw tracks differ from template)')
                continue
            original_reference = original.get_editor_property('ref_pose_seq')
            if original_reference is None:
                raise RuntimeError(f'Template additive clip has no reference: {original_path}')
            asset.set_editor_property('ref_pose_seq', original_reference)
            if not self.library.save_loaded_asset(asset):
                raise RuntimeError(f'Could not save additive reference on {package}')
            log(f'  unchanged overlay {asset.get_name()}: restored {original_reference.get_path_name()}')
            self.count('additive references restored')

    def mod_assets(self, *, entire_mount=False):
        """Animation assets of the mod: {kind: {lower package: package}}, kind is sequence/montage/collection."""
        mount = self.manifest['game_root'].rstrip('/')
        registry = unreal.AssetRegistryHelpers.get_asset_registry()
        found = {'sequence': {}, 'montage': {}, 'collection': {}}
        path = mount if entire_mount else f'{mount}/_STALKER2/Animations'
        for data in registry.get_assets_by_path(path, recursive=True):
            class_path = getattr(data, 'asset_class_path', None)
            class_name = str(class_path.asset_name if class_path else data.get_editor_property('asset_class'))
            package = str(data.get_editor_property('package_name'))
            if class_name == 'AnimSequence':
                found['sequence'][package.lower()] = package
            elif class_name == 'AnimMontage':
                found['montage'][package.lower()] = package
            elif 'AnimCollection' in class_name:
                found['collection'][package.lower()] = package
        return found

    @staticmethod
    def package_of(asset):
        return str(asset.get_path_name()).split('.')[0]

    def sequence_length(self, sequence):
        for getter in (lambda: unreal.AnimationLibrary.get_sequence_length(sequence),
                       lambda: sequence.get_play_length(),
                       lambda: sequence.get_editor_property('sequence_length')):
            try:
                return float(getter())
            except Exception:
                continue
        return None

    def replace_reference(self, asset, kind, assets, report):
        """The mod's replacement for a template-weapon sequence/montage, or None to leave it alone."""
        if asset is None:
            return None
        package = self.package_of(asset)
        mount = self.manifest['game_root'].rstrip('/')
        if package.lower().startswith(mount.lower() + '/'):
            return None
        package_new = find_replacement(package, self.manifest['weapon'], mount, assets[kind])
        if package_new is None:
            parts = package.strip('/').split('/')
            name = parts[-1].lower()
            if any(len(folder) > 2 and folder.lower() != 'common' and f'_{folder.lower()}_' in name
                   for folder in parts[1:-1]):
                report['unmatched'].append(package)
            return None
        return self.library.load_asset(package_new)

    def scale_timing(self, items, ratio, report):
        """Scale the link time of notifies / sections (best effort; the properties are not always exposed)."""
        for item in items:
            try:
                item.set_editor_property('link_value', float(item.get_editor_property('link_value')) * ratio)
            except Exception:
                report['timing_skipped'] = True

    def retime_recipe_montage(self, montage):
        paths = validate_retimed_sequences(self.manifest)
        if not paths:
            return False
        root = self.manifest['game_root']
        package = socket_mod_path(self.package_of(montage), root)
        setup = self.setup_module()
        patcher = setup.load_patcher()
        path = setup.mod_file(package, root.strip('/'))
        # Loading a shorter sequence can clamp in-memory montage events. Read the original timeline before saving.
        with open(path, 'rb') as handle:
            original = handle.read()
        edits = validate_recipe_montages(self.manifest).get(package)
        header = patcher.Package(original)
        if not any(path in paths for path, _names in header.referenced_packages()):
            if edits is not None:
                raise RuntimeError(f'Captured recipe montage no longer references an exported sequence: {package}')
            return False
        source = original
        if edits is not None:
            source = base64.b64decode(edits['source_data'], validate=True)
            self.check_recipe_montage_source(package, original, edits, setup)
        timing = patcher.MontageTiming(source)
        references = timing.reference_paths()
        if edits is not None and references != [edits['sequence']]:
            raise RuntimeError(f'Recipe event editing requires its captured single-clip montage: {package}')
        lengths = list(timing.lengths)
        for index, sequence_path in enumerate(references):
            if sequence_path not in paths:
                continue
            sequence = self.library.load_asset(sequence_path)
            if not isinstance(sequence, unreal.AnimSequence):
                raise RuntimeError(f'Generated animation is not a sequence: {sequence_path}')
            lengths[index] = sequence.get_play_length()
        if edits is not None and not math.isclose(lengths[0], edits['length'], rel_tol=0, abs_tol=0.0001):
            raise RuntimeError(f'Recipe montage event timing differs from the imported sequence length: {package}')
        if edits is None and all(math.isclose(old, new, rel_tol=0, abs_tol=0.0001)
                                 for old, new in zip(timing.lengths, lengths)):
            return False
        reference = montage.get_first_anim_reference()
        if reference is None or self.package_of(reference) != references[0]:
            raise RuntimeError(f'Native and serialized montage sequence references differ: {package}')
        data = (timing.retime(lengths, event_positions=edits['events'],
                              source_package_digest=edits['source_package_digest'])
                if edits is not None else timing.retime(lengths))
        length = sum(duration / rate for duration, rate in zip(lengths, timing.rates))
        slots = [str(name) for name in unreal.AnimationLibrary.get_montage_slot_names(montage)]
        events = unreal.AnimationLibrary.get_animation_notify_events(montage)

        def notify_signature(event):
            payloads = [event.get_editor_property(name) for name in ('notify', 'notify_state_class')]
            return (str(event.get_editor_property('notify_name')),
                    *(asset.get_path_name() if asset is not None else None for asset in payloads))

        signatures = [notify_signature(event) for event in events]
        backups = os.path.join(self.base_dir, 'montage_timing_backups')
        os.makedirs(backups, exist_ok=True)
        backup = os.path.join(backups, os.path.basename(path) + '.' + uuid.uuid4().hex + '.bak')
        shutil.copy2(path, backup)
        temporary = path + '.' + uuid.uuid4().hex + '.tmp'
        loaded = montage
        try:
            if not self.library.save_loaded_asset(montage, False):
                raise RuntimeError(f'Cannot release generated-motion montage for retiming: {package}')
            with open(temporary, 'xb') as handle:
                handle.write(data)
            os.replace(temporary, path)
            if not setup.reload_packages([montage]):
                raise RuntimeError('could not reload the retimed package')
            result = self.library.load_asset(package)
            if result is not None:
                loaded = result
            if (result is None or result.get_first_anim_reference() != reference
                    or not math.isclose(result.get_play_length(), length, rel_tol=0, abs_tol=0.0001)
                    or [str(name) for name in unreal.AnimationLibrary.get_montage_slot_names(result)] != slots):
                raise RuntimeError('retimed length, sequence or slots did not read back')
            actual = [notify_signature(event) for event in unreal.AnimationLibrary.get_animation_notify_events(result)]
            if Counter(actual) != Counter(signatures):
                raise RuntimeError(f'retiming changed notify payloads: {signatures!r} -> {actual!r}')
            if not self.library.save_loaded_asset(result, False):
                raise RuntimeError('could not save the retimed montage')
            with open(path, 'rb') as handle:
                saved = patcher.MontageTiming(handle.read())
            if not math.isclose(saved.length, length, rel_tol=0, abs_tol=0.0001):
                raise RuntimeError('native save discarded the retimed length')
            if saved.reference_paths() != references:
                raise RuntimeError('native save changed montage sequence references')
            expected = patcher.MontageTiming(data)
            def identities(timing):
                return Counter((event['guid'], event['name'], event['track'])
                               for event in timing.timeline_snapshot()['events'])

            if identities(saved) != identities(expected):
                raise RuntimeError('native save changed notify identities')
            if len(saved.times) != len(expected.times) or any(
                    not math.isclose(actual, wanted, rel_tol=0, abs_tol=0.0001)
                    for actual, wanted in zip(saved.time_values(canonical_events=True),
                                               expected.time_values(canonical_events=True))):
                raise RuntimeError('native save changed retimed event/section positions')
        except Exception as error:
            try:
                current = self.library.load_asset(package)
                if current is not None:
                    loaded = current
                if not self.library.save_loaded_asset(loaded, False):
                    raise RuntimeError('could not release the package for rollback')
                with open(temporary, 'wb') as handle:
                    handle.write(original)
                os.replace(temporary, path)
                if not setup.reload_packages([loaded]):
                    raise RuntimeError('could not reload the restored package')
            except Exception as restore_error:
                raise RuntimeError(f'Could not restore montage timing: {package} ({restore_error}). '
                                   f'Reopen ZoneKit without saving it; original backup: {backup}') from error
            raise RuntimeError(f'Could not retime {package}: {error}. Original package restored; '
                               'do not save the montage before retrying import.') from error
        finally:
            if os.path.exists(temporary):
                os.remove(temporary)
        self.count('generated-motion montages retimed')
        if edits is not None:
            self.record_recipe_montage_source(package, setup)
        log(f'  {montage.get_name()}: authored timeline {length:g}s; ' +
            ('explicit recipe notify positions applied' if edits is not None
             else 'native event/section clip proportions retained'))
        return True

    def recipe_montage_state(self, setup):
        root = self.manifest['game_root']
        content = os.path.dirname(setup.mod_file(root + '/ArsenalTimingState', root.strip('/')))
        path = os.path.join(os.path.dirname(content), 'Arsenal', 'recipe_timing.json')
        if not os.path.exists(path):
            return path, {}
        with open(path, encoding='utf-8') as handle:
            state = json.load(handle)
        if not isinstance(state, dict):
            raise RuntimeError('Invalid recipe montage repeat-import state; do not overwrite edited montages.')
        return path, state

    def preflight_recipe_montages(self):
        entries = validate_recipe_montages(self.manifest)
        if not entries:
            return
        setup = self.setup_module()
        patcher = setup.load_patcher()
        dirty = {str(package.get_name()) for package in
                 unreal.EditorLoadingAndSavingUtils.get_dirty_content_packages()}
        for package, entry in entries.items():
            if package in dirty:
                raise RuntimeError(f'{package}: save pending ZoneKit edits and reload its events before importing.')
            source = base64.b64decode(entry['source_data'], validate=True)
            timing = patcher.MontageTiming(source)
            if timing.reference_paths() != [entry['sequence']]:
                raise RuntimeError(f'Captured recipe montage references differ: {package}')
            timing.retime([entry['length']], event_positions=entry['events'],
                          source_package_digest=entry['source_package_digest'])
            path = setup.mod_file(package, self.manifest['game_root'].strip('/'))
            with open(path, 'rb') as handle:
                self.check_recipe_montage_source(package, handle.read(), entry, setup)
        edited_sequences = {entry['sequence'] for entry in entries.values()}
        for package in self.mod_assets(entire_mount=True)['montage'].values():
            path = setup.mod_file(socket_mod_path(package, self.manifest['game_root']),
                                  self.manifest['game_root'].strip('/'))
            with open(path, 'rb') as handle:
                header = patcher.Package(handle.read())
            if package not in entries and any(sequence in edited_sequences
                                               for sequence, _names in header.referenced_packages()):
                raise RuntimeError(f'{package}: this montage also uses a custom-timed sequence. '
                                   'Load and review its events in the recipe timeline before importing.')

    def check_recipe_montage_source(self, package, current, entry, setup):
        digest = hashlib.sha256(current).hexdigest()
        if digest == entry['source_package_digest']:
            return
        _path, state = self.recipe_montage_state(setup)
        previous = state.get(package)
        if (not isinstance(previous, dict) or previous.get('source') != entry['source_package_digest']
                or previous.get('saved') != digest):
            raise RuntimeError(f'{package}: montage changed outside this recipe import. '
                               'Save your ZoneKit edits and reload its events in Blender before exporting again.')

    def record_recipe_montage_source(self, package, setup=None):
        entry = validate_recipe_montages(self.manifest).get(package)
        if entry is None:
            return
        setup = setup or self.setup_module()
        path, state = self.recipe_montage_state(setup)
        asset = setup.mod_file(package, self.manifest['game_root'].strip('/'))
        with open(asset, 'rb') as handle:
            saved = hashlib.sha256(handle.read()).hexdigest()
        state[package] = {'source': entry['source_package_digest'], 'saved': saved}
        os.makedirs(os.path.dirname(path), exist_ok=True)
        temporary = path + '.' + uuid.uuid4().hex + '.tmp'
        try:
            with open(temporary, 'x', encoding='utf-8') as handle:
                json.dump(state, handle, indent=2, sort_keys=True)
                handle.write('\n')
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.remove(temporary)

    def repoint_montage(self, montage, assets, report):
        try:
            tracks = list(montage.get_editor_property('slot_anim_tracks'))
        except Exception:
            self.report_manual_montage(montage, assets, report)
            return False
        changed = False
        ratio = None
        for track_index, track in enumerate(tracks):
            anim_track = track.get_editor_property('anim_track')
            segments = list(anim_track.get_editor_property('anim_segments'))
            for segment_index, segment in enumerate(segments):
                old = segment.get_editor_property('anim_reference')
                new = self.replace_reference(old, 'sequence', assets, report)
                if new is None:
                    continue
                new_length = self.sequence_length(new)
                start = float(segment.get_editor_property('anim_start_time'))
                old_length = float(segment.get_editor_property('anim_end_time')) - start
                segment.set_editor_property('anim_reference', new)
                if new_length and self.package_of(new) not in validate_retimed_sequences(self.manifest):
                    segment.set_editor_property('anim_end_time', new_length)
                    if segment_index == 0 and track_index == 0 and old_length > 0:
                        ratio = (new_length - start) / old_length
                segments[segment_index] = segment
                report['lines'].append(f'{montage.get_name()}: {old.get_name()} -> {new.get_name()}')
                changed = True
            anim_track.set_editor_property('anim_segments', segments)
            track.set_editor_property('anim_track', anim_track)
            tracks[track_index] = track
        if not changed:
            return False
        montage.set_editor_property('slot_anim_tracks', tracks)
        if ratio and abs(ratio - 1) > 0.001:
            try:
                montage.set_editor_property(
                    'sequence_length', float(montage.get_editor_property('sequence_length')) * ratio)
            except Exception:
                report['timing_skipped'] = True
            for name in ('composite_sections', 'notifies'):
                try:
                    self.scale_timing(list(montage.get_editor_property(name)), ratio, report)
                except Exception:
                    report['timing_skipped'] = True
        skeleton = self.montage_skeleton(montage)
        if skeleton is not None:
            try:
                montage.set_editor_property('skeleton', skeleton)
            except Exception:
                report['skeleton_skipped'] = True
        self.library.save_loaded_asset(montage)
        return True

    def report_manual_montage(self, montage, assets, report):
        """Montage slot data is not exposed to Python: say what the montage plays and what it should play."""
        try:
            current = montage.get_first_anim_reference()
        except Exception:
            current = None
        if current is None:
            return
        package = self.package_of(current)
        if package.lower().startswith(self.manifest['game_root'].rstrip('/').lower() + '/'):
            return
        new = self.replace_reference(current, 'sequence', assets, report)
        report['inaccessible'].append(
            f'{montage.get_name()}: plays {current.get_name()}'
            + (f', should play {new.get_name()}' if new is not None else ', no matching new animation'))

    def sync_attachment_notifies(self, montage, report):
        """Remap the donor item spawned/attached by montage notifies, not just collection keys."""
        magazines = self.manifest.get('magazines') or []
        attachments = self.manifest.get('attachments') or []
        if not magazines and not attachments:
            return False
        mount = self.manifest['game_root'].rstrip('/')
        if not re.fullmatch(r'/[A-Za-z0-9_]+', mount) or mount.lower() in ('/game', '/engine') or not (
                self.package_of(montage).lower().startswith(mount.lower() + '/')):
            raise RuntimeError('Attachment notifies must belong to a mod-owned montage.')
        name = montage.get_name()
        changes = []
        try:
            for event in unreal.AnimationLibrary.get_animation_notify_events(montage):
                notify = event.get_editor_property('notify')
                if notify is None or notify.get_class().get_name() != 'AnimNotify_AttachItem':
                    continue
                if self.package_of(notify) != self.package_of(montage):
                    raise RuntimeError('Attachment notify is not owned by this montage.')
                old = notify.get_editor_property('binded_attach_sid')
                sid = str(old)
                new = (new_magazine_sid(sid, magazines) if MAGAZINE_SID.fullmatch(sid)
                       else new_attachment_sid(sid, attachments))
                if new and new != sid:
                    changes.append((notify, old, type(old)(new)))
        except Exception as error:
            warn(f'{name}: cannot plan attachment notify SIDs ({error}); set BindedAttachSid by hand.')
            return False
        if not changes:
            return False
        try:
            for notify, old, new in changes:
                notify.set_editor_property('binded_attach_sid', new)
            if any(str(notify.get_editor_property('binded_attach_sid')) != str(new)
                   for notify, old, new in changes):
                raise RuntimeError('attachment notify SIDs did not read back correctly')
            if not self.library.save_loaded_asset(montage):
                raise RuntimeError('could not save attachment notify SIDs')
        except Exception as error:
            for notify, old, new in changes:
                notify.set_editor_property('binded_attach_sid', old)
            warn(f'{name}: attachment notify changes were restored ({error}); set BindedAttachSid by hand.')
            return False
        for notify, old, new in changes:
            report['lines'].append(f'{name}: notify BindedAttachSid {old} -> {new}')
        return True

    def montage_skeleton(self, montage):
        key = 'weapon_skeleton' if '/weapons/' in self.package_of(montage).lower() else 'player_skeleton'
        try:
            return self.skeleton(self.manifest[key])
        except RuntimeError:
            return None

    def repoint_value(self, owner, name, assets, report, depth=0):
        """Walk a property tree, swapping template montage/sequence references for the mod's. True if changed."""
        try:
            value = owner.get_editor_property(name)
        except Exception:
            return False
        if type(value).__name__ in ('Name', 'str'):
            new_text = swap_magazine_sids(str(value), self.manifest.get('magazines'), report['lines'], name)
            if new_text != str(value):
                owner.set_editor_property(name, new_text)
                return True
            return False
        if type(value).__name__ in ('SoftObjectPath', 'SoftObjectPtr', 'SoftObjectReference'):
            path = str(value).split("'")[-2] if "'" in str(value) else str(value)
            target = self.library.load_asset(path.split('.')[0]) if path.startswith('/') else None
            if isinstance(target, (unreal.AnimMontage, unreal.AnimSequence)):
                kind = 'montage' if isinstance(target, unreal.AnimMontage) else 'sequence'
                new = self.replace_reference(target, kind, assets, report)
                if new is not None:
                    owner.set_editor_property(name, new)
                    report['lines'].append(f'collection {name}: {target.get_name()} -> {new.get_name()}')
                    return True
            return False
        if isinstance(value, unreal.AnimMontage) or isinstance(value, unreal.AnimSequence):
            kind = 'montage' if isinstance(value, unreal.AnimMontage) else 'sequence'
            new = self.replace_reference(value, kind, assets, report)
            if new is None:
                return False
            owner.set_editor_property(name, new)
            report['lines'].append(f'collection {name}: {value.get_name()} -> {new.get_name()}')
            return True
        if depth > 6:
            return False
        changed = False
        struct_base = getattr(unreal, 'StructBase', None)
        if isinstance(value, (list, tuple)) or type(value).__name__ == 'Array':
            items = list(value)
            for index, item in enumerate(items):
                if type(item).__name__ in ('Name', 'str'):
                    swapped = swap_magazine_sids(str(item), self.manifest.get('magazines'), report['lines'], name)
                    if swapped != str(item):
                        items[index] = swapped
                        changed = True
                elif struct_base is not None and isinstance(item, struct_base):
                    if self.repoint_struct(item, assets, report, depth + 1):
                        items[index] = item
                        changed = True
            if changed:
                owner.set_editor_property(name, items)
        elif struct_base is not None and isinstance(value, struct_base):
            if self.repoint_struct(value, assets, report, depth + 1):
                owner.set_editor_property(name, value)
                changed = True
        return changed

    def repoint_struct(self, struct, assets, report, depth):
        changed = False
        for name in dir(struct):
            if not name.startswith('_'):
                changed = self.repoint_value(struct, name, assets, report, depth) or changed
        return changed

    def repoint_text(self, text, assets, report, label):
        """Swap every template montage/sequence path in exported struct text for the mod's replacement."""
        def swap(match):
            package, name = match.group(1), match.group(2)
            if name.lower().startswith(('curve', 'animcollection')):
                return match.group(0)
            kind = 'montage' if name.lower().startswith('mg_') else 'sequence'
            mount = self.manifest['game_root'].rstrip('/')
            new = find_replacement(package, self.manifest['weapon'], mount, assets[kind])
            if new is None:
                parts = package.strip('/').split('/')
                if any(len(f) > 2 and f.lower() != 'common' and f'_{f.lower()}_' in name.lower() for f in parts[1:-1]):
                    report['unmatched'].append(package)
                return match.group(0)
            new_name = new.rsplit('/', 1)[-1]
            report['lines'].append(f'collection {label}: {name.split(".")[0]} -> {new_name}')
            return f'{new}.{new_name}'
        text = re.sub(r"(/Game/[A-Za-z0-9_\-/]+)\.([A-Za-z0-9_\-]+)", swap, text)
        return swap_magazine_sids(text, self.manifest.get('magazines'), report['lines'], label)

    def swap_magazines(self, value, report, label, depth=0):
        """Recursively replace template magazine SIDs in names, arrays, maps (keys too) and structs.

        Returns (value, changed)."""
        magazines = self.manifest.get('magazines')
        if not magazines or depth > 8:
            return value, False
        kind = type(value).__name__
        if kind in ('Name', 'str', 'Text'):
            old = str(value)
            new = swap_magazine_sids(old, magazines, report['lines'], label)
            if new == old:
                return value, False
            return (unreal.Name(new) if kind == 'Name' else new), True
        if isinstance(value, dict) or kind == 'Map':
            result, changed = {}, False
            for key, item in value.items():
                new_key, key_changed = self.swap_magazines(key, report, label, depth + 1)
                new_item, item_changed = self.swap_magazines(item, report, label, depth + 1)
                result[new_key] = new_item
                changed = changed or key_changed or item_changed
            return (result if changed else value), changed
        if isinstance(value, (list, tuple)) or kind == 'Array':
            items, changed = [], False
            for item in value:
                new_item, item_changed = self.swap_magazines(item, report, label, depth + 1)
                items.append(new_item)
                changed = changed or item_changed
            return (items if changed else value), changed
        struct_base = getattr(unreal, 'StructBase', None)
        if struct_base is not None and isinstance(value, struct_base):
            changed = False
            for name in dir(value):
                if name.startswith('_'):
                    continue
                try:
                    inner = value.get_editor_property(name)
                except Exception:
                    continue
                new_inner, inner_changed = self.swap_magazines(inner, report, f'{label}.{name}', depth + 1)
                if inner_changed:
                    value.set_editor_property(name, new_inner)
                    changed = True
            return value, changed
        return value, False

    def repoint_collection(self, collection, assets, report):
        changed = False
        for name in dir(collection):
            if name.startswith('_') or name in ('cast', 'static_class', 'get_class', 'internal_animations'):
                continue
            try:
                value = collection.get_editor_property(name)
            except Exception:
                continue
            try:
                value, swapped = self.swap_magazines(value, report, name)
                if swapped:
                    collection.set_editor_property(name, value)
                    changed = True
                    value = collection.get_editor_property(name)
            except Exception as error:
                warn(f'Could not replace magazine SIDs in {name} of the anim collection ({error}).')
            if hasattr(value, 'export_text') and hasattr(value, 'import_text'):
                try:
                    text = value.export_text()
                    new_text = self.repoint_text(text, assets, report, name)
                    if new_text != text:
                        value.import_text(new_text)
                        collection.set_editor_property(name, value)
                        changed = True
                except Exception as error:
                    warn(f'Could not edit {name} of the anim collection as text ({error}); trying property by property.')
                    changed = self.repoint_value(collection, name, assets, report) or changed
            else:
                changed = self.repoint_value(collection, name, assets, report) or changed
        if changed:
            self.library.save_loaded_asset(collection)
        return changed

    def sync_collection_sids(self, collection, report):
        """Replace donor SID keys, preserving values and existing configured entries."""
        magazines = self.manifest.get('magazines') or []
        attachments = self.manifest.get('attachments') or []
        permanent = {item['sid'] for item in attachments if item.get('permanent')}
        if not magazines and not attachments:
            return False
        name = collection.get_name()
        try:
            original = collection.get_editor_property('internal_animations').copy()
            internal = original.copy()
        except Exception as error:
            if permanent:
                raise RuntimeError(f'{name}: cannot read structural attachment bindings.') from error
            warn(f'{name}: cannot read internal_animations ({error}); add magazine/attachment SIDs by hand.')
            return False
        replaced = {}
        added = {}
        updated = {}
        alias_lines = []
        created = []
        for field in COLLECTION_SID_MAPS:
            try:
                entries = dict(internal.get_editor_property(field))
                keys = list(entries.keys())
            except Exception as error:
                if permanent and field == 'attaching_by_sid':
                    raise RuntimeError(f'{name}: cannot read structural attachment bindings.') from error
                warn(f'{name}: cannot read {field} ({error}); add magazine/attachment SIDs by hand.')
                continue
            try:
                plan = planned_collection_sids(
                    keys, magazines, attachments if field == 'attaching_by_sid' else None)
            except ValueError as error:
                self.delete_created(created)
                if permanent:
                    raise RuntimeError(f'{name}: cannot plan structural attachment bindings ({error}).') from error
                warn(f'{name}: cannot replace {field} SIDs ({error}); set them by hand.')
                return False
            aliases = planned_attachment_aliases(keys, attachments, plan) if field == 'attaching_by_sid' else {}
            missing = set()
            empty = set()
            if field == 'attaching_by_sid':
                present = {str(key) for key in keys} | set(plan.values()) | set(aliases)
                missing = permanent - present
                for key in keys:
                    if str(key) in permanent and not self.structural_attach_complete(entries[key]):
                        empty.add(str(key))
                for item in attachments:
                    if (item.get('kind') == 'silencer' and item.get('sid') not in present
                            and item.get('sid') not in permanent):
                        warn(f'{name}: the template has no silencer attach animation to copy for {item["sid"]}; '
                             'attaching it from the quick menu will not animate.')
            if not plan and not aliases and not missing and not empty:
                continue
            by_name = {str(key): key for key in keys}
            copies = {}
            generated = set()
            for sid, source in aliases.items():
                pending = []
                try:
                    copies[sid] = self.alias_attach_entry(entries[by_name[source]], source, sid, pending)
                except Exception as error:
                    self.delete_created(pending)
                    if sid in permanent:
                        self.delete_created(created)
                        raise RuntimeError(
                            f'{name}: cannot copy structural install animations for {sid} ({error}).') from error
                    warn(f'{name}: cannot copy the {source} attach animations for {sid} ({error}); '
                         f'add an AttachingBySID entry for {sid} by hand.')
                created.extend(pending)
            try:
                for source, sid in plan.items():
                    key = by_name[source]
                    target = type(key)(sid)
                    if target not in entries:
                        entries[target] = entries[key]
                    del entries[key]
                for sid, value in copies.items():
                    entries[type(by_name[aliases[sid]])(sid)] = value
                if field == 'attaching_by_sid':
                    install = None
                    # Native maps expose string keys; Name keys can duplicate the same logical SID.
                    key_type = type(keys[0]) if keys else unreal.Name
                    for sid in sorted(permanent):
                        key = key_type(sid)
                        if key in entries and self.structural_attach_complete(entries[key]):
                            continue
                        if install is None:
                            install = self.structural_attach_entry(collection, created)
                        value = install.copy()
                        entries[key] = value
                        generated.add(sid)
                        if sid in present - set(aliases):
                            updated.setdefault(field, {})[sid] = export_value_text(value)
                        else:
                            copies[sid] = value
                internal.set_editor_property(field, entries)
            except Exception as error:
                self.delete_created(created)
                if permanent and field == 'attaching_by_sid':
                    raise RuntimeError(f'{name}: cannot register structural attachment bindings ({error}).') from error
                warn(f'{name}: cannot replace {field} SID keys ({error}); changes were not applied.')
                return False
            if plan:
                replaced[field] = plan
            if copies:
                added[field] = {sid: export_value_text(value) for sid, value in copies.items()}
                alias_lines.extend(
                    f'collection {field}: {sid} registered with structural install animations'
                    if sid in generated else f'collection {field}: {sid} copied from {aliases[sid]}'
                    for sid in copies)
            for sid in updated.get(field, {}):
                alias_lines.append(f'collection {field}: {sid} empty structural install entry repaired')
        if not replaced and not added and not updated:
            return False
        try:
            collection.modify()
            collection.set_editor_property('internal_animations', internal)
            if not self.collection_sids_match(collection, original, replaced, added, updated):
                raise RuntimeError('magazine/attachment SID entries did not read back correctly')
            if not self.library.save_loaded_asset(collection):
                raise RuntimeError('could not save the replaced magazine/attachment SID entries')
        except Exception as error:
            collection.set_editor_property('internal_animations', original)
            self.delete_created(created)
            if permanent:
                raise RuntimeError(f'{name}: structural attachment bindings were restored ({error}).') from error
            warn(f'{name}: magazine/attachment SID changes were restored ({error}); set them by hand.')
            return False
        for field, plan in replaced.items():
            for source, sid in plan.items():
                report['lines'].append(f'collection {field}: {source} -> {sid} (replaced)')
        report['lines'].extend(alias_lines)
        return True

    @staticmethod
    def structural_attach_complete(value):
        attach = value.get_editor_property('attach_animation')
        clips = [attach.get_editor_property(role) is not None for role in ('character', 'weapon')]
        if any(clips) and not all(clips):
            raise RuntimeError('Structural install animations need both character and weapon clips.')
        return all(clips)

    def structural_attach_entry(self, collection, created):
        """Use a mod-owned raise pair to finish installing parts that have no native attach donor."""
        package = self.package_of(collection)
        mount = self.manifest['game_root'].rstrip('/')
        if not re.fullmatch(r'/[A-Za-z0-9_]+', mount) or mount.lower() in ('/game', '/engine') or not (
                package.lower().startswith(mount.lower() + '/')):
            raise RuntimeError('Structural install animations require a mod-owned collection.')
        equip = collection.get_editor_property('weapon_animations').get_editor_property('equip_weapon').copy()
        if any(equip.get_editor_property(role) is None for role in ('character', 'weapon')):
            raise RuntimeError(f'{package}: the weapon has no complete EquipWeapon animation pair.')
        action = type(unreal.get_default_object(unreal.AnimNotify_AttachItem).get_editor_property(
            'attach_action')).FINISH_REQUESTED_INSTALL_ATTACH
        for role in ATTACH_ANIMATION_ROLES:
            source = equip.get_editor_property(role)
            if source is None:
                continue
            target = package + '_ArsenalInstall_' + role
            new = not self.library.does_asset_exist(target)
            montage = (self.library.duplicate_asset(self.package_of(source), target) if new
                       else self.library.load_asset(target))
            if montage is None or self.package_of(montage) != target:
                raise RuntimeError(f'Cannot create structural install montage: {target}')
            if new:
                created.append(target)
                if role != 'weapon':
                    if float(montage.get_editor_property('sequence_length')) <= 0.03:
                        raise RuntimeError(f'{target}: equip clip is too short for the install notify.')
                    track = 'ArsenalInstall'
                    unreal.AnimationLibrary.add_animation_notify_track(montage, track)
                    notify = unreal.AnimationLibrary.add_animation_notify_event(
                        montage, track, 0.03, unreal.AnimNotify_AttachItem)
                    if notify is None or self.package_of(notify) != target:
                        raise RuntimeError(f'{target}: could not create an owned install notify.')
                    notify.set_editor_property('attach_action', action)
                if not self.library.save_loaded_asset(montage):
                    raise RuntimeError(f'Could not save structural install montage: {target}')
            if role != 'weapon':
                events = unreal.AnimationLibrary.get_animation_notify_events(montage)
                finish = [event for event in events
                          if (notify := event.get_editor_property('notify')) is not None
                          and notify.get_class().get_name() == 'AnimNotify_AttachItem'
                          and notify.get_editor_property('attach_action') == action]
                if (len(finish) != 1 or self.package_of(finish[0].get_editor_property('notify')) != target
                        or abs(unreal.AnimationLibrary.get_anim_notify_event_trigger_time(finish[0]) - 0.03) > 1e-5):
                    raise RuntimeError(f'{target}: expected one owned FinishRequestedInstallAttach at 0.03 s.')
            equip.set_editor_property(role, montage)
        value = unreal.AttachDetachAnimations()
        value.set_editor_property('attach_animation', equip)
        return value

    def alias_attach_entry(self, value, source, sid, created):
        """Copy a donor AttachDetachAnimations value, pointing montages that spawn the donor at copies."""
        value = value.copy()
        copies = {}
        for slot in ATTACH_ANIMATION_SLOTS:
            animation = value.get_editor_property(slot).copy()
            changed = False
            for role in ATTACH_ANIMATION_ROLES:
                montage = animation.get_editor_property(role)
                if montage is None:
                    continue
                package = self.package_of(montage)
                if package not in copies:
                    copies[package] = self.alias_attach_montage(montage, source, sid, created)
                if self.package_of(copies[package]) != package:
                    animation.set_editor_property(role, copies[package])
                    changed = True
            if changed:
                value.set_editor_property(slot, animation)
        return value

    def attach_notifies(self, montage, sid):
        result = []
        for event in unreal.AnimationLibrary.get_animation_notify_events(montage):
            notify = event.get_editor_property('notify')
            if (notify is not None and notify.get_class().get_name() == 'AnimNotify_AttachItem'
                    and str(notify.get_editor_property('binded_attach_sid')) == sid):
                if self.package_of(notify) != self.package_of(montage):
                    raise RuntimeError('Attachment notify is not owned by its montage.')
                result.append(notify)
        return result

    def alias_attach_montage(self, montage, source, sid, created):
        """The montage itself, or a mod-owned copy whose AttachItem notifies spawn sid instead of source."""
        if not self.attach_notifies(montage, source):
            return montage
        package = self.package_of(montage)
        mount = self.manifest['game_root'].rstrip('/')
        if not re.fullmatch(r'/[A-Za-z0-9_]+', mount) or mount.lower() in ('/game', '/engine') or not (
                package.lower().startswith(mount.lower() + '/')):
            raise RuntimeError(f'{package} is not a mod-owned montage')
        target = f'{package}_{sid}'
        if self.library.does_asset_exist(target):
            copy = self.library.load_asset(target)
        else:
            copy = self.library.duplicate_asset(package, target)
            if copy is not None:
                created.append(target)
        if copy is None or self.package_of(copy) != target:
            raise RuntimeError(f'cannot copy {package}')
        for notify in self.attach_notifies(copy, source):
            old = notify.get_editor_property('binded_attach_sid')
            notify.set_editor_property('binded_attach_sid', type(old)(sid))
        if self.attach_notifies(copy, source) or not self.attach_notifies(copy, sid):
            raise RuntimeError(f'{target} notifies did not read back as {sid}')
        if not self.library.save_loaded_asset(copy):
            raise RuntimeError(f'could not save {target}')
        return copy

    def delete_created(self, created):
        while created:
            path = created.pop()
            if not self.library.delete_asset(path):
                warn(f'Could not delete {path}; delete it by hand.')

    @staticmethod
    def collection_sids_match(collection, original, replaced, added=None, updated=None):
        """Check exact replacements, additions and explicitly repaired legacy values."""
        internal = collection.get_editor_property('internal_animations')
        for field in COLLECTION_SID_MAPS:
            try:
                old_map = original.get_editor_property(field)
            except Exception:
                if field in replaced or field in (added or {}):
                    return False
                continue
            before = {str(key): export_value_text(value) for key, value in old_map.items()}
            after = {str(key): export_value_text(value) for key, value in internal.get_editor_property(field).items()}
            expected = dict(before)
            for source, sid in replaced.get(field, {}).items():
                value = expected.pop(source)
                expected.setdefault(sid, value)
            for sid, value in (added or {}).get(field, {}).items():
                if sid in expected:
                    return False
                expected[sid] = value
            for sid, value in (updated or {}).get(field, {}).items():
                if sid not in expected:
                    return False
                expected[sid] = value
            if after != expected:
                return False
        return True

    def initialize_grip_reload_curve(self, montage, side, role):
        package = socket_mod_path(self.package_of(montage), self.manifest['game_root'])
        animation = unreal.AnimationLibrary
        curve = 'left_hand_curve'
        curve_type = unreal.RawCurveTrackTypes.RCT_FLOAT

        def names():
            return {str(name).casefold() for name in animation.get_animation_curve_names(montage, curve_type)}

        if curve in names():
            return False
        length = montage.get_play_length()
        if not math.isfinite(length) or length <= 0:
            raise RuntimeError(f'Cannot initialize a grip reload curve on an empty montage: {package}')
        reference_length, reference_times, values = GRIP_RELOAD_REFERENCE[side][role]
        times = [time * length / reference_length for time in reference_times]
        try:
            animation.add_curve(montage, curve, curve_type)
            if curve not in names():
                raise RuntimeError('curve was not created')
            animation.add_float_curve_keys(montage, curve, times, list(values))
            actual_times, actual_values = animation.get_float_keys(montage, curve)
            if (len(actual_times) != len(times) or len(actual_values) != len(values)
                    or any(not math.isclose(a, b, rel_tol=0, abs_tol=0.0001)
                           for a, b in zip(list(actual_times) + list(actual_values), times + list(values)))):
                raise RuntimeError('curve keys did not read back')
            if not self.library.save_loaded_asset(montage, False):
                raise RuntimeError('could not save the curve')
        except Exception as error:
            try:
                if curve in names():
                    animation.remove_curve(montage, curve, False)
                if curve in names():
                    raise RuntimeError('could not restore the original montage')
            except Exception as restore_error:
                raise RuntimeError(f'{package}: failed to restore grip curve after {error}: {restore_error}') from error
            raise RuntimeError(f'{package}: could not initialize grip reload curve: {error}') from error
        self.count('grip reload curves initialized')
        log(f'  {package}: initialized {curve}; adjust its linear keys in ZoneKit for this reload')
        return True

    def update_montages(self):
        """After the animations are imported, point the weapon's montages and anim collection at them."""
        weapon = self.manifest['weapon'].lower()
        assets = self.mod_assets()
        report = {'lines': [], 'unmatched': [], 'inaccessible': []}

        def ours(package):
            return '/' + weapon + '/' in package.lower() or f'/{weapon}_' in package.lower() or f'_{weapon}_' in package.lower()

        grip = validate_grip_pose(self.manifest) is not None
        grip_roles = set()
        unchecked_grip_montages = []
        updated = 0
        collections_seen = 0
        recipe_montages = validate_recipe_montages(self.manifest)
        assets['montage'].update({package.lower(): package for package in recipe_montages})
        checked_recipes = set()
        for package in sorted(assets['montage'].values()):
            if not ours(package) and package not in recipe_montages:
                continue
            montage = self.library.load_asset(package)
            if montage is None:
                if package in recipe_montages:
                    raise RuntimeError(f'Cannot load recipe montage: {package}')
                if grip and grip_montage_role(package, weapon):
                    raise RuntimeError(f'Cannot load grip-related montage: {package}')
                continue
            changed = self.retime_recipe_montage(montage)
            if changed:
                montage = self.library.load_asset(package)
                if montage is None:
                    raise RuntimeError(f'Cannot reload retimed montage: {package}')
            changed = self.repoint_montage(montage, assets, report) or changed
            role = grip_montage_role(package, weapon) if grip else None
            if role:
                if self.package_of(montage).casefold() != package.casefold():
                    raise RuntimeError(f'Grip montage resolves to a different asset: {package}')
                grip_roles.add(role)
                side, kind = role
                if kind != 'equip':
                    changed = self.initialize_grip_reload_curve(montage, side, kind) or changed
            elif grip and 'reload' in package.rsplit('/', 1)[-1].lower():
                unchecked_grip_montages.append(package)
            if self.sync_attachment_notifies(montage, report) or changed:
                updated += 1
            self.record_recipe_montage_source(package)
            if package in recipe_montages:
                checked_recipes.add(package)
        if set(recipe_montages) - checked_recipes:
            raise RuntimeError('Recipe montage assets were not found: ' +
                               ', '.join(sorted(set(recipe_montages) - checked_recipes)))
        for package in sorted(assets['collection'].values()):
            if not ours(package):
                continue
            collection = self.library.load_asset(package)
            if collection is None:
                continue
            collections_seen += 1
            changed = self.repoint_collection(collection, assets, report)
            if self.sync_collection_sids(collection, report) or changed:
                updated += 1
        for line in report['lines']:
            log('  ' + line)
        if not collections_seen and any(item.get('permanent') for item in self.manifest.get('attachments', [])):
            raise RuntimeError('No weapon anim collection was found for structural attachments. '
                               'Regenerate with Export All and check the mod-owned weapon setup.')
        if self.manifest.get('magazines') and not collections_seen:
            warn('No weapon anim collection was found; regenerate the import script with Export All '
                 f'({", ".join(m["sid"] for m in self.manifest["magazines"])}).')
        if report['inaccessible']:
            warn('Montage slot data cannot be edited from this editor\'s Python, so these montages still '
                 'play template animations. Rename the template assets with the Arsenal ZoneKit setup script '
                 '(Set Up panel) so the montages reference your weapon\'s animations. These montages need it:')
            for line in report['inaccessible']:
                warn('  ' + line)
        for package in sorted(set(report['unmatched'])):
            warn(f'No animation for {package.rsplit("/", 1)[-1]} was imported; the template animation is used.')
        if report.get('timing_skipped'):
            warn('Some montage notify/section timings could not be rescaled; check montages whose length changed.')
        if report.get('skeleton_skipped'):
            warn('Could not change the skeleton of some montages; set it by hand if they report a mismatch.')
        if grip and ('player', 'equip') not in grip_roles:
            warn('No recognizable player equip montage was found for grip unlock; check the notify manually.')
        elif grip:
            warn('Check the player equip montage has an Unlock Left Hand Idle notify with Is Unlocked checked; '
                 'Arsenal does not create that notify automatically.')
        if grip:
            for side in ('player', 'weapon'):
                if not any(found_side == side and role != 'equip' for found_side, role in grip_roles):
                    warn(f'No recognizable {side} reload montages were found for grip curves; check them manually.')
        if unchecked_grip_montages:
            warn('These reload montages have no verified Viper timing mapping; check their grip curves manually:')
            for package in unchecked_grip_montages:
                warn('  ' + package)
        self.counts['montages/collections updated'] = updated
        self.create_inspect_montages()

    def create_inspect_montages(self):
        payload = validate_inspect(self.manifest)
        if payload is None:
            return
        setup = self.setup_module()
        patcher = setup.load_patcher()
        mod = self.manifest['game_root'].strip('/')
        tag = 'Arsenal.InspectSequence'
        prepared = []
        for kind, entry in payload.items():
            sequence = self.library.load_asset(entry['sequence'])
            if not isinstance(sequence, unreal.AnimSequence) or sequence.get_play_length() <= 0:
                raise RuntimeError(f'Cannot load a non-empty inspect sequence: {entry["sequence"]}')
            skeleton = sequence.get_editor_property('skeleton')
            if skeleton is None:
                raise RuntimeError(f'Inspect sequence has no skeleton: {entry["sequence"]}')
            exists = self.library.does_asset_exist(entry['montage'])
            existing = self.library.load_asset(entry['montage']) if exists else None
            if exists and not isinstance(existing, unreal.AnimMontage):
                raise RuntimeError(f'Cannot load the existing inspect montage: {entry["montage"]}')
            if (existing is not None
                    and self.library.get_metadata_tag(existing, tag).casefold() != entry['sequence'].casefold()):
                raise RuntimeError(f'Inspect montage already exists and is not Arsenal-generated: {entry["montage"]}. '
                                   'Move your authored montage before importing.')
            prepared.append((kind, entry, sequence, skeleton, existing))
        for kind, entry, sequence, _skeleton, _existing in prepared:
            self.configure_inspect_playback(sequence, entry, kind=kind)
        for kind, entry, sequence, skeleton, existing in prepared:
            target = entry['montage']
            name = target.rsplit('/', 1)[1]
            folder = f'/{mod}/Arsenal/InspectStaging/{uuid.uuid4().hex}'
            staging = folder + '/' + name
            factory = unreal.AnimMontageFactory()
            factory.set_editor_property('source_animation', sequence)
            factory.set_editor_property('target_skeleton', skeleton)
            montage = self.tools.create_asset(name, folder, unreal.AnimMontage, factory)
            if montage is None:
                raise RuntimeError(f'Could not create inspect montage: {target}')
            try:
                self.check_inspect_montage(montage, sequence, 'DefaultSlot')
                self.library.set_metadata_tag(montage, tag, entry['sequence'])
                if not self.library.save_loaded_asset(montage, False):
                    raise RuntimeError(f'Could not save inspect montage staging asset: {staging}')
                with open(setup.mod_file(staging, mod), 'rb') as handle:
                    original = handle.read()
                mapping = {staging: target}
                slot = 'MainActionSlot' if kind == 'player' else 'DefaultSlot'
                if kind == 'player':
                    mapping['DefaultSlot'] = slot
                data, _changed = patcher.Package(original).rename(mapping)
                package = patcher.verify(original, data, mapping)
                if staging in package.names or slot not in package.names:
                    raise RuntimeError(f'Could not prepare the inspect montage package or playback slot: {target}')
                if existing is not None and not self.library.save_loaded_asset(existing, False):
                    raise RuntimeError(f'Could not release inspect montage for replacement: {target}')
                path = setup.mod_file(target, mod)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                temporary = path + '.' + uuid.uuid4().hex + '.tmp'
                try:
                    with open(temporary, 'xb') as handle:
                        handle.write(data)
                    os.replace(temporary, path)
                finally:
                    if os.path.exists(temporary):
                        os.remove(temporary)
                if existing is not None:
                    if not setup.reload_packages([existing]):
                        raise RuntimeError(f'Could not reload inspect montage: {target}. '
                                           'Reopen ZoneKit without saving that montage.')
                registry = unreal.AssetRegistryHelpers.get_asset_registry()
                registry.scan_files_synchronous([path], force_rescan=True)
                result = self.library.load_asset(target)
                if not isinstance(result, unreal.AnimMontage):
                    raise RuntimeError(f'Could not load generated inspect montage: {target}')
                self.check_inspect_montage(result, sequence, slot)
                log(f'Inspect {kind}: {target}')
                self.count('inspect montages')
            finally:
                if not self.library.delete_asset(staging):
                    raise RuntimeError(f'Could not remove inspect staging asset: {staging}. '
                                       'Remove it before packaging.')

    def sync_weapon_root_motion(self, sequence, reference, path, label):
        settings = {key: reference.get_editor_property(key) for key in (
            'force_root_lock', 'root_motion_root_lock', 'enable_root_motion')}
        if all(sequence.get_editor_property(key) == value for key, value in settings.items()):
            return
        sequence.set_editor_properties(settings)
        mismatched = [key for key, value in settings.items()
                      if sequence.get_editor_property(key) != value]
        if mismatched:
            raise RuntimeError(f'Could not configure {label.lower()} weapon root motion: ' + ', '.join(mismatched))
        if not self.library.save_loaded_asset(sequence, False):
            raise RuntimeError(f'Could not save {label.lower()} weapon root motion: {path}')
        log(f'{label} weapon root motion matches idle: {path}')

    def configure_inspect_playback(self, sequence, entry, *, kind='player'):
        root = entry['montage'].rsplit('/Unique/', 1)[0]
        weapon = self.manifest['weapon']
        stem = f'fp_{weapon}' if kind == 'player' else f'{weapon}_fp'
        reference_path = root + f'/Idle/AS_{stem}_idle'
        reference = self.library.load_asset(reference_path)
        if not isinstance(reference, unreal.AnimSequence) or reference.get_play_length() <= 0:
            raise RuntimeError(f'Inspect needs a mod-owned {kind} idle reference: {reference_path}. '
                               'Export and import the idle animation before inspect.')
        if reference.get_editor_property('skeleton') != sequence.get_editor_property('skeleton'):
            raise RuntimeError(f'Inspect idle reference has a different skeleton: {reference_path}')
        if reference.get_editor_property('additive_anim_type') != unreal.AdditiveAnimationType.AAT_NONE:
            raise RuntimeError(f'Inspect idle reference must be a full-pose animation: {reference_path}')
        if kind == 'weapon':
            self.sync_weapon_root_motion(sequence, reference, entry['sequence'], 'Inspect')
            return
        # WeaponLayer applies MainActionSlot as a mesh-space additive overlay.
        self.restore_additive_settings(sequence, {
            'additive_anim_type': unreal.AdditiveAnimationType.AAT_ROTATION_OFFSET_MESH_SPACE,
            'ref_pose_type': unreal.AdditiveBasePoseType.ABPT_ANIM_FRAME,
            'ref_frame_index': 0,
            'ref_pose_seq': reference,
        }, batch=True)

    @staticmethod
    def check_inspect_montage(montage, sequence, slot):
        problems = []
        if montage.get_first_anim_reference() != sequence:
            problems.append(f'wrong sequence (expected {sequence.get_path_name()})')
        if montage.get_editor_property('skeleton') != sequence.get_editor_property('skeleton'):
            problems.append('wrong skeleton')
        length = montage.get_play_length()
        if abs(length - sequence.get_play_length()) > 0.0001:
            problems.append(f'length {length} (expected {sequence.get_play_length()})')
        slots = [str(name) for name in unreal.AnimationLibrary.get_montage_slot_names(montage)]
        if slots != [slot]:
            problems.append(f'slots {slots} (expected {slot})')
        if unreal.AnimationLibrary.get_animation_notify_events(montage):
            problems.append('unexpected montage notifies')
        if problems:
            raise RuntimeError(f'Inspect montage {montage.get_path_name()}: ' + '; '.join(problems))

    def text_tool_asset(self):
        """The mod's localisation text asset (created if the mod has none)."""
        mount = self.manifest['game_root'].rstrip('/')
        if not re.fullmatch(r'/[A-Za-z0-9_]+', mount) or mount.lower() in ('/game', '/engine'):
            raise RuntimeError(f'localisation requires a mod-owned content mount, not {mount!r}')
        mod = mount.strip('/')
        registry = unreal.AssetRegistryHelpers.get_asset_registry()
        found = []
        for data in registry.get_assets_by_path(mount, recursive=True):
            if str(data.asset_class_path.asset_name) == 'LocalizationModTextToolAsset':
                found.append(data)
        for data in found:
            if str(data.asset_name).lower() == f'{mod}TextToolAsset'.lower():
                return data.get_asset()
        if found:
            if len(found) != 1:
                raise RuntimeError('multiple localisation text assets found; cannot choose safely: '
                                   + ', '.join(str(data.package_name) for data in found))
            return found[0].get_asset()
        tools = unreal.AssetToolsHelpers.get_asset_tools()
        asset_class = getattr(unreal, 'LocalizationModTextToolAsset', None)
        for path in ('/Script/ModKitEditor.LocalizationModTextToolAsset',
                     '/Script/ModKit.LocalizationModTextToolAsset'):
            if asset_class is None:
                asset_class = unreal.find_object(None, path) or unreal.load_object(None, path)
        if asset_class is None:
            names = sorted(n for n in dir(unreal) if 'TextTool' in n or 'Localiz' in n)
            raise RuntimeError('the text tool class is not exposed to Python; unreal attributes matching '
                               f'TextTool/Localiz: {names}')
        asset = tools.create_asset(f'{mod}TextToolAsset', mount, asset_class, None)
        if asset is None:
            raise RuntimeError('could not create the localisation text asset')
        return asset

    @staticmethod
    def texts_property(asset):
        """Python name of the asset's array of localised texts (the exposed name is not known in advance)."""
        own = sorted(set(dir(asset)) - set(dir(unreal.Object)))
        own = [n for n in own if not n.startswith('_')]
        candidates = ['LocalizedTexts', 'localized_texts', 'localised_texts', 'texts', 'localized_text', 'entries']
        candidates += [n for n in own if 'text' in n.lower() and n not in candidates]
        for name in candidates:
            try:
                asset.get_editor_property(name)
                return name
            except Exception:
                continue
        raise RuntimeError(f'no readable text array property on the text asset; its Python attributes are: {own}')

    @staticmethod
    def localization_language(key):
        member = re.split(r'(?:E?LocalizationLanguage)(?:::|\.)', str(key))[-1]
        member = member.strip('<> ').split(':', 1)[0].strip()
        if member.isupper() or '_' in member:
            member = ''.join(word.title() for word in member.split('_'))
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9]*', member):
            raise ValueError(f'invalid localisation language: {key!r}')
        return member

    @classmethod
    def localization_snapshot(cls, texts):
        result = {}
        for item in texts:
            sid = str(item.get_editor_property('SID'))
            languages = {}
            for key, text in item.get_editor_property('LanguagesToLocalizedStrings').items():
                member = cls.localization_language(key)
                if member in languages:
                    raise ValueError(f'duplicate localisation language for {sid}: {member}')
                languages[member] = str(text)
            if not sid and all(not text.strip() or text == 'UNLOCALIZED MOD STRING'
                               for text in languages.values()):
                # ZoneKit replaces blank-row translations with this sentinel on array assignment.
                continue
            if not sid or sid in result:
                raise ValueError(f'empty or duplicate localisation SID in asset: {sid!r}')
            result[sid] = {'languages': languages, 'text': item.export_text()}
        return result

    @staticmethod
    def localization_struct_text(sid, languages):
        def escape(text):
            return (text.replace('\\', '\\\\').replace('"', '\\"').replace('\r', '\\r')
                    .replace('\n', '\\n').replace('\t', '\\t'))

        values = ','.join(f'({language},"{escape(text)}")' for language, text in languages.items())
        return f'(SID="{escape(sid)}",LanguagesToLocalizedStrings=({values}))'

    @classmethod
    def validate_localization(cls, texts, before, source):
        after = cls.localization_snapshot(texts)
        if set(after) != set(before) | set(source):
            raise RuntimeError('localisation SID set differs from the planned update')
        for sid, original in before.items():
            if sid not in source and after[sid] != original:
                raise RuntimeError(f'unrelated localisation entry changed: {sid}')
        for sid, translations in source.items():
            expected = dict(before[sid]['languages']) if sid in before else {}
            expected.update(translations)
            if after[sid]['languages'] != expected:
                raise RuntimeError(f'localisation translations differ from the planned update: {sid}')

    def import_localization(self):
        """Upsert weapon and purchasable attachment text into the mod's localisation asset."""
        entries = self.manifest.get('localization') or []
        if not entries:
            log('No weapon or attachment name or description to import.')
            return
        log('Weapon and attachment localisation entries (SID and language values for copy/paste):')
        for entry in entries:
            log(entry['SID'])
            for language, text in entry['LanguagesToLocalizedStrings'].items():
                log(f'  {language}')
                log(str(text).replace('\r', '\\r').replace('\n', '\\n'))
        try:
            source = {}
            for entry in entries:
                sid = entry['SID']
                if not isinstance(sid, str) or not re.fullmatch(r'sid_[A-Za-z0-9_]+', sid) or sid in source:
                    raise ValueError(f'invalid or duplicate localisation SID: {sid!r}')
                languages = {}
                for key, text in entry['LanguagesToLocalizedStrings'].items():
                    member = self.localization_language(key)
                    if member in languages or not isinstance(text, str) or not text.strip():
                        raise ValueError(f'invalid or duplicate translation for {sid}: {key}')
                    languages[member] = text
                if not languages:
                    raise ValueError(f'no translations supplied for {sid}')
                source[sid] = languages
            asset = self.text_tool_asset()
            prop = self.texts_property(asset)
            original = asset.get_editor_property(prop)
            before = self.localization_snapshot(original)
            current = original.copy()
            indices = {str(item.get_editor_property('SID')): index for index, item in enumerate(current)
                       if str(item.get_editor_property('SID'))}
            empty_indices = [index for index, item in enumerate(current)
                             if not str(item.get_editor_property('SID'))]
            changed = 0
            for sid, translations in source.items():
                merged = dict(before[sid]['languages']) if sid in before else {}
                merged.update(translations)
                if sid in before and merged == before[sid]['languages']:
                    continue
                if sid in before:
                    index = indices[sid]
                elif empty_indices:
                    index = empty_indices.pop(0)
                else:
                    index = len(current)
                    # Native TArray resizing constructs even unexposed structs, without a template entry.
                    current.resize(index + 1)
                item = current[index]
                if not item.import_text(self.localization_struct_text(sid, merged)):
                    raise RuntimeError(f'ZoneKit rejected localisation text for {sid}')
                current[index] = item
                changed += 1
            self.validate_localization(current, before, source)
            if not changed:
                log(f'  localisation unchanged ({len(source)} entries); no save needed')
                return
            asset.modify()
            try:
                asset.set_editor_property(prop, current)
                self.validate_localization(asset.get_editor_property(prop), before, source)
                if not self.library.save_loaded_asset(asset):
                    raise RuntimeError('could not save the localisation text asset')
            except Exception as error:
                try:
                    asset.set_editor_property(prop, original)
                except Exception as restore_error:
                    raise RuntimeError(f'{error}; could not restore the original localisation entries: '
                                       f'{restore_error}') from error
                raise
            self.counts['text entries'] = changed
            log(f'  saved localisation: {changed} entries updated, other entries and translations preserved')
        except Exception as error:
            warn(f'Could not write the localisation text asset from Python ({error}). Add the entries from '
                 'Localization/*-localization.json in the export folder with the Mod Editor text tool instead.')

    def mod_content_folder(self):
        mod = self.manifest['game_root'].strip('/').split('/')[0]
        candidates = [os.path.join(unreal.Paths.project_dir(), 'Mods', mod, 'Content'),
                      unreal.Paths.convert_relative_path_to_full(f'../../Mods/{mod}/Content')]
        for path in candidates:
            if os.path.isdir(path):
                return os.path.normpath(path)
        return None

    def configure_required_plugins(self):
        required = self.manifest.get('required_plugins', [])
        if not required:
            return
        if required != ['PP_weapon_framework']:
            raise RuntimeError('Unsupported framework dependency; regenerate with Export All.')
        mount = self.manifest['game_root'].rstrip('/')
        if not re.fullmatch(r'/[A-Za-z0-9_]+', mount) or mount.casefold() in ('/game', '/engine'):
            raise RuntimeError('Framework dependencies require a mod-owned content mount.')
        content = self.mod_content_folder()
        if content is None:
            raise RuntimeError('Cannot find the mod Content folder for framework dependencies.')
        plugin = required[0]
        if mount.strip('/').casefold() == plugin.casefold():
            raise RuntimeError('The weapon mod must not use the PP Weapon Framework plugin name.')
        candidates = []
        for root in ('Mods', 'Plugins'):
            for folder, dirs, files in os.walk(os.path.join(unreal.Paths.project_dir(), root)):
                dirs[:] = [name for name in dirs if name.casefold() not in
                           ('content', 'binaries', 'intermediate', 'saved', 'source')]
                if any(name.casefold() == (plugin + '.uplugin').casefold() for name in files):
                    candidates.append(folder)
                if any(name.lower().endswith('.uplugin') for name in files):
                    dirs.clear()
        if len(candidates) != 1:
            raise RuntimeError(f'Install exactly one current PP Weapon Framework source plugin in '
                               f'ZoneKit Mods or Plugins before importing (found {len(candidates)}).')
        source = os.path.join(candidates[0], 'Content', 'GameLite', 'ModGameData', plugin, 'ItemPrototypes.cfg')
        if not os.path.isfile(source):
            raise RuntimeError(f'PP Weapon Framework is missing {source}; install the current source plugin.')
        with open(source, encoding='utf-8-sig') as handle:
            prototypes = handle.read()
        for item in self.manifest.get('attachments', []):
            template = item.get('framework_template')
            if template and (not isinstance(template, str) or not re.fullmatch(r'PPWF_[A-Za-z0-9_]+', template)
                             or not re.search(r'(?m)^\s*' + re.escape(template) + r'\s*:\s*struct\.begin\b',
                                              prototypes)):
                raise RuntimeError(f'PP Weapon Framework is missing {template}; update it before importing.')
        if self.manifest.get('inspect') is not None:
            for parts in (('BPC_PPWF_Inspect.uasset',), ('Input', 'IA_PPWF_InspectWeapon.uasset'),
                          ('Input', 'IMC_PPWF_Inspect.uasset')):
                asset = os.path.join(candidates[0], 'Content', 'Inspect', *parts)
                if not os.path.isfile(asset):
                    raise RuntimeError(f'PP Weapon Framework is missing inspect support ({asset}); '
                                       'install the current source plugin before importing.')
        descriptor = os.path.join(os.path.dirname(content), mount.strip('/') + '.uplugin')
        with open(descriptor, encoding='utf-8-sig') as handle:
            data = json.load(handle)
        if not isinstance(data, dict):
            raise RuntimeError(f'Invalid mod plugin descriptor: {descriptor}')
        dependencies = data.get('Plugins', [])
        if not isinstance(dependencies, list) or any(
                not isinstance(entry, dict) or not isinstance(entry.get('Name'), str)
                for entry in dependencies):
            raise RuntimeError(f'Invalid Plugins list in {descriptor}')
        matches = [entry for entry in dependencies if entry['Name'].casefold() == plugin.casefold()]
        if len(matches) > 1:
            raise RuntimeError(f'Duplicate {plugin} dependencies in {descriptor}; resolve them before importing.')
        entry = matches[0] if matches else {'Name': plugin}
        changed = (entry.get('Name') != plugin or entry.get('Enabled') is not True
                   or entry.get('Activate') is not True)
        if changed:
            entry.update(Name=plugin, Enabled=True, Activate=True)
            if not matches:
                dependencies.append(entry)
            data['Plugins'] = dependencies
            temporary = descriptor + '.arsenal-' + uuid.uuid4().hex + '.tmp'
            try:
                with open(temporary, 'x', encoding='utf-8') as handle:
                    json.dump(data, handle, indent=2)
                    handle.write('\n')
                os.replace(temporary, descriptor)
            finally:
                if os.path.exists(temporary):
                    os.remove(temporary)
        log('  PP Weapon Framework checked; editor/cook dependency uses Activate=true, Enabled=true. '
            'List PP Weapon Framework as a required Workshop item when publishing.')
        warn('PP Weapon Framework is enabled for editor/cook use. Do not publish this descriptor: '
             'after Package Mod finishes, run Arsenal/prepare_release.py from the ZoneKit Python bar '
             'to create a verified release copy with Enabled=false. Do not distribute the raw editor package.')
        if changed:
            log('  Updated the mod plugin descriptor. Restart ZoneKit before packaging.')

    def copy_game_data(self):
        """Copy the exported GameLite folder (the CFG files) into the mod's Content folder."""
        source = os.path.join(self.base_dir, 'GameLite')
        distribution = self.manifest.get('distribution')
        if not os.path.isdir(source) and distribution is None:
            return
        target_root = self.mod_content_folder()
        if target_root is None:
            if distribution is not None:
                raise RuntimeError('Could not find the mod Content folder for combined distribution.')
            mod = self.manifest['game_root'].strip('/').split('/')[0]
            setup_folder = os.path.join(source, 'ModGameData', mod, 'WeaponData', 'WeaponGeneralSetupPrototypes')
            for folder, _dirs, files in os.walk(setup_folder):
                for name in files:
                    if name.lower().endswith('.cfg'):
                        with open(os.path.join(folder, name), encoding='utf-8-sig') as handle:
                            if handle.readline().startswith('// Arsenal mesh-free donor:'):
                                raise RuntimeError('Could not find the mod Content folder to prepare the '
                                                   'weapon setup; do not copy the intermediate CFG by hand.')
            warn(f'Could not find the mod folder on disk; copy "{source}" into the mod\'s Content folder by hand.')
            return
        copied = 0
        kept = 0
        mod = self.manifest['game_root'].strip('/').split('/')[0]
        prepared_setups = {}
        setup_folder = os.path.join(source, 'ModGameData', mod, 'WeaponData', 'WeaponGeneralSetupPrototypes')
        donor_source = None
        for folder, _dirs, files in os.walk(setup_folder):
            for name in files:
                if not name.lower().endswith('.cfg'):
                    continue
                path = os.path.join(folder, name)
                with open(path, encoding='utf-8-sig') as handle:
                    text = handle.read()
                if not text.startswith('// Arsenal mesh-free donor:'):
                    continue
                if donor_source is None:
                    donor_path = os.path.join(unreal.Paths.project_dir(), 'Content', 'GameLite', 'GameData',
                                              'WeaponData', 'WeaponGeneralSetupPrototypes.cfg')
                    with open(donor_path, encoding='utf-8-sig') as handle:
                        donor_source = handle.read()
                prepared_setups[os.path.normcase(os.path.abspath(path))] = mesh_free_general_setup(text, donor_source)
        replacement = self.manifest.get('replacement_weapon')
        if replacement:
            patches = os.path.join(target_root, 'GameLite', 'GameData', 'ItemPrototypes')
            for folder, _dirs, files in os.walk(patches):
                for name in files:
                    if (name.lower().endswith('weaponreplacement.cfg')
                            and not name.casefold().startswith(mod.casefold() + '_')):
                        path = os.path.join(folder, name)
                        with open(path, encoding='utf-8-sig') as handle:
                            text = handle.read()
                        if re.search(r'(?m)^\s*' + re.escape(replacement)
                                     + r'\s*:\s*struct\.begin\b', text):
                            raise RuntimeError(
                                f'Obsolete replacement patch also modifies {replacement}: {path}. '
                                'Back up and archive this old-mod CFG outside Content, then rerun the '
                                'importer. It can override the current weapon text and settings.')
        if distribution is not None:
            if (distribution.get('mod') != mod
                    or distribution.get('weapon') != self.manifest['weapon']):
                raise RuntimeError('Distribution settings do not match the import weapon or mod.')
            if not DISTRIBUTION_SOURCE or not DISTRIBUTION_DEFAULTS:
                raise RuntimeError('Missing distribution composer; regenerate with Export All.')
            module = types.ModuleType('arsenal_distribution_compose')
            exec(compile(DISTRIBUTION_SOURCE, 'arsenal_distribution_compose', 'exec'), module.__dict__)
            count = module.update_mod(target_root, distribution, DISTRIBUTION_DEFAULTS, warn=warn)
            log(f'  rebuilt combined distribution and technician upgrades for {count} weapons')
            self.counts['distribution weapons'] = count
        mod_data = os.path.join(source, 'ModGameData')
        for folder, dirs, files in os.walk(source):
            if os.path.normcase(folder) == os.path.normcase(mod_data):
                for name in list(dirs):
                    # Windows keeps an existing folder's spelling when the Mod Name only changes case.
                    if name.casefold() != mod.casefold():
                        dirs.remove(name)
                        warn(f'Skipped CFG folder for another mod: {os.path.join(folder, name)}. '
                             f'Only ModGameData/{mod} belongs to this import; old exports must not '
                             'override the current weapon settings.')
            destination = os.path.join(target_root, 'GameLite', os.path.relpath(folder, source))
            os.makedirs(destination, exist_ok=True)
            for name in files:
                if (re.fullmatch(r'.+_(?:\w+)(?:WeaponReplacement|AttachmentCompatibility|Distribution)\.cfg',
                                 name, re.IGNORECASE)
                        and not name.casefold().startswith(mod.casefold() + '_')
                        and os.path.relpath(folder, source).split(os.sep)[0].casefold() == 'gamedata'):
                    warn(f'Skipped CFG patch for another mod: {os.path.join(folder, name)}. '
                         'Old exports must not override the current weapon settings.')
                    continue
                if distribution is not None:
                    relative = os.path.relpath(os.path.join(folder, name), source).replace('\\', '/')
                    if re.fullmatch(r'GameData/ItemGeneratorPrototypes/' + re.escape(mod)
                                    + r'_\w+Distribution\.cfg', relative, re.IGNORECASE) or re.fullmatch(
                                        r'ModGameData/' + re.escape(mod)
                                        + r'/ItemGeneratorPrototypes/\w+Distribution\.cfg', relative,
                                        re.IGNORECASE):
                        with open(os.path.join(folder, name), encoding='utf-8-sig') as handle:
                            if not handle.read().startswith('// Generated by Arsenal.'):
                                raise RuntimeError(f'Unexpected non-Arsenal distribution export: {relative}')
                        continue
                source_path = os.path.join(folder, name)
                target_path = os.path.join(destination, name)
                prepared = prepared_setups.get(os.path.normcase(os.path.abspath(source_path)))
                if prepared is not None:
                    data = prepared.encode('utf-8')
                else:
                    with open(source_path, 'rb') as handle:
                        data = handle.read()
                try:
                    with open(target_path, 'rb') as handle:
                        current = handle.read() == data
                except FileNotFoundError:
                    current = False
                if current:
                    kept += 1
                    continue
                if prepared is None:
                    shutil.copy2(source_path, target_path)
                else:
                    with open(target_path, 'w', encoding='utf-8', newline='\n') as handle:
                        handle.write(prepared)
                copied += 1
        log(f'  copied {copied} CFG files, kept {kept} unchanged in {os.path.join(target_root, "GameLite")}')
        self.counts['CFG files copied'] = copied
        self.counts['unchanged CFG files kept'] = kept

    def tidy_empty_folders(self):
        """Delete folders the import left empty (e.g. a template weapon's folder after assets moved out)."""
        root = self.manifest['game_root'].rstrip('/')
        try:
            entries = self.library.list_assets(root, True, True)
        except Exception:
            return
        folders = {str(e).rstrip('/') for e in entries if '.' not in str(e).rsplit('/', 1)[-1]}
        removed = 0
        for folder in sorted(folders, key=len, reverse=True):
            if folder != root and self.library.does_directory_exist(folder) \
                    and not self.library.does_directory_have_assets(folder, True):
                if self.library.delete_directory(folder):
                    removed += 1
        if removed:
            log(f'  removed {removed} empty folders')

    def run(self):
        log(f'Arsenal import for "{self.manifest["weapon"]}" (script version {ARSENAL_VERSION or "unknown"})')
        self.validate_sources()
        validate_weapon_sockets(self.manifest)
        validate_world_mesh_sockets(self.manifest)
        validate_grip_pose(self.manifest)
        validate_weapon_grip_pose(self.manifest)
        self.preflight_recipe_montages()
        players, weapons = self.manifest['player_skeleton'], self.manifest['weapon_skeleton']
        steps = [
            ('Checking framework dependencies', self.configure_required_plugins),
            ('Checking mod assets', self.ensure_setup),
            ('Checking import cache', self.prepare_import_cache),
            ('Copying CFG files', self.copy_game_data),
            ('Importing weapon mesh', self.import_skeletal_mesh),
            ('Applying weapon sockets', self.apply_weapon_sockets),
            ('Checking custom scope sockets', self.check_custom_scope_sockets),
            ('Importing textures', self.import_textures),
            ('Importing inventory images', self.import_ui_images),
            ('Creating materials', self.import_materials),
            ('Creating scope reticles', self.import_reticles),
            ('Importing attachment meshes', self.import_static_meshes),
            ('Importing character animations',
             lambda: self.import_animations(self.plan['player_animations'], players)),
            ('Importing weapon animations',
             lambda: self.import_animations(self.plan['weapon_animations'], weapons)),
            ('Updating additive playback', self.update_additive_playback),
            ('Updating montages', self.update_montages),
            ('Configuring weapon grip playback', self.update_weapon_grip_pose),
            ('Binding native grip pose', self.update_grip_pose),
            ('Writing localisation', self.import_localization),
            ('Tidying empty folders', self.tidy_empty_folders),
        ]
        with Progress(len(steps) + 1, f'Arsenal import: {self.manifest["weapon"]}') as progress:
            for index, (label, step) in enumerate(steps):
                progress.step(f'{label} ({index + 1}/{len(steps) + 1})')
                step()
            progress.step(f'Preparing release command ({len(steps) + 1}/{len(steps) + 1})')
            release = self.install_release_command()
        self.commit_import_cache()
        log('Arsenal import finished: ' + ', '.join(f'{count} {label}' for label, count in self.counts.items()))
        return release

    def install_release_command(self):
        if not RELEASE_SOURCE:
            warn('Release command source is missing; regenerate this importer with Export All.')
            return 'PP_weapon_framework' in self.manifest.get('required_plugins', []), None
        content = self.mod_content_folder()
        if content is None:
            raise RuntimeError('Cannot find the mod Content folder for the release command.')
        project = os.path.join(unreal.Paths.project_dir(), 'Stalker2.uproject')
        mod = self.manifest['game_root'].strip('/')
        descriptor = os.path.join(os.path.dirname(content), mod + '.uplugin')
        module = types.ModuleType('arsenal_release_package')
        exec(compile(RELEASE_SOURCE, 'arsenal_release_package', 'exec'), module.__dict__)
        _data, dependencies = module.read_descriptor(module.Path(descriptor))
        command = module.install(project, descriptor, RELEASE_SOURCE)
        log(f'After ZoneKit Package Mod finishes, run in its Python bar: py "{command}"')
        return bool(dependencies), str(command)

    def ensure_setup(self):
        config = self.manifest.get('setup')
        if config is None:
            warn('This import manifest has no setup recovery data; regenerate it with Export All. '
                 'Run the ZoneKit setup script first.')
            return
        if not SETUP_SOURCE:
            raise RuntimeError('Setup recovery source is missing; regenerate the import script with Export All.')
        if ('/' + config['mod'] != self.manifest['game_root'].rstrip('/')
                or config['weapon'] != self.manifest['weapon']):
            raise RuntimeError('Setup recovery does not match the export weapon or mod.')
        module = self.setup_module()
        config = dict(config, export_dir=self.base_dir, dry_run=False, export=False)
        module.ensure_mod_assets(config)

    @staticmethod
    def setup_module():
        if not SETUP_SOURCE:
            raise RuntimeError('Setup source is missing; regenerate the import script with Export All.')
        module = types.ModuleType('arsenal_embedded_setup')
        exec(compile(SETUP_SOURCE, 'arsenal_embedded_setup', 'exec'), module.__dict__)
        module.warn = warn
        return module


def print_plan(manifest, base_dir):
    for key, items in build_plan(manifest, base_dir).items():
        print(f'{key}: {len(items)}')
        for item in items:
            print('   ', item)
    inspect = validate_inspect(manifest)
    if inspect is not None:
        print(f'inspect montages: {len(inspect)}')
        for kind, entry in inspect.items():
            print(f'    {kind}: {entry["sequence"]} -> {entry["montage"]}')
    entries = manifest.get('localization') or []
    print(f'localization: {len(entries)}')
    for entry in entries:
        print('   ', entry['SID'])
    sockets = validate_weapon_sockets(manifest)
    if sockets is not None:
        print(f'weapon sockets: {len(sockets["entries"])} on {sockets["mesh"]}')
    world_sockets = validate_world_mesh_sockets(manifest)
    if world_sockets is not None:
        print(f'world mesh sockets: {len(world_sockets["entries"])} on {world_sockets["mesh"]}')


def _main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    manifest_path = find_manifest()
    with open(manifest_path, encoding='utf-8') as handle:
        manifest = json.load(handle)
    base_dir = os.path.dirname(manifest_path)
    if unreal is None or '--dry-run' in argv:
        print_plan(manifest, base_dir)
        return
    importer = Importer(manifest, base_dir, '--overwrite' in argv)
    if '--sockets-only' in argv:
        if validate_weapon_sockets(manifest) is None:
            raise RuntimeError('No Blender socket payload; regenerate the import script with socket markers.')
        importer.apply_weapon_sockets()
        log('Arsenal socket-only import finished.')
    else:
        return importer.run()


def main(argv=None):
    WARNINGS.clear()
    try:
        release = _main(argv)
    except Exception as error:
        if unreal is not None:
            unreal.log_error(f'Arsenal import failed: {error}')
            notify_completion(error)
        raise
    else:
        if unreal is not None and '--dry-run' not in (sys.argv[1:] if argv is None else argv):
            notify_completion(release=release)


if unreal is not None or __name__ == '__main__':
    main()
