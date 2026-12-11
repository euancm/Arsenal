"""Artist-facing attachment and upgrade editing; CFG generation stays in weapon_cfg."""
import re
from types import SimpleNamespace

import bpy

from . import weapon_references as refs
from . import weapon_upgrades
from .notifications import report
from .weapon_presets import PRESETS


def display_name(item):
    text = item.text_name.strip()
    if not text:
        text = next((entry.name.strip() for entry in item.texts
                     if entry.language == 'en' and entry.name.strip()), '')
    return text or re.sub(r'(?<=[a-z0-9])(?=[A-Z])', ' ', item.name.replace('_', ' '))


def section(layout, cfg, key, title):
    box = layout.box()
    opened = getattr(cfg, 'editor_' + key)
    box.row().prop(cfg, 'editor_' + key, text=title, emboss=False,
                   icon='TRIA_DOWN' if opened else 'TRIA_RIGHT')
    return box.column(align=True) if opened else None


def enable_upgrades(cfg):
    if not cfg.upgrade_template and cfg.upgrades:
        raise RuntimeError('The saved upgrades have no template. Review them in Advanced Editing before continuing.')
    if cfg.keep_upgrades:
        cfg.keep_upgrades = False
    elif not cfg.upgrade_template:
        weapon_upgrades.seed_tree(cfg)


def unique_id(items, name):
    stem = re.sub(r'[^A-Za-z0-9_]', '', name.replace(' ', '')) or 'Attachment'
    used = {item.name.casefold() for item in items}
    value, number = stem, 2
    while value.casefold() in used:
        value = stem + str(number)
        number += 1
    return value


def linked_upgrades(cfg, attachment):
    from .export_animation import weapon_name
    aliases = refs.aliases(attachment)
    if attachment.use_existing:
        aliases.add(attachment.existing_sid.strip())
    else:
        aliases.add(f'Gun{weapon_name(cfg.id_data)}_Attach{attachment.name}')
    aliases.discard('')
    for index, item in enumerate(cfg.upgrades):
        values = {value.strip() for value in item.attachments.split(',') if value.strip()}
        if aliases.intersection(values) or (not item.allow_external and any(
                refs.legacy_attachment_reference(attachment, value) for value in values)):
            yield index, item


def attachment_upgrade_indices(cfg):
    return {index for index, item in enumerate(cfg.upgrades) if item.has_mesh or item.attachments.strip()}


def unlinked_upgrade_indices(cfg):
    linked = {index for attachment in cfg.attachments for index, _item in linked_upgrades(cfg, attachment)}
    return attachment_upgrade_indices(cfg) - linked


def select_upgrade(cfg, index):
    if not 0 <= index < len(cfg.upgrades):
        raise RuntimeError('Select an existing upgrade.')
    cfg.active_upgrade = index
    cfg.editor_tab = 'ATTACHMENTS' if index in attachment_upgrade_indices(cfg) else 'UPGRADES'
    for attachment_index, attachment in enumerate(cfg.attachments):
        if any(linked_index == index for linked_index, _item in linked_upgrades(cfg, attachment)):
            cfg.active_attachment = attachment_index
            break


def add_linked_upgrade(cfg, attachment):
    existing = list(linked_upgrades(cfg, attachment))
    if len(existing) > 1:
        raise RuntimeError('This attachment already has multiple upgrades. Review them before adding another.')
    if existing:
        enable_upgrades(cfg)
        cfg.active_upgrade = existing[0][0]
        return existing[0][1]
    rows = weapon_upgrades.DEFAULTS['templates'][cfg.setup_template]
    if not rows:
        raise RuntimeError('This weapon template has no technician upgrade donors. Choose a template with upgrades.')
    enable_upgrades(cfg)
    target = {'stock': 'Stock', 'barrel': 'Barrel', 'silencer': 'Barrel',
              'handguard': 'Handguard', 'grip': 'Handguard'}.get(attachment.kind, 'Body')
    donor = min(rows, key=lambda row: (
        row['UpgradeTargetPart'].split('::')[-1] != target,
        len(row['RequiredUpgradePrototypeSIDs']) + len(row['BlockingUpgradePrototypeSIDs']),
        len(row['EffectPrototypeSIDs'])))
    name = unique_id(cfg.upgrades, attachment.name)
    target, column, vertical = weapon_upgrades.free_layout_position(layout_items(cfg), target, True)
    item = cfg.upgrades.add()
    item.name, item.template_sid = name, donor['sid']
    item.text_name = display_name(attachment)
    item.target_part, item.horizontal, item.vertical = target, column, vertical
    item.has_mesh = item.modification = True
    item.separate_item = not attachment.technician_only
    item.keep_restrictions = False
    item.attachments = refs.token(attachment)
    item.integral_silencer = attachment.kind == 'silencer' and attachment.technician_only
    cfg.active_upgrade = len(cfg.upgrades) - 1
    return item


def wizard_kind(wizard):
    return wizard.kind if wizard.category == 'other' else wizard.category


