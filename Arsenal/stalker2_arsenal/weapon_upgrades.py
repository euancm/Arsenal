"""Mod-owned upgrade trees seeded from verified base-game CFG defaults."""
import json
import math
import os
import re

from .weapon_presets import PRESETS

with open(os.path.join(os.path.dirname(__file__), 'resources', 'upgrade_defaults.json'), encoding='utf-8') as handle:
    DEFAULTS = json.load(handle)

EFFECT_ITEMS = tuple((sid, f'{value["Type"].split("::")[-1]}: {sid}',
                      f'Base values: {value["ValueMin"]} to {value["ValueMax"]}', value['enum_id'])
                     for sid, value in DEFAULTS['effects'].items())
NON_NUMERIC = {'FlagEffect', 'ChangeCaliber', 'ChangeAmmoTypes', 'ChangeFireTypes', 'ChangeWeaponPattern'}
EFFECT_HELP = {
    'DispersionAimModifier': ('Aimed Spread', 'Changes bullet spread while aiming down sights; negative tightens the group.'),
    'AimingMovementSpeed': ('Aiming Movement Speed', 'Changes movement speed while aiming; positive means faster movement.'),
    'AimingTime': ('Aim Transition Time', 'Changes the time needed to aim down sights; negative means faster aiming.'),
    'MaxDurability': ('Maximum Durability', 'Changes maximum item durability; positive increases its durability pool.'),
    'ArmorPiercing': ('Armour Penetration', 'Changes the ability to penetrate armour; positive increases penetration.'),
    'BulletDropLength': ('Bullet Drop Distance', 'Changes the distance before bullet drop takes effect; positive extends that distance.'),
    'FlagEffect': ('Feature Flag', 'Enables the feature named by the base effect, such as switching to canted aim.'),
    'ChangeAmmoTypes': ('Ammunition Types', 'Replaces compatible ammunition with the list defined by the selected base effect.'),
    'ChangeCaliber': ('Calibre Conversion', 'Changes calibre using the selected base effect; compatible ammunition and hardware must also match.'),
    'ChangeFireTypes': ('Fire Modes', 'Changes available firing modes to those defined by the selected base effect.'),
    'ChangeWeaponPattern': ('Weapon Pattern', 'Switches weapon behaviour to the pattern defined by the selected base effect.'),
    'CoverPiercing': ('Cover Penetration', 'Changes the ability to shoot through cover; positive increases penetration.'),
    'MinBulletDistanceDamage': ('Damage Falloff Distance', 'Changes the distance at which bullet damage starts falling off; positive extends that distance.'),
    'BaseDamage': ('Damage', 'Changes base bullet damage; positive increases damage.'),
    'DispersionPerIterationRadiusExtension': ('Spread Growth Per Shot', 'Changes how much bullet spread grows with each shot; negative reduces growth.'),
    'DispersionMaxRadiusExtension': ('Maximum Spread Growth', 'Changes the maximum extra spread reached during sustained fire; negative lowers the cap.'),
    'Dispersion': ('Spread', 'Changes bullet dispersion; negative tightens the group.'),
    'DispersionOffsetAimModifier': ('Canted Aim Spread', 'Changes bullet spread in canted aim; negative tightens the group.'),
    'DurabilityDamagePerShot': ('Wear Per Shot', 'Changes durability damage caused by each shot; negative reduces wear.'),
    'IdleSwayYModifier': ('Vertical Sway', 'Changes vertical weapon sway while idle; negative reduces sway.'),
    'EffectiveFireDistance': ('Effective Range', 'Changes effective firing distance; positive extends range.'),
    'HideEquipmentTime': ('Holster Time', 'Changes the time needed to put the weapon away; negative means faster holstering.'),
    'HoldBreathDrain': ('Hold Breath Stamina Drain', 'Changes stamina consumption while holding breath; negative reduces consumption.'),
    'IdleSwayXModifier': ('Horizontal Sway', 'Changes horizontal weapon sway while idle; negative reduces sway.'),
    'BulletSpeedSlowdown': ('Bullet Slowdown', 'Changes projectile speed loss; negative reduces slowdown, retaining speed for longer.'),
    'Recoil': ('Recoil', 'Changes weapon kick when firing; negative reduces recoil and positive increases it.'),
    'RecoilRadiusNormalizationInterval': ('Recoil Recovery Interval', 'Changes the interval for recoil to settle; negative means faster recovery.'),
    'ShowEquipmentTime': ('Draw Time', 'Changes the time needed to draw the weapon; negative means faster drawing.'),
    'WeaponItemWeight': ('Weapon Weight', 'Changes the weight of the weapon item; negative makes it lighter.'),
}
EFFECT_TYPES = sorted({row['Type'].split('::')[-1] for row in DEFAULTS['effects'].values()})
EFFECT_TYPE_ITEMS = tuple((kind, *EFFECT_HELP[kind], index) for index, kind in enumerate(EFFECT_TYPES))
BEHAVIOUR_ITEMS = {
    kind: tuple(entry for entry in EFFECT_ITEMS
                if DEFAULTS['effects'][entry[0]]['Type'].split('::')[-1] == kind)
    for kind in NON_NUMERIC
}


