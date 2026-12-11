"""Artist-facing action slots backed by exact donor names."""

from dataclasses import dataclass
import json
import math
import re

import bpy
from bpy.app.handlers import persistent

from . import export_animation as export
from . import recipe_events
from .weapon_cfg import FIRE_MODES


FAMILIES = ('Idle', 'Fire', 'Reload', 'Holster', 'Attach', 'Melee', 'Jam', 'Fire Mode', 'Inspect')
_snapshots = {}
_pending = {}
CORE = (
    ('Idle', 'idle', 'Idle pose', ('idle', 'idle01')),
    ('Idle', 'idle_aim', 'Aim pose', ('idleaim', 'idleaim01')),
    ('Idle', 'canted', 'Canted aim pose', ('offsetaimidle01',)),
    ('Idle', 'jam_idle', 'Jam pose', ('breakbulletidle',)),
    ('Idle', 'empty_idle', 'Empty pose', ('idleboltlock',)),
    ('Fire', 'shoot', 'Shoot', ('shoot', 'shoot01')),
    ('Fire', 'shoot_end', 'Shoot end', ('shootend', 'shootend01')),
    ('Fire', 'empty_click', 'Empty click', ('emptyclick', 'emptyclick01')),
    ('Reload', 'reload_start', 'Start (Optional)', ('reloadstart', 'startreload')),
    ('Reload', 'remove_mag', 'Remove magazine', ('removemag', 'removemagazine', 'removebasemagazine',
                                               'removedefaultmagazine', 'removestandardmagazine')),
    ('Reload', 'insert_mag', 'Insert magazine', ('insertmag', 'insertmagazine', 'insertbasemagazine',
                                               'insertdefaultmagazine', 'insertstandardmagazine')),
    ('Reload', 'bolt_rack', 'Bolt rack', ('boltrack',)),
    ('Holster', 'equip', 'Equip', ('equip', 'equip01')),
    ('Holster', 'unequip', 'Unequip', ('unequip', 'unequip01')),
    ('Melee', 'melee_in', 'Melee in', ('meleein', 'meleein01')),
    ('Melee', 'melee_out', 'Melee out', ('meleeout', 'meleeout01')),
    ('Melee', 'melee_action_01', 'Melee attack 1', ('meleeaction01', 'meleeaction1')),
    ('Melee', 'melee_action_02', 'Melee attack 2', ('meleeaction02', 'meleeaction2')),
    ('Melee', 'melee_action_03', 'Melee attack 3', ('meleeaction03', 'meleeaction3')),
    ('Jam', 'break_bullet', 'Clear jam', ('breakbullet', 'breakbullet01')),
)


def normalized(name):
    return re.sub(r'[^a-z0-9]', '', name.casefold().replace('unqeuip', 'unequip'))


def canonical(name):
    return normalized(re.sub(r'[_-]0*1$', '', name))


def family_for(name):
    text = normalized(name)
    if text.startswith('grenlaunch'):
        text = text.removeprefix('grenlauncher').removeprefix('grenlaunch')
    if text.startswith(('changelevel', 'firetype')):
        return 'Fire Mode'
    if text.startswith(('shoot', 'emptyclick')):
        return 'Fire'
    if text.startswith(('reload', 'removemag', 'insertmag', 'boltrack')):
        return 'Reload'
    if text.startswith(('equip', 'unequip')):
        return 'Holster'
    if text.startswith(('attach', 'detach', 'mag', 'sight', 'silencer')):
        return 'Attach'
    if text.startswith('melee'):
        return 'Melee'
    if text.startswith('breakbullet') and 'idle' not in text:
        return 'Jam'
    if text.startswith(('idle', 'gripidle', 'aimtoidle', 'offsetaim', 'breakbulletidle', 'switchon', 'switchoff')):
        return 'Idle'
    if text.startswith('inspect'):
        return 'Inspect'
    return None


def label_for(name):
    text = re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', name)
    return re.sub(r'[_-]+', ' ', text).strip()


def _assignment_changed(self, _context):
    self.overridden = True
    if self.key == 'core:inspect':
        self.id_data.arsenal_families.include_inspect = bool(self.action)


class ARSENAL_FamilySlot(bpy.types.PropertyGroup):
    key: bpy.props.StringProperty()
    family: bpy.props.StringProperty()
    label: bpy.props.StringProperty()
    target: bpy.props.StringProperty()
    active: bpy.props.BoolProperty()
    optional: bpy.props.BoolProperty()
    overridden: bpy.props.BoolProperty()
    legacy_checked: bpy.props.BoolProperty(options={'HIDDEN'})
    action: bpy.props.PointerProperty(
        name='Action', type=bpy.types.Action, update=_assignment_changed,
        description='Choose an authored action for this slot; changing a donor slot overrides that output on export')


class ARSENAL_FamilySection(bpy.types.PropertyGroup):
    expanded: bpy.props.BoolProperty(default=False)


def _recipe_action_changed(self, context):
    for timeline in self.id_data.arsenal_families.timelines:
        if any(stage.as_pointer() == self.as_pointer() for stage in timeline.stages):
            timeline.customized = True
            recipe_events.timing_changed(timeline, context)
            break


class ARSENAL_RecipeStage(bpy.types.PropertyGroup):
    slot_key: bpy.props.StringProperty()
    use_action: bpy.props.BoolProperty(default=False)
    action: bpy.props.PointerProperty(type=bpy.types.Action, update=_recipe_action_changed)
    visual_track: bpy.props.IntProperty(default=0, min=0, max=1)
    enabled: bpy.props.BoolProperty(default=True)
    metadata: bpy.props.StringProperty(default='{}', options={'HIDDEN'})
    start: bpy.props.FloatProperty(name='Start', min=0, step=25, update=recipe_events.timing_changed)
    end: bpy.props.FloatProperty(name='End', min=0, step=25, update=recipe_events.timing_changed)
    hold_end_pose: bpy.props.BoolProperty(
        name='Hold End Pose in Gap', default=False, update=_recipe_action_changed,
        description='Hold this clip final pose until the next clip starts; otherwise blend across the gap')