def wizard_category_changed(wizard, context):
    from .weapon_cfg import ATTACHMENT_KINDS
    kind = wizard_kind(wizard)
    game = next(game for key, _label, game, _number in ATTACHMENT_KINDS if key == kind)
    options = PRESETS[context.scene.arsenal_cfg.setup_template].get('attachment_options', ())
    option = next((option for option in options if option['kind'] == game), None)
    if option:
        wizard.socket = option['socket']
    elif kind in ('silencer', 'laser'):
        wizard.socket = {'silencer': 'SilencerMuzzleSocket', 'laser': 'LaserSocket'}[kind]
    else:
        names = {entry.socket_name for entry in context.scene.arsenal_sockets.entries}
        wizard.socket = next((name for name in ('jnt_offsetSocket', 'SocketOffset')
                              if not names or name in names), '')
    wizard.template_sid = ''


def wizard_final_step(wizard):
    return 1 if wizard.installation == 'DEFAULT' else 4


def default_donor(cfg, kind):
    from .weapon_cfg import ATTACHMENT_KINDS
    native = next(game for key, _label, game, _number in ATTACHMENT_KINDS if key == kind)
    options = PRESETS[cfg.setup_template].get('attachment_options', ())
    return next((entry['sid'] for entry in options if entry['kind'] == native),
                next((sid for sid, actual in refs.DONORS.items() if actual == native), ''))


def validate_wizard(cfg, step):
    wizard = cfg.attachment_wizard
    kind = wizard_kind(wizard)
    if wizard.installation == 'DEFAULT':
        step = min(step, 1)
    if not wizard.display_name.strip():
        raise RuntimeError('Enter an attachment name.')
    if kind in refs.FRAMEWORK_TEMPLATES and wizard.installation == 'ITEM':
        raise RuntimeError('Structural framework parts must be technician-installed or fitted by default.')
    if wizard.installation == 'UPGRADE' and not weapon_upgrades.DEFAULTS['templates'][cfg.setup_template]:
        raise RuntimeError('This weapon template has no technician upgrade donors. Choose a template with upgrades.')
    if step >= 1:
        if wizard.mesh_object is None or wizard.mesh_object.type != 'MESH':
            raise RuntimeError('Select the attachment mesh.')
        if not refs.SAFE_ID.fullmatch(wizard.socket.strip()):
            raise RuntimeError('Choose a socket name containing letters, digits and underscores.')
        from . import weapon_sockets
        names = {entry.socket_name for entry in cfg.id_data.arsenal_sockets.entries}
        mounts = [wizard.socket.strip()]
        if kind == 'iron_sight':
            mounts.append(wizard.front_socket.strip())
        for name in mounts:
            if names and name not in names:
                raise RuntimeError(weapon_sockets.missing_mount_message(name, names))
        if kind == 'iron_sight' and (wizard.front_object is None or
                                     not refs.SAFE_ID.fullmatch(wizard.front_socket.strip())):
            raise RuntimeError('Iron sights need a front mesh and front socket too.')
        if kind not in refs.AUTOMATIC_TEMPLATES:
            donor = wizard.template_sid.strip() or default_donor(cfg, kind)
            if not donor:
                raise RuntimeError('This category needs a behaviour donor. Enable Advanced Editing to choose one.')
            refs.validate_donor(SimpleNamespace(kind=kind, name=wizard.display_name,
                                                allow_external=wizard.allow_external), donor)
    if step >= 2:
        current = {refs.token(item) for item in cfg.attachments if not item.use_existing}
        if any(choice.selected and choice.value not in current for choice in wizard.replacements):
            raise RuntimeError('A selected replacement was removed. Restart New Attachment to refresh the list.')
    if step >= 3 and wizard.installation != 'UPGRADE' and wizard.effects:
        raise RuntimeError('Gameplay bonuses need Technician Upgrade installation.')
    if step >= 4:
        from . import inventory_images
        for family in ('inventory', 'upgrade'):
            image = getattr(wizard, family + '_image')
            if image and tuple(image.size) != inventory_images.canvas_size(cfg, family):
                raise RuntimeError(f'{family.title()} image must be '
                                   f'{inventory_images.canvas_size(cfg, family)} pixels. Choose an aligned layer.')


