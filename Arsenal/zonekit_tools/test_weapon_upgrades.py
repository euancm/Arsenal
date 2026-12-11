"""Test custom upgrade trees in a disposable Blender scene.

blender --background --factory-startup --python-exit-code 1 --python test_weapon_upgrades.py
"""
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import bpy

sys.path.insert(0, str(Path(__file__).parents[1]))
import stalker2_arsenal as addon
from stalker2_arsenal import export_unreal, weapon_cfg, weapon_upgrades
from stalker2_arsenal import upgrade_editor
from stalker2_arsenal import weapon_references as refs
from stalker2_arsenal.weapon_presets import PRESETS


class UpgradeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        addon.register()

    @classmethod
    def tearDownClass(cls):
        addon.unregister()

    def setUp(self):
        self.previous = bpy.context.window.scene
        self.scene = bpy.data.scenes.new('Custom upgrade tests')
        bpy.context.window.scene = self.scene
        self.cfg = self.scene.arsenal_cfg
        self.images = set(bpy.data.images)
        self.addCleanup(self.cleanup)
        self.info = {'cfg': self.cfg, 'sid': 'GunTest_HG', 'weapon_id': 'Test', 'mod': 'TestMod',
                     'mount': '/TestMod', 'player_sid': 'GunTest_HG_Player', 'parts': [], 'magazines': [],
                     'world_mesh': "StaticMesh'/TestMod/SM_Test.SM_Test'",
                     'skeletal_mesh': "SkeletalMesh'/TestMod/SK_Test.SK_Test'",
                     'animation_dir': '/TestMod/Animations/pt/test', 'anim_name': 'test'}

    def cleanup(self):
        bpy.context.window.scene = self.previous
        bpy.data.scenes.remove(self.scene, do_unlink=True)
        for image in list(bpy.data.images):
            if image not in self.images:
                bpy.data.images.remove(image, do_unlink=True)

    def custom(self):
        self.cfg.keep_upgrades = False
        if not self.cfg.upgrades or self.cfg.upgrade_template != self.cfg.setup_template:
            weapon_upgrades.seed_tree(self.cfg)
        return self.cfg.upgrades

    def test_base_tree_is_unchanged_and_does_not_generate_custom_prototypes(self):
        self.assertEqual(weapon_upgrades.upgrade_sids(self.info), PRESETS['TemplatePistol']['upgrades'])
        self.assertEqual(weapon_upgrades.files(self.info), {})
        self.assertEqual(weapon_upgrades.localization_entries(self.info), [])
        self.assertEqual(weapon_upgrades.export_images(self.info), [])
        self.assertEqual(weapon_upgrades.technician_upgrades(self.info), [])
        for sid in PRESETS['TemplatePistol']['upgrades']:
            self.assertIn('= ' + sid, weapon_cfg.general_setup(self.info))

    def test_custom_exclusions_are_exported_in_both_directions_without_editing_source(self):
        items = self.custom()
        items.clear()
        first, second = items.add(), items.add()
        first.name, second.name = 'ShortBarrel', 'RailedHandguard'
        first.vertical, second.vertical = 'Top', 'Down'
        first.template_sid = second.template_sid = 'GunUDP_Upgrade_Attachment_Laser'
        second.blocking = 'ShortBarrel'
        rows = {row['settings'].name: row for row in weapon_upgrades.collect(self.info)}
        self.assertEqual(rows['ShortBarrel']['values']['blocking'], ['RailedHandguard'])
        self.assertEqual(rows['RailedHandguard']['values']['blocking'], ['ShortBarrel'])
        self.assertEqual(first.blocking, '')
        self.assertEqual(second.blocking, 'ShortBarrel')
        text = next(value for key, value in weapon_upgrades.files(self.info).items()
                    if key.endswith('UpgradePrototypes.cfg'))
        self.assertIn('[0] = GunTest_Upgrade_RailedHandguard', text)
        self.assertIn('[0] = GunTest_Upgrade_ShortBarrel', text)
        first.required = 'RailedHandguard'
        with self.assertRaisesRegex(RuntimeError, 'requires an upgrade it also blocks'):
            weapon_upgrades.collect(self.info)

    def test_swappable_upgrades_export_reciprocal_relationships_without_changing_settings(self):
        items = self.custom()
        items.clear()
        first, second = items.add(), items.add()
        first.name, second.name = 'FoldingStock', 'Buttcap'
        first.vertical, second.vertical = 'Top', 'Down'
        first.template_sid = second.template_sid = 'GunUDP_Upgrade_Attachment_Laser'
        first.interchangeable = 'Buttcap'
        rows = {row['settings'].name: row for row in weapon_upgrades.collect(self.info)}
        self.assertEqual(rows['FoldingStock']['values']['interchangeable'], ['Buttcap'])
        self.assertEqual(rows['Buttcap']['values']['interchangeable'], ['FoldingStock'])
        self.assertEqual(second.interchangeable, '')
        with patch.object(weapon_cfg, 'draw_references') as draw:
            upgrade_editor.draw_requirements(None, self.cfg, first, 0)
        self.assertIn('interchangeable', [call.args[3] for call in draw.call_args_list])
        second.blocking = 'FoldingStock'
        with self.assertRaisesRegex(RuntimeError, 'both block and replace'):
            weapon_upgrades.collect(self.info)

    def test_default_part_installation_is_not_offered_or_registered(self):
        items = self.custom()
        items.clear()
        part = self.attachment('StandardHandguard', 'handguard', 'PPWF_Handguard')
        part['preinstalled'] = part['settings'].preinstalled = True
        item = items.add()
        item.name, item.template_sid = 'StandardHandguard', 'GunUDP_Upgrade_Attachment_Laser'
        item.attachments = refs.token(part['settings'])
        self.assertEqual(weapon_upgrades.collect(self.info), [])
        self.assertEqual(weapon_upgrades.technician_upgrades(self.info), [])
        self.assertNotIn('GunTest_Upgrade_StandardHandguard', weapon_cfg.general_setup(self.info))
        self.assertEqual(len(items), 1)
        self.assertEqual(bpy.ops.object.arsenal_cfg_upgrade_edit(action='ADD'), {'FINISHED'})
        self.assertEqual((items[1].horizontal, items[1].vertical), (0, 'Top'))

    def test_native_scope_rail_gate_maps_to_custom_tree_and_rejects_missing_gate(self):
        self.cfg.setup_template = 'TemplateSMG'
        items = self.custom()
        rail = next(item for item in items if item.name == 'Attachment_Rail')
        scope = self.attachment('Scope', 'scope', 'EN_GoloScope_1')
        scope['settings'].donor_properties = json.dumps({
            'RequiredUpgradeIDs': {'[0]': rail.template_sid}})
        duplicate = items.add()
        duplicate.name, duplicate.template_sid = 'RailedHandguard', rail.template_sid
        duplicate.target_part = 'Handguard'
        duplicate.horizontal, duplicate.vertical = 0, 'Top'
        text = weapon_cfg.general_setup(self.info)
        self.assertIn('RequiredUpgradeIDs : struct.begin\n', text)
        self.assertIn('[0] = GunTest_Upgrade_Attachment_Rail', text)
        rail.name = 'RenamedRail'
        with self.assertRaisesRegex(RuntimeError, 'needs exactly one custom upgrade'):
            weapon_cfg.general_setup(self.info)
        items.remove(len(items) - 1)
        self.assertIn('[0] = GunTest_Upgrade_RenamedRail', weapon_cfg.general_setup(self.info))

    def test_custom_upgrades_match_donor_technicians_including_disabled_entries(self):
        item = self.custom()[0]
        item.name = 'RenamedLaser'
        base = weapon_upgrades.prototype(item)
        groups = list(weapon_upgrades.DEFAULTS['technicians'])
        groups[base['technician_group']] = {'Linza': True, 'Hors': False}
        with patch.dict(weapon_upgrades.DEFAULTS, technicians=groups):
            bindings = weapon_upgrades.technician_upgrades(self.info)
        offered = {binding['root']: upgrade['enabled']
                   for binding in bindings for upgrade in binding['upgrades']
                   if upgrade['sid'] == 'GunTest_Upgrade_RenamedLaser'}
        self.assertEqual(offered, {'Linza': True, 'Hors': False})
        self.assertNotIn(item.template_sid, str(bindings))

    def test_custom_upgrade_enables_its_native_section_without_replacing_donor_positions(self):
        item = self.custom()[0]
        item.target_part = 'Handguard'
        info = dict(self.info, player_sid='GunTest_Player')
        for replacement in (False, True):
            with self.subTest(replacement=replacement):
                self.cfg.replace_base_weapon = replacement
                text = weapon_cfg.weapon_prototypes(info)
                patch = ' {bpatch}' if replacement else ''
                self.assertIn('SectionSettings : struct.begin' + patch + '\n', text)
                self.assertIn('[1] : struct.begin' + patch + '\n         SectionIsEnabled = true\n'
                              '         UpgradeTargetPartType = EUpgradeTargetPartType::Handguard', text)
                self.assertNotIn('TopPosition', text)
                self.assertNotIn('LeftPosition', text)
        self.cfg.keep_upgrades = True
        self.assertNotIn('SectionSettings', weapon_cfg.weapon_prototypes(info))

    def test_every_template_seeds_complete_layout_and_preserves_defaults(self):
        for template, preset in PRESETS.items():
            with self.subTest(template=template):
                self.cfg.setup_template = template
                self.cfg.keep_upgrades = False
                weapon_upgrades.seed_tree(self.cfg)
                self.assertEqual([item.template_sid for item in self.cfg.upgrades], preset['upgrades'])
                rows = weapon_upgrades.collect(self.info)
                names = {row['settings'].name for row in rows}
                for row in rows:
                    item, base, values = row['settings'], row['base'], row['values']
                    self.assertEqual(item.base_cost, float(base['BaseCost'].rstrip('f')))
                    self.assertEqual(item.horizontal, int(base['HorizontalPosition']))
                    self.assertEqual(item.target_part, base['UpgradeTargetPart'].split('::')[-1])
                    self.assertEqual([e.prototype for e in item.effects], base['EffectPrototypeSIDs'])
                    self.assertTrue(set(values['required']) <= names)
                    self.assertTrue(all(not effect.custom for effect in item.effects))
                files = weapon_upgrades.files(self.info)
                text = '\n'.join(files.values())
                self.assertEqual(text.count('SID = GunTest_Upgrade_'), len(rows))
                upgrade_text = next((value for path, value in files.items()
                                     if path.endswith('UpgradePrototypes.cfg')), '')
                self.assertNotIn('refurl=', upgrade_text)
                self.assertNotIn('refkey=', upgrade_text)
                self.assertNotIn('= empty', upgrade_text)
                for row in rows:
                    for name in row['values']['required'] + row['values']['blocking']:
                        self.assertIn('= GunTest_Upgrade_' + name, text)
                    for field in ('Icon', 'DiscountCoefficient', 'RepairCostModifier'):
                        self.assertIn(f'{field} = {row["base"][field]}', upgrade_text)
                    for field, value in row['base']['inherited_properties'].items():
                        self.assertIn(f'{field} = {value}', upgrade_text)

    def attachment(self, name, kind='muzzle', template=None):
        if template is None:
            game = next(game for key, _label, game, _number in weapon_cfg.ATTACHMENT_KINDS if key == kind)
            template = next(sid for sid, actual in refs.DONORS.items() if actual == game)
        settings = self.cfg.attachments.add()
        settings.name, settings.kind, settings.template_sid = name, kind, template
        record = {'settings': settings, 'name': name, 'kind': kind, 'template': template,
                  'sid': f'GunTest_Attach{name}', 'socket': 'Muzzle', 'object': None,
                  'mesh_path': "StaticMesh'/TestMod/Part.Part'"}
        self.info.setdefault('attachments', []).append(record)
        return record

    def test_visual_upgrade_hides_multiple_owned_parts_through_native_attachment_rules(self):
        item = self.custom()[0]
        barrel = self.attachment('StandardBarrel')
        handguard = self.attachment('StandardHandguard')
        silencer = self.attachment('SilencedBarrel', 'silencer', 'EN_Silen_2')
        item.has_mesh = True
        item.separate_item = False
        item.integral_silencer = True
        item.attachments = refs.token(silencer['settings'])
        item.replace_default_mesh = 'StandardBarrel, ' + refs.token(handguard['settings'])
        text = '\n'.join(weapon_upgrades.files(self.info).values())
        self.assertIn('IsSilencer = true', text)
        self.assertIn('[0] = GunTest_AttachSilencedBarrel', text)
        self.assertNotIn('HideStaticMeshParts', text)
        rules = refs.hide_rules(self.info, weapon_upgrades.collect(self.info))
        self.assertEqual(rules, {barrel['sid']: [silencer['sid']], handguard['sid']: [silencer['sid']]})
        text = weapon_cfg.attach_prototypes(self.info)
        self.assertEqual(text.count('HideOnAttachPrototypeIDInstalled : struct.begin {bskipref}'), 2)
        self.assertEqual(text.count('[0] = GunTest_AttachSilencedBarrel'), 2)
        self.assertIn('MeshInWorldPrototypeSID = GunTest_AttachSilencedBarrel', text)
        item.attachments = ''
        with self.assertRaisesRegex(RuntimeError, 'Integral Silencer'):
            weapon_upgrades.collect(self.info)
        item.integral_silencer = False
        with self.assertRaisesRegex(RuntimeError, 'select the attachment'):
            weapon_upgrades.collect(self.info)
        self.cfg.keep_upgrades = True
        silencer['settings'].hide_default_mesh = 'MissingDefaultPart'
        with self.assertRaisesRegex(RuntimeError, 'unknown.*part'):
            weapon_upgrades.check_export_images(self.info)

    def test_cross_family_replacement_installs_invisible_slot_parts_for_replaced_defaults(self):
        item = self.custom()[0]
        barrel = self.attachment('StandardBarrel', 'barrel', refs.FRAMEWORK_TEMPLATES['barrel'])
        handguard = self.attachment('StandardHandguard', 'handguard', refs.FRAMEWORK_TEMPLATES['handguard'])
        stock = self.attachment('StandardStock', 'stock', refs.FRAMEWORK_TEMPLATES['stock'])
        for default in (barrel, handguard, stock):
            default['preinstalled'] = True
        short = self.attachment('ShortBarrel', 'grip', 'EN_Grip_1')
        short['socket'] = 'jnt_offset'
        short['settings'].hide_default_mesh = refs.token(handguard['settings'])
        item.has_mesh = True
        item.separate_item = False
        item.attachments = refs.token(short['settings'])
        item.replace_default_mesh = refs.token(barrel['settings'])
        upgrade = weapon_upgrades.collect(self.info)[0]['sid']
        slots = [f'{upgrade}_BarrelSlot', f'{upgrade}_HandguardSlot']
        self.assertEqual([c['sid'] for c in weapon_upgrades.slot_companions(self.info)], slots)
        text = '\n'.join(weapon_upgrades.files(self.info).values())
        self.assertIn(f'[0] = {short["sid"]}\n      [1] = {slots[0]}\n      [2] = {slots[1]}', text)
        definitions = weapon_cfg.attach_prototypes(self.info)
        for slot, family in zip(slots, ('PPWF_Barrel', 'PPWF_Handguard')):
            self.assertIn(f'{slot} : struct.begin {{refurl={refs.FRAMEWORK_REFURL};refkey={family}}}',
                          definitions)
            block = definitions.split(slot + ' : struct.begin', 1)[1].split('\n\n', 1)[0]
            self.assertIn(f'MeshPrototypeSID = {short["sid"]}', block)
            self.assertIn(f'HideOnAttachPrototypeIDInstalled : struct.begin {{bskipref}}\n'
                          f'      [0] = {short["sid"]}', block)
            self.assertIn('bPermanent = true', block)
        setup = weapon_cfg.general_setup(self.info)
        for slot in slots:
            row = setup.split(f'AttachPrototypeSID = {slot}\n', 1)[1].split('struct.end', 1)[0]
            self.assertIn('Socket = jnt_offset', row)
            self.assertRegex(row, r'WeaponSpecificIcon = \n')
        self.assertNotIn('StockSlot', setup)
        manifest = {entry['sid']: entry for entry in weapon_cfg.compatible_attachment_sids(self.info)}
        self.assertEqual(manifest[slots[1]]['framework_template'], 'PPWF_Handguard')
        self.assertTrue(manifest[slots[1]]['permanent'])
        # Same-family replacements already swap natively, and non-default targets do not need a slot.
        short['kind'] = 'barrel'
        handguard['preinstalled'] = False
        self.assertEqual(weapon_upgrades.slot_companions(self.info), [])

    def test_structural_defaults_are_hidden_preinstalls_without_hiding_ordinary_parts(self):
        for kind in ('stock', 'handguard', 'barrel'):
            default = self.attachment('Default' + kind.title(), kind, refs.FRAMEWORK_TEMPLATES[kind])
            default['preinstalled'] = True
            alternative = self.attachment('Custom' + kind.title(), kind, refs.FRAMEWORK_TEMPLATES[kind])
            alternative['settings'].hide_default_mesh = refs.token(default['settings'])
        silencer = self.attachment('OrdinarySilencer', 'silencer', 'EN_Silen_2')
        silencer['preinstalled'] = True
        for record, settings in zip(self.info['attachments'], self.cfg.attachments):
            record['settings'] = settings
        setup = weapon_cfg.general_setup(self.info)
        definitions = weapon_cfg.attach_prototypes(self.info)
        for kind in ('stock', 'handguard', 'barrel'):
            sid = 'GunTest_AttachDefault' + kind.title()
            self.assertIn(f'AttachSID = {sid}\n         bHiddenInInventory = true', setup)
            self.assertIn(f'[0] = GunTest_AttachCustom{kind.title()}', definitions)
            self.assertEqual(setup.count('AttachPrototypeSID = ' + sid + '\n'), 1)
        self.assertIn('AttachSID = GunTest_AttachOrdinarySilencer\n'
                      '         bHiddenInInventory = false', setup)
        self.assertEqual(setup.count('bHiddenInInventory = true'), 3)

    def test_local_reference_selection_survives_attachment_upgrade_and_namespace_renames(self):
        upgrades = self.custom()
        target = upgrades[0]
        target.required, target.blocking = '', ''
        dependent = upgrades[1]
        dependent.required = refs.token(target)
        dependent.blocking = ''
        target.name = 'RenamedUpgrade'
        part = self.attachment('FoldingStock')
        target.attachments = refs.token(part['settings'])
        part['settings'].name = part['name'] = 'RenamedStock'
        part['sid'] = 'GunOtherNamespace_AttachRenamedStock'
        self.info['weapon_id'] = 'OtherNamespace'
        rows = weapon_upgrades.collect(self.info)
        self.assertEqual(rows[1]['values']['required'], ['RenamedUpgrade'])
        self.assertEqual(rows[0]['values']['attachments'], [part['sid']])
        self.cfg.active_upgrade = 0
        bpy.ops.object.arsenal_cfg_upgrade_edit(action='REMOVE')
        self.assertEqual(self.cfg.upgrades[0].required, '')

    def test_legacy_replacements_follow_mod_renames_and_picker_saves_stable_links(self):
        upgrade = self.custom()[0]
        stock = self.attachment('StandardStock', 'stock', 'PPWF_Stock')
        handguard = self.attachment('StandardHandguard', 'handguard', 'PPWF_Handguard')
        buttcap = self.attachment('Buttcap', 'stock', 'PPWF_Stock')
        for part in self.info['attachments']:
            part['sid'] = 'Gunarsenal_vipermod_vipercustom_Attach' + part['name']
        old_stock = 'Gunarsenal_viper5mod_vipercustom_AttachStandardStock'
        old_handguard = 'Gunarsenal_viper5mod_vipercustom_AttachStandardHandguard'
        buttcap['settings'].hide_default_mesh = old_stock
        upgrade.attachments = refs.token(buttcap['settings'])
        upgrade.replace_default_mesh = old_stock + ', ' + old_handguard
        rules = refs.hide_rules(self.info, weapon_upgrades.collect(self.info))
        self.assertEqual(rules, {stock['sid']: [buttcap['sid']], handguard['sid']: [buttcap['sid']]})
        self.assertEqual(weapon_cfg.attach_prototypes(self.info).count(
            '[0] = ' + buttcap['sid']), 2)
        self.assertEqual(buttcap['settings'].hide_default_mesh, old_stock)

        context = SimpleNamespace(scene=self.scene, window_manager=SimpleNamespace(
            invoke_props_dialog=lambda operator, **kwargs: {'RUNNING_MODAL'}))
        for owner, field, attachment_index, upgrade_index, targets in (
                (buttcap['settings'], 'hide_default_mesh', 2, -1, [stock]),
                (upgrade, 'replace_default_mesh', -1, 0, [stock, handguard])):
            with self.subTest(field=field):
                choices = self.cfg.attachment_wizard.replacements
                properties = SimpleNamespace(
                    attachment_index=attachment_index, upgrade_index=upgrade_index, field=field,
                    replace_links=False, choices=choices, external='', owner=lambda cfg: owner)
                self.assertEqual(weapon_cfg.ARSENAL_OT_CfgReferences.invoke(properties, context, None),
                                 {'RUNNING_MODAL'})
                self.assertEqual(properties.external, '')
                self.assertEqual({choice.value for choice in choices if choice.selected},
                                 {refs.token(target['settings']) for target in targets})
                self.assertEqual(weapon_cfg.ARSENAL_OT_CfgReferences.execute(properties, bpy.context),
                                 {'FINISHED'})
                self.assertEqual(getattr(owner, field), ', '.join(refs.token(target['settings']) for target in targets))

    def test_legacy_replacements_reject_missing_ambiguous_and_referenced_targets(self):
        self.attachment('Stock', 'stock', 'PPWF_Stock')
        self.attachment('Other_AttachStock', 'stock', 'PPWF_Stock')
        for value in ('GunOld_AttachMissing', 'GunOld_AttachOther_AttachStock'):
            with self.subTest(value=value), self.assertRaisesRegex(RuntimeError, 'unknown or ambiguous'):
                refs.hide_targets(self.info, value, 'Replacement')
        referenced = self.attachment('ExistingStock', 'stock', 'PPWF_Stock')
        referenced['existing_sid'] = 'SomeOtherModStock'
        referenced['settings'].use_existing = True
        with self.assertRaisesRegex(RuntimeError, 'unknown or ambiguous'):
            refs.hide_targets(self.info, 'GunOld_AttachExistingStock', 'Replacement')
        with self.assertRaisesRegex(RuntimeError, 'not mod-owned'):
            refs.hide_targets(self.info, referenced['sid'], 'Replacement')
        with self.assertRaisesRegex(RuntimeError, 'duplicate replacement'):
            refs.hide_targets(self.info, 'Stock, GunOld_AttachStock', 'Replacement')

    def test_wrong_reference_kinds_donors_and_external_ids_are_explicit_errors(self):
        item = self.custom()[0]
        item.attachments = 'GunOldNamespace_AttachStock'
        with self.assertRaisesRegex(RuntimeError, 'unknown attachment'):
            weapon_upgrades.collect(self.info)
        item.allow_external = True
        self.assertEqual(weapon_upgrades.collect(self.info)[0]['values']['attachments'],
                         ['GunOldNamespace_AttachStock'])
        item.attachments = ''
        item.interchangeable = 'GunTest_AttachStock'
        with self.assertRaisesRegex(RuntimeError, 'unknown upgrade'):
            weapon_upgrades.collect(self.info)
        part = self.attachment('Quiet', 'silencer', 'TopRailViper')
        with self.assertRaisesRegex(RuntimeError, 'Silencer.*PlankScope'):
            refs.validate_donor(part['settings'], 'TopRailViper')
        self.assertEqual(bpy.ops.object.arsenal_cfg_donor(attachment_index=0, donor='EN_Silen_2'),
                         {'FINISHED'})
        refs.validate_donor(part['settings'], part['settings'].template_sid)

    def test_structural_types_choose_framework_inheritance_without_a_manual_donor(self):
        mesh = bpy.data.objects.new('Structural part', None)
        self.addCleanup(bpy.data.objects.remove, mesh)
        for kind, template in (('stock', 'PPWF_Stock'), ('barrel', 'PPWF_Barrel'),
                               ('handguard', 'PPWF_Handguard')):
            with self.subTest(kind=kind):
                self.cfg.attachments.clear()
                item = self.cfg.attachments.add()
                item.name, item.kind, item.socket = 'Part', kind, 'jnt_offset'
                item.mesh_object = mesh
                for legacy in ('', 'TopRailViper'):
                    item.template_sid = legacy
                    parts = weapon_cfg.collect_attachments(self.cfg, [(mesh, ())])
                    self.assertEqual(parts[0]['template'], template)
                    self.assertEqual(item.template_sid, legacy)
                    parts[0].update(sid='GunTest_AttachPart')
                    self.info['attachments'] = parts
                    text = weapon_cfg.attach_prototypes(self.info)
                    self.assertIn('{refurl=@PP_weapon_framework/ItemPrototypes.cfg;'
                                  f'refkey={template}}}', text)
                    self.assertNotIn('refkey=TopRailViper', text)
                    self.assertIn('bPermanent = true', text)
                    binding = weapon_cfg.compatible_attachment_sids(self.info)[0]
                    self.assertEqual(binding, {
                        'sid': 'GunTest_AttachPart', 'kind': kind, 'permanent': True,
                        'framework_template': template})
                    self.assertEqual(refs.required_plugins(self.info), ['PP_weapon_framework'])
                item.use_existing, item.existing_sid = True, 'OtherModsPart'
                self.info['attachments'] = weapon_cfg.collect_attachments(self.cfg, [])
                self.assertEqual(refs.required_plugins(self.info), [])

    def test_grip_infers_native_behaviour_without_a_manual_donor(self):
        from stalker2_arsenal import inventory_images
        mesh = bpy.data.objects.new('Grip part', None)
        self.addCleanup(bpy.data.objects.remove, mesh)
        self.cfg.setup_template = 'TemplateSMG'
        item = self.cfg.attachments.add()
        item.name, item.kind, item.socket = 'ShortBarrel', 'grip', 'jnt_offset'
        item.mesh_object = mesh
        for legacy in ('', 'TopRailViper', 'PPWF_Barrel'):
            with self.subTest(legacy=legacy):
                item.template_sid = legacy
                parts = weapon_cfg.collect_attachments(self.cfg, [(mesh, ())])
                self.assertEqual(parts[0]['template'], 'EN_Grip_1')
                self.assertEqual(item.template_sid, legacy)
                self.assertEqual(inventory_images.standalone_sid(item), 'EN_Grip_1')
                parts[0]['sid'] = 'GunTest_AttachShortBarrel'
                self.info['attachments'] = parts
                self.assertIn('refkey=EN_Grip_1', weapon_cfg.attach_prototypes(self.info))
                self.assertEqual(refs.required_plugins(self.info), [])
        item.use_existing, item.existing_sid = True, 'OtherModsGrip'
        parts = weapon_cfg.collect_attachments(self.cfg, [])
        self.assertEqual(parts[0]['existing_sid'], 'OtherModsGrip')
        self.assertEqual(inventory_images.standalone_sid(item), 'OtherModsGrip')

    def test_grip_wizard_ignores_stale_manual_behaviour(self):
        wizard = self.wizard(name='Vertical Grip', category='other', installation='ITEM')
        wizard.kind = 'grip'
        wizard.template_sid = 'PPWF_Barrel'
        self.cfg.advanced_editing = True
        wizard.step = 1
        controls = []
        layout = SimpleNamespace(
            label=lambda **kwargs: None,
            prop=lambda owner, prop, **kwargs: controls.append(prop),
            operator=lambda *args, **kwargs: SimpleNamespace())
        layout.row = lambda **kwargs: layout
        upgrade_editor.draw_wizard(layout, bpy.context)
        self.assertNotIn('template_sid', controls)
        self.assertNotIn('allow_external', controls)
        item = upgrade_editor.finish_wizard(self.cfg)
        self.assertEqual((item.kind, item.template_sid), ('grip', 'EN_Grip_1'))
        self.assertTrue(self.cfg.keep_upgrades)
        self.assertFalse(self.cfg.upgrades)
        parts = weapon_cfg.collect_attachments(self.cfg, [(item.mesh_object, ())])
        self.assertEqual(parts[0]['template'], 'EN_Grip_1')

    def test_framework_templates_cannot_be_used_as_native_donors(self):
        part = self.attachment('NotAStock', 'grip', 'PPWF_Stock')
        part['settings'].allow_external = True
        with self.assertRaisesRegex(RuntimeError, 'Stock'):
            refs.validate_donor(part['settings'], 'PPWF_Stock')

    def test_reference_checkbox_operator_keeps_selected_targets_and_manual_native_ids(self):
        item = self.custom()[0]
        part = self.attachment('SelectedPart')
        other = self.attachment('OtherPart')
        value = refs.token(part['settings'])
        result = bpy.ops.object.arsenal_cfg_references(
            upgrade_index=0, attachment_index=-1, field='attachments',
            choices=[{'name': 'SelectedPart', 'value': value, 'selected': True},
                     {'name': 'OtherPart', 'value': refs.token(other['settings']), 'selected': False}],
            external='EN_Laser_1')
        self.assertEqual(result, {'FINISHED'})
        self.assertEqual(item.attachments, value + ', EN_Laser_1')
        self.assertEqual(weapon_upgrades.collect(self.info)[0]['values']['attachments'],
                         [part['sid'], 'EN_Laser_1'])
        ui = SimpleNamespace(filter_name='selected', bitflag_filter_item=1, use_filter_invert=False)
        flags, _order = weapon_cfg.ARSENAL_UL_CfgReferenceChoices.filter_items(
            ui, None, self.cfg, 'attachments')
        self.assertEqual([entry.name for entry, flag in zip(self.cfg.attachments, flags) if flag & 1],
                         ['SelectedPart'])

    def test_toggling_base_tree_retains_custom_edits_and_images(self):
        items = self.custom()
        items[0].text_name = 'My upgrade'
        items[0].base_cost = 77
        items[0].image = bpy.data.images.new('Upgrade illustration', width=100, height=60, alpha=True)
        image = items[0].image
        self.cfg.keep_upgrades = True
        self.assertEqual(weapon_upgrades.files(self.info), {})
        self.cfg.keep_upgrades = False
        self.assertEqual(items[0].text_name, 'My upgrade')
        self.assertEqual(items[0].base_cost, 77)
        self.assertEqual(items[0].image, image)

    def test_custom_effect_values_export_mod_owned_sids_and_preserve_source(self):
        items = self.custom()
        item = items[1]
        original = item.effects[0].prototype
        item.effects[0].custom = True
        item.effects[0].prototype = 'DamagePos20Effect'
        item.effects[0].value_min = 15
        item.effects[0].value_max = 15
        self.assertEqual(bpy.ops.object.arsenal_cfg_upgrade_edit(action='ADD_EFFECT'), {'FINISHED'})
        effect = items[0].effects[-1]
        effect.prototype = 'RecoilDown20Effect'
        effect.custom = True
        effect.value_min = effect.value_max = -20
        text = '\n'.join(weapon_upgrades.files(self.info).values())
        self.assertIn('{refurl=@BaseGame/EffectPrototypes.cfg;refkey=DamagePos20Effect}', text)
        self.assertIn('ValueMin = 15.0%', text)
        self.assertIn('ValueMax = -20.0%', text)
        self.assertIn('= GunTest_Upgrade_Barrel_1_Effect1', text)
        self.assertEqual(weapon_upgrades.DEFAULTS['effects'][original]['ValueMin'], '25%')

    def test_invalid_dependencies_and_effects_block_export(self):
        items = self.custom()
        first, second = items[0], items[1]
        for value in (first.name, 'DoesNotExist', second.name + ',' + second.name):
            with self.subTest(value=value):
                first.required = value
                with self.assertRaises(RuntimeError):
                    weapon_upgrades.collect(self.info)
        first.required = second.name
        second.required = first.name
        with self.assertRaisesRegex(RuntimeError, 'cycle'):
            weapon_upgrades.collect(self.info)
        first.required = ''
        second.required = ''
        first.effects[0].custom = True
        first.effects[0].value_min, first.effects[0].value_max = 10, 5
        with self.assertRaisesRegex(RuntimeError, 'Min <= Max'):
            weapon_upgrades.collect(self.info)
        first.effects[0].value_min = 0
        first.effects[0].prototype = 'CanToggleOffsetAiming'
        with self.assertRaisesRegex(RuntimeError, 'numerical'):
            weapon_upgrades.collect(self.info)

    def test_grouped_effect_editor_exports_fixed_signed_value_and_preserves_legacy_range(self):
        effect = self.custom()[0].effects.add()
        effect.prototype = 'RecoilDown15Effect'
        self.assertEqual(effect.effect_type, 'Recoil')
        self.assertFalse(effect.custom)
        effect.effect_type = 'Recoil'
        self.assertTrue(effect.custom)
        effect.value = -23
        self.assertEqual((effect.value_min, effect.value_max), (-23, -23))
        text = '\n'.join(weapon_upgrades.files(self.info).values())
        self.assertIn('ValueMin = -23.0%', text)
        self.assertIn('ValueMax = -23.0%', text)
        effect.value_max = -20
        self.assertTrue(effect.use_range)
        effect.use_range = False
        self.assertEqual(effect.value_max, -23)
        effect.effect_type = 'ChangeFireTypes'
        self.assertFalse(effect.custom)
        effect.custom = True
        with self.assertRaisesRegex(RuntimeError, 'numerical'):
            weapon_upgrades.collect(self.info)
        effect.effect_type = 'ChangeAmmoTypes'
        effect.behaviour = 'ChangeAmmoTypes545Effect'
        self.assertEqual(effect.prototype, 'ChangeAmmoTypes545Effect')
        self.assertFalse(effect.custom)
        self.assertTrue(all(weapon_upgrades.DEFAULTS['effects'][row[0]]['Type'] ==
                            'EEffectType::ChangeAmmoTypes'
                            for row in weapon_upgrades.behaviour_items(effect, None)))

    def test_effect_colour_follows_stat_direction_and_unnamed_stats_are_hidden(self):
        item = self.custom()[0]
        item.effects.clear()
        weight, recoil, aimed = (item.effects.add() for _ in range(3))
        weight.effect_type, weight.value = 'WeaponItemWeight', -5
        recoil.effect_type, recoil.value = 'Recoil', 10
        aimed.effect_type, aimed.value = 'DispersionAimModifier', -10
        self.assertFalse(aimed.show_effect)
        self.assertTrue(weight.show_effect)
        self.assertIn('Recoil decrease', weapon_upgrades.effect_display_warning(recoil))
        text = '\n'.join(weapon_upgrades.files(self.info).values())
        positives = re.findall(r'Positive = EBeneficial::(\w+)', text)
        self.assertEqual(positives, ['Positive', 'Negative', 'Positive'])
        self.assertIn('ShowUpgradeEffect = false', text)
        weight.auto_benefit = False
        weight.beneficial = 'None'
        self.assertEqual(weapon_upgrades.effect_benefit(weight), 'None')
        aimed.effect_type = 'Recoil'
        self.assertTrue(aimed.show_effect)

    def test_fire_interval_effect_exports_signed_values_and_preserves_existing_enum(self):
        item = self.custom()[0]
        item.effects.clear()
        old, effect = item.effects.add(), item.effects.add()
        old['prototype'] = 241
        self.assertEqual(old.prototype, 'RecoilDown20Effect')
        effect.effect_type = 'FireInterval'
        self.assertEqual(effect.prototype, 'GunAK74_FireInterval')
        self.assertEqual(effect.value, -25)
        self.assertTrue(effect.percent)
        self.assertFalse(effect.show_effect)
        for value in (-15, 15):
            with self.subTest(value=value):
                effect.value = value
                self.assertEqual(weapon_upgrades.effect_benefit(effect), 'None')
                text = '\n'.join(weapon_upgrades.files(self.info).values())
                self.assertIn('{refurl=@BaseGame/EffectPrototypes.cfg;refkey=GunAK74_FireInterval}', text)
                self.assertIn(f'ValueMin = {value}.0%', text)
                self.assertIn(f'ValueMax = {value}.0%', text)
                self.assertIn('Positive = EBeneficial::None', text)
                self.assertIn('ShowUpgradeEffect = false', text)
        effect.show_effect = True
        self.assertIn('not been verified', weapon_upgrades.effect_display_warning(effect))
        effect.auto_benefit = False
        effect.beneficial = 'Positive'
        self.assertEqual(weapon_upgrades.effect_benefit(effect), 'Positive')
        self.assertEqual(old.prototype, 'RecoilDown20Effect')

    def test_rename_or_remove_referenced_upgrade_requires_repair(self):
        items = self.custom()
        items[1].name = items[0].name
        with self.assertRaisesRegex(RuntimeError, 'unique'):
            weapon_upgrades.collect(self.info)
        weapon_upgrades.seed_tree(self.cfg)
        self.cfg.active_upgrade = 1
        removed_name = self.cfg.upgrades[self.cfg.active_upgrade].name
        bpy.ops.object.arsenal_cfg_upgrade_edit(action='REMOVE')
        weapon_upgrades.collect(self.info)
        for item in self.cfg.upgrades:
            for value in (item.required, item.blocking, item.interchangeable):
                self.assertNotIn(removed_name, value.split(','))

    def test_empty_custom_tree_stays_empty_until_explicit_reset_or_add(self):
        items = self.custom()
        items.clear()
        self.assertEqual(weapon_upgrades.upgrade_sids(self.info), [])
        self.cfg.keep_upgrades = True
        self.cfg.keep_upgrades = False
        self.assertFalse(items)
        bpy.ops.object.arsenal_cfg_upgrade_edit(action='ADD')
        self.assertEqual(len(items), 1)
        bpy.ops.object.arsenal_cfg_upgrade_edit(action='REMOVE')
        bpy.ops.object.arsenal_cfg_upgrade_edit(action='ADD')
        self.assertEqual(len(items), 1)
        bpy.ops.object.arsenal_cfg_upgrade_edit(action='RESET')
        self.assertEqual(len(items), len(PRESETS['TemplatePistol']['upgrades']))

    def test_laser_gate_uses_custom_upgrade_and_custom_attachment_reference(self):
        self.custom()
        self.cfg.allow_laser = True
        text = weapon_cfg.general_setup(self.info)
        self.assertIn('[0] = GunTest_Upgrade_Attachment_Laser', text)
        self.attachment('Laser', 'laser', 'EN_Laser_1')
        text = '\n'.join(weapon_upgrades.files(self.info).values())
        self.assertIn('[0] = GunTest_AttachLaser', text)
        self.assertNotIn('[0] = EN_Laser_1', text)

    def test_localization_and_module_image_export_are_packed_and_mod_owned(self):
        item = self.custom()[0]
        item.text_name = 'My laser'
        item.text_description = 'Line 1\\nLine 2'
        item.text_language = 'fr'
        item.text_name = 'Mon laser'
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / 'module.png')
            image = bpy.data.images.new('Selected illustration', width=80, height=40, alpha=True)
            image.file_format = 'PNG'
            image.save(filepath=path)
            bpy.ops.arsenal.inventory_image_file(filepath=path, upgrade_index=0,
                                                magazine_index=-1, attachment_index=-1, family='upgrade')
            self.assertEqual(tuple(item.image.size), (80, 40))
            self.assertIsNotNone(item.image.packed_file)
            info = dict(self.info, output_root=folder)
            entries = weapon_cfg.localization_entries(info)
            name = next(e for e in entries if e['SID'] == 'sid_upgrades_GunTest_Upgrade_Attachment_Laser_name')
            self.assertEqual(name['LanguagesToLocalizedStrings'],
                             {'ELocalizationLanguage::English': 'My laser', 'ELocalizationLanguage::French': 'Mon laser'})
            images = weapon_upgrades.export_images(info)
            self.assertEqual(len(images), 1)
            self.assertEqual(images[0]['family'], 'upgrade_module')
            self.assertTrue(Path(folder, images[0]['file']).is_file())
            text = '\n'.join(weapon_upgrades.files(info).values())
            self.assertIn('Text = ' + name['SID'], text)
            self.assertIn(images[0]['asset'], text)
            bpy.ops.object.arsenal_cfg_upgrade_edit(action='CLEAR_IMAGE')
            self.assertIsNone(item.image)
            self.assertIn('Image = ' + weapon_upgrades.prototype(item)['Image'],
                          '\n'.join(weapon_upgrades.files(info).values()))

    def test_custom_cfg_files_and_manifest_include_upgrade_images_and_text(self):
        item = self.custom()[0]
        item.text_name = 'Custom upgrade'
        item.image = bpy.data.images.new('Module', width=64, height=64, alpha=True)
        info = dict(self.info, attachments=[])
        files = weapon_cfg.cfg_files(info)
        self.assertTrue(any(path.endswith('TestUpgradePrototypes.cfg') for path in files))
        self.assertTrue(any(path.endswith('TestUpgradeEffects.cfg') for path in files))
        with tempfile.TemporaryDirectory() as folder:
            static = str(Path(folder) / 'SM_Test.fbx')
            Path(static).touch()
            self.scene.arsenal_export.output_folder = folder
            self.scene.arsenal_export.unreal_mount = 'TestMod'
            info['output_root'] = folder
            rig = SimpleNamespace(data=SimpleNamespace(bones={'Weapon': SimpleNamespace()}))
            with patch.object(export_unreal.animation_export, '_build_static_plan',
                              return_value=(rig, None, {}, [('test', 'SM_Test', static)])), \
                    patch.object(export_unreal.animation_export, 'weapon_name', return_value='test'), \
                    patch.object(export_unreal.static_mesh, 'plan_static_meshes', return_value=('test', [])), \
                    patch.object(export_unreal.static_mesh, 'world_mesh_sockets', return_value=None), \
                    patch.object(export_unreal.static_mesh, 'classify_meshes',
                                 return_value=(SimpleNamespace(material_slots=[]), [], [])), \
                    patch.object(export_unreal.export_skeleton, 'plan_skeleton', side_effect=ValueError('no donor')), \
                    patch.object(weapon_cfg, 'build_context', return_value=info):
                _script, normal = export_unreal.write_unreal_import(bpy.context)
                self.assertNotIn('replacement_weapon', normal)
                self.assertEqual(normal['required_plugins'], [])
                stock = self.attachment('Stock', 'stock', 'PPWF_Stock')
                info['attachments'] = [stock]
                self.cfg.replace_base_weapon = True
                info.update(sid='GunUDP_HG', general_sid='GunTest_HG')
                script, replacement = export_unreal.write_unreal_import(bpy.context)
                self.assertEqual(replacement['replacement_weapon'], 'GunUDP_HG')
                self.assertEqual(replacement['distribution']['sid'], 'GunUDP_HG')
                self.assertEqual(replacement['distribution']['operations'], [])
                self.assertEqual(replacement['required_plugins'], ['PP_weapon_framework'])
                self.assertTrue(replacement['attachments'][0]['permanent'])
                self.assertEqual(replacement['attachments'][0]['framework_template'], 'PPWF_Stock')
                self.assertNotIn('source_sid', replacement['attachments'][0])
                compile(Path(script).read_text(encoding='utf-8'), script, 'exec')
            manifest = json.loads(Path(folder, 'import_test.json').read_text())
            self.assertEqual(manifest['ui_images'][0]['family'], 'upgrade_module')
            self.assertEqual(manifest['localization'][0]['SID'], 'sid_upgrades_GunTest_Upgrade_Attachment_Laser_name')
            self.assertEqual(manifest['distribution']['technician_upgrades'],
                             weapon_upgrades.technician_upgrades(info))

    def test_custom_upgrade_settings_survive_blend_round_trip(self):
        item = self.custom()[0]
        item.text_name = 'Persistent upgrade'
        item.effects[0].custom = True
        item.effects[0].value_min = item.effects[0].value_max = -12
        item.required_items = 'CustomBlueprint'
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / 'tree.blend')
            bpy.data.libraries.write(path, {self.scene})
            with bpy.data.libraries.load(path, link=False) as (_available, loaded):
                loaded.scenes = [self.scene.name]
            restored = loaded.scenes[0]
            try:
                cfg = restored.arsenal_cfg
                self.assertFalse(cfg.keep_upgrades)
                self.assertEqual(cfg.upgrades[0].text_name, 'Persistent upgrade')
                self.assertEqual(cfg.upgrades[0].effects[0].value_min, -12)
                self.assertEqual(cfg.upgrades[0].required_items, 'CustomBlueprint')
            finally:
                bpy.data.scenes.remove(restored, do_unlink=True)

    def test_custom_tree_panel_wires_each_button_with_explicit_actions_and_targets(self):
        self.custom()
        self.cfg.active_upgrade = 1
        self.cfg.editor_tab = 'UPGRADES'
        self.cfg.editor_visual = self.cfg.editor_gameplay = True
        self.cfg.advanced_editing = self.cfg.editor_advanced = True

        class Layout:
            def __init__(self):
                self.buttons = []

            def row(self, **kwargs):
                return self

            box = column = row

            def label(self, **kwargs):
                pass

            def prop(self, *args, **kwargs):
                pass

            def template_list(self, *args, **kwargs):
                pass

            def operator(self, name, **kwargs):
                properties = SimpleNamespace(action='REMOVE_EFFECT', magazine_index=8,
                                             attachment_index=8, upgrade_index=8, remove=True)
                self.buttons.append((name, properties))
                return properties

        layout = Layout()
        panel = SimpleNamespace(layout=layout, props=lambda *args: None)
        weapon_cfg.ARSENAL_PT_CfgAttachments.draw(panel, bpy.context)
        actions = [properties.action for name, properties in layout.buttons
                   if name == 'object.arsenal_cfg_upgrade_edit']
        self.assertEqual(actions, ['ADD', 'REMOVE', 'CLEAR_IMAGE', 'ADD_EFFECT', 'REMOVE_EFFECT', 'RESET'])
        active = self.cfg.active_upgrade
        self.assertNotIn(active, upgrade_editor.attachment_upgrade_indices(self.cfg))
        image = next(properties for name, properties in layout.buttons if name == 'arsenal.inventory_image_file')
        self.assertEqual((image.upgrade_index, image.magazine_index, image.attachment_index), (active, -1, -1))
        clear_text = next(properties for name, properties in layout.buttons
                          if name == 'object.arsenal_cfg_clear_text')
        self.assertEqual((clear_text.upgrade_index, clear_text.magazine_index, clear_text.attachment_index),
                         (active, -1, -1))

    def wizard(self, name='Folding Stock', category='stock', installation='UPGRADE'):
        bpy.ops.object.arsenal_attachment_wizard(action='START')
        wizard = self.cfg.attachment_wizard
        wizard.display_name, wizard.category, wizard.installation = name, category, installation
        mesh = bpy.data.meshes.new('Wizard mesh')
        obj = bpy.data.objects.new('Wizard part', mesh)
        self.scene.collection.objects.link(obj)
        self.addCleanup(bpy.data.meshes.remove, mesh)
        self.addCleanup(bpy.data.objects.remove, obj, do_unlink=True)
        wizard.mesh_object = obj
        return wizard

    def test_quick_create_builds_linked_upgrade_replacements_and_signed_effects(self):
        part = self.attachment('StandardStock', 'stock', 'PPWF_Stock')
        wizard = self.wizard()
        part['settings'].mesh_object = wizard.mesh_object
        part['settings'].socket = 'jnt_offset'
        wizard.replacements[0].selected = True
        bpy.ops.object.arsenal_attachment_wizard(action='ADD_EFFECT')
        wizard.effects[0].value = -7
        self.assertEqual(bpy.ops.object.arsenal_attachment_wizard(action='FINISH'), {'FINISHED'})
        self.assertFalse(self.cfg.keep_upgrades)
        stock = self.cfg.attachments[-1]
        self.assertEqual(stock.text_name, 'Folding Stock')
        self.assertTrue(stock.technician_only)
        self.assertEqual(stock.hide_default_mesh, refs.token(part['settings']))
        linked = list(upgrade_editor.linked_upgrades(self.cfg, stock))
        self.assertEqual(len(linked), 1)
        upgrade = linked[0][1]
        self.assertEqual(upgrade.effects[0].value, -7)
        self.assertFalse(upgrade.separate_item)
        records = weapon_cfg.collect_attachments(self.cfg, [(wizard.mesh_object, ())])
        self.assertEqual(records[-1]['kind'], 'stock')
        for record in records:
            record['sid'] = f'GunTest_Attach{record["name"]}'
        self.info['attachments'] = records
        text = '\n'.join(weapon_upgrades.files(self.info).values())
        self.assertIn('[0] = GunTest_AttachFoldingStock', text)
        self.assertIn('ValueMin = -7.0%', text)
        self.assertNotIn(refs.token(stock), text)

    def test_quick_create_cancel_and_validation_do_not_activate_or_modify_the_tree(self):
        wizard = self.wizard()
        wizard.socket = 'invalid socket'
        before = (len(self.cfg.attachments), len(self.cfg.upgrades), self.cfg.keep_upgrades)
        with self.assertRaisesRegex(RuntimeError, 'socket'):
            upgrade_editor.finish_wizard(self.cfg)
        self.assertEqual((len(self.cfg.attachments), len(self.cfg.upgrades), self.cfg.keep_upgrades), before)
        bpy.ops.object.arsenal_attachment_wizard(action='CANCEL')
        self.assertFalse(self.cfg.wizard_open)
        self.assertEqual((len(self.cfg.attachments), len(self.cfg.upgrades), self.cfg.keep_upgrades), before)

    def test_quick_create_preserves_saved_custom_tree_and_rolls_back_failed_image_assignment(self):
        existing = self.custom()[0]
        existing.text_name, existing.base_cost = 'Keep this', 4321
        self.cfg.keep_upgrades = True
        wizard = self.wizard()
        before = (len(self.cfg.attachments), len(self.cfg.upgrades), self.cfg.upgrade_template)
        from stalker2_arsenal import inventory_images
        with patch.object(inventory_images, 'assign_image', side_effect=RuntimeError('Cannot pack image')):
            with self.assertRaisesRegex(RuntimeError, 'Cannot pack'):
                upgrade_editor.finish_wizard(self.cfg)
        self.assertEqual((len(self.cfg.attachments), len(self.cfg.upgrades), self.cfg.upgrade_template), before)
        self.assertTrue(self.cfg.keep_upgrades)
        upgrade_editor.finish_wizard(self.cfg)
        self.assertEqual(self.cfg.upgrades[0].text_name, 'Keep this')
        self.assertEqual(self.cfg.upgrades[0].base_cost, 4321)
        self.assertEqual(len(self.cfg.upgrades), before[1] + 1)
        self.assertFalse(self.cfg.keep_upgrades)

    def test_separate_and_default_creation_do_not_clone_the_upgrade_tree(self):
        for mode in ('ITEM', 'DEFAULT'):
            with self.subTest(mode=mode):
                wizard = self.wizard(name='Laser', category='laser', installation=mode)
                item = upgrade_editor.finish_wizard(self.cfg)
                self.assertEqual(item.kind, 'laser')
                self.assertEqual(item.preinstalled, mode == 'DEFAULT')
                self.assertFalse(item.technician_only)
                refs.validate_donor(item, item.template_sid)
                self.assertTrue(self.cfg.keep_upgrades)
                self.assertFalse(self.cfg.upgrades)
        self.assertNotEqual(self.cfg.attachments[0].name, self.cfg.attachments[1].name)

    def test_default_part_finishes_after_mesh_selection_and_ignores_skipped_wizard_data(self):
        wizard = self.wizard(name='Standard Stock', installation='DEFAULT')
        bpy.ops.object.arsenal_attachment_wizard(action='NEXT')
        self.assertEqual(wizard.step, 1)
        wizard.effects.add()
        choice = wizard.replacements.add()
        choice.value, choice.selected = 'removed_part', True
        image = bpy.data.images.new('Unused wizard image', width=3, height=5)
        wizard.inventory_image, wizard.upgrade_image = image, image
        wizard.description = 'Unused default-part description'

        class Layout:
            def __init__(self):
                self.buttons, self.labels = [], []

            def label(self, **kwargs):
                self.labels.append(kwargs.get('text', ''))

            def operator(self, name, **kwargs):
                props = SimpleNamespace()
                self.buttons.append((kwargs.get('text'), props))
                return props

            def __getattr__(self, name):
                return lambda *args, **kwargs: self

        layout = Layout()
        wizard.step = 4
        upgrade_editor.draw_wizard(layout, bpy.context)
        self.assertEqual(wizard.step, 4)
        self.assertTrue(any('2/2: Select Mesh' in label for label in layout.labels))
        create = next(props for text, props in layout.buttons if text == 'Create')
        self.assertEqual(create.action, 'FINISH')
        bpy.ops.object.arsenal_attachment_wizard(action='BACK')
        self.assertEqual(wizard.step, 0)
        bpy.ops.object.arsenal_attachment_wizard(action='NEXT')
        self.assertEqual(wizard.step, 1)
        self.assertEqual(bpy.ops.object.arsenal_attachment_wizard(action=create.action), {'FINISHED'})
        item = self.cfg.attachments[0]
        self.assertTrue(item.preinstalled)
        self.assertFalse(self.cfg.upgrades)
        self.assertTrue(self.cfg.keep_upgrades)
        self.assertEqual((item.hide_default_mesh, item.text_description), ('', ''))
        self.assertIsNone(item.inventory_image)
        self.assertIsNone(item.upgrade_image)

    def test_wizard_prefers_existing_root_socket_and_rejects_bone_names_before_creation(self):
        for name in ('SocketOffset', 'jnt_offsetSocket'):
            self.scene.arsenal_sockets.entries.add().socket_name = name
        wizard = self.wizard()
        self.assertEqual(wizard.socket, 'jnt_offsetSocket')
        wizard.socket = 'jnt_offset'
        with self.assertRaisesRegex(RuntimeError, 'Choose "jnt_offsetSocket"'):
            upgrade_editor.validate_wizard(self.cfg, 1)
        self.assertFalse(self.cfg.attachments)
        self.assertTrue(self.cfg.keep_upgrades)
        self.scene.arsenal_sockets.entries.remove(1)
        upgrade_editor.wizard_category_changed(wizard, bpy.context)
        self.assertEqual(wizard.socket, 'SocketOffset')

    def test_inline_effect_buttons_edit_the_linked_upgrade_not_the_unrelated_active_one(self):
        upgrades = self.custom()
        self.cfg.active_upgrade = 0
        first_count, target_count = len(upgrades[0].effects), len(upgrades[1].effects)
        result = bpy.ops.object.arsenal_cfg_upgrade_edit(action='ADD_EFFECT', upgrade_index=1)
        self.assertEqual(result, {'FINISHED'})
        self.assertEqual(len(upgrades[0].effects), first_count)
        self.assertEqual(len(upgrades[1].effects), target_count + 1)
        effect = upgrades[1].effects[-1]
        effect.custom = False
        effect.value = -12
        self.assertTrue(effect.custom)
        effect.custom = False
        effect.show_effect = False
        self.assertTrue(effect.custom)

    def test_editor_discloses_visual_and_technical_fields_only_on_request(self):
        self.attachment('FoldingStock', 'stock', 'PPWF_Stock')
        self.cfg.attachments[0].kind = 'laser'

        class Layout:
            def __init__(self):
                self.fields, self.buttons = [], []

            def prop(self, owner, name, **kwargs):
                self.fields.append(name)

            def operator(self, name, **kwargs):
                self.buttons.append(name)
                return SimpleNamespace()

            def __getattr__(self, name):
                return lambda *args, **kwargs: self

        layout = Layout()
        upgrade_editor.draw(layout, bpy.context)
        self.assertIn('text_name', layout.fields)
        self.assertNotIn('mesh_object', layout.fields)
        self.assertNotIn('template_sid', layout.fields)
        self.cfg.editor_visual = True
        layout = Layout()
        upgrade_editor.draw(layout, bpy.context)
        self.assertIn('mesh_object', layout.fields)
        self.assertNotIn('template_sid', layout.fields)
        self.cfg.advanced_editing = self.cfg.editor_advanced = True
        layout = Layout()
        upgrade_editor.draw(layout, bpy.context)
        self.assertIn('template_sid', layout.fields)
        self.assertIn('localization_sid', layout.fields)
        item = self.cfg.attachments[0]
        item.text_name, item.text_description = 'Saved name', 'Saved description'
        for existing, preinstalled in ((True, False), (False, True), (True, True), (False, False)):
            with self.subTest(existing=existing, preinstalled=preinstalled):
                item.use_existing, item.preinstalled = existing, preinstalled
                layout = Layout()
                upgrade_editor.draw(layout, bpy.context)
                for field in ('text_language', 'text_name', 'text_description', 'localization_sid'):
                    self.assertEqual(field in layout.fields, not (existing or preinstalled))
                self.assertEqual((item.text_name, item.text_description), ('Saved name', 'Saved description'))
        self.cfg.editor_tab = 'ECONOMY'
        layout = Layout()
        upgrade_editor.draw(layout, bpy.context)
        self.assertNotIn('mesh_object', layout.fields)
        self.assertNotIn('text_name', layout.fields)
        self.assertTrue(weapon_cfg.ARSENAL_PT_CfgTraders.poll(bpy.context))
        self.cfg.editor_tab = 'ATTACHMENTS'
        self.assertFalse(weapon_cfg.ARSENAL_PT_CfgTraders.poll(bpy.context))

    def test_wizard_navigation_and_late_failure_leave_an_unedited_weapon_unchanged(self):
        wizard = self.wizard()
        for step in range(4):
            self.assertEqual(wizard.step, step)
            self.assertEqual(bpy.ops.object.arsenal_attachment_wizard(action='NEXT'), {'FINISHED'})
            self.assertFalse(self.cfg.attachments)
            self.assertTrue(self.cfg.keep_upgrades)
        self.assertEqual(wizard.step, 4)
        with patch.object(upgrade_editor, 'add_linked_upgrade', wraps=upgrade_editor.add_linked_upgrade) as add:
            original = add._mock_wraps
            def fail(cfg, item):
                original(cfg, item)
                raise RuntimeError('Creation failed after seeding')
            add.side_effect = fail
            with self.assertRaisesRegex(RuntimeError, 'after seeding'):
                upgrade_editor.finish_wizard(self.cfg)
        self.assertTrue(self.cfg.keep_upgrades)
        self.assertFalse(self.cfg.attachments)
        self.assertFalse(self.cfg.upgrades)
        self.assertEqual(self.cfg.upgrade_template, '')
        self.assertEqual(bpy.ops.object.arsenal_attachment_wizard(action='BACK'), {'FINISHED'})
        self.assertEqual(wizard.step, 3)

    def test_existing_full_sid_links_are_reused_and_multiple_installations_are_not_silently_overwritten(self):
        upgrades = self.custom()
        part = self.attachment('FoldingStock', 'stock', 'PPWF_Stock')['settings']
        upgrades[0].attachments = 'GunOldProjectName_AttachFoldingStock'
        upgrades[0].base_cost = 2468
        self.assertEqual([index for index, _item in upgrade_editor.linked_upgrades(self.cfg, part)], [0])
        before = len(upgrades)
        reused = upgrade_editor.add_linked_upgrade(self.cfg, part)
        self.assertEqual(reused, upgrades[0])
        self.assertEqual(reused.base_cost, 2468)
        self.assertEqual(len(upgrades), before)
        resolved = refs.attachment_refs(self.info, upgrades[0].attachments, 'Installation')
        self.assertEqual(resolved, ['GunTest_AttachFoldingStock'])
        external = refs.attachment_refs(self.info, upgrades[0].attachments, 'Installation', allow_external=True)
        self.assertEqual(external, ['GunOldProjectName_AttachFoldingStock'])
        upgrades[1].attachments = refs.token(part)
        with self.assertRaisesRegex(RuntimeError, 'multiple upgrades'):
            upgrade_editor.add_linked_upgrade(self.cfg, part)
        self.assertEqual(len(upgrades), before)
        self.assertEqual([index for index, _item in upgrade_editor.linked_upgrades(self.cfg, part)], [0, 1])

    def test_attachment_installations_are_hidden_from_the_upgrade_list_even_without_the_legacy_mesh_flag(self):
        upgrades = self.custom()
        part = self.attachment('LaserPreview', 'laser', 'EN_Laser_1')['settings']
        part.use_existing, part.existing_sid = True, 'EN_Laser_1'
        upgrades[0].attachments, upgrades[0].has_mesh = 'EN_Laser_1', False
        upgrades[1].attachments = refs.token(part)
        state = SimpleNamespace(filter_name='', use_filter_invert=False, bitflag_filter_item=1)
        flags, _order = upgrade_editor.ARSENAL_UL_EditorItems.filter_items(
            state, bpy.context, self.cfg, 'upgrades')
        self.assertEqual(flags[:3], [0, 0, 1])
        state.filter_name, state.use_filter_invert = 'not a matching name', True
        flags, _order = upgrade_editor.ARSENAL_UL_EditorItems.filter_items(
            state, bpy.context, self.cfg, 'upgrades')
        self.assertEqual(flags[:3], [0, 0, 1])
        self.cfg.active_upgrade = 0
        labels = []
        with patch.object(upgrade_editor, 'draw_item_list'), patch.object(upgrade_editor, 'section', return_value=None):
            upgrade_editor.draw_upgrade(SimpleNamespace(
                label=lambda **kwargs: labels.append(kwargs.get('text', '')),
                operator=lambda *args, **kwargs: SimpleNamespace()), bpy.context)
        self.assertEqual(self.cfg.active_upgrade, 0)
        self.assertTrue(any('Select an upgrade' in label for label in labels))
        self.assertEqual(len(upgrades), len(weapon_upgrades.DEFAULTS['templates'][self.cfg.setup_template]))

    def test_selecting_an_installation_opens_its_attachment_and_reordering_skips_hidden_installations(self):
        upgrades = self.custom()
        upgrades[0].attachments = ''
        part = self.attachment('LaserPreview', 'laser', 'EN_Laser_1')['settings']
        upgrades[1].attachments = refs.token(part)
        self.cfg.active_upgrade = 0
        bpy.ops.object.arsenal_upgrade_editor(action='SELECT', index=1)
        self.assertEqual((self.cfg.editor_tab, self.cfg.active_attachment, self.cfg.active_upgrade),
                         ('ATTACHMENTS', 0, 1))
        first, third = upgrades[0].name, upgrades[2].name
        self.cfg.active_upgrade = 2
        bpy.ops.object.arsenal_upgrade_editor(action='UPGRADE_UP')
        self.assertEqual(upgrades[0].name, third)
        self.assertEqual(upgrades[1].name, first)
        self.assertEqual(list(upgrade_editor.linked_upgrades(self.cfg, part))[0][0], 2)

    def test_attachment_editor_keeps_all_installation_controls_and_targets_the_selected_duplicate(self):
        upgrades = self.custom()
        part = self.attachment('CustomLaser', 'laser', 'EN_Laser_1')['settings']
        upgrades[0].attachments = upgrades[1].attachments = refs.token(part)
        self.cfg.active_upgrade = 1
        self.cfg.editor_visual = self.cfg.editor_images = self.cfg.editor_gameplay = True
        self.cfg.editor_requirements = self.cfg.editor_tree = True
        self.cfg.editor_advanced = self.cfg.advanced_editing = True

        class Layout:
            def __init__(self):
                self.fields, self.buttons, self.labels = [], [], []

            def prop(self, owner, name, **kwargs):
                self.fields.append((owner, name))

            def label(self, **kwargs):
                self.labels.append(kwargs.get('text', ''))

            def operator(self, name, **kwargs):
                props = SimpleNamespace()
                self.buttons.append((name, props))
                return props

            def __getattr__(self, name):
                return lambda *args, **kwargs: self

        layout = Layout()
        upgrade_editor.draw_attachment(layout, bpy.context)
        for field in ('base_cost', 'integral_silencer', 'target_part', 'layout_column',
                      'vertical', 'name', 'keep_restrictions', 'connection_lines'):
            self.assertIn((upgrades[1], field), layout.fields)
        self.assertTrue(any('Multiple upgrades' in text for text in layout.labels))
        for name, props in layout.buttons:
            if name == 'object.arsenal_cfg_upgrade_edit' or (
                    name == 'arsenal.inventory_image_file' and props.attachment_index == -1):
                self.assertEqual(props.upgrade_index, 1)
        self.assertEqual(len(upgrades), len(weapon_upgrades.DEFAULTS['templates'][self.cfg.setup_template]))

    def test_existing_sight_controls_and_linked_upgrade_survive_conversion(self):
        wizard = self.wizard(name='RDS', category='scope')
        wizard.socket = 'ColimScopeSocket'
        sight = upgrade_editor.finish_wizard(self.cfg)
        linked = list(upgrade_editor.linked_upgrades(self.cfg, sight))
        self.assertEqual(len(linked), 1)
        upgrade = linked[0][1]
        original_link = upgrade.attachments
        self.cfg.advanced_editing = False

        class Layout:
            def __init__(self):
                self.fields, self.labels = [], []

            def prop(self, owner, name, **kwargs):
                self.fields.append((owner, name, kwargs.get('text')))

            def label(self, **kwargs):
                self.labels.append(kwargs.get('text', ''))

            def operator(self, *args, **kwargs):
                return SimpleNamespace()

            def __getattr__(self, name):
                return lambda *args, **kwargs: self

        def draw():
            layout = Layout()
            with patch.object(upgrade_editor, 'section', side_effect=lambda layout, cfg, key, title:
                              layout if key in ('basic', 'visual') else None), \
                    patch.object(weapon_cfg, 'draw_localization'), patch.object(weapon_cfg, 'draw_references'):
                upgrade_editor.draw_attachment(layout, bpy.context)
            return layout

        layout = draw()
        self.assertIn((sight, 'use_existing', None), layout.fields)
        self.assertNotIn((sight, 'existing_sid', None), layout.fields)
        sight.use_existing, sight.existing_sid = True, 'EN_ColimScope_1'
        layout = draw()
        self.assertIn((sight, 'existing_sid', None), layout.fields)
        self.assertIn((sight, 'mesh_object', 'Preview Mesh'), layout.fields)
        self.assertTrue(any('existing item supplies' in label for label in layout.labels))
        self.assertEqual(upgrade.attachments, original_link)
        self.assertEqual(list(upgrade_editor.linked_upgrades(self.cfg, sight))[0][1], upgrade)
        records = weapon_cfg.collect_attachments(self.cfg, [])
        records[0]['sid'] = sight.existing_sid
        self.info['attachments'] = records
        self.assertEqual(next(row for row in weapon_upgrades.collect(self.info)
                              if row['settings'] == upgrade)['values']['attachments'], ['EN_ColimScope_1'])
        self.assertNotIn('EN_ColimScope_1', weapon_cfg.attach_prototypes(self.info))
        self.assertIn('AttachPrototypeSID = EN_ColimScope_1', weapon_cfg.general_setup(self.info))

    def test_removed_parts_and_empty_mesh_installations_have_visible_cleanup_controls(self):
        upgrades = self.custom()
        upgrades[0].has_mesh, upgrades[0].attachments = True, ''
        upgrades[1].attachments = 'GunOld_AttachRemovedStock'
        self.assertEqual(upgrade_editor.unlinked_upgrade_indices(self.cfg), {0, 1})
        state = SimpleNamespace(filter_name='never matches', use_filter_invert=True, bitflag_filter_item=1)
        flags, _order = upgrade_editor.ARSENAL_UL_EditorItems.filter_items(
            state, bpy.context, self.cfg, 'upgrades')
        self.assertEqual(flags[:3], [0, 0, 1])

        class Layout:
            def __init__(self):
                self.labels, self.buttons = [], []

            def label(self, **kwargs):
                self.labels.append(kwargs.get('text', ''))

            def operator(self, name, **kwargs):
                props = SimpleNamespace()
                self.buttons.append((name, props))
                return props

            def __getattr__(self, name):
                return lambda *args, **kwargs: self

        layout = Layout()
        upgrade_editor.draw_unlinked_upgrades(layout, bpy.context)
        self.assertIn('Unlinked Attachment Upgrades', layout.labels)
        repair = [props for name, props in layout.buttons if name == 'object.arsenal_cfg_references']
        remove = [props for name, props in layout.buttons if name == 'object.arsenal_cfg_upgrade_edit']
        self.assertEqual([props.upgrade_index for props in repair], [0, 1])
        self.assertTrue(all(props.replace_links and props.attachment_index == -1 for props in repair))
        self.assertEqual([props.upgrade_index for props in remove], [0, 1])
        self.assertTrue(all(props.action == 'REMOVE' and props.confirm_removal for props in remove))
        self.assertEqual(upgrades[1].attachments, 'GunOld_AttachRemovedStock')

    def test_reassigning_an_orphan_replaces_stale_links_without_changing_effects_or_cost(self):
        upgrade = self.custom()[0]
        upgrade.attachments, upgrade.has_mesh = 'GunOld_AttachFullStock', True
        upgrade.base_cost = 2468
        effects = [effect.prototype for effect in upgrade.effects]
        part = self.attachment('SolidStock', 'stock', 'PPWF_Stock')['settings']
        with self.assertRaisesRegex(RuntimeError, 'Choose at least one attachment'):
            bpy.ops.object.arsenal_cfg_references(
                upgrade_index=0, attachment_index=-1, field='attachments',
                replace_links=True, choices=[], external='')
        self.assertEqual(upgrade.attachments, 'GunOld_AttachFullStock')
        choices = self.cfg.attachment_wizard.replacements
        properties = SimpleNamespace(
            upgrade_index=0, attachment_index=-1, field='attachments', replace_links=True,
            choices=choices, external='GunOld_AttachFullStock', owner=lambda cfg: upgrade)
        context = SimpleNamespace(scene=self.scene, window_manager=SimpleNamespace(
            invoke_props_dialog=lambda operator, **kwargs: {'RUNNING_MODAL'}))
        self.assertEqual(weapon_cfg.ARSENAL_OT_CfgReferences.invoke(properties, context, None), {'RUNNING_MODAL'})
        self.assertEqual(properties.external, '')
        self.assertFalse(choices[0].selected)
        self.assertEqual(upgrade.attachments, 'GunOld_AttachFullStock')
        choices[0].selected = True
        self.cfg.editor_tab = 'UPGRADES'
        self.assertEqual(weapon_cfg.ARSENAL_OT_CfgReferences.execute(properties, bpy.context), {'FINISHED'})
        self.assertEqual(upgrade.attachments, refs.token(part))
        self.assertEqual(upgrade.base_cost, 2468)
        self.assertEqual([effect.prototype for effect in upgrade.effects], effects)
        self.assertEqual((self.cfg.editor_tab, self.cfg.active_attachment), ('ATTACHMENTS', 0))
        self.assertNotIn(0, upgrade_editor.unlinked_upgrade_indices(self.cfg))
        self.assertEqual(refs.attachment_refs(self.info, upgrade.attachments, 'Installation'),
                         ['GunTest_AttachSolidStock'])

    def test_removing_a_part_clears_legacy_links_but_keeps_its_installation_available_for_review(self):
        upgrade = self.custom()[0]
        self.attachment('FullStock', 'stock', 'PPWF_Stock')
        upgrade.attachments, upgrade.has_mesh = 'GunOld_AttachFullStock', False
        external = self.cfg.upgrades[1]
        external.attachments, external.allow_external = 'GunOld_AttachFullStock', True
        external.replace_default_mesh = 'GunOlder_AttachFullStock'
        buttcap = self.attachment('Buttcap', 'stock', 'PPWF_Stock')['settings']
        buttcap.hide_default_mesh = 'GunOldest_AttachFullStock'
        upgrade.base_cost = 2468
        effects = [effect.prototype for effect in upgrade.effects]
        self.assertEqual(bpy.ops.object.arsenal_cfg_attachment_edit(remove=True), {'FINISHED'})
        self.assertEqual(len(self.cfg.attachments), 1)
        self.assertEqual(buttcap.hide_default_mesh, '')
        self.assertEqual(upgrade.attachments, '')
        self.assertEqual(external.attachments, 'GunOld_AttachFullStock')
        self.assertEqual(external.replace_default_mesh, '')
        self.assertEqual(upgrade.base_cost, 2468)
        self.assertEqual([effect.prototype for effect in upgrade.effects], effects)
        self.assertIn(0, upgrade_editor.unlinked_upgrade_indices(self.cfg))

    def test_upgrades_tab_can_draw_read_only_and_create_meshless_upgrades_from_base_or_empty_trees(self):
        class ReadOnly:
            def __init__(self, value):
                object.__setattr__(self, 'value', value)

            def __getattr__(self, name):
                return getattr(self.value, name)

            def __setattr__(self, name, value):
                raise AssertionError('Drawing must not write scene properties: ' + name)

        class Layout:
            def __init__(self):
                self.buttons = []

            def operator(self, name, **kwargs):
                props = SimpleNamespace()
                self.buttons.append((name, kwargs.get('text'), props))
                return props

            def __getattr__(self, name):
                return lambda *args, **kwargs: self

        for mode in ('base', 'saved-base', 'empty', 'attachment-selected', 'mesh-only'):
            with self.subTest(mode=mode):
                self.cfg.keep_upgrades = True
                self.cfg.upgrades.clear()
                self.cfg.upgrade_template = ''
                if mode != 'base':
                    self.custom()
                    if mode == 'empty':
                        self.cfg.upgrades.clear()
                    elif mode == 'saved-base':
                        self.cfg.upgrades[0].base_cost = 9876
                        self.cfg.keep_upgrades = True
                    else:
                        self.cfg.active_upgrade = 0
                        if mode == 'mesh-only':
                            for item in self.cfg.upgrades:
                                item.has_mesh = True
                        self.assertIn(0, upgrade_editor.attachment_upgrade_indices(self.cfg))
                before = [(item.name, item.template_sid, item.base_cost, item.attachments, item.has_mesh)
                          for item in self.cfg.upgrades]
                layout = Layout()
                context = SimpleNamespace(scene=SimpleNamespace(arsenal_cfg=ReadOnly(self.cfg)))
                upgrade_editor.draw_upgrade(layout, context)
                button = next(props for name, text, props in layout.buttons if text == 'New Upgrade')
                self.assertEqual(bpy.ops.object.arsenal_cfg_upgrade_edit(action=button.action), {'FINISHED'})
                item = self.cfg.upgrades[self.cfg.active_upgrade]
                self.assertFalse(item.has_mesh)
                self.assertEqual(item.attachments, '')
                self.assertNotIn(self.cfg.active_upgrade, upgrade_editor.attachment_upgrade_indices(self.cfg))
                self.assertFalse(self.cfg.keep_upgrades)
                self.assertGreater(len(self.cfg.upgrades), len(before))
                self.assertEqual(
                    [(item.name, item.template_sid, item.base_cost, item.attachments, item.has_mesh)
                     for item in self.cfg.upgrades[:len(before)]], before)
                item.text_name, item.base_cost = 'Recoil tuning', 1234
                bpy.ops.object.arsenal_cfg_upgrade_edit(action='ADD_EFFECT')
                item.effects[0].effect_type, item.effects[0].value = 'Recoil', -5
                text = '\n'.join(weapon_upgrades.files(self.info).values())
                self.assertIn('BaseCost = 1234.0', text)
                self.assertIn('ValueMin = -5.0%', text)

    def test_new_upgrade_without_donors_reports_error_without_activating_an_empty_tree(self):
        self.cfg.setup_template = next(key for key, preset in PRESETS.items() if not preset['upgrades'])
        with self.assertRaisesRegex(RuntimeError, 'no technician upgrade donors'):
            bpy.ops.object.arsenal_cfg_upgrade_edit(action='ADD')
        self.assertTrue(self.cfg.keep_upgrades)
        self.assertFalse(self.cfg.upgrades)
        self.assertEqual(self.cfg.upgrade_template, '')

    def test_integral_barrel_behaviour_fix_uses_real_silencer_without_moving_the_part(self):
        self.cfg.setup_template = 'TemplateSMG'
        self.wizard(name='SD Barrel', category='barrel')
        part = upgrade_editor.finish_wizard(self.cfg)
        index, upgrade = list(upgrade_editor.linked_upgrades(self.cfg, part))[0]
        upgrade.integral_silencer = True
        upgrade.base_cost = 2468
        part.hide_default_mesh = ''
        before = (part.mesh_object, part.socket, part.name)

        def records():
            attachments = weapon_cfg.collect_attachments(self.cfg, [(part.mesh_object, ())])
            attachments[0]['sid'] = 'GunTest_AttachSDBarrel'
            self.info['attachments'] = attachments
            return attachments

        records()
        with self.assertRaisesRegex(RuntimeError, 'real silencer behaviour donor'):
            weapon_upgrades.collect(self.info)
        button = SimpleNamespace()
        layout = SimpleNamespace(label=lambda **kwargs: None, prop=lambda *args: None,
                                 operator=lambda *args, **kwargs: button)
        with patch.object(upgrade_editor, 'section', side_effect=lambda layout, cfg, key, title: (
                layout if key == 'gameplay' else None)), patch.object(upgrade_editor, 'draw_effects'):
            upgrade_editor.draw_attachment(layout, bpy.context)
        self.assertEqual(button.action, 'SILENCER')
        self.assertEqual(button.index, index)
        self.assertEqual(bpy.ops.object.arsenal_upgrade_editor(action=button.action, index=button.index), {'FINISHED'})
        self.assertEqual((part.mesh_object, part.socket, part.name), before)
        self.assertTrue(part.technician_only)
        self.assertEqual(part.kind, 'silencer')
        self.assertEqual(records()[0]['template'], 'EN_Silen_2')
        self.assertEqual(upgrade.base_cost, 2468)
        self.assertIn('IsSilencer = true', '\n'.join(weapon_upgrades.files(self.info).values()))

    def test_overlapping_upgrade_dots_block_export_and_new_upgrades_choose_free_positions(self):
        items = self.custom()
        seeded = {item.name: weapon_upgrades.layout_position(item) for item in items}
        weapon_upgrades.collect(self.info)
        for name in ('Upgrade4', 'Upgrade6'):
            item = items.add()
            item.name, item.template_sid = name, 'GunUDP_Upgrade_Barrel_1'
            item.target_part = 'Stock'
            item.horizontal, item.vertical = 1, 'None'
        with self.assertRaisesRegex(RuntimeError, r'"Upgrade4" and "Upgrade6" overlap.*Stock upgrade '
                                                  r'Column 2, Position None.*Arrange All'):
            weapon_upgrades.collect(self.info)
        items['Upgrade6'].vertical = 'Top'
        with self.assertRaisesRegex(RuntimeError, 'None fills the whole column'):
            weapon_upgrades.collect(self.info)
        items['Upgrade4'].vertical = 'Down'
        weapon_upgrades.collect(self.info)
        items['Upgrade4'].vertical = 'Top'
        with self.assertRaisesRegex(RuntimeError, r'Column 2, Position Top\. .*Arrange All'):
            weapon_upgrades.collect(self.info)
        items['Upgrade6'].modification = True
        weapon_upgrades.collect(self.info)
        items['Upgrade6'].modification = False
        layout = SimpleNamespace(label=lambda **kwargs: None,
                                 operator=lambda *args, **kwargs: button)
        button = SimpleNamespace()
        upgrade_editor.draw_layout_warning(layout, self.cfg, items['Upgrade6'])
        self.assertEqual(bpy.ops.object.arsenal_cfg_upgrade_edit(
            action=button.action, upgrade_index=button.upgrade_index), {'FINISHED'})
        self.assertEqual((items['Upgrade6'].horizontal, items['Upgrade6'].vertical), (1, 'Down'))
        weapon_upgrades.collect(self.info)
        self.assertEqual({item.name: weapon_upgrades.layout_position(item) for item in items
                          if item.name in seeded}, seeded)

        bpy.ops.object.arsenal_cfg_upgrade_edit(action='ADD')
        added = items[self.cfg.active_upgrade]
        self.assertNotEqual(added.vertical, 'None')
        part, other = self.attachment('SDBarrel', 'barrel', 'PPWF_Barrel'), self.attachment('Muzzle', 'muzzle')
        for record in (part, other):
            linked = upgrade_editor.add_linked_upgrade(self.cfg, record['settings'])
            self.assertIn(linked.vertical, ('Top', 'Down'))
        self.assertEqual(weapon_upgrades.layout_conflicts(self.cfg, items), [])

    def test_standalone_upgrade_has_no_phantom_requirements_or_inherited_tails(self):
        self.cfg.setup_template = 'TemplateSMG'
        items = self.custom()
        items.clear()
        item = items.add()
        item.name, item.template_sid = 'ReturnSpring', 'GunViper_Upgrade_Barrel_2_2'
        item.keep_restrictions = False

        def exported():
            from build_upgrade_defaults import parse
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / 'Upgrades.cfg'
                path.write_text(next(text for key, text in weapon_upgrades.files(self.info).items()
                                     if key.endswith('UpgradePrototypes.cfg')))
                return parse(path)['GunTest_Upgrade_ReturnSpring']

        block = exported()
        self.assertNotIn('_ref', block)
        self.assertEqual(block['RequiredUpgradePrototypeSIDs'], {})
        for field in ('BlockingUpgradePrototypeSIDs', 'InterchangeableUpgradePrototypeSIDs',
                      'AttachPrototypeSIDs', 'RequiredItemPrototypeSIDs', 'EffectPrototypeSIDs', 'Skills'):
            self.assertEqual(block[field], {}, field)
        self.assertEqual(block['ConnectionLines'], {})
        for field in ('RequiredGlobalVariables', 'BlockingGlobalVariables'):
            self.assertEqual(block[field], {})
        base = weapon_upgrades.prototype(item)
        for field in ('Icon', 'DiscountCoefficient', 'RepairCostModifier', 'UpgradeSound',
                      'UpgradeModificationSound', 'UpgradeCancelSound'):
            self.assertEqual(block[field], base.get(field, base['inherited_properties'].get(field)))
        item.required = 'GunViper_Upgrade_Body_1'
        block = exported()
        self.assertEqual(block['RequiredUpgradePrototypeSIDs'],
                         {'[0]': 'GunViper_Upgrade_Body_1'})
        self.assertEqual(item.required, 'GunViper_Upgrade_Body_1')
        item.keep_restrictions = True
        gate = {'GlobalVariableSID': 'TestBlueprintFound', 'Value': '1.0'}
        with patch.dict(base, RequiredGlobalVariables=[gate]):
            self.assertEqual(exported()['RequiredGlobalVariables'], {'[0]': gate})
            item.keep_restrictions = False
            self.assertEqual(exported()['RequiredGlobalVariables'], {})

    def test_arrange_repairs_viper_style_overflow_without_changing_gameplay(self):
        self.cfg.setup_template = 'TemplateSMG'
        items = self.custom()
        original = {item.name: weapon_upgrades.layout_position(item) for item in items}
        for index in range(7):
            item = items.add()
            item.name, item.template_sid = f'Custom{index}', 'GunViper_Upgrade_Barrel_2_2'
            item.target_part = 'Body'
            item.horizontal, item.vertical = 3 + index // 2, 'Top' if index % 2 else 'Down'
            item.base_cost = 1234 + index
            item.required = 'Body_1'
            item.connection_lines = 'Top'
        gameplay = [(item.name, item.template_sid, item.base_cost, item.required, item.blocking,
                     item.interchangeable, item.modification) for item in items]
        with self.assertRaisesRegex(RuntimeError, 'unsupported Column 4'):
            weapon_upgrades.collect(self.info)
        self.assertEqual(bpy.ops.object.arsenal_cfg_upgrade_edit(action='ARRANGE'), {'FINISHED'})
        self.assertEqual([(item.name, item.template_sid, item.base_cost, item.required, item.blocking,
                           item.interchangeable, item.modification) for item in items], gameplay)
        self.assertEqual({item.name: weapon_upgrades.layout_position(item) for item in items
                          if item.name in original}, original)
        self.assertTrue(any(item.target_part != 'Body' for item in items if item.name.startswith('Custom')))
        self.assertTrue(all(not item.connection_lines for item in items if item.name.startswith('Custom')))
        self.assertEqual(len(weapon_upgrades.collect(self.info)), len(items))
        self.assertEqual(weapon_upgrades.arrange_layout(self.cfg, items), 0)
        item = items['Custom0']
        self.cfg.active_upgrade = next(index for index, entry in enumerate(items) if entry == item)
        item.horizontal = 1
        self.assertEqual(item.layout_column, 'MIDDLE')
        item.layout_column = 'RIGHT'
        self.assertEqual(item.horizontal, 2)

    def test_full_layout_fails_without_partial_arrangement_or_invisible_new_nodes(self):
        items = self.custom()
        items.clear()
        for part in weapon_upgrades.LAYOUT_PARTS:
            for column in range(3):
                for vertical in ('Top', 'Down'):
                    item = items.add()
                    item.name, item.template_sid = f'{part}{column}{vertical}', 'GunUDP_Upgrade_Barrel_1'
                    item.target_part, item.horizontal, item.vertical = part, column, vertical
        with self.assertRaisesRegex(RuntimeError, 'no free positions'):
            weapon_upgrades.free_position(items, 'Barrel', False)
        with self.assertRaisesRegex(RuntimeError, 'positions are full'):
            bpy.ops.object.arsenal_cfg_upgrade_edit(action='ADD')
        self.assertEqual(len(items), 30)
        for index in range(2):
            item = items.add()
            item.name, item.template_sid = f'Overflow{index}', 'GunUDP_Upgrade_Barrel_1'
            item.horizontal = 8
        items.remove(0)
        before = [weapon_upgrades.layout_position(item) for item in items]
        with self.assertRaisesRegex(RuntimeError, 'positions are full'):
            weapon_upgrades.arrange_layout(self.cfg, items)
        self.assertEqual([weapon_upgrades.layout_position(item) for item in items], before)

    def test_slot_buttons_reject_occupied_nodes_but_allow_the_other_band(self):
        items = self.custom()
        items.clear()
        for name in ('Existing', 'Selected'):
            item = items.add()
            item.name, item.template_sid = name, 'GunUDP_Upgrade_Barrel_1'
        items[0].vertical = 'Top'
        items[1].horizontal, items[1].vertical = 8, 'Down'
        with self.assertRaisesRegex(RuntimeError, 'slot is occupied'):
            bpy.ops.object.arsenal_cfg_upgrade_edit(action='PLACE', upgrade_index=1, column=0, row='Top')
        self.assertEqual(items[1].horizontal, 8)
        for name in ('OtherOverlapA', 'OtherOverlapB'):
            item = items.add()
            item.name, item.template_sid = name, 'GunUDP_Upgrade_Barrel_1'
            item.target_part, item.vertical = 'Stock', 'Top'
        items[1].modification = True
        self.assertEqual(bpy.ops.object.arsenal_cfg_upgrade_edit(
            action='PLACE', upgrade_index=1, column=0, row='Top'), {'FINISHED'})
        self.assertEqual((items[1].horizontal, items[1].vertical), (0, 'Top'))
        items[-1].vertical = 'Down'
        weapon_upgrades.collect(self.info)