class ARSENAL_RecipeTimeline(bpy.types.PropertyGroup):
    stages: bpy.props.CollectionProperty(type=ARSENAL_RecipeStage)
    montages: bpy.props.CollectionProperty(type=recipe_events.ARSENAL_RecipeMontage)
    active: bpy.props.BoolProperty()
    expanded: bpy.props.BoolProperty()
    end_frame: bpy.props.IntProperty(name='End', min=1, default=1, update=recipe_events.timing_changed)
    fps: bpy.props.FloatProperty()
    donor_duration: bpy.props.FloatProperty()
    binding: bpy.props.StringProperty()
    baseline: bpy.props.StringProperty()
    customized: bpy.props.BoolProperty(default=False)
    events_expanded: bpy.props.BoolProperty(default=False)


def stage_action(scene, stage):
    if getattr(stage, 'use_action', False):
        return stage.action
    slot = scene.arsenal_families.slots.get(stage.slot_key)
    return slot.action if slot else None


def recipe_source_keys(scene, timeline):
    keys = {stage.slot_key for stage in timeline.stages if not stage.use_action}
    output_state = _state_output(timeline.name)
    if output_state and _configured_state(scene, output_state[0]):
        keys.update((_stage_keys(scene, timeline.name) or ())[-2:])
    else:
        keys.add('core:idle')
    return sorted(keys)


def scale_recipe(timeline, length):
    """Scale clips and native events together, preserving their relative placement."""
    if length < 1:
        raise ValueError('Recipe length must be at least one frame.')
    if length == timeline.end_frame:
        return
    ratio = length / timeline.end_frame
    ranges = [(round(stage.start * ratio * 4) / 4, round(stage.end * ratio * 4) / 4)
              for stage in timeline.stages]
    if any(end <= start for start, end in ranges):
        raise ValueError('This length would make a clip shorter than a quarter frame.')
    event_ranges = [(event, event.start * ratio, event.end * ratio)
                    for montage in timeline.montages for event in montage.events]
    timeline.end_frame = length
    for stage, (start, end) in zip(timeline.stages, ranges):
        stage.start, stage.end = start, end
    for event, start, end in event_ranges:
        event.start, event.end = start, end


ENABLED_KEY = 'arsenal_use_action_mapping'


def _get_enabled(self):
    # Projects saved before this switch existed keep using a mapping they had already refreshed.
    return bool(self.get(ENABLED_KEY, self.initialized))


def _set_enabled(self, value):
    self[ENABLED_KEY] = bool(value)


class ARSENAL_FamilyState(bpy.types.PropertyGroup):
    slots: bpy.props.CollectionProperty(type=ARSENAL_FamilySlot)
    timelines: bpy.props.CollectionProperty(type=ARSENAL_RecipeTimeline)
    sections: bpy.props.CollectionProperty(type=ARSENAL_FamilySection)
    enabled: bpy.props.BoolProperty(
        name='Use Action Mapping', get=_get_enabled, set=_set_enabled,
        description='Generate derived animations from mapped family actions. When off, export only '
                    'rig actions named after the template\'s original animations')
    initialized: bpy.props.BoolProperty(default=False)
    include_inspect: bpy.props.BoolProperty(
        name='Add Inspect Slot', description='Show an optional custom inspect action slot')
    generate_recipes: bpy.props.BoolProperty(
        name='Generate Missing Variants', default=True,
        description='Derived family outputs are always generated from authored inputs')
    edit_event_timing: bpy.props.BoolProperty(
        name='Custom Event Timings (WIP)', default=False,
        description='Enable captured event editing and mandatory review for all recipes. '
                    'When off, reuse ZoneKit montage events, retaining their clip-relative timing '
                    'when animation durations change')
    summary: bpy.props.StringProperty()


def active_state(scene):
    """Mapping state used for export, or None for traditional template-named export."""
    state = getattr(scene, 'arsenal_families', None)
    return state if state and state.enabled and state.initialized else None


def _magazine_bindings(cfg):
    from .unreal_import import new_magazine_sid
    magazines = list(cfg.magazines)
    by_sid = {str(index): item for index, item in enumerate(magazines)}
    metadata = [{'sid': str(index), 'name': item.name, 'preinstalled': item.preinstalled}
                for index, item in enumerate(magazines)]
    return (magazines, by_sid.get(new_magazine_sid('Arsenal_MagDefault', metadata)),
            by_sid.get(new_magazine_sid('Arsenal_MagIncreased', metadata)))


def _scope_tokens(identifier, attach_target='', source_sid=''):
    token = normalized(identifier)
    tokens = {token, token.removeprefix('scope').removesuffix('scope')}
    native = re.fullmatch(r'(?:sight|scope)(.+)attach|attach(?:sight|scope)(.+)', canonical(attach_target))
    if native:
        tokens.add(native[1] or native[2])
    for value in (identifier, source_sid, re.sub(r'^attach', '', canonical(attach_target))):
        native = re.fullmatch(r'(?:en)?(.+?)scope(?:0*\d+)?', normalized(value))
        if native:
            tokens.add(native[1])
    return tokens - {''}