def effect_type(item):
    return DEFAULTS['effects'][item.prototype]['Type'].split('::')[-1]


def get_effect_type(item):
    return EFFECT_TYPES.index(effect_type(item))


def set_effect_type(item, value):
    kind = EFFECT_TYPES[value]
    # Prefer effects actually used by weapon upgrades, rather than similarly named armour effects.
    weapon_effects = {sid for rows in DEFAULTS['templates'].values()
                      for row in rows for sid in row['EffectPrototypeSIDs']}
    candidates = [sid for sid, row in DEFAULTS['effects'].items() if row['Type'].split('::')[-1] == kind]
    item.prototype = min(candidates, key=lambda sid: (sid not in weapon_effects, DEFAULTS['effects'][sid]['enum_id']))
    item.custom = kind not in NON_NUMERIC


def behaviour_items(item, context):
    return BEHAVIOUR_ITEMS.get(effect_type(item), ())


def get_behaviour(item):
    return DEFAULTS['effects'][item.prototype]['enum_id']


def set_behaviour(item, value):
    item.prototype = next(sid for sid, row in DEFAULTS['effects'].items() if row['enum_id'] == value)


def get_effect_value(item):
    return item.value_min


def set_effect_value(item, value):
    item.value_min = item.value_max = value
    item.custom = effect_type(item) not in NON_NUMERIC


def effect_display_changed(item, context):
    if effect_type(item) not in NON_NUMERIC:
        item.custom = True


def get_effect_range(item):
    return item.get('use_range', False) or item.value_min != item.value_max


def set_effect_range(item, value):
    item['use_range'] = value
    if not value:
        item.value_max = item.value_min


def effect_changed(item, context):
    defaults = DEFAULTS['effects'][item.prototype]
    item.percent = defaults['ValueMin'].endswith('%')
    item.value_min = float(defaults['ValueMin'].rstrip('%f'))
    item.value_max = float(defaults['ValueMax'].rstrip('%f'))
    item.beneficial = defaults['Positive'].split('::')[-1]
    item['use_range'] = item.value_min != item.value_max


def tree_changed(cfg, context):
    if not cfg.keep_upgrades and not cfg.upgrade_template:
        seed_tree(cfg)


def seed_tree(cfg):
    cfg.upgrades.clear()
    rows = DEFAULTS['templates'][cfg.setup_template]
    names = {row['sid']: row['sid'].split('_Upgrade_', 1)[1] for row in rows}
    for row in rows:
        item = cfg.upgrades.add()
        item.name = names[row['sid']]
        item.template_sid = row['sid']
        item.base_cost = float(row['BaseCost'].rstrip('f'))
        item.horizontal = int(row['HorizontalPosition'])
        item.vertical = row['VerticalPosition'].split('::')[-1]
        item.target_part = row['UpgradeTargetPart'].split('::')[-1]
        item.modification = row['IsModification'] == 'true'
        item.hidden_without_item = row['HiddenWihoutItem'] == 'true'
        item.required = ', '.join(names[sid] for sid in row['RequiredUpgradePrototypeSIDs'])
        item.blocking = ', '.join(names[sid] for sid in row['BlockingUpgradePrototypeSIDs'])
        item.interchangeable = ', '.join(names[sid] for sid in row['InterchangeableUpgradePrototypeSIDs'])
        item.attachments = ', '.join(row['AttachPrototypeSIDs'])
        item.required_items = ', '.join(row['RequiredItemPrototypeSIDs'])
        item.skills = ', '.join(row['Skills'])
        item.connection_lines = ', '.join(value.split('::')[-1] for value in row['ConnectionLines'])
        for sid in row['EffectPrototypeSIDs']:
            effect = item.effects.add()
            effect.prototype = sid
            effect_changed(effect, None)
    cfg.upgrade_template = cfg.setup_template
    cfg.active_upgrade = 0


def prototype(item):
    for rows in DEFAULTS['templates'].values():
        for row in rows:
            if row['sid'] == item.template_sid:
                return row
    raise RuntimeError(f'Upgrade "{item.name}" has an unknown template: {item.template_sid}.')