def finish_wizard(cfg):
    from . import inventory_images
    validate_wizard(cfg, 4)
    wizard = cfg.attachment_wizard
    if wizard.installation == 'UPGRADE' and not cfg.upgrade_template and cfg.upgrades:
        raise RuntimeError('Review the saved upgrade template in Advanced Editing before creating a linked upgrade.')
    old = (len(cfg.attachments), len(cfg.upgrades), cfg.keep_upgrades, cfg.upgrade_template,
           cfg.active_attachment, cfg.active_upgrade)
    complete = False
    try:
        item = cfg.attachments.add()
        item.name = unique_id(list(cfg.attachments)[:-1], wizard.display_name)
        item.kind = wizard_kind(wizard)
        if wizard.installation != 'DEFAULT':
            item.text_name, item.text_description = wizard.display_name.strip(), wizard.description
        item.template_sid = (refs.AUTOMATIC_TEMPLATES.get(item.kind)
                             or wizard.template_sid.strip() or default_donor(cfg, item.kind))
        item.mesh_object, item.socket = wizard.mesh_object, wizard.socket.strip()
        item.front_object, item.front_socket = wizard.front_object, wizard.front_socket.strip()
        item.preinstalled = wizard.installation == 'DEFAULT'
        item.technician_only = wizard.installation == 'UPGRADE'
        item.cost, item.weight = wizard.cost, wizard.weight
        item.allow_external = wizard.allow_external
        if wizard.installation != 'DEFAULT':
            item.hide_default_mesh = ', '.join(choice.value for choice in wizard.replacements if choice.selected)
            for family in ('inventory', 'upgrade'):
                inventory_images.assign_image(item, family + '_image', getattr(wizard, family + '_image'))
        if wizard.installation == 'UPGRADE':
            upgrade = add_linked_upgrade(cfg, item)
            upgrade.base_cost = wizard.cost
            upgrade.text_description = wizard.description
            for source in wizard.effects:
                effect = upgrade.effects.add()
                effect.prototype = source.prototype
                for field in ('percent', 'value_min', 'value_max', 'beneficial', 'auto_benefit', 'show_effect', 'custom'):
                    setattr(effect, field, getattr(source, field))
        cfg.active_attachment = len(cfg.attachments) - 1
        cfg.editor_tab = 'ATTACHMENTS'
        cfg.wizard_open = False
        complete = True
        return item
    finally:
        if not complete:
            while len(cfg.attachments) > old[0]:
                cfg.attachments.remove(len(cfg.attachments) - 1)
            while len(cfg.upgrades) > old[1]:
                cfg.upgrades.remove(len(cfg.upgrades) - 1)
            cfg.keep_upgrades, cfg.upgrade_template = old[2:4]
            cfg.active_attachment, cfg.active_upgrade = old[4:6]