def _configured_slots(cfg, donors=()):
    from .upgrade_editor import linked_upgrades
    slots = []
    underbarrel_counts = {kind: sum(item.kind == kind for item in cfg.attachments)
                          for kind in ('grenade_launcher', 'shotgun')}
    grip_count = sum(item.kind == 'grip' for item in cfg.attachments)
    attachable = [item for item in cfg.attachments
                  if item.kind in {'scope', 'silencer', 'grenade_launcher', 'shotgun'}
                  and not item.preinstalled
                  and not any(upgrade.integral_silencer for _index, upgrade in linked_upgrades(cfg, item))]
    attachable_counts = {kind: sum(item.kind == kind for item in attachable)
                         for kind in ('scope', 'silencer', 'grenade_launcher', 'shotgun')}
    magazines, default_magazine, _extended_magazine = _magazine_bindings(cfg)
    for magazine in magazines:
        identifier = magazine.existing_sid if magazine.use_existing and magazine.existing_sid else magazine.name
        if identifier and magazine != default_magazine:
            for operation, label in (('remove_mag', 'Remove'), ('insert_mag', 'Insert')):
                key = f'mag:{identifier.casefold()}:{operation}'
                token = normalized(identifier)
                verb = operation.split('_')[0]
                tokens = {token}
                extended = {'extended', 'increased', 'large', 'huge'}
                if len(magazines) == 2:
                    tokens.update(extended)
                slots.append(('Reload', key, f'{label} {identifier} magazine',
                              tuple(alias for token in sorted(tokens) for alias in (
                                  f'{verb}{token}magazine', f'{verb}{token}mag', f'{verb}mag{token}',
                                  f'{verb}magazine{token}'))))
    for item in cfg.attachments:
        identifier = item.existing_sid if item.use_existing and item.existing_sid else item.name
        if not identifier:
            continue
        kind = item.kind
        native_scope = []
        if kind == 'grip':
            aliases = ('idlegrip', 'gripidle', 'idleengrip0101') if grip_count == 1 else ()
            slots.append(('Idle', f'grip:{identifier.casefold()}:idle', f'{identifier} grip idle', aliases))
        if item in attachable:
            token = normalized(identifier)
            aliases = (f'sight{token}attach', f'attach{token}01')
            if kind == 'silencer' and attachable_counts[kind] == 1:
                aliases += ('silencerattach', 'attachsilencer', 'silencerattach01', 'attachsilencer01')
                aliases += tuple(normalized(name) for name in donors if
                                 re.fullmatch(r'attachensilencer\d+', canonical(name)))
            if kind == 'scope' and attachable_counts[kind] == 1:
                aliases += tuple(normalized(name) for name in donors if re.fullmatch(
                    r'(?:sight|scope).*attach(?:01)?|attach(?:sight|scope).*', normalized(name)))
            if kind == 'scope':
                tokens = _scope_tokens(identifier, source_sid=item.existing_sid if item.use_existing else item.template_sid)
                aliases += tuple(normalized(name) for name in donors if
                                 re.fullmatch(r'attach(?:en)?[a-z0-9]+scope\d*', canonical(name))
                                 and tokens & _scope_tokens('', name))
            if kind in underbarrel_counts and attachable_counts[kind] == 1:
                aliases += (('grenlaunchattach', 'attachengl0101') if kind == 'grenade_launcher'
                            else ('attachbl0101',))
            slots.append(('Attach', f'{kind}:{identifier.casefold()}:attach', f'{identifier} attach', aliases))
            if kind == 'scope':
                native_scope = [name for name in donors if normalized(name) in aliases]
        if kind == 'scope':
            tokens = _scope_tokens(identifier, native_scope[0] if len(native_scope) == 1 else '',
                                   item.existing_sid if item.use_existing else item.template_sid)
            slots.append(('Idle', f'scope:{identifier.casefold()}:aim', f'{identifier} firing aim pose (Optional)',
                          tuple(alias for token in sorted(tokens) for alias in (
                              f'idleaimscope{token}', f'idleaim{token}scope', f'scope{token}aim'))))
        if kind in {'grenade_launcher', 'shotgun'}:
            for family, suffix, label in (
                    ('Idle', 'idle', 'idle'), ('Idle', 'active_idle', 'active idle'),
                    ('Fire', 'shoot', 'shoot'), ('Reload', 'module_reload', 'module reload'),
                    ('Reload', 'reload', 'weapon reload override (Optional)'),
                    ('Holster', 'equip', 'equip override (Optional)'),
                    ('Holster', 'unequip', 'unequip override (Optional)'),
                    ('Jam', 'jam', 'clear jam override (Optional)')):
                donor_suffix = 'engl01' if kind == 'grenade_launcher' else 'bl01'
                prefix = {'idle': 'idle', 'active_idle': 'idleactive', 'shoot': 'shoot',
                          'module_reload': 'reload', 'reload': 'reloadmagdefault',
                          'equip': 'equip', 'unequip': 'unequip', 'jam': 'breakbullet'}[suffix]
                aliases = (f'{prefix}{donor_suffix}01',) if underbarrel_counts[kind] == 1 else ()
                if kind == 'grenade_launcher' and underbarrel_counts[kind] == 1 and suffix != 'reload':
                    aliases += (f'grenlaunch{prefix}', f'{prefix}grenlauncher')
                slots.append((family, f'{kind}:{identifier.casefold()}:{suffix}', f'{identifier} {label}', aliases))
            if kind == 'shotgun':
                aliases = ('reloadbl01tactical01',) if underbarrel_counts[kind] == 1 else ()
                slots.append(('Reload', f'{kind}:{identifier.casefold()}:module_tactical_reload',
                              f'{identifier} module tactical reload', aliases))
    return slots


def _action_signature(action):
    channels = []
    for slot in action.slots:
        counts = []
        for layer in action.layers:
            for strip in layer.strips:
                bag = strip.channelbag(slot)
                counts.append(len(bag.fcurves) if bag else 0)
        channels.append((slot.identifier, tuple(counts)))
    return action.as_pointer(), action.name, tuple(channels)


def _refresh_signature(scene, rig):
    cfg, settings = scene.arsenal_cfg, scene.stalker2_animation_importer
    return (
        rig.as_pointer(), settings.animation_root, settings.weapon_name, scene.arsenal_families.edit_event_timing,
        tuple(sorted(cfg.fire_modes)),
        tuple((item.name, item.kind, item.use_existing, item.existing_sid, item.template_sid, item.preinstalled)
              for item in cfg.attachments),
        tuple((item.name, item.use_existing, item.existing_sid, item.preinstalled) for item in cfg.magazines),
        tuple((item.attachments, item.integral_silencer) for item in cfg.upgrades),
        tuple(_action_signature(action) for action in bpy.data.actions
              if not action.is_action_legacy and not action.get(export.importer.ACTION_MARKER)
              and not action.get('arsenal_generated_variant')),
    )