def split_ids(value, label):
    ids = [sid.strip() for sid in value.split(',') if sid.strip()]
    if any(not re.fullmatch(r'[A-Za-z0-9_]+', sid) for sid in ids) or len(set(ids)) != len(ids):
        raise RuntimeError(f'{label} must be a comma-separated list of unique IDs.')
    return ids


def collect(info):
    from . import weapon_references
    cfg = info['cfg']
    if getattr(cfg, 'keep_upgrades', True):
        return []
    if not cfg.upgrade_template:
        seed_tree(cfg)
    names = [item.name for item in cfg.upgrades]
    if any(not re.fullmatch(r'[A-Za-z0-9_]+', name) for name in names) \
            or len({name.casefold() for name in names}) != len(names):
        raise RuntimeError('Upgrade IDs must be unique and contain only letters, digits and underscores.')
    mapping = {name: f'Gun{info["weapon_id"]}_Upgrade_{name}' for name in names}
    base_rows = DEFAULTS['templates'].get(info['cfg'].setup_template, ())
    base_aliases = {}
    for row in base_rows:
        base_name = row['sid'].split('_Upgrade_', 1)[1]
        base_aliases[row['sid']] = row['sid']
        base_aliases[base_name] = row['sid']
    result, graph = [], {}
    for item in cfg.upgrades:
        base = prototype(item)
        values = {}
        custom_prerequisites = []
        for attr in ('required', 'blocking', 'interchangeable'):
            refs = weapon_references.upgrade_refs(cfg, getattr(item, attr), f'{item.name} {attr}')
            resolved = []
            for ref in refs:
                if ref == item.name:
                    raise RuntimeError(
                        f'Upgrade "{item.name}" {attr} cannot reference itself. '
                        'Use another custom ID or a base-donor upgrade SID.')
                if ref not in mapping and ref not in base_aliases:
                    raise RuntimeError(
                        f'Upgrade "{item.name}" {attr} contains unknown upgrade ID "{ref}". '
                        'Use a custom upgrade ID or a base-donor upgrade SID shown in the seeded tree.')
                resolved.append(ref)
                if attr == 'required' and ref in names:
                    custom_prerequisites.append(ref)
            values[attr] = resolved
            if len(set(resolved)) != len(resolved):
                raise RuntimeError(f'Upgrade "{item.name}" {attr} selects the same upgrade more than once.')
        if set(values['required']) & set(values['blocking']):
            raise RuntimeError(f'Upgrade "{item.name}" requires an upgrade it also blocks.')
        graph[item.name] = custom_prerequisites
        for attr in ('required_items', 'skills'):
            values[attr] = split_ids(getattr(item, attr), f'{item.name} {attr}')
        values['attachments'] = weapon_references.attachment_refs(
            info, item.attachments, f'Upgrade "{item.name}" attachments',
            allow_external=item.allow_external, native=base['AttachPrototypeSIDs'])
        weapon_references.hide_targets(info, item.replace_default_mesh, item.name + ' replaces')
        if item.integral_silencer and not (
                any(weapon_references.DONORS.get(sid) == 'Silencer' for sid in values['attachments'])
                or any(attachment['sid'] in values['attachments'] and attachment['kind'] == 'silencer'
                       for attachment in info.get('attachments', ()))):
            raise RuntimeError(f'Upgrade "{item.name}": Integral Silencer requires an installed '
                               'Silencer attachment with a real silencer behaviour donor.')
        lines = split_ids(item.connection_lines, f'{item.name} connection lines')
        if any(line not in ('None', 'Top', 'Down') for line in lines):
            raise RuntimeError('Upgrade connection lines must be None, Top or Down.')
        values['connection_lines'] = lines
        for effect in item.effects:
            if effect.prototype not in DEFAULTS['effects']:
                raise RuntimeError(f'Unknown effect for upgrade "{item.name}".')
            if effect.custom:
                if DEFAULTS['effects'][effect.prototype]['Type'].split('::')[-1] in NON_NUMERIC:
                    raise RuntimeError('Caliber, ammo-type, flag, fire-mode and weapon-pattern effects cannot use numerical overrides.')
                if not all(math.isfinite(value) for value in (effect.value_min, effect.value_max)) \
                        or effect.value_min > effect.value_max:
                    raise RuntimeError(f'Upgrade "{item.name}" needs finite effect values with Min <= Max.')
        installed = [attachment for attachment in info.get('attachments', ())
                     if attachment['sid'] in values['attachments']]
        if installed and all(attachment.get('preinstalled') for attachment in installed):
            continue
        result.append({'settings': item, 'sid': mapping[item.name], 'base': base, 'values': values})
    by_name = {row['settings'].name: row for row in result}
    for row in result:
        for attr in ('required', 'blocking', 'interchangeable'):
            disabled = [ref for ref in row['values'][attr] if ref in mapping and ref not in by_name]
            if disabled:
                raise RuntimeError(f'Upgrade "{row["settings"].name}" {attr} references a fitted-by-default '
                                   f'installation upgrade: {", ".join(disabled)}. Remove that relationship.')
    for row in result:
        name = row['settings'].name
        for attr in ('blocking', 'interchangeable'):
            for other in list(row['values'][attr]):
                if other in by_name and name not in by_name[other]['values'][attr]:
                    by_name[other]['values'][attr].append(name)
    for row in result:
        if set(row['values']['required']) & set(row['values']['blocking']):
            raise RuntimeError(f'Upgrade "{row["settings"].name}" requires an upgrade it also blocks.')
        if set(row['values']['blocking']) & set(row['values']['interchangeable']):
            raise RuntimeError(f'Upgrade "{row["settings"].name}" cannot both block and replace '
                               'the same upgrade. Choose blocking or interchangeability, not both.')
    visited = set()

    def visit(name, ancestors):
        if name in ancestors:
            raise RuntimeError('Custom upgrade prerequisites contain a cycle.')
        if name not in visited:
            for other in graph[name]:
                visit(other, {*ancestors, name})
            visited.add(name)

    for name in graph:
        visit(name, set())
    weapon_references.hide_rules(info, result)
    return result


