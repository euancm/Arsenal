"""Read-only montage capture and explicit per-recipe notify placement."""

import base64
import hashlib
import json
import math
from functools import lru_cache
from pathlib import Path

import bpy
from bpy_extras.io_utils import ImportHelper

from . import uasset_patch

CATALOGUE_FILE = 'recipe_montages.json'


def timing_changed(self, _context):
    from . import variant_editor
    state = getattr(self.id_data, 'arsenal_families', None)
    if state is None:
        return
    pointer = self.as_pointer()
    for timeline in state.timelines:
        if timeline.as_pointer() == pointer or any(stage.as_pointer() == pointer for stage in timeline.stages):
            for montage in timeline.montages:
                montage.reviewed = False
            variant_editor.recipe_timing_changed(self.id_data, timeline.name)
            return
        for montage in timeline.montages:
            if any(event.as_pointer() == pointer for event in montage.events):
                montage.automatic = False
                montage.reviewed = False
                variant_editor.recipe_timing_changed(self.id_data, timeline.name)
                return


def review_digest(scene, timeline):
    from .animation_cache import action_data
    sources = []
    from .animation_families import recipe_source_keys, timeline_values
    keys = recipe_source_keys(scene, timeline)
    for key in keys:
        slot = scene.arsenal_families.slots.get(key)
        action = slot.action if slot else None
        sources.append([key,
                        [action_data(action, action_slot) for action_slot in action.slots] if action else None])
    for index, stage in enumerate(timeline.stages):
        if getattr(stage, 'use_action', False):
            action = stage.action
            sources.append([f'clip:{index}', action.name if action else None,
                            [action_data(action, slot) for slot in action.slots] if action else None])
    return hashlib.sha256(json.dumps([timeline_values(timeline), timeline.fps, sources],
                                    sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def review_changed(self, _context):
    if not self.reviewed:
        return
    self.automatic = False
    for timeline in self.id_data.arsenal_families.timelines:
        if any(montage.as_pointer() == self.as_pointer() for montage in timeline.montages):
            self.review_signature = review_digest(self.id_data, timeline)
            return


class ARSENAL_RecipeEvent(bpy.types.PropertyGroup):
    index: bpy.props.IntProperty()
    name: bpy.props.StringProperty()
    track: bpy.props.IntProperty()
    is_state: bpy.props.BoolProperty()
    start: bpy.props.FloatProperty(name='Start', min=0, step=25, update=timing_changed)
    end: bpy.props.FloatProperty(name='End', min=0, step=25, update=timing_changed)


class ARSENAL_RecipeMontage(bpy.types.PropertyGroup):
    side: bpy.props.StringProperty()
    events: bpy.props.CollectionProperty(type=ARSENAL_RecipeEvent)
    source_data: bpy.props.StringProperty(options={'HIDDEN'})
    snapshot: bpy.props.StringProperty(options={'HIDDEN'})
    review_signature: bpy.props.StringProperty(options={'HIDDEN'})
    reviewed: bpy.props.BoolProperty(
        name='Event Timing Reviewed',
        description='Confirm every notify and state endpoint matches this recipe, including sounds and magazine events',
        update=review_changed)
    automatic: bpy.props.BoolProperty(default=False, options={'HIDDEN'})
    expanded: bpy.props.BoolProperty(default=False)


def targets(scene, timeline):
    from . import export_animation as export
    settings = scene.stalker2_animation_importer
    player, weapon, _keys = json.loads(timeline.binding)
    pair = (timeline.name, player, weapon)
    stand_in = export.importer.stand_in_half(pair)
    mount, name = export.mod_mount(scene.arsenal_export), export.weapon_name(scene)
    return {
        side: mount + '/' + export.export_relative_path(
            donor, side, settings.weapon_name.strip(), name, timeline.name, '', exact=True).replace('\\', '/')[:-4]
        for side, donor in (('player', player), ('weapon', weapon)) if side != stand_in
    }


def mod_package(path, mount):
    path = Path(path).resolve()
    for parent in path.parents:
        if parent.name.casefold() == 'content' and parent.parent.name.casefold() == mount.strip('/').casefold():
            return mount + '/' + str(path.relative_to(parent).with_suffix('')).replace('\\', '/')
    raise ValueError('Choose a saved montage inside this mod\'s Content folder, not a shared game asset.')


def populate_events(timeline, montage):
    snapshot = json.loads(montage.snapshot)
    segment = snapshot['segments'][0]
    ratio = timeline.end_frame / segment['length']
    montage.events.clear()
    for entry in snapshot['events']:
        event = montage.events.add()
        event.name, event.index = entry['name'], entry['index']
        event.track = entry['track'] if entry['track'] is not None else 0
        event.is_state = entry['end'] is not None
        event.start = entry['start'] * segment['rate'] * ratio
        event.end = entry['end'] * segment['rate'] * ratio if event.is_state else event.start
    montage.reviewed = False


def load_montage(scene, timeline, path):
    from . import export_animation as export
    mount = export.mod_mount(scene.arsenal_export)
    if Path(path).suffix.casefold() != '.uasset':
        raise ValueError('Choose a saved .uasset montage.')
    package = mod_package(path, mount)
    data = Path(path).read_bytes()
    return capture_montage(scene, timeline, package, data)


def capture_montage(scene, timeline, package, data):
    from . import export_animation as export
    mount = export.mod_mount(scene.arsenal_export)
    if not package.startswith(mount + '/'):
        raise ValueError('Recipe events require a mod-owned montage.')
    timing = uasset_patch.MontageTiming(data)
    snapshot = timing.timeline_snapshot()
    if len(snapshot['segments']) != 1:
        raise ValueError('Recipe event editing currently requires a montage with one full-clip segment.')
    sequence = snapshot['segments'][0]['sequence']
    expected = targets(scene, timeline)
    sides = [side for side, target in expected.items() if sequence == target]
    if len(sides) != 1:
        raise ValueError('This montage does not reference this recipe\'s exported player or weapon sequence.')
    if not package.startswith(mount + '/') or not sequence.startswith(mount + '/'):
        raise ValueError('Recipe events require mod-owned montage and sequence assets.')
    # Validate that explicit placement preserves this original serialized layout before accepting it.
    positions = [{'start': entry['start'], 'end': entry['end']} for entry in snapshot['events']]
    timing.retime(timing.lengths, event_positions=positions,
                  source_package_digest=snapshot['source_package_digest'])
    montage = timeline.montages.get(package)
    if montage is None:
        montage = timeline.montages.add()
        montage.name = package
    montage.side = sides[0]
    montage.source_data = base64.b64encode(data).decode('ascii')
    montage.snapshot = json.dumps(snapshot)
    populate_events(timeline, montage)
    montage.automatic = False
    return montage


@lru_cache(maxsize=1)
def _read_catalogue(path, _modified, _size):
    with open(path, encoding='utf-8') as handle:
        catalogue = json.load(handle)
    if (not isinstance(catalogue, dict) or catalogue.get('version') != 1
            or not isinstance(catalogue.get('montages'), list)):
        raise ValueError('Unsupported montage event catalogue; regenerate the ZoneKit setup script.')
    return catalogue


def load_setup_events(scene):
    """Fill missing captures only; never replace an artist's existing event timings."""
    from . import export_animation as export
    if not scene.arsenal_families.edit_event_timing:
        return 0
    root = bpy.path.abspath(scene.stalker2_animation_importer.animation_root).strip()
    if not root or not any(timeline.active for timeline in scene.arsenal_families.timelines):
        return 0
    path = Path(root) / CATALOGUE_FILE
    try:
        stat = path.stat()
    except FileNotFoundError:
        return 0  # Older setup exports still support manual montage capture.
    catalogue = _read_catalogue(str(path), stat.st_mtime_ns, stat.st_size)
    if (catalogue.get('mod') != export.mod_mount(scene.arsenal_export).strip('/')
            or catalogue.get('weapon') != export.weapon_name(scene)):
        raise ValueError('Montage event catalogue belongs to a different mod or weapon. '
                         'Choose this weapon\'s ZoneKit export folder or regenerate its setup.')
    loaded = 0
    for timeline in scene.arsenal_families.timelines:
        if not timeline.active:
            continue
        expected = set(targets(scene, timeline).values())
        for entry in catalogue['montages']:
            if (not isinstance(entry, dict)
                    or not all(isinstance(entry.get(key), str) for key in ('package', 'sequence', 'source_data'))):
                raise ValueError('Invalid montage event catalogue entry; regenerate its ZoneKit setup.')
            if entry['sequence'] not in expected or timeline.montages.get(entry['package']) is not None:
                continue
            try:
                data = base64.b64decode(entry['source_data'], validate=True)
                montage = capture_montage(scene, timeline, entry['package'], data)
            except (ValueError, uasset_patch.PatchError) as error:
                raise ValueError(f'Cannot automatically load {entry["package"]}: {error}') from error
            montage.automatic = True
            loaded += 1
    return loaded


def requires_review(timeline):
    """Untouched automatic captures keep donor proportions without approving custom edits."""
    from .animation_families import timeline_values
    return (json.dumps(timeline_values(timeline)) != timeline.baseline
            or any(not montage.automatic for montage in timeline.montages))


def payloads(scene, timeline, *, require_complete=False):
    """Validate all event endpoints and originals before any export writes."""
    if require_complete and not timeline.montages:
        raise ValueError(f'{timeline.name}: custom stage timing needs verified notify placement. '
                         'Load and review its saved mod-owned player and weapon montages.')
    expected = targets(scene, timeline)
    review_required = requires_review(timeline)
    result, sides = {}, set()
    for montage in timeline.montages:
        snapshot = json.loads(montage.snapshot)
        data = base64.b64decode(montage.source_data, validate=True)
        if hashlib.sha256(data).hexdigest() != snapshot['source_package_digest']:
            raise ValueError(f'{timeline.name}: captured montage fingerprint changed; reload its events.')
        timing = uasset_patch.MontageTiming(data)
        if timing.timeline_snapshot() != snapshot:
            raise ValueError(f'{timeline.name}: captured montage metadata differs from its original.')
        sequence = snapshot['segments'][0]['sequence']
        if expected.get(montage.side) != sequence or not montage.name.startswith(
                '/' + sequence.strip('/').split('/')[0] + '/'):
            raise ValueError(f'{timeline.name}: event capture belongs to a different mod or sequence.')
        if review_required and not montage.reviewed:
            raise ValueError(f'{timeline.name}: review the {montage.side} montage events and confirm Event Timing Reviewed.')
        if review_required and montage.review_signature != review_digest(scene, timeline):
            montage.reviewed = False
            raise ValueError(f'{timeline.name}: source actions changed. Preview the recipe and review its events again.')
        if len(montage.events) != len(snapshot['events']):
            raise ValueError(f'{timeline.name}: existing events may not be added or removed.')
        rate = snapshot['segments'][0]['rate']
        positions = []
        for event, original in zip(montage.events, snapshot['events']):
            if (event.index != original['index'] or event.name != original['name']
                    or event.is_state != (original['end'] is not None)):
                raise ValueError(f'{timeline.name}: existing event identity changed; reload its events.')
            if (not math.isfinite(event.start) or not 0 <= event.start <= timeline.end_frame
                    or event.is_state and (not math.isfinite(event.end)
                                           or not event.start < event.end <= timeline.end_frame)):
                raise ValueError(f'{timeline.name}: {event.name} has an invalid time or state duration.')
            positions.append({'start': event.start / timeline.fps / rate,
                              'end': event.end / timeline.fps / rate if event.is_state else None})
        length = timeline.end_frame / timeline.fps
        timing.retime([length], event_positions=positions,
                      source_package_digest=snapshot['source_package_digest'])
        result[montage.name] = {
            'source_data': montage.source_data,
            'source_package_digest': snapshot['source_package_digest'],
            'sequence': sequence, 'length': length, 'events': positions,
        }
        sides.add(montage.side)
    if require_complete and set(expected) - sides:
        raise ValueError(f'{timeline.name}: custom stage timing needs verified notify placement. '
                         'Load and review original montages for: ' + ', '.join(sorted(set(expected) - sides)))
    return result


class ARSENAL_OT_LoadRecipeEvents(bpy.types.Operator, ImportHelper):
    bl_idname = 'anim.arsenal_load_recipe_events'
    bl_label = 'Load Saved Mod Montage Events'
    bl_description = 'Read an existing mod-owned montage; its notify payloads remain unchanged'
    bl_options = {'REGISTER', 'UNDO'}
    filename_ext = '.uasset'
    filter_glob: bpy.props.StringProperty(default='*.uasset', options={'HIDDEN'})
    recipe_name: bpy.props.StringProperty()

    def execute(self, context):
        timeline = context.scene.arsenal_families.timelines.get(self.recipe_name)
        if timeline is None:
            self.report({'ERROR'}, 'Recipe timeline is no longer available.')
            return {'CANCELLED'}
        try:
            montage = load_montage(context.scene, timeline, self.filepath)
        except (OSError, ValueError, RuntimeError, uasset_patch.PatchError) as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        self.report({'INFO'}, f'Loaded {len(montage.events)} {montage.side} events. Review their timing before export.')
        return {'FINISHED'}


CLASSES = (ARSENAL_RecipeEvent, ARSENAL_RecipeMontage, ARSENAL_OT_LoadRecipeEvents)