def request_refresh(scene, rig):
    """Schedule a refresh outside UI drawing, coalescing changes to the same scene."""
    state = scene.arsenal_families
    if not state.initialized or not state.enabled or rig is None:
        return
    scene_id, rig_id = scene.as_pointer(), rig.as_pointer()
    if _snapshots.get(scene_id) == _refresh_signature(scene, rig) or scene_id in _pending:
        return

    def run():
        _pending.pop(scene_id, None)
        current_scene = next((item for item in bpy.data.scenes if item.as_pointer() == scene_id), None)
        if current_scene is None or not hasattr(current_scene, 'arsenal_families'):
            return None
        current_rig = next((obj for obj in current_scene.objects if obj.as_pointer() == rig_id), None)
        if current_rig is None or active_state(current_scene) is None:
            return None
        signature = _refresh_signature(current_scene, current_rig)
        if _snapshots.get(scene_id) != signature:
            try:
                scan_and_refresh(current_scene, current_rig)
            except (OSError, ValueError, RuntimeError) as error:
                _snapshots[scene_id] = signature
                current_scene.arsenal_families.summary = f'Action mapping refresh failed: {error}'
                print('[Arsenal] ' + current_scene.arsenal_families.summary)
            for window in bpy.context.window_manager.windows:
                for area in window.screen.areas:
                    if area.type == 'VIEW_3D':
                        area.tag_redraw()
        return None

    bpy.app.timers.register(run, first_interval=0.2)
    _pending[scene_id] = run


@persistent
def _reset_refresh_state(_unused):
    for timer in _pending.values():
        if bpy.app.timers.is_registered(timer):
            bpy.app.timers.unregister(timer)
    _snapshots.clear()
    _pending.clear()


def register_handlers():
    if _reset_refresh_state not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_reset_refresh_state)


def unregister_handlers():
    _reset_refresh_state(None)
    if _reset_refresh_state in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_reset_refresh_state)


def refresh(scene, rig, pairs):
    """Reconcile slot definitions without overwriting artist assignments."""
    state, cfg = scene.arsenal_families, scene.arsenal_cfg
    actions = export.exportable_actions(rig)
    donors = [pair[0] for pair in pairs]
    matches = {}
    canonical_matches = {}
    by_name = {}
    for action in actions:
        matches.setdefault(normalized(action.name), []).append(action)
        canonical_matches.setdefault(canonical(action.name), []).append(action)
        by_name.setdefault(action.name.casefold(), []).append(action)
    for section_name in FAMILIES:
        if state.sections.get(section_name) is None:
            section = state.sections.add()
            section.name = section_name
    for slot in state.slots:
        slot.active = False

    def put(key, family, label, target='', aliases=()):
        slot = state.slots.get(key)
        if slot is None:
            slot = state.slots.add()
            slot.name = slot.key = key
        slot.family, slot.label, slot.target, slot.active = family, label, target, True
        slot.optional = (key in {'core:reload_start', 'core:inspect'}
                         or key.startswith('configured:scope:') and key.endswith(':aim')
                         or key.startswith(('configured:grenade_launcher:', 'configured:shotgun:'))
                         and key.endswith((':reload', ':equip', ':unequip', ':jam')))
        legacy = state.slots.get('donor:' + target.casefold()) if target else None
        if not slot.legacy_checked:
            if not slot.overridden and legacy and legacy.overridden:
                slot.action = legacy.action
                slot.overridden = True
            slot.legacy_checked = True
        if not slot.overridden:
            exact = [action for action in by_name.get(target.casefold(), ()) if action.name == target]
            candidates = (exact or by_name.get(target.casefold(), ()) or
                          [action for alias in aliases for action in matches.get(alias, [])])
            if not candidates and target:
                candidates = canonical_matches.get(canonical(target), [])
            unique = {action.as_pointer(): action for action in candidates}
            slot.action = next(iter(unique.values())) if len(unique) == 1 else None
            slot.overridden = False
        return slot

    used = set()
    for family, key, label, aliases in CORE:
        candidates = [name for name in donors if normalized(name) in aliases]
        target = candidates[0] if len(candidates) == 1 else ''
        if target:
            used.add(target.casefold())
        put('core:' + key, family, label, target, aliases)
    start_index = state.slots.find('core:reload_start')
    remove_index = state.slots.find('core:remove_mag')
    if start_index > remove_index:
        state.slots.move(start_index, remove_index)
    inspect_donors = [name for name in donors if normalized(name) in ('inspect', 'inspect01')]
    exact_inspect = [name for name in inspect_donors if name.casefold() == 'inspect']
    inspect_target = (exact_inspect[0] if len(exact_inspect) == 1 else
                      inspect_donors[0] if len(inspect_donors) == 1 else '')
    if inspect_target:
        used.add(inspect_target.casefold())
    for name in donors:
        family = family_for(name)
        if family and name.casefold() not in used and not derived_name(name, scene) and family not in {'Fire Mode', 'Attach'}:
            put('donor:' + name.casefold(), family, label_for(name), name, (normalized(name),))
    for family, key, label, aliases in _configured_slots(cfg, donors):
        matching = [name for name in donors if normalized(name) in aliases]
        target = matching[0] if len(matching) == 1 else ''
        put('configured:' + key, family, label, target, aliases)
        if target:
            donor_slot = state.slots.get('donor:' + target.casefold())
            if donor_slot and not donor_slot.overridden:
                donor_slot.active = False
    modes = [(key, label) for key, label, _description, _value in FIRE_MODES if key in cfg.fire_modes]
    if len(modes) > 1:
        for (source, source_label), (target, target_label) in zip(modes, modes[1:] + modes[:1]):
            matching = [name for name in donors if fire_mode_pair(name) == (source, target, False)]
            if not matching:
                matching = [name for name in donors if (pair := fire_mode_pair(name)) and
                            pair[0] == source and not pair[2] and pair[1] not in cfg.fire_modes]
            put(f'fire_mode:{source}:{target}', 'Fire Mode',
                f'Switch from {source_label} to {target_label}',
                matching[0] if len(matching) == 1 else '')
            state.slots.move(state.slots.find(f'fire_mode:{source}:{target}'), len(state.slots) - 1)
    put('core:inspect', 'Inspect', 'Inspect (optional)', inspect_target or 'inspect', ('inspect', 'inspect01'))
    state.initialized = True
    state.generate_recipes = True
    state.include_inspect = bool(state.slots['core:inspect'].action)
    state.summary = 'Author the inputs; derived outputs are generated automatically. Reload Start and Inspect are optional.'
    _snapshots[scene.as_pointer()] = _refresh_signature(scene, rig)


