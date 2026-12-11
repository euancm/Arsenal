"""Project-local references and native attachment replacement relationships."""
import re
import uuid

from .weapon_presets import PRESETS

LOCAL_PREFIX = 'arsenal_ref_'
SAFE_ID = re.compile(r'[A-Za-z0-9_]+')
DONORS = {option['sid']: option['kind'] for preset in PRESETS.values()
          for option in preset.get('attachment_options', ())}
FRAMEWORK_PLUGIN = 'PP_weapon_framework'
FRAMEWORK_REFURL = f'@{FRAMEWORK_PLUGIN}/ItemPrototypes.cfg'
FRAMEWORK_TEMPLATES = {
    'barrel': 'PPWF_Barrel',
    'handguard': 'PPWF_Handguard',
    'stock': 'PPWF_Stock',
}
AUTOMATIC_TEMPLATES = {**FRAMEWORK_TEMPLATES, 'grip': 'EN_Grip_1'}


def required_plugins(info):
    return [FRAMEWORK_PLUGIN] if any(
        not item.get('existing_sid') and item['kind'] in FRAMEWORK_TEMPLATES
        for item in info.get('attachments', ())) else []


def split(value, label):
    refs = [part.strip() for part in value.split(',') if part.strip()]
    if any(not SAFE_ID.fullmatch(ref) for ref in refs):
        raise RuntimeError(f'{label}: use comma-separated identifiers, not asset paths.')
    if len(set(refs)) != len(refs):
        raise RuntimeError(f'{label}: duplicate references are not allowed.')
    return refs


def token(item):
    if not item.reference_id:
        item.reference_id = uuid.uuid4().hex
    return LOCAL_PREFIX + item.reference_id


def aliases(item):
    if item is None:
        return set()
    result = {item.name}
    if getattr(item, 'reference_id', ''):
        result.add(LOCAL_PREFIX + item.reference_id)
    return result


def upgrade_refs(cfg, value, label):
    by_ref = {}
    for item in cfg.upgrades:
        for alias in aliases(item):
            if alias in by_ref and by_ref[alias] != item.name:
                raise RuntimeError(f'{label}: duplicate project reference identity; '
                                   'recreate the duplicated upgrade through Add Upgrade.')
            by_ref[alias] = item.name
    return [by_ref.get(ref, ref) for ref in split(value, label)]


def legacy_attachment_reference(item, ref):
    return (item is not None and not item.use_existing and ref.startswith('Gun')
            and bool(SAFE_ID.fullmatch(ref)) and ref.endswith('_Attach' + item.name))


def attachment_matches(items, ref, *, legacy=False):
    matches = [item for item in items if ref == item['sid'] or ref in aliases(item.get('settings'))]
    if not matches and legacy:
        matches = [item for item in items if legacy_attachment_reference(item.get('settings'), ref)]
    return matches


def attachment_refs(info, value, label, *, allow_external=False, native=()):
    items = info.get('attachments', ())
    resolved = []
    for ref in split(value, label):
        matches = attachment_matches(items, ref)
        if not matches:
            matches = [item for item in items if item['template'] == ref]
        if not matches and not allow_external:
            matches = attachment_matches(items, ref, legacy=True)
        if len(matches) > 1:
            raise RuntimeError(f'{label}: "{ref}" is ambiguous; select a specific project attachment.')
        if matches:
            target = matches[0]['sid']
        elif ref in DONORS or ref in native or (allow_external and not ref.startswith(LOCAL_PREFIX)):
            target = ref
        else:
            raise RuntimeError(f'{label}: unknown attachment "{ref}". Choose a project attachment, '
                               'or explicitly allow an external game/mod SID. '
                               'For removed parts, review Attachments > Unlinked Attachment Upgrades.')
        if target in resolved:
            raise RuntimeError(f'{label}: multiple references select the same attachment "{target}".')
        resolved.append(target)
    return resolved