def upgrade_sids(info):
    if info['cfg'].keep_upgrades:
        return PRESETS[info['cfg'].setup_template]['upgrades']
    return [row['sid'] for row in collect(info)]


def laser_upgrade(info):
    if info['cfg'].keep_upgrades:
        return next((sid for sid in upgrade_sids(info) if 'Laser' in sid), None)
    return next((row['sid'] for row in collect(info) if
                 any('Laser' in sid for sid in row['values']['attachments'])), None)


def image_asset(info, item):
    return f'{info["mount"]}/UI/Arsenal/{info["weapon_id"]}/T_upgrade_{info["weapon_id"]}_{item.name}'


def _technician_upgrades(rows):
    bindings = {}
    for row in rows:
        profiles = DEFAULTS['technicians'][row['base']['technician_group']]
        if not profiles:
            raise RuntimeError(
                f'Upgrade "{row["settings"].name}" has no technician registrations for its base '
                f'upgrade "{row["settings"].template_sid}". Choose a base upgrade offered by a technician.')
        for profile, enabled in profiles.items():
            bindings.setdefault(profile, []).append({'sid': row['sid'], 'enabled': enabled})
    return [{'root': profile, 'upgrades': upgrades} for profile, upgrades in sorted(bindings.items())]


def technician_upgrades(info):
    return _technician_upgrades(collect(info))