def scan_and_refresh(scene, rig):
    settings = scene.stalker2_animation_importer
    root = bpy.path.abspath(settings.animation_root).strip()
    if not root or not settings.weapon_name.strip():
        raise ValueError('Choose an exported-files folder and donor weapon before refreshing.')
    pairs, _player, _weapon, ambiguous = export.importer._scan_library(root, settings.weapon_name.strip())
    refresh(scene, rig, pairs)
    refresh_timelines(scene, pairs)
    if ambiguous:
        scene.arsenal_families.summary = 'Ambiguous donor names were omitted: ' + ', '.join(ambiguous)


@dataclass(frozen=True)
class PlannedAssignment:
    name: str
    source: bpy.types.Action


@dataclass(frozen=True)
class PlannedStages:
    name: str
    sources: tuple
    fallback: bool = False
    reference: bpy.types.Action | None = None
    timeline: ARSENAL_RecipeTimeline | None = None


@dataclass(frozen=True)
class PlannedPose:
    name: str
    sources: tuple
    blend_in: float = 0
    blend_out: float = 0
    stage_count: int = 0
    fallback: bool = False
    timeline: ARSENAL_RecipeTimeline | None = None


@dataclass(frozen=True)
class PlannedTransition:
    name: str
    sources: tuple


def fire_mode_pair(name):
    text = canonical(name)
    aimed = 'aim' in text
    match = re.fullmatch(r'(?:changelevel|firetype)([a-z]+)to([a-z]+)', text.replace('aim', ''))
    modes = {'single': 'SemiAutomatic', 'semiautomatic': 'SemiAutomatic',
             'semi': 'Queue', 'queue': 'Queue', 'burst': 'Queue',
             'auto': 'Automatic', 'automatic': 'Automatic'}
    if match and match[1] in modes and match[2] in modes:
        return modes[match[1]], modes[match[2]], aimed
    return None


def transition_inputs(name):
    poses = {'idle': 'idle', 'idleaim': 'idle_aim', 'aim': 'idle_aim',
             'offsetaim': 'canted', 'offsetaim01': 'canted', 'offsetaimidle': 'canted',
             'offsetaimidle01': 'canted'}
    tokens = canonical(name).split('to')
    if len(tokens) == 2 and all(token in poses for token in tokens):
        return tuple('core:' + poses[token] for token in tokens)
    return None


def aimed_input(name):
    text = canonical(name)
    if 'aim' not in text or 'engl' in text or re.search(r'bl\d', text):
        return None
    if text.startswith('emptyclick'):
        return 'core:empty_click'
    if text.startswith('shoot'):
        return 'core:shoot_end' if text.startswith('shootend') or text.endswith('end') else 'core:shoot'
    pair = fire_mode_pair(name)
    if pair and pair[2]:
        return f'fire_mode:{pair[0]}:{pair[1]}'
    return None


def _aimed_key(scene, name):
    key = aimed_input(name)
    pair = fire_mode_pair(name)
    slot = scene.arsenal_families.slots.get(key) if key else None
    if key and pair and not (slot and slot.active):
        matches = [slot.key for slot in scene.arsenal_families.slots if slot.active
                   and slot.family == 'Fire Mode' and fire_mode_pair(slot.target) == (*pair[:2], False)]
        return matches[0] if len(matches) == 1 else None
    return key


def _scope_pose_key(scene, tag, name):
    matches = []
    tags = _scope_tokens(tag)
    for slot in scene.arsenal_families.slots:
        if not slot.active or not slot.key.startswith('configured:scope:') or not slot.key.endswith(':aim'):
            continue
        identifier = slot.key.split(':')[2]
        attach = scene.arsenal_families.slots.get(f'configured:scope:{identifier}:attach')
        items = [item for item in scene.arsenal_cfg.attachments if item.kind == 'scope' and (
            item.existing_sid if item.use_existing and item.existing_sid else item.name).casefold() == identifier]
        sid = (items[0].existing_sid if items[0].use_existing else items[0].template_sid) if len(items) == 1 else ''
        if tags & _scope_tokens(identifier, attach.target if attach and attach.active else '', sid):
            matches.append(slot)
    if any(slot.action for slot in matches):
        if len(matches) != 1:
            raise ValueError(f'{name}: multiple configured scopes match native scope tag "{tag}". '
                             'A shared native output cannot use different scope poses.')
        return matches[0].key
    return 'core:idle_aim'


def _pose_keys(scene, name):
    motion = _aimed_key(scene, name)
    if not motion:
        return None
    target = 'core:canted' if 'offsetaim' in canonical(name) or 'cantedaim' in canonical(name) else 'core:idle_aim'
    text = canonical(name).removesuffix('end')
    suffix = re.sub(r'^(?:shoot|emptyclick)aim', '', text)
    if suffix != text and 'scope' in suffix:
        target = _scope_pose_key(scene, suffix, name)
    return motion, 'core:idle', target


def magazine_recipe(name):
    text = canonical(name)
    if 'engl' in text or re.search(r'bl\d', text):
        return None
    if text.startswith('reload'):
        operation = 'reload'
        role = text.removeprefix('reload').replace('renewal', '').replace('tactical', '')
        stages = ('insert_mag',) if 'renewal' in text else (
            ('remove_mag', 'insert_mag') if 'tactical' in text else ('remove_mag', 'insert_mag', 'bolt_rack'))
    elif text.startswith(('attachmag', 'detachmag')) or text.startswith('mag') and text.endswith(('attach', 'detach')):
        operation = 'attach' if 'attach' in text else 'detach'
        role = text.replace(operation, '')
        stages = ('insert_mag',) if operation == 'attach' else ('remove_mag',)
    else:
        return None
    role = role.removeprefix('gl').removeprefix('mag') or 'default'
    if role == 'base':
        role = 'default'
    if role not in {'default', 'extended', 'increased', 'large', 'huge'}:
        return None
    return role, stages