class ARSENAL_OT_AttachmentWizard(bpy.types.Operator):
    bl_idname = 'object.arsenal_attachment_wizard'
    bl_label = 'New Attachment'
    bl_description = 'Create an attachment with mesh and socket setup, plus replacement rules, images and technician bonuses when needed'
    bl_options = {'REGISTER', 'UNDO'}
    action: bpy.props.EnumProperty(items=[(value, value.title(), '') for value in (
        'START', 'NEXT', 'BACK', 'FINISH', 'CANCEL', 'ADD_EFFECT', 'REMOVE_EFFECT')])

    def execute(self, context):
        cfg = context.scene.arsenal_cfg
        wizard = cfg.attachment_wizard
        try:
            if self.action == 'START':
                cfg.property_unset('attachment_wizard')
                wizard = cfg.attachment_wizard
                wizard_category_changed(wizard, context)
                wizard.replacements.clear()
                for item in cfg.attachments:
                    if not item.use_existing:
                        choice = wizard.replacements.add()
                        choice.name, choice.value = display_name(item), refs.token(item)
                cfg.editor_tab, cfg.wizard_open = 'ATTACHMENTS', True
            elif not cfg.wizard_open:
                raise RuntimeError('Start New Attachment first.')
            elif self.action == 'CANCEL':
                cfg.wizard_open = False
            elif self.action == 'NEXT':
                validate_wizard(cfg, wizard.step)
                wizard.step = min(wizard_final_step(wizard), wizard.step + 1)
            elif self.action == 'BACK':
                wizard.step = max(0, min(wizard.step, wizard_final_step(wizard)) - 1)
            elif self.action == 'FINISH':
                finish_wizard(cfg)
            elif self.action == 'ADD_EFFECT':
                effect = wizard.effects.add()
                effect.effect_type = 'Recoil'
                effect.value = -5
                wizard.active_effect = len(wizard.effects) - 1
            elif self.action == 'REMOVE_EFFECT':
                if not 0 <= wizard.active_effect < len(wizard.effects):
                    raise RuntimeError('Select an effect to remove.')
                wizard.effects.remove(wizard.active_effect)
                wizard.active_effect = max(0, wizard.active_effect - 1)
        except (RuntimeError, ValueError, OSError) as error:
            report(self, {'ERROR'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class ARSENAL_OT_UpgradeEditor(bpy.types.Operator):
    bl_idname = 'object.arsenal_upgrade_editor'
    bl_label = 'Edit Upgrades'
    bl_description = 'Edit or extend existing weapon upgrades, link a part, or reorder the selected editor entry without changing its identity'
    bl_options = {'REGISTER', 'UNDO'}
    action: bpy.props.EnumProperty(items=[(value, value.title(), '') for value in (
        'EDIT', 'LINK', 'SELECT', 'ATTACHMENT_UP', 'ATTACHMENT_DOWN', 'UPGRADE_UP', 'UPGRADE_DOWN',
        'SILENCER')])
    index: bpy.props.IntProperty(default=-1)

    def execute(self, context):
        cfg = context.scene.arsenal_cfg
        try:
            if self.action == 'EDIT':
                enable_upgrades(cfg)
            elif self.action == 'LINK':
                if not 0 <= cfg.active_attachment < len(cfg.attachments):
                    raise RuntimeError('Select an attachment first.')
                add_linked_upgrade(cfg, cfg.attachments[cfg.active_attachment])
            elif self.action == 'SELECT':
                select_upgrade(cfg, self.index)
            elif self.action == 'SILENCER':
                if not 0 <= cfg.active_attachment < len(cfg.attachments):
                    raise RuntimeError('Select a custom attachment first.')
                item = cfg.attachments[cfg.active_attachment]
                if item.use_existing:
                    raise RuntimeError('Referenced items keep their original behaviour. Choose an existing silencer.')
                if not any(index == self.index and upgrade.integral_silencer
                           for index, upgrade in linked_upgrades(cfg, item)):
                    raise RuntimeError('Select the integral-silencer upgrade for this attachment first.')
                donor = default_donor(cfg, 'silencer')
                if not donor:
                    raise RuntimeError('No verified silencer behaviour donor is available for this weapon.')
                refs.validate_donor(SimpleNamespace(kind='silencer', name=item.name, allow_external=False), donor)
                socket = item.socket
                item.kind, item.template_sid = 'silencer', donor
                item.socket, item.technician_only = socket, True
            else:
                attachment = self.action.startswith('ATTACHMENT')
                items = cfg.attachments if attachment else cfg.upgrades
                prop = 'active_attachment' if attachment else 'active_upgrade'
                index = getattr(cfg, prop)
                direction = -1 if self.action.endswith('UP') else 1
                target = index + direction
                if not attachment:
                    hidden = attachment_upgrade_indices(cfg)
                    while 0 <= target < len(items) and target in hidden:
                        target += direction
                if not (0 <= index < len(items) and 0 <= target < len(items)):
                    raise RuntimeError('The selected entry cannot move further in that direction.')
                items.move(index, target)
                setattr(cfg, prop, target)
        except RuntimeError as error:
            report(self, {'ERROR'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class ARSENAL_UL_EditorItems(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        image = (getattr(item, 'standalone_image', None) or getattr(item, 'inventory_image', None)
                 or getattr(item, 'image', None))
        if image:
            layout.label(text=display_name(item), icon_value=image.preview_ensure().icon_id)
        else:
            layout.label(text=display_name(item), icon='MESH_DATA' if hasattr(item, 'kind') else 'MODIFIER')
        if hasattr(item, 'kind'):
            from .weapon_cfg import ATTACHMENT_KINDS
            layout.label(text=next(label for key, label, _game, _number in ATTACHMENT_KINDS if key == item.kind))

    def filter_items(self, context, data, propname):
        query = self.filter_name.casefold()
        hidden = attachment_upgrade_indices(data) if propname == 'upgrades' else set()
        return [self.bitflag_filter_item if (
            index not in hidden and ((query in display_name(item).casefold()) != self.use_filter_invert)) else 0
                for index, item in enumerate(getattr(data, propname))], []


def draw_effects(layout, context, owner, upgrade_index=-1, *, wizard=False):
    cfg = context.scene.arsenal_cfg
    row = layout.row()
    row.template_list('ARSENAL_UL_CfgUpgradeEffects', 'wizard' if wizard else str(upgrade_index),
                      owner, 'effects', owner, 'active_effect', rows=3)
    buttons = row.column(align=True)
    for action, icon in (('ADD_EFFECT', 'ADD'), ('REMOVE_EFFECT', 'REMOVE')):
        button = buttons.operator('object.arsenal_attachment_wizard' if wizard
                                  else 'object.arsenal_cfg_upgrade_edit', text='', icon=icon)
        button.action = action
        if not wizard:
            button.upgrade_index = upgrade_index
    if not 0 <= owner.active_effect < len(owner.effects):
        return
    effect = owner.effects[owner.active_effect]
    kind = weapon_upgrades.effect_type(effect)
    layout.prop(effect, 'effect_type')
    if kind in weapon_upgrades.NON_NUMERIC:
        layout.prop(effect, 'behaviour', text='Behaviour')
    else:
        layout.prop(effect, 'value')
        layout.prop(effect, 'show_effect', text='Display in UI')
        if effect.show_effect:
            benefit = weapon_upgrades.effect_benefit(effect)
            layout.label(text={'Positive': 'Shown as a benefit (green)', 'Negative': 'Shown as a penalty (red)'}
                         .get(benefit, 'Shown without benefit colour'))
        warning = weapon_upgrades.effect_display_warning(effect)
        if warning:
            layout.label(text=warning, icon='ERROR')
    layout.label(text=weapon_upgrades.EFFECT_HELP[kind][1], icon='INFO')
    if cfg.advanced_editing:
        layout.prop(effect, 'advanced', text='Advanced Effect Settings')
        if effect.advanced:
            for prop in ('prototype', 'custom'):
                layout.prop(effect, prop)
            if kind not in weapon_upgrades.NON_NUMERIC:
                for prop in ('percent', 'use_range'):
                    layout.prop(effect, prop)
                if effect.use_range:
                    layout.prop(effect, 'value_min')
                    layout.prop(effect, 'value_max')
                layout.prop(effect, 'auto_benefit')
                if not effect.auto_benefit or kind not in weapon_upgrades.EFFECT_DIRECTION:
                    layout.prop(effect, 'beneficial')


def draw_wizard(layout, context):
    cfg = context.scene.arsenal_cfg
    wizard = cfg.attachment_wizard
    titles = ('Choose Type', 'Select Mesh', 'Replacement Behaviour', 'Gameplay Bonuses', 'Images')
    final_step = wizard_final_step(wizard)
    step = min(wizard.step, final_step)
    layout.label(text=f'New Attachment - {step + 1}/{final_step + 1}: {titles[step]}')
    if step == 0:
        layout.prop(wizard, 'display_name')
        if wizard.installation != 'DEFAULT':
            layout.prop(wizard, 'description')
        layout.prop(wizard, 'category', text='Type')
        if wizard.category == 'other':
            layout.prop(wizard, 'kind')
        for prop in ('installation', 'cost', 'weight'):
            layout.prop(wizard, prop)
    elif step == 1:
        draw_mesh(layout, context, wizard)
        if wizard_kind(wizard) == 'iron_sight':
            layout.prop(wizard, 'front_object')
            layout.prop(wizard, 'front_socket')
        if cfg.advanced_editing and wizard_kind(wizard) not in refs.AUTOMATIC_TEMPLATES:
            layout.prop(wizard, 'template_sid', text='Behaviour Donor (optional)')
            layout.prop(wizard, 'allow_external')
    elif step == 2:
        layout.label(text='What does this attachment replace?')
        layout.template_list('ARSENAL_UL_CfgReferenceChoices', 'wizard', wizard, 'replacements',
                             wizard, 'active_replacement', rows=5)
        layout.label(text='Only mod-owned project parts can be hidden.', icon='INFO')
    elif step == 3:
        if wizard.installation == 'UPGRADE':
            draw_effects(layout, context, wizard, wizard=True)
        else:
            layout.label(text='Choose Technician Upgrade in step 1 to add gameplay bonuses.')
    else:
        for family in ('inventory', 'upgrade'):
            layout.label(text=family.title() + ' Image')
            layout.template_ID(wizard, family + '_image', open='image.open')
        layout.label(text='Optional: render aligned layers from Visual Setup after creation.')
    row = layout.row(align=True)
    row.operator('object.arsenal_attachment_wizard', text='Cancel').action = 'CANCEL'
    if step:
        row.operator('object.arsenal_attachment_wizard', text='Back').action = 'BACK'
    row.operator('object.arsenal_attachment_wizard', text='Create' if step == final_step else 'Next').action = (
        'FINISH' if step == final_step else 'NEXT')


def draw_mesh(layout, context, item):
    from .weapon_cfg import MESH_OVERRIDE_KINDS
    existing = getattr(item, 'use_existing', False)
    if existing:
        layout.prop(item, 'override_mesh')
    override = existing and item.override_mesh
    layout.prop(item, 'mesh_object', text='Preview Mesh' if existing and not override else 'Mesh')
    layout.prop(item, 'socket')
    if existing and not override:
        layout.label(text='Preview only; the existing item supplies its game mesh.', icon='INFO')
    elif override and item.kind not in MESH_OVERRIDE_KINDS:
        layout.label(text='Mesh override requires a single-mesh static attachment.', icon='ERROR')
    else:
        layout.label(text='Mesh must be weighted to a mapped weapon bone.', icon='INFO')


def socket_search(self, context, edit_text):
    return sorted({entry.socket_name for entry in context.scene.arsenal_sockets.entries
                   if edit_text.casefold() in entry.socket_name.casefold()})


def draw_related(layout, cfg, item):
    linked = list(linked_upgrades(cfg, item))
    if not linked:
        layout.label(text='No technician upgrade is linked to this attachment.')
        layout.operator('object.arsenal_upgrade_editor', text='Add Technician Upgrade', icon='ADD').action = 'LINK'
        return None
    index, upgrade = next((pair for pair in linked if pair[0] == cfg.active_upgrade), linked[0])
    if len(linked) > 1:
        layout.label(text='Multiple upgrades install this part. Review each before removing any.', icon='ERROR')
    layout.label(text='Upgrade: ' + display_name(upgrade))
    if cfg.keep_upgrades:
        layout.label(text='Saved upgrade edits are not active.', icon='INFO')
        layout.operator('object.arsenal_upgrade_editor', text='Resume Upgrade Editing').action = 'EDIT'
        return None
    for other_index, other in linked:
        if other_index != index:
            button = layout.operator('object.arsenal_upgrade_editor', text='Edit ' + display_name(other))
            button.action, button.index = 'SELECT', other_index
    return index, upgrade


def draw_requirements(layout, cfg, item, index):
    from .weapon_cfg import draw_references
    for field, label in (('required', 'Requires'), ('blocking', 'Blocks upgrades'),
                         ('interchangeable', 'Shares installation slot with'),
                         ('attachments', 'Installs')):
        draw_references(layout, cfg, item, field, label, upgrade_index=index)


def layout_items(cfg):
    fitted, sold = set(), set()
    for attachment in cfg.attachments:
        (fitted if attachment.preinstalled else sold).update(
            index for index, _upgrade in linked_upgrades(cfg, attachment))
    return [upgrade for index, upgrade in enumerate(cfg.upgrades) if index not in fitted - sold]


def draw_layout_warning(layout, cfg, item):
    exported = layout_items(cfg)
    if not 0 <= item.horizontal < weapon_upgrades.LAYOUT_COLUMNS:
        layout.label(text=f'Column {item.horizontal + 1} is outside the visible 1-3 layout.', icon='ERROR')
    for first, second in weapon_upgrades.layout_conflicts(cfg, exported):
        if item.name in (first.name, second.name):
            other = second if first.name == item.name else first
            layout.label(text=f'Overlaps "{display_name(other)}": choose a free Column/Position', icon='ERROR')
            button = layout.operator('object.arsenal_cfg_upgrade_edit', text='Move to Free Position')
            button.action = 'MOVE_FREE'
            button.upgrade_index = next(index for index, upgrade in enumerate(cfg.upgrades)
                                        if upgrade.name == item.name)
            return


def draw_tree(layout, cfg, item, index):
    layout.prop(item, 'target_part')
    layout.prop(item, 'modification', text='Modules Band (hardware)')
    layout.label(text='Modules and Upgrades have separate three-column grids.')
    row = layout.row(align=True)
    if 0 <= item.horizontal < weapon_upgrades.LAYOUT_COLUMNS:
        row.prop(item, 'layout_column')
    else:
        row.label(text=f'Column {item.horizontal + 1} (outside layout)', icon='ERROR')
    row.prop(item, 'vertical')
    nodes = [node for node in layout_items(cfg)
             if node.target_part == item.target_part and node.modification == item.modification]
    columns = layout.row(align=True)
    for column, title in enumerate(('1 - Left', '2 - Middle', '3 - Right')):
        cell = columns.column(align=True)
        cell.label(text=title)
        for vertical, label in (('Top', 'Upper'), ('Down', 'Lower')):
            occupants = [node for node in nodes if node.horizontal == column
                         and node.vertical in (vertical, 'None')]
            slot = cell.column(align=True)
            slot.enabled = not any(node != item for node in occupants)
            selected = item.horizontal == column and item.vertical in (vertical, 'None')
            button = slot.operator('object.arsenal_cfg_upgrade_edit', text=label, depress=selected)
            button.action, button.upgrade_index = 'PLACE', index
            button.column, button.row = column, vertical
            for node in occupants:
                cell.label(text=display_name(node))
    draw_layout_warning(layout, cfg, item)
    row = layout.row(align=True)
    button = row.operator('object.arsenal_cfg_upgrade_edit', text='Arrange All', icon='SORTSIZE')
    button.action, button.upgrade_index = 'ARRANGE', index
    layout.label(text='Overflow may move to another part; requirements are unchanged.', icon='INFO')
    outside = [node for node in layout_items(cfg) if not 0 <= node.horizontal < weapon_upgrades.LAYOUT_COLUMNS]
    if outside:
        layout.label(text=f'{len(outside)} upgrades outside the visible columns. Use Arrange All.', icon='ERROR')


def draw_upgrade_image(layout, context, item, index):
    from . import inventory_images
    if item.image:
        inventory_images.draw_image_preview(layout, context, item.image, family='upgrade', upgrade_index=index)
    select = layout.operator('arsenal.inventory_image_file', text='Select Upgrade Image', icon='FILE_FOLDER')
    select.upgrade_index, select.attachment_index, select.magazine_index = index, -1, -1
    select.family, select.stock_attachment = 'upgrade', 'NONE'
    clear = layout.operator('object.arsenal_cfg_upgrade_edit', text='Use Template Image', icon='X')
    clear.action, clear.upgrade_index = 'CLEAR_IMAGE', index


def draw_upgrade_advanced(layout, cfg, item, index):
    layout.label(text='Based on: ' + item.template_sid)
    for prop in ('name', 'has_mesh', 'separate_item', 'modification', 'hidden_without_item',
                 'required_items', 'skills', 'keep_restrictions', 'connection_lines', 'allow_external'):
        layout.prop(item, prop)


def draw_upgrade(layout, context):
    from .weapon_cfg import draw_localization, draw_references
    cfg = context.scene.arsenal_cfg
    layout.operator('object.arsenal_cfg_upgrade_edit', text='New Upgrade', icon='ADD').action = 'ADD'
    if cfg.keep_upgrades:
        layout.label(text='Existing weapon upgrades are kept unchanged.', icon='INFO')
        layout.operator('object.arsenal_upgrade_editor', text='Edit / Extend Existing Upgrades',
                        icon='GREASEPENCIL').action = 'EDIT'
        if cfg.advanced_editing:
            layout.prop(cfg, 'keep_upgrades')
        return
    if cfg.upgrade_template != cfg.setup_template:
        layout.label(text='Tree retains its previous weapon template; Reset replaces it.', icon='INFO')
    hidden = attachment_upgrade_indices(cfg)
    visible = [index for index in range(len(cfg.upgrades)) if index not in hidden]
    draw_item_list(layout, cfg, upgrades=True)
    if not visible:
        layout.label(text='Mesh-installing upgrades are edited in Attachments.', icon='INFO')
        if cfg.advanced_editing:
            layout.prop(cfg, 'keep_upgrades')
            layout.operator('object.arsenal_cfg_upgrade_edit', text='Reset Tree to Template').action = 'RESET'
        return
    if cfg.active_upgrade not in visible:
        layout.label(text='Select an upgrade to edit its effects, or choose New Upgrade.', icon='INFO')
        return
    index = cfg.active_upgrade
    item = cfg.upgrades[index]
    basic = section(layout, cfg, 'basic', 'Basic Info')
    if basic is not None:
        draw_localization(basic, item, upgrade_index=index, advanced=False)
        basic.prop(item, 'base_cost')
    visual = section(layout, cfg, 'visual', 'Visual Setup & Images')
    if visual is not None:
        draw_references(visual, cfg, item, 'replace_default_mesh', 'Replaces', upgrade_index=index)
        draw_upgrade_image(visual, context, item, index)
    gameplay = section(layout, cfg, 'gameplay', 'Gameplay Effects')
    if gameplay is not None:
        draw_effects(gameplay, context, item, index)
        gameplay.prop(item, 'integral_silencer')
    requirements = section(layout, cfg, 'requirements', 'Requirements')
    if requirements is not None:
        draw_requirements(requirements, cfg, item, index)
    tree = section(layout, cfg, 'tree', 'Upgrade Tree')
    if tree is not None:
        draw_tree(tree, cfg, item, index)
    if cfg.advanced_editing:
        advanced = section(layout, cfg, 'advanced', 'Advanced')
        if advanced is not None:
            advanced.prop(cfg, 'keep_upgrades')
            draw_upgrade_advanced(advanced, cfg, item, index)
            advanced.operator('object.arsenal_cfg_upgrade_edit', text='Reset Tree to Template').action = 'RESET'


def draw_attachment(layout, context):
    from . import inventory_images
    from .weapon_cfg import draw_item_sid, draw_localization, draw_references
    cfg = context.scene.arsenal_cfg
    if not 0 <= cfg.active_attachment < len(cfg.attachments):
        layout.label(text='Use New Attachment to add a part.', icon='INFO')
        return
    index, item = cfg.active_attachment, cfg.attachments[cfg.active_attachment]
    needs_text = not (item.use_existing or item.preinstalled)
    linked = list(linked_upgrades(cfg, item))
    selected = (next((pair for pair in linked if pair[0] == cfg.active_upgrade), linked[0])
                if linked and not cfg.keep_upgrades else None)
    basic = section(layout, cfg, 'basic', 'Basic Info')
    if basic is not None:
        if linked:
            draw_related(basic, cfg, item)
        if needs_text:
            draw_localization(basic, item, attachment_index=index, advanced=False)
        basic.prop(item, 'kind', text='Category')
        basic.prop(item, 'use_existing')
        if item.use_existing:
            basic.prop(item, 'existing_sid')
        basic.prop(item, 'preinstalled', text='Fitted by Default')
        if not item.use_existing:
            if not item.technician_only:
                basic.prop(item, 'cost')
            basic.prop(item, 'weight')
            if item.kind in refs.FRAMEWORK_TEMPLATES:
                basic.label(text='Structural part: requires PP Weapon Framework.', icon='INFO')
            else:
                basic.prop(item, 'technician_only')
        else:
            basic.label(text='Uses an existing item; meshes are optional previews.', icon='INFO')
        if selected:
            basic.prop(selected[1], 'base_cost', text='Installation Cost')
    visual = section(layout, cfg, 'visual', 'Visual Setup')
    if visual is not None:
        draw_mesh(visual, context, item)
        if item.kind == 'iron_sight' and not item.use_existing:
            visual.prop(item, 'front_object')
            visual.prop(item, 'front_socket')
        draw_references(visual, cfg, item, 'hide_default_mesh', 'Replaces', attachment_index=index)
        images = section(visual, cfg, 'images', 'Images')
        if images is not None:
            inventory_images.draw_images(images, context, attachment_index=index)
            images.operator('arsenal.inventory_render_attachments', icon='RENDER_STILL')
            if selected:
                images.label(text='Technician Upgrade Illustration')
                draw_upgrade_image(images, context, selected[1], selected[0])
        if item.kind == 'scope' and not item.use_existing:
            visual.template_ID(item, 'reticle_image', open='image.open')
    gameplay = section(layout, cfg, 'gameplay', 'Gameplay Effects') if not item.preinstalled else None
    if gameplay is not None:
        linked = draw_related(gameplay, cfg, item)
        if linked:
            draw_effects(gameplay, context, linked[1], linked[0])
            gameplay.prop(linked[1], 'integral_silencer')
            if linked[1].integral_silencer and item.kind != 'silencer':
                gameplay.label(text='Suppressed barrels need Silencer behaviour.', icon='ERROR')
                if not item.use_existing:
                    button = gameplay.operator('object.arsenal_upgrade_editor', text='Use Silencer Behaviour')
                    button.action, button.index = 'SILENCER', linked[0]
                else:
                    gameplay.label(text='Choose a Silencer attachment under Installs.')
    requirements = section(layout, cfg, 'requirements', 'Requirements') if not item.preinstalled else None
    if requirements is not None:
        linked = draw_related(requirements, cfg, item)
        if linked:
            draw_requirements(requirements, cfg, linked[1], linked[0])
    if selected:
        tree = section(layout, cfg, 'tree', 'Upgrade Tree')
        if tree is not None:
            draw_tree(tree, cfg, selected[1], selected[0])
    if cfg.advanced_editing:
        advanced = section(layout, cfg, 'advanced', 'Advanced')
        if advanced is not None:
            advanced.prop(item, 'name')
            if item.technician_only:
                advanced.prop(item, 'cost', text='Item Value')
            if not item.use_existing and item.kind in refs.AUTOMATIC_TEMPLATES:
                advanced.label(text='Automatic template: ' + refs.AUTOMATIC_TEMPLATES[item.kind])
            elif not item.use_existing:
                row = advanced.row(align=True)
                row.prop(item, 'template_sid')
                row.operator('object.arsenal_cfg_donor', text='', icon='VIEWZOOM').attachment_index = index
                advanced.prop(item, 'allow_external')
            if needs_text:
                advanced.prop(item, 'localization_sid')
            if item.use_existing:
                sid = item.existing_sid.strip()
            else:
                from .export_animation import weapon_name
                sid = f'Gun{weapon_name(context.scene)}_Attach{item.name}'
            draw_item_sid(advanced, 'Attachment SID', sid)
            if item.kind == 'scope' and not item.use_existing:
                advanced.prop(item, 'reticle_custom_colours')
                if item.reticle_custom_colours:
                    for prop in ('reticle_colour', 'reticle_colour_intensity', 'reticle_glow_colour',
                                 'reticle_glow_intensity', 'reticle_brightness', 'reticle_nvg_brightness'):
                        advanced.prop(item, prop)
            if selected:
                advanced.label(text='Technician Upgrade')
                draw_upgrade_advanced(advanced, cfg, selected[1], selected[0])
                if needs_text:
                    draw_localization(advanced.box(), selected[1], upgrade_index=selected[0], advanced=False)
                remove = advanced.operator('object.arsenal_cfg_upgrade_edit',
                                           text='Remove This Installation Upgrade', icon='REMOVE')
                remove.action, remove.upgrade_index = 'REMOVE', selected[0]


def draw_item_list(layout, cfg, *, upgrades=False):
    prop, active = ('upgrades', 'active_upgrade') if upgrades else ('attachments', 'active_attachment')
    row = layout.row()
    row.template_list('ARSENAL_UL_EditorItems', prop, cfg, prop, cfg, active, rows=5)
    buttons = row.column(align=True)
    if upgrades:
        buttons.enabled = (0 <= cfg.active_upgrade < len(cfg.upgrades)
                           and cfg.active_upgrade not in attachment_upgrade_indices(cfg))
        buttons.operator('object.arsenal_cfg_upgrade_edit', text='', icon='REMOVE').action = 'REMOVE'
    else:
        buttons.operator('object.arsenal_cfg_attachment_edit', text='', icon='REMOVE').remove = True
    for direction, icon in (('UP', 'TRIA_UP'), ('DOWN', 'TRIA_DOWN')):
        button = buttons.operator('object.arsenal_upgrade_editor', text='', icon=icon)
        button.action = ('UPGRADE_' if upgrades else 'ATTACHMENT_') + direction


def draw_unlinked_upgrades(layout, context):
    cfg = context.scene.arsenal_cfg
    unlinked = unlinked_upgrade_indices(cfg)
    if not unlinked:
        return
    box = layout.box()
    box.label(text='Unlinked Attachment Upgrades', icon='ERROR')
    box.label(text='No matching attachment is configured.')
    box.label(text='Reassign an attachment or remove the upgrade.')
    if cfg.keep_upgrades:
        box.label(text='Saved upgrade edits are not active.', icon='INFO')
        box.operator('object.arsenal_upgrade_editor', text='Resume Upgrade Editing').action = 'EDIT'
    for index in sorted(unlinked):
        item = cfg.upgrades[index]
        entry = box.box()
        entry.label(text=display_name(item))
        entry.label(text='Saved installation: ' + (item.attachments.strip() or 'None'))
        row = entry.row(align=True)
        row.enabled = not cfg.keep_upgrades
        relink = row.operator('object.arsenal_cfg_references', text='Reassign Attachment')
        relink.upgrade_index, relink.attachment_index = index, -1
        relink.field, relink.replace_links = 'attachments', True
        remove = row.operator('object.arsenal_cfg_upgrade_edit', text='Remove Upgrade', icon='REMOVE')
        remove.action, remove.upgrade_index, remove.confirm_removal = 'REMOVE', index, True


def draw(layout, context):
    cfg = context.scene.arsenal_cfg
    layout.prop(cfg, 'advanced_editing')
    layout.prop(cfg, 'editor_tab', expand=True)
    if cfg.editor_tab == 'ECONOMY':
        layout.label(text='Trader and NPC inventories are configured below.')
    elif cfg.editor_tab == 'UPGRADES':
        draw_upgrade(layout, context)
    elif cfg.wizard_open:
        draw_wizard(layout, context)
    else:
        draw_unlinked_upgrades(layout, context)
        layout.operator('object.arsenal_attachment_wizard', text='New Attachment', icon='ADD').action = 'START'
        if cfg.advanced_editing:
            layout.operator('object.arsenal_cfg_attachment_edit', text='Add Manually', icon='ADD').remove = False
            stock = section(layout, cfg, 'stock', 'Built-in Attachment Layers')
            if stock is not None:
                from . import inventory_images
                stock.prop(cfg, 'allow_silencer')
                stock.prop(cfg, 'allow_laser')
                for kind, _sid, settings in inventory_images.stock_attachments(cfg):
                    stock.label(text=kind.title() + ' Preview')
                    stock.prop(settings, 'mesh_object', text='Preview Mesh')
                    inventory_images.draw_images(stock, context, stock_attachment=kind)
        if getattr(getattr(context, 'region', None), 'width', 0) >= 720:
            split = layout.split(factor=0.35)
            draw_item_list(split.column(), cfg)
            draw_attachment(split.column(), context)
        else:
            draw_item_list(layout, cfg)
            draw_attachment(layout, context)


CLASSES = (ARSENAL_OT_AttachmentWizard, ARSENAL_OT_UpgradeEditor, ARSENAL_UL_EditorItems)