def files(info):
    from .weapon_cfg import Writer, number

    rows = collect(info)
    if not rows:
        return {}
    _technician_upgrades(rows)
    mapping = {row['settings'].name: row['sid'] for row in rows}
    base_aliases = {}
    for row in DEFAULTS['templates'].get(info['cfg'].setup_template, ()):
        base_aliases[row['sid']] = row['sid']
        base_aliases[row['sid'].split('_Upgrade_', 1)[1]] = row['sid']
    upgrades, effects = Writer(), Writer()

    def array(writer, name, values):
        writer.begin(name, '{bskipref}')
        for index, value in enumerate(values):
            writer.line(f'[{index}] = {value}')
        writer.end()

    for row in rows:
        item, sid, base, values = row['settings'], row['sid'], row['base'], row['values']
        upgrades.begin(sid, f'{{refurl=@BaseGame/UpgradePrototypes.cfg;refkey={item.template_sid}}}')
        upgrades.line(f'SID = {sid}')
        for field, suffix in (('Text', 'name'), ('Hint', 'description')):
            has_text = any(getattr(text, suffix).strip() for text in item.texts)
            upgrades.line(f'{field} = sid_upgrades_{sid}_{suffix}' if has_text else f'{field} = {base[field]}')
        image = image_asset(info, item) if item.image else ''
        upgrades.line(f"Image = Texture2D'{image}.{image.rsplit('/', 1)[-1]}'" if image else f'Image = {base["Image"]}')
        for field, value in (
                ('BaseCost', number(item.base_cost)), ('HorizontalPosition', item.horizontal),
                ('VerticalPosition', f'EUpgradeVerticalPosition::{item.vertical}'),
                ('UpgradeTargetPart', f'EUpgradeTargetPartType::{item.target_part}'),
                ('IsModification', str(item.modification).lower()),
                ('HiddenWihoutItem', str(item.hidden_without_item).lower())):
            upgrades.line(f'{field} = {value}')
        if item.integral_silencer:
            upgrades.line('IsSilencer = true')
        for attr, field in (('required', 'RequiredUpgradePrototypeSIDs'),
                            ('blocking', 'BlockingUpgradePrototypeSIDs'),
                            ('interchangeable', 'InterchangeableUpgradePrototypeSIDs')):
            resolved = [mapping[ref] if ref in mapping else base_aliases.get(ref, ref)
                        for ref in values[attr]]
            array(upgrades, field, resolved)
        if item.replace_default_mesh.strip():
            from . import weapon_references
            _targets, static = weapon_references.hide_targets(
                info, item.replace_default_mesh, item.name + ' replaces')
            if static:
                array(upgrades, 'HideStaticMeshParts', static)
        for attr, field in (('attachments', 'AttachPrototypeSIDs'),
                            ('required_items', 'RequiredItemPrototypeSIDs'), ('skills', 'Skills')):
            refs = values[attr]
            array(upgrades, field, refs)
        array(upgrades, 'ConnectionLines', [f'EConnectionLineState::{value}' for value in values['connection_lines']])
        if not item.keep_restrictions:
            array(upgrades, 'RequiredGlobalVariables', [])
            array(upgrades, 'BlockingGlobalVariables', [])
        refs = []
        for index, effect in enumerate(item.effects):
            effect_sid = f'{sid}_Effect{index + 1}' if effect.custom else effect.prototype
            refs.append(effect_sid)
            if effect.custom:
                effects.begin(effect_sid, f'{{refurl=@BaseGame/EffectPrototypes.cfg;refkey={effect.prototype}}}')
                effects.line(f'SID = {effect_sid}')
                suffix = '%' if effect.percent else ''
                effects.line(f'ValueMin = {number(effect.value_min)}{suffix}')
                effects.line(f'ValueMax = {number(effect.value_max)}{suffix}')
                effects.line(f'Positive = EBeneficial::{effect.beneficial}')
                effects.line(f'ShowUpgradeEffect = {str(effect.show_effect).lower()}')
                effects.line(f'ShowUpgradeEffectValue = {str(effect.show_effect).lower()}')
                effects.end()
        array(upgrades, 'EffectPrototypeSIDs', refs)
        upgrades.end()
    base = os.path.join('GameLite', 'ModGameData', info['mod'])
    return {
        os.path.join(base, 'UpgradePrototypes', f'{info["weapon_id"]}UpgradePrototypes.cfg'): upgrades.text(),
        os.path.join(base, 'EffectPrototypes', f'{info["weapon_id"]}UpgradeEffects.cfg'): effects.text(),
    }


def localization_entries(info):
    from .weapon_cfg import LANGUAGE_MEMBERS

    entries = []
    for row in collect(info):
        for suffix in ('name', 'description'):
            texts = {f'ELocalizationLanguage::{LANGUAGE_MEMBERS[text.language]}':
                     getattr(text, suffix).replace('\\n', '\n')
                     for text in row['settings'].texts if text.language in LANGUAGE_MEMBERS
                     and getattr(text, suffix).strip()}
            if texts:
                entries.append({'SID': f'sid_upgrades_{row["sid"]}_{suffix}',
                                'LanguagesToLocalizedStrings': texts})
    return entries


def export_images(info):
    from .export_unreal import relative, write_texture

    entries = []
    for row in collect(info):
        item = row['settings']
        if item.image:
            if not all(item.image.size) or item.image.channels != 4:
                raise RuntimeError(f'Upgrade "{item.name}" needs a readable RGBA image.')
            asset = image_asset(info, item)
            path = os.path.join(info['output_root'], 'UI', 'Arsenal', info['weapon_id'],
                                asset.rsplit('/', 1)[-1] + '.png')
            write_texture(item.image, path, cache=info.get('asset_cache'), force=info.get('force_export', False))
            entries.append({'file': relative(path, info['output_root']), 'sid': row['sid'],
                            'family': 'upgrade_module', 'asset': asset})
    return entries


def check_export_images(info):
    """Preflight upgrade images and part-hide references before animation export begins."""
    from . import weapon_references
    rows = collect(info)
    weapon_references.hide_rules(info, rows)
    problems = []
    for row in rows:
        item = row['settings']
        if item.image and (not all(item.image.size) or item.image.channels != 4):
            problems.append(
                f'Upgrade "{item.name}" needs a readable RGBA module image; '
                f'got {tuple(item.image.size)} pixels.')
    return problems