def hide_targets(info, value, label):
    targets, static = [], []
    parts = {socket for _path, socket in info.get('parts', ())}
    parts.update(path.split('.')[-1].rstrip("'") for path, _socket in info.get('parts', ()))
    for ref in split(value, label):
        matches = attachment_matches(info.get('attachments', ()), ref, legacy=ref not in parts)
        if len(matches) == 1:
            item = matches[0]
            if item.get('existing_sid'):
                raise RuntimeError(f'{label}: "{item["name"]}" is referenced, not mod-owned. '
                                   'Use a custom copy to author its hide relationships.')
            targets.append(item['sid'])
        elif ref in parts:
            static.append(ref)
        else:
            raise RuntimeError(f'{label}: unknown or ambiguous part "{ref}". Choose a mod-owned part.')
    if len(set(targets)) != len(targets):
        raise RuntimeError(f'{label}: duplicate replacement targets.')
    return targets, static


def hide_rules(info, rows):
    rules = {}

    def add(value, installed, label):
        targets, _static = hide_targets(info, value, label)
        if targets and not installed:
            raise RuntimeError(f'{label}: select the attachment installed by this upgrade first.')
        for target in targets:
            for sid in installed:
                if target == sid:
                    raise RuntimeError(f'{label}: an attachment cannot hide itself.')
                if sid not in rules.setdefault(target, []):
                    rules[target].append(sid)

    for item in info.get('attachments', ()):
        add(item['settings'].hide_default_mesh, [item['sid']], item['name'] + ' replaces')
    for row in rows:
        add(row['settings'].replace_default_mesh, row['values']['attachments'],
            row['settings'].name + ' replaces')
    return rules


def slot_companions(info, row):
    """Generated framework parts that let a cross-family replacement occupy the default's slot.

    Hide lists only hide 3D meshes, so a Grip or Silencer that replaces a preinstalled Barrel,
    Handguard or Stock leaves that default's inventory/upgrade picture layer drawn. Installing
    an invisible, image-less part of the same framework family evicts the default natively.
    """
    attachments = info.get('attachments', ())
    by_sid = {item['sid']: item for item in attachments}
    installed = [by_sid[sid] for sid in row['values']['attachments'] if sid in by_sid]
    owned = [item for item in installed if not item.get('existing_sid')]
    label = row['settings'].name + ' replaces'
    targets, _static = hide_targets(info, row['settings'].replace_default_mesh, label)
    for item in owned:
        more, _static = hide_targets(info, item['settings'].hide_default_mesh, item['name'] + ' replaces')
        targets += [sid for sid in more if sid not in targets]
    occupied = {item['kind'] for item in installed}
    families = []
    for sid in targets:
        target = by_sid[sid]
        family = target['kind']
        if (family in FRAMEWORK_TEMPLATES and target.get('preinstalled')
                and family not in occupied and all(family != entry[0] for entry in families)):
            families.append((family, target))
    taken = {item['sid'] for item in attachments}
    result = []
    for family, target in families:
        source = next((item for item in owned if item.get('mesh_path')), target)
        sid = f'{row["sid"]}_{family.title()}Slot'
        if sid in taken:
            raise RuntimeError(f'Upgrade "{row["settings"].name}": generated slot part "{sid}" '
                               'collides with an attachment SID.')
        result.append({'sid': sid, 'kind': family, 'template': FRAMEWORK_TEMPLATES[family],
                       'mesh_sid': source['sid'], 'socket': source['socket'],
                       'hidden_by': list(row['values']['attachments']), 'replaces': target['sid']})
    return result


def validate_donor(item, template):
    from .weapon_cfg import ATTACHMENT_KINDS
    framework = FRAMEWORK_TEMPLATES.get(item.kind)
    if framework:
        if template != framework:
            raise RuntimeError(f'Attachment "{item.name}": {item.kind.title()} uses the automatic '
                               f'{framework} framework template, not a native behaviour donor.')
        return
    if template in FRAMEWORK_TEMPLATES.values():
        kind = next(kind for kind, sid in FRAMEWORK_TEMPLATES.items() if sid == template)
        raise RuntimeError(f'Attachment "{item.name}": select Type {kind.title()} to use {template}.')
    expected = next(game for key, _label, game, _number in ATTACHMENT_KINDS if key == item.kind)
    actual = DONORS.get(template)
    if actual is None:
        if not item.allow_external:
            raise RuntimeError(f'Attachment "{item.name}": unknown behaviour donor "{template}". '
                               'Choose a known donor or explicitly allow an external SID.')
    elif item.kind != 'internal' and actual != expected:
        raise RuntimeError(f'Attachment "{item.name}" is {expected} but donor "{template}" is {actual}. '
                           'Choose a matching behaviour donor; Type does not change inherited behaviour.')