class TechnicianDefaultsTests(unittest.TestCase):
    def test_native_inheritance_wildcards_and_disabled_overrides_are_retained(self):
        with patch.object(sys, 'path', [str(Path(__file__).parent), *sys.path]):
            from build_upgrade_defaults import technician_availability

        text = """empty : struct.begin
   NPCType = ENPCType::None
struct.end
Base : struct.begin {refkey=[0]}
   NPCType = ENPCType::Technician
   Upgrades : struct.begin
      [*] : struct.begin
         UpgradePrototypeSID = DonorUpgrade
         Enabled = true
      struct.end
      [*] : struct.begin
         UpgradePrototypeSID = OtherUpgrade
         Enabled = true
      struct.end
      [0] : struct.begin
         UpgradePrototypeSID = ExplicitUpgrade
         Enabled = true
      struct.end
   struct.end
struct.end
Child : struct.begin {refkey=Base}
   Upgrades : struct.begin
      [1] : struct.begin
         Enabled = false
      struct.end
   struct.end
struct.end
Grandchild : struct.begin {refkey=[Child]}
struct.end
Trader : struct.begin {refkey=Base}
   NPCType = ENPCType::Trader
struct.end
"""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'NPCPrototypes.cfg'
            path.write_text(text)
            availability = technician_availability(path, {'DonorUpgrade', 'OtherUpgrade'})
        self.assertEqual(availability['DonorUpgrade'], {'Base': True, 'Child': False, 'Grandchild': False})
        self.assertEqual(availability['OtherUpgrade'], {'Base': True, 'Child': True, 'Grandchild': True})


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0]])