def _state_output(name):
    text = canonical(name)
    if text.startswith('reloadgl'):
        return 'grenade_launcher', 'reload' + text.removeprefix('reloadgl')
    match = re.fullmatch(r'(.+?)(engl01|bl01|grenlauncher|grenlaunch)', text)
    if not match:
        return None
    base = match[1]
    if base in {'attach', 'detach'} or not base.startswith(('reloadmag', 'attach', 'detach', 'breakbullet', 'melee',
                            'equip', 'unequip', 'switchon', 'switchoff')):
        return None
    return ('shotgun' if match[2] == 'bl01' else 'grenade_launcher'), base


def _state_inputs(scene, kind, role='idle'):
    slots = [slot.key for slot in scene.arsenal_families.slots if slot.active
             and slot.key.startswith(f'configured:{kind}:') and slot.key.endswith(':' + role)]
    return ('core:idle', slots[0] if len(slots) == 1 else f'configured:{kind}:missing-or-ambiguous:{role}')


def _configured_state(scene, kind):
    return any(item.kind == kind for item in scene.arsenal_cfg.attachments)


def _transition_keys(scene, name):
    keys = transition_inputs(name)
    scoped = _scoped_transition(name)
    if not keys and scoped:
        forward, tag = scoped
        aim = _scope_pose_key(scene, tag, name)
        return ('core:idle', aim) if forward else (aim, 'core:idle')
    state = _state_output(name)
    if keys or not state or not _configured_state(scene, state[0]):
        return keys
    kind, base = state
    if base not in {'switchon', 'switchoff'}:
        return None
    inactive = _state_inputs(scene, kind)[1]
    active = _state_inputs(scene, kind, 'active_idle')[1]
    return (inactive, active) if base == 'switchon' else (active, inactive)


def _scoped_transition(name):
    tokens = canonical(name).split('to')
    if len(tokens) != 2:
        return None
    for forward, idle, aim in ((True, tokens[0], tokens[1]), (False, tokens[1], tokens[0])):
        if idle == 'idle' and aim.startswith(('aim', 'idleaim')) and 'scope' in aim:
            return forward, aim.removeprefix('idleaim').removeprefix('aim')
    return None


def _state_motion_keys(scene, name):
    state = _state_output(name)
    if not state or not _configured_state(scene, state[0]):
        return None
    kind, base = state
    if magazine_recipe(base) or base in {'switchon', 'switchoff'}:
        return None
    matches = [slot.key for slot in scene.arsenal_families.slots if slot.active and slot.target
               and canonical(slot.target) == base]
    if not matches:
        matches = ['core:' + key for _family, key, _label, aliases in CORE
                   if any(base in {alias, alias.removesuffix('01')} for alias in aliases)]
    motion = matches[0] if len(matches) == 1 else 'authored:' + base
    return (motion, *_state_inputs(scene, kind))


def derived_name(name, scene=None):
    state = _state_output(name)
    return bool(transition_inputs(name) or _scoped_transition(name) or aimed_input(name) or magazine_recipe(name)
                or state and (scene is None or _configured_state(scene, state[0])))


def _stage_keys(scene, name):
    state = _state_output(name)
    if state and not _configured_state(scene, state[0]) and not magazine_recipe(name):
        return None
    recipe = magazine_recipe(state[1] if state else name)
    if not recipe:
        return None
    role, stages = recipe
    _magazines, _default, extended = _magazine_bindings(scene.arsenal_cfg)
    if role != 'default' and extended:
        identifier = extended.existing_sid if extended.use_existing and extended.existing_sid else extended.name
        prefix = f'configured:mag:{identifier.casefold()}:'
    else:
        prefix = 'core:'
    keys = tuple('core:bolt_rack' if stage == 'bolt_rack' else prefix + stage for stage in stages)
    start = scene.arsenal_families.slots.get('core:reload_start')
    if 'bolt_rack' in stages and start and start.active and start.action:
        keys = ('core:reload_start',) + keys
    if state and _configured_state(scene, state[0]):
        keys += _state_inputs(scene, state[0])
    return keys


def _recipe_source(slot):
    return bool(slot and slot.active and slot.action and (
        not slot.target or slot.overridden or slot.action.name.casefold() == slot.target.casefold()))


def grip_slot(scene):
    state = active_state(scene)
    if not state:
        return None
    slots = [slot for slot in state.slots
             if slot.key.startswith('configured:grip:') and _recipe_source(slot)]
    if len({slot.action.as_pointer() for slot in slots}) > 1:
        raise ValueError('Native playback has one shared grip pose per weapon. '
                         'Assign the same action to configured grips or leave unused inputs empty.')
    return slots[0] if slots else None


def timeline_values(timeline):
    values = {'end': timeline.end_frame,
              'stages': [(stage.slot_key, stage.start, stage.end) for stage in timeline.stages]}
    if getattr(timeline, 'customized', False) or any(stage.use_action for stage in timeline.stages):
        values['actions'] = [(stage.action.name if stage.action else '', stage.use_action, stage.enabled)
                             for stage in timeline.stages]
    if any(getattr(stage, 'hold_end_pose', False) for stage in timeline.stages):
        values['hold_end_poses'] = [stage.hold_end_pose for stage in timeline.stages]
    return values


def refresh_timelines(scene, pairs, *, reset=''):
    """Initialize donor-fitted per-output layouts without overwriting existing edits."""
    from . import animation_variants
    state = active_state(scene)
    if state is None:
        return
    for timeline in state.timelines:
        timeline.active = False
    for name, player, weapon in pairs:
        timeline = state.timelines.get(name)
        if not (timeline and timeline.customized) and any(
                slot.active and slot.overridden and slot.target.casefold() == name.casefold()
                and (slot.action or not slot.optional) for slot in state.slots):
            continue
        keys = _stage_keys(scene, name)
        if not keys and not (timeline and timeline.customized):
            continue
        keys = keys or ()
        output_state = _state_output(name)
        if output_state and _configured_state(scene, output_state[0]):
            keys = keys[:-2]
        slots = [state.slots.get(key) for key in keys]
        timeline = state.timelines.get(name)
        references = timeline is not None and any(stage.use_action for stage in timeline.stages)
        if not (timeline and timeline.customized or references) and not all(_recipe_source(slot) for slot in slots):
            continue
        binding = json.dumps([player, weapon, list(keys)])
        if timeline is not None and name != reset:
            timeline.active = True
            try:
                compatible = (json.loads(timeline.binding)[:2] == [player, weapon] if timeline.customized
                              else timeline.binding == binding)
            except (TypeError, ValueError):
                compatible = False
            if not compatible:
                raise ValueError(f'{name}: donor or stage mapping changed; reset its recipe timeline.')
            legacy = [(stage, stage_action(scene, stage)) for stage in timeline.stages if not stage.use_action]
            if any(action is None for _stage, action in legacy):
                raise ValueError(f'{name}: choose an existing Action for every recipe clip.')
            if legacy:
                customized = timeline.customized
                baseline = json.loads(timeline.baseline) if timeline.baseline else None
                for stage, action in legacy:
                    stage.action, stage.use_action = action, True
                timeline.customized = customized
                if baseline is not None:
                    baseline.setdefault('actions', timeline_values(timeline)['actions'])
                    timeline.baseline = json.dumps(baseline)
            if not math.isclose(timeline.fps, 30, abs_tol=0.0001):
                old_baseline = json.loads(timeline.baseline) if timeline.baseline else None
                if timeline.fps <= 0:
                    raise ValueError(f'{name}: invalid recipe frame rate; reset its timeline.')
                length = max(1, round(timeline.end_frame * 30 / timeline.fps))
                ratio = length / timeline.end_frame
                scale_recipe(timeline, length)
                timeline.fps = 30
                if old_baseline:
                    old_baseline['end'] = max(1, round(old_baseline['end'] * ratio))
                    old_baseline['stages'] = [[key, round(start * ratio * 4) / 4, round(end * ratio * 4) / 4]
                                              for key, start, end in old_baseline['stages']]
                    timeline.baseline = json.dumps(old_baseline)
            continue
        # Like paired FBX export, use the actual weapon clip unless it is an idle stand-in.
        pair = (name, player, weapon)
        stand_in = export.importer.stand_in_half(pair)
        donors = [path for kind, path in (('player', player), ('weapon', weapon)) if kind != stand_in]
        if not donors:
            raise ValueError(f'{name}: no real donor clip is available for timeline timing.')
        fps = 30
        seconds = [export.fbx_take_duration(path) for path in donors]
        if any(not math.isclose(value, seconds[0], rel_tol=0, abs_tol=0.0001) for value in seconds[1:]):
            raise ValueError(f'{name}: player and weapon donor durations differ.')
        frames = seconds[0] * fps
        if not math.isclose(frames, round(frames), rel_tol=0, abs_tol=0.01):
            raise ValueError(f'{name}: donor duration is not a whole number of export frames.')
        ranges = animation_variants.fit_stage_layout(
            [float(slot.action.frame_range[1] - slot.action.frame_range[0]) for slot in slots], round(frames))
        if timeline is None:
            timeline = state.timelines.add()
            timeline.name = name
        timeline.stages.clear()
        for index, (key, (start, end)) in enumerate(zip(keys, ranges)):
            stage = timeline.stages.add()
            stage.slot_key, stage.start, stage.end = key, start, end
            stage.action, stage.use_action = slots[index].action, True
            stage.visual_track = index % 2
        timeline.customized = False
        timeline.end_frame, timeline.fps = round(frames), fps
        timeline.donor_duration, timeline.binding, timeline.active = seconds[0], binding, True
        timeline.baseline = json.dumps(timeline_values(timeline))
        for montage in timeline.montages:
            recipe_events.populate_events(timeline, montage)
    loaded = recipe_events.load_setup_events(scene)
    if loaded:
        state.summary += f' Automatically loaded {loaded} montage event captures; review after custom timing edits.'


def recipe_timing(scene, recipe, *, exporting=True):
    timeline = recipe.timeline
    if timeline is None:
        return {}
    if not math.isclose(timeline.fps, scene.render.fps / scene.render.fps_base, rel_tol=0, abs_tol=0.0001):
        raise ValueError(f'{recipe.name}: donor frame rate changed; recipes require 30 FPS. '
                         'Export the donor animation library at 30 FPS.')
    keys = _stage_keys(scene, recipe.name)
    if isinstance(recipe, PlannedPose):
        keys = keys[:-2] if keys else None
    if not getattr(timeline, 'customized', False) and (
            keys is None or sorted(keys) != sorted(stage.slot_key for stage in timeline.stages)):
        raise ValueError(f'{recipe.name}: stage mapping changed; reset its timeline.')
    if exporting and scene.arsenal_families.edit_event_timing and (
            timeline.montages or json.dumps(timeline_values(timeline)) != timeline.baseline):
        recipe_events.payloads(scene, timeline, require_complete=json.dumps(timeline_values(timeline)) != timeline.baseline)
    stages = sorted((stage for stage in timeline.stages if getattr(stage, 'enabled', True)),
                    key=lambda stage: stage.start)
    return {'layout': [(stage.start, stage.end) for stage in stages],
            'hold_end_poses': [getattr(stage, 'hold_end_pose', False) for stage in stages],
            'end_frame': timeline.end_frame}


def stage_recipes(scene, pairs, occupied, candidates=()):
    state = active_state(scene)
    if not state:
        return [], set()
    planned, consumed = [], set()
    for name, _player, _weapon in pairs:
        timeline = state.timelines.get(name)
        customized = timeline is not None and timeline.customized
        keys = _stage_keys(scene, name) or ()
        if not keys and not customized or name.casefold() in occupied:
            continue
        slots = [state.slots.get(key) for key in keys]
        references = timeline is not None and any(stage.use_action for stage in timeline.stages)
        if not customized and not references and not all(_recipe_source(slot) for slot in slots):
            continue
        output_state = _state_output(name)
        stateful = output_state and _configured_state(scene, output_state[0])
        stages = slots[:-2] if stateful else slots
        magazine = magazine_recipe(output_state[1] if output_state else name)
        fallback = bool(magazine and magazine[0] != 'default' and all(
            key.startswith('core:') for key in (keys[:-2] if stateful else keys)))
        sources = tuple(slot.action if slot else None for slot in slots)
        idle = state.slots.get('core:idle')
        if timeline is not None:
            stage_keys = keys[:-2] if stateful else keys
            if not customized and sorted(stage_keys) != sorted(stage.slot_key for stage in timeline.stages):
                raise ValueError(f'{name}: stage mapping changed; reset its recipe timeline.')
            ordered_stages = sorted((stage for stage in timeline.stages if stage.enabled), key=lambda stage: stage.start)
            ordered = tuple(stage_action(scene, stage) for stage in ordered_stages)
            if not ordered or any(action is None for action in ordered):
                raise ValueError(f'{name}: add at least one clip and choose an existing Action for every clip.')
            sources = ordered + sources[-2:] if stateful else ordered
            if any(action is None for action in sources):
                raise ValueError(f'{name}: assign the required base and aimed poses for this state recipe.')
        planned.append(PlannedPose(name, sources, blend_in=10, blend_out=10,
                                   stage_count=len(sources) - 2, fallback=fallback, timeline=timeline) if stateful
                       else PlannedStages(name, sources, fallback=fallback,
                                          reference=idle.action if _recipe_source(idle) else None,
                                          timeline=timeline))
        consumed.update(keys)
    return planned, consumed


def pose_recipes(scene, pairs, occupied):
    state = active_state(scene)
    if not state:
        return [], set()
    planned, consumed = [], set()
    for name, _player, _weapon in pairs:
        if name.casefold() in occupied:
            continue
        state_keys = _state_motion_keys(scene, name)
        keys = state_keys or _pose_keys(scene, name)
        if not keys:
            continue
        slots = [state.slots.get(key) for key in keys]
        if all(_recipe_source(slot) for slot in slots):
            blend_in, blend_out = (10, 10) if state_keys else (0, 0)
            if state_keys:
                base = _state_output(name)[1]
                if base.startswith('unequip'):
                    blend_out = 0
                elif base.startswith('equip'):
                    blend_in = 0
            planned.append(PlannedPose(name, tuple(slot.action for slot in slots),
                                       blend_in=blend_in, blend_out=blend_out))
            consumed.update(keys)
    return planned, consumed


def transition_recipes(scene, pairs, occupied):
    state = active_state(scene)
    if not state:
        return [], set()
    planned, consumed = [], set()
    for name, _player, _weapon in pairs:
        keys = _transition_keys(scene, name)
        if not keys or name.casefold() in occupied:
            continue
        slots = [state.slots.get(key) for key in keys]
        if all(_recipe_source(slot) for slot in slots):
            planned.append(PlannedTransition(name, tuple(slot.action for slot in slots)))
            consumed.update(keys)
    return planned, consumed


def recipe_warnings(scene, pairs, outputs):
    state = active_state(scene)
    if not state:
        return []
    warnings = []
    for name, _player, _weapon in pairs:
        if name.casefold() in outputs:
            continue
        keys = _transition_keys(scene, name) or _stage_keys(scene, name)
        if not keys and (pose_keys := _state_motion_keys(scene, name) or _pose_keys(scene, name)):
            if pose_keys[0].startswith('fire_mode:') and not state.slots.get(pose_keys[0]):
                continue
            keys = pose_keys
        if keys is not None:
            missing = [state.slots[key].label if state.slots.get(key) else key for key in keys
                       if not _recipe_source(state.slots.get(key))]
            warnings.append(f'{name}: not generated; missing or ambiguous authored inputs: '
                            + (', '.join(missing) or 'magazine mapping'))
    return warnings


def overrides(scene, rig, consumed=(), recipe_outputs=()):
    state = active_state(scene)
    if not state:
        return [], set(), []
    planned, replaced, warnings, warned_missing = [], set(), [], set()
    grip = grip_slot(scene)

    def unsupported(slot):
        return f'{slot.label}: no donor output or verified recipe; assignment was not exported'

    for slot in state.slots:
        if not slot.active:
            reused = slot.target and any(other.active and other.target.casefold() == slot.target.casefold()
                                         and other.action == slot.action for other in state.slots)
            if slot.overridden and slot.action and not reused:
                warnings.append(f'{slot.label}: inactive family slot assignment was not exported')
            continue
        if slot.optional and slot.action is None:
            continue
        if not grip and slot.key.startswith('configured:grip:') and not slot.target and slot.action is None:
            warnings.append(f'{slot.label}: Missing; native grip pose was not exported or rebound')
            continue
        if slot.family == 'Fire Mode' and not slot.target:
            warnings.append(f'{slot.label}: no unambiguous native donor output; switch was not exported')
            continue
        if slot.family == 'Fire Mode' and slot.target and fire_mode_pair(slot.target) != (
                *slot.key.split(':')[1:], False):
            warnings.append(f'{slot.label}: uses native outgoing donor "{slot.target}"; '
                            'verify the configured fire-mode cycle in game')
        if grip and not slot.target and slot.key.startswith('configured:grip:') and slot.action == grip.action:
            if slot == grip:
                planned.append(PlannedAssignment('idle_grip', slot.action))
                replaced.add('idle_grip')
            continue
        if not slot.overridden:
            if (slot.target and slot.action is None and slot.target.casefold() not in warned_missing
                    and slot.target.casefold() not in recipe_outputs):
                warnings.append(f'{slot.target}: no matched action; donor output was not exported')
                warned_missing.add(slot.target.casefold())
            elif slot.action and not slot.target and slot.key not in consumed:
                warnings.append(unsupported(slot))
            elif slot.action and slot.target and slot.action.name.casefold() != slot.target.casefold():
                warnings.append(f'{slot.target}: matched {slot.action.name} but not exported under that name; '
                                'confirm the assignment in Action Mapping')
            continue
        if not slot.target:
            if slot.key not in consumed:
                warnings.append(unsupported(slot))
            continue
        name = slot.target.casefold()
        if name in replaced:
            raise ValueError(f'Multiple family slots target "{slot.target}".')
        replaced.add(name)
        if slot.action is None:
            warnings.append(f'{slot.target}: skipped because its family slot is Missing')
            continue
        from . import animation_variants
        animation_variants.slot_for(slot.action, rig)
        planned.append(PlannedAssignment(slot.target, slot.action))
    return planned, replaced, warnings


CLASSES = (*recipe_events.CLASSES, ARSENAL_FamilySlot, ARSENAL_FamilySection, ARSENAL_RecipeStage,
           ARSENAL_RecipeTimeline, ARSENAL_FamilyState)
